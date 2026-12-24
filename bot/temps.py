"""Heure de Paris (gère tout seul l'heure d'été / d'hiver)."""
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")


def maintenant() -> datetime:
    force = os.environ.get("BOT_MAINTENANT")  # pour les tests : « 2026-12-01 08:05 »
    if force:
        return datetime.strptime(force, "%Y-%m-%d %H:%M").replace(tzinfo=PARIS)
    return datetime.now(PARIS)


def a_heure(jour: datetime, hhmm: str) -> datetime:
    h, m = hhmm.split(":")
    return jour.replace(hour=int(h), minute=int(m), second=0, microsecond=0)


def jour_iso(d: datetime) -> str:
    return d.strftime("%Y-%m-%d")


JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre",
        "décembre")


def jour_fr(d: datetime) -> str:
    """« jeudi 24 décembre 2026 » (écrit à la main : GitHub n'a pas le français)."""
    return f"{JOURS[d.weekday()]} {d.day} {MOIS[d.month - 1]} {d.year}"


def depuis_iso(texte: str) -> datetime:
    """Lit une date ISO (celles de Meta finissent par +0000) et la ramène à Paris."""
    texte = texte.replace("Z", "+00:00")
    if len(texte) > 5 and texte[-5] in "+-" and texte[-3] != ":":
        texte = texte[:-2] + ":" + texte[-2:]
    d = datetime.fromisoformat(texte)
    if d.tzinfo is None:
        d = d.replace(tzinfo=PARIS)
    return d.astimezone(PARIS)


def arrondi_30(hhmm: str) -> str:
    h, m = (int(x) for x in hhmm.split(":"))
    total = round((h * 60 + m) / 30) * 30
    total = max(7 * 60, min(total, 22 * 60 + 30))
    return f"{total // 60:02d}:{total % 60:02d}"


__all__ = ["PARIS", "maintenant", "a_heure", "jour_iso", "jour_fr", "depuis_iso", "arrondi_30", "timedelta"]
