"""Tendances : repérer les phrases qui reviennent sur plusieurs Reels.

Sources (toutes officielles, aucun robot sur l'app ou le site Instagram) :
- les captures d'écran que le créateur envoie au bot Telegram depuis son propre fil Instagram
  (c'est l'algorithme qui les lui montre : la meilleure source de tendances) ;
- les Reels qui sur-performent chez les comptes surveillés (Business Discovery).

Chaque phrase lue est rangée dans un « format » (même blague, même modèle de phrase). Un format vu sur au moins
3 Reels de comptes différents en 10 jours est une tendance confirmée : le plan du jour l'utilise en priorité.
Les comptes de taille moyenne repérés sur les captures sont ajoutés seuls à la veille (jamais les très gros).
"""
import io

from PIL import Image

from . import llm, store, temps
from .meta import MetaErreur
from .telegram import e

FENETRE_JOURS = 10       # au-delà, un signal est oublié
SEUIL = 3                # nombre de Reels différents pour parler de tendance
ABONNES_MIN, ABONNES_MAX = 1_000, 100_000    # comptes ajoutés seuls à la veille : ni minuscules, ni stars


def _pool(app) -> dict:
    pool = store.lire("tendances", {"signaux": [], "formats": {}})
    limite = temps.jour_iso(app.maintenant - temps.timedelta(days=FENETRE_JOURS))
    pool["signaux"] = [s for s in pool["signaux"] if s["date"] >= limite]
    vivants = {s["format"] for s in pool["signaux"]}
    pool["formats"] = {k: v for k, v in pool["formats"].items() if k in vivants}
    return pool


def _sources(pool: dict, cle: str) -> set:
    """Reels distincts pour un format : un compte compte une fois ; sans compte connu, chaque capture compte."""
    return {s.get("compte") or f"capture-{i}" for i, s in enumerate(pool["signaux"]) if s["format"] == cle}


def classement(app) -> dict:
    """Formats confirmés (>= SEUIL Reels différents) et naissants (2), du plus vu au moins vu."""
    pool = _pool(app)
    lignes = []
    for cle, fmt in pool["formats"].items():
        n = len(_sources(pool, cle))
        if n < 2:
            continue
        exemples = [s["phrase"] for s in pool["signaux"] if s["format"] == cle and s.get("phrase")][-4:]
        dernier = max(s["date"] for s in pool["signaux"] if s["format"] == cle)
        lignes.append({"format": fmt["nom"], "modele": fmt.get("modele", ""), "vu_sur": n, "dernier": dernier,
                       "exemples": exemples})
    lignes.sort(key=lambda l: (l["vu_sur"], l["dernier"]), reverse=True)
    return {"confirmees": [l for l in lignes if l["vu_sur"] >= SEUIL][:8],
            "naissantes": [l for l in lignes if l["vu_sur"] < SEUIL][:8]}


def _ranger(app, pool: dict, lus: list[dict], source: str) -> list[tuple[dict, int]]:
    """Ajoute des phrases lues au pool, rangées par format. Renvoie (signal, nb de Reels du format)."""
    faits = []
    for lu in lus:
        if not lu.get("phrase"):
            continue
        cle = lu.get("format_existant") or ""
        if cle not in pool["formats"]:
            base = "".join(c for c in lu.get("nouveau_format", "").lower() if c.isalnum() or c == " ")
            cle = "-".join(base.split())[:40] or f"format-{len(pool['formats']) + 1}"
            pool["formats"].setdefault(cle, {"nom": lu.get("nouveau_format") or lu["phrase"][:40],
                                             "modele": lu.get("modele", "")})
        signal = {"date": app.jour, "source": source, "format": cle, "phrase": lu["phrase"][:160],
                  "compte": (lu.get("compte") or "").lstrip("@").lower(), "pays": lu.get("pays", "")}
        avant = len(_sources(pool, cle))
        pool["signaux"].append(signal)
        apres = len(_sources(pool, cle))
        faits.append((signal, apres))
        if avant < SEUIL <= apres:
            pool.setdefault("nouvelles", []).append(cle)          # vient de devenir une tendance
    store.ecrire("tendances", pool)
    return faits


def _formats_connus(pool: dict) -> list[dict]:
    return [{"id": k, "nom": v["nom"], "modele": v.get("modele", "")} for k, v in pool["formats"].items()]


def reagir(app) -> None:
    """Une phrase vient de passer le seuil : annonce, et Reel prêt sur cette tendance au prochain créneau libre."""
    from . import planner
    pool = store.lire("tendances", {"signaux": [], "formats": {}})
    nouvelles, pool["nouvelles"] = pool.get("nouvelles", []), []
    store.ecrire("tendances", pool)
    for cle in dict.fromkeys(nouvelles):
        fmt = pool["formats"].get(cle)
        if not fmt:
            continue
        exemples = [s["phrase"] for s in pool["signaux"] if s["format"] == cle][-3:]
        tendance = {"format": fmt["nom"], "modele": fmt.get("modele", ""), "exemples": exemples}
        plan = app.plan()
        libres = [r for r in plan.get("reels", []) if plan.get("date") == app.jour and r["statut"] == "propose"
                  and temps.a_heure(app.maintenant, r["creneau"]) > app.maintenant + temps.timedelta(minutes=40)]
        texte = (f"🔥 <b>Nouvelle tendance</b> : {e(fmt['nom'])}, vue sur {SEUIL} Reels différents.\n"
                 + "\n".join(f"• « {e(x)} »" for x in exemples))
        if libres:
            app.tg.message(texte + f"\n\nJe prépare tout de suite un Reel dessus : il remplace le {planner.titre(libres[0])}, "
                                   "encore en attente.")
            planner.regenerer(app, plan, libres[0], impose=tendance)
        else:
            app.tg.message(texte + "\n\nPas de créneau libre aujourd'hui : elle passe en priorité dans le prochain "
                                   "plan (ou /refaire pour un nouveau tour).")


def depuis_veille(app, fiches: list[dict]) -> None:
    """Range les phrases des Reels qui sur-performent chez les comptes surveillés."""
    pool = _pool(app)
    # celles d'un passage où Claude était absent attendent leur tour ici : chaque phrase compte pour repérer une tendance
    textes = pool.pop("a_ranger", []) + [{"phrase": f["phrase_ecran"], "compte": f["compte"], "pays": f["pays"]}
                                         for f in fiches if f.get("phrase_ecran")]
    if not textes:
        return
    try:
        lus = llm.ranger_phrases([{"numero": i, **t} for i, t in enumerate(textes, start=1)], _formats_connus(pool))
    except llm.LLMErreur as err:
        store.erreur("rangement des phrases repérées", err)
        store.ecrire("tendances", {**pool, "a_ranger": textes[-60:] if err.passagere else []})
        return
    _ranger(app, pool, lus, "veille")
    reagir(app)


def _telecharger(app, file_id: str) -> bytes:
    brut = app.tg.telecharger(file_id)
    tampon = io.BytesIO()
    image = Image.open(io.BytesIO(brut)).convert("RGB")
    image.thumbnail((1080, 1920))
    image.save(tampon, "JPEG", quality=82)
    return tampon.getvalue()


def depuis_message(app, message: dict) -> None:
    """Capture(s) d'écran ou phrase envoyée par le créateur : lecture, rangement, réponse immédiate."""
    images, texte = [], (message.get("caption") or message.get("text") or "").strip()
    if message.get("photo"):
        images.append(_telecharger(app, message["photo"][-1]["file_id"]))
    elif (message.get("document") or {}).get("mime_type", "").startswith("image/"):
        images.append(_telecharger(app, message["document"]["file_id"]))
    if not images and not texte:
        return
    if not images and ("instagram.com/" in texte or texte.startswith("http")):
        app.tg.message("🔗 Je ne peux pas ouvrir les liens Instagram (seule l'API officielle est autorisée). "
                       "Envoie-moi plutôt une <b>capture d'écran</b> du Reel, ou écris-moi la phrase.")
        return
    pool = _pool(app)
    lus = llm.lire_capture(images, texte, _formats_connus(pool))
    if not lus or not any(l.get("phrase") for l in lus):
        app.tg.message("🤔 Je n'ai pas trouvé de phrase sur cette capture. Envoie un Reel où le texte est bien visible.")
        return
    lignes = []
    for signal, nb in _ranger(app, pool, lus, "capture"):
        fmt = pool["formats"][signal["format"]]["nom"]
        if nb >= SEUIL:
            etat = f"🔥 <b>tendance confirmée</b> : vue sur {nb} Reels différents, prioritaire dans les prochains plans"
        elif nb == 2:
            etat = "📈 vue 2 fois : encore une et c'est une tendance"
        else:
            etat = "🆕 nouveau format, noté"
        lignes.append(f"« {e(signal['phrase'])} »\nFormat : {e(fmt)}\n{etat}")
        if signal["compte"]:
            lignes.append(_suivre(app, signal["compte"], signal.get("pays") or "fr"))
    app.tg.message("📥 <b>Capture reçue</b>\n" + "\n\n".join(l for l in lignes if l), silencieux=True)
    reagir(app)


def _suivre(app, nom: str, pays: str, forcer: bool = False) -> str:
    """Ajoute à la veille un compte de taille moyenne repéré sur une capture (vérifié par l'API)."""
    from . import veille
    liste = veille.comptes()
    pays = "us" if pays.lower() in ("us", "en", "uk", "gb") else "fr"
    siens = list(dict.fromkeys([*liste.get("siens", []), nom]))      # venu du créateur : jamais retiré d'office
    if nom in liste["fr"] or nom in liste["us"]:
        store.ecrire("comptes", {**liste, "siens": siens})
        return ""
    try:
        app.compte()
        bd = app.meta.decouverte(nom, 8)
    except MetaErreur as err:
        if err.jeton_invalide:
            raise
        return f"(@{e(nom)} : compte introuvable ou pas en compte pro public, non suivi)"
    abonnes = bd.get("followers_count") or 0
    if not forcer and not ABONNES_MIN <= abonnes <= ABONNES_MAX:
        return f"(@{e(nom)} · {abonnes:,} abonnés : hors cible, non suivi)".replace(",", " ")
    liste[pays].append(nom)
    liste["valides"] = True
    liste["siens"] = siens
    store.ecrire("comptes", liste)
    return f"👀 @{e(nom)} ({abonnes:,} abonnés) ajouté à la veille {pays.upper()}".replace(",", " ")


def resume_telegram(app) -> str:
    """Bloc du récap quotidien."""
    c = classement(app)
    if not c["confirmees"] and not c["naissantes"]:
        return ("<b>Tendances</b> · rien de confirmé pour l'instant. Envoie-moi des captures des Reels qui "
                "tournent dans ton fil : dès qu'une phrase revient 3 fois, je la travaille.")
    v = ["<b>Tendances</b>"]
    for l in c["confirmees"][:4]:
        v.append(f"🔥 {e(l['format'])} · vue {l['vu_sur']} fois · ex. « {e(l['exemples'][-1])} »")
    for l in c["naissantes"][:3]:
        v.append(f"📈 {e(l['format'])} · vue 2 fois")
    return "\n".join(v)
