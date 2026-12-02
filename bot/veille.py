"""Veille FR + US via Business Discovery (API officielle) : Reels des dernières 48 h et sur-performances."""
import io
from statistics import mean

import requests
from PIL import Image

from . import llm, render, store, temps, tendances
from .config import RACINE
from .meta import MetaErreur
from .telegram import e

# Pas de liste de gros comptes imposée : la veille se remplit avec les comptes de taille moyenne repérés sur les
# captures que le créateur envoie depuis son fil (voir tendances.py), ou ajoutés à la main (/ajouter).
CANDIDATS = {"fr": [], "us": []}


def comptes() -> dict:
    liste = store.lire("comptes", None)
    if not liste or not liste.get("valides"):
        # rien encore, ou ancienne liste de gros comptes jamais validée : on repart d'une liste vide
        liste = {"valides": True, "fr": list(CANDIDATS["fr"]), "us": list(CANDIDATS["us"])}
    return liste


def _reels(medias: list) -> list:
    return [m for m in medias if m.get("media_product_type") == "REELS"
            or (not m.get("media_product_type") and m.get("view_count") is not None)]


EXPLICATION_TENDANCES = """🔎 <b>Comment je repère les tendances</b>
Je ne suis pas une liste de gros comptes. Quand un Reel avec une phrase te fait tilt dans ton fil, fais une <b>capture d'écran</b> et envoie-la-moi ici (tu peux aussi m'écrire la phrase).
• Je lis la phrase et je la range avec celles qui reprennent la même idée.
• Dès qu'un format revient sur <b>3 Reels différents</b>, c'est une tendance : je l'utilise en priorité dans les plans du jour, avec une phrase originale.
• Si le @ du créateur est visible et que c'est un compte de taille moyenne, je l'ajoute seul à ma veille quotidienne.
Je relève mes messages toutes les 30 minutes : la réponse peut mettre un peu de temps."""


def verifier_comptes(app) -> None:
    """Contrôle chaque compte proposé et demande une validation unique sur Telegram."""
    app.compte()
    liste, lignes = comptes(), []
    if not liste["fr"] and not liste["us"]:
        app.tg.message(EXPLICATION_TENDANCES)
        store.ecrire("comptes", liste)
        return
    for pays in ("fr", "us"):
        lignes.append(f"\n<b>{'🇫🇷 France' if pays == 'fr' else '🇺🇸 États-Unis'}</b>")
        gardes = []
        for nom in liste[pays]:
            try:
                bd = app.meta.decouverte(nom, 8)
                nb = len(_reels(bd["medias"]))
                if nb == 0:
                    lignes.append(f"➖ @{e(nom)} : aucun Reel récent, retiré")
                    continue
                gardes.append(nom)
                lignes.append(f"✅ @{e(nom)} · {bd.get('followers_count', 0):,} abonnés · {nb}/8 Reels".replace(",", " "))
            except MetaErreur as err:
                if err.jeton_invalide:
                    raise
                lignes.append(f"➖ @{e(nom)} : introuvable ou pas un compte pro public, retiré")
        liste[pays] = gardes
    store.ecrire("comptes", liste)
    app.tg.message(
        "🔎 <b>Comptes à surveiller (niche humour / lifestyle, phrase sur vidéo)</b>\n"
        "Vérifiés un par un avec l'API officielle." + "\n".join(lignes) +
        "\n\nAjoute ou retire ce que tu veux : <code>/ajouter fr nomducompte</code>, "
        "<code>/ajouter us nomducompte</code>, <code>/retirer nomducompte</code>. Puis valide une fois :",
        [[("✅ Valider cette liste", "comptes_ok")]])


def lancer(app) -> dict | None:
    liste = comptes()
    if not liste.get("valides"):
        return None
    app.compte()
    limite = app.maintenant - temps.timedelta(hours=48)
    recents, sur, erreurs, legendes_fr = [], [], [], []
    for pays in ("fr", "us"):
        for nom in liste[pays]:
            try:
                bd = app.meta.decouverte(nom, app.cfg["veille_medias"])
            except MetaErreur as err:
                if err.jeton_invalide:
                    raise
                erreurs.append(nom)
                continue
            reels = _reels(bd["medias"])
            vues = [r.get("view_count") or 0 for r in reels]
            if not reels or not any(vues):
                continue
            moyenne, abonnes = mean(vues), bd.get("followers_count") or 1
            for r in reels:
                if not r.get("timestamp") or temps.depuis_iso(r["timestamp"]) < limite:
                    continue
                v = r.get("view_count") or 0
                fiche = {"compte": nom, "pays": pays.upper(), "vues": v, "likes": r.get("like_count", 0),
                         "commentaires": r.get("comments_count", 0), "vues_par_abonne": round(v / abonnes, 2),
                         "x_moyenne": round(v / moyenne, 2) if moyenne else 0,
                         "legende": (r.get("caption") or "")[:200], "lien": r.get("permalink", ""),
                         "_image": r.get("thumbnail_url") or "", "_video": r.get("media_url") or ""}
                recents.append(fiche)
                if pays == "fr" and fiche["legende"]:
                    legendes_fr.append(fiche["legende"])
                if v > app.cfg["veille_facteur"] * moyenne:
                    sur.append(fiche)
    sur.sort(key=lambda f: f["x_moyenne"], reverse=True)
    _lire_phrases(sur[:8])
    tendances.depuis_veille(app, sur[:8])
    publics = lambda fiches: [{k: v for k, v in f.items() if not k.startswith("_")} for f in fiches]
    resultat = {"date": app.jour, "nb_reels_48h": len(recents), "surperformants": publics(sur[:15]),
                "legendes_fr": legendes_fr[:40], "comptes_en_erreur": erreurs, "analyse": {}}
    if recents:
        hier = store.lire("veille", {}).get("analyse", {})
        resultat["analyse"] = llm.analyser_veille({
            "surperformants": resultat["surperformants"],
            "autres_reels_48h": publics(sorted(recents, key=lambda f: f["vues"], reverse=True)[:40]),
            "analyse_de_la_veille_pour_voir_ce_qui_s_essouffle": hier})
    store.ecrire("veille", resultat)
    if len(erreurs) >= 3:
        app.alerte("veille", "Comptes illisibles en veille : " + ", ".join("@" + n for n in erreurs))
    return resultat


def surveiller(app) -> None:
    """À chaque passage : nouveaux Reels qui sur-performent chez les comptes surveillés (repérés sur tes captures).

    Léger : quelques appels Business Discovery ; Claude n'est appelé que s'il y a un nouveau Reel à lire.
    """
    liste = comptes()
    noms = [(n, p) for p in ("fr", "us") for n in liste.get(p, [])]
    if not noms:
        return
    app.compte()
    vus = app.etat.setdefault("vus_veille", [])
    limite = app.maintenant - temps.timedelta(hours=48)
    nouveaux = []
    for nom, pays in noms:
        try:
            bd = app.meta.decouverte(nom, 8)
        except MetaErreur as err:
            if err.jeton_invalide:
                raise
            continue
        reels = _reels(bd["medias"])
        vues = [r.get("view_count") or 0 for r in reels]
        if len(reels) < 3 or not any(vues):
            continue
        moyenne = mean(vues)
        for r in reels:
            v = r.get("view_count") or 0
            if (r.get("id") in vus or not r.get("timestamp") or temps.depuis_iso(r["timestamp"]) < limite
                    or v <= app.cfg["veille_facteur"] * moyenne):
                continue
            vus.append(r["id"])
            nouveaux.append({"compte": nom, "pays": pays.upper(), "vues": v, "x_moyenne": round(v / moyenne, 2),
                             "legende": (r.get("caption") or "")[:200], "lien": r.get("permalink", ""),
                             "_image": r.get("thumbnail_url") or "", "_video": r.get("media_url") or ""})
    app.etat["vus_veille"] = vus[-400:]
    app.sauver()
    if nouveaux:
        _lire_phrases(nouveaux[:8])
        tendances.depuis_veille(app, nouveaux[:8])


def _lire_phrases(fiches: list) -> None:
    """Lit la phrase incrustée des Reels qui sur-performent, à partir de leur image de couverture."""
    dossier, images, concernes = RACINE / "sorties", [], []
    dossier.mkdir(exist_ok=True)
    for i, f in enumerate(fiches):
        octets = None
        try:
            if f["_image"]:
                brut = requests.get(f["_image"], timeout=30).content
                tampon = io.BytesIO()
                Image.open(io.BytesIO(brut)).convert("RGB").save(tampon, "JPEG", quality=80)
                octets = tampon.getvalue()
            elif f["_video"]:
                cap = render.capture(f["_video"], dossier / f"veille_{i}.jpg")
                octets = cap.read_bytes() if cap else None
        except Exception:
            octets = None
        if octets:
            images.append(octets)
            concernes.append(f)
    if not images:
        return
    try:
        textes = llm.lire_phrases(images)
        for n, f in enumerate(concernes, start=1):
            f["phrase_ecran"] = textes.get(n, "")
    except llm.LLMErreur:
        pass
