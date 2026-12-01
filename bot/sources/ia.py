"""Source « ia » : emplacement prévu pour des vidéos générées par IA.

Pour l'activer plus tard :
1. écrire `lister()` (par exemple une liste de « scènes » ou de prompts) ;
2. écrire `chemin()` : générer la vidéo avec le service choisi, l'enregistrer dans sorties/ia/ et renvoyer le fichier ;
3. passer "source_video": "ia" dans config.json.
Le montage (variation, phrase incrustée), la publication et les statistiques restent identiques.
"""
from pathlib import Path


class SourceIA:
    nom = "ia"

    def __init__(self, cfg: dict):
        self.cfg = cfg

    def lister(self) -> list[str]:
        raise NotImplementedError("La source IA n'est pas encore branchée (voir bot/sources/ia.py).")

    def chemin(self, identifiant: str) -> Path:
        raise NotImplementedError("La source IA n'est pas encore branchée (voir bot/sources/ia.py).")
