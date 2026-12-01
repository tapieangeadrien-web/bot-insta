"""Allège mes vidéos : clips_bruts/ → clips/ (1080 px, H.264, 45 s max, ~10 Mo).

À lancer sur le Mac en double-cliquant sur « Préparer mes clips.command ».
Les originaux restent intacts dans clips_bruts/ (ce dossier n'est jamais envoyé sur GitHub).
"""
import subprocess
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
from bot.render import ffmpeg  # noqa: E402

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
        res = subprocess.run([
            ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(video), "-t", "45",
            "-vf", "scale='if(gt(iw,ih),-2,1080)':'if(gt(iw,ih),1080,-2)',fps=30,format=yuv420p",
            "-c:v", "libx264", "-preset", "medium", "-crf", "23", "-maxrate", "5M", "-bufsize", "10M",
            "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(sortie)], capture_output=True, text=True)
        if res.returncode != 0:
            sortie.unlink(missing_ok=True)
            print(f"ÉCHEC ({res.stderr.strip()[-120:]})")
            continue
        faits += 1
        print(f"ok ({sortie.stat().st_size / 1e6:.1f} Mo)")
    total = len([p for p in CLIPS.iterdir() if p.suffix.lower() in EXTENSIONS])
    print(f"\n{faits} nouveau(x) clip(s). Le dossier clips/ en contient {total}.")
    print("Étape suivante : ouvre GitHub Desktop → « Commit to main » → « Push origin ».")


if __name__ == "__main__":
    main()
