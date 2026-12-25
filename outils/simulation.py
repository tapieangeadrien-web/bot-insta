"""Test de non-régression : rejoue la vie du bot avec de faux Telegram / Meta / Claude.

Aucun appel réseau, aucun secret, rien n'est publié. À lancer après toute modification du code :
    .venv/bin/python outils/simulation.py
Les scénarios (dossier outils/essais) tournent en même temps, chacun dans son bac à sable.
"""
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ESSAIS = Path(__file__).resolve().parent / "essais"


def lancer(nom: str) -> tuple[str, int, float, str]:
    debut = time.time()
    proc = subprocess.run([sys.executable, str(ESSAIS / f"{nom}.py")], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, cwd=ESSAIS.parent.parent)
    return nom, proc.returncode, time.time() - debut, proc.stdout


def main() -> None:
    noms = sys.argv[1:] or sorted(p.stem for p in ESSAIS.glob("*.py") if p.stem != "commun")
    rates = []
    with ThreadPoolExecutor(len(noms)) as tous:
        for nom, code, duree, sortie in tous.map(lancer, noms):
            print(f"===== {nom} ({duree:.0f} s)\n{sortie}")
            if code:
                rates.append(nom)
    if rates:
        raise SystemExit(f"ÉCHEC dans : {', '.join(rates)}")
    print("Tout est bon.")


if __name__ == "__main__":
    main()
