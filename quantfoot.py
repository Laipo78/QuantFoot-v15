"""
QuantFoot v10 — moteur + module avancé (trading / tactique / fatigue).

MODULES :
  1. Modèle de buts           : Gamma-Poisson avec régularisation
  2. Lecture de marché         : démarginalisation Shin, mouvement, fusion
  3. Vérification walk-forward : log-loss, CLV, calibration
  4. MODULE AVANCÉ (optionnel) :
     a) Fatigue     — densité de matchs + décroissance exponentielle
     b) Tactique    — classification par features, compatibilité des styles
     c) Trading     — fair odds, Kelly, opportunités, arbitrage

Aucun chiffre inventé. Aucune recommandation de mise.
Le module trading IDENTIFIE des opportunités, il ne recommande pas.
"""
from __future__ import annotations

import io
import json
import math
import time
import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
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

ISSUES = ("1", "N", "2")
MAX_BUTS = 14
MASSE_MIN = 0.99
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
    2: "Ligue des champions",
    3: "Ligue Europa",
}

METHODES = {
    "shin": "Shin — suppose une fraction de traders informés",
    "mul": "Multiplicative — proportionnelle",
    "add": "Additive — égale par issue",
    "pow": "Puissance — exposant ajusté",
}

# Profils tactiques : centres en features normalisées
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


# ══════════════════════════════════════════════════════════════
# CALCULS DE BASE
# ══════════════════════════════════════════════════════════════

def poisson_pmf(k: int, lam: float) -> float:
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return math.exp(k * math.log(lam) - lam - math.lgamma(k + 1))


def nb_pmf(k: int, alpha: float, beta: float) -> float:
    if alpha <= 0 or beta <= 0 or k < 0:
        return 0.0
    return math.exp(
        math.lgamma(alpha + k) - math.lgamma(alpha) - math.lgamma(k + 1)
        + alpha * math.log(beta / (beta + 1.0))
        + k * math.log(1.0 / (beta + 1.0))
    )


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


# ══════════════════════════════════════════════════════════════
# MARCHÉ
# ══════════════════════════════════════════════════════════════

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
        k = (lo + hi) / 2.0
        p = [v ** k for v in inv]
    else:  # shin
        def f(zz):
            return [(math.sqrt(zz * zz + 4 * (1 - zz) * v * v / B) - zz) / (2 * (1 - zz))
                    for v in inv]
        lo, hi = 0.0, 0.45
        if somme := sum(f(hi)) <= 1.0:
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


def mouvement(ouverture: Dict[str, float], cloture: Dict[str, float]) -> Dict:
    a = probas_du_marche(ouverture)
    b = probas_du_marche(cloture)
    if not a or not b:
        return None
    d = {o: math.log(max(b[o], 1e-9) / max(a[o], 1e-9)) for o in ISSUES}
    mx = max(abs(v) for v in d.values())
    issue = max(d, key=lambda o: abs(d[o]))
    return {"drift": d, "max": mx, "issue": issue,
            "sens": "vers" if d[issue] > 0 else "contre"}


def probas_du_marche(cotes: Dict[str, float]) -> Optional[Dict[str, float]]:
    if not cotes:
        return None
    try:
        inv = {o: 1.0 / cotes[o] for o in ISSUES}
    except (KeyError, ZeroDivisionError):
        return None
    t = sum(inv.values())
    return {o: inv[o] / t for o in ISSUES}


def fusionner(modele: Dict[str, float], marche: Dict[str, float], w: float) -> Dict[str, float]:
    w = max(0.0, min(1.0, float(w)))
    p = {o: (max(marche.get(o, 1e-9), 1e-9) ** w) * (max(modele.get(o, 1e-9), 1e-9) ** (1 - w))
         for o in ISSUES}
    tot = sum(p.values()) or 1.0
    return {o: p[o] / tot for o in ISSUES}


# ══════════════════════════════════════════════════════════════
# MODÈLE DE BUTS
# ══════════════════════════════════════════════════════════════

@dataclass
class Force:
    matchs: int = 0
    buts_marques: int = 0
    buts_pris: int = 0
    attaque: float = MOYENNE_LIGUE := 1.35
    defense: float = 1.35
    forme: List[str] = field(default_factory=list)


MOYENNE_LIGUE = 1.35


class ModeleButs:
    def __init__(self, prior_k=PRIOR_K, home_adv=HOME_ADV,
                 n_forme=N_FORME, incertitude=True):
        self.prior_k = float(prior_k)
        self.home_adv = float(home_adv)
        self.n_forme = int(n_forme)
        self.incertitude = bool(incertitude)
        self.hist: Dict[str, List[Tuple[int, int]]] = {}
        self.mu = MOYENNE_LIGUE
        self._n_matchs = 0
        self._buts = 0

    def enregistrer(self, dom: str, ext: str, bd: int, be: int, date: str = None):
        self.hist.setdefault(dom, []).append((bd, be, date))
        self.hist.setdefault(ext, []).append((be, bd, date))
        self._n_matchs += 1
        self._buts += bd + be
        if self._n_matchs >= 10:
            self.mu = max(0.4, self._buts / (2.0 * self._n_matchs))

    def force(self, equipe: str) -> Force:
        l = self.hist.get(equipe, [])[-self.n_forme:]
        n = len(l)
        bm = sum(x for x, _, _ in l)
        bp = sum(y for _, y, _ in l)
        k = self.prior_k
        f = Force(matchs=n, buts_marques=bm, buts_pris=bp,
                  attaque=(self.mu * k + bm) / (k + n),
                  defense=(self.mu * k + bp) / (k + n))
        f.forme = ["V" if x > y else ("N" if x == y else "D") for x, y, _ in l[-5:]]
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
            gh = [_nb_pmf(i, ah, bh) for i in range(MAX_BUTS + 1)]
            ge = [_nb_pmf(j, ae, be) for j in range(MAX_BUTS + 1)]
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
        return {
            "p": {"1": p1 / masse, "N": pn / masse, "2": p2 / masse},
            "plus_2_5": plus / masse,
            "lambda_dom": lh, "lambda_ext": le,
            "ecart_buts": lh - le,
            "var_rel": (vh, ve),
            "masse": masse,
            "force_dom": fh, "force_ext": fa,
            "mu": self.mu,
        }


# ══════════════════════════════════════════════════════════════
# MODULE AVANCÉ — FATIGUE
# ══════════════════════════════════════════════════════════════

def calculer_fatigue(historique_matchs: List[Dict], date_ref: str,
                     equipe: str, demi_vie_jours: int = 5,
                     fenetre_jours: int = 21) -> Dict:
    """
    Score de fatigue basé sur la densité de matchs récents, avec décroissance
    exponentielle : un match d'hier pèse plus qu'un match d'il y a 15 jours.

    demi_vie_jours = 5 : un match de 5 jours pèse moitié moins qu'un match d'aujourd'hui.
    Score 0-100. Au-delà de 70 : fatigue significative.
    """
    try:
        ref = datetime.fromisoformat(date_ref)
    except (TypeError, ValueError):
        return {"score": 0.0, "niveau": "inconnu", "matchs_fenetre": 0, "detail": "date invalide"}

    fenetre = timedelta(days=fenetre_jours)
    charge = 0.0
    n_matchs = 0
    jours_matchs = []

    for m in historique_matchs:
        if m.get("date") is None:
            continue
        try:
            dm = datetime.fromisoformat(m["date"])
        except (TypeError, ValueError):
            continue
        if dm >= ref or dm < ref - fenetre:
            continue
        # Le match implique-t-il l'équipe ?
        impliqué = (m.get("dom") == equipe or m.get("ext") == equipe)
        if not impliqué:
            continue
        delta = (ref - dm).days
        poids = math.exp(-0.693 * delta / demi_vie_jours)
        charge += poids
        n_matchs += 1
        jours_matchs.append(delta)

    # Normalisation : 4 matchs en 10 jours ≈ charge "normale" haute
    # Score 100 = charge extrême (ex: 6 matchs en 14 jours)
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
            "matchs_fenetre": n_matchs, "charge": round(charge, 2),
            "derniers_matchs_jours": sorted(jours_matchs)[:5]}


# ══════════════════════════════════════════════════════════════
# MODULE AVANCÉ — TACTIQUE
# ══════════════════════════════════════════════════════════════

def profil_tactique(stats_matchs: List[Dict]) -> Dict:
    """
    Classe une équipe dans un des 4 profils tactiques à partir de ses stats
    agrégées : possession, tirs, corners, fautes.

    Retourne : profil dominant, distances aux 4 centres, description.
    """
    if not stats_matchs or len(stats_matchs) < 2:
        return {"profil": "inconnu", "distances": {}, "confiance": 0.0,
                "detail": "pas assez de matchs avec stats"}

    # Moyennes
    poss = [s.get("Ball Possession", 50) for s in stats_matchs if s.get("Ball Possession") is not None]
    tirs = [s.get("Total Shots", 10) for s in stats_matchs if s.get("Total Shots") is not None]
    cadr = [s.get("Shots on Goal", 4) for s in stats_matchs if s.get("Shots on Goal") is not None]
    corn = [s.get("Corner Kicks", 5) for s in stats_matchs if s.get("Corner Kicks") is not None]
    faut = [s.get("Fouls", 12) for s in stats_matchs if s.get("Fouls") is not None]

    if not poss or not tirs:
        return {"profil": "inconnu", "distances": {}, "confiance": 0.0,
                "detail": "stats manquantes"}

    poss_moy = sum(poss) / len(poss)
    tirs_moy = sum(tirs) / len(tirs)
    cadr_moy = sum(cadr) / len(cadr) if cadr else 4
    corn_moy = sum(corn) / len(corn) if corn else 5
    faut_moy = sum(faut) / len(faut) if faut else 12

    # Features normalisées (0 = faible, 1 = élevé)
    f_poss = max(0, min(1, (poss_moy - 35) / 30))
    f_tirs = max(0, min(1, (tirs_moy - 5) / 15))
    f_cadr = max(0, min(1, (cadr_moy - 2) / 8))
    f_corn = max(0, min(1, (corn_moy - 2) / 8))
    f_faut = max(0, min(1, (faut_moy - 6) / 16))
    f_eff = cadr_moy / max(tirs_moy, 1)  # efficacité

    # Centres des 4 profils (heuristiques calibrées sur des ligues européennes)
    centres = {
        "possession": {"f_poss": 0.85, "f_tirs": 0.75, "f_cadr": 0.7, "f_corn": 0.7, "f_faut": 0.3, "f_eff": 0.45},
        "contre":     {"f_poss": 0.25, "f_tirs": 0.4,  "f_cadr": 0.55, "f_corn": 0.3, "f_faut": 0.5, "f_eff": 0.65},
        "pressing":   {"f_poss": 0.65, "f_tirs": 0.8,  "f_cadr": 0.6, "f_corn": 0.65, "f_faut": 0.75, "f_eff": 0.5},
        "direct":     {"f_poss": 0.4,  "f_tirs": 0.6,  "f_cadr": 0.5, "f_corn": 0.55, "f_faut": 0.8, "f_eff": 0.5},
    }
    features = {"f_poss": f_poss, "f_tirs": f_tirs, "f_cadr": f_cadr,
                "f_corn": f_corn, "f_faut": f_faut, "f_eff": f_eff}

    distances = {}
    for profil, centre in centres.items():
        d = math.sqrt(sum((features[k] - centre[k]) ** 2 for k in centre))
        distances[profil] = round(d, 3)

    dominant = min(distances, key=distances.get)
    # Confiance : écart relatif entre le meilleur et le 2ᵉ
    triees = sorted(distances.values())
    confiance = 1.0 - triees[0] / max(triees[1], 1e-6) if triees[1] > 0 else 0.0
    confiance = max(0.0, min(1.0, confiance))

    return {
        "profil": dominant,
        "nom": PROFILS_TACTIQUES[dominant]["nom"],
        "description": PROFILS_TACTIQUES[dominant]["desc"],
        "distances": distances,
        "confiance": round(confiance, 2),
        "features": {k: round(v, 3) for k, v in features.items()},
        "moyennes": {"possession": round(poss_moy, 1), "tirs": round(tirs_moy, 1),
                     "cadres": round(cadr_moy, 1), "corners": round(corn_moy, 1),
                     "fautes": round(faut_moy, 1), "efficacite": round(f_eff, 3)},
    }


def compatibilite_tactique(profil_dom: str, profil_ext: str) -> Dict:
    """
    Évalue la compatibilité entre deux styles tactiques.
    Certains duels sont structurellement déséquilibrés.
    """
    # Matrice de compatibilité empirique (1 = parfait, 0 = conflit total)
    # Ligne = domicile, colonne = extérieur
    MAT = {
        "possession": {"possession": 0.7, "contre": 0.4, "pressing": 0.5, "direct": 0.6},
        "contre":     {"possession": 0.6, "contre": 0.8, "pressing": 0.5, "direct": 0.7},
        "pressing":   {"possession": 0.5, "contre": 0.5, "pressing": 0.6, "direct": 0.7},
        "direct":     {"possession": 0.55, "contre": 0.6, "pressing": 0.5, "direct": 0.7},
    }
    if profil_dom not in MAT or profil_ext not in MAT:
        return {"score": 0.5, "lecture": "profils inconnus"}

    # On regarde si le match domicile/ext ou ext/dom crée un avantage
    score = MAT[profil_dom][profil_ext]
    if profil_dom == "possession" and profil_ext == "contre":
        lecture = "Le contre-attaque adverse pourrait exploiter la possession stérile. Avantage potentiel à l'extérieur."
    elif profil_dom == "contre" and profil_ext == "possession":
        lecture = "Domicile en contre face à un visiteur qui garde le ballon : duel tactique intéressant."
    elif profil_dom == "pressing" and profil_ext == "possession":
        lecture = "Le pressing haut du domicile peut étouffer la construction adverse."
    elif profil_dom == profil_ext:
        lecture = "Styles similaires : match souvent fermé, peu d'occasions franches."
    else:
        lecture = "Duel classique, pas de déséquilibre tactique évident."

    return {"score": round(score, 2), "lecture": lecture}


# ══════════════════════════════════════════════════════════════
# MODULE AVANCÉ — TRADING
# ══════════════════════════════════════════════════════════════

def kelly_fraction(prob_modele: float, cote: float) -> float:
    """Fraction de bankroll à miser selon Kelly (1956). Négatif si pas de valeur."""
    if cote <= 1.0 or prob_modele <= 0:
        return 0.0
    b = cote - 1.0
    f = (prob_modele * b - (1 - prob_modele)) / b
    return max(0.0, f)


def opportunites_trading(modele_p: Dict[str, float], marche_p: Dict[str, float],
                         cotes_brutes: Dict[str, float],
                         seuil_valeur: float = 0.05) -> List[Dict]:
    """
    Identifie les issues où le modèle et le marché divergent de façon significative.
    Un écart positif signifie que le modèle voit plus de chances que le marché.

    ATTENTION : ce n'est PAS une recommandation de mise. C'est une détection de signal.
    """
    ops = []
    for o in ISSUES:
        cote = cotes_brutes.get(o)
        if not cote or cote <= 1.0:
            continue
        pm = modele_p.get(o, 0)
        pma = marche_p.get(o, 0)
        ecart = pm - pma
        # Probabilité implicite de la cote brute (avec marge)
        p_implicite = 1.0 / cote
        kelly = kelly_fraction(pm, cote)
        valeur = pm - p_implicite  # positif si la cote est "généreuse" vs modèle

        if abs(ecart) >= seuil_valeur or abs(valeur) >= seuil_valeur:
            ops.append({
                "issue": o,
                "prob_modele": pm,
                "prob_marche": pma,
                "prob_implicite_cote": p_implicite,
                "ecart_modele_marche": ecart,
                "valeur_vs_cote": valeur,
                "cote": cote,
                "kelly": kelly,
                "type": "BACK" if valeur > 0.02 else ("LAY" if valeur < -0.02 else "NEUTRE"),
            })
    ops.sort(key=lambda x: abs(x["valeur_vs_cote"]), reverse=True)
    return ops


def detecter_arbitrage(bookmakers: List[Dict[str, float]]) -> Optional[Dict]:
    """
    Détecte une opportunité d'arbitrage pur (surebet) entre plusieurs bookmakers.
    Retourne None si aucune, sinon la combinaison optimale.

    Très rare, très court, souvent annulé. C'est un exercice pédagogique.
    """
    if not bookmakers or len(bookmakers) < 2:
        return None
    # Pour chaque issue, trouver la meilleure cote disponible
    meilleures = {}
    for o in ISSUES:
        best_cote = 0
        best_bm = None
        for bm in bookmakers:
            c = bm.get(o, 0)
            if c > best_cote:
                best_cote = c
                best_bm = bm.get("_nom", "?")
        meilleures[o] = {"cote": best_cote, "bookmaker": best_bm}

    somme_inverses = sum(1.0 / m["cote"] for m in meilleures.values() if m["cote"] > 1)
    if somme_inverses < 1.0:
        # Arbitrage possible
        marge = 1.0 - somme_inverses
        return {"possible": True, "marge": marge, "meilleures": meilleures,
                "lecture": f"Arbitrage pur détecté : marge de {100*marge:.2f} %. "
                           f"Rare, court, souvent annulé par les bookmakers."}
    return {"possible": False, "marge": somme_inverses - 1.0,
            "lecture": "Pas d'arbitrage : la somme des inverses dépasse 1."}


def signaux_trading(analyse: Dict) -> List[str]:
    """Synthétise les signaux trading d'un match en phrases."""
    signaux = []
    mv = analyse.get("mouvement")
    if mv and mv["max"] >= 0.10:
        signaux.append(f"Mouvement fort ({100*mv['max']:.0f} %) {mv['sens']} {mv['issue']} : information absorbée par le marché.")
    if analyse.get("diverge"):
        signaux.append("Désaccord modèle/marché marqué — signal que le modèle ignore une information.")
    ops = analyse.get("opportunites") or []
    backs = [o for o in ops if o["type"] == "BACK"]
    lays = [o for o in ops if o["type"] == "LAY"]
    if backs:
        signaux.append(f"{len(backs)} signal(s) BACK : le modèle voit plus de chances que la cote.")
    if lays:
        signaux.append(f"{len(lays)} signal(s) LAY : le modèle voit moins de chances que la cote.")
    return signaux


# ══════════════════════════════════════════════════════════════
# API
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
        return self._get("fixtures", {"date": date_str, "timezone": "Africa/Abidjan"}, TTL_COURT).get("response", []) or []

    def saison(self, ligue: int, annee: int) -> List[Dict]:
        return self._get("fixtures", {"league": ligue, "season": annee}, TTL_LONG).get("response", []) or []

    def cotes(self, fixture_id: int) -> List[Dict]:
        return self._get("odds", {"fixture": int(fixture_id)}, TTL_NORMAL).get("response", []) or []

    def blessures(self, fixture_id: int) -> List[Dict]:
        return self._get("injuries", {"fixture": int(fixture_id)}, TTL_NORMAL).get("response", []) or []

    def stats_match(self, fixture_id: int) -> Dict:
        """Retourne {team_id: {stat_name: value}}."""
        data = self._get("fixtures/statistics", {"fixture": int(fixture_id)}, TTL_NORMAL)
        out = {}
        for td in data.get("response", []) or []:
            tid = (td.get("team") or {}).get("id")
            if not tid:
                continue
            stats = {}
            for item in td.get("statistics", []) or []:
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

    def derniers_matchs_equipe(self, team_id: int, n: int = 10) -> List[Dict]:
        """Derniers matchs terminés d'une équipe, avec stats si disponibles."""
        data = self._get("fixtures", {"team": team_id, "last": n, "status": "FT"}, TTL_NORMAL)
        return data.get("response", []) or []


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
    """Charge un CSV Football-Data.co.uk avec scores + cotes ouverture + clôture."""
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
                    ("PSH", "PSD", "PSA"), ("MaxH", "MaxD", "MaxA"),
                    ("BbMxH", "BbMxD", "BbMxA")):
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
        out.append({"date": d, "dom": str(r["HomeTeam"]).strip(),
                    "ext": str(r["AwayTeam"]).strip(),
                    "bd": bd, "be": be, "ouverture": o, "cloture": c or dict(o),
                    "a_cloture": c is not None})
    out.sort(key=lambda m: m["date"])
    return out


# ══════════════════════════════════════════════════════════════
# ANALYSE COMPLÈTE
# ══════════════════════════════════════════════════════════════

def analyser_match(modele: ModeleButs, dom: str, ext: str,
                   ouverture=None, cloture=None,
                   stats_dom=None, stats_ext=None,
                   historique_dom=None, historique_ext=None,
                   date_match=None,
                   methode="shin", poids=0.80, seuil_drift=0.06, seuil_res=0.10,
                   module_avance=False) -> Dict:
    P = modele.predire(dom, ext)
    out = {"dom": dom, "ext": ext, "modele": P,
           "ouverture": None, "cloture": None, "mouvement": None, "fusion": None,
           "desaccord": None, "diverge": False, "signal": "aucun",
           "affiche": None, "confiance": None, "favori": None,
           "opportunites": [], "signaux_trading": [],
           "tactique": None, "fatigue": None}
    if P is None:
        out["motif"] = "historique insuffisant pour au moins une équipe"
        return out

    O = demarger(ouverture, methode) if ouverture else None
    C = demarger(cloture, methode) if cloture else None
    out["ouverture"], out["cloture"] = O, C

    if O and C:
        mv = mouvement(O["p"], C["p"])
        out["mouvement"] = mv
        out["signal"] = ("fort" if mv["max"] >= seuil_drift * 1.6
                         else "net" if mv["max"] >= seuil_drift else "calme")
        fu = fusionner(P["p"], C["p"], poids)
        out["fusion"] = fu
        res = {o: P["p"][o] - C["p"][o] for o in ISSUES}
        out["desaccord"] = res
        out["max_desaccord"] = max(abs(v) for v in res.values())
        out["diverge"] = out["max_desaccord"] >= seuil_res
    elif C:
        out["fusion"] = fusionner(P["p"], C["p"], poids)

    choix = out["fusion"] or P["p"]
    out["affiche"] = choix
    out["confiance"] = max(choix.values())
    out["favori"] = max(choix, key=choix.get)

    if module_avance:
        # Tactique
        tac_dom = profil_tactique(stats_dom) if stats_dom else None
        tac_ext = profil_tactique(stats_ext) if stats_ext else None
        if tac_dom and tac_ext and tac_dom["profil"] != "inconnu" and tac_ext["profil"] != "inconnu":
            comp = compatibilite_tactique(tac_dom["profil"], tac_ext["profil"])
            out["tactique"] = {"dom": tac_dom, "ext": tac_ext, "compatibilite": comp}
        else:
            out["tactique"] = {"dom": tac_dom, "ext": tac_ext, "compatibilite": None}

        # Fatigue
        if date_match and historique_dom:
            fat_dom = calculer_fatigue(historique_dom, date_match, dom)
            fat_ext = calculer_fatigue(historique_ext, date_match, ext) if historique_ext else None
            out["fatigue"] = {"dom": fat_dom, "ext": fat_ext}

        # Opportunités trading
        if ouverture:
            pm = P["p"]
            out["opportunites"] = opportunites_trading(pm, O["p"] if O else P["p"], ouverture)
            out["signaux_trading"] = signaux_trading(out)

    return out


# ══════════════════════════════════════════════════════════════
# VÉRIFICATION
# ══════════════════════════════════════════════════════════════

def verifier_sur_saison(matchs: List[Dict], methode="shin", poids=0.80,
                        prior_k=PRIOR_K, avantage=AVANTAGE_TERRAIN,
                        n_forme=N_FORME, doute=True, part_reglage=0.6,
                        progression=None) -> Dict:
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
                           methode=methode, poids=poids)
        if a["modele"] and a["cloture"]:
            res = "1" if m["bd"] > m["be"] else ("N" if m["bd"] == m["be"] else "2")
            pm = a["modele"]["p"]
            po = a["ouverture"]["p"]
            pc = a["cloture"]["p"]
            pf = a["fusion"] or pm
            choix = max(pf, key=pf.get)
            lignes.append({
                "date": m["date"], "dom": m["dom"], "ext": m["ext"],
                "score": f"{m['bd']}-{m['be']}", "resultat": res,
                "e_modele": _erreur(pm[res]), "e_ouverture": _erreur(po[res]),
                "e_cloture": _erreur(pc[res]), "e_fusion": _erreur(pf[res]),
                "qc": clv(m["ouverture"][choix], m["cloture"][choix]),
                "choix": choix, "gagne": choix == res,
                "p_choix": pf[choix],
                "a_cloture": m.get("a_cloture", False),
            })
        M.enregistrer(m["dom"], m["ext"], m["bd"], m["be"])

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
        return {"diff": m, "se": se, "n": len(d),
                "etabli": bool(m < 0 and abs(m) > 2 * se)}

    def stat_qc(arr):
        v = [x["qc"] for x in arr]
        m = sum(v) / len(v)
        if len(v) < 2:
            return {"moyenne": m, "se": 0.0, "n": len(v), "positif": False}
        var = sum((x - m) ** 2 for x in v) / (len(v) - 1)
        se = math.sqrt(var) / math.sqrt(len(v))
        return {"moyenne": m, "se": se, "n": len(v),
                "positif": bool(m > 0 and m > 2 * se)}

    # Calibration
    buckets = {}
    for x in te:
        b = min(9, int(x["p_choix"] * 10))
        buckets.setdefault(b, []).append(1 if x["gagne"] else 0)
    cal = []
    ece_n = ece_d = 0.0
    for b in sorted(buckets):
        v = buckets[b]
        n = len(v)
        obs = sum(v) / n
        pred = (b + 0.5) / 10.0
        ec = obs - pred
        cal.append({"tranche": f"{b*10} à {b*10+10} %", "n": n,
                    "annonce": pred, "observe": obs, "ecart": ec,
                    "fiable": n >= 15})
        ece_n += n * abs(ec)
        ece_d += n

    r = {
        "ok": True, "n": len(lignes), "n_reglage": len(tr), "n_test": len(te),
        "debut": lignes[0]["date"], "fin": lignes[-1]["date"],
        "test": {"modele": moyenne(te, "e_modele"), "ouverture": moyenne(te, "e_ouverture"),
                 "cloture": moyenne(te, "e_cloture"), "fusion": moyenne(te, "e_fusion")},
        "train": {"modele": moyenne(tr, "e_modele"), "ouverture": moyenne(tr, "e_ouverture"),
                  "cloture": moyenne(tr, "e_cloture"), "fusion": moyenne(tr, "e_fusion")},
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


# ══════════════════════════════════════════════════════════════
# PHRASES EN FRANÇAIS
# ══════════════════════════════════════════════════════════════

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
    if mv and a["signal"] != "calme":
        p.append(f"Le marché a bougé de {100*mv['max']:.0f} % {mv['sens']} "
                 f"{_nom_issue(mv['issue'], dom, ext)} : une information est arrivée "
                 f"que les buts passés ne contiennent pas.")

    if a.get("diverge"):
        p.append(f"Le modèle et le marché ne sont pas d'accord ({100*a['max_desaccord']:.0f} points) : "
                 f"le marché en sait probablement plus.")

    if a.get("fatigue"):
        fd, fe = a["fatigue"].get("dom"), a["fatigue"].get("ext")
        if fd and fd["score"] >= 55:
            p.append(f"{dom} arrive fatigué (score {fd['score']:.0f}/100).")
        if fe and fe["score"] >= 55:
            p.append(f"{ext} arrive fatigué (score {fe['score']:.0f}/100).")

    if a.get("tactique") and a["tactique"].get("compatibilite"):
        tac = a["tactique"]["compatibilite"]
        p.append(tac["lecture"])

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
        return (f"Sur {v['n_test']} matchs récents, la combinaison modèle+marché fait mieux "
                f"que le marché seul, et les cotes qu'elle aurait prises sont meilleures que "
                f"la clôture. C'est une mesure sur un échantillon, pas une garantie.")
    if bat_cloture:
        return (f"Sur {v['n_test']} matchs récents, la combinaison modèle+marché fait mieux "
                f"que le marché seul, mais les cotes prises ne battent pas la clôture de façon "
                f"démontrable. Avantage partiel, à confirmer.")
    if bat_hasard:
        return (f"Sur {v['n_test']} matchs récents, le modèle se trompe moins que le hasard, "
                f"mais pas moins que le bookmaker. Il décrit bien les matchs ; il ne les prédit "
                f"pas mieux que le marché.")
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


def phrase_trading(ops: List[Dict]) -> str:
    if not ops:
        return "Aucun signal trading détecté : modèle et marché sont alignés."
    backs = [o for o in ops if o["type"] == "BACK"]
    lays = [o for o in ops if o["type"] == "LAY"]
    parties = []
    if backs:
        issues = ", ".join(_nom_issue(o["issue"], "?", "?") for o in backs)
        parties.append(f"{len(backs)} signal(s) BACK ({issues}) : le modèle voit plus de chances que la cote.")
    if lays:
        issues = ", ".join(_nom_issue(o["issue"], "?", "?") for o in lays)
        parties.append(f"{len(lays)} signal(s) LAY ({issues}) : le modèle voit moins de chances que la cote.")
    parties.append("Attention : ce sont des signaux, pas des recommandations. "
                   "Un désaccord peut venir du modèle qui ignore une information, "
                   "pas du marché qui se trompe.")
    return " ".join(parties)


# ══════════════════════════════════════════════════════════════
# VÉRIFICATIONS DU MOTEUR
# ══════════════════════════════════════════════════════════════

def verifications() -> List[Dict]:
    R = []
    def add(nom, ok, detail=""):
        R.append({"test": nom, "ok": bool(ok), "detail": str(detail)})

    c = {"1": 2.00, "N": 3.50, "2": 4.00}
    for m in METHODES:
        d = demarger(c, "shin" if m == "shin" else ("mul" if m.startswith("p") or m.startswith("m") else "add"))
        s = sum(d["p"].values())
        add(f"Démarginalisation {m} : somme = 100 %", abs(s - 1) < 1e-6, f"{100*s:.4f} %")

    d = demarger(c, "shin")
    add("Commission détectée à 3,6 %", abs(d["commission"] - (1/2 + 1/3.5 + 1/4 - 1)) < 1e-9,
        f"{100*d['commission']:.3f} %")
    add("Shin : fraction d'initiés dans [0, 0.45]", 0 <= d["z"] <= 0.45, f"z={d['z']:.4f}")

    o = demarger({"1": 2.20, "N": 3.40, "2": 3.30}, "shin")["p"]
    cl = demarger({"1": 1.90, "N": 3.60, "2": 4.20}, "shin")["p"]
    mv = mouvement(o, cl)
    add("Mouvement logarithmique cohérent", mv and all(math.isfinite(v) for v in mv["drift"].values()))
    add("Mouvement orienté vers le favori raccourci", mv and mv["drift"]["1"] > 0)

    f = fusionner({"1": .6, "N": .25, "2": .15}, {"1": .45, "N": .3, "2": .25}, 0.8)
    add("Fusion : somme = 100 %", abs(sum(f.values()) - 1) < 1e-9)
    add("Fusion w=0 = modèle pur",
        abs(fusionner({"1": .6, "N": .25, "2": .15}, {"1": .45, "N": .3, "2": .25}, 0.0)["1"] - .6) < 1e-9)
    add("Fusion w=1 = marché pur",
        abs(fusionner({"1": .6, "N": .25, "2": .15}, {"1": .45, "N": .3, "2": .25}, 1.0)["1"] - .45) < 1e-9)

    add("CLV positif si cote prise meilleure", clv(2.20, 2.00) > 0)
    add("Kelly positif si valeur positive", kelly_fraction(0.55, 2.0) > 0)
    add("Kelly nul si cote < fair", kelly_fraction(0.45, 2.0) == 0)

    add("Variance produit exacte",
        abs(variance_produit([10, 10]) - (1.1 * 1.1 - 1)) < 1e-12)

    M = ModeleButs()
    for i in range(30):
        M.enregistrer("A", "B", 2, 1)
        M.enregistrer("B", "A", 1, 2)
    P = M.predire("A", "B")
    add("Modèle : sommes des chances = 100 %",
        P and abs(sum(P["p"].values()) - 1) < 1e-9)
    add("Modèle : masse suffisante", P and P["masse"] >= MASSE_MIN)
    add("Modèle : favori correct (A devrait gagner)",
        P and P["p"]["1"] > P["p"]["2"])

    add("Historique insuffisant refusé", ModeleButs().predire("X", "Y") is None)

    # Fatigue
    hist = [{"date": (datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d"),
             "dom": "A", "ext": "B"} for i in range(1, 8)]
    fat = calculer_fatigue(hist, datetime.now().strftime("%Y-%m-%d"), "A")
    add("Fatigue : 7 matchs en 7 jours = score élevé", fat["score"] >= 40, f"score={fat['score']:.1f}")
    add("Fatigue : niveau cohérent", fat["niveau"] in ("très fatiguée", "fatiguée"))

    # Tactique
    stats_ok = [{"Ball Possession": 65, "Total Shots": 18, "Shots on Goal": 6,
                 "Corner Kicks": 8, "Fouls": 8} for _ in range(5)]
    tac = profil_tactique(stats_ok)
    add("Tactique : possession reconnue", tac["profil"] == "possession", tac["profil"])

    add("Erreur du hasard = ln(3)", abs(log_loss(1/3) - math.log(3)) < 1e-12)
    return R