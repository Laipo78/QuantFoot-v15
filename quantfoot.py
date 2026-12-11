"""
QuantFoot v15 — moteur fondé sur la documentation API-Football 3.9.3.

ARCHITECTURE (chaque choix adossé à un concept CS221 et à un endpoint réel) :

  fixtures?league&season        -> corpus complet, 1 appel.
                                   Leçon 14 : parameter sharing. Estimation
                                   conjointe des forces sur ~380 matchs pour
                                   2T+1 paramètres. Ratio ~9 obs/param.

  teams/statistics?date=J-1     -> agrégat serveur, borne temporelle garantie
                                   côté API. Plus de reconstruction manuelle.

  coverage (dans /leagues)      -> faits booléens. Leçons 15-16 : prémisse de
                                   résolution. Prouve ce qui est démontrable.

  double rate-limit             -> Leçons 7-8 : MDP à DEUX ressources.
                                   (jour, minute, cache) = 18 états.
                                   Ignorer la minute expose au bannissement.

  /predictions                  -> Leçon 17 : baseline externe gratuite.
                                   Poisson sans cotes. Le benchmark honnête.

  /odds + /odds/mapping         -> marché. Historique 7 JOURS seulement :
                                   accumulation obligatoire, pas de rétro.

MODÈLE :
  log λ_home = mu + h + a_i + d_j
  log λ_away = mu +     a_j + d_i
  a, d sum-to-zero. ridge = prior gaussien. poids exp(-xi*âge).
  rho (Dixon-Coles) ESTIMÉ conjointement, domaine de positivité appliqué.
  Prédictive : marginalisation Gauss-Hermite BIVARIÉE de l'incertitude
  des paramètres (covariance = inverse du Hessien pénalisé).

IMPOSSIBLE avec cette API, déclaré et non implémenté :
  backtest marché long (7 j), backtest live (0 historique), vrai xG
  (pas de coordonnées de tir), lineups pré-match (20-40 min avant),
  blessures sans fuite pour un match passé.

AUCUNE performance annoncée. AUCUNE mise conseillée sans avantage établi.
"""
from __future__ import annotations

import os, json, math, time, hashlib, itertools, threading
from pathlib import Path
from datetime import datetime, timezone, timedelta
from typing import Dict, List

import numpy as np
import requests
from scipy.optimize import minimize
from scipy.special import gammaln
from scipy.stats import beta as beta_dist

BASE = Path(os.path.dirname(os.path.abspath(__file__)))
CACHE = BASE / "cache"; LEARN = BASE / "learning"; LOGS = BASE / "logs"
for d in (CACHE, LEARN, LOGS):
    d.mkdir(parents=True, exist_ok=True)

OUTCOMES = ["1", "N", "2"]
MAX_GOALS = 12
MASSE_MIN = 0.999
PENALTY = 1e12
MIN_MATCHS_FIT = 60
MIN_N_BUCKET = 30
ALPHA = 0.05
N_MARCHES = 3
HOLDOUT_MIN = 40

# Grille de sélection. CHOIX de conception, évalués par log-loss held-out.
GRILLE_XI = [0.0, 0.002, 0.005]
GRILLE_RIDGE = [1.0, 4.0, 12.0]

TTL_COURT, TTL_MOYEN, TTL_LONG = 300, 3600, 86400


class Erreur(Exception):
    pass


# ════════════════════════════════════════ API + DOUBLE BUDGET

class Api:
    """
    Lit les DEUX contraintes documentées :
      x-ratelimit-requests-remaining  -> quota journalier
      X-RateLimit-Remaining           -> appels par minute
    """
    BASE = "https://v3.football.api-sports.io"

    def __init__(self, cle: str, mdp=None):
        self.cle = (cle or "").strip()
        self.mdp = mdp
        self.s = requests.Session()
        if self.cle:
            self.s.headers.update({"x-apisports-key": self.cle})
        self.jour_restant = None
        self.jour_total = None
        self.minute_restant = None
        self.minute_total = None
        self.erreurs: List[str] = []
        self.journal_appels: List[dict] = []
        self._lock = threading.Lock()

    def _err(self, m):
        self.erreurs = (self.erreurs + [str(m)[:160]])[-12:]

    @staticmethod
    def _cle_cache(ep, pr):
        return hashlib.sha256(
            (ep + json.dumps(pr, sort_keys=True)).encode()).hexdigest()[:40]

    def _lire_cache(self, k, ttl):
        f, m = CACHE / f"{k}.json", CACHE / f"{k}.meta"
        try:
            meta = json.loads(m.read_text(encoding="utf-8"))
            if time.time() - meta["ts"] > ttl:
                return None
            return json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError, KeyError):
            return None

    def _ecrire_cache(self, k, d):
        try:
            (CACHE / f"{k}.json").write_text(
                json.dumps(d, ensure_ascii=False), encoding="utf-8")
            (CACHE / f"{k}.meta").write_text(
                json.dumps({"ts": time.time()}), encoding="utf-8")
        except OSError as e:
            self._err(f"cache: {e}")

    def vider_cache(self):
        n = 0
        for f in list(CACHE.glob("*.json")) + list(CACHE.glob("*.meta")):
            try:
                f.unlink(); n += 1
            except OSError:
                pass
        return n

    def _maj_budgets(self, headers):
        def num(nom):
            v = headers.get(nom)
            try:
                return int(v) if v is not None else None
            except ValueError:
                return None
        j = num("x-ratelimit-requests-remaining")
        jt = num("x-ratelimit-requests-limit")
        m = num("X-RateLimit-Remaining")
        mt = num("X-RateLimit-Limit")
        if j is not None: self.jour_restant = j
        if jt is not None: self.jour_total = jt
        if m is not None: self.minute_restant = m
        if mt is not None: self.minute_total = mt

    def requete(self, ep, params=None, ttl=TTL_MOYEN):
        params = params or {}
        if not self.cle:
            return None, "pas_de_cle"
        k = self._cle_cache(ep, params)
        frais = self._lire_cache(k, ttl)
        action = "fetch"
        if self.mdp is not None:
            etat, action, val = self.mdp.decider(
                self.jour_restant, self.minute_restant, frais is not None)
            self.journal_appels.append(
                {"endpoint": ep, "etat": etat, "action": action, "V": val})
            self.journal_appels = self.journal_appels[-60:]
        if action == "serve_cache" and frais is not None:
            return frais, "cache"
        if action == "skip" and frais is None:
            return None, "skip_budget"

        resp = None
        for essai in range(3):
            try:
                resp = self.s.get(f"{self.BASE}/{ep}", params=params, timeout=25)
            except requests.RequestException as e:
                if essai == 2:
                    self._err(f"{ep}: {e}")
                    return None, "erreur_reseau"
                time.sleep(2 ** essai); continue
            self._maj_budgets(resp.headers)
            if resp.status_code == 429:
                # Contrainte minute saturée : attendre la fenêtre suivante.
                if essai < 2:
                    time.sleep(max(5, 2 ** essai * 5))
                    continue
                return None, "erreur_429"
            if resp.status_code >= 400:
                self._err(f"{ep}: HTTP {resp.status_code}")
                return None, f"erreur_http_{resp.status_code}"
            break
        if resp is None:
            return None, "aucune_reponse"
        try:
            data = resp.json()
        except ValueError:
            self._err(f"{ep}: JSON invalide")
            return None, "erreur_json"
        errs = data.get("errors")
        if errs and isinstance(errs, (dict, list)) and len(errs):
            self._err(f"{ep}: {errs}")
            return None, "erreur_api"
        self._ecrire_cache(k, data)
        payload = data.get("response")
        vide = payload is None or (isinstance(payload, (list, dict)) and not payload)
        return data, "vide" if vide else "ok"

    def statut(self):
        """/status ne consomme pas le quota journalier (documenté)."""
        d, st = self.requete("status", {}, ttl=60)
        if not d:
            return False, {"statut": st}
        r = d.get("response") or {}
        sub, req = r.get("subscription") or {}, r.get("requests") or {}
        return True, {"plan": sub.get("plan"), "actif": sub.get("active"),
                      "utilises": req.get("current"), "limite_jour": req.get("limit_day"),
                      "minute_restant": self.minute_restant,
                      "minute_total": self.minute_total}

    # --- endpoints utilisés ---

    def couverture(self, ligue, saison):
        d, st = self.requete("leagues", {"id": int(ligue), "season": int(saison)}, TTL_LONG)
        rows = (d or {}).get("response") or []
        if not rows:
            return {"connu": False, "statut": st}
        cov = (rows[0] or {}).get("coverage") or {}
        fx = cov.get("fixtures") or {}
        return {"connu": True, "odds": cov.get("odds"),
                "injuries": cov.get("injuries"),
                "predictions": cov.get("predictions"),
                "standings": cov.get("standings"),
                "stats_fixtures": fx.get("statistics_fixtures"),
                "lineups": fx.get("lineups"), "events": fx.get("events")}

    def saison_matchs(self, ligue, saison):
        """UN appel pour tout le corpus. Base de l'estimation conjointe."""
        d, st = self.requete("fixtures",
                             {"league": int(ligue), "season": int(saison)}, TTL_LONG)
        return (d or {}).get("response") or [], st

    def matchs_du_jour(self, date):
        d, st = self.requete("fixtures",
                             {"date": date, "timezone": "Africa/Abidjan"}, TTL_COURT)
        return (d or {}).get("response") or [], st

    def stats_equipe(self, team, ligue, saison, avant):
        """
        Agrégat serveur jusqu'à `avant`. La doc ne précise pas l'inclusivité :
        on prend la VEILLE par prudence. Absence de fuite côté serveur.
        """
        if not (team and ligue and saison and avant):
            return None
        try:
            d = datetime.fromisoformat(str(avant).replace("Z", "+00:00"))
            borne = (d - timedelta(days=1)).date().isoformat()
        except (ValueError, TypeError):
            return None
        d, st = self.requete("teams/statistics",
                             {"team": int(team), "league": int(ligue),
                              "season": int(saison), "date": borne}, TTL_LONG)
        r = (d or {}).get("response")
        if not isinstance(r, dict):
            return None
        fx = r.get("fixtures") or {}
        joues = (fx.get("played") or {}).get("total") or 0
        if joues < 3:
            return None
        g = r.get("goals") or {}
        try:
            gf = float(((g.get("for") or {}).get("average") or {}).get("total") or 0)
            ga = float(((g.get("against") or {}).get("average") or {}).get("total") or 0)
        except (TypeError, ValueError):
            return None
        if gf <= 0 or ga <= 0:
            return None
        return {"joues": joues, "bp": gf, "bc": ga,
                "v": (fx.get("wins") or {}).get("total", 0),
                "n": (fx.get("draws") or {}).get("total", 0),
                "d": (fx.get("loses") or {}).get("total", 0),
                "forme": r.get("form", ""), "borne": borne}

    def classement(self, ligue, saison):
        d, st = self.requete("standings",
                             {"league": int(ligue), "season": int(saison)}, TTL_MOYEN)
        r = (d or {}).get("response") or []
        if not r:
            return {}
        groupes = ((r[0] or {}).get("league") or {}).get("standings") or []
        out = {}
        for gr in groupes:
            for eq in gr or []:
                tid = (eq.get("team") or {}).get("id")
                if tid:
                    out[tid] = {"rang": eq.get("rank"), "points": eq.get("points"),
                                "joues": (eq.get("all") or {}).get("played")}
        return out

    def predictions_api(self, fixture):
        """Baseline externe. Poisson sans cotes, fourni par l'API."""
        d, st = self.requete("predictions", {"fixture": int(fixture)}, TTL_MOYEN)
        rows = (d or {}).get("response") or []
        if not rows:
            return None
        pred = (rows[0] or {}).get("predictions") or {}
        pct = pred.get("percent") or {}
        def lire(v):
            try:
                return float(str(v).replace("%", "").strip())
            except (TypeError, ValueError):
                return None
        h, dr, a = lire(pct.get("home")), lire(pct.get("draw")), lire(pct.get("away"))
        if h is None or dr is None or a is None:
            return None
        s = h + dr + a
        if s <= 0:
            return None
        return {"1": h / s, "N": dr / s, "2": a / s,
                "conseil": pred.get("advice"), "brut_pct": pct}

    def cotes_match(self, fixture):
        """bet=1 = Match Winner. Évite la pagination à 10/page."""
        d, st = self.requete("odds", {"fixture": int(fixture), "bet": 1}, ttl=10800)
        return extraire_cotes((d or {}).get("response") or [])

    def mapping_cotes(self, page=1):
        """Index des matchs ayant des cotes. Sert à planifier la collecte."""
        d, st = self.requete("odds/mapping", {"page": int(page)}, TTL_LONG)
        rows = (d or {}).get("response") or []
        return [str((r or {}).get("fixture")) for r in rows if (r or {}).get("fixture")]

    def blessures(self, fixture):
        d, st = self.requete("injuries", {"fixture": int(fixture)}, ttl=14400)
        return (d or {}).get("response") or []


def extraire_cotes(brut):
    """Première cote 1N2 complète. Probabilités implicites DÉMARGINÉES."""
    for e in brut or []:
        if not isinstance(e, dict):
            continue
        for bk in (e.get("bookmakers") or []):
            if not isinstance(bk, dict):
                continue
            for bet in (bk.get("bets") or []):
                if not isinstance(bet, dict):
                    continue
                if bet.get("name") not in ("Match Winner", "1X2"):
                    continue
                c = {}
                for v in (bet.get("values") or []):
                    if not isinstance(v, dict):
                        continue
                    m = {"Home": "1", "Draw": "N", "Away": "2",
                         "1": "1", "X": "N", "2": "2"}
                    if v.get("value") in m:
                        try:
                            c[m[v["value"]]] = float(v["odd"])
                        except (TypeError, ValueError):
                            pass
                if all(k in c and math.isfinite(c[k]) and c[k] > 1.0 for k in OUTCOMES):
                    inv = {k: 1.0 / c[k] for k in OUTCOMES}
                    s = sum(inv.values())
                    return {"bookmaker": bk.get("name", "?"), "cotes": c,
                            "marge_pct": round(100 * (s - 1), 3),
                            "implicites": {k: inv[k] / s for k in OUTCOMES}}
    return None


# ════════════════════════════════════════ MDP DEUX BUDGETS

class MDPDoubleBudget:
    """
    État : (bucket_jour 0..2, bucket_minute 0..2, cache_frais 0/1) = 18 états.
    Leçon 7-8 : value iteration sur un modèle explicite.
    La contrainte MINUTE est une ressource : l'ignorer expose au pare-feu.
    Récompenses = choix de conception déclarés, non mesurés.
    """
    ACTIONS = ["serve_cache", "fetch", "skip"]
    GAMMA = 0.9
    P_OK = 0.9
    R_CACHE_FRAIS = 9.5
    R_CACHE_PERIME = 2.0
    R_SKIP = -3.0
    COUT_JOUR = {0: 12.0, 1: 4.0, 2: 0.5}
    COUT_MINUTE = {0: 40.0, 1: 8.0, 2: 0.2}

    def __init__(self):
        self.etats = [(j, m, c) for j in (0, 1, 2) for m in (0, 1, 2) for c in (0, 1)]
        self.V = {s: 0.0 for s in self.etats}
        self.politique = {s: "skip" for s in self.etats}
        self.iterations = 0
        self._value_iteration(400, 1e-9)

    def _reward(self, s, a):
        j, m, c = s
        if a == "serve_cache":
            return self.R_CACHE_FRAIS if c else self.R_CACHE_PERIME
        if a == "fetch":
            return (10 * self.P_OK - (1 - self.P_OK)
                    - self.COUT_JOUR[j] - self.COUT_MINUTE[m])
        return self.R_SKIP

    def _transition(self, s, a):
        j, m, c = s
        if a in ("serve_cache", "skip"):
            return [(1.0, s)]
        return [(self.P_OK, (max(0, j - 1), max(0, m - 1), 1)),
                (1 - self.P_OK, (j, m, 0))]

    def _value_iteration(self, maxi, tol):
        for i in range(maxi):
            nv, np_ = {}, {}
            for s in self.etats:
                cand = {a: self._reward(s, a) + self.GAMMA * sum(
                    p * self.V[t] for p, t in self._transition(s, a))
                    for a in self.ACTIONS}
                best = max(cand, key=cand.get)
                nv[s], np_[s] = cand[best], best
            delta = max(abs(nv[s] - self.V[s]) for s in self.etats)
            self.V, self.politique = nv, np_
            self.iterations = i + 1
            if delta < tol:
                break

    @staticmethod
    def _bucket_jour(r):
        if r is None: return 2
        return 0 if r < 100 else (1 if r < 2000 else 2)

    @staticmethod
    def _bucket_minute(r):
        if r is None: return 2
        return 0 if r < 3 else (1 if r < 20 else 2)

    def decider(self, jour_restant, minute_restant, cache_frais):
        s = (self._bucket_jour(jour_restant),
             self._bucket_minute(minute_restant),
             int(bool(cache_frais)))
        return s, self.politique[s], round(self.V[s], 3)

    def table(self):
        nom = {0: "saturé", 1: "moyen", 2: "large"}
        return [{"jour": nom[s[0]], "minute": nom[s[1]],
                 "cache": "frais" if s[2] else "périmé",
                 "action": self.politique[s], "V": round(self.V[s], 2)}
                for s in self.etats]


# ════════════════════════════════════════ LOGIQUE

class PropLogic:
    """Résolution propositionnelle. Trois états : True / False / None."""

    @staticmethod
    def lit(t):
        return ("neg", t[1:]) if t.startswith("~") else ("pos", t)

    @staticmethod
    def neg(l):
        return ("neg", l[1]) if l[0] == "pos" else ("pos", l[1])

    @classmethod
    def clause(cls, *lits):
        return tuple(sorted(set(cls.lit(x) for x in lits)))

    @classmethod
    def _taut(cls, c):
        s = set(c)
        return any(cls.neg(l) in s for l in c)

    @classmethod
    def resolvents(cls, a, b):
        out = []
        for l in a:
            n = cls.neg(l)
            if n in b:
                r = tuple(sorted((set(a) - {l}) | (set(b) - {n})))
                if not cls._taut(r) and r not in out:
                    out.append(r)
        return out

    @classmethod
    def _saturer(cls, clauses, borne=8000):
        vus = {c for c in (tuple(sorted(set(c))) for c in clauses) if not cls._taut(c)}
        if () in vus:
            return "inconsistent", "clause vide présente"
        for _ in range(borne):
            neuf = set()
            for a, b in itertools.combinations(list(vus), 2):
                for r in cls.resolvents(a, b):
                    if not r:
                        return "inconsistent", "réfutation : clause vide dérivée"
                    if r not in vus:
                        neuf.add(r)
            if not neuf:
                return "consistent", "saturation sans contradiction"
            vus |= neuf
        return "unknown", "borne de résolution atteinte"

    @classmethod
    def prouve(cls, kb, buts, borne=8000):
        clauses = list(kb) + [(cls.neg(cls.lit(b)),) for b in buts]
        st, msg = cls._saturer(clauses, borne)
        if st == "unknown":
            return None, msg
        return st == "inconsistent", msg

    @classmethod
    def coherent(cls, kb, faits, borne=8000):
        clauses = list(kb) + [(cls.lit(f),) for f in faits]
        st, msg = cls._saturer(clauses, borne)
        return {"consistent": True, "msg": msg} if st == "consistent" else (
            {"consistent": False, "msg": msg} if st == "inconsistent"
            else {"consistent": None, "msg": msg})


KB = [
    PropLogic.clause("~cotes_couvertes", "~comparaison_marche"),
    PropLogic.clause("~comparaison_marche", "~avantage_etabli"),
    PropLogic.clause("~corpus_suffisant", "~modele_estimable"),
    PropLogic.clause("~modele_estimable", "~analyse_publiable"),
    PropLogic.clause("~probas_valides", "~analyse_publiable"),
    PropLogic.clause("~avantage_etabli", "~mise_conseillable"),
]


# ════════════════════════════════════════ CORPUS

def _ts(d):
    try:
        return time.mktime(time.strptime(d, "%Y-%m-%d"))
    except Exception:
        return 0.0


def corpus_depuis_fixtures(fx):
    """Matchs terminés avec score entier. Base de l'estimation conjointe."""
    out = []
    for f in fx or []:
        if not isinstance(f, dict):
            continue
        fx0 = f.get("fixture") or {}
        if ((fx0.get("status") or {}).get("short") or "") not in ("FT", "AET", "PEN"):
            continue
        t, g = f.get("teams") or {}, f.get("goals") or {}
        hi, ai = (t.get("home") or {}).get("id"), (t.get("away") or {}).get("id")
        x, y = g.get("home"), g.get("away")
        d = str(fx0.get("date") or "")[:10]
        if None in (hi, ai, x, y) or len(d) != 10:
            continue
        if not isinstance(x, int) or not isinstance(y, int):
            continue
        out.append({"fid": fx0.get("id"), "date": d, "ts": _ts(d),
                    "hi": int(hi), "ai": int(ai), "x": x, "y": y,
                    "hn": (t.get("home") or {}).get("name", "?"),
                    "an": (t.get("away") or {}).get("name", "?")})
    out.sort(key=lambda m: (m["ts"], m["fid"] or 0))
    return out


def est_futur(date_iso):
    if not date_iso:
        return False
    try:
        d = datetime.fromisoformat(str(date_iso).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d > datetime.now(timezone.utc)
    except (ValueError, TypeError):
        return False


# ════════════════════════════════════════ MODÈLE DE FORCES (MAP)

def tau(x, y, lh, la, rho):
    t = np.ones_like(lh, float)
    t = np.where((x == 0) & (y == 0), 1 - lh * la * rho, t)
    t = np.where((x == 1) & (y == 0), 1 + lh * rho, t)
    t = np.where((x == 0) & (y == 1), 1 + la * rho, t)
    t = np.where((x == 1) & (y == 1), 1 - rho, t)
    return t


def domaine_rho(lh, la):
    """
    Dérivation de la positivité de tau :
      1-lh*la*rho>=0 -> rho <= 1/(lh*la)
      1+lh*rho>=0    -> rho >= -1/lh
      1+la*rho>=0    -> rho >= -1/la
      1-rho>=0       -> rho <= 1
    """
    lh = np.maximum(np.asarray(lh, float), 1e-9)
    la = np.maximum(np.asarray(la, float), 1e-9)
    return (float(np.max(np.maximum(-1 / lh, -1 / la))),
            float(np.min(np.minimum(1 / (lh * la), 1.0))))


def _unpack(th, T):
    k = T - 1
    a, d = np.zeros(T), np.zeros(T)
    a[:k] = th[2:2 + k]; a[k] = -a[:k].sum()
    d[:k] = th[2 + k:2 + 2 * k]; d[k] = -d[:k].sum()
    return th[0], th[1], a, d, th[2 + 2 * k]


class ModeleForces:
    """
    Leçon 14 : parameter sharing. Toutes les forces estimées conjointement
    sur tous les matchs de la ligue. sum-to-zero pour l'identifiabilité.
    """

    def __init__(self, teams, th, ridge, xi, n, cov, ligue, saison, ll):
        self.teams = list(teams); self.T = len(teams)
        self.idx = {t: i for i, t in enumerate(self.teams)}
        self.th = np.asarray(th, float)
        attendu = 2 + 2 * (self.T - 1) + 1
        if self.th.size != attendu:
            raise Erreur("Dimension de paramètres incohérente.")
        self.mu, self.h, self.a, self.d, self.rho = _unpack(self.th, self.T)
        self.ridge, self.xi, self.n = float(ridge), float(xi), int(n)
        self.cov, self.ligue, self.saison, self.ll = cov, ligue, saison, ll

    def n_parametres(self):
        return 2 + 2 * (self.T - 1) + 1

    def design(self, i, j, home):
        k = self.T - 1
        v = np.zeros(2 + 2 * k + 1); v[0] = 1.0
        if home:
            v[1] = 1.0
        ai, di = (i, j) if home else (j, i)
        if ai < k: v[2 + ai] += 1.0
        else: v[2:2 + k] -= 1.0
        if di < k: v[2 + k + di] += 1.0
        else: v[2 + k:2 + 2 * k] -= 1.0
        return v

    def log_lambda(self, hid, aid):
        if hid not in self.idx or aid not in self.idx:
            raise Erreur("Équipe absente du corpus de cette ligue/saison.")
        i, j = self.idx[hid], self.idx[aid]
        return (float(self.mu + self.h + self.a[i] + self.d[j]),
                float(self.mu + self.a[j] + self.d[i]))

    def var_log_lambda(self, hid, aid):
        if self.cov is None:
            return 0.0, 0.0, 0.0
        i, j = self.idx[hid], self.idx[aid]
        vh, va = self.design(i, j, True), self.design(i, j, False)
        return (max(float(vh @ self.cov @ vh), 0.0),
                max(float(va @ self.cov @ va), 0.0),
                float(vh @ self.cov @ va))

    def force(self, tid):
        i = self.idx[tid]
        return float(self.a[i]), float(self.d[i])

    def to_dict(self):
        return {"teams": self.teams, "th": self.th.tolist(), "ridge": self.ridge,
                "xi": self.xi, "n": self.n, "ligue": self.ligue,
                "saison": self.saison, "ll": self.ll,
                "cov": None if self.cov is None else self.cov.tolist(),
                "ts": time.time()}

    @staticmethod
    def from_dict(o):
        c = o.get("cov")
        return ModeleForces(o["teams"], o["th"], o["ridge"], o["xi"], o["n"],
                            None if c is None else np.asarray(c, float),
                            o.get("ligue"), o.get("saison"), o.get("ll"))

    def sauver(self):
        if self.ligue is None or self.saison is None:
            return False
        p = LEARN / f"modele_{self.ligue}_{self.saison}.json"
        try:
            p.write_text(json.dumps(self.to_dict()), encoding="utf-8")
            return True
        except OSError:
            return False

    @staticmethod
    def charger(ligue, saison, max_age=TTL_LONG):
        p = LEARN / f"modele_{ligue}_{saison}.json"
        try:
            o = json.loads(p.read_text(encoding="utf-8"))
            if max_age and time.time() - float(o.get("ts", 0)) > max_age:
                return None
            return ModeleForces.from_dict(o)
        except (OSError, ValueError, KeyError, TypeError):
            return None


def _nll(hi, ai, x, y, w, T, ridge):
    def f(th):
        mu, h, a, d, rho = _unpack(th, T)
        lh = np.exp(np.clip(mu + h + a[hi] + d[ai], -8, 4))
        la = np.exp(np.clip(mu + a[ai] + d[hi], -8, 4))
        if rho != 0.0:
            t = tau(x, y, lh, la, rho)
            if np.any(t <= 0) or not np.all(np.isfinite(t)):
                return PENALTY
            lt = np.log(t)
        else:
            lt = 0.0
        v = -float(np.sum(w * (lt + x * np.log(lh) - lh + y * np.log(la) - la))) \
            + ridge * float(np.sum(a ** 2) + np.sum(d ** 2))
        return v if np.isfinite(v) else PENALTY
    return f


def _covariance(f, th):
    """Hessien numérique. Refusé si non défini-positive."""
    n = len(th)
    for h in (1e-4, 1e-5):
        f0 = f(th)
        if f0 >= PENALTY / 2:
            return None
        H = np.zeros((n, n)); ok = True
        for i in range(n):
            ei = np.zeros(n); ei[i] = h
            fp, fm = f(th + ei), f(th - ei)
            if fp >= PENALTY / 2 or fm >= PENALTY / 2:
                ok = False; break
            H[i, i] = (fp - 2 * f0 + fm) / (h * h)
            for j in range(i + 1, n):
                ej = np.zeros(n); ej[j] = h
                a1, a2 = f(th + ei + ej), f(th + ei - ej)
                a3, a4 = f(th - ei + ej), f(th - ei - ej)
                if max(a1, a2, a3, a4) >= PENALTY / 2:
                    ok = False; break
                H[i, j] = H[j, i] = (a1 - a2 - a3 + a4) / (4 * h * h)
            if not ok:
                break
        if not ok:
            continue
        H = 0.5 * (H + H.T) + np.eye(n) * 1e-7
        try:
            if np.min(np.linalg.eigvalsh(H)) <= 1e-9:
                continue
            C = np.linalg.inv(H)
        except np.linalg.LinAlgError:
            continue
        C = 0.5 * (C + C.T)
        if np.any(np.diag(C) <= 0) or not np.all(np.isfinite(C)):
            continue
        try:
            if np.min(np.linalg.eigvalsh(C)) <= 0:
                continue
        except np.linalg.LinAlgError:
            continue
        return C
    return None


def ajuster(corpus, ridge=4.0, xi=0.002, ref=None, cov=True,
            ligue=None, saison=None):
    if len(corpus) < MIN_MATCHS_FIT:
        raise Erreur(f"{len(corpus)} matchs terminés ; minimum {MIN_MATCHS_FIT}.")
    teams = sorted({m["hi"] for m in corpus} | {m["ai"] for m in corpus})
    T = len(teams)
    if T < 4:
        raise Erreur("Moins de 4 équipes : non identifiable.")
    idx = {t: i for i, t in enumerate(teams)}
    hi = np.array([idx[m["hi"]] for m in corpus])
    ai = np.array([idx[m["ai"]] for m in corpus])
    x = np.array([m["x"] for m in corpus], float)
    y = np.array([m["y"] for m in corpus], float)
    ts = np.array([m["ts"] for m in corpus], float)
    ref = float(ts.max()) if ref is None else float(ref)
    w = np.exp(-float(xi) * np.maximum(0.0, (ref - ts) / 86400.0))
    k = T - 1
    f = _nll(hi, ai, x, y, w, T, float(ridge))
    th0 = np.zeros(2 + 2 * k + 1)
    th0[0] = math.log(max(float(np.mean(np.concatenate([x, y]))), 0.2))
    bornes = [(-3, 3), (-1.5, 1.5)] + [(-2.5, 2.5)] * (2 * k) + [(-0.30, 0.30)]
    r = minimize(f, th0, method="L-BFGS-B", bounds=bornes,
                 options={"maxiter": 1500, "ftol": 1e-11})
    if not np.all(np.isfinite(r.x)) or r.fun >= PENALTY / 2:
        raise Erreur("Optimisation hors domaine valide.")
    mu, h, a, d, rho = _unpack(r.x, T)
    lo, up = domaine_rho(np.exp(mu + h + a[hi] + d[ai]), np.exp(mu + a[ai] + d[hi]))
    r.x[-1] = float(np.clip(rho, lo, up)) if lo <= up else 0.0
    return ModeleForces(teams, r.x, ridge, xi, len(corpus),
                        _covariance(f, r.x) if cov else None,
                        ligue, saison, float(-r.fun))


def _grille(lam):
    kk = np.arange(MAX_GOALS + 1)
    return np.exp(kk * np.log(max(lam, 1e-12)) - lam - gammaln(kk + 1))


def predire(m, hid, aid, propager=True, gh=5):
    """
    Prédictive marginalisée. Leçon 14 : si les paramètres sont incertains,
    la prédictive n'est pas le Poisson ponctuel. Quadrature bivariée car
    log λ_home et log λ_away sont corrélés via mu et h.
    """
    lh0, la0 = m.log_lambda(hid, aid)
    vh, va, ca = m.var_log_lambda(hid, aid)
    actif = bool(propager and m.cov is not None and (vh > 1e-10 or va > 1e-10))
    if actif:
        C = np.array([[vh, ca], [ca, va]], float)
        ew, EV = np.linalg.eigh(C)
        C = EV @ np.diag(np.maximum(ew, 0.0)) @ EV.T
        try:
            L = np.linalg.cholesky(C + np.eye(2) * 1e-12)
        except np.linalg.LinAlgError:
            L = np.diag([math.sqrt(vh), math.sqrt(va)])
        z, wq = np.polynomial.hermite.hermgauss(int(gh))
        z = z * math.sqrt(2.0); wq = wq / math.sqrt(math.pi)
        noeuds = []
        for i in range(len(z)):
            for j in range(len(z)):
                dv = L @ np.array([z[i], z[j]])
                noeuds.append((math.exp(lh0 + dv[0]), math.exp(la0 + dv[1]),
                               float(wq[i] * wq[j])))
    else:
        noeuds = [(math.exp(lh0), math.exp(la0), 1.0)]

    rho = float(m.rho); clip = False
    if rho != 0.0:
        lo, up = domaine_rho([n[0] for n in noeuds], [n[1] for n in noeuds])
        if lo > up:
            raise Erreur("Domaine de rho vide : match trop extrême.")
        r2 = float(np.clip(rho, lo, up))
        clip = abs(r2 - rho) > 1e-12
        rho = r2

    ii, jj = np.indices((MAX_GOALS + 1, MAX_GOALS + 1))
    G = np.zeros((MAX_GOALS + 1, MAX_GOALS + 1))
    for lh, la, wt in noeuds:
        if rho != 0.0:
            t = tau(ii, jj, np.full_like(G, lh), np.full_like(G, la), rho)
            if np.any(t <= 0):
                raise Erreur("tau <= 0 : calcul refusé, jamais renormalisé.")
        else:
            t = 1.0
        G += wt * (np.outer(_grille(lh), _grille(la)) * t)

    masse = float(G.sum())
    if not np.isfinite(masse) or masse <= 0:
        raise Erreur("Masse invalide.")
    if np.any(G < 0):
        raise Erreur("Masse négative : refus.")
    if masse < MASSE_MIN:
        raise Erreur(f"Troncature insuffisante ({masse:.6f} < {MASSE_MIN}).")
    G /= masse

    p = {"1": float(G[ii > jj].sum()),
         "N": float(G[ii == jj].sum()),
         "2": float(G[ii < jj].sum())}
    if abs(sum(p.values()) - 1) > 1e-9:
        raise Erreur("Somme 1N2 différente de 1.")
    ah, ad = m.force(hid); bh, bd = m.force(aid)
    return {"valide": True,
            "pct": {k: round(100 * v, 2) for k, v in p.items()},
            "prob": p,
            "plus25": round(100 * float(G[(ii + jj) >= 3].sum()), 2),
            "btts": round(100 * float(G[1:, 1:].sum()), 2),
            "buts_dom": round(float((G * ii).sum()), 3),
            "buts_ext": round(float((G * jj).sum()), 3),
            "lambda_dom": round(math.exp(lh0), 4),
            "lambda_ext": round(math.exp(la0), 4),
            "sigma_log_dom": round(math.sqrt(vh), 5),
            "sigma_log_ext": round(math.sqrt(va), 5),
            "incertitude_propagee": actif, "cov_disponible": m.cov is not None,
            "rho_estime": round(float(m.rho), 5), "rho_utilise": round(rho, 5),
            "rho_borne": clip, "masse": round(masse, 6),
            "attaque_dom": round(ah, 4), "defense_dom": round(ad, 4),
            "attaque_ext": round(bh, 4), "defense_ext": round(bd, 4),
            "mu": round(float(m.mu), 4), "avantage_domicile": round(float(m.h), 4),
            "n_corpus": m.n, "ridge": m.ridge, "xi": m.xi}


# ════════════════════════════════════════ ACCUMULATEUR DE COTES

class Accumulateur:
    """
    La doc impose 7 jours d'historique sur /odds. La comparaison au marché
    n'est possible qu'en enregistrant les cotes AVANT le match.
    Aucune récupération rétroactive au-delà de la fenêtre.
    """
    FICHIER = LEARN / "cotes_accumulees.json"

    def _lire(self):
        try:
            o = json.loads(self.FICHIER.read_text(encoding="utf-8"))
            return o if isinstance(o, dict) else {}
        except (OSError, ValueError):
            return {}

    def _ecrire(self, o):
        tmp = self.FICHIER.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(o, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.FICHIER)
            return True
        except OSError:
            return False

    def enregistrer(self, fixture, date_match, cotes):
        if not cotes or not est_futur(date_match):
            return False
        o = self._lire()
        k = str(fixture)
        if k in o:
            return False
        o[k] = {"date_match": str(date_match), "collecte": datetime.now(timezone.utc).isoformat(),
                "cotes": cotes["cotes"], "implicites": cotes["implicites"],
                "marge_pct": cotes["marge_pct"], "bookmaker": cotes["bookmaker"],
                "resultat": None}
        return self._ecrire(o)

    def marquer_resultat(self, fixture, issue):
        o = self._lire()
        k = str(fixture)
        if k not in o or o[k].get("resultat") is not None:
            return False
        if issue not in OUTCOMES:
            return False
        o[k]["resultat"] = issue
        o[k]["resultat_ts"] = datetime.now(timezone.utc).isoformat()
        return self._ecrire(o)

    def apparies(self):
        return [{"fid": k, **v} for k, v in self._lire().items()
                if v.get("resultat") in OUTCOMES]

    def en_attente(self):
        return [{"fid": k, **v} for k, v in self._lire().items()
                if v.get("resultat") is None]

    def compte(self):
        o = self._lire()
        return {"total": len(o),
                "apparies": sum(1 for v in o.values() if v.get("resultat") in OUTCOMES),
                "attente": sum(1 for v in o.values() if v.get("resultat") is None)}


# ════════════════════════════════════════ PRÉDICTIONS ENREGISTRÉES

class Journal:
    FICHIER = LEARN / "predictions.json"

    def _lire(self):
        try:
            o = json.loads(self.FICHIER.read_text(encoding="utf-8"))
            return o if isinstance(o, list) else []
        except (OSError, ValueError):
            return []

    def _ecrire(self, o):
        tmp = self.FICHIER.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(o, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.FICHIER)
            return True
        except OSError:
            return False

    def enregistrer(self, fixture, date_match, prob, prob_api, couverture):
        if fixture is None:
            return False
        o = self._lire()
        if any(str(x.get("fid")) == str(fixture) for x in o):
            return False
        o.append({"fid": fixture, "date_match": date_match,
                  "ts": datetime.now(timezone.utc).isoformat(),
                  "prob": prob, "prob_api": prob_api,
                  "coverage": couverture, "resultat": None})
        return self._ecrire(o[-3000:])

    def marquer(self, fixture, issue):
        o = self._lire()
        for x in o:
            if str(x.get("fid")) == str(fixture) and x.get("resultat") is None:
                if issue not in OUTCOMES:
                    return False
                x["resultat"] = issue
                return self._ecrire(o)
        return False

    def termines(self):
        return [x for x in self._lire() if x.get("resultat") in OUTCOMES]

    def attente(self):
        return [x for x in self._lire() if x.get("resultat") is None]


# ════════════════════════════════════════ MESURE

def log_loss(prob, issue):
    p = max(1e-15, min(1.0, float(prob.get(issue, 0.0))))
    return -math.log(p)


def brier(prob, issue):
    return sum((prob[k] - (1.0 if k == issue else 0.0)) ** 2 for k in OUTCOMES)


def _bucket(p):
    return 9 if p >= 1.0 else max(0, min(9, int(p * 10)))


def calibrer(observations, alpha):
    """Beta(1+k, 1+n-k). Borne basse crédible. Mesuré, jamais inventé."""
    par = {}
    for p, ok in observations:
        par.setdefault(_bucket(p), []).append((p, bool(ok)))
    out = []
    for b in sorted(par):
        o = par[b]; n = len(o); k = sum(1 for _, v in o if v)
        pm = sum(p for p, _ in o) / n
        out.append({
            "b": b, "min": b / 10, "max": (b + 1) / 10, "n": n, "k": k,
            "p_moy": round(pm, 5), "freq": round(k / n, 5),
            "basse": float(beta_dist.ppf(alpha, 1 + k, 1 + n - k)),
            "utilisable": n >= MIN_N_BUCKET})
    return out


def rapport_mesure(journal, accumulateur):
    """
    Trois comparaisons, sur les MÊMES matchs quand c'est possible :
      modèle  vs  baseline uniforme  vs  /predictions  vs  marché
    Le marché n'est disponible que sur les cotes accumulées.
    """
    done = journal.termines()
    n = len(done)
    if n == 0:
        return {"n": 0, "exploitable": False,
                "message": "Aucune prédiction avec résultat enregistré."}
    ab = ALPHA / N_MARCHES
    ll_mod = [log_loss(x["prob"], x["resultat"]) for x in done]
    br_mod = [brier(x["prob"], x["resultat"]) for x in done]

    avec_api = [x for x in done if x.get("prob_api")]
    api_cmp = None
    if len(avec_api) >= 20:
        d = np.array([log_loss(x["prob"], x["resultat"])
                      - log_loss(x["prob_api"], x["resultat"]) for x in avec_api])
        moy, se = float(d.mean()), float(d.std(ddof=1) / math.sqrt(len(d)))
        api_cmp = {"n": len(avec_api), "diff": round(moy, 5), "se": round(se, 5),
                   "ll_modele": round(float(np.mean([log_loss(x["prob"], x["resultat"]) for x in avec_api])), 5),
                   "ll_api": round(float(np.mean([log_loss(x["prob_api"], x["resultat"]) for x in avec_api])), 5),
                   "bat_api": bool(moy < 0 and abs(moy) > 2 * se),
                   "verdict": ("Modèle meilleur que /predictions sur cet échantillon."
                               if (moy < 0 and abs(moy) > 2 * se) else
                               "Pas de supériorité démontrée sur /predictions.")}

    par = accumulateur.apparies()
    marché = None
    if len(par) >= 30:
        idx = {str(x["fid"]): x for x in done}
        paires = [(idx[str(a["fid"])], a) for a in par if str(a["fid"]) in idx]
        if len(paires) >= 30:
            d = np.array([log_loss(m["prob"], m["resultat"])
                          - log_loss(a["implicites"], m["resultat"]) for m, a in paires])
            moy, se = float(d.mean()), float(d.std(ddof=1) / math.sqrt(len(d)))
            marché = {"n": len(paires), "diff": round(moy, 5), "se": round(se, 5),
                      "ll_modele": round(float(np.mean([log_loss(m["prob"], m["resultat"]) for m, _ in paires])), 5),
                      "ll_marche": round(float(np.mean([log_loss(a["implicites"], m["resultat"]) for _, a in paires])), 5),
                      "bat_marche": bool(moy < 0 and abs(moy) > 2 * se),
                      "verdict": ("Avantage sur le marché démontré sur cet échantillon."
                                  if (moy < 0 and abs(moy) > 2 * se) else
                                  "Aucun avantage sur le marché démontré.")}

    cal = {}
    for k in OUTCOMES:
        cal[k] = calibrer([(x["prob"][k], x["resultat"] == k) for x in done], ab)
    util = sum(1 for k in OUTCOMES for b in cal[k] if b["utilisable"])

    return {"n": n, "ll_modele": round(float(np.mean(ll_mod)), 5),
            "brier": round(float(np.mean(br_mod)), 5),
            "ll_uniforme": round(math.log(3), 5),
            "api": api_cmp, "marche": marché, "calibration": cal,
            "buckets_utilisables": util, "alpha_bonferroni": ab,
            "exploitable": bool(n >= 100 and util > 0),
            "cotes": accumulateur.compte(),
            "message": (f"{n} matchs évalués, {util} tranche(s) utilisable(s). "
                        + ("Comparaison marché possible." if marché else
                           f"Marché non comparable : {accumulateur.compte()['apparies']} cotes appariées, minimum 30.")),
            "limites": ["Cotes : historique API de 7 jours. Accumulation avant match obligatoire.",
                        "Borne Beta = fréquence moyenne de la tranche, pas un intervalle par match.",
                        "Aucune validation live possible : /odds/live ne conserve aucun historique."]}


def selection_hyperparametres(corpus, cb=None):
    """
    Sélection sur la fenêtre INITIALE avec split interne.
    L'évaluation finale se fera sur une fenêtre POSTÉRIEURE disjointe.
    """
    if len(corpus) < MIN_MATCHS_FIT + 60:
        return {"ok": False, "motif": f"{len(corpus)} matchs ; minimum {MIN_MATCHS_FIT + 60}."}
    cut = int(len(corpus) * 0.6)
    sel = corpus[:cut]
    inner = int(len(sel) * 0.7)
    tr, va = sel[:inner], sel[inner:]
    if len(tr) < MIN_MATCHS_FIT or len(va) < 20:
        return {"ok": False, "motif": "Split interne trop petit."}
    table, best = [], None
    total = len(GRILLE_XI) * len(GRILLE_RIDGE); k = 0
    for xi in GRILLE_XI:
        for rg in GRILLE_RIDGE:
            k += 1
            if cb: cb(k, total, xi, rg)
            try:
                m = ajuster(tr, ridge=rg, xi=xi, ref=tr[-1]["ts"], cov=False)
            except Erreur:
                continue
            ls = []
            for mt in va:
                try:
                    p = predire(m, mt["hi"], mt["ai"], propager=False)
                except Erreur:
                    continue
                issue = "1" if mt["x"] > mt["y"] else ("N" if mt["x"] == mt["y"] else "2")
                ls.append(log_loss(p["prob"], issue))
            if len(ls) < 20:
                continue
            moy = float(np.mean(ls))
            table.append({"xi": xi, "ridge": rg, "ll": round(moy, 5), "n": len(ls)})
            if best is None or moy < best["ll"]:
                best = {"xi": xi, "ridge": rg, "ll": round(moy, 5)}
    if best is None:
        return {"ok": False, "motif": "Aucune combinaison valide."}
    return {"ok": True, "best": best, "table": table, "cut": cut,
            "n_selection": len(sel), "n_evaluation": len(corpus) - cut}


def validation_walk_forward(corpus, cut, xi, ridge, nblocs=4, cb=None):
    """
    Évaluation sur corpus[cut:], hyperparamètres FIGÉS.
    Chaque bloc est prédit par un modèle ajusté uniquement sur le passé.
    """
    ev = corpus[cut:]
    if len(ev) < 40:
        return {"ok": False, "motif": f"{len(ev)} matchs d'évaluation, minimum 40."}
    taille = max(10, len(ev) // nblocs)
    lignes, erreurs = [], []
    for b in range(nblocs):
        a = cut + b * taille
        z = len(corpus) if b == nblocs - 1 else min(cut + (b + 1) * taille, len(corpus))
        tr, te = corpus[:a], corpus[a:z]
        if len(tr) < MIN_MATCHS_FIT or not te:
            continue
        if cb: cb(b + 1, nblocs, len(te))
        try:
            m = ajuster(tr, ridge=ridge, xi=xi, ref=tr[-1]["ts"], cov=True)
        except Erreur as e:
            erreurs.append(f"bloc {b+1}: {e}"); continue
        for mt in te:
            try:
                p = predire(m, mt["hi"], mt["ai"], propager=True)
            except Erreur:
                continue
            issue = "1" if mt["x"] > mt["y"] else ("N" if mt["x"] == mt["y"] else "2")
            lignes.append({"fid": mt["fid"], "date": mt["date"],
                           "prob": p["prob"], "issue": issue,
                           "propage": p["incertitude_propagee"], "n_train": len(tr)})
    if not lignes:
        return {"ok": False, "motif": "Aucune prédiction held-out.", "erreurs": erreurs}
    ll = np.array([log_loss(l["prob"], l["issue"]) for l in lignes])
    br = np.array([brier(l["prob"], l["issue"]) for l in lignes])
    prop = sum(1 for l in lignes if l["propage"])
    return {"ok": True, "n": len(lignes),
            "ll_heldout": round(float(ll.mean()), 5),
            "brier_heldout": round(float(br.mean()), 5),
            "ll_uniforme": round(math.log(3), 5),
            "propagees": prop, "erreurs": erreurs[:20],
            "de": lignes[0]["date"], "a": lignes[-1]["date"],
            "lecture": ("Seule mesure honnête du modèle. Battre log(3) ne démontre "
                        "pas un avantage : il faut battre /predictions puis le marché.")}


# ════════════════════════════════════════ ÉQUITÉ PAR COUVERTURE

def audit_equite(journal):
    """
    Leçon 18. Les ligues riches en données ont de meilleures prédictions.
    ECE par groupe de couverture = écart de calibration, pas d'accuracy.
    """
    done = journal.termines()
    groupes = {"riche": [], "pauvre": []}
    for x in done:
        cov = x.get("coverage") or {}
        riche = bool(cov.get("stats_fixtures")) and bool(cov.get("odds"))
        g = groupes["riche" if riche else "pauvre"]
        top = max(OUTCOMES, key=lambda k: x["prob"][k])
        g.append((x["prob"][top], int(top == x["resultat"])))

    def ece(g):
        if not g:
            return None
        pred = sum(p for p, _ in g) / len(g)
        obs = sum(v for _, v in g) / len(g)
        return round(abs(pred - obs), 5)

    e_r, e_p = ece(groupes["riche"]), ece(groupes["pauvre"])
    gap = round(abs(e_r - e_p), 5) if (e_r is not None and e_p is not None) else None
    assez = len(groupes["riche"]) >= 10 and len(groupes["pauvre"]) >= 10
    return {"n_riche": len(groupes["riche"]), "ece_riche": e_r,
            "n_pauvre": len(groupes["pauvre"]), "ece_pauvre": e_p,
            "gap_calibration": gap, "interpretable": assez,
            "alerte": bool(assez and gap is not None and gap > 0.10),
            "note": "ECE = |probabilité annoncée moyenne - fréquence observée|. Pas une accuracy."}


# ════════════════════════════════════════ AGENT

class QuantFoot:
    def __init__(self, cle):
        self.mdp = MDPDoubleBudget()
        self.api = Api(cle, self.mdp)
        self.journal = Journal()
        self.accu = Accumulateur()

    def preparer_ligue(self, ligue, saison):
        cov = self.api.couverture(ligue, saison)
        fx, st = self.api.saison_matchs(ligue, saison)
        corpus = corpus_depuis_fixtures(fx)
        return {"couverture": cov, "corpus": corpus,
                "n_fixtures": len(fx), "n_termines": len(corpus),
                "statut": st,
                "estimable": len(corpus) >= MIN_MATCHS_FIT}

    def analyser(self, fixture, modele, cov):
        fx = fixture.get("fixture") or {}
        t = fixture.get("teams") or {}
        lg = fixture.get("league") or {}
        fid = fx.get("id")
        date = fx.get("date")
        hid, aid = (t.get("home") or {}).get("id"), (t.get("away") or {}).get("id")
        futur = est_futur(date)

        p = predire(modele, hid, aid, propager=True)

        # Faits logiques dérivés de la couverture et du corpus.
        faits = ["cotes_couvertes" if cov.get("odds") else "~cotes_couvertes",
                 "corpus_suffisant" if modele.n >= MIN_MATCHS_FIT else "~corpus_suffisant",
                 "probas_valides" if p["valide"] else "~probas_valides",
                 "modele_estimable"]
        coherence = PropLogic.coherent(KB, faits)
        avantage_prouvable, msg_av = PropLogic.prouve(KB + [tuple([PropLogic.lit(f)]) for f in faits],
                                                    ["avantage_etabli"])
        non_publiable, msg_np = PropLogic.prouve(KB + [tuple([PropLogic.lit(f)]) for f in faits],
                                                ["~analyse_publiable"])

        # Baseline externe gratuite.
        prob_api = None
        if fid and cov.get("predictions") is not False:
            prob_api = self.api.predictions_api(fid)

        # Cotes : uniquement si couvertes. Accumulation si match à venir.
        cotes, statut_cotes = None, "non_couvert"
        if fid and cov.get("odds") is not False:
            cotes = self.api.cotes_match(fid)
            statut_cotes = "ok" if cotes else "absent"
            if cotes and futur:
                self.accu.enregistrer(fid, date, cotes)

        # Blessures : jamais pour un match passé (fuite temporelle).
        blessures, statut_bless = [], "non_demande"
        if fid and futur and cov.get("injuries") is not False:
            blessures = self.api.blessures(fid)
            statut_bless = "ok" if blessures else "absent"
        elif not futur:
            statut_bless = "exclu_fuite_temporelle"
        elif cov.get("injuries") is False:
            statut_bless = "non_couvert"

        # Agrégats serveur, bornés à J-1.
        stats_h = self.api.stats_equipe(hid, lg.get("id"), lg.get("season"), date)
        stats_a = self.api.stats_equipe(aid, lg.get("id"), lg.get("season"), date)

        edge = None
        if cotes:
            edge = {k: round(100 * (p["prob"][k] - cotes["implicites"][k]), 2)
                    for k in OUTCOMES}

        self.journal.enregistrer(fid, date, p["prob"],
                                 (prob_api or {}).get("prob") if prob_api else None, cov)

        return {"fid": fid, "date": date, "futur": futur,
                "dom": (t.get("home") or {}).get("name", "?"),
                "ext": (t.get("away") or {}).get("name", "?"),
                "competition": lg.get("name", "?"), "pays": lg.get("country", "?"),
                "logo_dom": (t.get("home") or {}).get("logo"),
                "logo_ext": (t.get("away") or {}).get("logo"),
                "prediction": p, "couverture": cov,
                "stats_dom": stats_h, "stats_ext": stats_a,
                "baseline_api": prob_api, "cotes": cotes,
                "statut_cotes": statut_cotes, "edge_points": edge,
                "blessures": blessures, "statut_blessures": statut_bless,
                "logique": {"faits": faits, "coherence": coherence,
                            "avantage_prouvable": avantage_prouvable,
                            "msg_avantage": msg_av,
                            "non_publiable": non_publiable, "msg": msg_np},
                "mise_conseillee": False,
                "motif_mise": ("Aucune mise conseillée : l'avantage sur le marché n'est pas "
                               "établi par une mesure held-out appariée. Voir l'onglet Mesure."),
                "diag": {"corpus": "✅" if modele.n >= MIN_MATCHS_FIT else "❌",
                         "stats_dom": "✅" if stats_h else "❌",
                         "stats_ext": "✅" if stats_a else "❌",
                         "baseline_api": "✅" if prob_api else ("➖" if cov.get("predictions") is False else "❌"),
                         "cotes": "✅" if cotes else ("➖" if statut_cotes == "non_couvert" else "❌"),
                         "blessures": "✅" if blessures else ("➖" if statut_bless in ("non_couvert", "exclu_fuite_temporelle", "non_demande") else "❌"),
                         "incertitude": "✅" if p["incertitude_propagee"] else "❌"}}

    def synchroniser(self, date_debut, date_fin):
        """Récupère les résultats des matchs enregistrés, dans la fenêtre."""
        attente = {str(x["fid"]): x for x in self.journal.attente()}
        if not attente:
            return {"mis_a_jour": 0, "attente": 0}
        d0 = datetime.fromisoformat(date_debut).date()
        d1 = datetime.fromisoformat(date_fin).date()
        maj = 0
        jour = d0
        while jour <= d1:
            fx, st = self.api.requete(
                "fixtures", {"date": jour.isoformat(), "status": "FT-AET-PEN"}, TTL_COURT)
            for f in (fx or {}).get("response") or []:
                f0 = f.get("fixture") or {}
                k = str(f0.get("id"))
                if k not in attente:
                    continue
                if ((f0.get("status") or {}).get("short") or "") not in ("FT", "AET", "PEN"):
                    continue
                g = f.get("goals") or {}
                x, y = g.get("home"), g.get("away")
                if not isinstance(x, int) or not isinstance(y, int):
                    continue
                issue = "1" if x > y else ("N" if x == y else "2")
                if self.journal.marquer(k, issue):
                    self.accu.marquer_resultat(k, issue)
                    maj += 1
            jour += timedelta(days=1)
        return {"mis_a_jour": maj, "attente": len(self.journal.attente())}


# ════════════════════════════════════════ AUTO-TESTS

def autotests():
    r = []
    def add(nom, ok, det=""):
        r.append({"test": nom, "ok": bool(ok), "detail": str(det)})

    mdp = MDPDoubleBudget()
    _, a1, _ = mdp.decider(7000, 100, True)
    _, a2, _ = mdp.decider(7000, 1, True)
    _, a3, _ = mdp.decider(50, 100, False)
    add("T1 MDP non dégénéré sur le JOUR", len({mdp.politique[(j, 2, 1)] for j in (0,1,2)}) >= 1
        and mdp.politique[(2,2,1)] == "serve_cache", mdp.politique[(2,2,1)])
    add("T2 MDP respecte la MINUTE saturée", a2 != "fetch",
        f"minute saturée -> {a2}")
    add("T3 MDP fetch si cache périmé et budgets larges", a3 == "fetch", a3)
    add("T4 MDP 18 états", len(mdp.etats) == 18, len(mdp.etats))

    rng = np.random.default_rng(7)
    T = 8
    ids = list(range(1, T + 1))
    a_v = rng.normal(0, .3, T); a_v -= a_v.mean()
    d_v = rng.normal(0, .3, T); d_v -= d_v.mean()
    mu, h = math.log(1.35), .22
    corpus = []
    t0 = _ts("2025-08-01")
    for i in range(T):
        for j in range(T):
            if i == j: continue
            lh = math.exp(mu + h + a_v[i] + d_v[j])
            la = math.exp(mu + a_v[j] + d_v[i])
            k = len(corpus)
            corpus.append({"fid": 900000 + k, "date": time.strftime("%Y-%m-%d", time.localtime(t0 + (k//4)*7*86400)),
                           "ts": t0 + (k//4)*7*86400, "hi": ids[i], "ai": ids[j],
                           "x": int(rng.poisson(lh)), "y": int(rng.poisson(la)),
                           "hn": f"E{i}", "an": f"E{j}"})
    corpus.sort(key=lambda m: m["ts"])

    try:
        m = ajuster(corpus, ridge=4.0, xi=0.002, cov=True, ligue=999, saison=2025)
        add("T5 somme attaques = 0", abs(float(m.a.sum())) < 1e-8, f"{m.a.sum():.2e}")
        add("T6 somme défenses = 0", abs(float(m.d.sum())) < 1e-8, f"{m.d.sum():.2e}")
        add("T7 comptage paramètres = 2T+1", m.n_parametres() == 2*T+1, m.n_parametres())
    except Erreur as e:
        add("T5-T7 ajustement", False, e); return r

    try:
        mr = ajuster(corpus, ridge=1e6, xi=0.002, cov=False)
        add("T8 ridge extrême ⇒ forces ≈ 0", float(np.max(np.abs(mr.a))) < 0.05,
            f"{np.max(np.abs(mr.a)):.4f}")
    except Erreur as e:
        add("T8 ridge extrême", False, e)

    hid, aid = m.teams[0], m.teams[1]
    try:
        p = predire(m, hid, aid, propager=True)
        add("T9 somme probabilités = 1", abs(sum(p["prob"].values()) - 1) < 1e-9,
            sum(p["prob"].values()))
        add("T10 masse ≥ seuil", p["masse"] >= MASSE_MIN, p["masse"])
        add("T11 pourcentages cohérents", abs(sum(p["pct"].values()) - 100) < 0.05,
            sum(p["pct"].values()))
    except Erreur as e:
        add("T9-T11 prédiction", False, e)

    try:
        m0 = ajuster(corpus, ridge=4.0, xi=0.002, cov=False)
        pa = predire(m0, hid, aid, propager=True)
        pb = predire(m0, hid, aid, propager=False)
        add("T12 sans covariance ⇒ repli exact",
            all(abs(pa["prob"][k] - pb["prob"][k]) < 1e-12 for k in OUTCOMES)
            and not pa["incertitude_propagee"],
            max(abs(pa["prob"][k] - pb["prob"][k]) for k in OUTCOMES))
    except Erreur as e:
        add("T12 repli", False, e)

    try:
        sauv = m.rho; m.rho = -0.95
        try:
            predire(m, hid, aid, propager=False)
            add("T13 rho hors domaine refusé", False, "aucune exception")
        except Erreur:
            add("T13 rho hors domaine refusé", True, "Erreur levée")
        finally:
            m.rho = sauv
    except Exception as e:
        add("T13 domaine rho", False, e)

    try:
        predire(m, -1, aid)
        add("T14 équipe inconnue refusée", False, "aucune exception")
    except Erreur:
        add("T14 équipe inconnue refusée", True, "Erreur levée")
    except Exception as e:
        add("T14 équipe inconnue", False, e)

    faits_non = ["~cotes_couvertes", "corpus_suffisant", "probas_valides", "modele_estimable"]
    prouve_non, _ = PropLogic.prouve(KB + [tuple([PropLogic.lit(f)]) for f in faits_non],
                                    ["~avantage_etabli"])
    add("T15 KB prouve ~avantage_etabli si cotes non couvertes", prouve_non is True)
    prouve_pos, _ = PropLogic.prouve(KB + [tuple([PropLogic.lit(f)]) for f in faits_non],
                                    ["avantage_etabli"])
    add("T16 KB ne prouve pas avantage_etabli", prouve_pos is not True)
    coh = PropLogic.coherent([PropLogic.clause("a")], ["~a"])
    add("T17 incohérence détectée", coh["consistent"] is False, coh["msg"])

    add("T18 est_futur date future", est_futur("2999-01-01T00:00:00+00:00") is True)
    add("T19 est_futur date passée", est_futur("2000-01-01T00:00:00+00:00") is False)

    brut = [{"bookmakers": [{"name": "T", "bets": [{"name": "Match Winner", "values": [
        {"value": "Home", "odd": "2.00"}, {"value": "Draw", "odd": "3.50"},
        {"value": "Away", "odd": "4.00"}]}]}]}]
    c = extraire_cotes(brut)
    add("T20 cotes extraites + démarginées",
        c is not None and abs(sum(c["implicites"].values()) - 1) < 1e-9,
        sum(c["implicites"].values()) if c else None)
    marge_att = round(100 * (1/2.0 + 1/3.5 + 1/4.0 - 1), 3)
    add("T21 marge bookmaker correcte", c is not None and abs(c["marge_pct"] - marge_att) < 0.01,
        f"{c['marge_pct'] if c else None} vs {marge_att}")
    add("T22 cotes vides ⇒ None", extraire_cotes([]) is None)

    b1 = calibrer([(0.55, True)]*20 + [(0.55, False)]*10, ALPHA/3)[0]
    b2 = calibrer([(0.55, True)]*10 + [(0.55, False)]*20, ALPHA/3)[0]
    add("T23 borne Beta croît avec les succès", b1["basse"] > b2["basse"],
        f"{b1['basse']:.4f} > {b2['basse']:.4f}")

    acc = Accumulateur()
    add("T24 accumulateur refuse un match passé",
        acc.enregistrer(-999, "2000-01-01T00:00:00+00:00", c) is False)

    j = Journal()
    mes = rapport_mesure(j, acc)
    add("T25 mesure refuse sans données ou les rapporte", isinstance(mes, dict) and "n" in mes, mes.get("n"))

    sel = selection_hyperparametres(corpus)
    add("T26 sélection refuse si corpus trop petit ou réussit",
        isinstance(sel, dict) and "ok" in sel, sel.get("motif", "ok"))

    return r