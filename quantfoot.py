"""
QuantFoot — moteur d'analyse et de lecture de marché.

Quatre rôles, dans cet ordre :

1. MODÈLE DE BUTS
   Chaque équipe a une force d'attaque (buts marqués par match) et une force
   de défense (buts encaissés par match), estimées sur ses matchs récents et
   rapprochées de la moyenne du championnat quand elle a peu de matchs.
   De ces forces on déduit les buts attendus de chaque côté, puis les chances
   de victoire, de nul et de défaite.

2. LECTURE DU MARCHÉ
   Une cote contient la commission du bookmaker : on la retire avant de
   comparer quoi que ce soit. Puis on regarde le mouvement entre l'ouverture
   et la clôture. Ce mouvement signale qu'une information est arrivée
   (absence, composition, méforme) — information que le modèle de buts
   ne peut pas voir.

3. FUSION
   Le marché est un capteur plus riche que le modèle : il voit les
   compositions et les blessures. On combine donc les deux en donnant
   un poids fort au marché. Quand ils divergent fortement, ce n'est pas
   une occasion : c'est le signe que le modèle ignore quelque chose.

4. VÉRIFICATION
   On rejoue toute une saison match par match. À chaque match, le modèle
   ne connaît que les matchs joués AVANT lui. Puis on compare quatre
   estimateurs sur les mêmes rencontres : le modèle, l'ouverture, la
   clôture, et la fusion. La clôture est le juge, car c'est le marché
   après absorption de toute l'information.

Le module produit aussi des PHRASES en français (fonctions phrase_*),
pour que l'interface n'ait jamais à afficher de nombres bruts.

Aucune recommandation de mise. Aucune performance annoncée sans mesure.
"""
from __future__ import annotations

import io
import json
import math
import time
import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import requests

try:
    import pandas as pd
except ImportError:
    pd = None

BASE = Path(__file__).resolve().parent
CACHE = BASE / "cache"
for _d in (CACHE,):
    _d.mkdir(parents=True, exist_ok=True)

ISSUES = ("1", "N", "2")
MAX_BUTS = 14
MASSE_MIN = 0.999
MOYENNE_LIGUE = 1.35
AVANTAGE_TERRAIN = 1.12
PRUDENCE = 6.0
MIN_MATCHS_EQUIPE = 3

LIGUES_API = {
    39: "Angleterre — Premier League",
    140: "Espagne — Liga",
    135: "Italie — Serie A",
    78: "Allemagne — Bundesliga",
    61: "France — Ligue 1",
}

# Football-Data.co.uk : scores + cotes d'ouverture + cotes de clôture, gratuits.
LIGUES_HISTORIQUE = {
    "E0": "Angleterre — Premier League",
    "E1": "Angleterre — Championship",
    "SP1": "Espagne — Liga",
    "I1": "Italie — Serie A",
    "D1": "Allemagne — Bundesliga",
    "F1": "France — Ligue 1",
    "N1": "Pays-Bas — Eredivisie",
    "P1": "Portugal — Primeira Liga",
}

METHODES_MARGE = {
    "shin": "Shin — suppose qu'une partie des parieurs sont informés ; corrige le biais favori/outsider",
    "proportionnelle": "Proportionnelle — retire la marge au prorata de chaque cote",
    "egale": "Égale — retire la même quantité à chaque issue",
}

NIVEAUX_EXIGENCE = {
    1: {"mouvement": 0.025, "desaccord": 0.05, "nom": "très souple"},
    2: {"mouvement": 0.04, "desaccord": 0.075, "nom": "souple"},
    3: {"mouvement": 0.06, "desaccord": 0.10, "nom": "moyen"},
    4: {"mouvement": 0.09, "desaccord": 0.15, "nom": "exigeant"},
    5: {"mouvement": 0.13, "desaccord": 0.22, "nom": "très exigeant"},
}


class Erreur(Exception):
    pass


# ══════════════════════════════════════════════════════════════
# CALCULS DE BASE
# ══════════════════════════════════════════════════════════════

def _poisson(k: int, lam: float) -> float:
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return math.exp(k * math.log(lam) - lam - math.lgamma(k + 1))


def _binomiale_negative(k: int, alpha: float, beta: float) -> float:
    """Mélange Gamma-Poisson : la predictive quand la moyenne est incertaine.
    E = alpha/beta ; Var = alpha/beta + alpha/beta² (le second terme est le doute)."""
    if alpha <= 0 or beta <= 0 or k < 0:
        return 0.0
    return math.exp(math.lgamma(alpha + k) - math.lgamma(alpha) - math.lgamma(k + 1)
                    + alpha * math.log(beta / (beta + 1.0))
                    + k * math.log(1.0 / (beta + 1.0)))


def _variance_produit(alphas: List[float]) -> float:
    """Pour des grandeurs Gamma indépendantes : Var(produit)/E(produit)² = produit(1+1/alpha) - 1."""
    r = 1.0
    for a in alphas:
        if a <= 0:
            raise Erreur("paramètre de régularisation invalide")
        r *= 1.0 + 1.0 / a
    return r - 1.0


def _erreur(prob: float) -> float:
    return -math.log(max(1e-12, min(1.0, prob)))


# ══════════════════════════════════════════════════════════════
# RETIRER LA COMMISSION DU BOOKMAKER
# ══════════════════════════════════════════════════════════════

def retirer_marge(cotes: Dict[str, float], methode: str = "shin") -> Dict:
    """
    Trois cotes 2.00 / 3.50 / 4.00 donnent 50 + 28,6 + 25 = 103,6 %.
    Les 3,6 % en trop sont la commission. Cette fonction la retire pour
    obtenir de vraies probabilités comparables.

    Retourne {"p": {...}, "commission": 0.036, "inities": 0.02, "methode": ...}
    """
    if not cotes or any(o not in cotes for o in ISSUES):
        raise Erreur("cotes incomplètes")
    inverses = []
    for o in ISSUES:
        c = float(cotes[o])
        if not math.isfinite(c) or c <= 1.0:
            raise Erreur(f"cote invalide pour {o}")
        inverses.append(1.0 / c)
    total = sum(inverses)
    if total <= 1.0001:
        return {"p": {o: inverses[i] / total for i, o in enumerate(ISSUES)},
                "commission": 0.0, "inities": 0.0, "methode": methode}

    z = 0.0
    if methode == "proportionnelle":
        p = [v / total for v in inverses]
    elif methode == "egale":
        d = (total - 1.0) / len(inverses)
        p = [max(1e-6, v - d) for v in inverses]
    else:  # shin
        def f(zz):
            return [(math.sqrt(zz * zz + 4 * (1 - zz) * v * v / total) - zz) / (2 * (1 - zz))
                    for v in inverses]
        def somme(zz):
            return sum(f(zz))
        lo, hi = 0.0, 0.45
        if somme(hi) <= 1.0:
            for _ in range(80):
                m = (lo + hi) / 2.0
                if somme(m) > 1.0:
                    lo = m
                else:
                    hi = m
            z = (lo + hi) / 2.0
            p = f(z)
        else:
            p = [v / total for v in inverses]
            methode = "proportionnelle (repli)"
    t = sum(p) or 1.0
    return {"p": {o: p[i] / t for i, o in enumerate(ISSUES)},
            "commission": total - 1.0, "inities": z, "methode": methode}


def mouvement(ouverture: Dict[str, float], cloture: Dict[str, float]) -> Dict:
    """
    Comment le marché a changé d'avis entre l'ouverture et la clôture.
    Mesuré en logarithme : un passage de 20 % à 25 % et de 40 % à 50 %
    comptent pareil, car c'est le même changement relatif de conviction.
    """
    d = {o: math.log(max(cloture.get(o, 1e-9), 1e-9) / max(ouverture.get(o, 1e-9), 1e-9))
         for o in ISSUES}
    maxi = max(abs(v) for v in d.values())
    issue = max(d, key=lambda o: abs(d[o]))
    return {"par_issue": d, "ampleur": maxi, "issue": issue,
            "sens": "vers" if d[issue] > 0 else "contre"}


def fusionner(modele: Dict[str, float], marche: Dict[str, float], poids_marche: float) -> Dict[str, float]:
    """Mélange des deux avis : p = marché^w × modèle^(1-w), renormalisé."""
    w = max(0.0, min(1.0, float(poids_marche)))
    p = {o: (max(marche.get(o, 1e-9), 1e-9) ** w) * (max(modele.get(o, 1e-9), 1e-9) ** (1 - w))
         for o in ISSUES}
    t = sum(p.values()) or 1.0
    return {o: p[o] / t for o in ISSUES}


def qualite_cotes(cote_prise: float, cote_cloture: float) -> float:
    """Positif = la cote prise était meilleure que la clôture.
    Ce critère isole l'avantage du hasard du résultat : il se prononce vite."""
    if cote_prise <= 1.0 or cote_cloture <= 1.0:
        return 0.0
    return math.log(cote_prise / cote_cloture)


# ══════════════════════════════════════════════════════════════
# MODÈLE DE BUTS
# ══════════════════════════════════════════════════════════════

@dataclass
class Force:
    matchs: int = 0
    buts_marques: int = 0
    buts_pris: int = 0
    attaque: float = MOYENNE_LIGUE
    defense: float = MOYENNE_LIGUE
    forme: List[str] = field(default_factory=list)


class ModeleButs:
    """Estime les forces, puis les buts attendus d'un match."""

    def __init__(self, prudence=PRUDENCE, avantage_terrain=AVANTAGE_TERRAIN,
                 matchs_forme=12, tenir_compte_du_doute=True):
        self.prudence = float(prudence)
        self.avantage_terrain = float(avantage_terrain)
        self.matchs_forme = int(matchs_forme)
        self.doute = bool(tenir_compte_du_doute)
        self.historique: Dict[str, List] = {}
        self.moyenne = MOYENNE_LIGUE
        self._n = 0
        self._buts = 0

    def enregistrer(self, dom: str, ext: str, buts_dom: int, buts_ext: int):
        self.historique.setdefault(dom, []).append((buts_dom, buts_ext))
        self.historique.setdefault(ext, []).append((buts_ext, buts_dom))
        self._n += 1
        self._buts += buts_dom + buts_ext
        if self._n >= 10:
            self.moyenne = max(0.4, self._buts / (2.0 * self._n))

    def force(self, equipe: str) -> Force:
        l = self.historique.get(equipe, [])[-self.matchs_forme:]
        n = len(l)
        bm = sum(x for x, _ in l)
        bp = sum(y for _, y in l)
        k = self.prudence
        f = Force(matchs=n, buts_marques=bm, buts_pris=bp,
                  attaque=(self.moyenne * k + bm) / (k + n),
                  defense=(self.moyenne * k + bp) / (k + n))
        f.forme = ["V" if x > y else ("N" if x == y else "D") for x, y in l[-5:]]
        return f

    def buts_attendus(self, dom: str, ext: str) -> Optional[Dict]:
        fh, fa = self.force(dom), self.force(ext)
        if fh.matchs < MIN_MATCHS_EQUIPE or fa.matchs < MIN_MATCHS_EQUIPE:
            return None
        lh = fh.attaque * fa.defense / self.moyenne * self.avantage_terrain
        le = fa.attaque * fh.defense / self.moyenne
        if not (0 < lh < 12 and 0 < le < 12):
            return None

        if self.doute:
            vh = _variance_produit([self.moyenne * self.prudence + fh.buts_marques,
                                    self.moyenne * self.prudence + fa.buts_pris])
            ve = _variance_produit([self.moyenne * self.prudence + fa.buts_marques,
                                    self.moyenne * self.prudence + fh.buts_pris])
            gh = [_binomiale_negative(i, 1 / vh, (1 / vh) / lh) for i in range(MAX_BUTS + 1)]
            ge = [_binomiale_negative(j, 1 / ve, (1 / ve) / le) for j in range(MAX_BUTS + 1)]
        else:
            vh = ve = 0.0
            gh = [_poisson(i, lh) for i in range(MAX_BUTS + 1)]
            ge = [_poisson(j, le) for j in range(MAX_BUTS + 1)]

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
        return {"p": {"1": p1 / masse, "N": pn / masse, "2": p2 / masse},
                "plus_de_2_5": plus / masse,
                "buts_dom": lh, "buts_ext": le,
                "ecart": lh - le, "masse": masse}


# ══════════════════════════════════════════════════════════════
# SOURCES DE DONNÉES
# ══════════════════════════════════════════════════════════════

class ApiFootball:
    BASE = "https://v3.football.api-sports.io"

    def __init__(self, cle: str):
        self.cle = (cle or "").strip()
        self.s = requests.Session()
        if self.cle:
            self.s.headers.update({"x-apisports-key": self.cle})
        self.restantes = None

    def _get(self, ep, pr=None, ttl=3600):
        if not self.cle:
            raise Erreur("Clé API-Football absente.")
        pr = pr or {}
        p = CACHE / (hashlib.sha256((ep + json.dumps(pr, sort_keys=True)).encode()).hexdigest()[:32] + ".json")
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
                    raise Erreur(f"Connexion impossible : {e}")
                time.sleep(2 ** k)
                continue
            if r.status_code == 429:
                if k == 2:
                    raise Erreur("Quota API atteint, réessaie dans une minute.")
                time.sleep(2 ** k + 1)
                continue
            if r.status_code >= 400:
                raise Erreur(f"Erreur API {r.status_code}")
            break
        if r is None:
            raise Erreur("Aucune réponse de l'API.")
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
            raise Erreur(f"API : {d['errors']}")
        try:
            p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
        return d

    def saison(self, ligue, annee):
        return self._get("fixtures", {"league": ligue, "season": annee}, 86400).get("response", []) or []

    def jour(self, date):
        return self._get("fixtures", {"date": date, "timezone": "Africa/Abidjan"}, 300).get("response", []) or []

    def cotes(self, fixture_id):
        return self._get("odds", {"fixture": fixture_id}, 3600).get("response", []) or []


def cotes_de(brut) -> Optional[Dict[str, float]]:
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


def charger_saison_historique(code: str, saison: str) -> List[Dict]:
    """
    Télécharge un CSV Football-Data : scores + cotes ouverture + cotes clôture.
    C'est ce qui rend la vérification immédiate au lieu d'attendre des semaines.
    saison : '2425' pour 2024-2025, ou '2024' (converti automatiquement).
    """
    if pd is None:
        raise Erreur("pandas est requis : pip install pandas")
    s = str(saison).strip()
    if len(s) == 4 and s.isdigit():
        a = int(s)
        s = f"{a % 100:02d}{(a + 1) % 100:02d}"
    url = f"https://www.football-data.co.uk/mmz4281/{s}/{code}.csv"
    cache = CACHE / f"fd_{code}_{s}.csv"
    txt = None
    if cache.exists() and time.time() - cache.stat().st_mtime < 86400:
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
    besoin = ["Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG"]
    df = df.dropna(subset=[c for c in besoin if c in df.columns])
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

    clot = None
    for a, b, c in (("B365CH", "B365CD", "B365CA"), ("AvgCH", "AvgCD", "AvgCA"),
                    ("PSCH", "PSCD", "PSCA"), ("MaxCH", "MaxCD", "MaxCA")):
        if all(k in df.columns for k in (a, b, c)):
            clot = (a, b, c)
            break
    ouv = None
    for a, b, c in (("B365H", "B365D", "B365A"), ("AvgH", "AvgD", "AvgA"),
                    ("PSH", "PSD", "PSA"), ("MaxH", "MaxD", "MaxA"), ("BbMxH", "BbMxD", "BbMxA")):
        if all(k in df.columns for k in (a, b, c)):
            ouv = (a, b, c)
            break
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


def matchs_depuis_api(fx) -> List[Dict]:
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


# ══════════════════════════════════════════════════════════════
# LECTURE D'UN MATCH
# ══════════════════════════════════════════════════════════════

def lire_match(modele: ModeleButs, dom: str, ext: str,
               ouverture=None, cloture=None,
               methode="shin", poids_marche=0.80, exigence=3) -> Dict:
    """Produit tout ce qu'il faut pour comprendre un match, en une seule structure."""
    niv = NIVEAUX_EXIGENCE.get(int(exigence), NIVEAUX_EXIGENCE[3])
    P = modele.buts_attendus(dom, ext)
    out = {"dom": dom, "ext": ext, "modele": P, "ouverture": None, "cloture": None,
           "mouvement": None, "fusion": None, "desaccord": None,
           "signal": "aucun", "diverge": False, "affiche": None,
           "confiance": None, "favori": None, "ecart_buts": None}
    if P is None:
        out["motif"] = "historique insuffisant pour au moins une équipe"
        return out

    O = retirer_marge(ouverture, methode) if ouverture else None
    C = retirer_marge(cloture, methode) if cloture else None
    out["ouverture"], out["cloture"] = O, C

    if O and C:
        mv = mouvement(O["p"], C["p"])
        out["mouvement"] = mv
        out["signal"] = ("fort" if mv["ampleur"] >= niv["mouvement"] * 1.6
                         else "net" if mv["ampleur"] >= niv["mouvement"] else "calme")
        fu = fusionner(P["p"], C["p"], poids_marche)
        out["fusion"] = fu
        res = {o: P["p"][o] - C["p"][o] for o in ISSUES}
        out["desaccord"] = res
        out["max_desaccord"] = max(abs(v) for v in res.values())
        out["diverge"] = out["max_desaccord"] >= niv["desaccord"]
    elif C:
        out["fusion"] = fusionner(P["p"], C["p"], poids_marche)

    choix = out["fusion"] or P["p"]
    out["affiche"] = choix
    out["confiance"] = max(choix.values())
    out["favori"] = max(choix, key=choix.get)
    out["ecart_buts"] = P["ecart"]
    return out


# ══════════════════════════════════════════════════════════════
# VÉRIFICATION SUR UNE SAISON (sans triche)
# ══════════════════════════════════════════════════════════════

def verifier(matchs: List[Dict], methode="shin", poids_marche=0.80,
             prudence=PRUDENCE, avantage=AVANTAGE_TERRAIN, matchs_forme=12,
             doute=True, part_reglage=0.6, progression=None) -> Dict:
    """
    Rejoue la saison match par match. Avant chaque match, le modèle ne connaît
    que les matchs déjà joués. Puis comparaison de quatre estimateurs.
    """
    avec = [m for m in matchs if m.get("ouverture")]
    if len(avec) < 40:
        return {"ok": False, "n": len(avec),
                "phrase": f"Il faut au moins 40 matchs avec cotes pour conclure. Il y en a {len(avec)}."}

    M = ModeleButs(prudence, avantage, matchs_forme, doute)
    lignes = []
    for i, m in enumerate(avec):
        if progression and i % 25 == 0:
            progression(i + 1, len(avec))
        a = lire_match(M, m["dom"], m["ext"], m["ouverture"], m["cloture"],
                       methode, poids_marche)
        if a["modele"] and a["cloture"]:
            res = "1" if m["bd"] > m["be"] else ("N" if m["bd"] == m["be"] else "2")
            pm, po, pc = a["modele"]["p"], a["ouverture"]["p"], a["cloture"]["p"]
            pf = a["fusion"] or pm
            choix = max(pf, key=pf.get)
            lignes.append({
                "date": m["date"], "dom": m["dom"], "ext": m["ext"],
                "score": f"{m['bd']}-{m['be']}", "resultat": res,
                "e_modele": _erreur(pm[res]), "e_ouverture": _erreur(po[res]),
                "e_cloture": _erreur(pc[res]), "e_fusion": _erreur(pf[res]),
                "qc": qualite_cotes(m["ouverture"][choix], m["cloture"][choix]),
                "choix": choix, "gagne": choix == res, "p_choix": pf[choix],
                "mouvement": a["mouvement"]["ampleur"] if a["mouvement"] else 0.0,
                "a_cloture": m.get("a_cloture", False),
            })
        M.enregistrer(m["dom"], m["ext"], m["bd"], m["be"])

    if len(lignes) < 30:
        return {"ok": False, "n": len(lignes),
                "phrase": f"Seulement {len(lignes)} matchs évaluables. Il en faut 30."}

    cut = int(len(lignes) * part_reglage)
    tr, te = lignes[:cut], lignes[cut:]
    if len(te) < 15:
        return {"ok": False, "n": len(lignes), "phrase": "Fenêtre d'évaluation trop petite."}

    def moyenne(arr, cle):
        return sum(x[cle] for x in arr) / len(arr)

    def compare(arr, a, b):
        d = [x[a] - x[b] for x in arr]
        m = sum(d) / len(d)
        var = sum((x - m) ** 2 for x in d) / max(1, len(d) - 1)
        se = math.sqrt(var) / math.sqrt(len(d))
        return {"diff": m, "se": se, "n": len(d), "etabli": bool(m < 0 and abs(m) > 2 * se)}

    def qc_stat(arr):
        v = [x["qc"] for x in arr]
        m = sum(v) / len(v)
        var = sum((x - m) ** 2 for x in v) / max(1, len(v) - 1)
        se = math.sqrt(var) / math.sqrt(len(v))
        return {"moyenne": m, "se": se, "n": len(v), "positif": bool(m > 0 and m > 2 * se)}

    # Calibration : quand la fusion annonce X %, a-t-elle raison X % du temps ?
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
        cal.append({"tranche": f"{b*10} à {b*10+10} %", "n": n,
                    "annonce": pred, "observe": obs, "ecart": obs - pred,
                    "fiable": n >= 15})
        ece_n += n * abs(obs - pred)
        ece_d += n

    avec_info = [x for x in lignes if x["mouvement"] >= NIVEAUX_EXIGENCE[3]["mouvement"]]
    sans_info = [x for x in lignes if x["mouvement"] < NIVEAUX_EXIGENCE[3]["mouvement"]]

    r = {
        "ok": True, "n": len(lignes), "n_reglage": len(tr), "n_test": len(te),
        "debut": lignes[0]["date"], "fin": lignes[-1]["date"],
        "test": {"modele": moyenne(te, "e_modele"), "ouverture": moyenne(te, "e_ouverture"),
                 "cloture": moyenne(te, "e_cloture"), "fusion": moyenne(te, "e_fusion")},
        "modele_vs_cloture": compare(te, "e_modele", "e_cloture"),
        "fusion_vs_cloture": compare(te, "e_fusion", "e_cloture"),
        "modele_vs_ouverture": compare(te, "e_modele", "e_ouverture"),
        "qualite_cotes": qc_stat(te),
        "reussite": sum(1 for x in te if x["gagne"]) / len(te),
        "hasard": math.log(3),
        "calibration": cal,
        "ecart_calibration": ece_n / ece_d if ece_d else None,
        "mouvement_avec_info": (sum(x["mouvement"] for x in avec_info) / len(avec_info)) if avec_info else None,
        "mouvement_sans_info": (sum(x["mouvement"] for x in sans_info) / len(sans_info)) if sans_info else None,
        "n_avec_cloture": sum(1 for x in lignes if x["a_cloture"]),
        "lignes": lignes,
    }
    r["phrase"] = phrase_verification(r)
    return r


# ══════════════════════════════════════════════════════════════
# PHRASES EN FRANÇAIS — le moteur traduit, l'interface affiche
# ══════════════════════════════════════════════════════════════

def _nom_issue(o, dom, ext):
    return {"1": dom, "N": "le match nul", "2": ext}[o]


def phrase_match(dom, ext, a) -> str:
    """Une phrase qui raconte le match, sans jargon."""
    if a.get("modele") is None:
        return f"Pas assez de matchs joués pour comparer {dom} et {ext}."
    p = []
    ecart = a["ecart_buts"]
    fort = dom if ecart >= 0 else ext
    faible = ext if ecart >= 0 else dom
    if abs(ecart) >= 1.8:
        p.append(f"{fort} est nettement au-dessus : on attend environ {abs(ecart):.1f} buts de plus de son côté.")
    elif abs(ecart) >= 1.0:
        p.append(f"{fort} a un avantage net, d'environ {abs(ecart):.1f} but.")
    elif abs(ecart) >= 0.4:
        p.append(f"Léger avantage pour {fort}, rien de décisif.")
    else:
        p.append("Les deux équipes se valent : match ouvert.")
    mv = a.get("mouvement")
    if mv and a["signal"] != "calme":
        p.append(f"Le marché a bougé de {100*mv['ampleur']:.0f} % {mv['sens']} "
                 f"{_nom_issue(mv['issue'], dom, ext)} : une information est arrivée "
                 f"que les buts passés ne contiennent pas.")
    if a.get("diverge"):
        p.append(f"Le modèle et le marché ne sont pas d'accord ({100*a['max_desaccord']:.0f} points) : "
                 f"le marché en sait probablement plus.")
    fav = a["favori"]
    p.append(f"Au total : {_nom_issue(fav, dom, ext)} est donné favori à {100*a['confiance']:.0f} %.")
    return " ".join(p)


def phrase_verification(v) -> str:
    """Une phrase qui dit si le modèle apporte quelque chose, ou non."""
    if not v.get("ok"):
        return v.get("phrase", "Vérification impossible.")
    t = v["test"]
    bat_hasard = t["fusion"] < v["hasard"]
    bat_cloture = v["fusion_vs_cloture"]["etabli"]
    qc = v["qualite_cotes"]
    if bat_cloture and qc["positif"]:
        return (f"Sur {v['n_test']} matchs récents, la combinaison modèle+marché fait mieux que "
                f"le marché seul, et les cotes qu'elle aurait prises étaient meilleures que la clôture. "
                f"C'est une mesure sur un échantillon, pas une garantie.")
    if bat_cloture:
        return (f"Sur {v['n_test']} matchs récents, la combinaison modèle+marché fait mieux que le marché "
                f"seul, mais les cotes prises ne battent pas la clôture de façon démontrable. "
                f"Avantage partiel, à confirmer.")
    if bat_hasard:
        return (f"Sur {v['n_test']} matchs récents, le modèle se trompe moins que le hasard, "
                f"mais pas moins que le bookmaker. Il décrit bien les matchs ; il ne les prédit pas "
                f"mieux que le marché.")
    return (f"Sur {v['n_test']} matchs récents, le modèle ne fait pas mieux que le bookmaker. "
            f"C'est le résultat le plus courant, et c'est une information utile : "
            f"elle évite de parier sur une fausse confiance.")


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
                f"(écart moyen {100*ecart:.0f} points entre ce qu'il annonce et ce qui arrive).")
    return (f"Le modèle annonce des probabilités trop tranchées : écart moyen de "
            f"{100*ecart:.0f} points entre l'annoncé et l'observé. Ses chiffres sont à lire "
            f"comme des tendances, pas comme des certitudes.")


# ══════════════════════════════════════════════════════════════
# VÉRIFICATIONS DU MOTEUR
# ══════════════════════════════════════════════════════════════

def verifications() -> List[Dict]:
    """Tests qui prouvent que le calcul est valide. Pas qu'il prédit bien."""
    R = []
    def add(nom, ok, detail=""):
        R.append({"vérification": nom, "réussie": bool(ok), "détail": str(detail)})

    c = {"1": 2.00, "N": 3.50, "2": 4.00}
    for m in METHODES_MARGE:
        d = retirer_marge(c, "shin" if m == "shin" else ("proportionnelle" if m.startswith("prop") else "egale"))
        add(f"Commission retirée ({m}) : les probabilités font 100 %",
            abs(sum(d["p"].values()) - 1) < 1e-6, f"{100*sum(d['p'].values()):.4f} %")
    d = retirer_marge(c, "shin")
    add("Commission détectée à 3,6 %", abs(d["commission"] - (1/2 + 1/3.5 + 1/4 - 1)) < 1e-9,
        f"{100*d['commission']:.3f} %")

    o = retirer_marge({"1": 2.20, "N": 3.40, "2": 3.30}, "shin")["p"]
    cl = retirer_marge({"1": 1.90, "N": 3.60, "2": 4.20}, "shin")["p"]
    mv = mouvement(o, cl)
    add("Mouvement orienté vers la cote raccourcie", mv["par_issue"]["1"] > 0, f"{mv['par_issue']['1']:.4f}")

    f = fusionner({"1": .6, "N": .25, "2": .15}, {"1": .45, "N": .3, "2": .25}, 0.8)
    add("Fusion : poids fort au marché", abs(f["1"] - .45) < abs(f["1"] - .6), f"{f['1']:.4f}")
    add("Fusion à 0 % de marché = modèle pur",
        abs(fusionner({"1": .6, "N": .25, "2": .15}, {"1": .45, "N": .3, "2": .25}, 0.0)["1"] - .6) < 1e-9)
    add("Fusion à 100 % de marché = marché pur",
        abs(fusionner({"1": .6, "N": .25, "2": .15}, {"1": .45, "N": .3, "2": .25}, 1.0)["1"] - .45) < 1e-9)

    add("Qualité de cote positive si cote prise meilleure", qualite_cotes(2.20, 2.00) > 0,
        f"{qualite_cotes(2.20, 2.00):.4f}")

    M = ModeleButs()
    for _ in range(30):
        M.enregistrer("A", "B", 2, 1)
        M.enregistrer("B", "A", 1, 2)
    P = M.buts_attendus("A", "B")
    add("Modèle : les trois chances font 100 %", P and abs(sum(P["p"].values()) - 1) < 1e-9)
    add("Modèle : le favori est le plus fort", P and P["p"]["1"] > P["p"]["2"])
    add("Modèle : historique insuffisant refusé", ModeleButs().buts_attendus("X", "Y") is None)

    add("Erreur du hasard = ln(3)", abs(_erreur(1/3) - math.log(3)) < 1e-12, f"{_erreur(1/3):.6f}")
    return R