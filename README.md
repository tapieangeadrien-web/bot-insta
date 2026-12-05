# bot-insta

Publie automatiquement des Reels (mes clips + une phrase incrustée + une musique tendance) sur mon compte Instagram, avec l'API officielle de Meta. Tourne sur GitHub Actions, se pilote par Telegram.

- **Fiche du projet (règles, fonctionnement, erreurs à ne pas refaire)** : [CLAUDE.md](CLAUDE.md)
- **Installer** : [GUIDE_INSTALLATION.md](GUIDE_INSTALLATION.md)
- **Histoire de la construction et chiffres** : [JOURNAL.md](JOURNAL.md)
- **Journal des Reels** : `logs/reels.csv`

## Ce qui tourne

| Quand (heure de Paris) | Quoi |
|---|---|
| à tout moment | tu envoies au bot Telegram des captures de Reels vus dans ton fil : une phrase vue sur 3 Reels différents devient une tendance prioritaire |
| 6 h | veille des comptes repérés sur tes captures (Business Discovery), Reels des 48 dernières heures |
| 7 h | plan du jour : phrases, sons, légendes, montage, aperçus Telegram |
| aux créneaux (`config.json`) | publication des Reels validés (ou de tous en mode auto) |
| 9 h | récap quotidien |
| en continu | relevés des statistiques à 24 h et 72 h |
| dimanche 19 h | analyse de la semaine, réglage des créneaux |
| le 1er du mois | audit du compte |

## Organisation du code

```
bot/
  jobs.py        orchestration : ce qui est dû à chaque passage
  planner.py     plan du jour, rotation des clips, aperçus
  render.py      montage ffmpeg : variation unique + phrase incrustée
  publisher.py   publication (musique, réel d'essai, limites, replis)
  tendances.py   phrases qui reviennent sur plusieurs Reels (captures + veille)
  veille.py      veille FR/US
  learn.py       relevés, analyse hebdo, audit
  recap.py       récap quotidien
  control.py     commandes et boutons Telegram
  llm.py         appels à Claude (abonnement, via Claude Code)
  meta.py        API Instagram / Facebook
  telegram.py    API Telegram
  sources/       source des vidéos : clips aujourd'hui, IA demain
clips/           mes vidéos (allégées)
state/           mémoire du bot (plan, veille, préférences)
logs/reels.csv   une ligne par Reel publié
```

## Vérifier que rien n'est cassé après une modification

```bash
.venv/bin/python outils/simulation.py
```

Rejoue plusieurs journées avec de faux services (aucun appel réseau, rien n'est publié).

## Test de montage sur le Mac (sans aucun secret)

```bash
.venv/bin/python -m bot apercu "Moi quand je teste mon bot"
```

Le résultat est dans `sorties/apercu_local.mp4`.
