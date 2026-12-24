"""Allège mes vidéos : clips_bruts/ → clips/ (1080 px, H.264, 45 s max, ~10 Mo).

À lancer sur le Mac en double-cliquant sur « Préparer mes clips.command ».
Les originaux restent intacts dans clips_bruts/ (ce dossier n'est jamais envoyé sur GitHub).
"""
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
from bot.render import MontageErreur, alleger  # noqa: E402

BRUTS, CLIPS = RACINE / "clips_bruts", RACINE / "clips"
EXTENSIONS = {".mp4", ".mov", ".m4v"}


def main() -> None:
    CLIPS.mkdir(exist_ok=True)
    videos = sorted(p for p in BRUTS.iterdir() if p.suffix.lower() in EXTENSIONS and not p.name.startswith("."))
    if not videos:
        print("Aucune vidéo dans clips_bruts/. Glisse tes vidéos dans ce dossier puis relance.")
        return
    faits = 0
    for i, video in enumerate(videos, start=1):
        sortie = CLIPS / (video.stem.replace(" ", "_") + ".mp4")
        if sortie.exists():
            print(f"[{i}/{len(videos)}] déjà prêt : {sortie.name}")
            continue
        print(f"[{i}/{len(videos)}] {video.name} …", end=" ", flush=True)
        try:
            alleger(video, sortie)
        except MontageErreur as err:
            print(f"ÉCHEC ({err})")
            continue
        faits += 1
        print(f"ok ({sortie.stat().st_size / 1e6:.1f} Mo)")
    total = len([p for p in CLIPS.iterdir() if p.suffix.lower() in EXTENSIONS])
    print(f"\n{faits} nouveau(x) clip(s). Le dossier clips/ en contient {total}.")
    print("Étape suivante : ouvre GitHub Desktop → « Commit to main » → « Push origin ».")


if __name__ == "__main__":
    main()
