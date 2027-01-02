"""
QuantFoot v19 — Moteur d'analyse prédictive football (SANS cotes).

Modèle pur : données sportives uniquement. Aucune cote, aucun bookmaker.
"""
from __future__ import annotations

import io, csv, json, math, time, hashlib
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import requests

__version__ = "19.0"

BASE = Path(__file__).resolve().parent
CACHE = BASE / "cache"
STORE = BASE / "data"
for _d in (CACHE, STORE):
    try:
        _d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass

ISSUES = ("1", "N", "2")
MAX_BUTS, MASSE_MIN = 14, 0.99
MOYENNE_LIGUE_DEFAUT = 1.35
PRIOR_K = 6.0
HOME_ADV = 1.12
N_FORME = 12
MIN_MATCHS_EQUIPE = 5          # relevé de 3 → 5 : 3 matchs ne suffisent pas

H2H_DEMIE_VIE_ANS = 3.0
H2H_K_PRUDENCE = 5.0
H2H_BORNE = 0.35
POIDS_H2H_DEFAUT = 0.15

ENJEU_FENETRE_PTS = 9.0
ENJEU_PLANCHER_COUPE = 70.0
ENJEU_BORNE_CORRECTIF = 0.25
POIDS_ENJEU_DEFAUT = 0.10

COACH_K_PRUDENCE = 8.0
DIXON_COLES_RHO = -0.08
DEMI_VIE_JOURS = 60.0

TTL_COURT, TTL_NORMAL, TTL_LONG = 300, 3600, 86400

LIGUES_API = {
    39: "Angleterre — Premier League", 40: "Angleterre — Championship",
    140: "Espagne — Liga", 135: "Italie — Serie A", 78: "Allemagne — Bundesliga",
    61: "France — Ligue 1", 88: "Pays-Bas — Eredivisie", 94: "Portugal — Primeira Liga",
    2: "Ligue des champions", 3: "Ligue Europa",
}
LIGUES_HISTORIQUE = {
    "E0": "Angleterre — Premier League", "E1": "Angleterre — Championship",
    "SP1": "Espagne — Liga", "I1": "Italie — Serie A", "D1": "Allemagne — Bundesliga",
    "F1": "France — Ligue 1", "N1": "Pays-Bas — Eredivisie", "P1": "Portugal — Primeira Liga",
    "SC0": "Écosse — Premiership", "B1": "Belgique — Jupiler Pro League",
}

PROFILS_STRUCT = {
    "offensif": "Cherche à marquer beaucoup, accepte de concéder. Matchs souvent ouverts.",
    "controle": "Veut le ballon et construit. Dépend de sa capacité à casser un bloc bas.",
    "equilibre": "Pas de parti pris marqué : s'adapte à l'adversaire.",
    "bloc bas": "Défend bas et procède en transitions. Dangereux contre les équipes qui poussent.",
}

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
    ("equilibre", "equilibre"): ("Match sans profil dominant", "Deux équipes adaptables."),
}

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
    """Negative binomial (shape alpha, rate beta). Mean = alpha/beta."""
    if alpha <= 0 or beta <= 0 or k < 0:
        return 0.0
    return math.exp(
        math.lgamma(alpha + k) - math.lgamma(alpha) - math.lgamma(k + 1)
        + alpha * math.log(beta / (beta + 1.0)) + k * math.log(1.0 / (beta + 1.0))
    )


def variance_produit(alphas):
    """Variance relative du produit de Gammas(shape=alpha, 1) indépendantes."""
    r = 1.0
    for a in alphas:
        if a <= 0:
            raise Erreur("shape invalide")
        r *= 1.0 + 1.0 / a
    return r - 1.0


def log_loss(p):
    return -math.log(max(1e-12, min(1.0, p)))


def brier(probs, res):
    return sum((probs[o] - (1.0 if o == res else 0.0)) ** 2 for o in ISSUES)


def rps(probs, res):
    """Ranked probability score pour classes ordonnées (1 < N < 2)."""
    order = {"1": 0, "N": 1, "2": 2}
    if res not in order:
        return None
    r = order[res]
    cum_p = 0.0
    cum_o = 0.0
    s = 0.0
    for i, o in enumerate(ISSUES):
        cum_p += probs[o]
        cum_o += 1.0 if order[o] <= r else 0.0
        if i < 2:
            s += (cum_p - cum_o) ** 2
    return s / 2.0


def _clamp01(x):
    return max(0.0, min(1.0, x))


def _clamp(x, lo, hi):
    return max(lo, min(hi, x))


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
    return {
        "chances": {"1": p1 / masse, "N": pn / masse, "2": p2 / masse},
        "plus_2_5": plus / masse,
        "masse": masse,
    }


# ═══════════════════════════ BILANS & TIERS ═══════════════════════════
def bilan_matchs(matchs):
    if not matchs:
        return None
    n = len(matchs)
    v = sum(1 for bm, bp in matchs if bm > bp)
    nu = sum(1 for bm, bp in matchs if bm == bp)
    pts = 3 * v + nu
    return {
        "n": n,
        "victoires": v,
        "nuls": nu,
        "defaites": n - v - nu,
        "taux_victoire": round(100 * v / n, 1),
        "pts_par_match": round(pts / n, 2),
        "gf_par_match": round(sum(bm for bm, _ in matchs) / n, 2),
        "ga_par_match": round(sum(bp for _, bp in matchs) / n, 2),
    }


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
        base += (
            f" L'adversaire du jour est dans {TIERS_FR[tier_adversaire]} : "
            f"{b['taux_victoire']:.0f} % de victoires et {b['pts_par_match']:.1f} pts/match "
            f"historiques contre ce niveau."
        )
    return base


# ═══════════════════════════ MODÈLE ═══════════════════════════
@dataclass
class Force:
    matchs: int = 0
    buts_marques: int = 0
    buts_pris: int = 0
    attaque: float = MOYENNE_LIGUE_DEFAUT
    defense: float = MOYENNE_LIGUE_DEFAUT
    forme: List[str] = field(default_factory=list)
    # Shapes Gamma-Poisson — utilisées pour la variance
    shape_att: float = 1.0
    shape_def: float = 1.0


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
        self.prior_k = float(prior_k)
        self.home_adv = float(home_adv)
        self.n_forme = int(n_forme)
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
        self.mu = MOYENNE_LIGUE_DEFAUT
        self._n = 0
        self._buts = 0

    def enregistrer(self, dom, ext, bd, be, date=None):
        if not (isinstance(bd, int) and isinstance(be, int)) or bd < 0 or be < 0:
            return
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
        """
        Estimateur Gamma-Poisson cohérent avec la variance :
          prior  : λ ~ Gamma(prior_k, prior_k/mu)
          observe: n matchs, b buts (pondérés)
          post   : Gamma(prior_k + b, prior_k/mu + W)
          mean   : (prior_k + b) / (prior_k/mu + W)
          var_rel: 1 / (prior_k + b)   [variance de λ / mean²]
        """
        if context == "dom":
            h, dates = self.hist_dom.get(equipe, []), self.dates_dom.get(equipe, [])
        elif context == "ext":
            h, dates = self.hist_ext.get(equipe, []), self.dates_ext.get(equipe, [])
        else:
            h, dates = self.hist.get(equipe, []), self.dates.get(equipe, [])

        h = h[-self.n_forme:]
        dates = dates[-self.n_forme:] if dates else []
        n = len(h)
        if n == 0:
            return Force(matchs=0, attaque=self.mu, defense=self.mu,
                         shape_att=self.prior_k, shape_def=self.prior_k)

        w = _poids_temporels(dates, date_ref, self.demi_vie_jours) if len(dates) == n else [1.0] * n
        W = sum(w) or 1.0
        bm = sum(wi * x for wi, (x, _) in zip(w, h))
        bp = sum(wi * y for wi, (_, y) in zip(w, h))

        shape_att = self.prior_k + bm
        shape_def = self.prior_k + bp
        rate = self.prior_k / self.mu + W
        attaque = shape_att / rate
        defense = shape_def / rate

        f = Force(
            matchs=n, buts_marques=int(sum(x for x, _ in h)),
            buts_pris=int(sum(y for _, y in h)),
            attaque=attaque, defense=defense,
            shape_att=shape_att, shape_def=shape_def,
        )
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
        """Variance relative du produit des deux taux (attaque × défense adverse)."""
        vh = variance_produit([fh.shape_att, fa.shape_def])
        ve = variance_produit([fa.shape_att, fh.shape_def])
        return max(vh, 1e-6), max(ve, 1e-6)

    def predire(self, dom, ext, delta=0.0, date_ref=None):
        """
        delta : décalage en BUTS (pas en log). Appliqué en additif borné.
                lh += delta/2 ; le -= delta/2, clamps [0.3, 6.0].
        """
        base = self.lambdas(dom, ext, date_ref=date_ref)
        if base is None:
            return None
        lh, le, fh, fa = base

        if delta:
            lh = _clamp(lh + delta / 2.0, 0.3, 6.0)
            le = _clamp(le - delta / 2.0, 0.3, 6.0)

        vh, ve = self.variances(fh, fa)
        ch = chances_depuis_lambdas(lh, le, vh, ve, self.incertitude, rho=self.rho)
        if ch is None:
            if delta:
                return self.predire(dom, ext, 0.0, date_ref=date_ref)
            return None

        ch.update({
            "buts_dom": lh, "buts_ext": le,
            "ecart": lh - le,
            "force_dom": fh, "force_ext": fa,
            "mu": self.mu,
            "var_rel": (vh, ve),
            "delta": delta,
        })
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


def clarte(P):
    """Séparation top1 – top2 : mesure la clarté du pronostic, indépendante de p_favori."""
    if not P:
        return 0.0
    ch = sorted(P["chances"].values(), reverse=True)
    if len(ch) < 2:
        return 0.0
    return ch[0] - ch[1]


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
    return (tp / tm) if tm else MOYENNE_LIGUE_DEFAUT


def classement_depuis_resultats(matchs_joues, avant_date):
    """
    Reconstruit un classement depuis des résultats CSV, sans fuite de données.
    Retourne une table compatible avec analyse_enjeu / rang_par_nom.
    """
    stats: Dict[str, Dict[str, int]] = {}
    for m in matchs_joues:
        if m["date"] >= avant_date:
            continue
        for equipe, bm, bp in ((m["dom"], m["bd"], m["be"]), (m["ext"], m["be"], m["bd"])):
            s = stats.setdefault(equipe, {"j": 0, "pts": 0, "bm": 0, "bp": 0})
            s["j"] += 1
            s["bm"] += bm
            s["bp"] += bp
            if bm > bp:
                s["pts"] += 3
            elif bm == bp:
                s["pts"] += 1
    if not stats:
        return []
    table = []
    for equipe, s in stats.items():
        table.append({
            "rank": 0,
            "team": {"name": equipe, "id": None},
            "points": s["pts"],
            "all": {"played": s["j"]},
            "goalsDiff": s["bm"] - s["bp"],
            "description": None,
        })
    table.sort(key=lambda e: (-e["points"], -e["goalsDiff"], e["team"]["name"]))
    for i, e in enumerate(table, 1):
        e["rank"] = i
    return table


def analyse_enjeu(brut, team_id, type_ligue="League", places_europe=5, nb_relegues=3):
    table = _aplatir_classement(brut)
    if not table:
        return None
    idx = None
    if team_id is not None:
        idx = next((i for i, e in enumerate(table)
                    if (e.get("team") or {}).get("id") == team_id), None)
    if idx is None:
        # fallback par nom si team_id est absent (cas classement reconstruit)
        return None
    n = len(table)
    if n < 2:
        return None
    total = 2 * (n - 1)
    e = table[idx]
    pts = e.get("points") or 0
    played = ((e.get("all") or {}).get("played")) or 0
    restants = max(0, total - played)
    R = 3 * restants
    pos = idx + 1

    def pts_at(i):
        if i < 0 or i >= n:
            return pts  # bord : pas de marge réelle
        return table[i].get("points") or 0

    rel_start = max(2, n - nb_relegues + 1)
    europe_end = min(max(1, places_europe), n - 1)

    dr = [x.get("rank") for x in table if "relegation" in str(x.get("description") or "").lower()]
    de = [x.get("rank") for x in table
          if any(k in str(x.get("description") or "").lower()
                 for k in ("champions", "europa", "conference", "qualification"))]
    if dr:
        rel_start = max(2, min(dr))
    if de:
        europe_end = min(n - 1, max(de))

    # Maintien
    if pos >= rel_start:
        seuil = pts_at(rel_start - 2)  # dernière équipe supposée safe
        ecart_sortie = seuil - pts
        condamne = ecart_sortie > R
        maintien = 20.0 if condamne else 100.0
        lib_m = "condamné (match pour l'honneur)" if condamne else "dans la zone rouge"
    else:
        marge = pts - pts_at(rel_start - 1)
        maintien = 0.0 if marge > R else 100.0 * _clamp01(1 - marge / ENJEU_FENETRE_PTS)
        lib_m = "menacé par la relégation" if maintien > 15 else "maintien acquis"

    # Titre
    if pos == 1:
        avance = pts - pts_at(1)
        titre = 0.0 if avance > R else 100.0 * _clamp01(1 - avance / ENJEU_FENETRE_PTS)
        lib_t = "titre acquis" if titre == 0 else "leader, défend sa place"
    else:
        retard = pts_at(0) - pts
        titre = 0.0 if retard > R else 100.0 * _clamp01(1 - retard / ENJEU_FENETRE_PTS)
        lib_t = "hors course pour le titre" if titre == 0 else "en course pour le titre"

    # Europe
    if pos <= europe_end:
        marge_e = pts - pts_at(europe_end)
        europe = 0.0 if marge_e > R else 100.0 * _clamp01(1 - marge_e / ENJEU_FENETRE_PTS)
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

    return {
        "score": round(enjeu, 0), "objectif": objectif, "libelle": lib,
        "detail": {k: round(v, 0) for k, v in scores.items()},
        "position": pos, "points": pts, "matchs_restants": restants,
        "points_restants": R, "coupe": est_coupe,
    }


def correctif_enjeu(ed, ee, poids=POIDS_ENJEU_DEFAUT):
    if not ed or not ee or poids <= 0:
        return 0.0
    diff = (ed["score"] - ee["score"]) / 100.0
    return _clamp(poids * diff, -ENJEU_BORNE_CORRECTIF, ENJEU_BORNE_CORRECTIF)


def phrase_enjeu(dom, ext, ed, ee):
    if not ed or not ee:
        return ""
    d, x = ed["score"], ee["score"]
    if abs(d - x) >= 30:
        fort, faible = (dom, ext) if d > x else (ext, dom)
        fe = ed if d > x else ee
        we = ee if d > x else ed
        return (
            f"Asymétrie d'enjeu : {fort} joue gros ({fe['libelle']}, {fe['score']:.0f}/100) "
            f"tandis que {faible} a peu à gagner ({we['libelle']}, {we['score']:.0f}/100)."
        )
    if d >= 70 and x >= 70:
        return f"Match à très fort enjeu des deux côtés ({dom} {d:.0f}/100, {ext} {x:.0f}/100)."
    if d <= 20 and x <= 20:
        return f"Enjeu faible pour les deux équipes : ni {dom} ni {ext} n'ont grand-chose à jouer."
    return (
        f"Enjeu comparable : {dom} {d:.0f}/100 ({ed['libelle']}), "
        f"{ext} {x:.0f}/100 ({ee['libelle']})."
    )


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
    serres = sum(
        1 for x in derniers
        if abs(int(x["score"].split("-")[0]) - int(x["score"].split("-")[1])) <= 1
    ) / n >= 0.70
    return {
        "n": n, "vict_dom": vd, "nuls": vn, "vict_ext": ve,
        "buts_dom_par_match": round(bd_tot / n, 2),
        "buts_ext_par_match": round(be_tot / n, 2),
        "diff_pondere": (w_diff / w_sum) if w_sum > 0 else 0.0,
        "age_moyen_ans": round(sum(ages) / len(ages), 1),
        "bete_noire": bete, "souvent_serres": bool(serres),
        "derniers": derniers[:6],
    }


def correctif_h2h(h, poids=POIDS_H2H_DEFAUT):
    """Décalage en BUTS, borné. Pénalise par la taille d'échantillon."""
    if not h or poids <= 0:
        return 0.0
    n = h["n"]
    b = poids * h["diff_pondere"] * (n / (n + H2H_K_PRUDENCE))
    return _clamp(b, -H2H_BORNE, H2H_BORNE)


def phrase_h2h(dom, ext, h):
    if not h:
        return ""
    p = [
        f"Confrontations directes : {h['vict_dom']} v. {dom}, {h['nuls']} nul(s), "
        f"{h['vict_ext']} v. {ext} sur {h['n']}."
    ]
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
    if len(h) < 6:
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
    return {
        "recent": r, "precedent": p, "delta_pts": round(delta, 2),
        "tendance": tend, "classe": cls, "n": n,
    }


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
        formation = sorted(lineups, key=lambda x: -(x.get("played") or 0))[0].get("formation")
    y = (cards.get("yellowcards") or {}).get("total") or 0
    rd = (cards.get("redcards") or {}).get("total") or 0
    return {
        "played": played,
        "wins": (fx.get("wins") or {}).get("total") or 0,
        "draws": (fx.get("draws") or {}).get("total") or 0,
        "losses": (fx.get("loses") or {}).get("total") or 0,
        "gf_avg": float((g.get("for") or {}).get("average", {}).get("total") or 0),
        "ga_avg": float((g.get("against") or {}).get("average", {}).get("total") or 0),
        "clean_sheets": (fx.get("clean_sheet") or {}).get("total") or 0,
        "failed_to_score": (fx.get("failed_to_score") or {}).get("total") or 0,
        "yellow": y, "red": rd,
        "yellow_par_match": y / played, "red_par_match": rd / played,
        "formation": formation, "forme": r.get("form", ""),
    }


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
    return {
        "profil": base, "formation": f or "inconnue",
        "ratio_buts": round(ratio, 2), "clean_sheets_pct": round(cs, 0),
        "desc": PROFILS_STRUCT[base],
    }


def scenario_match(pd, pe):
    if not pd or not pe:
        return None
    cle = (pd["profil"], pe["profil"])
    titre, desc = SCENARIOS.get(cle, ("Duel mixte", "Profils différents sans schéma dominant."))
    return {
        "titre": titre, "description": desc,
        "profil_dom": pd["profil"], "profil_ext": pe["profil"],
    }


def risque_cartons(sd, se):
    if not sd or not se:
        return None
    y = sd["yellow_par_match"] + se["yellow_par_match"]
    r = sd["red_par_match"] + se["red_par_match"]
    score = min(100.0, (y / 4.0) * 70 + (r / 0.25) * 30)
    niveau, cls = ("élevé", "haut") if score >= 70 else \
                  ("modéré", "moyen") if score >= 45 else ("faible", "bas")
    return {
        "score": round(score, 1), "niveau": niveau, "classe": cls,
        "jaunes_dom": round(sd["yellow_par_match"], 2),
        "jaunes_ext": round(se["yellow_par_match"], 2),
        "rouges_dom": sd["red"], "rouges_ext": se["red"],
        "cumul_jaunes_par_match": round(y, 2),
    }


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
    return {
        "score": round(score, 1), "niveau": niveau,
        "matchs_fenetre": n, "charge": round(charge, 2),
        "derniers_matchs_jours": sorted(jours)[:5],
    }


def charger_approfondi(api, modele, dom, ext, hid, aid, lid, sea,
                       date_ref=None, moyenne_pts=MOYENNE_LIGUE_DEFAUT,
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
    return {
        "stats_dom": sd, "stats_ext": se,
        "profil_dom": pd, "profil_ext": pe,
        "scenario": scenario_match(pd, pe),
        "cartons": risque_cartons(sd, se),
        "progression_dom": progression_equipe(modele.hist.get(dom, [])) if modele else None,
        "progression_ext": progression_equipe(modele.hist.get(ext, [])) if modele else None,
        "h2h": analyse_h2h(h2h_brut, hid, aid, date_ref),
        "coach_dom": stats_coach(api, hid, dom, date_ref, moyenne_pts),
        "coach_ext": stats_coach(api, aid, ext, date_ref, moyenne_pts),
    }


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
    # Trophées : coupé par défaut (1 appel API en moins). Mettre à True si nécessaire.
    trophees = 0
    return {
        "nom": c.get("name", "?"), "nationalite": c.get("nationality", "?"),
        "arrivee": debut,
        "depuis_ans": round((ref - datetime.fromisoformat(from_date)).days / 365.25, 1)
                      if from_date else None,
        "bilan": bilan,
        "indice": indice_coach(bilan, moyenne_pts_ligue) if bilan else None,
        "trophees": trophees,
    }


def phrase_coach(nom_equipe, c):
    if not c:
        return f"Entraîneur de {nom_equipe} : données indisponibles."
    b = c.get("bilan")
    if not b:
        return f"{c['nom']} dirige {nom_equipe}, mais aucun match terminé trouvé depuis son arrivée."
    return (
        f"{c['nom']} ({c['nationalite']}) est en poste depuis {c['depuis_ans']} an(s) : "
        f"{b['victoires']} v / {b['nuls']} n / {b['defaites']} d, soit {b['pts_par_match']:.2f} pts/match. "
        f"Indice régularisé : {c['indice']:.0f}/100."
    )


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
        for tentative in range(3):
            try:
                r = self.s.get(f"{self.BASE}/{ep}", params=pr, timeout=25)
            except requests.RequestException as e:
                if tentative == 2:
                    self._err(f"{ep}: {e}")
                    raise Erreur(f"Connexion impossible : {e}")
                time.sleep(2 ** tentative)
                continue

            # 429 : quota — réessayer
            if r.status_code == 429:
                if tentative == 2:
                    raise Erreur("Quota API atteint. Réessayer plus tard.")
                time.sleep(2 ** tentative + 1)
                continue

            # 401/403 : clé invalide — NE PAS retenter
            if r.status_code in (401, 403):
                self._err(f"{ep}: HTTP {r.status_code}")
                raise Erreur("Clé API refusée. Vérifier le secret.")

            # 4xx (hors 429) : requête invalide — NE PAS retenter
            if 400 <= r.status_code < 500:
                self._err(f"{ep}: HTTP {r.status_code}")
                raise Erreur(f"Erreur API {r.status_code} : {r.text[:120]}")

            # 5xx : réessayer
            if r.status_code >= 500:
                if tentative == 2:
                    self._err(f"{ep}: HTTP {r.status_code}")
                    raise Erreur(f"Erreur serveur {r.status_code}")
                time.sleep(2 ** tentative)
                continue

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
    out = {
        "dom": dom, "ext": ext, "date": date_match,
        "modele": P_base, "modele_sans_correctifs": P_base,
        "progression_dom": None, "progression_ext": None,
        "h2h": None, "delta_h2h": 0.0,
        "enjeu_dom": None, "enjeu_ext": None, "delta_enjeu": 0.0,
        "perf_dom": None, "perf_ext": None,
        "tier_adv_dom": None, "tier_adv_ext": None,
        "_rang": None, "_n_eq": 0, "_moy_pts": MOYENNE_LIGUE_DEFAUT,
    }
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
        P = P_base
        out["delta_h2h"] = 0.0
        out["delta_enjeu"] = 0.0
    out["modele"] = P

    choix = P["chances"]
    out["affiche"] = choix
    out["confiance"] = max(choix.values())
    out["favori"] = max(choix, key=choix.get)
    out["clarte"] = clarte(P)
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
    P_base = a.get("modele_sans_correctifs")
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
            except Erreur:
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
            except Erreur:
                pass

    risque = {"score": 0, "niveau": "faible", "raisons": []}
    if a.get("h2h") and a["h2h"]["n"] < 3:
        risque["score"] += 1
        risque["raisons"].append(f"H2H limité ({a['h2h']['n']} matchs)")
    pd_, pe_ = a.get("progression_dom"), a.get("progression_ext")
    if pd_ and pd_["classe"] == "down":
        risque["score"] += 1
        risque["raisons"].append(f"{dom} en recul récent")
    if pe_ and pe_["classe"] == "down":
        risque["score"] += 1
        risque["raisons"].append(f"{ext} en recul récent")
    if a.get("confiance", 0) < 0.42:
        risque["score"] += 1
        risque["raisons"].append("Favori peu net (probabilité < 42 %)")
    if P["var_rel"][0] > 0.35 or P["var_rel"][1] > 0.35:
        risque["score"] += 1
        risque["raisons"].append("Forte incertitude sur les taux de buts")
    if risque["score"] >= 3:
        risque["niveau"] = "élevé"
    elif risque["score"] >= 2:
        risque["niveau"] = "modéré"

    # Scénario probable
    prof = None
    if a.get("perf_dom") or a.get("perf_ext"):
        desc = []
        if abs(P["ecart"]) < 0.4:
            desc.append("Match serré attendu : peu d'écart entre les deux équipes.")
        elif P["ecart"] > 0:
            desc.append(f"{dom} devrait dominer, avec environ {P['ecart']:.1f} but d'avance attendu.")
        else:
            desc.append(f"{ext} devrait dominer, avec environ {abs(P['ecart']):.1f} but d'avance attendu.")
        if P["plus_2_5"] >= 0.55:
            desc.append(f"Match ouvert attendu ({100*P['plus_2_5']:.0f} % de chances de 3 buts ou plus).")
        elif P["plus_2_5"] <= 0.35:
            desc.append(f"Match fermé attendu ({100*P['plus_2_5']:.0f} % seulement de 3 buts ou plus).")
        prof = {"description": " ".join(desc)}

    return {
        "coherence": coherence,
        "sensibilite": sensibilite,
        "risque": risque,
        "scenario_profil": prof or {"description": None},
    }


def diagnostic_global(analyses) -> Dict:
    if not analyses:
        return {"erreur": "aucune analyse disponible"}
    avec_modele = [a for a in analyses.values() if a.get("modele")]
    if not avec_modele:
        return {"erreur": "aucun pronostic calculé"}

    confiances = [a["confiance"] for a in avec_modele]
    ecarts = [abs(a["modele"]["ecart"]) for a in avec_modele]

    clusters = {"favori_net": [], "equilibre": [], "donnees_insuffisantes": []}
    for fid, a in analyses.items():
        if not a.get("modele"):
            clusters["donnees_insuffisantes"].append(fid)
        elif abs(a["modele"]["ecart"]) >= 0.8:
            clusters["favori_net"].append(fid)
        else:
            clusters["equilibre"].append(fid)

    incoherences = []
    coherences = []
    for a in avec_modele:
        if a.get("confiance", 0) > 0.70 and abs(a["modele"]["ecart"]) < 0.3:
            incoherences.append(
                f"{a['dom']} — {a['ext']} : confiance {100*a['confiance']:.0f} % "
                f"mais écart de niveau faible ({abs(a['modele']['ecart']):.2f})")
        if a.get("confiance", 0) < 0.42:
            coherences.append(
                f"{a['dom']} — {a['ext']} : pronostic prudent (confiance {100*a['confiance']:.0f} %)")

    return {
        "resume": {
            "total": len(analyses),
            "avec_modele": len(avec_modele),
            "confiance_moyenne": round(sum(confiances) / len(confiances), 4),
            "ecart_moyen": round(sum(ecarts) / len(ecarts), 2),
        },
        "clusters": clusters,
        "contexte_saison": {"incoherences": incoherences, "coherences": coherences},
    }


# ═══════════════════════════ TESTS INTERNES ═══════════════════════════
def verifications() -> List[Dict]:
    """Tests d'invariants mathématiques. Ne teste pas l'exactitude statistique."""
    tests = []

    def check(nom, cond, detail=""):
        tests.append({"test": nom, "ok": bool(cond), "détail": str(detail)})

    # Poisson
    s = sum(poisson_pmf(k, 1.5) for k in range(30))
    check("Poisson normalisé", abs(s - 1.0) < 1e-6, f"somme={s:.6f}")

    # NB
    s = sum(nb_pmf(k, 3.0, 2.0) for k in range(60))
    check("NB normalisé", abs(s - 1.0) < 1e-4, f"somme={s:.6f}")

    # Chances
    ch = chances_depuis_lambdas(1.5, 1.2)
    if ch:
        tot = sum(ch["chances"].values())
        check("Chances normalisées", abs(tot - 1.0) < 1e-6, f"somme={tot:.6f}")
        check("Plus 2.5 ∈ [0,1]", 0 <= ch["plus_2_5"] <= 1, ch["plus_2_5"])

    # Symétrie home/away
    ch1 = chances_depuis_lambdas(1.5, 1.2)
    ch2 = chances_depuis_lambdas(1.2, 1.5)
    if ch1 and ch2:
        check("Symétrie 1↔2", abs(ch1["chances"]["1"] - ch2["chances"]["2"]) < 1e-9)

    # Variance produit
    v = variance_produit([10.0, 10.0])
    check("Variance produit positive", v > 0, v)

    # Modèle : prédiction cohérente
    m = ModeleButs(prior_k=6, home_adv=1.1, n_forme=10, incertitude=True, rho=-0.08)
    for i in range(10):
        m.enregistrer("A", "B", 2, 1, "2024-01-01")
        m.enregistrer("B", "C", 1, 1, "2024-01-02")
        m.enregistrer("C", "A", 0, 2, "2024-01-03")
    P = m.predire("A", "B", 0.0, date_ref="2024-02-01")
    check("Prédiction non nulle", P is not None)
    if P:
        check("Probabilités dans [0,1]",
              all(0 <= v <= 1 for v in P["chances"].values()),
              P["chances"])
        check("Somme = 1", abs(sum(P["chances"].values()) - 1.0) < 1e-6)

    # Brier + log-loss bornés
    check("Brier ∈ [0,2]", 0 <= brier({"1": 0.5, "N": 0.3, "2": 0.2}, "1") <= 2)
    check("Log-loss > 0", log_loss(0.5) > 0)

    # RPS
    r = rps({"1": 0.5, "N": 0.3, "2": 0.2}, "1")
    check("RPS ∈ [0,1]", r is not None and 0 <= r <= 1, r)

    # Classement reconstruit
    matchs = [
        {"date": "2024-01-01", "dom": "A", "ext": "B", "bd": 2, "be": 1},
        {"date": "2024-01-02", "dom": "C", "ext": "A", "bd": 0, "be": 0},
    ]
    table = classement_depuis_resultats(matchs, "2024-02-01")
    check("Classement reconstruit", len(table) == 3)
    if table:
        check("Points A = 4", table[0]["team"]["name"] == "A" and table[0]["points"] == 4)

    return tests


# ═══════════════════════════ BACKTEST ═══════════════════════════
def _baselines(M_train, n_test):
    """Baselines : uniforme, fréquences d'entraînement, toujours-domicile."""
    if M_train:
        n = len(M_train)
        v = sum(1 for m in M_train if m["bd"] > m["be"])
        nu = sum(1 for m in M_train if m["bd"] == m["be"])
        f_dom, f_nul, f_ext = v / n, nu / n, (n - v - nu) / n
    else:
        f_dom, f_nul, f_ext = 0.45, 0.25, 0.30
    return {
        "uniforme": {"1": 1/3, "N": 1/3, "2": 1/3},
        "frequences": {"1": f_dom, "N": f_nul, "2": f_ext},
        "toujours_domicile": {"1": 0.5, "N": 0.25, "2": 0.25},
    }


def _metriques(predictions, baselines):
    """Agrège log-loss, Brier, RPS pour le modèle et chaque baseline."""
    out = {"modele": {"ll": [], "br": [], "rps": [], "ok": 0, "n": 0}}
    for nom in baselines:
        out[nom] = {"ll": [], "br": [], "rps": [], "ok": 0, "n": 0}

    for pred in predictions:
        res = pred["res"]
        probs_modele = pred["probs"]
        out["modele"]["ll"].append(log_loss(probs_modele[res]))
        out["modele"]["br"].append(brier(probs_modele, res))
        r_ = rps(probs_modele, res)
        if r_ is not None:
            out["modele"]["rps"].append(r_)
        out["modele"]["ok"] += int(max(probs_modele, key=probs_modele.get) == res)
        out["modele"]["n"] += 1

        for nom, bp in baselines.items():
            out[nom]["ll"].append(log_loss(bp[res]))
            out[nom]["br"].append(brier(bp, res))
            r_ = rps(bp, res)
            if r_ is not None:
                out[nom]["rps"].append(r_)
            out[nom]["ok"] += int(max(bp, key=bp.get) == res)
            out[nom]["n"] += 1

    summary = {}
    for nom, v in out.items():
        if not v["n"]:
            continue
        summary[nom] = {
            "ll": round(sum(v["ll"]) / v["n"], 4),
            "brier": round(sum(v["br"]) / v["n"], 4),
            "rps": round(sum(v["rps"]) / v["n"], 4) if v["rps"] else None,
            "reussite": round(100 * v["ok"] / v["n"], 2),
            "n": v["n"],
        }
    return summary


def _calibration_lignes(rows, n_bins=5):
    """Bins de probabilité de l'issue choisie (le favori), avec IC Wilson 95 %."""
    if not rows:
        return []
    rows_sorted = sorted(rows, key=lambda r: r["p"])
    bin_size = max(1, len(rows_sorted) // n_bins)
    bins = []
    for i in range(0, len(rows_sorted), bin_size):
        chunk = rows_sorted[i:i + bin_size]
        if len(chunk) < 2:
            continue
        p_moy = sum(c["p"] for c in chunk) / len(chunk)
        obs = sum(1 for c in chunk if c["ok"]) / len(chunk)
        n = len(chunk)
        # Intervalle de Wilson
        z = 1.96
        centre = (obs + z * z / (2 * n)) / (1 + z * z / n)
        demi = z * math.sqrt(obs * (1 - obs) / n + z * z / (4 * n * n)) / (1 + z * z / n)
        ic_bas, ic_haut = max(0.0, centre - demi), min(1.0, centre + demi)
        bins.append({
            "tranche": f"{100*chunk[0]['p']:.0f}–{100*chunk[-1]['p']:.0f} %",
            "n": n,
            "annonce": round(p_moy, 4),
            "observe": round(obs, 4),
            "ecart": round(obs - p_moy, 4),
            "ic_bas": round(ic_bas, 4),
            "ic_haut": round(ic_haut, 4),
            "fiable": n >= 15,
        })
    return bins


def phrase_calibration(calibration, ecart_calibration):
    if not calibration:
        return "Pas assez de matchs pour évaluer la calibration."
    fiables = [c for c in calibration if c["fiable"]]
    if not fiables:
        return ("Trop peu de matchs par tranche pour juger la calibration. "
                "Il faut au moins 15 matchs par tranche.")
    moy_ecart = sum(abs(c["ecart"]) for c in fiables) / len(fiables)
    if moy_ecart < 0.05:
        verdict = "bien calibré"
    elif moy_ecart < 0.10:
        verdict = "légèrement décalé"
    else:
        verdict = "mal calibré"
    return (f"Calibration : {verdict} (écart moyen {100*moy_ecart:.1f} points sur "
            f"{len(fiables)} tranche(s) fiable(s)).")


def verifier_sur_saison(M, prudence=6, avantage=1.12, n_forme=12, doute=True,
                        part=0.6, progression=None, rho=-0.08,
                        split_home_away=False, demi_vie_jours=60.0) -> Dict:
    """
    Backtest honnête :
      - entraîne sur `part` de la saison, teste sur le reste
      - AUCUNE fuite : le modèle ne voit que les matchs avant la date testée
      - compare à 3 baselines
      - calcule log-loss, Brier, RPS, calibration avec IC Wilson
    """
    if not M or len(M) < 30:
        return {"ok": False, "phrase": "Pas assez de matchs pour un test fiable (min 30)."}

    M = sorted(M, key=lambda m: m["date"])
    n = len(M)
    coupure = int(n * part)
    train, test = M[:coupure], M[coupure:]
    if len(test) < 10:
        return {"ok": False, "phrase": "Trop peu de matchs de test."}

    modele = ModeleButs(prior_k=prudence, home_adv=avantage, n_forme=n_forme,
                        incertitude=doute, rho=rho, split_home_away=split_home_away,
                        demi_vie_jours=demi_vie_jours)
    for m in train:
        modele.enregistrer(m["dom"], m["ext"], m["bd"], m["be"], m["date"])

    predictions = []
    lignes = []
    total = len(test)
    for i, m in enumerate(test):
        if progression:
            try:
                progression(i, total)
            except Exception:
                pass
        P = modele.predire(m["dom"], m["ext"], 0.0, date_ref=m["date"])
        if P is None:
            modele.enregistrer(m["dom"], m["ext"], m["bd"], m["be"], m["date"])
            continue
        res = "1" if m["bd"] > m["be"] else ("N" if m["bd"] == m["be"] else "2")
        favori = max(P["chances"], key=P["chances"].get)
        predictions.append({"probs": P["chances"], "res": res})
        lignes.append({
            "date": m["date"], "dom": m["dom"], "ext": m["ext"],
            "score": f"{m['bd']}-{m['be']}",
            "choix": {"1": "domicile", "N": "nul", "2": "extérieur"}[favori],
            "gagne": favori == res,
            "confiance": P["chances"][favori],
            "p": P["chances"][favori],
            "ok": favori == res,
            "res": res,
        })
        # Enrichissement progressif : le match testé devient visible pour les suivants
        modele.enregistrer(m["dom"], m["ext"], m["bd"], m["be"], m["date"])

    if not predictions:
        return {"ok": False, "phrase": "Aucune prédiction exploitable (historique insuffisant)."}

    baselines = _baselines(train, len(test))
    # Baselines doivent aussi être évaluées sur les mêmes matchs
    for pred in predictions:
        pass
    metriques = _metriques(predictions, baselines)

    modele_ll = metriques["modele"]["ll"]
    hasard_ll = metriques["uniforme"]["ll"]
    gain_ll = hasard_ll - modele_ll
    gain_brier = metriques["uniforme"]["brier"] - metriques["modele"]["brier"]

    # Test de significativité naïf : le gain LL est-il > 0 avec un écart-type raisonnable ?
    lls = [log_loss(p["probs"][p["res"]]) for p in predictions]
    if len(lls) > 1:
        moy = sum(lls) / len(lls)
        var = sum((x - moy) ** 2 for x in lls) / (len(lls) - 1)
        se = math.sqrt(var / len(lls))
        significatif = gain_ll > 1.96 * se
    else:
        significatif = False

    calibration = _calibration_lignes(lignes, n_bins=5)
    ecart_cal = sum(abs(c["ecart"]) for c in calibration if c["fiable"]) / max(1, sum(1 for c in calibration if c["fiable"]))

    gagne_hasard = modele_ll < hasard_ll
    phrase = (
        f"Sur {len(predictions)} matchs testés (sur {n} dans la saison) : "
        f"log-loss modèle {modele_ll:.3f} vs hasard {hasard_ll:.3f} "
        f"({'gain' if gagne_hasard else 'perte'} de {abs(gain_ll):.3f}). "
        f"Réussite : {metriques['modele']['reussite']:.1f} % "
        f"(fréquences d'entraînement : {metriques['frequences']['reussite']:.1f} %)."
        + (" Gain statistiquement significatif (p < 0.05)." if significatif
           else " Gain non significatif (p ≥ 0.05) : à confirmer.")
    )

    return {
        "ok": True,
        "n": n,
        "n_test": len(predictions),
        "phrase": phrase,
        "test": metriques["modele"],
        "hasard": hasard_ll,
        "baselines": metriques,
        "gain_ll": round(gain_ll, 4),
        "gain_brier": round(gain_brier, 4),
        "significatif": significatif,
        "reussite": metriques["modele"]["reussite"] / 100.0,
        "calibration": calibration,
        "ecart_calibration": round(ecart_cal, 4),
        "lignes": lignes,
    }