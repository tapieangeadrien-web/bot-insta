"""Ses phrases, sa réserve, ses succès, ses goûts ; et les protections (menu, secrets)."""
from commun import *  # noqa: F403

dix_reels("2026-12-12")
print("Ma phrase, un Reel")
commande("Ma copine a validé ma tenue.\nJ'ai tout changé.")
passage("2026-12-12 09:00")
clic("tx:r")
messages = passage("2026-12-12 09:01")
perso = [r for r in les_reels() if r.get("perso")][-1]
perso = next(r for r in les_reels() if r["phrase"].startswith("Ma copine a validé"))
prises = {r["son"]["audio_id"] for r in les_reels() if r is not perso and r["phrase"] != perso["phrase"]}
verifier(perso["phrase"] == "Ma copine a validé ma tenue.\nJ'ai tout changé." and perso["clip"] == "clip2.mp4"
         and perso["son"]["audio_id"] == ("A22" if "A22" not in prises else perso["son"]["audio_id"]) and perso["son"]["audio_id"] not in prises
         and any("ta phrase telle quelle" in m for m in messages), "phrase envoyée : Reel prêt, avec la vidéo et la musique qui vont avec")
commande(" ".join(["mot"] * 40))
passage("2026-12-12 09:02")
clic("tx:r")
messages = passage("2026-12-12 09:03")
verifier(any("Trop long" in m for m in messages), "phrase trop longue : expliqué")
commande("/refaire")
passage("2026-12-12 09:10")
verifier(reel(perso["id"])["statut"] == "propose", "un nouveau tour ne jette jamais un Reel écrit par lui")
avant = len(PUBLIES)
clic(f"ok:{perso['id']}")
passage("2026-12-12 09:11")
verifier(len(PUBLIES) == avant + 1 and reel(perso["id"])["statut"] == "publie", "✅ : publié tout de suite")
cible = next(r for r in les_reels() if r["statut"] == "propose" and not r.get("perso"))
clic(f"ph:{cible['id']}"), commande("Ma version à moi de cette phrase")
passage("2026-12-12 09:12")
lecon = store.lire("preferences", {})["corrections"][-1]
verifier(lecon["avant"] == cible["phrase"] and lecon["apres"] == "Ma version à moi de cette phrase"
         and planner.contexte(jobs.App())["corrections"][-1] == lecon, "une phrase corrigée sert de leçon pour les suivantes")

print("Avant 7 h : rien ne se perd")
hier = [r["id"] for r in les_reels() if r["statut"] == "propose"]
commande("Une idée que j'ai eue pendant la nuit")
passage("2026-12-13 05:30")
clic("tx:r")
passage("2026-12-13 05:31")
plan = store.lire("plan", {})
verifier(plan["date"] == "2026-12-13" and plan.get("partiel") and len(plan["reels"]) == 1
         and set(hier) <= {r["id"] for r in store.lire("plan_precedent", {})["reels"]}, "Reel demandé avant le plan : ceux de la veille passent en réserve")
passage("2026-12-13 06:58")
plan = store.lire("plan", {})
verifier(len(plan["reels"]) == 11 and not plan.get("partiel") and plan["tour"] == 1 and any(r.get("perso") for r in plan["reels"]),
         "à 7 h : les 10 Reels arrivent, le sien est toujours là")

print("Mise à jour du bot un soir, tard")
plan = store.lire("plan", {})
avant, mien = [r["id"] for r in plan["reels"] if r["statut"] == "propose" and not r.get("perso")], next(r["id"] for r in plan["reels"] if r.get("perso"))
store.ecrire("plan", {**plan, "moteur": planner.MOTEUR - 1})
messages = passage("2026-12-13 22:20")
plan = store.lire("plan", {})
neufs = [r for r in plan["reels"] if not r.get("perso")]
verifier(len(neufs) == 5 and plan["moteur"] == planner.MOTEUR and any("J'ai été amélioré" in m for m in messages)
         and any("Nouveau tour : 5 Reels" in m for m in messages) and len({r["creneau"] for r in neufs}) == 5,
         "22 h 20, tous les créneaux passés : 5 Reels refaits quand même, ✅ les publie tout de suite")
verifier(set(avant) <= {r["id"] for r in store.lire("plan_precedent", {})["reels"]} and mien in [r["id"] for r in plan["reels"]],
         "ceux d'avant la mise à jour restent dans /hier, sa phrase à lui reste au plan")
commande("/refaire")
messages = passage("2026-12-13 23:45")
verifier(any("trop tard pour de nouveaux Reels" in m for m in messages) and [r["id"] for r in les_reels()] == [r["id"] for r in plan["reels"]],
         "23 h 45 : il le dit, et ne jette aucun Reel en attente")

print("Réserve propre")
app = jobs.App()
vieux = {"id": "v1", "phrase": "Une phrase normale", "statut": "expire", "jour": "2026-11-20"}
verifier(not planner.reutilisable(app, vieux) and planner.reutilisable(app, {**vieux, "jour": "2026-12-10"})
         and planner.reutilisable(app, {**vieux, "perso": True}), "plus de 14 jours : écarté, sauf ce qu'il a écrit lui-même")
app.jour = "2027-01-20"
verifier(planner.perimee("Le Père Noël a vu mon historique", app) and planner.perimee("Ce que je laisse en 2026", app)
         and not planner.perimee("Mon frigo me juge", app), "blague de Noël en janvier : écartée")

print("Un Reel qui marche")
app = jobs.App()
ligne = store.csv_lire()[-1]
lignes = [{**ligne, "media_id": f"M{n}", "phrase": f"Reel ordinaire {n}", "h24_vues": "2000", "h72_vues": "2000"} for n in range(6)] + [ligne]
lignes[-1].update(h24_vues="", h72_vues="", publie_le="2026-12-12T09:11+01:00", media_id="M-SUCCES")
store.csv_ecrire(lignes)
app.meta.insights = lambda i: {c: 9000 for c in store.RELEVES}
os.environ["BOT_MAINTENANT"] = "2026-12-13 10:00"
app.horloge()
debut = len(DETAILS)
learn.releves(app)
annonce = [d for d in DETAILS[debut:] if "marche fort" in d["texte"]]
verifier(len(annonce) == 1 and "9 000 vues" in annonce[0]["texte"] and "4,5 fois" in annonce[0]["texte"] and annonce[0]["boutons"] == ["su:M-SUCCES"],
         "Reel à 4,5 fois son ordinaire : annoncé, avec un bouton pour la suite")
clic("su:M-SUCCES")
messages = passage("2026-12-13 10:05")
verifier(any(r.get("titre") == "La suite" and r["statut"] == "propose" for r in les_reels()) and any("La suite est prête" in m for m in messages),
         "🎬 la suite : un nouveau Reel dans le même esprit")

print("Goûts, jury, menu, secrets")
ligne = dict(store.csv_lire()[0])
faux = [{**ligne, "phrase": "choisi par lui", "choix": "lui", "date": "2026-12-12"}, {**ligne, "phrase": "choisi par le bot", "choix": "pilote", "date": "2026-12-09"}]
sauve = store.lire("propositions", [])
store.ecrire("propositions", [{"date": "2026-12-09", "phrase": "jour sans décision"}, {"date": "2026-12-12", "phrase": "vraiment ignorée"}])
os.environ["BOT_MAINTENANT"] = "2026-12-14 10:00"
app.horloge()
choisies, ignorees = planner.gouts(app, faux)
store.ecrire("propositions", sauve)
verifier([c["phrase"] for c in choisies] == ["choisi par lui"] and ignorees == ["vraiment ignorée"],
         "ses goûts : ni les Reels choisis par le bot, ni les jours où il n'a rien décidé")
vrai = llm.demander
llm.demander = lambda consigne, schema=None, **k: {"notes": [{"numero": 1, "note": 80, "pourquoi": "", "deja_vu": "ENVERRAIENT" in consigne},
                                                             {"numero": 2, "note": 60, "pourquoi": "", "deja_vu": False}]}
verifier(llm.juger([{"phrase": "a"}, {"phrase": "b"}], {}) == {1: 55, 2: 60}, "jury : moyenne des deux avis, une idée déjà proposée recule")
llm.demander = vrai
verifier(sum(d["methode"] == "setMyCommands" for d in DETAILS) == 1, "bouton Menu de Telegram installé une seule fois")
store.erreur("essai", "https://api.telegram.org/bot123456789:AAExempleDeJetonTresLongPourLeTest_1234/getFile?access_token=EAABsecret refusé")
trace = store.ERREURS.read_text()
verifier("AAExemple" not in trace and "EAABsecret" not in trace and "refusé" in trace, "aucun jeton dans le journal d'erreurs (dépôt public)")
verifier(temps.jour_fr(temps.datetime(2026, 12, 24)) == "jeudi 24 décembre 2026", "date en français pour Claude")
print(f"\nTout est bon ({len(PUBLIES)} publications simulées, {appels[0]} appels à Claude simulés).")
