"""
QuantFoot — moteur d'analyse football.

Quatre sources combinées :
  1. Modèle de buts interne (Gamma-Poisson, régularisé, avec incertitude)
  2. Prédiction officielle API-Football (/predictions)
  3. Cotes du marché (/odds), démargées
  4. Contexte : blessures (/injuries), stats saison, forme, H2H

Chaque match produit des chances, un écart de niveau, une liste d'absents,
la prédiction de l'API, les cotes, et une explication en français.

Aucun chiffre inventé. Aucune recommandation de mise.
"""
from __future__ import annotations

import json
import math
import time
import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

import requests

BASE = Path(__file__).resolve().parent
CACHE = BASE / "cache"
CACHE.mkdir(parents=True, exist_ok=True)

ISSUES = ("1", "N", "2")
MAX_BUTS = 14
MASSE_MIN = 0.99
PRIOR_K = 6.0
HOME_ADV = 1.12
N_FORME = 12
MIN_MATCHS_EQUIPE = 3

TTL_COURT = 300
TTL_NORMAL = 3600
TTL_LONG = 86400

LIGUES = {
    39: "Angleterre — Premier League",
    40: "Angleterre — Championship",
    140: "Espagne — Liga",
    135: "Italie — Serie A",
    78: "Allemagne — Bundesliga",
    61: "France — Ligue 1",
    88: "Pays-Bas — Eredivisie",
    94: "Portugal — Primeira Liga",
    2: "Ligue des champions",
    3: "Ligue Europa",
}


class Erreur(Exception):
    pass


# ═══════════════════════════════════════ CALCULS ═══════════════════════════════════════

def _poisson(k: int, lam: float) -> float:
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return math.exp(k * math.log(lam) - lam - math.lgamma(k + 1))


def _binomiale_negative(k: int, alpha: float, beta: float) -> float:
    """Prédiction quand la moyenne est incertaine (mélange Gamma-Poisson)."""
    if alpha <= 0 or beta <= 0 or k < 0:
        return 0.0
    return math.exp(
        math.lgamma(alpha + k) - math.lgamma(alpha) - math.lgamma(k + 1)
        + alpha * math.log(beta / (beta + 1.0))
        + k * math.log(1.0 / (beta + 1.0))
    )


def _variance_produit(alphas: List[float]) -> float:
    r = 1.0
    for a in alphas:
        if a <= 0:
            raise Erreur("paramètre invalide")
        r *= 1.0 + 1.0 / a
    return r - 1.0


def demarger(cotes: Dict[str, float], methode: str = "shin") -> Dict:
    """Retire la commission du bookmaker pour obtenir de vraies probabilités."""
    if not cotes or any(o not in cotes for o in ISSUES):
        raise Erreur("cotes incomplètes")
    inv = []
    for o in ISSUES:
        c = float(cotes[o])
        if not math.isfinite(c) or c <= 1.0:
            raise Erreur(f"cote invalide pour {o}")
        inv.append(1.0 / c)
    B = sum(inv)
    if B <= 1.0001:
        t = B or 1.0
        return {"p": {o: inv[i] / t for i, o in enumerate(ISSUES)},
                "commission": 0.0, "methode": methode}
    if methode == "proportionnelle":
        p = [v / B for v in inv]
    elif methode == "egale":
        d = (B - 1.0) / len(inv)
        p = [max(1e-6, v - d) for v in inv]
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
            p = f((lo + hi) / 2.0)
        else:
            p = [v / B for v in inv]
            methode = "proportionnelle (repli)"
    tot = sum(p) or 1.0
    return {"p": {o: p[i] / tot for i, o in enumerate(ISSUES)},
            "commission": B - 1.0, "methode": methode}


# ═══════════════════════════════════════ MODÈLE ═══════════════════════════════════════

@dataclass
class Force:
    matchs: int = 0
    buts_marques: int = 0
    buts_pris: int = 0
    attaque: float = 1.35
    defense: float = 1.35
    forme: List[str] = field(default_factory=list)


class ModeleButs:
    def __init__(self, prior_k=PRIOR_K, home_adv=HOME_ADV,
                 n_forme=N_FORME, incertitude=True):
        self.prior_k = float(prior_k)
        self.home_adv = float(home_adv)
        self.n_forme = int(n_forme)
        self.incertitude = bool(incertitude)
        self.hist: Dict[str, List[tuple]] = {}
        self.mu = 1.35
        self._n = 0
        self._buts = 0

    def enregistrer(self, dom: str, ext: str, bd: int, be: int):
        self.hist.setdefault(dom, []).append((bd, be))
        self.hist.setdefault(ext, []).append((be, bd))
        self._n += 1
        self._buts += bd + be
        if self._n >= 10:
            self.mu = max(0.4, self._buts / (2.0 * self._n))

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

    def predire(self, dom: str, ext: str) -> Optional[Dict]:
        fh, fa = self.force(dom), self.force(ext)
        if fh.matchs < MIN_MATCHS_EQUIPE or fa.matchs < MIN_MATCHS_EQUIPE:
            return None
        lh = fh.attaque * fa.defense / self.mu * self.home_adv
        le = fa.attaque * fh.defense / self.mu
        if not (0 < lh < 12 and 0 < le < 12):
            return None
        if self.incertitude:
            vh = _variance_produit([self.mu * self.prior_k + fh.buts_marques,
                                    self.mu * self.prior_k + fa.buts_pris])
            ve = _variance_produit([self.mu * self.prior_k + fa.buts_marques,
                                    self.mu * self.prior_k + fh.buts_pris])
            ah, bh = 1.0 / vh, (1.0 / vh) / lh
            ae, be = 1.0 / ve, (1.0 / ve) / le
            gh = [_binomiale_negative(i, ah, bh) for i in range(MAX_BUTS + 1)]
            ge = [_binomiale_negative(j, ae, be) for j in range(MAX_BUTS + 1)]
        else:
            gh = [_poisson(i, lh) for i in range(MAX_BUTS + 1)]
            ge = [_poisson(j, le) for j in range(MAX_BUTS + 1)]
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
        return {
            "chances": {"1": p1 / masse, "N": pn / masse, "2": p2 / masse},
            "plus_2_5": plus / masse,
            "buts_dom": lh, "buts_ext": le,
            "ecart": lh - le,
            "masse": masse,
            "force_dom": fh, "force_ext": fa,
            "mu": self.mu,
        }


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

    def matchs_du_jour(self, date_str: str) -> List[Dict]:
        return self._get("fixtures", {"date": date_str, "timezone": "Africa/Abidjan"},
                         TTL_COURT).get("response", []) or []

    def matchs_saison(self, ligue: int, saison: int) -> List[Dict]:
        return self._get("fixtures", {"league": ligue, "season": saison},
                         TTL_LONG).get("response", []) or []

    def match(self, fixture_id: int) -> Dict:
        r = self._get("fixtures", {"id": int(fixture_id)}, TTL_NORMAL).get("response", []) or []
        return r[0] if r else {}

    def stats_match(self, fixture_id: int) -> Dict:
        data = self._get("fixtures/statistics", {"fixture": int(fixture_id)}, TTL_NORMAL)
        out = {}
        for team_data in data.get("response", []) or []:
            tid = (team_data.get("team") or {}).get("id")
            if not tid:
                continue
            stats = {}
            for item in team_data.get("statistics", []) or []:
                name, val = item.get("type"), item.get("value")
                if isinstance(val, str) and val.endswith("%"):
                    try:
                        val = float(val[:-1])
                    except ValueError:
                        pass
                if name:
                    stats[name] = val
            out[tid] = stats
        return out

    def stats_equipe_saison(self, equipe_id: int, ligue_id: int, saison: int) -> Optional[Dict]:
        data = self._get("teams/statistics",
                         {"team": int(equipe_id), "league": int(ligue_id), "season": int(saison)},
                         TTL_LONG)
        r = data.get("response")
        if not isinstance(r, dict):
            return None
        fx = r.get("fixtures", {}) or {}
        g = r.get("goals", {}) or {}
        return {
            "matchs_joues": (fx.get("played") or {}).get("total", 0),
            "victoires": (fx.get("wins") or {}).get("total", 0),
            "nuls": (fx.get("draws") or {}).get("total", 0),
            "defaites": (fx.get("loses") or {}).get("total", 0),
            "buts_moy": float((g.get("for") or {}).get("average", {}).get("total", 0) or 0),
            "buts_pris_moy": float((g.get("against") or {}).get("average", {}).get("total", 0) or 0),
            "forme": r.get("form", ""),
            "clean_sheets": (fx.get("clean_sheet") or {}).get("total", 0),
            "sans_marquer": (fx.get("failed_to_score") or {}).get("total", 0),
        }

    def h2h(self, t1: int, t2: int, n: int = 5) -> List[Dict]:
        data = self._get("fixtures/headtohead", {"h2h": f"{t1}-{t2}", "last": n}, TTL_LONG)
        return (data.get("response") or [])

    def blessures(self, fixture_id: int) -> List[Dict]:
        data = self._get("injuries", {"fixture": int(fixture_id)}, TTL_NORMAL)
        return (data.get("response") or [])

    def cotes(self, fixture_id: int) -> List[Dict]:
        data = self._get("odds", {"fixture": int(fixture_id)}, TTL_NORMAL)
        return (data.get("response") or [])

    def prediction_api(self, fixture_id: int) -> Optional[Dict]:
        data = self._get("predictions", {"fixture": int(fixture_id)}, TTL_NORMAL)
        resp = data.get("response") or []
        return resp[0] if resp else None


# ═══════════════════════════════════════ EXTRACTION ═══════════════════════════════════════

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


def extraire_blessures(brut, hid, aid) -> Dict:
    dom, ext = [], []
    for it in brut or []:
        if not isinstance(it, dict):
            continue
        tid = (it.get("team") or {}).get("id")
        ligne = {"joueur": (it.get("player") or {}).get("name", "?"),
                 "raison": it.get("reason", "?"),
                 "type": it.get("type", "?")}
        if tid == hid:
            dom.append(ligne)
        elif tid == aid:
            ext.append(ligne)
    return {"dom": dom, "ext": ext}


def matchs_termines(fx) -> List[Dict]:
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
        if not (dn and en and isinstance(bd, int) and isinstance(be, int)):
            continue
        out.append({"dom": dn, "ext": en, "bd": bd, "be": be})
    return out


# ═══════════════════════════════════════ ANALYSE ═══════════════════════════════════════

def _niveau_ecart(r: Dict) -> str:
    P = r.get("modele")
    if not P:
        return "inconnu"
    e = abs(P["ecart"])
    if e >= 1.8: return "flagrant"
    if e >= 1.0: return "net"
    if e >= 0.4: return "léger"
    return "équilibré"


def _expliquer_match(r: Dict) -> str:
    parts = []
    P = r.get("modele")
    m = r.get("marche")
    bl = r.get("blessures", {})

    if P:
        e = P["ecart"]
        fort = r["dom"] if e >= 0 else r["ext"]
        if abs(e) >= 1.8:
            parts.append(f"{fort} est nettement au-dessus : on attend environ {abs(e):.1f} but(s) de plus de son côté.")
        elif abs(e) >= 1.0:
            parts.append(f"{fort} a un avantage net ({abs(e):.1f} but d'écart).")
        elif abs(e) >= 0.4:
            parts.append(f"Léger avantage pour {fort}, rien de décisif.")
        else:
            parts.append("Les deux équipes se valent : match ouvert.")

    if len(bl.get("dom", [])) > len(bl.get("ext", [])) + 1:
        parts.append(f"{r['dom']} a {len(bl['dom'])} absent(s) déclaré(s) : cela peut peser.")
    elif len(bl.get("ext", [])) > len(bl.get("dom", [])) + 1:
        parts.append(f"{r['ext']} a {len(bl['ext'])} absent(s) déclaré(s) : cela peut peser.")

    if m and P:
        fav_modele = max(P["chances"], key=P["chances"].get)
        fav_marche = max(m["p"], key=m["p"].get)
        if fav_modele != fav_marche:
            parts.append("Le modèle et le bookmaker ne désignent pas le même favori : désaccord à surveiller.")

    sd = r.get("stats_dom")
    if sd and sd.get("forme"):
        v_d = sd["forme"][-5:].count("W")
        if v_d >= 4:
            parts.append(f"{r['dom']} est en grande forme ({v_d} victoires sur les 5 derniers).")
        elif v_d <= 1:
            parts.append(f"{r['dom']} traverse une mauvaise passe ({v_d} victoire sur les 5 derniers).")

    if not parts:
        parts.append("Peu d'informations disponibles pour ce match.")
    return " ".join(parts)


def analyser_match(api: ApiFootball, modele: ModeleButs,
                   fixture: Dict, methode_marge="shin") -> Dict:
    fx = fixture.get("fixture") or {}
    t = fixture.get("teams") or {}
    lg = fixture.get("league") or {}
    hid = (t.get("home") or {}).get("id")
    aid = (t.get("away") or {}).get("id")
    hnom = (t.get("home") or {}).get("name", "?")
    anom = (t.get("away") or {}).get("name", "?")
    fid = fx.get("id")

    pred_modele = modele.predire(hnom, anom)

    cotes_brutes = None
    marche = None
    try:
        cotes_brutes = extraire_cotes_1n2(api.cotes(fid))
        if cotes_brutes:
            marche = demarger(cotes_brutes, methode_marge)
    except Erreur:
        pass

    pred_api = None
    try:
        pred_api = api.prediction_api(fid)
    except Erreur:
        pass

    blessures = {"dom": [], "ext": []}
    try:
        blessures = extraire_blessures(api.blessures(fid), hid, aid)
    except Erreur:
        pass

    stats_dom = stats_ext = None
    try:
        if hid and lg.get("id") and lg.get("season"):
            stats_dom = api.stats_equipe_saison(hid, lg["id"], lg["season"])
        if aid and lg.get("id") and lg.get("season"):
            stats_ext = api.stats_equipe_saison(aid, lg["id"], lg["season"])
    except Erreur:
        pass

    h2h = []
    try:
        if hid and aid:
            h2h = api.h2h(hid, aid, 5)
    except Erreur:
        pass

    res = {
        "fixture_id": fid,
        "heure": str(fx.get("date") or "")[11:16],
        "date": str(fx.get("date") or "")[:10],
        "dom": hnom, "ext": anom,
        "dom_id": hid, "ext_id": aid,
        "dom_logo": (t.get("home") or {}).get("logo"),
        "ext_logo": (t.get("away") or {}).get("logo"),
        "ligue": lg.get("name", "?"),
        "pays": lg.get("country", "?"),
        "modele": pred_modele,
        "cotes_brutes": cotes_brutes,
        "marche": marche,
        "prediction_api": pred_api,
        "blessures": blessures,
        "stats_dom": stats_dom,
        "stats_ext": stats_ext,
        "h2h": h2h,
    }
    res["explication"] = _expliquer_match(res)
    res["niveau_ecart"] = _niveau_ecart(res)
    return res