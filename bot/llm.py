"""Choix créatifs et analyses, faits par Claude via l'abonnement Claude du créateur (pas de clé API payante).

Le bot lance Claude Code en ligne de commande, sans aucun outil : il ne fait que lire la consigne et répondre.
Sur GitHub, il s'identifie avec le secret CLAUDE_CODE_OAUTH_TOKEN (créé une fois avec `claude setup-token`) ;
sur le Mac, il utilise la connexion Claude déjà en place.
"""
import base64
import json
import os
import shutil
import subprocess
import tempfile

from . import config

PAQUET = "@anthropic-ai/claude-code"
SECRET = "CLAUDE_CODE_OAUTH_TOKEN"
EXPIRATION = None          # date ISO de fin de validité de la connexion, relevée à chaque appel


class LLMErreur(RuntimeError):
    pass


SYSTEME = """Tu es le growth manager et la plume d'un compte Instagram francophone humour SPORT & LIFESTYLE (compte pro, ~11 000 abonnés).
Niche : la vie d'un sportif qui ne boit pas d'alcool : salle, course, séances ratées ou réussies, motivation du matin, bouffe saine et écarts, routines, potes, quotidien d'un mec qui s'entraîne. Les tendances et les formats qui marchent dans cette niche sont la priorité.
Format du compte : une courte vidéo (6-12 s) où le créateur est à l'écran + une phrase incrustée + une musique tendance.

Qui parle : le créateur est un HOMME d'une trentaine d'années, et tout est écrit de son point de vue d'homme.
- Quand il parle de lui, les accords sont au masculin (« je suis prêt », « fatigué », « le seul à faire ça »).
- Quand il parle de séduction ou de couple, la personne en face est une femme : « la seule qui craque pour moi », « ma copine », « elle ». Jamais « le seul qui craque pour moi », jamais une phrase qu'une femme dirait d'elle-même.
- Vocabulaire actuel de la salle, celui que les pratiquants emploient vraiment : on dit « PR » (jamais « record » ni « record personnel »), « séance », « leg day », « sèche », « prise de masse », « cheat meal », « rep », « série ». Ces mots de sport sont attendus : ils ne comptent pas comme des abréviations interdites.

Règles pour les phrases à l'écran :
- en français naturel, parlé, comme on l'écrirait à un ami ; 12 mots maximum ; comprise en moins d'une seconde ;
- ton humour / lifestyle, situations du quotidien dans lesquelles on se reconnaît (« c'est trop moi »), qui donnent envie d'envoyer le Reel à quelqu'un ;
- aucun sujet sensible : politique, religion, santé, drames, sexualité explicite, moqueries sur le physique ou l'origine, marques dénigrées ;
- le créateur ne boit JAMAIS d'alcool et fait beaucoup de sport : aucune blague sur l'alcool, l'apéro, les soirées arrosées, la gueule de bois, le vin ou la bière (ni dans la phrase, ni dans la légende) ; le sport, la salle, la course, la bouffe saine ou les écarts de régime sont de bons terrains ;
- pas d'emoji, pas de hashtag, pas de guillemets dans la phrase à l'écran ;
- tu t'inspires des STRUCTURES qui marchent (FR et US), tu ne recopies jamais une phrase française existante ;
- un format américain s'adapte : références culturelles et expressions françaises, jamais de traduction littérale ;
- la phrase doit fonctionner sur n'importe quel plan où le créateur est simplement à l'écran (elle ne décrit pas une action précise de la vidéo).

Tu réponds toujours en français, de façon concrète et chiffrée, sans blabla."""

SCHEMA_PLAN = {
    "type": "object",
    "properties": {"reels": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "candidates": {"type": "array", "items": {"type": "string"},
                           "description": "8 phrases candidates vraiment différentes"},
            "phrase": {"type": "string", "description": "la meilleure des 5, 12 mots maximum"},
            "structure": {"type": "string", "description": "étiquette courte et réutilisable de la structure, ex. « POV : », « moi quand… », « personne : / moi : »"},
            "inspiration": {"type": "string", "enum": ["TENDANCE", "FR", "US", "STATS"]},
            "source": {"type": "string", "description": "en quelques mots : quel format / quel compte / quelle stat a inspiré la phrase"},
            "ambiance": {"type": "string", "description": "ambiance en 2-3 mots (ex. ironique, cosy, énergie)"},
            "audio_id": {"type": "string", "description": "audio_id choisi dans la liste des sons fournie, ou chaîne vide si la liste est vide"},
            "legende": {"type": "string", "description": "UNE seule phrase courte (15 mots max) : drôle, ou qui "
                        "donne envie de répondre en commentaire ; ton humain et naturel, français simple, sans abréviation ni argot (« jpp », « tkt »…) ; ne répète "
                        "pas la phrase à l'écran ; 1 emoji max"},
        },
        "required": ["candidates", "phrase", "structure", "inspiration", "source", "ambiance", "audio_id",
                     "legende"],
        "additionalProperties": False,
    }}},
    "required": ["reels"],
    "additionalProperties": False,
}

SCHEMA_VEILLE = {
    "type": "object",
    "properties": {
        "monte_us": {"type": "array", "items": {"type": "string"}, "description": "formats / structures qui montent aux US"},
        "monte_fr": {"type": "array", "items": {"type": "string"}, "description": "formats / structures qui montent en France"},
        "essouffle": {"type": "array", "items": {"type": "string"}, "description": "ce qui s'essouffle"},
        "a_adapter": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "structure": {"type": "string"},
                "origine": {"type": "string", "enum": ["FR", "US"]},
                "pourquoi": {"type": "string"},
                "exemple_fr": {"type": "string", "description": "exemple original adapté en français, 12 mots max"},
            },
            "required": ["structure", "origine", "pourquoi", "exemple_fr"],
            "additionalProperties": False,
        }, "description": "priorité aux formats US absents en France"},
    },
    "required": ["monte_us", "monte_fr", "essouffle", "a_adapter"],
    "additionalProperties": False,
}

SCHEMA_HEBDO = {
    "type": "object",
    "properties": {
        "bilan": {"type": "string", "description": "bilan chiffré de la semaine pour Telegram, 8 lignes max"},
        "consignes": {"type": "array", "items": {"type": "string"},
                      "description": "règles concrètes pour la semaine suivante : ce qu'on fait plus, ce qu'on coupe"},
        "clips_a_privilegier": {"type": "array", "items": {"type": "string"}},
        "clips_a_reposer": {"type": "array", "items": {"type": "string"}},
        "creneaux": {"type": "array", "items": {"type": "string"},
                     "description": "créneaux HH:MM (heure de Paris), même nombre qu'actuellement"},
        "cadence_proposee": {"type": "integer", "description": "0 si on garde la cadence, sinon 6, 7 ou 8 Reels par jour"},
    },
    "required": ["bilan", "consignes", "clips_a_privilegier", "clips_a_reposer", "creneaux", "cadence_proposee"],
    "additionalProperties": False,
}

SCHEMA_LECTURE = {
    "type": "object",
    "properties": {"textes": {"type": "array", "items": {
        "type": "object",
        "properties": {"numero": {"type": "integer"}, "texte": {"type": "string"}},
        "required": ["numero", "texte"], "additionalProperties": False}}},
    "required": ["textes"],
    "additionalProperties": False,
}


SCHEMA_VISAGES = {
    "type": "object",
    "properties": {"visages": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "numero": {"type": "integer"},
            "haut": {"type": "integer", "description": "haut du front, en % de la hauteur de l'image (0 = bord haut) ; -1 si aucun visage"},
            "bas": {"type": "integer", "description": "bas du menton, en % de la hauteur de l'image ; -1 si aucun visage"},
        },
        "required": ["numero", "haut", "bas"], "additionalProperties": False}}},
    "required": ["visages"],
    "additionalProperties": False,
}


SCHEMA_PORTRAIT = {
    "type": "object",
    "properties": {
        "ton": {"type": "string", "description": "le ton du compte en une phrase (registre, niveau de langue, type d'humour)"},
        "sujets_qui_marchent": {"type": "array", "items": {"type": "string"}},
        "sujets_a_eviter": {"type": "array", "items": {"type": "string"}, "description": "ce qui fait moins de vues sur ce compte"},
        "structures_gagnantes": {"type": "array", "items": {"type": "string"}},
        "phrases_reperes": {"type": "array", "items": {"type": "string"},
                            "description": "les meilleures phrases à l'écran du compte, recopiées telles quelles"},
        "style_des_legendes": {"type": "string", "description": "comment le créateur écrit ses légendes : longueur, "
                               "ton, ponctuation, emoji, questions ou non, avec 2 ou 3 exemples recopiés"},
        "style_visuel": {"type": "string", "description": "la direction artistique du texte et de l'image : place du "
                         "texte, taille, casse, couleur, contour ou fond, emoji, cadrage, lumière, décor"},
    },
    "required": ["ton", "sujets_qui_marchent", "sujets_a_eviter", "structures_gagnantes", "phrases_reperes",
                 "style_des_legendes", "style_visuel"],
    "additionalProperties": False,
}


SCHEMA_SIGNAUX = {
    "type": "object",
    "properties": {"phrases": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "numero": {"type": "integer"},
            "phrase": {"type": "string", "description": "la phrase à l'écran, recopiée telle quelle ; vide si aucune"},
            "compte": {"type": "string", "description": "le @ du créateur s'il est lisible, sinon chaîne vide"},
            "pays": {"type": "string", "enum": ["fr", "us", "autre"]},
            "format_existant": {"type": "string", "description": "id d'un format connu si c'est le même, sinon vide"},
            "nouveau_format": {"type": "string", "description": "si nouveau : nom court du format (3 à 6 mots)"},
            "modele": {"type": "string", "description": "le modèle de phrase avec des trous, ex. « Moi quand [situation] »"},
        },
        "required": ["numero", "phrase", "compte", "pays", "format_existant", "nouveau_format", "modele"],
        "additionalProperties": False}}},
    "required": ["phrases"],
    "additionalProperties": False,
}

CONSIGNE_FORMATS = (
    "Un « format » regroupe les Reels qui reprennent la même blague ou le même modèle de phrase, même si les mots "
    "changent un peu (ex. « POV : t'as dit que tu passais 5 min » et « POV : t'avais dit 5 minutes » = même format ; "
    "deux phrases qui commencent juste par « POV » sans la même idée = formats différents). Une phrase en anglais "
    "peut rejoindre un format français si c'est la même idée. Rattache à un format connu dès que c'est le cas, "
    "sinon crée-en un.")


def _sur_github() -> bool:
    return os.environ.get("GITHUB_ACTIONS") == "true"


def _claude() -> str:
    """Chemin de Claude Code ; sur GitHub, il est installé au premier besoin (pas à chaque passage)."""
    chemin = shutil.which("claude")
    if chemin:
        return chemin
    if _sur_github() and shutil.which("npm"):
        try:
            subprocess.run(["npm", "install", "-g", "--silent", PAQUET], check=True, capture_output=True, timeout=300)
        except (subprocess.SubprocessError, OSError):
            raise LLMErreur("Installation de Claude Code impossible sur GitHub.") from None
        chemin = shutil.which("claude")
    if not chemin:
        raise LLMErreur("Claude Code est introuvable (commande « claude »).")
    return chemin


def _diagnostic(texte: str, statut) -> str:
    bas = (texte or "").lower()
    if statut in (401, 403) or "authenticat" in bas or "oauth" in bas or "/login" in bas or "api key" in bas \
            or "auth token" in bas:
        detail = " ".join((texte or "").split())[:140]
        return (f"Connexion à l'abonnement Claude refusée ({detail}) : refais « claude setup-token » sur le Mac et "
                f"mets à jour le secret {SECRET}, en copiant le jeton d'un seul tenant.")
    if statut == 429 or "limit" in bas or "quota" in bas:
        return "Limite d'utilisation de l'abonnement Claude atteinte : nouvel essai au prochain passage."
    if statut in (500, 502, 503, 529) or "overloaded" in bas:
        return "Claude est momentanément indisponible."
    return "Claude n'a pas pu répondre" + (f" : {texte.strip()[:160]}" if texte and texte.strip() else ".")


def demander(consigne: str, schema: dict | None = None, images: list[bytes] | None = None, effort: str = "medium"):
    """Un appel à Claude. Avec un schéma : renvoie un dict ; sinon : renvoie le texte."""
    global EXPIRATION
    cfg = config.charger()
    if _sur_github() and not os.environ.get(SECRET, "").strip():
        raise LLMErreur(f"Le secret {SECRET} est absent (abonnement Claude, étape 4 du guide).")
    contenu = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                            "data": base64.standard_b64encode(img).decode()}}
               for img in (images or [])]
    contenu.append({"type": "text", "text": consigne})
    message = json.dumps({"type": "user", "message": {"role": "user", "content": contenu}})
    commande = [_claude(), "-p", "--system-prompt", SYSTEME,
                "--tools", "",                       # aucun outil : Claude lit et répond, rien d'autre
                "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence",
                "--model", cfg["modele"], "--effort", effort,
                "--input-format", "stream-json", "--output-format", "stream-json", "--verbose"]
    if cfg.get("modele_secours") and cfg["modele_secours"] != cfg["modele"]:
        commande += ["--fallback-model", cfg["modele_secours"]]
    if schema:
        commande += ["--json-schema", json.dumps(schema)]
    # jamais de clé API dans l'environnement de Claude Code : tout passe par l'abonnement
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    if env.get(SECRET):
        # jeton copié depuis le Terminal : il est souvent coupé sur deux lignes ou entouré d'espaces
        env[SECRET] = "".join(env[SECRET].split())
    with tempfile.TemporaryDirectory() as vide:      # dossier vide : Claude ne voit ni le dépôt ni ses fichiers
        try:
            proc = subprocess.run(commande, input=message + "\n", capture_output=True, text=True,
                                  timeout=420, cwd=vide, env=env)
        except subprocess.TimeoutExpired:
            raise LLMErreur("Claude n'a pas répondu à temps.") from None
        except OSError:
            raise LLMErreur("Claude Code n'a pas pu être lancé.") from None
    final = None
    for ligne in proc.stdout.splitlines():
        try:
            objet = json.loads(ligne)
        except json.JSONDecodeError:
            continue
        if isinstance(objet, dict) and objet.get("type") == "result":
            final = objet
    if final is None:
        raise LLMErreur(_diagnostic(proc.stderr or proc.stdout, None))
    EXPIRATION = final.get("credential_expires_at") or EXPIRATION
    if final.get("is_error") or final.get("subtype") != "success":
        raise LLMErreur(_diagnostic(str(final.get("result") or ""), final.get("api_error_status")))
    if final.get("stop_reason") == "refusal":
        raise LLMErreur("Le modèle a décliné la demande.")
    if final.get("stop_reason") == "max_tokens":
        raise LLMErreur("Réponse du modèle tronquée.")
    if not schema:
        return str(final.get("result") or "").strip()
    sortie = final.get("structured_output")
    if isinstance(sortie, dict):
        return sortie
    try:
        return json.loads(final.get("result") or "")
    except (json.JSONDecodeError, TypeError):
        raise LLMErreur("Réponse du modèle illisible.") from None


def _bloc(titre: str, donnees) -> str:
    if not donnees:
        return ""
    return f"\n\n## {titre}\n{json.dumps(donnees, ensure_ascii=False, indent=1)}"


def plan_reels(nb: int, contexte: dict) -> list[dict]:
    consigne = (
        f"Prépare {nb} Reels pour aujourd'hui, tous différents (structures variées, pas deux fois la même idée).\n"
        "Prends le temps de chercher : pour chacun, écris 8 phrases candidates vraiment différentes, garde la meilleure, donne sa structure, son inspiration "
        "(FR = veille France, US = format américain adapté, STATS = ce qui marche déjà sur le compte), "
        "choisis dans la liste des sons celui qui colle à l'ambiance de la phrase (un son différent par Reel si possible), "
        "puis écris la légende : UNE seule phrase courte, soit drôle (elle prolonge la blague sans la répéter), soit "
        "qui pousse à répondre en commentaire (ex. « Dites-moi que je suis pas le seul », « Team 5 minutes ou team "
        "1 heure ? », « Tag celui qui fait ça »). AUCUN hashtag, nulle part. La légende doit sonner HUMAIN et "
        "naturelle, comme une vraie pensée du créateur, en français correct et simple : AUCUNE abréviation ni argot "
        "d'ado (pas de « jpp », « tkt », « mdr », « ptdr », « jsuis ») ; le vocabulaire de la salle (« PR », "
        "« leg day »…) reste permis, aucune tournure de pub ou d'IA (« Découvrez », "
        "« N'hésitez pas à… », « Qui d'autre ? 👇✨ », tiret long, empilement d'emojis), pas de « tag celui qui » à "
        "chaque fois. De l'autodérision ou une vraie question, pas une punchline forcée.\n"
        "Au moins un tiers des Reels doit venir d'un format US adapté s'il y en a dans la veille."
        + _bloc("TENDANCE IMPOSÉE : le Reel doit reprendre ce format (même modèle de phrase, même idée), avec "
                "une phrase originale qui ne recopie aucun exemple", contexte.get("imposee"))
        + _bloc("TENDANCES vues sur plusieurs Reels différents ces derniers jours. Les « confirmees » sont la "
                "priorité absolue : au moins la moitié des Reels du jour doit reprendre l'une d'elles, avec une "
                "phrase originale sur le même modèle (jamais recopiée). Les « naissantes » peuvent être tentées.",
                contexte.get("tendances"))
        + _bloc("Veille FR/US (formats qui sur-performent)", contexte.get("veille"))
        + _bloc("Portrait du compte : garde ce ton et cette voix, les phrases repères montrent le niveau attendu "
                "(ne les réutilise pas)", contexte.get("portrait"))
        + _bloc("Les phrases à l'écran du créateur qui ont LE PLUS marché sur son compte, avec leur légende et leurs vues : "
                "comprends leur mécanique (sujet, angle, forme) et écris phrases et légendes dans cette veine, sans "
                "jamais les répéter",
                contexte.get("meilleures_phrases"))
        + _bloc("Ses phrases qui ont le MOINS marché : évite ces angles", contexte.get("pires_phrases"))
        + _bloc("Ce qui marche et ne marche pas sur le compte", contexte.get("stats"))
        + _bloc("Consignes issues de l'analyse hebdomadaire", contexte.get("consignes"))
        + _bloc("Phrases REFUSÉES par le créateur (ne propose rien qui y ressemble, respecte les motifs)", contexte.get("refus"))
        + _bloc("Phrases déjà publiées ou prévues (ne pas répéter)", contexte.get("deja"))
        + _bloc("Légendes françaises vues en veille (interdiction de les recopier)", contexte.get("legendes_fr"))
        + _bloc("Sons tendance disponibles (audio_id, titre, artiste)", contexte.get("sons"))
    )
    return demander(consigne, SCHEMA_PLAN, effort="high")["reels"]


SCHEMA_JURY = {
    "type": "object",
    "properties": {"notes": {"type": "array", "items": {
        "type": "object",
        "properties": {"numero": {"type": "integer"}, "note": {"type": "integer", "description": "sur 10"},
                       "pourquoi": {"type": "string", "description": "en 10 mots"}},
        "required": ["numero", "note", "pourquoi"], "additionalProperties": False}}},
    "required": ["notes"],
    "additionalProperties": False,
}


def juger(idees: list[dict], contexte: dict) -> dict[int, int]:
    """Jury : note chaque idée sur 10. Renvoie {numéro: note}."""
    rep = demander(
        "Tu es un jury exigeant de trois personnes qui scrollent Instagram : un étudiant de 20 ans, une trentenaire "
        "active, un coach sportif. Note chaque idée de Reel sur 10 (phrase à l'écran + légende) : est-ce que ça fait "
        "vraiment sourire ? est-ce qu'on se reconnaît tout de suite ? est-ce qu'on l'enverrait à un pote ? est-ce que "
        "ça colle à ce compte (humour sport et lifestyle, jamais d'alcool) et à son ton ? est-ce que ça surfe sur une "
        "tendance ? Pénalise fort les clichés vus mille fois, les blagues forcées et ce qui sonne écrit par une IA. "
        "Sois sévère : un 8 doit être rare."
        + _bloc("Idées (numérotées)", [{"numero": n, "phrase": i["phrase"], "legende": i.get("legende", "")}
                                      for n, i in enumerate(idees, start=1)])
        + _bloc("Portrait du compte", contexte.get("portrait"))
        + _bloc("Phrases du créateur qui ont le plus marché", contexte.get("meilleures_phrases"))
        + _bloc("Tendances", contexte.get("tendances")),
        SCHEMA_JURY, effort="high")
    return {n["numero"]: n["note"] for n in rep["notes"]}


def lire_phrases(images: list[bytes]) -> dict[int, str]:
    """Lit la phrase incrustée sur des captures de Reels (numérotées dans l'ordre des images)."""
    rep = demander(
        f"Voici {len(images)} captures de Reels, numérotées de 1 à {len(images)} dans l'ordre. "
        "Pour chacune, recopie uniquement le texte incrusté sur la vidéo (chaîne vide s'il n'y en a pas).",
        SCHEMA_LECTURE, images=images)
    return {t["numero"]: t["texte"].strip() for t in rep["textes"]}


def reperer_visages(planches: list[bytes]) -> dict[int, tuple[float, float]]:
    """Zone verticale du visage sur chaque planche (3 instants d'un clip côte à côte), en fraction de la hauteur."""
    rep = demander(
        f"Voici {len(planches)} planches, numérotées de 1 à {len(planches)} dans l'ordre. Chaque planche montre trois "
        "instants d'une même vidéo verticale, côte à côte. Pour chaque planche, donne la zone verticale qui contient "
        "le visage de la personne principale sur les trois instants réunis : « haut » = le point le plus haut du front, "
        "« bas » = le point le plus bas du menton, en pourcentage de la hauteur de l'image (0 = tout en haut, "
        "100 = tout en bas). Si aucun visage n'est visible, ou s'il est minuscule (personne filmée de loin), "
        "mets -1 aux deux.", SCHEMA_VISAGES, images=planches)
    zones = {}
    for v in rep["visages"]:
        if 0 <= v["haut"] < v["bas"] <= 100:
            zones[v["numero"]] = (v["haut"] / 100, v["bas"] / 100)
    return zones


def portrait(images: list[bytes], fiches: list[dict], tous: list[dict] | None = None) -> dict:
    """Portrait du compte (ton, sujets, structures, légendes, direction artistique) d'après ses Reels.

    « images » et « fiches » : les Reels montrés en image ; « tous » : tous les Reels étudiés (texte à l'écran,
    légende, chiffres), pour ne rien laisser de côté.
    """
    return demander(
        f"Voici {len(images)} captures de Reels de ce compte, dans l'ordre des fiches « en image » ci-dessous (les plus "
        "vus d'abord, les moins vus à la fin), avec leurs chiffres. Tu as aussi la liste de TOUS ses Reels étudiés : "
        "phrase à l'écran, légende et chiffres. Dresse le portrait du compte : son ton, les sujets et les structures de "
        "phrase qui marchent, ceux qui marchent moins, ses meilleures phrases recopiées telles quelles, sa façon "
        "d'écrire ses légendes, et sa direction artistique (texte et image). Appuie-toi uniquement sur ce que tu vois "
        "et sur les chiffres ; si un point n'est pas visible, dis-le plutôt que d'inventer."
        + _bloc("Fiches en image", fiches) + _bloc("Tous les Reels étudiés", tous or fiches),
        SCHEMA_PORTRAIT, images=images, effort="high")


def lire_capture(images: list[bytes], texte: str, formats: list[dict]) -> list[dict]:
    """Lit une capture d'écran de Reel (ou une phrase tapée) et la range dans un format connu ou nouveau."""
    consigne = ("Le créateur m'envoie ce qu'il a vu dans son fil Instagram. "
                + (f"Voici {len(images)} capture(s) d'écran de Reel : recopie la phrase incrustée sur la vidéo "
                   "(pas la légende, pas les commentaires), le @ du créateur s'il est visible, et la langue. "
                   if images else "Voici une phrase qu'il a vue sur un Reel. ")
                + (f"Son message : « {texte} ». " if texte else "")
                + CONSIGNE_FORMATS + _bloc("Formats connus", formats))
    return demander(consigne, SCHEMA_SIGNAUX, images=images)["phrases"]


def ranger_phrases(phrases: list[dict], formats: list[dict]) -> list[dict]:
    """Range des phrases déjà lues (veille) dans des formats connus ou nouveaux."""
    rep = demander("Range chacune de ces phrases à l'écran de Reels dans un format. Recopie phrase, compte et pays "
                   "tels quels. " + CONSIGNE_FORMATS + _bloc("Phrases", phrases) + _bloc("Formats connus", formats),
                   SCHEMA_SIGNAUX)
    return rep["phrases"]


def analyser_veille(donnees: dict) -> dict:
    return demander(
        "Voici les Reels des dernières 48 h des comptes surveillés (FR et US) avec leurs chiffres, et ceux qui "
        "sur-performent (plus de 2x la moyenne de leur compte). Dégage les structures de phrases qui montent aux US "
        "et en France, ce qui s'essouffle, et les formats à adapter — en priorité les formats US qui cartonnent et "
        "n'existent pas encore en France. Les exemples doivent être originaux et en français naturel."
        + _bloc("Données", donnees), SCHEMA_VEILLE)


def hebdo(donnees: dict) -> dict:
    return demander(
        "Analyse hebdomadaire. À partir du journal des Reels (relevés à 24 h et 72 h), dis ce qui gagne et ce qui perd : "
        "structures, sons, clips, heures, inspiration FR ou US, essai ou normal. Donne des consignes concrètes pour la "
        "semaine suivante, réajuste les créneaux (heure de Paris, à la demi-heure, entre 07:00 et 22:30, même nombre "
        "qu'aujourd'hui, au moins 2 h d'écart jusqu'à 6 Reels par jour et 1 h au-delà) et ne propose d'augmenter la cadence (6 à 8 par jour) que si les vues "
        "moyennes progressent nettement. S'il y a trop peu de données, garde les créneaux actuels et dis-le."
        + _bloc("Données", donnees), SCHEMA_HEBDO)


def redaction(consigne: str, donnees) -> str:
    return demander(consigne + _bloc("Données", donnees) +
                    "\n\nFormat : texte brut pour Telegram, sans Markdown ni balises, court et chiffré.")
