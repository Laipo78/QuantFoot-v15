"""
QuantFoot v15.2 — interface complète.
① Aujourd'hui · ② Vérification · ③ Comprendre · ④ Stratégie/H2H/enjeu/coachs/perf/risques · ⑤ Diagnostic global
RESTAURATIONS v15.2 : badges perf cartes, bloc perf onglet ④, captions delta_h2h/cotes_brutes/progression détaillée,
ligne récap ②, encadré "peu de clôtures", caption taux réussite, help metrics, encadré tendance cartons.
"""
import math
from datetime import date

import streamlit as st

import quantfoot as qf

st.set_page_config(page_title="QuantFoot", page_icon="⚽", layout="wide")

if not hasattr(qf, "METHODES") or not hasattr(qf, "diagnostic_match") or not hasattr(qf, "performance_par_niveau"):
    st.error("**Moteur et interface désynchronisés.**")
    st.write("Fichier chargé :", getattr(qf, "__file__", "inconnu"))
    st.info("Pousse quantfoot.py et app.py dans le même commit, puis Reboot app.")
    st.stop()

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
.sous{color:var(--discret);font-size:.9rem;margin-bottom:1.1rem}
.enc{border-left:4px solid var(--bleu);background:var(--bleuL);border-radius:10px;padding:12px 14px;font-size:.88rem;line-height:1.65;margin:.6rem 0}
.enc.v{border-color:var(--vert);background:var(--vertL)}.enc.a{border-color:var(--ambre);background:var(--ambreL)}
.enc.r{border-color:var(--rouge);background:var(--rougeL)}.enc.p{border-color:var(--violet);background:var(--violetL)}
.enc.c{border-color:var(--cyan);background:var(--cyanL)}.enc b{color:var(--encre)}
.lat{font-size:.62rem;text-transform:uppercase;letter-spacing:.13em;font-weight:800;color:var(--discret);
margin:1.1rem 0 .5rem;padding-bottom:5px;border-bottom:1px solid var(--trait)}
div[data-testid="stSidebar"]{background:#fff;border-right:1px solid var(--trait)}
.stButton>button{border-radius:10px;font-weight:650;border:1px solid var(--trait);background:#fff}
.stButton>button:hover{border-color:var(--vert);color:var(--vert);background:var(--vertL)}
.stButton>button[kind="primary"]{background:var(--vert);border-color:var(--vert);color:#fff}
.match-card{background:#fff;border:1px solid var(--trait);border-radius:12px;padding:15px 18px;margin-bottom:10px;box-shadow:0 2px 5px rgba(0,0,0,.03)}
.niveau-tag{display:inline-block;padding:3px 9px;border-radius:99px;font-size:10.5px;font-weight:800;text-transform:uppercase;letter-spacing:.06em;margin-left:6px}
.niv-flagrant{background:var(--vertL);color:var(--vert);border:1px solid #1c4a35}
.niv-avantage{background:var(--bleuL);color:var(--bleu);border:1px solid #1e3a5c}
.niv-leger{background:var(--ambreL);color:var(--ambre);border:1px solid #4a3a10}
.niv-equilibre{background:#f1f3f1;color:var(--discret);border:1px solid var(--trait)}
.tend{font-size:.78rem;font-weight:700;padding:2px 8px;border-radius:99px;margin-left:6px}
.tend.up{background:var(--vertL);color:var(--vert)}.tend.down{background:var(--rougeL);color:var(--rouge)}.tend.flat{background:#f1f3f1;color:var(--discret)}
.h2h-tag{font-size:.78rem;font-weight:700;padding:2px 8px;border-radius:99px;margin-left:6px;background:var(--violetL);color:var(--violet)}
.perf{font-size:.78rem;font-weight:700;padding:2px 8px;border-radius:99px;margin-left:6px;background:var(--cyanL);color:var(--cyan);border:1px solid #0e5a68}
.enj{display:inline-flex;align-items:center;gap:6px;font-size:.78rem;font-weight:700;padding:2px 9px;border-radius:99px;margin-left:6px;border:1px solid}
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

try: CLE = st.secrets["API_FOOTBALL_KEY"]
except Exception: CLE = ""


def badge_enjeu(e, nom):
    if not e: return f'<span class="enj bas">{nom} : enjeu ?</span>'
    cls = "haut" if e["score"]>=70 else "moy" if e["score"]>=40 else "bas"
    return f'<span class="enj {cls}">{nom} {e["score"]:.0f}/100 · {e["libelle"]}</span>'


def badge_perf(perf, tier, nom):
    if not perf or not tier or not perf.get(tier): return ""
    b = perf[tier]
    if b["n"] < 2: return ""
    return f'<span class="perf">{nom} : {b["taux_victoire"]:.0f} % de V vs {tier}</span>'


with st.sidebar:
    st.markdown('<div class="lat">Modèle de buts</div>', unsafe_allow_html=True)
    n_forme = st.slider("Matchs récents comptés", 4, 30, 12, 1)
    avantage = st.slider("Avantage du terrain", 1.0, 1.5, 1.12, 0.01)
    prudence = st.slider("Prudence (petites équipes)", 1, 20, 6, 1)
    doute = st.checkbox("Tenir compte du doute", True)
    st.markdown('<div class="lat">Contexte du match</div>', unsafe_allow_html=True)
    utiliser_h2h = st.checkbox("Intégrer le H2H au modèle", True)
    poids_h2h = st.slider("Poids du H2H", 0.0, 0.40, 0.15, 0.05)
    utiliser_enjeu = st.checkbox("Ajuster le modèle par l'enjeu", False,
                                 help="Désactivé par défaut : l'effet de l'enjeu sur le score n'est pas mesuré ici.")
    poids_enjeu = st.slider("Poids de l'enjeu", 0.0, 0.30, 0.10, 0.05, disabled=not utiliser_enjeu)
    places_europe = st.number_input("Places européennes", 1, 10, 5, 1)
    nb_relegues = st.number_input("Relégués", 1, 8, 3, 1)
    st.markdown('<div class="lat">Marché</div>', unsafe_allow_html=True)
    poids = st.slider("Poids du marché", 0, 100, 80, 5)/100
    methode = st.selectbox("Retrait de la commission", list(qf.METHODES),
                           format_func=lambda k: qf.METHODES[k].split("—")[0].strip())
    st.markdown('<div class="lat">Contrôle</div>', unsafe_allow_html=True)
    if st.button("Vérifier que le calcul est valide", use_container_width=True):
        st.session_state.tests = qf.verifications()

st.markdown('<div class="marque">Quant<span>Foot</span></div>', unsafe_allow_html=True)
st.markdown('<div class="sous">Qui va gagner, pourquoi, avec quel enjeu, quel coach, quelle stratégie, quel passé, quel risque — et un diagnostic complet.</div>',
            unsafe_allow_html=True)

if st.session_state.tests:
    T = st.session_state.tests; ok = sum(1 for t in T if t["ok"])
    st.markdown(f'<div class="enc {"v" if ok==len(T) else "r"}"><b>{ok}/{len(T)} vérifications réussies.</b></div>', unsafe_allow_html=True)
    with st.expander("Détail"):
        st.dataframe(T, use_container_width=True, hide_index=True)

tab1, tab2, tab3, tab4, tab5 = st.tabs(["① Aujourd'hui","② Vérification","③ Comprendre",
                                        "④ Stratégie, H2H, enjeu, coachs, perf & risques","⑤ Diagnostic global"])

# ══════════════════════ ① ══════════════════════
with tab1:
    st.markdown("### Les matchs du jour")
    c1, c2 = st.columns([1,2])
    with c1: jour = st.date_input("Date", value=date.today())
    with c2:
        st.write("")
        if st.button("Charger les matchs du jour", type="primary", use_container_width=True):
            if not CLE: st.error("Clé API-Football absente.")
            else:
                with st.spinner("Récupération…"):
                    try:
                        api = qf.ApiFootball(CLE)
                        st.session_state.futurs = api.matchs_du_jour(jour.strftime("%Y-%m-%d"))
                        st.session_state["_api"] = api; st.session_state.analyses = {}; st.session_state.approfondi = {}
                        st.success(f"{len(st.session_state.futurs)} matchs trouvés.")
                    except qf.Erreur as e: st.error(str(e))
    F = st.session_state.futurs or []
    if not F:
        st.info("Charge les matchs pour commencer."); st.stop()
    pays = sorted({(x.get("league") or {}).get("country","?") for x in F})
    f1, f2 = st.columns(2)
    with f1: fp = st.selectbox("Pays", ["Tous"]+pays)
    with f2:
        comps = sorted({(x.get("league") or {}).get("name","?") for x in F
                        if fp=="Tous" or (x.get("league") or {}).get("country")==fp})
        fc = st.selectbox("Compétition", ["Toutes"]+comps)
    filtres = [x for x in F if (fp=="Tous" or (x.get("league") or {}).get("country")==fp)
               and (fc=="Toutes" or (x.get("league") or {}).get("name")==fc)]
    st.markdown(f"**{len(filtres)} matchs** dans la sélection")

    if st.button(f"Analyser les {len(filtres)} matchs", use_container_width=True):
        api = st.session_state.get("_api") or qf.ApiFootball(CLE)
        modele = qf.ModeleButs(prudence, avantage, n_forme, doute)
        ligues_vues, classements, bar, txt = set(), {}, st.progress(0), st.empty()
        for i, m in enumerate(filtres):
            lg = m.get("league") or {}; k = (lg.get("id"), lg.get("season"))
            if lg.get("id") and lg.get("season") and k not in ligues_vues:
                ligues_vues.add(k)
                try:
                    txt.text(f"Historique : {lg.get('name')}…")
                    for mx in qf.matchs_termines_depuis_api(api.saison(*k)):
                        modele.enregistrer(mx["dom"], mx["ext"], mx["bd"], mx["be"], mx["date"])
                    txt.text(f"Classement : {lg.get('name')}…")
                    classements[k] = api.classement(*k)
                except qf.Erreur: classements[k] = None
            bar.progress((i+1)/max(len(filtres),1))
        txt.empty()
        analyses = {}
        for i, m in enumerate(filtres):
            fx = m.get("fixture") or {}; t = m.get("teams") or {}; lg = m.get("league") or {}
            fid = fx.get("id")
            if fid is None: continue
            hid = (t.get("home") or {}).get("id"); aid = (t.get("away") or {}).get("id")
            cotes = None
            try: cotes = qf.extraire_cotes_1n2(api.cotes(fid))
            except qf.Erreur: pass
            h2h_brut = []
            if utiliser_h2h and hid and aid:
                try: h2h_brut = api.h2h(hid, aid, 10)
                except qf.Erreur: h2h_brut = []
            a = qf.analyser_match(modele, (t.get("home") or {}).get("name","?"), (t.get("away") or {}).get("name","?"),
                ouverture=cotes, cloture=cotes, cotes_brutes=cotes, date_match=str(fx.get("date") or "")[:10],
                methode=methode, poids=poids, h2h_brut=h2h_brut, hid=hid, aid=aid,
                utiliser_h2h=utiliser_h2h, poids_h2h=poids_h2h,
                classement_brut=classements.get((lg.get("id"), lg.get("season"))),
                type_ligue=lg.get("type","League"),
                utiliser_enjeu=utiliser_enjeu, poids_enjeu=poids_enjeu,
                places_europe=int(places_europe), nb_relegues=int(nb_relegues))
            a["_meta"] = {"hid":hid,"aid":aid,"lid":lg.get("id"),"sea":lg.get("season")}
            analyses[fid] = a
            bar.progress((i+1)/max(len(filtres),1))
        bar.empty()
        st.session_state.analyses = analyses; st.session_state["_modele"] = modele
        st.success(f"{sum(1 for a in analyses.values() if a['modele'])} pronostics calculés.")

    analyses = st.session_state.analyses or {}
    if not analyses:
        st.info("Lance l'analyse pour voir les pronostics."); st.stop()

    for m in filtres:
        fx = m.get("fixture") or {}; t = m.get("teams") or {}; lg = m.get("league") or {}
        fid = fx.get("id"); hnom = (t.get("home") or {}).get("name","?"); anom = (t.get("away") or {}).get("name","?")
        heure = str(fx.get("date") or "")[11:16]
        a = analyses.get(fid)
        if not a: continue
        niv_label, niv_cls = qf.niveau_ecart(a["modele"])
        tags = badge_enjeu(a.get("enjeu_dom"), hnom) + badge_enjeu(a.get("enjeu_ext"), anom)
        tags += badge_perf(a.get("perf_dom"), a.get("tier_adv_dom"), hnom)
        tags += badge_perf(a.get("perf_ext"), a.get("tier_adv_ext"), anom)
        hh = a.get("h2h")
        if hh and hh.get("bete_noire"):
            qui = hnom if hh["bete_noire"]["cote"]=="dom" else anom
            tags += f'<span class="h2h-tag">bête noire : {qui}</span>'
        pd_, pe_ = a.get("progression_dom"), a.get("progression_ext")
        if pd_ and pd_["classe"]!="flat": tags += f'<span class="tend {pd_["classe"]}">{hnom} {pd_["tendance"]}</span>'
        if pe_ and pe_["classe"]!="flat": tags += f'<span class="tend {pe_["classe"]}">{anom} {pe_["tendance"]}</span>'
        st.markdown(f'<div class="match-card"><div style="font-size:1.05rem;font-weight:700">{hnom} — {anom}'
                    f'<span class="niveau-tag {niv_cls}">{niv_label}</span></div>'
                    f'<div style="color:var(--discret);font-size:.8rem;margin:3px 0 6px">{heure} · '
                    f'{lg.get("country","")} · {lg.get("name","")}</div><div>{tags}</div></div>', unsafe_allow_html=True)
        if not a.get("modele"):
            st.caption(a.get("motif","Impossible d'analyser ce match.")); continue
        P = a["modele"]; ch = a["affiche"]
        c1,c2,c3 = st.columns(3)
        c1.markdown(f'<div class="ch h"><b>{hnom}</b><div class="bar"><i style="width:{100*ch["1"]:.0f}%;background:var(--vert)"></i></div>{100*ch["1"]:.0f} %</div>', unsafe_allow_html=True)
        c2.markdown(f'<div class="ch n"><b>Nul</b><div class="bar"><i style="width:{100*ch["N"]:.0f}%;background:var(--ambre)"></i></div>{100*ch["N"]:.0f} %</div>', unsafe_allow_html=True)
        c3.markdown(f'<div class="ch a"><b>{anom}</b><div class="bar"><i style="width:{100*ch["2"]:.0f}%;background:var(--bleu)"></i></div>{100*ch["2"]:.0f} %</div>', unsafe_allow_html=True)
        st.markdown(f'<div style="font-size:.85rem;margin:6px 0;padding:8px 12px;background:#f7f9f7;border-radius:8px">{qf.phrase_match(hnom, anom, a)}</div>', unsafe_allow_html=True)
        with st.expander("Détails"):
            d1,d2,d3,d4 = st.columns(4)
            d1.metric("Buts attendus", f"{P['buts_dom']:.1f} – {P['buts_ext']:.1f}")
            d2.metric("Écart", f"{P['ecart']:+.2f}")
            d3.metric("Plus de 2,5", f"{100*P['plus_2_5']:.0f} %")
            d4.metric("Confiance", f"{100*a['confiance']:.0f} %")
            ed, ee = a.get("enjeu_dom"), a.get("enjeu_ext")
            if ed or ee:
                st.markdown("**Importance du match**")
                for nom, e in ((hnom, ed), (anom, ee)):
                    if e:
                        st.caption(f"{nom} : {e['score']:.0f}/100 — {e['libelle']} ({e['position']}ᵉ, {e['points']} pts, "
                                   f"{e['matchs_restants']} matchs restants). Détail : maintien {e['detail']['maintien']:.0f} · "
                                   f"titre {e['detail']['titre']:.0f} · Europe {e['detail']['europe']:.0f}")
                    else: st.caption(f"{nom} : classement indisponible.")
                if a.get("delta_enjeu"): st.caption(f"Effet enjeu appliqué au modèle : {a['delta_enjeu']:+.2f}.")
            # RESTAURÉ v15.2 : perf par niveau détaillée dans Détails
            for nom, perf, tier, adv in ((hnom, a.get("perf_dom"), a.get("tier_adv_dom"), anom),
                                         (anom, a.get("perf_ext"), a.get("tier_adv_ext"), hnom)):
                if perf and tier and perf.get(tier):
                    b = perf[tier]
                    st.caption(f"{nom} face au niveau de {adv} ({tier}) : {b['taux_victoire']:.0f} % de victoires, "
                               f"{b['pts_par_match']:.1f} pts/match sur {b['n']} matchs.")
            if hh:
                st.markdown(f"**Confrontations directes ({hh['n']})** : {hh['vict_dom']}–{hh['nuls']}–{hh['vict_ext']} · "
                            f"buts {hh['buts_dom_par_match']}–{hh['buts_ext_par_match']} par match · âge moyen {hh['age_moyen_ans']} ans")
                if a.get("delta_h2h"):
                    st.caption(f"Effet H2H appliqué au modèle : {a['delta_h2h']:+.2f} (poids {poids_h2h}).")
            # RESTAURÉ v15.2 : progression détaillée avec gf/ga
            for nom, pr in ((hnom, a.get("progression_dom")), (anom, a.get("progression_ext"))):
                if pr:
                    st.caption(f"{nom} ({pr['tendance']}) : {pr['recent']['pts_par_match']:.1f} pts/m sur {pr['n']} derniers "
                               f"· avant {pr['precedent']['pts_par_match']:.1f} · buts "
                               f"{pr['recent']['gf_par_match']:.1f} marqués / {pr['recent']['ga_par_match']:.1f} encaissés")
            if a.get("marche"):
                mk = a["marche"]
                st.markdown(f"**Marché** : {100*mk['p']['1']:.0f} / {100*mk['p']['N']:.0f} / {100*mk['p']['2']:.0f} % "
                            f"· commission {100*mk['commission']:.1f} %")
            # RESTAURÉ v15.2 : cotes brutes
            if a.get("cotes_brutes"):
                c = a["cotes_brutes"]
                st.caption(f"Cotes brutes : {c['1']} / {c['N']} / {c['2']}.")

# ══════════════════════ ② ══════════════════════
with tab2:
    st.markdown("### Le modèle a-t-il déjà fait ses preuves ?")
    st.markdown('<div class="enc p"><b>Règle unique.</b> Pour prédire un match, le modèle ne connaît que les matchs '
                'joués avant lui. H2H et enjeu y sont désactivés : double emploi avec l\'historique.</div>',
                unsafe_allow_html=True)
    c1, c2 = st.columns(2)
    with c1: code = st.selectbox("Championnat", list(qf.LIGUES_HISTORIQUE), format_func=lambda k: qf.LIGUES_HISTORIQUE[k])
    with c2: saison = st.text_input("Saison", "2425")
    if st.button("Charger et vérifier", type="primary", use_container_width=True):
        with st.spinner("Téléchargement…"):
            try:
                st.session_state.matchs = qf.charger_saison_historique(code, saison)
                st.session_state.source = f"{qf.LIGUES_HISTORIQUE[code]} · {saison}"; st.session_state.verif = None
            except qf.Erreur as e: st.error(str(e)); st.stop()
    if st.session_state.matchs:
        M = st.session_state.matchs
        st.markdown(f"**{st.session_state.source}** — {len(M)} matchs.")
        part = st.slider("Part pour réglage", 40, 80, 60, 5)/100
        if st.button("Lancer la vérification", type="primary", use_container_width=True):
            bar, txt = st.progress(0.0), st.empty()
            st.session_state.verif = qf.verifier_sur_saison(M, methode, poids, prudence, avantage, n_forme, doute, part,
                progression=lambda i,n:(bar.progress(min(1.0,i/n)), txt.text(f"{i}/{n}")))
            bar.empty(); txt.empty()
        V = st.session_state.verif
        if V and not V.get("ok"): st.error(V.get("phrase"))
        elif V and V.get("ok"):
            st.markdown(f'<div class="enc {"v" if V["fusion_vs_cloture"]["etabli"] and V["qualite_cotes"]["positif"] else "r"}">'
                        f'<b>{V["phrase"]}</b></div>', unsafe_allow_html=True)
            # RESTAURÉ v15.2 : ligne récap
            st.markdown(f"**{V['n']} matchs** · {V['debut']} → {V['fin']} · réglage sur {V['n_reglage']}, évaluation sur {V['n_test']}.")
            # RESTAURÉ v15.2 : encadré "peu de clôtures"
            if V["n_avec_cloture"] < V["n"] * 0.5:
                st.markdown('<div class="enc a"><b>Peu de cotes de clôture réelles.</b> La comparaison utilise l\'ouverture comme '
                            'substitut sur une partie des matchs : résultat optimiste.</div>', unsafe_allow_html=True)
            k = st.columns(5)
            # RESTAURÉ v15.2 : help sur les metrics
            k[0].metric("Modèle", f"{V['test']['modele']:.3f}", help="Erreur moyenne, plus bas = mieux")
            k[1].metric("Ouverture", f"{V['test']['ouverture']:.3f}", help="Marché avant information")
            k[2].metric("Clôture", f"{V['test']['cloture']:.3f}", help="Marché après information : le juge")
            k[3].metric("Combinaison", f"{V['test']['fusion']:.3f}", help=f"{100*poids:.0f} % de poids au marché")
            k[4].metric("Hasard", f"{V['hasard']:.3f}", help="Référence triviale 1/3 partout")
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
            st.markdown(f'<div class="enc {"v" if qc["positif"] else "r"}"><b>Qualité des cotes prises (CLV)</b> — '
                        f'écart moyen {qc["moyenne"]:+.4f} ± {qc["se"]:.4f} sur {qc["n"]} paris. '
                        f'{"Positif et mesurable : les cotes prises battent la clôture." if qc["positif"] else "Non démontrable : rien ne dit que les cotes prises battent la clôture."} '
                        f'Ce critère isole l\'avantage du hasard du résultat, donc il se prononce sur moins de matchs.</div>',
                        unsafe_allow_html=True)
            st.markdown("#### Calibration — le modèle dit-il vrai ?")
            st.markdown(f'<div class="enc">{qf.phrase_calibration(V["calibration"], V["ecart_calibration"])}</div>', unsafe_allow_html=True)
            st.dataframe([{"Annoncé":c["tranche"],"Matchs":c["n"],"Annoncé moyen":f"{100*c['annonce']:.0f} %",
                           "Observé":f"{100*c['observe']:.0f} %","Écart":f"{100*c['ecart']:+.0f} pts",
                           "Fiable":"oui" if c["fiable"] else "non"} for c in V["calibration"]],
                         use_container_width=True, hide_index=True)
            # RESTAURÉ v15.2 : caption taux réussite + interprétabilité
            st.caption(f"Taux de réussite du pronostic retenu : {100*V['reussite']:.1f} %. Une tranche avec moins de 15 matchs n'est pas interprétable.")
            with st.expander("Détail match par match (200 derniers)"):
                st.dataframe([{"Date":x["date"],"Match":f"{x['dom']} — {x['ext']}","Score":x["score"],
                               "Choix":x["choix"],"Réussi":"oui" if x["gagne"] else "non","Qualité cote":f"{x['qc']:+.4f}",
                               "Erreur modèle":f"{x['e_modele']:.3f}","Erreur clôture":f"{x['e_cloture']:.3f}"}
                              for x in V["lignes"][-200:]], use_container_width=True, hide_index=True)

# ══════════════════════ ③ ══════════════════════
with tab3:
    st.markdown("### Onze idées, dans l'ordre")
    for cls, txt in [
        ("","<b>1 · Une cote contient une commission.</b> 2,00 / 3,50 / 4,00 donnent 103,6 %. Les 3,6 % en trop sont la part du bookmaker."),
        ("","<b>2 · Le mouvement se mesure en proportion.</b> Le logarithme du rapport rend comparables tous les changements de conviction."),
        ("a","<b>3 · Ouverture et clôture ne sont pas le même adversaire.</b> Battre l'ouverture est fréquent ; battre la clôture est rare."),
        ("p",f"<b>4 · Le marché est un capteur, pas une cible.</b> La combinaison lui donne {100*poids:.0f} % du poids."),
        ("r","<b>5 · Le désaccord est un diagnostic, pas une occasion.</b> L'écart mesure ton ignorance, pas ton avantage."),
        ("v","<b>6 · Le passé entre deux équipes est une information, pas une loi.</b> Pondéré par sa fraîcheur, effet faible."),
        ("c","<b>7 · L'enjeu motive, mais ne se mesure pas ici.</b> Le score d'enjeu décrit la situation ; son effet sur le score reste un choix désactivé par défaut."),
        ("c","<b>8 · Le bilan d'un coach n'est pas sa qualité.</b> Il reflète aussi l'effectif et le budget."),
        ("c","<b>9 · Une équipe peut être forte contre les petits et fragile contre les gros.</b> On te montre ses résultats séparés selon le niveau de l'adversaire du jour."),
        ("a","<b>10 · Le mouvement dit qu'il y a information, pas laquelle.</b> Les cotes seules ne discriminent pas la cause."),
        ("r","<b>11 · Tu ne peux pas devancer le mouvement.</b> Quand tu l'observes, l'information est déjà dans le prix."),
        ("","<b>Aucune mise n'est calculée ici.</b> L'application décrit et mesure ; elle ne recommande aucun pari."),
    ]:
        st.markdown(f'<div class="enc {cls}">{txt}</div>', unsafe_allow_html=True)

# ══════════════════════ ④ ══════════════════════
with tab4:
    st.markdown("### Stratégie, confrontations, enjeu, coachs, perf par niveau, cartons, progression")
    analyses = st.session_state.analyses or {}
    opts = {str(fid): f"{a['dom']} — {a['ext']}" for fid,a in analyses.items() if a.get("modele")}
    if not opts:
        st.info("Analyse d'abord des matchs dans l'onglet ①."); st.stop()
    sel = st.selectbox("Match", list(opts), format_func=lambda k: opts[k])
    a = analyses[int(sel)]; meta = a.get("_meta") or {}

    # RESTAURÉ v15.2 : bloc perf par niveau complet
    st.markdown("#### 📊 Taux de victoire face au niveau adverse (gratuit)")
    c1, c2 = st.columns(2)
    for col, nom, perf, tier, adv in ((c1,a["dom"],a.get("perf_dom"),a.get("tier_adv_dom"),a["ext"]),
                                      (c2,a["ext"],a.get("perf_ext"),a.get("tier_adv_ext"),a["dom"])):
        with col:
            if perf and any(perf.values()):
                col.markdown(f"**{nom}** — adversaire du jour : {adv} ({tier or 'non classé'})")
                for t in qf.TIERS:
                    b = perf[t]
                    if b:
                        marque = " ◀ adversaire du jour" if t == tier else ""
                        col.caption(f"vs {t} : {b['taux_victoire']:.0f} % V · {b['pts_par_match']:.1f} pts/m ({b['n']} matchs){marque}")
                    else: col.caption(f"vs {t} : pas de matchs classés")
            else: col.info(f"Pas assez de matchs classés pour {nom}.")
    st.markdown('<div class="enc c">Lecture : une équipe peut être forte contre les petits et fragile contre les gros. '
                'Tiers déduits du classement actuel : approximation en début de saison.</div>', unsafe_allow_html=True)

    st.markdown("#### 🎯 Importance du match")
    ed, ee = a.get("enjeu_dom"), a.get("enjeu_ext")
    if ed or ee:
        c1, c2 = st.columns(2)
        for col, nom, e in ((c1,a["dom"],ed),(c2,a["ext"],ee)):
            with col:
                if e:
                    col.metric(nom, f"{e['score']:.0f}/100", help=e["libelle"])
                    col.caption(f"{e['libelle']} · {e['position']}ᵉ, {e['points']} pts, {e['matchs_restants']} restants")
                    col.caption(f"Maintien {e['detail']['maintien']:.0f} · Titre {e['detail']['titre']:.0f} · Europe {e['detail']['europe']:.0f}")
                else: col.info(f"Classement indisponible pour {nom}.")
        st.markdown(f'<div class="enc c">{qf.phrase_enjeu(a["dom"],a["ext"],ed,ee) or "Enjeu non calculable."}</div>', unsafe_allow_html=True)
        if utiliser_enjeu: st.caption(f"Effet appliqué au modèle : {a.get('delta_enjeu',0):+.2f} (poids {poids_enjeu}).")
        else: st.caption("Effet sur le modèle désactivé : l'enjeu est affiché à titre d'information.")
    else: st.info("Classement indisponible pour cette compétition.")

    st.markdown("#### 📈 Progression (gratuit)")
    c1, c2 = st.columns(2)
    for col, nom, pr in ((c1,a["dom"],a.get("progression_dom")),(c2,a["ext"],a.get("progression_ext"))):
        with col:
            if pr:
                col.metric(nom, pr["tendance"], delta=f"{pr['delta_pts']:+.1f} pts/m",
                           delta_color="normal" if pr["delta_pts"]>=0 else "inverse")
                col.caption(f"{pr['recent']['pts_par_match']:.1f} pts/m sur les {pr['n']} derniers · avant "
                            f"{pr['precedent']['pts_par_match']:.1f} · buts {pr['recent']['gf_par_match']:.1f} marqués / "
                            f"{pr['recent']['ga_par_match']:.1f} encaissés")
            else: col.info(f"Historique insuffisant pour {nom}.")

    st.markdown("#### 🤝 Confrontations directes")
    hh = a.get("h2h")
    if hh:
        st.markdown(f'<div class="enc p"><b>{hh["vict_dom"]} – {hh["nuls"]} – {hh["vict_ext"]}</b> ({hh["n"]} matchs). '
                    f'Buts moyens {hh["buts_dom_par_match"]} – {hh["buts_ext_par_match"]} · âge moyen {hh["age_moyen_ans"]} ans.</div>', unsafe_allow_html=True)
        for d in hh["derniers"]: st.caption(f"{d['date']} · {a['dom']} {d['score']} {a['ext']}")
        if a.get("delta_h2h"): st.caption(f"Effet appliqué au modèle : {a['delta_h2h']:+.2f} (poids {poids_h2h}).")
    else: st.info("Aucune confrontation directe trouvée.")

    appr = (st.session_state.approfondi or {}).get(int(sel))
    if st.button("Charger coachs, stratégie & cartons (8 appels API)", type="primary"):
        api = st.session_state.get("_api") or qf.ApiFootball(CLE)
        moy = a.get("_moy_pts") or qf.MOYENNE_LIGUE
        with st.spinner("Lecture des statistiques de saison…"):
            appr = qf.charger_approfondi(api, st.session_state.get("_modele"), a["dom"], a["ext"],
                                         meta.get("hid"), meta.get("aid"), meta.get("lid"), meta.get("sea"),
                                         date_ref=a.get("date") or str(date.today()), moyenne_pts=moy,
                                         utiliser_h2h=utiliser_h2h, poids_h2h=poids_h2h)
            st.session_state.approfondi = {**(st.session_state.approfondi or {}), int(sel): appr}
    if appr:
        st.markdown("#### 🧠 Entraîneurs")
        c1, c2 = st.columns(2)
        for col, nom, c in ((c1,a["dom"],appr.get("coach_dom")),(c2,a["ext"],appr.get("coach_ext"))):
            with col:
                if c and c.get("indice") is not None:
                    col.metric(f"{nom} — {c['nom']}", f"{c['indice']:.0f}/100",
                               help="Points/match sous ce coach, régularisés vers la moyenne de la ligue")
                    b = c["bilan"]
                    col.caption(f"En poste depuis {c['depuis_ans']} an(s) · {b['victoires']}V {b['nuls']}N "
                                f"{b['defaites']}D · {b['pts_par_match']:.2f} pts/m · {c['trophees']} trophée(s)")
                    col.progress(min(1.0, c["indice"]/100))
                else: col.info(f"Entraîneur de {nom} : données indisponibles.")
        st.markdown('<div class="enc a">Cet indice mesure des <b>résultats sous ce coach</b>, pas une qualité intrinsèque : '
                    'un excellent coach dans un club modeste aura un indice moyen.</div>', unsafe_allow_html=True)
        st.markdown("#### 🎭 Type de stratégie")
        c1, c2 = st.columns(2)
        for col, nom, pf in ((c1,a["dom"],appr["profil_dom"]),(c2,a["ext"],appr["profil_ext"])):
            with col:
                if pf:
                    col.markdown(f"**{nom}** — {pf['profil']}"); col.caption(pf["desc"])
                    col.caption(f"Formation : {pf['formation']} · ratio buts {pf['ratio_buts']} · clean sheets {pf['clean_sheets_pct']:.0f} %")
                else: col.info(f"Statistiques indisponibles pour {nom}.")
        if appr.get("scenario"):
            sc = appr["scenario"]
            st.markdown(f'<div class="enc p"><b>Stratégie probable : {sc["titre"]}.</b> {sc["description"]}</div>', unsafe_allow_html=True)
        st.markdown("#### 🟨 Risque de cartons")
        rc = appr.get("cartons")
        if rc:
            st.markdown(f'<div class="risk {rc["classe"]}"><b style="min-width:110px">Risque {rc["niveau"]}</b>'
                        f'<div class="jauge"><i style="width:{rc["score"]:.0f}%"></i></div><b>{rc["score"]:.0f}/100</b></div>',
                        unsafe_allow_html=True)
            st.caption(f"Jaunes/match : {a['dom']} {rc['jaunes_dom']} · {a['ext']} {rc['jaunes_ext']} "
                       f"(cumul {rc['cumul_jaunes_par_match']}) · rouges saison : {rc['rouges_dom']} / {rc['rouges_ext']}.")
            # RESTAURÉ v15.2 : encadré tendance historique cartons
            st.markdown('<div class="enc a">Ce score décrit une <b>tendance historique</b> de fautes et de cartons. '
                        'Il ne connaît ni l\'arbitre ni l\'enjeu du soir.</div>', unsafe_allow_html=True)
        else: st.info("Données de cartons indisponibles.")

# ══════════════════════ ⑤ ══════════════════════
with tab5:
    st.markdown("### Diagnostic approfondi des matchs du jour")
    st.markdown('<div class="enc c"><b>Six analyses individuelles</b> par match (cohérence, asymétrie, sensibilité, '
                'risque, scénario, valeur conditionnelle) et <b>diagnostic global</b> (clustering, incohérences saison).</div>',
                unsafe_allow_html=True)
    analyses = st.session_state.analyses or {}
    if not analyses:
        st.info("Analyse d'abord des matchs dans l'onglet ①."); st.stop()
    st.markdown("#### Analyses individuelles")
    for fid, a in analyses.items():
        if not a.get("modele"): continue
        dom, ext = a["dom"], a["ext"]
        diag = qf.diagnostic_match(a, dom, ext, st.session_state.get("_modele"),
                                   utiliser_h2h, poids_h2h, utiliser_enjeu, poids_enjeu, methode, poids)
        with st.expander(f"**{dom} — {ext}**"):
            st.markdown('<div class="diag-section"><h4>1. Cohérence interne</h4>', unsafe_allow_html=True)
            st.markdown(f"**Statut :** {diag['coherence']['statut']}")
            if diag["coherence"]["contradictions"]:
                for c in diag["coherence"]["contradictions"]:
                    st.markdown(f'<div class="enc r">⚠ {c}</div>', unsafe_allow_html=True)
            else: st.markdown('<div class="enc v">✓ Aucune contradiction détectée.</div>', unsafe_allow_html=True)
            st.markdown('</div>', unsafe_allow_html=True)
            st.markdown('<div class="diag-section"><h4>2. Asymétrie d\'information</h4>', unsafe_allow_html=True)
            if diag["asymetrie"]["variable_dominante"]:
                st.markdown(f"**Variable dominante :** {diag['asymetrie']['variable_dominante']}")
            st.markdown(diag["asymetrie"]["explication"] or "Pas de désaccord modèle/marché significatif.")
            st.markdown('</div>', unsafe_allow_html=True)
            st.markdown('<div class="diag-section"><h4>3. Sensibilité aux paramètres</h4>', unsafe_allow_html=True)
            if diag["sensibilite"]["variations"]:
                for v in diag["sensibilite"]["variations"]: st.markdown(f"- {v}")
                st.caption("Un pronostic qui bouge beaucoup est un pronostic fragile.")
            else: st.caption("Le pronostic est stable : les variations de paramètres n'ont pas d'impact significatif.")
            st.markdown('</div>', unsafe_allow_html=True)
            st.markdown(f'<div class="diag-section"><h4>4. Risque de fragilité</h4>'
                        f'<p><b>Niveau :</b> {diag["risque"]["niveau"]} (score {diag["risque"]["score"]}/4)</p>',
                        unsafe_allow_html=True)
            if diag["risque"]["raisons"]:
                for r in diag["risque"]["raisons"]: st.markdown(f"- {r}")
            else: st.markdown('<div class="enc v">✓ Pronostic robuste.</div>', unsafe_allow_html=True)
            st.markdown('</div>', unsafe_allow_html=True)
            st.markdown(f'<div class="diag-section"><h4>5. Scénario probable</h4>'
                        f'<p>{diag["scenario_profil"]["description"] or "Non déterminable."}</p></div>', unsafe_allow_html=True)
            st.markdown('<div class="diag-section"><h4>6. Valeur conditionnelle</h4>', unsafe_allow_html=True)
            if diag["valeur_conditionnelle"]["issue"]:
                st.markdown(f"**Issue concernée :** {diag['valeur_conditionnelle']['issue']}")
                st.markdown(diag["valeur_conditionnelle"]["description"])
            else: st.caption("Aucun désaccord significatif sur une issue particulière.")
            st.markdown('</div>', unsafe_allow_html=True)
    st.markdown("---")
    st.markdown("#### Diagnostic global de la journée")
    glob = qf.diagnostic_global(analyses)
    if glob.get("erreur"): st.error(glob["erreur"])
    else:
        r = glob["resume"]
        st.markdown(f"**{r['total']} matchs analysés** · {r['avec_modele']} avec pronostic · "
                    f"{r['avec_divergence']} avec divergence modèle/marché")
        st.markdown(f"Confiance moyenne : **{100*r['confiance_moyenne']:.1f} %** · écart moyen : **{r['ecart_moyen']:.2f} but**")
        st.markdown("##### Répartition des matchs")
        cl = glob["clusters"]
        c1,c2,c3,c4 = st.columns(4)
        c1.metric("Favori net", len(cl["favori_net"])); c2.metric("Équilibré", len(cl["equilibre"]))
        c3.metric("Désaccord", len(cl["desaccord"])); c4.metric("Données insuffisantes", len(cl["donnees_insuffisantes"]))
        if cl["desaccord"]:
            st.markdown("##### Matchs avec désaccord modèle/marché")
            for fid in cl["desaccord"][:5]:
                aa = analyses[fid]
                st.caption(f"- {aa['dom']} — {aa['ext']} : désaccord {100*aa['max_desaccord']:.0f} points")
        ctx = glob["contexte_saison"]
        if ctx["incoherences"]:
            st.markdown("##### Incohérences de contexte saison")
            for inc in ctx["incoherences"]:
                st.markdown(f'<div class="enc a">⚠ {inc}</div>', unsafe_allow_html=True)
        else:
            st.markdown('<div class="enc v">✓ Aucune incohérence de contexte saison détectée.</div>', unsafe_allow_html=True)