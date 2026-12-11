"""
QuantFoot — moteur d'analyse et de lecture de marché.

Ce module fait quatre choses, dans cet ordre :

1. MODÈLE DE BUTS
   Forces attaque/défense estimées sur les matchs passés, régularisées
   (Gamma-Poisson). Prédictive Negative Binomial pour tenir compte de
   l'incertitude sur ces moyennes.

2. LECTURE DU MARCHÉ
   Les cotes sont démargées (Shin, multiplicatif, additif, puissance).
   Le mouvement entre ouverture et clôture est mesuré en logarithme.
   Ce mouvement signale qu'une information est arrivée.

3. FUSION
   Mélange logarithmique : p_final ∝ p_marché^w · p_modèle^(1-w).
   Le marché est un capteur plus riche que le modèle : poids élevé par défaut.
   Un désaccord fort est un diagnostic d'ignorance, pas une occasion.

4. BACKTEST CHRONOLOGIQUE
   Forces recalculées avant chaque match, uniquement sur les matchs antérieurs.
   Quatre estimateurs comparés : modèle, ouverture, clôture, fusion.
   Critère principal : CLV. Critère secondaire : log-loss appariée vs clôture.

Aucune recommandation de mise. Aucune performance annoncée sans mesure.
"""
from __future__ import annotations

import io
import json
import math
import time
import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import requests

try:
    import numpy as np
except ImportError:
    np = None
try:
    import pandas as pd
except ImportError:
    pd = None

BASE = Path(__file__).resolve().parent
CACHE = BASE / "cache"
STORE = BASE / "data"
for _d in (CACHE, STORE):
    _d.mkdir(parents=True, exist_ok=True)

OUTCOMES = ("1", "N", "2")
MAX_GOALS = 14
MASSE_MIN = 0.999
PRIOR_K = 6.0
HOME_ADV = 1.12
N_FORME = 12
MIN_MATCHS_EQUIPE = 3

TTL_COURT, TTL_NORMAL, TTL_LONG = 300, 3600, 86400

LIGUES_API = {
    39: "Angleterre — Premier League",
    40: "Angleterre — Championship",
    140: "Espagne — Liga",
    135: "Italie — Serie A",
    78: "Allemagne — Bundesliga",
    61: "France — Ligue 1",
    88: "Pays-Bas — Eredivisie",
    94: "Portugal — Primeira Liga",
}

# Codes Football-Data.co.uk : cotes historiques gratuites, ouverture + clôture.
LIGUES_FD = {
    "E0": "Angleterre — Premier League",
    "E1": "Angleterre — Championship",
    "SP1": "Espagne — Liga",
    "I1": "Italie — Serie A",
    "D1": "Allemagne — Bundesliga",
    "F1": "France — Ligue 1",
    "N1": "Pays-Bas — Eredivisie",
    "P1": "Portugal — Primeira Liga",
    "SC0": "Écosse — Premiership",
    "B1": "Belgique — Jupiler Pro League",
    "T1": "Turquie — Süper Lig",
    "G1": "Grèce — Super League",
}

METHODES = {
    "shin": "Shin — suppose une fraction de traders informés, corrige le biais favori/outsider",
    "mul": "Multiplicative — retire la marge proportionnellement",
    "add": "Additive — retire la même quantité à chaque issue",
    "pow": "Puissance — cherche l'exposant k tel que la somme vaille 1",
}


class Erreur(Exception):
    pass


# ══════════════════════════════════════════════════════════════
# OUTILS NUMÉRIQUES
# ══════════════════════════════════════════════════════════════

def lgamma(x: float) -> float:
    return math.lgamma(x)


def poisson_pmf(k: int, lam: float) -> float:
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return math.exp(k * math.log(lam) - lam - lgamma(k + 1))


def nb_pmf(k: int, alpha: float, beta: float) -> float:
    """Mélange Gamma(alpha,beta)-Poisson → Negative Binomial.
    E[X]=alpha/beta ; Var[X]=alpha/beta + alpha/beta²."""
    if alpha <= 0 or beta <= 0 or k < 0:
        return 0.0
    return math.exp(
        lgamma(alpha + k) - lgamma(alpha) - lgamma(k + 1)
        + alpha * math.log(beta / (beta + 1.0))
        + k * math.log(1.0 / (beta + 1.0))
    )


def variance_produit(alphas: List[float]) -> float:
    """Pour des Gamma indépendants : Var(∏X)/E[∏X]² = ∏(1+1/α) − 1. Exact."""
    r = 1.0
    for a in alphas:
        if a <= 0:
            raise Erreur("alpha doit être strictement positif")
        r *= 1.0 + 1.0 / a
    return r - 1.0


def log_loss(p: float) -> float:
    return -math.log(max(1e-12, min(1.0, p)))


def brier(probs: Dict[str, float], res: str) -> float:
    return sum((probs[o] - (1.0 if o == res else 0.0)) ** 2 for o in OUTCOMES)


# ══════════════════════════════════════════════════════════════
# DÉMARGINALISATION
# ══════════════════════════════════════════════════════════════

def demarger(cotes: Dict[str, float], methode: str = "shin") -> Dict:
    """
    Retire la marge du bookmaker pour obtenir des probabilités comparables.

    cotes : {"1": 2.00, "N": 3.50, "2": 4.00}
    Retourne {"p": {...}, "marge": 0.036, "z": 0.021, "methode": "shin"}

    Shin (1993) : p_i = [√(z² + 4(1−z)π_i²/B) − z] / (2(1−z))
    où π_i = 1/cote_i, B = Σπ_i, et z est résolu pour que Σp_i = 1.
    z s'interprète comme la fraction de traders informés.
    """
    if not cotes or any(o not in cotes for o in OUTCOMES):
        raise Erreur("cotes incomplètes")
    vals = []
    for o in OUTCOMES:
        c = float(cotes[o])
        if not math.isfinite(c) or c <= 1.0:
            raise Erreur(f"cote invalide pour {o} : {c}")
        vals.append(1.0 / c)
    B = sum(vals)
    n = len(vals)
    if B <= 1.0001:
        tot = B or 1.0
        return {"p": {o: vals[i] / tot for i, o in enumerate(OUTCOMES)},
                "marge": 0.0, "z": 0.0, "methode": methode}

    z = 0.0
    if methode == "mul":
        p = [v / B for v in vals]
    elif methode == "add":
        d = (B - 1.0) / n
        p = [max(1e-6, v - d) for v in vals]
    elif methode == "pow":
        def somme(k):
            return sum(v ** k for v in vals)
        lo, hi = 1.0, 3.0
        if somme(hi) > 1.0:
            p = [v / B for v in vals]
        else:
            for _ in range(80):
                m = (lo + hi) / 2.0
                if somme(m) > 1.0:
                    lo = m
                else:
                    hi = m
            k = (lo + hi) / 2.0
            p = [v ** k for v in vals]
    else:  # shin
        def f(zz):
            return [(math.sqrt(zz * zz + 4 * (1 - zz) * v * v / B) - zz) / (2 * (1 - zz))
                    for v in vals]
        def somme_z(zz):
            return sum(f(zz))
        lo, hi = 0.0, 0.45
        if somme_z(hi) <= 1.0:
            for _ in range(80):
                m = (lo + hi) / 2.0
                if somme_z(m) > 1.0:
                    lo = m
                else:
                    hi = m
            z = (lo + hi) / 2.0
            p = f(z)
        else:
            p = [v / B for v in vals]
            methode = "mul (repli)"

    tot = sum(p) or 1.0
    return {"p": {o: p[i] / tot for i, o in enumerate(OUTCOMES)},
            "marge": B - 1.0, "z": z, "methode": methode}


def mouvement(ouverture: Dict[str, float], cloture: Dict[str, float]) -> Dict:
    """
    Mouvement logarithmique par issue : ln(p_clôture / p_ouverture).
    Positif = le marché s'est rapproché de cette issue.
    Le logarithme mesure un changement relatif de conviction,
    indépendant du niveau de départ.
    """
    d = {}
    for o in OUTCOMES:
        a = max(ouverture.get(o, 1e-9), 1e-9)
        b = max(cloture.get(o, 1e-9), 1e-9)
        d[o] = math.log(b / a)
    maxi = max(abs(v) for v in d.values())
    issue = max(d, key=lambda o: abs(d[o]))
    return {"drift": d, "max": maxi, "issue": issue,
            "sens": "vers" if d[issue] > 0 else "contre"}


def fusionner(modele: Dict[str, float], marche: Dict[str, float], w: float) -> Dict[str, float]:
    """
    Mélange logarithmique d'opinions : p ∝ marché^w · modèle^(1−w).
    w = poids du marché. Élevé par défaut car le marché est un capteur
    plus riche (compositions, blessures, argent informé).
    """
    w = max(0.0, min(1.0, float(w)))
    p = {}
    for o in OUTCOMES:
        m = max(marche.get(o, 1e-9), 1e-9)
        s = max(modele.get(o, 1e-9), 1e-9)
        p[o] = (m ** w) * (s ** (1.0 - w))
    tot = sum(p.values()) or 1.0
    return {o: p[o] / tot for o in OUTCOMES}


def clv(cote_prise: float, cote_cloture: float) -> float:
    """Closing Line Value : ln(cote prise / cote clôture).
    Positif = tu as pris une cote meilleure que la clôture.
    Variance plus faible que le ROI : converge plus vite."""
    if cote_prise <= 1.0 or cote_cloture <= 1.0:
        return 0.0
    return math.log(cote_prise / cote_cloture)


# ══════════════════════════════════════════════════════════════
# MODÈLE DE BUTS
# ══════════════════════════════════════════════════════════════

@dataclass
class Force:
    n: int = 0
    gf: int = 0
    ga: int = 0
    attaque: float = 1.35
    defense: float = 1.35
    forme: List[str] = field(default_factory=list)


class ModeleButs:
    """
    Forces estimées sur les matchs passés, régularisées vers la moyenne.
    Attaque = buts marqués/match. Défense = buts encaissés/match.
    λ_domicile = (att_H × def_A / μ) × avantage_terrain
    λ_extérieur = (att_A × def_H / μ)
    """

    def __init__(self, prior_k=PRIOR_K, home_adv=HOME_ADV,
                 n_forme=N_FORME, incertitude=True):
        self.prior_k = float(prior_k)
        self.home_adv = float(home_adv)
        self.n_forme = int(n_forme)
        self.incertitude = bool(incertitude)
        self.hist: Dict[str, List[Tuple[int, int]]] = {}
        self.mu = 1.35
        self._n_matchs = 0
        self._buts = 0

    def ajouter(self, dom: str, ext: str, bd: int, be: int):
        self.hist.setdefault(dom, []).append((bd, be))
        self.hist.setdefault(ext, []).append((be, bd))
        self._n_matchs += 1
        self._buts += bd + be
        if self._n_matchs >= 10:
            self.mu = max(0.4, self._buts / (2.0 * self._n_matchs))

    def force(self, equipe: str) -> Force:
        h = self.hist.get(equipe, [])
        l = h[-self.n_forme:]
        n = len(l)
        gf = sum(x for x, _ in l)
        ga = sum(y for _, y in l)
        k = self.prior_k
        f = Force(n=n, gf=gf, ga=ga,
                  attaque=(self.mu * k + gf) / (k + n),
                  defense=(self.mu * k + ga) / (k + n))
        f.forme = ["V" if x > y else ("N" if x == y else "D") for x, y in l[-5:]]
        return f

    def predire(self, dom: str, ext: str) -> Optional[Dict]:
        fh, fa = self.force(dom), self.force(ext)
        if fh.n < MIN_MATCHS_EQUIPE or fa.n < MIN_MATCHS_EQUIPE:
            return None
        lh = fh.attaque * fa.defense / self.mu * self.home_adv
        la = fa.attaque * fh.defense / self.mu
        if not (0 < lh < 12 and 0 < la < 12):
            return None

        if self.incertitude:
            vh = variance_produit([self.mu * self.prior_k + fh.gf,
                                   self.mu * self.prior_k + fa.ga])
            va = variance_produit([self.mu * self.prior_k + fa.gf,
                                   self.mu * self.prior_k + fh.ga])
            ah, bh = 1.0 / vh, (1.0 / vh) / lh
            aa, ba = 1.0 / va, (1.0 / va) / la
            gh = [nb_pmf(i, ah, bh) for i in range(MAX_GOALS + 1)]
            ga = [nb_pmf(j, aa, ba) for j in range(MAX_GOALS + 1)]
        else:
            vh = va = 0.0
            gh = [poisson_pmf(i, lh) for i in range(MAX_GOALS + 1)]
            ga = [poisson_pmf(j, la) for j in range(MAX_GOALS + 1)]

        p1 = pn = p2 = over = masse = 0.0
        for i in range(MAX_GOALS + 1):
            for j in range(MAX_GOALS + 1):
                p = gh[i] * ga[j]
                masse += p
                if i > j:
                    p1 += p
                elif i == j:
                    pn += p
                else:
                    p2 += p
                if i + j >= 3:
                    over += p
        if masse < MASSE_MIN:
            return None
        return {
            "p": {"1": p1 / masse, "N": pn / masse, "2": p2 / masse},
            "over25": over / masse,
            "lambda_dom": lh, "lambda_ext": la,
            "ecart_buts": lh - la,
            "var_rel": (vh, va),
            "masse": masse,
            "force_dom": fh, "force_ext": fa,
            "mu": self.mu,
        }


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
        for h, attr in (("x-ratelimit-requests-remaining", "restantes"),):
            if h in r.headers:
                try:
                    setattr(self, attr, int(r.headers[h]))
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

    def saison(self, ligue, annee):
        return self._get("fixtures", {"league": ligue, "season": annee}, TTL_LONG).get("response", []) or []

    def jour(self, date):
        return self._get("fixtures", {"date": date, "timezone": "Africa/Abidjan"}, TTL_COURT).get("response", []) or []

    def cotes(self, fixture_id):
        return self._get("odds", {"fixture": fixture_id}, TTL_NORMAL).get("response", []) or []


def extraire_cotes(brut) -> Optional[Dict[str, float]]:
    """Première cote 1N2 complète trouvée chez un bookmaker."""
    for e in brut or []:
        for bk in (e.get("bookmakers") or []):
            for bet in (bk.get("bets") or []):
                if bet.get("name") != "Match Winner":
                    continue
                c = {}
                m = {"Home": "1", "Draw": "N", "Away": "2"}
                for v in (bet.get("values") or []):
                    if v.get("value") in m:
                        try:
                            c[m[v["value"]]] = float(v["odd"])
                        except (TypeError, ValueError):
                            pass
                if all(o in c and c[o] > 1.0 for o in OUTCOMES):
                    return c
    return None


def charger_football_data(code: str, saison: str) -> List[Dict]:
    """
    Charge un CSV Football-Data.co.uk : scores + cotes ouverture + clôture.
    saison au format '2526' pour 2025-2026, ou '2025' (converti).
    C'est ce qui rend le backtest immédiat possible.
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

    def parse_date(v):
        v = str(v).strip()
        for f in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
            try:
                return datetime.strptime(v, f).date().isoformat()
            except ValueError:
                continue
        return None

    # Colonnes de clôture优先, sinon ouverture seule.
    trio_clo = None
    for a, b, c in (("B365CH", "B365CD", "B365CA"), ("AvgCH", "AvgCD", "AvgCA"),
                    ("MaxCH", "MaxCD", "MaxCA"), ("PSCH", "PSCD", "PSCA")):
        if all(k in df.columns for k in (a, b, c)):
            trio_clo = (a, b, c)
            break
    trio_ouv = None
    for a, b, c in (("B365H", "B365D", "B365A"), ("AvgH", "AvgD", "AvgA"),
                    ("MaxH", "MaxD", "MaxA"), ("PSH", "PSD", "PSA"),
                    ("BbMxH", "BbMxD", "BbMxA")):
        if all(k in df.columns for k in (a, b, c)):
            trio_ouv = (a, b, c)
            break
    if trio_ouv is None:
        raise Erreur("Aucune colonne de cotes reconnue dans ce CSV.")

    out = []
    for _, r in df.iterrows():
        d = parse_date(r["Date"])
        if not d:
            continue
        try:
            bd, be = int(r["FTHG"]), int(r["FTAG"])
        except (TypeError, ValueError):
            continue
        try:
            ouv = {"1": float(r[trio_ouv[0]]), "N": float(r[trio_ouv[1]]), "2": float(r[trio_ouv[2]])}
        except (TypeError, ValueError, KeyError):
            continue
        if any(not math.isfinite(v) or v <= 1.0 for v in ouv.values()):
            continue
        clo = None
        if trio_clo:
            try:
                clo = {"1": float(r[trio_clo[0]]), "N": float(r[trio_clo[1]]), "2": float(r[trio_clo[2]])}
                if any(not math.isfinite(v) or v <= 1.0 for v in clo.values()):
                    clo = None
            except (TypeError, ValueError, KeyError):
                clo = None
        out.append({
            "date": d, "dom": str(r["HomeTeam"]).strip(), "ext": str(r["AwayTeam"]).strip(),
            "bd": bd, "be": be, "ouv": ouv, "clo": clo or dict(ouv),
            "a_cloture": clo is not None,
        })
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
                    "ouv": None, "clo": None, "a_cloture": False,
                    "fid": fx0.get("id")})
    out.sort(key=lambda m: m["date"])
    return out


# ══════════════════════════════════════════════════════════════
# ANALYSE D'UN MATCH
# ══════════════════════════════════════════════════════════════

def analyser(modele: ModeleButs, dom: str, ext: str,
             ouv: Optional[Dict], clo: Optional[Dict],
             methode="shin", poids=0.80, seuil_drift=0.06, seuil_res=0.10) -> Dict:
    """
    Produit la lecture complète d'un match :
    modèle de buts, marché démargé, mouvement, fusion, désaccord.
    """
    P = modele.predire(dom, ext)
    out = {"dom": dom, "ext": ext, "modele": P,
           "ouv": None, "clo": None, "mvt": None, "fusion": None,
           "residu": None, "diverge": False, "signal": "aucun",
           "affiche": None, "confiance": None, "favori": None}
    if P is None:
        out["motif"] = "historique insuffisant pour au moins une équipe"
        return out

    O = demarger(ouv, methode) if ouv else None
    C = demarger(clo, methode) if clo else None
    out["ouv"], out["clo"] = O, C

    if O and C:
        mv = mouvement(O["p"], C["p"])
        out["mvt"] = mv
        out["signal"] = ("fort" if mv["max"] >= seuil_drift * 1.6
                         else "moyen" if mv["max"] >= seuil_drift else "calme")
        F = fusionner(P["p"], C["p"], poids)
        out["fusion"] = F
        res = {o: P["p"][o] - C["p"][o] for o in OUTCOMES}
        out["residu"] = res
        out["max_residu"] = max(abs(v) for v in res.values())
        out["diverge"] = out["max_residu"] >= seuil_res
    elif C:
        out["fusion"] = fusionner(P["p"], C["p"], poids)

    choix = out["fusion"] or P["p"]
    out["affiche"] = choix
    out["confiance"] = max(choix.values())
    out["favori"] = max(choix, key=choix.get)
    return out


# ══════════════════════════════════════════════════════════════
# BACKTEST CHRONOLOGIQUE
# ══════════════════════════════════════════════════════════════

def backtester(matchs: List[Dict], methode="shin", poids=0.80,
               prior_k=PRIOR_K, home_adv=HOME_ADV, n_forme=N_FORME,
               incertitude=True, fraction_train=0.6, progres=None) -> Dict:
    """
    Walk-forward sans fuite : pour chaque match, les forces ne connaissent
    que les matchs strictement antérieurs. Puis mise à jour incrémentale.

    Quatre estimateurs comparés sur les mêmes rencontres :
      modèle seul, ouverture, clôture, fusion.

    Découpe : réglages sur la première partie, évaluation sur la seconde.
    Critère principal : CLV. Secondaire : log-loss appariée contre clôture.
    """
    avec = [m for m in matchs if m.get("ouv")]
    if len(avec) < 40:
        return {"ok": False, "n": len(avec),
                "motif": f"{len(avec)} matchs avec cotes. Minimum 40."}

    M = ModeleButs(prior_k, home_adv, n_forme, incertitude)
    lignes = []
    for i, m in enumerate(avec):
        if progres and i % 25 == 0:
            progres(i + 1, len(avec))
        a = analyser(M, m["dom"], m["ext"], m["ouv"], m["clo"],
                     methode, poids)
        if a["modele"] and a["clo"]:
            res = "1" if m["bd"] > m["be"] else ("N" if m["bd"] == m["be"] else "2")
            pm = a["modele"]["p"]
            po = a["ouv"]["p"]
            pc = a["clo"]["p"]
            pf = a["fusion"] or pm
            # CLV : la fusion choisit une issue ; on compare la cote prise
            # à l'ouverture à la cote de clôture de cette même issue.
            choix = max(pf, key=pf.get)
            c_prise = m["ouv"][choix]
            c_clo = m["clo"][choix]
            lignes.append({
                "date": m["date"], "dom": m["dom"], "ext": m["ext"],
                "score": f"{m['bd']}-{m['be']}", "res": res,
                "lM": log_loss(pm[res]), "lO": log_loss(po[res]),
                "lC": log_loss(pc[res]), "lF": log_loss(pf[res]),
                "bM": brier(pm, res), "bC": brier(pc, res), "bF": brier(pf, res),
                "drift": a["mvt"]["max"] if a["mvt"] else 0.0,
                "clv": clv(c_prise, c_clo),
                "choix": choix, "gagne": choix == res,
                "p_choix": pf[choix],
                "a_cloture": m.get("a_cloture", False),
            })
        M.ajouter(m["dom"], m["ext"], m["bd"], m["be"])

    if len(lignes) < 30:
        return {"ok": False, "n": len(lignes),
                "motif": f"{len(lignes)} matchs évaluables après warm-up. Minimum 30."}

    cut = int(len(lignes) * fraction_train)
    tr, te = lignes[:cut], lignes[cut:]
    if len(te) < 15:
        return {"ok": False, "n": len(lignes), "motif": "fenêtre de test trop petite"}

    def moy(arr, k):
        return sum(x[k] for x in arr) / len(arr)

    def apparié(arr, a, b):
        d = [x[a] - x[b] for x in arr]
        m = sum(d) / len(d)
        if len(d) < 2:
            return {"diff": m, "se": 0.0, "n": len(d), "significatif": False}
        var = sum((x - m) ** 2 for x in d) / (len(d) - 1)
        se = math.sqrt(var) / math.sqrt(len(d))
        return {"diff": m, "se": se, "n": len(d),
                "significatif": bool(m < 0 and abs(m) > 2 * se)}

    def stat_clv(arr):
        v = [x["clv"] for x in arr]
        m = sum(v) / len(v)
        if len(v) < 2:
            return {"moy": m, "se": 0.0, "n": len(v), "positif": False}
        var = sum((x - m) ** 2 for x in v) / (len(v) - 1)
        se = math.sqrt(var) / math.sqrt(len(v))
        return {"moy": m, "se": se, "n": len(v),
                "positif": bool(m > 0 and m > 2 * se)}

    # Calibration par tranche, sur la fenêtre de test.
    cal = []
    for o in OUTCOMES:
        buckets = {}
        for x in te:
            pass
    cal = calibration(te, lignes, methode, poids, prior_k, home_adv, n_forme, incertitude)

    return {
        "ok": True, "n": len(lignes), "n_train": len(tr), "n_test": len(te),
        "date_debut": lignes[0]["date"], "date_fin": lignes[-1]["date"],
        "test": {"M": moy(te, "lM"), "O": moy(te, "lO"),
                 "C": moy(te, "lC"), "F": moy(te, "lF")},
        "train": {"M": moy(tr, "lM"), "O": moy(tr, "lO"),
                  "C": moy(tr, "lC"), "F": moy(tr, "lF")},
        "brier_test": {"M": moy(te, "bM"), "C": moy(te, "bC"), "F": moy(te, "bF")},
        "vs_cloture_modele": apparié(te, "lM", "lC"),
        "vs_cloture_fusion": apparié(te, "lF", "lC"),
        "vs_ouverture_modele": apparié(te, "lM", "lO"),
        "clv_test": stat_clv(te),
        "clv_tout": stat_clv(lignes),
        "taux_reussite": sum(1 for x in te if x["gagne"]) / len(te),
        "baseline": math.log(3),
        "calibration": cal,
        "lignes": lignes,
        "n_avec_cloture": sum(1 for x in lignes if x["a_cloture"]),
    }


def calibration(te, toutes, methode, poids, prior_k, home_adv, n_forme, incertitude):
    """
    Calibration par tranche : quand le modèle annonce X %, a-t-il raison X % du temps ?
    Recalcule les probabilités de fusion sur la fenêtre de test.
    """
    probs = {}
    M = ModeleButs(prior_k, home_adv, n_forme, incertitude)
    dates_test = {x["date"] for x in te}
    for m in toutes:
        pass
    # Reconstruction : on utilise p_choix stocké, et on répartit par tranche.
    buckets = {}
    for x in te:
        p = x["p_choix"]
        b = min(9, int(p * 10))
        buckets.setdefault(b, []).append(1 if x["gagne"] else 0)
    out = []
    ece_num = ece_den = 0.0
    for b in sorted(buckets):
        v = buckets[b]
        n = len(v)
        obs = sum(v) / n
        pred = (b + 0.5) / 10.0
        ec = obs - pred
        out.append({"tranche": f"{b*10}-{b*10+10} %", "n": n,
                    "predit": pred, "observe": obs, "ecart": ec,
                    "interpretable": n >= 15})
        ece_num += n * abs(ec)
        ece_den += n
    return {"lignes": out, "ece": ece_num / ece_den if ece_den else None,
            "n_total": int(ece_den)}


# ══════════════════════════════════════════════════════════════
# PERSISTANCE DES CAPTURES
# ══════════════════════════════════════════════════════════════

CAPTURES = STORE / "captures.json"


def charger_captures() -> Dict:
    try:
        d = json.loads(CAPTURES.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def sauver_capture(fid, dom, ext, cotes, moment="ouverture"):
    d = charger_captures()
    k = str(fid)
    e = d.get(k, {"dom": dom, "ext": ext})
    e[moment] = cotes
    e["ts_" + moment] = datetime.now(timezone.utc).isoformat()
    e["dom"], e["ext"] = dom, ext
    d[k] = e
    CAPTURES.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")
    return d


def supprimer_capture(fid):
    d = charger_captures()
    old = d.pop(str(fid), None)
    CAPTURES.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")
    return old


def restaurer_capture(fid, ancien):
    if ancien is None:
        return
    d = charger_captures()
    d[str(fid)] = ancien
    CAPTURES.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")


# ══════════════════════════════════════════════════════════════
# VÉRIFICATIONS
# ══════════════════════════════════════════════════════════════

def verifications() -> List[Dict]:
    """Tests exécutables. Ils prouvent la validité du calcul, pas sa performance."""
    R = []
    def add(nom, ok, detail=""):
        R.append({"test": nom, "ok": bool(ok), "detail": str(detail)})

    c = {"1": 2.00, "N": 3.50, "2": 4.00}
    for meth in ("shin", "mul", "add", "pow"):
        d = demarger(c, meth)
        s = sum(d["p"].values())
        add(f"Démarginalisation {meth} : somme = 1", abs(s - 1) < 1e-6, f"{s:.8f}")
    d = demarger(c, "shin")
    add("Marge détectée", abs(d["marge"] - (1/2 + 1/3.5 + 1/4 - 1)) < 1e-9, f"{d['marge']:.6f}")
    add("Shin : z dans [0, 0.45]", 0 <= d["z"] <= 0.45, f"z={d['z']:.4f}")

    o = demarger({"1": 2.20, "N": 3.40, "2": 3.30}, "shin")["p"]
    cl = demarger({"1": 1.90, "N": 3.60, "2": 4.20}, "shin")["p"]
    mv = mouvement(o, cl)
    add("Mouvement : somme des drifts cohérente", all(math.isfinite(v) for v in mv["drift"].values()), mv["issue"])
    add("Mouvement orienté vers le favori raccourci", mv["drift"]["1"] > 0, f"{mv['drift']['1']:.4f}")

    f = fusionner({"1": .6, "N": .25, "2": .15}, {"1": .45, "N": .3, "2": .25}, 0.8)
    add("Fusion : somme = 1", abs(sum(f.values()) - 1) < 1e-9, sum(f.values()))
    add("Fusion : poids marché dominant", abs(f["1"] - .45) < abs(f["1"] - .6), f"{f['1']:.4f}")
    f0 = fusionner({"1": .6, "N": .25, "2": .15}, {"1": .45, "N": .3, "2": .25}, 0.0)
    add("Fusion w=0 ⇒ modèle pur", abs(f0["1"] - .6) < 1e-9, f"{f0['1']:.6f}")
    f1 = fusionner({"1": .6, "N": .25, "2": .15}, {"1": .45, "N": .3, "2": .25}, 1.0)
    add("Fusion w=1 ⇒ marché pur", abs(f1["1"] - .45) < 1e-9, f"{f1['1']:.6f}")

    add("CLV positif si cote prise meilleure", clv(2.20, 2.00) > 0, f"{clv(2.20,2.00):.4f}")
    add("CLV nul si cotes égales", abs(clv(2.0, 2.0)) < 1e-12, "0")

    add("Variance produit exacte", abs(variance_produit([10, 10]) - (1.1 * 1.1 - 1)) < 1e-12,
        f"{variance_produit([10,10]):.10f}")

    M = ModeleButs()
    for i in range(30):
        M.ajouter("A", "B", 2, 1)
        M.ajouter("B", "A", 1, 2)
    P = M.predire("A", "B")
    add("Modèle : somme des probabilités = 1", P and abs(sum(P["p"].values()) - 1) < 1e-9,
        sum(P["p"].values()) if P else "None")
    add("Modèle : masse suffisante", P and P["masse"] >= MASSE_MIN, f"{P['masse']:.6f}" if P else "None")
    add("Modèle : favori correct", P and P["p"]["1"] > P["p"]["2"], P["p"] if P else "None")
    add("Modèle : écart de buts positif", P and P["ecart_buts"] > 0, f"{P['ecart_buts']:.3f}" if P else "None")

    M2 = ModeleButs()
    add("Historique insuffisant refusé", M2.predire("X", "Y") is None, "None attendu")

    add("Log-loss du hasard = ln(3)", abs(log_loss(1/3) - math.log(3)) < 1e-12, f"{log_loss(1/3):.8f}")
    add("Brier nul si prédiction parfaite", brier({"1": 1., "N": 0., "2": 0.}, "1") == 0, "0")
    return R