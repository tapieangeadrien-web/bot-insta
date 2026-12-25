"""Claude est absent à un moment important (plan du matin, bilan du dimanche) : le travail est repris dès son retour."""
from commun import *  # noqa: F403

LIMITE = llm._diagnostic("You've hit your limit · resets 10pm (UTC)", 429)
absent_pour = [()]                    # schémas pour lesquels Claude ne répond pas (None : pour tout)
repond = llm.demander


def claude(consigne, schema=None, **k):
    if absent_pour[0] is None or any(schema is s for s in absent_pour[0]):
        raise LIMITE
    return repond(consigne, schema, **k)


llm.demander = claude
regler(reels_par_jour=10, creneaux=["08:00", "09:30", "11:00", "12:30", "14:00", "15:30", "17:00", "18:30", "20:00", "21:30"],
       essais_seulement=True, publier_a_la_validation=True, essai_confirme=True)
LIMITE_ESSAIS[0] = 1000

print("Reconnaître une vraie absence")
absences = [("Claude AI usage limit reached", 429), ("You've hit your limit · resets 10pm", None), ("", 529), ("", None),
            ("OAuth token has expired", 401)]
verifier(all(llm._diagnostic(*a).passagere for a in absences), "limite, panne, connexion : on réessaiera")
store.erreur("essai", LIMITE)
verifier("resets 10pm" in store.ERREURS.read_text() and "resets" not in str(LIMITE), "l'heure de retour va dans le journal, le créateur lit du français")
verifier(not llm._diagnostic("Could not process image", 400).passagere, "image illisible : la répéter ne sert à rien")

print("Claude absent à l'heure du plan")
absent_pour[0] = None
passage("2026-12-14 05:30")
clic("comptes_ok")
messages = [m for h in ("06:28", "06:58", "07:28", "07:58", "08:28", "08:58") for m in passage(f"2026-12-14 {h}")]
verifier(not store.lire("plan", {}).get("reels") and sum("plan du jour" in m for m in messages) == 1 and any("la limite d'utilisation" in m and "Je réessaie tout seul" in m for m in messages),
         "cinq passages sans Claude : le créateur est prévenu une seule fois, avec la raison")
absent_pour[0] = ()
messages = passage("2026-12-14 09:28")
verifier(len(les_reels()) >= 7 and any("attendent ton choix" in m or "les vidéos sont plus haut" in m for m in messages),
         "dès qu'il revient, les Reels du jour arrivent quand même")
absent_pour[0] = None
cible = les_reels()[0]
clic(f"re:{cible['id']}")
messages = passage("2026-12-14 09:58")
verifier(any("Refais ce geste un peu plus tard" in m or "un peu plus tard" in m for m in messages) and reel(cible["id"])["phrase"] == cible["phrase"],
         "un bouton touché pendant l'absence : le Reel ne change pas, et on lui dit de recommencer")
absent_pour[0] = ()
essais = [0]
def bancal(app):
    essais[0] += 1
    raise RuntimeError("autre souci")
vrai_construire, planner.construire = planner.construire, bancal
for h in ("06:58", "07:28", "07:58", "08:28", "08:58"):
    passage(f"2026-12-15 {h}")
planner.construire = vrai_construire
verifier(essais[0] == 3, "un autre souci que Claude : trois essais, pas plus")

print("Claude absent le dimanche soir")
for jour in ("14", "15", "16", "17", "18"):
    store.csv_ajouter({"date": f"2026-12-{jour}", "heure": "09:00", "phrase": f"p{jour}", "clip": "clip1.mp4", "h24_vues": "2000", "choix": "lui"})
absent_pour[0] = None
messages = passage("2026-12-20 19:28")
verifier("hebdo" not in etat()["fait"] and not any("Bilan de la semaine" in m for m in messages), "le bilan n'est pas noté comme fait")
absent_pour[0] = ()
messages = passage("2026-12-20 19:58")
semaines = [s["semaine"] for s in etat()["suivi"]]
verifier(sum("Bilan de la semaine" in m for m in messages) == 1 and len(set(semaines)) == len(semaines),
         "il arrive au passage suivant, et la semaine ne compte qu'une fois")

print("\nTout est bon.")
