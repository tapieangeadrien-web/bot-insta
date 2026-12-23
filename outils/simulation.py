"""Test de non-régression : rejoue plusieurs journées du bot avec de faux Telegram / Meta / Claude.

Aucun appel réseau, aucun secret, rien n'est publié. À lancer après toute modification du code :
    .venv/bin/python outils/simulation.py
"""
import itertools
import os
import random
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
for cle in ("TELEGRAM_BOT_TOKEN", "META_ACCESS_TOKEN", "META_APP_ID", "META_APP_SECRET"):
    os.environ[cle] = "x"
os.environ["TELEGRAM_CHAT_ID"] = "42"
os.environ.pop("GITHUB_ACTIONS", None)

import bot.app as mod_app  # noqa: E402
import bot.learn as learn  # noqa: E402
from bot import config, jobs, llm, meta, planner, publisher, recherche, render, store, telegram, temps, tendances, variete, veille  # noqa: E402
from bot.sources import clips as mod_clips  # noqa: E402

# ------------------------------------------------------------------ bac à sable
tmp = Path(tempfile.mkdtemp(prefix="simulation_"))
os.environ["BOT_PRESET"] = "ultrafast"       # la qualité d'image n'est pas l'objet de ce test
store.ERREURS = tmp / "logs" / "erreurs.csv"
store.ETAT, store.CSV, config.FICHIER = tmp / "state", tmp / "logs" / "reels.csv", tmp / "config.json"
planner.SORTIES, mod_clips.RACINE, learn.JOURNAL = tmp / "sorties", tmp, tmp / "JOURNAL.md"
learn.JOURNAL.write_text("| semaine |\n")
(tmp / "clips").mkdir()
for i in range(7):
    subprocess.run([render.ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    f"testsrc2=size=640x360:rate=30:duration=14", "-f", "lavfi", "-i", "sine=frequency=440:duration=14",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    str(tmp / "clips" / f"clip{i}.mp4")], check=True)


def regler(**valeurs):
    cfg = config.charger()
    cfg.update(valeurs)
    config.sauver(cfg)


regler(ecoute_min=0)
# comptes de test pour la veille (le vrai bot démarre sans liste : elle se remplit avec les captures)
veille.CANDIDATS = {"fr": ["lenasituations", "paulmirabel", "swanperisse"], "us": ["loewhaley", "alixearle"]}
tendances._telecharger = lambda app, file_id: b"capture"

# ------------------------------------------------------------------ faux Telegram
ENVOIS, FILE, compteur = [], [], [100]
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


def clic(data):
    compteur[0] += 1
    FILE.append({"update_id": compteur[0], "callback_query": {"id": "c", "from": {"id": 42}, "data": data,
                                                              "message": {"message_id": 1}}})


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
        return {"message_id": FauxTelegram.numero, "video": {"file_id": f"F{FauxTelegram.numero}"}}


mod_app.Telegram = FauxTelegram

# ------------------------------------------------------------------ faux Meta
PUBLIES, SUR_INSTAGRAM = [], []
CONTENEURS_SORTIS = set()
SANS_PAGE = [False]         # Instagram pas encore relié à une Page Facebook


class FauxMeta(meta.Meta):
    def _appel(self, methode, chemin, params=None, delai=60, auth=True):
        p = params or {}
        champs = str(p.get("fields", ""))
        if chemin == "/me/accounts" and SANS_PAGE[0]:
            return {"data": []}
        if chemin == "/me/accounts":
            return {"data": [{"name": "Page", "instagram_business_account": {"id": "IG1", "username": "moncompte"}}]}
        if chemin == "/ig_audio":
            return {"audio": [{"audio_id": "A1", "title": "Son 1", "display_artist": "Artiste", "duration_in_ms": 30000},
                              {"audio_id": "A2", "title": "Son 2", "display_artist": "B", "duration_in_ms": 20000}]}
        if chemin.endswith("/content_publishing_limit"):
            return {"data": [{"quota_usage": len(PUBLIES), "config": {"quota_total": 50}}]}
        if chemin.endswith("/media") and methode == "POST":
            options = "audio_configuration" in p or "trial_params" in p
            # comme le vrai Meta : en envoi direct, essai et musique sont acceptés puis IGNORÉS en silence
            ignore = "upload_type" in p and options
            if "trial_params" in p and sum(x["essai"] for x in PUBLIES) >= 2:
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
            "clips": [f"clip{(i + 3) % 7}.mp4"], "effet": "envoyer", "ambiance": "ironique", "audio_id": "A1" if i % 2 else "inconnu", "legende": "Dis-moi que c'est toi 😅 #humour #pov",
            "hashtags": ["humour", "#relatable", "vie quotidienne"]} for i in range(nb)]}
    if schema is llm.SCHEMA_VEILLE:
        return {"monte_us": ["format A"], "monte_fr": ["format B"], "essouffle": ["format C"],
                "a_adapter": [{"structure": "X", "origine": "US", "pourquoi": "y", "exemple_fr": "exemple"}]}
    if schema is llm.SCHEMA_HEBDO:
        return {"bilan": "bilan", "consignes": ["plus de POV"], "clips_a_privilegier": ["clip1.mp4"],
                "clips_a_reposer": ["absent.mp4"], "creneaux": ["08:10", "12:00", "14:00", "18:00", "21:00"],
                "cadence_proposee": 6}
    if schema is llm.SCHEMA_CLIPS:
        return {"clips": [{"numero": i + 1, "description": f"clip numéro {i}"} for i in range(len(images))]}
    if schema is llm.SCHEMA_FORMATS:
        assert web, "la recherche de formats doit utiliser le web"
        base = {"modele_us": "People who ___", "exemple_us": "People who run", "mecanisme": "autodérision",
                "date_source": "déc. 2026"}
        return {"formats": [{**base, "nom": f"Format {x}", "une_phrase_suffit": x != "playback",
                             "source": "https://exemple.com" if x != "sans source" else "vu quelque part"}
                            for x in ("un", "deux", "trois", "playback", "sans source")]}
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
        return {"notes": [{"numero": n, "note": (n * 7) % 10, "pourquoi": "test"} for n in range(1, nb + 1)]}
    if schema is llm.SCHEMA_PORTRAIT:
        return {"ton": "ironique et tendre", "sujets_qui_marchent": ["le lundi"], "sujets_a_eviter": ["le sport"],
                "structures_gagnantes": ["moi quand"], "phrases_reperes": ["Moi le lundi"],
                "style_des_legendes": "courtes, une question",
                "style_visuel": "texte blanc centré"}
    if schema is llm.SCHEMA_VISAGES:
        return {"visages": [{"numero": i + 1, "haut": 20, "bas": 40} for i in range(len(images))]}
    return "Texte d'analyse."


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
        raise SystemExit(1)


print("Jour 1 — démarrage et mode validation")
SANS_PAGE[0] = True
messages = passage("2026-12-01 05:30")
verifier(any("en ligne" in m for m in messages) and not any("Comptes à surveiller" in m for m in messages)
         and store.lire("etat", {})["a_faire"] == ["comptes", "audit"],
         "Instagram pas encore relié : bienvenue envoyée, comptes et audit restent à faire")
SANS_PAGE[0] = False
messages = passage("2026-12-01 06:30")
verifier(store.lire("etat", {})["a_faire"] == [], "une fois le compte relié : étapes de démarrage rattrapées")
verifier(len(store.lire("preferences", {}).get("meilleures_phrases", [])) > 0,
         "étude du compte : phrases de ses Reels lues et classées par vues")
verifier(store.lire("preferences", {}).get("portrait", {}).get("ton") == "ironique et tendre"
         and any("direction artistique" in m for m in messages), "audit : portrait du compte mémorisé et annoncé")
verifier(sum("Audit de" in m for m in messages) == 1 and any("Comptes à surveiller" in m for m in messages),
         "bienvenue, comptes proposés, un seul audit")
clic("comptes_ok")
passage("2026-12-01 06:58")
plan = store.lire("plan", {})
ids = [r["id"] for r in plan["reels"]]
verifier(len(ids) == 5 and len({r["clip"] for r in plan["reels"]}) == 5, "plan de 5 Reels, 5 clips différents")
verifier(all(len(r["phrase"].split()) <= 12 for r in plan["reels"]), "phrases de 12 mots maximum")
verifier(len({r["legende"] for r in plan["reels"]}) == 5, "légendes toutes différentes")
verifier(sum(r["essai"] for r in plan["reels"]) == 3, "3 réels d'essai et 2 normaux")
MA_LEGENDE = "Ma légende à moi, écrite à la main 💪"
reponse(MA_LEGENDE, plan["reels"][3]["tg_message_id"])
clic(f"ok:{ids[0]}"), clic(f"no:{ids[1]}"), clic(f"re:{ids[2]}"), clic(f"ok:{ids[3]}")
messages = passage("2026-12-01 07:28")
reel4 = store.lire("plan", {})["reels"][3]
verifier(reel4["legende"] == MA_LEGENDE and reel4.get("legende_perso")
         and any("Légende enregistrée" in m for m in messages)
         and not any("Capture reçue" in m for m in messages), "réponse à un aperçu : devient la légende du Reel")
clic(f"rs:{ids[1]}:pd"), clic(f"ok:{ids[2]}")
commande("/apercus")
messages = passage("2026-12-01 07:40")
reste = [r for r in store.lire("plan", {})["reels"] if r["statut"] in ("propose", "valide")]
verifier(any("Reels du jour encore à venir" in m for m in messages)
         and sum("Renvoyé plus bas" in m for m in messages) == len(reste) > 0,
         "/apercus : les Reels encore à venir sont renvoyés, les anciens aperçus signalés")
messages = passage("2026-12-01 07:58")
verifier(statuts()["08:00"] == "publie" and len(PUBLIES) == 1, "08:00 publié dès le passage de 07:58")
verifier(PUBLIES[0]["essai"] and any("Vérification, une seule fois" in m for m in messages),
         "1er réel d'essai : sorti en vrai essai (par adresse web), confirmation demandée au créateur")
app_test = jobs.App()
verifier(publisher.essai_bloque(app_test, {"essai": True}) and not publisher.essai_bloque(app_test, {"essai": False}),
         "tant que le créateur n'a pas confirmé, aucun autre réel d'essai ne part")
clic("ec:oui")
passage("2026-12-01 08:58")
passage("2026-12-01 13:58")
verifier(statuts()["11:30"] == "refuse" and statuts()["14:00"] == "publie", "refus respecté, version régénérée publiée")
verifier(store.lire("preferences", {})["refus"][0]["motif"] == "pas drôle", "motif du refus mémorisé")

print("Publication : jamais de doublon")
TG_EN_PANNE[0] = True
passage("2026-12-01 17:58")
TG_EN_PANNE[0] = False
verifier(statuts()["18:00"] == "publie" and len(PUBLIES) == 3, "Telegram en panne : publié quand même, et noté comme publié")
passage("2026-12-01 18:28")
verifier(len(PUBLIES) == 3, "passage suivant : rien n'est renvoyé")
plan = store.lire("plan", {})
plan["reels"][4]["statut"] = "valide"
store.ecrire("plan", plan)
SUR_INSTAGRAM.append({"id": "DEJA", "caption": plan["reels"][4]["legende"],
                      "timestamp": "2026-12-01T19:50:00+0000"})
passage("2026-12-01 20:58")
verifier(statuts()["21:00"] == "publie" and len(PUBLIES) == 3, "Reel déjà présent sur Instagram : pas de second envoi")
verifier(len(store.csv_lire()) == 4, "4 lignes dans le journal des Reels")
verifier([x["essai"] for x in PUBLIES] == [True, True, False] and store.lire("etat", {})["capacites"]["essai_confirme"] is True,
         "les réels d'essai sortent en vrai essai, jamais par envoi direct ; confirmation enregistrée")

verifier(any(x["legende"] == MA_LEGENDE for x in PUBLIES), "la légende écrite à la main est publiée telle quelle")
verifier(not any("#" in x["legende"] for x in PUBLIES), "aucun hashtag dans les légendes publiées")

print("Jour 2 — mode auto, limite d'essais, interruption")
SUR_INSTAGRAM.clear()
commande("/auto")
passage("2026-12-02 06:58")
plan = store.lire("plan", {})
passage("2026-12-02 07:58")
verifier(statuts()["08:00"] == "publie", "mode auto : part sans validation")
verifier(PUBLIES[-1]["essai"] is False and any("réel d'essai refusé" in t for _, t in ENVOIS[-3:]),
         "limite d'essais atteinte : bascule en Reel normal, avec explication")
plan = store.lire("plan", {})
sorti = "C9|normal|" + plan["reels"][1]["legende"]
CONTENEURS_SORTIS.add(sorti)
plan["reels"][1].update(statut="en_cours", conteneur={"id": sorti, "essai": False, "son": True})
store.ecrire("plan", plan)
avant = len(PUBLIES)
passage("2026-12-02 11:28")
verifier(statuts()["11:30"] == "publie" and len(PUBLIES) == avant, "coupure APRÈS la publication : Meta confirme, aucun doublon")
plan = store.lire("plan", {})
plan["reels"][2].update(statut="en_cours", conteneur={"id": "C10|normal|repris", "essai": False, "son": True})
store.ecrire("plan", plan)
passage("2026-12-02 11:58")
verifier(statuts()["14:00"] == "publie" and len(PUBLIES) == avant + 1 and PUBLIES[-1]["legende"] == "repris",
         "coupure AVANT la publication : le même conteneur est publié, une seule fois")
messages = passage("2026-12-02 20:58")
verifier(sum("sauté" in m for m in messages) == 1 and statuts()["21:00"] == "publie",
         "créneaux en retard de plus de 2 h sautés, celui de 21 h publié")
verifier(all(l["h24_vues"] == "1000" for l in store.csv_lire() if l["date"] == "2026-12-01"), "relevés à 24 h remplis")

print("Jour 3 — écoute en direct des boutons et clic tardif")
commande("/validation")
regler(ecoute_min=0.05)
jour3 = [f"2026-12-03-{n}" for n in range(1, 6)]
APRES_APERCUS.extend([f"ok:{i}" for i in jour3[:4]] + [f"no:{jour3[4]}"])
passage("2026-12-03 06:58")
verifier(list(statuts().values()) == ["valide"] * 4 + ["refuse"], "boutons pris en compte pendant le passage de 7 h")
regler(ecoute_min=0)
plan = store.lire("plan", {})
plan["reels"][0]["statut"] = "propose"
store.ecrire("plan", plan)
clic(f"ok:{jour3[0]}")
passage("2026-12-03 10:28")
verifier(statuts()["08:00"] == "expire", "validation plus de 2 h après le créneau : refusée proprement")
plan = store.lire("plan", {})
plan["reels"][4]["statut"] = "propose"          # un aperçu encore en attente : il doit être marqué remplacé
store.ecrire("plan", plan)
commande("/refaire")
messages = passage("2026-12-03 10:58")
plan = store.lire("plan", {})
nouveaux = [r for r in plan["reels"] if "-t2-" in r["id"]]
verifier(any("Nouveau tour" in m for m in messages) and any("Remplacé" in m for m in messages)
         and [r["creneau"] for r in nouveaux] == ["21:00"]
         and [r["statut"] for r in plan["reels"] if r["creneau"] in ("11:30", "14:00", "18:00")] == ["valide"] * 3,
         "/refaire : nouveau tour, validés gardés, ancien aperçu marqué remplacé")

print("Tendances — captures envoyées depuis le fil")
sauvegarde = store.lire("comptes", {})
store.ecrire("comptes", {"valides": True, "fr": [], "us": []})
commande("/comptes")
messages = passage("2026-12-03 12:28")
verifier(any("Comment je repère les tendances" in m for m in messages), "sans liste de comptes : le mode d'emploi des captures")
store.ecrire("comptes", sauvegarde)
store.ecrire("tendances", {"signaux": [], "formats": {}})
capture("vu ce matin")
messages = passage("2026-12-03 12:58")
verifier(any("nouveau format" in m for m in messages) and any("ajouté à la veille" in m for m in messages),
         "1re capture : phrase lue, format créé, compte moyen ajouté à la veille")
capture(), capture()
messages = passage("2026-12-03 13:28")
# (entre deux captures, la surveillance du compte ajouté peut déjà apporter un Reel de plus : c'est voulu)
verifier(any("tendance confirmée" in m for m in messages), "même phrase sur 3 Reels différents : tendance confirmée")
verifier(any("Nouvelle tendance" in m and "Je prépare tout de suite un Reel dessus pour 21:00" in m for m in messages)
         and store.lire("plan", {})["reels"][-1]["version"] == 2,
         "tendance confirmée : Reel préparé dessus pour le prochain créneau libre")
c = tendances.classement(jobs.App())
verifier(c["confirmees"] and c["confirmees"][0]["vu_sur"] >= 3, "la tendance est transmise au plan du jour")
commande("/tendances")
messages = passage("2026-12-03 13:58")
verifier(any("🔥" in m and "POV cinq minutes" in m for m in messages), "/tendances affiche la tendance")

commande("/ajouter natoogram")
commande("/ajouter swanperisse")
messages = passage("2026-12-03 14:28")
verifier(any("@natoogram" in m and "ajouté à la veille FR" in m for m in messages)
         and any("@swanperisse" in m and "introuvable" in m for m in messages),
         "/ajouter : compte vérifié par l'API avant d'être suivi")

print("Surveillance continue des comptes repérés")
etat = store.lire("etat", {})
etat["vus_veille"] = []
store.ecrire("etat", etat)
avant = len(store.lire("tendances", {})["signaux"])
passage("2026-12-03 15:28")
verifier(len(store.lire("tendances", {})["signaux"]) > avant, "nouveaux Reels qui sur-performent lus et rangés")
passage("2026-12-03 15:58"), passage("2026-12-03 16:28")          # le roulement a fait le tour de tous les comptes
avant = len(store.lire("tendances", {})["signaux"])
passage("2026-12-03 16:58")
verifier(len(store.lire("tendances", {})["signaux"]) == avant, "un Reel déjà vu n'est pas relu au passage suivant")

print("Jour 4 — uniquement des réels d'essai")
regler(essais_seulement=True)
commande("/auto")
avant = len(PUBLIES)
passage("2026-12-04 06:58")
verifier(all(r["essai"] for r in store.lire("plan", {})["reels"]), "plan : les 5 Reels sont des réels d'essai")
messages = passage("2026-12-04 07:58")
verifier(len(PUBLIES) == avant, "essai refusé par Meta : rien n'est publié en Reel normal")
verifier(statuts()["08:00"] == "echec" and any("sauté" in m and "essais seulement" in m for m in messages),
         "créneau sauté après 2 tentatives, avec la raison")
print("Jour 5 — 10 réels d'essai par jour")
DIX = ["08:00", "09:30", "11:00", "12:30", "14:00", "15:30", "17:00", "18:30", "20:00", "21:30"]
regler(reels_par_jour=10, creneaux=DIX, essais_par_jour=10)
passage("2026-12-05 06:58")
plan = store.lire("plan", {})
verifier([r["creneau"] for r in plan["reels"]] == DIX and all(r["essai"] for r in plan["reels"])
         and len({r["legende"] for r in plan["reels"]}) == 10 and len({r["signature"] for r in plan["reels"]}) == 10,
         "plan de 10 réels d'essai, légendes et montages tous différents")
regler(essais_seulement=False, reels_par_jour=5, creneaux=["08:00", "11:30", "14:00", "18:00", "21:00"], essais_par_jour=3)
commande("/validation")

print("Reprendre les Reels de la veille")
plan = store.lire("plan", {})
plan["date"] = "2026-12-04"
for r in plan["reels"]:
    r["statut"] = "expire"
store.ecrire("plan", plan)
commande("/apercus")
messages = passage("2026-12-05 08:58")
plan = store.lire("plan", {})
verifier(plan["date"] == "2026-12-05" and plan["reels"] and all(r["statut"] == "propose" and "-r" in r["id"] for r in plan["reels"])
         and any("Je reprends" in m for m in messages) and sum("🎬" in m for m in messages) == len(plan["reels"]),
         "/apercus le lendemain : Reels de la veille reprogrammés aujourd'hui et renvoyés")

print("/hier — reprogrammer un Reel d'un jour précédent")
precedent = {"date": "2026-12-04", "reels": [dict(r, statut="expire", id=f"2026-12-04-{i + 1}")
                                             for i, r in enumerate(store.lire("plan", {})["reels"][:2])]}
store.ecrire("plan_precedent", precedent)
commande("/hier")
messages = passage("2026-12-05 09:28")
verifier(any("jamais publiés" in m for m in messages) and sum("Reel du 2026-12-04" in m for m in messages) == 2,
         "/hier : les Reels non publiés de la veille sont renvoyés avec un bouton")
clic("pg:2026-12-04-2")
messages = passage("2026-12-05 09:58")
programmes = [r for r in store.lire("plan", {})["reels"] if "-h" in r["id"]]
verifier(len(programmes) == 1 and programmes[0]["statut"] == "valide"
         and store.lire("plan_precedent", {})["reels"][1]["statut"] == "programme",
         "📅 Programmer : le Reel d'hier prend un créneau d'aujourd'hui, validé")
reponse("Ma légende pour le Reel d'hier", store.lire("plan_precedent", {})["reels"][0]["tg_message_id"])
messages = passage("2026-12-05 10:28")
repris = [r for r in store.lire("plan", {})["reels"] if r.get("origine") == "2026-12-04-1"]
verifier(len(repris) == 1 and repris[0]["legende"] == "Ma légende pour le Reel d'hier" and repris[0]["statut"] == "valide"
         and any("Ta légende est enregistrée" in m for m in messages),
         "réponse à un Reel d'hier : programmé aujourd'hui avec ma légende")

print("Réserve : rien ne se perd d'un jour à l'autre")
reserve_avant = [r["id"] for r in store.lire("plan_precedent", {})["reels"] if r["statut"] in planner.RESERVE]
planner.archiver({"date": "2026-12-05", "reels": [dict(store.lire("plan", {})["reels"][0], id="2026-12-05-x9", statut="expire")]})
reserve = store.lire("plan_precedent", {})["reels"]
verifier(reserve[0]["id"] == "2026-12-05-x9" and all(i in [r["id"] for r in reserve] for i in reserve_avant),
         "un nouveau jour s'ajoute à la réserve sans effacer les Reels d'avant")
clic("pj:2026-12-05-x9")
passage("2026-12-05 10:35")
verifier(store.lire("plan_precedent", {})["reels"][0]["statut"] == "ecarte", "🗑 : un Reel écarté n'est plus proposé")

print("Menu complet de modification")
commande("/validation")
commande("/refaire")
passage("2026-12-05 10:40")
cible = [r for r in store.lire("plan", {})["reels"] if r["statut"] == "propose"][-1]
ident, avant = cible["id"], dict(cible)
lire = lambda: next(r for r in store.lire("plan", {})["reels"] if r["id"] == ident)
clic(f"lg:{ident}"), commande("Ma légende écrite après le bouton 🔥")
messages = passage("2026-12-05 10:41")
verifier(lire()["legende"] == "Ma légende écrite après le bouton 🔥" and lire().get("legende_perso")
         and any("Écris la légende" in m for m in messages), "✏️ Légende : bouton, puis mon texte devient la légende")
clic(f"ph:{ident}"), commande("Moi quand je teste enfin le menu complet")
messages = passage("2026-12-05 10:42")
verifier(lire()["phrase"] == "Moi quand je teste enfin le menu complet" and lire()["version"] == avant["version"] + 1
         and any("la nouvelle version est plus bas" in m for m in messages), "💬 Phrase : nouvelle phrase, nouvel aperçu")
clic(f"ph:{ident}"), commande(" ".join(["mot"] * 40)), commande("Phrase courte et propre")
messages = passage("2026-12-05 10:43")
verifier(lire()["phrase"] == "Phrase courte et propre" and any("Trop long" in m for m in messages),
         "💬 Phrase trop longue : refusée, la suivante est prise")
clic(f"cl:{ident}")
passage("2026-12-05 10:44")
verifier(lire()["clip"] != avant["clip"], "🎞 Clip : une autre vidéo")
clic(f"sn:{ident}")
messages = passage("2026-12-05 10:45")
clic(f"sc:{ident}:0")
passage("2026-12-05 10:46")
menu = store.lire("etat", {})["sons_menu"]["sons"][0]
verifier(any("Quelle musique" in m for m in messages) and lire()["son"]["audio_id"] == menu["audio_id"],
         "🎵 Son : choix parmi les sons tendance")
clic(f"hr:{ident}"), clic(f"hx:{ident}"), commande("22h15")
messages = passage("2026-12-05 10:47")
verifier(lire()["creneau"] == "22:15" and any("Quand publier" in m for m in messages), "🕐 Heure : une autre heure tapée à la main")
commande("Un texte envoyé sans rien demander")
messages = passage("2026-12-05 10:48")
clic("tx:l")
passage("2026-12-05 10:49")
clic(f"tl:{ident}")
passage("2026-12-05 10:50")
verifier(any("J'en fais quoi" in m for m in messages) and lire()["legende"] == "Un texte envoyé sans rien demander",
         "texte libre : le bot demande quoi en faire, puis l'applique au Reel choisi")
clic(f"ok:{ident}"), commande("Légende changée après validation")
passage("2026-12-05 10:51")
clic(f"lg:{ident}"), commande("Légende changée après validation")
passage("2026-12-05 10:52")
verifier(lire()["statut"] == "valide" and lire()["legende"] == "Légende changée après validation",
         "un Reel validé reste modifiable")
avant_pub = len(PUBLIES)
clic(f"hn:{ident}")
passage("2026-12-05 10:53")
verifier(lire()["statut"] == "publie" and len(PUBLIES) == avant_pub + 1
         and PUBLIES[-1]["legende"] == "Légende changée après validation", "🚀 Publier maintenant : part tout de suite avec ma légende")
regler(publier_a_la_validation=True)
autre = [r for r in store.lire("plan", {})["reels"] if r["statut"] == "propose"][0]["id"]
avant_pub = len(PUBLIES)
apercu = next(r for r in store.lire("plan", {})["reels"] if r["id"] == autre)
verifier(any(f"ls:{autre}" == b[1] for rangee in planner.boutons(apercu, "validation") for b in rangee),
         "🚫 Sans légende : bouton directement sous l'aperçu")
FILE.append({"update_id": compteur[0] + 1, "callback_query": {"id": "c", "from": {"id": 42}, "data": f"ls:{autre}",
                                                             "message": {"message_id": apercu["tg_message_id"]}}})
compteur[0] += 1
messages = passage("2026-12-05 10:53")
apercu = next(r for r in store.lire("plan", {})["reels"] if r["id"] == autre)
verifier(apercu.get("sans_legende") and apercu["legende"] == "" and any("aucune légende" in m for m in messages)
         and any(f"lb:{autre}" == b[1] for rangee in planner.boutons(apercu, "validation") for b in rangee),
         "🚫 Sans légende : l'aperçu se met à jour et propose ↩️ Remettre une légende")
clic(f"lb:{autre}")
passage("2026-12-05 10:53")
verifier(next(r for r in store.lire("plan", {})["reels"] if r["id"] == autre)["legende"] != "", "↩️ Remettre une légende")
clic(f"ls:{autre}")
passage("2026-12-05 10:53")
clic(f"ok:{autre}")
passage("2026-12-05 10:53")
verifier(next(r for r in store.lire("plan", {})["reels"] if r["id"] == autre)["statut"] == "publie"
         and len(PUBLIES) == avant_pub + 1 and PUBLIES[-1]["legende"] == "",
         "✅ avec publication immédiate : le Reel part tout de suite, et sans légende")
commande("/legendes")
passage("2026-12-05 10:53")
restants = [r for r in store.lire("plan", {})["reels"] if r["statut"] in ("propose", "valide") and not r.get("legende_perso")]
verifier(config.charger()["sans_legende"] and all(r.get("sans_legende") and r["legende"] == "" for r in restants),
         "/legendes : tous les Reels à venir passent sans légende")
commande("/legendes")
passage("2026-12-05 10:53")
restants = [r for r in store.lire("plan", {})["reels"] if r["statut"] in ("propose", "valide") and not r.get("legende_perso")]
verifier(not config.charger()["sans_legende"] and all(r["legende"] for r in restants), "/legendes à nouveau : les légendes du bot reviennent")
regler(publier_a_la_validation=False)
clic(f"lg:{ident}")
messages = passage("2026-12-05 10:54")
verifier(not any("Écris la légende" in m for m in messages), "Reel déjà publié : plus modifiable")
commande("/annuler")

print("Confirmation d'essai : le bot repose la question tout seul")
etat = store.lire("etat", {})
etat["capacites"]["essai_confirme"], etat["rappel_essai"] = "attente", 0
store.ecrire("etat", etat)
plan = store.lire("plan", {})
bloque = [r for r in plan["reels"] if r["statut"] == "propose"][0]
bloque["statut"], bloque["creneau"], bloque["essai"] = "valide", "10:50", True
store.ecrire("plan", plan)
messages = passage("2026-12-05 10:54")
verifier(any("J'ai besoin d'une réponse pour publier" in m for m in messages)
         and next(r for r in store.lire("plan", {})["reels"] if r["id"] == bloque["id"])["statut"] == "valide",
         "Reel validé en attente : la question est reposée, rien ne part")
messages = passage("2026-12-05 10:55")
verifier(not any("J'ai besoin d'une réponse" in m for m in messages), "pas de rappel répété dans la foulée")
avant_pub = len(PUBLIES)
clic("ec:oui")
passage("2026-12-05 10:56")
verifier(len(PUBLIES) == avant_pub + 1, "réponse ✅ : le Reel qui attendait part tout de suite")

print("Confirmation d'essai donnée dans les réglages")
etat = store.lire("etat", {})
etat["capacites"]["essai_confirme"] = "attente"
store.ecrire("etat", etat)
plan = store.lire("plan", {})
bloque = [r for r in plan["reels"] if r["statut"] == "propose"][0]
bloque["statut"], bloque["creneau"], bloque["essai"] = "valide", "08:10", True      # validé il y a longtemps
store.ecrire("plan", plan)
avant_pub = len(PUBLIES)
regler(essai_confirme=True)
messages = passage("2026-12-05 10:57")
verifier(len(PUBLIES) == avant_pub + 1 and store.lire("etat", {})["capacites"]["essai_confirme"] is True
         and any("C'est confirmé" in m for m in messages) and not any("sauté" in m for m in messages),
         "réglage « essai_confirme » : le blocage est levé, le Reel validé depuis longtemps part quand même")
regler(essai_confirme=False)

print("Garde-fou : le créateur signale un Reel sorti hors essai")
clic("ec:non")
passage("2026-12-05 10:55")
etat = store.lire("etat", {})
verifier(etat["mode"] == "pause" and etat["capacites"]["essai_confirme"] is False, "tout est mis en pause")
etat["capacites"]["essai_confirme"] = True
store.ecrire("etat", etat)
commande("/validation")

print("Mode veilleur — écoute Telegram en direct")
os.environ["BOT_MAINTENANT"] = "2026-12-05 15:40"
debut = len(ENVOIS)
commande("/tendances")
jobs.ecoute(8)
verifier(any("Tendances" in t for _, t in ENVOIS[debut:]), "commande Telegram traitée pendant l'écoute en direct")

print("Recherche des tendances et anti-répétition")
r = store.lire("recherche", {})
verifier([f["nom"] for f in r["formats"]][:3] == ["Format un", "Format deux", "Format trois"] and len(r["formats"]) == 3,
         "formats du web : gardés s'ils ont une source et tiennent en une phrase")
suivis = store.lire("comptes", {})
verifier("petitcompte" in suivis["us"] and "grosse_star" not in suivis["us"] and "grosse_star" in r["ecartes"]
         and "alixearle" in r["ecartes"], "comptes : moins de 100 000 abonnés seulement, vérifiés par l'API")
verifier(store.lire("inspirations", {})["reels"][0]["phrase"] == "POV : t'avais dit 5 minutes",
         "Reels de petits comptes qui ont explosé : phrase lue et mémorisée")
proposees = [p["phrase"] for p in variete.historique()]
verifier(len(proposees) > 20 and len(set(proposees)) == len(proposees)
         and sum(p.startswith("Toujours la même entame") for p in proposees) <= 1,
         "tout ce qui est proposé est mémorisé, une même entame ne revient pas dans la semaine")
plan = store.lire("plan", {})
plan.pop("moteur")
plan["reels"][-1].update(statut="propose", creneau="21:30")
store.ecrire("plan", plan)
messages = passage("2026-12-05 16:58")
plan = store.lire("plan", {})
verifier(plan.get("moteur") == planner.MOTEUR and any("je refais les Reels du jour" in m for m in messages)
         and any("🎬" in m for m in messages), "plan fait par une ancienne version : refait et renvoyé tout seul")
messages = passage("2026-12-05 17:28")
verifier(not any("je refais les Reels" in m for m in messages), "une seule fois")
app = jobs.App()
essai = [{"phrase": x, "source_id": f"s{n}"} for n, x in enumerate(
    ["J'ai 31 ans et mal au dos", "J'ai 30 ans et je ronfle", "Mon chef écrit des mails la nuit",
     "La nuit mon chef écrit encore des mails", "Le micro-ondes juge mes choix"])]
verifier([x["phrase"] for x in variete.choisir(app, essai, 5)] ==
         ["J'ai 31 ans et mal au dos", "Mon chef écrit des mails la nuit", "Le micro-ondes juge mes choix"],
         "même entame, même idée redite ou même thème : écartés")

print("Choix du clip, texte en deux temps, goûts")
verifier(set(store.lire("clips", {})) == {f"clip{i}.mp4" for i in range(7)}, "chaque clip est décrit une fois pour toutes")
r = {"phrase": "Je finis l'année célibataire.\nMais au moins j'ai fait rire mes amis.", "clips_voulus": ["absent.mp4", "clip5.mp4"]}
app.etat["usages"] = {}
planner.habiller(app, r, set())
verifier(r["clip"] == "clip5.mp4" and 5 <= r["recette"]["duree"] <= 9.5, "le clip qui va avec le texte est pris, durée calée sur la lecture")
verifier(render.nettoyer("Un\n\n deux  \ntrois\nquatre 😀") == "Un\ndeux\ntrois quatre", "mise en place et chute sur des lignes séparées")
ctx = planner.contexte(app)
verifier(ctx["choisies"] and ctx["ignorees"] and not set(ctx["ignorees"]) & {c["phrase"] for c in ctx["choisies"]},
         "le bot apprend de ce qui a été choisi et de ce qui a été ignoré")

base = {"candidates": [], "legende": "Et vous ?"}
refus = ["Toujours célibataire en 2026.", "Ce que je laisse en 2026 : mon ex.", "Ma vie amoureuse est en sèche.", "Une bière et au lit.",
         "Maman, arrête de demander une belle-fille au Père Noël."]
verifier(not any(planner._normaliser({**base, "phrase": p}, [], set(), random.Random()) for p in refus)
         and planner._normaliser({**base, "phrase": "Ma copine a validé ma tenue. J'ai tout changé."}, [], set(), random.Random()),
         "il a une copine et ne boit pas : célibat, ex et alcool refusés par le code")

print("Veille : Reel comparé à son propre compte")
def essai_veille(vues, likes, abonnes=50000):
    ici = temps.maintenant()
    medias = [{"id": f"v{vues}{likes}{i}", "caption": "", "like_count": likes if i == 0 else 100, "comments_count": 5,
               "view_count": vues if i == 0 else 4000, "media_product_type": "REELS", "thumbnail_url": "",
               "timestamp": (ici - temps.timedelta(hours=9 + i)).strftime("%Y-%m-%dT%H:%M:%S+0000")} for i in range(6)]
    vrai_app, vrai_lire, vus = app.meta.decouverte, veille._lire_phrases, []
    app.meta.decouverte = lambda nom, n: {"followers_count": abonnes, "medias": medias}
    veille._lire_phrases = lambda fiches: vus.extend(fiches)
    app.etat["vus_veille"] = []
    veille.surveiller(app, lot=1)
    app.meta.decouverte, veille._lire_phrases = vrai_app, vrai_lire
    return vus
bon = essai_veille(20000, 900)
verifier(len(bon) == 1 and bon[0]["x_ordinaire"] == 5.0, "20 000 vues pour un compte qui en fait 4 000 : retenu (5 fois son ordinaire)")
verifier(not essai_veille(20000, 20), "vues sans likes (sans doute achetées) : écarté")
verifier(not essai_veille(9000, 900) and not essai_veille(4200, 300), "trop peu de vues ou journée ordinaire : écarté")

sauve_i, sauve_p = store.lire("inspirations", {}), store.lire("propositions", [])
fiche = {"compte": "a", "pays": "US", "abonnes": 9000, "vues": 90000, "interactions_pct": 5, "x_abonnes": 10, "date": app.jour}
store.ecrire("inspirations", {"reels": [{**fiche, "phrase": "POV: Gmod gym"}, {**fiche, "phrase": "pov: GMOD gym!", "vues": 50000},
                                        {**fiche, "phrase": "The masculine urge"}]})
ids = [r["id"] for r in planner.contexte(app)["reels"]]
verifier(ids == ["reel-pov-gmod-gym", "reel-the-masculine-urge"], "même phrase republiée : une seule source")
store.ecrire("propositions", sauve_p + [{"date": app.jour, "phrase": f"x{i}", "source": "reel-pov-gmod-gym"} for i in range(2)])
verifier([r["id"] for r in planner.contexte(app)["reels"]] == ["reel-the-masculine-urge"], "Reel déjà utilisé deux fois comme source : écarté")
store.ecrire("inspirations", sauve_i)
store.ecrire("propositions", sauve_p)

print("Pannes de la recherche")
installs, present = [], []
vrai_which, vrai_run, vrai_sleep, vrai_env = llm.shutil.which, llm.subprocess.run, llm.time.sleep, os.environ.get("GITHUB_ACTIONS")
def faux_npm(*a, **k):
    installs.append(1)
    vrai_sleep(0.05)
    if len(installs) == 1:                       # la première tentative échoue
        raise subprocess.CalledProcessError(190, "npm", stderr=b"ENOTEMPTY")
    present.append(1)
llm.shutil.which = lambda n: "/x/" + n if n == "npm" or present else None
llm.subprocess.run, llm.time.sleep = faux_npm, lambda s: None
os.environ["GITHUB_ACTIONS"] = "true"
from concurrent.futures import ThreadPoolExecutor
with ThreadPoolExecutor(4) as quatre:
    chemins = list(quatre.map(lambda _: llm._claude(), range(4)))
llm.shutil.which, llm.subprocess.run, llm.time.sleep = vrai_which, vrai_run, vrai_sleep
os.environ.pop("GITHUB_ACTIONS") if vrai_env is None else os.environ.update(GITHUB_ACTIONS=vrai_env)
verifier(chemins == ["/x/claude"] * 4 and len(installs) == 2, "quatre appels en même temps : une seule installation, retentée après un échec")
avant_panne, vraie_recherche = store.lire("recherche", {}), llm.chercher_formats
def en_panne(*a, **k):
    raise llm.LLMErreur("panne")
llm.chercher_formats = en_panne
try:
    recherche.lancer(app)
    rate = False
except llm.LLMErreur:
    rate = True
llm.chercher_formats = vraie_recherche
verifier(rate and store.lire("recherche", {}).get("quand") == avant_panne.get("quand"), "recherche ratée : pas notée comme faite")

print("Dimanche — bilan")
messages = passage("2026-12-06 19:00")
verifier(any("Bilan de la semaine" in m for m in messages) and "2026-S49" in learn.JOURNAL.read_text(),
         "bilan envoyé et ligne ajoutée au journal")
verifier(store.lire("preferences", {})["clips_plus"] == ["clip1.mp4"], "consignes et clips à privilégier mémorisés")

print(f"\nTout est bon ({len(PUBLIES)} publications simulées, {appels[0]} appels à Claude simulés).")
