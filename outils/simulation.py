"""Test de non-régression : rejoue la vie du bot avec de faux Telegram / Meta / Claude.

Aucun appel réseau, aucun secret, rien n'est publié. À lancer après toute modification du code :
    .venv/bin/python outils/simulation.py
Les scénarios (dossier outils/essais) tournent en même temps, chacun dans son bac à sable.
"""
import subprocess
import sys
from pathlib import Path

ESSAIS = Path(__file__).resolve().parent / "essais"


def main() -> None:
    noms = sys.argv[1:] or sorted(p.stem for p in ESSAIS.glob("*.py") if p.stem != "commun")
    lances = [(n, subprocess.Popen([sys.executable, str(ESSAIS / f"{n}.py")], stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, text=True, cwd=ESSAIS.parent.parent)) for n in noms]
    rates = []
    for nom, proc in lances:
        sortie = proc.communicate()[0]
        print(f"===== {nom}\n{sortie}")
        if proc.returncode:
            rates.append(nom)
    if rates:
        raise SystemExit(f"ÉCHEC dans : {', '.join(rates)}")
    print("Tout est bon.")


if __name__ == "__main__":
    main()
