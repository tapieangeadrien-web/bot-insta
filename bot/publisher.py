"""Publication des Reels à leur heure, avec musique, réel d'essai, limites et replis.

Règle d'or : ne jamais publier deux fois le même Reel. Avant d'envoyer quoi que ce soit, le Reel passe
« en_cours » dans le plan (enregistré tout de suite) et le bot vérifie qu'il n'est pas déjà sur Instagram.
"""
import time

from . import planner, store, temps
from .meta import MetaErreur
from .telegram import e

FINIS = ("publie", "refuse", "echec", "saute", "expire")


def publier_dus(app) -> None:
    plan = app.plan()
    if plan.get("date") != app.jour or app.etat["mode"] == "pause":
        return
    total, tolerance = len(plan["reels"]), temps.timedelta(minutes=app.cfg["tolerance_min"])
    for reel in plan["reels"]:
        heure = temps.a_heure(app.maintenant, reel["creneau"])
        if reel["statut"] == "en_cours":            # passage précédent interrompu en pleine publication
            _reprendre(app, plan, reel)
        elif reel["statut"] in FINIS or app.bientot < heure:
            continue
        else:
            pret = reel["statut"] == "valide" or (app.etat["mode"] == "auto" and reel["statut"] == "propose")
            if app.maintenant > heure + tolerance:
                reel["statut"] = "saute" if pret else "expire"
                if pret:
                    app.dire(f"⏭ Créneau {reel['creneau']} sauté : le bot n'a pas pu tourner à temps "
                             f"(plus de {app.cfg['tolerance_min']} min de retard).")
            elif pret:
                publier(app, plan, reel)
            else:
                continue
        store.ecrire("plan", plan)
        planner.rafraichir(app, reel, total)


def _deja_sorti(app, reel: dict) -> str:
    """Identifiant du Reel s'il est déjà sur Instagram aujourd'hui avec cette légende, sinon chaîne vide."""
    try:
        for m in app.meta.mes_medias(12):
            if ((m.get("caption") or "").strip() == reel["legende"].strip()
                    and temps.jour_iso(temps.depuis_iso(m["timestamp"])) == app.jour):
                return m["id"]
    except (MetaErreur, KeyError, ValueError):
        pass
    return ""


def _reprendre(app, plan: dict, reel: dict) -> None:
    app.compte()
    media_id = _deja_sorti(app, reel)
    if media_id:
        _succes(app, plan, reel, media_id, ["retrouvé sur Instagram après une interruption du bot"],
                reel["essai"], bool(reel.get("son")))
    else:
        reel["statut"] = "echec"
        app.dire(f"⚠️ La publication de {reel['creneau']} a été interrompue. Vérifie sur Instagram si le Reel "
                 f"« {e(reel['phrase'])} » est sorti : je ne le renvoie pas, pour éviter un doublon.")


def publier(app, plan: dict, reel: dict) -> None:
    app.compte()
    if not reel.get("legende_perso"):
        reel["legende"] = planner.sans_hashtags(reel["legende"]) or reel["phrase"]
    try:
        quota = app.meta.limite()
        if quota["utilise"] >= quota["total"]:
            reel["statut"] = "saute"
            app.alerte("limite", f"Limite de publication Instagram atteinte ({quota['utilise']}/{quota['total']} "
                                 f"sur 24 h). Créneau {reel['creneau']} sauté.")
            return
    except MetaErreur as err:
        if err.jeton_invalide:
            reel["statut"] = "echec"
            app.alerte("jeton", "Le jeton Meta n'est plus valide : plus rien ne peut être publié. "
                                "Refais l'étape « jeton » du guide et mets à jour le secret META_ACCESS_TOKEN.")
            return
        # impossible de lire la limite : on tente quand même, Meta refusera si elle est atteinte
    media_id = _deja_sorti(app, reel)
    if media_id:
        _succes(app, plan, reel, media_id, ["déjà présent sur Instagram : pas de second envoi"],
                reel["essai"], bool(reel.get("son")))
        return
    chemin = planner.fabriquer(app, reel)
    reel["statut"] = "en_cours"
    store.ecrire("plan", plan)
    sans_musique, erreur = False, None
    for tentative in (1, 2):
        reel["tentatives"] = tentative
        try:
            media_id, notes, essai_reel, son_reel = _envoyer(app, reel, chemin, sans_musique)
        except MetaErreur as err:
            erreur = err
            if err.jeton_invalide or err.limite_atteinte:
                break
            # 2e tentative sans musique si c'est elle qui bloque, sauf en « musique seule » (jamais de Reel muet)
            sans_musique = app.cfg.get("garder_son_clip", True) and "audio" in str(err).lower()
            time.sleep(20)
            continue
        _succes(app, plan, reel, media_id, notes, essai_reel, son_reel)
        return
    reel["statut"] = "echec"
    store.ecrire("plan", plan)
    app.dire(f"❌ <b>Créneau {reel['creneau']} sauté</b> après {reel['tentatives']} échec(s).\n"
             f"« {e(reel['phrase'])} »\nRaison donnée par Meta : {e(erreur)}")


def _envoyer(app, reel: dict, chemin, sans_musique: bool):
    """Crée le conteneur avec le maximum d'options acceptées, envoie le fichier, publie.

    Ordre : musique + essai → (si refusé) musique seule → (si refusé) son d'origine.
    Pour chaque combinaison : envoi direct du fichier, sinon passage par une URL si Meta l'exige.
    """
    cfg, caps, notes = app.cfg, app.etat["capacites"], []
    audio = None
    if reel.get("son") and not sans_musique:
        audio = {"audio_id": reel["son"]["audio_id"], "audio_volume": cfg["audio_volume"],
                 "video_volume": cfg["video_volume"]}
    seulement = bool(cfg.get("essais_seulement")) and reel["essai"]
    combinaisons = [(audio, reel["essai"])]
    if reel["essai"] and not seulement:
        combinaisons.append((audio, False))
    if audio and cfg.get("garder_son_clip", True):
        # sans musique, le Reel garde le son du clip ; si on a choisi « musique seule », on ne publie pas un Reel muet
        combinaisons.append((None, reel["essai"] if seulement else False))
    derniere = None
    for son, essai in combinaisons:
        options = bool(son or essai)
        modes = ["direct"]
        if options and cfg["repli_url_telegram"] and reel.get("tg_file_id"):
            modes.append("url")
        for mode in modes:
            if mode == "direct" and options and caps.get("options_en_direct") is False and "url" in modes:
                continue
            try:
                if mode == "direct":
                    conteneur, uri = app.meta.creer_conteneur(reel["legende"], son, essai)
                else:
                    conteneur, uri = app.meta.creer_conteneur(reel["legende"], son, essai,
                                                              video_url=app.tg.url_fichier(reel["tg_file_id"]))
            except MetaErreur as err:
                if err.jeton_invalide or err.limite_atteinte:
                    raise
                derniere = err
                if mode == "direct" and options and err.parametre_refuse:
                    caps["options_en_direct"] = False
                continue
            except Exception as err:      # souci côté Telegram pour l'URL de repli
                derniere = MetaErreur(f"Repli par URL impossible : {err}")
                continue
            if mode == "direct":
                if options:
                    caps["options_en_direct"] = True
                app.meta.televerser(uri, chemin)
            app.sauver()
            app.meta.attendre(conteneur)
            media_id = app.meta.publier_conteneur(conteneur)
            if son and mode == "direct":
                # contrôle : Meta a-t-il vraiment attaché la musique en envoi direct ?
                constat = app.meta.type_audio(media_id)
                if constat == "ORIGINAL_SOUND":
                    caps["options_en_direct"] = False
                    notes.append("Meta a ignoré la musique en envoi direct : les prochains Reels passeront par l'URL de repli")
                    son = None
                elif constat == "MUSIC":
                    caps["musique_verifiee"] = True
                app.sauver()
            if reel["essai"] and not essai:
                notes.append(f"réel d'essai refusé par Meta ({derniere}) → publié en Reel normal")
            if reel.get("son") and not son and not any("ignoré la musique" in n for n in notes):
                notes.append("musique non attachée → publié " + ("avec le son d'origine" if cfg.get("garder_son_clip", True)
                                                                   else "sans son")
                             + (f" ({derniere})" if derniere and not sans_musique else ""))
            return media_id, notes, essai, bool(son)
    if seulement and derniere:
        raise MetaErreur(f"réel d'essai refusé par Meta ({derniere}) ; réglage « essais seulement » : "
                         "pas de publication en Reel normal")
    raise derniere or MetaErreur("Publication impossible.")


def _succes(app, plan: dict, reel: dict, media_id: str, notes: list, essai_reel: bool, son_reel: bool) -> None:
    reel.update(statut="publie", media_id=media_id, essai_effectif=essai_reel)
    store.ecrire("plan", plan)                       # d'abord : graver que c'est publié
    lien = app.meta.lien(media_id)
    reel["lien"] = lien
    app.etat["usages"].setdefault(reel["clip"], []).append(app.jour)
    app.etat["usages"][reel["clip"]] = app.etat["usages"][reel["clip"]][-30:]
    app.etat["signatures"] = (app.etat["signatures"] + [reel["signature"]])[-3000:]
    app.sauver()
    son = reel["son"] if (reel.get("son") and son_reel) else None
    store.csv_ajouter({
        "date": app.jour, "heure": app.maintenant.strftime("%H:%M"), "clip": reel["clip"],
        "variation": planner.render.etiquette(reel["recette"]), "phrase": reel["phrase"],
        "structure": reel["structure"], "inspiration": reel["inspiration"],
        "son": f"{son['titre']} — {son['artiste']}" if son else "son d'origine", "son_id": son["audio_id"] if son else "",
        "essai": "oui" if essai_reel else "non", "media_id": media_id, "lien": lien,
        "publie_le": app.maintenant.isoformat(timespec="minutes"),
        "passe_public": "inconnu" if essai_reel else "n/a",
    })
    store.ecrire("plan", plan)
    store.synchroniser(f"bot : Reel publié ({reel['creneau']})")
    texte = (f"🚀 <b>Publié à {app.maintenant.strftime('%H:%M')}</b> ({'essai' if essai_reel else 'normal'})\n"
             f"« {e(reel['phrase'])} »" + (f"\n{e(lien)}" if lien else ""))
    if notes:
        texte += "\nℹ️ " + e(" ; ".join(notes))
    app.dire(texte, silencieux=not notes)
