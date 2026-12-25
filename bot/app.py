"""Contexte partagé : réglages, mémoire, connexions Telegram / Meta, source vidéo."""
from . import config, sources, store, temps
from .meta import Meta
from .telegram import Telegram, e

ETAT_DEFAUT = {
    "mode": "validation",      # validation | auto | pause
    "demarre": False,
    "tg_offset": 0,
    "ig_id": "",
    "username": "",
    "fait": {},                # dernière exécution de chaque tâche planifiée
    "alertes": {},             # anti-doublon des alertes (une par jour et par sujet)
    "usages": {},              # clip -> jours d'utilisation
    "signatures": [],          # variations déjà publiées (aucune publication identique)
    "capacites": {},           # ce que l'API accepte réellement (appris au fil de l'eau)
    "suivi": [],               # abonnés et vues semaine par semaine
}
PREFS_DEFAUT = {"refus": [], "consignes": [], "corrections": [], "clips_plus": [], "clips_moins": []}


class App:
    def __init__(self, avec_meta: bool = True):
        self.cfg = config.charger()
        self.etat = {**ETAT_DEFAUT, **store.lire("etat", {})}
        self.tg = Telegram(config.secret("TELEGRAM_BOT_TOKEN"), config.secret("TELEGRAM_CHAT_ID"))
        self.meta = None
        if avec_meta:
            self.meta = Meta(config.secret("META_ACCESS_TOKEN"), self.cfg["version_api"], self.etat["ig_id"])
        self.source = sources.creer(self.cfg)
        self.claude_absent = False       # la dernière tâche a-t-elle échoué parce que Claude ne répondait pas ?
        self.horloge()

    def horloge(self) -> None:
        """(Re)lit l'heure de Paris. « bientot » : le bot passe 2 min avant l'heure ronde."""
        self.maintenant = temps.maintenant()
        self.jour = temps.jour_iso(self.maintenant)
        self.bientot = self.maintenant + temps.timedelta(minutes=5)

    def dire(self, texte: str, boutons=None, silencieux: bool = False) -> None:
        """Notification Telegram qui ne fait jamais planter le bot."""
        try:
            self.tg.message(texte, boutons, silencieux)
        except Exception as err:
            print(f"Notification Telegram non envoyée : {err}")

    # -- mémoire
    def sauver(self) -> None:
        store.ecrire("etat", self.etat)

    def sauver_cfg(self) -> None:
        config.sauver(self.cfg)

    @property
    def prefs(self) -> dict:
        return {**PREFS_DEFAUT, **store.lire("preferences", {})}

    def plan(self) -> dict:
        return store.lire("plan", {"date": "", "reels": []})

    # -- compte Instagram
    def compte(self) -> str:
        if not self.etat["ig_id"]:
            info = self.meta.trouver_compte()
            self.etat["ig_id"], self.etat["username"] = info["ig_id"], info["username"]
            self.sauver()
        self.meta.ig_id = self.etat["ig_id"]
        return self.etat["ig_id"]

    # -- tâches « une fois par période »
    def deja_fait(self, tache: str, periode: str) -> bool:
        return self.etat["fait"].get(tache) == periode

    def marquer(self, tache: str, periode: str) -> None:
        self.etat["fait"][tache] = periode
        self.sauver()

    # -- alertes (une seule par jour et par sujet)
    def alerte(self, sujet: str, texte: str) -> None:
        if self.etat["alertes"].get(sujet) == self.jour:
            return
        self.etat["alertes"][sujet] = self.jour
        self.sauver()
        self.dire(f"⚠️ <b>Alerte</b>\n{e(texte)}")
