"""
QuantFoot v16 — même moteur, langage de tous les jours.
Le moteur (quantfoot.py v15.1) ne change pas : cette version traduit seulement
tout ce qui s'affiche en français courant.
"""
import math
from datetime import date

import streamlit as st

import quantfoot as qf

st.set_page_config(page_title="QuantFoot", page_icon="⚽", layout="wide")

if not hasattr(qf, "METHODES") or not hasattr(qf, "diagnostic_match") or not hasattr(qf, "performance_par_niveau"):
    st.error("**Le moteur et l'affichage ne sont pas la même version.**")
    st.write("Fichier moteur chargé :", getattr(qf, "__file__", "inconnu"))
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

try: CLE = st.secrets["API_FOOTBALL_KEY"]
except Exception: CLE = ""


# ─────────── traductions en langage courant ───────────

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
    """La même analyse, mais dite comme on parlerait à un ami."""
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
        parts.append(f"Les bookmakers ont changé d'avis récemment en faveur de {cible} : "
                     f"ils ont appris quelque chose (blessure, composition…).")
    if a.get("diverge"):
        parts.append(f"Notre avis et celui des bookmakers diffèrent de {100*a['max_desaccord']:.0f} points : "
                     f"ils savent peut-être quelque chose que nos chiffres ne voient pas.")
    ed, ee = a.get("enjeu_dom"), a.get("enjeu_ext")
    if ed and ee:
        if abs(ed["score"]-ee["score"]) >= 30:
            g, f = (dom, ext) if ed["score"] > ee["score"] else (ext, dom)
            parts.append(f"{g} joue gros dans ce match, {f} beaucoup moins.")
        elif ed["score"] >= 70 and ee["score"] >= 70:
            parts.append("Les deux équipes ont beaucoup à jouer : match à forte tension.")
        elif ed["score"] <= 20 and ee["score"] <= 20:
            parts.append("Ni l'une ni l'autre n'a grand-chose à jouer : match sans pression.")
    hh = a.get("h2h")
    if hh:
        parts.append(f"Quand ces deux équipes se rencontrent : {hh['vict_dom']} fois {dom}, "
                     f"{hh['nuls']} fois nul, {hh['vict_ext']} fois {ext}.")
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


# ─────────── réglages, nommés simplement ───────────
with st.sidebar:
    st.markdown('<div class="lat">Comment on calcule</div>', unsafe_allow_html=True)
    n_forme = st.slider("Matchs regardés pour juger la forme", 4, 30, 12, 1,
                        help="Combien de matchs récents on regarde pour dire si une équipe est en forme.")
    avantage = st.slider("Bonus pour l'équipe qui joue à domicile", 1.0, 1.5, 1.12, 0.01,
                         help="Jouer chez soi aide un peu. 1,00 = aucun bonus ; 1,20 = 20 % de bonus.")
    prudence = st.slider("Ne pas surréagir quand une équipe a peu de matchs", 1, 20, 6, 1,
                         help="Plus c'est haut, plus on rapproche une équipe peu connue de la moyenne du championnat.")
    doute = st.checkbox("Rester prudent quand on a peu d'infos", True,
                        help="Évite d'annoncer des chiffres trop sûrs quand l'historique est court.")

    st.markdown('<div class="lat">Ce qu\'on prend en compte en plus</div>', unsafe_allow_html=True)
    utiliser_h2h = st.checkbox("Leurs anciennes rencontres", True,
                               help="Utilise les matchs déjà joués entre ces deux équipes.")
    poids_h2h = st.slider("Importance de ces anciennes rencontres", 0.0, 0.40, 0.15, 0.05,
                          help="Faible par défaut : une rencontre de 2019 ne ressemble pas à celle d'aujourd'hui.")
    utiliser_enjeu = st.checkbox("Ce que chaque équipe a à gagner", False,
                                 help="Titre, maintien, Europe… Désactivé par défaut car son effet sur le score n'est pas mesuré ici.")
    poids_enjeu = st.slider("Importance de cet enjeu", 0.0, 0.30, 0.10, 0.05, disabled=not utiliser_enjeu)
    places_europe = st.number_input("Places qui qualifient pour l'Europe", 1, 10, 5, 1)
    nb_relegues = st.number_input("Équipes qui descendent", 1, 8, 3, 1)

    st.markdown('<div class="lat">Avis des bookmakers</div>', unsafe_allow_html=True)
    poids = st.slider("Leur faire confiance", 0, 100, 80, 5,
                      help="0 = on ignore les bookmakers. 100 = on suit leur avis. 80 = on les écoute beaucoup, car ils voient des choses que nos chiffres ne voient pas.") / 100
    methode = st.selectbox("Façon de retirer leur marge", list(qf.METHODES),
                           format_func=lambda k: {"shin":"Méthode précise (recommandée)","mul":"Méthode simple",
                                                  "add":"Méthode égale","pow":"Méthode ajustée"}[k])

    st.markdown('<div class="lat">Contrôle</div>', unsafe_allow_html=True)
    if st.button("Tester que les calculs sont justes", use_container_width=True):
        st.session_state.tests = qf.verifications()

st.markdown('<div class="marque">Quant<span>Foot</span></div>', unsafe_allow_html=True)
st.markdown('<div class="sous">Qui va gagner, et pourquoi. En langage simple, sans jargon.</div>',
            unsafe_allow_html=True)

if st.session_state.tests:
    T = st.session_state.tests; ok = sum(1 for t in T if t["ok"])
    st.markdown(f'<div class="enc {"v" if ok==len(T) else "r"}"><b>{ok} calculs sur {len(T)} sont justes.</b> '
                f'{"Le moteur fonctionne correctement." if ok==len(T) else "Un calcul est faux : ne rien conclure."}</div>',
                unsafe_allow_html=True)
    with st.expander("Voir le détail des tests"):
        st.dataframe(T, use_container_width=True, hide_index=True)

tab1, tab2, tab3, tab4, tab5 = st.tabs(["① Matchs du jour", "② Le modèle a-t-il raison ?", "③ Comprendre",
                                        "④ Le match en profondeur", "⑤ Fiabilité & alertes"])

# ══════════════════════ ① ══════════════════════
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
                        st.session_state["_api"] = api; st.session_state.analyses = {}; st.session_state.approfondi = {}
                        st.success(f"{len(st.session_state.futurs)} matchs trouvés.")
                    except qf.Erreur as e: st.error(str(e))
    F = st.session_state.futurs or []
    if not F:
        st.info("Choisis une date puis clique sur « Voir les matchs »."); st.stop()
    pays = sorted({(x.get("league") or {}).get("country","?") for x in F})
    f1, f2 = st.columns(2)
    with f1: fp = st.selectbox("Pays", ["Tous"]+pays)
    with f2:
        comps = sorted({(x.get("league") or {}).get("name","?") for x in F
                        if fp=="Tous" or (x.get("league") or {}).get("country")==fp})
        fc = st.selectbox("Championnat ou coupe", ["Tous"]+comps)
    filtres = [x for x in F if (fp=="Tous" or (x.get("league") or {}).get("country")==fp)
               and (fc=="Tous" or (x.get("league") or {}).get("name")==fc)]
    st.markdown(f"**{len(filtres)} matchs** correspondent à ton choix.")
    if st.button(f"Analyser ces {len(filtres)} matchs", use_container_width=True):
        api = st.session_state.get("_api") or qf.ApiFootball(CLE)
        modele = qf.ModeleButs(prudence, avantage, n_forme, doute)
        ligues_vues, classements, bar, txt = set(), {}, st.progress(0), st.empty()
        for i, m in enumerate(filtres):
            lg = m.get("league") or {}; k = (lg.get("id"), lg.get("season"))
            if lg.get("id") and lg.get("season") and k not in ligues_vues:
                ligues_vues.add(k)
                try:
                    txt.text(f"Lecture de la saison : {lg.get('name')}…")
                    for mx in qf.matchs_termines_depuis_api(api.saison(*k)):
                        modele.enregistrer(mx["dom"], mx["ext"], mx["bd"], mx["be"], mx["date"])
                    txt.text(f"Lecture du classement : {lg.get('name')}…")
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
                classement_brut=classements.get((lg.get("id"), lg.get("season"))), type_ligue=lg.get("type","League"),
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
        st.info("Clique sur « Analyser ces matchs » pour voir les pronostics."); st.stop()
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
            d1.metric("Buts attendus", f"{P['buts_dom']:.1f} – {P['buts_ext']:.1f}",
                      help="Combien de buts chaque équipe devrait marquer en moyenne.")
            d2.metric("Différence de niveau", f"{abs(P['ecart']):.1f} but",
                      help="Écart de buts attendu entre les deux équipes.")
            d3.metric("Match à 3 buts ou plus", f"{100*P['plus_2_5']:.0f} %",
                      help="Chances de voir au moins 3 buts dans le match.")
            d4.metric("Sûreté du pronostic", f"{100*a['confiance']:.0f} %",
                      help="À quel point le résultat le plus probable se détache des autres.")
            ed, ee = a.get("enjeu_dom"), a.get("enjeu_ext")
            if ed or ee:
                st.markdown("**Ce que chaque équipe a à jouer**")
                for nom, e in ((hnom, ed), (anom, ee)):
                    if e:
                        st.caption(f"{nom} : {e['score']:.0f}/100 — {e['libelle']} ({e['position']}ᵉ au classement, "
                                   f"{e['points']} points, {e['matchs_restants']} matchs restants)")
                    else: st.caption(f"{nom} : classement indisponible.")
            for nom, perf, tier, adv in ((hnom, a.get("perf_dom"), a.get("tier_adv_dom"), anom),
                                         (anom, a.get("perf_ext"), a.get("tier_adv_ext"), hnom)):
                if perf and tier and perf.get(tier):
                    b = perf[tier]
                    st.caption(f"{nom} contre des équipes du niveau de {adv} : {b['taux_victoire']:.0f} % de victoires "
                               f"et {b['pts_par_match']:.1f} points par match, sur {b['n']} matchs.")
            if hh:
                st.markdown(f"**Leurs anciennes rencontres ({hh['n']})** : {hh['vict_dom']} victoires de {hnom}, "
                            f"{hh['nuls']} nuls, {hh['vict_ext']} victoires de {anom}.")
            if a.get("marche"):
                mk = a["marche"]
                st.markdown(f"**Avis des bookmakers** : {hnom} {100*mk['p']['1']:.0f} % · nul {100*mk['p']['N']:.0f} % · "
                            f"{anom} {100*mk['p']['2']:.0f} % (après retrait de leur marge de {100*mk['commission']:.1f} %).")

# ══════════════════════ ② ══════════════════════
with tab2:
    st.markdown("### Est-ce que ce modèle a déjà eu raison ?")
    st.markdown('<div class="enc p"><b>Comment on teste.</b> On rejoue toute une saison passée, match par match. '
                'Avant chaque match, le modèle ne connaît que ce qui s\'est joué avant. Ensuite on compare '
                'ce qu\'il annonçait à ce qui est vraiment arrivé.</div>', unsafe_allow_html=True)
    c1, c2 = st.columns(2)
    with c1: code = st.selectbox("Championnat", list(qf.LIGUES_HISTORIQUE), format_func=lambda k: qf.LIGUES_HISTORIQUE[k])
    with c2: saison = st.text_input("Saison", "2425", help="2425 = saison 2024-2025.")
    if st.button("Charger la saison", type="primary", use_container_width=True):
        with st.spinner("Téléchargement…"):
            try:
                st.session_state.matchs = qf.charger_saison_historique(code, saison)
                st.session_state.source = f"{qf.LIGUES_HISTORIQUE[code]} · saison {saison}"; st.session_state.verif = None
            except qf.Erreur as e: st.error(str(e)); st.stop()
    if st.session_state.matchs:
        M = st.session_state.matchs
        st.markdown(f"**{st.session_state.source}** — {len(M)} matchs.")
        part = st.slider("Part de la saison pour apprendre", 40, 80, 60, 5,
                         help="Le modèle apprend sur cette part, puis on le teste sur le reste, sans jamais retoucher.") / 100
        if st.button("Lancer le test", type="primary", use_container_width=True):
            bar, txt = st.progress(0.0), st.empty()
            st.session_state.verif = qf.verifier_sur_saison(M, methode, poids, prudence, avantage, n_forme, doute, part,
                progression=lambda i,n:(bar.progress(min(1.0,i/n)), txt.text(f"Match {i} sur {n}")))
            bar.empty(); txt.empty()
        V = st.session_state.verif
        if V and not V.get("ok"): st.error(V.get("phrase"))
        elif V and V.get("ok"):
            st.markdown(f'<div class="enc {"v" if V["fusion_vs_cloture"]["etabli"] and V["qualite_cotes"]["positif"] else "r"}">'
                        f'<b>{V["phrase"]}</b></div>', unsafe_allow_html=True)
            st.markdown(f"Test fait sur **{V['n_test']} matchs récents** (la saison en compte {V['n']}).")
            if V["n_avec_cloture"] < V["n"] * 0.5:
                st.markdown('<div class="enc a"><b>Attention :</b> peu de cotes finales disponibles. On a dû comparer '
                            'avec les cotes de départ sur une partie des matchs, ce qui rend le résultat un peu trop flatteur.</div>',
                            unsafe_allow_html=True)
            k = st.columns(5)
            k[0].metric("Notre modèle", f"{V['test']['modele']:.3f}", help="Plus bas = mieux.")
            k[1].metric("Bookmakers (début)", f"{V['test']['ouverture']:.3f}", help="Leurs premières cotes.")
            k[2].metric("Bookmakers (fin)", f"{V['test']['cloture']:.3f}", help="Leurs dernières cotes : c'est le vrai juge.")
            k[3].metric("Modèle + bookmakers", f"{V['test']['fusion']:.3f}", help="Notre combinaison.")
            k[4].metric("Au hasard", f"{V['hasard']:.3f}", help="Référence : tirer au sort.")
            st.caption("Ces nombres mesurent l'erreur : plus c'est bas, mieux c'est. Battre « au hasard » est facile et ne prouve rien.")
            def juge(p, lab):
                cls = "v" if p["etabli"] else "r"
                t = ("notre méthode est réellement meilleure ici" if p["etabli"]
                     else "la différence est trop petite pour être sûre : on ne peut pas conclure")
                st.markdown(f'<div class="enc {cls}"><b>{lab}</b> — différence {p["diff"]:.5f} (marge d\'incertitude '
                            f'± {p["se"]:.5f}) sur {p["n"]} matchs : {t}.</div>', unsafe_allow_html=True)
            juge(V["modele_vs_ouverture"], "Notre modèle face aux premières cotes")
            juge(V["modele_vs_cloture"], "Notre modèle face aux dernières cotes — le vrai test")
            juge(V["fusion_vs_cloture"], "Notre combinaison face aux dernières cotes")
            qc = V["qualite_cotes"]
            st.markdown(f'<div class="enc {"v" if qc["positif"] else "r"}"><b>Les cotes qu\'on aurait prises étaient-elles bonnes ?</b> '
                        f'Écart moyen {qc["moyenne"]:+.4f} (marge ± {qc["se"]:.4f}) sur {qc["n"]} paris. '
                        f'{"Oui, de façon mesurable." if qc["positif"] else "On ne peut pas le prouver."}</div>',
                        unsafe_allow_html=True)
            st.markdown("#### Tenons-nous nos promesses ?")
            st.markdown(f'<div class="enc">{qf.phrase_calibration(V["calibration"], V["ecart_calibration"])}</div>',
                        unsafe_allow_html=True)
            st.dataframe([{"Quand on annonce":c["tranche"],"Matchs":c["n"],
                           "On l\'annonçait en moyenne à":f"{100*c['annonce']:.0f} %",
                           "C\'est arrivé":f"{100*c['observe']:.0f} % du temps",
                           "Écart":f"{100*c['ecart']:+.0f} points",
                           "Assez de matchs pour juger":"oui" if c["fiable"] else "non"} for c in V["calibration"]],
                         use_container_width=True, hide_index=True)
            st.caption(f"Notre pronostic principal s'est réalisé {100*V['reussite']:.1f} % du temps. "
                       "Une ligne avec moins de 15 matchs ne veut rien dire.")
            with st.expander("Voir le détail match par match"):
                st.dataframe([{"Date":x["date"],"Match":f"{x['dom']} — {x['ext']}","Score":x["score"],
                               "Notre choix":x["choix"],"Réussi":"oui" if x["gagne"] else "non",
                               "Qualité de la cote":f"{x['qc']:+.4f}"}
                              for x in V["lignes"][-200:]], use_container_width=True, hide_index=True)

# ══════════════════════ ③ ══════════════════════
with tab3:
    st.markdown("### Comprendre, en onze phrases simples")
    for cls, txt in [
        ("","<b>1 · Une cote n'est pas une probabilité pure.</b> Si tu additionnes les trois cotes d'un match, tu dépasses toujours 100 %. Le surplus, c'est la part du bookmaker."),
        ("","<b>2 · On regarde les changements en proportion.</b> Passer de 20 % à 25 % et de 40 % à 50 %, ce n'est pas le même mouvement d'avis, même si ça fait « +5 » dans les deux cas."),
        ("a","<b>3 · Les premières et les dernières cotes ne disent pas la même chose.</b> Les dernières ont absorbé toutes les nouvelles (blessures, compositions). C'est elles qu'il faut battre."),
        ("p",f"<b>4 · Les bookmakers voient des choses que nos chiffres ne voient pas.</b> C'est pour ça qu'on leur laisse {100*poids:.0f} % de la décision."),
        ("r","<b>5 · Quand on n'est pas d'accord avec eux, ce n'est pas une bonne affaire.</b> C'est plutôt le signe qu'ils savent quelque chose qui nous manque."),
        ("v","<b>6 · Les anciennes rencontres entre deux équipes comptent, mais peu.</b> Une rivalité de 2019 ne ressemble pas à celle d'aujourd'hui : les joueurs ont changé."),
        ("c","<b>7 · Ce qu'une équipe a à jouer change son match.</b> Mais on ne mesure pas ici de combien : on te le montre, on ne l'utilise pas par défaut."),
        ("c","<b>8 · Le palmarès d'un entraîneur n'est pas son talent.</b> Un très bon coach dans un petit club aura des résultats moyens. On affiche un constat, pas une note."),
        ("c","<b>9 · Une équipe peut être forte contre les petits et faible contre les gros.</b> On te montre ses résultats séparés selon le niveau de l'adversaire."),
        ("a","<b>10 · Quand les cotes bougent, c'est qu'une information est arrivée.</b> Mais les cotes ne disent pas laquelle."),
        ("r","<b>11 · Tu ne peux pas être plus rapide que le marché.</b> Quand tu vois le mouvement, l'information est déjà dans le prix."),
        ("","<b>Ici, on n'encourage aucun pari.</b> L'application explique et mesure. Elle ne te dit jamais combien miser."),
    ]:
        st.markdown(f'<div class="enc {cls}">{txt}</div>', unsafe_allow_html=True)

# ══════════════════════ ④ ══════════════════════
with tab4:
    st.markdown("### Le match en profondeur")
    analyses = st.session_state.analyses or {}
    opts = {str(fid): f"{a['dom']} — {a['ext']}" for fid,a in analyses.items() if a.get("modele")}
    if not opts:
        st.info("Analyse d'abord des matchs dans l'onglet ①."); st.stop()
    sel = st.selectbox("Choisis un match", list(opts), format_func=lambda k: opts[k])
    a = analyses[int(sel)]; meta = a.get("_meta") or {}

    st.markdown("#### Qui gagne contre qui ?")
    c1, c2 = st.columns(2)
    for col, nom, perf, tier, adv in ((c1,a["dom"],a.get("perf_dom"),a.get("tier_adv_dom"),a["ext"]),
                                      (c2,a["ext"],a.get("perf_ext"),a.get("tier_adv_ext"),a["dom"])):
        with col:
            if perf and any(perf.values()):
                col.markdown(f"**{nom}** — l'adversaire du jour ({adv}) est dans le {tier or 'groupe inconnu'} du championnat")
                for t in qf.TIERS:
                    b = perf[t]
                    lib = {"haut":"contre les grosses équipes","milieu":"contre les équipes moyennes","bas":"contre les petites équipes"}[t]
                    if b:
                        marque = " ◀ c'est le cas aujourd'hui" if t == tier else ""
                        col.caption(f"{lib} : {b['taux_victoire']:.0f} % de victoires, {b['pts_par_match']:.1f} point/match ({b['n']} matchs){marque}")
                    else: col.caption(f"{lib} : pas assez de matchs")
            else: col.info(f"Pas assez de matchs pour juger {nom}.")
    st.markdown('<div class="enc c">À quoi ça sert : une équipe peut battre tout le monde sauf les gros. '
                'Savoir contre qui elle réussit aide à lire le match.</div>', unsafe_allow_html=True)

    st.markdown("#### Ce que chaque équipe a à jouer")
    ed, ee = a.get("enjeu_dom"), a.get("enjeu_ext")
    if ed or ee:
        c1, c2 = st.columns(2)
        for col, nom, e in ((c1,a["dom"],ed),(c2,a["ext"],ee)):
            with col:
                if e:
                    col.metric(nom, f"{e['score']:.0f}/100", help=e["libelle"])
                    col.caption(f"{e['libelle']} · {e['position']}ᵉ au classement, {e['points']} points, "
                                f"{e['matchs_restants']} matchs restants")
                else: col.info(f"Classement indisponible pour {nom}.")
        st.markdown(f'<div class="enc c">{qf.phrase_enjeu(a["dom"],a["ext"],ed,ee) or "On ne peut pas juger l\'enjeu."}</div>',
                    unsafe_allow_html=True)
    else: st.info("Classement indisponible pour cette compétition.")

    st.markdown("#### Forme du moment")
    c1, c2 = st.columns(2)
    for col, nom, pr in ((c1,a["dom"],a.get("progression_dom")),(c2,a["ext"],a.get("progression_ext"))):
        with col:
            if pr:
                col.metric(nom, pr["tendance"], delta=f"{pr['delta_pts']:+.1f} point/match",
                           delta_color="normal" if pr["delta_pts"]>=0 else "inverse")
                col.caption(f"{pr['recent']['pts_par_match']:.1f} point/match sur les {pr['n']} derniers matchs, "
                            f"contre {pr['precedent']['pts_par_match']:.1f} avant")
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
            appr = qf.charger_approfondi(api, st.session_state.get("_modele"), a["dom"], a["ext"],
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
                    col.metric(f"{nom} : {c['nom']}", f"{c['indice']:.0f}/100",
                               help="Résultats de l'équipe depuis son arrivée, comparés à la moyenne du championnat.")
                    b = c["bilan"]
                    col.caption(f"En poste depuis {c['depuis_ans']} an(s) · {b['victoires']} victoires, {b['nuls']} nuls, "
                                f"{b['defaites']} défaites · {b['pts_par_match']:.2f} point/match · {c['trophees']} trophée(s)")
                    col.progress(min(1.0, c["indice"]/100))
                else: col.info(f"Entraîneur de {nom} : information indisponible.")
        st.markdown('<div class="enc a">Ce chiffre mesure des <b>résultats</b>, pas du talent : un excellent entraîneur '
                    'dans un club modeste aura un score moyen.</div>', unsafe_allow_html=True)
        st.markdown("#### Style de jeu")
        c1, c2 = st.columns(2)
        for col, nom, pf in ((c1,a["dom"],appr["profil_dom"]),(c2,a["ext"],appr["profil_ext"])):
            with col:
                if pf:
                    col.markdown(f"**{nom}** joue {pf['profil']}")
                    col.caption(pf["desc"])
                    col.caption(f"Formation habituelle : {pf['formation']}")
                else: col.info(f"Statistiques insuffisantes pour {nom}.")
        if appr.get("scenario"):
            sc = appr["scenario"]
            st.markdown(f'<div class="enc p"><b>À quoi ressemblera probablement le match : {sc["titre"]}.</b> {sc["description"]}</div>',
                        unsafe_allow_html=True)
        st.markdown("#### Risque de cartons")
        rc = appr.get("cartons")
        if rc:
            st.markdown(f'<div class="risk {rc["classe"]}"><b style="min-width:150px">Risque {rc["niveau"]}</b>'
                        f'<div class="jauge"><i style="width:{rc["score"]:.0f}%"></i></div><b>{rc["score"]:.0f}/100</b></div>',
                        unsafe_allow_html=True)
            st.caption(f"Cartons jaunes par match : {a['dom']} {rc['jaunes_dom']} · {a['ext']} {rc['jaunes_ext']} · "
                       f"cartons rouges sur la saison : {rc['rouges_dom']} / {rc['rouges_ext']}.")
            st.markdown('<div class="enc a">C\'est une tendance tirée du passé. Elle ne connaît ni l\'arbitre '
                        'ni l\'importance du match.</div>', unsafe_allow_html=True)
        else: st.info("Données de cartons indisponibles.")

# ══════════════════════ ⑤ ══════════════════════
with tab5:
    st.markdown("### Ce qu'il faut surveiller aujourd'hui")
    analyses = st.session_state.analyses or {}
    if not analyses:
        st.info("Analyse d'abord des matchs dans l'onglet ①."); st.stop()
    st.markdown("#### Match par match")
    for fid, a in analyses.items():
        if not a.get("modele"): continue
        dom, ext = a["dom"], a["ext"]
        diag = qf.diagnostic_match(a, dom, ext, st.session_state.get("_modele"),
                                   utiliser_h2h, poids_h2h, utiliser_enjeu, poids_enjeu, methode, poids)
        with st.expander(f"**{dom} — {ext}**"):
            st.markdown('<div class="diag-section"><h4>1. Le résumé et les chiffres sont-ils d\'accord ?</h4>', unsafe_allow_html=True)
            if diag["coherence"]["contradictions"]:
                for c in diag["coherence"]["contradictions"]:
                    st.markdown(f'<div class="enc r">⚠ {c}</div>', unsafe_allow_html=True)
            else:
                st.markdown('<div class="enc v">✓ Oui, rien ne se contredit.</div>', unsafe_allow_html=True)
            st.markdown('</div>', unsafe_allow_html=True)

            st.markdown('<div class="diag-section"><h4>2. Pourquoi notre avis diffère des bookmakers</h4>', unsafe_allow_html=True)
            if diag["asymetrie"]["variable_dominante"]:
                st.markdown(f"**Cause principale :** {diag['asymetrie']['variable_dominante']}")
            st.markdown(diag["asymetrie"]["explication"] or "Pas de différence notable avec les bookmakers.")
            st.markdown('</div>', unsafe_allow_html=True)

            st.markdown('<div class="diag-section"><h4>3. Le pronostic change-t-il si on modifie les réglages ?</h4>', unsafe_allow_html=True)
            if diag["sensibilite"]["variations"]:
                for v in diag["sensibilite"]["variations"]: st.markdown(f"- {v}")
                st.caption("Un pronostic qui bouge beaucoup est un pronostic fragile.")
            else:
                st.caption("Non : le pronostic reste le même quoi qu'on règle. C'est bon signe.")
            st.markdown('</div>', unsafe_allow_html=True)

            st.markdown(f'<div class="diag-section"><h4>4. Ce match est-il risqué à pronostiquer ?</h4>'
                        f'<p><b>Niveau de risque :</b> {diag["risque"]["niveau"]} ({diag["risque"]["score"]}/4)</p>',
                        unsafe_allow_html=True)
            if diag["risque"]["raisons"]:
                for r in diag["risque"]["raisons"]: st.markdown(f"- {r}")
            else:
                st.markdown('<div class="enc v">✓ Non, les informations sont suffisantes.</div>', unsafe_allow_html=True)
            st.markdown('</div>', unsafe_allow_html=True)

            st.markdown(f'<div class="diag-section"><h4>5. À quoi ressemblera le match ?</h4>'
                        f'<p>{diag["scenario_profil"]["description"] or "Difficile à dire."}</p></div>', unsafe_allow_html=True)

            st.markdown('<div class="diag-section"><h4>6. Sur quel résultat porte le désaccord ?</h4>', unsafe_allow_html=True)
            if diag["valeur_conditionnelle"]["issue"]:
                st.markdown(diag["valeur_conditionnelle"]["description"])
            else:
                st.caption("Sur aucun : nous et les bookmakers sommes d'accord.")
            st.markdown('</div>', unsafe_allow_html=True)

    st.markdown("---")
    st.markdown("#### Vue d'ensemble de la journée")
    glob = qf.diagnostic_global(analyses)
    if glob.get("erreur"): st.error(glob["erreur"])
    else:
        r = glob["resume"]
        st.markdown(f"**{r['total']} matchs regardés** · {r['avec_modele']} avec pronostic · "
                    f"{r['avec_divergence']} où l'on n'est pas d'accord avec les bookmakers")
        st.markdown(f"Sûreté moyenne de nos pronostics : **{100*r['confiance_moyenne']:.0f} %** · "
                    f"différence de niveau moyenne : **{r['ecart_moyen']:.2f} but**")
        st.markdown("##### Répartition des matchs")
        cl = glob["clusters"]
        c1,c2,c3,c4 = st.columns(4)
        c1.metric("Favori clair", len(cl["favori_net"]))
        c2.metric("Match serré", len(cl["equilibre"]))
        c3.metric("Pas d'accord avec les bookmakers", len(cl["desaccord"]))
        c4.metric("Pas assez d'infos", len(cl["donnees_insuffisantes"]))
        if cl["desaccord"]:
            st.markdown("##### Les matchs où l'on n'est pas d'accord avec les bookmakers")
            for fid in cl["desaccord"][:5]:
                aa = analyses[fid]
                st.caption(f"- {aa['dom']} — {aa['ext']} : écart de {100*aa['max_desaccord']:.0f} points avec eux")
        ctx = glob["contexte_saison"]
        if ctx["incoherences"]:
            st.markdown("##### Ce qui paraît bizarre dans le contexte de la saison")
            for inc in ctx["incoherences"]:
                st.markdown(f'<div class="enc a">⚠ {inc}</div>', unsafe_allow_html=True)
        else:
            st.markdown('<div class="enc v">✓ Rien de bizarre : les enjeux correspondent bien aux classements.</div>',
                        unsafe_allow_html=True)