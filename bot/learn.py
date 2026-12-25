"""Boucle d'apprentissage : relevés 24 h / 72 h, analyse du dimanche, audit mensuel."""
from collections import defaultdict
from statistics import mean, median

from . import llm, render, store, temps, veille, videotheque
from .config import RACINE
from .meta import MetaErreur
from .telegram import e

JOURNAL = RACINE / "JOURNAL.md"


# ------------------------------------------------------------------ relevés 24 h / 72 h
SUCCES_FACTEUR, SUCCES_VUES = 1.8, 3000     # un Reel qui fait presque le double de l'ordinaire, et assez de vues


def _annoncer_succes(app, lignes: list, reussis: list) -> None:
    """Un Reel dépasse nettement l'ordinaire du bot à 24 h : on le dit, et on propose une suite dans le même esprit."""
    vues = lambda l: store.nombre(l.get("h24_vues"))
    for l in reussis:
        autres = [vues(x) for x in lignes if x is not l and vues(x) > 0]
        if len(autres) < 5 or vues(l) < max(SUCCES_VUES, SUCCES_FACTEUR * median(autres)):
            continue
        total, fois = f"{int(vues(l)):,}".replace(",", " "), f"{vues(l) / median(autres):.1f}".replace(".", ",")
        app.dire(f"🔥 <b>Un Reel marche fort</b> : {total} vues en 24 h, {fois} fois plus que d'habitude.\n"
                 f"« {e(l['phrase'])} »" + (f"\n{e(l['lien'])}" if l.get("lien") else "")
                 + "\nC'est le moment d'en faire une suite, tant qu'il tourne.",
                 boutons=[[("🎬 Prépare-moi la suite", f"su:{l['media_id']}")]])


def releves(app) -> None:
    lignes, modifie, reussis = store.csv_lire(), False, []
    for l in lignes:
        if not l.get("media_id") or not l.get("publie_le"):
            continue
        age = (app.maintenant - temps.depuis_iso(l["publie_le"])).total_seconds() / 3600
        for prefixe, seuil in (("h24", 24), ("h72", 72)):
            if age < seuil or age > seuil + 96 or l.get(f"{prefixe}_vues", "") != "":
                continue
            try:
                app.compte()
                mesures = app.meta.insights(l["media_id"])
            except MetaErreur as err:
                if err.jeton_invalide:
                    raise
                if age > seuil + 48:        # Reel supprimé ou mesures indisponibles : on n'insiste plus
                    mesures = {c: "-" for c in store.RELEVES}
                else:
                    continue
            for c in store.RELEVES:
                l[f"{prefixe}_{c}"] = mesures.get(c, "")
            modifie = True
            if prefixe == "h24":
                reussis.append(l)
    if modifie:
        store.csv_ecrire(lignes)
        _annoncer_succes(app, lignes, reussis)


# ------------------------------------------------------------------ analyse du dimanche
def _par(lignes: list, cle: str) -> list:
    groupes = defaultdict(list)
    for l in lignes:
        groupes[l.get(cle, "")].append(store.nombre(l.get("h72_vues") if l.get("h72_vues") not in ("", "-") else l["h24_vues"]))
    return sorted(({cle: k, "reels": len(v), "vues_moyennes": round(mean(v))} for k, v in groupes.items()),
                  key=lambda d: d["vues_moyennes"], reverse=True)


def hebdo(app) -> None:
    app.compte()
    debut = temps.jour_iso(app.maintenant - temps.timedelta(days=14))
    lignes = [l for l in store.csv_lire() if l["date"] >= debut and l.get("h24_vues") not in ("", "-", None)]
    for l in lignes:
        l["creneau"] = temps.arrondi_30(l["heure"])
    profil = app.meta.profil()
    semaine = [l for l in lignes if l["date"] >= temps.jour_iso(app.maintenant - temps.timedelta(days=7))]
    vues_moy = round(mean(store.nombre(l["h24_vues"]) for l in semaine)) if semaine else 0
    # (refait plus tard si Claude était absent : la semaine ne compte qu'une fois)
    suivi = [s for s in app.etat["suivi"] if s["semaine"] != app.maintenant.strftime("%G-S%V")]
    suivi.append({"semaine": app.maintenant.strftime("%G-S%V"), "abonnes": profil.get("followers_count", 0),
                  "reels": len(semaine), "vues_moy_24h": vues_moy})
    app.etat["suivi"] = suivi[-60:]
    app.sauver()
    if len(lignes) < 5:
        app.dire(f"📈 <b>Bilan de la semaine</b>\n{suivi[-1]['abonnes']} abonnés · {len(semaine)} Reels mesurés. "
                 "Pas encore assez de données pour une analyse : je garde les réglages actuels.")
        with JOURNAL.open("a", encoding="utf-8") as f:
            f.write(f"| {suivi[-1]['semaine']} | {suivi[-1]['abonnes']} | {len(semaine)} | {vues_moy} | "
                    "pas assez de données, réglages inchangés |\n")
        return
    donnees = {
        "creneaux_actuels": app.cfg["creneaux"], "reels_par_jour": app.cfg["reels_par_jour"],
        "suivi_hebdo": suivi[-6:], "abonnes_en_ligne_par_heure": app.meta.abonnes_en_ligne(),
        "par_structure": _par(lignes, "structure"), "par_son": _par(lignes, "son"), "par_clip": _par(lignes, "clip"),
        "par_creneau": _par(lignes, "creneau"), "par_inspiration": _par(lignes, "inspiration"),
        "par_type_essai": _par(lignes, "essai"),
        "refus_de_la_semaine": app.prefs["refus"][-30:],
        "detail": [{k: l.get(k, "") for k in ("date", "heure", "phrase", "structure", "inspiration", "son", "clip",
                                              "essai", "h24_vues", "h24_partages", "h24_enregistrements",
                                              "h24_tps_moyen_s", "h72_vues")} for l in lignes],
    }
    rep = llm.hebdo(donnees)
    prefs = app.prefs
    prefs["consignes_v2"], prefs["consignes"] = rep["consignes"][:8], []
    clips = set(app.source.lister())
    prefs["clips_plus"] = [c for c in rep["clips_a_privilegier"] if c in clips]
    prefs["clips_moins"] = [c for c in rep["clips_a_reposer"] if c in clips]
    store.ecrire("preferences", prefs)
    message = f"📈 <b>Bilan de la semaine</b>\n{e(rep['bilan'])}"
    nouveaux = _creneaux_valides(rep["creneaux"], len(app.cfg["creneaux"]))
    if nouveaux and nouveaux != sorted(app.cfg["creneaux"]) and len(lignes) >= 15:
        message += f"\n\n🕐 Nouveaux créneaux : {', '.join(nouveaux)} (avant : {', '.join(sorted(app.cfg['creneaux']))})"
        app.cfg["creneaux"] = nouveaux
        app.sauver_cfg()
    boutons = None
    cadence = rep["cadence_proposee"]
    if 6 <= cadence <= 8 and cadence > app.cfg["reels_par_jour"]:
        message += f"\n\n🚀 Les résultats sont bons : je te propose de passer à {cadence} Reels par jour."
        boutons = [[(f"✅ Passer à {cadence}/jour", f"cad:{cadence}"), ("Rester comme ça", "cad:0")]]
    app.tg.message(message, boutons)
    with JOURNAL.open("a", encoding="utf-8") as f:
        f.write(f"| {suivi[-1]['semaine']} | {suivi[-1]['abonnes']} | {suivi[-1]['reels']} | {vues_moy} | "
                f"{' ; '.join(rep['consignes'][:3]).replace('|', '/')} |\n")
    if len(clips) < 40:                                  # peu de vidéos : c'est ce qui limite le plus la variété
        try:
            videotheque.a_filmer(app)
        except llm.LLMErreur as err:
            store.erreur("idées de tournage", err)


def _creneaux_valides(creneaux: list, nb: int) -> list:
    try:
        propres = sorted({temps.arrondi_30(c) for c in creneaux})
    except (ValueError, AttributeError):
        return []
    return propres if len(propres) == nb else []


def changer_cadence(app, nb: int) -> None:
    reserve = ["12:30", "16:00", "19:30", "09:30", "22:00"]
    creneaux = sorted(app.cfg["creneaux"])
    while len(creneaux) < nb:
        creneaux.append(next(c for c in reserve if c not in creneaux))
    app.cfg.update(reels_par_jour=nb, creneaux=sorted(creneaux)[:nb], essais_par_jour=round(nb * 0.6))
    app.sauver_cfg()


# ------------------------------------------------------------------ audit (démarrage puis le 1er du mois)
def audit(app) -> None:
    app.compte()
    profil = app.meta.profil()
    reels = [m for m in app.meta.mes_medias(100) if m.get("media_product_type") == "REELS"][:50]
    # les Reels publiés par le bot (dont les réels d'essai, que la liste d'Instagram ne renvoie pas forcément)
    connus, du_bot = {m["id"] for m in reels}, 0
    for ligne in store.csv_lire()[-40:]:
        ident = ligne.get("media_id")
        if ident and ident not in connus:
            try:
                m = app.meta._appel("GET", f"/{ident}", {"fields": "id,caption,timestamp,permalink,media_product_type"})
            except MetaErreur as err:
                if err.jeton_invalide:
                    raise
                continue                             # supprimé depuis
            reels.append(m)
            connus.add(ident)
            du_bot += 1
    fiches = []
    for m in reels:
        try:
            mesures = app.meta.insights(m["id"])
        except MetaErreur as err:
            if err.jeton_invalide:
                raise
            continue
        quand = temps.depuis_iso(m["timestamp"])
        fiches.append({"id": m["id"], "date": quand.strftime("%Y-%m-%d"), "heure_paris": quand.strftime("%H:%M"),
                       "jour": quand.strftime("%A"), "legende": (m.get("caption") or "")[:500], **mesures})
    if len(fiches) < 5:
        app.tg.message("🔍 Audit : moins de 5 Reels avec des statistiques, je réessaierai le mois prochain.")
        return
    fiches.sort(key=lambda f: f["vues"], reverse=True)
    extremes = fiches[:5] + fiches[-5:]
    etudies = fiches                                # étude complète : le texte à l'écran de TOUS les Reels
    images = _detailler(app, etudies)
    lus = [f for f in etudies if f.get("phrase_ecran")]
    if lus:
        prefs = app.prefs
        garde = lambda f: {"phrase": f["phrase_ecran"], "legende": f.get("legende", "")[:300], "vues": f["vues"],
                           "partages": f.get("partages", 0)}
        prefs["meilleures_phrases"] = [garde(f) for f in lus[:10]]
        prefs["pires_phrases"] = [garde(f) for f in lus[-5:]] if len(lus) >= 10 else []
        store.ecrire("preferences", prefs)
    for f in fiches:
        f.pop("id", None)
    da = ""
    if images:
        try:
            vus = [f for f in etudies if "phrase_ecran" in f]
            # images : les 12 meilleurs et les 8 pires suffisent pour le style visuel ; les textes, eux, sont tous transmis
            choisis = list(range(len(vus))) if len(vus) <= 20 else list(range(12)) + list(range(len(vus) - 8, len(vus)))
            portrait = llm.portrait([images[k] for k in choisis if k < len(images)], [vus[k] for k in choisis], vus)
            prefs = app.prefs
            prefs["portrait"] = {k: v for k, v in portrait.items() if k != "style_visuel"}
            prefs["style_visuel"] = portrait["style_visuel"]
            store.ecrire("preferences", prefs)
            da = ("\n\n🎨 <b>Ton et direction artistique repérés</b>\n"
                  f"Ton : {e(portrait['ton'])}\nTes légendes : {e(portrait['style_des_legendes'])}\n"
                  f"Style visuel : {e(portrait['style_visuel'])}\n"
                  "Les phrases et les légendes du bot suivent maintenant ce ton.")
        except llm.LLMErreur as err:
            store.erreur("portrait du compte", err)
    texte = llm.redaction(
        "Audit du compte Instagram. Structure imposée, courte et chiffrée :\n"
        "1) Les 5 meilleurs Reels et pourquoi (type de phrase, accroche, durée, son, heure de publication).\n"
        "2) Les 5 pires et pourquoi.\n"
        "3) Profil : bio, photo, lien. Les highlights et le son utilisé ne sont pas visibles par l'API officielle : "
        "donne une courte liste de points à vérifier à la main plutôt que d'inventer.\n"
        "4) Les 5 actions prioritaires classées par impact.\n"
        "Maximum 25 lignes.",
        {"profil": {k: profil.get(k) for k in ("username", "name", "biography", "website", "followers_count",
                                                "follows_count", "media_count")},
         "top5": extremes[:5], "flop5": extremes[5:], "tous_les_reels": fiches,
         "vues_medianes": sorted(f["vues"] for f in fiches)[len(fiches) // 2]})
    vu = (f"{len(fiches)} Reels étudiés, texte à l'écran lu sur {len(lus)}"
          + (f", dont {du_bot} publiés par le bot (réels d'essai compris)" if du_bot else ""))
    app.tg.message(f"🔍 <b>Audit de @{e(profil.get('username', ''))}</b> ({vu})\n\n{e(texte)}{da}\n\n"
                   "ℹ️ <i>Je vois les Reels que l'API d'Instagram me liste, plus ceux que j'ai publiés moi-même. "
                   "Tes anciens réels d'essai postés depuis l'appli n'apparaissent que si Instagram me les donne.</i>")


def _detailler(app, fiches: list) -> list[bytes]:
    """Pour les meilleurs et les pires : durée de la vidéo et phrase à l'écran (lue sur une capture).

    Renvoie les captures, dans l'ordre des fiches qui ont reçu une « phrase_ecran ».
    """
    dossier, images, concernes = RACINE / "sorties", [], []
    dossier.mkdir(exist_ok=True)
    for i, f in enumerate(fiches):
        try:
            url = app.meta._appel("GET", f"/{f['id']}", {"fields": "media_url"}).get("media_url")
            if not url:
                continue
            f["duree_s"] = round(render.infos(url)["duree"], 1)
            cap = render.capture(url, dossier / f"audit_{i}.jpg")
            if cap:
                images.append(cap.read_bytes())
                concernes.append(f)
        except Exception:
            continue
    gardees = []
    for debut in range(0, len(images), 10):            # par paquets de 10 captures
        paquet = images[debut:debut + 10]
        try:
            textes = llm.lire_phrases(paquet)
        except llm.LLMErreur as err:
            store.erreur("lecture des Reels du compte", err)
            continue
        for n, f in enumerate(concernes[debut:debut + 10], start=1):
            f["phrase_ecran"] = textes.get(n, "")
        gardees += paquet
    return gardees


__all__ = ["releves", "hebdo", "audit", "changer_cadence", "veille"]
