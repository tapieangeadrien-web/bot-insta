"""Veille FR + US via Business Discovery (API officielle) : Reels des dernières 48 h et sur-performances."""
import io
from statistics import mean

import requests
from PIL import Image

from . import llm, render, store, temps
from .config import RACINE
from .meta import MetaErreur
from .telegram import e

# Candidats de départ : chacun est vérifié par l'API (compte pro, public, Reels récents) avant validation.
CANDIDATS = {
    "fr": ["lenasituations", "noholita", "natoogram", "paulmirabel", "camillelellouche", "inesreg",
           "justriadh", "pierrecroce", "enjoyphoenix", "swanperisse"],
    "us": ["corporatenatalie", "loewhaley", "brittany_broski", "delaneyrowe", "sabrinabrier", "hannahberner",
           "kallmekris", "itscaitlinhello", "elysemyers", "alixearle"],
}


def comptes() -> dict:
    return store.lire("comptes", {"valides": False, **CANDIDATS})


def _reels(medias: list) -> list:
    return [m for m in medias if m.get("media_product_type") == "REELS"
            or (not m.get("media_product_type") and m.get("view_count") is not None)]


def verifier_comptes(app) -> None:
    """Contrôle chaque compte proposé et demande une validation unique sur Telegram."""
    app.compte()
    liste, lignes = comptes(), []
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
