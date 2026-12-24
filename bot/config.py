"""Réglages du bot (config.json) et lecture des secrets (variables d'environnement)."""
import json
import os
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
FICHIER = RACINE / "config.json"

DEFAUT = {
    "fuseau": "Europe/Paris",
    "reels_par_jour": 5,
    "creneaux": ["08:00", "11:30", "14:00", "18:00", "21:00"],
    "essais_par_jour": 3,          # combien de Reels du jour partent en « réel d'essai »
    "essai_confirme": False,            # True : le créateur a confirmé que les réels d'essai sortent bien en essai
    "sans_legende": False,              # True : les Reels partent sans légende (juste la phrase sur la vidéo)
    "pilote": 0,                        # nombre de Reels publiés seul chaque jour (0 = éteint ; réglé par /pilote)
    "publier_a_la_validation": False,   # True : ✅ publie tout de suite, sans attendre l'heure du créneau
    "essais_seulement": False,     # True : uniquement des réels d'essai, jamais de repli en Reel normal
    "heure_veille": "06:00",
    "heure_plan": "07:00",
    "heure_recap": "09:00",
    "tolerance_min": 120,          # un créneau raté de plus de 2 h est sauté
    "ecoute_min": 8,               # après l'envoi des aperçus : minutes d'écoute en direct des boutons Telegram
    "duree_min": 6,
    "duree_max": 12,
    "video_volume": 1,             # volume du son d'origine quand une musique est attachée (1 = minimum)
    "garder_son_clip": False,      # False : le son d'origine du clip est retiré, seule la musique tendance reste
    "audio_volume": 100,
    "repli_url_telegram": True,    # si l'envoi direct refuse musique/essai : passer par une URL Telegram
    "modele": "claude-opus-5-6",
    "modele_secours": "claude-opus-5-5",
    "version_api": "v27.0",
    "source_video": "clips",       # « clips » aujourd'hui, « ia » plus tard (voir bot/sources)
    "veille_medias": 12,
    "veille_abonnes_min": 1000,     # comptes surveillés : ni minuscules…
    "veille_abonnes_max": 100000,   # …ni gros comptes (demande du créateur : moins de 100 000 abonnés)           # nb de publications lues par compte surveillé
    "veille_facteur": 3.0,         # sur-performance = plus de 3x un Reel ordinaire (médiane) du même compte
    "veille_vues_min": 15000,      # en dessous, ce n'est pas un Reel qui a marché
}


def charger() -> dict:
    cfg = dict(DEFAUT)
    if FICHIER.exists():
        cfg.update(json.loads(FICHIER.read_text("utf-8")))
    return cfg


def sauver(cfg: dict) -> None:
    FICHIER.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", "utf-8")


class SecretManquant(RuntimeError):
    pass


def secret(nom: str, requis: bool = True) -> str:
    valeur = os.environ.get(nom, "").strip()
    if requis and not valeur:
        raise SecretManquant(f"Le secret {nom} est absent (GitHub → Settings → Secrets and variables → Actions).")
    return valeur
