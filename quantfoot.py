"""
QuantFoot v10.1 — moteur + module avancé (trading / tactique / fatigue).

CONTRAT DE CLÉS (respecté par app.py) :
  ModeleButs.predire(dom, ext) -> None ou {
      "chances": {"1","N","2"}, "plus_2_5", "buts_dom", "buts_ext",
      "ecart", "masse", "force_dom", "force_ext", "mu", "var_rel"}
  analyser_match(...) -> {
      "dom","ext","modele","cotes_brutes","marche","ouverture","cloture",
      "mouvement","fusion","desaccord","max_desaccord","diverge","signal",
      "affiche","confiance","favori","opportunites","signaux_trading",
      "tactique","fatigue","motif"(si modele None)}
  mouvement() REÇOIT DES PROBABILITÉS DÉMARGÉES (pas des cotes).

CORRECTIONS v10.1 :
  - dataclass Force : constante définie avant, pas de walrus
  - mouvement() : plus d'appel interne à probas_du_marche
  - verifier_sur_saison() : log_loss au lieu de _erreur
  - predire() : clés chances/ecart/buts_dom/buts_ext cohérentes
"""
from __future__ import annotations

import io
import json
import math
import time
import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import requests

try:
    import pandas as pd
except ImportError:
    pd = None

BASE = Path(__file__).resolve().parent
CACHE = BASE / "cache"
STORE = BASE / "data"
for _d in (CACHE, STORE):
    _d.mkdir(parents=True, exist_ok=True)

ISSUES = ("1", "N", "2")
MAX_BUTS = 14
MASSE_MIN = 0.99
MOYENNE_LIGUE = 1.35
PRIOR_K = 6.0
HOME_ADV = 1.12
N_FORME = 12
MIN_MATCHS_EQUIPE = 3

TTL_COURT, TTL_NORMAL, TTL_LONG = 300, 3600, 86400

LIGUES_API = {
    39: "Angleterre — Premier League", 40: "Angleterre — Championship",
    140: "Espagne — Liga", 135: "Italie — Serie A",
    78: "Allemagne — Bundesliga", 61: "France — Ligue 1",
    88: "Pays-Bas — Eredivisie", 94: "Portugal — Primeira Liga",
    2: "Ligue des champions", 3: "Ligue Europa",
}
LIGUES_HISTORIQUE = {
    "E0": "Angleterre — Premier League", "E1": "Angleterre — Championship",
    "SP1": "Espagne — Liga", "I1": "Italie — Serie A",
    "D1": "Allemagne — Bundesliga", "F1": "France — Ligue 1",
    "N1": "Pays-Bas — Eredivisie", "P1": "Portugal — Primeira Liga",
    "SC0": "Écosse — Premiership", "B1": "Belgique — Jupiler Pro League",
}
METHODES = {
    "shin": "Shin — suppose une fraction de traders informés",
    "mul": "Multiplicative — proportionnelle",
    "add": "Additive — égale par issue",
    "pow": "Puissance — exposant ajusté",
}
PROFILS_TACTIQUES = {
    "possession": {"nom": "Possession / contrôle",
                   "desc": "Garde le ballon, construit patiemment. Vulnérable aux transitions."},
    "contre": {"nom": "Contre-attaque",
               "desc": "Bloque bas, frappe vite. Dangereux contre les équipes qui poussent."},
    "pressing": {"nom": "Pressing haut",
                 "desc": "Agresse haut, force les erreurs. Usant, dépend de la fraîcheur."},
    "direct": {"nom": "Jeu direct / physique",
               "desc": "Longs ballons, duels aériens, intensité physique."},
}


class Erreur(Exception):
    pass


# ═══════════════════════════════════════ CALCULS ═══════════════════════════════════════

def poisson_pmf(k: int, lam: float) -> float:
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return math.exp(k * math.log(lam) - lam - math.lgamma(k + 1))


def nb_pmf(k: int, alpha: float, beta: float) -> float:
    if alpha <= 0 or beta <= 0 or k < 0:
        return 0.0
    return math.exp(math.lgamma(alpha + k) - math.lgamma(alpha) - math.lgamma(k + 1)
                    + alpha * math.log(beta / (beta + 1.0))
                    + k * math.log(1.0 / (beta + 1.0)))


def variance_produit(alphas: List[float]) -> float:
    r = 1.0
    for a in alphas:
        if a <= 0:
            raise Erreur("paramètre invalide")
        r *= 1.0 + 1.0 / a
    return r - 1.0


def log_loss(p: float) -> float:
    return -math.log(max(1e-12, min(1.0, p)))


def brier(probs: Dict[str, float], res: str) -> float:
    return sum((probs[o] - (1.0 if o == res else 0.0)) ** 2 for o in ISSUES)


def clv(cote_prise: float, cote_cloture: float) -> float:
    if cote_prise <= 1.0 or cote_cloture <= 1.0:
        return 0.0
    return math.log(cote_prise / cote_cloture)


# ═══════════════════════════════════════ MARCHÉ ═══════════════════════════════════════

def probas_du_marche(cotes: Dict[str, float]) -> Optional[Dict[str, float]]:
    if not cotes:
        return None
    try:
        inv = {o: 1.0 / float(cotes[o]) for o in ISSUES}
    except (KeyError, TypeError, ValueError):
        return None
    t = sum(inv.values())
    if t <= 0:
        return None
    return {o: inv[o] / t for o in ISSUES}


def demarger(cotes: Dict[str, float], methode: str = "shin") -> Dict:
    if not cotes or any(o not in cotes for o in ISSUES):
        raise Erreur("cotes incomplètes")
    inv = []
    for o in ISSUES:
        c = float(cotes[o])
        if not math.isfinite(c) or c <= 1.0:
            raise Erreur(f"cote invalide pour {o}")
        inv.append(1.0 / c)
    B = sum(inv)
    n = len(inv)
    if B <= 1.0001:
        return {"p": {o: inv[i] / B for i, o in enumerate(ISSUES)},
                "commission": 0.0, "z": 0.0, "methode": methode}

    z = 0.0
    if methode == "mul":
        p = [v / B for v in inv]
    elif methode == "add":
        d = (B - 1.0) / n
        p = [max(1e-6, v - d) for v in inv]
    elif methode == "pow":
        def somme(k):
            return sum(v ** k for v in inv)
        lo, hi = 1.0, 2.5
        for _ in range(80):
            m = (lo + hi) / 2.0
            if somme(m) > 1.0:
                lo = m
            else:
                hi = m
        p = [v ** ((lo + hi) / 2.0) for v in inv]
    else:  # shin
        def f(zz):
            return [(math.sqrt(zz * zz + 4 * (1 - zz) * v * v / B) - zz) / (2 * (1 - zz))
                    for v in inv]
        lo, hi = 0.0, 0.45
        if sum(f(hi)) <= 1.0:
            for _ in range(80):
                m = (lo + hi) / 2.0
                if sum(f(m)) > 1.0:
                    lo = m
                else:
                    hi = m
            z = (lo + hi) / 2.0
            p = f(z)
        else:
            p = [v / B for v in inv]
            methode = "mul (repli)"
    tot = sum(p) or 1.0
    return {"p": {o: p[i] / tot for i, o in enumerate(ISSUES)},
            "commission": B - 1.0, "z": z, "methode": methode}


def mouvement(probs_ouverture: Dict[str, float], probs_cloture: Dict[str, float]) -> Optional[Dict]:
    """
    CORRECTION v10.1 : reçoit des PROBABILITÉS démargées, pas des cotes.
    Mesure en logarithme du rapport : changement relatif de conviction.
    """
    if not probs_ouverture or not probs_cloture:
        return None
    d = {}
    for o in ISSUES:
        a = max(probs_ouverture.get(o, 1e-9), 1e-9)
        b = max(probs_cloture.get(o, 1e-9), 1e-9)
        d[o] = math.log(b / a)
    mx = max(abs(v) for v in d.values())
    issue = max(d, key=lambda o: abs(d[o]))
    return {"drift": d, "max": mx, "issue": issue,
            "sens": "vers" if d[issue] > 0 else "contre"}


def fusionner(modele: Dict[str, float], marche: Dict[str, float], w: float) -> Dict[str, float]:
    w = max(0.0, min(1.0, float(w)))
    p = {o: (max(marche.get(o, 1e-9), 1e-9) ** w) * (max(modele.get(o, 1e-9), 1e-9) ** (1 - w))
         for o in ISSUES}
    tot = sum(p.values()) or 1.0
    return {o: p[o] / tot for o in ISSUES}


# ═══════════════════════════════════════ MODÈLE ═══════════════════════════════════════

@dataclass
class Force:
    matchs: int = 0
    buts_marques: int = 0
    buts_pris: int = 0
    attaque: float = MOYENNE_LIGUE
    defense: float = MOYENNE_LIGUE
    forme: List[str] = field(default_factory=list)


class ModeleButs:
    def __init__(self, prior_k=PRIOR_K, home_adv=HOME_ADV,
                 n_forme=N_FORME, incertitude=True):
        self.prior_k = float(prior_k)
        self.home_adv = float(home_adv)
        self.n_forme = int(n_forme)
        self.incertitude = bool(incertitude)
        self.hist: Dict[str, List[Tuple[int, int]]] = {}
        self.dates: Dict[str, List[str]] = {}
        self.mu = MOYENNE_LIGUE
        self._n_matchs = 0
        self._buts = 0

    def enregistrer(self, dom, ext, bd, be, date=None):
        self.hist.setdefault(dom, []).append((bd, be))
        self.hist.setdefault(ext, []).append((be, bd))
        if date:
            self.dates.setdefault(dom, []).append(date)
            self.dates.setdefault(ext, []).append(date)
        self._n_matchs += 1
        self._buts += bd + be
        if self._n_matchs >= 10:
            self.mu = max(0.4, self._buts / (2.0 * self._n_matchs))

    def force(self, equipe: str) -> Force:
        l = self.hist.get(equipe, [])[-self.n_forme:]
        n = len(l)
        bm = sum(x for x, _ in l)
        bp = sum(y for _, y in l)
        k = self.prior_k
        f = Force(matchs=n, buts_marques=bm, buts_pris=bp,
                  attaque=(self.mu * k + bm) / (k + n),
                  defense=(self.mu * k + bp) / (k + n))
        f.forme = ["V" if x > y else ("N" if x == y else "D") for x, y in l[-5:]]
        return f

    def fatigue(self, equipe: str, date_ref: str,
                demi_vie_jours: int = 5, fenetre_jours: int = 21) -> Dict:
        """Charge récente : décroissance exponentielle sur les dates de matchs."""
        dates = self.dates.get(equipe, [])
        return calculer_fatigue(dates, date_ref, demi_vie_jours, fenetre_jours)

    def predire(self, dom: str, ext: str) -> Optional[Dict]:
        fh, fa = self.force(dom), self.force(ext)
        if fh.matchs < MIN_MATCHS_EQUIPE or fa.matchs < MIN_MATCHS_EQUIPE:
            return None
        lh = fh.attaque * fa.defense / self.mu * self.home_adv
        le = fa.attaque * fh.defense / self.mu
        if not (0 < lh < 12 and 0 < le < 12):
            return None

        if self.incertitude:
            vh = variance_produit([self.mu * self.prior_k + fh.buts_marques,
                                   self.mu * self.prior_k + fa.buts_pris])
            ve = variance_produit([self.mu * self.prior_k + fa.buts_marques,
                                   self.mu * self.prior_k + fh.buts_pris])
            ah, bh = 1.0 / vh, (1.0 / vh) / lh
            ae, be = 1.0 / ve, (1.0 / ve) / le
            gh = [nb_pmf(i, ah, bh) for i in range(MAX_BUTS + 1)]
            ge = [nb_pmf(j, ae, be) for j in range(MAX_BUTS + 1)]
        else:
            vh = ve = 0.0
            gh = [poisson_pmf(i, lh) for i in range(MAX_BUTS + 1)]
            ge = [poisson_pmf(j, le) for j in range(MAX_BUTS + 1)]

        p1 = pn = p2 = plus = masse = 0.0
        for i in range(MAX_BUTS + 1):
            for j in range(MAX_BUTS + 1):
                p = gh[i] * ge[j]
                masse += p
                if i > j:
                    p1 += p
                elif i == j:
                    pn += p
                else:
                    p2 += p
                if i + j >= 3:
                    plus += p
        if masse < MASSE_MIN:
            return None
        return {
            "chances": {"1": p1 / masse, "N": pn / masse, "2": p2 / masse},
            "plus_2_5": plus / masse,
            "buts_dom": lh, "buts_ext": le,
            "ecart": lh - le,
            "masse": masse,
            "force_dom": fh, "force_ext": fa,
            "mu": self.mu,
            "var_rel": (vh, ve),
        }


def niveau_ecart(P: Optional[Dict]) -> Tuple[str, str]:
    if not P:
        return ("—", "")
    e = abs(P["ecart"])
    if e >= 1.8:
        return ("déséquilibré", "niv-flagrant")
    if e >= 1.0:
        return ("avantage net", "niv-avantage")
    if e >= 0.4:
        return ("léger avantage", "niv-leger")
    return ("équilibré", "niv-equilibre")


# ═══════════════════════════════════════ FATIGUE ═══════════════════════════════════════

def calculer_fatigue(dates_matchs: List[str], date_ref: str,
                     demi_vie_jours: int = 5, fenetre_jours: int = 21) -> Dict:
    """
    Score 0-100 sur la densité de matchs récents.
    Un match d'hier pèse plus qu'un match d'il y a 15 jours (demi-vie 5 j).
    """
    try:
        ref = datetime.fromisoformat(str(date_ref)[:10])
    except (TypeError, ValueError):
        return {"score": 0.0, "niveau": "inconnu", "matchs_fenetre": 0,
                "charge": 0.0, "detail": "date invalide"}
    fenetre = timedelta(days=fenetre_jours)
    charge = 0.0
    n = 0
    jours = []
    for d in dates_matchs:
        try:
            dm = datetime.fromisoformat(str(d)[:10])
        except (TypeError, ValueError):
            continue
        if dm >= ref or dm < ref - fenetre:
            continue
        delta = (ref - dm).days
        charge += math.exp(-0.693 * delta / demi_vie_jours)
        n += 1
        jours.append(delta)
    score = min(100.0, (charge / 4.0) * 50)
    if score >= 75:
        niveau = "très fatiguée"
    elif score >= 55:
        niveau = "fatiguée"
    elif score >= 35:
        niveau = "correcte"
    else:
        niveau = "fraîche"
    return {"score": round(score, 1), "niveau": niveau,
            "matchs_fenetre": n, "charge": round(charge, 2),
            "derniers_matchs_jours": sorted(jours)[:5]}


# ═══════════════════════════════════════ TACTIQUE ═══════════════════════════════════════

def profil_tactique(stats_matchs: List[Dict]) -> Dict:
    if not stats_matchs or len(stats_matchs) < 2:
        return {"profil": "inconnu", "distances": {}, "confiance": 0.0,
                "detail": "pas assez de matchs avec stats"}
    poss = [s["Ball Possession"] for s in stats_matchs if isinstance(s.get("Ball Possession"), (int, float))]
    tirs = [s["Total Shots"] for s in stats_matchs if isinstance(s.get("Total Shots"), (int, float))]
    cadr = [s["Shots on Goal"] for s in stats_matchs if isinstance(s.get("Shots on Goal"), (int, float))]
    corn = [s["Corner Kicks"] for s in stats_matchs if isinstance(s.get("Corner Kicks"), (int, float))]
    faut = [s["Fouls"] for s in stats_matchs if isinstance(s.get("Fouls"), (int, float))]
    if not poss or not tirs:
        return {"profil": "inconnu", "distances": {}, "confiance": 0.0, "detail": "stats manquantes"}

    poss_m = sum(poss) / len(poss)
    tirs_m = sum(tirs) / len(tirs)
    cadr_m = (sum(cadr) / len(cadr)) if cadr else 4.0
    corn_m = (sum(corn) / len(corn)) if corn else 5.0
    faut_m = (sum(faut) / len(faut)) if faut else 12.0
    eff = cadr_m / max(tirs_m, 1)

    feats = {
        "f_poss": max(0, min(1, (poss_m - 35) / 30)),
        "f_tirs": max(0, min(1, (tirs_m - 5) / 15)),
        "f_cadr": max(0, min(1, (cadr_m - 2) / 8)),
        "f_corn": max(0, min(1, (corn_m - 2) / 8)),
        "f_faut": max(0, min(1, (faut_m - 6) / 16)),
        "f_eff": max(0, min(1, eff)),
    }
    centres = {
        "possession": {"f_poss": .85, "f_tirs": .75, "f_cadr": .70, "f_corn": .70, "f_faut": .30, "f_eff": .45},
        "contre":     {"f_poss": .25, "f_tirs": .40, "f_cadr": .55, "f_corn": .30, "f_faut": .50, "f_eff": .65},
        "pressing":   {"f_poss": .65, "f_tirs": .80, "f_cadr": .60, "f_corn": .65, "f_faut": .75, "f_eff": .50},
        "direct":     {"f_poss": .40, "f_tirs": .60, "f_cadr": .50, "f_corn": .55, "f_faut": .80, "f_eff": .50},
    }
    distances = {k: round(math.sqrt(sum((feats[f] - c[f]) ** 2 for f in c)), 3)
                 for k, c in centres.items()}
    dominant = min(distances, key=distances.get)
    triees = sorted(distances.values())
    confiance = max(0.0, min(1.0, 1.0 - triees[0] / max(triees[1], 1e-6)))
    return {"profil": dominant, "nom": PROFILS_TACTIQUES[dominant]["nom"],
            "description": PROFILS_TACTIQUES[dominant]["desc"],
            "distances": distances, "confiance": round(confiance, 2),
            "features": {k: round(v, 3) for k, v in feats.items()},
            "moyennes": {"possession": round(poss_m, 1), "tirs": round(tirs_m, 1),
                         "cadres": round(cadr_m, 1), "corners": round(corn_m, 1),
                         "fautes": round(faut_m, 1), "efficacite": round(eff, 3)}}


def compatibilite_tactique(profil_dom: str, profil_ext: str) -> Dict:
    MAT = {
        "possession": {"possession": .7, "contre": .4, "pressing": .5, "direct": .6},
        "contre":     {"possession": .6, "contre": .8, "pressing": .5, "direct": .7},
        "pressing":   {"possession": .5, "contre": .5, "pressing": .6, "direct": .7},
        "direct":     {"possession": .55, "contre": .6, "pressing": .5, "direct": .7},
    }
    if profil_dom not in MAT or profil_ext not in MAT:
        return {"score": 0.5, "lecture": "profils inconnus"}
    score = MAT[profil_dom][profil_ext]
    if profil_dom == "possession" and profil_ext == "contre":
        lecture = "Le contre adverse pourrait exploiter une possession stérile. Avantage potentiel à l'extérieur."
    elif profil_dom == "contre" and profil_ext == "possession":
        lecture = "Domicile en contre face à un visiteur qui garde le ballon : duel tactique intéressant."
    elif profil_dom == "pressing" and profil_ext == "possession":
        lecture = "Le pressing haut du domicile peut étouffer la construction adverse."
    elif profil_dom == profil_ext:
        lecture = "Styles similaires : match souvent fermé, peu d'occasions franches."
    else:
        lecture = "Duel classique, pas de déséquilibre tactique évident."
    return {"score": round(score, 2), "lecture": lecture}


# ═══════════════════════════════════════ TRADING ═══════════════════════════════════════

def kelly_fraction(prob_modele: float, cote: float) -> float:
    if cote <= 1.0 or prob_modele <= 0:
        return 0.0
    b = cote - 1.0
    return max(0.0, (prob_modele * b - (1 - prob_modele)) / b)


def opportunites_trading(modele_p, marche_p, cotes_brutes, seuil=0.05) -> List[Dict]:
    ops = []
    for o in ISSUES:
        cote = (cotes_brutes or {}).get(o)
        if not cote or cote <= 1.0:
            continue
        pm = modele_p.get(o, 0.0)
        pma = (marche_p or {}).get(o, pm)
        p_imp = 1.0 / cote
        valeur = pm - p_imp
        kelly = kelly_fraction(pm, cote)
        if abs(pm - pma) >= seuil or abs(valeur) >= seuil:
            ops.append({"issue": o, "prob_modele": pm, "prob_marche": pma,
                        "prob_implicite_cote": p_imp, "ecart_modele_marche": pm - pma,
                        "valeur_vs_cote": valeur, "cote": cote, "kelly": kelly,
                        "type": "BACK" if valeur > 0.02 else ("LAY" if valeur < -0.02 else "NEUTRE")})
    ops.sort(key=lambda x: abs(x["valeur_vs_cote"]), reverse=True)
    return ops


def detecter_arbitrage(bookmakers: List[Dict]) -> Dict:
    if not bookmakers or len(bookmakers) < 2:
        return {"possible": False, "lecture": "moins de deux bookmakers comparés"}
    meilleures = {}
    for o in ISSUES:
        bc, bn = 0.0, None
        for bm in bookmakers:
            c = bm.get(o, 0)
            if c > bc:
                bc, bn = c, bm.get("_nom", "?")
        meilleures[o] = {"cote": bc, "bookmaker": bn}
    s = sum(1.0 / m["cote"] for m in meilleures.values() if m["cote"] > 1)
    if s < 1.0:
        return {"possible": True, "marge": 1.0 - s, "meilleures": meilleures,
                "lecture": f"Arbitrage pur détecté : marge {100*(1-s):.2f} %. Rare, court, souvent annulé."}
    return {"possible": False, "marge": s - 1.0,
            "lecture": "Pas d'arbitrage : la somme des inverses dépasse 1."}


def signaux_trading(a: Dict) -> List[str]:
    s = []
    mv = a.get("mouvement")
    if mv and mv["max"] >= 0.10:
        s.append(f"Mouvement fort ({100*mv['max']:.0f} %) {mv['sens']} {mv['issue']} : information absorbée par le marché.")
    if a.get("diverge"):
        s.append("Désaccord modèle/marché marqué : signal que le modèle ignore une information.")
    ops = a.get("opportunites") or []
    nb = sum(1 for o in ops if o["type"] == "BACK")
    nl = sum(1 for o in ops if o["type"] == "LAY")
    if nb:
        s.append(f"{nb} signal(s) BACK : le modèle voit plus de chances que la cote.")
    if nl:
        s.append(f"{nl} signal(s) LAY : le modèle voit moins de chances que la cote.")
    return s


# ═══════════════════════════════════════ API ═══════════════════════════════════════

class ApiFootball:
    BASE = "https://v3.football.api-sports.io"

    def __init__(self, cle: str):
        self.cle = (cle or "").strip()
        self.s = requests.Session()
        if self.cle:
            self.s.headers.update({"x-apisports-key": self.cle})
        self.restantes = None
        self.erreurs: List[str] = []

    def _err(self, m):
        self.erreurs = (self.erreurs + [str(m)[:160]])[-12:]

    def _cache_path(self, ep, pr):
        k = ep + json.dumps(pr, sort_keys=True)
        return CACHE / (hashlib.sha256(k.encode()).hexdigest()[:32] + ".json")

    def _get(self, ep, pr=None, ttl=TTL_NORMAL):
        if not self.cle:
            raise Erreur("Clé API-Football absente.")
        pr = pr or {}
        p = self._cache_path(ep, pr)
        if p.exists() and time.time() - p.stat().st_mtime < ttl:
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                pass
        r = None
        for k in range(3):
            try:
                r = self.s.get(f"{self.BASE}/{ep}", params=pr, timeout=25)
            except requests.RequestException as e:
                if k == 2:
                    self._err(f"{ep}: {e}")
                    raise Erreur(f"Connexion impossible : {e}")
                time.sleep(2 ** k)
                continue
            if r.status_code == 429:
                if k == 2:
                    raise Erreur("Quota API atteint.")
                time.sleep(2 ** k + 1)
                continue
            if r.status_code >= 400:
                self._err(f"{ep}: HTTP {r.status_code}")
                raise Erreur(f"Erreur API {r.status_code}")
            break
        if r is None:
            raise Erreur("Aucune réponse.")
        if "x-ratelimit-requests-remaining" in r.headers:
            try:
                self.restantes = int(r.headers["x-ratelimit-requests-remaining"])
            except ValueError:
                pass
        try:
            d = r.json()
        except ValueError:
            raise Erreur("Réponse illisible.")
        if d.get("errors"):
            self._err(f"{ep}: {d['errors']}")
            raise Erreur(f"API : {d['errors']}")
        try:
            p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
        return d

    def matchs_du_jour(self, date_str):
        return self._get("fixtures", {"date": date_str, "timezone": "Africa/Abidjan"},
                         TTL_COURT).get("response", []) or []

    def saison(self, ligue, annee):
        return self._get("fixtures", {"league": ligue, "season": annee},
                         TTL_LONG).get("response", []) or []

    def cotes(self, fid):
        return self._get("odds", {"fixture": int(fid)}, TTL_NORMAL).get("response", []) or []

    def blessures(self, fid):
        return self._get("injuries", {"fixture": int(fid)}, TTL_NORMAL).get("response", []) or []

    def stats_match(self, fid) -> Dict:
        data = self._get("fixtures/statistics", {"fixture": int(fid)}, TTL_NORMAL)
        out = {}
        for td in data.get("response", []) or []:
            tid = (td.get("team") or {}).get("id")
            if not tid:
                continue
            st = {}
            for item in td.get("statistics", []) or []:
                name, val = item.get("type"), item.get("value")
                if isinstance(val, str) and val.endswith("%"):
                    try:
                        val = float(val[:-1])
                    except ValueError:
                        pass
                if name:
                    st[name] = val
            out[tid] = st
        return out

    def derniers_matchs_equipe(self, team_id, n=6):
        return self._get("fixtures", {"team": team_id, "last": n, "status": "FT"},
                         TTL_NORMAL).get("response", []) or []


def extraire_cotes_1n2(brut) -> Optional[Dict[str, float]]:
    m = {"Home": "1", "Draw": "N", "Away": "2"}
    for e in brut or []:
        for bk in (e.get("bookmakers") or []):
            for bet in (bk.get("bets") or []):
                if bet.get("name") != "Match Winner":
                    continue
                c = {}
                for v in (bet.get("values") or []):
                    if v.get("value") in m:
                        try:
                            c[m[v["value"]]] = float(v["odd"])
                        except (TypeError, ValueError):
                            pass
                if all(o in c and c[o] > 1.0 for o in ISSUES):
                    return c
    return None


def matchs_termines_depuis_api(fx) -> List[Dict]:
    out = []
    for f in fx or []:
        fx0 = f.get("fixture") or {}
        if ((fx0.get("status") or {}).get("short") or "") not in ("FT", "AET", "PEN"):
            continue
        t = f.get("teams") or {}
        g = f.get("goals") or {}
        bd, be = g.get("home"), g.get("away")
        dn = (t.get("home") or {}).get("name")
        en = (t.get("away") or {}).get("name")
        d = str(fx0.get("date") or "")[:10]
        if not (dn and en and isinstance(bd, int) and isinstance(be, int) and len(d) == 10):
            continue
        out.append({"date": d, "dom": dn, "ext": en, "bd": bd, "be": be,
                    "ouverture": None, "cloture": None, "a_cloture": False,
                    "id": fx0.get("id")})
    out.sort(key=lambda m: m["date"])
    return out


def charger_saison_historique(code: str, saison: str) -> List[Dict]:
    if pd is None:
        raise Erreur("pandas est requis : pip install pandas")
    s = str(saison).strip()
    if len(s) == 4 and s.isdigit():
        a = int(s)
        s = f"{a % 100:02d}{(a + 1) % 100:02d}"
    url = f"https://www.football-data.co.uk/mmz4281/{s}/{code}.csv"
    cache = CACHE / f"fd_{code}_{s}.csv"
    txt = None
    if cache.exists() and time.time() - cache.stat().st_mtime < TTL_LONG:
        txt = cache.read_text(encoding="utf-8", errors="replace")
    else:
        try:
            r = requests.get(url, timeout=30)
            r.raise_for_status()
            txt = r.content.decode("utf-8", errors="replace")
            cache.write_text(txt, encoding="utf-8")
        except Exception as e:
            raise Erreur(f"Téléchargement impossible ({url}) : {e}")
    try:
        df = pd.read_csv(io.StringIO(txt))
    except Exception as e:
        raise Erreur(f"CSV illisible : {e}")
    df = df.dropna(subset=[c for c in ("Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG") if c in df.columns])
    if df.empty:
        raise Erreur("CSV vide ou colonnes attendues absentes.")

    def date_ok(v):
        v = str(v).strip()
        for f in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
            try:
                return datetime.strptime(v, f).date().isoformat()
            except ValueError:
                continue
        return None

    clot = next((t for t in (("B365CH", "B365CD", "B365CA"), ("AvgCH", "AvgCD", "AvgCA"),
                             ("PSCH", "PSCD", "PSCA"), ("MaxCH", "MaxCD", "MaxCA"))
                 if all(k in df.columns for k in t)), None)
    ouv = next((t for t in (("B365H", "B365D", "B365A"), ("AvgH", "AvgD", "AvgA"),
                            ("PSH", "PSD", "PSA"), ("MaxH", "MaxD", "MaxA"),
                            ("BbMxH", "BbMxD", "BbMxA"))
                if all(k in df.columns for k in t)), None)
    if ouv is None:
        raise Erreur("Aucune colonne de cotes reconnue dans ce CSV.")

    out = []
    for _, r in df.iterrows():
        d = date_ok(r["Date"])
        if not d:
            continue
        try:
            bd, be = int(r["FTHG"]), int(r["FTAG"])
        except (TypeError, ValueError):
            continue
        try:
            o = {"1": float(r[ouv[0]]), "N": float(r[ouv[1]]), "2": float(r[ouv[2]])}
        except (TypeError, ValueError, KeyError):
            continue
        if any(not math.isfinite(v) or v <= 1.0 for v in o.values()):
            continue
        c = None
        if clot:
            try:
                c = {"1": float(r[clot[0]]), "N": float(r[clot[1]]), "2": float(r[clot[2]])}
                if any(not math.isfinite(v) or v <= 1.0 for v in c.values()):
                    c = None
            except (TypeError, ValueError, KeyError):
                c = None
        out.append({"date": d, "dom": str(r["HomeTeam"]).strip(), "ext": str(r["AwayTeam"]).strip(),
                    "bd": bd, "be": be, "ouverture": o, "cloture": c or dict(o),
                    "a_cloture": c is not None})
    out.sort(key=lambda m: m["date"])
    return out


# ═══════════════════════════════════════ ANALYSE ═══════════════════════════════════════

def analyser_match(modele, dom, ext, ouverture=None, cloture=None,
                   cotes_brutes=None, date_match=None,
                   methode="shin", poids=0.80, seuil_drift=0.06, seuil_res=0.10,
                   module_avance=False) -> Dict:
    P = modele.predire(dom, ext)
    out = {"dom": dom, "ext": ext, "modele": P, "cotes_brutes": cotes_brutes,
           "ouverture": None, "cloture": None, "marche": None, "mouvement": None,
           "fusion": None, "desaccord": None, "max_desaccord": None, "diverge": False,
           "signal": "aucun", "affiche": None, "confiance": None, "favori": None,
           "opportunites": [], "signaux_trading": [], "tactique": None, "fatigue": None}
    if P is None:
        out["motif"] = "historique insuffisant pour au moins une équipe"
        return out

    O = demarger(ouverture, methode) if ouverture else None
    C = demarger(cloture, methode) if cloture else None
    out["ouverture"], out["cloture"] = O, C
    out["marche"] = C or O

    if O and C:
        mv = mouvement(O["p"], C["p"])
        out["mouvement"] = mv
        out["signal"] = ("fort" if mv and mv["max"] >= seuil_drift * 1.6
                         else "net" if mv and mv["max"] >= seuil_drift else "calme")
        out["fusion"] = fusionner(P["chances"], C["p"], poids)
        res = {o: P["chances"][o] - C["p"][o] for o in ISSUES}
        out["desaccord"] = res
        out["max_desaccord"] = max(abs(v) for v in res.values())
        out["diverge"] = out["max_desaccord"] >= seuil_res
    elif C:
        out["fusion"] = fusionner(P["chances"], C["p"], poids)
    else:
        out["fusion"] = P["chances"]

    choix = out["fusion"]
    out["affiche"] = choix
    out["confiance"] = max(choix.values())
    out["favori"] = max(choix, key=choix.get)

    if module_avance:
        if date_match:
            out["fatigue"] = {"dom": modele.fatigue(dom, date_match),
                              "ext": modele.fatigue(ext, date_match)}
        if cotes_brutes:
            out["opportunites"] = opportunites_trading(
                P["chances"], (O or C)["p"] if (O or C) else P["chances"], cotes_brutes)
        out["signaux_trading"] = signaux_trading(out)

    return out


def charger_tactique_pour_match(api, fixture_id, hid, aid) -> Dict:
    """
    Charge à la demande les stats des 5 derniers matchs de chaque équipe.
    Coûte ~12 appels API : réservé au match sélectionné, jamais en lot.
    """
    def stats_equipe(tid):
        out = []
        try:
            derniers = api.derniers_matchs_equipe(tid, 6)
        except Erreur:
            return out
        for m in derniers:
            fid = (m.get("fixture") or {}).get("id")
            if not fid:
                continue
            try:
                sm = api.stats_match(fid).get(tid)
            except Erreur:
                sm = None
            if sm:
                out.append(sm)
            if len(out) >= 5:
                break
        return out
    sd, se = stats_equipe(hid), stats_equipe(aid)
    td, te = profil_tactique(sd), profil_tactique(se)
    comp = None
    if td["profil"] != "inconnu" and te["profil"] != "inconnu":
        comp = compatibilite_tactique(td["profil"], te["profil"])
    return {"dom": td, "ext": te, "compatibilite": comp,
            "n_stats_dom": len(sd), "n_stats_ext": len(se)}


# ═══════════════════════════════════════ VÉRIFICATION ═══════════════════════════════════════

def verifier_sur_saison(matchs, methode="shin", poids=0.80,
                        prior_k=PRIOR_K, avantage=HOME_ADV, n_forme=N_FORME,
                        doute=True, part_reglage=0.6, progression=None) -> Dict:
    avec = [m for m in matchs if m.get("ouverture")]
    if len(avec) < 40:
        return {"ok": False, "n": len(avec),
                "phrase": f"Il faut au moins 40 matchs avec cotes. Il y en a {len(avec)}."}

    M = ModeleButs(prior_k, avantage, n_forme, doute)
    lignes = []
    for i, m in enumerate(avec):
        if progression and i % 25 == 0:
            progression(i + 1, len(avec))
        a = analyser_match(M, m["dom"], m["ext"], m["ouverture"], m["cloture"],
                           cotes_brutes=m["ouverture"], methode=methode, poids=poids)
        if a["modele"] and a["cloture"]:
            res = "1" if m["bd"] > m["be"] else ("N" if m["bd"] == m["be"] else "2")
            pm = a["modele"]["chances"]
            po = a["ouverture"]["p"]
            pc = a["cloture"]["p"]
            pf = a["fusion"]
            choix = max(pf, key=pf.get)
            lignes.append({
                "date": m["date"], "dom": m["dom"], "ext": m["ext"],
                "score": f"{m['bd']}-{m['be']}", "resultat": res,
                "e_modele": log_loss(pm[res]), "e_ouverture": log_loss(po[res]),
                "e_cloture": log_loss(pc[res]), "e_fusion": log_loss(pf[res]),
                "qc": clv(m["ouverture"][choix], m["cloture"][choix]),
                "choix": choix, "gagne": choix == res, "p_choix": pf[choix],
                "a_cloture": m.get("a_cloture", False),
            })
        M.enregistrer(m["dom"], m["ext"], m["bd"], m["be"], m["date"])

    if len(lignes) < 30:
        return {"ok": False, "n": len(lignes),
                "phrase": f"Seulement {len(lignes)} matchs évaluables. Il en faut 30."}

    cut = int(len(lignes) * part_reglage)
    tr, te = lignes[:cut], lignes[cut:]
    if len(te) < 15:
        return {"ok": False, "n": len(lignes), "phrase": "Fenêtre de test trop petite."}

    def moyenne(arr, cle):
        return sum(x[cle] for x in arr) / len(arr)

    def compare(arr, a, b):
        d = [x[a] - x[b] for x in arr]
        m = sum(d) / len(d)
        if len(d) < 2:
            return {"diff": m, "se": 0.0, "n": len(d), "etabli": False}
        var = sum((x - m) ** 2 for x in d) / (len(d) - 1)
        se = math.sqrt(var) / math.sqrt(len(d))
        return {"diff": m, "se": se, "n": len(d), "etabli": bool(m < 0 and abs(m) > 2 * se)}

    def stat_qc(arr):
        v = [x["qc"] for x in arr]
        m = sum(v) / len(v)
        if len(v) < 2:
            return {"moyenne": m, "se": 0.0, "n": len(v), "positif": False}
        var = sum((x - m) ** 2 for x in v) / (len(v) - 1)
        se = math.sqrt(var) / math.sqrt(len(v))
        return {"moyenne": m, "se": se, "n": len(v), "positif": bool(m > 0 and m > 2 * se)}

    buckets = {}
    for x in te:
        b = min(9, int(x["p_choix"] * 10))
        buckets.setdefault(b, []).append(1 if x["gagne"] else 0)
    cal, ece_n, ece_d = [], 0.0, 0
    for b in sorted(buckets):
        v = buckets[b]
        n = len(v)
        obs = sum(v) / n
        pred = (b + 0.5) / 10.0
        cal.append({"tranche": f"{b*10} à {b*10+10} %", "n": n, "annonce": pred,
                    "observe": obs, "ecart": obs - pred, "fiable": n >= 15})
        ece_n += n * abs(obs - pred)
        ece_d += n

    r = {
        "ok": True, "n": len(lignes), "n_reglage": len(tr), "n_test": len(te),
        "debut": lignes[0]["date"], "fin": lignes[-1]["date"],
        "test": {"modele": moyenne(te, "e_modele"), "ouverture": moyenne(te, "e_ouverture"),
                 "cloture": moyenne(te, "e_cloture"), "fusion": moyenne(te, "e_fusion")},
        "modele_vs_cloture": compare(te, "e_modele", "e_cloture"),
        "fusion_vs_cloture": compare(te, "e_fusion", "e_cloture"),
        "modele_vs_ouverture": compare(te, "e_modele", "e_ouverture"),
        "qualite_cotes": stat_qc(te),
        "reussite": sum(1 for x in te if x["gagne"]) / len(te),
        "hasard": math.log(3),
        "calibration": cal,
        "ecart_calibration": ece_n / ece_d if ece_d else None,
        "n_avec_cloture": sum(1 for x in lignes if x["a_cloture"]),
        "lignes": lignes,
    }
    r["phrase"] = phrase_verification(r)
    return r


# ═══════════════════════════════════════ PHRASES ═══════════════════════════════════════

def _nom_issue(o, dom, ext):
    return {"1": dom, "N": "le match nul", "2": ext}[o]


def phrase_match(dom, ext, a) -> str:
    if a.get("modele") is None:
        return f"Pas assez de matchs joués pour comparer {dom} et {ext}."
    P = a["modele"]
    ecart = P["ecart"]
    fort = dom if ecart >= 0 else ext
    p = []
    if abs(ecart) >= 1.8:
        p.append(f"{fort} est nettement au-dessus : on attend environ {abs(ecart):.1f} but(s) de plus de son côté.")
    elif abs(ecart) >= 1.0:
        p.append(f"{fort} a un avantage net, d'environ {abs(ecart):.1f} but.")
    elif abs(ecart) >= 0.4:
        p.append(f"Léger avantage pour {fort}, rien de décisif.")
    else:
        p.append("Les deux équipes se valent : match ouvert.")

    mv = a.get("mouvement")
    if mv and a.get("signal") not in ("calme", "aucun"):
        p.append(f"Le marché a bougé de {100*mv['max']:.0f} % {mv['sens']} "
                 f"{_nom_issue(mv['issue'], dom, ext)} : une information est arrivée "
                 f"que les buts passés ne contiennent pas.")
    if a.get("diverge"):
        p.append(f"Le modèle et le marché ne sont pas d'accord ({100*a['max_desaccord']:.0f} points) : "
                 f"le marché en sait probablement plus.")
    fat = a.get("fatigue")
    if fat:
        fd, fe = fat.get("dom"), fat.get("ext")
        if fd and fd["score"] >= 55:
            p.append(f"{dom} arrive {fd['niveau']} (score {fd['score']:.0f}/100).")
        if fe and fe["score"] >= 55:
            p.append(f"{ext} arrive {fe['niveau']} (score {fe['score']:.0f}/100).")
    tac = a.get("tactique")
    if tac and tac.get("compatibilite"):
        p.append(tac["compatibilite"]["lecture"])

    fav = {"1": dom, "N": "aucun (match équilibré)", "2": ext}[a["favori"]]
    p.append(f"Au total : {fav} est donné favori à {100*a['confiance']:.0f} %.")
    return " ".join(p)


def phrase_verification(v) -> str:
    if not v.get("ok"):
        return v.get("phrase", "Vérification impossible.")
    t = v["test"]
    bat_hasard = t["fusion"] < v["hasard"]
    bat_cloture = v["fusion_vs_cloture"]["etabli"]
    qc = v["qualite_cotes"]
    if bat_cloture and qc["positif"]:
        return (f"Sur {v['n_test']} matchs récents, la combinaison modèle+marché fait mieux que le "
                f"marché seul, et les cotes qu'elle aurait prises sont meilleures que la clôture. "
                f"C'est une mesure sur un échantillon, pas une garantie.")
    if bat_cloture:
        return (f"Sur {v['n_test']} matchs récents, la combinaison modèle+marché fait mieux que le "
                f"marché seul, mais les cotes prises ne battent pas la clôture de façon démontrable. "
                f"Avantage partiel, à confirmer.")
    if bat_hasard:
        return (f"Sur {v['n_test']} matchs récents, le modèle se trompe moins que le hasard, mais pas "
                f"moins que le bookmaker. Il décrit bien les matchs ; il ne les prédit pas mieux "
                f"que le marché.")
    return (f"Sur {v['n_test']} matchs récents, le modèle ne fait pas mieux que le bookmaker. "
            f"C'est le résultat le plus courant, et c'est une information utile : elle évite de "
            f"parier sur une fausse confiance.")


def phrase_calibration(cal, ecart) -> str:
    if not cal:
        return "Pas encore assez de matchs pour juger si le modèle dit vrai."
    if ecart is None:
        return "Calibration non calculable."
    if ecart < 0.05:
        return (f"Quand le modèle annonce une probabilité, la réalité la suit de près "
                f"(écart moyen {100*ecart:.0f} points). Il dit à peu près vrai.")
    if ecart < 0.10:
        return (f"Le modèle est globalement honnête mais un peu trop sûr de lui "
                f"(écart moyen {100*ecart:.0f} points entre annoncé et observé).")
    return (f"Le modèle annonce des probabilités trop tranchées : écart moyen de "
            f"{100*ecart:.0f} points entre l'annoncé et l'observé. À lire comme des "
            f"tendances, pas des certitudes.")


def phrase_trading(ops) -> str:
    if not ops:
        return "Aucun signal trading détecté : modèle et marché sont alignés."
    backs = [o for o in ops if o["type"] == "BACK"]
    lays = [o for o in ops if o["type"] == "LAY"]
    p = []
    if backs:
        p.append(f"{len(backs)} signal(s) BACK (issues {', '.join(o['issue'] for o in backs)}) : "
                 f"le modèle voit plus de chances que la cote.")
    if lays:
        p.append(f"{len(lays)} signal(s) LAY (issues {', '.join(o['issue'] for o in lays)}) : "
                 f"le modèle voit moins de chances que la cote.")
    p.append("Ce sont des signaux, pas des recommandations. Un désaccord peut venir du modèle "
             "qui ignore une information, pas du marché qui se trompe.")
    return " ".join(p)


# ═══════════════════════════════════════ VÉRIFICATIONS ═══════════════════════════════════════

def verifications() -> List[Dict]:
    R = []
    def add(nom, ok, detail=""):
        R.append({"test": nom, "ok": bool(ok), "detail": str(detail)})

    c = {"1": 2.00, "N": 3.50, "2": 4.00}
    for m in METHODES:
        d = demarger(c, m)
        add(f"Démarginalisation {m} : somme = 100 %", abs(sum(d["p"].values()) - 1) < 1e-6,
            f"{100*sum(d['p'].values()):.4f} %")
    d = demarger(c, "shin")
    add("Commission détectée à 3,6 %", abs(d["commission"] - (0.5 + 1/3.5 + 0.25 - 1)) < 1e-9,
        f"{100*d['commission']:.3f} %")
    add("Shin : fraction d'initiés dans [0, 0.45]", 0 <= d["z"] <= 0.45, f"z={d['z']:.4f}")

    o = demarger({"1": 2.20, "N": 3.40, "2": 3.30}, "shin")["p"]
    cl = demarger({"1": 1.90, "N": 3.60, "2": 4.20}, "shin")["p"]
    mv = mouvement(o, cl)
    add("Mouvement : fini et orienté vers la cote raccourcie",
        mv and mv["drift"]["1"] > 0 and all(math.isfinite(v) for v in mv["drift"].values()))

    f = fusionner({"1": .6, "N": .25, "2": .15}, {"1": .45, "N": .3, "2": .25}, 0.8)
    add("Fusion : somme = 100 %", abs(sum(f.values()) - 1) < 1e-9)
    add("Fusion w=0 = modèle pur",
        abs(fusionner({"1": .6, "N": .25, "2": .15}, {"1": .45, "N": .3, "2": .25}, 0.0)["1"] - .6) < 1e-9)
    add("Fusion w=1 = marché pur",
        abs(fusionner({"1": .6, "N": .25, "2": .15}, {"1": .45, "N": .3, "2": .25}, 1.0)["1"] - .45) < 1e-9)

    add("CLV positif si cote prise meilleure", clv(2.20, 2.00) > 0)
    add("Kelly positif si valeur positive", kelly_fraction(0.55, 2.0) > 0)
    add("Kelly nul si pas de valeur", kelly_fraction(0.45, 2.0) == 0)
    add("Variance produit exacte", abs(variance_produit([10, 10]) - (1.1 * 1.1 - 1)) < 1e-12)

    M = ModeleButs()
    for _ in range(30):
        M.enregistrer("A", "B", 2, 1, "2026-01-01")
        M.enregistrer("B", "A", 1, 2, "2026-01-02")
    P = M.predire("A", "B")
    add("Modèle : chances somment à 100 %", P and abs(sum(P["chances"].values()) - 1) < 1e-9)
    add("Modèle : masse suffisante", P and P["masse"] >= MASSE_MIN)
    add("Modèle : clés du contrat présentes",
        P and all(k in P for k in ("chances", "ecart", "buts_dom", "buts_ext", "plus_2_5")))
    add("Modèle : favori correct", P and P["chances"]["1"] > P["chances"]["2"])
    add("Historique insuffisant refusé", ModeleButs().predire("X", "Y") is None)

    hist = [(datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(1, 8)]
    fat = calculer_fatigue(hist, datetime.now().strftime("%Y-%m-%d"))
    add("Fatigue : 7 matchs en 7 jours = score élevé", fat["score"] >= 40, f"{fat['score']:.1f}")
    add("Fatigue : niveau cohérent", fat["niveau"] in ("très fatiguée", "fatiguée"))

    stats_ok = [{"Ball Possession": 65, "Total Shots": 18, "Shots on Goal": 6,
                 "Corner Kicks": 8, "Fouls": 8} for _ in range(5)]
    tac = profil_tactique(stats_ok)
    add("Tactique : possession reconnue", tac["profil"] == "possession", tac["profil"])
    add("Tactique : stats insuffisantes refusées", profil_tactique([])["profil"] == "inconnu")

    add("Erreur du hasard = ln(3)", abs(log_loss(1/3) - math.log(3)) < 1e-12)
    add("Brier nul si prédiction parfaite", brier({"1": 1., "N": 0., "2": 0.}, "1") == 0)
    return R