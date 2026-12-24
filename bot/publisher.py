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
    tolerance = temps.timedelta(minutes=app.cfg["tolerance_min"])
    for reel in plan["reels"]:
        heure = temps.a_heure(app.maintenant, reel["creneau"])
        if reel["statut"] == "en_cours":            # passage précédent interrompu en pleine publication
            _reprendre(app, plan, reel)
        elif reel["statut"] in FINIS or app.bientot < heure:
            continue
        elif essai_bloque(app, reel):
            if reel["statut"] == "valide":
                rappeler_confirmation(app)          # un Reel validé attend : on repose la question, bien visible
            continue
        else:
            pret = reel["statut"] == "valide" or (app.etat["mode"] == "auto" and reel["statut"] == "propose")
            if app.maintenant > heure + tolerance:
                if not pret and app.cfg.get("publier_a_la_validation"):
                    continue                        # pas d'heure limite : il part quand le créateur appuie sur ✅
                reel["statut"] = "saute" if pret else "expire"
                if pret:
                    app.dire(f"⏭ Créneau {reel['creneau']} sauté : le bot n'a pas pu tourner à temps "
                             f"(plus de {app.cfg['tolerance_min']} min de retard).")
            elif pret:
                reel.setdefault("choix", "lui" if reel["statut"] == "valide" else "auto")
                publier(app, plan, reel)
            else:
                continue
        store.ecrire("plan", plan)
        planner.rafraichir(app, reel)


def _deja_sorti(app, reel: dict) -> str:
    """Identifiant du Reel s'il est déjà sur Instagram aujourd'hui avec cette légende, sinon chaîne vide."""
    if not reel["legende"].strip():
        return ""                           # sans légende, impossible de reconnaître le Reel : pas de garde par légende
    try:
        for m in app.meta.mes_medias(12):
            if ((m.get("caption") or "").strip() == reel["legende"].strip()
                    and temps.jour_iso(temps.depuis_iso(m["timestamp"])) == app.jour):
                return m["id"]
    except (MetaErreur, KeyError, ValueError):
        pass
    return ""


def _publier_conteneur(app, conteneur: str) -> str:
    """Publie ; si la réponse de Meta se perd en route, vérifie s'il est sorti avant de conclure à un échec."""
    try:
        return app.meta.publier_conteneur(conteneur)
    except MetaErreur:
        time.sleep(5)
        if app.meta.statut_conteneur(conteneur) == "PUBLISHED":
            return ""                       # sorti, mais identifiant inconnu : surtout ne pas renvoyer
        raise


def _reprendre(app, plan: dict, reel: dict) -> None:
    """Une publication a été coupée : Meta sait si ce conteneur est sorti. Sinon, on publie ce même conteneur."""
    app.compte()
    garde = reel.get("conteneur")
    if garde:
        statut = app.meta.statut_conteneur(garde["id"])
        if statut in ("", "IN_PROGRESS"):
            return                          # Meta ne répond pas encore : on redemandera au prochain passage
        media_id = None
        if statut == "PUBLISHED":
            media_id = _deja_sorti(app, reel)
        elif statut == "FINISHED":
            try:
                media_id = _publier_conteneur(app, garde["id"])
            except MetaErreur as err:
                store.erreur(f"reprise {reel['id']}", err)
        if media_id is not None:
            _succes(app, plan, reel, media_id, ["terminé après une interruption du bot"], garde["essai"], garde["son"])
            return
    elif reel.get("reprises", 0) < 2:       # coupé avant l'étape de publication : rien n'est sorti, aucun doublon possible
        reel["statut"], reel["reprises"] = "valide", reel.get("reprises", 0) + 1
        publier(app, plan, reel)
        return
    media_id = _deja_sorti(app, reel)
    if media_id:
        _succes(app, plan, reel, media_id, ["retrouvé sur Instagram après une interruption du bot"],
                reel["essai"], bool(reel.get("son")))
    else:
        reel["statut"], reel["erreur"] = "echec", "publication interrompue (le passage du bot s'est arrêté en cours)"
        store.erreur(f"publication {reel['id']}", reel["erreur"])
        app.dire(f"⚠️ La publication de {reel['creneau']} a été interrompue. Vérifie sur Instagram si le Reel "
                 f"« {e(reel['phrase'])} » est sorti : je ne le renvoie pas, pour éviter un doublon.")


def essai_bloque(app, reel: dict) -> bool:
    """Vrai tant que le créateur n'a pas confirmé que le premier réel d'essai est bien sorti en essai.

    L'API ne dit pas si un Reel est un essai : seul le créateur peut le voir dans son appli.
    """
    return bool(reel.get("essai")) and app.etat["capacites"].get("essai_confirme") in ("attente", False)


def confirmer_essai(app, annonce: bool = True) -> None:
    """Le créateur a confirmé que les réels d'essai sortent bien en essai : on lève le blocage, tout ce qui
    attendait part maintenant (même validé depuis longtemps)."""
    caps = app.etat["capacites"]
    if caps.get("essai_confirme") is True:
        return
    en_attente = caps.get("essai_confirme") == "attente"
    caps["essai_confirme"] = True
    app.sauver()
    plan = app.plan()
    if plan.get("date") == app.jour:
        for r in plan["reels"]:
            if r["statut"] == "valide" and temps.a_heure(app.maintenant, r["creneau"]) <= app.maintenant:
                r["creneau"] = app.maintenant.strftime("%H:%M")
        store.ecrire("plan", plan)
    if annonce and en_attente:
        app.dire("✅ C'est confirmé : les réels d'essai sortent bien en essai. Je publie maintenant ceux que tu as validés.")


QUESTION_ESSAI = [[("✅ Oui, c'est bien un essai", "ec:oui")], [("❌ Non, il est sur mon profil", "ec:non")]]


def rappeler_confirmation(app, force: bool = False) -> None:
    """Repose la question « le dernier Reel est-il bien un réel d'essai ? » (au plus toutes les 20 minutes)."""
    if app.etat["capacites"].get("essai_confirme") != "attente":
        return
    if not force and time.time() - app.etat.get("rappel_essai", 0) < 20 * 60:
        return
    app.etat["rappel_essai"] = time.time()
    app.sauver()
    dernier = (store.csv_lire() or [{}])[-1]
    attente = sum(1 for r in app.plan().get("reels", []) if r["statut"] == "valide")
    app.dire("🧪 <b>J'ai besoin d'une réponse pour publier</b>\n"
             + (f"{attente} Reel(s) validé(s) attendent.\n" if attente else "")
             + f"Le dernier Reel que j'ai publié (« {e(dernier.get('phrase', ''))} ») devait partir en réel d'essai.\n"
             + (f"{e(dernier['lien'])}\n" if dernier.get("lien") else "")
             + "Ouvre Instagram : est-il dans tes réels d'essai, et PAS sur ton profil public ?", boutons=QUESTION_ESSAI)


def publier(app, plan: dict, reel: dict) -> None:
    if essai_bloque(app, reel):
        return
    app.compte()
    if reel.get("sans_legende"):
        reel["legende"] = ""
    elif not reel.get("legende_perso"):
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
    # l'aperçu validé est déjà hébergé par Telegram : inutile de refaire le montage (30 s de gagnées)
    pret = reel.get("tg_file_id") and (reel["essai"] or reel.get("son"))
    chemin = None if pret else planner.fabriquer(app, reel)
    reel["statut"] = "en_cours"
    store.ecrire("plan", plan)
    sans_musique, erreur = False, None
    for tentative in (1, 2):
        reel["tentatives"] = tentative
        try:
            media_id, notes, essai_reel, son_reel = _envoyer(app, plan, reel, chemin, sans_musique)
        except MetaErreur as err:
            erreur = err
            store.erreur(f"publication {reel['id']} (essai {tentative})",
                         f"{err} [code {err.code}, sous-code {err.sous_code}, http {err.http}]")
            if err.jeton_invalide or err.limite_atteinte:
                break
            # 2e tentative sans musique si c'est elle qui bloque, sauf en « musique seule » (jamais de Reel muet)
            sans_musique = app.cfg.get("garder_son_clip", True) and "audio" in str(err).lower()
            time.sleep(20)
            continue
        _succes(app, plan, reel, media_id, notes, essai_reel, son_reel)
        return
    reel["statut"], reel["erreur"] = "echec", str(erreur)[:300]
    store.ecrire("plan", plan)
    app.dire(f"❌ <b>Créneau {reel['creneau']} sauté</b> après {reel['tentatives']} échec(s).\n"
             f"« {e(reel['phrase'])} »\nRaison donnée par Meta : {e(erreur)}")


def _url_video(app, reel: dict, chemin) -> str:
    """Adresse web temporaire du fichier vidéo, hébergé par Telegram (elle n'est transmise qu'à Meta)."""
    if not reel.get("tg_file_id"):
        _, reel["tg_file_id"] = app.tg.video(chemin, "📤 Fichier transmis à Instagram pour la publication.",
                                             silencieux=True)
    return app.tg.url_fichier(reel["tg_file_id"])


def _envoyer(app, plan: dict, reel: dict, chemin, sans_musique: bool):
    """Crée le conteneur, fournit la vidéo, publie.

    RÈGLE (apprise à nos dépens le 5 décembre) : le réel d'essai et la musique ne sont pris en compte par Meta
    que si la vidéo est fournie par une adresse web (« video_url »). En envoi direct du fichier, Meta accepte
    ces options puis les ignore en silence : le Reel sort en Reel normal, sans musique. Donc dès qu'il y a un
    essai ou une musique, on passe TOUJOURS par l'adresse web ; l'envoi direct ne sert qu'aux Reels sans option.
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
        par_url = bool(son or essai)
        try:
            if par_url:
                if not cfg["repli_url_telegram"]:
                    raise MetaErreur("l'envoi par adresse web est désactivé (repli_url_telegram), or il est "
                                     "indispensable pour un réel d'essai ou une musique")
                conteneur, uri = app.meta.creer_conteneur(reel["legende"], son, essai,
                                                          video_url=_url_video(app, reel, chemin))
            else:
                conteneur, uri = app.meta.creer_conteneur(reel["legende"])
        except MetaErreur as err:
            if err.jeton_invalide or err.limite_atteinte:
                raise
            derniere = err
            continue
        except Exception as err:          # souci côté Telegram pour l'adresse du fichier
            derniere = MetaErreur(f"Adresse web du fichier impossible à obtenir : {err}")
            continue
        if not par_url:
            app.meta.televerser(uri, chemin)
        app.sauver()
        app.meta.attendre(conteneur)
        # gravé AVANT de publier, avec ses options : en cas de coupure, on demande à Meta si ce conteneur est sorti
        reel["conteneur"] = {"id": conteneur, "essai": essai, "son": bool(son)}
        store.ecrire("plan", plan)
        store.synchroniser(f"bot : publication en cours ({reel['creneau']})")
        media_id = _publier_conteneur(app, conteneur)
        if son and media_id:              # contrôle : la musique a-t-elle vraiment été attachée ?
            constat = app.meta.type_audio(media_id)
            if constat == "ORIGINAL_SOUND":
                caps["musique_verifiee"] = False
                notes.append("⚠️ Meta n'a pas attaché la musique : ce Reel est sorti sans elle")
                son = None
            elif constat == "MUSIC":
                caps["musique_verifiee"] = True
            app.sauver()
        if reel["essai"] and not essai:
            notes.append(f"réel d'essai refusé par Meta ({derniere}) → publié en Reel normal")
        if reel.get("son") and not son and not any("pas attaché la musique" in n for n in notes):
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
    lien = app.meta.lien(media_id) if media_id else ""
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
        "passe_public": "inconnu" if essai_reel else "n/a", "choix": reel.get("choix", "lui"),
    })
    store.ecrire("plan", plan)
    store.synchroniser(f"bot : Reel publié ({reel['creneau']})")
    texte = (f"🚀 <b>Publié à {app.maintenant.strftime('%H:%M')}</b> ({'essai' if essai_reel else 'normal'})\n"
             f"« {e(reel['phrase'])} »" + (f"\n{e(lien)}" if lien else ""))
    if notes:
        texte += "\nℹ️ " + e(" ; ".join(notes))
    app.dire(texte, silencieux=not notes)
    caps = app.etat["capacites"]
    if essai_reel and caps.get("essai_confirme") is not True:
        caps["essai_confirme"] = "attente"
        app.sauver()
        app.dire("🧪 <b>Vérification, une seule fois</b>\nCe Reel vient de partir en réel d'essai. Ouvre Instagram : "
                 "il ne doit PAS apparaître sur ton profil public, mais dans tes réels d'essai.\n"
                 "Je ne publie rien d'autre tant que tu ne m'as pas répondu.",
                 boutons=[[("✅ Oui, c'est bien un essai", "ec:oui")],
                          [("❌ Non, il est sur mon profil", "ec:non")]])
    if any("pas attaché la musique" in n for n in notes) and app.etat["mode"] != "pause":
        app.etat["mode"] = "pause"
        app.sauver()
        app.dire("⏸ <b>Je me mets en pause</b> : Instagram a publié ce Reel sans la musique demandée. "
                 "Je ne publie plus rien tant que ce n'est pas réglé. /validation pour reprendre.")
