"""
QuantFoot v11 — moteur + stratégie, cartons, progression.

AJOUTS v11 :
  stats_equipe_complete()  : /teams/statistics en 1 appel (formation, cartes, buts)
  profil_structural()      : type de stratégie (offensif / contrôle / équilibré / bloc bas)
  scenario_match()         : stratégie probable du match par croisement des profils
  risque_cartons()         : score 0-100 à partir des cartons par match
  progression_equipe()     : 5 derniers matchs vs 5 précédents (points, buts)
  charger_approfondi()     : assemble le tout pour un match

CONTRAT v10.1 CONSERVÉ (clés de predire / analyser_match inchangées).
Aucune recommandation de mise. Aucune valeur inventée.
"""
from __future__ import annotations

import io
import csv
import json
import math
import time
import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import requests

BASE = Path(__file__).resolve().parent
CACHE = BASE / "cache"
STORE = BASE / "data"
for _d in (CACHE, STORE):
    try:
        _d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass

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

PROFILS_STRUCT = {
    "offensif": "Cherche à marquer beaucoup, accepte de concéder. Matchs souvent ouverts.",
    "controle": "Veut le ballon et construit. Dépend de sa capacité à casser un bloc bas.",
    "equilibre": "Pas de parti pris marqué : s'adapte à l'adversaire.",
    "bloc bas": "Défend bas et procède en transitions. Dangereux contre les équipes qui poussent.",
}

SCENARIOS = {
    ("offensif", "bloc bas"): ("Match de transitions", "L'un pousse et laisse des espaces, l'autre procède en contre. Peu de possession pour le bloc bas, mais des occasions franches des deux côtés."),
    ("bloc bas", "offensif"): ("Match de transitions", "Miroir du cas précédent : le domicile attend, le visiteur pousse."),
    ("offensif", "offensif"): ("Match ouvert", "Deux équipes tournées vers l'avant : beaucoup d'occasions, défense souvent prise de vitesse."),
    ("bloc bas", "bloc bas"): ("Match fermé", "Deux blocs compacts : peu d'espaces, peu de buts, résultat souvent serré."),
    ("controle", "bloc bas"): ("Siège", "Le contrôle attaque un bloc regroupé. Le risque est le contre et le match nul."),
    ("bloc bas", "controle"): ("Siège inversé", "Le visiteur garde le ballon, le domicile attend son moment."),
    ("controle", "controle"): ("Duel de possession", "Beaucoup de ballon, peu de verticalité : match souvent équilibré."),
    ("offensif", "controle"): ("Attaque contre construction", "Le contrôle doit résister au pressing et aux transitions adverses."),
    ("controle", "offensif"): ("Construction contre attaque", "Miroir du cas précédent."),
    ("equilibre", "equilibre"): ("Match sans profil dominant", "Deux équipes adaptables : le résultat dépendra de la forme du jour."),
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
    else:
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


def mouvement(probs_ouverture, probs_cloture) -> Optional[Dict]:
    if not probs_ouverture or not probs_cloture:
        return None
    d = {o: math.log(max(probs_cloture.get(o, 1e-9), 1e-9) / max(probs_ouverture.get(o, 1e-9), 1e-9))
         for o in ISSUES}
    mx = max(abs(v) for v in d.values())
    issue = max(d, key=lambda o: abs(d[o]))
    return {"drift": d, "max": mx, "issue": issue, "sens": "vers" if d[issue] > 0 else "contre"}


def fusionner(modele, marche, w) -> Dict[str, float]:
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
    def __init__(self, prior_k=PRIOR_K, home_adv=HOME_ADV, n_forme=N_FORME, incertitude=True):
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

    def fatigue(self, equipe, date_ref, demi_vie_jours=5, fenetre_jours=21):
        return calculer_fatigue(self.dates.get(equipe, []), date_ref, demi_vie_jours, fenetre_jours)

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
            gh = [nb_pmf(i, 1 / vh, (1 / vh) / lh) for i in range(MAX_BUTS + 1)]
            ge = [nb_pmf(j, 1 / ve, (1 / ve) / le) for j in range(MAX_BUTS + 1)]
        else:
            vh = ve = 0.0
            gh = [poisson_pmf(i, lh) for i in range(MAX_BUTS + 1)]
            ge = [poisson_pmf(j, le) for j in range(MAX_BUTS + 1)]
        p1 = pn = p2 = plus = masse = 0.0
        for i in range(MAX_BUTS + 1):
            for j in range(MAX_BUTS + 1):
                p = gh[i] * ge[j]
                masse += p
                if i > j: p1 += p
                elif i == j: pn += p
                else: p2 += p
                if i + j >= 3: plus += p
        if masse < MASSE_MIN:
            return None
        return {"chances": {"1": p1 / masse, "N": pn / masse, "2": p2 / masse},
                "plus_2_5": plus / masse, "buts_dom": lh, "buts_ext": le,
                "ecart": lh - le, "masse": masse,
                "force_dom": fh, "force_ext": fa, "mu": self.mu, "var_rel": (vh, ve)}


def niveau_ecart(P) -> Tuple[str, str]:
    if not P:
        return ("—", "")
    e = abs(P["ecart"])
    if e >= 1.8: return ("déséquilibré", "niv-flagrant")
    if e >= 1.0: return ("avantage net", "niv-avantage")
    if e >= 0.4: return ("léger avantage", "niv-leger")
    return ("équilibré", "niv-equilibre")


# ═══════════════════════════════════════ PROGRESSION ═══════════════════════════════════════

def progression_equipe(historique: List[Tuple[int, int]], n: int = 5) -> Optional[Dict]:
    """
    Compare les n derniers matchs aux n précédents.
    historique = liste chronologique de (buts marqués, buts pris) par cette équipe.
    Aucun appel API : tout vient des scores déjà chargés.
    """
    h = list(historique)
    if len(h) < 4:
        return None
    n = min(n, max(2, len(h) // 2))
    rec, prev = h[-n:], h[-2 * n:-n]
    if not prev:
        return None

    def stats(w):
        pts = sum(3 if bm > bp else (1 if bm == bp else 0) for bm, bp in w)
        gf = sum(bm for bm, bp in w)
        ga = sum(bp for bm, bp in w)
        return {"pts_par_match": pts / len(w), "gf_par_match": gf / len(w),
                "ga_par_match": ga / len(w), "matchs": len(w)}

    r, p = stats(rec), stats(prev)
    delta = r["pts_par_match"] - p["pts_par_match"]
    if delta > 0.4:
        tend, cls = "en progression", "up"
    elif delta < -0.4:
        tend, cls = "en recul", "down"
    else:
        tend, cls = "stable", "flat"
    return {"recent": r, "precedent": p, "delta_pts": round(delta, 2),
            "tendance": tend, "classe": cls, "n": n}


def phrase_progression(nom: str, pr: Optional[Dict]) -> str:
    if not pr:
        return f"Pas assez de matchs pour juger la tendance de {nom}."
    r, p = pr["recent"], pr["precedent"]
    return (f"{nom} : {pr['tendance']} — {r['pts_par_match']:.1f} pts/match sur les "
            f"{pr['n']} derniers contre {p['pts_par_match']:.1f} avant "
            f"(buts {r['gf_par_match']:.1f}→marqués, {r['ga_par_match']:.1f}→encaissés).")


# ═══════════════════════════════════════ STRATÉGIE & CARTONS ═══════════════════════════════════════

def stats_equipe_complete(api, team_id, league_id, season) -> Optional[Dict]:
    """
    UN appel /teams/statistics par équipe.
    Retourne formation dominante, cartes, buts, clean sheets, forme.
    Champs absents selon le plan API → valeurs neutres, jamais inventées.
    """
    if not (team_id and league_id and season):
        return None
    try:
        d = api._get("teams/statistics",
                     {"team": int(team_id), "league": int(league_id), "season": int(season)},
                     TTL_LONG)
    except Erreur:
        return None
    r = d.get("response")
    if not isinstance(r, dict) or not r:
        return None
    fx = r.get("fixtures") or {}
    g = r.get("goals") or {}
    cards = r.get("cards") or {}
    lineups = r.get("lineups") or []
    played = (fx.get("played") or {}).get("total") or 0
    if not played:
        return None
    formation = None
    if isinstance(lineups, list) and lineups:
        triees = sorted(lineups, key=lambda x: -(x.get("played") or 0))
        formation = (triees[0].get("formation") or None)
    yellow = (cards.get("yellowcards") or {}).get("total") or 0
    red = (cards.get("redcards") or {}).get("total") or 0
    gf = float((g.get("for") or {}).get("average", {}).get("total") or 0)
    ga = float((g.get("against") or {}).get("average", {}).get("total") or 0)
    return {
        "played": played,
        "wins": (fx.get("wins") or {}).get("total") or 0,
        "draws": (fx.get("draws") or {}).get("total") or 0,
        "losses": (fx.get("loses") or {}).get("total") or 0,
        "gf_avg": gf, "ga_avg": ga,
        "clean_sheets": (fx.get("clean_sheet") or {}).get("total") or 0,
        "failed_to_score": (fx.get("failed_to_score") or {}).get("total") or 0,
        "yellow": yellow, "red": red,
        "yellow_par_match": yellow / played,
        "red_par_match": red / played,
        "formation": formation,
        "forme": r.get("form", ""),
    }


def profil_structural(s: Optional[Dict]) -> Optional[Dict]:
    """Type de stratégie déduit de la formation + ratio de buts + clean sheets."""
    if not s:
        return None
    f = (s.get("formation") or "").strip()
    parts = [int(x) for x in f.split("-") if x.strip().isdigit()]
    ratio = s["gf_avg"] / max(s["ga_avg"], 0.1)
    cs_pct = 100 * s["clean_sheets"] / max(s["played"], 1)

    if parts and parts[0] >= 5:
        base = "bloc bas"
    elif parts and len(parts) >= 3 and parts[-1] >= 3:
        base = "offensif"
    elif parts and len(parts) >= 2 and parts[1] >= 4:
        base = "controle"
    else:
        base = "equilibre"
    if ratio >= 1.5 and base in ("equilibre", "controle"):
        base = "offensif"
    if ratio <= 0.8 and base in ("equilibre", "offensif"):
        base = "bloc bas"
    return {"profil": base, "formation": f or "inconnue",
            "ratio_buts": round(ratio, 2), "clean_sheets_pct": round(cs_pct, 0),
            "desc": PROFILS_STRUCT[base]}


def scenario_match(pd: Optional[Dict], pe: Optional[Dict]) -> Optional[Dict]:
    """Stratégie probable du match par croisement des deux profils."""
    if not pd or not pe:
        return None
    cle = (pd["profil"], pe["profil"])
    titre, desc = SCENARIOS.get(cle, ("Duel mixte",
                    "Profils différents sans schéma dominant identifié : le rapport de force fera la différence."))
    return {"titre": titre, "description": desc,
            "profil_dom": pd["profil"], "profil_ext": pe["profil"]}


def risque_cartons(sd: Optional[Dict], se: Optional[Dict]) -> Optional[Dict]:
    """
    Score 0-100 du risque de match cartonné.
    Base : cartons jaunes par match cumulés (poids 70) + rouges par match (poids 30).
    ~4 jaunes/match cumulés = score 70 (élevé).
    """
    if not sd or not se:
        return None
    y = sd["yellow_par_match"] + se["yellow_par_match"]
    r = sd["red_par_match"] + se["red_par_match"]
    score = min(100.0, (y / 4.0) * 70 + (r / 0.25) * 30)
    if score >= 70:
        niveau, cls = "élevé", "haut"
    elif score >= 45:
        niveau, cls = "modéré", "moyen"
    else:
        niveau, cls = "faible", "bas"
    return {"score": round(score, 1), "niveau": niveau, "classe": cls,
            "jaunes_dom": round(sd["yellow_par_match"], 2),
            "jaunes_ext": round(se["yellow_par_match"], 2),
            "rouges_dom": sd["red"], "rouges_ext": se["red"],
            "cumul_jaunes_par_match": round(y, 2)}


def charger_approfondi(api, modele, dom, ext, hid, aid, lid, sea) -> Dict:
    sd = stats_equipe_complete(api, hid, lid, sea)
    se = stats_equipe_complete(api, aid, lid, sea)
    pd, pe = profil_structural(sd), profil_structural(se)
    return {
        "stats_dom": sd, "stats_ext": se,
        "profil_dom": pd, "profil_ext": pe,
        "scenario": scenario_match(pd, pe),
        "cartons": risque_cartons(sd, se),
        "progression_dom": progression_equipe(modele.hist.get(dom, [])),
        "progression_ext": progression_equipe(modele.hist.get(ext, [])),
    }


# ═══════════════════════════════════════ FATIGUE ═══════════════════════════════════════

def calculer_fatigue(dates_matchs, date_ref, demi_vie_jours=5, fenetre_jours=21) -> Dict:
    try:
        ref = datetime.fromisoformat(str(date_ref)[:10])
    except (TypeError, ValueError):
        return {"score": 0.0, "niveau": "inconnu", "matchs_fenetre": 0, "charge": 0.0}
    fenetre = timedelta(days=fenetre_jours)
    charge, n, jours = 0.0, 0, []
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
    niveau = ("très fatiguée" if score >= 75 else "fatiguée" if score >= 55
              else "correcte" if score >= 35 else "fraîche")
    return {"score": round(score, 1), "niveau": niveau, "matchs_fenetre": n,
            "charge": round(charge, 2), "derniers_matchs_jours": sorted(jours)[:5]}


# ═══════════════════════════════════════ TRADING ═══════════════════════════════════════

def kelly_fraction(prob_modele, cote) -> float:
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
        if abs(pm - pma) >= seuil or abs(valeur) >= seuil:
            ops.append({"issue": o, "prob_modele": pm, "prob_marche": pma,
                        "prob_implicite_cote": p_imp, "valeur_vs_cote": valeur,
                        "cote": cote, "kelly": kelly_fraction(pm, cote),
                        "type": "BACK" if valeur > 0.02 else ("LAY" if valeur < -0.02 else "NEUTRE")})
    ops.sort(key=lambda x: abs(x["valeur_vs_cote"]), reverse=True)
    return ops


def signaux_trading(a: Dict) -> List[str]:
    s = []
    mv = a.get("mouvement")
    if mv and mv["max"] >= 0.10:
        s.append(f"Mouvement fort ({100*mv['max']:.0f} %) {mv['sens']} {mv['issue']}.")
    if a.get("diverge"):
        s.append("Désaccord modèle/marché marqué : le modèle ignore probablement une information.")
    ops = a.get("opportunites") or []
    nb = sum(1 for o in ops if o["type"] == "BACK")
    nl = sum(1 for o in ops if o["type"] == "LAY")
    if nb: s.append(f"{nb} signal(s) BACK.")
    if nl: s.append(f"{nl} signal(s) LAY.")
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
                    "ouverture": None, "cloture": None, "a_cloture": False, "id": fx0.get("id")})
    out.sort(key=lambda m: m["date"])
    return out


def charger_saison_historique(code: str, saison: str) -> List[Dict]:
    s = str(saison).strip()
    if len(s) == 4 and s.isdigit():
        a = int(s)
        s = f"{a % 100:02d}{(a + 1) % 100:02d}"
    url = f"https://www.football-data.co.uk/mmz4281/{s}/{code}.csv"
    cache = CACHE / f"fd_{code}_{s}.csv"
    txt = None
    if cache.exists():
        try:
            if time.time() - cache.stat().st_mtime < TTL_LONG:
                txt = cache.read_text(encoding="utf-8", errors="replace")
        except OSError:
            txt = None
    if txt is None:
        try:
            r = requests.get(url, timeout=30)
            r.raise_for_status()
            txt = r.content.decode("utf-8", errors="replace")
            try:
                cache.write_text(txt, encoding="utf-8")
            except OSError:
                pass
        except Exception as e:
            raise Erreur(f"Téléchargement impossible ({url}) : {e}")
    rows = list(csv.DictReader(io.StringIO(txt)))
    if not rows:
        raise Erreur("CSV vide.")
    cols = set(rows[0].keys())
    clot = next((t for t in (("B365CH","B365CD","B365CA"), ("AvgCH","AvgCD","AvgCA"),
                             ("PSCH","PSCD","PSCA"), ("MaxCH","MaxCD","MaxCA")) if set(t) <= cols), None)
    ouv = next((t for t in (("B365H","B365D","B365A"), ("AvgH","AvgD","AvgA"),
                            ("PSH","PSD","PSA"), ("MaxH","MaxD","MaxA"),
                            ("BbMxH","BbMxD","BbMxA")) if set(t) <= cols), None)
    if ouv is None:
        raise Erreur("Aucune colonne de cotes reconnue dans ce CSV.")

    def date_ok(v):
        v = str(v or "").strip()
        for f in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
            try:
                return datetime.strptime(v, f).date().isoformat()
            except ValueError:
                continue
        return None

    out = []
    for r in rows:
        d = date_ok(r.get("Date"))
        if not d:
            continue
        try:
            bd, be = int(r["FTHG"]), int(r["FTAG"])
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
        out.append({"date": d, "dom": str(r.get("HomeTeam", "")).strip(),
                    "ext": str(r.get("AwayTeam", "")).strip(), "bd": bd, "be": be,
                    "ouverture": o, "cloture": c or dict(o), "a_cloture": c is not None})
    out.sort(key=lambda m: m["date"])
    if not out:
        raise Erreur("Aucun match exploitable dans ce CSV.")
    return out


# ═══════════════════════════════════════ ANALYSE ═══════════════════════════════════════

def analyser_match(modele, dom, ext, ouverture=None, cloture=None, cotes_brutes=None,
                   date_match=None, methode="shin", poids=0.80,
                   seuil_drift=0.06, seuil_res=0.10, module_avance=False) -> Dict:
    P = modele.predire(dom, ext)
    out = {"dom": dom, "ext": ext, "modele": P, "cotes_brutes": cotes_brutes,
           "ouverture": None, "cloture": None, "marche": None, "mouvement": None,
           "fusion": None, "desaccord": None, "max_desaccord": None, "diverge": False,
           "signal": "aucun", "affiche": None, "confiance": None, "favori": None,
           "opportunites": [], "signaux_trading": [], "fatigue": None,
           "progression_dom": None, "progression_ext": None}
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
    if date_match:
        out["fatigue"] = {"dom": modele.fatigue(dom, date_match),
                          "ext": modele.fatigue(ext, date_match)}
    out["progression_dom"] = progression_equipe(modele.hist.get(dom, []))
    out["progression_ext"] = progression_equipe(modele.hist.get(ext, []))
    if module_avance and cotes_brutes:
        out["opportunites"] = opportunites_trading(
            P["chances"], (O or C)["p"] if (O or C) else P["chances"], cotes_brutes)
        out["signaux_trading"] = signaux_trading(out)
    return out


# ═══════════════════════════════════════ VÉRIFICATION ═══════════════════════════════════════

def verifier_sur_saison(matchs, methode="shin", poids=0.80, prior_k=PRIOR_K,
                        avantage=HOME_ADV, n_forme=N_FORME, doute=True,
                        part_reglage=0.6, progression=None) -> Dict:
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
            pm, po, pc, pf = a["modele"]["chances"], a["ouverture"]["p"], a["cloture"]["p"], a["fusion"]
            choix = max(pf, key=pf.get)
            lignes.append({"date": m["date"], "dom": m["dom"], "ext": m["ext"],
                           "score": f"{m['bd']}-{m['be']}", "resultat": res,
                           "e_modele": log_loss(pm[res]), "e_ouverture": log_loss(po[res]),
                           "e_cloture": log_loss(pc[res]), "e_fusion": log_loss(pf[res]),
                           "qc": clv(m["ouverture"][choix], m["cloture"][choix]),
                           "choix": choix, "gagne": choix == res, "p_choix": pf[choix],
                           "a_cloture": m.get("a_cloture", False)})
        M.enregistrer(m["dom"], m["ext"], m["bd"], m["be"], m["date"])
    if len(lignes) < 30:
        return {"ok": False, "n": len(lignes), "phrase": f"Seulement {len(lignes)} matchs évaluables."}
    cut = int(len(lignes) * part_reglage)
    tr, te = lignes[:cut], lignes[cut:]
    if len(te) < 15:
        return {"ok": False, "n": len(lignes), "phrase": "Fenêtre de test trop petite."}

    def moyenne(arr, cle): return sum(x[cle] for x in arr) / len(arr)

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
    r = {"ok": True, "n": len(lignes), "n_reglage": len(tr), "n_test": len(te),
         "debut": lignes[0]["date"], "fin": lignes[-1]["date"],
         "test": {k: moyenne(te, f"e_{k}") for k in ("modele", "ouverture", "cloture", "fusion")},
         "modele_vs_cloture": compare(te, "e_modele", "e_cloture"),
         "fusion_vs_cloture": compare(te, "e_fusion", "e_cloture"),
         "modele_vs_ouverture": compare(te, "e_modele", "e_ouverture"),
         "qualite_cotes": stat_qc(te),
         "reussite": sum(1 for x in te if x["gagne"]) / len(te),
         "hasard": math.log(3), "calibration": cal,
         "ecart_calibration": ece_n / ece_d if ece_d else None,
         "n_avec_cloture": sum(1 for x in lignes if x["a_cloture"]), "lignes": lignes}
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
        p.append(f"{fort} est nettement au-dessus : environ {abs(ecart):.1f} but(s) d'écart attendu.")
    elif abs(ecart) >= 1.0:
        p.append(f"{fort} a un avantage net ({abs(ecart):.1f} but).")
    elif abs(ecart) >= 0.4:
        p.append(f"Léger avantage pour {fort}, rien de décisif.")
    else:
        p.append("Les deux équipes se valent : match ouvert.")
    mv = a.get("mouvement")
    if mv and a.get("signal") not in ("calme", "aucun"):
        p.append(f"Le marché a bougé de {100*mv['max']:.0f} % {mv['sens']} "
                 f"{_nom_issue(mv['issue'], dom, ext)} : une information est arrivée.")
    if a.get("diverge"):
        p.append(f"Modèle et marché en désaccord ({100*a['max_desaccord']:.0f} points) : "
                 f"le marché en sait probablement plus.")
    pd, pe = a.get("progression_dom"), a.get("progression_ext")
    if pd and pd["classe"] != "flat":
        p.append(f"{dom} est {pd['tendance']}.")
    if pe and pe["classe"] != "flat":
        p.append(f"{ext} est {pe['tendance']}.")
    fav = {"1": dom, "N": "aucun (match équilibré)", "2": ext}[a["favori"]]
    p.append(f"Favori : {fav} à {100*a['confiance']:.0f} %.")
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
                f"marché seul et les cotes prises battent la clôture. Mesure sur échantillon, pas une garantie.")
    if bat_cloture:
        return (f"Sur {v['n_test']} matchs récents, la combinaison fait mieux que le marché seul, mais les "
                f"cotes prises ne battent pas la clôture de façon démontrable. Avantage partiel.")
    if bat_hasard:
        return (f"Sur {v['n_test']} matchs récents, le modèle se trompe moins que le hasard mais pas moins "
                f"que le bookmaker. Il décrit bien les matchs, il ne les prédit pas mieux que le marché.")
    return (f"Sur {v['n_test']} matchs récents, le modèle ne fait pas mieux que le bookmaker. Résultat le "
            f"plus courant : information utile pour ne pas parier sur une fausse confiance.")


def phrase_calibration(cal, ecart) -> str:
    if not cal:
        return "Pas assez de matchs pour juger si le modèle dit vrai."
    if ecart is None:
        return "Calibration non calculable."
    if ecart < 0.05:
        return f"Le modèle dit à peu près vrai (écart moyen {100*ecart:.0f} points)."
    if ecart < 0.10:
        return f"Le modèle est honnête mais un peu trop sûr de lui (écart {100*ecart:.0f} points)."
    return (f"Le modèle annonce des probabilités trop tranchées (écart {100*ecart:.0f} points). "
            f"À lire comme des tendances, pas des certitudes.")


def phrase_trading(ops) -> str:
    if not ops:
        return "Aucun signal trading : modèle et marché alignés."
    backs = [o for o in ops if o["type"] == "BACK"]
    lays = [o for o in ops if o["type"] == "LAY"]
    p = []
    if backs:
        p.append(f"{len(backs)} signal(s) BACK ({', '.join(o['issue'] for o in backs)}).")
    if lays:
        p.append(f"{len(lays)} signal(s) LAY ({', '.join(o['issue'] for o in lays)}).")
    p.append("Signaux, pas recommandations : un désaccord peut venir du modèle qui ignore une information.")
    return " ".join(p)


# ═══════════════════════════════════════ VÉRIFICATIONS ═══════════════════════════════════════

def verifications() -> List[Dict]:
    R = []
    def add(nom, ok, detail=""):
        R.append({"test": nom, "ok": bool(ok), "detail": str(detail)})

    c = {"1": 2.00, "N": 3.50, "2": 4.00}
    for m in METHODES:
        d = demarger(c, m)
        add(f"Démarginalisation {m} : somme 100 %", abs(sum(d["p"].values()) - 1) < 1e-6)
    d = demarger(c, "shin")
    add("Commission détectée à 3,6 %", abs(d["commission"] - (0.5 + 1/3.5 + 0.25 - 1)) < 1e-9)
    o = demarger({"1": 2.2, "N": 3.4, "2": 3.3}, "shin")["p"]
    cl = demarger({"1": 1.9, "N": 3.6, "2": 4.2}, "shin")["p"]
    mv = mouvement(o, cl)
    add("Mouvement orienté vers la cote raccourcie", mv and mv["drift"]["1"] > 0)
    f = fusionner({"1": .6, "N": .25, "2": .15}, {"1": .45, "N": .3, "2": .25}, 0.8)
    add("Fusion somme 100 %", abs(sum(f.values()) - 1) < 1e-9)
    add("CLV positif si cote prise meilleure", clv(2.2, 2.0) > 0)
    add("Kelly nul sans valeur", kelly_fraction(0.45, 2.0) == 0)
    add("Variance produit exacte", abs(variance_produit([10, 10]) - (1.1*1.1 - 1)) < 1e-12)

    M = ModeleButs()
    for i in range(12):
        M.enregistrer("A", "B", 2, 1, f"2026-01-{i+1:02d}")
        M.enregistrer("B", "A", 1, 2, f"2026-01-{i+1:02d}")
    P = M.predire("A", "B")
    add("Modèle : chances somment à 100 %", P and abs(sum(P["chances"].values()) - 1) < 1e-9)
    add("Modèle : clés du contrat", P and all(k in P for k in ("chances","ecart","buts_dom","buts_ext","plus_2_5")))
    add("Historique insuffisant refusé", ModeleButs().predire("X", "Y") is None)

    # Progression
    h_up = [(3, 0)] * 5 + [(0, 2)] * 5
    pr = progression_equipe(h_up, 5)
    add("Progression : détecte une remontée", pr and pr["tendance"] == "en progression",
        pr["delta_pts"] if pr else "None")
    h_dn = [(0, 2)] * 5 + [(3, 0)] * 5
    pr2 = progression_equipe(h_dn, 5)
    add("Progression : détecte un recul", pr2 and pr2["tendance"] == "en recul")
    add("Progression : historique court refusé", progression_equipe([(1, 1)] * 3) is None)

    # Cartons
    sd = {"yellow_par_match": 2.5, "red_par_match": 0.2, "played": 20, "yellow": 50, "red": 4}
    se = {"yellow_par_match": 2.3, "red_par_match": 0.15, "played": 20, "yellow": 46, "red": 3}
    rc = risque_cartons(sd, se)
    add("Cartons : score élevé pour équipes nerveuses", rc and rc["niveau"] == "élevé",
        rc["score"] if rc else "None")
    sd2 = {"yellow_par_match": 1.0, "red_par_match": 0.0, "played": 20, "yellow": 20, "red": 0}
    se2 = {"yellow_par_match": 0.9, "red_par_match": 0.0, "played": 20, "yellow": 18, "red": 0}
    rc2 = risque_cartons(sd2, se2)
    add("Cartons : score faible pour équipes calmes", rc2 and rc2["niveau"] == "faible",
        rc2["score"] if rc2 else "None")
    add("Cartons : données absentes refusées", risque_cartons(None, None) is None)

    # Profils
    s_off = {"formation": "4-3-3", "gf_avg": 2.2, "ga_avg": 1.0, "clean_sheets": 6, "played": 20}
    s_def = {"formation": "5-4-1", "gf_avg": 0.8, "ga_avg": 1.4, "clean_sheets": 5, "played": 20}
    po, pd_ = profil_structural(s_off), profil_structural(s_def)
    add("Profil : 4-3-3 ratio fort = offensif", po and po["profil"] == "offensif", po["profil"] if po else "")
    add("Profil : 5-4-1 ratio faible = bloc bas", pd_ and pd_["profil"] == "bloc bas", pd_["profil"] if pd_ else "")
    sc = scenario_match(po, pd_)
    add("Scénario : offensif vs bloc bas = transitions", sc and sc["titre"] == "Match de transitions",
        sc["titre"] if sc else "")
    add("Profil : stats absentes refusées", profil_structural(None) is None)

    add("Erreur du hasard = ln(3)", abs(log_loss(1/3) - math.log(3)) < 1e-12)
    return R