"""
QuantFoot v17.1 — interface complète pour le moteur v16.
Ajouts : parallélisation, batch API, export, tri, recherche, quota, Top 20 du jour.
"""
import io, csv, json, math
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import streamlit as st

import quantfoot as qf

APP_VERSION = "17.1"

st.set_page_config(page_title="QuantFoot", page_icon="⚽", layout="wide")

if not hasattr(qf, "METHODES") or not hasattr(qf, "diagnostic_match") or not hasattr(qf, "performance_par_niveau"):
    st.error("**Le moteur et l'affichage ne sont pas la même version.**")
    st.write("Fichier moteur chargé :", getattr(qf, "__file__", "inconnu"))
    st.info("Pousse quantfoot.py et app.py dans le même commit, puis Reboot app.")
    st.stop()

qf_ver = getattr(qf, "__version__", "inconnue")
if qf_ver.split(".")[0] != "16":
    st.warning(f"Moteur {qf_ver} détecté, cette app attend la v16.x. Certaines fonctions peuvent manquer.")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,700&family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@500&display=swap');
:root{--vert:#12563c;--vertL:#e6f2eb;--bleu:#1e40af;--bleuL:#e8eefb;--ambre:#a16207;--ambreL:#fdf5e3;
--rouge:#991b1b;--rougeL:#fdeaea;--violet:#6b21a8;--violetL:#f4ebfb;--cyan:#0e7490;--cyanL:#e3f4f7;
--encre:#16211c;--discret:#6b7c73;--trait:#dfe6e1;--fond:#f7f9f7}
.stApp{background:var(--fond);color:var(--encre)}
#MainMenu,footer,header[data-testid="stHeader"]{visibility:hidden;height:0}
.block-container{padding-top:1.3rem;padding-bottom:3rem;max-width:1400px}
html,body,[class*="css"]{font-family:'Inter',system-ui,sans-serif}
::-webkit-scrollbar{width:12px;height:12px}::-webkit-scrollbar-track{background:#eef2ef;border-radius:99px}
::-webkit-scrollbar-thumb{background:linear-gradient(180deg,#1a7a52,#12563c);border-radius:99px;border:3px solid #eef2ef}
.marque{font-family:'Fraunces',serif;font-weight:700;font-size:2.1rem;color:var(--vert);letter-spacing:-.02em}
.marque span{color:var(--bleu)}
.sous{color:var(--discret);font-size:.92rem;margin-bottom:1.1rem}
.enc{border-left:4px solid var(--bleu);background:var(--bleuL);border-radius:10px;padding:12px 14px;
font-size:.9rem;line-height:1.65;margin:.6rem 0}
.enc.v{border-color:var(--vert);background:var(--vertL)}.enc.a{border-color:var(--ambre);background:var(--ambreL)}
.enc.r{border-color:var(--rouge);background:var(--rougeL)}.enc.p{border-color:var(--violet);background:var(--violetL)}
.enc.c{border-color:var(--cyan);background:var(--cyanL)}.enc b{color:var(--encre)}
.lat{font-size:.64rem;text-transform:uppercase;letter-spacing:.13em;font-weight:800;color:var(--discret);
margin:1.1rem 0 .5rem;padding-bottom:5px;border-bottom:1px solid var(--trait)}
div[data-testid="stSidebar"]{background:#fff;border-right:1px solid var(--trait)}
.stButton>button{border-radius:10px;font-weight:650;border:1px solid var(--trait);background:#fff}
.stButton>button:hover{border-color:var(--vert);color:var(--vert);background:var(--vertL)}
.stButton>button[kind="primary"]{background:var(--vert);border-color:var(--vert);color:#fff}
.match-card{background:#fff;border:1px solid var(--trait);border-radius:12px;padding:15px 18px;margin-bottom:10px;
box-shadow:0 2px 5px rgba(0,0,0,.03)}
.niveau-tag{display:inline-block;padding:3px 9px;border-radius:99px;font-size:10.5px;font-weight:800;
text-transform:uppercase;letter-spacing:.06em;margin-left:6px}
.niv-flagrant{background:var(--vertL);color:var(--vert);border:1px solid #1c4a35}
.niv-avantage{background:var(--bleuL);color:var(--bleu);border:1px solid #1e3a5c}
.niv-leger{background:var(--ambreL);color:var(--ambre);border:1px solid #4a3a10}
.niv-equilibre{background:#f1f3f1;color:var(--discret);border:1px solid var(--trait)}
.tend{font-size:.78rem;font-weight:700;padding:2px 8px;border-radius:99px;margin-left:6px}
.tend.up{background:var(--vertL);color:var(--vert)}.tend.down{background:var(--rougeL);color:var(--rouge)}
.tend.flat{background:#f1f3f1;color:var(--discret)}
.h2h-tag{font-size:.78rem;font-weight:700;padding:2px 8px;border-radius:99px;margin-left:6px;
background:var(--violetL);color:var(--violet)}
.perf{font-size:.78rem;font-weight:700;padding:2px 8px;border-radius:99px;margin-left:6px;
background:var(--cyanL);color:var(--cyan);border:1px solid #0e5a68}
.enj{display:inline-flex;align-items:center;gap:6px;font-size:.78rem;font-weight:700;padding:2px 9px;
border-radius:99px;margin-left:6px;border:1px solid}
.enj.haut{background:var(--rougeL);color:var(--rouge);border-color:#5a2420}
.enj.moy{background:var(--ambreL);color:var(--ambre);border-color:#4a3a10}
.enj.bas{background:#f1f3f1;color:var(--discret);border-color:var(--trait)}
.ch{padding:6px 10px;border-radius:8px;text-align:center;font-size:.85rem;font-weight:600;border:1px solid}
.ch.h{background:var(--vertL);border-color:#1c4a35;color:var(--vert)}
.ch.n{background:var(--ambreL);border-color:#4a3a10;color:var(--ambre)}
.ch.a{background:var(--bleuL);border-color:#1e3a5c;color:var(--bleu)}
.bar{height:8px;background:#eef2ef;border-radius:99px;overflow:hidden;margin-top:4px}
.bar>i{display:block;height:100%;border-radius:99px}
.risk{display:flex;align-items:center;gap:10px;margin:6px 0}
.risk .jauge{flex:1;height:10px;background:#eef2ef;border-radius:99px;overflow:hidden}
.risk .jauge>i{display:block;height:100%;border-radius:99px}
.risk.haut .jauge>i{background:var(--rouge)}.risk.moyen .jauge>i{background:var(--ambre)}.risk.bas .jauge>i{background:var(--vert)}
.diag-section{margin:14px 0;padding:13px;background:#fff;border:1px solid var(--trait);border-radius:10px}
.diag-section h4{margin:0 0 8px;font-size:.98rem;font-weight:700;color:var(--encre)}
</style>
""", unsafe_allow_html=True)

for k in ("matchs","source","verif","futurs","tests"):
    st.session_state.setdefault(k, None)
st.session_state.setdefault("analyses", {}); st.session_state.setdefault("approfondi", {})
st.session_state.setdefault("_verif_cache", {})

try: CLE = st.secrets["API_FOOTBALL_KEY"]
except Exception: CLE = ""


def badge_enjeu(e, nom):
    if not e: return f'<span class="enj bas">{nom} : on ne sait pas ce qu\'il a à jouer</span>'
    cls = "haut" if e["score"]>=70 else "moy" if e["score"]>=40 else "bas"
    return f'<span class="enj {cls}">{nom} a {"beaucoup" if e["score"]>=70 else "un peu" if e["score"]>=40 else "peu"} à jouer ({e["score"]:.0f}/100)</span>'

def badge_perf(perf, tier, nom):
    if not perf or not tier or not perf.get(tier): return ""
    b = perf[tier]
    if b["n"] < 2: return ""
    return f'<span class="perf">{nom} gagne {b["taux_victoire"]:.0f} % de ses matchs contre ce type d\'adversaire</span>'


def phrase_simple(a, dom, ext):
    if not a.get("modele"):
        return f"On n'a pas encore assez de matchs pour comparer {dom} et {ext}."
    P = a["modele"]; ecart = P["ecart"]
    fort = dom if ecart >= 0 else ext
    parts = []
    if abs(ecart) >= 1.8:
        parts.append(f"{fort} est beaucoup plus fort : on s'attend à environ {abs(ecart):.1f} but d'écart.")
    elif abs(ecart) >= 1.0:
        parts.append(f"{fort} est clairement meilleur (environ {abs(ecart):.1f} but d'écart).")
    elif abs(ecart) >= 0.4:
        parts.append(f"{fort} est un peu meilleur, mais rien n'est joué.")
    else:
        parts.append("Les deux équipes se valent : match ouvert.")
    mv = a.get("mouvement")
    if mv and a.get("signal") != "calme":
        cible = {"1": dom, "N": "le match nul", "2": ext}[mv["issue"]]
        parts.append(f"Les bookmakers ont changé d'avis récemment en faveur de {cible}.")
    if a.get("diverge"):
        parts.append(f"Notre avis et celui des bookmakers diffèrent de {100*a['max_desaccord']:.0f} points.")
    ed, ee = a.get("enjeu_dom"), a.get("enjeu_ext")
    if ed and ee:
        if abs(ed["score"]-ee["score"]) >= 30:
            g, f = (dom, ext) if ed["score"] > ee["score"] else (ext, dom)
            parts.append(f"{g} joue gros dans ce match, {f} beaucoup moins.")
        elif ed["score"] >= 70 and ee["score"] >= 70:
            parts.append("Les deux équipes ont beaucoup à jouer : match à forte tension.")
    hh = a.get("h2h")
    if hh:
        parts.append(f"Quand ces deux équipes se rencontrent : {hh['vict_dom']} v. {dom}, {hh['nuls']} nuls, {hh['vict_ext']} v. {ext}.")
        if hh.get("bete_noire"):
            qui = dom if hh["bete_noire"]["cote"] == "dom" else ext
            parts.append(f"{qui} domine souvent ce duel.")
    pd, pe = a.get("progression_dom"), a.get("progression_ext")
    if pd and pd["classe"] != "flat":
        parts.append(f"{dom} est {pd['tendance']} ces derniers temps.")
    if pe and pe["classe"] != "flat":
        parts.append(f"{ext} est {pe['tendance']} ces derniers temps.")
    fav = {"1": dom, "N": "personne clairement", "2": ext}[a["favori"]]
    parts.append(f"Verdict : {fav}, avec {100*a['confiance']:.0f} % de confiance.")
    return " ".join(parts)


# ─────────── sidebar ───────────
with st.sidebar:
    st.markdown('<div class="lat">Comment on calcule</div>', unsafe_allow_html=True)
    n_forme = st.slider("Matchs regardés pour juger la forme", 4, 30, 12, 1)
    avantage = st.slider("Bonus équipe à domicile", 1.0, 1.5, 1.12, 0.01)
    prudence = st.slider("Ne pas surréagir (peu de matchs)", 1, 20, 6, 1)
    doute = st.checkbox("Rester prudent (peu d'infos)", True)

    with st.expander("Réglages avancés", expanded=False):
        st.markdown('<div class="lat">Options du modèle</div>', unsafe_allow_html=True)
        use_dc = st.checkbox("Correction Dixon-Coles (scores serrés)", True,
                             help="Corrige la sous-estimation des scores 0-0, 1-0, 1-1.")
        use_split = st.checkbox("Séparer domicile / extérieur", False,
                                help="Utilise les stats à domicile pour le domicile, à l'extérieur pour le visiteur.")
        demi_vie = st.slider("Demi-vie de la forme (jours)", 0, 180, 60, 10,
                             help="0 = pas de pondération temporelle. 60 = un match d'il y a 60 jours compte moitié moins.")

        st.markdown('<div class="lat">Ce qu\'on prend en compte en plus</div>', unsafe_allow_html=True)
        utiliser_h2h = st.checkbox("Leurs anciennes rencontres", True)
        poids_h2h = st.slider("Importance H2H", 0.0, 0.40, 0.15, 0.05)
        utiliser_enjeu = st.checkbox("Ce que chaque équipe a à gagner", False)
        poids_enjeu = st.slider("Importance enjeu", 0.0, 0.30, 0.10, 0.05, disabled=not utiliser_enjeu)
        utiliser_blessures = st.checkbox("Impact des blessures/suspensions", False,
                                         help="Compte les absents 'Missing Fixture' par équipe.")
        places_europe = st.number_input("Places qui qualifient pour l'Europe", 1, 10, 5, 1)
        nb_relegues = st.number_input("Équipes qui descendent", 1, 8, 3, 1)

        st.markdown('<div class="lat">Avis des bookmakers</div>', unsafe_allow_html=True)
        poids = st.slider("Leur faire confiance", 0, 100, 80, 5) / 100
        methode = st.selectbox("Façon de retirer leur marge", list(qf.METHODES),
                               format_func=lambda k: {"shin":"Méthode précise","mul":"Méthode simple",
                                                      "add":"Méthode égale","pow":"Méthode ajustée"}[k])

    st.markdown('<div class="lat">Contrôle</div>', unsafe_allow_html=True)
    if st.button("Tester que les calculs sont justes", use_container_width=True):
        st.session_state.tests = qf.verifications()

    if st.button("Vider le cache API", use_container_width=True):
        for f in qf.CACHE.glob("*.json"):
            try: f.unlink()
            except OSError: pass
        st.success("Cache vidé.")

    api_quota = getattr(st.session_state.get("_api"), "restantes", None)
    if api_quota is not None:
        st.caption(f"Requêtes API restantes : **{api_quota}**")
        if api_quota < 20: st.warning("Quota presque épuisé.")

reglages = (n_forme, avantage, prudence, doute, use_dc, use_split, demi_vie,
            utiliser_h2h, poids_h2h, utiliser_enjeu, poids_enjeu, utiliser_blessures,
            places_europe, nb_relegues, poids, methode)

st.markdown('<div class="marque">Quant<span>Foot</span></div>', unsafe_allow_html=True)
st.markdown('<div class="sous">Qui va gagner, et pourquoi. En langage simple, sans jargon.</div>', unsafe_allow_html=True)

if st.session_state.tests:
    T = st.session_state.tests; ok = sum(1 for t in T if t["ok"])
    st.markdown(f'<div class="enc {"v" if ok==len(T) else "r"}"><b>{ok} calculs sur {len(T)} sont justes.</b> '
                f'{"Le moteur fonctionne correctement." if ok==len(T) else "Un calcul est faux : ne rien conclure."}</div>',
                unsafe_allow_html=True)
    with st.expander("Voir le détail des tests"):
        st.dataframe(T, use_container_width=True, hide_index=True)

tab1, tab_top, tab2, tab3, tab4, tab5 = st.tabs([
    "① Matchs du jour",
    "② 🏆 Top 20 du jour",
    "③ Le modèle a-t-il raison ?",
    "④ Comprendre",
    "⑤ Le match en profondeur",
    "⑥ Fiabilité & alertes",
])


def _precharger_batch(api, filtres, jour_str, use_injuries):
    cotes_batch, blessures_batch = {}, {}
    ligues = set()
    for m in filtres:
        lg = m.get("league") or {}
        if lg.get("id") and lg.get("season"):
            ligues.add((int(lg["id"]), int(lg["season"])))
    for lid, season in ligues:
        try:
            resp = api.cotes_ligue_jour(lid, season, jour_str)
            cotes_batch.update(qf.indexer_cotes_batch(resp))
        except qf.Erreur:
            pass
        if use_injuries:
            try:
                resp = api.blessures_ligue_jour(lid, season, jour_str)
                blessures_batch.update(qf.indexer_blessures_batch(resp))
            except qf.Erreur:
                pass
    return cotes_batch, blessures_batch


def _prep_un_match(api, m, use_h2h, cotes_batch, blessures_batch, recuperer_cotes=True):
    fx = m.get("fixture") or {}; t = m.get("teams") or {}
    fid = fx.get("id"); hid = (t.get("home") or {}).get("id"); aid = (t.get("away") or {}).get("id")
    cotes = cotes_batch.get(fid)
    if cotes is None and recuperer_cotes:
        try: cotes = qf.extraire_cotes_1n2(api.cotes(fid))
        except qf.Erreur: cotes = None
    h2h = []
    if use_h2h and hid and aid:
        try: h2h = api.h2h(hid, aid, 10)
        except qf.Erreur: h2h = []
    bles = blessures_batch.get(fid) if blessures_batch else None
    return fid, cotes, h2h, bles


# ══════════════════════ ① ══════════════════════
def afficher_matchs():
    with tab1:
        st.markdown("### Les matchs du jour")
        c1, c2 = st.columns([1,2])
        with c1: jour = st.date_input("Date", value=date.today())
        with c2:
            st.write("")
            if st.button("Voir les matchs", type="primary", use_container_width=True):
                if not CLE: st.error("Il manque la clé API-Football.")
                else:
                    with st.spinner("Récupération des matchs…"):
                        try:
                            api = qf.ApiFootball(CLE)
                            st.session_state.futurs = api.matchs_du_jour(jour.strftime("%Y-%m-%d"))
                            st.session_state["_date_chargement"] = jour.isoformat()
                            st.session_state["_api"] = api; st.session_state.analyses = {}; st.session_state.approfondi = {}
                            st.success(f"{len(st.session_state.futurs)} matchs trouvés.")
                        except qf.Erreur as e: st.error(str(e))
        F = st.session_state.futurs or []
        if F and st.session_state.get("_date_chargement") != jour.isoformat():
            st.info("La date a changé. Clique sur « Voir les matchs » pour actualiser la liste.")
            return
        if not F:
            st.info("Choisis une date puis clique sur « Voir les matchs »."); return

        pays = sorted({(x.get("league") or {}).get("country","?") for x in F})
        f1, f2, f3 = st.columns(3)
        with f1: fp = st.selectbox("Pays", ["Tous"]+pays)
        with f2:
            comps = sorted({(x.get("league") or {}).get("name","?") for x in F
                            if fp=="Tous" or (x.get("league") or {}).get("country")==fp})
            fc = st.selectbox("Championnat ou coupe", ["Tous"]+comps)
        with f3: recherche = st.text_input("Rechercher une équipe")

        filtres = [x for x in F if (fp=="Tous" or (x.get("league") or {}).get("country")==fp)
                   and (fc=="Tous" or (x.get("league") or {}).get("name")==fc)]
        if recherche:
            r = recherche.lower()
            filtres = [m for m in filtres
                       if r in (((m.get("teams") or {}).get("home") or {}).get("name") or "").lower()
                       or r in (((m.get("teams") or {}).get("away") or {}).get("name") or "").lower()]

        st.markdown(f"**{len(filtres)} matchs** correspondent à ton choix.")

        if st.button(f"Analyser ces {len(filtres)} matchs", use_container_width=True):
            api = st.session_state.get("_api") or qf.ApiFootball(CLE)
            modeles = {}
            avertissements = []
            ligues_vues, classements, bar, txt = set(), {}, st.progress(0), st.empty()

            for i, m in enumerate(filtres):
                lg = m.get("league") or {}; k = (lg.get("id"), lg.get("season"))
                if lg.get("id") and lg.get("season") and k not in ligues_vues:
                    ligues_vues.add(k)
                    modele = qf.ModeleButs(prudence, avantage, n_forme, doute,
                        rho=qf.DIXON_COLES_RHO if use_dc else 0.0,
                        split_home_away=use_split, demi_vie_jours=demi_vie)
                    modeles[k] = modele
                    try:
                        txt.text(f"Lecture de la saison : {lg.get('name')}…")
                        for mx in qf.matchs_termines_depuis_api(api.saison(*k)):
                            if mx["date"] >= jour.isoformat(): continue
                            modele.enregistrer(mx["dom"], mx["ext"], mx["bd"], mx["be"], mx["date"])
                        txt.text(f"Lecture du classement : {lg.get('name')}…")
                        # Le classement actuel ne représente pas forcément une date passée.
                        classements[k] = api.classement(*k) if jour >= date.today() else None
                    except qf.Erreur as e:
                        classements[k] = None
                        avertissements.append(f"{lg.get('name', k)} · données de saison ou classement indisponibles : {e}")
                bar.progress((i+1)/max(len(filtres),1)*0.3)

            txt.text("Chargement des cotes et blessures (batch)…")
            if jour < date.today():
                cotes_batch, blessures_batch = {}, {}
                st.info("Les données de marché et d'absences passées ne sont pas utilisées faute d'historique daté.")
            else:
                cotes_batch, blessures_batch = _precharger_batch(api, filtres, jour.strftime("%Y-%m-%d"), utiliser_blessures)
            bar.progress(0.5)

            txt.text("Confrontations directes (parallèle)…")
            prep = {}
            with ThreadPoolExecutor(max_workers=3) as ex:
                for fid, cotes, h2h, bles in ex.map(
                    lambda m: _prep_un_match(api, m, utiliser_h2h, cotes_batch, blessures_batch,
                                                recuperer_cotes=jour >= date.today()), filtres
                ):
                    prep[fid] = (cotes, h2h, bles)
            bar.progress(0.7)

            txt.text("Analyse des matchs…")
            analyses = {}
            for i, m in enumerate(filtres):
                fx = m.get("fixture") or {}; t = m.get("teams") or {}; lg = m.get("league") or {}
                fid = fx.get("id")
                if fid is None: continue
                hid = (t.get("home") or {}).get("id"); aid = (t.get("away") or {}).get("id")
                cotes, h2h_brut, bles = prep.get(fid, (None, [], None))
                modele = modeles.get((lg.get("id"), lg.get("season"))) or qf.ModeleButs()
                a = qf.analyser_match(modele, (t.get("home") or {}).get("name","?"), (t.get("away") or {}).get("name","?"),
                    ouverture=cotes, cloture=None, cotes_brutes=cotes, date_match=str(fx.get("date") or "")[:10],
                    methode=methode, poids=poids, h2h_brut=h2h_brut, hid=hid, aid=aid,
                    utiliser_h2h=utiliser_h2h, poids_h2h=poids_h2h,
                    classement_brut=classements.get((lg.get("id"), lg.get("season"))), type_ligue=lg.get("type","League"),
                    utiliser_enjeu=utiliser_enjeu, poids_enjeu=poids_enjeu,
                    places_europe=int(places_europe), nb_relegues=int(nb_relegues),
                    blessures_fixture=bles, utiliser_blessures=utiliser_blessures)
                a["_meta"] = {"hid":hid,"aid":aid,"lid":lg.get("id"),"sea":lg.get("season")}
                analyses[fid] = a
                bar.progress(0.7 + 0.3*(i+1)/max(len(filtres),1))
            bar.empty(); txt.empty()
            st.session_state.analyses = analyses; st.session_state["_modeles"] = modeles
            st.session_state["_reglages_analyse"] = reglages
            st.session_state["_jour_analyse"] = jour.isoformat()
            st.session_state["_avertissements"] = avertissements
            st.success(f"{sum(1 for a in analyses.values() if a['modele'])} pronostics calculés.")
            top3 = sorted([(fid, a) for fid, a in analyses.items() if a.get("modele")],
                          key=lambda x: x[1]["confiance"], reverse=True)[:3]
            if top3:
                recap = " · ".join(
                    f"**{a['dom']} — {a['ext']}** ({100*a['confiance']:.0f} %)" for _, a in top3
                )
                st.info(f"🏆 Top 3 confiance : {recap}  → détail dans l'onglet **② 🏆 Top 20 du jour**.")

        analyses = st.session_state.analyses or {}
        for message in st.session_state.get("_avertissements", []):
            st.warning(message)
        if analyses and (st.session_state.get("_reglages_analyse") != reglages or
                         st.session_state.get("_jour_analyse") != jour.isoformat()):
            st.warning("Les résultats affichés correspondent aux anciens réglages ou à une autre date. Relance l’analyse.")
        if not analyses:
            st.info("Clique sur « Analyser ces matchs » pour voir les pronostics."); return

        c1, c2 = st.columns([2,1])
        with c1:
            tri = st.selectbox("Trier par", ["Ordre d'origine", "Confiance", "Écart de niveau", "Désaccord"])
        with c2:
            st.write("")
            out = {str(fid): {k: v for k, v in a.items() if not k.startswith("_")}
                   for fid, a in analyses.items()}
            st.download_button("Télécharger le JSON",
                               json.dumps(out, default=str, ensure_ascii=False, indent=2),
                               file_name=f"quantfoot_{date.today()}.json", mime="application/json",
                               use_container_width=True)

        if tri == "Confiance":
            filtres = sorted(filtres, key=lambda m: (analyses.get((m.get("fixture") or {}).get("id")) or {}).get("confiance") or 0, reverse=True)
        elif tri == "Écart de niveau":
            filtres = sorted(filtres, key=lambda m: abs(((analyses.get((m.get("fixture") or {}).get("id")) or {}).get("modele") or {}).get("ecart", 0)), reverse=True)
        elif tri == "Désaccord":
            filtres = sorted(filtres, key=lambda m: (analyses.get((m.get("fixture") or {}).get("id")) or {}).get("max_desaccord") or 0, reverse=True)

        for m in filtres:
            fx = m.get("fixture") or {}; t = m.get("teams") or {}; lg = m.get("league") or {}
            fid = fx.get("id"); hnom = (t.get("home") or {}).get("name","?"); anom = (t.get("away") or {}).get("name","?")
            heure = str(fx.get("date") or "")[11:16]
            a = analyses.get(fid)
            if not a: continue
            niv_label, niv_cls = qf.niveau_ecart(a["modele"])
            niv_simple = {"déséquilibré":"écart énorme","avantage net":"avantage clair",
                          "léger avantage":"petit avantage","équilibré":"match serré","—":"—"}.get(niv_label, niv_label)
            tags = badge_enjeu(a.get("enjeu_dom"), hnom) + badge_enjeu(a.get("enjeu_ext"), anom)
            tags += badge_perf(a.get("perf_dom"), a.get("tier_adv_dom"), hnom)
            tags += badge_perf(a.get("perf_ext"), a.get("tier_adv_ext"), anom)
            hh = a.get("h2h")
            if hh and hh.get("bete_noire"):
                qui = hnom if hh["bete_noire"]["cote"]=="dom" else anom
                tags += f'<span class="h2h-tag">{qui} domine ce duel</span>'
            pd_, pe_ = a.get("progression_dom"), a.get("progression_ext")
            if pd_ and pd_["classe"]!="flat":
                tags += f'<span class="tend {pd_["classe"]}">{hnom} {"en forme montante" if pd_["classe"]=="up" else "en baisse"}</span>'
            if pe_ and pe_["classe"]!="flat":
                tags += f'<span class="tend {pe_["classe"]}">{anom} {"en forme montante" if pe_["classe"]=="up" else "en baisse"}</span>'
            st.markdown(f'<div class="match-card"><div style="font-size:1.05rem;font-weight:700">{hnom} — {anom}'
                        f'<span class="niveau-tag {niv_cls}">{niv_simple}</span></div>'
                        f'<div style="color:var(--discret);font-size:.8rem;margin:3px 0 6px">{heure} · '
                        f'{lg.get("country","")} · {lg.get("name","")}</div><div>{tags}</div></div>', unsafe_allow_html=True)
            if not a.get("modele"):
                st.caption(a.get("motif","Impossible d'analyser ce match.")); continue
            P = a["modele"]; ch = a["affiche"]
            c1,c2,c3 = st.columns(3)
            c1.markdown(f'<div class="ch h"><b>{hnom} gagne</b><div class="bar"><i style="width:{100*ch["1"]:.0f}%;background:var(--vert)"></i></div>{100*ch["1"]:.0f} %</div>', unsafe_allow_html=True)
            c2.markdown(f'<div class="ch n"><b>Match nul</b><div class="bar"><i style="width:{100*ch["N"]:.0f}%;background:var(--ambre)"></i></div>{100*ch["N"]:.0f} %</div>', unsafe_allow_html=True)
            c3.markdown(f'<div class="ch a"><b>{anom} gagne</b><div class="bar"><i style="width:{100*ch["2"]:.0f}%;background:var(--bleu)"></i></div>{100*ch["2"]:.0f} %</div>', unsafe_allow_html=True)
            st.markdown(f'<div style="font-size:.88rem;margin:6px 0;padding:9px 12px;background:#f7f9f7;border-radius:8px">'
                        f'{phrase_simple(a, hnom, anom)}</div>', unsafe_allow_html=True)
            with st.expander("En savoir plus"):
                d1,d2,d3,d4 = st.columns(4)
                d1.metric("Buts attendus", f"{P['buts_dom']:.1f} – {P['buts_ext']:.1f}")
                d2.metric("Différence de niveau", f"{abs(P['ecart']):.1f} but")
                d3.metric("Match à 3 buts ou plus", f"{100*P['plus_2_5']:.0f} %")
                d4.metric("Probabilité estimée", f"{100*a['confiance']:.0f} %")
                ed, ee = a.get("enjeu_dom"), a.get("enjeu_ext")
                if ed or ee:
                    st.markdown("**Ce que chaque équipe a à jouer**")
                    for nom, e in ((hnom, ed), (anom, ee)):
                        if e: st.caption(f"{nom} : {e['score']:.0f}/100 — {e['libelle']} ({e['position']}ᵉ, {e['points']} pts, {e['matchs_restants']} matchs restants)")
                        else: st.caption(f"{nom} : classement indisponible.")
                if a.get("blessures_dom") is not None:
                    st.caption(f"Absents (blessures/suspensions) : {hnom} {a['blessures_dom']} · {anom} {a['blessures_ext']}")
                if hh:
                    st.markdown(f"**Leurs anciennes rencontres ({hh['n']})** : {hh['vict_dom']} v. {hnom}, {hh['nuls']} nuls, {hh['vict_ext']} v. {anom}.")
                if a.get("marche"):
                    mk = a["marche"]
                    st.markdown(f"**Avis des bookmakers** : {hnom} {100*mk['p']['1']:.0f} % · nul {100*mk['p']['N']:.0f} % · {anom} {100*mk['p']['2']:.0f} %.")

afficher_matchs()

# ══════════════════════ ② TOP 20 ══════════════════════
with tab_top:
    st.markdown("### 🏆 Top 20 sélections de confiance")
    st.markdown('<div class="enc c"><b>Comment lire.</b> Les matchs sont triés par <b>confiance</b> : '
                'le maximum entre P(1), P(N), P(2) après fusion avec les bookmakers. '
                '≥ 75 % = très solide · 65-75 % = solide · 55-65 % = modéré · < 55 % = quasi pile-ou-face.</div>',
                unsafe_allow_html=True)

    analyses_top = st.session_state.analyses or {}
    if not analyses_top:
        st.info("Analyse d'abord des matchs dans l'onglet ①. Le top 20 apparaîtra ici automatiquement.")
    else:
        c1, c2, c3, c4 = st.columns([1, 1, 1, 1])
        with c1:
            min_conf = st.slider("Confiance minimum", 40, 95, 55, 5,
                                 help="Ne montrer que les sélections avec au moins ce niveau.") / 100
        with c2:
            tri_top = st.selectbox("Trier par", ["Confiance", "Écart de niveau", "Désaccord vs marché"])
        with c3:
            only_div = st.checkbox("Désaccords bookmakers seulement", False,
                                   help="Ne montrer que les matchs où notre avis diffère nettement du marché.")
        with c4:
            only_net = st.checkbox("Favoris nets seulement", False,
                                   help="Écart de buts attendu ≥ 0,4 entre les deux équipes.")

        picks = []
        for fid, a in analyses_top.items():
            if not a.get("modele"): continue
            if a.get("confiance", 0) < min_conf: continue
            if only_div and not a.get("diverge"): continue
            if only_net and abs(a["modele"]["ecart"]) < 0.4: continue
            picks.append((fid, a))

        if tri_top == "Confiance":
            picks.sort(key=lambda x: x[1]["confiance"], reverse=True)
        elif tri_top == "Écart de niveau":
            picks.sort(key=lambda x: abs(x[1]["modele"]["ecart"]), reverse=True)
        else:
            picks.sort(key=lambda x: x[1].get("max_desaccord") or 0, reverse=True)

        picks = picks[:20]

        if not picks:
            st.warning("Aucun match ne correspond aux critères. Baisse la confiance minimum ou décoche les filtres.")
        else:
            st.markdown(f"**{len(picks)} sélection(s)** triée(s) par **{tri_top.lower()}** décroissant.")

            rows = []
            for i, (fid, a) in enumerate(picks, 1):
                favori_label = {"1": a["dom"], "N": "Match nul", "2": a["ext"]}[a["favori"]]
                rows.append({
                    "Rang": i,
                    "Match": f'{a["dom"]} — {a["ext"]}',
                    "Choix": favori_label,
                    "Confiance_pct": f'{100*a["confiance"]:.1f}',
                    "P_1_pct": f'{100*a["affiche"]["1"]:.1f}',
                    "P_N_pct": f'{100*a["affiche"]["N"]:.1f}',
                    "P_2_pct": f'{100*a["affiche"]["2"]:.1f}',
                    "Ecart_buts": f'{a["modele"]["ecart"]:+.2f}',
                    "Diverge": "oui" if a.get("diverge") else "non",
                    "Desaccord_max_pct": f'{100*(a.get("max_desaccord") or 0):.1f}',
                })
            buf = io.StringIO()
            writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
            writer.writeheader(); writer.writerows(rows)
            st.download_button("⬇️ Exporter le Top 20 (CSV)", buf.getvalue(),
                               file_name=f"quantfoot_top20_{date.today()}.csv",
                               mime="text/csv")

            for i, (fid, a) in enumerate(picks, 1):
                dom, ext = a["dom"], a["ext"]
                favori = a["favori"]
                favori_label = {"1": dom, "N": "Match nul", "2": ext}[favori]
                conf = a["confiance"]

                if conf >= 0.75:   enj_cls, badge_txt = "haut", "très confiant"
                elif conf >= 0.65: enj_cls, badge_txt = "moy",  "confiant"
                elif conf >= 0.55: enj_cls, badge_txt = "bas",  "modéré"
                else:              enj_cls, badge_txt = "bas",  "incertain"

                meta = []
                if a.get("diverge"):
                    meta.append(f'<span class="enj bas">désaccord {100*a["max_desaccord"]:.0f} pts</span>')
                ec = a["modele"]["ecart"]
                if abs(ec) >= 0.4:
                    meta.append(f'<span class="perf">écart {abs(ec):.1f} but</span>')
                meta_html = (" ".join(meta)) if meta else ""

                html = '<div class="match-card">'
                html += '<div style="display:flex;align-items:center;gap:14px">'
                html += f'<div style="min-width:42px;font-size:1.5rem;font-weight:800;color:var(--vert)">#{i}</div>'
                html += '<div style="flex:1">'
                html += f'<div style="font-size:1.02rem;font-weight:700">{dom} — {ext}</div>'
                html += '<div style="font-size:.82rem;color:var(--discret);margin-top:3px">'
                html += f'Choix : <b style="color:var(--encre)">{favori_label}</b> · '
                html += f'1: {100*a["affiche"]["1"]:.0f}% · N: {100*a["affiche"]["N"]:.0f}% · 2: {100*a["affiche"]["2"]:.0f}%'
                html += '</div>'
                if meta_html:
                    html += f'<div style="margin-top:5px">{meta_html}</div>'
                html += '</div>'
                html += f'<div><span class="enj {enj_cls}">{badge_txt} · {100*conf:.0f} %</span></div>'
                html += '</div></div>'
                st.markdown(html, unsafe_allow_html=True)


# ══════════════════════ ③ ══════════════════════
def afficher_historique():
    with tab2:
        st.markdown("### Est-ce que ce modèle a déjà eu raison ?")
        st.markdown('<div class="enc p"><b>Comment on teste.</b> On rejoue toute une saison passée. Avant chaque match, '
                    'le modèle ne connaît que ce qui s\'est joué avant.</div>', unsafe_allow_html=True)
        c1, c2 = st.columns(2)
        with c1: code = st.selectbox("Championnat", list(qf.LIGUES_HISTORIQUE), format_func=lambda k: qf.LIGUES_HISTORIQUE[k])
        with c2: saison = st.text_input("Saison", "2425")
        if st.button("Charger la saison", type="primary", use_container_width=True):
            with st.spinner("Téléchargement…"):
                try:
                    st.session_state.matchs = qf.charger_saison_historique(code, saison)
                    st.session_state.source = f"{qf.LIGUES_HISTORIQUE[code]} · saison {saison}"
                    st.session_state.verif = None; st.session_state._verif_cache = {}
                except qf.Erreur as e: st.error(str(e)); return
        if st.session_state.matchs:
            M = st.session_state.matchs
            st.markdown(f"**{st.session_state.source}** — {len(M)} matchs.")
            part = st.slider("Part de la saison pour apprendre", 40, 80, 60, 5) / 100
            if st.button("Lancer le test", type="primary", use_container_width=True):
                cle = (code, saison, round(part,2), prudence, round(avantage,2), n_forme, doute, methode, round(poids,2),
                       use_dc, use_split, demi_vie)
                cache = st.session_state._verif_cache
                if cle in cache:
                    st.session_state.verif = cache[cle]
                else:
                    bar, txt = st.progress(0.0), st.empty()
                    V = qf.verifier_sur_saison(
                        M, methode, poids, prudence, avantage, n_forme, doute, part,
                        progression=lambda i,n:(bar.progress(min(1.0,i/n)), txt.text(f"Match {i} sur {n}")),
                        rho=qf.DIXON_COLES_RHO if use_dc else 0.0, split_home_away=use_split,
                        demi_vie_jours=demi_vie)
                    cache[cle] = V; st.session_state.verif = V
                    bar.empty(); txt.empty()
            V = st.session_state.verif
            if V and not V.get("ok"): st.error(V.get("phrase"))
            elif V and V.get("ok"):
                st.info(V["phrase"])
                st.caption(f"{V['n_test']} matchs évalués · {V['n_avec_cloture']} avec données de clôture. Une perte plus faible est préférable.")
                k = st.columns(5)
                def score_affiche(v):
                    return "Indisponible" if v is None else f"{v:.3f}"
                k[0].metric("Notre modèle", score_affiche(V["test"]["modele"]))
                k[1].metric("Bookmakers (début)", score_affiche(V["test"]["ouverture"]))
                k[2].metric("Bookmakers (fin)", score_affiche(V["test"]["cloture"]))
                k[3].metric("Modèle + bookmakers", score_affiche(V["test"]["fusion"]))
                k[4].metric("Au hasard", f"{V['hasard']:.3f}")
                def juge(p, lab):
                    if p["diff"] is None or p["se"] is None:
                        st.caption(f"{lab} : données communes insuffisantes."); return
                    t = ("écart favorable au modèle évalué" if p["etabli"] else
                         "écart défavorable" if p["diff"] < -2*p["se"] else "écart incertain")
                    st.caption(f"{lab} · {p['n']} matchs communs · différence {p['diff']:+.4f} (erreur-type {p['se']:.4f}) · {t}.")
                juge(V["modele_vs_ouverture"], "Notre modèle vs premières cotes")
                juge(V["modele_vs_cloture"], "Notre modèle vs dernières cotes")
                juge(V["fusion_vs_cloture"], "Notre combinaison vs dernières cotes")
                st.markdown("#### Tenons-nous nos promesses ?")
                st.markdown(f'<div class="enc">{qf.phrase_calibration(V["calibration"], V["ecart_calibration"])}</div>', unsafe_allow_html=True)
                st.dataframe([{"Quand on annonce":c["tranche"],"Matchs":c["n"],
                               "Annoncé à":f"{100*c['annonce']:.0f} %","Arrivé":f"{100*c['observe']:.0f} %",
                               "Écart":f"{100*c['ecart']:+.0f} pts","Fiable":"oui" if c["fiable"] else "non"} for c in V["calibration"]],
                             use_container_width=True, hide_index=True)

afficher_historique()

# ══════════════════════ ④ ══════════════════════
with tab3:
    st.markdown("### Comprendre, en onze phrases simples")
    for cls, txt in [
        ("","<b>1 · Une cote n'est pas une probabilité pure.</b> Si tu additionnes les trois cotes d'un match, tu dépasses toujours 100 %. Le surplus, c'est la part du bookmaker."),
        ("","<b>2 · On regarde les changements en proportion.</b> Passer de 20 % à 25 % et de 40 % à 50 %, ce n'est pas le même mouvement."),
        ("a","<b>3 · Les premières et les dernières cotes ne disent pas la même chose.</b> Les dernières ont absorbé toutes les nouvelles."),
        ("p",f"<b>4 · Les bookmakers voient des choses que nos chiffres ne voient pas.</b> On leur laisse {100*poids:.0f} % de la décision."),
        ("r","<b>5 · Quand on n'est pas d'accord avec eux, ce n'est pas une bonne affaire.</b> C'est plutôt le signe qu'ils savent quelque chose qui nous manque."),
        ("v","<b>6 · Les anciennes rencontres comptent, mais peu.</b> Une rivalité de 2019 ne ressemble pas à celle d'aujourd'hui."),
        ("c","<b>7 · Ce qu'une équipe a à jouer change son match.</b> Mais on ne mesure pas ici de combien : on le montre, on ne l'utilise pas par défaut."),
        ("c","<b>8 · Le palmarès d'un entraîneur n'est pas son talent.</b> On affiche un constat, pas une note."),
        ("c","<b>9 · Une équipe peut être forte contre les petits et faible contre les gros.</b> On te montre ses résultats séparés."),
        ("a","<b>10 · Quand les cotes bougent, c'est qu'une information est arrivée.</b> Mais les cotes ne disent pas laquelle."),
        ("r","<b>11 · Tu ne peux pas être plus rapide que le marché.</b> Quand tu vois le mouvement, l'information est déjà dans le prix."),
        ("","<b>Ici, on n'encourage aucun pari.</b> L'application explique et mesure."),
    ]:
        st.markdown(f'<div class="enc {cls}">{txt}</div>', unsafe_allow_html=True)


# ══════════════════════ ⑤ ══════════════════════
def afficher_detail():
    with tab4:
        st.markdown("### Le match en profondeur")
        analyses = st.session_state.analyses or {}
        opts = {str(fid): f"{a['dom']} — {a['ext']}" for fid,a in analyses.items() if a.get("modele")}
        if not opts:
            st.info("Analyse d'abord des matchs dans l'onglet ①."); return
        sel = st.selectbox("Choisis un match", list(opts), format_func=lambda k: opts[k])
        a = analyses[int(sel)]; meta = a.get("_meta") or {}

        st.markdown("#### Qui gagne contre qui ?")
        c1, c2 = st.columns(2)
        for col, nom, perf, tier, adv in ((c1,a["dom"],a.get("perf_dom"),a.get("tier_adv_dom"),a["ext"]),
                                          (c2,a["ext"],a.get("perf_ext"),a.get("tier_adv_ext"),a["dom"])):
            with col:
                if perf and any(perf.values()):
                    col.markdown(f"**{nom}** — l'adversaire ({adv}) est dans le {tier or '?'} du championnat")
                    for t in qf.TIERS:
                        b = perf[t]
                        lib = {"haut":"contre les grosses équipes","milieu":"contre les équipes moyennes","bas":"contre les petites équipes"}[t]
                        if b:
                            marque = " ◀ c'est le cas aujourd'hui" if t == tier else ""
                            col.caption(f"{lib} : {b['taux_victoire']:.0f} % de victoires, {b['pts_par_match']:.1f} pt/match ({b['n']} matchs){marque}")
                        else: col.caption(f"{lib} : pas assez de matchs")
                else: col.info(f"Pas assez de matchs pour juger {nom}.")

        st.markdown("#### Ce que chaque équipe a à jouer")
        ed, ee = a.get("enjeu_dom"), a.get("enjeu_ext")
        if ed or ee:
            c1, c2 = st.columns(2)
            for col, nom, e in ((c1,a["dom"],ed),(c2,a["ext"],ee)):
                with col:
                    if e:
                        col.metric(nom, f"{e['score']:.0f}/100", help=e["libelle"])
                        col.caption(f"{e['libelle']} · {e['position']}ᵉ, {e['points']} pts, {e['matchs_restants']} matchs restants")
                    else: col.info(f"Classement indisponible pour {nom}.")
            st.markdown(f'<div class="enc c">{qf.phrase_enjeu(a["dom"],a["ext"],ed,ee) or "On ne peut pas juger l\'enjeu."}</div>',
                        unsafe_allow_html=True)

        st.markdown("#### Forme du moment")
        c1, c2 = st.columns(2)
        for col, nom, pr in ((c1,a["dom"],a.get("progression_dom")),(c2,a["ext"],a.get("progression_ext"))):
            with col:
                if pr:
                    col.metric(nom, pr["tendance"], delta=f"{pr['delta_pts']:+.1f} pt/match",
                               delta_color="normal" if pr["delta_pts"]>=0 else "inverse")
                    col.caption(f"{pr['recent']['pts_par_match']:.1f} pt/match sur {pr['n']} derniers, contre {pr['precedent']['pts_par_match']:.1f} avant")
                else: col.info(f"Pas assez de matchs pour juger {nom}.")

        st.markdown("#### Leurs anciennes rencontres")
        hh = a.get("h2h")
        if hh:
            st.markdown(f'<div class="enc p"><b>{hh["vict_dom"]} – {hh["nuls"]} – {hh["vict_ext"]}</b> sur {hh["n"]} rencontres. '
                        f'Buts moyens : {hh["buts_dom_par_match"]} pour {a["dom"]}, {hh["buts_ext_par_match"]} pour {a["ext"]}.</div>',
                        unsafe_allow_html=True)
            for d in hh["derniers"]: st.caption(f"{d['date']} · {a['dom']} {d['score']} {a['ext']}")
        else: st.info("Ces deux équipes ne se sont pas rencontrées récemment.")

        appr = (st.session_state.approfondi or {}).get(int(sel))
        if st.button("Voir entraîneurs, style de jeu et cartons", type="primary"):
            api = st.session_state.get("_api") or qf.ApiFootball(CLE)
            moy = a.get("_moy_pts") or qf.MOYENNE_LIGUE
            with st.spinner("Lecture des statistiques…"):
                appr = qf.charger_approfondi(api, st.session_state.get("_modeles", {}).get((meta.get("lid"), meta.get("sea"))), a["dom"], a["ext"],
                                             meta.get("hid"), meta.get("aid"), meta.get("lid"), meta.get("sea"),
                                             date_ref=a.get("date") or str(date.today()), moyenne_pts=moy,
                                             utiliser_h2h=utiliser_h2h, poids_h2h=poids_h2h)
                st.session_state.approfondi = {**(st.session_state.approfondi or {}), int(sel): appr}
        if appr:
            st.markdown("#### Les entraîneurs")
            c1, c2 = st.columns(2)
            for col, nom, c in ((c1,a["dom"],appr.get("coach_dom")),(c2,a["ext"],appr.get("coach_ext"))):
                with col:
                    if c and c.get("indice") is not None:
                        col.metric(f"{nom} : {c['nom']}", f"{c['indice']:.0f}/100")
                        b = c["bilan"]
                        col.caption(f"En poste depuis {c['depuis_ans']} an(s) · {b['victoires']}V {b['nuls']}N {b['defaites']}D · {b['pts_par_match']:.2f} pts/match · {c['trophees']} trophée(s)")
                        col.progress(min(1.0, c["indice"]/100))
                    else: col.info(f"Entraîneur de {nom} : information indisponible.")
            st.markdown("#### Style de jeu")
            c1, c2 = st.columns(2)
            for col, nom, pf in ((c1,a["dom"],appr["profil_dom"]),(c2,a["ext"],appr["profil_ext"])):
                with col:
                    if pf:
                        col.markdown(f"**{nom}** joue {pf['profil']}")
                        col.caption(pf["desc"]); col.caption(f"Formation : {pf['formation']}")
                    else: col.info(f"Stats insuffisantes pour {nom}.")
            if appr.get("scenario"):
                sc = appr["scenario"]
                st.markdown(f'<div class="enc p"><b>Scénario probable : {sc["titre"]}.</b> {sc["description"]}</div>',
                            unsafe_allow_html=True)
            st.markdown("#### Risque de cartons")
            rc = appr.get("cartons")
            if rc:
                st.markdown(f'<div class="risk {rc["classe"]}"><b style="min-width:150px">Risque {rc["niveau"]}</b>'
                            f'<div class="jauge"><i style="width:{rc["score"]:.0f}%"></i></div><b>{rc["score"]:.0f}/100</b></div>',
                            unsafe_allow_html=True)
                st.caption(f"Cartons jaunes/match : {a['dom']} {rc['jaunes_dom']} · {a['ext']} {rc['jaunes_ext']} · "
                           f"rouges : {rc['rouges_dom']} / {rc['rouges_ext']}.")

afficher_detail()

# ══════════════════════ ⑥ ══════════════════════
def afficher_diagnostics():
    with tab5:
        st.markdown("### Ce qu'il faut surveiller aujourd'hui")
        analyses = st.session_state.analyses or {}
        if not analyses:
            st.info("Analyse d'abord des matchs dans l'onglet ①."); return
        st.markdown("#### Match par match")
        for fid, a in analyses.items():
            if not a.get("modele"): continue
            dom, ext = a["dom"], a["ext"]
            meta = a.get("_meta") or {}
            modele = st.session_state.get("_modeles", {}).get((meta.get("lid"), meta.get("sea")))
            diag = qf.diagnostic_match(a, dom, ext, modele,
                                       utiliser_h2h, poids_h2h, utiliser_enjeu, poids_enjeu, methode, poids)
            with st.expander(f"**{dom} — {ext}**"):
                st.markdown('<div class="diag-section"><h4>1. Cohérence</h4>', unsafe_allow_html=True)
                if diag["coherence"]["contradictions"]:
                    for c in diag["coherence"]["contradictions"]:
                        st.markdown(f'<div class="enc r">⚠ {c}</div>', unsafe_allow_html=True)
                else: st.markdown('<div class="enc v">✓ Rien ne se contredit.</div>', unsafe_allow_html=True)
                st.markdown('</div>', unsafe_allow_html=True)

                st.markdown('<div class="diag-section"><h4>2. Pourquoi notre avis diffère</h4>', unsafe_allow_html=True)
                if diag["asymetrie"]["variable_dominante"]:
                    st.markdown(f"**Cause principale :** {diag['asymetrie']['variable_dominante']}")
                st.markdown(diag["asymetrie"]["explication"] or "Pas de différence notable.")
                st.markdown('</div>', unsafe_allow_html=True)

                st.markdown('<div class="diag-section"><h4>3. Sensibilité aux réglages</h4>', unsafe_allow_html=True)
                if diag["sensibilite"]["variations"]:
                    for v in diag["sensibilite"]["variations"]: st.markdown(f"- {v}")
                else: st.caption("Non : le pronostic reste stable.")
                st.markdown('</div>', unsafe_allow_html=True)

                st.markdown(f'<div class="diag-section"><h4>4. Risque</h4><p><b>Niveau :</b> {diag["risque"]["niveau"]} ({diag["risque"]["score"]}/4)</p>', unsafe_allow_html=True)
                for r in diag["risque"]["raisons"]: st.markdown(f"- {r}")
                st.markdown('</div>', unsafe_allow_html=True)

                st.markdown(f'<div class="diag-section"><h4>5. Scénario</h4><p>{diag["scenario_profil"]["description"] or "Difficile à dire."}</p></div>', unsafe_allow_html=True)

                st.markdown('<div class="diag-section"><h4>6. Où est le désaccord ?</h4>', unsafe_allow_html=True)
                if diag["valeur_conditionnelle"]["issue"]: st.markdown(diag["valeur_conditionnelle"]["description"])
                else: st.caption("Aucun : nous et les bookmakers sommes d'accord.")
                st.markdown('</div>', unsafe_allow_html=True)

        st.markdown("---")
        st.markdown("#### Vue d'ensemble")
        glob = qf.diagnostic_global(analyses)
        if glob.get("erreur"): st.error(glob["erreur"])
        else:
            r = glob["resume"]
            st.markdown(f"**{r['total']} matchs** · {r['avec_modele']} avec pronostic · {r['avec_divergence']} en désaccord avec les bookmakers")
            st.markdown(f"Sûreté moyenne : **{100*r['confiance_moyenne']:.0f} %** · écart moyen : **{r['ecart_moyen']:.2f} but**")
            cl = glob["clusters"]
            c1,c2,c3,c4 = st.columns(4)
            c1.metric("Favori clair", len(cl["favori_net"]))
            c2.metric("Match serré", len(cl["equilibre"]))
            c3.metric("Désaccord bookmakers", len(cl["desaccord"]))
            c4.metric("Données insuffisantes", len(cl["donnees_insuffisantes"]))
            if cl["desaccord"]:
                st.markdown("##### Désaccords avec les bookmakers")
                for fid in cl["desaccord"][:5]:
                    aa = analyses[fid]
                    st.caption(f"- {aa['dom']} — {aa['ext']} : écart de {100*aa['max_desaccord']:.0f} points")
            ctx = glob["contexte_saison"]
            if ctx["incoherences"]:
                st.markdown("##### Incohérences de contexte")
                for inc in ctx["incoherences"]: st.markdown(f'<div class="enc a">⚠ {inc}</div>', unsafe_allow_html=True)
            else:
                st.markdown('<div class="enc v">✓ Rien de bizarre : les enjeux correspondent aux classements.</div>', unsafe_allow_html=True)

afficher_diagnostics()
