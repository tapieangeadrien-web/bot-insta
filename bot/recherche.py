"""Recherche des tendances du moment, chaque matin avant le plan.

1. Formats : Claude cherche sur le web (articles et rapports de tendances datés, jamais l'appli ou le site
   Instagram) les vidéos « une personne, une seule phrase écrite, une musique » qui marchent en ce moment aux
   États-Unis. Un format sans source datée est jeté. Un format vit 14 jours, puis disparaît.
2. Petits comptes : Claude propose des comptes de moins de 100 000 abonnés trouvés sur le web ; l'API officielle
   vérifie chacun (taille réelle, Reels réels) avant qu'il rejoigne la veille. Les comptes cités dans les légendes
   des Reels qui cartonnent sont vérifiés aussi : la liste grandit toute seule.
"""
import re
from concurrent.futures import ThreadPoolExecutor

from . import llm, store, temps
from .meta import MetaErreur
from .telegram import e

VIE_JOURS = 14
VERIFS_PAR_PASSAGE = 25
COMPTES_MAX = 120
# trouvés sur le web le 22 décembre 2026 ; l'API confirme ou écarte chacun au premier passage
DEPART = {"us": ["dallasc_lifts", "kippingitrealcrossfit", "hotoakmilk.latte", "theorangerunner", "run4prs",
                 "ultrarunningmemes", "bigg_nerds", "30somethingaf"],
          "fr": ["clemquicourt", "mustapha.salmi__", "laflechetarnaise", "b_labourde", "latrentainetmtc"]}


# chaque recherche prend 3 angles différents, à tour de rôle : on ne lit pas toujours les mêmes pages
ANGLES = [
    "récapitulatifs hebdomadaires des tendances Reels et TikTok (Later, NewEngen, Ramdam, Buffer, Hootsuite, Social Media Today)",
    "vie de couple vue par un mec : boyfriend / girlfriend trend, « my girlfriend » text on screen, couple one-liners",
    "mèmes récents avec du texte (Know Your Meme, Daily Dot, Reddit, X) devenus des formats de vidéo à une phrase",
    "humour de trentenaire : late twenties / thirties, adulting, work, money, tired, « in my 30s » reels",
    "salle, course, sportifs du quotidien : gym trend, running trend, fitness humor text on screen",
    "questions au public qui font exploser les commentaires : « be honest », « what's your first impression », comment bait reels",
    "rapports et outils de tendances en temps réel (Virlo, YPulse, Exploding Topics, newsletters de créateurs, TikTok Creative Center)",
    "ce qui marche chez de petits créateurs : « went viral with one sentence », simple reels small account million views",
    "saison et actualité des deux prochaines semaines aux États-Unis : fêtes, météo, rentrée, événements, sorties, avec un format de phrase",
]


def lire() -> dict:
    return store.lire("recherche", {"date": "", "formats": [], "a_verifier": [[n, p] for p in ("us", "fr")
                                                                             for n in DEPART[p]],
                                    "ecartes": {}, "bilan": {}})


def formats(app) -> list[dict]:
    """Formats encore actuels, les plus récents d'abord."""
    limite = temps.jour_iso(app.maintenant - temps.timedelta(days=VIE_JOURS))
    return [f for f in lire()["formats"] if f["vu_le"] >= limite]


def fraiche(app, heures: int = 3) -> bool:
    """La dernière recherche date-t-elle de moins de quelques heures ?"""
    quand = lire().get("quand")
    return bool(quand) and temps.depuis_iso(quand) > app.maintenant - temps.timedelta(hours=heures)


def lancer(app) -> dict:
    r = lire()
    connus = formats(app)
    tour = r.get("tour", 0)
    angles = [ANGLES[(3 * tour + k) % len(ANGLES)] for k in range(3)]
    with ThreadPoolExecutor(4) as equipe:           # trois angles et la recherche de comptes en même temps
        taches = [equipe.submit(llm.chercher_formats, app.jour, [f["nom"] for f in connus], a) for a in angles]
        tache_c = equipe.submit(llm.chercher_comptes, app.jour)
        erreurs, trouves, noms = [], [], []
        for tache in taches:
            try:
                trouves += tache.result()
            except llm.LLMErreur as err:
                erreurs.append(err)
                store.erreur("recherche de formats", err)
        try:
            noms = tache_c.result()
        except llm.LLMErreur as err:
            store.erreur("recherche de comptes", err)
    deja = {f["nom"].lower() for f in connus}
    gardes = []
    for f in trouves:
        if not f["une_phrase_suffit"] or f.get("phase") == "finie" or not f["source"].startswith("http") or f["nom"].lower() in deja:
            continue
        deja.add(f["nom"].lower())
        cle = re.sub(r"[^a-z0-9]+", "-", f["nom"].lower()).strip("-")[:40]
        gardes.append({**f, "id": f"web-{cle}", "vu_le": app.jour})
    if erreurs and not trouves:                     # tout a échoué : rien n'est noté comme fait, on réessaiera
        proposer([(c["nom"], c["pays"]) for c in noms])
        raise erreurs[0]
    r.update(date=app.jour, quand=app.maintenant.isoformat(timespec="minutes"), tour=tour + 1, formats=(gardes + connus)[:60])
    r["bilan"] = {"formats_trouves": len(trouves), "formats_gardes": len(gardes), "comptes_proposes": len(noms)}
    store.ecrire("recherche", r)
    proposer([(c["nom"], c["pays"]) for c in noms])
    verifier(app)
    return lire()


# il a une copine : les comptes de célibataires donneraient des idées hors sujet
COMPTE_HORS_SUJET = re.compile(r"single|celib|dating|tinder|divorc", re.IGNORECASE)


def proposer(paires: list[tuple[str, str]]) -> None:
    """Met des comptes en attente de vérification (jamais ceux déjà suivis, en attente ou écartés)."""
    from . import veille
    r, liste = lire(), veille.comptes()
    connus = {n for n, _ in r["a_verifier"]} | set(r["ecartes"]) | set(liste["fr"]) | set(liste["us"])
    for nom, pays in paires:
        nom = nom.strip().lstrip("@").lower().rstrip(".")
        if re.fullmatch(r"[a-z0-9._]{2,30}", nom) and nom not in connus and not COMPTE_HORS_SUJET.search(nom):
            r["a_verifier"].append([nom, "fr" if pays.lower() == "fr" else "us"])
            connus.add(nom)
    r["a_verifier"] = r["a_verifier"][-300:]
    store.ecrire("recherche", r)


def verifier(app) -> int:
    """L'API officielle confirme la taille et l'activité de chaque compte proposé. Renvoie le nombre d'ajouts."""
    from . import veille
    r = lire()
    if not r["a_verifier"]:
        store.ecrire("recherche", r)
        return 0
    app.compte()
    liste, ajouts = veille.comptes(), 0
    lot, r["a_verifier"] = r["a_verifier"][:VERIFS_PAR_PASSAGE], r["a_verifier"][VERIFS_PAR_PASSAGE:]
    for nom, pays in lot:
        try:
            bd = app.meta.decouverte(nom, 8)
        except MetaErreur as err:
            if err.jeton_invalide:
                raise
            r["ecartes"][nom] = "introuvable ou pas en compte pro"
            continue
        abonnes, reels = bd.get("followers_count") or 0, veille._reels(bd["medias"])
        if not app.cfg["veille_abonnes_min"] <= abonnes < app.cfg["veille_abonnes_max"]:
            r["ecartes"][nom] = f"{abonnes} abonnés"
        elif len(reels) < 3:
            r["ecartes"][nom] = "presque pas de Reels"
        else:
            liste[pays].append(nom)
            ajouts += 1
    liste["valides"] = True
    for pays in ("fr", "us"):
        liste[pays] = liste[pays][-COMPTES_MAX:]
    store.ecrire("comptes", liste)
    r["ecartes"] = dict(list(r["ecartes"].items())[-600:])
    r["bilan"].update(comptes_verifies=len(lot), comptes_ajoutes=ajouts, comptes_suivis=len(liste["fr"]) + len(liste["us"]))
    store.ecrire("recherche", r)
    return ajouts


def resume_telegram(app) -> str:
    lignes = []
    for f in formats(app)[:8]:
        lignes.append(f"🇺🇸 <b>{e(f['nom'])}</b> · « {e(f['exemple_us'][:110])} »\n"
                      f"<i>{e(f['date_source'][:60])}</i> · {e(f['source'].split(' ')[0].rstrip(';'))}")
    reels = store.lire("inspirations", {"reels": []})["reels"]
    if reels:
        lignes.append("<b>Petits comptes, grosses vues</b>")
        for x in reels[:6]:
            lignes.append(f"🔥 @{e(x['compte'])} · {x['vues']:,} vues pour {x['abonnes']:,} abonnés\n".replace(",", " ")
                          + f"« {e(x['phrase'][:110])} »" + (f"\n{e(x['lien'])}" if x.get("lien") else ""))
    if not lignes:
        return "<b>Tendances</b> · pas encore de recherche faite. /veille pour la lancer (3 à 5 minutes)."
    return "🔎 <b>Tendances du moment</b>\n\n" + "\n\n".join(lignes)
