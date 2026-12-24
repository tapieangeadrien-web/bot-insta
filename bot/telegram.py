"""Bot Telegram : notifications, aperçus vidéo et boutons de validation."""
import html
import json

import requests


class TelegramErreur(RuntimeError):
    pass


def e(texte) -> str:
    """Échappe un texte pour le mode HTML de Telegram."""
    return html.escape(str(texte), quote=False)


def _clavier(boutons):
    if boutons is None:
        return None
    return json.dumps({"inline_keyboard": [
        [{"text": label, "callback_data": data} for label, data in rangee] for rangee in boutons
    ]})


class Telegram:
    def __init__(self, jeton: str, chat_id: str):
        self.base = f"https://api.telegram.org/bot{jeton}"
        self.base_fichier = f"https://api.telegram.org/file/bot{jeton}"
        self.chat_id = str(chat_id)

    def _appel(self, methode: str, data=None, fichiers=None, delai=60):
        try:
            r = requests.post(f"{self.base}/{methode}", data=data, files=fichiers, timeout=delai)
            rep = r.json()
        except (requests.RequestException, ValueError) as err:
            # ne jamais afficher l'URL : elle contient le jeton du bot
            raise TelegramErreur(f"Telegram injoignable ({methode}) : {type(err).__name__}") from None
        if not rep.get("ok"):
            raise TelegramErreur(f"Telegram {methode} : {rep.get('description', 'erreur inconnue')}")
        return rep["result"]

    def message(self, texte: str, boutons=None, silencieux=False, reponse_forcee: str | None = None) -> int:
        """« reponse_forcee » : Telegram ouvre directement la zone de saisie (avec ce texte d'exemple en fond)."""
        morceaux = _decouper(texte, 3900)
        dernier = 0
        for i, bout in enumerate(morceaux):
            data = {"chat_id": self.chat_id, "text": bout, "parse_mode": "HTML",
                    "disable_web_page_preview": "true", "disable_notification": str(silencieux).lower()}
            if boutons is not None and i == len(morceaux) - 1:
                data["reply_markup"] = _clavier(boutons)
            elif reponse_forcee and i == len(morceaux) - 1:
                data["reply_markup"] = json.dumps({"force_reply": True,
                                                   "input_field_placeholder": reponse_forcee[:64]})
            dernier = self._appel("sendMessage", data)["message_id"]
        return dernier

    def video(self, chemin, legende: str, boutons=None, silencieux=False):
        data = {"chat_id": self.chat_id, "caption": legende[:1020], "parse_mode": "HTML",
                "supports_streaming": "true", "disable_notification": str(silencieux).lower()}
        if boutons is not None:
            data["reply_markup"] = _clavier(boutons)
        with open(chemin, "rb") as f:
            res = self._appel("sendVideo", data, {"video": ("reel.mp4", f, "video/mp4")}, delai=300)
        media = res.get("video") or res.get("document") or res.get("animation") or {}
        return res["message_id"], media.get("file_id", "")

    def maj_legende(self, message_id: int, legende: str, boutons=None) -> None:
        data = {"chat_id": self.chat_id, "message_id": message_id, "caption": legende[:1020],
                "parse_mode": "HTML", "reply_markup": _clavier(boutons or [])}
        try:
            self._appel("editMessageCaption", data)
        except TelegramErreur as err:
            if "not modified" not in str(err):
                raise

    def maj_message(self, message_id: int, texte: str, boutons=None) -> None:
        data = {"chat_id": self.chat_id, "message_id": message_id, "text": texte[:4000], "parse_mode": "HTML",
                "disable_web_page_preview": "true", "reply_markup": _clavier(boutons or [])}
        try:
            self._appel("editMessageText", data)
        except TelegramErreur as err:
            if "not modified" not in str(err):
                raise

    def repondre_clic(self, callback_id: str, texte: str = "") -> None:
        try:
            self._appel("answerCallbackQuery", {"callback_query_id": callback_id, "text": texte[:190]})
        except TelegramErreur:
            pass  # clic trop ancien : sans importance, l'action est quand même prise en compte

    def nouveautes(self, offset: int, attente: int = 0) -> list:
        """Nouveaux messages et clics. Avec « attente » : patiente jusqu'à N secondes qu'il s'en présente un."""
        return self._appel("getUpdates", {
            "offset": offset, "timeout": attente,
            "allowed_updates": json.dumps(["message", "callback_query"]),
        }, delai=attente + 30)

    def url_fichier(self, file_id: str) -> str:
        """URL publique temporaire d'un fichier déjà envoyé (contient le jeton du bot : ne jamais l'afficher)."""
        chemin = self._appel("getFile", {"file_id": file_id})["file_path"]
        return f"{self.base_fichier}/{chemin}"

    def telecharger(self, file_id: str) -> bytes:
        """Contenu d'un fichier envoyé par le créateur (photo, vidéo de 20 Mo au plus)."""
        try:
            rep = requests.get(self.url_fichier(file_id), timeout=180)
            rep.raise_for_status()
            return rep.content
        except requests.RequestException as err:         # le message d'erreur contiendrait l'adresse, donc le jeton
            raise TelegramErreur(f"Fichier impossible à récupérer sur Telegram : {type(err).__name__}") from None

    def menu(self, commandes: list[tuple[str, str]]) -> None:
        """Le bouton « Menu » de la conversation : la liste des commandes utiles."""
        self._appel("setMyCommands", {"commands": json.dumps([{"command": c, "description": d} for c, d in commandes])})

    def moi(self) -> dict:
        return self._appel("getMe")


def _decouper(texte: str, taille: int) -> list[str]:
    if len(texte) <= taille:
        return [texte]
    morceaux, courant = [], ""
    for ligne in texte.split("\n"):
        if len(courant) + len(ligne) + 1 > taille and courant:
            morceaux.append(courant)
            courant = ""
        courant += ligne[:taille] + "\n"
    if courant.strip():
        morceaux.append(courant)
    return morceaux
