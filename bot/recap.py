"""Récap de 9 h, court : hier en chiffres, une tendance, les alertes, et ce qui attend une décision."""
from statistics import mean

from . import llm, store, tableau, temps, tendances
from .meta import MetaErreur
from .telegram import e


def envoyer(app) -> None:
    app.compte()
    hier = temps.jour_iso(app.maintenant - temps.timedelta(days=1))
    lignes = store.csv_lire()
    blocs, alertes = [], []

    # --- Hier
    reels = []
    for l in (x for x in lignes if x["date"] == hier and x.get("media_id")):
        try:
            reels.append({**l, **app.meta.insights(l["media_id"])})
        except MetaErreur as err:
            if err.jeton_invalide:
                raise
    if reels:
        reels.sort(key=lambda r: r["vues"], reverse=True)
        total, moyenne = sum(r["vues"] for r in reels), round(mean(r["vues"] for r in reels))
        texte = [f"<b>Hier</b> · {len(reels)} Reel{'s' if len(reels) > 1 else ''} · {total:,} vues".replace(",", " ")]
        for r in reels[:5]:
            phrase = " ".join(r["phrase"].split())
            texte.append(f"• {r['vues']:,} vues · {r['partages']} partages · ".replace(",", " ")
                         + f"« {e(phrase if len(phrase) <= 90 else phrase[:89] + '…')} »")
        if len(reels) >= 3:
            try:
                texte.append("💡 " + e(llm.redaction(
                    "En UNE phrase de 25 mots au plus : ce qui distingue le meilleur Reel d'hier du moins bon, utile pour la suite.",
                    {"meilleur": _resume(reels[0]), "pire": _resume(reels[-1])})))
            except llm.LLMErreur as err:
                store.erreur("conseil du récap", err)
        blocs.append("\n".join(texte))
        avant = [store.nombre(l["h24_vues"]) for l in lignes
                 if l["date"] < hier and store.nombre(l.get("h24_vues")) > 0][-35:]
        if len(avant) >= 10 and moyenne < 0.5 * mean(avant):
            alertes.append(f"Chute des vues : {moyenne} en moyenne hier contre {round(mean(avant))} d'habitude.")
    else:
        blocs.append("<b>Hier</b> · aucun Reel publié.")
    plan = app.plan()
    if plan.get("date") == hier:
        rates = [r for r in plan["reels"] if r["statut"] in ("echec", "saute")]
        if rates:
            alertes.append(f"{len(rates)} créneau(x) raté(s) hier : " + ", ".join(r["creneau"] for r in rates))

    if tendances.classement(app)["confirmees"]:
        blocs.append(tendances.resume_telegram(app))

    # --- Aujourd'hui : rien n'a encore été décidé → le tableau est renvoyé juste en dessous, sans remonter le chercher
    reels = plan.get("reels", []) if plan.get("date") == app.jour else []
    attente = [r for r in reels if r["statut"] == "propose" and not r.get("perso")]
    a_decider = bool(attente) and not any(r["statut"] in ("valide", "publie", "en_cours") for r in reels)
    if app.etat["mode"] == "pause":
        blocs.append("⏸ Je suis en pause : /validation pour reprendre.")
    elif reels and not a_decider:
        sortis, prevus = (sum(r["statut"] == x for r in reels) for x in ("publie", "valide"))
        blocs.append(f"<b>Aujourd'hui</b> · {sortis} publié{'s' if sortis > 1 else ''}, {prevus} prévu{'s' if prevus > 1 else ''}, "
                     f"{len(attente)} en attente.")
    if alertes:
        blocs.append("⚠️ <b>Alertes</b>\n" + "\n".join("• " + e(a) for a in alertes))
    app.tg.message("☕ <b>Récap du jour</b>\n\n" + "\n\n".join(blocs), silencieux=a_decider)
    if a_decider and app.etat["mode"] == "validation":
        tableau.envoyer(app, plan, attente, f"{len(attente)} Reels attendent ton choix" if len(attente) > 1
                        else "Un Reel attend ton choix")


def _resume(r: dict) -> dict:
    return {k: r.get(k) for k in ("heure", "phrase", "structure", "inspiration", "son", "clip", "essai", "vues",
                                  "portee", "likes", "partages", "enregistrements", "tps_moyen_s")}
