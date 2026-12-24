"""La recherche de phrases tendance : ce qui est gardé, ce que le créateur voit, les petits comptes."""
import json
import re
from html.parser import HTMLParser

from commun import *  # noqa: F403

print("Phrases du moment")
recherche.DEPART = TOUS_LES_COMPTES
dix_reels("2026-12-14")
r = store.lire("recherche", {})
ecartes = r["bilan"]["ecartes"]
verifier(ecartes["sans phrase exacte"] == 6 and ecartes["sans source"] == ecartes["dépassée"] == 3
         and ecartes["demande un playback ou un montage"] == 3, "une tendance sans sa phrase exacte, sans source ou dépassée est refusée")
verifier(not any(f["nom"] == "Format bis" for f in r["formats"]), "la même tendance sous un autre nom ne compte qu'une fois")
verifier({f["nom"] for f in r["formats"] if f["phase"] == "intemporelle"} == {"Format ancien", "Format sans date"},
         "phrase ancienne ou sans date : jamais présentée comme « du moment »")
app = jobs.App()
vieux = {"nom": "x", "modele_us": "Define aura", "mecanisme": "", "source": "https://a.fr", "une_phrase_suffit": True, "vu_le": app.jour}
sauve = store.lire("recherche", {})
store.ecrire("recherche", {**sauve, "formats": [
    {**vieux, "exemple_us": "Define aura (texte fixe du format ; la page n'a pas livré de texte complet)"},
    {**vieux, "nom": "y", "modele_us": "Text zoom", "exemple_us": "Aucune phrase d'exemple trouvée ; la source résume le format"},
    {**vieux, "nom": "z", "modele_us": "Leaving ___ in 2026", "exemple_us": "Leaving my old self in 2026"},
    {**vieux, "nom": "w", "modele_us": "Things I'm leaving behind in 2026: ___", "exemple_us": "Things we're leaving behind in 2026"}]})
verifier([f["exemple_us"] for f in recherche.formats(app)] == ["Define aura", "Leaving my old self in 2026"],
         "anciennes notes de recherche : commentaires retirés, explications et doublons écartés")

print("Une phrase jamais servie passe avant les autres")
def beaucoup(nb):
    return [{**vieux, "id": f"web-{n}", "nom": f"n{n}", "modele_us": f"mot{n} autre{n} ___", "exemple_us": f"mot{n} autre{n} fini",
             "phase": "intemporelle" if n >= 20 else "monte"} for n in range(nb)]
sauve_p = store.lire("propositions", [])
store.ecrire("propositions", [{"date": app.jour, "phrase": f"p{n}", "source": f"web-{n}"} for n in range(5)])
store.ecrire("recherche", {**sauve, "formats": beaucoup(30)})
ids = [f["id"] for f in planner.contexte(app)["formats"]]
verifier(len(ids) == 21 and not {f"web-{n}" for n in range(5)} & set(ids) and sum(int(i[4:]) >= 20 for i in ids) == 6,
         "les phrases déjà servies attendent ; les anciennes sont limitées à 6")
store.ecrire("recherche", {**sauve, "formats": beaucoup(8)})
verifier(len(planner.contexte(app)["formats"]) == 8, "peu de phrases : on garde aussi celles déjà servies, jamais à court")
store.ecrire("recherche", sauve)
store.ecrire("propositions", sauve_p)

print("Ce que le créateur voit")
apercus = [d["texte"] for d in DETAILS if d["methode"] == "sendVideo"]
verifier(any(re.search(r'💡 Tendance du moment : « People (un|deux|trois) who run » <i>\(2 millions de vues\)</i> · '
                       r'<a href="https://exemple.com/tendances">voir</a>', t) for t in apercus),
         "sous la vidéo : la phrase d'origine, ses vues et un lien pour vérifier")
nb = sum(r["source_id"].startswith(("web-", "reel-")) for r in les_reels())
verifier(nb and f"🔎 <i>{nb} sur {len(les_reels())} partent d'une phrase qui cartonne ailleurs (recherche de 6 h 20)" in tableau_affiche()["texte"],
         "tableau du matin : combien de Reels viennent d'une tendance, et l'heure de la recherche")
verifier([recherche.chiffres(f) for f in ({"preuve": "2 millions de vues"}, {"preuve": "sans chiffre", "vue_le": "2026-12-10"}, {})]
         == ["2 millions de vues", "relevé du 10/12", ""], "à défaut de chiffres, la date du relevé ; jamais de commentaire")
class Balises(HTMLParser):
    ouvertes = 0
    def handle_starttag(self, *a): self.ouvertes += 1
    def handle_endtag(self, *a): self.ouvertes -= 1
def correcte(texte):
    b = Balises()
    b.feed(texte)
    b.close()
    return len(texte) <= 1000 and b.ouvertes == 0 and texte.count("<") == texte.count(">")
pire = {**les_reels()[0], "phrase": "é & " * 80, "legende": "mot & " * 90, "source_id": "web-x", "etoile": True,
        "son": {"titre": "titre & " * 12, "artiste": "artiste " * 9},
        "modele": {"genre": "Reel de @" + "a" * 60, "texte": "mots & " * 40, "chiffres": "vues " * 40, "lien": "https://x.fr/?a=1&b=" + "z" * 300}}
verifier(correcte(planner.legende_apercu(pire, "validation")) and correcte(planner.legende_apercu({**pire, "modele": None}, "validation")),
         "texte très long : jamais coupé au milieu d'une balise (Telegram refuserait l'aperçu)")
verifier(all(correcte(t) for t in apercus), "tous les aperçus envoyés sont valides")
debut = len(ENVOIS)
commande("/tendances")
passage("2026-12-14 07:28")
verifier(any("Phrases du moment" in t and "Valeurs sûres" in t and "People un who run" in t for _, t in ENVOIS[debut:]),
         "/tendances : les phrases du moment, et à part celles qui ont cartonné avant")

print("Petits comptes")
total = sum(map(len, TOUS_LES_COMPTES.values()))
r = store.lire("recherche", {})
verifier(0 < len(r["a_verifier"]) < total - 50, "les comptes sont vérifiés par petits lots, à chaque passage")
for minute in ("07:58", "08:28", "08:58", "09:28"):
    passage(f"2026-12-14 {minute}")
r, suivis = store.lire("recherche", {}), store.lire("comptes", {})
verifier(not r["a_verifier"] and "cite_en_exemple" in suivis["us"] and len(suivis["us"]) + len(suivis["fr"]) > 80,
         "jusqu'au dernier, y compris les créateurs cités en exemple dans les articles")
verifier(not any(recherche.COMPTE_HORS_SUJET.search(n) for n in suivis["us"] + suivis["fr"]), "aucun compte hors sujet")
demandes = []
vrai_c = llm.chercher_comptes
llm.chercher_comptes = lambda jour, connus, angle: demandes.append((tuple(connus), angle)) or []
recherche.lancer(jobs.App())
verifier(len(demandes) == 2 and len({a for _, a in demandes}) == 2 and "maddy_runs" in demandes[0][0] and "grosse_star" in demandes[0][0],
         "liste assez longue : deux recherches au lieu de quatre, sans rechercher ceux déjà vus")
llm.chercher_comptes = vrai_c

print("La recherche vient d'être améliorée")
r, etat_ = store.lire("recherche", {}), store.lire("etat", {})
r.pop("version")
etat_["fait"]["recherche"] = "2026-12-14"                    # notée comme faite par l'ancienne version
store.ecrire("recherche", r), store.ecrire("etat", etat_)
avant = [x["id"] for x in les_reels()]
messages = passage("2026-12-14 14:28")
verifier(sum("Phrases du moment" in m for m in messages) == 1 and store.lire("recherche", {})["quand"][11:16] == "14:28",
         "nouvelle recherche le jour même, et le créateur reçoit la liste")
verifier([x["id"] for x in les_reels()] == avant and not any("🎬" in m for m in messages), "sans refaire ni renvoyer ses Reels")
verifier(not any("Phrases du moment" in m for m in passage("2026-12-14 14:58")), "une seule fois")

print("Lire la phrase dans la vidéo quand la couverture est muette")
vues_c, vues_v, vrais = [], [], (veille._couverture, veille._extrait, llm.lire_reels)
veille._couverture = lambda f: vues_c.append(f["n"]) or b"couverture"
veille._extrait = lambda i, f: vues_v.append(f["n"]) or b"video"
llm.lire_reels = lambda images: {k: {"texte": "" if img == b"couverture" and k > 1 else "Ma phrase", "une_phrase": img == b"video" or k == 1}
                                 for k, img in enumerate(images, start=1)}
fiches = [{"n": 1, "_image": "i", "_video": "v"}, {"n": 2, "_image": "i", "_video": "v"}, {"n": 3, "_image": "i", "_video": ""}]
veille._lire_phrases(fiches)
veille._couverture, veille._extrait, llm.lire_reels = vrais
verifier(vues_c == [1, 2, 3] and vues_v == [2] and [f["phrase_ecran"] for f in fiches] == ["Ma phrase", "Ma phrase", ""],
         "couverture d'abord, puis une image de la vidéo si Meta la donne")

print("Ce que Claude a le droit d'ouvrir")
commandes = []
def faux_run(cmd, **k):
    commandes.append(cmd)
    return types.SimpleNamespace(stdout=json.dumps({"type": "result", "subtype": "success", "result": "ok"}), stderr="")
vrai_run, vrai_claude = llm.subprocess.run, llm._claude
llm.subprocess.run, llm._claude = faux_run, lambda: "claude"
vrai_demander("cherche", web=True), vrai_demander("écris")
llm.subprocess.run, llm._claude = vrai_run, vrai_claude
avec, sans = commandes
interdits = avec[avec.index("--disallowedTools") + 1:]
verifier(avec[avec.index("--tools") + 1] == "WebSearch,WebFetch" and "WebFetch(domain:www.instagram.com)" in interdits
         and "WebFetch(domain:instagram.com)" in interdits, "recherche : le web, jamais Instagram")
verifier(sans[sans.index("--tools") + 1] == "" and "--allowedTools" not in sans, "partout ailleurs : aucun outil")
print("\nTout est bon.")
