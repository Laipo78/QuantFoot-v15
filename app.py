"""
QuantFoot v10.1 — interface.
CONTRAT : n'utilise QUE les clés documentées en tête de quantfoot.py.
① Aujourd'hui · ② Vérification · ③ Comprendre · ④ Trading & tactique (optionnel)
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
.match-card{background:#fff;border:1px solid var(--trait);border-radius:12px;padding:15px 18px;
margin-bottom:10px;box-shadow:0 2px 5px rgba(0,0,0,.03)}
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
.ch{padding:6px 10px;border-radius:8px;text-align:center;font-size:.85rem;font-weight:600;border:1px solid}
.ch.h{background:var(--vertL);border-color:#1c4a35;color:var(--vert)}
.ch.n{background:var(--ambreL);border-color:#4a3a10;color:var(--ambre)}
.ch.a{background:var(--bleuL);border-color:#1e3a5c;color:var(--bleu)}
.bar{height:8px;background:#eef2ef;border-radius:99px;overflow:hidden;margin-top:4px}
.bar>i{display:block;height:100%;border-radius:99px}
</style>
""", unsafe_allow_html=True)

for k in ("matchs", "source", "verif", "futurs", "tests", "analyses", "tactique_cache"):
    st.session_state.setdefault(k, None if k in ("matchs", "source", "verif", "futurs", "tests", "tactique_cache") else {})

try:
    CLE = st.secrets["API_FOOTBALL_KEY"]
except Exception:
    CLE = ""

with st.sidebar:
    st.markdown('<div class="lat">Module avancé</div>', unsafe_allow_html=True)
    module_avance = st.checkbox("🔬 Activer Trading + Tactique + Fatigue", False,
                                help="Ajoute un 4ᵉ onglet. La tactique se charge à la demande "
                                     "(~12 appels API par match sélectionné).")
    st.markdown('<div class="lat">Modèle de buts</div>', unsafe_allow_html=True)
    n_forme = st.slider("Matchs récents comptés", 4, 30, 12, 1)
    avantage = st.slider("Avantage du terrain", 1.0, 1.5, 1.12, 0.01)
    prudence = st.slider("Prudence (petites équipes)", 1, 20, 6, 1)
    doute = st.checkbox("Tenir compte du doute", True)
    st.markdown('<div class="lat">Marché</div>', unsafe_allow_html=True)
    poids = st.slider("Poids du marché", 0, 100, 80, 5) / 100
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

tabs = ["① Aujourd'hui", "② Vérification", "③ Comprendre"] + (["④ Trading & tactique"] if module_avance else [])
tab_objs = st.tabs(tabs)
tab1, tab2, tab3 = tab_objs[0], tab_objs[1], tab_objs[2]
tab4 = tab_objs[3] if module_avance else None

# ══════════════════════ ① ══════════════════════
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
                        st.session_state.analyses = {}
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
            cotes = None
            try:
                cotes = qf.extraire_cotes_1n2(api.cotes(fid))
            except qf.Erreur:
                pass
            analyses[fid] = qf.analyser_match(
                modele, (t.get("home") or {}).get("name", "?"), (t.get("away") or {}).get("name", "?"),
                ouverture=cotes, cloture=cotes, cotes_brutes=cotes,
                date_match=str(fx.get("date") or "")[:10],
                methode=methode, poids=poids, module_avance=module_avance)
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
        mv = a.get("mouvement")
        sig_label, sig_cls = ("", "")
        if mv:
            if mv["max"] >= 0.10:
                sig_label, sig_cls = "mouvement fort", "sig-fort"
            elif mv["max"] >= 0.06:
                sig_label, sig_cls = "mouvement net", "sig-net"
            else:
                sig_label, sig_cls = "marché calme", "sig-calme"

        st.markdown(f'<div class="match-card">'
                    f'<div style="font-size:1.05rem;font-weight:700">{hnom} — {anom}'
                    f'<span class="niveau-tag {niv_cls}">{niv_label}</span>'
                    f'{f"<span class=\"signal-tag {sig_cls}\">{sig_label}</span>" if sig_label else ""}</div>'
                    f'<div style="color:var(--discret);font-size:.8rem;margin:3px 0 8px">'
                    f'{heure} · {lg.get("country", "")} · {lg.get("name", "")}</div></div>',
                    unsafe_allow_html=True)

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
            if a.get("marche"):
                mk = a["marche"]
                st.markdown(f"**Marché** (commission retirée) : {100*mk['p']['1']:.0f} / "
                            f"{100*mk['p']['N']:.0f} / {100*mk['p']['2']:.0f} % · "
                            f"commission {100*mk['commission']:.1f} %")
            if a.get("cotes_brutes"):
                c = a["cotes_brutes"]
                st.markdown(f"**Cotes brutes** : {c['1']} / {c['N']} / {c['2']}")
            if module_avance and a.get("fatigue"):
                fd, fe = a["fatigue"]["dom"], a["fatigue"]["ext"]
                st.markdown(f"**Fatigue** — {hnom} : {fd['score']:.0f}/100 ({fd['niveau']}) · "
                            f"{anom} : {fe['score']:.0f}/100 ({fe['niveau']})")

# ══════════════════════ ② ══════════════════════
with tab2:
    st.markdown("### Le modèle a-t-il déjà fait ses preuves ?")
    st.markdown('<div class="enc p"><b>La règle unique.</b> Pour prédire un match, le modèle ne connaît '
                'que les matchs joués avant lui. Sinon il a déjà vu les réponses et le résultat serait '
                'faux et flatteur.</div>', unsafe_allow_html=True)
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
                st.session_state.verif = None
            except qf.Erreur as e:
                st.error(str(e))
                st.stop()

    if st.session_state.matchs:
        M = st.session_state.matchs
        st.markdown(f"**{st.session_state.source}** — {len(M)} matchs chargés.")
        part = st.slider("Part pour réglage", 40, 80, 60, 5) / 100
        if st.button("Lancer la vérification", type="primary", use_container_width=True):
            bar, txt = st.progress(0.0), st.empty()
            st.session_state.verif = qf.verifier_sur_saison(
                M, methode, poids, prudence, avantage, n_forme, doute, part,
                progression=lambda i, n: (bar.progress(min(1.0, i / n)), txt.text(f"{i} / {n} matchs")))
            bar.empty(); txt.empty()

        V = st.session_state.verif
        if V and not V.get("ok"):
            st.error(V.get("phrase"))
        elif V and V.get("ok"):
            st.markdown(f'<div class="enc {"v" if V["fusion_vs_cloture"]["etabli"] and V["qualite_cotes"]["positif"] else "r"}"><b>{V["phrase"]}</b></div>', unsafe_allow_html=True)
            st.markdown(f"**{V['n']} matchs** · {V['debut']} → {V['fin']} · réglage {V['n_reglage']}, test {V['n_test']}")
            if V["n_avec_cloture"] < V["n"] * 0.5:
                st.markdown('<div class="enc a"><b>Peu de cotes de clôture réelles.</b> La comparaison utilise '
                            'l\'ouverture comme substitut sur une partie des matchs : résultat optimiste.</div>',
                            unsafe_allow_html=True)
            k = st.columns(5)
            k[0].metric("Modèle seul", f"{V['test']['modele']:.3f}")
            k[1].metric("Ouverture", f"{V['test']['ouverture']:.3f}")
            k[2].metric("Clôture", f"{V['test']['cloture']:.3f}")
            k[3].metric("Combinaison", f"{V['test']['fusion']:.3f}")
            k[4].metric("Hasard", f"{V['hasard']:.3f}")
            st.caption("Erreur = log-loss. Plus bas = mieux. Battre le hasard est trivial et ne prouve rien.")

            def juge(p, lab):
                cls = "v" if p["etabli"] else "r"
                t = ("négatif et supérieur à deux fois sa marge : supériorité établie sur cet échantillon"
                     if p["etabli"] else "non distinguable du bruit, ou défavorable")
                st.markdown(f'<div class="enc {cls}"><b>{lab}</b> — écart {p["diff"]:.5f} ± {p["se"]:.5f} '
                            f'sur {p["n"]} matchs, soit {t}.</div>', unsafe_allow_html=True)

            juge(V["modele_vs_ouverture"], "Modèle contre ouverture")
            juge(V["modele_vs_cloture"], "Modèle contre clôture — le vrai test")
            juge(V["fusion_vs_cloture"], "Combinaison contre clôture")

            qc = V["qualite_cotes"]
            st.markdown(f'<div class="enc {"v" if qc["positif"] else "r"}"><b>Qualité des cotes prises</b> — '
                        f'écart moyen {qc["moyenne"]:+.4f} ± {qc["se"]:.4f} sur {qc["n"]} paris. '
                        f'{"Positif et mesurable." if qc["positif"] else "Non démontrable."}</div>',
                        unsafe_allow_html=True)
            st.markdown(f'<div class="enc">{qf.phrase_calibration(V["calibration"], V["ecart_calibration"])}</div>',
                        unsafe_allow_html=True)
            st.dataframe([{
                "Annoncé": c["tranche"], "Matchs": c["n"],
                "Annoncé moyen": f"{100*c['annonce']:.0f} %",
                "Observé": f"{100*c['observe']:.0f} %",
                "Écart": f"{100*c['ecart']:+.0f} pts",
                "Fiable": "oui" if c["fiable"] else "non",
            } for c in V["calibration"]], use_container_width=True, hide_index=True)
            with st.expander("Détail match par match (200 derniers)"):
                st.dataframe([{
                    "Date": x["date"], "Match": f"{x['dom']} — {x['ext']}", "Score": x["score"],
                    "Choix": x["choix"], "Réussi": "oui" if x["gagne"] else "non",
                    "Qualité cote": f"{x['qc']:+.4f}",
                    "Erreur modèle": f"{x['e_modele']:.3f}", "Erreur clôture": f"{x['e_cloture']:.3f}",
                } for x in V["lignes"][-200:]], use_container_width=True, hide_index=True)

# ══════════════════════ ③ ══════════════════════
with tab3:
    st.markdown("### Sept idées, dans l'ordre")
    for cls, txt in [
        ("", "<b>1 · Une cote contient une commission.</b> 2,00 / 3,50 / 4,00 donnent 50 + 28,6 + 25 = <b>103,6 %</b>. Les 3,6 % en trop sont la part du bookmaker. Il faut la retirer avant toute comparaison."),
        ("", "<b>2 · Le mouvement se mesure en proportion.</b> De 20 % à 25 % et de 40 % à 50 % font tous deux « +5 points », mais le logarithme du rapport les rend comparables : c'est un changement relatif de conviction."),
        ("a", "<b>3 · Ouverture et clôture ne sont pas le même adversaire.</b> L'ouverture précède l'argent informé, la clôture l'absorbe. Battre l'ouverture est fréquent ; battre la clôture est rare."),
        ("p", f"<b>4 · Le marché est un capteur, pas une cible.</b> Il voit les compositions, les blessures, l'argent informé. La combinaison lui donne <b>{100*poids:.0f} %</b> du poids."),
        ("r", "<b>5 · Le désaccord est un diagnostic, pas une occasion.</b> Modèle 60 %, marché 45 % : le marché sait probablement quelque chose que ton modèle ignore. L'écart mesure ton ignorance, pas ton avantage."),
        ("a", "<b>6 · Le mouvement dit qu'il y a information, pas laquelle.</b> Absence, argent informé, météo, correction de cotation : les cotes seules ne discriminent pas."),
        ("r", "<b>7 · Tu ne peux pas devancer le mouvement.</b> Quand tu l'observes, l'information est déjà dans le prix. Ce signal sert à savoir quand ne pas faire confiance à ton modèle."),
        ("", "<b>Aucune mise n'est calculée ici.</b> L'application lit l'information et mesure la qualité d'un modèle. Elle ne recommande aucun pari."),
    ]:
        st.markdown(f'<div class="enc {cls}">{txt}</div>', unsafe_allow_html=True)

# ══════════════════════ ④ ══════════════════════
if tab4 is not None:
    with tab4:
        st.markdown("### Module avancé — Trading, tactique, fatigue")
        st.markdown('<div class="enc p"><b>Optionnel.</b> La fatigue est calculée dès l\'analyse de l\'onglet ①. '
                    'La tactique se charge à la demande (~12 appels API) pour le match sélectionné. '
                    'Le trading identifie des signaux, jamais des recommandations.</div>', unsafe_allow_html=True)
        analyses = st.session_state.analyses or {}
        opts = {str(fid): f"{a['dom']} — {a['ext']}" for fid, a in analyses.items() if a.get("modele")}
        if not opts:
            st.info("Analyse d'abord des matchs dans l'onglet ①.")
            st.stop()
        sel = st.selectbox("Match", list(opts), format_func=lambda k: opts[k])
        a = analyses[int(sel)]

        st.markdown("#### 😴 Fatigue (calculée sur l'historique chargé)")
        if a.get("fatigue"):
            c1, c2 = st.columns(2)
            c1.metric(a["dom"], f"{a['fatigue']['dom']['score']:.0f}/100",
                      help=f"{a['fatigue']['dom']['matchs_fenetre']} matchs sur 21 jours")
            c1.caption(a["fatigue"]["dom"]["niveau"])
            c2.metric(a["ext"], f"{a['fatigue']['ext']['score']:.0f}/100",
                      help=f"{a['fatigue']['ext']['matchs_fenetre']} matchs sur 21 jours")
            c2.caption(a["fatigue"]["ext"]["niveau"])
        else:
            st.caption("Fatigue non calculée : relance l'analyse de l'onglet ① avec le module activé.")

        st.markdown("#### 🎯 Profils tactiques")
        tc = (st.session_state.tactique_cache or {}).get(int(sel))
        if st.button("Charger les stats tactiques (~12 appels API)"):
            api = st.session_state.get("_api") or qf.ApiFootball(CLE)
            with st.spinner("Chargement des stats des derniers matchs…"):
                try:
                    tc = qf.charger_tactique_pour_match(api, int(sel), a.get("dom_id"), a.get("ext_id"))
                    st.session_state.tactique_cache = {**(st.session_state.tactique_cache or {}), int(sel): tc}
                except qf.Erreur as e:
                    st.error(str(e))
        if tc:
            c1, c2 = st.columns(2)
            for col, cle, nom in [(c1, "dom", a["dom"]), (c2, "ext", a["ext"])]:
                t = tc[cle]
                with col:
                    if t["profil"] != "inconnu":
                        st.markdown(f"**{nom}** — {t['nom']}")
                        st.caption(t["description"])
                        m = t["moyennes"]
                        st.markdown(f"Possession {m['possession']:.0f} % · tirs {m['tirs']:.1f} · "
                                    f"cadres {m['cadres']:.1f} · corners {m['corners']:.1f} · "
                                    f"fautes {m['fautes']:.1f}")
                        st.caption(f"Confiance du profil : {100*t['confiance']:.0f} %")
                    else:
                        st.info(f"Pas assez de stats pour {nom} ({t['detail']}).")
            if tc.get("compatibilite"):
                st.markdown(f'<div class="enc c"><b>Compatibilité :</b> {tc["compatibilite"]["lecture"]} '
                            f'(score {100*tc["compatibilite"]["score"]:.0f}/100)</div>', unsafe_allow_html=True)
        else:
            st.caption("Pas encore chargé pour ce match.")

        st.markdown("#### 💱 Signaux trading")
        if a.get("opportunites"):
            st.markdown(f'<div class="enc a">{qf.phrase_trading(a["opportunites"])}</div>', unsafe_allow_html=True)
            st.dataframe([{
                "Issue": o["issue"],
                "Modèle": f"{100*o['prob_modele']:.1f} %",
                "Marché": f"{100*o['prob_marche']:.1f} %",
                "Cote": f"{o['cote']:.2f}",
                "Implicite": f"{100*o['prob_implicite_cote']:.1f} %",
                "Valeur": f"{100*o['valeur_vs_cote']:+.1f} pts",
                "Signal": o["type"],
                "Kelly": f"{100*o['kelly']:.2f} %",
            } for o in a["opportunites"]], use_container_width=True, hide_index=True)
            st.markdown('<div class="enc r"><b>Kelly</b> est une formule mathématique, pas un conseil. '
                        'En pratique on n\'en utilise qu\'une fraction pour se protéger des erreurs '
                        'd\'estimation. Ici elle est affichée à titre pédagogique.</div>', unsafe_allow_html=True)
        else:
            st.markdown('<div class="enc">Aucun signal : modèle et marché sont alignés sur ce match.</div>',
                        unsafe_allow_html=True)
        if a.get("signaux_trading"):
            for s in a["signaux_trading"]:
                st.markdown(f"- {s}")