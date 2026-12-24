"""Mode « veilleur » : le bot reste allumé sur GitHub et se relance tout seul, sans réveil externe.

Uniquement si le dépôt est PUBLIC (minutes GitHub illimitées). Tant qu'il est privé, on fait un seul passage,
comme avant : un passage de près de 6 h consommerait tout le quota gratuit en deux jours.

Déroulé d'un passage veilleur (5 h 40 au plus, la limite de GitHub étant 6 h) :
1. il lance tout de suite son successeur, qui attend dans la file de GitHub que celui-ci se termine
   (même s'il plante, la relève est déjà prête) ;
2. toutes les 30 minutes (aux :27 et :57) : récupère les dernières modifications du dépôt, fait un passage
   normal (« tick »), enregistre la mémoire du bot ;
3. entre deux passages : écoute Telegram en direct, les boutons et commandes réagissent en quelques secondes.
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta

from . import temps

DUREE_MAX = 5 * 3600 + 40 * 60
API = "https://api.github.com/repos/{depot}"


def _github(chemin: str = "", donnees: dict | None = None):
    depot, jeton = os.environ.get("GITHUB_REPOSITORY", ""), os.environ.get("GITHUB_TOKEN_RELAIS", "")
    if not depot or not jeton:
        raise RuntimeError("GITHUB_REPOSITORY / GITHUB_TOKEN_RELAIS absents")
    req = urllib.request.Request(
        API.format(depot=depot) + chemin, method="POST" if donnees is not None else "GET",
        data=json.dumps(donnees).encode() if donnees is not None else None,
        headers={"Authorization": f"Bearer {jeton}", "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28"})
    with urllib.request.urlopen(req, timeout=30) as rep:
        corps = rep.read()
    return json.loads(corps) if corps else {}


def depot_public() -> bool:
    try:
        return _github().get("private") is False
    except Exception as err:
        print(f"Visibilité du dépôt inconnue ({err}) : passage unique.")
        return False


def relais() -> None:
    """Lance le passage suivant ; GitHub le garde en file jusqu'à la fin de celui-ci."""
    try:
        _github("/actions/workflows/bot.yml/dispatches", {"ref": "main", "inputs": {"commande": "tick"}})
        print("Relève lancée (en attente dans la file).")
    except Exception as err:
        print(f"Relève impossible : {err}")


def _git(*args) -> int:
    return subprocess.run(["git", *args], check=False).returncode


def _debloquer() -> None:
    """Si une récupération a échoué en plein milieu, remet le dépôt dans un état propre (sinon plus rien ne
    s'enregistre ensuite, ce qui a coupé le bot de 11 h à 16 h 30 le 14 décembre)."""
    if os.path.isdir(".git/rebase-merge") or os.path.isdir(".git/rebase-apply"):
        print("Récupération interrompue : annulation.")
        _git("rebase", "--abort")
    if os.path.exists(".git/MERGE_HEAD"):
        _git("merge", "--abort")


def _recuperer() -> bool:
    """Récupère les modifications du dépôt ; en cas de conflit, fusion en gardant notre mémoire."""
    if _git("pull", "-q", "--rebase", "-X", "theirs") == 0:
        return True
    _debloquer()
    if _git("pull", "-q", "--no-rebase", "--no-edit", "-X", "ours") == 0:
        return True
    _debloquer()
    print("Récupération impossible : le dépôt reste tel quel.")
    return False


def synchroniser() -> None:
    """Récupère les modifications poussées entre-temps (code, clips, réglages)."""
    _debloquer()
    _recuperer()


def memoire() -> None:
    """Enregistre la mémoire du bot dans le dépôt (même logique que l'étape finale du workflow)."""
    _debloquer()
    _git("add", "-A", "state", "logs")
    for f in ("config.json", "JOURNAL.md", "clips"):     # clips : les vidéos envoyées par Telegram
        if os.path.exists(f):
            _git("add", "-A", f)
    if _git("diff", "--cached", "--quiet") == 0:
        return
    if _git("commit", "-q", "-m", f"bot : mémoire du {temps.maintenant().strftime('%d/%m %H:%M')}") != 0:
        _debloquer()
        _git("commit", "-q", "-m", f"bot : mémoire du {temps.maintenant().strftime('%d/%m %H:%M')}")
    for _ in range(3):
        if _git("push", "-q") == 0:
            return
        _recuperer()
    print("Mémoire non envoyée : nouvel essai au prochain passage.")


def prochain_passage(maintenant: datetime) -> datetime:
    """Prochaine heure en :27 ou :57 (comme l'ancienne planification)."""
    for minute in (27, 57):
        t = maintenant.replace(minute=minute, second=0, microsecond=0)
        if t > maintenant + timedelta(seconds=30):
            return t
    return (maintenant + timedelta(hours=1)).replace(minute=27, second=0, microsecond=0)


def _bot(*args, limite: int = 1500) -> None:
    """Lance une commande du bot dans un processus à part (code toujours à jour), avec une durée maximale."""
    try:
        subprocess.run([sys.executable, "-m", "bot", *args], check=False, timeout=limite)
    except subprocess.TimeoutExpired:
        print(f"« {' '.join(args)} » arrêté au bout de {limite} s.")


def lancer() -> None:
    if not depot_public():
        _bot("tick")
        return
    relais()
    debut = time.time()
    while time.time() - debut < DUREE_MAX - 120:
        synchroniser()
        _bot("tick")
        memoire()
        attente = (prochain_passage(temps.maintenant()) - temps.maintenant()).total_seconds()
        attente = min(attente, DUREE_MAX - (time.time() - debut))
        if attente > 60:
            _bot("ecoute", str(int(attente)), limite=int(attente) + 180)   # Telegram en direct jusqu'au prochain passage
            memoire()
    relais()                                    # au cas où la première relève aurait échoué
