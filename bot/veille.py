"""Veille FR + US via Business Discovery (API officielle) : Reels des dernières 48 h et sur-performances."""
import io
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from statistics import median

import requests
from PIL import Image

from . import llm, recherche, render, store, temps, tendances
from .config import RACINE
from .meta import MetaErreur
from .telegram import e

PAQUET = 12                 # Reels lus en un seul appel à Claude
LECTURES_MAX = 36           # Reels lus par passage ; les autres reviennent au tour suivant de leur compte
AUTRE_ALPHABET = re.compile(r"[\u0370-\u1dff\u2e80-\ud7ff]")      # hindi, arabe, cyrillique, chinois… : pas une tendance US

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
Chaque matin, je cherche sur le web les formats américains du moment et je surveille des comptes de moins de 100 000 abonnés dont un Reel a explosé. Tu peux m'aider : quand un Reel avec une phrase te fait tilt dans ton fil, fais une <b>capture d'écran</b> et envoie-la-moi ici (tu peux aussi m'écrire la phrase).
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


def lancer(app) -> None:
    """Le matin, avant le plan : un lot de comptes deux fois plus grand, et les légendes françaises à ne pas recopier."""
    surveiller(app, lot=40)
    reels = store.lire("inspirations", {"reels": []})["reels"]
    store.ecrire("veille", {"date": app.jour, "legendes_fr": [r["legende"] for r in reels if r["pays"] == "FR" and r.get("legende")][:40]})


def cle_phrase(phrase: str) -> str:
    """Identifiant stable d'un Reel, tiré de son texte : le même d'un jour à l'autre."""
    return re.sub(r"[^a-z0-9]+", "-", phrase.lower()).strip("-")[:50]


def valable(r: dict) -> bool:
    """Une phrase lisible, d'un Reel qui a fait au moins aussi bien que l'ordinaire de son propre compte."""
    return not AUTRE_ALPHABET.search(r["phrase"]) and (r.get("x_ordinaire") or 1) >= 1


def varier(reels: list, par_compte: int = 2) -> list:
    """Deux Reels par compte au plus : un seul créateur ne remplit pas toute la liste."""
    compte, gardes = Counter(), []
    for r in reels:
        compte[r["compte"]] += 1
        if compte[r["compte"]] <= par_compte:
            gardes.append(r)
    return gardes


def surveiller(app, lot: int = 20) -> None:
    """À chaque passage, par roulement : les Reels de petits comptes qui ont fait beaucoup plus que leur audience.

    Critères du créateur : compte de moins de 100 000 abonnés, beaucoup de vues, beaucoup d'interactions, une seule
    phrase à l'écran. Claude n'est appelé que s'il y a un nouveau Reel à lire. Un Reel n'est noté « lu » qu'une fois
    vraiment lu : si Claude est absent, il est repris quand le tour de son compte revient.
    """
    liste = comptes()
    noms = [(n, p) for p in ("us", "fr") for n in liste.get(p, [])
            if not recherche.COMPTE_HORS_SUJET.search(n)]
    if not noms:
        return
    app.compte()
    passages = app.etat.setdefault("tour_veille", {})
    noms = sorted(noms, key=lambda x: passages.get(x[0], ""))[:lot]        # les moins récemment regardés d'abord
    memoire = store.lire("inspirations", {"reels": []})
    app.etat.pop("vus_veille", None)                 # ancienne liste : elle contenait aussi des Reels jamais lus
    lus = app.etat.setdefault("lus_veille", [])
    deja, retenus = set(lus), {r.get("lien") for r in memoire["reels"]} - {"", None}
    limite = app.maintenant - temps.timedelta(days=10)
    nouveaux, mentions = [], []
    for nom, pays in noms:
        passages[nom] = app.maintenant.isoformat(timespec="minutes")
        try:
            bd = app.meta.decouverte(nom, app.cfg["veille_medias"])
        except MetaErreur as err:
            if err.jeton_invalide:
                raise
            continue
        abonnes, reels = bd.get("followers_count") or 0, _reels(bd["medias"])
        vues = [r.get("view_count") or 0 for r in reels]
        if len(reels) < 3 or not any(vues) or not 0 < abonnes < app.cfg["veille_abonnes_max"]:
            continue
        for r in reels:
            v, likes = r.get("view_count") or 0, r.get("like_count") or 0
            ordinaire = max(1, median([x.get("view_count") or 0 for x in reels if x is not r]))
            if (r.get("id") in deja or r.get("permalink") in retenus
                    or not r.get("timestamp") or temps.depuis_iso(r["timestamp"]) < limite
                    or v < app.cfg["veille_vues_min"] or 0 < likes < 0.005 * v          # trop peu vu, ou vues achetées
                    or not (v > app.cfg["veille_facteur"] * ordinaire or v > 2 * abonnes and v >= ordinaire)):
                continue
            reactions = (r.get("like_count") or 0) + (r.get("comments_count") or 0)
            mentions += [(m, pays) for m in re.findall(r"@([A-Za-z0-9._]{3,30})", r.get("caption") or "")]
            nouveaux.append({"compte": nom, "pays": pays.upper(), "abonnes": abonnes, "vues": v,
                             "x_ordinaire": round(v / ordinaire, 1), "x_abonnes": round(v / abonnes, 2),
                             "likes": r.get("like_count") or 0, "commentaires": r.get("comments_count") or 0,
                             "interactions_pct": round(100 * reactions / v, 1) if v else 0, "date": app.jour,
                             "legende": (r.get("caption") or "")[:200], "lien": r.get("permalink", ""),
                             "_id": r["id"], "_image": r.get("thumbnail_url") or "", "_video": r.get("media_url") or ""})
    nouveaux.sort(key=lambda f: f["x_abonnes"] * (1 + f["interactions_pct"] / 10), reverse=True)
    nouveaux = nouveaux[:LECTURES_MAX]
    _lire_phrases(nouveaux)
    app.etat["lus_veille"] = (lus + [f["_id"] for f in nouveaux if not f.get("_a_relire")])[-1500:]
    actifs = set(liste.get("us", [])) | set(liste.get("fr", []))
    app.etat["tour_veille"] = {n: q for n, q in passages.items() if n in actifs}
    app.sauver()
    if mentions:
        recherche.proposer(mentions)                 # comptes cités (« idée de @… ») : vérifiés au passage suivant
    if not nouveaux:
        return
    bons = [{k: v for k, v in f.items() if not k.startswith("_")} | {"phrase": f["phrase_ecran"]}
            for f in nouveaux if f.get("une_phrase") and f.get("phrase_ecran")]
    bons = [r for r in bons if valable(r)]
    vieux = temps.jour_iso(app.maintenant - temps.timedelta(days=recherche.VIE_JOURS))
    reels = bons + [r for r in memoire["reels"] if r["date"] >= vieux and valable(r)]
    reels.sort(key=lambda f: f["x_abonnes"] * (1 + f["interactions_pct"] / 10), reverse=True)
    uniques = {}
    for f in reels:                                  # une même phrase republiée par un compte ne compte qu'une fois
        garde = uniques.setdefault(cle_phrase(f["phrase"]), f)
        for k in ("mecanisme", "declencheur"):
            garde[k] = garde.get(k) or f.get(k) or ""
    reels = list(uniques.values())
    store.ecrire("inspirations", {"reels": reels[:200], "dernier_lot": {
        "quand": app.maintenant.strftime("%d/%m %H:%M"), "comptes": len(noms), "reels_retenus": len(nouveaux),
        "images_lues": sum("une_phrase" in f for f in nouveaux), "une_phrase": len(bons),
        "a_relire": sum(bool(f.get("_a_relire")) for f in nouveaux)}})
    tendances.depuis_veille(app, bons)


def _lire_phrases(fiches: list) -> None:
    """Lit la phrase incrustée des Reels qui sur-performent : sur la couverture, sinon dans la vidéo elle-même.

    Ceux qui n'ont pas pu être lus parce que Claude ou le réseau était absent sont marqués « _a_relire ».
    """
    obtenues = _lire(fiches, lambda i, f: _couverture(f) if f["_image"] else _extrait(i, f))
    if len(fiches) > 2 and not any("une_phrase" in f for f in fiches):      # tout le lot d'un coup : une panne, pas des
        if not obtenues:                                                    # Reels illisibles
            store.erreur("lecture des Reels repérés", f"aucune des {len(fiches)} images n'a pu être téléchargée : à relire plus tard")
        for f in fiches:
            f["_a_relire"] = True
    # beaucoup de couvertures n'ont pas le texte : on regarde alors une image de la vidéo, quand Meta la donne
    _lire([f for f in fiches if f["_image"] and f["_video"] and not f.get("phrase_ecran") and not f.get("_a_relire")], _extrait)


def _couverture(f: dict) -> bytes:
    tampon = io.BytesIO()
    Image.open(io.BytesIO(requests.get(f["_image"], timeout=30).content)).convert("RGB").save(tampon, "JPEG", quality=80)
    return tampon.getvalue()


def _extrait(i: int, f: dict) -> bytes | None:
    dossier = RACINE / "sorties"
    dossier.mkdir(exist_ok=True)
    cap = render.capture(f["_video"], dossier / f"veille_{i}.jpg", 1.5) if f["_video"] else None
    return cap.read_bytes() if cap else None


def _lire(fiches: list, image) -> int:
    """Fait lire les images de ces Reels par Claude, par paquets lus en même temps. Renvoie le nombre d'images obtenues."""
    images, concernes = [], []
    for i, f in enumerate(fiches):
        try:
            octets = image(i, f)
        except Exception:
            octets = None
        if octets:
            images.append(octets)
            concernes.append(f)
    with ThreadPoolExecutor(3) as trois:
        list(trois.map(lambda k: _lire_paquet(images[k:k + PAQUET], concernes[k:k + PAQUET]), range(0, len(images), PAQUET)))
    return len(images)


def _lire_paquet(images: list, fiches: list) -> None:
    try:
        lus = llm.lire_reels(images)
    except llm.LLMErreur as err:
        if not err.passagere and len(images) > 1:    # une seule image suffit à bloquer tout le paquet : on l'isole
            moitie = len(images) // 2
            _lire_paquet(images[:moitie], fiches[:moitie])
            _lire_paquet(images[moitie:], fiches[moitie:])
            return
        store.erreur(f"lecture de {len(images)} Reel(s) repéré(s), " + ("à relire plus tard" if err.passagere else "laissé(s) de côté"), err)
        for f in fiches:
            f["_a_relire"] = err.passagere
        return
    for n, f in enumerate(fiches, start=1):
        if n in lus:
            f["phrase_ecran"], f["une_phrase"] = lus[n]["texte"].strip(), lus[n]["une_phrase"]
            f["mecanisme"], f["declencheur"] = lus[n].get("mecanisme", ""), lus[n].get("declencheur", "")
