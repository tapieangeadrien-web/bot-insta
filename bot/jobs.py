"""Orchestration : à chaque passage (« tick »), le bot fait tout ce qui est dû à cette heure-là."""
import os
import random
import time

from . import config, control, learn, llm, planner, publisher, recap, recherche, render, sources, store, temps, veille
from .app import App
from .meta import MetaErreur, enregistrer_secret
from .telegram import e

DROITS = ["instagram_basic", "instagram_content_publish", "instagram_manage_insights", "pages_show_list",
          "pages_read_engagement"]
BIENVENUE = """👋 <b>Ton bot Instagram est en ligne.</b>
Chaque matin vers 7 h : tes Reels du jour, puis un tableau pour choisir ceux que tu publies.
Tu es en <b>mode validation</b> : rien ne part sans ton ✅.
/aide pour toutes les commandes."""


def tick() -> None:
    app = App()
    try:
        demandes = control.traiter(app)
    except Exception as err:               # Telegram momentanément injoignable : on publie quand même
        print(f"Messages Telegram non relevés : {err}")
        demandes = []
    if not app.etat["demarre"]:
        app.tg.message(BIENVENUE)
        app.etat["demarre"] = True
        app.etat["a_faire"] = ["comptes", "audit"]
        app.sauver()
    elif "a_faire" not in app.etat:        # bot démarré avant ce suivi : la liste des comptes a-t-elle été faite ?
        app.etat["a_faire"] = [] if store.lire("comptes", None) else ["comptes", "audit"]
    # étapes de démarrage : retentées à chaque passage tant qu'elles n'ont pas réussi (alerte une fois par jour)
    for etape in list(app.etat["a_faire"]):
        if etape in demandes:
            continue                       # demandée à la main sur Telegram : traitée juste en dessous
        if _essayer(app, etape, COMMANDES[etape]):
            app.etat["a_faire"].remove(etape)
            if etape == "audit":
                app.marquer("audit", app.maintenant.strftime("%G-S%V"))
            app.sauver()
    for demande in dict.fromkeys(demandes):
        if _essayer(app, demande, COMMANDES[demande], alerte_unique=False):
            if demande in app.etat["a_faire"]:
                app.etat["a_faire"].remove(demande)
            if demande == "audit":
                app.marquer("audit", app.maintenant.strftime("%G-S%V"))

    if app.cfg.get("essai_confirme"):
        publisher.confirmer_essai(app)
    _essayer(app, "menu Telegram", control.installer_menu)

    apres = lambda cle: app.bientot >= temps.a_heure(app.maintenant, app.cfg[cle])
    _une_fois(app, "jeton", app.jour, surveiller_jeton)
    actif = app.etat["mode"] != "pause"
    if actif and apres("heure_veille"):
        _une_fois(app, "recherche", recherche.periode(app), recherche.lancer)     # ratée : retentée au passage suivant
        _une_fois(app, "veille", app.jour, veille.lancer, meme_si_echec=True)
    a_construire = app.plan().get("date") != app.jour or app.plan().get("partiel")     # partiel : seulement ses ajouts à lui
    if actif and apres("heure_plan") and a_construire:
        if _plan(app) and app.etat["mode"] == "validation" and app.cfg["ecoute_min"]:
            for demande in dict.fromkeys(control.ecouter(app, app.cfg["ecoute_min"])):
                _essayer(app, demande, COMMANDES[demande], alerte_unique=False)
            app.horloge()
    plan = app.plan()
    if (actif and plan.get("date") == app.jour and plan.get("moteur", 1) < planner.MOTEUR
            and any(r["statut"] == "propose" for r in plan.get("reels", []))):
        app.dire("✨ J'ai été amélioré : je refais les Reels du jour encore en attente et je te les renvoie.", silencieux=True)
        _essayer(app, "nouveau plan du jour", planner.construire)
    if actif and apres("heure_veille") and app.maintenant.hour < 22:
        _essayer(app, "vérification des petits comptes", recherche.verifier)      # un lot par passage, tant qu'il en reste
        _essayer(app, "surveillance des tendances", veille.surveiller)
    if actif:
        _essayer(app, "publication", publisher.publier_dus)
    if actif and apres("heure_recap"):
        _une_fois(app, "recap", app.jour, recap.envoyer, meme_si_echec=True)
    _essayer(app, "releves", learn.releves)
    if app.maintenant.weekday() == 6 and app.maintenant.hour >= 19:
        _une_fois(app, "hebdo", app.maintenant.strftime("%G-S%V"), learn.hebdo, meme_si_echec=True)
    if app.maintenant.weekday() == 6 and app.maintenant.hour >= 20:       # étude du compte chaque dimanche soir
        _une_fois(app, "audit", app.maintenant.strftime("%G-S%V"), learn.audit, meme_si_echec=True)
    surveiller_abonnement(app)
    app.sauver()


# ------------------------------------------------------------------ garde-fous
def _essayer(app, nom: str, fonction, alerte_unique: bool = True) -> bool:
    app.claude_absent = False
    try:
        fonction(app)
        return True
    except Exception as err:
        app.claude_absent = getattr(err, "passagere", False)
        store.erreur(nom, err if isinstance(err, llm.LLMErreur) else f"{type(err).__name__}: {err}")
        if isinstance(err, MetaErreur) and err.jeton_invalide:
            app.alerte("jeton", "Le jeton Meta n'est plus valide. Refais l'étape « jeton » du guide puis mets à jour "
                                "le secret META_ACCESS_TOKEN.")
        elif alerte_unique:
            app.alerte(nom, f"« {nom} » a échoué : {err}" + (" Je réessaie tout seul toutes les 30 minutes." if app.claude_absent else ""))
        else:
            app.dire(f"⚠️ « {e(nom)} » a échoué : {e(err)}" + (" Redemande-le-moi un peu plus tard." if app.claude_absent else ""))
        return False


def _une_fois(app, nom: str, periode: str, fonction, meme_si_echec: bool = False) -> None:
    """« meme_si_echec » : pas de deuxième essai après un échec, sauf si c'est Claude qui était absent."""
    if app.deja_fait(nom, periode):
        return
    if _essayer(app, nom, fonction) or meme_si_echec and not app.claude_absent:
        app.marquer(nom, periode)


def _plan(app) -> bool:
    """Construit le plan du jour ; 3 essais au maximum dans la journée, sans compter ceux où Claude était absent."""
    cle = f"plan_essais_{app.jour}"
    essais = app.etat["fait"].get(cle, 0)
    if essais >= 3:
        return False
    if _essayer(app, "plan du jour", planner.construire):
        return True
    if app.claude_absent:                                # limite de l'abonnement, panne : on réessaie à chaque passage
        return False
    app.etat["fait"] = {k: v for k, v in app.etat["fait"].items() if not k.startswith("plan_essais_")}
    app.etat["fait"][cle] = essais + 1
    app.sauver()
    return False


# ------------------------------------------------------------------ jeton Meta
def surveiller_jeton(app) -> None:
    app_id, app_secret = config.secret("META_APP_ID", False), config.secret("META_APP_SECRET", False)
    if not (app_id and app_secret):
        return
    etat = app.meta.etat_jeton(app_id, app_secret)
    if not etat["valide"]:
        raise MetaErreur("jeton invalide", code=190)
    maintenant = time.time()
    jours = (etat["expire"] - maintenant) / 86400 if etat["expire"] else None      # None = n'expire pas
    pat = config.secret("GH_PAT", False)
    if jours is not None and jours < 45 and pat:
        try:
            nouveau = app.meta.nouveau_jeton(app_id, app_secret)
            os.environ.setdefault("GH_REPO", os.environ.get("GITHUB_REPOSITORY", ""))
            enregistrer_secret("META_ACCESS_TOKEN", nouveau, pat)
            app.tg.message("🔑 Jeton Meta renouvelé automatiquement pour 60 jours.", silencieux=True)
            return
        except Exception as err:
            if jours < 15:
                app.alerte("jeton", f"Renouvellement automatique du jeton Meta impossible ({err}). "
                                    f"Il expire dans {int(jours)} jours : refais l'étape « jeton » du guide.")
            return
    if jours is not None and jours < 10:
        app.alerte("jeton", f"Le jeton Meta expire dans {int(jours)} jours et le renouvellement automatique n'est pas "
                            "configuré (secret GH_PAT). Refais l'étape « jeton » du guide.")
    acces = (etat["donnees_expire"] - maintenant) / 86400 if etat["donnees_expire"] else None
    if acces is not None and acces < 10:
        app.alerte("acces", f"L'autorisation d'accès aux données Meta expire dans {int(acces)} jours : il faut te "
                            "reconnecter une fois (guide, étape « jeton ») et mettre à jour META_ACCESS_TOKEN.")


# ------------------------------------------------------------------ connexion à l'abonnement Claude
def jours_abonnement() -> int | None:
    """Jours restants avant la fin de la connexion à l'abonnement Claude (connue après un appel à Claude)."""
    if not llm.EXPIRATION:
        return None
    try:
        fin = temps.datetime.fromisoformat(llm.EXPIRATION.replace("Z", "+00:00"))
    except ValueError:
        return None
    return int((fin.timestamp() - time.time()) / 86400)


def surveiller_abonnement(app) -> None:
    jours = jours_abonnement()
    if jours is not None and jours < 21 and os.environ.get("GITHUB_ACTIONS") == "true":
        app.alerte("abonnement", f"La connexion du bot à ton abonnement Claude expire dans {jours} jours : refais "
                                 f"« claude setup-token » sur le Mac et mets à jour le secret {llm.SECRET}.")


# ------------------------------------------------------------------ test complet, sans publication
def test(app) -> None:
    lignes = []

    def etape(nom, fonction):
        try:
            detail = fonction()
            lignes.append(f"✅ {e(nom)}" + (f" : {e(detail)}" if detail else ""))
            return True
        except Exception as err:
            lignes.append(f"❌ {e(nom)} : {e(err)}")
            return False

    etape("Telegram", lambda: "@" + app.tg.moi().get("username", ""))

    def compte():
        app.compte()
        p = app.meta.profil()
        return f"@{p.get('username')} · {p.get('followers_count')} abonnés"
    meta_ok = etape("Jeton Meta et compte Instagram", compte)

    def droits():
        app_id, app_secret = config.secret("META_APP_ID", False), config.secret("META_APP_SECRET", False)
        if not (app_id and app_secret):
            raise RuntimeError("secrets META_APP_ID / META_APP_SECRET absents : pas de surveillance du jeton")
        etat = app.meta.etat_jeton(app_id, app_secret)
        manquants = [d for d in DROITS if d not in etat["droits"]]
        if manquants:
            raise RuntimeError("droits manquants : " + ", ".join(manquants))
        pat = config.secret("GH_PAT", False)
        jours = (etat["expire"] - time.time()) / 86400 if etat["expire"] else None
        if jours is not None and jours < 45:
            # jeton court (1 à 2 h) ou bientôt périmé : le bot le prolonge lui-même à 60 jours
            if not pat:
                raise RuntimeError(f"le jeton expire dans {max(0, int(jours))} jour(s) et le secret GH_PAT est absent : "
                                   "impossible de le prolonger automatiquement")
            nouveau = app.meta.nouveau_jeton(app_id, app_secret)
            os.environ.setdefault("GH_REPO", os.environ.get("GITHUB_REPOSITORY", ""))
            enregistrer_secret("META_ACCESS_TOKEN", nouveau, pat)
            app.meta.jeton = nouveau
            return "tous les droits · jeton prolongé à 60 jours et enregistré dans GitHub par le bot"
        fin = "n'expire pas" if jours is None else f"expire dans {int(jours)} jours"
        auto = "renouvellement auto prêt" if pat else "renouvellement auto NON configuré (GH_PAT)"
        return f"tous les droits · {fin} · {auto}"
    sons = []

    def audio():
        sons.extend(app.meta.sons_tendance())
        if not sons:
            raise RuntimeError("liste vide")
        return f"{len(sons)} sons tendance, ex. « {sons[0]['titre']} » — {sons[0]['artiste']}"
    if meta_ok:
        etape("Droits et durée du jeton", droits)
        etape("Limite de publication", lambda: "{utilise}/{total} sur 24 h".format(**app.meta.limite()))
        etape("Sons tendance (/ig_audio)", audio)

    clips = app.source.lister()

    def nb_clips():
        if not clips:
            raise RuntimeError("le dossier /clips est vide")
        return f"{len(clips)} clip(s)"
    clips_ok = etape("Clips", nb_clips)
    idee = {}

    def phrases():
        liste = planner.idees(app, 1)
        if not liste:
            raise RuntimeError("aucune phrase valide renvoyée")
        idee.update(liste[0])
        jours = jours_abonnement()
        return f"« {idee['phrase']} »" + (f" · connexion valable {jours} jours" if jours is not None else "")
    ia_ok = etape("Claude, via ton abonnement (phrase, son, légende)", phrases)

    reel = None
    if clips_ok:
        if not ia_ok:
            idee.update(phrase="Ceci est un test de montage du bot", structure="test", inspiration="STATS",
                        source_idee="", ambiance="", son=None, legende="Test")
        reel = {"id": f"{app.jour}-test", "version": int(time.time()) % 1000, "creneau": "--:--", "statut": "test",
                "essai": True, **idee}

        def montage():
            planner.habiller(app, reel, set())
            chemin = planner.fabriquer(app, reel)
            reel["tg_message_id"], reel["tg_file_id"] = app.tg.video(
                chemin, "🧪 <b>REEL DE TEST — rien n'est publié</b>\n" + planner.legende_apercu(reel, "validation"))
            return f"{chemin.stat().st_size / 1e6:.1f} Mo, aperçu envoyé"
        montage_ok = etape("Montage 1080x1920 + aperçu Telegram", montage)

        def conteneur():
            # même chemin que la vraie publication : vidéo fournie par adresse web, avec musique et réel d'essai
            audio_cfg = None
            if reel.get("son"):
                audio_cfg = {"audio_id": reel["son"]["audio_id"], "audio_volume": app.cfg["audio_volume"],
                             "video_volume": app.cfg["video_volume"]}
            ident, _ = app.meta.creer_conteneur("Test (non publié)", audio_cfg, True,
                                                video_url=app.tg.url_fichier(reel["tg_file_id"]))
            app.meta.attendre(ident)
            return ("vidéo récupérée par Instagram par adresse web, avec " + ("musique et " if audio_cfg else "")
                    + "réel d'essai (non publiée, elle expire seule sous 24 h)")
        if meta_ok and montage_ok:
            etape("Envoi à Instagram sans publication", conteneur)

    app.tg.message("🧪 <b>Test complet</b>\n" + "\n".join(lignes) +
                   "\n\nTout est ✅ ? Alors le premier plan arrivera demain à 7 h (ou /statut pour voir où on en est).")


def apercu_local(phrase: str) -> None:
    """Test de montage sur ce Mac, sans aucun secret : python -m bot apercu "ma phrase"."""
    cfg = config.charger()
    source = sources.creer(cfg)
    clips = source.lister()
    if not clips:
        raise SystemExit("Aucun clip dans /clips.")
    rng = random.Random()
    clip = rng.choice(clips)
    v = render.variation(rng, render.infos(source.chemin(clip))["duree"], cfg)
    sortie = render.monter(source.chemin(clip), phrase, v, planner.SORTIES / "apercu_local.mp4")
    print(f"{clip} · {render.etiquette(v)}\n→ {sortie}")


COMMANDES = {
    "comptes": veille.verifier_comptes,
    "veille": lambda app: _veille_bavarde(app),
    "recap": recap.envoyer,
    "audit": learn.audit,
    "hebdo": learn.hebdo,
    "plan": planner.construire,
    "apercus": planner.renvoyer,
    "hier": planner.catalogue_hier,
    "test": test,
}


def _veille_bavarde(app) -> None:
    app.tg.message("🔎 Je cherche les phrases du moment (4 à 6 minutes)…", silencieux=True)
    recherche.lancer(app)
    veille.lancer(app)
    app.marquer("recherche", recherche.periode(app))
    app.marquer("veille", app.jour)
    app.tg.message(recherche.resume_telegram(app) + "\n\n/refaire pour de nouveaux Reels à partir de ces tendances.")


def ecoute(secondes: int) -> None:
    """Mode veilleur : écoute Telegram en direct pendant N secondes (boutons et commandes traités aussitôt)."""
    app = App()
    fin = time.time() + secondes
    while time.time() < fin - 5:
        try:
            demandes = control.traiter(app, attente=int(min(25, max(1, fin - time.time() - 5))))
        except Exception as err:               # Telegram momentanément injoignable : on réessaie un peu plus tard
            print(f"Écoute Telegram : {err}")
            time.sleep(20)
            continue
        for demande in dict.fromkeys(demandes):
            if _essayer(app, demande, COMMANDES[demande], alerte_unique=False) and demande in app.etat.get("a_faire", []):
                app.etat["a_faire"].remove(demande)
        app.horloge()
        app.bientot = app.maintenant            # en direct : publication à l'heure exacte, pas 5 min avant
        if app.etat["mode"] != "pause":
            _essayer(app, "publication", publisher.publier_dus)
        app.sauver()


def commande(nom: str) -> None:
    app = App()
    try:
        COMMANDES[nom](app)
    except Exception as err:
        if isinstance(err, MetaErreur) and err.jeton_invalide:
            err = ("le jeton Meta n'est plus valide. Refais-le (Explorateur → Generate Access Token → Débogueur → "
                   "Étendre le token d'accès) et mets à jour le secret META_ACCESS_TOKEN")
        app.dire(f"⚠️ « {e(nom)} » a échoué : {e(err)}")
        raise
    if nom in app.etat.get("a_faire", []):     # étape de démarrage faite à la main : plus besoin de la retenter
        app.etat["a_faire"].remove(nom)
    app.sauver()


__all__ = ["tick", "commande", "apercu_local", "llm", "store"]
