"""QuantFoot v15 — interface. Pronostic toujours affiché, mise jamais conseillée sans mesure."""
import streamlit as st
from datetime import datetime, timedelta
import json

import quantfoot as qf

st.set_page_config(page_title="QuantFoot", page_icon="◆", layout="wide")

_REQUIS = ["QuantFoot", "MDPDoubleBudget", "ModeleForces", "PropLogic", "KB",
           "ajuster", "predire", "corpus_depuis_fixtures", "extraire_cotes",
           "selection_hyperparametres", "validation_walk_forward",
           "rapport_mesure", "audit_equite", "autotests", "Accumulateur", "Journal"]
_manquants = [n for n in _REQUIS if not hasattr(qf, n)]
if _manquants:
    st.error("quantfoot.py n'est pas la version v15.")
    st.write("Symboles manquants :", ", ".join(_manquants))
    st.stop()

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,700;9..144,800&family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;600&display=swap');
:root{--fond:#f4f1e8;--carte:#fffdf7;--encre:#16241e;--mut:#6d7d74;
--vert:#12513a;--vertL:#e2eee7;--vif:#1c8a5b;--ambre:#bd7212;--ambreL:#fbf0d9;
--rouge:#a82f21;--rougeL:#fbe8e4;--bleu:#245f92;--bleuL:#e5eef6;
--violet:#6b3f8f;--trait:#e1d8c6;--ombre:0 1px 2px rgba(22,36,30,.05),0 10px 26px rgba(22,36,30,.07)}
.stApp{background:radial-gradient(1000px 480px at 88% -6%,rgba(189,114,18,.08),transparent 60%),
radial-gradient(860px 420px at 3% 3%,rgba(28,138,91,.07),transparent 58%),var(--fond);color:var(--encre)}
#MainMenu,footer,header[data-testid="stHeader"]{visibility:hidden;height:0}
.block-container{padding-top:1.4rem;padding-bottom:4rem;max-width:1420px}
html,body,[class*="css"]{font-family:'Inter',system-ui,sans-serif}
::-webkit-scrollbar{width:12px;height:12px}
::-webkit-scrollbar-track{background:#ece6d8;border-radius:99px}
::-webkit-scrollbar-thumb{background:linear-gradient(180deg,#1c8a5b,#12513a);border-radius:99px;border:3px solid #ece6d8}
::-webkit-scrollbar-thumb:hover{background:linear-gradient(180deg,#bd7212,#a8560c)}
.entete{display:flex;align-items:flex-end;justify-content:space-between;gap:16px;
padding-bottom:13px;border-bottom:2px solid var(--vert);margin-bottom:18px;flex-wrap:wrap}
.marque{font-family:'Fraunces',Georgia,serif;font-weight:800;font-size:2.35rem;letter-spacing:-.028em;line-height:1;color:var(--vert)}
.marque span{color:var(--ambre)}
.sous{color:var(--mut);font-size:.9rem;margin-top:6px;max-width:66ch}
.bandeau{border-radius:13px;padding:14px 17px;margin-bottom:15px;border-left:5px solid;box-shadow:var(--ombre)}
.bandeau.vert{background:var(--vertL);border-color:var(--vif)}
.bandeau.ambre{background:var(--ambreL);border-color:var(--ambre)}
.bandeau.rouge{background:var(--rougeL);border-color:var(--rouge)}
.bandeau.bleu{background:var(--bleuL);border-color:var(--bleu)}
.bandeau b{display:block;font-size:.97rem;margin-bottom:3px}
.bandeau p{margin:0;font-size:.86rem;line-height:1.55;color:#3a4841}
.carte{background:var(--carte);border:1px solid var(--trait);border-radius:14px;padding:17px 19px;box-shadow:var(--ombre);margin-bottom:14px}
.carte h3{margin:0 0 3px;font-family:'Fraunces',serif;font-size:1.2rem;font-weight:700}
.carte .meta{color:var(--mut);font-size:.78rem;margin-bottom:12px}
.barre{margin:8px 0}
.barre .haut{display:flex;justify-content:space-between;font-size:.82rem;margin-bottom:4px}
.barre .haut span{font-variant-numeric:tabular-nums;font-weight:800}
.piste{height:10px;background:#ece5d5;border-radius:99px;overflow:hidden}
.rempli{height:100%;border-radius:99px;transition:width .5s cubic-bezier(.2,.85,.2,1)}
.grille{display:grid;grid-template-columns:repeat(auto-fit,minmax(126px,1fr));gap:9px;margin:12px 0}
.chiffre{background:var(--fond);border:1px solid var(--trait);border-radius:10px;padding:10px 12px}
.chiffre .lab{font-size:.62rem;text-transform:uppercase;letter-spacing:.08em;color:var(--mut);font-weight:800}
.chiffre .val{font-size:1.26rem;font-weight:800;font-variant-numeric:tabular-nums;margin-top:2px}
.chiffre .val.v{color:var(--vert)}.chiffre .val.a{color:var(--ambre)}
.chiffre .val.b{color:var(--bleu)}.chiffre .val.p{color:var(--violet)}
.verdict{border-radius:11px;padding:13px 15px;margin:12px 0;font-size:.88rem;line-height:1.6;
background:#f1ece0;border:1px solid var(--trait);color:#3a4841}
.verdict .titre{font-weight:800;font-size:.7rem;letter-spacing:.11em;text-transform:uppercase;margin-bottom:5px;color:var(--mut)}
table.tbl{width:100%;border-collapse:collapse;font-size:.83rem;margin:8px 0}
table.tbl th{text-align:left;padding:8px 10px;background:var(--vertL);color:var(--vert);
font-size:.62rem;text-transform:uppercase;letter-spacing:.07em;font-weight:800}
table.tbl td{padding:8px 10px;border-top:1px solid var(--trait);font-variant-numeric:tabular-nums}
.stButton>button{border-radius:10px;font-weight:700;font-size:.86rem;border:1px solid var(--trait);
background:var(--carte);color:var(--encre);padding:.5rem .9rem;transition:all .16s}
.stButton>button:hover{border-color:var(--vert);color:var(--vert);background:var(--vertL);transform:translateY(-1px)}
.stButton>button[kind="primary"]{background:linear-gradient(135deg,#1c8a5b,#12513a);border-color:var(--vert);color:#fff}
.stButton>button[kind="primary"]:hover{background:linear-gradient(135deg,#12513a,#0d3f2c);color:#fff}
div[data-testid="stSidebar"]{background:var(--carte);border-right:1px solid var(--trait)}
.lat{font-size:.65rem;text-transform:uppercase;letter-spacing:.12em;font-weight:800;color:var(--mut);
margin:18px 0 7px;padding-bottom:5px;border-bottom:1px solid var(--trait)}
.stExpander{border:1px solid var(--trait);border-radius:12px;background:var(--carte)}
.stProgress>div>div>div{background:linear-gradient(90deg,#1c8a5b,#bd7212)}
.note{font-size:.78rem;color:var(--mut);line-height:1.55;margin-top:8px}
.vide{text-align:center;padding:40px 20px;color:var(--mut)}
.vide b{display:block;color:var(--encre);font-size:1rem;margin-bottom:5px}
@media(max-width:860px){.marque{font-size:1.9rem}}
</style>
""", unsafe_allow_html=True)

for k, v in {"prepa": None, "modele": None, "sel": None, "matchs": None,
             "analyses": None, "choix": 0}.items():
    st.session_state.setdefault(k, v)

try:
    CLE = st.secrets["API_FOOTBALL_KEY"]
except Exception:
    CLE = ""


@st.cache_resource
def moteur(cle):
    return qf.QuantFoot(cle)


Q = moteur(CLE)

with st.sidebar:
    st.markdown('<div class="lat">Championnat</div>', unsafe_allow_html=True)
    ligue = st.number_input("ID ligue", 1, 9999, 39,
                            help="39 Premier League, 140 Liga, 135 Serie A, 78 Bundesliga, 61 Ligue 1. À confirmer par les noms d'équipes.")
    saison = st.number_input("Saison", 2000, 2100, 2026,
                             help="2026 = saison 2026-2027. Une saison complète contient plus de matchs.")
    date = st.date_input("Date des matchs", value=datetime.today())

    st.markdown('<div class="lat">Budgets API</div>', unsafe_allow_html=True)
    st.metric("Jour restant", Q.api.jour_restant if Q.api.jour_restant is not None else "—")
    st.metric("Minute restant", Q.api.minute_restant if Q.api.minute_restant is not None else "—")
    if st.button("État du compte (gratuit)", use_container_width=True):
        ok, info = Q.api.statut()
        (st.success if ok else st.error)(str(info))
    if st.button("Vider le cache", use_container_width=True):
        st.success(f"{Q.api.vider_cache()} fichiers supprimés")
    if Q.api.erreurs:
        with st.expander("Dernières erreurs"):
            for e in Q.api.erreurs[-6:]:
                st.caption("• " + e)

    st.markdown('<div class="lat">Contrôle du moteur</div>', unsafe_allow_html=True)
    if st.button("Exécuter les 26 tests", use_container_width=True):
        with st.spinner("Tests…"):
            rt = qf.autotests()
        ok = sum(1 for t in rt if t["ok"])
        (st.success if ok == len(rt) else st.error)(f"{ok}/{len(rt)} tests réussis")
        st.dataframe(rt, use_container_width=True, hide_index=True)

st.markdown("""
<div class="entete"><div>
<div class="marque">Quant<span>Foot</span></div>
<div class="sous">Forces estimées conjointement sur toute une ligue. Trois baselines de
comparaison. Validation chronologique disjointe. Aucune mise conseillée sans avantage mesuré.</div>
</div></div>
""", unsafe_allow_html=True)

if not CLE:
    st.markdown("""<div class="bandeau rouge"><b>Clé API-Football requise</b>
    <p>Ajoute <code>API_FOOTBALL_KEY</code> dans les secrets Streamlit.
    Sans clé, aucune donnée réelle n'est accessible.</p></div>""", unsafe_allow_html=True)
    st.stop()

t1, t2, t3, t4 = st.tabs(["① Ligue & modèle", "② Matchs du jour", "③ Mesure", "④ Moteur"])

# ══════════════ 1
with t1:
    st.subheader("Corpus et estimation conjointe")
    st.caption("Un seul appel récupère toute la saison. Les forces sont estimées conjointement "
               "(parameter sharing) : chaque but est pondéré par la force de l'adversaire.")
    if st.button("Charger la ligue", type="primary"):
        with st.spinner("Récupération du corpus…"):
            st.session_state.prepa = Q.preparer_ligue(int(ligue), int(saison))
            st.session_state.modele = None
            st.session_state.sel = None
    prepa = st.session_state.prepa
    if not prepa:
        st.info("Charge une ligue pour commencer.")
    else:
        cov = prepa["couverture"]
        c = st.columns(4)
        c[0].metric("Fixtures", prepa["n_fixtures"])
        c[1].metric("Matchs terminés", prepa["n_termines"])
        c[2].metric("Estimable", "oui" if prepa["estimable"] else "non")
        c[3].metric("Couverture connue", "oui" if cov.get("connu") else "non")
        st.markdown("**Ce que cette ligue fournit réellement** (`coverage`)")
        st.json({k: cov.get(k) for k in ("odds", "injuries", "predictions",
                                         "standings", "stats_fixtures", "lineups", "events")})
        if cov.get("odds") is False:
            st.markdown("""<div class="bandeau ambre"><b>Cotes non couvertes pour cette ligue</b>
            <p>La résolution logique prouve qu'aucun avantage sur le marché ne peut être établi ici.
            Ce n'est pas un échec d'appel : la donnée n'existe pas pour cette compétition.</p>
            </div>""", unsafe_allow_html=True)
        if not prepa["estimable"]:
            st.error(f"{prepa['n_termines']} matchs terminés ; minimum {qf.MIN_MATCHS_FIT}. "
                     "Choisis une saison plus avancée ou une saison complète.")
        else:
            if st.button("Sélectionner ξ et ridge (validation interne)", type="primary"):
                bar, txt = st.progress(0.0), st.empty()
                r = qf.selection_hyperparametres(
                    prepa["corpus"],
                    cb=lambda i, n, x, g: (bar.progress(i / n), txt.text(f"ξ={x} · ridge={g}")))
                bar.empty(); txt.empty()
                st.session_state.sel = r
                if not r.get("ok"):
                    st.error(r.get("motif"))
                else:
                    st.success(f"Retenu : ξ={r['best']['xi']} · ridge={r['best']['ridge']} "
                               f"· log-loss interne={r['best']['ll']}")
                    st.dataframe(r["table"], use_container_width=True, hide_index=True)
            sel = st.session_state.sel
            if sel and sel.get("ok"):
                if st.button("Estimer le modèle final", type="primary"):
                    with st.spinner("MAP conjoint + Hessien…"):
                        try:
                            m = qf.ajuster(prepa["corpus"], ridge=sel["best"]["ridge"],
                                           xi=sel["best"]["xi"], cov=True,
                                           ligue=int(ligue), saison=int(saison))
                            m.sauver()
                            st.session_state.modele = m
                        except qf.Erreur as e:
                            st.error(str(e))
                m = st.session_state.modele or qf.ModeleForces.charger(int(ligue), int(saison))
                if m:
                    st.session_state.modele = m
                    c = st.columns(5)
                    c[0].metric("Matchs", m.n)
                    c[1].metric("Paramètres", m.n_parametres())
                    c[2].metric("Ratio obs/param", round(m.n / m.n_parametres(), 1))
                    c[3].metric("ρ estimé", round(float(m.rho), 5))
                    c[4].metric("Covariance", "oui" if m.cov is not None else "NON")
                    st.caption(f"μ={m.mu:.4f} · avantage domicile={m.h:.4f} · "
                               f"ξ={m.xi} · ridge={m.ridge}")
                    if m.cov is None:
                        st.warning("Hessien non inversible : l'incertitude ne sera pas propagée. "
                                   "Les probabilités seront trop confiantes.")
                    noms = {x["hi"]: x["hn"] for x in prepa["corpus"]}
                    noms.update({x["ai"]: x["an"] for x in prepa["corpus"]})
                    st.dataframe([{"Équipe": noms.get(m.teams[i], m.teams[i]),
                                   "Attaque": round(float(m.a[i]), 4),
                                   "Défense": round(float(m.d[i]), 4)}
                                  for i in range(m.T)],
                                 use_container_width=True, hide_index=True)
                    if st.button("Validation chronologique held-out", type="primary"):
                        bar, txt = st.progress(0.0), st.empty()
                        r = qf.validation_walk_forward(
                            prepa["corpus"], sel["cut"], m.xi, m.ridge,
                            cb=lambda i, n, k: (bar.progress(i / n), txt.text(f"bloc {i}/{n} · {k} matchs")))
                        bar.empty(); txt.empty()
                        if not r.get("ok"):
                            st.error(r.get("motif"))
                        else:
                            st.json({k: r[k] for k in ("n", "ll_heldout", "brier_heldout",
                                                       "ll_uniforme", "propagees", "de", "a")})
                            st.caption(r["lecture"])

# ══════════════ 2
with t2:
    st.subheader("Tous les matchs du jour")
    m = st.session_state.modele
    prepa = st.session_state.prepa
    if not m or not prepa:
        st.info("Estime d'abord le modèle dans l'onglet ①.")
    else:
        if st.button("Charger les matchs du jour", type="primary"):
            with st.spinner("Récupération…"):
                fx, stt = Q.api.matchs_du_jour(date.strftime("%Y-%m-%d"))
                st.session_state.matchs = fx
                st.session_state.analyses = None
        matchs = st.session_state.matchs
        if not matchs:
            st.info("Charge les matchs d'une date.")
        else:
            jouables = [x for x in matchs
                        if (x.get("teams") or {}).get("home", {}).get("id") in m.idx
                        and (x.get("teams") or {}).get("away", {}).get("id") in m.idx]
            st.info(f"{len(matchs)} matchs ce jour · {len(jouables)} dans le championnat modélisé")
            if not jouables:
                st.warning("Aucun match de cette ligue ce jour-là. Change de date ou de championnat.")
            else:
                if st.button(f"Analyser les {len(jouables)} matchs", type="primary"):
                    out, bar = [], st.progress(0.0)
                    for i, x in enumerate(jouables):
                        try:
                            out.append(Q.analyser(x, m, prepa["couverture"]))
                        except qf.Erreur as e:
                            out.append({"erreur": str(e),
                                        "dom": (x.get("teams") or {}).get("home", {}).get("name", "?"),
                                        "ext": (x.get("teams") or {}).get("away", {}).get("name", "?")})
                        bar.progress((i + 1) / len(jouables))
                    bar.empty()
                    st.session_state.analyses = out
                analyses = st.session_state.analyses
                if analyses:
                    ok = [a for a in analyses if "prediction" in a]
                    ko = [a for a in analyses if "prediction" not in a]
                    if ok:
                        st.markdown("**Pronostics**")
                        st.dataframe([{
                            "Heure": str(a["date"])[11:16],
                            "Domicile": a["dom"], "Extérieur": a["ext"],
                            "1 %": a["prediction"]["pct"]["1"],
                            "N %": a["prediction"]["pct"]["N"],
                            "2 %": a["prediction"]["pct"]["2"],
                            "Buts D": a["prediction"]["buts_dom"],
                            "Buts E": a["prediction"]["buts_ext"],
                            "+2,5 %": a["prediction"]["plus25"],
                            "API 1 %": round(100 * a["baseline_api"]["1"], 1) if a["baseline_api"] else None,
                            "Cotes": a["statut_cotes"],
                        } for a in ok], use_container_width=True, hide_index=True)
                    if ko:
                        with st.expander(f"{len(ko)} match(s) non calculé(s)"):
                            for a in ko:
                                st.caption(f"• {a['dom']} — {a['ext']} : {a['erreur']}")
                    if ok:
                        lib = {i: f'{a["dom"]} — {a["ext"]}' for i, a in enumerate(ok)}
                        k = st.selectbox("Détail", list(lib), format_func=lambda i: lib[i])
                        a = ok[k]
                        p = a["prediction"]
                        st.markdown(f'<div class="carte"><h3>{a["dom"]} — {a["ext"]}</h3>'
                                    f'<div class="meta">{a["pays"]} · {a["competition"]} · '
                                    f'{str(a["date"])[:16]}</div>', unsafe_allow_html=True)
                        coul = {"1": "var(--vif)", "N": "var(--ambre)", "2": "var(--bleu)"}
                        for kk, nom in (("1", f'{a["dom"]} gagne'), ("N", "Match nul"),
                                        ("2", f'{a["ext"]} gagne')):
                            v = p["pct"][kk]
                            st.markdown(f"""<div class="barre"><div class="haut"><b>{nom}</b><span>{v} %</span></div>
<div class="piste"><div class="rempli" style="width:{max(v,0.6)}%;background:{coul[kk]}"></div></div></div>""",
                                        unsafe_allow_html=True)
                        st.markdown(f"""<div class="grille">
<div class="chiffre"><div class="lab">Buts attendus D</div><div class="val v">{p['buts_dom']}</div></div>
<div class="chiffre"><div class="lab">Buts attendus E</div><div class="val b">{p['buts_ext']}</div></div>
<div class="chiffre"><div class="lab">Plus de 2,5</div><div class="val a">{p['plus25']} %</div></div>
<div class="chiffre"><div class="lab">Les deux marquent</div><div class="val p">{p['btts']} %</div></div>
</div>""", unsafe_allow_html=True)
                        st.markdown(f'<div class="verdict"><div class="titre">◆ Mise</div>'
                                    f'{a["motif_mise"]}</div>', unsafe_allow_html=True)
                        st.markdown("</div>", unsafe_allow_html=True)
                        if a["baseline_api"]:
                            st.markdown("**Comparaison à la baseline API** (`/predictions`, Poisson sans cotes)")
                            st.markdown("""<table class="tbl"><tr><th>Issue</th><th>Modèle</th><th>API</th><th>Écart</th></tr>"""
                                        + "".join(f'<tr><td>{n}</td><td>{p["pct"][kk]} %</td>'
                                                  f'<td>{100*a["baseline_api"][kk]:.1f} %</td>'
                                                  f'<td>{p["pct"][kk]-100*a["baseline_api"][kk]:+.1f} pts</td></tr>'
                                                  for kk, n in (("1", a["dom"]), ("N", "Nul"), ("2", a["ext"])))
                                        + "</table>", unsafe_allow_html=True)
                        if a["cotes"]:
                            ct = a["cotes"]
                            st.markdown(f'**Marché** — {ct["bookmaker"]} · marge {ct["marge_pct"]} %')
                            st.markdown("""<table class="tbl"><tr><th>Issue</th><th>Cote</th><th>Implicite démarginée</th><th>Modèle</th><th>Écart</th></tr>"""
                                        + "".join(f'<tr><td>{n}</td><td>{ct["cotes"][kk]}</td>'
                                                  f'<td>{100*ct["implicites"][kk]:.1f} %</td>'
                                                  f'<td>{p["pct"][kk]} %</td>'
                                                  f'<td>{a["edge_points"][kk]:+.1f} pts</td></tr>'
                                                  for kk, n in (("1", a["dom"]), ("N", "Nul"), ("2", a["ext"])))
                                        + "</table>", unsafe_allow_html=True)
                            st.caption("Écart = information, pas un conseil. Un écart positif ne "
                                       "démontre pas un avantage : voir l'onglet Mesure.")
                        with st.expander("Diagnostic et logique"):
                            st.json(a["diag"])
                            st.json(a["logique"])
                        with st.expander("Détails du calcul"):
                            st.json(p)
                            st.json({"stats_dom": a["stats_dom"], "stats_ext": a["stats_ext"]})

# ══════════════ 3
with t3:
    st.subheader("Mesure — le seul juge")
    c1, c2 = st.columns(2)
    with c1:
        d0 = st.date_input("Résultats depuis", value=datetime.today() - timedelta(days=7))
    with c2:
        d1 = st.date_input("jusqu'au", value=datetime.today())
    if st.button("Synchroniser les résultats", type="primary"):
        with st.spinner("Récupération des scores terminés…"):
            r = Q.synchroniser(d0.isoformat(), d1.isoformat())
        st.success(f"{r['mis_a_jour']} résultat(s) ajouté(s) · {r['attente']} en attente")
    mes = qf.rapport_mesure(Q.journal, Q.accu)
    st.json({k: mes.get(k) for k in ("n", "ll_modele", "brier", "ll_uniforme",
                                     "buckets_utilisables", "exploitable", "cotes")})
    st.caption(mes.get("message", ""))
    if mes.get("api"):
        st.markdown("**Modèle vs `/predictions`**")
        st.json(mes["api"])
        (st.success if mes["api"]["bat_api"] else st.warning)(mes["api"]["verdict"])
    else:
        st.info("Comparaison à /predictions indisponible : minimum 20 matchs appariés.")
    if mes.get("marche"):
        st.markdown("**Modèle vs marché** — le test décisif")
        st.json(mes["marche"])
        (st.success if mes["marche"]["bat_marche"] else st.error)(mes["marche"]["verdict"])
    else:
        st.markdown("""<div class="bandeau ambre"><b>Comparaison au marché impossible pour l'instant</b>
        <p>L'API ne conserve que 7 jours de cotes. Il faut accumuler les cotes AVANT chaque match,
        puis attendre les résultats. Minimum 30 matchs appariés. Aucune récupération rétroactive
        au-delà de la fenêtre n'est possible.</p></div>""", unsafe_allow_html=True)
    if mes.get("calibration"):
        for kk in qf.OUTCOMES:
            rows = [b for b in mes["calibration"][kk] if b["n"] > 0]
            if not rows:
                continue
            st.markdown(f"**Calibration — issue {kk}** (utilisable si n ≥ {qf.MIN_N_BUCKET})")
            st.dataframe([{"tranche": f"[{b['min']:.1f},{b['max']:.1f}[",
                           "n": b["n"], "k": b["k"], "annoncé": b["p_moy"],
                           "observé": b["freq"], "borne basse": round(b["basse"], 5),
                           "utilisable": b["utilisable"]} for b in rows],
                         use_container_width=True, hide_index=True)
    st.markdown("**Équité par couverture**")
    st.json(qf.audit_equite(Q.journal))
    for l in mes.get("limites", []):
        st.caption("• " + l)

# ══════════════ 4
with t4:
    st.subheader("Moteur — politique et inférences")
    st.markdown("**Politique de cache** — MDP à deux budgets (jour et minute)")
    st.caption(f"Value iteration : {Q.mdp.iterations} itérations sur {len(Q.mdp.etats)} états. "
               "Récompenses = choix de conception déclarés, non mesurés.")
    st.dataframe(Q.mdp.table(), use_container_width=True, hide_index=True)
    if Q.api.journal_appels:
        with st.expander("Dernières décisions d'appel"):
            st.dataframe(Q.api.journal_appels[-20:], use_container_width=True, hide_index=True)
    with st.expander("Base de connaissances logique"):
        st.caption("Chaque clause est une implication. La résolution prouve ou réfute, "
                   "elle ne suppose pas.")
        for c in qf.KB:
            st.code(" ∨ ".join(("¬" if l[0] == "neg" else "") + l[1] for l in c), language="text")
    with st.expander("Ce que cette API ne permet pas"):
        st.markdown("""
- **Backtest marché sur historique long** : `/odds` ne conserve que 7 jours.
- **Backtest du live** : `/odds/live` ne conserve aucun historique.
- **Vrai xG** : pas de coordonnées de tir dans les statistiques disponibles.
- **Compositions comme feature pré-match** : publiées 20 à 40 min avant, parfois après.
- **Blessures sans fuite pour un match passé** : pas de date de publication dans la réponse.
- **Garantie de disponibilité** : `coverage=true` ne garantit pas 100 % des données.
""")