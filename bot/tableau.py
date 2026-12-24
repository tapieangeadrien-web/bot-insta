"""Tableau du jour : un seul message qui sonne, pour choisir tous ses Reels d'un coup.

Les aperçus arrivent en silence ; le tableau les résume, avec un bouton par numéro. Le créateur coche ceux qui lui
plaisent, puis les publie : tout de suite, ou étalés dans la journée. Il peut aussi laisser le bot choisir.

Pilote automatique (« /pilote ») : chaque jour, le bot publie seul ses meilleurs Reels, toujours en réels d'essai.
Éteint par défaut : seul le créateur peut l'allumer, avec le bouton.
"""
import hashlib

from . import recherche, store, temps
from .telegram import e

ECART = 90          # minutes entre deux Reels étalés (sortis tous ensemble, ils se volent des vues)
ETOILES = 3


# ------------------------------------------------------------------ choix du bot
def meilleurs(reels: list[dict], nb: int = ETOILES) -> list[dict]:
    """Les Reels en attente les mieux notés par le jury (ceux qui ont déjà leur étoile d'abord)."""
    return sorted((r for r in reels if r["statut"] == "propose"),
                  key=lambda r: (not r.get("etoile"), -r.get("note", 0)))[:max(0, nb)]


def piloter(app, plan: dict, nouveaux: list[dict]) -> None:
    """Pilote automatique : valide les meilleurs Reels du jour et les répartit sur la journée, le meilleur vers 18-20 h."""
    nb = app.cfg.get("pilote", 0)
    if not nb or app.etat["mode"] != "validation":
        return
    deja = sum(r.get("choix") == "pilote" and r["statut"] in ("valide", "en_cours", "publie") for r in plan["reels"])
    elus, heures = meilleurs(nouveaux, nb - deja), sorted(r["creneau"] for r in nouveaux)
    places = [heures[int((k + 0.5) * len(heures) / len(elus))] for k in range(len(elus))]
    places.sort(key=lambda h: abs(int(h[:2]) * 60 + int(h[3:]) - 18 * 60))
    for reel, heure in zip(elus, places):
        for autre in plan["reels"]:
            if autre is not reel and autre["creneau"] == heure and autre["statut"] == "propose":
                autre["creneau"] = reel["creneau"]           # les deux Reels échangent leur heure
        reel.update(statut="valide", creneau=heure, choix="pilote")
    plan["reels"].sort(key=lambda r: r["creneau"])


def relever(app, plan: dict, reel: dict) -> str:
    """Le créateur annule un Reel choisi par le pilote : le suivant prend sa place. Renvoie la phrase à lui dire."""
    if reel.get("choix") != "pilote" or not app.cfg.get("pilote") \
            or temps.a_heure(app.maintenant, reel["creneau"]) <= app.maintenant:
        return ""
    suivant = meilleurs([r for r in plan["reels"] if not r.get("perso")], 1)
    if not suivant:
        return ""
    suivant[0].update(statut="valide", creneau=reel["creneau"], choix="pilote")
    return f"À sa place, à {reel['creneau']} : « {e(_ligne(suivant[0], 90))} »"


# ------------------------------------------------------------------ le message
def _ligne(reel: dict, longueur: int = 100) -> str:
    texte = " ".join(reel["phrase"].split())
    return texte if len(texte) <= longueur else texte[:longueur - 1].rstrip() + "…"


def _du_jour(app) -> dict | None:
    t = app.etat.get("tableau")
    return t if t and t.get("date") == app.jour else None


def _absent(app) -> bool:
    """Aucun geste du créateur depuis au moins deux jours : on lui propose que le bot s'en occupe."""
    return app.etat.get("dernier_geste", "") <= temps.jour_iso(app.maintenant - temps.timedelta(days=2))


def _contenu(app, plan: dict) -> tuple[str, list]:
    from .planner import numero
    t, par_id = app.etat["tableau"], {r["id"]: r for r in plan["reels"]}
    reels = [(k, par_id[i]) for k, i in enumerate(t["ids"]) if i in par_id]
    attente = [(k, r) for k, r in reels if r["statut"] == "propose"]
    prevus = [r for r in plan["reels"] if r["statut"] == "valide"]
    ailleurs = [r for r in prevus if r["id"] not in t["ids"]]        # validés avant ce tableau (tour précédent, réserve)
    coches = [r for _, r in attente if r["id"] in t["choisis"]]
    lignes = [f"☀️ <b>{e(t['titre'])}</b> <i>(les vidéos sont plus haut)</i>"]
    inspires = sum(str(r.get("source_id", "")).startswith(("web-", "reel-")) for _, r in reels)
    if inspires:                                    # il voit chaque matin que la recherche a vraiment eu lieu
        lignes.append(f"🔎 <i>{inspires} sur {len(reels)} partent d'une phrase qui cartonne ailleurs"
                      f"{recherche.heure(app)} : elle est écrite sous la vidéo.</i>")
    lignes.append("")
    for _, r in reels:
        etat = {"publie": "🚀 publié · ", "valide": f"✅ à {r['creneau']} · ", "en_cours": "🚀 en cours · ",
                "propose": "☑️ " if r in coches else "⭐ " if r.get("etoile") else ""}.get(r["statut"], "❌ ")
        lignes.append(f"<b>{numero(r) or '•'}</b> {etat}{e(_ligne(r))}")
    if ailleurs:
        lignes += ["", "<i>Aussi prévus aujourd'hui :</i>"] + [f"✅ à {r['creneau']} · {e(_ligne(r, 60))}" for r in ailleurs]
    if app.etat["mode"] == "auto":
        return "\n".join(lignes + ["", "🟢 Mode auto : tout part à son heure, sauf ce que tu annules sous une vidéo."]), []
    if not attente and not prevus:
        return "\n".join(lignes + ["", "👌 Tout est décidé pour aujourd'hui."]), []
    boutons = [[((f"✅ {numero(r)}" if r in coches else f"⭐ {numero(r)}" if r.get("etoile") else numero(r)) or "•", f"tb:n:{k}")
                for k, r in attente[d:d + 5]] for d in range(0, len(attente), 5)]
    aide = []
    if attente:
        aide.append("Appuie sur les numéros qui te plaisent, puis sur 🚀. ⭐ = mes préférés.")
    if coches:
        boutons.append([(f"🚀 Publier maintenant ({len(coches)})", "tb:go")])
        if len(coches) > 1:
            boutons.append([("⏱ Étaler : 1 maintenant, puis 1 toutes les 1 h 30", "tb:et")])
            aide.append("⏱ est conseillé : sortis tous ensemble, tes Reels se volent des vues.")
    elif attente:
        elus = meilleurs([r for _, r in attente])
        lesquels = "vas-y" if len(elus) == 1 else f"les {len(elus)} " + ("⭐" if all(r.get("etoile") for r in elus) else "meilleurs")
        boutons.append([(f"🤖 Choisis pour moi : {lesquels}", "tb:auto")])
        boutons.append([("🔄 D'autres idées", "tb:neuf")])
        if not app.cfg.get("pilote") and _absent(app):
            boutons.append([("🛩 Fais-le tout seul chaque jour…", "pi:?")])
    if prevus and not coches:
        boutons.append([("🚀 Sortir tout de suite les prévus", "tb:now"), ("✋ Tout annuler", "tb:stop")])
    if any(r.get("choix") == "pilote" for r in prevus) and app.cfg.get("pilote"):
        aide.append("🛩 Pilote automatique : ceux marqués ✅ partent tout seuls. ❌ sous une vidéo pour en retirer un.")
    return "\n".join(lignes + [""] + aide), boutons


def envoyer(app, plan: dict, reels: list[dict], titre: str) -> None:
    """Envoie le tableau de ces Reels (celui qui sonne) ; l'ancien, même de la veille, renvoie vers le nouveau."""
    if not reels:
        return
    ancien = app.etat.get("tableau") or {}
    app.etat["tableau"] = {"date": app.jour, "titre": titre, "ids": [r["id"] for r in reels], "choisis": []}
    texte, boutons = _contenu(app, plan)
    app.etat["tableau"].update(message_id=app.tg.message(texte, boutons, silencieux=app.etat["mode"] == "auto"),
                               empreinte=_empreinte(texte, boutons))
    app.sauver()
    if ancien.get("message_id"):
        try:
            app.tg.maj_message(ancien["message_id"], "⬇️ <i>Le tableau à jour est plus bas.</i>", [])
        except Exception:
            pass


def _empreinte(texte: str, boutons: list) -> str:
    return hashlib.sha1(repr((texte, boutons)).encode()).hexdigest()[:12]


def rafraichir(app) -> None:
    """Met le tableau à jour après chaque décision (rien n'est envoyé si rien n'a changé)."""
    t = _du_jour(app)
    if not t or not t.get("message_id"):
        return
    texte, boutons = _contenu(app, app.plan())
    empreinte = _empreinte(texte, boutons)
    if t.get("empreinte") == empreinte:
        return
    try:
        app.tg.maj_message(t["message_id"], texte, boutons)
    except Exception:
        return
    t["empreinte"] = empreinte
    app.sauver()


# ------------------------------------------------------------------ boutons
def _heures(app, plan: dict, nb: int, delai: int = 0) -> list[str]:
    """La première dans « delai » minutes (ou après ce qui est déjà prévu), puis une toutes les 1 h 30, avant 22 h 30."""
    prevus = [h for h in (temps.a_heure(app.maintenant, r["creneau"]) for r in plan["reels"] if r["statut"] == "valide")
              if h > app.maintenant]
    debut = max(prevus) + temps.timedelta(minutes=ECART) if prevus else app.maintenant + temps.timedelta(minutes=delai)
    reste = (temps.a_heure(app.maintenant, "22:30") - debut).total_seconds() / 60
    ecart = min(ECART, max(10, reste / (nb - 1))) if nb > 1 else 0
    tard = temps.a_heure(app.maintenant, "23:55")
    return [min(debut + temps.timedelta(minutes=k * ecart), tard).strftime("%H:%M") for k in range(nb)]


def lancer(app, ids: list[str], etale: bool, choix: str, delai: int = 0) -> None:
    """Valide ces Reels et publie tout de suite ce qui doit l'être (le mieux noté d'abord)."""
    from . import planner, publisher
    plan = app.plan()
    reels = sorted((r for r in plan["reels"] if r["id"] in ids and r["statut"] == "propose"), key=lambda r: -r.get("note", 0))
    if not reels:
        return
    maintenant = app.maintenant.strftime("%H:%M")
    for reel, heure in zip(reels, _heures(app, plan, len(reels), delai) if etale else [maintenant] * len(reels)):
        reel.update(statut="valide", creneau=heure, choix=choix)
    plan["reels"].sort(key=lambda r: r["creneau"])
    store.ecrire("plan", plan)
    if _du_jour(app):
        app.etat["tableau"]["choisis"] = []
        app.sauver()
    tout_de_suite = [r for r in reels if r["creneau"] <= maintenant]
    apres = [r for r in reels if r["creneau"] > maintenant]
    app.tg.message("\n".join(
        [f"🚀 Je publie maintenant : « {e(_ligne(r))} »" for r in tout_de_suite]
        + [f"📅 À {r['creneau']} : « {e(_ligne(r))} »" for r in apres]
        + (["", "Tout part en réel d'essai. Tu peux encore changer ou annuler chacun sous sa vidéo."] if apres else [])), silencieux=True)
    for reel in reels:
        planner.rafraichir(app, reel)
    publisher.publier_dus(app)


def clic(app, clic_recu: dict, reste: str) -> list[str]:
    """Un bouton du tableau. Renvoie les tâches longues demandées (« plan » pour d'autres idées)."""
    from . import planner
    action, _, arg = reste.partition(":")
    dire = lambda texte="": app.tg.repondre_clic(clic_recu["id"], texte)
    t, plan = _du_jour(app), app.plan()
    if t is None or plan.get("date") != app.jour or clic_recu.get("message", {}).get("message_id") != t.get("message_id"):
        dire("Ce tableau n'est plus à jour : sers-toi du plus récent, ou envoie /apercus.")
        return []
    par_id = {r["id"]: r for r in plan["reels"]}
    if action == "n":
        ident = t["ids"][int(arg)] if arg.isdigit() and int(arg) < len(t["ids"]) else ""
        if par_id.get(ident, {}).get("statut") != "propose":
            dire("Celui-là est déjà décidé.")
        else:
            t["choisis"] = [i for i in t["choisis"] if i != ident] if ident in t["choisis"] else t["choisis"] + [ident]
            app.sauver()
            dire()
        rafraichir(app)
    elif action in ("go", "et"):
        ids = [i for i in t["choisis"] if par_id.get(i, {}).get("statut") == "propose"]
        dire("C'est parti" if ids else "Appuie d'abord sur un ou plusieurs numéros.")
        lancer(app, ids, action == "et", "lui")
    elif action == "auto":
        elus = [r["id"] for r in meilleurs([par_id[i] for i in t["ids"] if i in par_id])]
        dire("Je m'en occupe" if elus else "Il n'y a plus rien à choisir aujourd'hui.")
        lancer(app, elus, True, "pilote")
    elif action == "neuf":
        dire("Je cherche d'autres idées…")
        app.tg.message("🔁 C'est noté : je prépare d'autres Reels (quelques minutes). Je garde ceux déjà validés ou publiés.",
                       silencieux=True)
        return ["plan"]
    elif action in ("now", "stop"):
        prevus = [r for r in plan["reels"] if r["statut"] == "valide"]
        for r in prevus:
            if action == "now":
                r["creneau"] = app.maintenant.strftime("%H:%M")
            else:
                r["statut"] = "propose"
                r.pop("choix", None)
        store.ecrire("plan", plan)
        dire(("Je les publie maintenant" if action == "now" else "Plus rien ne part tout seul") if prevus else "Rien n'était prévu.")
        for r in prevus:
            planner.rafraichir(app, r)
        if action == "now":
            from . import publisher
            publisher.publier_dus(app)
    else:
        dire("Bouton inconnu")
    return []


# ------------------------------------------------------------------ pilote automatique
def proposer_pilote(app) -> None:
    """Explique le pilote automatique et demande combien de Reels par jour (rien ne change sans un appui)."""
    nb = app.cfg.get("pilote", 0)
    app.tg.message(
        "🛩 <b>Pilote automatique</b>\n"
        + (f"Allumé : je publie mes {nb} préférés chaque jour.\n" if nb else "Éteint : rien ne part sans toi.\n")
        + "\nSi tu l'allumes, chaque matin je choisis les meilleurs Reels du jour et je les publie tout seul, espacés, "
        "<b>uniquement en réels d'essai</b> (tes abonnés ne les voient pas).\n"
        "Tu les vois avant, et ❌ sous une vidéo suffit pour en retirer un : je prends le suivant.\n\nCombien par jour ?",
        [[(f"{'✅ ' if nb == n else ''}{n} par jour", f"pi:{n}") for n in (3, 5, 10)],
         [("Non, je choisis moi-même" if not nb else "🔴 L'éteindre", "pi:0")]])


def regler_pilote(app, nb: int) -> str:
    """Allume (nb Reels par jour) ou éteint (0) le pilote. À l'allumage, il s'occupe aussi de la journée en cours."""
    app.cfg["pilote"] = nb
    app.sauver_cfg()
    if not nb:
        return "🔴 Pilote éteint : plus rien ne part sans ton ✅. (Ce qui est déjà prévu aujourd'hui reste prévu.)"
    if app.etat["mode"] != "validation":
        app.etat["mode"] = "validation"
        app.sauver()
    return (f"🛩 Pilote allumé : chaque jour je publie mes {nb} préférés, espacés, en réels d'essai. "
            "/pilote pour changer ou l'éteindre.")


def piloter_aujourdhui(app) -> None:
    """Juste après l'allumage : choisit parmi les Reels du jour encore en attente, à partir de maintenant."""
    plan = app.plan()
    if plan.get("date") != app.jour:
        return
    deja = sum(r.get("choix") == "pilote" and r["statut"] in ("valide", "en_cours", "publie") for r in plan["reels"])
    elus = meilleurs([r for r in plan["reels"] if not r.get("perso")], app.cfg.get("pilote", 0) - deja)
    lancer(app, [r["id"] for r in elus], True, "pilote", delai=30)       # le temps de les voir et d'en retirer un
