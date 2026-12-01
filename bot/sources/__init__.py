"""Sources de vidéos interchangeables.

Une source sait : lister ce qu'elle a, et fournir un fichier vidéo local pour un nom donné.
Aujourd'hui : mes clips du dossier /clips. Demain : des vidéos générées par IA (voir ia.py),
sans toucher au reste du bot — il suffit de passer « source_video » à « ia » dans config.json.
"""
from pathlib import Path
from typing import Protocol


class SourceVideo(Protocol):
    nom: str

    def lister(self) -> list[str]:
        """Identifiants des vidéos disponibles."""

    def chemin(self, identifiant: str) -> Path:
        """Fichier vidéo local correspondant (le prépare si besoin)."""


def creer(cfg: dict) -> SourceVideo:
    if cfg.get("source_video") == "ia":
        from .ia import SourceIA
        return SourceIA(cfg)
    from .clips import SourceClips
    return SourceClips(cfg)
