"""
QuantFoot v10 — interface.

Trois onglets + un 4ᵉ optionnel (Trading & tactique) activé par switch.
① Aujourd'hui   — matchs du jour, chargés en un clic
② Vérification  — backtest sur une saison passée (Football-Data)
③ Comprendre    — chaque notion expliquée
④ Trading & tactique (OPTIONNEL) — module avancé Stanford

Le module ④ est DÉSACTIVÉ par défaut. L'activer coûte plus d'appels API
et ajoute de la complexité à l'affichage.
"""
import math
from datetime import date

import streamlit as st

import quantfoot as qf

st.set_page_config(page_title="QuantFoot", page_icon="⚽", layout="wide")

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
::-webkit-scrollbar-thumb:hover{background:#0e7490}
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
.stTabs [data-baseweb="tab-list"]{gap:4px;border-bottom:2px solid var(--trait)}
.stTabs [data-baseweb="tab"]{font-weight:700;font-size:.9rem}
[data-testid="stMetricValue"]{font-family:'JetBrains Mono',monospace;font-weight:600}
.match-card{background:#fff;border:1px solid var(--trait);border-radius:12px;padding:15px 18px;
margin-bottom:10px;box-shadow:0 2px 5px rgba(0,0,0,.03)}
.match-card:hover{border-color:var(--vert);transform:translateY(-1px);transition:all .16s}
.niveau-tag{display:inline-block;padding:3px 9px;border-radius:99px;font-size:10.5px;
font-weight:800;text-transform:uppercase;letter-spacing:.06em;margin-left:6px}
.niv-flagrant{background:var(--vertL);color:var(--vert);border:1px solid #1c4a35}
.niv-avantage{background:var(--bleuL);color:var(--bleu);border:1px solid #1e3a5c}
.niv-leger{background:var(--ambreL);color:var(--ambre);border:1px solid #4a3a10}
.niv-equilibre{background:#f1f3f1;color:var(--discret);border:1px solid var(--trait)}
.signal-tag{display:inline-block;padding:3px 9px;border-radius:99px;font-size:10.5px;
font-weight:800;text-transform:uppercase;letter-spacing:.06em;margin-left:6px}
.sig-fort{background:var(--ambreL);color:var(--ambre);border:1px solid #4a3a10}
.sig-net{background:var(--cyanL);color:var(--cyan);border:1px solid #0e5a68}
.sig-calme{background:#f1f3f1;color:var(--discret);border:1px solid var(--trait)}
.bar{height:9px;background:#eef2ef;border-radius:99px;overflow:hidden;margin-top:3px}
.bar>i{display:block;height:100%;border-radius:99px}
.chances{display:flex;gap:5px;margin-top:8px}
.ch{padding:4px 10px;border-radius:7px;font-family:'JetBrains Mono',monospace;font-size:11.5px;
font-weight:600;border:1px solid}
.ch.h{background:var(--vertL);border-color:#1c4a35;color:var(--vert)}
.ch.n{background:var(--ambreL);border-color:#4a3a10;color:var(--ambre)}
.ch.a{background:var(--bleuL);border-color:#1e3a5c;color:var(--bleu)}
</style>
""", unsafe_allow_html=True)

for k, v in {"matchs": None, "source": None, "verif": None, "futurs": None, "tests": None}.items():
    st.session_state.setdefault(k, v)

try:
    CLE = st.secrets["API_FOOTBALL_KEY"]
except Exception:
    CLE = ""

# ─────────────── sidebar ───────────────
with st.sidebar:
    st.markdown('<div class="lat">Module avancé</div>', unsafe_allow_html=True)
    module_avance = st.checkbox("🔬 Activer Trading + Tactique + Fatigue", False,
                                help="Ajoute un 4ᵉ onglet avec des analyses plus poussées. "
                                     "Coûte plus d'appels API et rend l'interface plus dense.")

    st.markdown('<div class="lat">Modèle de buts</div>', unsafe_allow_html=True)
    n_forme = st.slider("Matchs récents comptés", 4, 30, 12, 1)
    avantage = st.slider("Avantage du terrain", 1.0, 1.5, 1.12, 0.01)
    prudence = st.slider("Prudence (petites équipes)", 1, 20, 6, 1)
    doute = st.checkbox("Tenir compte du doute", True)

    st.markdown('<div class="lat">Marché</div>', unsafe_allow_html=True)
    poids = st.slider("Poids du marché", 0, 100, 80, 5,
                      help="Le marché voit les compositions et les blessures. "
                           "Ton modèle ne voit que les buts.") / 100
    methode = st.selectbox("Retrait de la commission", list(qf.METHODES),
                           format_func=lambda k: qf.METHODES[k].split("—")[0].strip())

    st.markdown('<div class="lat">Contrôle</div>', unsafe_allow_html=True)
    if st.button("Vérifier que le calcul est valide", use_container_width=True):
        st.session_state.tests = qf.verifications()

st.markdown('<div class="marque">Quant<span>Foot</span></div>', unsafe_allow_html=True)
st.markdown('<div class="sous">Le modèle lit les buts passés. Le marché lit aussi les compositions, '
            'les blessures et l\'argent informé. Le mouvement des cotes révèle ce que le modèle ignore.</div>',
            unsafe_allow_html=True)

if st.session_state.tests:
    T = st.session_state.tests
    ok = sum(1 for t in T if t["ok"])
    st.markdown(f'<div class="enc {"v" if ok == len(T) else "r"}"><b>{ok}/{len(T)} vérifications réussies.</b> '
                f'{"Le calcul est valide." if ok == len(T) else "Un calcul échoue : ne rien en conclure."}</div>',
                unsafe_allow_html=True)
    with st.expander("Détail"):
        st.dataframe(T, use_container_width=True, hide_index=True)

tabs = ["① Aujourd'hui", "② Vérification", "③ Comprendre"]
if module_avance:
    tabs.append("④ Trading & tactique")
tab1, tab2, tab3, tab4 = (st.tabs(tabs) + [None])[:4] if module_avance else (*st.tabs(tabs), None)

# ══════════════════════ ① AUJOURD'HUI ══════════════════════
with tab1:
    st.markdown("### Les matchs du jour")
    st.markdown('<div class="enc c"><b>Comment lire.</b> Chaque carte montre qui est favori et de combien, '
                'ce que le marché en pense, et s\'il y a désaccord. Un désaccord n\'est pas une occasion : '
                'c\'est souvent le signe que le marché sait quelque chose que le modèle ignore.</div>',
                unsafe_allow_html=True)

    c1, c2 = st.columns([1, 2])
    with c1:
        jour = st.date_input("Date", value=date.today())
    with c2:
        st.write("")
        if st.button("Charger les matchs du jour", type="primary", use_container_width=True):
            if not CLE:
                st.error("Clé API-Football absente.")
            else:
                with st.spinner("Récupération de toutes les compétitions…"):
                    try:
                        api = qf.ApiFootball(CLE)
                        st.session_state.futurs = api.matchs_du_jour(jour.strftime("%Y-%m-%d"))
                        st.session_state["_api"] = api
                        st.success(f"{len(st.session_state.futurs)} matchs trouvés.")
                    except qf.Erreur as e:
                        st.error(str(e))

    F = st.session_state.futurs or []
    if not F:
        st.info("Charge les matchs pour commencer.")
        st.stop()

    # Filtres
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

    st.markdown(f"**{len(filtres)} matchs** · API restantes : {api.restantes or '?'}")

    if st.button(f"Analyser les {len(filtres)} matchs", use_container_width=True):
        api = st.session_state.get("_api") or qf.ApiFootball(CLE)
        modele = qf.ModeleButs(prudence, avantage, n_forme, doute)

        # Charger historique pour chaque ligue
        ligues_vues = set()
        bar = st.progress(0)
        txt = st.empty()
        for i, m in enumerate(filtres):
            lg = m.get("league") or {}
            if lg.get("id") and lg.get("season"):
                k = (lg["id"], lg["season"])
                if k not in ligues_vues:
                    ligues_vues.add(k)
                    try:
                        txt.text(f"Chargement historique {lg.get('name')}…")
                        hist = api.saison(lg["id"], lg["season"])
                        for mx in qf.matchs_termines_depuis_api(hist):
                            modele.enregistrer(mx["dom"], mx["ext"], mx["bd"], mx["be"])
                    except qf.Erreur:
                        pass
            bar.progress((i + 1) / len(filtres))
        bar.empty()
        txt.empty()

        # Analyser chaque match
        analyses = {}
        bar = st.progress(0)
        for i, m in enumerate(filtres):
            fx = m.get("fixture") or {}
            t = m.get("teams") or {}
            fid = fx.get("id")
            hnom = (t.get("home") or {}).get("name", "?")
            anom = (t.get("away") or {}).get("name", "?")
            cotes = None
            try:
                cotes = qf.extraire_cotes_1n2(api.cotes(fid))
            except qf.Erreur:
                pass
            analyses[fid] = qf.analyser_match(
                modele, hnom, anom,
                ouverture=cotes, cloture=cotes,  # pas de clôture pour match à venir
                methode=methode, poids=poids,
                module_avance=module_avance)
            bar.progress((i + 1) / len(filtres))
        bar.empty()
        st.session_state.analyses = analyses
        st.success(f"{sum(1 for a in analyses.values() if a['modele'])} pronostics calculés.")

    analyses = st.session_state.get("analyses", {})
    if not analyses:
        st.info("Lance l'analyse pour voir les pronostics.")
        st.stop()

    # Affichage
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

        niv = None
        if a.get("modele"):
            e = abs(a["modele"]["ecart"])
            if e >= 1.8:
                niv = ("flagrant", "niv-flagrant")
            elif e >= 1.0:
                niv = ("avantage net", "niv-avantage")
            elif e >= 0.4:
                niv = ("léger avantage", "niv-leger")
            else:
                niv = ("équilibré", "niv-equilibre")

        sig = None
        if a.get("mouvement"):
            mv = a["mouvement"]
            if mv["max"] >= 0.10:
                sig = ("mouvement fort", "sig-fort")
            elif mv["max"] >= 0.06:
                sig = ("mouvement net", "sig-net")
            else:
                sig = ("marché calme", "sig-calme")

        with st.container():
            st.markdown(f'<div class="match-card">'
                        f'<div class="match-titre">{hnom} — {anom}'
                        f'<span class="niveau-tag {niv[1] if niv else ""}">{niv[0] if niv else "—"}</span>'
                        f'{f"<span class=\"signal-tag {sig[1]}\">{sig[0]}</span>" if sig else ""}'
                        f'</div>'
                        f'<div style="color:var(--discret);font-size:.8rem;margin-bottom:6px">'
                        f'{heure} · {lg.get("country", "")} · {lg.get("name", "")}</div>'
                        f'</div>', unsafe_allow_html=True)

            if not a.get("modele"):
                st.caption(a.get("motif", "Impossible d'analyser ce match."))
                continue

            P = a["modele"]
            ch = a["affiche"]

            col1, col2, col3 = st.columns(3)
            col1.markdown(f'<div class="ch h"><b>{hnom}</b><br>{100*ch["1"]:.0f} %</div>', unsafe_allow_html=True)
            col2.markdown(f'<div class="ch n"><b>Nul</b><br>{100*ch["N"]:.0f} %</div>', unsafe_allow_html=True)
            col3.markdown(f'<div class="ch a"><b>{anom}</b><br>{100*ch["2"]:.0f} %</div>', unsafe_allow_html=True)

            st.markdown(f'<div style="font-size:.85rem;margin-top:6px;padding:8px 12px;'
                        f'background:#f7f9f7;border-radius:8px">{qf.phrase_match(hnom, anom, a)}</div>',
                        unsafe_allow_html=True)

            with st.expander("Détails"):
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("Buts attendus", f"{P['buts_dom']:.1f} – {P['buts_ext']:.1f}")
                c2.metric("Écart", f"{P['ecart']:+.2f}")
                c3.metric("Plus de 2,5", f"{100*P['plus_2_5']:.0f} %")
                c4.metric("Confiance", f"{100*a['confiance']:.0f} %")

                if a.get("marche"):
                    st.markdown(f"**Marché** (commission retirée) : "
                                f"{100*a['marche']['p']['1']:.0f} / "
                                f"{100*a['marche']['p']['N']:.0f} / "
                                f"{100*a['marche']['p']['2']:.0f} % · "
                                f"commission {100*a['marche']['commission']:.1f} %")
                if a.get("cotes_brutes"):
                    c = a["cotes_brutes"]
                    st.markdown(f"**Cotes brutes** : {c['1']} / {c['N']} / {c['2']}")

# ══════════════════════ ② VÉRIFICATION ══════════════════════
with tab2:
    st.markdown("### Le modèle a-t-il déjà fait ses preuves ?")
    st.markdown('<div class="enc p"><b>La règle unique.</b> Pour prédire un match, le modèle ne connaît '
                'que les matchs joués avant lui. Sinon il a déjà vu les réponses et le résultat '
                'serait faux et flatteur.</div>', unsafe_allow_html=True)
    st.markdown('<div class="enc"><b>Quatre estimateurs, mêmes matchs.</b> Le modèle seul. '
                'Le marché à l\'ouverture. Le marché à la clôture. La combinaison des deux. '
                'La clôture est le juge : c\'est le marché après absorption de toute l\'information.</div>',
                unsafe_allow_html=True)

    st.markdown("#### Charger une saison passée (Football-Data, gratuit)")
    c1, c2 = st.columns(2)
    with c1:
        code = st.selectbox("Championnat", list(qf.LIGUES_HISTORIQUE),
                            format_func=lambda k: qf.LIGUES_HISTORIQUE[k])
    with c2:
        saison = st.text_input("Saison", "2425", help="2425 = saison 2024-2025")

    if st.button("Charger et vérifier", type="primary", use_container_width=True):
        with st.spinner("Téléchargement de la saison…"):
            try:
                st.session_state.matchs = qf.charger_saison_historique(code, saison)
                st.session_state.source = f"{qf.LIGUES_HISTORIQUE[code]} · saison {saison}"
            except qf.Erreur as e:
                st.error(str(e))
                st.stop()

    if st.session_state.matchs:
        M = st.session_state.matchs
        st.markdown(f"**{st.session_state.source}** — {len(M)} matchs chargés.")
        part = st.slider("Part pour réglage", 40, 80, 60, 5,
                         help="Le reste sert à l'évaluation, sans réajustement.") / 100

        if st.button("Lancer la vérification", type="primary", use_container_width=True):
            bar, txt = st.progress(0.0), st.empty()
            st.session_state.verif = qf.verifier_sur_saison(
                M, methode, poids, prudence, avantage, n_forme, doute, part,
                progression=lambda i, n: (bar.progress(min(1.0, i / n)),
                                          txt.text(f"{i} / {n} matchs")))
            bar.empty()
            txt.empty()

        V = st.session_state.verif
        if V and not V.get("ok"):
            st.error(V.get("phrase"))
        elif V and V.get("ok"):
            st.markdown(f'<div class="enc {"v" if V["fusion_vs_cloture"]["etabli"] and V["qualite_cotes"]["positif"] else "r"}"><b>{V["phrase"]}</b></div>',
                        unsafe_allow_html=True)
            st.markdown(f"**{V['n']} matchs** · {V['debut']} → {V['fin']} · "
                        f"réglage sur {V['n_reglage']}, évaluation sur {V['n_test']}")

            if V["n_avec_cloture"] < V["n"] * 0.5:
                st.markdown('<div class="enc a"><b>Peu de cotes de clôture réelles.</b> La comparaison '
                            'utilise l\'ouverture comme substitut sur une partie des matchs, '
                            'ce qui est plus favorable.</div>', unsafe_allow_html=True)

            k = st.columns(5)
            k[0].metric("Modèle seul", f"{V['test']['modele']:.3f}")
            k[1].metric("Ouverture", f"{V['test']['ouverture']:.3f}")
            k[2].metric("Clôture", f"{V['test']['cloture']:.3f}")
            k[3].metric("Combinaison", f"{V['test']['fusion']:.3f}")
            k[4].metric("Hasard", f"{V['hasard']:.3f}")
            st.caption("Erreur = log-loss. Plus bas = mieux. Battre le hasard est trivial et ne prouve rien.")

            def juge(p, lab):
                cls = "v" if p["etabli"] else "r"
                txt = ("négatif et supérieur à deux fois sa marge : supériorité établie sur cet échantillon"
                       if p["etabli"] else "non distinguable du bruit, ou défavorable")
                st.markdown(f'<div class="enc {cls}"><b>{lab}</b> — écart {p["diff"]:.5f} ± {p["se"]:.5f} '
                            f'sur {p["n"]} matchs, soit {txt}.</div>', unsafe_allow_html=True)

            juge(V["modele_vs_ouverture"], "Modèle contre ouverture")
            juge(V["modele_vs_cloture"], "Modèle contre clôture — le vrai test")
            juge(V["fusion_vs_cloture"], "Combinaison contre clôture")

            st.markdown("#### Qualité des cotes prises")
            qc = V["qualite_cotes"]
            st.markdown(f'<div class="enc {"v" if qc["positif"] else "r"}">Écart moyen '
                        f'<b>{qc["moyenne"]:+.4f}</b> ± {qc["se"]:.4f} sur {qc["n"]} paris. '
                        f'{"Positif et mesurable : les cotes prises battent la clôture." if qc["positif"] else "Non démontrable : pas de preuve que les cotes prises battent la clôture."}</div>',
                        unsafe_allow_html=True)

            st.markdown("#### Calibration — le modèle dit-il vrai ?")
            st.markdown(f'<div class="enc">{qf.phrase_calibration(V["calibration"], V["ecart_calibration"])}</div>',
                        unsafe_allow_html=True)
            st.dataframe([{
                "Annoncé": c["tranche"],
                "Matchs": c["n"],
                "Annoncé moyen": f"{100*c['annonce']:.0f} %",
                "Réellement observé": f"{100*c['observe']:.0f} %",
                "Écart": f"{100*c['ecart']:+.0f} pts",
                "Fiable": "oui" if c["fiable"] else "non",
            } for c in V["calibration"]], use_container_width=True, hide_index=True)

            with st.expander("Détail match par match (200 derniers)"):
                st.dataframe([{
                    "Date": x["date"], "Match": f"{x['dom']} — {x['ext']}", "Score": x["score"],
                    "Choix": x["choix"], "Réussi": "oui" if x["gagne"] else "non",
                    "Qualité cote": f"{x['qc']:+.4f}",
                    "Erreur modèle": f"{x['e_modele']:.3f}",
                    "Erreur clôture": f"{x['e_cloture']:.3f}",
                } for x in V["lignes"][-200:]], use_container_width=True, hide_index=True)

# ══════════════════════ ③ COMPRENDRE ══════════════════════
with tab3:
    st.markdown("### Sept idées, dans l'ordre")
    st.markdown('<div class="enc"><b>1 · Une cote contient une commission.</b> Trois cotes 2,00 / 3,50 / 4,00 '
                'donnent 50 + 28,6 + 25 = <b>103,6 %</b>. Les 3,6 % en trop sont la commission du bookmaker. '
                'Avant toute comparaison il faut la retirer.</div>', unsafe_allow_html=True)
    st.markdown('<div class="enc"><b>2 · Le mouvement se mesure en proportion.</b> '
                'Passer de 20 % à 25 % et de 40 % à 50 % sont tous deux « +5 points », '
                'mais le second est un changement de conviction bien plus fort. '
                'Le logarithme du rapport capture cela.</div>', unsafe_allow_html=True)
    st.markdown('<div class="enc a"><b>3 · Ouverture et clôture ne sont pas le même adversaire.</b> '
                'L\'ouverture est le modèle du bookmaker avant l\'argent informé. La clôture est ce même '
                'modèle après absorption de toute l\'information. Battre l\'ouverture est fréquent, '
                'battre la clôture est rare.</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="enc p"><b>4 · Le marché est un capteur, pas une cible.</b> '
                f'Ton modèle voit les buts passés. Le marché voit les buts passés plus les compositions, '
                f'les blessures, l\'argent informé. La combinaison lui donne donc <b>{100*poids:.0f} %</b> '
                f'du poids.</div>', unsafe_allow_html=True)
    st.markdown('<div class="enc r"><b>5 · Le désaccord est un diagnostic, pas une occasion.</b> '
                'Modèle 60 %, marché 45 %. Deux hypothèses : soit tu sais quelque chose que le marché ignore, '
                'soit le marché sait quelque chose que tu ignores. Pour un modèle nourri de buts passés, '
                'la seconde domine massivement. <b>L\'écart mesure ton ignorance, pas ton avantage.</b></div>',
                unsafe_allow_html=True)
    st.markdown('<div class="enc a"><b>6 · Le mouvement dit qu\'il y a information, pas laquelle.</b> '
                'Une variation de 8 % peut venir d\'une absence annoncée, d\'un flux d\'argent informé, '
                'd\'une météo dégradée ou d\'une correction de cotation. Les cotes seules ne discriminent pas.</div>',
                unsafe_allow_html=True)
    st.markdown('<div class="enc r"><b>7 · Tu ne peux pas devancer le mouvement.</b> Le mouvement est causé '
                'par l\'information. Quand tu l\'observes, elle est déjà dans le prix. '
                'Ce signal sert à une seule chose : savoir quand ne pas faire confiance à ton modèle.</div>',
                unsafe_allow_html=True)
    st.markdown('<div class="enc"><b>Aucune mise n\'est calculée dans cette application.</b> '
                'Elle lit l\'information et mesure la qualité d\'un modèle. '
                'Elle ne recommande aucun pari.</div>', unsafe_allow_html=True)

# ══════════════════════ ④ TRADING & TACTIQUE ══════════════════════
if tab4 is not None:
    with tab4:
        st.markdown("### Module avancé — Trading, tactique, fatigue")
        st.markdown('<div class="enc p"><b>Module optionnel.</b> Ces analyses demandent plus d\'appels API '
                    'et sont destinées à un usage pédagogique avancé. Elles ne produisent pas de recommandations '
                    'de mise.</div>', unsafe_allow_html=True)

        analyses = st.session_state.get("analyses", {})
        if not analyses:
            st.info("Analyse d'abord des matchs dans l'onglet ① avec le module avancé activé.")
            st.stop()

        # Sélection d'un match
        opts = {str(fid): f"{a['dom']} — {a['ext']}" for fid, a in analyses.items() if a.get("modele")}
        if not opts:
            st.info("Aucun match analysable.")
            st.stop()

        sel = st.selectbox("Match à analyser en profondeur", list(opts),
                           format_func=lambda k: opts[k])
        a = analyses[int(sel)]

        # Tactique
        if a.get("tactique"):
            st.markdown("#### 🎯 Profils tactiques")
            tac = a["tactique"]
            c1, c2 = st.columns(2)
            with c1:
                if tac["dom"] and tac["dom"]["profil"] != "inconnu":
                    st.markdown(f"**{a['dom']}** — {tac['dom']['nom']}")
                    st.caption(tac["dom"]["description"])
                    st.markdown(f"Confiance du profil : {100*tac['dom']['confiance']:.0f} %")
                    if tac["dom"].get("moyennes"):
                        m = tac["dom"]["moyennes"]
                        st.markdown(f"Possession {m['possession']:.0f}% · Tirs {m['tirs']:.1f} · "
                                    f"Cadres {m['cadres']:.1f} · Corners {m['corners']:.1f} · "
                                    f"Fautes {m['fautes']:.1f}")
                else:
                    st.info(f"Pas assez de stats pour profiler {a['dom']}.")
            with c2:
                if tac["ext"] and tac["ext"]["profil"] != "inconnu":
                    st.markdown(f"**{a['ext']}** — {tac['ext']['nom']}")
                    st.caption(tac["ext"]["description"])
                    st.markdown(f"Confiance du profil : {100*tac['ext']['confiance']:.0f} %")
                    if tac["ext"].get("moyennes"):
                        m = tac["ext"]["moyennes"]
                        st.markdown(f"Possession {m['possession']:.0f}% · Tirs {m['tirs']:.1f} · "
                                    f"Cadres {m['cadres']:.1f} · Corners {m['corners']:.1f} · "
                                    f"Fautes {m['fautes']:.1f}")
                else:
                    st.info(f"Pas assez de stats pour profiler {a['ext']}.")

            if tac.get("compatibilite"):
                st.markdown(f'<div class="enc c"><b>Compatibilité tactique :</b> '
                            f'{tac["compatibilite"]["lecture"]} (score {100*tac["compatibilite"]["score"]:.0f}/100)</div>',
                            unsafe_allow_html=True)

        # Fatigue
        if a.get("fatigue"):
            st.markdown("#### 😴 Charge récente (fatigue)")
            st.markdown('<div class="enc">Score 0–100 calculé sur les 21 derniers jours, '
                        'avec décroissance exponentielle : un match d\'hier pèse plus qu\'un match '
                        'd\'il y a 15 jours. Au-delà de 55, la fatigue peut peser sur le match.</div>',
                        unsafe_allow_html=True)
            c1, c2 = st.columns(2)
            for col, equipe, label in [(c1, a["dom"], "Domicile"), (c2, a["ext"], "Extérieur")]:
                f = a["fatigue"].get("dom" if label == "Domicile" else "ext")
                with col:
                    if f:
                        col.metric(f"{equipe}", f"{f['score']:.0f}/100", help=f"Niveau : {f['niveau']}")
                        col.caption(f"{f['matchs_fenetre']} matchs sur 21 jours · {f['niveau']}")
                    else:
                        col.info(f"Pas de données de fatigue pour {equipe}.")

        # Trading
        if a.get("opportunites"):
            st.markdown("#### 💱 Signaux trading")
            st.markdown('<div class="enc a"><b>Attention.</b> Les signaux ci-dessous ne sont PAS '
                        'des recommandations de mise. Un signal BACK signifie que le modèle voit '
                        'plus de chances que la cote, un signal LAY l\'inverse. '
                        'Un désaccord peut venir du modèle qui ignore une information, '
                        'pas du marché qui se trompe.</div>', unsafe_allow_html=True)
            st.markdown(f'<div class="enc">{qf.phrase_trading(a["opportunites"])}</div>',
                        unsafe_allow_html=True)
            if a["opportunites"]:
                st.dataframe([{
                    "Issue": o["issue"],
                    "Prob. modèle": f"{100*o['prob_modele']:.1f} %",
                    "Prob. marché": f"{100*o['prob_marche']:.1f} %",
                    "Cote": f"{o['cote']:.2f}",
                    "Prob. implicite": f"{100*o['prob_implicite_cote']:.1f} %",
                    "Valeur": f"{100*o['valeur_vs_cote']:+.1f} pts",
                    "Signal": o["type"],
                    "Kelly": f"{100*o['kelly']:.2f} %",
                } for o in a["opportunites"]], use_container_width=True, hide_index=True)
                st.markdown('<div class="note"><b>Kelly</b> : fraction de bankroll que la formule '
                            'de Kelly (1956) recommande. C\'est une formule mathématique, '
                            'pas un conseil. Dans la pratique on en prend une fraction (souvent 1/4 ou 1/2) '
                            'pour se protéger des erreurs d\'estimation.</div>', unsafe_allow_html=True)

        # Signaux globaux
        if a.get("signaux_trading"):
            st.markdown("#### 📡 Synthèse des signaux")
            for s in a["signaux_trading"]:
                st.markdown(f"- {s}")