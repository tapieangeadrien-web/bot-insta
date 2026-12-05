"""Point d'entrée : python -m bot <commande>."""
import sys

from . import jobs
from .config import SecretManquant

AIDE = "Commandes : tick | " + " | ".join(jobs.COMMANDES) + ' | apercu "phrase"'


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "tick"
    try:
        if cmd == "tick":
            jobs.tick()
        elif cmd == "veilleur":
            from . import veilleur
            veilleur.lancer()
        elif cmd == "ecoute":
            jobs.ecoute(int(sys.argv[2]) if len(sys.argv) > 2 else 600)
        elif cmd == "apercu":
            jobs.apercu_local(" ".join(sys.argv[2:]) or "Moi quand je teste mon bot pour la première fois")
        elif cmd in jobs.COMMANDES:
            jobs.commande(cmd)
        else:
            print(AIDE)
            return 2
    except SecretManquant as err:
        print(f"Configuration incomplète : {err}")
        # passage automatique avant la fin de l'installation : on n'échoue pas (sinon GitHub envoie un mail à chaque fois)
        return 0 if cmd in ("tick", "ecoute") else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
