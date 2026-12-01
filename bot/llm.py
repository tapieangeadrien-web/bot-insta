"""Choix créatifs et analyses, via l'API Anthropic (clé lue dans ANTHROPIC_API_KEY)."""
import base64
import json

import anthropic

from . import config


class LLMErreur(RuntimeError):
    pass


SYSTEME = """Tu es le growth manager et la plume d'un compte Instagram francophone humour / lifestyle (~6 000 abonnés, compte pro).
Format du compte : une courte vidéo (6-12 s) où le créateur est à l'écran + une phrase incrustée + une musique tendance.

Règles pour les phrases à l'écran :
- en français naturel, parlé, comme on l'écrirait à un ami ; 12 mots maximum ; comprise en moins d'une seconde ;
- ton humour / lifestyle, situations du quotidien dans lesquelles on se reconnaît (« c'est trop moi »), qui donnent envie d'envoyer le Reel à quelqu'un ;
- aucun sujet sensible : politique, religion, santé, drames, sexualité explicite, moqueries sur le physique ou l'origine, marques dénigrées ;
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
                           "description": "5 phrases candidates différentes"},
            "phrase": {"type": "string", "description": "la meilleure des 5, 12 mots maximum"},
            "structure": {"type": "string", "description": "étiquette courte et réutilisable de la structure, ex. « POV : », « moi quand… », « personne : / moi : »"},
            "inspiration": {"type": "string", "enum": ["FR", "US", "STATS"]},
            "source": {"type": "string", "description": "en quelques mots : quel format / quel compte / quelle stat a inspiré la phrase"},
            "ambiance": {"type": "string", "description": "ambiance en 2-3 mots (ex. ironique, cosy, énergie)"},
            "audio_id": {"type": "string", "description": "audio_id choisi dans la liste des sons fournie, ou chaîne vide si la liste est vide"},
            "legende": {"type": "string", "description": "1 ligne d'accroche pour la légende, emoji autorisés"},
            "hashtags": {"type": "array", "items": {"type": "string"}, "description": "3 à 5 hashtags ciblés, sans le #"},
        },
        "required": ["candidates", "phrase", "structure", "inspiration", "source", "ambiance", "audio_id",
                     "legende", "hashtags"],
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


def demander(consigne: str, schema: dict | None = None, images: list[bytes] | None = None,
             max_tokens: int = 16000):
    """Un appel à Claude. Avec un schéma : renvoie un dict ; sinon : renvoie le texte."""
    cfg = config.charger()
    contenu = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                            "data": base64.standard_b64encode(img).decode()}}
               for img in (images or [])]
    contenu.append({"type": "text", "text": consigne})
    sortie = {"effort": "medium"}
    if schema:
        sortie["format"] = {"type": "json_schema", "schema": schema}
    args = dict(model=cfg["modele"], max_tokens=max_tokens, system=SYSTEME,
                messages=[{"role": "user", "content": contenu}], output_config=sortie)
    client = anthropic.Anthropic()
    try:
        try:
            # repli automatique côté serveur si le modèle décline la demande
            rep = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **args)
        except (anthropic.BadRequestError, TypeError):
            rep = client.messages.create(**args)
    except anthropic.AuthenticationError:
        raise LLMErreur("Clé API Anthropic invalide (secret ANTHROPIC_API_KEY).") from None
    except anthropic.RateLimitError:
        raise LLMErreur("API Anthropic : limite de débit ou crédit épuisé.") from None
    except anthropic.APIStatusError as err:
        raise LLMErreur(f"API Anthropic : erreur {err.status_code}.") from None
    except anthropic.APIConnectionError:
        raise LLMErreur("API Anthropic injoignable.") from None
    if rep.stop_reason == "refusal":
        raise LLMErreur("Le modèle a décliné la demande.")
    if rep.stop_reason == "max_tokens":
        raise LLMErreur("Réponse du modèle tronquée.")
    texte = next((b.text for b in rep.content if b.type == "text"), "")
    if not schema:
        return texte.strip()
    try:
        return json.loads(texte)
    except json.JSONDecodeError:
        raise LLMErreur("Réponse du modèle illisible.") from None


def _bloc(titre: str, donnees) -> str:
    if not donnees:
        return ""
    return f"\n\n## {titre}\n{json.dumps(donnees, ensure_ascii=False, indent=1)}"


def plan_reels(nb: int, contexte: dict) -> list[dict]:
    consigne = (
        f"Prépare {nb} Reels pour aujourd'hui, tous différents (structures variées, pas deux fois la même idée).\n"
        "Pour chacun : écris 5 phrases candidates, garde la meilleure, donne sa structure, son inspiration "
        "(FR = veille France, US = format américain adapté, STATS = ce qui marche déjà sur le compte), "
        "choisis dans la liste des sons celui qui colle à l'ambiance de la phrase (un son différent par Reel si possible), "
        "puis écris la légende (1 ligne d'accroche) et 3 à 5 hashtags ciblés.\n"
        "Au moins un tiers des Reels doit venir d'un format US adapté s'il y en a dans la veille."
        + _bloc("Veille FR/US (formats qui sur-performent)", contexte.get("veille"))
        + _bloc("Ce qui marche et ne marche pas sur le compte", contexte.get("stats"))
        + _bloc("Consignes issues de l'analyse hebdomadaire", contexte.get("consignes"))
        + _bloc("Phrases REFUSÉES par le créateur (ne propose rien qui y ressemble, respecte les motifs)", contexte.get("refus"))
        + _bloc("Phrases déjà publiées ou prévues (ne pas répéter)", contexte.get("deja"))
        + _bloc("Légendes françaises vues en veille (interdiction de les recopier)", contexte.get("legendes_fr"))
        + _bloc("Sons tendance disponibles (audio_id, titre, artiste)", contexte.get("sons"))
    )
    return demander(consigne, SCHEMA_PLAN)["reels"]


def lire_phrases(images: list[bytes]) -> dict[int, str]:
    """Lit la phrase incrustée sur des captures de Reels (numérotées dans l'ordre des images)."""
    rep = demander(
        f"Voici {len(images)} captures de Reels, numérotées de 1 à {len(images)} dans l'ordre. "
        "Pour chacune, recopie uniquement le texte incrusté sur la vidéo (chaîne vide s'il n'y en a pas).",
        SCHEMA_LECTURE, images=images, max_tokens=4000)
    return {t["numero"]: t["texte"].strip() for t in rep["textes"]}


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
        "qu'aujourd'hui, au moins 2 h d'écart) et ne propose d'augmenter la cadence (6 à 8 par jour) que si les vues "
        "moyennes progressent nettement. S'il y a trop peu de données, garde les créneaux actuels et dis-le."
        + _bloc("Données", donnees), SCHEMA_HEBDO)


def redaction(consigne: str, donnees) -> str:
    return demander(consigne + _bloc("Données", donnees) +
                    "\n\nFormat : texte brut pour Telegram, sans Markdown ni balises, court et chiffré.")
