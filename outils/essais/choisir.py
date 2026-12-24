"""Choisir ses Reels : tableau du jour, étalement, récap court, pilote automatique."""
from commun import *  # noqa: F403

print("Le matin : un seul message qui sonne")
dix_reels("2026-12-10")
matin = DETAILS[next(i for i, d in enumerate(DETAILS) if d["methode"] == "sendVideo"):]
videos, sonnent = [d for d in matin if d["methode"] == "sendVideo"], [d for d in matin if d["sonne"]]
verifier(len(videos) == 10 and len(sonnent) == 1 and "Tes 10 Reels du jour" in sonnent[0]["texte"],
         "10 aperçus en silence, puis un seul message qui sonne : le tableau")
verifier([b for b in sonnent[0]["boutons"] if b.startswith("tb:n:")] == [f"tb:n:{k}" for k in range(10)]
         and "tb:auto" in sonnent[0]["boutons"] and sum("</b> ⭐" in l for l in sonnent[0]["texte"].split("\n")) == 3, "un bouton par Reel, 3 préférés marqués ⭐")
verifier(all(len(b) <= 64 for d in DETAILS for b in d["boutons"]), "boutons acceptés par Telegram (64 caractères au plus)")
ids = etat()["tableau"]["ids"]
verifier("créneau" not in videos[0]["texte"] and "clip" not in videos[0]["texte"] and "Reel 1" in videos[0]["texte"],
         "aperçu simple : numéro, phrase, légende, musique, sans détail technique")

print("Choisir en un message")
geste("2026-12-10 07:03", "tb:n:0", "tb:n:3", "tb:n:5", "tb:n:3")
vu = tableau_affiche()
verifier(vu["texte"].count("☑️") == 2 and "tb:go" in vu["boutons"] and "tb:et" in vu["boutons"], "numéros cochés et décochés, boutons 🚀 et ⏱ proposés")
avant = len(PUBLIES)
geste("2026-12-10 07:05", "tb:go")
verifier(len(PUBLIES) == avant + 2 and [reel(ids[k])["statut"] for k in (0, 5)] == ["publie"] * 2 and all(p["essai"] for p in PUBLIES)
         and [l["choix"] for l in store.csv_lire()[-2:]] == ["lui"] * 2, "🚀 : les 2 Reels cochés partent tout de suite, en réels d'essai")
clic("tb:n:1", 1)
passage("2026-12-10 07:06")
verifier(etat()["tableau"]["choisis"] == [], "un ancien tableau ne répond plus")
avant = len(PUBLIES)
geste("2026-12-10 09:00", "tb:n:1", "tb:n:2", "tb:n:4", "tb:et")
heures = sorted(r["creneau"] for r in les_reels() if r["statut"] == "valide")
verifier(len(PUBLIES) == avant + 1 and heures == ["10:30", "12:00"], "⏱ Étaler : un maintenant, puis un toutes les 1 h 30")
passage("2026-12-10 10:20")
verifier(len(PUBLIES) == avant + 1, "rien ne part avant l'heure")
passage("2026-12-10 10:28")
verifier(len(PUBLIES) == avant + 2 and "tb:stop" in tableau_affiche()["boutons"], "le suivant part à son heure")
geste("2026-12-10 10:30", "tb:stop")
verifier(not any(r["statut"] == "valide" for r in les_reels()), "✋ Tout annuler : plus rien de prévu")
avant = len(PUBLIES)
geste("2026-12-10 11:00", "tb:auto")
prevus = [r for r in les_reels() if r["statut"] == "valide"]
verifier(len(PUBLIES) == avant + 1 and len(prevus) == 2 and all(r["choix"] == "pilote" for r in prevus)
         and store.csv_lire()[-1]["choix"] == "pilote", "🤖 Choisis pour moi : 3 Reels, le premier tout de suite, les autres étalés")
geste("2026-12-10 11:05", "tb:now")
verifier(len(PUBLIES) == avant + 3, "🚀 Sortir tout de suite les prévus")
reste = [r["id"] for r in les_reels() if r["statut"] == "propose"]
clic(f"re:{reste[0]}")
passage("2026-12-10 22:00")
verifier(reel(reste[0])["statut"] == "propose" and reel(reste[0])["version"] == 2, "🔄 Autre idée marche encore le soir, l'heure du créneau passée")
clic(f"hr:{reste[0]}"), clic(f"hx:{reste[0]}"), commande("22h40")
passage("2026-12-10 22:05")
verifier(reel(reste[0])["statut"] == "valide" and reel(reste[0])["creneau"] == "22:40", "🕐 choisir une heure valide le Reel pour cette heure-là")
clic(f"no:{reste[0]}")
passage("2026-12-10 22:06")
messages = geste("2026-12-10 12:00", "tb:neuf")
verifier(any("je prépare d'autres Reels" in m for m in messages) and any("Nouveau tour" in m for m in messages)
         and any("tableau à jour est plus bas" in m for m in messages), "🔄 D'autres idées : nouveau tour, l'ancien tableau renvoie au nouveau")

attente = [r for r in les_reels() if r["statut"] == "propose"]
clic(f"hr:{attente[0]['id']}")
passage("2026-12-10 12:05")
libres = next(d for d in reversed(DETAILS) if "Quand publier" in d["texte"])["boutons"]
voisin = next(r for r in attente[1:] if f"hc:{attente[0]['id']}:{r['creneau']}" in libres)
clic(f"hc:{attente[0]['id']}:{voisin['creneau']}")
passage("2026-12-10 12:06")
verifier(reel(attente[0]["id"])["creneau"] == voisin["creneau"] and reel(voisin["id"])["creneau"] == attente[0]["creneau"]
         and reel(attente[0]["id"])["statut"] == "valide", "🕐 Heure : les créneaux des Reels en attente sont proposés, ils échangent leur place")
tab("tb:stop")
passage("2026-12-10 12:07")

print("Récap court")
passage("2026-12-11 06:58")
debut = len(DETAILS)
messages = passage("2026-12-11 08:58")
recap_du_jour = next(m for m in messages if "Récap du jour" in m)
verifier("Hier" in recap_du_jour and len(recap_du_jour) < 1500 and any("Reels attendent ton choix" in m for m in messages)
         and [d["texte"][:12] for d in DETAILS[debut:] if d["sonne"]] == [d["texte"][:12] for d in DETAILS[debut:] if "attendent ton choix" in d["texte"]],
         "rien de décidé à 9 h : récap silencieux, et le tableau revient juste en dessous")

print("Pilote automatique : seulement s'il l'allume")
e2 = etat()
e2["dernier_geste"] = "2026-12-08"
store.ecrire("etat", e2)
tableau.envoyer(jobs.App(), store.lire("plan", {}), les_reels(), "Essai")
verifier("pi:?" in tableau_affiche()["boutons"] and config.charger()["pilote"] == 0, "sans geste depuis deux jours : le pilote est proposé, jamais allumé d'office")
commande("/pilote")
messages = passage("2026-12-11 09:28")
verifier(any("Pilote automatique" in m and "Éteint" in m for m in messages) and config.charger()["pilote"] == 0, "/pilote : explique et demande, ne change rien")
avant = len(PUBLIES)
clic("pi:3")
passage("2026-12-11 09:30")
prevus = sorted(r["creneau"] for r in les_reels() if r["statut"] == "valide")
verifier(config.charger()["pilote"] == 3 and prevus == ["10:00", "11:30", "13:00"] and len(PUBLIES) == avant,
         "allumé : 3 Reels prévus, le premier dans 30 minutes pour laisser le temps d'en retirer un")
for h in ("09:58", "11:28", "12:58"):
    passage(f"2026-12-11 {h}")
verifier(len(PUBLIES) == avant + 3, "les 3 partent tout seuls")
passage("2026-12-12 06:58")
elus = [r for r in les_reels() if r["statut"] == "valide"]
mieux = max(elus, key=lambda r: r["note"])
verifier(len(elus) == 3 and all(r["choix"] == "pilote" and r["etoile"] for r in elus) and sorted(r["creneau"] for r in elus) == ["09:30", "15:30", "20:00"] and mieux["creneau"] == "20:00"
         and len({r["creneau"] for r in les_reels()}) == 10, "le lendemain : les 3 préférés prévus, le meilleur en soirée, un Reel par créneau")
clic(f"no:{elus[0]['id']}")
messages = passage("2026-12-12 07:10")
encore = [r for r in les_reels() if r["statut"] == "valide"]
verifier(len(encore) == 3 and elus[0]["creneau"] in [r["creneau"] for r in encore] and any("À sa place" in m for m in messages),
         "❌ sur un Reel choisi par le bot : le suivant prend sa place")
commande("/validation")
messages = passage("2026-12-12 07:12")
verifier(config.charger()["pilote"] == 0 and any("Pilote éteint" in m for m in messages), "/validation éteint le pilote")
geste("2026-12-12 07:13", "tb:stop")
print("\nTout est bon.")
