"""
QuantFoot v12 — interface.
① Aujourd'hui · ② Vérification · ③ Comprendre · ④ Stratégie, H2H & risques
Le H2H informe toujours ; il n'ajuste le modèle que si le toggle est actif.
"""
import math
from datetime import date

import streamlit as st

import quantfoot as qf

st.set_page_config(page_title="QuantFoot", page_icon="⚽", layout="wide")

if not hasattr(qf, "METHODES") or not hasattr(qf, "analyse_h2h"):
    st.error("**Moteur et interface désynchronisés.**")
    st.write("Fichier chargé :", getattr(qf, "__file__", "inconnu"))
    st.info("Pousse quantfoot.py et app.py dans le même commit, puis Reboot app.")
    st.stop()

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,700&family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@500&display=swap');
:root{--vert:#12563c;--vertL:#e6f2eb;--bleu:#1e40af;--bleuL:#e8eefb;
--ambre:#a16207;--ambreL:#fdf5e3;--rouge:#991b1b;--rougeL:#fdeaea;
--violet:#6b21a8;--violetL:#f4ebfb;--cyan:#0e7490;--cyanL:#e3f4f7;
--encre:#16211c;--discret:#6b7c73;--trait:#dfe6e1;--fond:#f7f9f7}
.stApp{background:var(--fond);color:var(--encre)}
#MainMenu,footer,header[data-testid="stHeader"]{visibility:hidden;height:0}
.block-container{padding-top:1.3rem;padding-bottom:3rem;max-width:1400px}
html,body,[class*="css"]{font-family:'Inter',system-ui,sans-serif}
::-webkit-scrollbar{width:12px;height:12px}
::-webkit-scrollbar-track{background:#eef2ef;border-radius:99px}
::-webkit-scrollbar-thumb{background:linear-gradient(180deg,#1a7a52,#12563c);border-radius:99px;border:3px solid #eef2ef}
.marque{font-family:'Fraunces',serif;font-weight:700;font-size:2.1rem;color:var(--vert);letter-spacing:-.02em}
.marque span{color:var(--bleu)}
.sous{color:var(--discret);font-size:.9rem;margin-bottom:1.1rem}
.enc{border-left:4px solid var(--bleu);background:var(--bleuL);border-radius:10px;
padding:12px 14px;font-size:.88rem;line-height:1.65;margin:.6rem 0}
.enc.v{border-color:var(--vert);background:var(--vertL)}
.enc.a{border-color:var(--ambre);background:var(--ambreL)}
.enc.r{border-color:var(--rouge);background:var(--rougeL)}
.enc.p{border-color:var(--violet);background:var(--violetL)}
.enc.c{border-color:var(--cyan);background:var(--cyanL)}
.enc b{color:var(--encre)}
.lat{font-size:.62rem;text-transform:uppercase;letter-spacing:.13em;font-weight:800;
color:var(--discret);margin:1.1rem 0 .5rem;padding-bottom:5px;border-bottom:1px solid var(--trait)}
div[data-testid="stSidebar"]{background:#fff;border-right:1px solid var(--trait)}
.stButton>button{border-radius:10px;font-weight:650;border:1px solid var(--trait);background:#fff}
.stButton>button:hover{border-color:var(--vert);color:var(--vert);background:var(--vertL)}
.stButton>button[kind="primary"]{background:var(--vert);border-color:var(--vert);color:#fff}
.match-card{background:#fff;border:1px solid var(--trait);border-radius:12px;padding:15px 18px;
margin-bottom:10px;box-shadow:0 2px 5px rgba(0,0,0,.03)}
.niveau-tag{display:inline-block;padding:3px 9px;border-radius:99px;font-size:10.5px;font-weight:800;
text-transform:uppercase;letter-spacing:.06em;margin-left:6px}
.niv-flagrant{background:var(--vertL);color:var(--vert);border:1px solid #1c4a35}
.niv-avantage{background:var(--bleuL);color:var(--bleu);border:1px solid #1e3a5c}
.niv-leger{background:var(--ambreL);color:var(--ambre);border:1px solid #4a3a10}
.niv-equilibre{background:#f1f3f1;color:var(--discret);border:1px solid var(--trait)}
.tend{font-size:.78rem;font-weight:700;padding:2px 8px;border-radius:99px;margin-left:6px}
.tend.up{background:var(--vertL);color:var(--vert)}
.tend.down{background:var(--rougeL);color:var(--rouge)}
.tend.flat{background:#f1f3f1;color:var(--discret)}
.h2h-tag{font-size:.78rem;font-weight:700;padding:2px 8px;border-radius:99px;margin-left:6px;
background:var(--violetL);color:var(--violet)}
.ch{padding:6px 10px;border-radius:8px;text-align:center;font-size:.85rem;font-weight:600;border:1px solid}
.ch.h{background:var(--vertL);border-color:#1c4a35;color:var(--vert)}
.ch.n{background:var(--ambreL);border-color:#4a3a10;color:var(--ambre)}
.ch.a{background:var(--bleuL);border-color:#1e3a5c;color:var(--bleu)}
.bar{height:8px;background:#eef2ef;border-radius:99px;overflow:hidden;margin-top:4px}
.bar>i{display:block;height:100%;border-radius:99px}
.risk{display:flex;align-items:center;gap:10px;margin:6px 0}
.risk .jauge{flex:1;height:10px;background:#eef2ef;border-radius:99px;overflow:hidden}
.risk .jauge>i{display:block;height:100%;border-radius:99px}
.risk.haut .jauge>i{background:var(--rouge)}
.risk.moyen .jauge>i{background:var(--ambre)}
.risk.bas .jauge>i{background:var(--vert)}
</style>
""", unsafe_allow_html=True)

for k in ("matchs", "source", "verif", "futurs", "tests"):
    st.session_state.setdefault(k, None)
st.session_state.setdefault("analyses", {})
st.session_state.setdefault("approfondi", {})

try:
    CLE = st.secrets["API_FOOTBALL_KEY"]
except Exception:
    CLE = ""

with st.sidebar:
    st.markdown('<div class="lat">Modèle de buts</div>', unsafe_allow_html=True)
    n_forme = st.slider("Matchs récents comptés", 4, 30, 12, 1)
    avantage = st.slider("Avantage du terrain", 1.0, 1.5, 1.12, 0.01)
    prudence = st.slider("Prudence (petites équipes)", 1, 20, 6, 1)
    doute = st.checkbox("Tenir compte du doute", True)

    st.markdown('<div class="lat">Confrontations directes</div>', unsafe_allow_html=True)
    utiliser_h2h = st.checkbox("Intégrer le H2H au modèle", True,
                               help="Le H2H est TOUJOURS affiché. Ce réglage contrôle seulement "
                                    "s'il ajuste légèrement les probabilités.")
    poids_h2h = st.slider("Poids du H2H", 0.0, 0.40, 0.15, 0.05,
                          help="0.15 = effet faible. Les confrontations anciennes, avec d'autres "
                               "effectifs, ne doivent pas peser autant que la forme récente.")

    st.markdown('<div class="lat">Marché</div>', unsafe_allow_html=True)
    poids = st.slider("Poids du marché", 0, 100, 80, 5) / 100
    methode = st.selectbox("Retrait de la commission", list(qf.METHODES),
                           format_func=lambda k: qf.METHODES[k].split("—")[0].strip())

    st.markdown('<div class="lat">Contrôle</div>', unsafe_allow_html=True)
    if st.button("Vérifier que le calcul est valide", use_container_width=True):
        st.session_state.tests = qf.verifications()

st.markdown('<div class="marque">Quant<span>Foot</span></div>', unsafe_allow_html=True)
st.markdown('<div class="sous">Qui va gagner, pourquoi, avec quelle stratégie, quel passé entre '
            'les deux équipes, et quel risque de cartons.</div>', unsafe_allow_html=True)

if st.session_state.tests:
    T = st.session_state.tests
    ok = sum(1 for t in T if t["ok"])
    st.markdown(f'<div class="enc {"v" if ok == len(T) else "r"}"><b>{ok}/{len(T)} vérifications réussies.</b></div>',
                unsafe_allow_html=True)
    with st.expander("Détail"):
        st.dataframe(T, use_container_width=True, hide_index=True)

tab1, tab2, tab3, tab4 = st.tabs(["① Aujourd'hui", "② Vérification", "③ Comprendre",
                                  "④ Stratégie, H2H & risques"])

# ══════════════ ① ══════════════
with tab1:
    st.markdown("### Les matchs du jour")
    c1, c2 = st.columns([1, 2])
    with c1:
        jour = st.date_input("Date", value=date.today())
    with c2:
        st.write("")
        if st.button("Charger les matchs du jour", type="primary", use_container_width=True):
            if not CLE:
                st.error("Clé API-Football absente.")
            else:
                with st.spinner("Récupération…"):
                    try:
                        api = qf.ApiFootball(CLE)
                        st.session_state.futurs = api.matchs_du_jour(jour.strftime("%Y-%m-%d"))
                        st.session_state["_api"] = api
                        st.session_state.analyses = {}
                        st.session_state.approfondi = {}
                        st.success(f"{len(st.session_state.futurs)} matchs trouvés.")
                    except qf.Erreur as e:
                        st.error(str(e))

    F = st.session_state.futurs or []
    if not F:
        st.info("Charge les matchs pour commencer.")
        st.stop()

    pays = sorted({(x.get("league") or {}).get("country", "?") for x in F})
    f1, f2 = st.columns(2)
    with f1:
        fp = st.selectbox("Pays", ["Tous"] + pays)
    with f2:
        comps = sorted({(x.get("league") or {}).get("name", "?") for x in F
                        if fp == "Tous" or (x.get("league") or {}).get("country") == fp})
        fc = st.selectbox("Compétition", ["Toutes"] + comps)
    filtres = [x for x in F
               if (fp == "Tous" or (x.get("league") or {}).get("country") == fp)
               and (fc == "Toutes" or (x.get("league") or {}).get("name") == fc)]
    st.markdown(f"**{len(filtres)} matchs** dans la sélection")

    if st.button(f"Analyser les {len(filtres)} matchs", use_container_width=True):
        api = st.session_state.get("_api") or qf.ApiFootball(CLE)
        modele = qf.ModeleButs(prudence, avantage, n_forme, doute)
        ligues_vues, bar, txt = set(), st.progress(0), st.empty()
        for i, m in enumerate(filtres):
            lg = m.get("league") or {}
            if lg.get("id") and lg.get("season"):
                k = (lg["id"], lg["season"])
                if k not in ligues_vues:
                    ligues_vues.add(k)
                    try:
                        txt.text(f"Historique : {lg.get('name')}…")
                        for mx in qf.matchs_termines_depuis_api(api.saison(lg["id"], lg["season"])):
                            modele.enregistrer(mx["dom"], mx["ext"], mx["bd"], mx["be"], mx["date"])
                    except qf.Erreur:
                        pass
            bar.progress((i + 1) / max(len(filtres), 1))
        txt.empty()
        analyses = {}
        for i, m in enumerate(filtres):
            fx = m.get("fixture") or {}
            t = m.get("teams") or {}
            fid = fx.get("id")
            if fid is None:
                continue
            hid = (t.get("home") or {}).get("id")
            aid = (t.get("away") or {}).get("id")
            cotes = None
            try:
                cotes = qf.extraire_cotes_1n2(api.cotes(fid))
            except qf.Erreur:
                pass
            h2h_brut = []
            if utiliser_h2h and hid and aid:
                try:
                    h2h_brut = api.h2h(hid, aid, 10)
                except qf.Erreur:
                    h2h_brut = []
            a = qf.analyser_match(
                modele, (t.get("home") or {}).get("name", "?"), (t.get("away") or {}).get("name", "?"),
                ouverture=cotes, cloture=cotes, cotes_brutes=cotes,
                date_match=str(fx.get("date") or "")[:10], methode=methode, poids=poids,
                h2h_brut=h2h_brut, hid=hid, aid=aid,
                utiliser_h2h=utiliser_h2h, poids_h2h=poids_h2h)
            a["_meta"] = {"hid": hid, "aid": aid,
                          "lid": (m.get("league") or {}).get("id"),
                          "sea": (m.get("league") or {}).get("season")}
            analyses[fid] = a
            bar.progress((i + 1) / max(len(filtres), 1))
        bar.empty()
        st.session_state.analyses = analyses
        st.session_state["_modele"] = modele
        st.success(f"{sum(1 for a in analyses.values() if a['modele'])} pronostics calculés.")

    analyses = st.session_state.analyses or {}
    if not analyses:
        st.info("Lance l'analyse pour voir les pronostics.")
        st.stop()

    for m in filtres:
        fx = m.get("fixture") or {}
        t = m.get("teams") or {}
        lg = m.get("league") or {}
        fid = fx.get("id")
        hnom = (t.get("home") or {}).get("name", "?")
        anom = (t.get("away") or {}).get("name", "?")
        heure = str(fx.get("date") or "")[11:16]
        a = analyses.get(fid)
        if not a:
            continue
        niv_label, niv_cls = qf.niveau_ecart(a["modele"])
        pd_, pe_ = a.get("progression_dom"), a.get("progression_ext")
        hh = a.get("h2h")
        tags = ""
        if pd_:
            tags += f'<span class="tend {pd_["classe"]}">{hnom} {pd_["tendance"]}</span>'
        if pe_:
            tags += f'<span class="tend {pe_["classe"]}">{anom} {pe_["tendance"]}</span>'
        if hh and hh.get("bete_noire"):
            qui = hnom if hh["bete_noire"]["cote"] == "dom" else anom
            tags += f'<span class="h2h-tag">bête noire : {qui}</span>'
        elif hh:
            tags += f'<span class="h2h-tag">H2H {hh["vict_dom"]}-{hh["nuls"]}-{hh["vict_ext"]}</span>'

        st.markdown(f'<div class="match-card">'
                    f'<div style="font-size:1.05rem;font-weight:700">{hnom} — {anom}'
                    f'<span class="niveau-tag {niv_cls}">{niv_label}</span></div>'
                    f'<div style="color:var(--discret);font-size:.8rem;margin:3px 0 6px">'
                    f'{heure} · {lg.get("country", "")} · {lg.get("name", "")}</div>'
                    f'<div>{tags or "<span class=\"tend flat\">historique insuffisant</span>"}</div>'
                    f'</div>', unsafe_allow_html=True)

        if not a.get("modele"):
            st.caption(a.get("motif", "Impossible d'analyser ce match."))
            continue

        P = a["modele"]
        ch = a["affiche"]
        c1, c2, c3 = st.columns(3)
        c1.markdown(f'<div class="ch h"><b>{hnom}</b><div class="bar"><i style="width:{100*ch["1"]:.0f}%;background:var(--vert)"></i></div>{100*ch["1"]:.0f} %</div>', unsafe_allow_html=True)
        c2.markdown(f'<div class="ch n"><b>Nul</b><div class="bar"><i style="width:{100*ch["N"]:.0f}%;background:var(--ambre)"></i></div>{100*ch["N"]:.0f} %</div>', unsafe_allow_html=True)
        c3.markdown(f'<div class="ch a"><b>{anom}</b><div class="bar"><i style="width:{100*ch["2"]:.0f}%;background:var(--bleu)"></i></div>{100*ch["2"]:.0f} %</div>', unsafe_allow_html=True)
        st.markdown(f'<div style="font-size:.85rem;margin:6px 0;padding:8px 12px;background:#f7f9f7;'
                    f'border-radius:8px">{qf.phrase_match(hnom, anom, a)}</div>', unsafe_allow_html=True)

        with st.expander("Détails"):
            d1, d2, d3, d4 = st.columns(4)
            d1.metric("Buts attendus", f"{P['buts_dom']:.1f} – {P['buts_ext']:.1f}")
            d2.metric("Écart", f"{P['ecart']:+.2f}")
            d3.metric("Plus de 2,5", f"{100*P['plus_2_5']:.0f} %")
            d4.metric("Confiance", f"{100*a['confiance']:.0f} %")
            if hh:
                st.markdown(f"**Confrontations directes ({hh['n']})** : "
                            f"{hh['vict_dom']} v. {hnom} · {hh['nuls']} nuls · {hh['vict_ext']} v. {anom} · "
                            f"buts {hh['buts_dom_par_match']} – {hh['buts_ext_par_match']} par match · "
                            f"âge moyen {hh['age_moyen_ans']} ans")
                if a.get("delta_h2h"):
                    st.caption(f"Effet appliqué au modèle : {a['delta_h2h']:+.2f} (poids {poids_h2h}).")
            if a.get("marche"):
                mk = a["marche"]
                st.markdown(f"**Marché** : {100*mk['p']['1']:.0f} / {100*mk['p']['N']:.0f} / "
                            f"{100*mk['p']['2']:.0f} % · commission {100*mk['commission']:.1f} %")

# ══════════════ ② ══════════════
with tab2:
    st.markdown("### Le modèle a-t-il déjà fait ses preuves ?")
    st.markdown('<div class="enc p"><b>Règle unique.</b> Pour prédire un match, le modèle ne connaît que '
                'les matchs joués avant lui. Le H2H y est désactivé pendant la vérification : les '
                'confrontations directes font déjà partie de l\'historique et seraient comptées deux fois.</div>',
                unsafe_allow_html=True)
    c1, c2 = st.columns(2)
    with c1:
        code = st.selectbox("Championnat", list(qf.LIGUES_HISTORIQUE),
                            format_func=lambda k: qf.LIGUES_HISTORIQUE[k])
    with c2:
        saison = st.text_input("Saison", "2425")
    if st.button("Charger et vérifier", type="primary", use_container_width=True):
        with st.spinner("Téléchargement…"):
            try:
                st.session_state.matchs = qf.charger_saison_historique(code, saison)
                st.session_state.source = f"{qf.LIGUES_HISTORIQUE[code]} · {saison}"
                st.session_state.verif = None
            except qf.Erreur as e:
                st.error(str(e))
                st.stop()
    if st.session_state.matchs:
        M = st.session_state.matchs
        st.markdown(f"**{st.session_state.source}** — {len(M)} matchs.")
        part = st.slider("Part pour réglage", 40, 80, 60, 5) / 100
        if st.button("Lancer la vérification", type="primary", use_container_width=True):
            bar, txt = st.progress(0.0), st.empty()
            st.session_state.verif = qf.verifier_sur_saison(
                M, methode, poids, prudence, avantage, n_forme, doute, part,
                progression=lambda i, n: (bar.progress(min(1.0, i / n)), txt.text(f"{i}/{n}")))
            bar.empty(); txt.empty()
        V = st.session_state.verif
        if V and not V.get("ok"):
            st.error(V.get("phrase"))
        elif V and V.get("ok"):
            st.markdown(f'<div class="enc {"v" if V["fusion_vs_cloture"]["etabli"] else "r"}"><b>{V["phrase"]}</b></div>',
                        unsafe_allow_html=True)
            k = st.columns(5)
            k[0].metric("Modèle", f"{V['test']['modele']:.3f}")
            k[1].metric("Ouverture", f"{V['test']['ouverture']:.3f}")
            k[2].metric("Clôture", f"{V['test']['cloture']:.3f}")
            k[3].metric("Combinaison", f"{V['test']['fusion']:.3f}")
            k[4].metric("Hasard", f"{V['hasard']:.3f}")
            st.caption("Erreur = log-loss. Plus bas = mieux.")
            st.dataframe([{
                "Annoncé": c["tranche"], "Matchs": c["n"],
                "Observé": f"{100*c['observe']:.0f} %",
                "Écart": f"{100*c['ecart']:+.0f} pts",
                "Fiable": "oui" if c["fiable"] else "non"} for c in V["calibration"]],
                use_container_width=True, hide_index=True)

# ══════════════ ③ ══════════════
with tab3:
    st.markdown("### Huit idées, dans l'ordre")
    for cls, txt in [
        ("", "<b>1 · Une cote contient une commission.</b> 2,00 / 3,50 / 4,00 donnent 103,6 %. Les 3,6 % en trop sont la part du bookmaker."),
        ("", "<b>2 · Le mouvement se mesure en proportion.</b> Le logarithme du rapport rend comparables tous les changements de conviction."),
        ("a", "<b>3 · Ouverture et clôture ne sont pas le même adversaire.</b> Battre l'ouverture est fréquent ; battre la clôture est rare."),
        ("p", f"<b>4 · Le marché est un capteur, pas une cible.</b> La combinaison lui donne {100*poids:.0f} % du poids."),
        ("r", "<b>5 · Le désaccord est un diagnostic, pas une occasion.</b> L'écart mesure ton ignorance, pas ton avantage."),
        ("v", "<b>6 · Le passé entre deux équipes est une information, pas une loi.</b> Une bête noire existe parfois, mais les effectifs changent : le H2H est pondéré par sa fraîcheur et son effet reste faible."),
        ("a", "<b>7 · Le mouvement dit qu'il y a information, pas laquelle.</b> Les cotes seules ne discriminent pas la cause."),
        ("r", "<b>8 · Tu ne peux pas devancer le mouvement.</b> Quand tu l'observes, l'information est déjà dans le prix."),
        ("", "<b>Aucune mise n'est calculée ici.</b> L'application décrit et mesure ; elle ne recommande aucun pari."),
    ]:
        st.markdown(f'<div class="enc {cls}">{txt}</div>', unsafe_allow_html=True)

# ══════════════ ④ ══════════════
with tab4:
    st.markdown("### Stratégie, confrontations, cartons, progression")
    analyses = st.session_state.analyses or {}
    opts = {str(fid): f"{a['dom']} — {a['ext']}" for fid, a in analyses.items() if a.get("modele")}
    if not opts:
        st.info("Analyse d'abord des matchs dans l'onglet ①.")
        st.stop()
    sel = st.selectbox("Match", list(opts), format_func=lambda k: opts[k])
    a = analyses[int(sel)]
    meta = a.get("_meta") or {}

    st.markdown("#### 📈 Progression (gratuit)")
    c1, c2 = st.columns(2)
    for col, nom, pr in ((c1, a["dom"], a.get("progression_dom")), (c2, a["ext"], a.get("progression_ext"))):
        with col:
            if pr:
                col.metric(nom, pr["tendance"], delta=f"{pr['delta_pts']:+.1f} pts/m",
                           delta_color="normal" if pr["delta_pts"] >= 0 else "inverse")
                col.caption(f"{pr['recent']['pts_par_match']:.1f} pts/m sur les {pr['n']} derniers · "
                            f"avant {pr['precedent']['pts_par_match']:.1f}")
            else:
                col.info(f"Historique insuffisant pour {nom}.")

    st.markdown("#### 🤝 Confrontations directes")
    hh = a.get("h2h")
    if hh:
        st.markdown(f'<div class="enc p"><b>{hh["vict_dom"]} – {hh["nuls"]} – {hh["vict_ext"]}</b> '
                    f'({hh["n"]} confrontations, du point de vue de {a["dom"]}). '
                    f'Buts moyens : {hh["buts_dom_par_match"]} – {hh["buts_ext_par_match"]}. '
                    f'Âge moyen : {hh["age_moyen_ans"]} ans.</div>', unsafe_allow_html=True)
        if hh["bete_noire"]:
            qui = a["dom"] if hh["bete_noire"]["cote"] == "dom" else a["ext"]
            st.markdown(f'<div class="enc a"><b>Bête noire :</b> {qui} a gagné '
                        f'{hh["bete_noire"]["taux"]:.0f} % de ces duels.</div>', unsafe_allow_html=True)
        if hh["souvent_serres"]:
            st.markdown('<div class="enc">Ces duels sont souvent serrés : peu de gros écarts historiques.</div>',
                        unsafe_allow_html=True)
        st.markdown("**Dernières confrontations**")
        for d in hh["derniers"]:
            st.caption(f"{d['date']} · {a['dom']} {d['score']} {a['ext']}")
        if a.get("delta_h2h"):
            st.caption(f"Effet appliqué au modèle : {a['delta_h2h']:+.2f} sur les log-lambdas "
                       f"(poids {poids_h2h}, régularisé par le nombre de confrontations).")
        else:
            st.caption("Aucun effet appliqué : toggle désactivé, poids nul, ou trop peu de confrontations.")
    else:
        st.info("Aucune confrontation directe trouvée entre ces deux équipes.")

    appr = (st.session_state.approfondi or {}).get(int(sel))
    if st.button("Charger stratégie & cartons (2 appels API)", type="primary"):
        api = st.session_state.get("_api") or qf.ApiFootball(CLE)
        with st.spinner("Lecture des statistiques de saison…"):
            appr = qf.charger_approfondi(api, st.session_state.get("_modele"),
                                         a["dom"], a["ext"], meta.get("hid"), meta.get("aid"),
                                         meta.get("lid"), meta.get("sea"),
                                         utiliser_h2h=utiliser_h2h, poids_h2h=poids_h2h)
            st.session_state.approfondi = {**(st.session_state.approfondi or {}), int(sel): appr}

    if appr:
        st.markdown("#### 🎯 Type de stratégie")
        c1, c2 = st.columns(2)
        for col, nom, pf in ((c1, a["dom"], appr["profil_dom"]), (c2, a["ext"], appr["profil_ext"])):
            with col:
                if pf:
                    col.markdown(f"**{nom}** — {pf['profil']}")
                    col.caption(pf["desc"])
                    col.caption(f"Formation : {pf['formation']} · ratio buts {pf['ratio_buts']}")
                else:
                    col.info(f"Statistiques indisponibles pour {nom}.")
        if appr.get("scenario"):
            sc = appr["scenario"]
            st.markdown(f'<div class="enc p"><b>Stratégie probable : {sc["titre"]}.</b> {sc["description"]}</div>',
                        unsafe_allow_html=True)
        st.markdown("#### 🟨 Risque de cartons")
        rc = appr.get("cartons")
        if rc:
            st.markdown(f'<div class="risk {rc["classe"]}"><b style="min-width:110px">Risque {rc["niveau"]}</b>'
                        f'<div class="jauge"><i style="width:{rc["score"]:.0f}%"></i></div>'
                        f'<b>{rc["score"]:.0f}/100</b></div>', unsafe_allow_html=True)
            st.caption(f"Jaunes/match : {a['dom']} {rc['jaunes_dom']} · {a['ext']} {rc['jaunes_ext']} · "
                       f"rouges saison : {rc['rouges_dom']} / {rc['rouges_ext']}.")
        else:
            st.info("Données de cartons indisponibles.")