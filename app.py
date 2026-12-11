"""
QuantFoot — interface. Quatre onglets, du français, pas de jargon brut.

① Données    : charger une saison (Football-Data, API, ou démonstration)
② Matchs     : lire les mouvements de cotes, capturer avant le match
③ Backtest   : mesurer immédiatement sur une saison entière
④ Comprendre : chaque notion expliquée
"""
from datetime import date, datetime
import json

import streamlit as st

import quantfoot as qf

st.set_page_config(page_title="QuantFoot", page_icon="📡", layout="wide")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,700&family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@500&display=swap');
:root{--vert:#12563c;--vertL:#e6f2eb;--bleu:#1e40af;--bleuL:#e8eefb;
--ambre:#a16207;--ambreL:#fdf5e3;--rouge:#991b1b;--rougeL:#fdeaea;
--violet:#6b21a8;--violetL:#f4ebfb;--cyan:#0e7490;--cyanL:#e3f4f7;
--encre:#16211c;--discret:#6b7c73;--trait:#dfe6e1;--fond:#f7f9f7}
.stApp{background:var(--fond);color:var(--encre)}
#MainMenu,footer,header[data-testid="stHeader"]{visibility:hidden;height:0}
.block-container{padding-top:1.3rem;padding-bottom:4rem;max-width:1400px}
html,body,[class*="css"]{font-family:'Inter',system-ui,sans-serif}
::-webkit-scrollbar{width:12px;height:12px}
::-webkit-scrollbar-track{background:#eef2ef;border-radius:99px}
::-webkit-scrollbar-thumb{background:linear-gradient(180deg,#1a7a52,var(--vert));border-radius:99px;border:3px solid #eef2ef}
::-webkit-scrollbar-thumb:hover{background:linear-gradient(180deg,var(--cyan),var(--vert))}
.marque{font-family:'Fraunces',serif;font-weight:700;font-size:2.1rem;color:var(--vert);letter-spacing:-.02em}
.marque span{color:var(--bleu)}
.sous{color:var(--discret);font-size:.9rem;margin-bottom:1.1rem}
.enc{border-left:4px solid var(--bleu);background:var(--bleuL);border-radius:10px;
padding:13px 15px;font-size:.88rem;line-height:1.65;margin:.7rem 0}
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
table.qf{width:100%;border-collapse:collapse;font-size:.84rem;margin:.6rem 0}
table.qf th{text-align:left;padding:8px 11px;background:var(--vertL);color:var(--vert);
font-size:.62rem;text-transform:uppercase;letter-spacing:.07em;font-weight:800}
table.qf td{padding:7px 11px;border-top:1px solid var(--trait)}
table.qf td.n{text-align:right;font-family:'JetBrains Mono',monospace}
.bar{height:9px;background:#e8ede9;border-radius:99px;overflow:hidden;margin-top:3px}
.bar>i{display:block;height:100%;border-radius:99px}
.note{font-size:.78rem;color:var(--discret);line-height:1.55}
</style>
""", unsafe_allow_html=True)

# ── état ──
for k, v in {"matchs": None, "source": None, "bt": None, "tests": None,
             "captures": qf.charger_captures(), "futurs": None}.items():
    st.session_state.setdefault(k, v)

try:
    CLE = st.secrets["API_FOOTBALL_KEY"]
except Exception:
    CLE = ""

# ── panneau de réglages permanent ──
with st.sidebar:
    st.markdown('<div class="lat">Fusion modèle ↔ marché</div>', unsafe_allow_html=True)
    poids = st.slider("Poids du marché", 0, 100, 80, 5,
                      help="Le marché voit les compositions et les blessures. Ton modèle ne voit que les buts passés. Un poids élevé est la position honnête.") / 100
    methode = st.selectbox("Retrait de la marge", list(qf.METHODES),
                           format_func=lambda k: qf.METHODES[k].split("—")[0].strip())
    st.caption(qf.METHODES[methode])

    st.markdown('<div class="lat">Détection d\'information</div>', unsafe_allow_html=True)
    seuil_drift = st.slider("Mouvement significatif", 1.0, 20.0, 6.0, 0.5,
                            help="Variation logarithmique de probabilité au-delà de laquelle on considère qu'une information est arrivée.") / 100
    seuil_res = st.slider("Désaccord modèle-marché", 3, 30, 10, 1,
                          help="Écart en points au-delà duquel on considère que le marché détient une information absente du modèle.") / 100

    st.markdown('<div class="lat">Modèle de buts</div>', unsafe_allow_html=True)
    n_forme = st.slider("Matchs de forme", 4, 30, 12, 1)
    home_adv = st.slider("Avantage du terrain", 1.0, 1.5, 1.12, 0.01)
    prior_k = st.slider("Régularisation", 1, 20, 6, 1,
                        help="Nombre de pseudo-matchs de moyenne ajoutés à chaque équipe. Protège contre les petits échantillons.")
    incertitude = st.checkbox("Tenir compte de l'incertitude", True)

    st.markdown('<div class="lat">Actions</div>', unsafe_allow_html=True)
    if st.button("Vérifier le moteur", use_container_width=True):
        st.session_state.tests = qf.verifications()
    if st.button("Réinitialiser les réglages", use_container_width=True):
        st.session_state.bt = None
        st.rerun()
    caps = st.session_state.captures
    st.caption(f"{len(caps)} match(s) avec cotes capturées")
    if caps:
        st.download_button("Exporter les captures",
                           json.dumps(caps, indent=2, ensure_ascii=False),
                           f"captures-{date.today()}.json", "application/json",
                           use_container_width=True)

st.markdown('<div class="marque">Quant<span>Foot</span></div>', unsafe_allow_html=True)
st.markdown('<div class="sous">Le modèle lit les buts passés. Le marché lit aussi les compositions, '
            'les blessures et l\'argent informé. Le mouvement des cotes révèle ce que le modèle ignore.</div>',
            unsafe_allow_html=True)

if st.session_state.tests:
    T = st.session_state.tests
    ok = sum(1 for t in T if t["ok"])
    st.markdown(f'<div class="enc {"v" if ok==len(T) else "r"}"><b>{ok}/{len(T)} vérifications réussies.</b> '
                f'{"Le calcul est valide. Cela ne dit rien de sa capacité à prédire." if ok==len(T) else "Au moins une vérification échoue : ne pas utiliser pour décider."}</div>',
                unsafe_allow_html=True)
    with st.expander("Détail des vérifications"):
        st.dataframe(T, use_container_width=True, hide_index=True)

t1, t2, t3, t4 = st.tabs(["① Données", "② Matchs & mouvements", "③ Backtest", "④ Comprendre"])

# ══════════════ ① DONNÉES ══════════════
with t1:
    st.markdown("### Charger une saison")
    st.markdown('<div class="enc c"><b>Pourquoi Football-Data débloque tout.</b> '
                'API-Football ne conserve les cotes que quelques jours. Football-Data.co.uk '
                'fournit gratuitement des saisons entières avec scores, cotes d\'ouverture '
                'et cotes de clôture. Le backtest devient immédiat au lieu de demander des semaines.</div>',
                unsafe_allow_html=True)

    src = st.radio("Source", ["Football-Data (saison complète, avec cotes)",
                              "API-Football (saison, sans cotes)",
                              "API-Football (matchs du jour)"], horizontal=False)

    if src.startswith("Football-Data"):
        c1, c2 = st.columns(2)
        with c1:
            code = st.selectbox("Championnat", list(qf.LIGUES_FD),
                                format_func=lambda k: qf.LIGUES_FD[k])
        with c2:
            saison = st.text_input("Saison", "2425", help="2425 = saison 2024-2025. Ou 2024, converti automatiquement.")
        if st.button("Charger la saison", type="primary", use_container_width=True):
            with st.spinner("Téléchargement du CSV…"):
                try:
                    st.session_state.matchs = qf.charger_football_data(code, saison)
                    st.session_state.source = f"Football-Data · {qf.LIGUES_FD[code]} · {saison}"
                    st.session_state.bt = None
                    st.success(f"{len(st.session_state.matchs)} matchs chargés.")
                except qf.Erreur as e:
                    st.error(str(e))
    elif "saison" in src:
        c1, c2 = st.columns(2)
        with c1:
            lig = st.selectbox("Championnat", list(qf.LIGUES_API),
                               format_func=lambda k: qf.LIGUES_API[k])
        with c2:
            an = st.number_input("Saison", 2000, 2100, 2025)
        st.markdown('<div class="enc a">API-Football fournit les scores mais pas les cotes historiques. '
                    'Tu pourras entraîner et tester le modèle contre les résultats, '
                    'mais pas le comparer au marché.</div>', unsafe_allow_html=True)
        if st.button("Charger la saison", type="primary", use_container_width=True):
            if not CLE:
                st.error("Clé API-Football absente des secrets.")
            else:
                with st.spinner("Récupération…"):
                    try:
                        api = qf.ApiFootball(CLE)
                        fx = api.saison(lig, an)
                        st.session_state.matchs = qf.matchs_depuis_api(fx)
                        st.session_state.source = f"API-Football · {qf.LIGUES_API[lig]} · {an}"
                        st.session_state.bt = None
                        st.success(f"{len(st.session_state.matchs)} matchs terminés.")
                    except qf.Erreur as e:
                        st.error(str(e))
    else:
        d = st.date_input("Date", value=date.today())
        if st.button("Charger les matchs du jour", type="primary", use_container_width=True):
            if not CLE:
                st.error("Clé API-Football absente des secrets.")
            else:
                with st.spinner("Récupération…"):
                    try:
                        api = qf.ApiFootball(CLE)
                        st.session_state.futurs = api.jour(d.strftime("%Y-%m-%d"))
                        st.session_state["_api"] = api
                        st.success(f"{len(st.session_state.futurs)} matchs ce jour-là.")
                    except qf.Erreur as e:
                        st.error(str(e))

    if st.session_state.matchs:
        M = st.session_state.matchs
        nc = sum(1 for m in M if m.get("a_cloture"))
        st.markdown(f"**{st.session_state.source}**")
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Matchs", len(M))
        k2.metric("Avec cotes", sum(1 for m in M if m.get("ouv")))
        k3.metric("Avec clôture", nc)
        k4.metric("Période", f"{M[0]['date']} → {M[-1]['date']}")
        st.dataframe([{"Date": m["date"], "Domicile": m["dom"], "Extérieur": m["ext"],
                       "Score": f"{m['bd']}-{m['be']}",
                       "Ouverture": " / ".join(f"{m['ouv'][o]:.2f}" for o in qf.OUTCOMES) if m.get("ouv") else "—",
                       "Clôture": " / ".join(f"{m['clo'][o]:.2f}" for o in qf.OUTCOMES) if m.get("a_cloture") else "—"}
                      for m in M[-25:]], use_container_width=True, hide_index=True)
        if nc == 0:
            st.markdown('<div class="enc a"><b>Pas de cotes de clôture dans ce fichier.</b> '
                        'La comparaison au marché utilisera l\'ouverture comme substitut, '
                        'ce qui est plus favorable et donc moins probant.</div>', unsafe_allow_html=True)

# ══════════════ ② MATCHS ══════════════
with t2:
    st.markdown("### Lire le mouvement des cotes")
    st.markdown('<div class="enc"><b>Comment lire.</b> Une cote qui se raccourcit means que le marché '
                'se rapproche de cette issue. Le mouvement se mesure en logarithme de la probabilité '
                'démargée : il capture un changement relatif de conviction, '
                'indépendant du niveau de départ.</div>', unsafe_allow_html=True)

    if st.session_state.matchs:
        M = st.session_state.matchs
        # Modèle entraîné sur toute la saison pour la lecture descriptive.
        mod = qf.ModeleButs(prior_k, home_adv, n_forme, incertitude)
        for m in M:
            mod.ajouter(m["dom"], m["ext"], m["bd"], m["be"])
        rows = []
        for m in M[-60:]:
            if not m.get("ouv"):
                continue
            a = qf.analyser(mod, m["dom"], m["ext"], m["ouv"], m["clo"],
                            methode, poids, seuil_drift, seuil_res)
            if not a["modele"]:
                continue
            mv = a["mvt"]
            rows.append({
                "Date": m["date"], "Match": f"{m['dom']} — {m['ext']}",
                "Score": f"{m['bd']}-{m['be']}",
                "Mouvement max": f"{100*mv['max']:+.1f} %" if mv else "—",
                "Issue": mv["issue"] if mv else "—",
                "Signal": {"fort": "Information probable", "moyen": "Mouvement net",
                           "calme": "Marché calme", "aucun": "—"}[a["signal"]],
                "Désaccord": f"{100*a.get('max_residu',0):.1f} pts",
                "Favori fusion": a["favori"],
            })
        if rows:
            st.dataframe(rows, use_container_width=True, hide_index=True)
            st.caption("Lecture descriptive sur les matchs récents de la saison chargée. "
                       "Le modèle est ici entraîné sur toute la saison : ces chiffres ne sont "
                       "pas une évaluation honnête. Pour cela, onglet ③.")
        else:
            st.info("Aucun match avec cotes dans cette saison.")

    st.markdown("---")
    st.markdown("### Capturer les cotes avant un match à venir")
    st.markdown('<div class="enc a"><b>Pourquoi capturer.</b> L\'API ne garde les cotes que quelques jours. '
                'Si tu ne les enregistres pas avant le coup d\'envoi, ce match ne pourra jamais '
                'servir à mesurer quoi que ce soit.</div>', unsafe_allow_html=True)
    F = st.session_state.futurs or []
    if not F:
        st.info("Charge les matchs du jour dans l'onglet ① pour pouvoir capturer.")
    else:
        opts = {}
        for f in F:
            fx = f.get("fixture") or {}
            t = f.get("teams") or {}
            if fx.get("id"):
                opts[str(fx["id"])] = (f"{(t.get('home') or {}).get('name','?')} — "
                                       f"{(t.get('away') or {}).get('name','?')} "
                                       f"({str(fx.get('date',''))[11:16]})")
        if opts:
            sel = st.selectbox("Match", list(opts), format_func=lambda k: opts[k])
            c1, c2 = st.columns(2)
            with c1:
                if st.button("Capturer les cotes (ouverture)", type="primary", use_container_width=True):
                    api = st.session_state.get("_api") or qf.ApiFootball(CLE)
                    try:
                        c = qf.extraire_cotes(api.cotes(int(sel)))
                        if c:
                            f = next(x for x in F if str((x.get("fixture") or {}).get("id")) == sel)
                            t = f.get("teams") or {}
                            st.session_state.captures = qf.sauver_capture(
                                sel, (t.get("home") or {}).get("name"),
                                (t.get("away") or {}).get("name"), c, "ouverture")
                            st.success("Cotes enregistrées.")
                        else:
                            st.warning("Aucune cote 1N2 complète disponible pour ce match.")
                    except qf.Erreur as e:
                        st.error(str(e))
            with c2:
                if st.button("Capturer les cotes (clôture)", use_container_width=True):
                    api = st.session_state.get("_api") or qf.ApiFootball(CLE)
                    try:
                        c = qf.extraire_cotes(api.cotes(int(sel)))
                        if c:
                            f = next(x for x in F if str((x.get("fixture") or {}).get("id")) == sel)
                            t = f.get("teams") or {}
                            st.session_state.captures = qf.sauver_capture(
                                sel, (t.get("home") or {}).get("name"),
                                (t.get("away") or {}).get("name"), c, "cloture")
                            st.success("Cotes de clôture enregistrées.")
                        else:
                            st.warning("Aucune cote disponible.")
                    except qf.Erreur as e:
                        st.error(str(e))
            cap = st.session_state.captures.get(sel)
            if cap:
                st.markdown("**Captures pour ce match**")
                st.json(cap)
                if st.button("Supprimer cette capture"):
                    ancien = qf.supprimer_capture(sel)
                    st.session_state.captures = qf.charger_captures()
                    st.session_state["_undo"] = (sel, ancien)
                    st.rerun()
            if st.session_state.get("_undo"):
                fid, ancien = st.session_state["_undo"]
                if st.button("Annuler la suppression"):
                    qf.restaurer_capture(fid, ancien)
                    st.session_state.captures = qf.charger_captures()
                    st.session_state["_undo"] = None
                    st.rerun()

# ══════════════ ③ BACKTEST ══════════════
with t3:
    st.markdown("### Mesurer, sur une saison entière, immédiatement")
    st.markdown('<div class="enc p"><b>La règle unique.</b> Pour prédire un match, le modèle '
                'ne connaît que les matchs joués avant lui. Sinon il a déjà vu les réponses '
                'et le résultat est faux et flatteur.</div>', unsafe_allow_html=True)
    st.markdown('<div class="enc"><b>Quatre estimateurs, mêmes matchs.</b> Le modèle de buts seul. '
                'Le marché à l\'ouverture. Le marché à la clôture. La fusion. '
                'La clôture est l\'adversaire le plus fort : c\'est elle qui juge.</div>',
                unsafe_allow_html=True)

    if not st.session_state.matchs:
        st.info("Charge une saison dans l'onglet ①.")
    else:
        frac = st.slider("Part de la saison pour le réglage", 40, 80, 60, 5,
                         help="Le reste sert à l'évaluation, sans réajustement.") / 100
        if st.button("Lancer le backtest", type="primary", use_container_width=True):
            bar, txt = st.progress(0.0), st.empty()
            def prog(i, n):
                bar.progress(min(1.0, i / max(n, 1)))
                txt.text(f"{i} / {n} matchs")
            st.session_state.bt = qf.backtester(
                st.session_state.matchs, methode, poids, prior_k, home_adv,
                n_forme, incertitude, frac, prog)
            bar.empty(); txt.empty()

        B = st.session_state.bt
        if B and not B.get("ok"):
            st.error(B.get("motif"))
        elif B and B.get("ok"):
            st.markdown(f"**{B['n']} matchs évalués** · {B['date_debut']} → {B['date_fin']} · "
                        f"réglage sur {B['n_train']}, évaluation sur {B['n_test']}")
            if B["n_avec_cloture"] < B["n"] * 0.5:
                st.markdown('<div class="enc a"><b>Peu de cotes de clôture réelles.</b> '
                            'La comparaison utilise l\'ouverture comme substitut sur une partie '
                            'des matchs. Battre l\'ouverture est plus facile : le résultat '
                            'est donc optimiste.</div>', unsafe_allow_html=True)

            k = st.columns(5)
            k[0].metric("Modèle seul", f"{B['test']['M']:.4f}")
            k[1].metric("Ouverture", f"{B['test']['O']:.4f}")
            k[2].metric("Clôture", f"{B['test']['C']:.4f}")
            k[3].metric("Fusion", f"{B['test']['F']:.4f}")
            k[4].metric("Hasard", f"{B['baseline']:.4f}")
            st.caption("Erreur = log-loss. Plus bas = mieux. Battre le hasard est trivial et ne prouve rien.")

            def juge(p, lab):
                sig = p["significatif"]
                cls = "v" if sig else "r"
                txt = ("Écart négatif et supérieur à deux fois sa marge : <b>supériorité établie</b> sur cet échantillon."
                       if sig else "Écart non distinguable du bruit, ou défavorable. <b>Pas de supériorité démontrée.</b>")
                st.markdown(f'<div class="enc {cls}"><b>{lab}</b> — écart {p["diff"]:.5f} ± {p["se"]:.5f} '
                            f'sur {p["n"]} matchs. {txt}</div>', unsafe_allow_html=True)

            juge(B["vs_ouverture_modele"], "Modèle contre ouverture")
            juge(B["vs_cloture_modele"], "Modèle contre clôture — le vrai test")
            juge(B["vs_cloture_fusion"], "Fusion contre clôture")

            st.markdown("#### Closing Line Value — le critère qui converge vite")
            st.markdown('<div class="enc c"><b>CLV = ln(cote prise / cote clôture).</b> Positif, '
                        'tu as pris une cote meilleure que la clôture. Ce critère isole ton avantage '
                        'du hasard du résultat, donc sa variance est plus faible que celle du ROI : '
                        'il se prononce sur moins de matchs.</div>', unsafe_allow_html=True)
            C = B["clv_test"]
            kk = st.columns(4)
            kk[0].metric("CLV moyen", f"{C['moy']:+.5f}")
            kk[1].metric("Marge d'incertitude", f"{C['se']:.5f}")
            kk[2].metric("Paris évalués", C["n"])
            kk[3].metric("Taux de réussite", f"{100*B['taux_reussite']:.1f} %")
            st.markdown(f'<div class="enc {"v" if C["positif"] else "r"}">'
                        f'{"<b>CLV positif et significatif.</b> Les cotes prises sont meilleures que la clôture. C\'est un indice d\'avantage, sur cet échantillon." if C["positif"] else "<b>CLV non significatif.</b> Aucune preuve que les cotes prises battent la clôture."}</div>',
                        unsafe_allow_html=True)

            st.markdown("#### Calibration — le modèle dit-il vrai ?")
            cal = B["calibration"]
            if cal["lignes"]:
                st.caption(f"Écart global pondéré : {100*cal['ece']:.1f} points sur {cal['n_total']} observations. "
                           "Une tranche avec moins de 15 observations n'est pas interprétable.")
                st.dataframe([{"Tranche annoncée": l["tranche"], "Observations": l["n"],
                               "Annoncé": f"{100*l['predit']:.0f} %",
                               "Réellement observé": f"{100*l['observe']:.1f} %",
                               "Écart": f"{100*l['ecart']:+.1f} pts",
                               "Interprétable": "oui" if l["interpretable"] else "non"}
                              for l in cal["lignes"]], use_container_width=True, hide_index=True)

            with st.expander("Détail match par match"):
                st.dataframe([{"Date": x["date"], "Match": f"{x['dom']} — {x['ext']}",
                               "Score": x["score"], "Choix": x["choix"],
                               "Réussi": "oui" if x["gagne"] else "non",
                               "CLV": f"{x['clv']:+.4f}",
                               "Erreur modèle": f"{x['lM']:.3f}",
                               "Erreur clôture": f"{x['lC']:.3f}"}
                              for x in B["lignes"][-200:]], use_container_width=True, hide_index=True)
            st.download_button("Exporter le backtest",
                               json.dumps({k: v for k, v in B.items() if k != "lignes"}, indent=2),
                               f"backtest-{date.today()}.json", "application/json")

# ══════════════ ④ COMPRENDRE ══════════════
with t4:
    st.markdown("### Sept idées, dans l'ordre")

    st.markdown("#### 1 · Une cote contient une marge")
    st.markdown('<div class="enc">Trois cotes 2,00 / 3,50 / 4,00 donnent 50 % + 28,6 % + 25 % = '
                '<b>103,6 %</b>. Les 3,6 % en trop sont la commission du bookmaker. '
                'Avant toute comparaison il faut la retirer. La méthode choisie change le résultat, '
                'surtout pour les outsiders.</div>', unsafe_allow_html=True)
    demo = {"1": 2.00, "N": 3.50, "2": 4.00}
    st.dataframe([{"Méthode": qf.METHODES[m].split("—")[0].strip(),
                   "1": f"{100*qf.demarger(demo,m)['p']['1']:.2f} %",
                   "N": f"{100*qf.demarger(demo,m)['p']['N']:.2f} %",
                   "2": f"{100*qf.demarger(demo,m)['p']['2']:.2f} %",
                   "z (informés)": f"{qf.demarger(demo,m)['z']:.4f}"}
                  for m in qf.METHODES], use_container_width=True, hide_index=True)

    st.markdown("#### 2 · Le mouvement se mesure en logarithme")
    st.markdown('<div class="enc">Passer de 20 % à 25 % et de 40 % à 50 % sont tous deux « +5 points », '
                'mais le logarithme du rapport est identique : +0,223. C\'est la propriété voulue : '
                'le mouvement mesure un <b>changement relatif de conviction</b>, '
                'pas un écart de points qui dépendrait du niveau de départ.</div>', unsafe_allow_html=True)

    st.markdown("#### 3 · Ouverture et clôture ne sont pas le même adversaire")
    st.markdown('<div class="enc a">L\'ouverture est le modèle du bookmaker avant l\'argent informé. '
                'La clôture est ce même modèle <b>après</b> absorption de toute l\'information. '
                'Battre l\'ouverture est fréquent. Battre la clôture est rare. '
                'Se comparer à l\'ouverture, c\'est choisir un adversaire plus faible.</div>',
                unsafe_allow_html=True)

    st.markdown("#### 4 · Le marché est un capteur, pas une cible")
    st.markdown(f'<div class="enc p">Ton modèle voit les buts passés. Le marché voit les buts passés '
                f'<b>plus</b> les compositions, les blessures, l\'argent informé. C\'est un capteur '
                f'strictement plus riche. La fusion lui donne donc <b>{100*poids:.0f} %</b> du poids. '
                f'Descendre ce poids, c\'est prétendre en savoir plus que le marché.</div>',
                unsafe_allow_html=True)
    st.code("p_final ∝ p_marché^w × p_modèle^(1−w)   puis renormalisation", language="text")

    st.markdown("#### 5 · Le désaccord est un diagnostic, pas une occasion")
    st.markdown('<div class="enc r">Modèle 60 %, marché 45 %. Deux hypothèses : soit tu sais '
                'quelque chose que le marché ignore, soit le marché sait quelque chose que tu ignores. '
                'Pour un modèle nourri de buts passés, la seconde domine massivement. '
                '<b>L\'écart mesure ton ignorance, pas ton avantage.</b></div>', unsafe_allow_html=True)

    st.markdown("#### 6 · Le mouvement dit qu'il y a information, pas laquelle")
    st.markdown('<div class="enc a">Une variation de 8 % peut venir d\'une absence annoncée, '
                'd\'un flux d\'argent informé, d\'une météo dégradée ou d\'une correction de cotation. '
                '<b>Les cotes seules ne discriminent pas.</b> Pour nommer la cause il faut '
                'une source extérieure : compositions officielles, presse, communiqués.</div>',
                unsafe_allow_html=True)

    st.markdown("#### 7 · Tu ne peux pas devancer le mouvement")
    st.markdown('<div class="enc r">Le mouvement est <b>causé</b> par l\'information. Quand tu '
                'l\'observes, elle est déjà dans le prix. Il n\'y a pas de fenêtre où tu sais '
                'avant le marché. Ce signal sert à une seule chose : '
                '<b>savoir quand ne pas faire confiance à ton propre modèle</b>.</div>',
                unsafe_allow_html=True)

    st.markdown("---")
    st.markdown('<div class="enc"><b>Aucune mise n\'est calculée dans cette application.</b> '
                'Elle lit l\'information et mesure la qualité d\'un modèle. '
                'Elle ne recommande aucun pari.</div>', unsafe_allow_html=True)