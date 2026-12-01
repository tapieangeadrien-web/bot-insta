"""Source « clips » : mes propres vidéos déposées dans le dossier /clips."""
from pathlib import Path

from ..config import RACINE

EXTENSIONS = {".mp4", ".mov", ".m4v"}


class SourceClips:
    nom = "clips"

    def __init__(self, cfg: dict):
        self.dossier = RACINE / "clips"

    def lister(self) -> list[str]:
        if not self.dossier.exists():
            return []
        return sorted(p.name for p in self.dossier.iterdir()
                      if p.suffix.lower() in EXTENSIONS and not p.name.startswith("."))

    def chemin(self, identifiant: str) -> Path:
        return self.dossier / identifiant
