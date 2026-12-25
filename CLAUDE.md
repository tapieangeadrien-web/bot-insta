# Fiche du projet bot-insta (à lire en premier à chaque session)

Bot qui prépare et publie des Reels Instagram pour le compte **@ange_inlife** (humour sport & lifestyle, ~11 000 abonnés). Il tourne sur GitHub Actions et se pilote par Telegram. Le créateur est débutant en technique : on lui parle en français simple, clic par clic. L'histoire détaillée est dans `JOURNAL.md` (à compléter à chaque évolution : il servira à une formation).

## Règles du créateur (non négociables)

1. **Uniquement des réels d'essai.** Jamais de Reel normal. Si l'essai est impossible, on ne publie pas.
2. **Aucun hashtag** dans les légendes écrites par le bot.
3. **Jamais d'alcool** (apéro, soirées arrosées…) : il ne boit pas. Terrain de jeu : sport, salle, course, bouffe saine, quotidien.
4. **Légende** : facultative (bouton 🚫 Sans légende sous chaque Reel, ou `/legendes` pour tous les Reels). Quand il y en a une : une seule phrase, drôle ou qui fait réagir, ton humain, français simple, **aucune abréviation** (« jpp », « tkt »). S'il écrit sa propre légende, elle est publiée telle quelle.
5. **Texte à l'écran** : une phrase courte, ou deux temps (mise en place, ligne vide, chute ; 26 mots au plus) ; police Inter demi-gras, taille moyenne, blanc avec contour noir, jamais sur le visage, en français.
6. **Son** : le son du clip est retiré, seule la musique tendance reste. Jamais de Reel muet.
7. **✅ Publier = publication immédiate** (pas d'attente du créneau). Rien ne part sans son accord : le pilote automatique (`/pilote`) est éteint d'office, lui seul l'allume.
8. **Tendances** : partir de ce qui marche EN CE MOMENT aux États-Unis, chez des comptes de **moins de 100 000 abonnés**, avec beaucoup de vues et d'interactions, en **une seule phrase** à l'écran. **Jamais deux fois la même chose** : il s'en est plaint le 22 décembre. Il peut aussi envoyer des captures de Reels vus dans son fil ; une phrase vue sur 3 Reels de comptes différents en 10 jours devient prioritaire.
9. **API officielle de Meta uniquement** : aucun robot sur l'appli ou le site Instagram, aucun scraping. Uniquement ses propres clips.
10. **Aucune clé ni jeton dans le chat** : tout est dans les secrets GitHub. Dépôt public : ne jamais y écrire d'e-mail perso ni de secret.
11. **Il a une copine** (dit le 22 décembre) : jamais de blague de célibataire, d'ex, de date ou d'appli de rencontre ; l'amour, c'est la vie avec elle. **Voix d'un homme** : tout est écrit de son point de vue (accords au masculin ; en séduction, la personne en face est une femme : « la seule qui craque pour moi »). **Vocabulaire actuel de la salle** : « PR », jamais « record ».
12. Il veut des solutions **complètes du premier coup**, pas des ajouts par petits bouts, et le moins de manipulations possible de son côté.

## Comment ça tourne

- **Dépôt** : `tapieangeadrien-web/bot-insta`, **public** (minutes GitHub illimitées). Copie locale : `/Volumes/SANDISK SSD/bot insta` (le disque se déconnecte parfois : revérifier après une erreur « dossier introuvable »).
- **Mode veilleur** (`bot/veilleur.py`) : un passage GitHub reste allumé ~5 h 40, fait un « tick » aux :27 et :57, écoute Telegram en direct entre deux, enregistre la mémoire dans le dépôt, et lance son successeur. Le cron GitHub sert de secours.
- **Mémoire du bot** : `state/*.json` (plan du jour, réserve `plan_precedent.json`, état, tendances, préférences), `logs/reels.csv`, `config.json`. Le bot les modifie et les pousse lui-même : **ne pas les éditer à la main** depuis le Mac.
- **IA** : Claude via l'abonnement du créateur (Claude Code en ligne de commande, secret `CLAUDE_CODE_OAUTH_TOKEN`), sans aucun outil, sauf la recherche de tendances : elle cherche ET ouvre des pages web (`WebSearch`, `WebFetch`), jamais Instagram (`PAGES_INTERDITES`). Pas de clé API.
- **Réglages actuels** (`config.json`) : 10 Reels/jour, créneaux de 8 h à 21 h 30, `essais_seulement`, `publier_a_la_validation`.

### Modules
`jobs.py` orchestration · `planner.py` plan, aperçus, réserve · `control.py` boutons et commandes Telegram · `publisher.py` publication · `render.py` montage ffmpeg · `recherche.py` phrases du web (classement du jour lu chaque matin) + petits comptes · `veille.py` Reels qui explosent · `variete.py` anti-répétition · `tendances.py` captures · `learn.py` étude du compte, bilan · `llm.py` appels à Claude · `meta.py` API Instagram · `telegram.py` · `veilleur.py` · `tableau.py` tableau du jour (choix groupé, étalement, pilote) · `videotheque.py` fiche de chaque clip, vidéos envoyées sur Telegram.

### Telegram
Le matin : 10 aperçus en silence (avec, sous chacun, la phrase d'origine, ses chiffres et un lien « voir »), puis **un seul message qui sonne, le tableau du jour** (numéros à cocher, 🚀 tout de suite ou ⏱ étalés, 🤖 Choisis pour moi, 🔄 D'autres idées). Une phrase envoyée peut devenir un Reel ; une vidéo envoyée devient un clip (ou un Reel si elle a une phrase en légende, ou la vidéo d'un Reel si c'est une réponse à son aperçu).
Sous chaque Reel : ✅ Publier · ❌ Refuser · 🔄 Autre idée · ✏️ Légende · 🚫 Sans légende (↩️ pour la remettre) · 💬 Phrase · 🎞 Clip · 🎵 Son · 🕐 Heure (dont « publier maintenant »).
Commandes : `/pilote` `/clips` `/filmer` `/apercus` `/hier` (réserve des Reels jamais publiés) `/refaire` `/statut` `/tendances` `/veille` `/legendes` `/auto` `/validation` `/pause` `/ajouter` `/retirer` `/comptes` `/recap` `/audit` `/test` `/annuler`.

## Comment travailler ici

1. **Tester avant d'annoncer** : `.venv/bin/python outils/simulation.py` (moins d'une minute, scénarios de `outils/essais/` lancés ensemble ; un nom en argument n'en lance qu'un ; dossiers temporaires effacés en sortant, sauf avec `GARDER_ESSAIS=1`) doit finir par « Tout est bon ». Ajouter un test pour chaque nouveau geste.
2. **Rejouer sur la vraie mémoire** : copier `state/` (ou `git show origin/main:state/…`) dans le dossier temporaire et exécuter le geste avec un faux Telegram. C'est ce qui a révélé les vrais bugs.
3. **Enregistrer** (commit) avec l'identité anonyme déjà réglée dans le dépôt, puis **`git pull --rebase`**.
4. **Envoyer** : Claude ne peut pas pousser (pas d'identifiants en ligne de commande). Le créateur clique **Push origin** dans GitHub Desktop. Le bot prend la nouvelle version à son passage suivant (30 min au plus).
5. **Vérifier l'état réel** sans rien demander : `git fetch` puis `git show origin/main:state/plan.json`, `logs/reels.csv`, **`logs/erreurs.csv`** (raison exacte de chaque échec) ; liste des passages : `curl https://api.github.com/repos/tapieangeadrien-web/bot-insta/actions/runs`. Les journaux détaillés d'un passage ne sont visibles que sur l'écran du créateur (Chrome en lecture seule).
6. Mettre à jour `JOURNAL.md` (problème, cause, solution, leçon) et cette fiche si une règle change.

## Erreurs déjà commises, à ne pas refaire

- **Essai et musique ignorés en envoi direct** (5 déc., un Reel est sorti en normal et muet) : Meta accepte `trial_params` et `audio_configuration` avec `upload_type=resumable` puis les ignore. Ces options passent **toujours** par `video_url`. Un test qui prouve « requête acceptée » ne prouve pas le résultat.
- **L'API ne dit pas si un Reel est un essai** : après le premier essai, le bot demande confirmation au créateur et bloque les suivants (`capacites.essai_confirme`). Ne pas retirer ce garde-fou sans autre moyen de vérifier.
- **Jeton Meta court** (expire en 1 à 2 h) collé à la place du jeton de 60 jours : `/test` le prolonge lui-même.
- **Étape notée « faite » avant d'avoir réussi** (5 déc. : liste des comptes ; 24 déc. : 42 Reels notés « vus » sans être lus) : ne marquer qu'après succès, et ne jamais avaler un échec sans l'écrire avec `store.erreur`.
- **Claude absent** (limite de l'abonnement, **partagée avec les sessions de travail sur le Mac**, ou panne) : ce n'est pas un échec de la tâche. `LLMErreur.passagere` le dit ; on garde le travail et on réessaie au passage suivant (`app.claude_absent`), sans compter l'essai.
- **Liste pleine qui jette les plus anciens** (25 déc., 12 comptes perdus) : écarter d'abord ce qui n'a rien donné, jamais ce que le créateur a ajouté (`siens`).
- **Disque du Mac rempli par les essais** (25 déc., 15 Go) : tout ce qu'un essai fabrique s'efface en sortant.
- **Planification GitHub jamais déclenchée** sur un dépôt neuf : vérifier que les passages automatiques existent vraiment.
- **E-mail perso dans l'historique** avant passage en public : nettoyé ; l'identité git locale est l'adresse anonyme GitHub.
- **Modifications livrées par morceaux** (légende, puis reply, puis hier…) : le créateur a dû redemander plusieurs fois. Concevoir la fonction entière (tous les cas : Reel du jour, validé, d'hier, texte libre) avant de coder.
- **Veille vide pendant trois semaines sans que personne le voie** : le bot inventait et étiquetait « US ». Vérifier `state/recherche.json` (`bilan`), `state/inspirations.json` (`dernier_lot`) et `state/comptes.json` avant de dire que la veille marche.
- **La simulation écrivait dans le vrai `logs/erreurs.csv`** : tout nouveau fichier du bot doit être redirigé vers le bac à sable.
- **Essai réussi sur le Mac, panne sur GitHub** (22 déc.) : quatre installations de Claude Code en même temps sur une machine neuve. Tout ce qui tourne en parallèle doit supporter un départ à vide.
- **Couleurs grises pendant trois semaines** (24 déc.) : ses vidéos d'iPhone sont en HDR (HLG), le bot les encodait sans les convertir. Tous les tests passaient. Toujours regarder l'image finale ; la table `assets/hdr_vers_normal.cube` fait la conversion, ne pas la retirer.
- **Texte sur le visage** : une seule mesure par clip ne suffit pas, il bouge. La fiche du clip suit la tête seconde par seconde ; ne pas revenir à une position unique.
- **Recherche de tendances sans ouvrir les pages** (jusqu'au 24 déc.) : Claude ne voyait que les extraits du moteur de recherche, donc des descriptions sans la phrase. 2 ou 3 phrases exactes sur 20 tendances. Ne jamais lui retirer `WebFetch`, et contrôler `bilan.ecartes` dans `state/recherche.json`.
- **Date technique prise pour la date de la tendance** (24 déc.) : une page « à jour » du 24 décembre montrait un relevé du 20 novembre. Sans date écrite récente, une phrase est « intemporelle », pas « du moment ».
- **Trop de gestes demandés** : 16 publiés sur 229 proposés, plus rien du 18 au 24 décembre. Avant d'ajouter une fonction, compter ses appuis.
- **Ton des textes** : valider sur des exemples réels générés, pas sur des consignes ; ne pas « sur-travailler » (il préfère le spontané).
- **Annoncer « ça marche » sans l'avoir vu tourner en vrai** : toujours dire ce qui est vérifié en simulation seulement et ce qui l'est en conditions réelles.

## Où on en est (au 25 décembre 2026) — à relire avant de répondre

- **Réels d'essai** : confirmés par le créateur le 7 décembre (voie `video_url`, avec musique). Ne jamais repasser par l'envoi direct.
- **Repère de qualité** : ses Reels faits à la main font 34 000 à 62 000 vues (autodérision amoureuse en deux temps, question au public sur lui), ceux du bot 1 450 à 5 700 au 22 décembre. C'est l'écart à réduire. Les consignes d'écriture (`SYSTEME` dans `bot/llm.py`) ont été refaites ce jour-là d'après ces chiffres : comparer les vues avant / après.
- **Clips** : `state/clips.json` contient la fiche de chaque vidéo (description, position de la tête, mots visibles) ; Claude choisit le clip selon le texte. Seulement 19 clips : c'est la limite la plus visible. Il peut en ajouter depuis Telegram.
- **Refonte du 24 décembre** (`planner.MOTEUR = 5`) : couleurs, texte hors du visage, tableau du jour, pilote, vidéos par Telegram, nouveau jury. Vue tourner sur GitHub le 24 décembre à 13 h 27 : 19 fiches, 6 Reels refaits et le tableau envoyés en 5 minutes, aucune erreur. À vérifier ensuite : `state/etat.json` (`tableau`, `dernier_geste`), `logs/erreurs.csv`, et la colonne `choix` de `logs/reels.csv` (lui / pilote / auto).
- **Jury** : sur 27 textes aux vues connues, ses notes suivent les partages (0,45) et à peine les vues (0,1 à 0,2 pour les seuls Reels du bot). Petit échantillon : à refaire dès qu'il y a 30 publications de plus.
- **Recherche de tendances** (refaite le 24 décembre, `recherche.VERSION = 2`) : elle ouvre maintenant les pages. Chaque matin, le classement du jour (virlo.ai) + 2 angles tournants, et 4 recherches de petits comptes tant qu'on en suit moins de 80. **Vue tourner sur GitHub** : 12 phrases gardées sur 29 le 24 décembre à 17 h 26, 2 sur 26 le 25 à 5 h 56 (troisième recherche en un jour sur les mêmes pages), et les 10 Reels du 25 partent tous d'une vraie phrase. Regarder `bilan.ecartes` deux ou trois jours avant d'y toucher.
- **Petits comptes** : 141 suivis, 19 phrases en réserve le 25 décembre au matin. Corrigé ce jour-là, **testé en simulation et sur une copie de la vraie mémoire, pas encore vu sur GitHub** : `lus_veille` remplace `vus_veille` dans `state/etat.json`, `dernier_lot.a_relire` compte les Reels en attente de Claude, une dizaine de comptes perdus doivent revenir, et le plan du lendemain ne doit avoir aucune musique en double.
- **Skills** (23 décembre) : bibliothèque Claude et GitHub passées en revue, méthodes utiles reprises dans le bot (tableau dans `JOURNAL.md`). Ne pas refaire ce tri.
- L'échec de publication du 14 décembre à 7 h 22 reste inexpliqué ; les raisons sont maintenant gardées dans `logs/erreurs.csv`.

**Autres points**
- Le Reel sorti en normal le 5 décembre à 18 h 26 (« calendrier de l'Avent ») doit être supprimé par le créateur avant republication en essai (`/hier` → 🔁).
- Étude du compte faite (14 Reels vus) : ton « autodérision de trentenaire sportif, langage très familier », légendes très courtes (3 à 7 mots), texte blanc vers 60-75 % de la hauteur. On ne sait pas si l'API liste ses anciens réels d'essai.
- Limite quotidienne de réels d'essai côté Meta : inconnue.
- Deuxième disque de sauvegarde prévu par le créateur (`clips_bruts/` n'existe que sur le disque).

**Pour ne pas se perdre dans une longue session** : avant chaque réponse, regarder l'état réel (`git fetch`, puis `state/plan.json`, `state/etat.json`, `logs/reels.csv` sur `origin/main`) plutôt que se fier au fil de la conversation ; une demande déjà traitée qui revient signale presque toujours un blocage que le créateur ne voit pas, pas une fonction manquante.
