#!/bin/bash
# Double-clique sur ce fichier : il allège les vidéos de clips_bruts/ et les range dans clips/.
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
  echo "Première utilisation : installation (1 à 2 minutes)…"
  python3 -m venv --copies .venv || { echo "Python 3 est introuvable sur ce Mac."; read -r -p "Entrée pour fermer."; exit 1; }
fi
.venv/bin/pip install -q --disable-pip-version-check -r requirements.txt
.venv/bin/python outils/preparer_clips.py
echo
read -r -p "Terminé. Appuie sur Entrée pour fermer cette fenêtre."
