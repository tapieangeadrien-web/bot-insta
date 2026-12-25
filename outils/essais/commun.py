"""Outils communs aux simulations : bac à sable, faux Telegram, faux Meta, faux Claude.

Aucun appel réseau, aucun secret, rien n'est publié. Voir simulation.py.
"""
import atexit
import itertools
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
import types
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(RACINE))
for cle in ("TELEGRAM_BOT_TOKEN", "META_ACCESS_TOKEN", "META_APP_ID", "META_APP_SECRET"):
    os.environ[cle] = "x"
os.environ["TELEGRAM_CHAT_ID"] = "42"
os.environ.pop("GITHUB_ACTIONS", None)

import bot.app as mod_app  # noqa: E402
import bot.learn as learn  # noqa: E402
from bot import (config, control, jobs, llm, meta, planner, publisher, recap, recherche, render, store, tableau, telegram,  # noqa: E402, F401
                 temps, tendances, variete, veille, videotheque)
from bot.sources import clips as mod_clips  # noqa: E402

# ------------------------------------------------------------------ bac à sable
tmp = Path(tempfile.mkdtemp(prefix="simulation_"))
if not os.environ.get("GARDER_ESSAIS"):      # des dizaines de fausses vidéos par scénario : effacées en sortant, même après un échec
    atexit.register(shutil.rmtree, tmp, ignore_errors=True)
os.environ["BOT_PRESET"] = "ultrafast"       # la qualité d'image n'est pas l'objet de ce test
store.ERREURS = tmp / "logs" / "erreurs.csv"
store.ETAT, store.CSV, config.FICHIER = tmp / "state", tmp / "logs" / "reels.csv", tmp / "config.json"
planner.SORTIES = videotheque.SORTIES = tmp / "sorties"
mod_clips.RACINE, learn.JOURNAL = tmp, tmp / "JOURNAL.md"
veille.RACINE = learn.RACINE = tmp           # images temporaires : jamais dans un dossier partagé entre deux scénarios
learn.JOURNAL.write_text("| semaine |\n")
(tmp / "clips").mkdir()
subprocess.run([render.ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                "smptebars=size=640x360:rate=30:duration=14", "-f", "lavfi", "-i", "sine=frequency=440:duration=14",
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac",
                str(tmp / "clips" / "clip0.mp4")], check=True)
for i in range(1, 7):                        # sept clips de même contenu (image fixe : montages légers, disque épargné)
    shutil.copy(tmp / "clips" / "clip0.mp4", tmp / "clips" / f"clip{i}.mp4")


publisher.time = types.SimpleNamespace(time=time.time, sleep=lambda s: None)      # pas d'attente entre deux tentatives

# le vrai montage est vérifié en détail dans image.py ; ici, un Reel sur dix est monté pour de vrai et les autres reprennent
# le même fichier (MONTAGES_COMPLETS=1 pour tous les monter en entier). Après le premier, 2 secondes suffisent : même recette,
# mêmes filtres, donc les mêmes échecs possibles, quatre fois moins de calcul
_monter, _montages = render.monter, []


def _montage_rapide(source, phrase, v, sortie):
    render.infos(source)                    # une vidéo absente ou illisible échoue comme en vrai
    if os.environ.get("MONTAGES_COMPLETS") or len(_montages) % 10 == 0:
        entier = not _montages or os.environ.get("MONTAGES_COMPLETS")
        fait = _monter(source, phrase, v if entier else {**v, "duree": min(v["duree"], 2)}, sortie)
        modele = tmp / f"modele{len(_montages)}.mp4"
        modele.write_bytes(fait.read_bytes())
        _montages.append(modele)
        return fait
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sortie.write_bytes(_montages[-1 - (len(_montages) - 1) % 10].read_bytes())
    _montages.append(_montages[-1])
    return sortie


render.monter = _montage_rapide
_capture, _captures = render.capture, {}


def _capture_rapide(source, sortie, instant=1.0):
    """Le même instant de la même vidéo de test n'est extrait qu'une fois."""
    fichier = Path(source)
    if os.environ.get("MONTAGES_COMPLETS") or not fichier.exists():
        return _capture(source, sortie, instant)
    cle = (fichier.stat().st_size, instant)
    if cle in _captures:
        sortie.write_bytes(_captures[cle])
        return sortie
    fait = _capture(source, sortie, instant)
    if fait:
        _captures[cle] = fait.read_bytes()
    return fait


render.capture = _capture_rapide
_infos, _infos_connues = render.infos, {}


def _infos_rapide(source):
    """La durée d'un même fichier n'est mesurée qu'une fois ; un fichier absent ou illisible échoue comme en vrai."""
    fichier = Path(source)
    cle = (str(source), fichier.stat().st_size, fichier.stat().st_mtime_ns) if fichier.exists() else None
    if cle not in _infos_connues or cle is None:
        _infos_connues[cle] = _infos(source)
    return dict(_infos_connues[cle])


render.infos = _infos_rapide


def fabriquer_video(nom, taille="1080x1920", duree=6, options=()):
    """Une petite vidéo de test, enregistrée comme si le créateur l'avait envoyée sur Telegram."""
    f = tmp / f"{nom}.mp4"
    subprocess.run([render.ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    f"testsrc2=size={taille}:rate=30:duration={duree}", "-c:v", "libx264", "-preset", "ultrafast", "-b:v", "2M", "-maxrate", "3M", "-bufsize", "6M", "-pix_fmt", "yuv420p",
                    *options, str(f)], check=True)
    FICHIERS[nom] = f.read_bytes()
    return f


def regler(**valeurs):
    cfg = config.charger()
    cfg.update(valeurs)
    config.sauver(cfg)


regler(ecoute_min=0)
# comptes de test pour la veille (le vrai bot démarre sans liste : elle se remplit avec les captures)
veille.CANDIDATS = {"fr": ["lenasituations", "paulmirabel", "swanperisse"], "us": ["loewhaley", "alixearle"]}
tendances._telecharger = lambda app, file_id: b"capture"
TOUS_LES_COMPTES = recherche.DEPART                          # la vraie liste de départ (essayée dans recherches.py)
recherche.DEPART = {pays: noms[:5] for pays, noms in recherche.DEPART.items()}

# ------------------------------------------------------------------ faux Telegram
ENVOIS, DETAILS, FILE, compteur = [], [], [], [100]
TG_EN_PANNE = [False]
APRES_APERCUS = []          # clics qui n'arrivent qu'une fois les aperçus du jour envoyés (comme dans la vraie vie)


def commande(texte):
    compteur[0] += 1
    FILE.append({"update_id": compteur[0], "message": {"from": {"id": 42}, "text": texte}})


def capture(legende=""):
    compteur[0] += 1
    FILE.append({"update_id": compteur[0], "message": {"from": {"id": 42}, "caption": legende,
                                                       "photo": [{"file_id": "petit"}, {"file_id": "grand"}]}})


def reponse(texte, message_id):
    compteur[0] += 1
    FILE.append({"update_id": compteur[0], "message": {"from": {"id": 42}, "text": texte,
                                                       "reply_to_message": {"message_id": message_id}}})


def clic(data, message_id=1):
    compteur[0] += 1
    FILE.append({"update_id": compteur[0], "callback_query": {"id": "c", "from": {"id": 42}, "data": data,
                                                              "message": {"message_id": message_id}}})


def tab(data):
    """Un appui sur le tableau du jour en cours."""
    clic(data, store.lire("etat", {})["tableau"]["message_id"])


FICHIERS = {}               # vidéos « envoyées » par le créateur : identifiant -> contenu


def video(nom, legende="", reponse_a=None, poids=None, genre="video"):
    compteur[0] += 1
    fichier = {"file_id": nom, "file_size": poids or len(FICHIERS.get(nom, b"")), "mime_type": "video/mp4"}
    message = {"from": {"id": 42}, genre: fichier, "caption": legende}
    if reponse_a:
        message["reply_to_message"] = {"message_id": reponse_a}
    FILE.append({"update_id": compteur[0], "message": message})


class FauxTelegram(telegram.Telegram):
    numero = 0

    def _appel(self, methode, data=None, fichiers=None, delai=60):
        FauxTelegram.numero += 1
        if methode == "getUpdates":
            if APRES_APERCUS and store.lire("plan", {}).get("date") == os.environ["BOT_MAINTENANT"][:10]:
                while APRES_APERCUS:
                    clic(APRES_APERCUS.pop(0))
            return [u for u in FILE if u["update_id"] >= int(data["offset"])]
        if methode == "getFile":
            return {"file_path": "videos/f.mp4"}
        if methode == "getMe":
            return {"username": "monbot"}
        if TG_EN_PANNE[0] and methode == "sendMessage":
            raise telegram.TelegramErreur("panne simulée")
        ENVOIS.append((methode, (data or {}).get("text") or (data or {}).get("caption") or ""))
        DETAILS.append({"methode": methode, "texte": ENVOIS[-1][1], "id": FauxTelegram.numero,
                        "sonne": str((data or {}).get("disable_notification", "true")) == "false",
                        "boutons": re.findall(r'"callback_data": "([^"]+)"', str((data or {}).get("reply_markup", "")))})
        return {"message_id": FauxTelegram.numero, "video": {"file_id": f"F{FauxTelegram.numero}"}}

    def telecharger(self, file_id):
        return FICHIERS[file_id]


mod_app.Telegram = FauxTelegram

# ------------------------------------------------------------------ faux Meta
PUBLIES, SUR_INSTAGRAM = [], []
CONTENEURS_SORTIS = set()
LIMITE_ESSAIS = [2]         # nombre de réels d'essai acceptés par le faux Meta
SANS_PAGE = [False]         # Instagram pas encore relié à une Page Facebook
NB_SONS = [30]              # nombre de musiques tendance données par le faux Meta


class FauxMeta(meta.Meta):
    def _appel(self, methode, chemin, params=None, delai=60, auth=True):
        p = params or {}
        champs = str(p.get("fields", ""))
        if chemin == "/me/accounts" and SANS_PAGE[0]:
            return {"data": []}
        if chemin == "/me/accounts":
            return {"data": [{"name": "Page", "instagram_business_account": {"id": "IG1", "username": "moncompte"}}]}
        if chemin == "/ig_audio":
            return {"audio": [{"audio_id": f"A{n}", "title": f"Son {n}", "display_artist": f"Artiste {n}", "duration_in_ms": 30000}
                              for n in range(1, NB_SONS[0] + 1)]}
        if chemin.endswith("/content_publishing_limit"):
            return {"data": [{"quota_usage": len(PUBLIES), "config": {"quota_total": 50}}]}
        if chemin.endswith("/media") and methode == "POST":
            options = "audio_configuration" in p or "trial_params" in p
            # comme le vrai Meta : en envoi direct, essai et musique sont acceptés puis IGNORÉS en silence
            ignore = "upload_type" in p and options
            if "trial_params" in p and sum(x["essai"] for x in PUBLIES) >= LIMITE_ESSAIS[0]:
                raise meta.MetaErreur("Trial reels limit reached", code=9)
            return {"id": f"C{len(PUBLIES)}|{'essai' if 'trial_params' in p and not ignore else 'normal'}|{p.get('caption', '')}",
                    "uri": "https://rupload.facebook.com/x"}
        if chemin.endswith("/media_publish"):
            _, genre, legende = p["creation_id"].split("|", 2)
            PUBLIES.append({"essai": genre == "essai", "legende": legende})
            CONTENEURS_SORTIS.add(p["creation_id"])
            return {"id": f"M{len(PUBLIES)}"}
        if chemin.endswith("/insights"):
            if "online_followers" in str(p):
                return {"data": [{"values": [{"value": {"8": 100, "18": 300}}]}]}
            return {"data": [{"name": n, "values": [{"value": 5200 if n == "ig_reels_avg_watch_time" else 1000}]}
                             for n in p["metric"].split(",")]}
        if chemin.endswith("/media") and methode == "GET":
            vieux = [{"id": f"V{i}", "caption": f"vieux reel {i}", "media_product_type": "REELS",
                      "timestamp": f"2026-11-2{i}T18:00:00+0000"} for i in range(8)]
            return {"data": SUR_INSTAGRAM + vieux}
        if chemin == "/debug_token":
            return {"data": {"is_valid": True, "expires_at": int(time.time()) + 50 * 86400, "scopes": jobs.DROITS}}
        if "business_discovery" in champs:
            nom = champs.split("username(")[1].split(")")[0]
            if nom in ("swanperisse", "alixearle"):
                raise meta.MetaErreur("introuvable", code=110)
            ici = temps.maintenant()
            medias = [{"id": f"{nom}{i}", "caption": f"légende {nom} {i}", "like_count": 2000, "comments_count": 20,
                       "view_count": 90000 if i == 0 else 10000, "media_product_type": "REELS",
                       "media_url": str(tmp / "clips" / "clip0.mp4"),
                       "timestamp": (ici - temps.timedelta(hours=10 + 30 * i)).strftime("%Y-%m-%dT%H:%M:%S+0000")}
                      for i in range(6)]
            return {"business_discovery": {"username": nom, "followers_count": 2_000_000 if nom == "grosse_star" else 50000, "media": {"data": medias}}}
        if "media_audio_type" in champs:
            return {"media_audio_type": "MUSIC"}
        if "permalink" in champs:
            return {"permalink": "https://www.instagram.com/reel/XYZ/"}
        if "status_code" in champs:
            return {"status_code": "PUBLISHED" if chemin.strip("/") in CONTENEURS_SORTIS else "FINISHED"}
        if "media_url" in champs:
            return {"media_url": str(tmp / "clips" / "clip0.mp4")}
        if "biography" in champs:
            return {"username": "moncompte", "followers_count": 6000, "biography": "bio"}
        raise AssertionError(f"appel Meta non simulé : {methode} {chemin} {p}")

    def televerser(self, uri, chemin):
        assert os.path.getsize(chemin) > 10_000


mod_app.Meta = FauxMeta

# ------------------------------------------------------------------ faux Claude
PHRASES = ["Moi quand le réveil sonne et que je négocie cinq minutes", "POV tu ouvres le frigo pour la quatrième fois",
           "Cette phrase est beaucoup trop longue pour respecter la règle des douze mots maximum imposée ici",
           "Personne : rien du tout. Moi : je réorganise ma vie à minuit", "Mon budget le 2 du mois versus le 25",
           "Quand ton pote dit qu'il est en route", "Le dimanche soir a encore frappé"]
appels = [0]


NUMERO = itertools.count(1)


def phrase_neuve(i):
    """Phrases toutes différentes (comme le vrai Claude), avec régulièrement une phrase trop longue et une répétition."""
    if i % 7 == 2:
        return " ".join(["mot"] * 30)
    if i % 7 == 5:
        return "Toujours la même entame et la même blague"
    n = next(NUMERO)
    return f"Truc{n} bidule{n} machin{n} ce matin"


def faux_claude(consigne, schema=None, images=None, effort="medium", web=False):
    appels[0] += 1
    k = appels[0]
    if schema is llm.SCHEMA_PLAN:
        nb = int(consigne.split("Prépare ")[1].split(" ")[0])
        return {"reels": [{
            "candidates": [f"Candidate {k} {i} qui marche aussi très bien"] * 5, "phrase": phrase_neuve(i),
            "source_id": (lambda ids: ids[i % len(ids)] if ids and i % 4 else "")(
                re.findall(r'"id": "((?:web|reel)-[^"]+)"', consigne)),
            "structure": "moi quand", "inspiration": ["FR", "US", "STATS"][i % 3], "source": "test",
            "clips": [f"clip{(i + 3) % 7}.mp4"], "effet": "envoyer", "ambiance": "ironique", "sons": ["A1", "A2", "A3"] if i % 2 else ["inconnu"], "legende": "Dis-moi que c'est toi 😅 #humour #pov",
            "hashtags": ["humour", "#relatable", "vie quotidienne"]} for i in range(nb)]}
    if schema is llm.SCHEMA_HEBDO:
        return {"bilan": "bilan", "consignes": ["plus de POV"], "clips_a_privilegier": ["clip1.mp4"],
                "clips_a_reposer": ["absent.mp4"], "creneaux": ["08:10", "12:00", "14:00", "18:00", "21:00"],
                "cadence_proposee": 6}
    if schema is llm.SCHEMA_FICHE:                       # la tête bouge un peu, entre 20 et 42 % de la hauteur
        return {"images": [{"numero": i + 1, "haut": 200 + 5 * i, "bas": 400 + 2 * i} for i in range(len(images))],
                "ecrit": "", "description": f"clip vu {k}, l'air blasé"}
    if schema is llm.SCHEMA_HABILLAGE:
        return {"clips": ["clip2.mp4"], "sons": ["A22"], "legende": "Une légende qui va avec #non"}
    if schema is llm.SCHEMA_TOURNAGE:
        return {"plans": [{"quoi": f"plan {n}", "pour": "autodérision"} for n in range(1, 8)]}
    if schema is llm.SCHEMA_FORMATS:
        assert web, "la recherche de formats doit utiliser le web"
        ici = temps.maintenant()
        base = {"mecanisme": "autodérision", "date_source": "déc. 2026", "phase": "monte", "exacte": True, "autres_exemples": [],
                "preuve": "2 millions de vues", "comptes": [], "vue_le": temps.jour_iso(ici - temps.timedelta(days=3))}
        def fmt(nom, **plus):
            return {**base, "nom": f"Format {nom}", "modele_us": f"People {nom} who ___", "exemple_us": f"People {nom} who run",
                    "une_phrase_suffit": True, "source": "https://exemple.com/tendances", **plus}
        return {"formats": [
            fmt("un", comptes=["@cite_en_exemple"]), fmt("deux"), fmt("trois"), fmt("playback", une_phrase_suffit=False),
            fmt("sans source", source="vu quelque part"), fmt("vague", exacte=False), fmt("usé", phase="finie"),
            fmt("expliqué", exemple_us="Aucun exemple textuel dans l'extrait consulté"),
            fmt("bis", modele_us="People un ___ who"),                                   # la même que « un », sous un autre nom
            fmt("ancien", vue_le=temps.jour_iso(ici - temps.timedelta(days=60))), fmt("sans date", vue_le="")]}
    if schema is llm.SCHEMA_COMPTES:
        return {"comptes": [{"nom": "@petitcompte", "pays": "us"}, {"nom": "@grosse_star", "pays": "us"},
                            {"nom": "alixearle", "pays": "us"}]}
    if schema is llm.SCHEMA_REELS:
        return {"reels": [{"numero": i + 1, "texte": "POV : t'avais dit 5 minutes", "une_phrase": True,
                           "mecanisme": "promesse intenable", "declencheur": "à l'ami toujours en retard"}
                          for i in range(len(images or []))]}
    if schema is llm.SCHEMA_LECTURE:
        return {"textes": [{"numero": i + 1, "texte": "POV : t'avais dit 5 minutes"} for i in range(len(images or []))]}
    if schema is llm.SCHEMA_SIGNAUX:
        if "Le créateur m'envoie" in consigne:
            numeros = [1]
        else:
            numeros = [int(n) for n in re.findall(r'"numero": (\d+)', consigne)]
        return {"phrases": [{"numero": n, "phrase": f"POV : t'avais dit 5 minutes ({k}.{n})", "compte": f"createur{k}{n}",
                             "pays": "fr", "format_existant": "", "nouveau_format": "POV cinq minutes",
                             "modele": "POV : t'avais dit [durée]"} for n in numeros]}
    if schema is llm.SCHEMA_JURY:
        nb = consigne.count('"numero"')
        return {"notes": [{"numero": n, "note": (n * 37) % 100, "pourquoi": "test", "deja_vu": False} for n in range(1, nb + 1)]}
    if schema is llm.SCHEMA_PORTRAIT:
        return {"ton": "ironique et tendre", "sujets_qui_marchent": ["le lundi"], "sujets_a_eviter": ["le sport"],
                "structures_gagnantes": ["moi quand"], "phrases_reperes": ["Moi le lundi"],
                "style_des_legendes": "courtes, une question",
                "style_visuel": "texte blanc centré"}
    return "Texte d'analyse."


vrai_demander = llm.demander
llm.demander = faux_claude


# ------------------------------------------------------------------ scénario
def passage(quand):
    os.environ["BOT_MAINTENANT"] = quand
    debut = len(ENVOIS)
    jobs.tick()
    return [texte for _, texte in ENVOIS[debut:]]


def statuts():
    return {r["creneau"]: r["statut"] for r in store.lire("plan", {})["reels"]}


def verifier(condition, libelle):
    print(("  ok  " if condition else "  ÉCHEC  ") + libelle)
    if not condition:
        print("\n--- derniers messages du bot :")
        for d in DETAILS[-14:]:
            print(f"[{d['methode']} {d['id']}] {d['texte'][:400]} {d['boutons'][:14]}")
        if store.ERREURS.exists():
            print("--- journal d'erreurs :\n" + "\n".join(store.ERREURS.read_text().splitlines()[-6:]))
        raise SystemExit(1)


def les_reels():
    return store.lire("plan", {})["reels"]


def reel(ident):
    return next(r for r in les_reels() if r["id"] == ident)


def etat():
    return store.lire("etat", {})


def tableau_affiche():
    return [d for d in DETAILS if "les vidéos sont plus haut" in d["texte"]][-1]


def geste(quand, *clics):
    """Des appuis sur le tableau, puis un passage. Renvoie les messages envoyés."""
    for c in clics:
        tab(c)
    return passage(quand)


def dix_reels(jour):
    """Les vrais réglages du créateur, et un bot déjà installé dont le plan du jour vient d'arriver."""
    regler(reels_par_jour=10, creneaux=["08:00", "09:30", "11:00", "12:30", "14:00", "15:30", "17:00", "18:30", "20:00", "21:30"],
           essais_seulement=True, publier_a_la_validation=True, essai_confirme=True)
    LIMITE_ESSAIS[0] = 1000
    passage(f"{jour} 05:30")
    clic("comptes_ok")
    passage(f"{jour} 06:20")
    return passage(f"{jour} 06:58")


__all__ = [n for n in dir() if not n.startswith("__")]
