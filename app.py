"""
QuantFoot — interface Streamlit.

Trois onglets :
  ① Matchs du jour  : charge tout, affiche les pronostics
  ② Analyser        : détail complet d'un match (forces, cotes, blessures, prédiction API)
  ③ Vérifier        : backtest sur une saison passée

Tout est en français. Les termes techniques sont traduits.
"""
from datetime import date, datetime
import streamlit as st

import quantfoot as qf

st.set_page_config(page_title="QuantFoot", page_icon="⚽", layout="wide")

# ── Styles ──
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,700&family=Inter:wght@400;500;600;700;800&display=swap');
:root{--vert:#12563c;--vertL:#e6f2eb;--bleu:#1e40af;--bleuL:#e8eefb;
--ambre:#a16207;--ambreL:#fdf5e3;--rouge:#991b1b;--rougeL:#fdeaea;
--encre:#16211c;--discret:#6b7c73;--trait:#dfe6e1;--fond:#f7f9f7}
.stApp{background:var(--fond);color:var(--encre)}
#MainMenu,footer,header[data-testid="stHeader"]{visibility:hidden;height:0}
.block-container{padding-top:1.3rem;padding-bottom:3rem;max-width:1400px}
html,body,[class*="css"]{font-family:'Inter',system-ui,sans-serif}
.marque{font-family:'Fraunces',serif;font-weight:700;font-size:2.1rem;color:var(--vert);letter-spacing:-.02em}
.marque span{color:var(--bleu)}
.sous{color:var(--discret);font-size:.9rem;margin:-4px 0 1rem}
.enc{border-left:4px solid var(--bleu);background:var(--bleuL);border-radius:10px;
padding:12px 14px;font-size:.88rem;line-height:1.6;margin:.6rem 0}
.enc.v{border-color:var(--vert);background:var(--vertL)}
.enc.a{border-color:var(--ambre);background:var(--ambreL)}
.enc.r{border-color:var(--rouge);background:var(--rougeL)}
.enc b{color:var(--encre)}
div[data-testid="stSidebar"]{background:#fff;border-right:1px solid var(--trait)}
.stButton>button{border-radius:10px;font-weight:650;border:1px solid var(--trait);background:#fff}
.stButton>button:hover{border-color:var(--vert);color:var(--vert);background:var(--vertL)}
.stButton>button[kind="primary"]{background:var(--vert);border-color:var(--vert);color:#fff}
.match-card{background:#fff;border:1px solid var(--trait);border-radius:12px;
padding:16px;margin-bottom:12px;box-shadow:0 2px 6px rgba(0,0,0,.04)}
.match-card:hover{border-color:var(--vert);transform:translateY(-1px);transition:all .15s}
.match-titre{font-size:1.1rem;font-weight:700;margin-bottom:4px}
.match-meta{font-size:.8rem;color:var(--discret);margin-bottom:10px}
.chances{display:flex;gap:6px;margin-top:8px}
.chance{flex:1;padding:6px 10px;border-radius:8px;text-align:center;
font-size:.85rem;font-weight:600;border:1px solid var(--trait)}
.chance.dom{background:var(--vertL);color:var(--vert)}
.chance.nul{background:var(--ambreL);color:var(--ambre)}
.chance.ext{background:var(--bleuL);color:var(--bleu)}
.bar{height:9px;background:#eef2ef;border-radius:99px;overflow:hidden;margin-top:3px}
.bar>i{display:block;height:100%;border-radius:99px}
.niveau{display:inline-block;padding:3px 9px;border-radius:99px;font-size:10px;
font-weight:800;text-transform:uppercase;letter-spacing:.05em;margin-left:6px}
.niveau.flagrant{background:var(--vertL);color:var(--vert);border:1px solid #1c4a35}
.niveau.net{background:var(--bleuL);color:var(--bleu);border:1px solid #1e3a5c}
.niveau.leger{background:var(--ambreL);color:var(--ambre);border:1px solid #4a3a12}
.niveau.equilibre{background:#f1f3f1;color:var(--discret);border:1px solid var(--trait)}
.niveau.inconnu{background:#eee;color:#888;border:1px solid #ccc}
</style>
""", unsafe_allow_html=True)

# ── État ──
for k, v in {"matchs": None, "analyses": {}, "verif": None}.items():
    st.session_state.setdefault(k, v)

try:
    CLE = st.secrets["API_FOOTBALL_KEY"]
except Exception:
    CLE = ""

# ── Sidebar ──
with st.sidebar:
    st.markdown("### ⚙️ Réglages")
    st.markdown("**Modèle de buts**")
    n_forme = st.slider("Matchs récents comptés", 4, 30, 12, 1,
                        help="Combien de matchs compter pour estimer la forme.")
    home_adv = st.slider("Avantage du terrain", 1.0, 1.5, 1.12, 0.01,
                         help="Multiplicateur pour l'équipe à domicile.")
    prudence = st.slider("Prudence petites équipes", 1, 20, 6, 1,
                         help="Force la moyenne vers la moyenne du championnat quand peu de matchs.")
    doute = st.checkbox("Tenir compte du doute", True,
                        help="Élargit l'éventail des scores quand l'historique est court.")

    st.markdown("**Marché**")
    methode = st.selectbox("Retrait de la marge", ["shin", "proportionnelle", "egale"],
                           format_func=lambda x: {"shin": "Shin (recommandé)",
                                                  "proportionnelle": "Proportionnelle",
                                                  "egale": "Égale"}[x])
    poids = st.slider("Poids du marché dans la fusion", 0, 100, 80, 5,
                      help="Le marché voit les compositions et les absents. Lui donner beaucoup de poids est honnête.") / 100

    if not CLE:
        st.error("⚠️ Clé API-Football absente. Ajoute-la dans les secrets Streamlit sous `API_FOOTBALL_KEY`.")

st.markdown('<div class="marque">Quant<span>Foot</span></div>', unsafe_allow_html=True)
st.markdown('<div class="sous">Qui va gagner, et pourquoi. Analyse pédagogique, pas outil de pari.</div>',
            unsafe_allow_html=True)

# ── Onglets ──
tab1, tab2, tab3 = st.tabs(["① Matchs du jour", "② Analyser un match", "③ Vérifier le modèle"])

# ══════════════ ONGLET 1 : MATCHS DU JOUR ══════════════
with tab1:
    st.markdown("### Les matchs du jour")
    c1, c2 = st.columns([2, 1])
    with c1:
        jour = st.date_input("Date", value=date.today())
    with c2:
        st.write("")
        st.write("")
        charger = st.button("Charger les matchs", type="primary", use_container_width=True)

    if charger:
        if not CLE:
            st.error("Clé API-Football requise.")
        else:
            with st.spinner("Récupération de tous les matchs du jour…"):
                try:
                    api = qf.ApiFootball(CLE)
                    fx = api.matchs_du_jour(jour.strftime("%Y-%m-%d"))
                    st.session_state.matchs = fx
                    st.session_state.analyses = {}
                    st.success(f"{len(fx)} matchs trouvés.")
                except qf.Erreur as e:
                    st.error(str(e))

    matchs = st.session_state.matchs
    if not matchs:
        st.info("Charge les matchs pour commencer.")
        st.stop()

    # ── Filtres ──
    pays_liste = sorted({(x.get("league") or {}).get("country", "?") for x in matchs})
    f1, f2, f3 = st.columns(3)
    with f1:
        fp = st.selectbox("Pays", ["Tous"] + pays_liste)
    with f2:
        comps = sorted({(x.get("league") or {}).get("name", "?") for x in matchs
                        if fp == "Tous" or (x.get("league") or {}).get("country") == fp})
        fc = st.selectbox("Compétition", ["Toutes"] + comps)
    with f3:
        filtre = st.selectbox("Afficher", ["Tous les matchs", "Seulement les déséquilibrés",
                                           "Seulement avec cotes"])

    # Filtrer
    filtres = matchs
    if fp != "Tous":
        filtres = [m for m in filtres if (m.get("league") or {}).get("country") == fp]
    if fc != "Toutes":
        filtres = [m for m in filtres if (m.get("league") or {}).get("name") == fc]

    # Analyser
    st.markdown(f"**{len(filtres)} matchs** dans la sélection")
    if st.button(f"Analyser les {len(filtres)} matchs", use_container_width=True):
        api = qf.ApiFootball(CLE)
        modele = qf.ModeleButs(prudence, home_adv, n_forme, doute)
        # Charger l'historique pour entraîner le modèle
        ligues_vues = set()
        for m in filtres[:50]:  # limiter les appels
            lg = m.get("league") or {}
            if lg.get("id") and lg.get("season"):
                k = (lg["id"], lg["season"])
                if k not in ligues_vues:
                    ligues_vues.add(k)
                    try:
                        hist = api.matchs_saison(lg["id"], lg["season"])
                        for mx in qf.matchs_termines(hist):
                            modele.enregistrer(mx["dom"], mx["ext"], mx["bd"], mx["be"])
                    except qf.Erreur:
                        pass

        bar = st.progress(0)
        analyses = {}
        for i, m in enumerate(filtres):
            try:
                analyses[m["fixture"]["id"]] = qf.analyser_match(api, modele, m, methode)
            except Exception as e:
                pass
            bar.progress((i + 1) / len(filtres))
        st.session_state.analyses = analyses
        st.success(f"{len(analyses)} matchs analysés.")

    analyses = st.session_state.analyses
    if not analyses:
        st.info("Lance l'analyse pour voir les pronostics.")
        st.stop()

    # ── Affichage ──
    if filtre == "Seulement les déséquilibrés":
        a_aff = {k: v for k, v in analyses.items() if v["niveau_ecart"] in ("flagrant", "net")}
    elif filtre == "Seulement avec cotes":
        a_aff = {k: v for k, v in analyses.items() if v["cotes_brutes"]}
    else:
        a_aff = analyses

    if not a_aff:
        st.info("Aucun match ne correspond à ce filtre.")
    else:
        for fid, a in a_aff.items():
            P = a["modele"]
            m = a["marche"]

            # Niveau d'écart
            niv = a["niveau_ecart"]
            niv_label = {"flagrant": "déséquilibré", "net": "avantage net",
                        "leger": "léger avantage", "equilibre": "équilibré",
                        "inconnu": "—"}.get(niv, "—")
            niv_class = {"flagrant": "flagrant", "net": "net",
                         "leger": "leger", "equilibre": "equilibre",
                         "inconnu": "inconnu"}.get(niv, "inconnu")

            with st.container():
                st.markdown(f'<div class="match-card">'
                            f'<div class="match-titre">{a["dom"]} — {a["ext"]} '
                            f'<span class="niveau {niv_class}">{niv_label}</span></div>'
                            f'<div class="match-meta">{a["heure"]} · {a["ligue"]} ({a["pays"]})</div>'
                            f'</div>', unsafe_allow_html=True)

                if P:
                    c1, c2, c3 = st.columns(3)
                    with c1:
                        st.markdown(f'<div class="chance dom"><b>{a["dom"]}</b>'
                                    f'<div class="bar"><i style="width:{100*P["chances"]["1"]:.0f}%;background:var(--vert)"></i></div>'
                                    f'<div>{100*P["chances"]["1"]:.0f} %</div></div>', unsafe_allow_html=True)
                    with c2:
                        st.markdown(f'<div class="chance nul"><b>Nul</b>'
                                    f'<div class="bar"><i style="width:{100*P["chances"]["N"]:.0f}%;background:var(--ambre)"></i></div>'
                                    f'<div>{100*P["chances"]["N"]:.0f} %</div></div>', unsafe_allow_html=True)
                    with c3:
                        st.markdown(f'<div class="chance ext"><b>{a["ext"]}</b>'
                                    f'<div class="bar"><i style="width:{100*P["chances"]["2"]:.0f}%;background:var(--bleu)"></i></div>'
                                    f'<div>{100*P["chances"]["2"]:.0f} %</div></div>', unsafe_allow_html=True)

                    c1, c2, c3 = st.columns(3)
                    c1.metric("Buts attendus", f"{P['buts_dom']:.1f} – {P['buts_ext']:.1f}")
                    c2.metric("Plus de 2,5 buts", f"{100*P['plus_2_5']:.0f} %")
                    c3.metric("Écart de niveau", f"{abs(P['ecart']):.1f} but")
                else:
                    st.warning("Pas assez d'historique pour calculer un pronostic.")

                if m:
                    st.markdown(f"**Marché :** {m['p']['1']*100:.0f} % / {m['p']['N']*100:.0f} % / "
                                f"{m['p']['2']*100:.0f} % (commission {100*m['commission']:.1f} %)")

                st.markdown(f"💡 *{a['explication']}*")

                if st.button(f"Voir le détail complet →", key=f"det_{fid}"):
                    st.session_state["detail_fid"] = fid
                    st.experimental_set_query_params(tab="2")

# ══════════════ ONGLET 2 : ANALYSER EN DÉTAIL ══════════════
with tab2:
    st.markdown("### Analyse complète d'un match")

    analyses = st.session_state.analyses
    if not analyses:
        st.info("Analyse d'abord des matchs dans l'onglet ①.")
        st.stop()

    opts = {str(k): f"{v['dom']} — {v['ext']} ({v['heure']})" for k, v in analyses.items()}
    sel = st.selectbox("Choisir un match", list(opts), format_func=lambda k: opts[k],
                       index=0 if not st.session_state.get("detail_fid")
                       else list(opts).index(str(st.session_state["detail_fid"]))
                             if str(st.session_state["detail_fid"]) in opts else 0)
    if st.session_state.get("detail_fid"):
        st.session_state.pop("detail_fid", None)

    a = analyses[int(sel)]
    P = a["modele"]

    st.markdown(f"## {a['dom']} — {a['ext']}")
    st.markdown(f"*{a['heure']} · {a['ligue']} ({a['pays']}) · {a['date']}*")

    if P:
        st.markdown("### Pronostic du modèle")
        c1, c2, c3 = st.columns(3)
        c1.metric(f"{a['dom']} gagne", f"{100*P['chances']['1']:.1f} %")
        c2.metric("Match nul", f"{100*P['chances']['N']:.1f} %")
        c3.metric(f"{a['ext']} gagne", f"{100*P['chances']['2']:.1f} %")

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Buts attendus dom.", f"{P['buts_dom']:.2f}")
        c2.metric("Buts attendus ext.", f"{P['buts_ext']:.2f}")
        c3.metric("Écart", f"{P['ecart']:+.2f}")
        c4.metric("Plus de 2,5 buts", f"{100*P['plus_2_5']:.0f} %")

        # Forces
        fh, fe = P["force_dom"], P["force_ext"]
        st.markdown("#### Forces estimées")
        c1, c2 = st.columns(2)
        with c1:
            st.markdown(f"**{a['dom']}** ({fh.matchs} matchs)")
            st.metric("Attaque", f"{fh.attaque:.2f}", help="Buts marqués par match (régularisé)")
            st.metric("Défense", f"{fh.defense:.2f}", help="Buts encaissés par match (régularisé)")
            st.markdown(f"Forme récente : {' '.join(fh.forme)}")
        with c2:
            st.markdown(f"**{a['ext']}** ({fe.matchs} matchs)")
            st.metric("Attaque", f"{fe.attaque:.2f}")
            st.metric("Défense", f"{fe.defense:.2f}")
            st.markdown(f"Forme récente : {' '.join(fe.forme)}")

    # Cotes du marché
    if a["marche"]:
        st.markdown("### Lecture du marché")
        m = a["marche"]
        st.markdown(f"**Cotes brutes** : {a['cotes_brutes']['1']} / "
                    f"{a['cotes_brutes']['N']} / {a['cotes_brutes']['2']}")
        st.markdown(f"**Probabilités démargées** ({m['methode']}) : "
                    f"{100*m['p']['1']:.0f} % / {100*m['p']['N']:.0f} % / {100*m['p']['2']:.0f} %")
        st.markdown(f"Commission du bookmaker : **{100*m['commission']:.2f} %**")

        if P:
            st.markdown("#### Modèle vs Marché")
            c1, c2 = st.columns(2)
            with c1:
                st.markdown("**Modèle**")
                for o in qf.ISSUES:
                    st.markdown(f"{o} : {100*P['chances'][o]:.1f} %")
            with c2:
                st.markdown("**Marché**")
                for o in qf.ISSUES:
                    st.markdown(f"{o} : {100*m['p'][o]:.1f} %")
            for o in qf.ISSUES:
                ec = P['chances'][o] - m['p'][o]
                st.markdown(f"Écart sur {o} : **{100*ec:+.1f} points**")

    # Prédiction API-Football
    if a["prediction_api"]:
        st.markdown("### Prédiction API-Football (officielle)")
        pa = a["prediction_api"].get("predictions", {})
        st.json(pa)

    # Blessures
    bl = a.get("blessures", {})
    if bl["dom"] or bl["ext"]:
        st.markdown("### Absents déclarés")
        c1, c2 = st.columns(2)
        with c1:
            st.markdown(f"**{a['dom']}**")
            if bl["dom"]:
                for j in bl["dom"]:
                    st.markdown(f"- {j['joueur']} — {j['raison']}")
            else:
                st.markdown("Aucun absent déclaré.")
        with c2:
            st.markdown(f"**{a['ext']}**")
            if bl["ext"]:
                for j in bl["ext"]:
                    st.markdown(f"- {j['joueur']} — {j['raison']}")
            else:
                st.markdown("Aucun absent déclaré.")

    # Stats saison
    sd, se = a.get("stats_dom"), a.get("stats_ext")
    if sd or se:
        st.markdown("### Statistiques de la saison")
        c1, c2 = st.columns(2)
        with c1:
            st.markdown(f"**{a['dom']}**")
            if sd:
                st.markdown(f"Matchs : {sd['matchs_joues']} · V/N/D : "
                            f"{sd['victoires']}/{sd['nuls']}/{sd['defaites']}")
                st.markdown(f"Buts/match : {sd['buts_moy']:.2f} · Encaissés/match : {sd['buts_pris_moy']:.2f}")
                st.markdown(f"Forme (10 derniers) : `{sd['forme']}`")
                st.markdown(f"Clean sheets : {sd['clean_sheets']} · Sans marquer : {sd['sans_marquer']}")
        with c2:
            st.markdown(f"**{a['ext']}**")
            if se:
                st.markdown(f"Matchs : {se['matchs_joues']} · V/N/D : "
                            f"{se['victoires']}/{se['nuls']}/{se['defaites']}")
                st.markdown(f"Buts/match : {se['buts_moy']:.2f} · Encaissés/match : {se['buts_pris_moy']:.2f}")
                st.markdown(f"Forme (10 derniers) : `{se['forme']}`")
                st.markdown(f"Clean sheets : {se['clean_sheets']} · Sans marquer : {se['sans_marquer']}")

    # H2H
    if a["h2h"]:
        st.markdown("### Dernières confrontations")
        for h in a["h2h"][:5]:
            t = h.get("teams") or {}
            g = h.get("goals") or {}
            hd = (t.get("home") or {}).get("name", "?")
            ad = (t.get("away") or {}).get("name", "?")
            st.markdown(f"- **{hd}** {g.get('home', '?')} – {g.get('away', '?')} **{ad}** "
                        f"({str(h.get('fixture', {}).get('date', ''))[:10]})")

    # Explication
    st.markdown("### Synthèse")
    st.markdown(f'<div class="enc"><b>{a["explication"]}</b></div>', unsafe_allow_html=True)

    st.markdown('<div class="enc r"><b>Aucune mise n\'est recommandée.</b> Cette application est '
                'un outil de compréhension des matchs. Elle ne te dit pas quoi faire de ton argent.</div>',
                unsafe_allow_html=True)

# ══════════════ ONGLET 3 : VÉRIFIER LE MODÈLE ══════════════
with tab3:
    st.markdown("### Vérifier le modèle sur une saison passée")
    st.markdown('<div class="enc"><b>Pourquoi faire ça.</b> Avant de faire confiance à un modèle, '
                'on vérifie qu\'il a bien prédit le passé. On lui donne les matchs un par un, '
                'sans jamais lui montrer l\'avenir, et on compare ce qu\'il annonçait à ce qui s\'est passé.</div>',
                unsafe_allow_html=True)

    if not CLE:
        st.error("Clé API-Football requise.")
        st.stop()

    c1, c2 = st.columns(2)
    with c1:
        lig = st.selectbox("Championnat", list(qf.LIGUES), format_func=lambda k: qf.LIGUES[k], key="verif_lig")
    with c2:
        an = st.number_input("Saison", 2015, 2025, 2024, key="verif_an")

    if st.button("Lancer la vérification", type="primary", use_container_width=True):
        api = qf.ApiFootball(CLE)
        with st.spinner("Chargement de la saison…"):
            try:
                fx = api.matchs_saison(lig, an)
                termines = qf.matchs_termines(fx)
            except qf.Erreur as e:
                st.error(str(e))
                st.stop()

        st.write(f"{len(termines)} matchs joués cette saison.")

        modele = qf.ModeleButs(prudence, home_adv, n_forme, doute)
        bar = st.progress(0)
        corrects, total = 0, 0
        ll_modele, ll_hasard = 0.0, math.log(3)
        n_chauffage = 20  # matchs de warm-up

        for i, m in enumerate(termines):
            bar.progress((i + 1) / len(termines))
            if i >= n_chauffage:
                P = modele.predire(m["dom"], m["ext"])
                if P:
                    res = "1" if m["bd"] > m["be"] else ("N" if m["bd"] == m["be"] else "2")
                    fav = max(P["chances"], key=P["chances"].get)
                    if fav == res:
                        corrects += 1
                    total += 1
                    ll_modele += -math.log(max(1e-9, P["chances"][res]))
            modele.enregistrer(m["dom"], m["ext"], m["bd"], m["be"])

        bar.empty()

        if total > 0:
            taux = 100 * corrects / total
            ll_moy = ll_modele / total
            st.markdown(f"### Résultat sur {total} matchs (après chauffage)")
            c1, c2, c3 = st.columns(3)
            c1.metric("Taux de réussite", f"{taux:.1f} %", help="Le modèle a vu juste X fois sur 100.")
            c2.metric("Erreur du modèle", f"{ll_moy:.3f}", help="Plus bas = mieux")
            c3.metric("Erreur du hasard", f"{ll_hasard:.3f}")

            if ll_moy < ll_hasard:
                st.markdown(f'<div class="enc v"><b>Le modèle fait mieux que le hasard.</b> '
                            f'Sur {total} matchs, il a eu raison {taux:.1f} % du temps. '
                            f'Cela ne veut pas dire qu\'il bat le bookmaker : juste qu\'il contient de l\'information.</div>',
                            unsafe_allow_html=True)
            else:
                st.markdown(f'<div class="enc r"><b>Le modèle ne fait pas mieux que le hasard.</b> '
                            f'Ses pronostics ne sont pas informatifs.</div>', unsafe_allow_html=True)
        else:
            st.warning("Pas assez de matchs évaluables.")