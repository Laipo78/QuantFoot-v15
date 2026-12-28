"""
QuantFoot v18 — Moteur d'analyse prédictive football (SANS cotes).

Le modèle est pur : basé uniquement sur les données sportives.
"""
from __future__ import annotations

import io, csv, json, math, time, hashlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import requests

__version__ = "18.1"

BASE = Path(__file__).resolve().parent
CACHE = BASE / "cache"
STORE = BASE / "data"
for _d in (CACHE, STORE):
    try:
        _d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass

ISSUES = ("1", "N", "2")
MAX_BUTS, MASSE_MIN, MOYENNE_LIGUE = 14, 0.99, 1.35
PRIOR_K, HOME_ADV, N_FORME, MIN_MATCHS_EQUIPE = 6.0, 1.12, 12, 3
H2H_DEMIE_VIE_ANS, H2H_K_PRUDENCE, H2H_BORNE, POIDS_H2H_DEFAUT = 3.0, 5.0, 0.35, 0.15
ENJEU_FENETRE_PTS, ENJEU_PLANCHER_COUPE, ENJEU_BORNE_CORRECTIF, POIDS_ENJEU_DEFAUT = 9.0, 70.0, 0.25, 0.10
COACH_K_PRUDENCE = 8.0
DIXON_COLES_RHO = -0.08
DEMI_VIE_JOURS = 60.0
TTL_COURT, TTL_NORMAL, TTL_LONG = 300, 3600, 86400

LIGUES_API = {39: "Angleterre — Premier League", 40: "Angleterre — Championship", 140: "Espagne — Liga",
              135: "Italie — Serie A", 78: "Allemagne — Bundesliga", 61: "France — Ligue 1",
              88: "Pays-Bas — Eredivisie", 94: "Portugal — Primeira Liga",
              2: "Ligue des champions", 3: "Ligue Europa"}
LIGUES_HISTORIQUE = {"E0": "Angleterre — Premier League", "E1": "Angleterre — Championship",
                     "SP1": "Espagne — Liga", "I1": "Italie — Serie A",
                     "D1": "Allemagne — Bundesliga", "F1": "France — Ligue 1",
                     "N1": "Pays-Bas — Eredivisie", "P1": "Portugal — Primeira Liga",
                     "SC0": "Écosse — Premiership", "B1": "Belgique — Jupiler Pro League"}
PROFILS_STRUCT = {
    "offensif": "Cherche à marquer beaucoup, accepte de concéder. Matchs souvent ouverts.",
    "controle": "Veut le ballon et construit. Dépend de sa capacité à casser un bloc bas.",
    "equilibre": "Pas de parti pris marqué : s'adapte à l'adversaire.",
    "bloc bas": "Défend bas et procède en transitions. Dangereux contre les équipes qui poussent."}
SCENARIOS = {
    ("offensif", "bloc bas"): ("Match de transitions", "L'un pousse et laisse des espaces, l'autre procède en contre."),
    ("bloc bas", "offensif"): ("Match de transitions", "Le domicile attend, le visiteur pousse."),
    ("offensif", "offensif"): ("Match ouvert", "Deux équipes tournées vers l'avant : beaucoup d'occasions."),
    ("bloc bas", "bloc bas"): ("Match fermé", "Deux blocs compacts : peu d'espaces, peu de buts."),
    ("controle", "bloc bas"): ("Siège", "Le contrôle attaque un bloc regroupé. Risque : le contre et le nul."),
    ("bloc bas", "controle"): ("Siège inversé", "Le visiteur garde le ballon, le domicile attend."),
    ("controle", "controle"): ("Duel de possession", "Beaucoup de ballon, peu de verticalité."),
    ("offensif", "controle"): ("Attaque contre construction", "Le contrôle doit résister au pressing."),
    ("controle", "offensif"): ("Construction contre attaque", "Miroir du cas précédent."),
    ("equilibre", "equilibre"): ("Match sans profil dominant", "Deux équipes adaptables.")}
TIERS = ("haut", "milieu", "bas")
TIERS_FR = {"haut": "le haut du tableau", "milieu": "le milieu de tableau", "bas": "le bas du tableau"}


class Erreur(Exception):
    pass


# ═══════════════════════════ CALCULS ═══════════════════════════
def poisson_pmf(k, lam):
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return math.exp(k * math.log(lam) - lam - math.lgamma(k + 1))


def nb_pmf(k, alpha, beta):
    if alpha <= 0 or beta <= 0 or k < 0:
        return 0.0
    return math.exp(
        math.lgamma(alpha + k) - math.lgamma(alpha) - math.lgamma(k + 1)
        + alpha * math.log(beta / (beta + 1.0)) + k * math.log(1.0 / (beta + 1.0)))


def variance_produit(alphas):
    r = 1.0
    for a in alphas:
        if a <= 0:
            raise Erreur("paramètre invalide")
        r *= 1.0 + 1.0 / a
    return r - 1.0


def log_loss(p):
    return -math.log(max(1e-12, min(1.0, p)))


def brier(probs, res):
    return sum((probs[o] - (1.0 if o == res else 0.0)) ** 2 for o in ISSUES)


def _clamp01(x):
    return max(0.0, min(1.0, x))


def _tau_dc(i, j, lh, le, rho):
    if rho == 0.0:
        return 1.0
    if i == 0 and j == 0:
        return max(1e-6, 1.0 - lh * le * rho)
    if i == 0 and j == 1:
        return max(1e-6, 1.0 + lh * rho)
    if i == 1 and j == 0:
        return max(1e-6, 1.0 + le * rho)
    if i == 1 and j == 1:
        return max(1e-6, 1.0 - rho)
    return 1.0


def chances_depuis_lambdas(lh, le, vh=0.0, ve=0.0, incertitude=True, rho=0.0):
    if not (0 < lh < 12 and 0 < le < 12):
        return None
    if incertitude and vh > 0 and ve > 0:
        ah, bh = 1.0 / vh, (1.0 / vh) / lh
        ae, be = 1.0 / ve, (1.0 / ve) / le
        gh = [nb_pmf(i, ah, bh) for i in range(MAX_BUTS + 1)]
        ge = [nb_pmf(j, ae, be) for j in range(MAX_BUTS + 1)]
    else:
        gh = [poisson_pmf(i, lh) for i in range(MAX_BUTS + 1)]
        ge = [poisson_pmf(j, le) for j in range(MAX_BUTS + 1)]
    p1 = pn = p2 = plus = masse = 0.0
    for i in range(MAX_BUTS + 1):
        for j in range(MAX_BUTS + 1):
            p = gh[i] * ge[j] * _tau_dc(i, j, lh, le, rho)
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
    return {"chances": {"1": p1 / masse, "N": pn / masse, "2": p2 / masse},
            "plus_2_5": plus / masse, "masse": masse}


# ═══════════════════════════ BILANS & TIERS ═══════════════════════════
def bilan_matchs(matchs):
    if not matchs:
        return None
    n = len(matchs)
    v = sum(1 for bm, bp in matchs if bm > bp)
    nu = sum(1 for bm, bp in matchs if bm == bp)
    pts = 3 * v + nu
    return {"n": n, "victoires": v, "nuls": nu, "defaites": n - v - nu,
            "taux_victoire": round(100 * v / n, 1), "pts_par_match": round(pts / n, 2),
            "gf_par_match": round(sum(bm for bm, _ in matchs) / n, 2),
            "ga_par_match": round(sum(bp for _, bp in matchs) / n, 2)}


def tier_of(rank, n):
    if not rank or not n:
        return None
    if rank <= n / 3:
        return "haut"
    if rank > 2 * n / 3:
        return "bas"
    return "milieu"


def performance_par_niveau(adversaires, historique, rang_par_nom, n_equipes):
    out = {t: None for t in TIERS}
    if not adversaires or not historique or not rang_par_nom or not n_equipes:
        return out
    buckets = {t: [] for t in TIERS}
    for adv, score in zip(adversaires, historique):
        t = tier_of(rang_par_nom.get(adv), n_equipes)
        if t:
            buckets[t].append(score)
    for t in TIERS:
        out[t] = bilan_matchs(buckets[t])
    return out


def phrase_performance(nom, perf, tier_adversaire):
    if not perf or not any(perf.values()):
        return f"Pas assez de matchs classés pour juger {nom} par niveau d'adversaire."
    parts = []
    for t in TIERS:
        b = perf[t]
        if b and b["n"] >= 2:
            parts.append(f"{b['taux_victoire']:.0f} % de victoires contre {TIERS_FR[t]} ({b['n']} matchs)")
    if not parts:
        return f"Pas assez de matchs classés pour juger {nom}."
    base = f"{nom} : " + ", ".join(parts) + "."
    if tier_adversaire and perf.get(tier_adversaire):
        b = perf[tier_adversaire]
        base += (f" L'adversaire du jour est dans {TIERS_FR[tier_adversaire]} : "
                 f"{b['taux_victoire']:.0f} % de victoires et {b['pts_par_match']:.1f} pts/match "
                 f"historiques contre ce niveau.")
    return base


# ═══════════════════════════ MODÈLE ═══════════════════════════
@dataclass
class Force:
    matchs: int = 0
    buts_marques: int = 0
    buts_pris: int = 0
    attaque: float = MOYENNE_LIGUE
    defense: float = MOYENNE_LIGUE
    forme: List[str] = field(default_factory=list)


def _poids_temporels(dates, date_ref, demi_vie_jours):
    if not dates or demi_vie_jours <= 0:
        return [1.0] * (len(dates) or 0)
    try:
        ref = datetime.fromisoformat(str(date_ref)[:10]) if date_ref else datetime.now()
    except (TypeError, ValueError):
        return [1.0] * len(dates)
    w = []
    for d in dates:
        try:
            dd = datetime.fromisoformat(str(d)[:10])
            jours = max(0, (ref - dd).days)
            w.append(math.exp(-0.693 * jours / demi_vie_jours))
        except (TypeError, ValueError):
            w.append(1.0)
    return w


class ModeleButs:
    def __init__(self, prior_k=PRIOR_K, home_adv=HOME_ADV, n_forme=N_FORME, incertitude=True,
                 rho=0.0, split_home_away=False, demi_vie_jours=DEMI_VIE_JOURS):
        self.prior_k, self.home_adv, self.n_forme = float(prior_k), float(home_adv), int(n_forme)
        self.incertitude = bool(incertitude)
        self.rho = float(rho)
        self.split_home_away = bool(split_home_away)
        self.demi_vie_jours = float(demi_vie_jours)
        self.hist: Dict[str, List[Tuple[int, int]]] = {}
        self.hist_dom: Dict[str, List[Tuple[int, int]]] = {}
        self.hist_ext: Dict[str, List[Tuple[int, int]]] = {}
        self.adversaires: Dict[str, List[str]] = {}
        self.dates: Dict[str, List[str]] = {}
        self.dates_dom: Dict[str, List[str]] = {}
        self.dates_ext: Dict[str, List[str]] = {}
        self.mu = MOYENNE_LIGUE
        self._n = 0
        self._buts = 0

    def enregistrer(self, dom, ext, bd, be, date=None):
        self.hist.setdefault(dom, []).append((bd, be))
        self.hist.setdefault(ext, []).append((be, bd))
        self.hist_dom.setdefault(dom, []).append((bd, be))
        self.hist_ext.setdefault(ext, []).append((be, bd))
        self.adversaires.setdefault(dom, []).append(ext)
        self.adversaires.setdefault(ext, []).append(dom)
        if date:
            self.dates.setdefault(dom, []).append(date)
            self.dates.setdefault(ext, []).append(date)
            self.dates_dom.setdefault(dom, []).append(date)
            self.dates_ext.setdefault(ext, []).append(date)
        self._n += 1
        self._buts += bd + be
        if self._n >= 10:
            self.mu = max(0.4, self._buts / (2.0 * self._n))

    def force(self, equipe, context=None, date_ref=None):
        if context == "dom":
            h = self.hist_dom.get(equipe, [])
            dates = self.dates_dom.get(equipe, [])
        elif context == "ext":
            h = self.hist_ext.get(equipe, [])
            dates = self.dates_ext.get(equipe, [])
        else:
            h = self.hist.get(equipe, [])
            dates = self.dates.get(equipe, [])
        h = h[-self.n_forme:]
        dates = dates[-self.n_forme:] if dates else []
        n = len(h)
        if n == 0:
            return Force(matchs=0, attaque=self.mu, defense=self.mu)
        w = _poids_temporels(dates, date_ref, self.demi_vie_jours) if len(dates) == n else [1.0] * n
        W = sum(w) or 1.0
        bm = sum(wi * x for wi, (x, _) in zip(w, h))
        bp = sum(wi * y for wi, (_, y) in zip(w, h))
        k = self.prior_k
        f = Force(matchs=n, buts_marques=sum(x for x, _ in h), buts_pris=sum(y for _, y in h),
                  attaque=(self.mu * k + bm) / (k + W),
                  defense=(self.mu * k + bp) / (k + W))
        f.forme = ["V" if x > y else ("N" if x == y else "D") for x, y in h[-5:]]
        return f

    def fatigue(self, equipe, date_ref, dv=5, fen=21):
        return calculer_fatigue(self.dates.get(equipe, []), date_ref, dv, fen)

    def lambdas(self, dom, ext, date_ref=None):
        if len(self.hist.get(dom, [])) < MIN_MATCHS_EQUIPE or \
           len(self.hist.get(ext, [])) < MIN_MATCHS_EQUIPE:
            return None
        if self.split_home_away:
            fh = self.force(dom, "dom", date_ref)
            fa = self.force(ext, "ext", date_ref)
        else:
            fh = self.force(dom, None, date_ref)
            fa = self.force(ext, None, date_ref)
        return (fh.attaque * fa.defense / self.mu * self.home_adv,
                fa.attaque * fh.defense / self.mu, fh, fa)

    def variances(self, fh, fa):
        vh = variance_produit([self.mu * self.prior_k + fh.buts_marques,
                               self.mu * self.prior_k + fa.buts_pris])
        ve = variance_produit([self.mu * self.prior_k + fa.buts_marques,
                               self.mu * self.prior_k + fh.buts_pris])
        return vh, ve

    def predire(self, dom, ext, delta=0.0, date_ref=None):
        base = self.lambdas(dom, ext, date_ref=date_ref)
        if base is None:
            return None
        lh, le, fh, fa = base
        if delta:
            lh *= math.exp(delta / 2.0)
            le *= math.exp(-delta / 2.0)
        vh, ve = self.variances(fh, fa)
        ch = chances_depuis_lambdas(lh, le, vh, ve, self.incertitude, rho=self.rho)
        if ch is None:
            if delta:  # Tentative sans delta
                return self.predire(dom, ext, 0.0, date_ref=date_ref)
            return None
        ch.update({"buts_dom": lh, "buts_ext": le, "ecart": lh - le,
                   "force_dom": fh, "force_ext": fa,
                   "mu": self.mu, "var_rel": (vh, ve), "delta": delta})
        return ch


def niveau_ecart(P):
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


# ═══════════════════════════ CLASSEMENT & ENJEU ═══════════════════════════
def _aplatir_classement(brut):
    table = []
    for ent in brut or []:
        for g in ((ent.get("league") or {}).get("standings") or []):
            for e in g or []:
                table.append(e)
    table.sort(key=lambda e: e.get("rank") or 999)
    return table


def table_classement(brut):
    return _aplatir_classement(brut)


def rang_par_nom(table):
    return {(e.get("team") or {}).get("name"): e.get("rank")
            for e in table or [] if (e.get("team") or {}).get("name")}


def moyenne_pts_classement(table):
    tp = sum(e.get("points") or 0 for e in table or [])
    tm = sum(((e.get("all") or {}).get("played")) or 0 for e in table or [])
    return (tp / tm) if tm else MOYENNE_LIGUE


def analyse_enjeu(brut, team_id, type_ligue="League", places_europe=5, nb_relegues=3):
    table = _aplatir_classement(brut)
    if not table:
        return None
    idx = next((i for i, e in enumerate(table)
                if (e.get("team") or {}).get("id") == team_id), None)
    if idx is None:
        return None
    n = len(table)
    total = 2 * (n - 1)
    e = table[idx]
    pts = e.get("points") or 0
    played = ((e.get("all") or {}).get("played")) or 0
    restants = max(0, total - played)
    R = 3 * restants
    pos = idx + 1

    def pts_at(i):
        return (table[i].get("points") or 0) if 0 <= i < n else 0

    rel_start, europe_end = n - nb_relegues + 1, min(places_europe, n)
    dr = [x.get("rank") for x in table if "relegation" in str(x.get("description") or "").lower()]
    de = [x.get("rank") for x in table
          if any(k in str(x.get("description") or "").lower()
                 for k in ("champions", "europa", "conference", "qualification"))]
    if dr:
        rel_start = min(dr)
    if de:
        europe_end = max(de)

    if pos >= rel_start:
        ecart_sortie = pts_at(rel_start - 2) - pts if rel_start - 2 >= 0 else 0
        condamne = ecart_sortie > R
        maintien = 20.0 if condamne else 100.0
        lib_m = "condamné (match pour l'honneur)" if condamne else "dans la zone rouge"
    else:
        marge = pts - pts_at(rel_start - 1)
        maintien = 0.0 if marge > R else 100.0 * _clamp01(1 - marge / ENJEU_FENETRE_PTS)
        lib_m = "menacé par la relégation" if maintien > 15 else "maintien acquis"

    if pos == 1:
        avance = pts - pts_at(1) if n > 1 else 0
        titre = 0.0 if avance > R else 100.0 * _clamp01(1 - avance / ENJEU_FENETRE_PTS)
        lib_t = "titre acquis" if titre == 0 else "leader, défend sa place"
    else:
        retard = pts_at(0) - pts
        titre = 0.0 if retard > R else 100.0 * _clamp01(1 - retard / ENJEU_FENETRE_PTS)
        lib_t = "hors course pour le titre" if titre == 0 else "en course pour le titre"

    if pos <= europe_end:
        if europe_end < n:
            marge_e = pts - pts_at(europe_end)
            europe = 0.0 if marge_e > R else 100.0 * _clamp01(1 - marge_e / ENJEU_FENETRE_PTS)
        else:
            europe = 0.0
        lib_e = "place européenne à défendre" if europe > 15 else "place européenne acquise"
    else:
        retard_e = pts_at(europe_end - 1) - pts
        europe = 0.0 if retard_e > R else 100.0 * _clamp01(1 - retard_e / ENJEU_FENETRE_PTS)
        lib_e = "en course pour l'Europe" if europe > 15 else "hors course européenne"

    scores = {"maintien": maintien, "titre": titre, "europe": europe}
    objectif = max(scores, key=scores.get)
    enjeu = scores[objectif]
    if enjeu < 15:
        objectif, lib = "aucun", "milieu de tableau sans objectif immédiat"
    else:
        lib = {"maintien": lib_m, "titre": lib_t, "europe": lib_e}[objectif]

    est_coupe = str(type_ligue or "").lower() == "cup"
    if est_coupe:
        enjeu = max(enjeu, ENJEU_PLANCHER_COUPE)
        if objectif == "aucun":
            objectif, lib = "coupe", "match à élimination directe"

    return {"score": round(enjeu, 0), "objectif": objectif, "libelle": lib,
            "detail": {k: round(v, 0) for k, v in scores.items()},
            "position": pos, "points": pts, "matchs_restants": restants,
            "points_restants": R, "coupe": est_coupe}


def correctif_enjeu(ed, ee, poids=POIDS_ENJEU_DEFAUT):
    if not ed or not ee or poids <= 0:
        return 0.0
    diff = (ed["score"] - ee["score"]) / 100.0
    return max(-ENJEU_BORNE_CORRECTIF, min(ENJEU_BORNE_CORRECTIF, poids * diff))


def phrase_enjeu(dom, ext, ed, ee):
    if not ed or not ee:
        return ""
    d, x = ed["score"], ee["score"]
    if abs(d - x) >= 30:
        fort, faible = (dom, ext) if d > x else (ext, dom)
        fe = ed if d > x else ee
        we = ee if d > x else ed
        return (f"Asymétrie d'enjeu : {fort} joue gros ({fe['libelle']}, {fe['score']:.0f}/100) "
                f"tandis que {faible} a peu à gagner ({we['libelle']}, {we['score']:.0f}/100).")
    if d >= 70 and x >= 70:
        return f"Match à très fort enjeu des deux côtés ({dom} {d:.0f}/100, {ext} {x:.0f}/100)."
    if d <= 20 and x <= 20:
        return f"Enjeu faible pour les deux équipes : ni {dom} ni {ext} n'ont grand-chose à jouer."
    return (f"Enjeu comparable : {dom} {d:.0f}/100 ({ed['libelle']}), "
            f"{ext} {x:.0f}/100 ({ee['libelle']}).")


# ═══════════════════════════ H2H ═══════════════════════════
def analyse_h2h(brut, hid, aid, date_ref=None):
    if not brut or not hid or not aid:
        return None
    ref = None
    if date_ref:
        try:
            ref = datetime.fromisoformat(str(date_ref)[:10])
        except (TypeError, ValueError):
            ref = None
    if ref is None:
        ref = datetime.now()
    vd = vn = ve = 0
    bd_tot = be_tot = 0.0
    w_diff = w_sum = 0.0
    ages = []
    derniers = []
    for m in brut:
        fx = m.get("fixture") or {}
        t = m.get("teams") or {}
        g = m.get("goals") or {}
        mhid, maid = (t.get("home") or {}).get("id"), (t.get("away") or {}).get("id")
        gh, ga = g.get("home"), g.get("away")
        statut = ((fx.get("status") or {}).get("short") or "")
        if statut not in ("FT", "AET", "PEN") or gh is None or ga is None:
            continue
        if str(fx.get("date") or "")[:10] >= ref.date().isoformat():
            continue
        if mhid == hid and maid == aid:
            b_dom, b_ext = gh, ga
        elif mhid == aid and maid == hid:
            b_dom, b_ext = ga, gh
        else:
            continue
        d = str(fx.get("date") or "")[:10]
        try:
            dm = datetime.fromisoformat(d)
            age = max(0.0, (ref - dm).days / 365.25)
        except (TypeError, ValueError):
            continue
        poids = math.exp(-0.693 * age / H2H_DEMIE_VIE_ANS)
        vd += int(b_dom > b_ext)
        vn += int(b_dom == b_ext)
        ve += int(b_dom < b_ext)
        bd_tot += b_dom
        be_tot += b_ext
        w_diff += poids * (b_dom - b_ext)
        w_sum += poids
        ages.append(age)
        derniers.append({"date": d, "score": f"{b_dom}-{b_ext}"})
    n = vd + vn + ve
    if n == 0:
        return None
    derniers.sort(key=lambda x: x["date"], reverse=True)
    bete = None
    if n >= 4:
        if vd / n >= 0.70:
            bete = {"cote": "dom", "taux": round(100 * vd / n, 0)}
        elif ve / n >= 0.70:
            bete = {"cote": "ext", "taux": round(100 * ve / n, 0)}
    serres = sum(1 for x in derniers
                 if abs(int(x["score"].split("-")[0]) - int(x["score"].split("-")[1])) <= 1) / n >= 0.70
    return {"n": n, "vict_dom": vd, "nuls": vn, "vict_ext": ve,
            "buts_dom_par_match": round(bd_tot / n, 2),
            "buts_ext_par_match": round(be_tot / n, 2),
            "diff_pondere": (w_diff / w_sum) if w_sum > 0 else 0.0,
            "age_moyen_ans": round(sum(ages) / len(ages), 1),
            "bete_noire": bete, "souvent_serres": bool(serres),
            "derniers": derniers[:6]}


def correctif_h2h(h, poids=POIDS_H2H_DEFAUT):
    if not h or poids <= 0:
        return 0.0
    n = h["n"]
    b = poids * h["diff_pondere"] * (n / (n + H2H_K_PRUDENCE))
    return max(-H2H_BORNE, min(H2H_BORNE, b))


def phrase_h2h(dom, ext, h):
    if not h:
        return ""
    p = [f"Confrontations directes : {h['vict_dom']} v. {dom}, {h['nuls']} nul(s), "
         f"{h['vict_ext']} v. {ext} sur {h['n']}."]
    if h["bete_noire"]:
        qui = dom if h["bete_noire"]["cote"] == "dom" else ext
        p.append(f"{qui} fait figure de bête noire ({h['bete_noire']['taux']:.0f} %).")
    if h["souvent_serres"]:
        p.append("Ces duels sont souvent serrés.")
    if h["age_moyen_ans"] >= 3:
        p.append(f"Ces confrontations ont en moyenne {h['age_moyen_ans']:.0f} ans.")
    return " ".join(p)


# ═══════════════════════════ PROGRESSION / STRATÉGIE / CARTONS / FATIGUE ═══════════════════════════
def progression_equipe(historique, n=5):
    h = list(historique)
    if len(h) < 4:
        return None
    n = min(n, max(2, len(h) // 2))
    rec, prev = h[-n:], h[-2 * n:-n]
    if not prev:
        return None
    r, p = bilan_matchs(rec), bilan_matchs(prev)
    delta = r["pts_par_match"] - p["pts_par_match"]
    if delta > 0.4:
        tend, cls = "en progression", "up"
    elif delta < -0.4:
        tend, cls = "en recul", "down"
    else:
        tend, cls = "stable", "flat"
    return {"recent": r, "precedent": p, "delta_pts": round(delta, 2),
            "tendance": tend, "classe": cls, "n": n}


def stats_equipe_complete(api, team_id, league_id, season):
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
        formation = (sorted(lineups, key=lambda x: -(x.get("played") or 0))[0].get("formation") or None)
    y = (cards.get("yellowcards") or {}).get("total") or 0
    rd = (cards.get("redcards") or {}).get("total") or 0
    return {"played": played, "wins": (fx.get("wins") or {}).get("total") or 0,
            "draws": (fx.get("draws") or {}).get("total") or 0,
            "losses": (fx.get("loses") or {}).get("total") or 0,
            "gf_avg": float((g.get("for") or {}).get("average", {}).get("total") or 0),
            "ga_avg": float((g.get("against") or {}).get("average", {}).get("total") or 0),
            "clean_sheets": (fx.get("clean_sheet") or {}).get("total") or 0,
            "failed_to_score": (fx.get("failed_to_score") or {}).get("total") or 0,
            "yellow": y, "red": rd,
            "yellow_par_match": y / played, "red_par_match": rd / played,
            "formation": formation, "forme": r.get("form", "")}


def profil_structural(s):
    if not s:
        return None
    f = (s.get("formation") or "").strip()
    parts = [int(x) for x in f.split("-") if x.strip().isdigit()]
    ratio = s["gf_avg"] / max(s["ga_avg"], 0.1)
    cs = 100 * s["clean_sheets"] / max(s["played"], 1)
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
    return {"profil": base, "formation": f or "inconnue", "ratio_buts": round(ratio, 2),
            "clean_sheets_pct": round(cs, 0), "desc": PROFILS_STRUCT[base]}


def scenario_match(pd, pe):
    if not pd or not pe:
        return None
    cle = (pd["profil"], pe["profil"])
    titre, desc = SCENARIOS.get(cle, ("Duel mixte", "Profils différents sans schéma dominant."))
    return {"titre": titre, "description": desc,
            "profil_dom": pd["profil"], "profil_ext": pe["profil"]}


def risque_cartons(sd, se):
    if not sd or not se:
        return None
    y = sd["yellow_par_match"] + se["yellow_par_match"]
    r = sd["red_par_match"] + se["red_par_match"]
    score = min(100.0, (y / 4.0) * 70 + (r / 0.25) * 30)
    niveau, cls = ("élevé", "haut") if score >= 70 else \
                  ("modéré", "moyen") if score >= 45 else ("faible", "bas")
    return {"score": round(score, 1), "niveau": niveau, "classe": cls,
            "jaunes_dom": round(sd["yellow_par_match"], 2),
            "jaunes_ext": round(se["yellow_par_match"], 2),
            "rouges_dom": sd["red"], "rouges_ext": se["red"],
            "cumul_jaunes_par_match": round(y, 2)}


def calculer_fatigue(dates_matchs, date_ref, dv=5, fen=21):
    try:
        ref = datetime.fromisoformat(str(date_ref)[:10])
    except (TypeError, ValueError):
        return {"score": 0.0, "niveau": "inconnu", "matchs_fenetre": 0, "charge": 0.0}
    fenetre = timedelta(days=fen)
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
        charge += math.exp(-0.693 * delta / dv)
        n += 1
        jours.append(delta)
    score = min(100.0, (charge / 4.0) * 50)
    niveau = ("très fatiguée" if score >= 75 else
              "fatiguée" if score >= 55 else
              "correcte" if score >= 35 else "fraîche")
    return {"score": round(score, 1), "niveau": niveau, "matchs_fenetre": n,
            "charge": round(charge, 2), "derniers_matchs_jours": sorted(jours)[:5]}


def charger_approfondi(api, modele, dom, ext, hid, aid, lid, sea,
                       date_ref=None, moyenne_pts=MOYENNE_LIGUE,
                       utiliser_h2h=True, poids_h2h=POIDS_H2H_DEFAUT):
    sd = stats_equipe_complete(api, hid, lid, sea)
    se = stats_equipe_complete(api, aid, lid, sea)
    pd, pe = profil_structural(sd), profil_structural(se)
    h2h_brut = []
    if utiliser_h2h:
        try:
            h2h_brut = api.h2h(hid, aid, 10)
        except Erreur:
            h2h_brut = []
    return {"stats_dom": sd, "stats_ext": se, "profil_dom": pd, "profil_ext": pe,
            "scenario": scenario_match(pd, pe), "cartons": risque_cartons(sd, se),
            "progression_dom": progression_equipe(modele.hist.get(dom, [])) if modele else None,
            "progression_ext": progression_equipe(modele.hist.get(ext, [])) if modele else None,
            "h2h": analyse_h2h(h2h_brut, hid, aid, date_ref),
            "coach_dom": stats_coach(api, hid, dom, date_ref, moyenne_pts),
            "coach_ext": stats_coach(api, aid, ext, date_ref, moyenne_pts)}


# ═══════════════════════════ COACHS ═══════════════════════════
def indice_coach(bilan, moyenne_pts_ligue, k=COACH_K_PRUDENCE):
    if not bilan or not bilan["n"]:
        return None
    reg = (bilan["pts_par_match"] * bilan["n"] + moyenne_pts_ligue * k) / (bilan["n"] + k)
    return round(max(0.0, min(100.0, 100.0 * reg / 3.0)), 1)


def stats_coach(api, team_id, team_nom, date_ref, moyenne_pts_ligue):
    if not team_id:
        return None
    try:
        cs = api._get("coachs", {"team": int(team_id)}, TTL_LONG).get("response") or []
    except Erreur:
        return None
    if not cs:
        return None
    c = cs[0]
    debut = None
    for car in (c.get("career") or []):
        if (car.get("team") or {}).get("id") == team_id:
            debut = car.get("start")
            break
    ref = None
    try:
        ref = datetime.fromisoformat(str(date_ref)[:10])
    except (TypeError, ValueError):
        ref = datetime.now()
    if debut:
        try:
            from_date = datetime.fromisoformat(str(debut)[:10]).date().isoformat()
        except (TypeError, ValueError):
            from_date = (ref - timedelta(days=365)).date().isoformat()
    else:
        from_date = (ref - timedelta(days=365)).date().isoformat()
    to_date = ref.date().isoformat()
    try:
        fx = api._get("fixtures",
                      {"team": int(team_id), "from": from_date, "to": to_date, "status": "FT"},
                      TTL_LONG).get("response", []) or []
    except Erreur:
        fx = []
    oriented = []
    for m in fx:
        t = m.get("teams") or {}
        g = m.get("goals") or {}
        hn = (t.get("home") or {}).get("name")
        an = (t.get("away") or {}).get("name")
        gh, ga = g.get("home"), g.get("away")
        if gh is None or ga is None:
            continue
        if hn == team_nom:
            oriented.append((gh, ga))
        elif an == team_nom:
            oriented.append((ga, gh))
    bilan = bilan_matchs(oriented)
    trophees = 0
    try:
        trophees = len(api._get("trophies", {"coach": c.get("id")}, TTL_LONG).get("response") or [])
    except Erreur:
        trophees = 0
    return {"nom": c.get("name", "?"), "nationalite": c.get("nationality", "?"),
            "arrivee": debut,
            "depuis_ans": round((ref - datetime.fromisoformat(from_date)).days / 365.25, 1) if from_date else None,
            "bilan": bilan,
            "indice": indice_coach(bilan, moyenne_pts_ligue) if bilan else None,
            "trophees": trophees}


def phrase_coach(nom_equipe, c):
    if not c:
        return f"Entraîneur de {nom_equipe} : données indisponibles."
    b = c.get("bilan")
    if not b:
        return f"{c['nom']} dirige {nom_equipe}, mais aucun match terminé trouvé depuis son arrivée."
    return (f"{c['nom']} ({c['nationalite']}) est en poste depuis {c['depuis_ans']} an(s) : "
            f"{b['victoires']} v / {b['nuls']} n / {b['defaites']} d, soit {b['pts_par_match']:.2f} pts/match. "
            f"Indice régularisé : {c['indice']:.0f}/100. {c['trophees']} trophée(s) en carrière.")


# ═══════════════════════════ API ═══════════════════════════
class ApiFootball:
    BASE = "https://v3.football.api-sports.io"

    def __init__(self, cle):
        self.cle = (cle or "").strip()
        self.s = requests.Session()
        if self.cle:
            self.s.headers.update({"x-apisports-key": self.cle})
        self.restantes = None
        self.erreurs: List[str] = []

    def _err(self, m):
        self.erreurs = (self.erreurs + [str(m)[:160]])[-12:]

    def _cache_path(self, ep, pr):
        return CACHE / (hashlib.sha256((ep + json.dumps(pr, sort_keys=True)).encode()).hexdigest()[:32] + ".json")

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
                    raise Erreur("Quota API atteint. Réessayer plus tard.")
                time.sleep(2 ** k + 1)
                continue
            if r.status_code == 403:
                if k == 2:
                    raise Erreur("Clé API refusée. Vérifier le secret.")
                time.sleep(1)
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

    def matchs_du_jour(self, ds):
        return self._get("fixtures", {"date": ds, "timezone": "Africa/Abidjan"},
                         TTL_COURT).get("response", []) or []

    def saison(self, l, a):
        return self._get("fixtures", {"league": l, "season": a}, TTL_LONG).get("response", []) or []

    def classement(self, l, a):
        return self._get("standings", {"league": l, "season": a}, TTL_LONG).get("response", []) or []

    def h2h(self, t1, t2, n=10):
        if not t1 or not t2:
            return []
        return self._get("fixtures/headtohead",
                        {"h2h": f"{int(t1)}-{int(t2)}", "last": n},
                        TTL_LONG).get("response", []) or []


def matchs_termines_depuis_api(fx):
    out = []
    for f in fx or []:
        fx0 = f.get("fixture") or {}
        if ((fx0.get("status") or {}).get("short") or "") not in ("FT", "AET", "PEN"):
            continue
        t = f.get("teams") or {}
        g = f.get("goals") or {}
        bd, be = g.get("home"), g.get("away")
        dn, en = (t.get("home") or {}).get("name"), (t.get("away") or {}).get("name")
        d = str(fx0.get("date") or "")[:10]
        if not (dn and en and isinstance(bd, int) and isinstance(be, int) and len(d) == 10):
            continue
        out.append({"date": d, "dom": dn, "ext": en, "bd": bd, "be": be, "id": fx0.get("id")})
    out.sort(key=lambda m: m["date"])
    return out


def charger_saison_historique(code, saison):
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
        except (TypeError, ValueError, KeyError):
            continue
        dom = str(r.get("HomeTeam", "")).strip()
        ext = str(r.get("AwayTeam", "")).strip()
        if not dom or not ext:
            continue
        out.append({"date": d, "dom": dom, "ext": ext, "bd": bd, "be": be, "id": None})
    out.sort(key=lambda m: m["date"])
    if not out:
        raise Erreur("Aucun match exploitable dans ce CSV.")
    return out


# ═══════════════════════════ ANALYSE MATCH ═══════════════════════════
def analyser_match(modele, dom, ext, date_match=None,
                   h2h_brut=None, hid=None, aid=None,
                   utiliser_h2h=True, poids_h2h=POIDS_H2H_DEFAUT,
                   classement_brut=None, type_ligue="League",
                   utiliser_enjeu=False, poids_enjeu=POIDS_ENJEU_DEFAUT,
                   places_europe=5, nb_relegues=3) -> Dict:
    P_base = modele.predire(dom, ext, 0.0, date_ref=date_match)
    out = {"dom": dom, "ext": ext, "date": date_match,
           "modele": P_base, "modele_sans_correctifs": P_base,
           "progression_dom": None, "progression_ext": None,
           "h2h": None, "delta_h2h": 0.0,
           "enjeu_dom": None, "enjeu_ext": None, "delta_enjeu": 0.0,
           "perf_dom": None, "perf_ext": None,
           "tier_adv_dom": None, "tier_adv_ext": None,
           "_rang": None, "_n_eq": 0, "_moy_pts": MOYENNE_LIGUE}
    if P_base is None:
        out["motif"] = "historique insuffisant pour au moins une équipe"
        return out

    table = table_classement(classement_brut)
    rang = rang_par_nom(table)
    n_eq = len(table)
    moy_pts = moyenne_pts_classement(table)
    out["_rang"] = rang
    out["_n_eq"] = n_eq
    out["_moy_pts"] = moy_pts

    h = analyse_h2h(h2h_brut or [], hid, aid, date_match)
    out["h2h"] = h
    d_h2h = correctif_h2h(h, poids_h2h) if (utiliser_h2h and h) else 0.0
    ed = analyse_enjeu(classement_brut, hid, type_ligue, places_europe, nb_relegues) if hid else None
    ee = analyse_enjeu(classement_brut, aid, type_ligue, places_europe, nb_relegues) if aid else None
    out["enjeu_dom"], out["enjeu_ext"] = ed, ee
    d_enj = correctif_enjeu(ed, ee, poids_enjeu) if utiliser_enjeu else 0.0
    out["delta_h2h"], out["delta_enjeu"] = d_h2h, d_enj

    out["perf_dom"] = performance_par_niveau(modele.adversaires.get(dom, []),
                                             modele.hist.get(dom, []), rang, n_eq)
    out["perf_ext"] = performance_par_niveau(modele.adversaires.get(ext, []),
                                             modele.hist.get(ext, []), rang, n_eq)
    out["tier_adv_dom"] = tier_of(rang.get(ext), n_eq)
    out["tier_adv_ext"] = tier_of(rang.get(dom), n_eq)

    delta = d_h2h + d_enj
    P = modele.predire(dom, ext, delta, date_ref=date_match) if delta else P_base
    if P is None:
        P = P_base  # Fallback si delta casse le modèle
        out["delta_h2h"] = 0.0
        out["delta_enjeu"] = 0.0
    out["modele"] = P

    choix = P["chances"]
    out["affiche"] = choix
    out["confiance"] = max(choix.values())
    out["favori"] = max(choix, key=choix.get)
    if date_match:
        out["fatigue"] = {"dom": modele.fatigue(dom, date_match),
                          "ext": modele.fatigue(ext, date_match)}
    out["progression_dom"] = progression_equipe(modele.hist.get(dom, []))
    out["progression_ext"] = progression_equipe(modele.hist.get(ext, []))
    return out


# ═══════════════════════════ DIAGNOSTIC APPROFONDI ═══════════════════════════
def diagnostic_match(a, dom, ext, modele, utiliser_h2h=True, poids_h2h=0.15,
                     utiliser_enjeu=False, poids_enjeu=0.10) -> Dict:
    if not a.get("modele"):
        return {"erreur": "pronostic indisponible"}
    coherence = {"contradictions": [], "statut": "cohérent"}
    P = a["modele"]
    ecart = abs(P["ecart"])
    if ecart >= 1.0 and a["confiance"] < 0.55:
        coherence["contradictions"].append(
            f"Écart de buts élevé ({ecart:.2f}) mais confiance faible ({100*a['confiance']:.0f} %)")
        coherence["statut"] = "tension"
    if a["favori"] == "N" and ecart >= 0.6:
        coherence["contradictions"].append(
            f"Le nul est favori mais l'écart de buts attendu est notable ({ecart:.2f})")
        coherence["statut"] = "tension"
    if a["favori"] != "N" and a["confiance"] > 0.68 and ecart < 0.3:
        coherence["contradictions"].append(
            f"Confiance élevée ({100*a['confiance']:.0f} %) sur un match où les équipes se valent")
        coherence["statut"] = "tension"

    sensibilite = {"variations": []}
    P_base = a["modele_sans_correctifs"]
    if P_base:
        p_fav_actu = P["chances"][a["favori"]]
        p_fav_base = P_base["chances"][a["favori"]]
        if abs(p_fav_base - p_fav_actu) > 0.02:
            sensibilite["variations"].append(
                f"Sans aucun correctif : le favori passerait de "
                f"{100*p_fav_actu:.1f} % à {100*p_fav_base:.1f} % "
                f"(soit {100*(p_fav_base-p_fav_actu):+.1f} points)")
        if modele and a.get("delta_h2h") and a.get("date"):
            try:
                P_sans_h2h = modele.predire(dom, ext, a.get("delta_enjeu", 0.0),
                                            date_ref=a.get("date"))
                if P_sans_h2h:
                    diff = P_sans_h2h["chances"][a["favori"]] - p_fav_actu
                    if abs(diff) > 0.015:
                        sensibilite["variations"].append(
                            f"Retirer uniquement le H2H : {100*diff:+.1f} pts sur "
                            f"le favori ({a['favori']})")
            except Exception:
                pass
        if modele and a.get("delta_enjeu") and a.get("date"):
            try:
                P_sans_enj = modele.predire(dom, ext, a.get("delta_h2h", 0.0),
                                            date_ref=a.get("date"))
                if P_sans_enj:
                    diff = P_sans_enj["chances"][a["favori"]] - p_fav_actu
                    if abs(diff) > 0.015:
                        sensibilite["variations"].append(
                            f"Retirer uniquement l'enjeu : {100*diff:+.1f} pts sur "
                            f"le favori ({a['favori']})")
            except Exception:
                pass

    risque = {"score": 0, "niveau": "faible", "raisons": []}
    if a.get("h2h") and a["h2h"]["n"] < 3:
        risque["score"] += 1
        risque["raisons"].append(f"H2H limité ({a['h2h']['n']} matchs)")
    pd, pe = a.get("progression_dom"), a.get("progression_ext")
    if pd and pe and pd["classe"] == "down" and pe["classe"] == "down":
        risque["score"] += 2
        risque["raisons"].append("Les deux équipes en recul")
    elif pd and pd["classe"] == "down":
        risque["score"] += 1
        risque["raisons"].append(f"{dom} en recul")
    elif pe and pe["classe"] == "down":
        risque["score"] += 1
        risque["raisons"].append(f"{ext} en recul")
    if a.get("delta_enjeu") and abs(a["delta_enjeu"]) >= 0.15:
        risque["score"] += 1
        risque["raisons"].append(f"Correction enjeu importante ({a['delta_enjeu']:+.2f})")
    if a.get("delta_h2h") and abs(a["delta_h2h"]) >= 0.20:
        risque["score"] += 1
        risque["raisons"].append(f"Correction H2H importante ({a['delta_h2h']:+.2f})")
    if ecart <= 0.3:
        risque["score"] += 1
        risque["raisons"].append("Match très équilibré (imprévisible)")
    if risque["score"] >= 3:
        risque["niveau"] = "élevé"
    elif risque["score"] >= 2:
        risque["niveau"] = "modéré"

    scenario_profil = {"description": ""}
    if a["confiance"] > 0.70:
        scenario_profil["description"] = f"Match avec favori net ({100*a['confiance']:.0f} %)"
    elif P.get("plus_2_5", 0) > 0.60:
        scenario_profil["description"] = f"Match probablement ouvert " \
                                        f"({100*P['plus_2_5']:.0f} % de plus de 2,5 buts)"
    elif P.get("plus_2_5", 0) < 0.35:
        scenario_profil["description"] = f"Match probablement fermé " \
                                        f"({100*P['plus_2_5']:.0f} % de plus de 2,5 buts)"
    else:
        scenario_profil["description"] = "Match équilibré sans profil dominant"

    return {"coherence": coherence, "sensibilite": sensibilite,
            "risque": risque, "scenario_profil": scenario_profil}


def diagnostic_global(analyses) -> Dict:
    if not analyses:
        return {"erreur": "aucune analyse"}
    clusters = {"favori_net": [], "equilibre": [], "donnees_insuffisantes": []}
    coherences = []
    for fid, a in analyses.items():
        if not a.get("modele"):
            clusters["donnees_insuffisantes"].append(fid)
            continue
        incoh_ecart_confiance = (a["confiance"] >= 0.60 and abs(a["modele"]["ecart"]) >= 0.8)
        if incoh_ecart_confiance:
            clusters["favori_net"].append(fid)
        else:
            clusters["equilibre"].append(fid)
        if a["confiance"] >= 0.75:
            coherences.append(
                f"{a['dom']}–{a['ext']} : favori net ({100*a['confiance']:.0f} %)")
    contexte_saison = {"coherences": coherences, "incoherences": []}
    for fid, a in analyses.items():
        ed, ee = a.get("enjeu_dom"), a.get("enjeu_ext")
        if not ed or not ee:
            continue
        if ed["position"] == 1 and ed["score"] < 40:
            contexte_saison["incoherences"].append(
                f"{a['dom']} est leader mais enjeu faible ({ed['score']:.0f}/100)")
        if ee["position"] == 1 and ee["score"] < 40:
            contexte_saison["incoherences"].append(
                f"{a['ext']} est leader mais enjeu faible ({ee['score']:.0f}/100)")
        if ed["detail"]["maintien"] == 100 and ed["score"] < 60:
            contexte_saison["incoherences"].append(
                f"{a['dom']} est en zone rouge mais enjeu modéré ({ed['score']:.0f}/100)")
        if ee["detail"]["maintien"] == 100 and ee["score"] < 60:
            contexte_saison["incoherences"].append(
                f"{a['ext']} est en zone rouge mais enjeu modéré ({ee['score']:.0f}/100)")
    valides = [a for a in analyses.values() if a.get("modele")]
    resume = {"total": len(analyses), "avec_modele": len(valides),
              "confiance_moyenne": sum(a["confiance"] for a in valides) / len(valides) if valides else 0.0,
              "ecart_moyen": sum(abs(a["modele"]["ecart"]) for a in valides) / len(valides) if valides else 0.0}
    return {"clusters": clusters, "contexte_saison": contexte_saison, "resume": resume}


# ═══════════════════════════ VÉRIFICATION ═══════════════════════════
def verifier_sur_saison(matchs, prudence=PRIOR_K, avantage=HOME_ADV,
                        n_forme=N_FORME, doute=True, part_reglage=0.6, progression=None,
                        rho=0.0, split_home_away=False, demi_vie_jours=DEMI_VIE_JOURS):
    if not matchs or len(matchs) < 40:
        return {"ok": False, "n": len(matchs) if matchs else 0,
                "phrase": "Saison trop courte pour tester."}
    M = ModeleButs(prudence, avantage, n_forme, doute, rho, split_home_away, demi_vie_jours)
    lignes = []
    for i, m in enumerate(matchs):
        if progression and i % 25 == 0:
            progression(i + 1, len(matchs))
        P = M.predire(m["dom"], m["ext"], 0.0, date_ref=m["date"])
        if P:
            res = "1" if m["bd"] > m["be"] else ("N" if m["bd"] == m["be"] else "2")
            choix = max(P["chances"], key=P["chances"].get)
            lignes.append({"date": m["date"], "dom": m["dom"], "ext": m["ext"],
                           "score": f"{m['bd']}-{m['be']}", "resultat": res, "choix": choix,
                           "gagne": choix == res, "confiance": P["chances"][choix],
                           "erreur": log_loss(P["chances"][res])})
        M.enregistrer(m["dom"], m["ext"], m["bd"], m["be"], m["date"])
    if len(lignes) < 30:
        return {"ok": False, "n": len(lignes),
                "phrase": f"Seulement {len(lignes)} matchs évaluables."}
    cut = int(len(lignes) * part_reglage)
    tr, te = lignes[:cut], lignes[cut:]
    if len(te) < 15:
        return {"ok": False, "n": len(lignes), "phrase": "Fenêtre de test trop petite."}
    buckets = {}
    for x in te:
        b = min(9, int(x["confiance"] * 10))
        buckets.setdefault(b, []).append(1 if x["gagne"] else 0)
    cal, en, ed_ = [], 0.0, 0
    for b in sorted(buckets):
        v = buckets[b]
        n = len(v)
        obs = sum(v) / n
        pred = (b + 0.5) / 10.0
        cal.append({"tranche": f"{b*10} à {b*10+10} %", "n": n, "annonce": pred,
                    "observe": obs, "ecart": obs - pred, "fiable": n >= 15})
        en += n * abs(obs - pred)
        ed_ += n
    r = {"ok": True, "n": len(lignes), "n_reglage": len(tr), "n_test": len(te),
         "debut": lignes[0]["date"], "fin": lignes[-1]["date"],
         "test": {"modele": sum(x["erreur"] for x in te) / len(te)},
         "reussite": sum(1 for x in te if x["gagne"]) / len(te),
         "hasard": log_loss(1 / 3), "calibration": cal,
         "ecart_calibration": en / ed_ if ed_ else None, "lignes": lignes}
    r["phrase"] = phrase_verification(r)
    return r


# ═══════════════════════════ PHRASES ═══════════════════════════
def phrase_match(dom, ext, a):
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
    pe = phrase_enjeu(dom, ext, a.get("enjeu_dom"), a.get("enjeu_ext"))
    if pe:
        p.append(pe)
    ph = phrase_h2h(dom, ext, a.get("h2h"))
    if ph:
        p.append(ph)
    pp = phrase_performance(dom, a.get("perf_dom"), a.get("tier_adv_dom"))
    if pp and a.get("tier_adv_dom"):
        p.append(pp)
    pd_, px = a.get("progression_dom"), a.get("progression_ext")
    if pd_ and pd_["classe"] != "flat":
        p.append(f"{dom} est {pd_['tendance']}.")
    if px and px["classe"] != "flat":
        p.append(f"{ext} est {px['tendance']}.")
    fav = {"1": dom, "N": "aucun (match équilibré)", "2": ext}[a["favori"]]
    p.append(f"Favori : {fav} à {100*a['confiance']:.0f} %.")
    return " ".join(p)


def phrase_verification(v):
    if not v.get("ok"):
        return v.get("phrase", "Vérification impossible.")
    t = v["test"]
    bh = t["modele"] < v["hasard"]
    if bh:
        return (f"Sur {v['n_test']} matchs récents, le modèle se trompe moins que "
                f"le hasard. C'est un signal positif.")
    return (f"Sur {v['n_test']} matchs récents, le modèle ne fait pas mieux que "
            f"le hasard. À utiliser avec prudence.")


def phrase_calibration(cal, ecart):
    if not cal:
        return "Pas assez de matchs pour juger si le modèle dit vrai."
    if ecart is None:
        return "Calibration non calculable."
    if ecart < 0.05:
        return f"Le modèle dit à peu près vrai (écart moyen {100*ecart:.0f} points)."
    if ecart < 0.10:
        return (f"Le modèle est honnête mais un peu trop sûr de lui "
                f"(écart {100*ecart:.0f} points).")
    return (f"Le modèle annonce des probabilités trop tranchées "
            f"(écart {100*ecart:.0f} points). "
            f"À lire comme des tendances, pas des certitudes.")


# ═══════════════════════════ VÉRIFICATIONS ═══════════════════════════
def _fake_standings():
    def e(rank, tid, nom, pts, played, desc=None):
        return {"rank": rank, "team": {"id": tid, "name": nom}, "points": pts,
                "description": desc, "all": {"played": played}}
    return [{"league": {"standings": [[
        e(1, 1, "Leader", 40, 10, "Promotion - Champions League"),
        e(2, 2, "Dauphin", 38, 10, "Promotion - Champions League"),
        e(3, 3, "Milieu", 25, 10),
        e(4, 4, "Milieu2", 24, 10),
        e(5, 5, "PreRel", 12, 10, "Relegation"),
        e(6, 6, "Rel", 10, 10, "Relegation")]]}}]


def _fake_h2h(hid, aid):
    def m(d, h, a, gh, ga):
        return {"fixture": {"date": d, "status": {"short": "FT"}},
                "teams": {"home": {"id": h}, "away": {"id": a}},
                "goals": {"home": gh, "away": ga}}
    return [m("2026-05-01", hid, aid, 2, 0), m("2025-11-01", aid, hid, 0, 1),
            m("2025-04-01", hid, aid, 1, 1), m("2024-10-01", aid, hid, 1, 3),
            m("2024-03-01", hid, aid, 2, 1)]


def verifications():
    R = []

    def add(nom, ok, detail=""):
        R.append({"test": nom, "ok": bool(ok), "detail": str(detail)})

    add("Poisson(0, 2) valide", abs(poisson_pmf(0, 2.0) - math.exp(-2)) < 1e-9)
    add("Poisson somme ≈ 1", abs(sum(poisson_pmf(k, 1.5) for k in range(20)) - 1) < 1e-6)
    add("NB(0, 1, 1) valide", 0 < nb_pmf(0, 1.0, 1.0) < 1)
    add("Brier parfait", abs(brier({"1": 1.0, "N": 0.0, "2": 0.0}, "1")) < 1e-9)
    c = chances_depuis_lambdas(1.5, 1.0)
    add("Chances somme = 1", c and abs(sum(c["chances"].values()) - 1) < 1e-9)
    add("Plus 2.5 ∈ [0,1]", c and 0 <= c["plus_2_5"] <= 1)
    c2 = chances_depuis_lambdas(1.5, 1.0, rho=-0.08)
    add("Dixon-Coles somme = 1", c2 and abs(sum(c2["chances"].values()) - 1) < 1e-9)
    add("Dixon-Coles change les probas", c and c2 and abs(c["chances"]["N"] - c2["chances"]["N"]) > 0.001)
    M = ModeleButs()
    for i in range(12):
        M.enregistrer("A", "B", 2, 1, f"2026-01-{i+1:02d}")
        M.enregistrer("B", "A", 1, 2, f"2026-01-{i+1:02d}")
    P = M.predire("A", "B")
    add("Modèle : chances somment à 100 %", P and abs(sum(P["chances"].values()) - 1) < 1e-9)
    add("Modèle : delta positif renforce le domicile", M.predire("A", "B", 0.3)["chances"]["1"] > P["chances"]["1"])
    add("Modèle : adversaires tracés", M.adversaires.get("A") and M.adversaires["A"][0] == "B")
    add("Historique insuffisant refusé", ModeleButs().predire("X", "Y") is None)
    b = bilan_matchs([(2, 0), (1, 1), (0, 3), (2, 1)])
    add("Bilan : 2V 1N 1D = 1.75 pts/m", b and abs(b["pts_par_match"] - 1.75) < 1e-9)
    add("Bilan : taux victoire 50 %", b and b["taux_victoire"] == 50.0)
    add("Bilan : liste vide => None", bilan_matchs([]) is None)
    add("Tiers : rank 1/6 = haut", tier_of(1, 6) == "haut")
    add("Tiers : rank 6/6 = bas", tier_of(6, 6) == "bas")
    add("Tiers : rank 3/6 = milieu", tier_of(3, 6) == "milieu")
    add("Tiers : rank absent => None", tier_of(None, 6) is None)
    rang = {"Fort": 1, "Moyen": 3, "Faible": 6}
    perf = performance_par_niveau(["Fort", "Faible", "Faible", "Moyen"],
                                  [(0, 2), (3, 0), (2, 0), (1, 1)], rang, 6)
    add("Perf : 100 % de victoires vs bas", perf["bas"] and perf["bas"]["taux_victoire"] == 100.0)
    add("Perf : 0 % de victoires vs haut", perf["haut"] and perf["haut"]["taux_victoire"] == 0.0)
    add("Perf : adversaire non classé ignoré",
        performance_par_niveau(["Inconnu"], [(1, 0)], rang, 6)["haut"] is None)
    ic_petit = indice_coach({"pts_par_match": 3.0, "n": 1}, 1.35)
    ic_grand = indice_coach({"pts_par_match": 3.0, "n": 100}, 1.35)
    add("Coach : petit échantillon tiré vers la ligue",
        ic_petit is not None and ic_petit < ic_grand)
    add("Coach : indice borné 0-100", 0 <= ic_grand <= 100)
    add("Coach : bilan vide => None", indice_coach(None, 1.35) is None)
    st_ = _fake_standings()
    ed = analyse_enjeu(st_, 1, "League", 2, 2)
    add("Enjeu leader serré : course titre élevée", ed and ed["detail"]["titre"] >= 70)
    em = analyse_enjeu(st_, 3, "League", 2, 2)
    add("Enjeu milieu de tableau : faible", em and em["score"] <= 25)
    er = analyse_enjeu(st_, 5, "League", 2, 2)
    add("Enjeu zone rouge : maintien maximal", er and er["detail"]["maintien"] == 100)
    ec = analyse_enjeu(st_, 1, "Cup", 2, 2)
    add("Enjeu coupe : plancher appliqué", ec and ec["score"] >= ENJEU_PLANCHER_COUPE)
    add("Enjeu équipe absente du classement : None", analyse_enjeu(st_, 999) is None)
    add("Enjeu classement vide : None", analyse_enjeu([], 1) is None)
    d_enj = correctif_enjeu(er, em, 0.10)
    add("Correctif enjeu positif si dom plus concerné", d_enj > 0)
    add("Correctif enjeu borné", abs(d_enj) <= ENJEU_BORNE_CORRECTIF)
    add("Correctif enjeu désactivé => 0", correctif_enjeu(er, em, 0.0) == 0.0)
    add("Moyenne pts classement calculée",
        abs(moyenne_pts_classement(table_classement(st_))
            - ((40 + 38 + 25 + 24 + 12 + 10) / (6 * 10))) < 1e-9)
    h = analyse_h2h(_fake_h2h(1, 2), 1, 2, "2026-12-01")
    add("H2H : 4 victoires dom sur 5", h and h["vict_dom"] == 4 and h["n"] == 5)
    add("H2H : bête noire détectée", h and h["bete_noire"] and h["bete_noire"]["cote"] == "dom")
    add("H2H : liste vide refusée", analyse_h2h([], 1, 2) is None)
    add("H2H : correctif borné", abs(correctif_h2h(h, 0.15)) <= H2H_BORNE)
    add("Progression : détecte une remontée",
        progression_equipe([(3, 0)] * 5 + [(0, 2)] * 5)["tendance"] == "en progression")
    add("Progression : historique court refusé", progression_equipe([(1, 1)] * 3) is None)
    sd = {"yellow_par_match": 2.5, "red_par_match": 0.2, "played": 20, "yellow": 50, "red": 4}
    se = {"yellow_par_match": 2.3, "red_par_match": 0.15, "played": 20, "yellow": 46, "red": 3}
    add("Cartons : score élevé pour équipes nerveuses", risque_cartons(sd, se)["niveau"] == "élevé")
    po = profil_structural({"formation": "4-3-3", "gf_avg": 2.2, "ga_avg": 1.0,
                            "clean_sheets": 6, "played": 20})
    pb = profil_structural({"formation": "5-4-1", "gf_avg": 0.8, "ga_avg": 1.4,
                            "clean_sheets": 5, "played": 20})
    add("Profil : 4-3-3 ratio fort = offensif", po["profil"] == "offensif")
    add("Profil : 5-4-1 ratio faible = bloc bas", pb["profil"] == "bloc bas")
    sc = scenario_match(po, pb)
    add("Scénario : offensif vs bloc bas = transitions", sc and sc["titre"] == "Match de transitions")
    add("Erreur du hasard = ln(3)", abs(log_loss(1 / 3) - math.log(3)) < 1e-12)
    return R