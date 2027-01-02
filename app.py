"""
QuantFoot v19 — Interface Streamlit (SANS cotes).
"""
import json
import time
from datetime import date

import streamlit as st

import quantfoot as qf

st.set_page_config(page_title="QuantFoot", page_icon="⚽", layout="wide")

if not hasattr(qf, "diagnostic_match") or not hasattr(qf, "performance_par_niveau"):
    st.error("**Le moteur et l'affichage ne sont pas la même version.**")
    st.write("Fichier chargé :", getattr(qf, "__file__", "inconnu"))
    st.stop()

qf_ver = getattr(qf, "__version__", "inconnue")
if qf_ver.split(".")[0] != "19":
    st.warning(f"Moteur {qf_ver} détecté, cette app attend la v19.x.")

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

for k in ("matchs", "source", "verif", "futurs", "tests", "analyses", "approfondi",
          "_verif_cache", "_avertissements", "_modeles", "_api"):
    st.session_state.setdefault(k, {} if k in ("analyses", "approfondi", "_verif_cache", "_modeles") else None)
st.session_state.setdefault("_avertissements", [])
st.session_state.setdefault("_cancel_batch", False)

try:
    CLE = st.secrets["API_FOOTBALL_KEY"]
except Exception:
    CLE = ""


def badge_enjeu(e, nom):
    if not e:
        return f'<span class="enj bas">{nom} : enjeu inconnu</span>'
    cls = "haut" if e["score"] >= 70 else "moy" if e["score"] >= 40 else "bas"
    mot = "beaucoup" if e["score"] >= 70 else "un peu" if e["score"] >= 40 else "peu"
    return f'<span class="enj {cls}">{nom} a {mot} à jouer ({e["score"]:.0f}/100)</span>'


def badge_perf(perf, tier, nom):
    if not perf or not tier or not perf.get(tier):
        return ""
    b = perf[tier]
    if b["n"] < 3:
        return ""
    return f'<span class="perf">{nom} gagne {b["taux_victoire"]:.0f} % contre ce niveau</span>'


def phrase_simple(a, dom, ext):
    if not a.get("modele"):
        return f"On n'a pas encore assez de matchs pour comparer {dom} et {ext}."
    P = a["modele"]
    ecart = P["ecart"]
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
    ed, ee = a.get("enjeu_dom"), a.get("enjeu_ext")
    if ed and ee:
        if abs(ed["score"] - ee["score"]) >= 30:
            g, f = (dom, ext) if ed["score"] > ee["score"] else (ext, dom)
            parts.append(f"{g} joue gros, {f} beaucoup moins.")
        elif ed["score"] >= 70 and ee["score"] >= 70:
            parts.append("Les deux équipes ont beaucoup à jouer : match à forte tension.")
    hh = a.get("h2h")
    if hh:
        parts.append(f"Confrontations : {hh['vict_dom']}v {hh['nuls']}n {hh['vict_ext']}d.")
    fav_map = {"1": f"{dom} gagne", "N": "le match nul", "2": f"{ext} gagne"}
    parts.append(
        f"Verdict : {fav_map.get(a['favori'], a['favori'])}, "
        f"avec {100*a['confiance']:.0f} % de probabilité pour cette issue."
    )
    return " ".join(parts)


def _progress_update(bar, txt, i, n, t0):
    frac = (i + 1) / max(n, 1)
    bar.progress(min(1.0, frac))
    if frac > 0.05:
        elapsed = time.time() - t0
        reste = elapsed * (1 - frac) / max(frac, 1e-6)
        eta = f"~{int(reste)} s" if reste < 60 else f"~{int(reste/60)} min {int(reste%60)} s"
        txt.text(f"Traitement {i+1}/{n} — reste {eta}")
    else:
        txt.text(f"Traitement {i+1}/{n}…")


# ═══════════════════════════ SIDEBAR ═══════════════════════════
with st.sidebar:
    st.markdown('<div class="lat">Comment on calcule</div>', unsafe_allow_html=True)
    n_forme = st.slider("Matchs regardés pour juger la forme", 4, 30, 12, 1)
    avantage = st.slider("Bonus domicile", 1.0, 1.5, 1.12, 0.01)
    prudence = st.slider("Ne pas surréagir (petit échantillon)", 1, 20, 6, 1)
    doute = st.checkbox("Incertitude (Negative Binomial)", True)

    with st.expander("Réglages avancés", expanded=False):
        use_dc = st.checkbox("Correction Dixon-Coles", True)
        use_split = st.checkbox("Séparer domicile / extérieur", False)
        demi_vie = st.slider("Demi-vie de la forme (jours)", 0, 180, 60, 10)
        utiliser_h2h = st.checkbox("Confrontations directes", True)
        poids_h2h = st.slider("Poids H2H (en buts)", 0.0, 0.40, 0.15, 0.05)
        utiliser_enjeu = st.checkbox("Enjeu (titre, maintien…)", False)
        poids_enjeu = st.slider("Poids enjeu (en buts)", 0.0, 0.30, 0.10, 0.05,
                                disabled=not utiliser_enjeu)
        places_europe = st.number_input("Places Europe", 1, 10, 5, 1)
        nb_relegues = st.number_input("Relégués", 1, 8, 3, 1)

    st.markdown('<div class="lat">Contrôle</div>', unsafe_allow_html=True)
    if st.button("Tester que les calculs sont justes", use_container_width=True):
        st.session_state.tests = qf.verifications()
    if st.button("Vider le cache", use_container_width=True):
        for f in qf.CACHE.glob("*.json"):
            try:
                f.unlink()
            except OSError:
                pass
        st.success("Cache vidé.")
    if st.button("Effacer les analyses", use_container_width=True):
        st.session_state.analyses = {}
        st.session_state.approfondi = {}
        st.session_state["_avertissements"] = []
        st.success("Effacé.")

    api_obj = st.session_state.get("_api")
    if api_obj is not None and getattr(api_obj, "restantes", None) is not None:
        q = api_obj.restantes
        st.caption(f"Requêtes API restantes : **{q}**")
        if q < 20:
            st.warning("Quota presque épuisé.")

reglages = (n_forme, avantage, prudence, doute, use_dc, use_split, demi_vie,
            utiliser_h2h, poids_h2h, utiliser_enjeu, poids_enjeu,
            places_europe, nb_relegues)

st.markdown('<div class="marque">Quant<span>Foot</span></div>', unsafe_allow_html=True)
st.markdown('<div class="sous">Qui va gagner, et pourquoi. Basé uniquement sur les données sportives.</div>',
            unsafe_allow_html=True)

if st.session_state.tests:
    T = st.session_state.tests
    ok = sum(1 for t in T if t["ok"])
    st.markdown(
        f'<div class="enc {"v" if ok==len(T) else "r"}"><b>{ok} tests sur {len(T)} passent.</b> '
        f'{"Invariants mathématiques respectés." if ok==len(T) else "Un invariant est cassé."}</div>',
        unsafe_allow_html=True)
    with st.expander("Voir le détail"):
        st.dataframe(T, use_container_width=True, hide_index=True)

tab1, tab2, tab3, tab4, tab5 = st.tabs(
    ["① Matchs du jour", "② Le modèle a-t-il raison ?", "③ Comprendre",
     "④ Le match en profondeur", "⑤ Fiabilité & alertes"])

# ══════════════════════ ① ══════════════════════
with tab1:
    st.markdown("### Les matchs du jour")
    c1, c2 = st.columns([1, 2])
    with c1:
        jour = st.date_input("Date", value=date.today())
    with c2:
        st.write("")
        if st.button("Voir les matchs", type="primary", use_container_width=True):
            if not CLE:
                st.error("Clé API-Football manquante.")
            else:
                with st.spinner("Récupération…"):
                    try:
                        api = qf.ApiFootball(CLE)
                        st.session_state.futurs = api.matchs_du_jour(jour.strftime("%Y-%m-%d"))
                        st.session_state["_date_chargement"] = jour.isoformat()
                        st.session_state["_api"] = api
                        st.session_state.analyses = {}
                        st.session_state.approfondi = {}
                        st.session_state["_avertissements"] = []
                        st.success(f"{len(st.session_state.futurs)} matchs trouvés.")
                    except qf.Erreur as e:
                        st.error(str(e))

    F = st.session_state.futurs or []
    if F and st.session_state.get("_date_chargement") != jour.isoformat():
        st.info("La date a changé. Clique sur « Voir les matchs » pour actualiser.")

    if not F:
        st.info("Choisis une date puis clique sur « Voir les matchs ».")
    else:
        pays = sorted({(x.get("league") or {}).get("country", "?") for x in F})
        f1, f2, f3 = st.columns(3)
        with f1:
            fp = st.selectbox("Pays", ["Tous"] + pays)
        with f2:
            comps = sorted({
                (x.get("league") or {}).get("name", "?") for x in F
                if fp == "Tous" or (x.get("league") or {}).get("country") == fp
            })
            fc = st.selectbox("Championnat", ["Toutes"] + comps, key=f"fc_{fp}")
        with f3:
            recherche = st.text_input("Rechercher une équipe")

        filtres = [
            x for x in F
            if (fp == "Tous" or (x.get("league") or {}).get("country") == fp)
            and (fc == "Toutes" or (x.get("league") or {}).get("name") == fc)
        ]
        if recherche:
            r = recherche.lower()
            filtres = [
                m for m in filtres
                if r in (((m.get("teams") or {}).get("home") or {}).get("name") or "").lower()
                or r in (((m.get("teams") or {}).get("away") or {}).get("name") or "").lower()
            ]

        st.markdown(f"**{len(filtres)} matchs** correspondent.")

        col_a, col_b = st.columns([3, 1])
        with col_a:
            lancer = st.button(f"Analyser ces {len(filtres)} matchs", use_container_width=True)
        with col_b:
            if st.button("Annuler", use_container_width=True):
                st.session_state["_cancel_batch"] = True

        if lancer:
            st.session_state["_cancel_batch"] = False
            api = st.session_state.get("_api") or qf.ApiFootball(CLE)
            modeles = {}
            avertissements = []
            ligues_vues, classements = set(), {}
            bar, txt = st.progress(0), st.empty()
            t0 = time.time()

            for i, m in enumerate(filtres):
                if st.session_state.get("_cancel_batch"):
                    st.warning("Annulé.")
                    break
                lg = m.get("league") or {}
                k = (lg.get("id"), lg.get("season"))
                if lg.get("id") and lg.get("season") and k not in ligues_vues:
                    ligues_vues.add(k)
                    modele = qf.ModeleButs(
                        prudence, avantage, n_forme, doute,
                        rho=qf.DIXON_COLES_RHO if use_dc else 0.0,
                        split_home_away=use_split, demi_vie_jours=demi_vie,
                    )
                    modeles[k] = modele
                    try:
                        txt.text(f"Lecture saison : {lg.get('name')}…")
                        for mx in qf.matchs_termines_depuis_api(api.saison(*k)):
                            if mx["date"] >= jour.isoformat():
                                continue
                            modele.enregistrer(mx["dom"], mx["ext"], mx["bd"], mx["be"], mx["date"])
                        txt.text(f"Classement : {lg.get('name')}…")
                        try:
                            classements[k] = api.classement(*k)
                        except qf.Erreur as e2:
                            classements[k] = None
                            avertissements.append(f"Classement {lg.get('name')} indisponible : {e2}")
                    except qf.Erreur as e:
                        classements[k] = None
                        avertissements.append(f"{lg.get('name')} · saison indisponible : {e}")
                _progress_update(bar, txt, i, len(filtres), t0)

            bar.progress(0)
            txt.text("Confrontations directes…")
            t0 = time.time()
            analyses = {}

            for i, m in enumerate(filtres):
                if st.session_state.get("_cancel_batch"):
                    break
                fx = m.get("fixture") or {}
                t = m.get("teams") or {}
                lg = m.get("league") or {}
                fid = fx.get("id")
                if fid is None:
                    continue
                hid = (t.get("home") or {}).get("id")
                aid = (t.get("away") or {}).get("id")
                h2h_brut = []
                if utiliser_h2h and hid and aid:
                    try:
                        h2h_brut = api.h2h(hid, aid, 10)
                    except qf.Erreur:
                        h2h_brut = []
                modele = modeles.get((lg.get("id"), lg.get("season"))) or qf.ModeleButs()
                a = qf.analyser_match(
                    modele,
                    (t.get("home") or {}).get("name", "?"),
                    (t.get("away") or {}).get("name", "?"),
                    date_match=str(fx.get("date") or "")[:10],
                    h2h_brut=h2h_brut, hid=hid, aid=aid,
                    utiliser_h2h=utiliser_h2h, poids_h2h=poids_h2h,
                    classement_brut=classements.get((lg.get("id"), lg.get("season"))),
                    type_ligue=lg.get("type", "League"),
                    utiliser_enjeu=utiliser_enjeu, poids_enjeu=poids_enjeu,
                    places_europe=int(places_europe), nb_relegues=int(nb_relegues),
                )
                a["_meta"] = {"hid": hid, "aid": aid, "lid": lg.get("id"), "sea": lg.get("season")}
                analyses[fid] = a
                _progress_update(bar, txt, i, len(filtres), t0)

            bar.empty()
            txt.empty()
            st.session_state.analyses = analyses
            st.session_state["_modeles"] = modeles
            st.session_state["_reglages_analyse"] = reglages
            st.session_state["_jour_analyse"] = jour.isoformat()
            st.session_state["_avertissements"] = avertissements
            st.success(f"{sum(1 for a in analyses.values() if a['modele'])} pronostics calculés.")

        analyses = st.session_state.analyses or {}
        for message in st.session_state.get("_avertissements", []):
            st.warning(message)

        if analyses and (st.session_state.get("_reglages_analyse") != reglages
                         or st.session_state.get("_jour_analyse") != jour.isoformat()):
            st.warning("Résultats obsolètes (réglages ou date modifiés). Relance l'analyse.")

        if not analyses:
            st.info("Clique sur « Analyser ces matchs » pour voir les pronostics.")
        else:
            c1, c2 = st.columns([2, 1])
            with c1:
                tri = st.selectbox("Trier par", ["Ordre d'origine", "Confiance", "Écart de niveau", "Clarté"])

            def _serialize(modele_dict):
                """Sérialisation propre (Force → dict)."""
                out = {}
                for k, v in modele_dict.items():
                    if k == "force_dom" and v is not None:
                        out[k] = {
                            "attaque": v.attaque, "defense": v.defense,
                            "matchs": v.matchs, "forme": v.forme,
                        }
                    elif k == "force_ext" and v is not None:
                        out[k] = {
                            "attaque": v.attaque, "defense": v.defense,
                            "matchs": v.matchs, "forme": v.forme,
                        }
                    else:
                        out[k] = v
                return out

            with c2:
                st.write("")
                out = {}
                for fid, a in analyses.items():
                    out[str(fid)] = {}
                    for k, v in a.items():
                        if k.startswith("_"):
                            continue
                        if k == "modele" and v:
                            out[str(fid)][k] = _serialize(v)
                        elif k == "modele_sans_correctifs" and v:
                            out[str(fid)][k] = _serialize(v)
                        else:
                            out[str(fid)][k] = v
                out["_meta_export"] = {
                    "version": qf.__version__,
                    "date_analyse": date.today().isoformat(),
                    "reglages": {
                        "n_forme": n_forme, "avantage": avantage, "prudence": prudence,
                        "doute": doute, "use_dc": use_dc, "use_split": use_split,
                        "demi_vie": demi_vie, "utiliser_h2h": utiliser_h2h,
                        "poids_h2h": poids_h2h, "utiliser_enjeu": utiliser_enjeu,
                        "poids_enjeu": poids_enjeu,
                    },
                }
                st.download_button(
                    "Télécharger JSON",
                    json.dumps(out, default=str, ensure_ascii=False, indent=2),
                    file_name=f"quantfoot_{date.today()}.json",
                    mime="application/json",
                    use_container_width=True,
                )

            if tri == "Confiance":
                filtres = sorted(
                    filtres,
                    key=lambda m: (analyses.get((m.get("fixture") or {}).get("id")) or {}).get("confiance") or -1,
                    reverse=True,
                )
            elif tri == "Écart de niveau":
                filtres = sorted(
                    filtres,
                    key=lambda m: abs(
                        ((analyses.get((m.get("fixture") or {}).get("id")) or {}).get("modele") or {}).get("ecart", 0)
                    ),
                    reverse=True,
                )
            elif tri == "Clarté":
                filtres = sorted(
                    filtres,
                    key=lambda m: (analyses.get((m.get("fixture") or {}).get("id")) or {}).get("clarte") or -1,
                    reverse=True,
                )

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
                niv_simple = {
                    "déséquilibré": "écart énorme",
                    "avantage net": "avantage clair",
                    "léger avantage": "petit avantage",
                    "équilibré": "match serré",
                    "—": "—",
                }.get(niv_label, niv_label)
                tags = badge_enjeu(a.get("enjeu_dom"), hnom) + badge_enjeu(a.get("enjeu_ext"), anom)
                tags += badge_perf(a.get("perf_dom"), a.get("tier_adv_dom"), hnom)
                tags += badge_perf(a.get("perf_ext"), a.get("tier_adv_ext"), anom)
                hh = a.get("h2h")
                if hh and hh.get("bete_noire"):
                    qui = hnom if hh["bete_noire"]["cote"] == "dom" else anom
                    tags += f'<span class="h2h-tag">{qui} domine ce duel</span>'
                pd_, pe_ = a.get("progression_dom"), a.get("progression_ext")
                if pd_ and pd_["classe"] != "flat":
                    tags += f'<span class="tend {pd_["classe"]}">{hnom} {"monte" if pd_["classe"]=="up" else "baisse"}</span>'
                if pe_ and pe_["classe"] != "flat":
                    tags += f'<span class="tend {pe_["classe"]}">{anom} {"monte" if pe_["classe"]=="up" else "baisse"}</span>'
                st.markdown(
                    f'<div class="match-card"><div style="font-size:1.05rem;font-weight:700">'
                    f'{hnom} — {anom}<span class="niveau-tag {niv_cls}">{niv_simple}</span></div>'
                    f'<div style="color:var(--discret);font-size:.8rem;margin:3px 0 6px">{heure} · '
                    f'{lg.get("country","")} · {lg.get("name","")}</div><div>{tags}</div></div>',
                    unsafe_allow_html=True,
                )
                if not a.get("modele"):
                    st.caption(a.get("motif", "Impossible d'analyser ce match."))
                    continue
                P = a["modele"]
                ch = a["affiche"]
                c1, c2, c3 = st.columns(3)
                c1.markdown(
                    f'<div class="ch h"><b>{hnom} gagne</b><div class="bar">'
                    f'<i style="width:{100*ch["1"]:.0f}%;background:var(--vert)"></i></div>'
                    f'{100*ch["1"]:.0f} %</div>', unsafe_allow_html=True)
                c2.markdown(
                    f'<div class="ch n"><b>Match nul</b><div class="bar">'
                    f'<i style="width:{100*ch["N"]:.0f}%;background:var(--ambre)"></i></div>'
                    f'{100*ch["N"]:.0f} %</div>', unsafe_allow_html=True)
                c3.markdown(
                    f'<div class="ch a"><b>{anom} gagne</b><div class="bar">'
                    f'<i style="width:{100*ch["2"]:.0f}%;background:var(--bleu)"></i></div>'
                    f'{100*ch["2"]:.0f} %</div>', unsafe_allow_html=True)
                st.markdown(
                    f'<div style="font-size:.88rem;margin:6px 0;padding:9px 12px;'
                    f'background:#f7f9f7;border-radius:8px">{phrase_simple(a, hnom, anom)}</div>',
                    unsafe_allow_html=True)
                with st.expander("En savoir plus"):
                    d1, d2, d3, d4 = st.columns(4)
                    d1.metric("Buts attendus", f"{P['buts_dom']:.1f} – {P['buts_ext']:.1f}")
                    d2.metric("Écart de niveau", f"{abs(P['ecart']):.1f} but")
                    d3.metric("3 buts ou plus", f"{100*P['plus_2_5']:.0f} %")
                    d4.metric("Clarté", f"{100*a.get('clarte', 0):.0f} pts",
                              help="Séparation entre le 1er et le 2e scénario. Plus c'est haut, plus le pronostic est net.")
                    ed, ee = a.get("enjeu_dom"), a.get("enjeu_ext")
                    if ed or ee:
                        st.markdown("**Enjeu**")
                        for nom, e in ((hnom, ed), (anom, ee)):
                            if e:
                                st.caption(
                                    f"{nom} : {e['score']:.0f}/100 — {e['libelle']} "
                                    f"({e['position']}ᵉ, {e['points']} pts, {e['matchs_restants']} restants).")
                            else:
                                st.caption(f"{nom} : classement indisponible.")
                    if hh:
                        st.markdown(
                            f"**Confrontations ({hh['n']})** : {hh['vict_dom']}–{hh['nuls']}–{hh['vict_ext']} · "
                            f"buts {hh['buts_dom_par_match']}–{hh['buts_ext_par_match']} · "
                            f"âge moyen {hh['age_moyen_ans']} ans")

# ══════════════════════ ② ══════════════════════
with tab2:
    st.markdown("### Est-ce que ce modèle a déjà eu raison ?")
    st.markdown(
        '<div class="enc p"><b>Comment on teste.</b> On rejoue une saison passée, '
        'match par match, sans jamais regarder le futur. Comparaison contre 3 baselines '
        'et 3 métriques (log-loss, Brier, RPS).</div>',
        unsafe_allow_html=True)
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
            except qf.Erreur as e:
                st.error(str(e))

    if st.session_state.matchs:
        M = st.session_state.matchs
        st.markdown(f"**{st.session_state.source}** — {len(M)} matchs.")
        part = st.slider(
            "Part de la saison pour apprendre", 40, 80, 60, 5,
            help="Le modèle apprend sur cette part, puis on le teste sur le reste."
        ) / 100
        if st.button("Lancer le test", type="primary", use_container_width=True):
            cle = (code, saison, round(part, 2), prudence, round(avantage, 2), n_forme, doute,
                   use_dc, use_split, demi_vie)
            cache = st.session_state._verif_cache
            if cle in cache:
                st.session_state.verif = cache[cle]
            else:
                bar, txt = st.progress(0.0), st.empty()

                def _prog(i, n):
                    bar.progress(min(1.0, i / n))
                    txt.text(f"Match {i+1} sur {n}")

                V = qf.verifier_sur_saison(
                    M, prudence, avantage, n_forme, doute, part,
                    progression=_prog,
                    rho=qf.DIXON_COLES_RHO if use_dc else 0.0,
                    split_home_away=use_split, demi_vie_jours=demi_vie,
                )
                cache[cle] = V
                st.session_state.verif = V
                bar.empty()
                txt.empty()

        V = st.session_state.verif
        if V and not V.get("ok"):
            st.error(V.get("phrase"))
        elif V and V.get("ok"):
            st.markdown(
                f'<div class="enc {"v" if V["gain_ll"] > 0 else "a"}">'
                f'<b>{V["phrase"]}</b></div>',
                unsafe_allow_html=True)
            st.markdown(f"Test sur **{V['n_test']} matchs** (saison : {V['n']}).")

            k = st.columns(4)
            k[0].metric("Log-loss modèle", f"{V['test']['ll']:.3f}",
                        delta=f"vs hasard {V['test']['ll']-V['hasard']:+.3f}",
                        delta_color="inverse" if V['gain_ll'] < 0 else "normal")
            k[1].metric("Brier modèle", f"{V['test']['brier']:.3f}")
            k[2].metric("RPS modèle", f"{V['test']['rps']:.3f}" if V['test']['rps'] else "—")
            k[3].metric("Réussite", f"{V['test']['reussite']:.1f} %")

            st.markdown("#### Comparaison aux baselines")
            st.dataframe(
                [{
                    "Méthode": nom,
                    "Log-loss": b["ll"],
                    "Brier": b["brier"],
                    "RPS": b["rps"] if b["rps"] else "—",
                    "Réussite %": b["reussite"],
                    "n": b["n"],
                } for nom, b in V["baselines"].items()],
                use_container_width=True, hide_index=True,
            )

            st.markdown("#### Calibration (le modèle tient-il ses promesses ?)")
            st.markdown(
                f'<div class="enc">{qf.phrase_calibration(V["calibration"], V["ecart_calibration"])}</div>',
                unsafe_allow_html=True)
            st.dataframe(
                [{
                    "Tranche": c["tranche"],
                    "Matchs": c["n"],
                    "Annoncé": f"{100*c['annonce']:.0f} %",
                    "Observé": f"{100*c['observe']:.0f} %",
                    "IC 95 %": f"[{100*c['ic_bas']:.0f}–{100*c['ic_haut']:.0f}] %",
                    "Écart": f"{100*c['ecart']:+.0f} pts",
                    "Fiable": "oui" if c["fiable"] else "non",
                } for c in V["calibration"]],
                use_container_width=True, hide_index=True,
            )
            st.caption("Une ligne avec moins de 15 matchs ne veut rien dire. "
                       "L'intervalle de confiance (Wilson 95 %) dit si l'écart est significatif.")

            with st.expander("Détail match par match"):
                st.dataframe(
                    [{"Date": x["date"], "Match": f"{x['dom']} — {x['ext']}",
                      "Score": x["score"], "Choix": x["choix"],
                      "Réussi": "oui" if x["gagne"] else "non",
                      "Probabilité": f"{100*x['confiance']:.0f} %"}
                     for x in V["lignes"][-200:]],
                    use_container_width=True, hide_index=True,
                )
    else:
        st.info("Choisis un championnat, une saison, puis clique sur « Charger la saison ».")

# ══════════════════════ ③ ══════════════════════
with tab3:
    st.markdown("### Comprendre, en neuf phrases simples")
    for cls, txt in [
        ("", "<b>1 · Notre modèle utilise uniquement les données sportives.</b> Pas de cotes. "
             "Juste les buts, les classements, les confrontations."),
        ("v", "<b>2 · Les anciennes rencontres comptent, mais peu.</b> Une rivalité de 2019 ne "
              "ressemble pas à celle d'aujourd'hui."),
        ("c", "<b>3 · Ce qu'une équipe a à jouer change son match.</b> On te le montre, "
              "on ne l'utilise pas par défaut."),
        ("c", "<b>4 · Le palmarès d'un entraîneur n'est pas son talent.</b> On affiche un constat, "
              "pas une note."),
        ("c", "<b>5 · Une équipe peut être forte contre les petits et faible contre les gros.</b> "
              "On te montre ses résultats séparés."),
        ("p", "<b>6 · La forme récente compte plus que la forme ancienne.</b> "
              "Un match d'il y a 60 jours pèse moitié moins qu'un match d'hier."),
        ("a", "<b>7 · Les scores serrés sont plus fréquents que prévu.</b> "
              "Notre modèle corrige avec Dixon-Coles."),
        ("r", "<b>8 · Un écart de niveau ne garantit pas la victoire.</b> Le football reste imprévisible."),
        ("", "<b>Ici, on n'encourage aucun pari.</b> L'application explique et mesure."),
    ]:
        st.markdown(f'<div class="enc {cls}">{txt}</div>', unsafe_allow_html=True)

# ══════════════════════ ④ ══════════════════════
with tab4:
    st.markdown("### Le match en profondeur")
    analyses = st.session_state.analyses or {}
    opts = {
        str(fid): f"{a['dom']} — {a['ext']}"
        for fid, a in analyses.items() if a.get("modele")
    }
    if not opts:
        st.info("Analyse d'abord des matchs dans l'onglet ①.")
    else:
        sel = st.selectbox("Choisis un match", list(opts), format_func=lambda k: opts[k])
        a = analyses[int(sel)]
        meta = a.get("_meta") or {}
        modeles = st.session_state.get("_modeles") or {}
        modele_du_match = modeles.get((meta.get("lid"), meta.get("sea")))

        st.markdown("#### Qui gagne contre qui ?")
        c1, c2 = st.columns(2)
        for col, nom, perf, tier, adv in (
            (c1, a["dom"], a.get("perf_dom"), a.get("tier_adv_dom"), a["ext"]),
            (c2, a["ext"], a.get("perf_ext"), a.get("tier_adv_ext"), a["dom"]),
        ):
            with col:
                if perf and any(perf.values()):
                    col.markdown(f"**{nom}** — l'adversaire du jour ({adv}) est dans le "
                                 f"{tier or 'groupe inconnu'}")
                    for t in qf.TIERS:
                        b = perf[t]
                        lib = {"haut": "contre les grosses",
                               "milieu": "contre les moyennes",
                               "bas": "contre les petites"}[t]
                        if b:
                            marque = " ◀ aujourd'hui" if t == tier else ""
                            col.caption(f"{lib} : {b['taux_victoire']:.0f} % V, "
                                        f"{b['pts_par_match']:.1f} pts/m sur {b['n']}{marque}")
                        else:
                            col.caption(f"{lib} : pas assez de matchs")
                else:
                    col.info(f"Pas assez de matchs pour juger {nom}.")

        st.markdown("#### Enjeu")
        ed, ee = a.get("enjeu_dom"), a.get("enjeu_ext")
        if ed or ee:
            c1, c2 = st.columns(2)
            for col, nom, e in ((c1, a["dom"], ed), (c2, a["ext"], ee)):
                with col:
                    if e:
                        col.metric(nom, f"{e['score']:.0f}/100", help=e["libelle"])
                        col.caption(f"{e['libelle']} · {e['position']}ᵉ, {e['points']} pts, "
                                    f"{e['matchs_restants']} restants")
                        col.caption(f"Maintien {e['detail']['maintien']:.0f} · "
                                    f"Titre {e['detail']['titre']:.0f} · "
                                    f"Europe {e['detail']['europe']:.0f}")
                    else:
                        col.info(f"Classement indisponible pour {nom}.")
            phrase = qf.phrase_enjeu(a["dom"], a["ext"], ed, ee)
            if phrase:
                st.markdown(f'<div class="enc c">{phrase}</div>', unsafe_allow_html=True)
            if utiliser_enjeu:
                st.caption(f"Effet appliqué : {a.get('delta_enjeu', 0):+.2f} (poids {poids_enjeu}).")
            else:
                st.caption("Effet sur le modèle désactivé (information seule).")
        else:
            st.info("Classement indisponible.")

        st.markdown("#### Forme")
        c1, c2 = st.columns(2)
        for col, nom, pr in ((c1, a["dom"], a.get("progression_dom")),
                             (c2, a["ext"], a.get("progression_ext"))):
            with col:
                if pr:
                    col.metric(nom, pr["tendance"], delta=f"{pr['delta_pts']:+.1f} pts/m",
                               delta_color="normal" if pr["delta_pts"] >= 0 else "inverse")
                    col.caption(f"{pr['recent']['pts_par_match']:.1f} pts/m sur {pr['n']} derniers · "
                                f"avant {pr['precedent']['pts_par_match']:.1f}")
                else:
                    col.info(f"Historique insuffisant pour {nom}.")

        st.markdown("#### Confrontations")
        hh = a.get("h2h")
        if hh:
            st.markdown(
                f'<div class="enc p"><b>{hh["vict_dom"]} – {hh["nuls"]} – {hh["vict_ext"]}</b> '
                f'({hh["n"]} matchs). Buts {hh["buts_dom_par_match"]} – {hh["buts_ext_par_match"]} · '
                f'âge moyen {hh["age_moyen_ans"]} ans.</div>', unsafe_allow_html=True)
            for d in hh["derniers"]:
                st.caption(f"{d['date']} · {a['dom']} {d['score']} {a['ext']}")
            if a.get("delta_h2h"):
                st.caption(f"Effet appliqué : {a['delta_h2h']:+.2f} (poids {poids_h2h}).")
        else:
            st.info("Aucune confrontation directe trouvée.")

        appr = (st.session_state.approfondi or {}).get(int(sel))
        if st.button("Charger coachs, stratégie & cartons", type="primary"):
            api = st.session_state.get("_api") or qf.ApiFootball(CLE)
            moy = a.get("_moy_pts") or qf.MOYENNE_LIGUE_DEFAUT
            with st.spinner("Lecture des stats…"):
                appr = qf.charger_approfondi(
                    api, modele_du_match, a["dom"], a["ext"],
                    meta.get("hid"), meta.get("aid"), meta.get("lid"), meta.get("sea"),
                    date_ref=a.get("date") or str(date.today()),
                    moyenne_pts=moy,
                    utiliser_h2h=utiliser_h2h, poids_h2h=poids_h2h,
                )
                st.session_state.approfondi = {
                    **(st.session_state.approfondi or {}), int(sel): appr,
                }

        if appr:
            st.markdown("#### Entraîneurs")
            c1, c2 = st.columns(2)
            for col, nom, c in ((c1, a["dom"], appr.get("coach_dom")),
                                (c2, a["ext"], appr.get("coach_ext"))):
                with col:
                    if c and c.get("indice") is not None:
                        col.metric(f"{nom} — {c['nom']}", f"{c['indice']:.0f}/100")
                        b = c["bilan"]
                        col.caption(f"En poste depuis {c['depuis_ans']} an(s) · "
                                    f"{b['victoires']}V {b['nuls']}N {b['defaites']}D · "
                                    f"{b['pts_par_match']:.2f} pts/m")
                        col.progress(min(1.0, c["indice"] / 100))
                    else:
                        col.info(f"Entraîneur de {nom} : indisponible.")

            st.markdown("#### Stratégie")
            c1, c2 = st.columns(2)
            for col, nom, pf in ((c1, a["dom"], appr["profil_dom"]),
                                 (c2, a["ext"], appr["profil_ext"])):
                with col:
                    if pf:
                        col.markdown(f"**{nom}** — {pf['profil']}")
                        col.caption(pf["desc"])
                        col.caption(f"Formation {pf['formation']} · "
                                    f"ratio buts {pf['ratio_buts']} · "
                                    f"clean sheets {pf['clean_sheets_pct']:.0f} %")
                    else:
                        col.info(f"Stats indisponibles pour {nom}.")
            if appr.get("scenario"):
                sc = appr["scenario"]
                st.markdown(f'<div class="enc p"><b>{sc["titre"]}.</b> {sc["description"]}</div>',
                            unsafe_allow_html=True)

            st.markdown("#### Cartons")
            rc = appr.get("cartons")
            if rc:
                st.markdown(
                    f'<div class="risk {rc["classe"]}">'
                    f'<b style="min-width:110px">Risque {rc["niveau"]}</b>'
                    f'<div class="jauge"><i style="width:{rc["score"]:.0f}%"></i></div>'
                    f'<b>{rc["score"]:.0f}/100</b></div>', unsafe_allow_html=True)
                st.caption(f"Jaunes/match : {a['dom']} {rc['jaunes_dom']} · "
                           f"{a['ext']} {rc['jaunes_ext']} · "
                           f"rouges saison : {rc['rouges_dom']} / {rc['rouges_ext']}")
            else:
                st.info("Données cartons indisponibles.")

# ══════════════════════ ⑤ ══════════════════════
with tab5:
    st.markdown("### Ce qu'il faut surveiller aujourd'hui")
    analyses = st.session_state.analyses or {}
    if not analyses:
        st.info("Analyse d'abord des matchs dans l'onglet ①.")
    else:
        modeles = st.session_state.get("_modeles") or {}
        st.markdown("#### Match par match")
        for fid, a in analyses.items():
            if not a.get("modele"):
                continue
            dom, ext = a["dom"], a["ext"]
            meta = a.get("_meta") or {}
            modele = modeles.get((meta.get("lid"), meta.get("sea")))
            diag = qf.diagnostic_match(
                a, dom, ext, modele,
                utiliser_h2h, poids_h2h, utiliser_enjeu, poids_enjeu)
            if diag.get("erreur"):
                st.warning(f"{dom} — {ext} : {diag['erreur']}")
                continue
            with st.expander(f"**{dom} — {ext}**"):
                st.markdown('<div class="diag-section"><h4>1. Cohérence</h4>', unsafe_allow_html=True)
                st.markdown(f"**Statut :** {diag['coherence']['statut']}")
                if diag["coherence"]["contradictions"]:
                    for c in diag["coherence"]["contradictions"]:
                        st.markdown(f'<div class="enc r">⚠ {c}</div>', unsafe_allow_html=True)
                else:
                    st.markdown('<div class="enc v">✓ Cohérent.</div>', unsafe_allow_html=True)
                st.markdown('</div>', unsafe_allow_html=True)

                st.markdown('<div class="diag-section"><h4>2. Sensibilité</h4>', unsafe_allow_html=True)
                if diag["sensibilite"]["variations"]:
                    for v in diag["sensibilite"]["variations"]:
                        st.markdown(f"- {v}")
                else:
                    st.caption("Pronostic stable aux variations de paramètres.")
                st.markdown('</div>', unsafe_allow_html=True)

                st.markdown(
                    f'<div class="diag-section"><h4>3. Risque de fragilité</h4>'
                    f'<p><b>Niveau :</b> {diag["risque"]["niveau"]} '
                    f'(score {diag["risque"]["score"]}/5)</p>', unsafe_allow_html=True)
                if diag["risque"]["raisons"]:
                    for r in diag["risque"]["raisons"]:
                        st.markdown(f"- {r}")
                else:
                    st.markdown('<div class="enc v">✓ Robuste.</div>', unsafe_allow_html=True)
                st.markdown('</div>', unsafe_allow_html=True)

                if diag["scenario_profil"].get("description"):
                    st.markdown(
                        f'<div class="diag-section"><h4>4. Scénario probable</h4>'
                        f'<p>{diag["scenario_profil"]["description"]}</p></div>',
                        unsafe_allow_html=True)

        st.markdown("---")
        st.markdown("#### Vue d'ensemble")
        glob = qf.diagnostic_global(analyses)
        if glob.get("erreur"):
            st.error(glob["erreur"])
        else:
            r = glob["resume"]
            st.markdown(f"**{r['total']} matchs** · {r['avec_modele']} avec pronostic")
            st.markdown(f"Confiance moyenne : **{100*r['confiance_moyenne']:.1f} %** · "
                        f"écart moyen : **{r['ecart_moyen']:.2f} but**")
            cl = glob["clusters"]
            c1, c2, c3 = st.columns(3)
            c1.metric("Favori net", len(cl["favori_net"]))
            c2.metric("Équilibré", len(cl["equilibre"]))
            c3.metric("Données insuffisantes", len(cl["donnees_insuffisantes"]))
            ctx = glob["contexte_saison"]
            if ctx["incoherences"]:
                st.markdown("##### Incohérences")
                for inc in ctx["incoherences"]:
                    st.markdown(f'<div class="enc a">⚠ {inc}</div>', unsafe_allow_html=True)
            else:
                st.markdown('<div class="enc v">✓ Aucune incohérence détectée.</div>',
                            unsafe_allow_html=True)
            if ctx.get("coherences"):
                with st.expander("Points de prudence détectés"):
                    for co in ctx["coherences"]:
                        st.markdown(f"- {co}")