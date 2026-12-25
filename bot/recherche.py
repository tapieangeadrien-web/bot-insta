"""Recherche des tendances du moment, chaque matin avant le plan.

1. Phrases : Claude cherche sur le web et OUVRE les pages (articles et rapports de tendances datés, jamais l'appli ou
   le site Instagram) pour recopier les phrases à l'écran qui marchent en ce moment aux États-Unis. Un format sans
   source ou sans sa phrase exacte est jeté. Il vit 14 jours, puis disparaît.
2. Petits comptes : Claude propose des comptes de moins de 100 000 abonnés trouvés sur le web ; l'API officielle
   vérifie chacun (taille réelle, Reels réels) avant qu'il rejoigne la veille, à raison d'un lot par passage. Les
   comptes cités dans les pages et dans les légendes des Reels qui cartonnent sont vérifiés aussi : la liste grandit
   toute seule.
"""
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from . import llm, store, temps
from .meta import MetaErreur
from .telegram import e

VERSION = 2                 # changer ce numéro relance une recherche au prochain passage
VIE_JOURS = 14
VERIFS_PAR_PASSAGE = 25
COMPTES_MAX = 200           # par pays ; liste pleine : partent d'abord ceux qui n'ont rien donné
COMPTES_VISES = 80          # tant qu'on en suit moins, la recherche de comptes est doublée
ACTUEL_JOURS = 35           # au-delà, une phrase n'est plus « du moment » : elle devient « intemporelle »
# trouvés sur le web les 22 et 24 décembre 2026 ; l'API confirme ou écarte chacun, 25 par passage
DEPART = {"us": """dallasc_lifts kippingitrealcrossfit hotoakmilk.latte theorangerunner run4prs ultrarunningmemes bigg_nerds
                   30somethingaf brock.swole thefitnessidol formerfatguyfitness annieraefit kwametok maybehalfalive
                   thehybridraccoon oliver__payne theclassiiics atxhills heymeganpotter u.blend.it.2 lukis_and_co jazznotis
                   thatcargoshortlife jasondchen melissa_beeler_ dorancomedy allisonhlewis stephsquaredtv nickandamber22
                   itsthecwolf itscouplecomedy ridealongwtiff stubbsygetfit andyslife247 marriedtoyou_ mckenna_westt
                   tesschupinsky magicmilemike jessklinger_ cyresy_10 thatdudejq_ maddy_runs all_run_and_games josh_jogs
                   gabbyhentemann runfastah madeleineringbom twoblokesrunning pineapple.marathon.runner 3am.kebab coach__gt
                   mrbandon xfittbn tomiversal justinehuang_ izzyhillfit thatstheguyfromtiktok corporatebestielaughs
                   christylynncomedy ajit.thatitguy silb0017 masonpyper amber.maarie ok.mrduong leslierobcomedy kcmackfunny
                   skyemacdonaldd devinmcgovern camillewaterscomedy yuliyapugach thedumbrunner thepositivechance adamcomedian
                   dean_gonzal3z kylamariecharles janellemarieandrews noellerhodescomedy funnyhowmarriageworks ladylinecook
                   rositaliftss sparklyglitterymj wongtonsoupy banter.and.bliss daringlydad iribloom22 liftandlaughfitness
                   mimibannon norman_ozi puckwoodtofunny the.good.husband.chronicles""".split(),
          "fr": """clemquicourt mustapha.salmi__ laflechetarnaise b_labourde latrentainetmtc la_triathlete michou_bidoo
                   flexiglasse mguillaumet unseensamy pichetmel un.cycliste.approximatif rich_inshape46 phigomisgo soulier.off
                   marykartel elsaamrtnz valentineb_off vinyaubry juliensthoughts thoomas.barre jules.bhg veuurg
                   clara_the_b_rat jadley_b maiwen_mahe unapprentietsonpatron simplement_carla mamzelle_galy""".split()}


# le relevé du jour est lu à chaque recherche ; deux autres angles tournent, pour ne pas toujours lire les mêmes pages
RELEVE = ("le classement du jour. Ouvre d'abord https://virlo.ai/trends et https://virlo.ai/trending-on-tiktok-this-week (mis à jour "
          "chaque jour, avec le nombre de créateurs qui reprennent chaque phrase), puis la page de chaque format dont le texte peut "
          "s'écrire à l'écran, pour lire ses phrases exactes. Complète avec les pages de tendances de la semaine de Later, "
          "New Engen, SocialBee, Ramdam ou Chatfuel")
ANGLES = [
    "vie de couple vue par un mec : boyfriend / husband / girlfriend trend, « my girlfriend » text on screen, couple one-liners",
    "salle, course, sportifs du quotidien : gym trend, running trend, fitness humor text on screen",
    "mèmes récents dont la phrase est devenue un format de vidéo (Know Your Meme, Daily Dot, Distractify, Reddit)",
    "humour de trentenaire : late twenties / thirties, adulting, money, tired, « in my 30s » reels",
    "vie de bureau : corporate humor, work memes, « circle back », 9 to 5, meetings, text on screen reels",
    "questions au public qui font exploser les commentaires : « be honest », « what's your first impression », « is it just me »",
    "ce qui marche chez de petits créateurs : « went viral with one sentence », simple reels small account million views, on-screen text examples",
    "saison et actualité des deux prochaines semaines aux États-Unis : fêtes, météo, rentrée, événements, sorties, avec la phrase à l'écran",
]
ANGLES_COMPTES = [
    "salle de sport : gym humor creators, fitness comedy influencers, « funny fitness accounts to follow »",
    "couple et vie à deux vus par un mec : husband humor, relatable couple creators, marriage comedy",
    "trentenaires : millennial humor creators, adulting, « in my 30s », tired adults",
    "course à pied et sport du dimanche : running humor, funny runners, marathon creators, crossfit, cyclisme",
    "vie de bureau : corporate humor creators, work comedy, 9 to 5, teachers, nurses",
    "petits créateurs dont un Reel tout simple a explosé : interviews, articles locaux, « small creator viral reel »",
    "créateurs français : humour du quotidien, couple, sport, course à pied, boulot, trentenaires",
    "quotidien : grocery humor, cooking fails, apartment life, dads, « relatable reels » micro influencers",
]


def lire() -> dict:
    return store.lire("recherche", {"date": "", "formats": [], "a_verifier": [[n, p] for p in ("us", "fr")
                                                                             for n in DEPART[p]],
                                    "ecartes": {}, "bilan": {}})


# une ancienne recherche notait parfois une explication à la place de la phrase (« aucun exemple trouvé »…)
SANS_PHRASE = re.compile(r"\b(aucune?|extrait|intitulé|gabarit|trouvée?s?|relevée?s?|décrite?s?)\b", re.IGNORECASE)
VIDES_US = {"a", "an", "the", "i", "m", "you", "your", "my", "me", "to", "of", "in", "is", "it", "s", "and", "for", "on", "re"}


def _phrase(texte: str) -> str:
    """La phrase seule, sans le commentaire que Claude ajoute parfois entre parenthèses à la fin."""
    return re.sub(r"\s*\([^)]{25,}\)?\s*$", "", texte).strip()


def _mots(modele: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", modele.lower())) - VIDES_US


def _meme_format(a: str, b: str) -> bool:
    """« Leaving ___ in 2026 » et « Things I'm leaving behind in 2026 » : la même tendance sous deux noms."""
    ma, mb = _mots(a), _mots(b)
    petit = min(len(ma), len(mb))
    return a.strip().lower() == b.strip().lower() or (petit >= 2 and len(ma & mb) >= 0.75 * petit)


def refus(f: dict, connus: list[dict]) -> str:
    """Pourquoi une tendance trouvée n'est pas gardée (vide : elle l'est)."""
    if not f["source"].startswith("http"):
        return "sans source"
    phrase = _phrase(f["exemple_us"])
    if not f.get("exacte", True) or len(phrase.split()) < 2 or SANS_PHRASE.search(phrase):
        return "sans phrase exacte"
    if f.get("phase") == "finie":
        return "dépassée"
    if not f["une_phrase_suffit"]:
        return "demande un playback ou un montage"
    if any(f["nom"].lower() == c["nom"].lower() or _meme_format(f["modele_us"], c["modele_us"]) for c in connus):
        return "déjà connue"
    return ""


def formats(app) -> list[dict]:
    """Phrases encore actuelles, les plus récentes d'abord ; jamais deux fois la même, jamais sans sa phrase exacte."""
    limite, gardes = temps.jour_iso(app.maintenant - temps.timedelta(days=VIE_JOURS)), []
    for f in lire()["formats"]:
        if f["vu_le"] >= limite and not refus(f, gardes):
            gardes.append({**f, "exemple_us": _phrase(f["exemple_us"])})
    return gardes


def periode(app) -> str:
    """Une recherche par jour, et une de plus quand la façon de chercher vient d'être améliorée."""
    return f"{app.jour} v{VERSION}"


def heure(app) -> str:
    """« (recherche de 5 h 56) » si elle date d'aujourd'hui, sinon rien."""
    quand = lire().get("quand", "")
    return f" (recherche de {int(quand[11:13])} h {quand[14:16]})" if quand[:10] == app.jour else ""


def fraiche(app, heures: int = 3) -> bool:
    """La dernière recherche date-t-elle de moins de quelques heures ?"""
    quand = lire().get("quand")
    return bool(quand) and temps.depuis_iso(quand) > app.maintenant - temps.timedelta(hours=heures)


def _du_moment(app, f: dict) -> bool:
    """La page date-t-elle cette phrase des dernières semaines ? Sans date, on ne la présente pas comme une tendance."""
    vue = f.get("vue_le", "")
    return bool(re.fullmatch(r"20\d\d-\d\d-\d\d", vue)) and vue >= temps.jour_iso(app.maintenant - temps.timedelta(days=ACTUEL_JOURS))


def lancer(app) -> dict:
    from . import veille
    r, connus, liste = lire(), formats(app), veille.comptes()
    tour, amelioree = r.get("tour", 0), r.get("version", 1) < VERSION
    angles = [RELEVE] + [ANGLES[(2 * tour + k) % len(ANGLES)] for k in range(2)]
    nb_c = 2 if len(liste["us"]) + len(liste["fr"]) >= COMPTES_VISES else 4
    angles_c = [ANGLES_COMPTES[(nb_c * tour + k) % len(ANGLES_COMPTES)] for k in range(nb_c)]
    deja_lus = [f"{f['nom']} : {f['modele_us']}" for f in connus]
    deja_vus = (liste["us"] + liste["fr"] + [n for n, _ in r["a_verifier"]] + list(r["ecartes"]))[-250:]
    with ThreadPoolExecutor(7) as equipe:           # phrases et comptes en même temps
        taches = [equipe.submit(llm.chercher_formats, app.jour, deja_lus, a) for a in angles]
        taches_c = [equipe.submit(llm.chercher_comptes, app.jour, deja_vus, a) for a in angles_c]
        erreurs, trouves, noms = [], [], []
        for tache in taches:
            try:
                trouves += tache.result()
            except llm.LLMErreur as err:
                erreurs.append(err)
                store.erreur("recherche de formats", err)
        for tache in taches_c:
            try:
                noms += [(c["nom"], c["pays"]) for c in tache.result()]
            except llm.LLMErreur as err:
                store.erreur("recherche de comptes", err)
    gardes, ecartes = [], Counter()
    for f in trouves:
        noms += [(n, "us") for n in f.get("comptes", [])]          # créateurs cités en exemple : vérifiés eux aussi
        raison = refus(f, gardes + connus)
        if raison:
            ecartes[raison] += 1
            continue
        cle = re.sub(r"[^a-z0-9]+", "-", f["nom"].lower()).strip("-")[:40]
        f = {**{k: v for k, v in f.items() if k != "comptes"}, "id": f"web-{cle}", "vu_le": app.jour}
        if not _du_moment(app, f):
            f["phase"] = "intemporelle"
        gardes.append(f)
    if erreurs and not trouves:                     # tout a échoué : rien n'est noté comme fait, on réessaiera
        proposer(noms)
        raise erreurs[0]
    r.update(date=app.jour, quand=app.maintenant.isoformat(timespec="minutes"), tour=tour + 1, version=VERSION,
             formats=(gardes + connus)[:60])
    r["bilan"] = {"formats_trouves": len(trouves), "formats_gardes": len(gardes), "ecartes": dict(ecartes),
                  "comptes_proposes": len(noms)}
    store.ecrire("recherche", r)
    proposer(noms)
    verifier(app)
    if amelioree and tour:                          # une seule fois : il voit de ses yeux ce que la nouvelle recherche trouve
        app.dire(resume_telegram(app) + "\n\nPour des Reels à partir de ces phrases : 🔄 D'autres idées, sur le tableau du jour.",
                 silencieux=True)
    return lire()


# il a une copine et parle en homme sans enfant : célibataires, mères et métiers précis donneraient des idées hors sujet
COMPTE_HORS_SUJET = re.compile(r"single|celib|dating|tinder|divorc|mom(?!ent)|mama|mommy|nurse|infirmi|teacher", re.IGNORECASE)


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


RETIRE = "retiré par le créateur"


def oublier(nom: str) -> None:
    """Un compte retiré par le créateur ne revient jamais tout seul."""
    r = lire()
    r["a_verifier"] = [x for x in r["a_verifier"] if x[0] != nom]
    r["ecartes"][nom] = RETIRE
    store.ecrire("recherche", r)


def _faire_de_la_place(liste: dict, r: dict) -> None:
    """Liste pleine : partent les plus anciens qui n'ont rien donné. Jamais un compte utile, ni ajouté par le créateur."""
    utiles = set(liste.get("siens", [])) | {x["compte"] for x in store.lire("inspirations", {"reels": []})["reels"]}
    for pays in ("fr", "us"):
        trop = max(0, len(liste[pays]) - COMPTES_MAX)
        partis = [n for n in liste[pays] if n not in utiles][:trop]
        liste[pays] = [n for n in liste[pays] if n not in partis]
        r["ecartes"].update({n: "suivi sans rien trouver" for n in partis})


def verifier(app) -> int:
    """L'API officielle confirme la taille et l'activité de chaque compte proposé. Renvoie le nombre d'ajouts."""
    from . import veille
    proposer([(n, p) for p in ("us", "fr") for n in DEPART[p]])      # la liste de départ n'est jamais oubliée en route
    r = lire()
    if not r["a_verifier"]:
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
    _faire_de_la_place(liste, r)
    store.ecrire("comptes", liste)
    r["ecartes"] = {**{n: x for n, x in r["ecartes"].items() if x == RETIRE}, **dict(list(r["ecartes"].items())[-600:])}
    r["bilan"].update(comptes_verifies=r["bilan"].get("comptes_verifies", 0) + len(lot),
                      comptes_ajoutes=r["bilan"].get("comptes_ajoutes", 0) + ajouts, comptes_a_verifier=len(r["a_verifier"]),
                      comptes_suivis=len(liste["fr"]) + len(liste["us"]))
    store.ecrire("recherche", r)
    return ajouts


def lien(f: dict) -> str:
    """L'adresse de la source (parfois suivie d'autres mots ou d'une deuxième adresse)."""
    adresse = f.get("source", "").split(" ")[0].rstrip(";,")
    return adresse.replace('"', "%22") if adresse.startswith("http") else ""


def chiffres(f: dict) -> str:
    """Ce qui montre que la phrase marche : ses chiffres, sinon la date du relevé."""
    if re.search(r"\d", f.get("preuve", "")):
        return f["preuve"]
    vue = f.get("vue_le") or ""
    return f"relevé du {vue[8:10]}/{vue[5:7]}" if re.fullmatch(r"20\d\d-\d\d-\d\d", vue) else ""


def resume_telegram(app) -> str:
    lignes, tous = [], formats(app)
    for titre, lot in (("🇺🇸 Phrases du moment", [f for f in tous if f.get("phase") != "intemporelle"][:8]),
                       ("👌 Valeurs sûres (ont cartonné, moins récentes)", [f for f in tous if f.get("phase") == "intemporelle"][:4])):
        if lot:
            lignes.append(f"<b>{titre}</b>")
        for f in lot:
            preuve = f"<i>{e(chiffres(f)[:80])}</i> · " if chiffres(f) else ""
            lignes.append(f"« {e(f['exemple_us'][:130])} »\n{preuve}<a href=\"{e(lien(f))}\">source</a>")
    from . import veille
    reels = veille.varier([x for x in store.lire("inspirations", {"reels": []})["reels"] if veille.valable(x)])
    if reels:
        lignes.append("<b>Petits comptes, grosses vues</b>")
        for x in reels[:6]:
            lignes.append(f"🔥 @{e(x['compte'])} · {x['vues']:,} vues pour {x['abonnes']:,} abonnés\n".replace(",", " ")
                          + f"« {e(x['phrase'][:110])} »" + (f"\n{e(x['lien'])}" if x.get("lien") else ""))
    if not lignes:
        return "<b>Tendances</b> · pas encore de recherche faite. /veille pour la lancer (3 à 5 minutes)."
    return "🔎 <b>Tendances du moment</b>\n\n" + "\n\n".join(lignes)
