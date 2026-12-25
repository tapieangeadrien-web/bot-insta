"""Deux Reels du même jour n'ont jamais la même musique."""
from commun import *  # noqa: F403

dix_reels("2026-12-16")
print("Une musique différente pour chaque Reel du jour")
musiques = [r["son"]["audio_id"] for r in les_reels()]
verifier(len(musiques) >= 7 and len(set(musiques)) == len(musiques) and {"A1", "A2", "A3"} <= set(musiques),
         "aucune en double, et les préférées de Claude servies d'abord")
verifier(not any("sons_voulus" in r for r in les_reels()), "la liste de choix n'encombre pas la mémoire")
premier = les_reels()[0]
clic(f"re:{premier['id']}")
passage("2026-12-16 07:28")
musiques = [r["son"]["audio_id"] for r in les_reels()]
verifier(len(set(musiques)) == len(musiques), "🔄 Autre idée : toujours une musique que les autres n'ont pas")
clic(f"sn:{premier['id']}")
passage("2026-12-16 07:58")
autres = {r["son"]["audio_id"] for r in les_reels() if r["id"] != premier["id"]}
verifier(not autres & {s["audio_id"] for s in etat()["sons_menu"]["sons"]}, "🎵 Son : la liste ne montre que des musiques libres")
un, deux = {"audio_id": "A1"}, {"audio_id": "A2"}
essai = {"son": un, "sons_voulus": [un, deux]}
planner.musique_unique(essai, [{"son": un, "statut": "refuse"}])
seul = {"son": un, "sons_voulus": [un]}
planner.musique_unique(seul, [{"son": un, "statut": "propose"}])
verifier(essai["son"] == un and seul["son"] == un, "un Reel refusé rend sa musique ; pas assez de musiques : jamais de Reel muet")

print("\nTout est bon.")
