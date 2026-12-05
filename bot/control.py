"""Commandes et boutons Telegram : validation des Reels, modes, comptes surveillés."""
import time

from . import learn, planner, recap, store, temps, tendances, veille
from .telegram import e

AIDE = """✏️ <b>Ta légende</b> : réponds à l'aperçu d'un Reel avec ton texte, je le publie tel quel.

📥 <b>Tendances</b> : envoie-moi une capture d'écran d'un Reel de ton fil (ou écris la phrase). Dès qu'une phrase revient sur 3 Reels différents, je la travaille en priorité.

🤖 <b>Commandes</b>
/validation — je valide chaque Reel (✅ ❌ 🔄), c'est le mode par défaut
/auto — tout part sans validation
/pause — tout s'arrête (plus aucun plan ni publication)
/statut — mode, plan du jour, limite de publication
/apercus — me renvoyer les Reels du jour encore à venir (ou reprendre ceux de la veille non publiés)
/hier — les Reels d'hier jamais publiés, à reprogrammer d'un clic
/refaire — un nouveau tour de Reels pour le reste de la journée (garde ceux déjà validés ou publiés)
/comptes — revoir les comptes surveillés (remplis seuls grâce à tes captures)
/tendances — les tendances repérées
/ajouter nomducompte (ou /ajouter us nomducompte) · /retirer nomducompte
/veille — relancer la veille maintenant
/recap — récap maintenant
/audit — audit du compte maintenant
/test — test complet, sans rien publier

Juste après l'envoi des aperçus de 7 h, je reste à l'écoute quelques minutes : tes ✅ ❌ 🔄 sont pris en compte tout de suite.
Le reste du temps je relève mes messages toutes les 30 minutes : un bouton ou une commande peut mettre jusqu'à 30 min à réagir."""

MOTIFS = {"pd": "pas drôle", "ps": "pas mon style", "su": "sujet à éviter", "vi": "la vidéo ne colle pas",
          "so": "le son ne colle pas"}
MODES = {"/auto": ("auto", "🟢 Mode auto : tout part à l'heure prévue, sans validation."),
         "/pause": ("pause", "⏸ Pause : plus aucun plan ni publication. /auto ou /validation pour reprendre."),
         "/validation": ("validation", "🟡 Mode validation : seuls les Reels que tu valides (✅) partent.")}


def ecouter(app, minutes: float) -> list[str]:
    """Juste après l'envoi des aperçus : reste à l'écoute pour réagir tout de suite aux ✅ / ❌ / 🔄."""
    fin, demandes = time.time() + minutes * 60, []
    while time.time() < fin:
        demandes += traiter(app, attente=25)
        if not any(r["statut"] == "propose" for r in app.plan().get("reels", [])):
            break                         # tout est décidé : inutile d'attendre davantage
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
        try:
            if clic:
                _clic(app, clic)
            elif message and message.get("text", "").startswith("/"):
                demandes += _commande(app, message["text"].strip())
            elif message and _legende_perso(app, message):
                pass                                        # réponse à un aperçu : légende écrite par le créateur
            elif message:
                tendances.depuis_message(app, message)     # capture d'écran ou phrase vue dans le fil
        except Exception as err:
            app.tg.message(f"⚠️ Action non exécutée : {e(err)}")
    return demandes


# ------------------------------------------------------------------ légende écrite par le créateur
def _legende_perso(app, message: dict) -> bool:
    """Une réponse texte à l'aperçu d'un Reel devient sa légende, telle quelle. Renvoie True si c'en était une."""
    cible = (message.get("reply_to_message") or {}).get("message_id")
    texte = (message.get("text") or "").strip()
    if not cible or not texte:
        return False
    plan = app.plan()
    reel = next((r for r in plan.get("reels", []) if r.get("tg_message_id") == cible), None)
    if reel is None:
        # réponse à un Reel d'hier (/hier) : la légende est enregistrée et le Reel programmé aujourd'hui
        precedent = store.lire("plan_precedent", {})
        ancien = next((r for r in precedent.get("reels", []) if r.get("tg_message_id") == cible), None)
        if ancien is not None and ancien["statut"] != "programme":
            ancien["legende"], ancien["legende_perso"] = texte[:2200], True
            store.ecrire("plan_precedent", precedent)
            reponse = planner.programmer(app, ancien["id"])
            app.tg.message(f"✏️ Ta légende est enregistrée. {reponse}")
            try:
                app.tg.maj_legende(cible, reponse, [])
            except Exception:
                pass
            return True
        if ancien is not None:                       # déjà programmé : on modifie le Reel programmé
            plan = app.plan()
            reel = next((r for r in plan.get("reels", []) if r.get("origine") == ancien["id"]), None)
    if reel is None:
        app.tg.message("Je ne retrouve pas ce Reel : réponds à un aperçu d'aujourd'hui, ou à un Reel envoyé par /hier.")
        return True
    if reel["statut"] not in ("propose", "valide"):
        app.tg.message(f"Trop tard pour le Reel de {reel['creneau']} : il est déjà {ICONES_COURTES.get(reel['statut'], reel['statut'])}.")
        return True
    if any(r is not reel and r["legende"] == texte for r in plan["reels"]):
        app.tg.message("Un autre Reel du jour a déjà exactement cette légende : change au moins un mot.")
        return True
    reel["legende"], reel["legende_perso"] = texte[:2200], True
    store.ecrire("plan", plan)
    planner.rafraichir(app, reel, len(plan["reels"]))
    app.tg.message(f"✏️ Légende du Reel de {reel['creneau']} remplacée par la tienne. Je la publie telle quelle.",
                   silencieux=True)
    return True


ICONES_COURTES = {"publie": "publié", "en_cours": "en cours de publication", "refuse": "refusé", "echec": "en échec",
                  "saute": "sauté", "expire": "expiré"}


# ------------------------------------------------------------------ boutons
def _clic(app, clic: dict) -> None:
    action, _, reste = clic.get("data", "").partition(":")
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
        if clic.get("message", {}).get("message_id"):
            try:
                app.tg.maj_legende(clic["message"]["message_id"], reponse, [])
            except Exception:
                pass
        return
    if action == "cad":
        nb = int(reste)
        app.tg.repondre_clic(clic["id"], "C'est noté")
        if nb:
            learn.changer_cadence(app, nb)
            app.tg.message(f"🚀 Cadence passée à {nb} Reels par jour : {', '.join(app.cfg['creneaux'])}")
        return
    plan = app.plan()
    identifiant, _, code = reste.partition(":")
    reel = next((r for r in plan["reels"] if r["id"] == identifiant), None)
    if not reel:
        app.tg.repondre_clic(clic["id"], "Ce Reel n'est plus dans le plan du jour.")
        return
    total = len(plan["reels"])
    if action == "rs":                                  # motif d'un refus
        prefs = app.prefs
        for refus in reversed(prefs["refus"]):
            if refus["phrase"] == reel["phrase"]:
                refus["motif"] = MOTIFS.get(code, code)
                break
        if code == "vi" and reel["clip"] not in prefs["clips_moins"]:
            prefs["clips_moins"].append(reel["clip"])
        store.ecrire("preferences", prefs)
        app.tg.repondre_clic(clic["id"], "Noté")
        app.tg.maj_message(clic["message"]["message_id"], f"👍 Noté : {MOTIFS.get(code, code)}. Je n'en referai plus.")
        return
    if reel["statut"] not in ("propose", "valide"):
        app.tg.repondre_clic(clic["id"], f"Trop tard : {planner.ICONES.get(reel['statut'], reel['statut'])}")
        return
    limite = temps.a_heure(app.maintenant, reel["creneau"]) + temps.timedelta(minutes=app.cfg["tolerance_min"])
    if action in ("ok", "re") and app.maintenant > limite:
        reel["statut"] = "expire"
        store.ecrire("plan", plan)
        app.tg.repondre_clic(clic["id"], f"Trop tard : le créneau de {reel['creneau']} est passé.")
        planner.rafraichir(app, reel, total)
        return
    if action == "ok":
        reel["statut"] = "valide"
        app.tg.repondre_clic(clic["id"], f"Validé, il partira à {reel['creneau']}")
    elif action == "no":
        reel["statut"] = "refuse"
        prefs = app.prefs
        prefs["refus"] = (prefs["refus"] + [{"date": app.jour, "phrase": reel["phrase"], "structure": reel["structure"],
                                             "son": (reel.get("son") or {}).get("titre", ""), "motif": ""}])[-200:]
        store.ecrire("preferences", prefs)
        app.tg.repondre_clic(clic["id"], "Refusé")
        i = reel["id"]
        app.tg.message("Qu'est-ce qui ne va pas ? (ça m'aide à ne plus te le proposer)", [
            [("Pas drôle", f"rs:{i}:pd"), ("Pas mon style", f"rs:{i}:ps")],
            [("Sujet", f"rs:{i}:su"), ("Vidéo", f"rs:{i}:vi"), ("Son", f"rs:{i}:so")]], silencieux=True)
    elif action == "re":
        app.tg.repondre_clic(clic["id"], "Je prépare une autre version…")
        planner.regenerer(app, plan, reel)
        return
    store.ecrire("plan", plan)
    planner.rafraichir(app, reel, total)


# ------------------------------------------------------------------ commandes
def _commande(app, texte: str) -> list[str]:
    mots = texte.split()
    cmd = mots[0].split("@")[0].lower()
    if cmd in ("/start", "/aide", "/help"):
        app.tg.message(AIDE)
    elif cmd in MODES:
        app.etat["mode"], reponse = MODES[cmd]
        app.sauver()
        app.tg.message(reponse)
        plan = app.plan()
        if plan.get("date") == app.jour:
            for reel in plan["reels"]:
                planner.rafraichir(app, reel, len(plan["reels"]))
    elif cmd == "/statut":
        _statut(app)
    elif cmd == "/tendances":
        app.tg.message(tendances.resume_telegram(app))
    elif cmd == "/ajouter" and len(mots) in (2, 3):
        pays = mots[1].lower() if len(mots) == 3 and mots[1].lower() in ("fr", "us") else "fr"
        nom = mots[-1].lstrip("@").lower()
        reponse = tendances._suivre(app, nom, pays, forcer=True)
        app.tg.message(reponse or f"@{e(nom)} est déjà suivi.")
    elif cmd == "/retirer" and len(mots) == 2:
        liste, nom = veille.comptes(), mots[1].lstrip("@").lower()
        for pays in ("fr", "us"):
            liste[pays] = [c for c in liste[pays] if c != nom]
        store.ecrire("comptes", liste)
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
    lignes = [f"<b>Mode</b> : {noms[app.etat['mode']]} · {app.cfg['reels_par_jour']} Reels/jour · "
              f"créneaux {', '.join(sorted(app.cfg['creneaux']))}"]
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
        lignes += [f"• {r['creneau']} · {planner.ICONES.get(r['statut'], r['statut'])} · « {e(r['phrase'])} »"
                   for r in plan["reels"]]
    else:
        lignes.append("Pas encore de plan aujourd'hui.")
    app.tg.message("\n".join(lignes))
