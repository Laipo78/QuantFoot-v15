"""
QuantFoot v16.0 — moteur v15.1 + améliorations mesurables.

NOUVEAU :
  - Correction Dixon-Coles (rho) : chances_depuis_lambdas(..., rho=-0.08)
  - Pondération temporelle de la forme (demi-vie 60 jours par défaut)
  - Split domicile/extérieur optionnel
  - Endpoint injuries + impact_blessures() + delta dans analyser_match
  - Endpoints batch : cotes_ligue_jour / blessures_ligue_jour
  - verifications() étendu

CONSERVÉ : contrat public v10-v15.1, aucune recommandation de mise.
"""
from __future__ import annotations

import io, csv, json, math, time, hashlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import requests

__version__ = "16.0"

BASE = Path(__file__).resolve().parent
CACHE = BASE / "cache"; STORE = BASE / "data"
for _d in (CACHE, STORE):
    try: _d.mkdir(parents=True, exist_ok=True)
    except OSError: pass

ISSUES = ("1","N","2")
MAX_BUTS, MASSE_MIN, MOYENNE_LIGUE = 14, 0.99, 1.35
PRIOR_K, HOME_ADV, N_FORME, MIN_MATCHS_EQUIPE = 6.0, 1.12, 12, 3
H2H_DEMIE_VIE_ANS, H2H_K_PRUDENCE, H2H_BORNE, POIDS_H2H_DEFAUT = 3.0, 5.0, 0.35, 0.15
ENJEU_FENETRE_PTS, ENJEU_PLANCHER_COUPE, ENJEU_BORNE_CORRECTIF, POIDS_ENJEU_DEFAUT = 9.0, 70.0, 0.25, 0.10
COACH_K_PRUDENCE = 8.0
DIXON_COLES_RHO = -0.08
DEMI_VIE_JOURS = 60.0
BLESSURE_COEF, BLESSURE_BORNE = 0.015, 0.15
TTL_COURT, TTL_NORMAL, TTL_LONG = 300, 3600, 86400

LIGUES_API = {39:"Angleterre — Premier League",40:"Angleterre — Championship",140:"Espagne — Liga",
              135:"Italie — Serie A",78:"Allemagne — Bundesliga",61:"France — Ligue 1",
              88:"Pays-Bas — Eredivisie",94:"Portugal — Primeira Liga",2:"Ligue des champions",3:"Ligue Europa"}
LIGUES_HISTORIQUE = {"E0":"Angleterre — Premier League","E1":"Angleterre — Championship","SP1":"Espagne — Liga",
                     "I1":"Italie — Serie A","D1":"Allemagne — Bundesliga","F1":"France — Ligue 1",
                     "N1":"Pays-Bas — Eredivisie","P1":"Portugal — Primeira Liga",
                     "SC0":"Écosse — Premiership","B1":"Belgique — Jupiler Pro League"}
METHODES = {"shin":"Shin — suppose une fraction de traders informés","mul":"Multiplicative — proportionnelle",
            "add":"Additive — égale par issue","pow":"Puissance — exposant ajusté"}
PROFILS_STRUCT = {
    "offensif":"Cherche à marquer beaucoup, accepte de concéder. Matchs souvent ouverts.",
    "controle":"Veut le ballon et construit. Dépend de sa capacité à casser un bloc bas.",
    "equilibre":"Pas de parti pris marqué : s'adapte à l'adversaire.",
    "bloc bas":"Défend bas et procède en transitions. Dangereux contre les équipes qui poussent."}
SCENARIOS = {
    ("offensif","bloc bas"):("Match de transitions","L'un pousse et laisse des espaces, l'autre procède en contre."),
    ("bloc bas","offensif"):("Match de transitions","Le domicile attend, le visiteur pousse."),
    ("offensif","offensif"):("Match ouvert","Deux équipes tournées vers l'avant : beaucoup d'occasions."),
    ("bloc bas","bloc bas"):("Match fermé","Deux blocs compacts : peu d'espaces, peu de buts."),
    ("controle","bloc bas"):("Siège","Le contrôle attaque un bloc regroupé. Risque : le contre et le nul."),
    ("bloc bas","controle"):("Siège inversé","Le visiteur garde le ballon, le domicile attend."),
    ("controle","controle"):("Duel de possession","Beaucoup de ballon, peu de verticalité."),
    ("offensif","controle"):("Attaque contre construction","Le contrôle doit résister au pressing."),
    ("controle","offensif"):("Construction contre attaque","Miroir du cas précédent."),
    ("equilibre","equilibre"):("Match sans profil dominant","Deux équipes adaptables.")}
TIERS = ("haut","milieu","bas")
TIERS_FR = {"haut":"le haut du tableau","milieu":"le milieu de tableau","bas":"le bas du tableau"}


class Erreur(Exception): pass


# ═══════════════════════════ CALCULS ═══════════════════════════

def poisson_pmf(k, lam):
    if lam <= 0: return 1.0 if k == 0 else 0.0
    return math.exp(k*math.log(lam) - lam - math.lgamma(k+1))

def nb_pmf(k, alpha, beta):
    if alpha <= 0 or beta <= 0 or k < 0: return 0.0
    return math.exp(math.lgamma(alpha+k)-math.lgamma(alpha)-math.lgamma(k+1)
                    + alpha*math.log(beta/(beta+1.0)) + k*math.log(1.0/(beta+1.0)))

def variance_produit(alphas):
    r = 1.0
    for a in alphas:
        if a <= 0: raise Erreur("paramètre invalide")
        r *= 1.0 + 1.0/a
    return r - 1.0

def log_loss(p): return -math.log(max(1e-12, min(1.0, p)))
def brier(probs, res): return sum((probs[o]-(1.0 if o==res else 0.0))**2 for o in ISSUES)
def clv(cp, cc): return 0.0 if (cp<=1.0 or cc<=1.0) else math.log(cp/cc)
def _clamp01(x): return max(0.0, min(1.0, x))

def _tau_dc(i, j, lh, le, rho):
    """Correction Dixon-Coles sur les petits scores."""
    if rho == 0.0: return 1.0
    if i == 0 and j == 0: return max(1e-6, 1.0 - lh*le*rho)
    if i == 0 and j == 1: return max(1e-6, 1.0 + lh*rho)
    if i == 1 and j == 0: return max(1e-6, 1.0 + le*rho)
    if i == 1 and j == 1: return max(1e-6, 1.0 - rho)
    return 1.0

def chances_depuis_lambdas(lh, le, vh=0.0, ve=0.0, incertitude=True, rho=0.0):
    if not (0 < lh < 12 and 0 < le < 12): return None
    if incertitude and vh > 0 and ve > 0:
        ah, bh = 1.0/vh, (1.0/vh)/lh; ae, be = 1.0/ve, (1.0/ve)/le
        gh = [nb_pmf(i, ah, bh) for i in range(MAX_BUTS+1)]
        ge = [nb_pmf(j, ae, be) for j in range(MAX_BUTS+1)]
    else:
        gh = [poisson_pmf(i, lh) for i in range(MAX_BUTS+1)]
        ge = [poisson_pmf(j, le) for j in range(MAX_BUTS+1)]
    p1=pn=p2=plus=masse=0.0
    for i in range(MAX_BUTS+1):
        for j in range(MAX_BUTS+1):
            p = gh[i]*ge[j]*_tau_dc(i, j, lh, le, rho)
            masse += p
            if i>j: p1+=p
            elif i==j: pn+=p
            else: p2+=p
            if i+j>=3: plus+=p
    if masse < MASSE_MIN: return None
    return {"chances":{"1":p1/masse,"N":pn/masse,"2":p2/masse},"plus_2_5":plus/masse,"masse":masse}


# ═══════════════════════════ MARCHÉ ═══════════════════════════

def probas_du_marche(cotes):
    if not cotes: return None
    try: inv = {o: 1.0/float(cotes[o]) for o in ISSUES}
    except (KeyError,TypeError,ValueError): return None
    t = sum(inv.values())
    return None if t <= 0 else {o: inv[o]/t for o in ISSUES}

def demarger(cotes, methode="shin"):
    if not cotes or any(o not in cotes for o in ISSUES): raise Erreur("cotes incomplètes")
    inv = []
    for o in ISSUES:
        c = float(cotes[o])
        if not math.isfinite(c) or c <= 1.0: raise Erreur(f"cote invalide pour {o}")
        inv.append(1.0/c)
    B, n = sum(inv), len(inv)
    if B <= 1.0001:
        return {"p":{o:inv[i]/B for i,o in enumerate(ISSUES)},"commission":0.0,"z":0.0,"methode":methode}
    z = 0.0
    if methode == "mul": p = [v/B for v in inv]
    elif methode == "add":
        d = (B-1.0)/n; p = [max(1e-6, v-d) for v in inv]
    elif methode == "pow":
        def somme(k): return sum(v**k for v in inv)
        lo, hi = 1.0, 2.5
        for _ in range(80):
            m = (lo+hi)/2
            if somme(m) > 1.0: lo = m
            else: hi = m
        p = [v**((lo+hi)/2) for v in inv]
    else:
        def f(zz): return [(math.sqrt(zz*zz+4*(1-zz)*v*v/B)-zz)/(2*(1-zz)) for v in inv]
        lo, hi = 0.0, 0.45
        if sum(f(hi)) <= 1.0:
            for _ in range(80):
                m = (lo+hi)/2
                if sum(f(m)) > 1.0: lo = m
                else: hi = m
            z = (lo+hi)/2; p = f(z)
        else: p = [v/B for v in inv]; methode = "mul (repli)"
    tot = sum(p) or 1.0
    return {"p":{o:p[i]/tot for i,o in enumerate(ISSUES)},"commission":B-1.0,"z":z,"methode":methode}

def mouvement(po, pc):
    if not po or not pc: return None
    d = {o: math.log(max(pc.get(o,1e-9),1e-9)/max(po.get(o,1e-9),1e-9)) for o in ISSUES}
    mx = max(abs(v) for v in d.values()); issue = max(d, key=lambda o: abs(d[o]))
    return {"drift":d,"max":mx,"issue":issue,"sens":"vers" if d[issue]>0 else "contre"}

def fusionner(modele, marche, w):
    w = max(0.0, min(1.0, float(w)))
    p = {o:(max(marche.get(o,1e-9),1e-9)**w)*(max(modele.get(o,1e-9),1e-9)**(1-w)) for o in ISSUES}
    tot = sum(p.values()) or 1.0
    return {o:p[o]/tot for o in ISSUES}

def indexer_cotes_batch(reponse_odds):
    """Réponse /odds?league=X&season=Y&date=Z → dict fixture_id -> cotes 1N2."""
    out = {}
    for e in reponse_odds or []:
        fid = (e.get("fixture") or {}).get("id")
        if not fid: continue
        c = extraire_cotes_1n2([e])
        if c: out[fid] = c
    return out

def indexer_blessures_batch(reponse_injuries):
    """Réponse /injuries → dict fixture_id -> {team_id -> [injuries]}."""
    out = {}
    for b in reponse_injuries or []:
        fid = (b.get("fixture") or {}).get("id")
        tid = (b.get("team") or {}).get("id")
        if not fid or not tid: continue
        out.setdefault(fid, {}).setdefault(tid, []).append(b)
    return out

def impact_blessures(blessures_fixture, hid, aid):
    """Delta lambda (dom - ext) basé sur les absents 'Missing Fixture'."""
    if not blessures_fixture: return 0.0
    def _nb(tid):
        return sum(1 for b in blessures_fixture.get(tid, []) if b.get("type") == "Missing Fixture")
    delta = -BLESSURE_COEF * _nb(hid) + BLESSURE_COEF * _nb(aid)
    return max(-BLESSURE_BORNE, min(BLESSURE_BORNE, delta))


# ═══════════════════════════ BILANS & TIERS ═══════════════════════════

def bilan_matchs(matchs):
    if not matchs: return None
    n = len(matchs)
    v = sum(1 for bm,bp in matchs if bm > bp)
    nu = sum(1 for bm,bp in matchs if bm == bp)
    pts = 3*v + nu
    return {"n":n,"victoires":v,"nuls":nu,"defaites":n-v-nu,
            "taux_victoire":round(100*v/n,1),"pts_par_match":round(pts/n,2),
            "gf_par_match":round(sum(bm for bm,_ in matchs)/n,2),
            "ga_par_match":round(sum(bp for _,bp in matchs)/n,2)}

def tier_of(rank, n):
    if not rank or not n: return None
    if rank <= n/3: return "haut"
    if rank > 2*n/3: return "bas"
    return "milieu"

def performance_par_niveau(adversaires, historique, rang_par_nom, n_equipes):
    out = {t: None for t in TIERS}
    if not adversaires or not historique or not rang_par_nom or not n_equipes: return out
    buckets = {t: [] for t in TIERS}
    for adv, score in zip(adversaires, historique):
        t = tier_of(rang_par_nom.get(adv), n_equipes)
        if t: buckets[t].append(score)
    for t in TIERS: out[t] = bilan_matchs(buckets[t])
    return out

def phrase_performance(nom, perf, tier_adversaire):
    if not perf or not any(perf.values()):
        return f"Pas assez de matchs classés pour juger {nom} par niveau d'adversaire."
    parts = []
    for t in TIERS:
        b = perf[t]
        if b and b["n"] >= 2:
            parts.append(f"{b['taux_victoire']:.0f} % de victoires contre {TIERS_FR[t]} ({b['n']} matchs)")
    if not parts: return f"Pas assez de matchs classés pour juger {nom}."
    base = f"{nom} : " + ", ".join(parts) + "."
    if tier_adversaire and perf.get(tier_adversaire):
        b = perf[tier_adversaire]
        base += (f" L'adversaire du jour est dans {TIERS_FR[tier_adversaire]} : {b['taux_victoire']:.0f} % de "
                 f"victoires et {b['pts_par_match']:.1f} pts/match historiques contre ce niveau.")
    return base


# ═══════════════════════════ MODÈLE ═══════════════════════════

@dataclass
class Force:
    matchs: int = 0; buts_marques: int = 0; buts_pris: int = 0
    attaque: float = MOYENNE_LIGUE; defense: float = MOYENNE_LIGUE
    forme: List[str] = field(default_factory=list)


def _poids_temporels(dates, date_ref, demi_vie_jours):
    """Poids exp(-ln2 * jours / demi_vie). Uniforme si pas de dates."""
    if not dates or demi_vie_jours <= 0: return [1.0] * (len(dates) or 0)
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
        self.hist: Dict[str, List[Tuple[int,int]]] = {}
        self.hist_dom: Dict[str, List[Tuple[int,int]]] = {}
        self.hist_ext: Dict[str, List[Tuple[int,int]]] = {}
        self.adversaires: Dict[str, List[str]] = {}
        self.dates: Dict[str, List[str]] = {}
        self.dates_dom: Dict[str, List[str]] = {}
        self.dates_ext: Dict[str, List[str]] = {}
        self.mu = MOYENNE_LIGUE; self._n = 0; self._buts = 0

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
        self._n += 1; self._buts += bd+be
        if self._n >= 10: self.mu = max(0.4, self._buts/(2.0*self._n))

    def force(self, equipe, context=None, date_ref=None):
        if context == "dom":
            h = self.hist_dom.get(equipe, []); dates = self.dates_dom.get(equipe, [])
        elif context == "ext":
            h = self.hist_ext.get(equipe, []); dates = self.dates_ext.get(equipe, [])
        else:
            h = self.hist.get(equipe, []); dates = self.dates.get(equipe, [])
        h = h[-self.n_forme:]
        dates = dates[-self.n_forme:] if dates else []
        n = len(h)
        if n == 0:
            return Force(matchs=0, attaque=self.mu, defense=self.mu)
        w = _poids_temporels(dates, date_ref, self.demi_vie_jours) if len(dates) == n else [1.0]*n
        W = sum(w) or 1.0
        bm = sum(wi*x for wi,(x,_) in zip(w,h))
        bp = sum(wi*y for wi,(_,y) in zip(w,h))
        k = self.prior_k
        f = Force(matchs=n, buts_marques=sum(x for x,_ in h), buts_pris=sum(y for _,y in h),
                  attaque=(self.mu*k + bm)/(k + W), defense=(self.mu*k + bp)/(k + W))
        f.forme = ["V" if x>y else ("N" if x==y else "D") for x,y in h[-5:]]
        return f

    def fatigue(self, equipe, date_ref, dv=5, fen=21):
        return calculer_fatigue(self.dates.get(equipe, []), date_ref, dv, fen)

    def lambdas(self, dom, ext, date_ref=None):
        if len(self.hist.get(dom, [])) < MIN_MATCHS_EQUIPE or len(self.hist.get(ext, [])) < MIN_MATCHS_EQUIPE:
            return None
        if self.split_home_away:
            fh = self.force(dom, "dom", date_ref)
            fa = self.force(ext, "ext", date_ref)
        else:
            fh = self.force(dom, None, date_ref)
            fa = self.force(ext, None, date_ref)
        return (fh.attaque*fa.defense/self.mu*self.home_adv,
                fa.attaque*fh.defense/self.mu, fh, fa)

    def variances(self, fh, fa):
        vh = variance_produit([self.mu*self.prior_k+fh.buts_marques, self.mu*self.prior_k+fa.buts_pris])
        ve = variance_produit([self.mu*self.prior_k+fa.buts_marques, self.mu*self.prior_k+fh.buts_pris])
        return vh, ve

    def predire(self, dom, ext, delta=0.0, date_ref=None):
        base = self.lambdas(dom, ext, date_ref=date_ref)
        if base is None: return None
        lh, le, fh, fa = base
        if delta: lh *= math.exp(delta/2.0); le *= math.exp(-delta/2.0)
        vh, ve = self.variances(fh, fa)
        ch = chances_depuis_lambdas(lh, le, vh, ve, self.incertitude, rho=self.rho)
        if ch is None: return None
        ch.update({"buts_dom":lh,"buts_ext":le,"ecart":lh-le,"force_dom":fh,"force_ext":fa,
                   "mu":self.mu,"var_rel":(vh,ve),"delta":delta})
        return ch


def niveau_ecart(P):
    if not P: return ("—","")
    e = abs(P["ecart"])
    if e>=1.8: return ("déséquilibré","niv-flagrant")
    if e>=1.0: return ("avantage net","niv-avantage")
    if e>=0.4: return ("léger avantage","niv-leger")
    return ("équilibré","niv-equilibre")


# ═══════════════════════════ CLASSEMENT & ENJEU ═══════════════════════════

def _aplatir_classement(brut):
    table = []
    for ent in brut or []:
        for g in ((ent.get("league") or {}).get("standings") or []):
            for e in g or []: table.append(e)
    table.sort(key=lambda e: e.get("rank") or 999)
    return table

def table_classement(brut): return _aplatir_classement(brut)
def rang_par_nom(table):
    return {(e.get("team") or {}).get("name"): e.get("rank")
            for e in table or [] if (e.get("team") or {}).get("name")}
def moyenne_pts_classement(table):
    tp = sum(e.get("points") or 0 for e in table or [])
    tm = sum(((e.get("all") or {}).get("played")) or 0 for e in table or [])
    return (tp/tm) if tm else MOYENNE_LIGUE

def analyse_enjeu(brut, team_id, type_ligue="League", places_europe=5, nb_relegues=3):
    table = _aplatir_classement(brut)
    if not table: return None
    idx = next((i for i,e in enumerate(table) if (e.get("team") or {}).get("id")==team_id), None)
    if idx is None: return None
    n = len(table); total = 2*(n-1); e = table[idx]
    pts = e.get("points") or 0; played = ((e.get("all") or {}).get("played")) or 0
    restants = max(0, total-played); R = 3*restants; pos = idx+1
    def pts_at(i): return (table[i].get("points") or 0) if 0 <= i < n else 0
    rel_start, europe_end = n-nb_relegues+1, min(places_europe, n)
    dr = [x.get("rank") for x in table if "relegation" in str(x.get("description") or "").lower()]
    de = [x.get("rank") for x in table if any(k in str(x.get("description") or "").lower()
          for k in ("champions","europa","conference","qualification"))]
    if dr: rel_start = min(dr)
    if de: europe_end = max(de)
    if pos >= rel_start:
        ecart_sortie = pts_at(rel_start-2)-pts if rel_start-2 >= 0 else 0
        condamne = ecart_sortie > R; maintien = 20.0 if condamne else 100.0
        lib_m = "condamné (match pour l'honneur)" if condamne else "dans la zone rouge"
    else:
        marge = pts - pts_at(rel_start-1)
        maintien = 0.0 if marge > R else 100.0*_clamp01(1-marge/ENJEU_FENETRE_PTS)
        lib_m = "menacé par la relégation" if maintien > 15 else "maintien acquis"
    if pos == 1:
        avance = pts - pts_at(1) if n > 1 else 0
        titre = 0.0 if avance > R else 100.0*_clamp01(1-avance/ENJEU_FENETRE_PTS)
        lib_t = "titre acquis" if titre == 0 else "leader, défend sa place"
    else:
        retard = pts_at(0)-pts
        titre = 0.0 if retard > R else 100.0*_clamp01(1-retard/ENJEU_FENETRE_PTS)
        lib_t = "hors course pour le titre" if titre == 0 else "en course pour le titre"
    if pos <= europe_end:
        if europe_end < n:
            marge_e = pts - pts_at(europe_end)
            europe = 0.0 if marge_e > R else 100.0*_clamp01(1-marge_e/ENJEU_FENETRE_PTS)
        else: europe = 0.0
        lib_e = "place européenne à défendre" if europe > 15 else "place européenne acquise"
    else:
        retard_e = pts_at(europe_end-1)-pts
        europe = 0.0 if retard_e > R else 100.0*_clamp01(1-retard_e/ENJEU_FENETRE_PTS)
        lib_e = "en course pour l'Europe" if europe > 15 else "hors course européenne"
    scores = {"maintien":maintien,"titre":titre,"europe":europe}
    objectif = max(scores, key=scores.get); enjeu = scores[objectif]
    if enjeu < 15: objectif, lib = "aucun", "milieu de tableau sans objectif immédiat"
    else: lib = {"maintien":lib_m,"titre":lib_t,"europe":lib_e}[objectif]
    est_coupe = str(type_ligue or "").lower() == "cup"
    if est_coupe:
        enjeu = max(enjeu, ENJEU_PLANCHER_COUPE)
        if objectif == "aucun": objectif, lib = "coupe", "match à élimination directe"
    return {"score":round(enjeu,0),"objectif":objectif,"libelle":lib,
            "detail":{k:round(v,0) for k,v in scores.items()},"position":pos,"points":pts,
            "matchs_restants":restants,"points_restants":R,"coupe":est_coupe}

def correctif_enjeu(ed, ee, poids=POIDS_ENJEU_DEFAUT):
    if not ed or not ee or poids <= 0: return 0.0
    diff = (ed["score"]-ee["score"])/100.0
    return max(-ENJEU_BORNE_CORRECTIF, min(ENJEU_BORNE_CORRECTIF, poids*diff))

def phrase_enjeu(dom, ext, ed, ee):
    if not ed or not ee: return ""
    d, x = ed["score"], ee["score"]
    if abs(d-x) >= 30:
        fort, faible = (dom, ext) if d > x else (ext, dom)
        fe = ed if d > x else ee; we = ee if d > x else ed
        return (f"Asymétrie d'enjeu : {fort} joue gros ({fe['libelle']}, {fe['score']:.0f}/100) "
                f"tandis que {faible} a peu à gagner ({we['libelle']}, {we['score']:.0f}/100).")
    if d >= 70 and x >= 70:
        return f"Match à très fort enjeu des deux côtés ({dom} {d:.0f}/100, {ext} {x:.0f}/100)."
    if d <= 20 and x <= 20:
        return f"Enjeu faible pour les deux équipes : ni {dom} ni {ext} n'ont grand-chose à jouer."
    return f"Enjeu comparable : {dom} {d:.0f}/100 ({ed['libelle']}), {ext} {x:.0f}/100 ({ee['libelle']})."


# ═══════════════════════════ H2H ═══════════════════════════

def analyse_h2h(brut, hid, aid, date_ref=None):
    if not brut or not hid or not aid: return None
    ref = None
    if date_ref:
        try: ref = datetime.fromisoformat(str(date_ref)[:10])
        except (TypeError,ValueError): ref = None
    if ref is None: ref = datetime.now()
    vd=vn=ve=0; bd_tot=be_tot=0.0; w_diff=w_sum=0.0; ages=[]; derniers=[]
    for m in brut:
        fx=m.get("fixture") or {}; t=m.get("teams") or {}; g=m.get("goals") or {}
        mhid, maid = (t.get("home") or {}).get("id"), (t.get("away") or {}).get("id")
        gh, ga = g.get("home"), g.get("away")
        statut = ((fx.get("status") or {}).get("short") or "")
        if statut not in ("FT", "AET", "PEN") or gh is None or ga is None: continue
        if str(fx.get("date") or "")[:10] >= ref.date().isoformat(): continue
        if mhid==hid and maid==aid: b_dom, b_ext = gh, ga
        elif mhid==aid and maid==hid: b_dom, b_ext = ga, gh
        else: continue
        d = str(fx.get("date") or "")[:10]
        try:
            dm = datetime.fromisoformat(d); age = max(0.0,(ref-dm).days/365.25)
        except (TypeError,ValueError): continue
        poids = math.exp(-0.693*age/H2H_DEMIE_VIE_ANS)
        vd += int(b_dom>b_ext); vn += int(b_dom==b_ext); ve += int(b_dom<b_ext)
        bd_tot += b_dom; be_tot += b_ext; w_diff += poids*(b_dom-b_ext); w_sum += poids; ages.append(age)
        derniers.append({"date":d,"score":f"{b_dom}-{b_ext}"})
    n = vd+vn+ve
    if n == 0: return None
    derniers.sort(key=lambda x: x["date"], reverse=True)
    bete = None
    if n >= 4:
        if vd/n >= 0.70: bete = {"cote":"dom","taux":round(100*vd/n,0)}
        elif ve/n >= 0.70: bete = {"cote":"ext","taux":round(100*ve/n,0)}
    serres = sum(1 for x in derniers if abs(int(x["score"].split("-")[0])-int(x["score"].split("-")[1]))<=1)/n >= 0.70
    return {"n":n,"vict_dom":vd,"nuls":vn,"vict_ext":ve,"buts_dom_par_match":round(bd_tot/n,2),
            "buts_ext_par_match":round(be_tot/n,2),"diff_pondere":(w_diff/w_sum) if w_sum>0 else 0.0,
            "age_moyen_ans":round(sum(ages)/len(ages),1),"bete_noire":bete,"souvent_serres":bool(serres),
            "derniers":derniers[:6]}

def correctif_h2h(h, poids=POIDS_H2H_DEFAUT):
    if not h or poids <= 0: return 0.0
    n = h["n"]; b = poids*h["diff_pondere"]*(n/(n+H2H_K_PRUDENCE))
    return max(-H2H_BORNE, min(H2H_BORNE, b))

def phrase_h2h(dom, ext, h):
    if not h: return ""
    p = [f"Confrontations directes : {h['vict_dom']} v. {dom}, {h['nuls']} nul(s), {h['vict_ext']} v. {ext} sur {h['n']}."]
    if h["bete_noire"]:
        qui = dom if h["bete_noire"]["cote"]=="dom" else ext
        p.append(f"{qui} fait figure de bête noire ({h['bete_noire']['taux']:.0f} %).")
    if h["souvent_serres"]: p.append("Ces duels sont souvent serrés.")
    if h["age_moyen_ans"] >= 3: p.append(f"Ces confrontations ont en moyenne {h['age_moyen_ans']:.0f} ans.")
    return " ".join(p)


# ═══════════════════════════ PROGRESSION / STRATÉGIE / CARTONS / FATIGUE ═══════════════════════════

def progression_equipe(historique, n=5):
    h = list(historique)
    if len(h) < 4: return None
    n = min(n, max(2, len(h)//2)); rec, prev = h[-n:], h[-2*n:-n]
    if not prev: return None
    r, p = bilan_matchs(rec), bilan_matchs(prev); delta = r["pts_par_match"]-p["pts_par_match"]
    if delta > 0.4: tend, cls = "en progression", "up"
    elif delta < -0.4: tend, cls = "en recul", "down"
    else: tend, cls = "stable", "flat"
    return {"recent":r,"precedent":p,"delta_pts":round(delta,2),"tendance":tend,"classe":cls,"n":n}

def stats_equipe_complete(api, team_id, league_id, season):
    if not (team_id and league_id and season): return None
    try: d = api._get("teams/statistics",{"team":int(team_id),"league":int(league_id),"season":int(season)},TTL_LONG)
    except Erreur: return None
    r = d.get("response")
    if not isinstance(r, dict) or not r: return None
    fx = r.get("fixtures") or {}; g = r.get("goals") or {}; cards = r.get("cards") or {}
    lineups = r.get("lineups") or []
    played = (fx.get("played") or {}).get("total") or 0
    if not played: return None
    formation = None
    if isinstance(lineups, list) and lineups:
        formation = (sorted(lineups, key=lambda x:-(x.get("played") or 0))[0].get("formation") or None)
    y = (cards.get("yellowcards") or {}).get("total") or 0
    rd = (cards.get("redcards") or {}).get("total") or 0
    return {"played":played,"wins":(fx.get("wins") or {}).get("total") or 0,
            "draws":(fx.get("draws") or {}).get("total") or 0,"losses":(fx.get("loses") or {}).get("total") or 0,
            "gf_avg":float((g.get("for") or {}).get("average",{}).get("total") or 0),
            "ga_avg":float((g.get("against") or {}).get("average",{}).get("total") or 0),
            "clean_sheets":(fx.get("clean_sheet") or {}).get("total") or 0,
            "failed_to_score":(fx.get("failed_to_score") or {}).get("total") or 0,
            "yellow":y,"red":rd,"yellow_par_match":y/played,"red_par_match":rd/played,
            "formation":formation,"forme":r.get("form","")}

def profil_structural(s):
    if not s: return None
    f = (s.get("formation") or "").strip()
    parts = [int(x) for x in f.split("-") if x.strip().isdigit()]
    ratio = s["gf_avg"]/max(s["ga_avg"],0.1); cs = 100*s["clean_sheets"]/max(s["played"],1)
    if parts and parts[0] >= 5: base = "bloc bas"
    elif parts and len(parts) >= 3 and parts[-1] >= 3: base = "offensif"
    elif parts and len(parts) >= 2 and parts[1] >= 4: base = "controle"
    else: base = "equilibre"
    if ratio >= 1.5 and base in ("equilibre","controle"): base = "offensif"
    if ratio <= 0.8 and base in ("equilibre","offensif"): base = "bloc bas"
    return {"profil":base,"formation":f or "inconnue","ratio_buts":round(ratio,2),
            "clean_sheets_pct":round(cs,0),"desc":PROFILS_STRUCT[base]}

def scenario_match(pd, pe):
    if not pd or not pe: return None
    cle = (pd["profil"], pe["profil"])
    titre, desc = SCENARIOS.get(cle, ("Duel mixte","Profils différents sans schéma dominant."))
    return {"titre":titre,"description":desc,"profil_dom":pd["profil"],"profil_ext":pe["profil"]}

def risque_cartons(sd, se):
    if not sd or not se: return None
    y = sd["yellow_par_match"]+se["yellow_par_match"]; r = sd["red_par_match"]+se["red_par_match"]
    score = min(100.0,(y/4.0)*70+(r/0.25)*30)
    niveau, cls = ("élevé","haut") if score>=70 else ("modéré","moyen") if score>=45 else ("faible","bas")
    return {"score":round(score,1),"niveau":niveau,"classe":cls,
            "jaunes_dom":round(sd["yellow_par_match"],2),"jaunes_ext":round(se["yellow_par_match"],2),
            "rouges_dom":sd["red"],"rouges_ext":se["red"],"cumul_jaunes_par_match":round(y,2)}

def calculer_fatigue(dates_matchs, date_ref, dv=5, fen=21):
    try: ref = datetime.fromisoformat(str(date_ref)[:10])
    except (TypeError,ValueError):
        return {"score":0.0,"niveau":"inconnu","matchs_fenetre":0,"charge":0.0}
    fenetre = timedelta(days=fen); charge=0.0; n=0; jours=[]
    for d in dates_matchs:
        try: dm = datetime.fromisoformat(str(d)[:10])
        except (TypeError,ValueError): continue
        if dm >= ref or dm < ref-fenetre: continue
        delta = (ref-dm).days; charge += math.exp(-0.693*delta/dv); n += 1; jours.append(delta)
    score = min(100.0,(charge/4.0)*50)
    niveau = ("très fatiguée" if score>=75 else "fatiguée" if score>=55 else "correcte" if score>=35 else "fraîche")
    return {"score":round(score,1),"niveau":niveau,"matchs_fenetre":n,"charge":round(charge,2),
            "derniers_matchs_jours":sorted(jours)[:5]}

def charger_approfondi(api, modele, dom, ext, hid, aid, lid, sea,
                       date_ref=None, moyenne_pts=MOYENNE_LIGUE,
                       utiliser_h2h=True, poids_h2h=POIDS_H2H_DEFAUT):
    sd = stats_equipe_complete(api, hid, lid, sea)
    se = stats_equipe_complete(api, aid, lid, sea)
    pd, pe = profil_structural(sd), profil_structural(se)
    h2h_brut = []
    if utiliser_h2h:
        try: h2h_brut = api.h2h(hid, aid, 10)
        except Erreur: h2h_brut = []
    return {"stats_dom":sd,"stats_ext":se,"profil_dom":pd,"profil_ext":pe,
            "scenario":scenario_match(pd,pe),"cartons":risque_cartons(sd,se),
            "progression_dom":progression_equipe(modele.hist.get(dom,[])) if modele else None,
            "progression_ext":progression_equipe(modele.hist.get(ext,[])) if modele else None,
            "h2h":analyse_h2h(h2h_brut,hid,aid,date_ref),
            "coach_dom":stats_coach(api,hid,dom,date_ref,moyenne_pts),
            "coach_ext":stats_coach(api,aid,ext,date_ref,moyenne_pts)}


# ═══════════════════════════ COACHS ═══════════════════════════

def indice_coach(bilan, moyenne_pts_ligue, k=COACH_K_PRUDENCE):
    if not bilan or not bilan["n"]: return None
    reg = (bilan["pts_par_match"]*bilan["n"] + moyenne_pts_ligue*k) / (bilan["n"] + k)
    return round(max(0.0, min(100.0, 100.0*reg/3.0)), 1)

def stats_coach(api, team_id, team_nom, date_ref, moyenne_pts_ligue):
    if not team_id: return None
    try: cs = api._get("coachs",{"team":int(team_id)},TTL_LONG).get("response") or []
    except Erreur: return None
    if not cs: return None
    c = cs[0]; debut = None
    for car in (c.get("career") or []):
        if (car.get("team") or {}).get("id") == team_id: debut = car.get("start"); break
    ref = None
    try: ref = datetime.fromisoformat(str(date_ref)[:10])
    except (TypeError,ValueError): ref = datetime.now()
    if debut:
        try: from_date = datetime.fromisoformat(str(debut)[:10]).date().isoformat()
        except (TypeError,ValueError): from_date = (ref-timedelta(days=365)).date().isoformat()
    else: from_date = (ref-timedelta(days=365)).date().isoformat()
    to_date = ref.date().isoformat()
    try:
        fx = api._get("fixtures",{"team":int(team_id),"from":from_date,"to":to_date,"status":"FT"},TTL_LONG).get("response",[]) or []
    except Erreur: fx = []
    oriented = []
    for m in fx:
        t = m.get("teams") or {}; g = m.get("goals") or {}
        hn = (t.get("home") or {}).get("name"); an = (t.get("away") or {}).get("name")
        gh, ga = g.get("home"), g.get("away")
        if gh is None or ga is None: continue
        if hn == team_nom: oriented.append((gh, ga))
        elif an == team_nom: oriented.append((ga, gh))
    bilan = bilan_matchs(oriented)
    trophees = 0
    try: trophees = len(api._get("trophies",{"coach":c.get("id")},TTL_LONG).get("response") or [])
    except Erreur: trophees = 0
    return {"nom":c.get("name","?"),"nationalite":c.get("nationality","?"),"arrivee":debut,
            "depuis_ans":round((ref-datetime.fromisoformat(from_date)).days/365.25,1) if from_date else None,
            "bilan":bilan,"indice":indice_coach(bilan,moyenne_pts_ligue) if bilan else None,"trophees":trophees}

def phrase_coach(nom_equipe, c):
    if not c: return f"Entraîneur de {nom_equipe} : données indisponibles."
    b = c.get("bilan")
    if not b: return f"{c['nom']} dirige {nom_equipe}, mais aucun match terminé trouvé depuis son arrivée."
    return (f"{c['nom']} ({c['nationalite']}) est en poste depuis {c['depuis_ans']} an(s) : "
            f"{b['victoires']} v / {b['nuls']} n / {b['defaites']} d, soit {b['pts_par_match']:.2f} pts/match. "
            f"Indice régularisé : {c['indice']:.0f}/100. {c['trophees']} trophée(s) en carrière.")


# ═══════════════════════════ TRADING ═══════════════════════════

def kelly_fraction(pm, cote):
    if cote <= 1.0 or pm <= 0: return 0.0
    b = cote-1.0; return max(0.0,(pm*b-(1-pm))/b)

def opportunites_trading(modele_p, marche_p, cotes_brutes, seuil=0.05):
    ops = []
    for o in ISSUES:
        cote = (cotes_brutes or {}).get(o)
        if not cote or cote <= 1.0: continue
        pm = modele_p.get(o,0.0); pma = (marche_p or {}).get(o,pm); pi = 1.0/cote
        val = pm-pi
        if abs(pm-pma) >= seuil or abs(val) >= seuil:
            ops.append({"issue":o,"prob_modele":pm,"prob_marche":pma,"prob_implicite_cote":pi,
                        "valeur_vs_cote":val,"cote":cote,"kelly":kelly_fraction(pm,cote),
                        "type":"BACK" if val>0.02 else ("LAY" if val<-0.02 else "NEUTRE")})
    ops.sort(key=lambda x: abs(x["valeur_vs_cote"]), reverse=True)
    return ops

def signaux_trading(a):
    s = []
    mv = a.get("mouvement")
    if mv and mv["max"] >= 0.10: s.append(f"Mouvement fort ({100*mv['max']:.0f} %) {mv['sens']} {mv['issue']}.")
    if a.get("diverge"): s.append("Désaccord modèle/marché marqué.")
    ops = a.get("opportunites") or []
    nb = sum(1 for o in ops if o["type"]=="BACK"); nl = sum(1 for o in ops if o["type"]=="LAY")
    if nb: s.append(f"{nb} signal(s) BACK.")
    if nl: s.append(f"{nl} signal(s) LAY.")
    return s


# ═══════════════════════════ API ═══════════════════════════

class ApiFootball:
    BASE = "https://v3.football.api-sports.io"
    def __init__(self, cle):
        self.cle = (cle or "").strip(); self.s = requests.Session()
        if self.cle: self.s.headers.update({"x-apisports-key":self.cle})
        self.restantes = None; self.erreurs: List[str] = []
    def _err(self, m): self.erreurs = (self.erreurs+[str(m)[:160]])[-12:]
    def _cache_path(self, ep, pr):
        return CACHE/(hashlib.sha256((ep+json.dumps(pr,sort_keys=True)).encode()).hexdigest()[:32]+".json")
    def _get(self, ep, pr=None, ttl=TTL_NORMAL):
        if not self.cle: raise Erreur("Clé API-Football absente.")
        pr = pr or {}; p = self._cache_path(ep, pr)
        if p.exists() and time.time()-p.stat().st_mtime < ttl:
            try: return json.loads(p.read_text(encoding="utf-8"))
            except Exception: pass
        r = None
        for k in range(3):
            try: r = self.s.get(f"{self.BASE}/{ep}", params=pr, timeout=25)
            except requests.RequestException as e:
                if k == 2: self._err(f"{ep}: {e}"); raise Erreur(f"Connexion impossible : {e}")
                time.sleep(2**k); continue
            if r.status_code == 429:
                if k == 2: raise Erreur("Quota API atteint.")
                time.sleep(2**k+1); continue
            if r.status_code >= 400: self._err(f"{ep}: HTTP {r.status_code}"); raise Erreur(f"Erreur API {r.status_code}")
            break
        if r is None: raise Erreur("Aucune réponse.")
        if "x-ratelimit-requests-remaining" in r.headers:
            try: self.restantes = int(r.headers["x-ratelimit-requests-remaining"])
            except ValueError: pass
        try: d = r.json()
        except ValueError: raise Erreur("Réponse illisible.")
        if d.get("errors"): self._err(f"{ep}: {d['errors']}"); raise Erreur(f"API : {d['errors']}")
        try: p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        except Exception: pass
        return d
    def matchs_du_jour(self, ds): return self._get("fixtures",{"date":ds,"timezone":"Africa/Abidjan"},TTL_COURT).get("response",[]) or []
    def saison(self, l, a): return self._get("fixtures",{"league":l,"season":a},TTL_LONG).get("response",[]) or []
    def classement(self, l, a): return self._get("standings",{"league":l,"season":a},TTL_LONG).get("response",[]) or []
    def cotes(self, f): return self._get("odds",{"fixture":int(f)},TTL_NORMAL).get("response",[]) or []
    def cotes_ligue_jour(self, league_id, season, jour):
        return self._get("odds",{"league":int(league_id),"season":int(season),"date":jour},TTL_COURT).get("response",[]) or []
    def blessures(self, f): return self._get("injuries",{"fixture":int(f)},TTL_NORMAL).get("response",[]) or []
    def blessures_ligue_jour(self, league_id, season, jour):
        return self._get("injuries",{"league":int(league_id),"season":int(season),"date":jour},TTL_NORMAL).get("response",[]) or []
    def h2h(self, t1, t2, n=10):
        if not t1 or not t2: return []
        return self._get("fixtures/headtohead",{"h2h":f"{int(t1)}-{int(t2)}","last":n},TTL_LONG).get("response",[]) or []


def extraire_cotes_1n2(brut):
    m = {"Home":"1","Draw":"N","Away":"2"}
    for e in brut or []:
        for bk in (e.get("bookmakers") or []):
            for bet in (bk.get("bets") or []):
                if bet.get("name") != "Match Winner": continue
                c = {}
                for v in (bet.get("values") or []):
                    if v.get("value") in m:
                        try: c[m[v["value"]]] = float(v["odd"])
                        except (TypeError,ValueError): pass
                if all(o in c and c[o] > 1.0 for o in ISSUES): return c
    return None

def matchs_termines_depuis_api(fx):
    out = []
    for f in fx or []:
        fx0 = f.get("fixture") or {}
        if ((fx0.get("status") or {}).get("short") or "") not in ("FT","AET","PEN"): continue
        t = f.get("teams") or {}; g = f.get("goals") or {}
        bd, be = g.get("home"), g.get("away")
        dn, en = (t.get("home") or {}).get("name"), (t.get("away") or {}).get("name")
        d = str(fx0.get("date") or "")[:10]
        if not (dn and en and isinstance(bd,int) and isinstance(be,int) and len(d)==10): continue
        out.append({"date":d,"dom":dn,"ext":en,"bd":bd,"be":be,"ouverture":None,"cloture":None,
                    "a_cloture":False,"id":fx0.get("id")})
    out.sort(key=lambda m: m["date"])
    return out

def charger_saison_historique(code, saison):
    s = str(saison).strip()
    if len(s)==4 and s.isdigit():
        a = int(s); s = f"{a%100:02d}{(a+1)%100:02d}"
    url = f"https://www.football-data.co.uk/mmz4281/{s}/{code}.csv"
    cache = CACHE/f"fd_{code}_{s}.csv"; txt = None
    if cache.exists():
        try:
            if time.time()-cache.stat().st_mtime < TTL_LONG: txt = cache.read_text(encoding="utf-8", errors="replace")
        except OSError: txt = None
    if txt is None:
        try:
            r = requests.get(url, timeout=30); r.raise_for_status()
            txt = r.content.decode("utf-8", errors="replace")
            try: cache.write_text(txt, encoding="utf-8")
            except OSError: pass
        except Exception as e: raise Erreur(f"Téléchargement impossible ({url}) : {e}")
    rows = list(csv.DictReader(io.StringIO(txt)))
    if not rows: raise Erreur("CSV vide.")
    cols = set(rows[0].keys())
    clot = next((t for t in (("B365CH","B365CD","B365CA"),("AvgCH","AvgCD","AvgCA"),
                             ("PSCH","PSCD","PSCA"),("MaxCH","MaxCD","MaxCA")) if set(t) <= cols), None)
    ouv = next((t for t in (("B365H","B365D","B365A"),("AvgH","AvgD","AvgA"),("PSH","PSD","PSA"),
                            ("MaxH","MaxD","MaxA"),("BbMxH","BbMxD","BbMxA")) if set(t) <= cols), None)
    if ouv is None: raise Erreur("Aucune colonne de cotes reconnue dans ce CSV.")
    def date_ok(v):
        v = str(v or "").strip()
        for f in ("%d/%m/%Y","%d/%m/%y","%Y-%m-%d"):
            try: return datetime.strptime(v,f).date().isoformat()
            except ValueError: continue
        return None
    out = []
    for r in rows:
        d = date_ok(r.get("Date"))
        if not d: continue
        try:
            bd, be = int(r["FTHG"]), int(r["FTAG"])
            o = {"1":float(r[ouv[0]]),"N":float(r[ouv[1]]),"2":float(r[ouv[2]])}
        except (TypeError,ValueError,KeyError): continue
        if any(not math.isfinite(v) or v<=1.0 for v in o.values()): continue
        c = None
        if clot:
            try:
                c = {"1":float(r[clot[0]]),"N":float(r[clot[1]]),"2":float(r[clot[2]])}
                if any(not math.isfinite(v) or v<=1.0 for v in c.values()): c = None
            except (TypeError,ValueError,KeyError): c = None
        out.append({"date":d,"dom":str(r.get("HomeTeam","")).strip(),"ext":str(r.get("AwayTeam","")).strip(),
                    "bd":bd,"be":be,"ouverture":o,"cloture":c,"a_cloture":c is not None})
    out.sort(key=lambda m: m["date"])
    if not out: raise Erreur("Aucun match exploitable dans ce CSV.")
    return out


# ═══════════════════════════ ANALYSE ═══════════════════════════

def analyser_match(modele, dom, ext, ouverture=None, cloture=None, cotes_brutes=None,
                   date_match=None, methode="shin", poids=0.80, seuil_drift=0.06, seuil_res=0.10,
                   module_avance=False, h2h_brut=None, hid=None, aid=None,
                   utiliser_h2h=True, poids_h2h=POIDS_H2H_DEFAUT,
                   classement_brut=None, type_ligue="League", utiliser_enjeu=False, poids_enjeu=POIDS_ENJEU_DEFAUT,
                   places_europe=5, nb_relegues=3,
                   blessures_fixture=None, utiliser_blessures=False) -> Dict:
    P_base = modele.predire(dom, ext, 0.0, date_ref=date_match)
    out = {"dom":dom,"ext":ext,"modele":P_base,"modele_sans_correctifs":P_base,
           "cotes_brutes":cotes_brutes,"ouverture":None,"cloture":None,"marche":None,"mouvement":None,
           "fusion":None,"desaccord":None,"max_desaccord":None,"diverge":False,"signal":"aucun",
           "affiche":None,"confiance":None,"favori":None,"opportunites":[],"signaux_trading":[],
           "fatigue":None,"progression_dom":None,"progression_ext":None,"h2h":None,"delta_h2h":0.0,
           "enjeu_dom":None,"enjeu_ext":None,"delta_enjeu":0.0,
           "blessures_dom":None,"blessures_ext":None,"delta_blessures":0.0,
           "perf_dom":None,"perf_ext":None,"tier_adv_dom":None,"tier_adv_ext":None,
           "_rang":None,"_n_eq":0,"_moy_pts":MOYENNE_LIGUE}
    if P_base is None:
        out["motif"] = "historique insuffisant pour au moins une équipe"; return out

    table = table_classement(classement_brut)
    rang = rang_par_nom(table); n_eq = len(table); moy_pts = moyenne_pts_classement(table)
    out["_rang"], out["_n_eq"], out["_moy_pts"] = rang, n_eq, moy_pts

    h = analyse_h2h(h2h_brut or [], hid, aid, date_match); out["h2h"] = h
    d_h2h = correctif_h2h(h, poids_h2h) if (utiliser_h2h and h) else 0.0
    ed = analyse_enjeu(classement_brut, hid, type_ligue, places_europe, nb_relegues) if hid else None
    ee = analyse_enjeu(classement_brut, aid, type_ligue, places_europe, nb_relegues) if aid else None
    out["enjeu_dom"], out["enjeu_ext"] = ed, ee
    d_enj = correctif_enjeu(ed, ee, poids_enjeu) if utiliser_enjeu else 0.0
    d_bles = impact_blessures(blessures_fixture, hid, aid) if utiliser_blessures else 0.0
    out["delta_h2h"], out["delta_enjeu"], out["delta_blessures"] = d_h2h, d_enj, d_bles
    if blessures_fixture:
        out["blessures_dom"] = len(blessures_fixture.get(hid, []))
        out["blessures_ext"] = len(blessures_fixture.get(aid, []))

    out["perf_dom"] = performance_par_niveau(modele.adversaires.get(dom,[]), modele.hist.get(dom,[]), rang, n_eq)
    out["perf_ext"] = performance_par_niveau(modele.adversaires.get(ext,[]), modele.hist.get(ext,[]), rang, n_eq)
    out["tier_adv_dom"] = tier_of(rang.get(ext), n_eq)
    out["tier_adv_ext"] = tier_of(rang.get(dom), n_eq)

    delta = d_h2h + d_enj + d_bles
    P = modele.predire(dom, ext, delta, date_ref=date_match) if delta else P_base
    out["modele"] = P

    O = demarger(ouverture, methode) if ouverture else None
    C = demarger(cloture, methode) if cloture else None
    out["ouverture"], out["cloture"] = O, C; out["marche"] = C or O
    if O and C:
        mv = mouvement(O["p"], C["p"]); out["mouvement"] = mv
        out["signal"] = ("fort" if mv and mv["max"]>=seuil_drift*1.6 else "net" if mv and mv["max"]>=seuil_drift else "calme")
    if C or O:
        marche = (C or O)["p"]
        out["fusion"] = fusionner(P["chances"], marche, poids)
        res = {o: P["chances"][o]-marche[o] for o in ISSUES}
        out["desaccord"] = res; out["max_desaccord"] = max(abs(v) for v in res.values())
        out["diverge"] = out["max_desaccord"] >= seuil_res
    else: out["fusion"] = P["chances"]
    choix = out["fusion"]; out["affiche"] = choix; out["confiance"] = max(choix.values()); out["favori"] = max(choix, key=choix.get)
    if date_match:
        out["fatigue"] = {"dom":modele.fatigue(dom,date_match),"ext":modele.fatigue(ext,date_match)}
    out["progression_dom"] = progression_equipe(modele.hist.get(dom,[]))
    out["progression_ext"] = progression_equipe(modele.hist.get(ext,[]))
    if module_avance and cotes_brutes:
        out["opportunites"] = opportunites_trading(P["chances"], (O or C)["p"] if (O or C) else P["chances"], cotes_brutes)
        out["signaux_trading"] = signaux_trading(out)
    return out


# ═══════════════════════════ DIAGNOSTIC APPROFONDI ═══════════════════════════

def diagnostic_match(a, dom, ext, modele, utiliser_h2h=True, poids_h2h=0.15,
                     utiliser_enjeu=False, poids_enjeu=0.10, methode="shin", poids=0.80) -> Dict:
    if not a.get("modele"): return {"erreur": "pronostic indisponible"}
    coherence = {"contradictions": [], "statut": "cohérent"}
    P = a["modele"]; ecart = abs(P["ecart"])
    if ecart >= 1.0 and a["confiance"] < 0.55:
        coherence["contradictions"].append(f"Écart de buts élevé ({ecart:.2f}) mais confiance faible ({100*a['confiance']:.0f} %)")
        coherence["statut"] = "tension"
    if a.get("diverge") and a["max_desaccord"] >= 0.15:
        coherence["contradictions"].append(f"Désaccord modèle/marché important ({100*a['max_desaccord']:.0f} points)")
        coherence["statut"] = "divergence marquée"

    asymetrie = {"variable_dominante": None, "explication": ""}
    if a.get("desaccord"):
        res = a["desaccord"]; issue_max = max(res, key=lambda o: abs(res[o])); ecart_max = abs(res[issue_max])
        if ecart_max >= 0.05:
            contributions = []
            if a.get("delta_h2h") and abs(a["delta_h2h"]) > 0.05: contributions.append(("H2H", abs(a["delta_h2h"])))
            if a.get("delta_enjeu") and abs(a["delta_enjeu"]) > 0.05: contributions.append(("enjeu", abs(a["delta_enjeu"])))
            if a.get("delta_blessures") and abs(a["delta_blessures"]) > 0.02: contributions.append(("blessures", abs(a["delta_blessures"])))
            if a.get("progression_dom") and a["progression_dom"]["classe"] != "flat": contributions.append(("forme récente", 0.08))
            if contributions:
                dv = max(contributions, key=lambda x: x[1])
                asymetrie["variable_dominante"] = dv[0]
                asymetrie["explication"] = (f"L'écart de {100*ecart_max:.0f} points sur l'issue {issue_max} "
                                            f"est principalement porté par {dv[0]}.")
            else:
                asymetrie["explication"] = (f"L'écart de {100*ecart_max:.0f} points sur l'issue {issue_max} "
                                            f"ne s'explique pas par H2H, enjeu, blessures ou forme.")

    sensibilite = {"variations": []}
    P_base = a["modele_sans_correctifs"]
    if P_base:
        p_base = P_base["chances"][a["favori"]]
        if a.get("delta_h2h") and abs(a["delta_h2h"]) > 0.01:
            diff = p_base - a["modele"]["chances"][a["favori"]]
            if abs(diff) > 0.02: sensibilite["variations"].append(f"Sans H2H : {100*diff:+.1f} points sur {a['favori']}")
        if a.get("marche"):
            p_50 = fusionner(P_base["chances"], a["marche"]["p"], 0.5)
            d50 = p_50[a["favori"]] - a["affiche"][a["favori"]]
            if abs(d50) > 0.02: sensibilite["variations"].append(f"Avec poids marché 50% : {100*d50:+.1f} points sur {a['favori']}")
            d100 = a["marche"]["p"][a["favori"]] - a["affiche"][a["favori"]]
            if abs(d100) > 0.02: sensibilite["variations"].append(f"Avec poids marché 100% : {100*d100:+.1f} points sur {a['favori']}")

    risque = {"score": 0, "niveau": "faible", "raisons": []}
    if a.get("h2h") and a["h2h"]["n"] < 3:
        risque["score"] += 1; risque["raisons"].append(f"H2H limité ({a['h2h']['n']} matchs)")
    pd, pe = a.get("progression_dom"), a.get("progression_ext")
    if pd and pe and pd["classe"]=="down" and pe["classe"]=="down":
        risque["score"] += 2; risque["raisons"].append("Les deux équipes en recul")
    if pd and pd["classe"]=="down": risque["score"] += 1; risque["raisons"].append(f"{dom} en recul")
    if pe and pe["classe"]=="down": risque["score"] += 1; risque["raisons"].append(f"{ext} en recul")
    if risque["score"] >= 3: risque["niveau"] = "élevé"
    elif risque["score"] >= 2: risque["niveau"] = "modéré"

    scenario_profil = {"description": ""}
    if a.get("marche"):
        p_nul = a["marche"]["p"]["N"]
        if p_nul > 0.30: scenario_profil["description"] = "Match avec forte probabilité de nul (> 30 %)"
        elif a["confiance"] > 0.70: scenario_profil["description"] = f"Match avec favori net ({100*a['confiance']:.0f} %)"
        elif P.get("plus_2_5", 0) > 0.60: scenario_profil["description"] = "Match probablement ouvert (> 60 % de plus de 2,5 buts)"
        else: scenario_profil["description"] = "Match équilibré sans profil dominant"

    valeur_conditionnelle = {"issue": None, "description": ""}
    if a.get("desaccord") and a["max_desaccord"] >= 0.05:
        res = a["desaccord"]; issue_max = max(res, key=lambda o: abs(res[o])); ecart_max = res[issue_max]
        valeur_conditionnelle["issue"] = issue_max
        if ecart_max > 0:
            valeur_conditionnelle["description"] = (f"Le modèle voit plus de chances que le marché sur l'issue {issue_max} "
                                                    f"(écart {100*ecart_max:+.1f} points)")
        else:
            valeur_conditionnelle["description"] = (f"Le modèle voit moins de chances que le marché sur l'issue {issue_max} "
                                                    f"(écart {100*ecart_max:+.1f} points)")

    return {"coherence":coherence,"asymetrie":asymetrie,"sensibilite":sensibilite,
            "risque":risque,"scenario_profil":scenario_profil,"valeur_conditionnelle":valeur_conditionnelle}


def diagnostic_global(analyses) -> Dict:
    if not analyses: return {"erreur": "aucune analyse"}
    clusters = {"favori_net": [], "equilibre": [], "desaccord": [], "donnees_insuffisantes": []}
    for fid, a in analyses.items():
        if not a.get("modele"): clusters["donnees_insuffisantes"].append(fid); continue
        if a.get("diverge"): clusters["desaccord"].append(fid)
        elif a["confiance"] >= 0.60 and abs(a["modele"]["ecart"]) >= 0.8: clusters["favori_net"].append(fid)
        else: clusters["equilibre"].append(fid)
    contexte_saison = {"coherences": [], "incoherences": []}
    for fid, a in analyses.items():
        ed, ee = a.get("enjeu_dom"), a.get("enjeu_ext")
        if not ed or not ee: continue
        if ed["position"] == 1 and ed["score"] < 40:
            contexte_saison["incoherences"].append(f"{a['dom']} est leader mais enjeu faible ({ed['score']:.0f}/100)")
        if ee["position"] == 1 and ee["score"] < 40:
            contexte_saison["incoherences"].append(f"{a['ext']} est leader mais enjeu faible ({ee['score']:.0f}/100)")
        if ed["detail"]["maintien"] == 100 and ed["score"] < 60:
            contexte_saison["incoherences"].append(f"{a['dom']} est en zone rouge mais enjeu modéré ({ed['score']:.0f}/100)")
        if ee["detail"]["maintien"] == 100 and ee["score"] < 60:
            contexte_saison["incoherences"].append(f"{a['ext']} est en zone rouge mais enjeu modéré ({ee['score']:.0f}/100)")
    valides = [a for a in analyses.values() if a.get("modele")]
    resume = {"total": len(analyses), "avec_modele": len(valides),
              "avec_divergence": sum(1 for a in valides if a.get("diverge")),
              "confiance_moyenne": (sum(a["confiance"] for a in valides)/len(valides)) if valides else 0.0,
              "ecart_moyen": (sum(abs(a["modele"]["ecart"]) for a in valides)/len(valides)) if valides else 0.0}
    return {"clusters": clusters, "contexte_saison": contexte_saison, "resume": resume}


# ═══════════════════════════ CALIBRATION / VÉRIFICATION SAISON ═══════════════════════════

def phrase_calibration(calibration, ecart_calibration):
    if not calibration: return "Pas assez de matchs pour juger la calibration."
    fiables = [c for c in calibration if c.get("fiable")]
    if not fiables: return "Trop peu de matchs par tranche pour juger la calibration."
    mauvais = [c for c in fiables if abs(c["ecart"]) >= 0.08]
    if not mauvais:
        return "La calibration est bonne : nos annonces correspondent aux fréquences observées."
    if ecart_calibration > 0.05:
        return "Nous sommes trop optimistes : on annonce plus que ce qui arrive."
    if ecart_calibration < -0.05:
        return "Nous sommes trop prudents : ce qu'on annonce arrive plus souvent que prévu."
    return "La calibration est correcte dans l'ensemble."


def verifier_sur_saison(M, methode, poids, prudence, avantage, n_forme, doute, part,
                        progression=None, rho=0.0, split_home_away=False, demi_vie_jours=DEMI_VIE_JOURS):
    """Évaluation chronologique par date, avec comparaisons sur matchs communs."""
    from itertools import groupby
    from statistics import mean, stdev
    if not M or len(M) < 40:
        return {"ok": False, "phrase": "Saison trop courte pour tester."}
    M = sorted(M, key=lambda m: m["date"])
    dates = sorted({m["date"] for m in M})
    cut = int(len(M) * part)
    if cut < 20 or len(M) - cut < 10:
        return {"ok": False, "phrase": "Découpage impossible."}
    # Garder une journée entière du même côté de la séparation.
    date_coupure = M[cut]["date"]
    train = [m for m in M if m["date"] < date_coupure]
    test_m = [m for m in M if m["date"] >= date_coupure]
    if len(train) < 20:
        return {"ok": False, "phrase": "Pas assez de journées pour apprendre."}
    modele = ModeleButs(prudence, avantage, n_forme, doute, rho=rho,
                        split_home_away=split_home_away, demi_vie_jours=demi_vie_jours)
    def enregistrer(m):
        modele.enregistrer(m["dom"], m["ext"], m["bd"], m["be"], m["date"])
    for m in train:
        enregistrer(m)
    pertes = {k: [] for k in ("modele", "ouverture", "cloture", "fusion")}
    paires = {k: [] for k in ("mo", "mc", "fc")}
    calibration_brute = {}
    lignes, qc_list = [], []
    for _, groupe in groupby(test_m, key=lambda m: m["date"]):
        jour = list(groupe)
        for m in jour:
            if progression: progression(len(lignes), len(test_m))
            P = modele.predire(m["dom"], m["ext"], date_ref=m["date"])
            if P is None: continue
            res = "1" if m["bd"] > m["be"] else "2" if m["bd"] < m["be"] else "N"
            p_m = P["chances"]
            O = demarger(m["ouverture"], methode) if m.get("ouverture") else None
            C = demarger(m["cloture"], methode) if m.get("cloture") and m.get("a_cloture", True) else None
            fus = fusionner(p_m, (C or O)["p"], poids) if C or O else p_m
            lm = log_loss(p_m[res]); lf = log_loss(fus[res])
            pertes["modele"].append(lm); pertes["fusion"].append(lf)
            if O:
                lo = log_loss(O["p"][res]); pertes["ouverture"].append(lo)
                paires["mo"].append(lo-lm)
            if C:
                lc = log_loss(C["p"][res]); pertes["cloture"].append(lc)
                paires["mc"].append(lc-lm); paires["fc"].append(lc-lf)
            choix = max(fus, key=fus.get)
            conf = fus[choix]
            bucket = min(9, int(conf*10)) / 10
            calibration_brute.setdefault(bucket, []).append((conf, int(choix == res)))
            if O and C and choix == max(O["p"], key=O["p"].get):
                qc_list.append(clv(m["ouverture"][choix], m["cloture"][choix]))
            lignes.append({"date":m["date"], "dom":m["dom"], "ext":m["ext"],
                           "score":f"{m['bd']}-{m['be']}", "choix":choix, "gagne":choix == res})
        for m in jour:
            enregistrer(m)
    if len(lignes) < 20:
        return {"ok":False, "phrase":"Pas assez de matchs testés (moins de 20)."}
    def moyenne(xs):
        return mean(xs) if xs else None
    def juge(xs):
        diff = mean(xs) if xs else None
        se = stdev(xs)/math.sqrt(len(xs)) if len(xs) > 1 else None
        return {"diff":diff, "se":se, "n":len(xs),
                "etabli":bool(se is not None and diff > 2*se)}
    calibration = []
    for b, vals in sorted(calibration_brute.items()):
        annonce = mean(v[0] for v in vals); obs = mean(v[1] for v in vals)
        calibration.append({"tranche":f"{int(round(b*100))}-{int(round(b*100))+10} %",
                            "n":len(vals), "annonce":annonce, "observe":obs,
                            "ecart":obs-annonce, "fiable":len(vals)>=15})
    ecart_cal = sum(c["ecart"]*c["n"] for c in calibration)/len(lignes)
    qc = {"n":len(qc_list), "moyenne":mean(qc_list) if qc_list else 0.0,
          "se":stdev(qc_list)/math.sqrt(len(qc_list)) if len(qc_list)>1 else 0.0,
          "positif":bool(len(qc_list)>1 and mean(qc_list)>2*stdev(qc_list)/math.sqrt(len(qc_list)))}
    return {"ok":True, "n":len(M), "n_test":len(lignes), "n_avec_cloture":len(pertes["cloture"]),
            "test":{k:moyenne(v) for k,v in pertes.items()}, "hasard":log_loss(1/3),
            "modele_vs_ouverture":juge(paires["mo"]), "modele_vs_cloture":juge(paires["mc"]),
            "fusion_vs_cloture":juge(paires["fc"]), "qualite_cotes":qc,
            "calibration":calibration, "ecart_calibration":ecart_cal,
            "reussite":mean(int(l["gagne"]) for l in lignes), "lignes":lignes,
            "phrase":f"Test sur {len(lignes)} matchs ; {len(pertes['cloture'])} avec clôture disponible."}


# ═══════════════════════════ VÉRIFICATIONS INTERNES ═══════════════════════════

def verifications():
    tests = []
    def t(nom, ok, detail=""):
        tests.append({"nom": nom, "ok": bool(ok), "detail": str(detail)})
    t("Poisson(0, 2)", abs(poisson_pmf(0, 2.0) - math.exp(-2)) < 1e-9)
    t("Poisson somme ≈ 1", abs(sum(poisson_pmf(k, 1.5) for k in range(20)) - 1) < 1e-6)
    t("NB(0, 1, 1) valide", 0 < nb_pmf(0, 1.0, 1.0) < 1)
    t("Brier parfait", abs(brier({"1": 1.0, "N": 0.0, "2": 0.0}, "1")) < 1e-9)
    t("Brier 0.5/0.3/0.2", abs(brier({"1": 0.5, "N": 0.3, "2": 0.2}, "1") - (0.25+0.09+0.04)) < 1e-9)
    r = demarger({"1": 1.9, "N": 3.8, "2": 3.8})
    t("Démarge somme = 1", abs(sum(r["p"].values()) - 1) < 1e-6)
    t("Démarge commission > 0", r["commission"] > 0)
    for m in ("shin","mul","add","pow"):
        rm = demarger({"1": 1.5, "N": 4.0, "2": 6.0}, methode=m)
        t(f"Démarge {m} somme=1", abs(sum(rm["p"].values()) - 1) < 1e-6)
    c = chances_depuis_lambdas(1.5, 1.0, rho=0.0)
    t("Chances somme = 1", abs(sum(c["chances"].values()) - 1) < 1e-6)
    t("Plus 2.5 ∈ [0,1]", 0 <= c["plus_2_5"] <= 1)
    c2 = chances_depuis_lambdas(1.5, 1.0, rho=-0.08)
    t("Dixon-Coles somme = 1", abs(sum(c2["chances"].values()) - 1) < 1e-6)
    t("Dixon-Coles change les probas", abs(c["chances"]["N"] - c2["chances"]["N"]) > 0.001)
    mv = mouvement({"1": 0.5, "N": 0.3, "2": 0.2}, {"1": 0.55, "N": 0.28, "2": 0.17})
    t("Mouvement détecté", mv["max"] > 0)
    f = fusionner({"1": 0.5, "N": 0.3, "2": 0.2}, {"1": 0.4, "N": 0.3, "2": 0.3}, 0.5)
    t("Fusion somme = 1", abs(sum(f.values()) - 1) < 1e-6)
    b = bilan_matchs([(2, 1), (0, 0), (1, 3)])
    t("Bilan victoires", b["victoires"] == 1)
    t("Bilan nuls", b["nuls"] == 1)
    t("Bilan défaites", b["defaites"] == 1)
    t("Tier haut (rang 1/18)", tier_of(1, 18) == "haut")
    t("Tier milieu (rang 9/18)", tier_of(9, 18) == "milieu")
    t("Tier bas (rang 17/18)", tier_of(17, 18) == "bas")
    classement = [{"team": {"id": i, "name": f"T{i}"}, "rank": i, "points": 100 - i*3,
                   "all": {"played": 10}, "description": ""} for i in range(1, 21)]
    e = analyse_enjeu([{"league": {"standings": [classement]}}], 18, "League")
    t("Enjeu relégation détecté", e and e["score"] > 50)
    h = analyse_h2h([{"fixture": {"date": "2024-01-01", "status": {"short": "FT"}},
                      "teams": {"home": {"id": 1}, "away": {"id": 2}},
                     "goals": {"home": 2, "away": 1}}], 1, 2, "2024-02-01")
    t("H2H victoire dom", h and h["vict_dom"] == 1)
    m = ModeleButs()
    for _ in range(10):
        m.enregistrer("A", "B", 2, 1, "2024-08-01")
        m.enregistrer("B", "A", 1, 1, "2024-09-01")
    p = m.predire("A", "B", date_ref="2024-10-01")
    t("Modèle prédit", p is not None and "chances" in p)
    t("Modèle lambda plausible", p and 0.5 < p["buts_dom"] < 4.0)
    t("Time-weight : dates présentes", len(m.dates.get("A", [])) == 20)
    t("Split dom/ext remplit", len(m.hist_dom.get("A", [])) > 0 and len(m.hist_ext.get("A", [])) > 0)
    imp = impact_blessures({1: [{"type": "Missing Fixture"}, {"type": "Missing Fixture"}]}, 1, 2)
    t("Impact blessures = -2*coef", abs(imp - (-2*BLESSURE_COEF)) < 1e-6)
    return tests
