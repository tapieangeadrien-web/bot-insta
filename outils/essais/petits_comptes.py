"""Les Reels de petits comptes qui explosent : aucun n'est perdu, seuls les vrais succès restent, les bons comptes aussi."""
from collections import Counter

from commun import *  # noqa: F403

LIMITE = llm._diagnostic("You've hit your limit · resets 10pm (UTC)", 429)
absent_pour = [()]                    # schémas pour lesquels Claude ne répond pas (None : pour tout)
repond = llm.demander


def claude(consigne, schema=None, **k):
    if absent_pour[0] is None or any(schema is s for s in absent_pour[0]):
        raise LIMITE
    return repond(consigne, schema, **k)


llm.demander = claude
journal = lambda: store.ERREURS.read_text() if store.ERREURS.exists() else ""
passage("2026-12-16 05:30")

print("Claude absent quand des Reels explosent")
app = jobs.App()
nb_vues, texte_lu = [90000], ["Phrase de %s"]
def decouverte(nom, n):
    ici = temps.maintenant()
    return {"followers_count": 50000, "medias": [
        {"id": f"{nom}-{i}", "caption": "", "like_count": 2000, "comments_count": 20, "view_count": nb_vues[0] if i == 0 else 10000,
         "permalink": f"https://insta/{nom}-{i}", "media_product_type": "REELS", "media_url": "x", "thumbnail_url": f"img-{nom}-{i}",
         "timestamp": (ici - temps.timedelta(hours=5 + i)).strftime("%Y-%m-%dT%H:%M:%S+0000")} for i in range(6)]}
app.meta.decouverte = decouverte
appels_lecture, poison = [], [None]
def lire_reels(images):
    appels_lecture.append(len(images))
    if absent_pour[0] is None:
        raise LIMITE
    if poison[0] in images:
        raise llm.ReponseInutilisable("Le modèle a décliné la demande.")
    return {i: {"texte": texte_lu[0] % img.decode() if "%s" in texte_lu[0] else texte_lu[0], "une_phrase": True} for i, img in enumerate(images, start=1)}
vrais = llm.lire_reels, veille._couverture, veille._extrait
llm.lire_reels = lire_reels
veille._couverture = lambda f: f["_image"].encode()
veille._extrait = lambda i, f: None
comptes = [f"petit{n}" for n in range(30)]


def repartir_de(noms, **etat_):
    store.ecrire("comptes", {"valides": True, "fr": [], "us": noms})
    store.ecrire("inspirations", {"reels": []})
    app.etat.update({"tour_veille": {}, "lus_veille": [], **etat_})
    appels_lecture.clear()


repartir_de(comptes, vus_veille=["petit0-0", "petit1-0"])
absent_pour[0] = None
veille.surveiller(app, lot=30)
lot = store.lire("inspirations", {})["dernier_lot"]
verifier(lot["a_relire"] == 30 and not etat()["lus_veille"] and lot["une_phrase"] == 0, "aucun des 30 Reels n'est noté comme lu")
verifier("resets 10pm" in journal().splitlines()[-1] and "à relire plus tard" in journal().splitlines()[-1], "la raison est dans le journal d'erreurs")
verifier(sorted(appels_lecture) == [6, 12, 12], "Claude absent : le bot n'insiste pas")
absent_pour[0] = ()
veille.surveiller(app, lot=30)
lus = store.lire("inspirations", {})
verifier(len(lus["reels"]) == 30 and len(etat()["lus_veille"]) == 30 and not lus["dernier_lot"]["a_relire"],
         "Claude revenu : les 30 phrases sont lues, rien n'est perdu")
verifier("vus_veille" not in etat() and any(r["compte"] == "petit0" for r in lus["reels"]),
         "ceux qu'une ancienne version avait notés sans les lire sont repris")
appels_lecture.clear()
veille.surveiller(app, lot=30)
verifier(not appels_lecture, "et jamais relus ensuite")
app.etat["lus_veille"] = []
veille.surveiller(app, lot=30)
verifier(not appels_lecture, "un Reel dont on a déjà la phrase n'est pas relu non plus")

print("Une image que Claude refuse")
repartir_de(comptes)
poison[0] = b"img-petit4-0"
veille.surveiller(app, lot=30)
noms = {r["compte"] for r in store.lire("inspirations", {})["reels"]}
verifier(noms == set(comptes) - {"petit4"} and len(appels_lecture) <= 11, "elle est isolée, les 29 autres sont lues")
appels_lecture.clear()
veille.surveiller(app, lot=30)
verifier(not appels_lecture, "et on ne s'acharne pas dessus")
poison[0] = None
repartir_de(comptes[:12])
vraie_lecture = llm.lire_reels
def erreur_inconnue(images):
    raise llm._diagnostic("Something new went wrong", 400)
llm.lire_reels = erreur_inconnue
veille.surveiller(app, lot=12)
llm.lire_reels = vraie_lecture
verifier(not etat()["lus_veille"], "les 12 refusées d'un coup : une panne inconnue, tout sera relu")

print("Réseau coupé pendant le téléchargement des images")
repartir_de(comptes)
def coupure(f):
    raise OSError("réseau")
veille._couverture = coupure
veille.surveiller(app, lot=30)
verifier(not appels_lecture and not etat()["lus_veille"], "rien n'est noté comme lu")
veille._couverture = lambda f: f["_image"].encode()

print("Seulement de vraies réussites, lisibles, de créateurs variés")
repartir_de(comptes[:1])
texte_lu[0] = "एक saying hai"
veille.surveiller(app)
verifier(not store.lire("inspirations", {})["reels"] and len(etat()["lus_veille"]) == 1, "phrase dans un autre alphabet : écartée")
texte_lu[0] = "Vom ẞ — déjà vu… 😂 « ok »"
repartir_de(comptes[:1])
veille.surveiller(app)
verifier(len(store.lire("inspirations", {})["reels"]) == 1, "accents, emoji et guillemets : acceptés")
moyen = lambda facteur: {"phrase": "Me at the gym", "x_ordinaire": facteur}
verifier(veille.valable(moyen(1.4)) and not veille.valable(moyen(0.6)) and veille.valable({"phrase": "Ancienne fiche"}),
         "un Reel moins vu que l'ordinaire de son compte n'est pas une réussite")
fiche = {"pays": "US", "abonnes": 9000, "vues": 90000, "interactions_pct": 5, "x_abonnes": 10, "date": app.jour}
store.ecrire("inspirations", {"reels": [{**fiche, "compte": "star", "phrase": f"Same guy number {n} again"} for n in range(6)]
                              + [{**fiche, "compte": f"c{n}", "phrase": f"Other guy {n} here"} for n in range(5)]})
sauve_p = store.lire("propositions", [])
store.ecrire("propositions", sauve_p + [{"date": app.jour, "phrase": "déjà servie", "source": "reel-same-guy-number-0-again"}])
proposes = planner.contexte(app)["reels"]
verifier(Counter(r["compte"] for r in proposes) == {"star": 2, **{f"c{n}": 1 for n in range(5)}}, "deux phrases par compte au plus")
verifier(not any(r["id"] == "reel-same-guy-number-0-again" for r in proposes) and all(r["id"].startswith("reel-") for r in proposes),
         "les phrases jamais servies passent devant")
store.ecrire("propositions", sauve_p)

print("Tendance vue sur trois Reels, même quand Claude tousse")
store.ecrire("tendances", {"signaux": [], "formats": {}})
def rangees(*noms):
    return [{"phrase_ecran": f"POV {n}", "compte": n, "pays": "US"} for n in noms]
absent_pour[0] = (llm.SCHEMA_SIGNAUX,)
tendances.depuis_veille(app, rangees("a", "b"))
verifier(len(store.lire("tendances", {})["a_ranger"]) == 2 and not store.lire("tendances", {})["signaux"], "les phrases attendent son retour")
absent_pour[0] = ()
vrai_rangement = llm.ranger_phrases
def refuse(*a):
    raise llm.ReponseInutilisable("Le modèle a décliné la demande.")
avant = store.lire("tendances", {})
llm.ranger_phrases = refuse
tendances.depuis_veille(app, rangees("d"))
verifier(not store.lire("tendances", {})["a_ranger"], "un refus ne bloque pas les phrases suivantes")
store.ecrire("tendances", avant)
llm.ranger_phrases = vrai_rangement
tendances.depuis_veille(app, rangees("c"))
pool = store.lire("tendances", {})
verifier(len(pool["signaux"]) == 3 and not pool.get("a_ranger"), "puis elles comptent toutes les trois")
llm.lire_reels, veille._couverture, veille._extrait = vrais

print("Liste de comptes pleine")
recherche.COMPTES_MAX = 6
app = jobs.App()
sauve_r = recherche.lire()
store.ecrire("recherche", {**sauve_r, "a_verifier": [[f"neuf{n}", "us"] for n in range(3)], "ecartes": {n: "x" for p in recherche.DEPART.values() for n in p}})
store.ecrire("comptes", {"valides": True, "fr": [], "us": ["vieux_utile", "vieux1", "a_lui", "vieux2", "vieux3", "recent"], "siens": ["a_lui"]})
store.ecrire("inspirations", {"reels": [{**fiche, "compte": "vieux_utile", "phrase": "Encore utile"}]})
recherche.verifier(app)
c, r = store.lire("comptes", {}), store.lire("recherche", {})
verifier(c["us"] == ["vieux_utile", "a_lui", "recent", "neuf0", "neuf1", "neuf2"],
         "partent les plus anciens sans résultat ; restent les utiles et ceux ajoutés par le créateur")
recherche.proposer([("vieux1", "us")])
verifier(not store.lire("recherche", {})["a_verifier"] and r["ecartes"]["vieux1"] == "suivi sans rien trouver", "un compte parti ne revient pas en boucle")
commande("/retirer neuf1"), commande("/ajouter us recent"), commande("/ajouter us tout_neuf")
passage("2026-12-16 08:28")
recherche.proposer([("neuf1", "us")])
c = store.lire("comptes", {})
verifier("neuf1" not in c["us"] and ["neuf1", "us"] not in store.lire("recherche", {})["a_verifier"], "/retirer : il ne revient jamais tout seul")
verifier(set(c["siens"]) == {"a_lui", "recent", "tout_neuf"}, "/ajouter : protégé, même s'il était déjà suivi")
recherche.COMPTES_MAX = 200
store.ecrire("recherche", {**sauve_r, "a_verifier": [], "ecartes": {}})
store.ecrire("comptes", {"valides": True, "fr": [], "us": []})
recherche.verifier(jobs.App())
c = store.lire("comptes", {})
verifier(set(recherche.DEPART["us"]) <= set(c["us"]), "les comptes de départ perdus en route sont repris")

print("\nTout est bon.")
