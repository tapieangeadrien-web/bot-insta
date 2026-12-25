"""Mémoire du bot : fichiers JSON dans state/ et journal logs/reels.csv (versionnés dans le dépôt)."""
import csv
import json
import os
import re
import subprocess
import threading

from .config import RACINE

ETAT = RACINE / "state"
CSV = RACINE / "logs" / "reels.csv"

RELEVES = ["vues", "portee", "likes", "commentaires", "partages", "enregistrements", "tps_moyen_s"]
COLONNES = (
    ["date", "heure", "clip", "variation", "phrase", "structure", "inspiration", "son", "son_id",
     "essai", "media_id", "lien", "publie_le"]
    + [f"h24_{c}" for c in RELEVES]
    + [f"h72_{c}" for c in RELEVES]
    + ["passe_public", "choix"]      # choix : lui, pilote (le bot a choisi à sa place) ou auto
)


def lire(nom: str, defaut):
    p = ETAT / f"{nom}.json"
    if not p.exists():
        return defaut
    try:
        return json.loads(p.read_text("utf-8"))
    except json.JSONDecodeError:
        return defaut


def ecrire(nom: str, data) -> None:
    ETAT.mkdir(parents=True, exist_ok=True)
    p = ETAT / f"{nom}.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", "utf-8")
    os.replace(tmp, p)


def csv_lire() -> list[dict]:
    if not CSV.exists():
        return []
    with CSV.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def csv_ecrire(lignes: list[dict]) -> None:
    CSV.parent.mkdir(parents=True, exist_ok=True)
    with CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLONNES, extrasaction="ignore")
        w.writeheader()
        for ligne in lignes:
            w.writerow({c: ligne.get(c, "") for c in COLONNES})


ERREURS = RACINE / "logs" / "erreurs.csv"
_UN_SEUL = threading.Lock()          # plusieurs lectures peuvent échouer au même instant


def erreur(contexte: str, message) -> None:
    """Garde la raison exacte d'un échec (logs/erreurs.csv, 300 dernières lignes) : pour comprendre après coup."""
    import csv as _csv
    from datetime import datetime
    from zoneinfo import ZoneInfo
    try:
        quand = datetime.now(ZoneInfo("Europe/Paris")).strftime("%Y-%m-%d %H:%M")
        # le dépôt est public : jamais de jeton dans ce journal, même s'il traîne dans un message d'erreur
        message = f"{message} [{message.detail}]" if getattr(message, "detail", "") else message
        propre = re.sub(r"\d{6,}:[\w-]{30,}|(?:access_token|token|key)=[^&\s]+|EAA\w{30,}|sk-ant-[\w-]+", "•••", str(message))
        with _UN_SEUL:
            ERREURS.parent.mkdir(parents=True, exist_ok=True)
            lignes = []
            if ERREURS.exists():
                with ERREURS.open(encoding="utf-8") as f:
                    lignes = list(_csv.reader(f))[1:]
            lignes.append([quand, contexte[:80], " ".join(propre.split())[:400]])
            with ERREURS.open("w", encoding="utf-8", newline="") as f:
                w = _csv.writer(f)
                w.writerow(["quand", "contexte", "message"])
                w.writerows(lignes[-300:])
    except Exception as err:                       # le journal d'erreurs ne doit jamais faire planter le bot
        print(f"Journal d'erreurs : {err}")


def csv_ajouter(ligne: dict) -> None:
    lignes = csv_lire()
    lignes.append(ligne)
    csv_ecrire(lignes)


def synchroniser(message: str) -> None:
    """Sur GitHub Actions : enregistre tout de suite la mémoire dans le dépôt (au mieux, sans jamais planter)."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    git = lambda *args: subprocess.run(["git", *args], cwd=RACINE, capture_output=True, timeout=120).returncode
    try:
        git("add", "-A", "state", "logs")
        git("add", "-A", "clips")        # vidéos envoyées par Telegram (à part : le dossier peut ne pas exister)
        if git("diff", "--cached", "--quiet") == 0:
            return
        git("commit", "-q", "-m", message)
        if git("push", "-q") != 0:
            git("pull", "-q", "--rebase")
            git("push", "-q")
    except Exception:
        pass


def nombre(valeur, defaut=0.0) -> float:
    try:
        return float(valeur)
    except (TypeError, ValueError):
        return defaut
