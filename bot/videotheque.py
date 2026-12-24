"""Vidéothèque : ce qu'on voit dans chaque clip, et les nouvelles vidéos que le créateur envoie sur Telegram.

Chaque clip a sa fiche (state/clips.json), faite une seule fois par Claude : une description, le texte lisible dans le
décor (un clip avec une enseigne ne doit jamais être montré en miroir) et la position de la tête toutes les secondes
environ, pour ne jamais écrire sur le visage.
"""
import time
from concurrent.futures import ThreadPoolExecutor

from . import llm, render, store
from .config import RACINE
from .telegram import TelegramErreur, e

SORTIES = RACINE / "sorties"
_attendre = [0.0]               # une fiche n'a pas pu être faite : pas de nouvel essai avant cette heure (dans ce passage)


# ------------------------------------------------------------------ fiche de chaque clip
def _instants(duree: float) -> list[float]:
    """Une image par seconde environ, 12 au plus, réparties sur toute la durée."""
    nb = max(4, min(12, round(duree / 1.1)))
    return [round(duree * (k + 0.5) / nb, 2) for k in range(nb)]


def _analyser(app, clip: str) -> dict | None:
    """Fait la fiche d'un clip ; None si la vidéo est illisible ou si Claude ne répond pas (nouvel essai plus tard)."""
    try:
        chemin = app.source.chemin(clip)
        SORTIES.mkdir(parents=True, exist_ok=True)
        images, instants = [], []
        for k, t in enumerate(_instants(render.infos(chemin)["duree"])):
            vue = render.capture(str(chemin), SORTIES / f"vue-{clip}-{k}.jpg", t)
            if vue:
                images.append(vue.read_bytes())
                instants.append(t)
                vue.unlink(missing_ok=True)
        if not images:
            raise render.MontageErreur("aucune image lisible dans cette vidéo")
        fiche = llm.fiche_clip(images)
        fiche["tetes"] = [[t, round(z[0], 3), round(z[1], 3)] if z else [t] for t, z in zip(instants, fiche["tetes"])]
        return fiche
    except Exception as err:                             # une fiche ratée ne doit jamais bloquer le plan du jour
        store.erreur(f"fiche du clip {clip[:20]}", err)
        return None


def fiches(app) -> dict[str, dict]:
    """La fiche de chaque clip présent. Les clips sans fiche complète sont analysés, quatre à la fois."""
    connues, presents = store.lire("clips", {}), app.source.lister()
    manquants = [c for c in presents if not isinstance(connues.get(c), dict)]
    if manquants and time.time() >= _attendre[0]:
        premiere = _analyser(app, manquants[0])          # Claude indisponible : inutile d'insister sur les autres
        if premiere:
            connues[manquants[0]] = premiere
            with ThreadPoolExecutor(4) as quatre:
                for clip, fiche in zip(manquants[1:], quatre.map(lambda c: _analyser(app, c), manquants[1:])):
                    if fiche:
                        connues[clip] = fiche
            store.ecrire("clips", connues)
        if any(not isinstance(connues.get(c), dict) for c in manquants):
            _attendre[0] = time.time() + 900
    # (les anciennes fiches n'étaient qu'une description : elle sert en attendant la nouvelle)
    return {c: connues[c] if isinstance(connues[c], dict) else {"texte": connues[c]} for c in presents if c in connues}


def tete(fiche: dict, debut: float, fin: float) -> list[float] | None:
    """Haut et bas de la tête (fractions de la hauteur) sur tout l'extrait [debut, fin], ou None si on n'en voit pas."""
    points = [p for p in fiche.get("tetes", []) if len(p) == 3]
    if not points:
        return None

    def a(t):                                            # position estimée entre deux images regardées
        avant = [p for p in points if p[0] <= t]
        apres = [p for p in points if p[0] >= t]
        if not avant or not apres:
            return (avant or apres)[-1 if avant else 0][1:]
        g, d = avant[-1], apres[0]
        part = (t - g[0]) / (d[0] - g[0]) if d[0] > g[0] else 0
        return [g[k] + (d[k] - g[k]) * part for k in (1, 2)]

    zones = [p[1:] for p in points if debut <= p[0] <= fin] + [a(debut), a(fin)]
    return [round(min(z[0] for z in zones), 3), round(max(z[1] for z in zones), 3)]


# ------------------------------------------------------------------ vidéos envoyées sur Telegram
POIDS_MAX = 20_000_000          # au-delà, Telegram ne laisse pas un bot télécharger le fichier
MORCEAUX_MAX = 6
TROP_LOURDE = ("une vidéo est trop lourde pour moi (Telegram me limite à 20 Mo) : envoie-la comme une vidéo normale, pas "
               "« en tant que fichier », ou coupe-la à 20 secondes")


def est_video(message: dict) -> dict | None:
    """Le fichier vidéo d'un message Telegram (vidéo, vidéo envoyée en fichier, vidéo ronde), ou None."""
    if message.get("animation"):                         # un GIF : sans intérêt pour un Reel
        return None
    fichier = message.get("document") or {}
    return (message.get("video") or message.get("video_note")
            or (fichier if fichier.get("mime_type", "").startswith("video/") else None))


def recevoir(app, message: dict) -> None:
    """Met la vidéo dans la file d'attente. Elle est préparée juste après : un album arrive en plusieurs messages."""
    video = est_video(message)
    app.etat.setdefault("videos", []).append({
        "fichier": video["file_id"], "poids": video.get("file_size") or 0, "essais": 0,
        "phrase": (message.get("caption") or "").strip()[:400],
        "cible": (message.get("reply_to_message") or {}).get("message_id")})
    app.sauver()


def traiter_file(app) -> None:
    """Prépare les vidéos reçues (téléchargement, découpe, fiche), puis un seul message de résultat."""
    if not app.etat.get("videos"):
        return
    if not app.etat.get("clips_ok"):                     # une seule fois : le dépôt est public, c'est à lui de décider
        if not app.etat.get("clips_question"):
            app.etat["clips_question"] = True
            app.sauver()
            app.tg.message(
                "🎥 <b>Vidéo bien reçue !</b> Une question avant de l'ajouter à tes clips, une seule fois :\n"
                "je range tes vidéos dans le dépôt GitHub du bot, qui est <b>public</b>, comme celles qui y sont déjà. "
                "Quelqu'un qui trouve cette page pourrait les voir, même celles que tu n'as pas publiées.\n"
                "D'accord pour y mettre les vidéos que tu m'envoies ici ?",
                [[("✅ Oui, ajoute-les", "vd:oui"), ("❌ Non", "vd:non")]])
        return
    nb = len(app.etat["videos"])
    app.tg.message(f"📥 {nb} vidéo{'s' if nb > 1 else ''} : je prépare, ça prend une à deux minutes…", silencieux=True)
    ajoutes, soucis, avec_suite, petite = [], [], [], False
    while app.etat["videos"]:
        video = app.etat["videos"][0]
        video["essais"] += 1
        app.sauver()                                     # si le bot est coupé ici, il reprend cette vidéo (deux fois au plus)
        try:
            if video["essais"] > 2:
                raise render.MontageErreur("une vidéo m'a bloqué deux fois : renvoie-la autrement")
            clips, floue = _preparer(app, video)
            petite = petite or floue
            ajoutes += clips
            if video["phrase"] or video["cible"]:
                avec_suite.append((video, clips[0]))
        except Exception as err:
            store.erreur("vidéo reçue", err)
            soucis.append(str(err))
        app.etat["videos"].pop(0)
        app.sauver()
    connues = fiches(app)
    store.synchroniser("bot : nouveaux clips")
    if ajoutes:
        lignes = [f"✅ <b>{len(ajoutes)} clip{'s' if len(ajoutes) > 1 else ''} ajouté{'s' if len(ajoutes) > 1 else ''}</b> : "
                  f"tu en as {len(app.source.lister())}. Ils serviront dès les prochains Reels."]
        lignes += [f"{n}. {e(connues.get(c, {}).get('texte') or 'je le regarderai au prochain plan')}"
                   for n, c in enumerate(ajoutes, start=1)]
        if petite:
            lignes.append("\n💡 L'image est arrivée un peu petite, elle sera moins nette. La prochaine fois : filme à la "
                          "verticale, puis envoie-la avec 📎 → <b>Fichier</b> (20 Mo au plus), Telegram ne la compresse pas.")
        boutons = [(f"🗑 Retirer le {n}" if len(ajoutes) > 1 else "🗑 Le retirer", f"cr:{c}") for n, c in enumerate(ajoutes, start=1)]
        app.tg.message("\n".join(lignes), [boutons[k:k + 2] for k in range(0, len(boutons), 2)], silencieux=True)
    if soucis:
        app.tg.message("⚠️ " + "\n".join(e(s[:1].upper() + s[1:]) + "." for s in dict.fromkeys(soucis)))
    for video, clip in avec_suite:
        _utiliser(app, video, clip)


def _preparer(app, video: dict) -> tuple[list[str], bool]:
    """Une vidéo reçue → un ou plusieurs clips prêts à monter (une vidéo longue est coupée en extraits de 10 s environ).

    Renvoie aussi si l'image est petite : Telegram compresse les vidéos envoyées depuis un téléphone.
    """
    if video["poids"] > POIDS_MAX:
        raise render.MontageErreur(TROP_LOURDE)
    SORTIES.mkdir(parents=True, exist_ok=True)
    brut = SORTIES / "video_recue.mp4"
    try:
        brut.write_bytes(app.tg.telecharger(video["fichier"]))
    except TelegramErreur as err:
        raise render.MontageErreur(TROP_LOURDE if "too big" in str(err) else str(err)) from None
    info = render.infos(brut)
    duree = info["duree"]
    if duree < 3:
        raise render.MontageErreur("une vidéo dure moins de 3 secondes : on n'aurait pas le temps de lire une phrase")
    largeur = min(info["largeur"], info["hauteur"] * 9 / 16)     # ce qu'il reste de l'image, recadrée en vertical
    if largeur < 400:
        raise render.MontageErreur("une vidéo serait floue en plein écran : filme à la verticale, et envoie une vidéo de "
                                   "ta galerie (pas une vidéo ronde)")
    nb = 1 if duree <= 14 else min(MORCEAUX_MAX, round(duree / 10))
    clips, numero = [], 1
    for k in range(nb):
        while app.source.chemin(nom := f"tg-{app.maintenant.strftime('%y%m%d-%H%M')}-{numero}.mp4").exists():
            numero += 1
        try:
            render.alleger(brut, app.source.chemin(nom), k * duree / nb, min(duree / nb, 14))
        except render.MontageErreur:
            if k == nb - 1 and not clips:                # aucun extrait n'a marché : la vidéo est vraiment illisible
                raise
            continue
        clips.append(nom)
    brut.unlink(missing_ok=True)
    return clips, largeur < 700


def _utiliser(app, video: dict, clip: str) -> None:
    """Vidéo envoyée avec une phrase : un Reel prêt. En réponse à un aperçu : elle remplace la vidéo de ce Reel."""
    from . import planner
    phrase = render.nettoyer(video["phrase"])
    plan = app.plan()
    reel = next((r for r in plan["reels"] if video["cible"] and r.get("tg_message_id") == video["cible"]
                 and r["statut"] in ("propose", "valide")), None) if plan.get("date") == app.jour else None
    if phrase and (souci := planner.phrase_refusee(phrase)):
        app.tg.message(souci)
        phrase = ""
    if reel:
        reel["phrase"] = phrase or reel["phrase"]
        planner.habiller(app, reel, set(), impose=clip)
        planner.remplacer_apercu(app, plan, reel)
        app.tg.message("🎞 C'est ta vidéo sur ce Reel maintenant : l'aperçu est juste au-dessus.", silencieux=True)
    elif phrase:
        planner.depuis_phrase(app, phrase, clip)
        app.tg.message("🎬 Ton Reel est prêt, juste au-dessus : ta vidéo, ta phrase. ✅ pour le publier.")


def retirer(app, clip: str) -> str:
    """Supprime un clip ajouté par erreur ; les Reels en attente qui l'utilisent changent de vidéo."""
    from . import planner
    if clip not in app.source.lister():
        return "Ce clip est déjà retiré."
    app.source.chemin(clip).unlink()
    connues = store.lire("clips", {})
    connues.pop(clip, None)
    store.ecrire("clips", connues)
    plan = app.plan()
    for reel in plan.get("reels", []) if plan.get("date") == app.jour else []:
        if reel["clip"] == clip and reel["statut"] in ("propose", "valide"):
            planner.habiller(app, reel, {r["clip"] for r in plan["reels"]})
            planner.remplacer_apercu(app, plan, reel)
    store.synchroniser("bot : clip retiré")
    return f"🗑 Clip retiré. Il t'en reste {len(app.source.lister())}."


# ------------------------------------------------------------------ inventaire et idées de tournage
def inventaire(app) -> None:
    """/clips : ce que le bot a en réserve, du moins utilisé au plus utilisé."""
    connues, usages = fiches(app), app.etat["usages"]
    clips = sorted(app.source.lister(), key=lambda c: (len(usages.get(c, [])), (usages.get(c) or [""])[-1]))
    fois = lambda n: "jamais utilisé" if not n else f"{n} fois"
    texte = lambda c: " ".join((connues.get(c, {}).get("texte") or c).split()[:14])
    app.tg.message(f"🎞 <b>Tes {len(clips)} clips</b>, du moins au plus utilisé\n"
                   + "\n".join(f"• <i>{fois(len(usages.get(c, [])))}</i> · {e(texte(c))}…" for c in clips[:45])
                   + "\n\n➕ Pour en ajouter : envoie-moi une vidéo ici, filmée à la verticale. Avec une phrase en légende, "
                     "j'en fais tout de suite un Reel. /filmer pour savoir quoi filmer.")


def a_filmer(app) -> None:
    """/filmer : les cinq plans qui manquent le plus."""
    from . import variete
    plans = llm.plans_a_filmer({c: f.get("texte", "") for c, f in fiches(app).items()},
                               [p["phrase"] for p in variete.historique()[-30:]])
    app.tg.message("🎥 <b>5 plans à filmer</b> (une minute chacun)\n"
                   + "\n".join(f"{n}. {e(p['quoi'])}\n    <i>pour : {e(p['pour'])}</i>" for n, p in enumerate(plans, start=1))
                   + "\n\nTéléphone posé à la verticale, 8 à 10 secondes, sans parler, avec de la place sous ton menton pour le "
                     "texte. Envoie-moi les vidéos ici, je m'occupe du reste.")
