"""Plan du jour : idées (phrase, son, légende), choix du clip, variation, montage, aperçus Telegram."""
import random
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from statistics import median

from . import llm, recherche, render, store, tableau, temps, tendances, variete, videotheque
from . import veille as veille_reels
from .config import RACINE
from .telegram import e

SORTIES = RACINE / "sorties"
ICONES = {"propose": "🕓 En attente", "valide": "✅ Validé", "refuse": "❌ Refusé", "publie": "🚀 Publié",
          "echec": "⚠️ Échec", "en_cours": "🚀 En cours de publication", "saute": "⏭ Sauté", "expire": "⌛ Non validé à temps"}


# ------------------------------------------------------------------ contexte créatif
def gouts(app, lignes: list) -> tuple[list, list]:
    """Ce que le créateur a choisi de publier, et ce qu'il a laissé de côté les jours où il a fait un choix.

    Un jour sans aucune décision ne dit rien de ses goûts (il n'a peut-être pas ouvert Telegram), et les Reels choisis
    par le bot à sa place non plus.
    """
    siennes = [l for l in lignes if l.get("choix") in ("", None, "lui")]
    choisies = [{"phrase": l["phrase"], "vues": l.get("h72_vues") or l.get("h24_vues") or "en cours",
                 "partages": l.get("h72_partages") or l.get("h24_partages") or "",
                 "commentaires": l.get("h72_commentaires") or l.get("h24_commentaires") or ""} for l in siennes[-40:]]
    publiees = {l["phrase"] for l in lignes}
    decides = {l["date"] for l in siennes} | {r.get("date") for r in app.prefs["refus"]}
    hier = temps.jour_iso(app.maintenant - temps.timedelta(days=1))
    ignorees = [p["phrase"] for p in variete.historique()
                if p["date"] in decides and p["date"] < hier and p["phrase"] not in publiees]
    return choisies, ignorees[-45:]


def succes(app, lignes: list) -> list[dict]:
    """Ses propres Reels qui ont le mieux marché, comme sources : on en reprend le mécanisme, jamais le sujet.

    Chacun sert une fois tous les 14 jours au plus, pour ne pas tourner en rond.
    """
    limite = temps.jour_iso(app.maintenant - temps.timedelta(days=14))
    recents = {p.get("source") for p in variete.historique() if p["date"] >= limite}
    reperes = [{k: r.get(k, 0) for k in ("phrase", "vues", "partages")} for r in app.prefs.get("meilleures_phrases", [])]
    mesurees = [l for l in lignes if store.nombre(l.get("h24_vues")) > 0]
    if len(mesurees) >= 8:
        ordinaire = median(store.nombre(l["h24_vues"]) for l in mesurees)
        reperes += [{"phrase": l["phrase"], "vues": int(store.nombre(l["h24_vues"])),
                     "partages": int(store.nombre(l.get("h24_partages")))}
                    for l in mesurees if store.nombre(l["h24_vues"]) >= 1.8 * ordinaire]
    uniques = {}
    for r in sorted(reperes, key=lambda r: -r["vues"]):
        cle = f"perso-{veille_reels.cle_phrase(r['phrase'])}"
        if r["vues"] >= 4000 and len(r["phrase"].split()) >= 4 and not HORS_SUJET.search(r["phrase"]) and cle not in recents:
            uniques.setdefault(cle, {"id": cle, **r})
    return list(uniques.values())[:6]


def contexte(app) -> dict:
    veille = store.lire("veille", {})
    prefs = app.prefs
    lignes = store.csv_lire()
    mesurees = [l for l in lignes if store.nombre(l.get("h24_vues")) > 0]
    mesurees.sort(key=lambda l: store.nombre(l["h24_vues"]), reverse=True)
    resume = lambda l: {"phrase": l["phrase"], "structure": l["structure"], "inspiration": l["inspiration"],
                        "vues_24h": l["h24_vues"], "partages_24h": l.get("h24_partages", "")}
    stats = {}
    if mesurees:
        stats = {"meilleurs": [resume(l) for l in mesurees[:8]], "pires": [resume(l) for l in mesurees[-5:]]}
    deja = [l["phrase"] for l in lignes[-80:]] + [r["phrase"] for r in app.plan().get("reels", [])]
    sons = []
    try:
        app.compte()
        sons = app.meta.sons_tendance()[:30]
    except Exception as err:  # l'absence de sons ne doit jamais bloquer le plan
        app.alerte("sons", f"Sons tendance indisponibles ({err}). Les Reels partiront avec le son d'origine.")
    usages = Counter(p.get("source") for p in variete.historique())
    trouves = sorted(recherche.formats(app), key=lambda f: usages.get(f["id"], 0))
    # une phrase jamais servie passe d'abord ; on ne revient à une ancienne que s'il n'en reste pas assez de neuves
    lots = [[f for f in trouves if usages.get(f["id"], 0) < fois] for fois in (1, 2, 4)]
    choix = next((lot for lot in lots if len(lot) >= 12), lots[-1] if len(lots[-1]) >= 6 else trouves[:6])
    choix = [f for f in choix if f.get("phase") != "intemporelle"][:20] + [f for f in choix if f.get("phase") == "intemporelle"][:6]
    formats = [{k: f[k] for k in ("id", "nom", "modele_us", "exemple_us", "autres_exemples", "mecanisme", "phase", "preuve")
                if f.get(k)} for f in choix]
    uniques = {}
    for r in store.lire("inspirations", {"reels": []})["reels"]:
        uniques.setdefault(f"reel-{veille_reels.cle_phrase(r['phrase'])}", r)
    # mêmes règles pour les Reels de petits comptes : les phrases neuves d'abord, et deux par compte au plus
    neufs = sorted((cle for cle, r in uniques.items() if usages.get(cle, 0) < 2 and veille_reels.valable(r)),
                   key=lambda cle: usages.get(cle, 0))
    reels = [{"id": f"reel-{veille_reels.cle_phrase(r['phrase'])}",
              **{k: r[k] for k in ("phrase", "pays", "compte", "abonnes", "vues", "interactions_pct", "mecanisme", "declencheur")
                 if r.get(k)}} for r in veille_reels.varier([uniques[cle] for cle in neufs])[:24]]
    noms_sources = {f["id"]: f"tendance US « {f['nom']} »" for f in formats}
    noms_sources |= {r["id"]: f"Reel de @{r['compte']} ({r['vues']:,} vues)".replace(",", " ") for r in reels}
    siens = succes(app, lignes)
    noms_sources |= {r["id"]: f"ton Reel à {r['vues']:,} vues".replace(",", " ") for r in siens}
    # la phrase d'origine, montrée sous l'aperçu : le créateur voit d'où vient chaque Reel et peut aller vérifier
    espace = lambda n: f"{int(n or 0):,}".replace(",", " ")
    origines = {f["id"]: {"genre": "A cartonné" if f.get("phase") == "intemporelle" else "Tendance du moment",
                          "texte": f["exemple_us"], "chiffres": recherche.chiffres(f), "lien": recherche.lien(f)} for f in choix}
    origines |= {cle: {"genre": f"Reel de @{r['compte']}", "texte": r["phrase"], "lien": r.get("lien", ""),
                       "chiffres": f"{espace(r['vues'])} vues, {espace(r.get('abonnes'))} abonnés"} for cle, r in uniques.items()}
    origines |= {r["id"]: {"genre": "Ton Reel", "texte": r["phrase"], "chiffres": f"{espace(r['vues'])} vues", "lien": ""}
                 for r in siens}
    choisies, ignorees = gouts(app, lignes)
    vus = {c: f["texte"] for c, f in videotheque.fiches(app).items() if f.get("texte")}
    return {
        "date": temps.jour_fr(app.maintenant),
        "choisies": choisies,
        "ignorees": ignorees,
        "clips": {c: d for c, d in vus.items() if _repos(app, c) >= 3} or vus,
        "formats": formats,
        "reels": reels,
        "siens": siens,
        "noms_sources": noms_sources,
        "origines": origines,
        "corrections": prefs["corrections"][-15:],
        "proposees": [p["phrase"] for p in variete.historique()[-220:]],
        "entames_usees": sorted(variete.entames_recentes(app)),
        "tendances": tendances.classement(app),
        "portrait": prefs.get("portrait", {}),
        "meilleures_phrases": prefs.get("meilleures_phrases", []),
        "pires_phrases": prefs.get("pires_phrases", []),
        "stats": stats,
        "consignes": prefs.get("consignes_v2", []),
        "refus": prefs["refus"][-40:],
        "deja": deja,
        "legendes_fr": veille.get("legendes_fr", [])[:25],
        "sons": sons,
    }


def sans_hashtags(texte: str) -> str:
    """Retire tous les hashtags d'une légende écrite par le bot (le créateur n'en veut pas)."""
    return " ".join(re.sub(r"#[^\s#]+", " ", texte or "").split())


MOTS_MAX_PHRASE = 32        # au-delà, une phrase écrite par le créateur ne tient plus proprement à l'écran


def phrase_refusee(phrase: str) -> str:
    """Pourquoi une phrase écrite par le créateur ne tient pas à l'écran, ou chaîne vide si tout va bien."""
    mots = len(phrase.split())
    if mots < 2:
        return "Il me faut au moins deux mots pour la phrase à l'écran."
    if mots > MOTS_MAX_PHRASE or len(phrase) > 220:
        return (f"Trop long pour tenir à l'écran ({mots} mots) : {MOTS_MAX_PHRASE} mots au maximum. "
                "Renvoie-moi une version plus courte.")
    return ""


def sans_legende(reel: dict) -> None:
    """Retire la légende d'un Reel (celle du bot est gardée de côté pour pouvoir la remettre)."""
    if reel.get("legende") and not reel.get("legende_perso"):
        reel["legende_bot"] = reel["legende"]
    reel.update(legende="", sans_legende=True, legende_perso=False)


# il a une copine et ne boit pas d'alcool : vérifié par le code, pas seulement demandé à Claude
HORS_SUJET = re.compile(r"célibat|belle-fille|\b(?:mon|une?|mes) ex\b|\bcrush\b|\b(?:un|mon|premier|mes) dates?\b|vie amoureuse|histoires? d.amour|tinder|bumble|\bhinge\b|appli de rencontre|\bapéro|\bbière|\bvin\b|"
                        r"\bcuite|gueule de bois|bourré|\bshots?\b", re.IGNORECASE)


def _normaliser(idee: dict, sons: list, deja: set, rng: random.Random) -> dict | None:
    """Vérifie les règles (28 mots max, pas de doublon) et choisit un repli parmi les candidates si besoin."""
    valide = lambda p: 2 <= len(p.split()) <= 28 and not HORS_SUJET.search(p) and p.lower() not in deja
    phrase = render.nettoyer(idee.get("phrase", ""))
    if not valide(phrase):
        phrase = next((p for p in map(render.nettoyer, idee.get("candidates", [])) if valide(p)), "")
    if not phrase:
        return None
    legende = sans_hashtags(idee.get("legende", ""))
    if HORS_SUJET.search(legende):
        legende = ""
    coupe = re.search(r"^(.+?[.!?…])\s+\S", legende)        # une seule phrase, pas plus
    if coupe:
        legende = coupe.group(1)
    par_id = {s["audio_id"]: s for s in sons}
    voulus = [par_id[a] for a in dict.fromkeys(map(str, idee.get("sons") or [])) if a in par_id]
    musiques = voulus + rng.sample([s for s in sons if s not in voulus], len(sons) - len(voulus))
    return {
        "phrase": phrase, "structure": idee.get("structure", "")[:60], "inspiration": idee.get("inspiration", "STATS"),
        "source_idee": idee.get("source", "")[:120], "modele": None, "ambiance": idee.get("ambiance", "")[:40],
        "son": musiques[0] if musiques else None, "sons_voulus": musiques, "legende": legende,
        "clips_voulus": [c for c in idee.get("clips", []) if isinstance(c, str)][:6],
    }


def _generer(nb: int, ctx: dict) -> list[dict]:
    """Demande les idées à Claude ; au-delà de 6, en deux moitiés simultanées qui partent de sources différentes."""
    if nb <= 6:
        return llm.plan_reels(nb, ctx)
    moities = [{**ctx, **{cle: ctx.get(cle, [])[k::2] for cle in ("formats", "reels", "siens")}} for k in (0, 1)]
    with ThreadPoolExecutor(2) as duo:
        taches = [duo.submit(llm.plan_reels, (nb + 1) // 2, m) for m in moities]
        lots, erreur = [], None
        for t in taches:
            try:
                lots.append(t.result())
            except llm.LLMErreur as err:
                erreur = err
    if not lots:
        raise erreur
    return [idee for lot in lots for idee in lot]


def idees(app, nb: int, ctx: dict | None = None) -> list[dict]:
    """Les nb meilleures idées, jamais répétitives (parfois moins de nb : mieux vaut moins que la même chose)."""
    ctx = ctx or contexte(app)
    rng = random.Random()
    deja = {p.lower() for p in ctx["deja"]}
    gardees = []
    for _ in range(2):                                  # un second tour seulement s'il en manque
        manque = nb - len(gardees)
        bonnes = []
        for idee in _generer(manque + max(5, manque), ctx):          # deux fois trop d'idées : le jury garde les meilleures
            propre = _normaliser(idee, ctx["sons"], deja, rng)
            if propre:
                propre["source_id"] = idee.get("source_id", "") if idee.get("source_id") in ctx.get("noms_sources", {}) else ""
                if propre["source_id"]:
                    propre["source_idee"] = ctx["noms_sources"][propre["source_id"]]
                    propre["modele"] = ctx.get("origines", {}).get(propre["source_id"])
                deja.add(propre["phrase"].lower())
                bonnes.append(propre)
        try:
            notes = llm.juger(bonnes, ctx) if len(bonnes) > 1 else {}
            for numero_idee, idee in enumerate(bonnes, start=1):
                idee["note"] = notes.get(numero_idee, 0)
            bonnes.sort(key=lambda idee: -idee["note"])
        except llm.LLMErreur as err:                    # sans jury : on garde l'ordre proposé
            store.erreur("jury des phrases", err)
        choisies = variete.choisir(app, bonnes, manque)
        variete.memoriser(app, choisies)
        gardees += choisies
        if len(gardees) >= nb:
            break
        ctx = {**ctx, "proposees": ctx.get("proposees", []) + [g["phrase"] for g in bonnes],
               "entames_usees": sorted(variete.entames_recentes(app))}
    if app.cfg.get("sans_legende"):                     # réglage général : aucun Reel n'a de légende
        for propre in gardees:
            sans_legende(propre)
    return gardees


def perimee(phrase: str, app) -> bool:
    """Vrai si la phrase parle d'une fête ou d'une saison qui n'est pas celle du moment (réserve des Reels)."""
    mois_jour = app.jour[5:]
    for motif, debut, fin in SAISONS:
        if motif.search(phrase):
            return not (debut <= mois_jour <= fin if debut <= fin else mois_jour >= debut or mois_jour <= fin)
    return False


SAISONS = [(re.compile(motif, re.IGNORECASE), debut, fin) for motif, debut, fin in (
    (r"noël|sapin|réveillon|cadeau|calendrier de l.avent|\bhotte\b", "11-20", "12-26"),
    (r"nouvel an|bonne année|résolution|1er janvier|31 décembre|cette année|l.année|\b20[2-9]\d\b", "12-15", "01-15"),
    (r"saint-valentin", "02-01", "02-14"), (r"halloween", "10-10", "10-31"),
    (r"canicule|\bplage\b|maillot de bain", "05-15", "09-15"), (r"rentrée", "08-20", "09-30"))]


# ------------------------------------------------------------------ clip + variation
def choisir_clip(app, rng: random.Random, pris: set) -> str:
    """Rotation : jamais deux fois le même jour ; si possible pas plus d'une fois tous les 3 jours."""
    clips = app.source.lister()
    if not clips:
        raise RuntimeError("Aucun clip dans le dossier /clips.")
    prefs = app.prefs
    repos = lambda c: _repos(app, c)
    libres = [c for c in clips if c not in pris] or clips
    frais = [c for c in libres if repos(c) >= 3]
    reserve = frais or sorted(libres, key=repos, reverse=True)[:max(1, len(libres) // 2)]
    poids = [2.0 if c in prefs["clips_plus"] else 0.5 if c in prefs["clips_moins"] else 1.0 for c in reserve]
    return rng.choices(reserve, poids)[0]


def musiques_prises(reels: list) -> set[str]:
    """Les musiques des Reels du jour (un Reel refusé ou raté rend la sienne)."""
    return {r["son"]["audio_id"] for r in reels if r.get("son") and r["statut"] in ("propose", "valide", "en_cours", "publie")}


def musique_unique(reel: dict, autres: list) -> None:
    """Deux Reels du même jour n'ont jamais la même musique : la préférée encore libre, sinon une autre tendance."""
    prises = musiques_prises(autres)
    reel["son"] = next((s for s in reel.pop("sons_voulus", []) if s["audio_id"] not in prises), reel.get("son"))


def legende_unique(reel: dict, autres: list) -> None:
    """Deux Reels du même jour n'ont jamais la même légende (elle sert aussi de garde anti-doublon)."""
    if reel.get("sans_legende"):
        reel["legende"] = ""                        # choix du créateur : aucune légende
        return
    if not reel.get("legende_perso"):
        reel["legende"] = sans_hashtags(reel["legende"])
    if any(r["legende"] == reel["legende"] for r in autres):
        reel["legende"] = reel["phrase"]


def _repos(app, clip: str) -> int:
    """Jours depuis la dernière utilisation du clip."""
    dates = app.etat["usages"].get(clip)
    return (date.fromisoformat(app.jour) - date.fromisoformat(dates[-1])).days if dates else 999


def _montage(app, rng: random.Random, clip: str, phrase: str, fiche: dict) -> tuple[dict, int]:
    """Cherche un montage de ce clip où la phrase ne touche jamais le visage, avec le texte le plus grand possible.

    Renvoie (recette, taille du texte) ; taille 0 = la phrase ne tient nulle part sans toucher le visage.
    """
    duree = render.infos(app.source.chemin(clip))["duree"]
    # la vidéo dure à peine le temps de lire : on la revoit en boucle (ses meilleurs Reels sont regardés 1,7 fois)
    lecture = 1.2 + len(phrase.split()) / 3.2
    cible = {**app.cfg, "duree_min": max(5.0, min(lecture * 0.95, 9.0)), "duree_max": max(5.8, min(lecture * 1.15, 9.5))}
    mieux, taille = None, -1
    for essai in range(80):
        v = render.variation(rng, duree, cible, miroir=not fiche.get("ecrit"))
        if "tetes" in fiche:
            tete = videotheque.tete(fiche, v["debut"], v["debut"] + v["duree"] * v["vitesse"])
        else:                                            # fiche pas encore faite : ancienne mesure, moins précise
            tete = app.etat.get("visages", {}).get(clip)
        if tete:
            v["visage"] = tete
        place = render.placer(phrase, v["texte_y"], render.tete_a_l_image(v))
        score = place["taille"] if place["libre"] else 0
        if v["duree"] < 0.7 * lecture:                   # clip trop court pour lire la phrase : un autre ira mieux
            score = min(score, 50)
        if (score > taille and render.signature(clip, v) not in app.etat["signatures"]) or mieux is None:
            mieux, taille = v, score
        if taille >= render.TAILLES[0] or (essai >= 25 and taille >= 56):
            break
    return mieux, taille


def habiller(app, reel: dict, pris: set, impose: str | None = None) -> None:
    """Ajoute à un Reel son clip (celui qui va avec le texte, s'il est libre) et un montage unique, texte hors du visage.

    « impose » : la vidéo choisie par le créateur, gardée quoi qu'il arrive.
    """
    rng, fiches, presents = random.Random(), videotheque.fiches(app), set(app.source.lister())
    voulus = [c for c in reel.pop("clips_voulus", []) if c in presents and c not in pris and _repos(app, c) >= 2]
    meilleur, vus = None, set(pris)
    for n in range(1 if impose else 6):                  # la phrase ne tient pas à côté du visage : clip suivant
        clip = impose or (voulus[n] if n < len(voulus) else choisir_clip(app, rng, vus))
        vus.add(clip)
        recette, taille = _montage(app, rng, clip, reel["phrase"], fiches.get(clip, {}))
        if meilleur is None or taille > meilleur[2]:
            meilleur = (clip, recette, taille)
        if taille >= 56:
            break
    reel["clip"], reel["recette"] = meilleur[0], meilleur[1]
    reel["signature"] = render.signature(reel["clip"], reel["recette"])


def repartir(app, liste: list[dict], pris: set) -> dict[int, str]:
    """Un clip pour chaque texte du jour, au plus près des préférences de Claude : {numéro du texte : clip}.

    Servis un par un, les premiers textes prendraient les vidéos des suivants, et un texte sur un café finirait sur un
    terrain de padel. On essaie donc beaucoup d'ordres de passage et on garde celui qui contente le mieux tout le monde.
    """
    rng, fiches, presents, voeux = random.Random(), videotheque.fiches(app), set(app.source.lister()), []
    for idee in liste:
        libres = [c for c in dict.fromkeys(idee.get("clips_voulus", []))
                  if c in presents and c not in pris and _repos(app, c) >= 2]
        voeux.append([c for c in libres if _montage(app, rng, c, idee["phrase"], fiches.get(c, {}))[1] >= 56])
    mieux, moindre = {}, None
    for _ in range(2000):
        donnes, cout = {}, 0
        for i in rng.sample(range(len(liste)), len(liste)):
            rang = next((k for k, c in enumerate(voeux[i]) if c not in donnes.values()), None)
            if rang is None:
                cout += 12                               # aucun de ses clips n'est libre : à éviter à tout prix
            else:
                donnes[i], cout = voeux[i][rang], cout + rang
        if moindre is None or cout < moindre:
            mieux, moindre = donnes, cout
    return mieux


def remettre_a_niveau(app, reel: dict) -> None:
    """Un Reel gardé en réserve a pu être monté par une ancienne version : vidéo retirée depuis, texte sur le visage,
    enseigne à l'envers. Il est remonté si besoin, avec la même vidéo quand c'est possible."""
    fiche = videotheque.fiches(app).get(reel["clip"])
    if reel["clip"] in app.source.lister():
        if not fiche or "tetes" not in fiche:
            return
        v = {**reel["recette"]}
        v["visage"] = videotheque.tete(fiche, v["debut"], v["debut"] + v["duree"] * v["vitesse"])
        if not (v["miroir"] and fiche.get("ecrit")) and render.placer(reel["phrase"], v["texte_y"], render.tete_a_l_image(v))["libre"]:
            reel["recette"], reel["signature"] = v, render.signature(reel["clip"], v)
            return
        _, taille = _montage(app, random.Random(), reel["clip"], reel["phrase"], fiche)
        habiller(app, reel, set(), impose=reel["clip"] if taille >= 48 else None)      # plus petit : illisible sur un téléphone
        return
    habiller(app, reel, set())


def fabriquer(app, reel: dict):
    return render.monter(app.source.chemin(reel["clip"]), reel["phrase"], reel["recette"],
                         SORTIES / f"{reel['id']}-v{reel.get('version', 1)}.mp4")


# ------------------------------------------------------------------ aperçus Telegram
def _court(texte: str, n: int) -> str:
    texte = str(texte or "")
    return texte if len(texte) <= n else texte[:n - 1].rstrip() + "…"


def numero(reel: dict) -> str:
    """Le numéro du Reel dans le tableau du jour (« 3 »), ou vide pour un Reel ajouté à part."""
    fin = reel["id"].rsplit("-", 1)[-1].removeprefix("r")
    return fin if fin.isdigit() and "-h" not in reel["id"] else ""


def titre(reel: dict) -> str:
    """« Reel 3 », « Ton Reel », « La suite »… : le nom du Reel dans tous les messages."""
    return reel.get("titre") or ("Reel repris" if reel.get("origine") else f"Reel {numero(reel)}".strip())


def etat_affiche(reel: dict, mode: str) -> str:
    """Où en est le Reel, en clair."""
    if reel["statut"] == "propose":
        return f"🕓 Part à {reel['creneau']}, sauf si tu l'annules" if mode == "auto" else "🕓 En attente de ton ✅"
    if reel["statut"] == "valide":
        return f"✅ Part à {reel['creneau']}" + (" (choisi par moi)" if reel.get("choix") == "pilote" else "")
    return ICONES.get(reel["statut"], reel["statut"])


def _provenance(reel: dict, avec_lien: bool, longueur: int) -> str:
    """D'où vient l'idée : la phrase d'origine, ses chiffres et un lien pour aller voir."""
    m = reel.get("modele")
    if not m:
        return f"💡 {e(_court(reel['source_idee'], 90))}" if reel.get("source_id") or reel.get("perso") else "💡 idée libre"
    chiffres = f" <i>({e(_court(m['chiffres'], 55))})</i>" if m.get("chiffres") else ""
    voir = f' · <a href="{e(m["lien"])}">voir</a>' if avec_lien and m.get("lien") else ""
    return f"💡 {e(_court(m['genre'], 40))} : « {e(_court(m['texte'], min(90, longueur)))} »{chiffres}{voir}"


def legende_apercu(reel: dict, mode: str) -> str:
    """Texte sous l'aperçu. Toujours sous 1 000 caractères, balises comprises (Telegram refuse une balise coupée)."""
    for avec_lien, longueur in ((True, 300), (False, 300), (False, 150), (False, 60), (False, 30)):
        texte = _legende_apercu(reel, mode, avec_lien, longueur)
        if len(texte) <= 1000:
            break
    return texte


def _legende_apercu(reel: dict, mode: str, avec_lien: bool, longueur: int) -> str:
    son = f"{reel['son']['titre']} — {reel['son']['artiste']}" if reel.get("son") else ""
    return "\n".join([
        f"🎬 <b>{titre(reel)}{' ⭐' if reel.get('etoile') else ''}</b> · {'🧪 réel d’essai' if reel['essai'] else '📣 Reel normal'}",
        f"💬 <b>« {e(_court(reel['phrase'], min(220, longueur + 100)))} »</b>",
        ("📝 <i>aucune légende</i>" if reel.get("sans_legende") else
         f"📝 {e(_court(reel['legende'], longueur))}" + (" <i>(ta légende)</i>" if reel.get("legende_perso") else "")),
        f"🎵 {e(_court(son, 70))} <i>(ajoutée à la publication, l'aperçu est muet)</i>" if son else "🎵 <i>sans musique</i>",
        _provenance(reel, avec_lien, longueur),
        f"<i>{etat_affiche(reel, mode)}</i>"])


def boutons(reel: dict, mode: str):
    """Sous chaque aperçu : décision, puis modification complète (légende, phrase, clip, son, heure)."""
    if reel["statut"] not in ("propose", "valide"):
        return []
    i = reel["id"]
    if reel["statut"] == "valide":
        tete = [("❌ Annuler", f"no:{i}"), ("🚀 Publier maintenant", f"hn:{i}")]
    elif mode == "auto":
        tete = [("❌ Annuler", f"no:{i}"), ("🔄 Autre idée", f"re:{i}")]
    else:
        tete = [("✅ Publier", f"ok:{i}"), ("❌ Refuser", f"no:{i}"), ("🔄 Autre idée", f"re:{i}")]
        # (✅ publie tout de suite si « publier_a_la_validation » est activé, sinon à l'heure du créneau)
    if reel.get("sans_legende"):
        legende = ("↩️ Remettre une légende", f"lb:{i}")
    else:
        legende = ("🚫 Sans légende", f"ls:{i}")
    return [tete,
            [("✏️ Légende", f"lg:{i}"), legende, ("💬 Phrase", f"ph:{i}")],
            [("🎞 Clip", f"cl:{i}"), ("🎵 Son", f"sn:{i}"), ("🕐 Heure", f"hr:{i}")]]


def remplacer_apercu(app, plan: dict, reel: dict) -> None:
    """Le Reel a changé à l'image (phrase, clip) : nouvel aperçu, l'ancien est marqué comme remplacé."""
    ancien = reel.get("tg_message_id")
    reel["version"] = reel.get("version", 1) + 1
    envoyer_apercu(app, reel)
    store.ecrire("plan", plan)
    tableau.rafraichir(app)
    if ancien:
        try:
            app.tg.maj_legende(ancien, "✏️ <i>Modifié : la nouvelle version est plus bas.</i>", [])
        except Exception:
            pass


def envoyer_apercu(app, reel: dict, chemin=None) -> None:
    """Envoie l'aperçu sans faire sonner le téléphone : c'est le tableau du jour qui prévient, une seule fois."""
    mode = app.etat["mode"]
    reel["tg_message_id"], reel["tg_file_id"] = app.tg.video(
        chemin or fabriquer(app, reel), legende_apercu(reel, mode), boutons(reel, mode), silencieux=True)


def rafraichir(app, reel: dict) -> None:
    """Met à jour le texte et les boutons de l'aperçu déjà envoyé, et le tableau du jour."""
    if reel.get("tg_message_id"):
        try:
            app.tg.maj_legende(reel["tg_message_id"], legende_apercu(reel, app.etat["mode"]), boutons(reel, app.etat["mode"]))
        except Exception:
            pass
    tableau.rafraichir(app)


# ------------------------------------------------------------------ réserve des Reels jamais publiés
MOTEUR = 5          # version de la recherche d'idées : un plan du jour fait par une ancienne version est refait tout seul
RESERVE = ("propose", "valide", "expire")       # statuts d'un Reel qu'on peut encore reprendre


RESERVE_JOURS = 14


def reutilisable(app, reel: dict) -> bool:
    """Un Reel de la réserve vaut-il encore la peine d'être proposé ? (ni hors sujet, ni hors saison, ni trop vieux)"""
    limite = temps.jour_iso(app.maintenant - temps.timedelta(days=RESERVE_JOURS))
    if reel.get("perso"):
        return True                                      # sa phrase à lui n'est jamais écartée d'office
    return (reel.get("jour") or app.jour) >= limite and not HORS_SUJET.search(reel["phrase"]) and not perimee(reel["phrase"], app)


def archiver(app, plan: dict) -> None:
    """Range dans la réserve les Reels non publiés d'un plan qui se termine, sans perdre ceux des jours d'avant."""
    if not plan.get("reels"):
        return
    reserve = store.lire("plan_precedent", {})
    avant = [dict(r, jour=r.get("jour") or reserve.get("date", "")) for r in reserve.get("reels", [])
             if r["statut"] in RESERVE or r["statut"] == "programme"]
    nouveaux = [dict(r, jour=plan.get("date", "")) for r in plan["reels"] if r["statut"] in RESERVE]
    connus = {r["id"] for r in nouveaux}
    reels = [r for r in nouveaux + [r for r in avant if r["id"] not in connus] if reutilisable(app, r)]
    store.ecrire("plan_precedent", {"date": plan.get("date", ""), "reels": reels[:40]})


def plan_du_jour(app) -> dict:
    """Le plan d'aujourd'hui. S'il n'existe pas encore : un plan vide, que les Reels du matin viendront compléter."""
    plan = app.plan()
    if plan.get("date") != app.jour:
        archiver(app, plan)
        plan = {"date": app.jour, "moteur": MOTEUR, "tour": 1, "partiel": True, "reels": []}
        store.ecrire("plan", plan)
    return plan


def _copie_du_jour(plan: dict, ancien_id: str):
    """Le Reel du plan du jour issu d'un Reel de la réserve (ou None)."""
    suffixe = ancien_id.rsplit("-", 1)[-1]
    return next((r for r in plan.get("reels", [])
                 if r.get("origine") == ancien_id
                 or (not r.get("origine") and "-h" in r["id"] and r["id"].rsplit("-", 1)[-1] == suffixe)), None)


# ------------------------------------------------------------------ plan du jour
def a_la_main(app) -> bool:
    """Il choisit lui-même et ✅ publie aussitôt : l'heure d'un Reel en attente ne compte pas, il part quand il appuie."""
    return app.etat["mode"] == "validation" and bool(app.cfg.get("publier_a_la_validation"))


def heures_prises(app, plan: dict, sauf: dict | None = None) -> set[str]:
    """Les heures déjà retenues aujourd'hui."""
    tenus = ("valide", "en_cours") if a_la_main(app) else ("propose", "valide", "en_cours")
    return {r["creneau"] for r in plan["reels"] if r is not sauf and r["statut"] in tenus}


def _creneaux_restants(app, occupes: set) -> list[str]:
    """Les créneaux encore à venir aujourd'hui. Le soir, s'il publie à la main, de quoi lui proposer quand même 5 Reels."""
    marge = app.maintenant - temps.timedelta(minutes=20)
    restants = [c for c in sorted(app.cfg["creneaux"])[:app.cfg["reels_par_jour"]]
                if temps.a_heure(app.maintenant, c) > marge and c not in occupes]
    voulus, quand = min(5, app.cfg["reels_par_jour"]), app.maintenant + temps.timedelta(minutes=30)
    while a_la_main(app) and len(restants) < voulus and quand.date() == app.maintenant.date():
        if quand.strftime("%H:%M") not in {*restants, *occupes}:
            restants.append(quand.strftime("%H:%M"))
        quand += temps.timedelta(minutes=10)
    return sorted(restants)


def construire(app) -> dict:
    cfg = app.cfg
    if not app.source.lister():
        raise RuntimeError("Aucun clip dans le dossier /clips : envoie-moi une vidéo ici, sur Telegram.")
    # nouveau tour dans la même journée : on garde ce qui est publié ou validé, on remplace le reste
    ancien, gardes, tour = app.plan(), [], 1
    if ancien.get("date") and ancien["date"] != app.jour and any(
            r["statut"] in ("propose", "valide", "expire") for r in ancien.get("reels", [])):
        archiver(app, ancien)                       # pour « /hier » : reprogrammer les Reels non publiés
    creneaux = _creneaux_restants(app, {r["creneau"] for r in ancien.get("reels", []) if r["statut"] in ("publie", "en_cours", "valide")}
                                  if ancien.get("date") == app.jour else set())
    if ancien.get("date") == app.jour and not creneaux:            # trop tard pour aujourd'hui : on ne jette rien
        store.ecrire("plan", {**ancien, "moteur": MOTEUR, "partiel": False})
        app.tg.message("🌙 Il est trop tard pour de nouveaux Reels aujourd'hui : les prochains arrivent demain matin.")
        return app.plan()
    if ancien.get("date") == app.jour:
        tour = 1 if ancien.get("partiel") else ancien.get("tour", 1) + 1
        if ancien.get("moteur", 1) < MOTEUR:       # le bot vient d'être amélioré : ceux d'avant restent dans /hier
            archiver(app, {**ancien, "reels": [r for r in ancien["reels"] if r["statut"] == "propose" and not r.get("perso")]})
        for r in ancien.get("reels", []):
            if r["statut"] in ("publie", "en_cours", "valide") or (r.get("perso") and r["statut"] == "propose"):
                gardes.append(r)                    # (les phrases écrites par le créateur ne sont jamais jetées)
            elif r.get("tg_message_id") and r["statut"] == "propose":
                try:
                    app.tg.maj_legende(r["tg_message_id"], f"🔁 <i>Remplacé par un nouveau tour</i>\n« {e(r['phrase'])} »", [])
                except Exception:
                    pass
    if not creneaux:                       # premier plan, mais la journée est finie
        store.ecrire("plan", {"date": app.jour, "moteur": MOTEUR, "tour": tour, "reels": gardes})
        return app.plan()
    if not recherche.fraiche(app):                     # chaque nouveau tour repart de tendances toutes fraîches
        try:
            recherche.lancer(app)
            app.marquer("recherche", recherche.periode(app))
        except Exception as err:
            store.erreur("recherche avant plan", err)
    liste = idees(app, len(creneaux))
    if not liste:
        raise RuntimeError("Aucune idée assez nouvelle : je réessaie au prochain passage.")
    creneaux = creneaux[:len(liste)]       # mieux vaut moins de Reels que des Reels qui se répètent
    # mélange essais / normaux : on alterne en commençant par un essai
    ordre = [i for i in range(len(creneaux)) if i % 2 == 0] + [i for i in range(len(creneaux)) if i % 2 == 1]
    essais = set(range(len(creneaux))) if cfg.get("essais_seulement") else set(ordre[:cfg["essais_par_jour"]])
    plan, pris = {"date": app.jour, "moteur": MOTEUR, "tour": tour, "reels": list(gardes)}, {r["clip"] for r in gardes}
    prefixe = app.jour if tour == 1 else f"{app.jour}-t{tour}"     # ids neufs : les vieux boutons ne servent plus
    clips = repartir(app, liste[:len(creneaux)], pris)
    for i, (creneau, idee) in enumerate(zip(creneaux, liste)):
        reel = {"id": f"{prefixe}-{i + 1}", "version": 1, "creneau": creneau, "statut": "propose",
                "essai": i in essais, "tentatives": 0, "media_id": "", **idee}
        if i in clips:
            reel["clips_voulus"] = [clips[i], *(c for c in reel.get("clips_voulus", []) if c != clips[i])]
        habiller(app, reel, pris | {c for k, c in clips.items() if k > i})      # ceux des textes suivants leur sont gardés
        legende_unique(reel, plan["reels"])
        musique_unique(reel, plan["reels"])
        pris.add(reel["clip"])
        plan["reels"].append(reel)
    nouveaux = plan["reels"][len(gardes):]
    for reel in tableau.meilleurs(nouveaux):
        reel["etoile"] = True
    plan["reels"].sort(key=lambda r: r["creneau"])
    tableau.piloter(app, plan, nouveaux)   # seulement si le créateur a activé le pilote automatique
    store.ecrire("plan", plan)
    titre = "Ton Reel du jour" if len(nouveaux) == 1 else f"Tes {len(nouveaux)} Reels du jour"
    if tour > 1:
        decides = sum(r["statut"] != "propose" for r in gardes)
        titre = f"Nouveau tour : {len(nouveaux)} Reel{'s' if len(nouveaux) > 1 else ''}" + (
            f" (je garde {'les ' + str(decides) if decides > 1 else 'celui'} déjà validé{'s' if decides > 1 else ''} ou "
            f"publié{'s' if decides > 1 else ''})" if decides else "")
    with ThreadPoolExecutor(2) as duo:     # montages deux par deux : les aperçus arrivent plus vite
        montages = [duo.submit(fabriquer, app, r) for r in nouveaux]
        for reel, montage in zip(nouveaux, montages):
            try:
                envoyer_apercu(app, reel, montage.result())
            except Exception as err:       # un aperçu raté ne doit pas bloquer les autres
                reel["statut"], reel["erreur"] = "echec", str(err)[:300]
                store.erreur(f"aperçu {reel['id']}", err)
                app.dire(f"⚠️ Aperçu du Reel {numero(reel)} impossible : {e(err)}")
            store.ecrire("plan", plan)
    tableau.envoyer(app, plan, nouveaux, titre)
    return plan


def reprendre(app, plan: dict) -> bool:
    """Le dernier plan date d'un jour précédent : ses Reels non publiés sont reprogrammés aujourd'hui."""
    anciens = [r for r in plan.get("reels", []) if r["statut"] in ("propose", "valide", "expire")]
    if not anciens:
        return False
    marge = app.maintenant - temps.timedelta(minutes=20)
    creneaux = [c for c in sorted(app.cfg["creneaux"])[:app.cfg["reels_par_jour"]]
                if temps.a_heure(app.maintenant, c) > marge]
    if not creneaux:
        app.tg.message("Plus aucun créneau libre aujourd'hui : je ne peux pas reprendre les Reels d'avant.")
        return True
    nouveau = {"date": app.jour, "moteur": MOTEUR, "tour": 1, "repris_du": plan.get("date"), "reels": []}
    for i, (creneau, r) in enumerate(zip(creneaux, anciens)):
        reel = {k: v for k, v in r.items() if k not in ("tg_message_id", "tg_file_id")}
        reel.update(id=f"{app.jour}-r{i + 1}", creneau=creneau, statut="propose", tentatives=0, media_id="",
                    essai=True if app.cfg.get("essais_seulement") else r.get("essai", True))
        remettre_a_niveau(app, reel)
        nouveau["reels"].append(reel)
    store.ecrire("plan", nouveau)
    reste = len(anciens) - len(nouveau["reels"])
    app.tg.message(f"♻️ <b>Je reprends {len(nouveau['reels'])} Reel(s) du {e(plan.get('date', ''))} pour aujourd'hui</b>"
                   + (f" ({reste} de trop pour les créneaux restants)" if reste > 0 else "") + ".\n"
                   "Tu peux tout modifier avec les boutons sous chaque Reel.", silencieux=True)
    for reel in nouveau["reels"]:
        try:
            envoyer_apercu(app, reel)
        except Exception as err:
            reel["statut"] = "echec"
            app.tg.message(f"⚠️ Aperçu de {reel['creneau']} impossible : {e(err)}")
        store.ecrire("plan", nouveau)
    tableau.envoyer(app, nouveau, nouveau["reels"], f"{len(nouveau['reels'])} Reels repris")
    return True


def catalogue_hier(app) -> None:
    """Renvoie les Reels jamais publiés des jours précédents, chacun avec ses boutons pour le programmer aujourd'hui.

    Tant que les réels d'essai ne sont pas confirmés par le créateur, un Reel de la réserve déjà sorti aujourd'hui
    (donc peut-être en Reel normal) est aussi proposé, pour pouvoir le republier en essai.
    """
    reserve, plan = store.lire("plan_precedent", {}), app.plan()
    essais_ok = app.etat["capacites"].get("essai_confirme") is True
    reels = []
    for r in reserve.get("reels", []):
        if not reutilisable(app, {**r, "jour": r.get("jour") or reserve.get("date", "")}):
            continue                                    # blague de Noël en janvier, sujet interdit, trop vieux
        copie = _copie_du_jour(plan, r["id"]) if plan.get("date") == app.jour else None
        if r["statut"] in RESERVE:
            reels.append((r, None))
        elif r["statut"] == "programme" and copie and copie["statut"] == "publie" and not essais_ok:
            reels.append((r, copie))
    if not reels:
        app.tg.message("Je n'ai aucun Reel non publié en réserve.")
        return
    reste = max(0, len(reels) - 12)
    reels = reels[:12]
    app.tg.message(f"🗂 <b>{len(reels)} Reels en réserve, jamais publiés en réel d'essai</b>"
                   + (f" (et {reste} autres : renvoie /hier ensuite)" if reste else "") + "\n"
                   "• « 🚀 Publier maintenant » : il part tout de suite en réel d'essai.\n"
                   "• « 📅 Programmer plus tard » : il part à la prochaine heure libre.\n"
                   "• « ✏️ Écrire ma légende » : tu m'envoies ton texte, puis il part avec.\n"
                   "• « 🗑 » : je ne te le propose plus.\n"
                   "Une fois programmé, le Reel a tous les boutons habituels (légende, phrase, clip, son, heure).",
                   silencieux=True)
    for reel, copie in reels:
        if not reel.get("legende_perso") and not reel.get("sans_legende"):
            reel["legende"] = sans_hashtags(reel["legende"]) or reel["phrase"]
        jour = reel.get("jour") or reserve.get("date", "")
        i = reel["id"]
        if copie:
            titre = f"⚠️ <b>Sorti aujourd'hui à {e(copie.get('creneau', ''))}, peut-être en Reel normal</b>"
            rangees = [[("🔁 Le republier en réel d'essai", f"pr:{i}")]]
        else:
            titre = f"🗂 <b>Reel du {e(jour)}</b>"
            rangees = [[("🚀 Publier maintenant", f"pn:{i}")],
                       [("📅 Programmer plus tard", f"pg:{i}")],
                       [("✏️ Écrire ma légende, puis programmer", f"lh:{i}")],
                       [("🗑 Ne plus me le proposer", f"pj:{i}")]]
        try:
            remettre_a_niveau(app, reel)
            chemin = fabriquer(app, reel)
            reel["tg_message_id"], reel["tg_file_id"] = app.tg.video(
                chemin, f"{titre}\n💬 <b>« {e(reel['phrase'])} »</b>\n📝 {e(_court(reel['legende'], 300)) or '<i>aucune légende</i>'}",
                rangees, silencieux=True)
        except Exception as err:
            app.tg.message(f"⚠️ Aperçu impossible : {e(err)}")
        store.ecrire("plan_precedent", reserve)


def _heure_libre(app, plan: dict) -> str | None:
    """Créneau pour un Reel repris : un créneau habituel encore libre, sinon 30 min après le dernier Reel prévu."""
    limite = app.maintenant + temps.timedelta(minutes=20)
    pris = heures_prises(app, plan)
    for c in sorted(app.cfg["creneaux"])[:app.cfg["reels_par_jour"]]:
        if temps.a_heure(app.maintenant, c) > limite and c not in pris:
            return c
    dernier = max([temps.a_heure(app.maintenant, c) for c in pris] + [app.maintenant - temps.timedelta(minutes=15)])
    quand = max(dernier + temps.timedelta(minutes=30), app.maintenant + temps.timedelta(minutes=30))
    quand = quand.replace(minute=quand.minute - quand.minute % 5, second=0, microsecond=0)
    return quand.strftime("%H:%M") if quand.date() == app.maintenant.date() else None


def programmer(app, identifiant: str, republier: bool = False) -> str:
    """Place un Reel de la réserve sur un créneau d'aujourd'hui (validé, en réel d'essai). Renvoie un message."""
    precedent = store.lire("plan_precedent", {})
    source = next((r for r in precedent.get("reels", []) if r["id"] == identifiant), None)
    if not source or (source["statut"] == "programme" and not republier):
        return "Déjà programmé ou introuvable."
    plan = plan_du_jour(app)
    precedent = store.lire("plan_precedent", {})         # (le plan de la veille vient peut-être d'y être rangé)
    source = next((r for r in precedent.get("reels", []) if r["id"] == identifiant), source)
    libre = _heure_libre(app, plan)
    if not libre:
        return "Il est trop tard pour programmer un Reel aujourd'hui. Il reste en réserve : /hier demain."
    reel = {k: v for k, v in source.items() if k not in ("tg_message_id", "tg_file_id", "jour")}
    reel.update(id=f"{app.jour}-h{len(plan['reels']) + 1}-{identifiant.rsplit('-', 1)[-1]}", creneau=libre, origine=identifiant,
                statut="valide", tentatives=0, media_id="", essai=True if app.cfg.get("essais_seulement") else source.get("essai", True))
    # même légende qu'une version déjà sortie aujourd'hui (republication en essai) : on la garde telle quelle
    legende_unique(reel, [r for r in plan["reels"] if not (republier and r["statut"] == "publie")])
    plan["reels"].append(reel)
    plan["reels"].sort(key=lambda r: r["creneau"])
    store.ecrire("plan", plan)
    source["statut"] = "programme"
    store.ecrire("plan_precedent", precedent)
    try:
        remettre_a_niveau(app, reel)
        envoyer_apercu(app, reel)
        store.ecrire("plan", plan)
    except Exception as err:
        store.erreur(f"aperçu {reel['id']}", err)
    return f"📅 Programmé aujourd'hui à {libre}, en réel d'essai. Tu peux encore tout modifier sous le nouvel aperçu."


def renvoyer(app) -> None:
    """Renvoie sur Telegram les aperçus du jour encore modifiables (pour les retrouver, ou y répondre avec une légende).

    Si le dernier plan date d'un jour précédent, ses Reels non publiés sont repris pour aujourd'hui.
    """
    plan = app.plan()
    if plan.get("date") and plan["date"] != app.jour and reprendre(app, plan):
        return
    reels = [r for r in plan.get("reels", []) if plan.get("date") == app.jour and r["statut"] in ("propose", "valide")]
    if not reels:
        app.tg.message("Aucun Reel du jour en attente ou validé à renvoyer.")
        return
    app.tg.message(f"📬 <b>Les {len(reels)} Reels du jour encore à venir</b>\n"
                   "Tous les boutons sont sous chaque Reel.", silencieux=True)
    for reel in reels:
        ancien = reel.get("tg_message_id")
        try:
            envoyer_apercu(app, reel)
        except Exception as err:
            app.tg.message(f"⚠️ Aperçu de {reel['creneau']} impossible à renvoyer : {e(err)}")
            continue
        if ancien:
            try:
                app.tg.maj_legende(ancien, f"⬇️ <i>Renvoyé plus bas</i>\n« {e(reel['phrase'])} »", [])
            except Exception:
                pass
        store.ecrire("plan", plan)
    tableau.envoyer(app, plan, reels, f"{len(reels)} Reels à venir")


def ajouter(app, idee: dict, clip: str | None = None) -> dict:
    """Ajoute au plan du jour un Reel demandé par le créateur (sa phrase, sa vidéo, la suite d'un succès) et l'envoie."""
    plan = plan_du_jour(app)
    reel = {"id": f"{app.jour}-p{app.maintenant.strftime('%H%M')}{len(plan['reels'])}", "version": 1,
            "creneau": _heure_libre(app, plan) or app.maintenant.strftime("%H:%M"), "statut": "propose", "essai": True,
            "tentatives": 0, "media_id": "", "perso": True, **idee}
    if app.cfg.get("sans_legende"):
        sans_legende(reel)
    # la vidéo qui va le mieux avec sa phrase, même si un Reel en attente s'en sert ; jamais celle d'un Reel qui sort
    # aujourd'hui (deux fois la même le même jour), et à choix égal une qui n'est pas dans ses aperçus
    en_attente = {r["clip"] for r in plan["reels"] if r["statut"] == "propose"}
    reel["clips_voulus"] = sorted(reel.get("clips_voulus", []), key=lambda c: c in en_attente)
    habiller(app, reel, {r["clip"] for r in plan["reels"] if r["statut"] in ("valide", "en_cours", "publie")}, impose=clip)
    legende_unique(reel, plan["reels"])
    musique_unique(reel, plan["reels"])
    envoyer_apercu(app, reel)
    plan["reels"] = sorted(plan["reels"] + [reel], key=lambda r: r["creneau"])
    store.ecrire("plan", plan)
    return reel


def depuis_phrase(app, phrase: str, clip: str | None = None) -> dict:
    """La phrase du créateur, telle quelle, avec la vidéo, la musique et la légende qui vont le mieux avec."""
    phrase, ctx = render.nettoyer(phrase), contexte(app)
    try:
        habillage = llm.habiller_phrase(phrase, ctx)
    except llm.LLMErreur as err:                         # Claude indisponible : vidéo et musique au hasard, sans légende
        store.erreur("habillage de sa phrase", err)
        habillage = {}
    idee = _normaliser({"phrase": "Phrase du créateur", **habillage}, ctx["sons"], set(), random.Random())
    idee.update(phrase=phrase, structure="phrase du créateur", inspiration="PERSO", source_idee="ta phrase", titre="Ton Reel")
    if not idee["legende"]:
        sans_legende(idee)
    reel = ajouter(app, idee, clip)
    variete.memoriser(app, [reel])
    return reel


def suite(app, phrase: str) -> dict | None:
    """Un nouveau Reel dans l'esprit d'un Reel qui a bien marché : même ressort, autre sujet."""
    ctx = contexte(app)
    ctx["imposee"] = {"format": "suite d'un Reel du créateur qui a très bien marché : garde le ressort et le ton, change le sujet",
                      "exemples": [phrase]}
    nouvelles = idees(app, 1, ctx)
    if not nouvelles:
        return None
    return ajouter(app, {**nouvelles[0], "titre": "La suite", "modele": None,
                         "source_idee": f"suite de « {_court(phrase, 60)} »"})


def regenerer(app, plan: dict, reel: dict, impose: dict | None = None) -> None:
    """🔄 : nouvelle phrase, nouveau son, nouvelle variation, même créneau (sur une tendance imposée si donnée)."""
    ctx = contexte(app)
    if impose:
        ctx["imposee"] = impose
    else:
        ctx["refus"] = ctx["refus"] + [{"phrase": reel["phrase"], "motif": "le créateur a demandé une autre version"}]
    nouvelles = idees(app, 1, ctx)
    if not nouvelles:
        raise RuntimeError("Pas de nouvelle phrase valide.")
    ancien_message = reel.get("tg_message_id")
    perso = reel.get("legende") if reel.get("legende_perso") else None
    sans = reel.get("sans_legende")
    for cle in ("perso", "titre", "etoile", "choix"):     # ce n'est plus la phrase du créateur, ni un des préférés du jury
        reel.pop(cle, None)
    reel.update(nouvelles[0])
    if perso:
        reel["legende"] = perso                       # la légende écrite par le créateur est gardée
    if sans:
        sans_legende(reel)
    reel["version"] = reel.get("version", 1) + 1
    reel["statut"] = "propose"
    legende_unique(reel, [r for r in plan["reels"] if r is not reel])
    musique_unique(reel, [r for r in plan["reels"] if r is not reel])
    habiller(app, reel, {r["clip"] for r in plan["reels"] if r is not reel})
    if ancien_message:
        try:
            app.tg.maj_legende(ancien_message, "🔄 <i>Version remplacée, voir la nouvelle ci-dessous.</i>", [])
        except Exception:
            pass
    envoyer_apercu(app, reel)
    store.ecrire("plan", plan)
    tableau.rafraichir(app)
