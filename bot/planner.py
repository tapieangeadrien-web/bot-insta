"""Plan du jour : idées (phrase, son, légende), choix du clip, variation, montage, aperçus Telegram."""
import random
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from . import llm, recherche, render, store, temps, tendances, variete
from . import veille as veille_reels
from .config import RACINE
from .telegram import e

SORTIES = RACINE / "sorties"
ICONES = {"propose": "🕓 En attente", "valide": "✅ Validé", "refuse": "❌ Refusé", "publie": "🚀 Publié",
          "echec": "⚠️ Échec", "saute": "⏭ Sauté", "expire": "⌛ Non validé à temps"}


# ------------------------------------------------------------------ contexte créatif
def gouts(app, lignes: list) -> tuple[list, list]:
    """Ce que le créateur a choisi de publier, et ce qu'il a vu sans le vouloir : son goût, appris de ses gestes."""
    choisies = [{"phrase": l["phrase"], "vues": l.get("h72_vues") or l.get("h24_vues") or "en cours",
                 "partages": l.get("h72_partages") or l.get("h24_partages") or "",
                 "commentaires": l.get("h72_commentaires") or l.get("h24_commentaires") or ""} for l in lignes[-40:]]
    publiees = {l["phrase"] for l in lignes}
    avant_hier = temps.jour_iso(app.maintenant - temps.timedelta(days=1))
    ignorees = [p["phrase"] for p in variete.historique() if p["date"] < avant_hier and p["phrase"] not in publiees]
    return choisies, ignorees[-45:]


def contexte(app) -> dict:
    veille = store.lire("veille", {})
    prefs = app.prefs
    lignes = store.csv_lire()
    mesurees = [l for l in lignes if l.get("h24_vues") not in ("", None)]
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
    formats = [{k: f[k] for k in ("id", "nom", "modele_us", "exemple_us", "mecanisme", "phase") if f.get(k)}
               for f in sorted(recherche.formats(app), key=lambda f: usages.get(f["id"], 0))[:24]]
    uniques = {}
    for r in store.lire("inspirations", {"reels": []})["reels"]:
        uniques.setdefault(f"reel-{veille_reels.cle_phrase(r['phrase'])}", r)
    # une source sert deux fois au plus (quatre pour un format), puis laisse la place : jamais la même idée chaque jour
    neufs = [f for f in formats if usages.get(f["id"], 0) < 4]
    formats = neufs if len(neufs) >= 6 else formats[:6]           # jamais à court : les moins utilisés restent
    reels = [{"id": cle, **{k: r[k] for k in ("phrase", "pays", "compte", "abonnes", "vues", "interactions_pct",
                                                      "mecanisme", "declencheur") if r.get(k)}}
             for cle, r in uniques.items() if usages.get(cle, 0) < 2][:24]
    noms_sources = {f["id"]: f"tendance US « {f['nom']} »" for f in formats}
    noms_sources |= {r["id"]: f"Reel de @{r['compte']} ({r['vues']:,} vues)".replace(",", " ") for r in reels}
    choisies, ignorees = gouts(app, lignes)
    vus = descriptions(app) if hasattr(app, "source") else {}
    return {
        "choisies": choisies,
        "ignorees": ignorees,
        "clips": {c: d for c, d in vus.items() if _repos(app, c) >= 3} or vus,
        "formats": formats,
        "reels": reels,
        "noms_sources": noms_sources,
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
    son = par_id.get(str(idee.get("audio_id", ""))) or (rng.choice(sons) if sons else None)
    return {
        "phrase": phrase, "structure": idee.get("structure", "")[:60], "inspiration": idee.get("inspiration", "STATS"),
        "source_idee": idee.get("source", "")[:120], "ambiance": idee.get("ambiance", "")[:40],
        "son": son, "legende": legende, "clips_voulus": [c for c in idee.get("clips", []) if isinstance(c, str)][:4],
    }


def _generer(nb: int, ctx: dict) -> list[dict]:
    """Demande les idées à Claude ; au-delà de 6, en deux moitiés simultanées qui partent de sources différentes."""
    if nb <= 6:
        return llm.plan_reels(nb, ctx)
    moities = [{**ctx, "formats": ctx.get("formats", [])[k::2], "reels": ctx.get("reels", [])[k::2]} for k in (0, 1)]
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
        for idee in _generer(manque + max(5, round(manque * 0.8)), ctx):
            propre = _normaliser(idee, ctx["sons"], deja, rng)
            if propre:
                propre["source_id"] = idee.get("source_id", "") if idee.get("source_id") in ctx.get("noms_sources", {}) else ""
                if propre["source_id"]:
                    propre["source_idee"] = ctx["noms_sources"][propre["source_id"]]
                deja.add(propre["phrase"].lower())
                bonnes.append(propre)
        try:
            notes = llm.juger(bonnes, ctx) if len(bonnes) > 1 else {}
            bonnes = [bonnes[k] for k in sorted(range(len(bonnes)), key=lambda k: -notes.get(k + 1, 0))]
        except llm.LLMErreur:
            pass                                        # sans jury : on garde l'ordre proposé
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


def legende_unique(reel: dict, autres: list) -> None:
    """Deux Reels du même jour n'ont jamais la même légende (elle sert aussi de garde anti-doublon)."""
    if reel.get("sans_legende"):
        reel["legende"] = ""                        # choix du créateur : aucune légende
        return
    if not reel.get("legende_perso"):
        reel["legende"] = sans_hashtags(reel["legende"])
    if any(r["legende"] == reel["legende"] for r in autres):
        reel["legende"] = reel["phrase"]


def _planches(app, clips: list[str]):
    """Planches (3 instants) des clips, par paquets de 8 : [(clip, image)]."""
    for debut in range(0, len(clips), 8):
        lot = []
        for k, clip in enumerate(clips[debut:debut + 8]):
            fichier = render.planche(app.source.chemin(clip), SORTIES / f"planche-{k}.jpg")
            if fichier:
                lot.append((clip, fichier.read_bytes()))
                fichier.unlink(missing_ok=True)
        if lot:
            yield lot


def visages(app, clips: list[str]) -> None:
    """Repère une fois pour toutes où est le visage dans chaque clip (mémorisé), pour ne jamais écrire dessus."""
    connus = app.etat.setdefault("visages", {})
    for lot in _planches(app, [c for c in clips if c not in connus]):
        try:
            zones = llm.reperer_visages([image for _, image in lot])
        except llm.LLMErreur:
            return                          # pas grave : placement par défaut, nouvel essai au prochain plan
        for numero, (clip, _) in enumerate(lot, start=1):
            connus[clip] = [round(x, 3) for x in zones[numero]] if numero in zones else []


def descriptions(app) -> dict[str, str]:
    """Ce qu'on voit dans chaque clip (décrit une seule fois, mémorisé dans state/clips.json)."""
    connus = store.lire("clips", {})
    presents = app.source.lister()
    for lot in _planches(app, [c for c in presents if c not in connus]):
        try:
            textes = llm.decrire_clips([image for _, image in lot])
        except llm.LLMErreur:
            break
        connus.update({clip: textes[n] for n, (clip, _) in enumerate(lot, start=1) if n in textes})
        store.ecrire("clips", connus)
    return {c: connus[c] for c in presents if c in connus}


def _repos(app, clip: str) -> int:
    """Jours depuis la dernière utilisation du clip."""
    dates = app.etat["usages"].get(clip)
    return (date.fromisoformat(app.jour) - date.fromisoformat(dates[-1])).days if dates else 999


def habiller(app, reel: dict, pris: set) -> None:
    """Ajoute à un Reel son clip (celui qui va avec le texte, s'il est libre) et une variation de montage unique."""
    rng = random.Random()
    presents = set(app.source.lister())
    voulus = [c for c in reel.pop("clips_voulus", []) if c in presents and c not in pris and _repos(app, c) >= 2]
    reel["clip"] = voulus[0] if voulus else choisir_clip(app, rng, pris)
    duree = render.infos(app.source.chemin(reel["clip"]))["duree"]
    visages(app, [reel["clip"]])
    zone = app.etat.get("visages", {}).get(reel["clip"])
    # la vidéo dure à peine le temps de lire : on la revoit en boucle (ses meilleurs Reels sont regardés 1,7 fois)
    lecture = 1.2 + len(reel["phrase"].split()) / 3.2
    cible = {**app.cfg, "duree_min": max(5.0, min(lecture * 0.95, 9.0)), "duree_max": max(5.8, min(lecture * 1.15, 9.5))}
    for _ in range(20):
        reel["recette"] = render.variation(rng, duree, cible)
        if zone:
            reel["recette"]["visage"] = zone
        reel["signature"] = render.signature(reel["clip"], reel["recette"])
        if reel["signature"] not in app.etat["signatures"]:
            break


def fabriquer(app, reel: dict):
    return render.monter(app.source.chemin(reel["clip"]), reel["phrase"], reel["recette"],
                         SORTIES / f"{reel['id']}-v{reel.get('version', 1)}.mp4")


# ------------------------------------------------------------------ aperçus Telegram
def _court(texte: str, n: int) -> str:
    texte = str(texte or "")
    return texte if len(texte) <= n else texte[:n - 1].rstrip() + "…"


def legende_apercu(reel: dict, total: int, mode: str) -> str:
    """Texte sous l'aperçu. Toujours sous 1 000 caractères (limite Telegram : 1 024)."""
    n = reel["id"].rsplit("-", 1)[-1]
    titre = f"Reel {n}/{total}" if not reel.get("origine") else "Reel repris d'hier"
    son = f"{reel['son']['titre']} — {reel['son']['artiste']}" if reel.get("son") else "son d'origine du clip"
    lignes = [
        f"🎬 <b>{titre} · {reel['creneau']}</b> · {'🧪 réel d’essai' if reel['essai'] else '📣 Reel normal'}",
        f"💬 <b>« {e(_court(reel['phrase'], 140))} »</b>",
        ("📝 <i>aucune légende</i>" if reel.get("sans_legende") else
         f"📝 {e(_court(reel['legende'], 300))}" + (" <i>(ta légende)</i>" if reel.get("legende_perso") else "")),
        f"🎵 {e(_court(son, 70))}" + (" <i>(ajoutée par Instagram à la publication, l'aperçu est muet)</i>"
                                      if reel.get("son") else ""),
        f"🎞 {e(_court(reel['clip'], 14))} · {e(render.etiquette(reel['recette']))}",
        f"💡 {e(_court(reel['source_idee'], 90)) if reel.get('source_id') else 'idée libre · ' + e(_court(reel['structure'], 40))}",
        f"<i>{ICONES.get(reel['statut'], reel['statut'])}</i>" + (" (part automatiquement)" if mode == "auto" and reel["statut"] == "propose" else ""),
    ]
    return "\n".join(lignes)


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
    envoyer_apercu(app, reel, len(plan["reels"]))
    store.ecrire("plan", plan)
    if ancien:
        try:
            app.tg.maj_legende(ancien, "✏️ <i>Modifié : la nouvelle version est plus bas.</i>", [])
        except Exception:
            pass


def envoyer_apercu(app, reel: dict, total: int, chemin=None) -> None:
    chemin = chemin or fabriquer(app, reel)
    mode = app.etat["mode"]
    reel["tg_message_id"], reel["tg_file_id"] = app.tg.video(
        chemin, legende_apercu(reel, total, mode), boutons(reel, mode), silencieux=(mode == "auto"))


def rafraichir(app, reel: dict, total: int) -> None:
    """Met à jour le texte et les boutons de l'aperçu déjà envoyé."""
    if reel.get("tg_message_id"):
        try:
            app.tg.maj_legende(reel["tg_message_id"], legende_apercu(reel, total, app.etat["mode"]),
                               boutons(reel, app.etat["mode"]))
        except Exception:
            pass


# ------------------------------------------------------------------ réserve des Reels jamais publiés
MOTEUR = 4          # version de la recherche d'idées : un plan du jour fait par une ancienne version est refait tout seul
RESERVE = ("propose", "valide", "expire")       # statuts d'un Reel qu'on peut encore reprendre


def archiver(plan: dict) -> None:
    """Range dans la réserve les Reels non publiés d'un plan qui se termine, sans perdre ceux des jours d'avant."""
    reserve = store.lire("plan_precedent", {})
    avant = [dict(r, jour=r.get("jour") or reserve.get("date", "")) for r in reserve.get("reels", [])
             if r["statut"] in RESERVE or r["statut"] == "programme"]
    nouveaux = [dict(r, jour=plan.get("date", "")) for r in plan.get("reels", []) if r["statut"] in RESERVE]
    connus = {r["id"] for r in nouveaux}
    store.ecrire("plan_precedent", {"date": plan.get("date", ""),
                                    "reels": (nouveaux + [r for r in avant if r["id"] not in connus])[:40]})


def _copie_du_jour(plan: dict, ancien_id: str):
    """Le Reel du plan du jour issu d'un Reel de la réserve (ou None)."""
    suffixe = ancien_id.rsplit("-", 1)[-1]
    return next((r for r in plan.get("reels", [])
                 if r.get("origine") == ancien_id or ("-h" in r["id"] and r["id"].rsplit("-", 1)[-1] == suffixe)), None)


# ------------------------------------------------------------------ plan du jour
def construire(app) -> dict:
    cfg = app.cfg
    if not app.source.lister():
        raise RuntimeError("Aucun clip dans le dossier /clips : dépose tes vidéos (GUIDE_INSTALLATION.md, étape 6).")
    marge = app.maintenant - temps.timedelta(minutes=20)
    # nouveau tour dans la même journée : on garde ce qui est publié ou validé, on remplace le reste
    ancien, gardes, tour = app.plan(), [], 1
    if ancien.get("date") and ancien["date"] != app.jour and any(
            r["statut"] in ("propose", "valide", "expire") for r in ancien.get("reels", [])):
        archiver(ancien)                            # pour « /hier » : reprogrammer les Reels non publiés
    if ancien.get("date") == app.jour:
        tour = ancien.get("tour", 1) + 1
        for r in ancien.get("reels", []):
            if r["statut"] in ("publie", "en_cours", "valide"):
                gardes.append(r)
            elif r.get("tg_message_id") and r["statut"] == "propose":
                try:
                    app.tg.maj_legende(r["tg_message_id"], f"🔁 <i>Remplacé par un nouveau tour</i>\n« {e(r['phrase'])} »", [])
                except Exception:
                    pass
    occupes = {r["creneau"] for r in gardes}
    creneaux = [c for c in sorted(cfg["creneaux"])[:cfg["reels_par_jour"]]
                if temps.a_heure(app.maintenant, c) > marge and c not in occupes]
    if not creneaux:                       # plus rien à prévoir aujourd'hui
        store.ecrire("plan", {"date": app.jour, "moteur": MOTEUR, "tour": tour, "reels": gardes})
        if tour > 1:
            app.tg.message("Plus aucun créneau libre aujourd'hui : rien à refaire.")
        return app.plan()
    visages(app, app.source.lister())
    if not recherche.fraiche(app):                     # chaque nouveau tour repart de tendances toutes fraîches
        try:
            recherche.lancer(app)
            app.marquer("recherche", app.jour)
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
    for i, (creneau, idee) in enumerate(zip(creneaux, liste)):
        reel = {"id": f"{prefixe}-{i + 1}", "version": 1, "creneau": creneau, "statut": "propose",
                "essai": i in essais, "tentatives": 0, "media_id": "", **idee}
        habiller(app, reel, pris)
        legende_unique(reel, plan["reels"])
        pris.add(reel["clip"])
        plan["reels"].append(reel)
    plan["reels"].sort(key=lambda r: r["creneau"])
    store.ecrire("plan", plan)
    mode = app.etat["mode"]
    intro = ("Mode validation : seuls les Reels validés (✅) partiront, à leur heure."
             if mode == "validation" else "Mode auto : tout part à l'heure prévue, sauf ceux que tu annules (❌).")
    titre = "Le Reel du jour" if len(creneaux) == 1 else f"Les {len(creneaux)} Reels du jour"
    if tour > 1:
        titre = f"Nouveau tour : {len(creneaux)} Reel(s)" + (f" (je garde les {len(gardes)} déjà validés ou publiés)"
                                                              if gardes else "")
    app.tg.message(f"☀️ <b>{titre}</b>\n{intro}", silencieux=(mode == "auto"))
    nouveaux = [r for r in plan["reels"] if r["statut"] == "propose"]
    with ThreadPoolExecutor(2) as duo:     # montages deux par deux : les aperçus arrivent plus vite
        montages = [duo.submit(fabriquer, app, r) for r in nouveaux]
        for reel, montage in zip(nouveaux, montages):
            try:
                envoyer_apercu(app, reel, len(creneaux), montage.result())
            except Exception as err:       # un aperçu raté ne doit pas bloquer les autres
                reel["statut"], reel["erreur"] = "echec", str(err)[:300]
                store.erreur(f"aperçu {reel['id']}", err)
                app.dire(f"⚠️ Aperçu du Reel de {reel['creneau']} impossible : {e(err)}")
            store.ecrire("plan", plan)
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
        nouveau["reels"].append(reel)
    store.ecrire("plan", nouveau)
    reste = len(anciens) - len(nouveau["reels"])
    app.tg.message(f"♻️ <b>Je reprends {len(nouveau['reels'])} Reel(s) du {e(plan.get('date', ''))} pour aujourd'hui</b>"
                   + (f" ({reste} de trop pour les créneaux restants)" if reste > 0 else "") + ".\n"
                   "✅ ceux que tu veux publier, ❌ les autres. Tu peux tout modifier avec les boutons sous chaque Reel.")
    for reel in nouveau["reels"]:
        try:
            envoyer_apercu(app, reel, len(nouveau["reels"]))
        except Exception as err:
            reel["statut"] = "echec"
            app.tg.message(f"⚠️ Aperçu de {reel['creneau']} impossible : {e(err)}")
        store.ecrire("plan", nouveau)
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
    pris = {r["creneau"] for r in plan["reels"] if r["statut"] in ("propose", "valide", "en_cours")}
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
    plan = app.plan()
    if plan.get("date") != app.jour:
        plan = {"date": app.jour, "moteur": MOTEUR, "tour": 1, "reels": []}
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
        envoyer_apercu(app, reel, len(plan["reels"]))
        store.ecrire("plan", plan)
    except Exception:
        pass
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
            envoyer_apercu(app, reel, len(plan["reels"]))
        except Exception as err:
            app.tg.message(f"⚠️ Aperçu de {reel['creneau']} impossible à renvoyer : {e(err)}")
            continue
        if ancien:
            try:
                app.tg.maj_legende(ancien, f"⬇️ <i>Renvoyé plus bas</i>\n« {e(reel['phrase'])} »", [])
            except Exception:
                pass
        store.ecrire("plan", plan)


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
    reel.update(nouvelles[0])
    if perso:
        reel["legende"] = perso                       # la légende écrite par le créateur est gardée
    if sans:
        sans_legende(reel)
    reel["version"] = reel.get("version", 1) + 1
    reel["statut"] = "propose"
    legende_unique(reel, [r for r in plan["reels"] if r is not reel])
    habiller(app, reel, {r["clip"] for r in plan["reels"] if r is not reel})
    if ancien_message:
        try:
            app.tg.maj_legende(ancien_message, "🔄 <i>Version remplacée, voir la nouvelle ci-dessous.</i>", [])
        except Exception:
            pass
    envoyer_apercu(app, reel, len(plan["reels"]))
    store.ecrire("plan", plan)
