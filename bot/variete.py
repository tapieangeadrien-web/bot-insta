"""Anti-répétition : le bot se souvient de TOUT ce qu'il a proposé, pas seulement de ce qui a été publié.

Trois règles vérifiées par le code (et pas seulement demandées à Claude) :
- pas la même entame (« Green flag… », « J'ai 31 ans… ») deux fois en 7 jours ;
- pas une phrase qui reprend l'essentiel des mots d'une ancienne ;
- pas plus d'une ou deux fois le même thème dans la journée.
"""
import re
import unicodedata

from . import store, temps

VIDES = {"j", "ai", "je", "suis", "c", "est", "un", "une", "le", "la", "les", "l", "d", "de", "du", "des", "mon", "ma",
         "mes", "quand", "tu", "t", "es", "on", "elle", "il", "moi", "qui", "que", "a", "m", "en", "et", "ce", "cette",
         "pas", "plus", "pour", "the", "ton", "ta", "as", "y", "s", "se", "sa", "son", "avec", "dans", "au", "ne", "n"}
THEMES = {          # thème -> (mots repérés, maximum par jour)
    "âge (30 ans)": (r"\b3\d ans|trentaine|vieux|genou", 1),
    "soirée annulée / se coucher tôt": (r"soirée|sortie|sortir|couche|samedi soir|\b2\d ?h", 1),
    "Noël / fêtes": (r"noël|cadeau|réveillon|nouvel an|sapin|avent|résolution|bonne année|père noël", 2),
    "couple / séduction": (r"\belle\b|copine|amour|célib|flag|date\b|crush|\bex\b", 2),
    "sèche / cheat meal / balance": (r"sèche|prise de masse|cheat|calorie|protéine|poulet|balance", 2),
    "PR / séance": (r"\bpr\b|séance|squat|leg day|rack|haltère", 3),
    "montre / course": (r"montre|\bkm\b|courir|couru|footing|marathon|bpm", 1),
    "je suis beau": (r"\bbeau\b|magnifique|admire", 1),
}


def mots(phrase: str) -> list[str]:
    plat = unicodedata.normalize("NFKD", phrase.lower()).encode("ascii", "ignore").decode()
    return re.findall(r"[a-z0-9]+", plat)


def entame(phrase: str) -> str:
    """Les premiers mots, jusqu'à en avoir un qui a du sens (« j ai 31 ans » → « j ai 30 ans »)."""
    m = [("30" if re.fullmatch(r"3\d", x) else x) for x in mots(phrase)]
    n = 2
    while n < min(len(m), 4) and all(x in VIDES or x.isdigit() for x in m[:n]):
        n += 1
    return " ".join(m[:n])


def coeur(phrase: str) -> set[str]:
    return {x for x in mots(phrase) if x not in VIDES and len(x) > 2}


def historique() -> list[dict]:
    return store.lire("propositions", [])


def memoriser(app, reels: list[dict]) -> None:
    connus = historique()
    deja = {p["phrase"] for p in connus}
    connus += [{"date": app.jour, "phrase": r["phrase"], "structure": r.get("structure", ""),
                "source": r.get("source_id", "")} for r in reels if r["phrase"] not in deja]
    store.ecrire("propositions", connus[-800:])


def trop_proche(phrase: str, anciennes: list[str]) -> bool:
    a = coeur(phrase)
    for autre in anciennes:
        b = coeur(autre)
        if a and b and len(a & b) / min(len(a), len(b)) >= 0.6 and len(a & b) >= 2:
            return True
    return False


def entames_recentes(app, jours: int = 7) -> set[str]:
    limite = temps.jour_iso(app.maintenant - temps.timedelta(days=jours))
    return {entame(p["phrase"]) for p in historique() if p["date"] >= limite}


def themes(phrase: str) -> list[str]:
    return [t for t, (motif, _) in THEMES.items() if re.search(motif, phrase.lower())]


def choisir(app, idees: list[dict], nb: int) -> list[dict]:
    """Garde les meilleures idées (déjà classées) en respectant la variété ; ne force jamais une répétition."""
    recentes, anciennes = entames_recentes(app), [p["phrase"] for p in historique()]
    gardees, compte, sources, libres = [], {}, {}, 0
    for idee in idees:
        phrase, source = idee["phrase"], idee.get("source_id", "")
        if entame(phrase) in recentes or trop_proche(phrase, anciennes + [g["phrase"] for g in gardees]):
            continue
        if any(compte.get(t, 0) >= THEMES[t][1] for t in themes(phrase)):
            continue
        if source and sources.get(source, 0) >= 2:
            continue
        if source.startswith("perso-") and sum(n for s, n in sources.items() if s.startswith("perso-")) >= 2:
            continue                                # deux idées par jour au plus tirées de ses anciens succès
        if not source and nb > 1 and libres >= max(1, round(nb * 0.3)):     # 70 % au moins sur une vraie tendance
            continue
        gardees.append(idee)
        recentes.add(entame(phrase))
        for t in themes(phrase):
            compte[t] = compte.get(t, 0) + 1
        sources[source] = sources.get(source, 0) + 1
        libres += not source
        if len(gardees) == nb:
            break
    return gardees
