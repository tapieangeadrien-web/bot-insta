# Fiche du projet bot-insta (à lire en premier à chaque session)

Bot qui prépare et publie des Reels Instagram pour le compte **@ange_inlife** (humour sport & lifestyle, ~11 000 abonnés). Il tourne sur GitHub Actions et se pilote par Telegram. Le créateur est débutant en technique : on lui parle en français simple, clic par clic. L'histoire détaillée est dans `JOURNAL.md` (à compléter à chaque évolution : il servira à une formation).

## Règles du créateur (non négociables)

1. **Uniquement des réels d'essai.** Jamais de Reel normal. Si l'essai est impossible, on ne publie pas.
2. **Aucun hashtag** dans les légendes écrites par le bot.
3. **Jamais d'alcool** (apéro, soirées arrosées…) : il ne boit pas. Terrain de jeu : sport, salle, course, bouffe saine, quotidien.
4. **Légende** : facultative (✏️ Légende → 🚫 sans légende, ou `/legendes` pour tous les Reels). Quand il y en a une : une seule phrase, drôle ou qui fait réagir, ton humain, français simple, **aucune abréviation** (« jpp », « tkt »). S'il écrit sa propre légende, elle est publiée telle quelle.
5. **Texte à l'écran** : police Inter demi-gras, taille moyenne, blanc avec contour noir, jamais sur le visage, en français.
6. **Son** : le son du clip est retiré, seule la musique tendance reste. Jamais de Reel muet.
7. **✅ Publier = publication immédiate** (pas d'attente du créneau).
8. **Tendances** : pas de liste de gros comptes. Il envoie des captures de Reels vus dans son fil ; une phrase vue sur 3 Reels de comptes différents en 10 jours devient prioritaire.
9. **API officielle de Meta uniquement** : aucun robot sur l'appli ou le site Instagram, aucun scraping. Uniquement ses propres clips.
10. **Aucune clé ni jeton dans le chat** : tout est dans les secrets GitHub. Dépôt public : ne jamais y écrire d'e-mail perso ni de secret.
11. **Voix d'un homme** : tout est écrit de son point de vue (accords au masculin ; en séduction, la personne en face est une femme : « la seule qui craque pour moi »). **Vocabulaire actuel de la salle** : « PR », jamais « record ».
12. Il veut des solutions **complètes du premier coup**, pas des ajouts par petits bouts, et le moins de manipulations possible de son côté.

## Comment ça tourne

- **Dépôt** : `tapieangeadrien-web/bot-insta`, **public** (minutes GitHub illimitées). Copie locale : `/Volumes/SANDISK SSD/bot insta` (le disque se déconnecte parfois : revérifier après une erreur « dossier introuvable »).
- **Mode veilleur** (`bot/veilleur.py`) : un passage GitHub reste allumé ~5 h 40, fait un « tick » aux :27 et :57, écoute Telegram en direct entre deux, enregistre la mémoire dans le dépôt, et lance son successeur. Le cron GitHub sert de secours.
- **Mémoire du bot** : `state/*.json` (plan du jour, réserve `plan_precedent.json`, état, tendances, préférences), `logs/reels.csv`, `config.json`. Le bot les modifie et les pousse lui-même : **ne pas les éditer à la main** depuis le Mac.
- **IA** : Claude via l'abonnement du créateur (Claude Code en ligne de commande, secret `CLAUDE_CODE_OAUTH_TOKEN`), sans aucun outil. Pas de clé API.
- **Réglages actuels** (`config.json`) : 10 Reels/jour, créneaux de 8 h à 21 h 30, `essais_seulement`, `publier_a_la_validation`.

### Modules
`jobs.py` orchestration · `planner.py` plan, aperçus, réserve · `control.py` boutons et commandes Telegram · `publisher.py` publication · `render.py` montage ffmpeg · `tendances.py` + `veille.py` tendances · `learn.py` étude du compte, bilan · `llm.py` appels à Claude · `meta.py` API Instagram · `telegram.py` · `veilleur.py`.

### Telegram
Sous chaque Reel : ✅ Publier · ❌ Refuser · 🔄 Autre idée · ✏️ Légende · 💬 Phrase · 🎞 Clip · 🎵 Son · 🕐 Heure (dont « publier maintenant »).
Commandes : `/apercus` `/hier` (réserve des Reels jamais publiés) `/refaire` `/statut` `/tendances` `/veille` `/legendes` `/auto` `/validation` `/pause` `/ajouter` `/retirer` `/comptes` `/recap` `/audit` `/test` `/annuler`.

## Comment travailler ici

1. **Tester avant d'annoncer** : `.venv/bin/python outils/simulation.py` doit finir par « Tout est bon ». Ajouter un test pour chaque nouveau geste.
2. **Rejouer sur la vraie mémoire** : copier `state/` (ou `git show origin/main:state/…`) dans le dossier temporaire et exécuter le geste avec un faux Telegram. C'est ce qui a révélé les vrais bugs.
3. **Enregistrer** (commit) avec l'identité anonyme déjà réglée dans le dépôt, puis **`git pull --rebase`**.
4. **Envoyer** : Claude ne peut pas pousser (pas d'identifiants en ligne de commande). Le créateur clique **Push origin** dans GitHub Desktop. Le bot prend la nouvelle version à son passage suivant (30 min au plus).
5. **Vérifier l'état réel** sans rien demander : `git fetch` puis `git show origin/main:state/plan.json`, `logs/reels.csv` ; liste des passages : `curl https://api.github.com/repos/tapieangeadrien-web/bot-insta/actions/runs`. Les journaux détaillés d'un passage ne sont visibles que sur l'écran du créateur (Chrome en lecture seule).
6. Mettre à jour `JOURNAL.md` (problème, cause, solution, leçon) et cette fiche si une règle change.

## Erreurs déjà commises, à ne pas refaire

- **Essai et musique ignorés en envoi direct** (5 déc., un Reel est sorti en normal et muet) : Meta accepte `trial_params` et `audio_configuration` avec `upload_type=resumable` puis les ignore. Ces options passent **toujours** par `video_url`. Un test qui prouve « requête acceptée » ne prouve pas le résultat.
- **L'API ne dit pas si un Reel est un essai** : après le premier essai, le bot demande confirmation au créateur et bloque les suivants (`capacites.essai_confirme`). Ne pas retirer ce garde-fou sans autre moyen de vérifier.
- **Jeton Meta court** (expire en 1 à 2 h) collé à la place du jeton de 60 jours : `/test` le prolonge lui-même.
- **Étape notée « faite » avant d'avoir réussi** (liste des comptes au démarrage) : ne marquer qu'après succès.
- **Planification GitHub jamais déclenchée** sur un dépôt neuf : vérifier que les passages automatiques existent vraiment.
- **E-mail perso dans l'historique** avant passage en public : nettoyé ; l'identité git locale est l'adresse anonyme GitHub.
- **Modifications livrées par morceaux** (légende, puis reply, puis hier…) : le créateur a dû redemander plusieurs fois. Concevoir la fonction entière (tous les cas : Reel du jour, validé, d'hier, texte libre) avant de coder.
- **Ton des textes** : valider sur des exemples réels générés, pas sur des consignes ; ne pas « sur-travailler » (il préfère le spontané).
- **Annoncer « ça marche » sans l'avoir vu tourner en vrai** : toujours dire ce qui est vérifié en simulation seulement et ce qui l'est en conditions réelles.

## Où on en est (au 7 décembre 2026, 8 h 40) — à relire avant de répondre

**Le point qui bloque tout** : `capacites.essai_confirme = "attente"` depuis le 5 décembre 19 h 56. Tant que le créateur n'a pas répondu ✅/❌ au bot sur Telegram, aucun Reel validé ne part. Il le vit comme « je valide et rien ne se publie ». Le 7 décembre, 4 Reels validés attendent. Depuis le commit du 7 décembre 8 h 28, le bot repose la question tout seul (toutes les 20 min) avec le lien du Reel.
- Reel à vérifier : « Normalisons dire non aux soirées pour rester sous le plaid », publié par `video_url`, musique attachée (vérifié). On ne sait pas encore s'il est en essai. Le créateur a dit « pour le moment j'ai rien » : sens à éclaircir (rien dans ses réels d'essai ? rien reçu ?).
- **Si la réponse est ❌** (pas en essai) : la voie `video_url` ne suffit pas non plus. Ne rien publier, relire la doc Meta des réels d'essai (droits de l'app, type de compte, paramètres), et le dire franchement.
- **Si la réponse est ✅** : tout ce qui attend part aussitôt ; retirer ce paragraphe.

**Autres points**
- Le Reel sorti en normal le 5 décembre à 18 h 26 (« calendrier de l'Avent ») doit être supprimé par le créateur avant republication en essai (`/hier` → 🔁).
- Étude du compte faite (14 Reels vus) : ton « autodérision de trentenaire sportif, langage très familier », légendes très courtes (3 à 7 mots), texte blanc vers 60-75 % de la hauteur. On ne sait pas si l'API liste ses anciens réels d'essai.
- Limite quotidienne de réels d'essai côté Meta : inconnue.
- Deuxième disque de sauvegarde prévu par le créateur (`clips_bruts/` n'existe que sur le disque).

**Pour ne pas se perdre dans une longue session** : avant chaque réponse, regarder l'état réel (`git fetch`, puis `state/plan.json`, `state/etat.json`, `logs/reels.csv` sur `origin/main`) plutôt que se fier au fil de la conversation ; une demande déjà traitée qui revient signale presque toujours un blocage que le créateur ne voit pas, pas une fonction manquante.
