"""
QuantFoot — interface. Trois onglets, du français, aucun nombre brut sans sa phrase.

① Aujourd'hui  : les matchs, qui est favori, ce que le marché en dit
② Vérification : le modèle a-t-il déjà prouvé quelque chose ?
③ Comprendre   : chaque notion expliquée en une phrase
"""
from datetime import date

import streamlit as st

import quantfoot as qf

st.set_page_config(page_title="QuantFoot", page_icon="⚽", layout="wide")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,700&family=Inter:wght@400;500;600;700;800&display=swap');
:root{--vert:#12563c;--vertL:#e6f2eb;--bleu:#1e40af;--bleuL:#e8eefb;
--ambre:#a16207;--ambreL:#fdf5e3;--rouge:#991b1b;--rougeL:#fdeaea;
--violet:#6b21a8;--violetL:#f4ebfb;--cyan:#0e7490;--cyanL:#e3f4f7;
--encre:#16211c;--discret:#6b7c73;--trait:#dfe6e1;--fond:#f7f9f7}
.stApp{background:var(--fond);color:var(--encre)}
#MainMenu,footer,header[data-testid="stHeader"]{visibility:hidden;height:0}
.block-container{padding-top:1.3rem;padding-bottom:4rem;max-width:1250px}
html,body,[class*="css"]{font-family:'Inter',system-ui,sans-serif}
::-webkit-scrollbar{width:12px;height:12px}
::-webkit-scrollbar-track{background:#eef2ef;border-radius:99px}
::-webkit-scrollbar-thumb{background:linear-gradient(180deg,#1a7a52,#12563c);border-radius:99px;border:3px solid #eef2ef}
::-webkit-scrollbar-thumb:hover{background:linear-gradient(180deg,#0e7490,#12563c)}
.marque{font-family:'Fraunces',serif;font-weight:700;font-size:2.05rem;color:var(--vert);letter-spacing:-.02em}
.marque span{color:var(--bleu)}
.sous{color:var(--discret);font-size:.9rem;margin:-4px 0 1.1rem}
.enc{border-left:4px solid var(--bleu);background:var(--bleuL);border-radius:10px;
padding:13px 15px;font-size:.9rem;line-height:1.65;margin:.7rem 0}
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
[data-testid="stMetricValue"]{font-weight:700}
table.qf{width:100%;border-collapse:collapse;font-size:.85rem;margin:.6rem 0}
table.qf th{text-align:left;padding:8px 11px;background:var(--vertL);color:var(--vert);
font-size:.62rem;text-transform:uppercase;letter-spacing:.07em;font-weight:800}
table.qf td{padding:7px 11px;border-top:1px solid var(--trait)}
.note{font-size:.78rem;color:var(--discret);line-height:1.55}
</style>
""", unsafe_allow_html=True)

for k, v in {"matchs": None, "source": None, "verif": None, "futurs": None, "tests": None}.items():
    st.session_state.setdefault(k, v)

try:
    CLE = st.secrets["API_FOOTBALL_KEY"]
except Exception:
    CLE = ""

# ─────────────── réglages, nommés simplement ───────────────
with st.sidebar:
    st.markdown('<div class="lat">Comment le modèle décide</div>', unsafe_allow_html=True)
    poids = st.slider("Confiance accordée au marché", 0, 100, 80, 5,
                      help="Le marché voit les compositions et les blessures. Ton modèle ne voit que les buts passés. Lui donner beaucoup de poids est la position honnête.") / 100
    exigence = st.slider("Niveau d'exigence", 1, 5, 3, 1,
                         help="Plus tu es exigeant, moins il y a de signaux retenus, mais plus ils sont fiables.")
    st.caption(f"Exigence {qf.NIVEAUX_EXIGENCE[exigence]['nom']}.")

    st.markdown('<div class="lat">Le modèle de buts</div>', unsafe_allow_html=True)
    matchs_forme = st.slider("Matchs récents comptés", 4, 30, 12, 1,
                             help="La forme se lit sur les derniers matchs. Trop peu : instable. Trop : la forme ancienne pèse autant que la récente.")
    avantage = st.slider("Avantage du terrain", 1.00, 1.50, 1.12, 0.01,
                         help="Jouer chez soi aide. À 1,00 aucun avantage ; à 1,20 l'équipe marque 20 % de plus à forces égales.")
    prudence = st.slider("Prudence envers les petites équipes", 1, 20, 6, 1,
                         help="Une équipe avec peu de matchs peut avoir des chiffres trompeurs. On la ramène vers la moyenne du championnat.")
    doute = st.checkbox("Tenir compte du doute", True,
                        help="Élargit l'éventail des scores quand les moyennes sont fragiles. Le modèle devient plus prudent.")
    methode = st.selectbox("Retrait de la commission", list(qf.METHODES_MARGE),
                           format_func=lambda k: qf.METHODES_MARGE[k].split("—")[0].strip())
    st.caption(qf.METHODES_MARGE[methode])

    st.markdown('<div class="lat">Contrôle</div>', unsafe_allow_html=True)
    if st.button("Vérifier que le calcul est valide", use_container_width=True):
        st.session_state.tests = qf.verifications()

st.markdown('<div class="marque">Quant<span>Foot</span></div>', unsafe_allow_html=True)
st.markdown('<div class="sous">Le modèle lit les buts passés. Le marché lit aussi les compositions, '
            'les blessures et l\'argent informé. Le mouvement des cotes révèle ce que le modèle ignore.</div>',
            unsafe_allow_html=True)

if st.session_state.tests:
    T = st.session_state.tests
    ok = sum(1 for t in T if t["réussie"])
    cls = "v" if ok == len(T) else "r"
    st.markdown(f'<div class="enc {cls}"><b>{ok}/{len(T)} vérifications réussies.</b> '
                f'{"Le calcul est valide. Cela ne dit rien de sa capacité à prédire." if ok == len(T) else "Au moins une vérification échoue : ne rien en conclure."}</div>',
                unsafe_allow_html=True)
    with st.expander("Détail des vérifications"):
        st.dataframe(T, use_container_width=True, hide_index=True)

t1, t2, t3 = st.tabs(["① Aujourd'hui", "② Vérification", "③ Comprendre"])

# ══════════════════════ ① AUJOURD'HUI ══════════════════════
with t1:
    st.markdown("### Les matchs et ce qu'ils racontent")
    st.markdown('<div class="enc c"><b>Comment lire cette page.</b> Pour chaque match : qui est favori '
                'et de combien, ce que le marché a fait entre l\'ouverture et la clôture, '
                'et si le modèle est d\'accord avec lui. Un mouvement fort signifie qu\'une '
                'information est arrivée — pas qu\'il faut parier.</div>', unsafe_allow_html=True)

    src = st.radio("D'où viennent les matchs ?",
                   ["Saison complète avec cotes (Football-Data)",
                    "Matchs du jour (API-Football)"], horizontal=True)

    if src.startswith("Saison"):
        c1, c2 = st.columns(2)
        with c1:
            code = st.selectbox("Championnat", list(qf.LIGUES_HISTORIQUE),
                                format_func=lambda k: qf.LIGUES_HISTORIQUE[k])
        with c2:
            saison = st.text_input("Saison", "2425", help="2425 = saison 2024-2025.")
        if st.button("Charger la saison", type="primary", use_container_width=True):
            with st.spinner("Téléchargement…"):
                try:
                    st.session_state.matchs = qf.charger_saison_historique(code, saison)
                    st.session_state.source = f"{qf.LIGUES_HISTORIQUE[code]} · saison {saison}"
                    st.session_state.verif = None
                    st.success(f"{len(st.session_state.matchs)} matchs chargés, avec cotes d'ouverture et de clôture.")
                except qf.Erreur as e:
                    st.error(str(e))
    else:
        d = st.date_input("Date", value=date.today())
        if st.button("Charger les matchs du jour", type="primary", use_container_width=True):
            if not CLE:
                st.error("Clé API-Football absente : ajoute-la dans les secrets Streamlit.")
            else:
                with st.spinner("Récupération…"):
                    try:
                        api = qf.ApiFootball(CLE)
                        st.session_state.futurs = api.jour(d.strftime("%Y-%m-%d"))
                        st.session_state["_api"] = api
                        st.success(f"{len(st.session_state.futurs)} matchs ce jour-là.")
                    except qf.Erreur as e:
                        st.error(str(e))

    M = st.session_state.matchs
    if M:
        st.markdown(f"**{st.session_state.source}** — {len(M)} matchs.")
        st.markdown('<div class="enc a"><b>Ces matchs sont déjà joués.</b> Ils servent à comprendre '
                    'le mécanisme et à vérifier le modèle. Pour des matchs à venir, utilise '
                    'la source « Matchs du jour ».</div>', unsafe_allow_html=True)

        modele = qf.ModeleButs(prudence, avantage, matchs_forme, doute)
        for m in M:
            modele.enregistrer(m["dom"], m["ext"], m["bd"], m["be"])

        st.markdown('<div class="lat">Filtrer</div>', unsafe_allow_html=True)
        f1, f2, f3 = st.columns([2, 1, 1])
        with f1:
            q = st.text_input("Chercher une équipe", "")
        with f2:
            vue = st.selectbox("Afficher", ["Tous les matchs", "Le marché a bougé",
                                            "Modèle et marché en désaccord", "Écarts de niveau forts"])
        with f3:
            ordre = st.selectbox("Trier par", ["Mouvement du marché", "Écart de niveau",
                                               "Désaccord modèle-marché", "Date"])

        lignes = []
        for m in M[-120:]:
            a = qf.lire_match(modele, m["dom"], m["ext"], m["ouverture"], m["cloture"],
                              methode, poids, exigence)
            if a["modele"] is None:
                continue
            lignes.append((m, a))
        if q:
            lignes = [(m, a) for m, a in lignes if q.lower() in (m["dom"] + " " + m["ext"]).lower()]
        if vue == "Le marché a bougé":
            lignes = [(m, a) for m, a in lignes if a["signal"] != "calme"]
        elif vue == "Modèle et marché en désaccord":
            lignes = [(m, a) for m, a in lignes if a["diverge"]]
        elif vue == "Écarts de niveau forts":
            lignes = [(m, a) for m, a in lignes if abs(a["ecart_buts"]) >= 1.0]
        lignes.sort(key=lambda x: {"Mouvement du marché": -(x[1]["mouvement"]["ampleur"] if x[1]["mouvement"] else 0),
                                   "Écart de niveau": -abs(x[1]["ecart_buts"]),
                                   "Désaccord modèle-marché": -x[1].get("max_desaccord", 0),
                                   "Date": x[0]["date"]}[ordre])

        if not lignes:
            st.info("Aucun match ne correspond à ce filtre.")
        else:
            st.markdown(f"**{len(lignes)} matchs**")
            for m, a in lignes[:40]:
                mv = a["mouvement"]
                badge = ""
                if a["diverge"]:
                    badge = " 🔴 désaccord"
                elif a["signal"] == "fort":
                    badge = " 🟠 information probable"
                elif a["signal"] == "net":
                    badge = " 🟡 mouvement net"
                with st.expander(f"{m['date']} · {m['dom']} — {m['ext']} · {m['bd']}-{m['be']}{badge}"):
                    st.markdown(f'<div class="enc">{qf.phrase_match(m["dom"], m["ext"], a)}</div>',
                                unsafe_allow_html=True)
                    c1, c2, c3, c4 = st.columns(4)
                    c1.metric("Modèle seul", f"{100*a['modele']['p'][a['favori']]:.0f} %",
                              help="Chance du favori selon les buts passés.")
                    c2.metric("Marché à l'ouverture", f"{100*a['ouverture']['p'][a['favori']]:.0f} %",
                              help="Avant que l'information n'arrive.")
                    c3.metric("Marché à la clôture", f"{100*a['cloture']['p'][a['favori']]:.0f} %",
                              help="Après absorption de toute l'information.")
                    c4.metric("Lecture retenue", f"{100*a['confiance']:.0f} %",
                              help=f"Combinaison des deux, {100*poids:.0f} % de poids au marché.")
                    if mv:
                        st.markdown(f"Mouvement du marché : **{100*mv['ampleur']:+.1f} %** "
                                    f"{mv['sens']} l'issue {mv['issue']}.")
                    st.markdown('<div class="note">Commission du bookmaker retirée avant comparaison : '
                                f"{100*a['ouverture']['commission']:.2f} % à l'ouverture, "
                                f"{100*a['cloture']['commission']:.2f} % à la clôture.</div>",
                                unsafe_allow_html=True)
    elif st.session_state.futurs:
        F = st.session_state.futurs
        st.markdown('<div class="enc a"><b>Pour les matchs à venir, capture les cotes maintenant.</b> '
                    'L\'API ne les conserve que quelques jours. Sans capture avant le coup d\'envoi, '
                    'ces matchs ne pourront jamais servir à mesurer quoi que ce soit.</div>',
                    unsafe_allow_html=True)
        api = st.session_state.get("_api") or qf.ApiFootball(CLE)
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
            if st.button("Lire les cotes de ce match", type="primary"):
                try:
                    c = qf.cotes_de(api.cotes(int(sel)))
                    if c:
                        st.success(f"Cotes : {c['1']} / {c['N']} / {c['2']}")
                        d = qf.retirer_marge(c, methode)
                        st.markdown(f"Une fois la commission retirée : "
                                    f"**{100*d['p']['1']:.0f} % / {100*d['p']['N']:.0f} % / {100*d['p']['2']:.0f} %**.")
                    else:
                        st.warning("Aucune cote 1N2 complète disponible pour ce match.")
                except qf.Erreur as e:
                    st.error(str(e))
        else:
            st.info("Aucun match exploitable ce jour-là.")
    else:
        st.info("Choisis une source et charge des matchs.")

# ══════════════════════ ② VÉRIFICATION ══════════════════════
with t2:
    st.markdown("### Le modèle a-t-il déjà prouvé quelque chose ?")
    st.markdown('<div class="enc p"><b>La règle unique.</b> Pour prédire un match, le modèle ne connaît '
                'que les matchs joués avant lui. Sinon il a déjà vu les réponses, et le résultat '
                'serait faux et flatteur.</div>', unsafe_allow_html=True)
    st.markdown('<div class="enc"><b>Quatre estimateurs, mêmes matchs.</b> Le modèle de buts seul. '
                'Le marché à l\'ouverture. Le marché à la clôture. La combinaison des deux. '
                'La clôture est le juge : c\'est le marché après absorption de toute l\'information.</div>',
                unsafe_allow_html=True)

    if not st.session_state.matchs:
        st.info("Charge d'abord une saison dans l'onglet ①.")
    else:
        part = st.slider("Part de la saison servant au réglage", 40, 80, 60, 5,
                         help="Le reste sert à l'évaluation, sans jamais réajuster.") / 100
        if st.button("Vérifier sur toute la saison", type="primary", use_container_width=True):
            bar, txt = st.progress(0.0), st.empty()
            st.session_state.verif = qf.verifier(
                st.session_state.matchs, methode, poids, prudence, avantage,
                matchs_forme, doute, part,
                progression=lambda i, n: (bar.progress(min(1.0, i / n)), txt.text(f"{i} / {n} matchs")))
            bar.empty(); txt.empty()

        V = st.session_state.verif
        if V and not V.get("ok"):
            st.error(V.get("phrase"))
        elif V and V.get("ok"):
            st.markdown(f'<div class="enc {"v" if V["fusion_vs_cloture"]["etabli"] else "r"}">'
                        f'<b>{V["phrase"]}</b></div>', unsafe_allow_html=True)
            st.markdown(f"Sur **{V['n']} matchs** ({V['debut']} → {V['fin']}) : "
                        f"réglage sur les {V['n_reglage']} premiers, évaluation sur les {V['n_test']} suivants.")
            if V["n_avec_cloture"] < V["n"] * 0.5:
                st.markdown('<div class="enc a"><b>Peu de cotes de clôture réelles dans ce fichier.</b> '
                            'La comparaison utilise l\'ouverture comme substitut sur une partie des matchs. '
                            'Battre l\'ouverture est plus facile : le résultat est donc optimiste.</div>',
                            unsafe_allow_html=True)

            k = st.columns(5)
            k[0].metric("Modèle seul", f"{V['test']['modele']:.3f}", help="Erreur moyenne. Plus bas = mieux.")
            k[1].metric("Ouverture", f"{V['test']['ouverture']:.3f}", help="Le marché avant l'information.")
            k[2].metric("Clôture", f"{V['test']['cloture']:.3f}", help="Le marché après l'information. C'est le juge.")
            k[3].metric("Combinaison", f"{V['test']['fusion']:.3f}", help=f"{100*poids:.0f} % de poids au marché.")
            k[4].metric("Hasard", f"{V['hasard']:.3f}", help="Référence triviale : 1/3 partout.")

            def juge(p, lab):
                cls = "v" if p["etabli"] else "r"
                txt = ("écart négatif et supérieur à deux fois sa marge : supériorité établie sur cet échantillon"
                       if p["etabli"] else "écart non distinguable du bruit : pas de supériorité démontrée")
                st.markdown(f'<div class="enc {cls}"><b>{lab}</b> — écart {p["diff"]:.5f} ± {p["se"]:.5f} '
                            f'sur {p["n"]} matchs, soit {txt}.</div>', unsafe_allow_html=True)

            juge(V["modele_vs_ouverture"], "Modèle contre ouverture")
            juge(V["modele_vs_cloture"], "Modèle contre clôture — le vrai test")
            juge(V["fusion_vs_cloture"], "Combinaison contre clôture")

            st.markdown('<div class="lat">Les cotes prises étaient-elles bonnes ?</div>', unsafe_allow_html=True)
            qc = V["qualite_cotes"]
            st.markdown(f'<div class="enc {"v" if qc["positif"] else "r"}">Écart moyen '
                        f'<b>{qc["moyenne"]:+.4f}</b> ± {qc["se"]:.4f} sur {qc["n"]} paris. '
                        f'{"Positif et mesurable : les cotes prises battent la clôture." if qc["positif"] else "Non démontrable : rien ne dit que les cotes prises battent la clôture."} '
                        f'Ce critère isole l\'avantage du hasard du résultat, donc il se prononce sur moins de matchs que le gain brut.</div>',
                        unsafe_allow_html=True)

            st.markdown('<div class="lat">Le modèle dit-il vrai ?</div>', unsafe_allow_html=True)
            st.markdown(f'<div class="enc">{qf.phrase_calibration(V["calibration"], V["ecart_calibration"])}</div>',
                        unsafe_allow_html=True)
            st.dataframe([{
                "Quand le modèle annonce": c["tranche"],
                "Matchs observés": c["n"],
                "C'est arrivé": f"{100*c['observe']:.0f} % du temps",
                "Écart": f"{100*c['ecart']:+.0f} points",
                "Assez de matchs pour conclure": "oui" if c["fiable"] else "non",
            } for c in V["calibration"]], use_container_width=True, hide_index=True)
            st.markdown(f'<div class="note">Taux de réussite du pronostic retenu : '
                        f'{100*V["reussite"]:.1f} %. Une tranche avec moins de 15 matchs n\'est pas interprétable.</div>',
                        unsafe_allow_html=True)

            st.markdown('<div class="lat">Le mouvement détecte-t-il l\'information ?</div>', unsafe_allow_html=True)
            if V["mouvement_avec_info"] is not None and V["mouvement_sans_info"] is not None:
                ratio = V["mouvement_avec_info"] / max(V["mouvement_sans_info"], 1e-9)
                st.markdown(f'<div class="enc {"v" if ratio > 1.4 else "a"}">Les matchs où une information '
                            f'est arrivée bougent en moyenne de <b>{100*V["mouvement_avec_info"]:.1f} %</b>, '
                            f'contre {100*V["mouvement_sans_info"]:.1f} % pour les matchs calmes '
                            f'(rapport {ratio:.1f}). '
                            f'{"Le mouvement est donc un détecteur utilisable — pour savoir quand se méfier de son modèle." if ratio > 1.4 else "Discrimination trop faible avec ces réglages pour servir de détecteur."}</div>',
                            unsafe_allow_html=True)

            with st.expander("Détail match par match (200 derniers)"):
                st.dataframe([{
                    "Date": x["date"], "Match": f"{x['dom']} — {x['ext']}", "Score": x["score"],
                    "Pronostic": x["choix"], "Réussi": "oui" if x["gagne"] else "non",
                    "Qualité de la cote": f"{x['qc']:+.4f}",
                    "Erreur modèle": f"{x['e_modele']:.2f}", "Erreur clôture": f"{x['e_cloture']:.2f}",
                } for x in V["lignes"][-200:]], use_container_width=True, hide_index=True)

# ══════════════════════ ③ COMPRENDRE ══════════════════════
with t3:
    st.markdown("### Sept idées, dans l'ordre")
    st.markdown('<div class="enc"><b>1 · Une cote contient une commission.</b> Trois cotes 2,00 / 3,50 / 4,00 '
                'donnent 50 + 28,6 + 25 = 103,6 %. Les 3,6 % en trop sont la part du bookmaker. '
                'Avant de comparer quoi que ce soit, on la retire.</div>', unsafe_allow_html=True)
    st.markdown('<div class="enc"><b>2 · Le mouvement se mesure en proportion, pas en points.</b> '
                'Passer de 20 % à 25 % et de 40 % à 50 % sont tous deux « +5 points », mais le second '
                'est un changement de conviction bien plus fort. Le logarithme du rapport capture cela.</div>',
                unsafe_allow_html=True)
    st.markdown('<div class="enc a"><b>3 · Ouverture et clôture ne sont pas le même adversaire.</b> '
                'L\'ouverture est le modèle du bookmaker avant l\'argent informé. La clôture est ce même '
                'modèle après absorption de toute l\'information. Battre l\'ouverture est fréquent. '
                'Battre la clôture est rare.</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="enc p"><b>4 · Le marché est un capteur, pas une cible.</b> Ton modèle voit '
                f'les buts passés. Le marché voit les buts passés plus les compositions, les blessures, '
                f'l\'argent informé. La combinaison lui donne donc <b>{100*poids:.0f} %</b> du poids.</div>',
                unsafe_allow_html=True)
    st.markdown('<div class="enc r"><b>5 · Le désaccord est un diagnostic, pas une occasion.</b> '
                'Modèle 60 %, marché 45 % : soit tu sais quelque chose que le marché ignore, soit le marché '
                'sait quelque chose que tu ignores. Pour un modèle nourri de buts passés, la seconde domine. '
                'L\'écart mesure ton ignorance, pas ton avantage.</div>', unsafe_allow_html=True)
    st.markdown('<div class="enc a"><b>6 · Le mouvement dit qu\'il y a information, pas laquelle.</b> '
                'Une variation de 8 % peut venir d\'une absence annoncée, d\'un flux d\'argent informé, '
                'd\'une météo dégradée ou d\'une correction de cotation. Les cotes seules ne discriminent pas. '
                'Pour nommer la cause il faut une source extérieure.</div>', unsafe_allow_html=True)
    st.markdown('<div class="enc r"><b>7 · Tu ne peux pas devancer le mouvement.</b> Le mouvement est causé '
                'par l\'information. Quand tu l\'observes, elle est déjà dans le prix. Ce signal sert à une '
                'seule chose : savoir quand ne pas faire confiance à ton propre modèle.</div>',
                unsafe_allow_html=True)
    st.markdown('<div class="enc"><b>Aucune mise n\'est calculée dans cette application.</b> Elle lit '
                'l\'information et mesure la qualité d\'un modèle. Elle ne recommande aucun pari.</div>',
                unsafe_allow_html=True)