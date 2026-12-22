"""Récap quotidien de 9 h : hier en chiffres, veille FR/US, phrases du jour, alertes utiles."""
from statistics import mean

from . import llm, store, temps, tendances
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
        texte = [f"<b>Hier</b> · {len(reels)} Reels · {total:,} vues · moyenne {moyenne:,}".replace(",", " ")]
        for r in reels:
            texte.append(f"• {r['heure']} · {r['vues']:,} vues · {r['partages']} partages · « {e(r['phrase'])} »".replace(",", " "))
        if len(reels) >= 2:
            try:
                pourquoi = llm.redaction(
                    "En 2 lignes maximum chacune : pourquoi le meilleur Reel d'hier a marché, et pourquoi le pire "
                    "n'a pas marché. Commence par « Meilleur : » puis « Pire : ».",
                    {"meilleur": _resume(reels[0]), "pire": _resume(reels[-1]), "tous": [_resume(r) for r in reels]})
                texte.append(e(pourquoi))
            except llm.LLMErreur:
                pass
        blocs.append("\n".join(texte))
        avant = [store.nombre(l["h24_vues"]) for l in lignes
                 if l["date"] < hier and l.get("h24_vues") not in ("", "-", None)][-35:]
        if len(avant) >= 10 and moyenne < 0.5 * mean(avant):
            alertes.append(f"Chute des vues : {moyenne} en moyenne hier contre {round(mean(avant))} d'habitude.")
    else:
        blocs.append("<b>Hier</b> · aucun Reel publié par le bot.")
    plan = app.plan()
    if plan.get("date") == hier:
        rates = [r for r in plan["reels"] if r["statut"] in ("echec", "saute")]
        if rates:
            alertes.append(f"{len(rates)} créneau(x) raté(s) hier : " + ", ".join(r["creneau"] for r in rates))

    # --- Veille
    analyse = store.lire("veille", {}).get("analyse") or {}
    if analyse:
        v = ["<b>Veille</b>"]
        for titre, cle in (("🇺🇸 Monte", "monte_us"), ("🇫🇷 Monte", "monte_fr"), ("📉 S'essouffle", "essouffle")):
            if analyse.get(cle):
                v.append(f"{titre} : " + e(" · ".join(analyse[cle][:3])))
        for a in analyse.get("a_adapter", [])[:2]:
            v.append(f"💡 À adapter ({e(a['origine'])}) : {e(a['structure'])} → « {e(a['exemple_fr'])} »")
        blocs.append("\n".join(v))

    if any(tendances.classement(app).values()):
        blocs.append(tendances.resume_telegram(app))

    # --- Aujourd'hui
    if plan.get("date") == app.jour and plan["reels"]:
        blocs.append("<b>Aujourd'hui</b>\n" + "\n".join(
            f"• {r['creneau']} {'🧪' if r['essai'] else '📣'} « {e(r['phrase'])} »" for r in plan["reels"]))
    elif app.etat["mode"] == "pause":
        blocs.append("<b>Aujourd'hui</b> · bot en pause (/auto ou /validation pour reprendre).")

    if alertes:
        blocs.append("⚠️ <b>Alertes</b>\n" + "\n".join("• " + e(a) for a in alertes))
    app.tg.message("☕ <b>Récap du jour</b>\n\n" + "\n\n".join(blocs))


def _resume(r: dict) -> dict:
    return {k: r.get(k) for k in ("heure", "phrase", "structure", "inspiration", "son", "clip", "essai", "vues",
                                  "portee", "likes", "partages", "enregistrements", "tps_moyen_s")}
