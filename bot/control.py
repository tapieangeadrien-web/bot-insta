"""Pilotage par Telegram : décision et modification complète de chaque Reel, modes, tendances.

Le tableau du jour (tableau.py) sert à tout choisir d'un coup. Sous chaque aperçu :
  ✅ Publier · ❌ Refuser · 🔄 Autre idée
  ✏️ Légende · 💬 Phrase            → le bot demande le texte, le prochain message envoyé est pris tel quel
  🎞 Clip · 🎵 Son · 🕐 Heure        → autre vidéo, choix de la musique, changement d'heure ou publication immédiate
Un Reel reste modifiable jusqu'à sa publication, même après validation. Une vidéo envoyée devient un clip ; un texte
envoyé peut devenir un Reel.
"""
import hashlib
import random
import re
import time

from . import learn, planner, publisher, recherche, render, store, tableau, temps, tendances, veille, videotheque
from .telegram import e

AIDE = """👋 <b>Chaque matin</b>, tes Reels arrivent en silence, puis un tableau : appuie sur les numéros qui te plaisent, puis 🚀. Ou laisse-moi choisir.

🎬 <b>Pour modifier un Reel</b>, les boutons sont sous sa vidéo : légende, phrase, clip, son, heure, autre idée.

✍️ <b>Envoie-moi une phrase</b> : j'en fais un Reel prêt à publier.
🎥 <b>Envoie-moi une vidéo</b> : elle rejoint tes clips. Avec une phrase en légende, j'en fais tout de suite un Reel.
📥 <b>Envoie-moi une capture</b> d'un Reel vu dans ton fil : dès que la même phrase revient 3 fois, je la travaille.

🤖 <b>Commandes</b> (bouton Menu, en bas à gauche)
/apercus — me renvoyer les Reels du jour et le tableau
/refaire — d'autres idées pour aujourd'hui
/pilote — je publie mes préférés tout seul chaque jour
/hier — les Reels d'avant jamais publiés
/clips — tes vidéos · /filmer — quoi filmer
/legendes — avec ou sans légende (bascule)
/tendances — ce qui marche en ce moment · /veille — chercher maintenant
/statut · /recap · /audit · /test
/pause — tout s'arrête · /validation — je valide chaque Reel · /auto — les 10 partent sans validation
/ajouter nomducompte · /retirer nomducompte · /comptes — comptes surveillés
/annuler — abandonner une modification en cours"""

MENU = [("apercus", "Les Reels du jour et le tableau"), ("refaire", "D'autres idées pour aujourd'hui"),
        ("pilote", "Publier mes préférés tout seul chaque jour"), ("clips", "Mes vidéos (envoie-m'en une pour en ajouter)"),
        ("filmer", "Quoi filmer : 5 plans faciles"), ("hier", "Les Reels d'avant jamais publiés"),
        ("tendances", "Ce qui marche en ce moment"), ("statut", "Où on en est"),
        ("legendes", "Avec ou sans légende"), ("pause", "Tout arrêter"), ("validation", "Reprendre, je valide chaque Reel"),
        ("aide", "Tout ce que je sais faire")]

MOTIFS = {"pd": "pas drôle", "ps": "pas mon style", "su": "sujet à éviter", "vi": "la vidéo ne colle pas",
          "so": "le son ne colle pas"}
MODES = {"/auto": ("auto", "🟢 Mode auto : tout part à l'heure prévue, sans validation."),
         "/pause": ("pause", "⏸ Pause : plus aucun plan ni publication. /auto ou /validation pour reprendre."),
         "/validation": ("validation", "🟡 Mode validation : seuls les Reels que tu valides (✅) partent.")}
ICONES_COURTES = {"publie": "publié", "en_cours": "en cours de publication", "refuse": "refusé", "echec": "en échec",
                  "saute": "sauté", "expire": "expiré"}
ATTENTE_MIN = 30            # temps laissé pour envoyer le texte demandé


def ecouter(app, minutes: float) -> list[str]:
    """Juste après l'envoi des aperçus : reste à l'écoute pour réagir tout de suite aux boutons."""
    fin, demandes = time.time() + minutes * 60, []
    while time.time() < fin:
        demandes += traiter(app, attente=25)
        if demandes or not any(r["statut"] == "propose" for r in app.plan().get("reels", [])):
            break                         # une demande à exécuter, ou tout est décidé : inutile d'attendre davantage
    return demandes


def traiter(app, attente: int = 0) -> list[str]:
    """Lit les nouveaux messages / clics. Renvoie les tâches longues demandées (test, audit…)."""
    demandes = []
    for maj in app.tg.nouveautes(app.etat["tg_offset"], attente):
        app.horloge()
        app.etat["tg_offset"] = maj["update_id"] + 1
        app.sauver()
        clic, message = maj.get("callback_query"), maj.get("message")
        auteur = (clic or message or {}).get("from", {}).get("id")
        if str(auteur) != app.tg.chat_id:
            continue                      # personne d'autre que le propriétaire ne pilote le bot
        app.etat["dernier_geste"] = app.jour
        try:
            if clic:
                demandes += _clic(app, clic) or []
            elif message and (message.get("text") or "").startswith("/"):
                demandes += _commande(app, message["text"].strip())
            elif message:
                _message(app, message)
        except Exception as err:
            store.erreur("action Telegram", err)
            app.tg.message(f"⚠️ Action non exécutée : {e(err)}"
                           + (" Refais ce geste un peu plus tard." if getattr(err, "passagere", False) else ""))
    try:
        videotheque.traiter_file(app)     # vidéos reçues à l'instant (un album arrive en plusieurs messages)
    except Exception as err:
        store.erreur("vidéos reçues", err)
        app.tg.message(f"⚠️ Vidéo non ajoutée : {e(err)}")
    return demandes


def installer_menu(app) -> None:
    """Met à jour le bouton « Menu » de Telegram quand la liste des commandes a changé."""
    version = hashlib.sha1(repr(MENU).encode()).hexdigest()[:10]
    if app.etat.get("menu") != version:
        app.tg.menu(MENU)
        app.etat["menu"] = version
        app.sauver()


# ------------------------------------------------------------------ outils communs
def _reel(app, identifiant: str):
    """(plan du jour, Reel) ; Reel = None s'il n'est pas dans le plan d'aujourd'hui."""
    plan = app.plan()
    if plan.get("date") != app.jour:
        return plan, None
    return plan, next((r for r in plan.get("reels", []) if r["id"] == identifiant), None)


def _refus_modif(reel) -> str:
    """Message d'explication si le Reel ne peut plus être modifié, sinon chaîne vide."""
    if reel is None:
        return "Ce Reel n'est plus dans le plan du jour. /apercus pour revoir ceux d'aujourd'hui, /hier pour ceux d'hier."
    if reel["statut"] not in ("propose", "valide"):
        return f"Trop tard pour le {planner.titre(reel)} : il est déjà {ICONES_COURTES.get(reel['statut'], reel['statut'])}."
    return ""


def _nom(reel: dict) -> str:
    """« le Reel 3 (« Moi quand… ») », avec le numéro écrit sur l'aperçu et le tableau."""
    return f"le {planner.titre(reel)} (« {e(planner._court(' '.join(reel['phrase'].split()), 45))} »)"


def _attendre(app, quoi: str, identifiant: str) -> None:
    app.etat["attente"] = {"quoi": quoi, "reel": identifiant, "jusqua": time.time() + ATTENTE_MIN * 60}
    app.sauver()


def _attente(app) -> dict | None:
    attente = app.etat.get("attente")
    if attente and attente.get("jusqua", 0) > time.time():
        return attente
    if attente:
        app.etat["attente"] = None
        app.sauver()
    return None


def _fin_attente(app) -> None:
    if app.etat.get("attente"):
        app.etat["attente"] = None
        app.sauver()


# ------------------------------------------------------------------ modifications d'un Reel du jour
def _apprendre(app, quoi: str, avant: str, apres: str) -> None:
    """Garde ce qu'il a changé (« avant » → « apres ») : les prochains textes partent de sa façon d'écrire."""
    if avant and apres and avant.strip() != apres.strip():
        prefs = app.prefs
        prefs["corrections"] = (prefs["corrections"] + [{"quoi": quoi, "avant": avant[:300], "apres": apres[:300]}])[-40:]
        store.ecrire("preferences", prefs)


def _poser_legende(app, identifiant: str, texte: str) -> str:
    plan, reel = _reel(app, identifiant)
    refus = _refus_modif(reel)
    if refus:
        return refus
    texte = texte.strip()[:2200]
    if texte and any(r is not reel and r["legende"] == texte for r in plan["reels"]):
        return "Un autre Reel du jour a déjà exactement cette légende : change au moins un mot."
    if not reel.get("legende_perso"):
        _apprendre(app, "légende", reel["legende"], texte)
    reel["legende"], reel["legende_perso"], reel["sans_legende"] = texte, True, False
    store.ecrire("plan", plan)
    planner.rafraichir(app, reel)
    return f"✏️ Légende enregistrée pour {_nom(reel)}. Je la publie telle quelle :\n« {e(texte)} »"


def _poser_phrase(app, identifiant: str, texte: str) -> str:
    plan, reel = _reel(app, identifiant)
    refus = _refus_modif(reel)
    if refus:
        return refus
    phrase = render.nettoyer(texte)
    souci = planner.phrase_refusee(phrase)
    if souci:
        return souci
    if not reel.get("perso"):
        _apprendre(app, "phrase à l'écran", reel["phrase"], phrase)
    reel["phrase"] = phrase
    planner.remplacer_apercu(app, plan, reel)
    return f"💬 Phrase changée pour le {planner.titre(reel)} : le nouvel aperçu est juste au-dessus."


def _lire_heure(texte: str) -> str | None:
    """« 19:15 », « 19h15 », « 19h », « 19 » → « 19:15 » ; None si ce n'est pas une heure."""
    trouve = re.fullmatch(r"\s*(\d{1,2})\s*(?:[hH:.]\s*(\d{2})?)?\s*", texte)
    if not trouve:
        return None
    heure, minute = int(trouve.group(1)), int(trouve.group(2) or 0)
    return f"{heure:02d}:{minute:02d}" if heure <= 23 and minute <= 59 else None


def _poser_heure(app, identifiant: str, hhmm: str) -> str:
    plan, reel = _reel(app, identifiant)
    refus = _refus_modif(reel)
    if refus:
        return refus
    if temps.a_heure(app.maintenant, hhmm) <= app.maintenant:
        return f"{hhmm}, c'est déjà passé. Choisis une heure plus tard, ou 🕐 Heure → 🚀 Publier maintenant."
    for autre in plan["reels"]:
        if autre is not reel and autre["creneau"] == hhmm and autre["statut"] == "propose":
            autre["creneau"] = reel["creneau"]               # celui qui attendait à cette heure prend l'ancienne
    reel["creneau"] = hhmm
    if reel["statut"] == "propose" and app.cfg.get("publier_a_la_validation"):
        reel["statut"], reel["choix"] = "valide", "lui"      # ✅ publie tout de suite : choisir une heure, c'est valider
    plan["reels"].sort(key=lambda r: r["creneau"])
    store.ecrire("plan", plan)
    planner.rafraichir(app, reel)
    part_seul = reel["statut"] == "valide" or app.etat["mode"] == "auto"
    return (f"🕐 Prévu à {hhmm} : {_nom(reel)}. "
            + ("Il partira tout seul à cette heure." if part_seul else "Valide-le avec ✅ pour qu'il parte."))


def _publier_maintenant(app, identifiant: str) -> None:
    plan, reel = _reel(app, identifiant)
    refus = _refus_modif(reel)
    if refus:
        app.tg.message(refus)
        return
    if reel["statut"] == "propose":
        reel["choix"] = "lui"
    reel["creneau"], reel["statut"] = app.maintenant.strftime("%H:%M"), "valide"
    plan["reels"].sort(key=lambda r: r["creneau"])
    store.ecrire("plan", plan)
    if publisher.essai_bloque(app, reel):
        planner.rafraichir(app, reel)
        if app.etat["capacites"].get("essai_confirme") == "attente":
            app.tg.message(f"⏳ C'est validé pour {_nom(reel)}. Il part dès que tu as répondu à la question ci-dessous.",
                           silencieux=True)
            publisher.rappeler_confirmation(app, force=True)
        else:
            app.tg.message("⏸ Les publications sont arrêtées : tu m'as indiqué qu'un Reel était sorti hors essai. "
                           "Préviens Claude avant de reprendre.")
        return
    app.tg.message(f"🚀 Je publie tout de suite {_nom(reel)}…", silencieux=True)
    publisher.publier(app, plan, reel)
    store.ecrire("plan", plan)
    planner.rafraichir(app, reel)


def _autre_clip(app, identifiant: str) -> None:
    plan, reel = _reel(app, identifiant)
    refus = _refus_modif(reel)
    if refus:
        app.tg.message(refus)
        return
    planner.habiller(app, reel, {r["clip"] for r in plan["reels"]})      # un clip pas encore utilisé aujourd'hui
    planner.remplacer_apercu(app, plan, reel)


def _menu_son(app, identifiant: str) -> None:
    plan, reel = _reel(app, identifiant)
    refus = _refus_modif(reel)
    if refus:
        app.tg.message(refus)
        return
    app.compte()
    actuel = (reel.get("son") or {}).get("audio_id")
    sons = [s for s in app.meta.sons_tendance()[:40] if s["audio_id"] != actuel]
    if not sons:
        app.tg.message("Aucun autre son tendance disponible pour l'instant.")
        return
    prises = planner.musiques_prises([r for r in plan["reels"] if r is not reel])
    sons = [s for s in sons if s["audio_id"] not in prises] or sons
    choix = random.sample(sons, min(6, len(sons)))
    app.etat["sons_menu"] = {"reel": identifiant, "sons": choix}
    app.sauver()
    rangees = [[(planner._court(f"🎵 {s['titre']} — {s['artiste']}", 48), f"sc:{identifiant}:{k}")]
               for k, s in enumerate(choix)]
    rangees.append([("🎲 D'autres propositions", f"sn:{identifiant}")])
    en_cours = f"{reel['son']['titre']} — {reel['son']['artiste']}" if reel.get("son") else "aucune"
    app.tg.message(f"🎵 Quelle musique pour {_nom(reel)} ?\nActuelle : {e(en_cours)}", rangees, silencieux=True)


def _choisir_son(app, identifiant: str, code: str, message_id) -> str:
    plan, reel = _reel(app, identifiant)
    refus = _refus_modif(reel)
    if refus:
        return refus
    menu = app.etat.get("sons_menu") or {}
    if menu.get("reel") != identifiant or not code.isdigit() or int(code) >= len(menu.get("sons", [])):
        return "Cette liste n'est plus valable : appuie à nouveau sur 🎵 Son."
    reel["son"] = menu["sons"][int(code)]
    store.ecrire("plan", plan)
    planner.rafraichir(app, reel)
    reponse = f"🎵 Musique du {planner.titre(reel)} : {e(reel['son']['titre'])} — {e(reel['son']['artiste'])}"
    if message_id:
        try:
            app.tg.maj_message(message_id, reponse)
        except Exception:
            pass
    return reponse


def _menu_heure(app, identifiant: str) -> None:
    plan, reel = _reel(app, identifiant)
    refus = _refus_modif(reel)
    if refus:
        app.tg.message(refus)
        return
    limite = app.maintenant + temps.timedelta(minutes=5)
    pris = planner.heures_prises(app, plan, sauf=reel)
    libres = [c for c in sorted(app.cfg["creneaux"])
              if temps.a_heure(app.maintenant, c) > limite and c not in pris
              and (c != reel["creneau"] or reel["statut"] == "propose")]
    rangees = [[("🚀 Publier maintenant", f"hn:{identifiant}")]]
    for debut in range(0, len(libres), 4):
        rangees.append([(c, f"hc:{identifiant}:{c}") for c in libres[debut:debut + 4]])
    rangees.append([("⌨️ Une autre heure", f"hx:{identifiant}")])
    app.tg.message(f"🕐 Quand publier {_nom(reel)} ?"
                   + (f"\nPrévu à {reel['creneau']}." if reel["statut"] == "valide" else "")
                   + ("\nLes heures proposées sont les créneaux encore libres aujourd'hui." if libres else ""),
                   rangees, silencieux=True)


# ------------------------------------------------------------------ Reels d'hier
def _legende_hier(app, ancien_id: str, texte: str, message_id=None) -> str:
    """Légende écrite pour un Reel d'hier : enregistrée, puis le Reel est programmé aujourd'hui."""
    precedent = store.lire("plan_precedent", {})
    ancien = next((r for r in precedent.get("reels", []) if r["id"] == ancien_id), None)
    if ancien is None:
        return "Je ne retrouve plus ce Reel d'hier. /hier pour les revoir."
    if ancien["statut"] == "programme":          # déjà programmé : c'est le Reel du jour qu'on modifie
        plan = app.plan()
        reel = next((r for r in plan.get("reels", []) if r.get("origine") == ancien_id), None)
        return _poser_legende(app, reel["id"], texte) if reel else "Ce Reel a déjà été programmé puis retiré."
    ancien["legende"], ancien["legende_perso"] = texte.strip()[:2200], True
    store.ecrire("plan_precedent", precedent)
    reponse = planner.programmer(app, ancien_id)
    if message_id:
        try:
            app.tg.maj_legende(message_id, reponse, [])
        except Exception:
            pass
    return f"✏️ Ta légende est enregistrée. {reponse}"


def _republier(app, ancien_id: str, message_id=None) -> None:
    """Republie en réel d'essai un Reel déjà sorti aujourd'hui, une fois l'ancien supprimé d'Instagram."""
    plan = app.plan()
    copie = planner._copie_du_jour(plan, ancien_id)
    if copie and copie.get("media_id"):
        try:
            app.compte()
            app.meta._appel("GET", f"/{copie['media_id']}", {"fields": "id"})
            existe = True
        except publisher.MetaErreur as err:
            if err.code != 100:                     # 100 = « cet objet n'existe pas » : il a bien été supprimé
                app.tg.message(f"Je n'arrive pas à vérifier si l'ancien Reel est supprimé ({e(err)}). Réessaie dans un instant.")
                return
            existe = False
        if existe:
            app.tg.message("✋ Le Reel sorti à " + e(copie.get("creneau", "")) + " est encore sur Instagram"
                           + (f" :\n{e(copie['lien'])}" if copie.get("lien") else "") + "\n"
                           "Supprime-le d'abord dans l'appli (⋯ → Supprimer), puis appuie à nouveau sur "
                           "« 🔁 Le republier en réel d'essai ». Sinon tu l'aurais en double.")
            return
    reponse = planner.programmer(app, ancien_id, republier=True)
    if message_id:
        try:
            app.tg.maj_legende(message_id, reponse, [])
        except Exception:
            pass
    copie = next((r for r in app.plan().get("reels", []) if r.get("origine") == ancien_id and r["statut"] == "valide"), None)
    if copie and app.cfg.get("publier_a_la_validation"):
        _publier_maintenant(app, copie["id"])       # ✅ = publication immédiate
    else:
        app.tg.message(reponse, silencieux=True)


# ------------------------------------------------------------------ messages (texte, captures)
def _message(app, message: dict) -> None:
    if videotheque.est_video(message):               # une vidéo rejoint ses clips (ou fait un Reel, avec une phrase)
        videotheque.recevoir(app, message)
        return
    texte = (message.get("text") or "").strip()
    cible = (message.get("reply_to_message") or {}).get("message_id")
    if texte and cible:                              # réponse directe à un aperçu : c'est sa légende
        plan = app.plan()
        reel = next((r for r in plan.get("reels", []) if r.get("tg_message_id") == cible), None)
        if reel is not None and plan.get("date") == app.jour:
            _fin_attente(app)
            app.tg.message(_poser_legende(app, reel["id"], texte), silencieux=True)
            return
        ancien = next((r for r in store.lire("plan_precedent", {}).get("reels", [])
                       if r.get("tg_message_id") == cible), None)
        if ancien is not None:
            _fin_attente(app)
            app.tg.message(_legende_hier(app, ancien["id"], texte, cible))
            return
    attente = _attente(app)
    if texte and attente:
        _saisie(app, attente, texte)
        return
    if message.get("photo") or message.get("document"):
        tendances.depuis_message(app, message)      # capture d'écran d'un Reel vu dans le fil
        return
    if texte:
        _texte_libre(app, texte)


def _saisie(app, attente: dict, texte: str) -> None:
    """Le texte attendu après un appui sur ✏️ Légende, 💬 Phrase ou ⌨️ Une autre heure."""
    quoi, identifiant = attente["quoi"], attente["reel"]
    if quoi == "legende":
        reponse = _poser_legende(app, identifiant, texte)
    elif quoi == "legende_hier":
        reponse = _legende_hier(app, identifiant, texte)
    elif quoi == "phrase":
        reponse = _poser_phrase(app, identifiant, texte)
        if reponse.startswith(("Trop long", "Il me faut")):
            app.tg.message(reponse, reponse_forcee="Nouvelle phrase, plus courte")
            return                                  # on attend toujours la phrase
    else:
        hhmm = _lire_heure(texte)
        if not hhmm:
            app.tg.message("Je n'ai pas compris l'heure. Écris par exemple 19:15 ou 19h15.", reponse_forcee="19:15")
            return                                  # on attend toujours l'heure
        reponse = _poser_heure(app, identifiant, hhmm)
        if "déjà passé" in reponse:
            app.tg.message(reponse, reponse_forcee="19:15")
            return
    _fin_attente(app)
    app.tg.message(reponse, silencieux=True)


def _texte_libre(app, texte: str) -> None:
    """Un texte envoyé sans rien demander : le bot demande ce qu'il doit en faire."""
    app.etat["texte_libre"] = texte[:2200]
    app.sauver()
    app.tg.message(f"Tu m'as écrit :\n« {e(planner._court(texte, 300))} »\nJ'en fais quoi ?", [
        [("🎬 Un Reel avec cette phrase", "tx:r")],
        [("✏️ La légende d'un Reel", "tx:l")],
        [("💬 La phrase à l'écran d'un Reel", "tx:p")],
        [("📈 Une phrase vue sur Insta (tendance)", "tx:t")],
        [("Rien", "tx:x")]], silencieux=True)


def _choix_texte_libre(app, clic: dict, code: str) -> None:
    texte, message_id = app.etat.get("texte_libre") or "", clic.get("message", {}).get("message_id")

    def remplacer(reponse, rangees=None):
        if message_id:
            try:
                app.tg.maj_message(message_id, reponse, rangees)
                return
            except Exception:
                pass
        app.tg.message(reponse, rangees)

    if code == "x" or not texte:
        remplacer("OK, je n'en fais rien." if texte else "Je n'ai plus ce texte : renvoie-le-moi.")
        return
    if code == "r":
        souci = planner.phrase_refusee(render.nettoyer(texte))
        if souci:
            remplacer(souci)
            return
        remplacer(f"🎬 Je prépare un Reel avec « {e(planner._court(texte, 200))} »…")
        planner.depuis_phrase(app, texte)
        app.tg.message("🎬 Ton Reel est prêt, juste au-dessus : ta phrase telle quelle. ✅ pour le publier, "
                       "🎞 pour une autre vidéo.")
        return
    if code == "t":
        remplacer("📈 Je l'ajoute aux phrases vues sur Insta.")
        tendances.depuis_message(app, {"text": texte})
        return
    plan = app.plan()
    reels = [r for r in plan.get("reels", []) if plan.get("date") == app.jour and r["statut"] in ("propose", "valide")]
    if not reels:
        remplacer("Aucun Reel du jour n'est encore modifiable. /hier pour reprendre ceux d'hier, /refaire pour un nouveau tour.")
        return
    prefixe = "tl" if code == "l" else "tp"
    remplacer(("✏️ Légende" if code == "l" else "💬 Phrase à l'écran") + f" « {e(planner._court(texte, 120))} »\nPour quel Reel ?",
              [[(planner._court(f"{planner.titre(r)} · {' '.join(r['phrase'].split())}", 48), f"{prefixe}:{r['id']}")] for r in reels])


# ------------------------------------------------------------------ boutons
def _clic(app, clic: dict) -> list[str] | None:
    """Un appui sur un bouton. Peut renvoyer des tâches longues à lancer (« plan »)."""
    action, _, reste = clic.get("data", "").partition(":")
    message_id = clic.get("message", {}).get("message_id")
    if action == "tb":                                  # tableau du jour
        return tableau.clic(app, clic, reste)
    if action in ("pi", "vd", "cr", "su"):
        _clic_general(app, clic, action, reste, message_id)
        return None
    if action == "comptes_ok":
        liste = veille.comptes()
        liste["valides"] = True
        store.ecrire("comptes", liste)
        app.tg.repondre_clic(clic["id"], "Liste validée")
        app.tg.message(f"✅ Veille activée sur {len(liste['fr'])} comptes FR et {len(liste['us'])} comptes US. "
                       "Première veille au prochain passage du matin.")
        return
    if action == "pg":                                  # Reel d'un jour précédent à programmer aujourd'hui
        app.tg.repondre_clic(clic["id"], "Je le programme…")     # réponse immédiate, le montage prend ~30 s
        reponse = planner.programmer(app, reste)
        if message_id:
            try:
                app.tg.maj_legende(message_id, reponse, [])
            except Exception:
                pass
        return
    if action == "pj":                                  # Reel de la réserve : ne plus le proposer
        reserve = store.lire("plan_precedent", {})
        for r in reserve.get("reels", []):
            if r["id"] == reste:
                r["statut"] = "ecarte"
        store.ecrire("plan_precedent", reserve)
        app.tg.repondre_clic(clic["id"], "Je ne te le proposerai plus")
        if message_id:
            try:
                app.tg.maj_legende(message_id, "🗑 <i>Retiré de la réserve.</i>", [])
            except Exception:
                pass
        return
    if action == "pn":                                  # Reel de la réserve : le publier tout de suite
        app.tg.repondre_clic(clic["id"], "Je le prépare…")
        reponse = planner.programmer(app, reste)
        plan = app.plan()
        copie = next((r for r in plan.get("reels", []) if r.get("origine") == reste and r["statut"] == "valide"), None)
        if message_id:
            try:
                app.tg.maj_legende(message_id, "🚀 Envoyé en publication." if copie else reponse, [])
            except Exception:
                pass
        if copie:
            _publier_maintenant(app, copie["id"])
        else:
            app.tg.message(reponse)
        return
    if action == "pr":                                  # Reel sorti en normal : le republier en réel d'essai
        app.tg.repondre_clic(clic["id"], "Je vérifie…")
        _republier(app, reste, message_id)
        return
    if action == "lh":                                  # Reel d'hier : écrire sa légende, puis le programmer
        app.tg.repondre_clic(clic["id"], "Envoie-moi ta légende")
        _attendre(app, "legende_hier", reste)
        app.tg.message("✏️ Écris la légende de ce Reel d'hier et envoie-la : je le programme aujourd'hui avec.\n"
                       "/annuler pour ne rien faire.", reponse_forcee="Ta légende")
        return
    if action == "tx":                                  # que faire d'un texte envoyé sans rien demander
        app.tg.repondre_clic(clic["id"])
        _choix_texte_libre(app, clic, reste)
        return
    if action == "ec":                                  # le premier réel d'essai est-il bien sorti en essai ?
        caps = app.etat["capacites"]
        if reste == "oui":
            app.tg.repondre_clic(clic["id"], "Parfait")
            reponse = "✅ Parfait : les réels d'essai fonctionnent. Je publie maintenant ceux que tu as validés."
            publisher.confirmer_essai(app, annonce=False)   # ceux qui attendaient partent tout de suite
            app.bientot = app.maintenant
            publisher.publier_dus(app)
        else:
            caps["essai_confirme"] = False
            app.etat["mode"] = "pause"
            app.sauver()
            app.tg.repondre_clic(clic["id"], "Je mets tout en pause")
            reponse = ("⏸ Je mets tout en pause : plus aucune publication tant que ce n'est pas réglé.\n"
                       "Tu peux supprimer ce Reel dans Instagram. Préviens Claude pour qu'il corrige.")
        if message_id:
            try:
                app.tg.maj_message(message_id, reponse)
                return
            except Exception:
                pass
        app.tg.message(reponse)
        return
    if action == "cad":
        nb = int(reste)
        app.tg.repondre_clic(clic["id"], "C'est noté")
        if nb:
            learn.changer_cadence(app, nb)
            app.tg.message(f"🚀 Cadence passée à {nb} Reels par jour : {', '.join(app.cfg['creneaux'])}")
        return

    identifiant, _, code = reste.partition(":")
    if action == "rs":                                  # motif d'un refus
        _motif_refus(app, clic, identifiant, code)
        return
    plan, reel = _reel(app, identifiant)
    refus = _refus_modif(reel)
    if refus:
        app.tg.repondre_clic(clic["id"], refus[:190])
        return

    # ---- modification complète
    if action == "lg":
        app.tg.repondre_clic(clic["id"], "Envoie-moi ta légende")
        _attendre(app, "legende", identifiant)
        actuelle = "aucune" if reel.get("sans_legende") else f"« {e(planner._court(reel['legende'], 300))} »"
        rangees = [[("🚫 Publier sans légende", f"ls:{identifiant}")]]
        if reel.get("sans_legende") and reel.get("legende_bot"):
            rangees = [[("↩️ Remettre la légende du bot", f"lb:{identifiant}")]]
        app.tg.message(f"✏️ Écris la légende pour {_nom(reel)} et envoie-la : je la publie telle quelle.\n"
                       f"Actuelle : {actuelle}\n/annuler pour ne rien changer.", rangees)
        return
    if action == "ls" or action == "lb":                # sans légende / remettre celle du bot
        _fin_attente(app)
        if action == "ls":
            planner.sans_legende(reel)
            reponse = f"🚫 Pas de légende pour {_nom(reel)} : il partira juste avec la phrase sur la vidéo."
        else:
            reel.update(legende=reel.get("legende_bot") or reel["phrase"], sans_legende=False)
            reponse = f"↩️ Légende remise pour {_nom(reel)} : « {e(planner._court(reel['legende'], 200))} »"
        store.ecrire("plan", plan)
        planner.rafraichir(app, reel)
        app.tg.repondre_clic(clic["id"], "Sans légende" if action == "ls" else "Légende remise")
        if message_id == reel.get("tg_message_id"):
            return                                  # bouton sous l'aperçu : l'aperçu mis à jour suffit
        if message_id:
            try:
                app.tg.maj_message(message_id, reponse)
                return
            except Exception:
                pass
        app.tg.message(reponse)
        return
    if action == "ph":
        app.tg.repondre_clic(clic["id"], "Envoie-moi ta phrase")
        _attendre(app, "phrase", identifiant)
        app.tg.message(f"💬 Écris la phrase à afficher sur la vidéo du {planner.titre(reel)} et envoie-la "
                       f"({planner.MOTS_MAX_PHRASE} mots au maximum ; va à la ligne pour séparer la chute).\nActuelle : « {e(reel['phrase'])} »\n/annuler pour ne rien changer.",
                       reponse_forcee="Ta phrase à l'écran")
        return
    if action == "tl" or action == "tp":                # texte libre appliqué au Reel choisi
        app.tg.repondre_clic(clic["id"], "C'est parti")
        texte = app.etat.get("texte_libre") or ""
        reponse = (_poser_legende if action == "tl" else _poser_phrase)(app, identifiant, texte) if texte \
            else "Je n'ai plus ce texte : renvoie-le-moi."
        if message_id:
            try:
                app.tg.maj_message(message_id, reponse)
                return
            except Exception:
                pass
        app.tg.message(reponse)
        return
    if action == "cl":
        app.tg.repondre_clic(clic["id"], "Je change de vidéo…")
        _autre_clip(app, identifiant)
        return
    if action == "sn":
        app.tg.repondre_clic(clic["id"], "Je cherche des musiques…")
        _menu_son(app, identifiant)
        return
    if action == "sc":
        app.tg.repondre_clic(clic["id"], "Musique changée")
        reponse = _choisir_son(app, identifiant, code, message_id)
        if reponse.startswith("Cette liste"):
            app.tg.message(reponse)
        return
    if action == "hr":
        app.tg.repondre_clic(clic["id"])
        _menu_heure(app, identifiant)
        return
    if action == "hc":
        app.tg.repondre_clic(clic["id"], f"Prévu à {code}")
        reponse = _poser_heure(app, identifiant, code)
        if message_id:
            try:
                app.tg.maj_message(message_id, reponse)
                return
            except Exception:
                pass
        app.tg.message(reponse)
        return
    if action == "hx":
        app.tg.repondre_clic(clic["id"], "Envoie-moi l'heure")
        _attendre(app, "heure", identifiant)
        app.tg.message(f"⌨️ À quelle heure publier le {planner.titre(reel)} ? Écris par exemple 19:15.\n"
                       "/annuler pour ne rien changer.", reponse_forcee="19:15")
        return
    if action == "hn":
        app.tg.repondre_clic(clic["id"], "Je publie tout de suite…")
        _publier_maintenant(app, identifiant)
        return

    # ---- décision
    if action == "ok" and app.cfg.get("publier_a_la_validation"):
        app.tg.repondre_clic(clic["id"], "Je publie tout de suite…")
        _publier_maintenant(app, identifiant)
        return
    limite = temps.a_heure(app.maintenant, reel["creneau"]) + temps.timedelta(minutes=app.cfg["tolerance_min"])
    if action in ("ok", "re") and app.maintenant > limite and not app.cfg.get("publier_a_la_validation"):
        reel["statut"] = "expire"
        store.ecrire("plan", plan)
        app.tg.repondre_clic(clic["id"], f"Trop tard : le créneau de {reel['creneau']} est passé.")
        planner.rafraichir(app, reel)
        app.tg.message(f"⌛ Le créneau de {reel['creneau']} est passé depuis plus de {app.cfg['tolerance_min']} min. "
                       "/hier demain pour le reprendre, ou /refaire pour un nouveau tour.", silencieux=True)
        return
    remplacant = ""
    if action == "ok":
        reel["statut"], reel["choix"] = "valide", "lui"
        app.tg.repondre_clic(clic["id"], f"Validé, il partira à {reel['creneau']}")
    elif action == "no":
        reel["statut"] = "refuse"
        remplacant = tableau.relever(app, plan, reel)       # pilote automatique : le suivant prend sa place
        prefs = app.prefs
        prefs["refus"] = (prefs["refus"] + [{"date": app.jour, "phrase": reel["phrase"], "structure": reel["structure"],
                                             "son": (reel.get("son") or {}).get("titre", ""), "motif": ""}])[-200:]
        store.ecrire("preferences", prefs)
        app.tg.repondre_clic(clic["id"], "Refusé")
        i = reel["id"]
        app.tg.message("Qu'est-ce qui ne va pas ? (ça m'aide à ne plus te le proposer)"
                       + (f"\n{remplacant}" if remplacant else ""), [
            [("Pas drôle", f"rs:{i}:pd"), ("Pas mon style", f"rs:{i}:ps")],
            [("Sujet", f"rs:{i}:su"), ("Vidéo", f"rs:{i}:vi"), ("Son", f"rs:{i}:so")]], silencieux=True)
    elif action == "re":
        app.tg.repondre_clic(clic["id"], "Je prépare une autre idée…")
        planner.regenerer(app, plan, reel)
        return
    else:
        app.tg.repondre_clic(clic["id"], "Bouton inconnu")
        return
    store.ecrire("plan", plan)
    for r in plan["reels"] if remplacant else [reel]:
        planner.rafraichir(app, r)


def _clic_general(app, clic: dict, action: str, reste: str, message_id) -> None:
    """Pilote automatique, accord pour les vidéos, clip à retirer, suite d'un succès."""
    def remplacer(reponse):
        try:
            app.tg.maj_message(message_id, reponse)
        except Exception:
            app.tg.message(reponse)

    if action == "pi" and reste == "?":
        app.tg.repondre_clic(clic["id"])
        tableau.proposer_pilote(app)
    elif action == "pi":
        app.tg.repondre_clic(clic["id"], "C'est réglé")
        remplacer(tableau.regler_pilote(app, max(0, min(int(reste), 10))))
        if app.cfg["pilote"]:
            tableau.piloter_aujourdhui(app)
        tableau.rafraichir(app)
    elif action == "vd":
        app.etat["clips_ok"], app.etat["clips_question"] = reste == "oui", False
        if reste != "oui":
            app.etat["videos"] = []
        app.sauver()
        app.tg.repondre_clic(clic["id"], "C'est noté")
        remplacer("👍 D'accord : toutes les vidéos que tu m'envoies rejoignent tes clips." if reste == "oui"
                  else "OK, je n'ai rien gardé.")
    elif action == "cr":
        app.tg.repondre_clic(clic["id"], "Je le retire…")
        app.tg.message(videotheque.retirer(app, reste), silencieux=True)
    elif action == "su":
        app.tg.repondre_clic(clic["id"], "Je prépare la suite…")
        ligne = next((l for l in store.csv_lire() if l["media_id"] == reste), None)
        faite = planner.suite(app, ligne["phrase"]) if ligne else None
        app.tg.message("🎬 La suite est prête, juste au-dessus. ✅ pour la publier." if faite
                       else "Je n'ai pas trouvé de suite assez différente. Réessaie plus tard.")


def _motif_refus(app, clic: dict, identifiant: str, code: str) -> None:
    plan = app.plan()
    reel = next((r for r in plan.get("reels", []) if r["id"] == identifiant), None)
    if reel is not None:
        prefs = app.prefs
        for refus in reversed(prefs["refus"]):
            if refus["phrase"] == reel["phrase"]:
                refus["motif"] = MOTIFS.get(code, code)
                break
        if code == "vi" and reel["clip"] not in prefs["clips_moins"]:
            prefs["clips_moins"].append(reel["clip"])
        store.ecrire("preferences", prefs)
    app.tg.repondre_clic(clic["id"], "Noté")
    if clic.get("message", {}).get("message_id"):
        app.tg.maj_message(clic["message"]["message_id"], f"👍 Noté : {MOTIFS.get(code, code)}. Je n'en referai plus.")


# ------------------------------------------------------------------ commandes
def _commande(app, texte: str) -> list[str]:
    mots = texte.split()
    cmd = mots[0].split("@")[0].lower()
    if cmd in ("/start", "/aide", "/help"):
        app.tg.message(AIDE)
    elif cmd == "/annuler":
        app.etat["attente"], app.etat["texte_libre"] = None, ""
        app.sauver()
        app.tg.message("OK, je ne change rien.")
    elif cmd in MODES:
        app.etat["mode"], reponse = MODES[cmd]
        app.sauver()
        if cmd == "/validation" and app.cfg.get("pilote"):
            reponse = tableau.regler_pilote(app, 0) + " " + reponse
        app.tg.message(reponse)
        plan = app.plan()
        if plan.get("date") == app.jour:
            for reel in plan["reels"]:
                planner.rafraichir(app, reel)
    elif cmd == "/legendes":
        sans = not app.cfg.get("sans_legende")
        app.cfg["sans_legende"] = sans
        app.sauver_cfg()
        plan = app.plan()
        if plan.get("date") == app.jour:
            for reel in plan["reels"]:
                if reel["statut"] not in ("propose", "valide") or reel.get("legende_perso"):
                    continue
                if sans:
                    planner.sans_legende(reel)
                elif reel.get("sans_legende"):
                    reel.update(legende=reel.get("legende_bot", "") or reel["phrase"], sans_legende=False)
                planner.rafraichir(app, reel)
            store.ecrire("plan", plan)
        app.tg.message("🚫 À partir de maintenant, les Reels partent <b>sans légende</b> (juste la phrase sur la vidéo). "
                       "Tu peux toujours en écrire une avec ✏️ Légende. /legendes pour les remettre."
                       if sans else "📝 Les Reels ont à nouveau une légende écrite par le bot. /legendes pour les enlever.")
    elif cmd == "/statut":
        _statut(app)
    elif cmd == "/pilote":
        tableau.proposer_pilote(app)
    elif cmd == "/clips":
        videotheque.inventaire(app)
    elif cmd == "/filmer":
        app.tg.message("🎥 Je regarde ce qu'il te manque…", silencieux=True)
        videotheque.a_filmer(app)
    elif cmd == "/tendances":
        app.tg.message(recherche.resume_telegram(app) + "\n\n" + tendances.resume_telegram(app))
    elif cmd == "/ajouter" and len(mots) in (2, 3):
        pays = mots[1].lower() if len(mots) == 3 and mots[1].lower() in ("fr", "us") else "fr"
        nom = mots[-1].lstrip("@").lower()
        reponse = tendances._suivre(app, nom, pays, forcer=True)
        app.tg.message(reponse or f"@{e(nom)} est déjà suivi.")
    elif cmd == "/retirer" and len(mots) == 2:
        liste, nom = veille.comptes(), mots[1].lstrip("@").lower()
        for pays in ("fr", "us"):
            liste[pays] = [c for c in liste[pays] if c != nom]
        liste["siens"] = [c for c in liste.get("siens", []) if c != nom]
        store.ecrire("comptes", liste)
        recherche.oublier(nom)
        app.tg.message(f"➖ @{e(nom)} retiré.")
    elif cmd == "/apercus":
        return ["apercus"]
    elif cmd == "/hier":
        return ["hier"]
    elif cmd == "/refaire":
        app.tg.message("🔁 C'est noté : je prépare un nouveau tour de Reels (je garde ceux déjà validés ou publiés).")
        return ["plan"]
    elif cmd in ("/comptes", "/veille", "/recap", "/audit", "/test"):
        return [cmd[1:]]
    else:
        app.tg.message("Commande inconnue. /aide pour la liste.")
    return []


def _statut(app) -> None:
    noms = {"validation": "🟡 validation", "auto": "🟢 auto", "pause": "⏸ pause"}
    pilote = app.cfg.get("pilote", 0)
    lignes = [f"<b>Mode</b> : {noms[app.etat['mode']]} · {app.cfg['reels_par_jour']} Reels proposés par jour",
              "<b>Pilote</b> : " + (f"🛩 je publie mes {pilote} préférés chaque jour" if pilote else "éteint (/pilote)")]
    if app.etat.get("username"):
        lignes.append(f"<b>Compte</b> : @{e(app.etat['username'])}")
    try:
        app.compte()
        quota = app.meta.limite()
        lignes.append(f"<b>Limite Instagram</b> : {quota['utilise']}/{quota['total']} publications sur 24 h")
    except Exception as err:
        lignes.append(f"<b>Meta</b> : ⚠️ {e(err)}")
    lignes.append(f"<b>Clips</b> : {len(app.source.lister())}")
    plan = app.plan()
    if plan.get("date") == app.jour and plan["reels"]:
        lignes.append("<b>Plan du jour</b>")
        lignes += [f"• {planner.etat_affiche(r, app.etat['mode'])} · « {e(planner._court(' '.join(r['phrase'].split()), 80))} »"
                   for r in plan["reels"]]
    else:
        lignes.append("Pas encore de plan aujourd'hui.")
    app.tg.message("\n".join(lignes))
