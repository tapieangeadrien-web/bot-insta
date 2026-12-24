# Guide d'installation — clic par clic

À faire **une seule fois**, compte 45 à 60 minutes. Ensuite le bot tourne seul sur GitHub, Mac éteint.

Tu vas récupérer 7 valeurs secrètes et les coller **dans GitHub uniquement** (étape 6). Ne les colle jamais dans un chat, un mail ou un fichier du dépôt.

| Secret GitHub | Ce que c'est | Étape |
|---|---|---|
| `META_ACCESS_TOKEN` | jeton longue durée (60 jours, renouvelé tout seul) | 2 |
| `META_APP_ID` | identifiant de ton app Meta | 2 |
| `META_APP_SECRET` | clé secrète de ton app Meta | 2 |
| `CLAUDE_CODE_OAUTH_TOKEN` | connexion du bot à ton abonnement Claude (phrases, analyses) | 4 |
| `TELEGRAM_BOT_TOKEN` | jeton de ton bot Telegram | 5 |
| `TELEGRAM_CHAT_ID` | ton identifiant Telegram (un nombre) | 5 |
| `GH_PAT` | jeton GitHub qui permet au bot de renouveler seul le jeton Meta | 6 |

Astuce : garde un onglet ouvert sur la page des secrets GitHub (étape 6) et colle chaque valeur dès que tu l'as.

---

## Étape 1 — Instagram relié à une Page Facebook

1. **Compte professionnel** : app Instagram → ton profil → ☰ (en haut à droite) → **Type de compte et outils**. Si tu vois « Passer à un compte professionnel », fais-le (Créateur ou Entreprise, les deux marchent).
2. **Page Facebook reliée** : profil → **Modifier le profil** → **Page** → **Connecter ou créer**. Si tu n'as pas de Page, laisse Instagram en créer une (elle peut rester vide).
3. **Vérification** : sur facebook.com, ouvre ta Page → **Paramètres** → **Comptes liés** → **Instagram** : ton compte doit apparaître.

Sans cette liaison, l'API officielle ne voit pas ton compte : le test de l'étape 8 te le dira.

## Étape 2 — App Meta et jeton longue durée

Les menus de Meta changent souvent : si un libellé diffère un peu, cherche le plus proche.

**Créer l'app**
1. Va sur <https://developers.facebook.com> → **Se connecter** avec le compte Facebook qui gère ta Page → **Mes apps** → **Créer une app**.
2. Nom : `bot-insta`. Cas d'utilisation : **Autre**, puis type **Business** (si on te propose plutôt des cas d'usage, prends **Gérer les messages et le contenu sur Instagram**, option **avec Facebook Login**).
3. Laisse l'app en mode **Développement** : c'est suffisant pour ton propre compte.

**Récupérer l'identifiant et la clé secrète**
4. Menu de gauche → **Paramètres de l'app** → **Général**. Copie **Identifiant de l'app** → secret `META_APP_ID`. Clique **Afficher** à côté de **Clé secrète** → secret `META_APP_SECRET`.

**Générer le jeton**
5. Ouvre <https://developers.facebook.com/tools/explorer> (Outils → Explorateur de l'API Graph).
6. À droite : **App Meta** = `bot-insta` ; **Utilisateur ou Page** = **Obtenir un token d'accès utilisateur**.
7. Dans **Autorisations**, ajoute une par une : `instagram_basic`, `instagram_content_publish`, `instagram_manage_insights`, `pages_show_list`, `pages_read_engagement`. (Si ta Page est gérée dans un portefeuille Business, ajoute aussi `business_management`.)
8. Clique **Generate Access Token**. Dans la fenêtre Facebook : choisis **ton compte Instagram** et **ta Page**, puis valide tout.

**Le transformer en jeton longue durée**
9. Ouvre <https://developers.facebook.com/tools/debug/accesstoken>, colle le jeton, clique **Déboguer**.
10. Tout en bas : **Étendre le token d'accès**. Copie le **nouveau** jeton affiché → secret `META_ACCESS_TOKEN`.

Ce jeton dure 60 jours. Le bot le renouvelle seul (grâce à `GH_PAT`) et te prévient sur Telegram si quelque chose expire.

## Étape 3 — Compte GitHub et mise en ligne du dépôt

1. Crée un compte sur <https://github.com/signup> (offre gratuite).
2. Installe **GitHub Desktop** : <https://desktop.github.com> → ouvre-le → **Sign in to GitHub.com**.
3. Menu **File** → **Add Local Repository…** → **Choose…** → sélectionne le dossier `bot insta` (sur le disque SANDISK SSD) → **Add Repository**.
4. En haut : **Publish repository**. Nom : `bot-insta`. Laisse coché **Keep this code private** → **Publish Repository**.

Le dépôt est en ligne, privé. Pour y aller : dans GitHub Desktop, menu **Repository** → **View on GitHub**.

## Étape 4 — Relier le bot à ton abonnement Claude

Le bot écrit ses phrases et ses analyses avec **ton abonnement Claude** : pas de clé API, rien à payer en plus.

1. Sur le Mac, ouvre l'app **Terminal** (Spotlight : ⌘ + Espace, tape `Terminal`).
2. Tape `claude setup-token` puis Entrée. Ton navigateur s'ouvre : connecte-toi à ton compte Claude et clique **Autoriser**.
3. De retour dans le Terminal, un long jeton s'affiche (il commence par `sk-ant-oat`). Copie-le → secret `CLAUDE_CODE_OAUTH_TOKEN`.

Ce jeton dure environ un an ; le bot te prévient sur Telegram trois semaines avant la fin. Les demandes du bot (une dizaine de courtes par jour) comptent dans les limites d'utilisation de ton abonnement, comme tes propres conversations.

## Étape 5 — Bot Telegram

1. Dans Telegram, cherche **@BotFather** (coche bleue) → **Démarrer** → envoie `/newbot`.
2. Donne un nom (ex. `Mon bot Insta`), puis un identifiant qui finit par `bot` (ex. `monpseudo_insta_bot`).
3. BotFather t'envoie un **token** → secret `TELEGRAM_BOT_TOKEN`.
4. Ouvre la conversation avec **ton** bot (lien dans le message de BotFather) → **Démarrer** → envoie `bonjour`.
5. Ton identifiant : dans ton navigateur, ouvre `https://api.telegram.org/bot<TON_TOKEN>/getUpdates` (remplace `<TON_TOKEN>`). Repère `"chat":{"id":123456789` : ce nombre → secret `TELEGRAM_CHAT_ID`.
   Plus simple : cherche **@userinfobot** dans Telegram → **Démarrer** → il affiche ton `Id`.

Le bot n'obéit qu'à cet identifiant : personne d'autre ne peut le piloter.

## Étape 6 — Coller les secrets dans GitHub

1. Sur la page GitHub du dépôt : **Settings** (onglet en haut) → **Secrets and variables** → **Actions** → **New repository secret**.
2. Pour chaque ligne du tableau du début : **Name** = le nom exact (majuscules), **Secret** = la valeur → **Add secret**.

**Le 7e secret, `GH_PAT`** (renouvellement automatique du jeton Meta) :
1. Clique ta photo (en haut à droite) → **Settings** → tout en bas à gauche **Developer settings** → **Personal access tokens** → **Fine-grained tokens** → **Generate new token**.
2. Nom `bot-insta`, expiration la plus longue proposée. **Repository access** → **Only select repositories** → `bot-insta`.
3. **Permissions** → **Repository permissions** → **Secrets** → **Read and write**.
4. **Generate token** → copie → secret `GH_PAT`.

## Étape 7 — Déposer tes clips (glisser-déposer)

> **Une fois le bot en route, le plus simple est Telegram** : envoie-lui ta vidéo comme à un ami (20 Mo au plus, filmée à la verticale), il en fait un clip tout seul. Ce qui suit sert surtout pour le premier lot.

1. Dans le Finder, glisse tes 20 à 30 vidéos dans le dossier **`clips_bruts`**.
2. Double-clique sur **`Préparer mes clips.command`**. Il allège chaque vidéo (1080 px, 45 s max, environ 10 Mo) et la range dans **`clips`**. Tes originaux ne bougent pas.
   (Si macOS refuse d'ouvrir le fichier : clic droit → **Ouvrir**.)
3. Ouvre **GitHub Desktop** : les nouveaux clips apparaissent à gauche. En bas à gauche, écris `clips` dans **Summary** → **Commit to main** → puis **Push origin** en haut.
   Si le bouton du haut affiche **Pull origin** (ou si l'envoi est refusé), clique d'abord dessus puis sur **Push origin** : c'est normal, le bot enregistre sa mémoire dans le dépôt plusieurs fois par jour.

Pour ajouter des clips plus tard : mêmes 3 gestes. Variante sans le Mac : sur la page GitHub du dépôt, ouvre le dossier `clips` → **Add file** → **Upload files** → glisse les vidéos (25 Mo maximum par fichier) → **Commit changes**.

Conseil de growth : avec 25 clips à 5 Reels par jour, chaque clip revient tous les 5 jours. Vise 60 clips et plus dès que possible, c'est ce qui évite l'effet « déjà vu ».

## Étape 8 — Test complet, sans rien publier

1. Page GitHub du dépôt → onglet **Actions**. Si un bouton vert demande d'activer les workflows, clique-le.
2. À gauche : **Bot Instagram** → à droite **Run workflow** → **commande** : `test` → **Run workflow**.
3. Deux à trois minutes plus tard, tu reçois sur Telegram : la liste des contrôles (✅ / ❌) et **un Reel de test en aperçu**. Rien n'est publié.

Un ❌ t'indique précisément quoi corriger (secret manquant, droit oublié, dossier clips vide…). Corrige, puis relance le test.

## Étape 9 — C'est parti

Rien d'autre à faire : le bot passe tout seul toutes les 30 minutes.

- Au premier passage : message de bienvenue, **liste des comptes à surveiller à valider une fois**, et **audit** de ton compte.
- Chaque matin à 7 h : les Reels du jour en aperçu, avec ✅ / ❌ / 🔄. À 9 h : le récap.
- `/auto` quand tu as confiance, `/pause` pour tout arrêter, `/validation` pour revenir au mode par défaut, `/aide` pour le reste.

---


## Étape 10 — Un réveil fiable pour le bot (cron-job.org, gratuit)

GitHub est censé lancer le bot toutes les 30 minutes tout seul, mais sur certains dépôts récents il ne le fait jamais. Un service gratuit, cron-job.org, le réveille à la place, à heure fixe.

**1. Un jeton GitHub qui sert uniquement à lancer le bot**
1. GitHub → ta photo → **Settings** → **Developer settings** → **Personal access tokens** → **Fine-grained tokens** → **Generate new token**.
2. Nom `bot-insta-reveil`, expiration la plus longue. **Only select repositories** → `bot-insta`.
3. **Repository permissions** → **Actions** → **Read and write**. Rien d'autre.
4. **Generate token** → copie-le (ne le colle nulle part ailleurs que dans cron-job.org).

**2. Le réveil sur cron-job.org**
1. Crée un compte gratuit sur <https://cron-job.org> → **Create cronjob**.
2. **Title** : `bot-insta`. **URL** : `https://api.github.com/repos/tapieangeadrien-web/bot-insta/actions/workflows/bot.yml/dispatches`
3. **Execution schedule** → **Custom** : minutes `27,57`, heures `5-22`, tous les jours. Fuseau : **Europe/Paris**.
4. Onglet **Advanced** :
   - **Request method** : `POST`
   - **Headers** (3 lignes) : `Accept` = `application/vnd.github+json` · `Authorization` = `Bearer ` suivi du jeton · `X-GitHub-Api-Version` = `2022-11-28`
   - **Request body** : `{"ref":"main","inputs":{"commande":"tick"}}`
5. **Create**, puis **Test run** : la réponse doit être `204`. Sur GitHub, onglet Actions, un passage démarre.

Le réveil de GitHub reste en place en secours : si les deux se déclenchent en même temps, GitHub les met en file, rien n'est fait deux fois.

## Bon à savoir (limites réelles)

- **Réactivité** : juste après l'envoi des aperçus de 7 h, le bot reste à l'écoute 8 minutes et réagit tout de suite à tes ✅ / ❌ / 🔄. Le reste du temps il relève Telegram toutes les 30 minutes : un bouton peut alors mettre jusqu'à 30 min à réagir. Un Reel validé en retard part au passage suivant, jusqu'à 2 h après son créneau ; au-delà il est abandonné. GitHub peut aussi avoir quelques minutes de retard.
- **Jamais de doublon** : avant chaque envoi, le bot vérifie que le Reel n'est pas déjà sur ton compte. S'il est interrompu en pleine publication, il ne renvoie rien à l'aveugle et te demande de vérifier.
- **Musique et réels d'essai** : la doc de Meta ne les garantit que lorsque la vidéo est fournie par une adresse web, pas en envoi direct du fichier. Le bot essaie l'envoi direct, vérifie que la musique est bien attachée, et bascule sinon sur une adresse temporaire fournie par Telegram (l'adresse contient le jeton du bot et n'est transmise qu'à Meta ; pour l'interdire : `"repli_url_telegram": false` dans `config.json`). Réglage actuel (`"essais_seulement": true` dans `config.json`) : **uniquement des réels d'essai**. Si Meta refuse un essai, le créneau est sauté et tu es prévenu ; rien ne part en Reel normal. Avec `false`, le bot mélange essais et normaux (`essais_par_jour`) et un essai refusé part en Reel normal.
- **Ce que l'API officielle ne donne pas** : tes highlights, le son utilisé par les autres comptes, et le fait qu'un réel d'essai soit « passé au public » (la colonne reste à « inconnu » dans `logs/reels.csv`). La phrase à l'écran des Reels concurrents est lue sur leur image de couverture.
- **Mode Développement de l'app Meta** : suffisant pour ton compte. Vérifie simplement que ton premier Reel publié est bien visible depuis un autre compte ; sinon passe l'app en mode **Live** (interrupteur en haut du tableau de bord Meta).
- **Minutes GitHub** : le bot consomme environ 1 300 à 1 700 minutes par mois (estimation) sur les 2 000 gratuites d'un dépôt privé.
- **Jeton GitHub (`GH_PAT`)** : il expire à la date choisie à l'étape 6. Si le renouvellement du jeton Meta échoue, le bot te prévient sur Telegram.

## Dépannage rapide

| Symptôme | Cause probable | Solution |
|---|---|---|
| Aucun message Telegram | `TELEGRAM_BOT_TOKEN` ou `TELEGRAM_CHAT_ID` faux, ou tu n'as pas appuyé sur Démarrer | Actions → dernier passage → lire l'erreur ; refaire l'étape 5 |
| « Aucun compte Instagram professionnel relié » | étape 1 incomplète, ou Page non cochée à l'étape 2.8 | relier la Page, régénérer le jeton en cochant compte et Page |
| « droits manquants » dans le test | autorisation oubliée à l'étape 2.7 | régénérer le jeton avec les 5 autorisations |
| « Connexion à l'abonnement Claude refusée » | jeton d'abonnement expiré ou révoqué | refaire l'étape 4 et mettre à jour `CLAUDE_CODE_OAUTH_TOKEN` |
| « Limite d'utilisation de l'abonnement Claude atteinte » | tu as beaucoup utilisé Claude ce jour-là | rien à faire : le bot réessaie au passage suivant |
| « Le jeton Meta n'est plus valide » | mot de passe Facebook changé, ou 60 jours sans renouvellement | refaire l'étape 2 (points 5 à 10) et mettre à jour `META_ACCESS_TOKEN` |
| Plus aucun passage dans Actions | workflows désactivés | Actions → Bot Instagram → **Enable workflow** |
