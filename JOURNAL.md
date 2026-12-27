# Journal de construction

Matière première pour la formation « automatiser Instagram avec l'IA » : chaque étape, chaque problème, chaque solution, puis les chiffres semaine par semaine (le bot ajoute une ligne chaque dimanche en bas de ce fichier).

## Jour 1 — 1er décembre 2026 : construction du système

### Le cahier des charges
5 Reels par jour minimum, publiés seuls, Mac éteint. Format : un de mes clips + une phrase incrustée + une musique tendance. Contraintes : API officielle de Meta uniquement, aucun outil tiers payant, pilotage par Telegram, secrets rangés dans GitHub.

### Les choix d'architecture
- **GitHub Actions comme moteur.** Un seul passage (« tick ») toutes les 30 minutes : à chaque passage le bot regarde l'heure de Paris et fait ce qui est dû (veille, plan, publication, récap, relevés). Plus robuste que cinq tâches à heure fixe : si GitHub a du retard, rien n'est perdu.
- **La mémoire dans le dépôt.** Plan du jour, veille, préférences et `logs/reels.csv` sont de simples fichiers, enregistrés par le bot à chaque passage. Pas de base de données.
- **Source vidéo interchangeable.** `bot/sources/` définit ce qu'est une source ; « clips » aujourd'hui, « ia » demain, sans toucher au montage ni à la publication.
- **Aperçu = publication.** La recette de montage (découpe, vitesse, miroir, zoom, cadrage) est enregistrée dans le plan ; le Reel est refabriqué à l'identique au moment de publier. Aucun fichier vidéo lourd stocké.

### Problèmes rencontrés et solutions
| Problème | Solution |
|---|---|
| L'« Audio API » (`/ig_audio`) existe-t-elle vraiment ? Beaucoup d'articles disent que non. | Vérifié dans la doc et le journal des modifications de Meta : sortie le 1er juin 2026. Sans mot-clé, elle renvoie les sons tendance. La musique s'attache avec `audio_configuration` (`audio_id`, `audio_volume`, `video_volume` de 1 à 100). |
| La doc de l'envoi direct de fichier (« resumable ») dit que les autres paramètres ne sont pas pris en charge : musique et réel d'essai ne sont documentés qu'avec une vidéo fournie par adresse web. | Stratégie en cascade : envoi direct avec options → contrôle après publication (`media_audio_type` doit valoir `MUSIC`) → sinon passage par une adresse temporaire Telegram → sinon Reel normal ou son d'origine, avec notification. Le bot retient ce que l'API accepte. |
| La limite des réels d'essai n'est pas documentée. | Si Meta refuse `trial_params`, le Reel part en normal et je suis prévenu. |
| GitHub Actions ne connaît que l'heure UTC, et la France change d'heure deux fois par an. | Le bot calcule lui-même l'heure de Paris ; la planification GitHub couvre large (4 h–21 h UTC). |
| Un dépôt privé n'a que 2 000 minutes gratuites par mois : un passage toutes les 10 minutes en consommerait plus de 4 000. | Passage toutes les 30 minutes, lancé 2 minutes avant l'heure ronde (les tâches dues dans les 5 minutes sont prises). Contrepartie : un bouton Telegram peut mettre 30 minutes à réagir. |
| Les machines GitHub n'ont pas forcément ffmpeg. | Bibliothèque `imageio-ffmpeg`, qui embarque ffmpeg : même outil sur le Mac et sur GitHub. |
| Le texte incrusté dépend des polices installées. | Phrase dessinée avec Pillow (police Poppins ExtraBold embarquée, blanc + contour noir) puis superposée par ffmpeg. Zone sûre respectée : rien dans les 15 % du haut ni les 25 % du bas. |
| GitHub refuse les fichiers de plus de 25 Mo par glisser-déposer dans le navigateur ; une vidéo de téléphone pèse souvent plus. | Script « Préparer mes clips » : allège chaque vidéo (1080 px, 45 s, ~10 Mo), puis envoi avec GitHub Desktop. |
| L'API ne donne pas la phrase à l'écran des Reels concurrents, seulement la légende. | Pour les Reels qui sur-performent, le bot récupère l'image de couverture fournie par l'API et fait lire la phrase par Claude. |
| Un jeton Meta dure 60 jours. | Contrôle quotidien ; renouvellement automatique sous 45 jours, écrit dans les secrets GitHub ; alerte Telegram en cas d'échec. |
| Indisponibles par l'API officielle : highlights, son des comptes concurrents, « passé au public » d'un réel d'essai. | Assumé : l'audit donne une liste à vérifier à la main ; la colonne `passe_public` reste à « inconnu ». |

### Tests réalisés le jour 1
- Montage vérifié sur vidéos factices (paysage avec son, portrait sans son) : sortie 1080x1920, H.264 High, 30 i/s, AAC 48 kHz.
- Simulation de plusieurs journées avec de faux services (`outils/simulation.py`) : démarrage, validation des comptes, plan de 7 h, ✅ / ❌ / 🔄, motif de refus, publication, repli par URL, limite d'essais, mode auto, créneaux en retard, récap, relevés à 24 h, bilan du dimanche.
- Pas encore testé en conditions réelles : les appels à Meta, Telegram et Anthropic (ils demandent les secrets). C'est le rôle du « test complet » de l'étape 8 du guide.

### Relecture critique du jour 1 (avant la mise en ligne)
En relisant le code comme si quelqu'un d'autre l'avait écrit, un vrai risque est apparu, plus quelques défauts.

| Problème trouvé | Correction |
|---|---|
| **Risque de doublon.** Si le bot plantait entre la publication et l'enregistrement de sa mémoire (par exemple une notification Telegram en échec), le passage suivant voyait encore le Reel « à publier » et le renvoyait. | Le Reel passe « en cours » et le plan est enregistré *avant* l'envoi ; « publié » est gravé avant toute notification ; la mémoire est poussée dans le dépôt dès la publication ; et avant chaque envoi le bot regarde si un Reel avec cette légende est déjà sorti aujourd'hui. Deux Reels du même jour n'ont jamais la même légende. Après une interruption, le bot ne renvoie rien à l'aveugle : il cherche le Reel sur le compte, sinon il alerte. |
| Une notification Telegram en échec pouvait faire planter tout un passage. | Les notifications ne sont plus bloquantes. |
| Jusqu'à 30 minutes d'attente après un clic sur ✅ / ❌ / 🔄. | Après l'envoi des aperçus de 7 h, le bot reste à l'écoute 8 minutes et réagit immédiatement ; il s'arrête dès que tout est décidé. |
| Valider un Reel plus de 2 h après son créneau affichait un message trompeur. | Refus propre : « trop tard, le créneau est passé ». |
| Les sons tendance étaient demandés avant que le compte Instagram soit identifié. | Le compte est résolu d'abord. |
| Le bilan du dimanche appelait l'IA même sans données. | En dessous de 5 Reels mesurés : simple relevé chiffré, réglages inchangés. |
| Tant que les secrets ne sont pas renseignés, chaque passage échouait (un mail de GitHub toutes les 30 minutes). | Le passage automatique se termine sans erreur ; le test manuel, lui, signale ce qui manque. |

Leçon pour la formation : un automate qui publie doit d'abord être pensé pour ce qui se passe quand il s'arrête au mauvais moment. Un test de non-régression (`outils/simulation.py`) rejoue ces scénarios à chaque modification.

### Changement de moteur : l'abonnement Claude à la place de la clé API (1er décembre, pendant l'installation)
Au moment de créer la clé API payante, question légitime : pourquoi payer une API alors que j'ai déjà un abonnement Claude ?

| Problème | Solution |
|---|---|
| Une clé API Anthropic se paie à l'usage, en plus de l'abonnement. | Le bot lance Claude Code en ligne de commande (`claude -p`), identifié par un jeton d'abonnement créé une fois avec `claude setup-token` et rangé dans le secret `CLAUDE_CODE_OAUTH_TOKEN`. Plus aucune clé API. |
| Claude Code est un agent capable de lire des fichiers et de lancer des commandes, et la veille lui fait lire des légendes écrites par d'autres comptes. | Il est lancé sans aucun outil (`--tools ""`), dans un dossier vide, sans réglages ni extensions : il ne peut que lire la consigne et répondre. |
| Il faut des réponses structurées et la lecture d'images (phrases des Reels concurrents). | `--json-schema` pour la structure, et les images sont passées directement dans le message (`--input-format stream-json`). |
| Installer Claude Code à chaque passage coûterait des minutes GitHub. | Il n'est installé que lors des passages qui en ont besoin (veille, plan, bilan), pas aux 30 autres de la journée. |
| Le jeton d'abonnement expire au bout d'un an environ. | Chaque réponse donne sa date de fin : alerte Telegram trois semaines avant. |

Essai réel sur le Mac : un plan de 2 Reels en 21 secondes, lecture d'une image réussie. Contrepartie assumée : les demandes du bot comptent dans les limites d'utilisation de l'abonnement.

### Premier montage sur les vrais clips : la phrase tombait sur le visage (1er décembre)
19 clips déposés bruts (4 à 24 s, certains sans son), allégés à 89 Mo au total. Premier essai réel : sur deux Reels sur trois, la phrase recouvrait le visage, parce que sa hauteur était tirée au hasard dans la zone sûre.

| Problème | Solution |
|---|---|
| La phrase cache le visage, alors que tout le format repose sur l'expression du créateur. | Pour chaque nouveau clip, le bot assemble trois instants (début, milieu, fin) sur une planche et demande à Claude où se trouve le visage. La zone est mémorisée ; la phrase se place juste sous le menton, sinon au-dessus du front, sinon le plus bas possible dans la zone sûre. |
| Refaire cette analyse à chaque Reel coûterait du temps et de l'abonnement. | Une seule fois par clip (19 clips = 3 demandes, 51 secondes), résultat gardé dans la mémoire du bot. |
| L'aperçu validé doit rester identique à la publication. | La zone du visage est enregistrée dans la recette du Reel, comme la découpe et la vitesse. |

Contrôle visuel sur les 19 clips : visage dégagé partout. Leçon : un test sur des vidéos factices ne remplace pas un essai sur le vrai contenu.

### Premier test complet sur GitHub (1er décembre, 20 h 24)
7 contrôles sur 9 au vert : Telegram, compte @ange_inlife (11 244 abonnés), limite de publication (0/100), 25 sons tendance, 19 clips, montage, envoi à Instagram sans publication. Bonne nouvelle : Instagram accepte la musique et le réel d'essai en envoi direct, pas besoin du repli par URL.

| Problème | Solution |
|---|---|
| « Aucun compte Instagram relié » au premier essai, alors qu'Instagram et Facebook étaient liés dans l'Espace Comptes. | L'API ne voit Instagram qu'à travers une Page Facebook : création d'une Page dédiée, reliée au compte, puis nouveau jeton qui inclut cette Page. Le lien de l'Espace Comptes ne suffit pas. |
| Connexion à l'abonnement Claude refusée. | Cause probable : le jeton affiché sur deux lignes dans le Terminal, collé avec un retour à la ligne (reproduit sur le Mac : Claude Code le refuse). Le bot retire désormais espaces et retours à la ligne du jeton, et le message d'erreur donne la raison exacte. |
| Droit `instagram_manage_insights` absent du jeton. | Il était resté hors de la liste cochée : nouveau jeton avec ce droit. |

### Décision : uniquement des réels d'essai (1er décembre, soir)
Test complet tout vert après l'ajout du droit `instagram_manage_insights` dans le cas d'utilisation de l'app (piège évité au passage : le bouton « Demander » menait vers la vérification de l'app par Meta, inutile en mode Développement pour son propre compte).

Choix du créateur : ne publier que des réels d'essai, montrés d'abord à des non-abonnés. Nouveau réglage `essais_seulement` : les 5 Reels du jour sont des essais, et si Meta refuse un essai (limite atteinte par exemple), le créneau est sauté avec une alerte au lieu de partir en Reel normal.

### Jour 2 — 2 décembre : la liste des comptes n'est jamais arrivée, et le bot ne connaissait pas le ton du compte

| Problème | Solution |
|---|---|
| La liste des comptes à surveiller n'a jamais été envoyée. Le tout premier passage du bot a eu lieu avant que le compte Instagram soit relié à une Page : la vérification des comptes a échoué, mais le démarrage était déjà noté comme fait, donc jamais retenté. Sans liste validée, pas de veille, donc pas de tendances. | Les étapes de démarrage (liste des comptes, audit) sont notées « à faire » et retentées à chaque passage tant qu'elles n'ont pas réussi. Leçon : ne jamais cocher une étape avant qu'elle ait réellement abouti. |
| Le bot écrivait ses phrases sans connaître le ton ni la direction artistique du compte : l'audit analysait les meilleurs Reels mais n'en gardait rien pour la suite. | L'audit dresse maintenant un portrait du compte à partir des captures des meilleurs et des pires Reels (ton, sujets et structures qui marchent, meilleures phrases, style visuel du texte et de l'image). Le portrait est mémorisé et transmis à chaque plan du jour ; le style visuel est affiché dans l'audit pour ajuster le montage. |

À retenir pour la formation : « tendance » n'est pas décidé par l'IA mais par un calcul (un Reel qui fait plus de 2 fois la moyenne de son compte sur 48 h) ; l'IA sert ensuite à lire les phrases, à regrouper les structures et à les adapter.

### Passage à 10 réels d'essai par jour (2 décembre)
Demande du créateur : 10 réels d'essai par jour. Créneaux toutes les 1 h 30, de 8 h à 21 h 30. Points de vigilance notés au moment du choix :
- **Clips** : avec 19 clips, chacun revient un jour sur deux. Il en faudrait une soixantaine pour tenir la règle « pas plus d'une fois tous les 3 jours ».
- **Minutes GitHub** : estimation de 1 750 à 1 850 minutes par mois sur les 2 000 gratuites (non mesuré). À surveiller dans Settings → Billing.
- **Limite des réels d'essai** : inconnue. Si Meta en refuse, le créneau est sauté et signalé, jamais publié en Reel normal.

Par ailleurs, une commande lancée à la main depuis GitHub qui échoue l'explique désormais sur Telegram au lieu de s'arrêter sans rien dire.

### Le jeton Meta avait expiré dans la nuit (2 décembre, matin)
Aucun aperçu à 7 h : tous les passages échouaient avec « Session has expired on Tuesday, 01-Dec-26 13:00:00 PST ». Le jeton collé la veille au soir était la version courte (1 à 2 h) de l'Explorateur, pas la version prolongée du débogueur. Autre constat : GitHub n'avait encore déclenché aucun passage automatique depuis la création du dépôt.

| Problème | Solution |
|---|---|
| Une erreur humaine facile (oublier « Étendre le token d'accès ») paralyse tout le bot. | Le test complet prolonge maintenant lui-même un jeton court à 60 jours et l'enregistre dans les secrets GitHub (grâce à GH_PAT), tant qu'il est encore valide au moment du test. |
| Aucun passage automatique déclenché par GitHub depuis la veille. | Planification réinscrite (cron décalé d'une minute) pour forcer GitHub à la reprendre en compte. À vérifier dans l'onglet Actions : des lignes « Scheduled » doivent apparaître. |

### Nouvelle veille : les tendances viennent du fil du créateur (2 décembre)
Demande du créateur : ne pas suivre de gros comptes, mais repérer ce que l'algorithme fait remonter, par exemple « 3 Reels avec la même phrase ».

| Contrainte | Solution |
|---|---|
| L'API officielle ne donne pas accès au fil « Pour toi » ni à l'onglet Explorer, et lire l'app avec un robot risquerait le bannissement. | Le créateur envoie au bot Telegram une capture d'écran des Reels qui lui font tilt dans son fil : c'est son algorithme qui fait le tri. Claude lit la phrase et le @ du créateur, et range la phrase dans un « format » (même blague, même modèle de phrase). |
| Distinguer une tendance d'un Reel isolé. | Règle chiffrée, pas d'avis de l'IA : un format vu sur au moins 3 Reels de comptes différents en 10 jours est « confirmé » et prioritaire (au moins la moitié des Reels du jour) ; vu 2 fois, il est « naissant ». |
| Une liste de gros comptes ne reflète pas la niche. | Plus de liste imposée : les comptes de taille moyenne (3 000 à 600 000 abonnés) repérés sur les captures sont ajoutés seuls à la veille quotidienne, dont les Reels qui sur-performent alimentent aussi les formats. |
| Piste écartée : la recherche par hashtag de l'API (top_media). | Elle demande une vérification de l'app par Meta, et ne renvoie pas encore les Reels (prévu par Meta pour février 2027). À réévaluer à ce moment-là. |

Essai réel : capture lue en 6 secondes, phrase et @ reconnus, rattachée au bon format.

### Style du texte (2 décembre)
Choix du créateur : texte plus petit, police classique, contour noir conservé. Police Inter en SemiBold (libre, licence OFL, proche du texte « Classique » d'Instagram) à la place de Poppins ExtraBold ; taille réduite d'environ un quart (64 px au plus sur 1080). La graisse se règle d'une ligne (`GRAISSE` dans `bot/render.py`).

### Légendes : une phrase, humaine, qui fait réagir (2 décembre)
Choix du créateur : la légende tient en une seule phrase, drôle ou qui pousse à répondre en commentaire, et doit sonner humain. Consigne donnée à Claude : langage parlé, comme tapé vite sur un téléphone, interdiction des tournures de pub ou d'IA (« Découvrez… », « N'hésitez pas à… », tiret long, empilement d'emojis). Garde-fou dans le code : si plusieurs phrases reviennent, seule la première est gardée. Premier essai jugé « super nul » par le créateur : les abréviations (« jpp », « tkt ») sonnaient faux. Corrigé : français simple et naturel, aucune abréviation ni argot, de l'autodérision ou une vraie question plutôt qu'une punchline forcée. Exemple réel après correction : « En ma défense, le chocolat de la case 24 me regardait bizarrement. » Un deuxième tour plus « travaillé » (détails vécus, légendes très courtes) a été essayé puis abandonné : le créateur préférait cette version, plus spontanée. Leçon : faire valider chaque réglage de ton sur des exemples réels.

### Refaire un tour dans la journée (2 décembre)
Demande du créateur : pouvoir redemander des Reels quand ceux du jour ne plaisent pas. Commande Telegram `/refaire` (ou « plan » depuis GitHub) : nouveau tour pour les créneaux restants. Les Reels déjà validés ou publiés sont gardés ; les anciens aperçus en attente sont marqués « remplacé » et leurs boutons retirés. Les nouveaux Reels ont des identifiants neufs, pour qu'un clic sur un vieux bouton ne valide jamais un Reel qu'on n'a pas vu.

### Surveillance continue et réaction aux tendances (2 décembre)
Remarque du créateur : trouver les tendances n'est pas simple, il faudrait vérifier tout le temps.

| Besoin | Solution |
|---|---|
| Vérifier en continu, pas seulement à 6 h. | À chaque passage (toutes les 30 min, de 6 h à 22 h), le bot relève les derniers Reels des comptes repérés sur les captures (Business Discovery, quelques appels légers). Claude n'est appelé que si un nouveau Reel sur-performe, pour lire sa phrase. Un Reel déjà vu n'est jamais relu. |
| Réagir vite quand une phrase prend. | Dès qu'un format passe le seuil des 3 Reels différents (capture ou veille), le bot l'annonce sur Telegram et remplace le prochain aperçu encore en attente par un Reel sur cette tendance. Sans créneau libre, elle passe en priorité dans le prochain plan. |
| Limite assumée. | Le bot ne voit que ce que le créateur lui envoie et les comptes repérés : l'API officielle ne donne pas le fil « Pour toi ». Telegram n'est lu qu'à chaque passage (30 min au plus), et les minutes gratuites de GitHub restent le facteur limitant. |

### GitHub ne lance jamais le bot tout seul (3 décembre)
Rien reçu ce matin. La page Actions le prouve : depuis la création du dépôt, aucun passage « Scheduled », uniquement des lancements manuels. La planification de GitHub (cron) ne s'est jamais déclenchée sur ce dépôt récent, même après l'avoir réinscrite. GitHub ne garantit pas ces déclenchements.

Solution : un réveil externe gratuit (cron-job.org) appelle l'API officielle de GitHub toutes les 30 minutes pour lancer le passage, avec un jeton limité au seul droit « lancer les Actions » de ce dépôt. Le cron de GitHub reste en secours ; la file d'attente du workflow empêche tout double passage. Leçon : vérifier dès le premier jour que les passages automatiques apparaissent vraiment, au lieu de le supposer.

Autre retour : « il n'y a pas de musique sur les Reels ». Les sons tendance sont bien choisis (liste officielle /ig_audio : chants de Noël en ce début décembre), mais c'est Instagram qui ajoute la musique au moment de la publication : l'API ne fournit pas le fichier audio, donc l'aperçu Telegram garde le son du clip. L'aperçu le dit désormais clairement.

### Ton et son : pas d'alcool, musique seule (3 décembre)
- Le créateur ne boit pas d'alcool et fait du sport : interdiction gravée dans les règles données à Claude (aucune blague sur l'alcool, l'apéro, les soirées arrosées), sport et bouffe en terrain de jeu. Essai réel : « Personne : Moi à 6h du mat : allez, une petite séance ».
- Son d'origine des clips retiré : la vidéo envoyée à Instagram porte une piste silencieuse, seule la musique tendance s'entend (réglage `garder_son_clip`). Garde-fou : si la musique ne peut pas être attachée, le Reel n'est pas publié muet, le créneau est sauté avec une alerte.

### Niche recentrée : humour sport & lifestyle (3 décembre)
Les consignes de Claude décrivent maintenant la vraie niche : la vie d'un sportif qui ne boit pas d'alcool (salle, course, motivation du matin, bouffe saine et écarts, routines). `/ajouter nomducompte` vérifie tout de suite le compte par l'API avant de le suivre. Recherche web de comptes sport-humour de taille moyenne : résultats trop peu fiables (classements sponsorisés, gros comptes), donc aucun compte n'est ajouté au hasard ; la liste se construit avec les captures et les ajouts du créateur. Essai réel : « POV : t'as prévu jambes et t'as encore fait les bras ».

### Légende écrite par le créateur (4 décembre)
Sur Telegram, répondre à l'aperçu d'un Reel avec un texte : ce texte devient sa légende, publiée telle quelle (hashtags compris s'il en met). L'aperçu se met à jour et affiche « ta légende » ; un 🔄 garde cette légende. Une réponse à un aperçu n'est jamais prise pour une capture de tendance. Commande `/apercus` (ou lancement « apercus » sur GitHub) : renvoie les Reels du jour encore à venir, pour les retrouver ou y répondre avec une légende ; les anciens aperçus sont marqués « renvoyé plus bas ». Le lendemain, la même commande reprend les Reels de la veille non publiés et les reprogramme sur les créneaux restants du jour (demande du créateur : « renvoie-moi les Reels d'hier, il y en a que j'aimais bien »). Problème : un plan du jour avait déjà remplacé celui de la veille. Désormais, le plan d'un jour précédent est archivé avant d'être remplacé, et `/hier` renvoie ses Reels jamais publiés avec un bouton « 📅 Programmer » : le Reel prend le prochain créneau libre du jour, sinon la place du prochain Reel encore en attente. Les 9 Reels du 4 décembre ont été retrouvés dans l'historique du dépôt.

### Étudier le compte et chercher plus longtemps (4 décembre)
Demande du créateur : que le bot étudie vraiment son compte et passe plus de temps à chercher ses phrases.

| Avant | Maintenant |
|---|---|
| L'audit lisait la phrase de 10 Reels (5 meilleurs, 5 pires), une fois par mois. | L'étude lit la phrase de 25 Reels (15 meilleurs, 10 pires) avec leurs vues, et recommence chaque dimanche soir. Les 10 phrases qui ont le plus marché et les 5 qui ont le moins marché sont transmises à chaque plan comme modèle de ce qui fonctionne sur ce compte. |
| 5 candidates par Reel, réflexion « moyenne », autant d'idées que de créneaux. | 8 candidates par Reel, réflexion poussée, 50 % d'idées en plus, puis un jury (étudiant, trentenaire, coach sportif, consigne : être sévère) note chaque idée sur 10 et seules les meilleures sont gardées. |

Essai réel : 5 Reels en 83 secondes, par exemple « Je pèse mon riz mais jamais le beurre de cacahuète » → « Une cuillère, c'est une cuillère, peu importe sa taille. »

### Mode veilleur : le bot se relance tout seul, sans réveil externe (5 décembre)
Le réveil externe (cron-job.org) demandait trop de manipulations au créateur. Autre voie, sans aucun service tiers : sur un dépôt **public**, GitHub offre des minutes illimitées. Chaque passage « tick » reste alors allumé jusqu'à 5 h 40 (GitHub coupe à 6 h) : toutes les 30 minutes il récupère les modifications du dépôt, fait un passage normal et enregistre la mémoire du bot ; entre deux passages il écoute Telegram en direct (les boutons et commandes réagissent en quelques secondes au lieu de 30 minutes). Dès son démarrage, il lance son successeur, qui attend dans la file de GitHub : si un passage plante, la relève est déjà prête. Le jeton intégré de GitHub suffit à lancer ce successeur (exception documentée pour workflow_dispatch).

Garde-fou : tant que le dépôt est privé, le bot détecte sa visibilité et ne fait qu'un passage court, comme avant (sinon le quota gratuit serait épuisé en deux jours). Les commandes manuelles (apercus, audit…) tournent à côté, dans leur propre file ; en cas d'enregistrements simultanés, la version la plus récente de la mémoire l'emporte.

### Effacer l'e-mail perso avant de passer en public (5 décembre)
Avant de rendre le dépôt public : aucune clé dans l'historique, mais l'adresse Gmail du créateur signait 12 enregistrements. Réécrire l'historique exige un envoi « forcé », difficile depuis GitHub Desktop pour un débutant. Solution : une commande ponctuelle « nettoyer » dans le workflow GitHub, qui réécrit l'historique sur la machine de GitHub (adresses perso remplacées par l'adresse anonyme du compte) et l'envoie elle-même. Essayée d'abord sur une copie locale : historique propre, fichiers identiques. Les prochains enregistrements du Mac utilisent déjà l'adresse anonyme.

### Plus de hashtags, Reels d'hier vraiment utilisables (5 décembre, après-midi)
- **Hashtags supprimés** (« ça ne se fait plus ») : Claude n'en écrit plus, et ceux des Reels déjà préparés sont retirés à la publication. Seule une légende écrite par le créateur est publiée telle quelle.
- **Reels d'hier** : le créateur n'arrivait ni à les programmer ni à leur mettre une légende. En rejouant ses gestes sur une copie de la vraie mémoire du bot : le bouton « Programmer » ne répondait qu'après le montage (30 s sans aucun signe), et répondre avec un texte à un Reel d'hier n'était pas prévu du tout. Désormais le bouton répond tout de suite, et **répondre à un Reel d'hier avec son texte le programme aujourd'hui avec cette légende**. Leçon : tester avec les vraies données et les vrais gestes de l'utilisateur, pas seulement le scénario imaginé.

### Première vraie publication : sortie en Reel normal et sans musique (5 décembre, 18 h 26)
L'erreur la plus coûteuse du projet. Le créateur avait exigé « uniquement des réels d'essai ». Le premier Reel réellement publié est sorti sur son profil comme un Reel normal, muet.

| Cause | Correction |
|---|---|
| En envoi direct du fichier (« resumable »), Meta **accepte** les options réel d'essai et musique, puis les **ignore en silence**. La doc le dit à demi-mot (« Other parameters are not supported »). Le test du 1er décembre vérifiait seulement que Meta acceptait la demande, pas son effet, et le contrôle de la musique n'intervenait qu'après publication. | Dès qu'il y a un essai ou une musique, la vidéo est **toujours** fournie par une adresse web (fichier hébergé par Telegram), seule voie documentée. L'envoi direct ne sert plus qu'aux Reels sans option. Si l'adresse web échoue, rien n'est publié. |
| L'API ne dit pas si un Reel publié est un essai (aucun champ). | Après le premier réel d'essai, le bot demande au créateur de vérifier dans Instagram et bloque toute autre publication tant qu'il n'a pas répondu ✅. Sur ❌, tout passe en pause. |
| La musique peut ne pas être attachée. | Contrôle après chaque publication (`media_audio_type`) ; si la musique manque, le bot se met en pause et prévient. |

Leçons : un test qui vérifie « la requête est acceptée » ne prouve rien sur le résultat ; quand une contrainte est non négociable (ici « essai uniquement »), n'emprunter que la voie documentée et prévoir une confirmation humaine quand la machine ne peut pas vérifier.

### Pilotage complet par Telegram (5 décembre, soir)
Le créateur devait redemander plusieurs fois la même chose (modifier une légende) : les modifications avaient été ajoutées par petits bouts. Refonte en un seul menu sous chaque Reel : ✅ Publier · ❌ Refuser · 🔄 Autre idée, puis ✏️ Légende · 💬 Phrase (le bot demande le texte et prend le message suivant tel quel), 🎞 Clip, 🎵 Son (choix parmi les sons tendance), 🕐 Heure (créneau libre, heure tapée, ou publication immédiate). Un Reel reste modifiable après validation, jusqu'à sa publication. Un texte envoyé sans rien demander n'est plus pris d'office pour une tendance : le bot demande quoi en faire. En écoute directe, les Reels partent à l'heure exacte. Chaque geste est couvert par la simulation et a été rejoué sur une copie de la vraie mémoire du bot.

### La réserve des Reels jamais publiés (5 décembre, soir)
Le créateur tenait surtout aux Reels de la veille. Trois manques corrigés : (1) la réserve était écrasée chaque matin, elle accumule maintenant les Reels non publiés des jours précédents (40 au plus, bouton 🗑 pour en écarter) ; (2) on ne pouvait en programmer qu'un ou deux par soirée, faute de créneaux : ils se placent désormais toutes les 30 minutes après le dernier Reel prévu ; (3) le Reel sorti par erreur en Reel normal peut être republié en réel d'essai, après vérification par l'API que l'ancien a bien été supprimé (sinon doublon).

### ✅ = publication immédiate (5 décembre, 19 h)
Demande du créateur : quand il valide, le Reel doit partir tout de suite, attendre l'heure du créneau ne lui apporte rien. Réglage `publier_a_la_validation` : ✅ publie immédiatement, et un Reel non validé n'expire plus dans la journée (il rejoint la réserve le lendemain). Les Reels de la réserve ont aussi « 🚀 Publier maintenant ». Tant que le premier réel d'essai n'est pas confirmé, les Reels validés attendent, puis partent dès la réponse ✅.

### Étude complète du compte (5 décembre, soir)
Demande du créateur : que l'audit étudie tout, le texte sur la vidéo et les descriptions, réels d'essai compris. L'étude lit maintenant le texte à l'écran des 50 derniers Reels (au lieu de 25) et leurs légendes entières, ajoute les Reels publiés par le bot (identifiants gardés dans `logs/reels.csv`, donc réels d'essai compris même si la liste d'Instagram ne les renvoie pas), et décrit aussi la façon d'écrire les légendes. Limite dite clairement dans le message d'audit : la doc de Meta ne précise pas si la liste des publications contient les réels d'essai postés depuis l'appli ; le nombre de Reels réellement vus est affiché.

### Voix d'homme, vocabulaire de la salle, et premier portrait du compte (7 décembre)
- Retour du créateur sur des phrases reçues : « je suis un gars », il faut écrire « la seule qui craque pour moi » et non « le seul » ; et on ne dit plus « record » mais « PR ». Les consignes précisent maintenant qui parle (un homme d'une trentaine d'années, accords au masculin, la personne en face est une femme) et imposent le vocabulaire réel de la salle (PR, leg day, sèche, cheat meal), qui ne compte pas comme abréviation interdite. Essai réel : « Green flag : elle me demande mon PR avant mon prénom ».
- L'étude du compte a tourné : 14 Reels vus. Ton : autodérision de trentenaire sportif et casanier, langage très familier. Ses légendes : très courtes, 3 à 7 mots, presque jamais de question. Texte blanc sans-serif placé vers 60-75 % de la hauteur. Les formats selfie devant un mur blanc sont tous en bas de classement.
- Deuxième Reel publié le 5 décembre à 19 h 56 par adresse web : musique attachée (vérifié par l'API). Le créateur n'a pas encore répondu à la question « est-ce bien un essai ? » : toutes les publications attendent. Le rappel de cette question, avec ses boutons, est maintenant renvoyé à chaque validation en attente.

### Sans légende, et un garde-fou qui ne doit pas ressembler à une panne (7 décembre, matin)
- **Option sans légende** : sous ✏️ Légende, bouton « 🚫 Publier sans légende » (le Reel part avec la seule phrase sur la vidéo) ; `/legendes` bascule ce choix pour tous les Reels, la légende du bot étant gardée de côté pour pouvoir revenir en arrière. Sans légende, la garde anti-doublon par légende ne s'applique pas (rien à comparer) ; la marque « en cours » reste.
- **« Quand je valide, ça ne publie pas »** : le créateur l'a demandé deux fois alors que c'était déjà réglé. Cause réelle : le garde-fou des réels d'essai attendait sa réponse depuis deux jours, et la question, posée une seule fois, était remontée dans la conversation. Pour lui, cela ressemblait à une fonction cassée. Correction : dès qu'un Reel validé attend, le bot repose la question lui-même (au plus toutes les 20 minutes), avec le lien du Reel à vérifier et le nombre de Reels en attente ; à la réponse ✅, tout ce qui attendait part immédiatement, même validé depuis longtemps. Leçon : un blocage volontaire doit se dire lui-même, au moment où il bloque, sinon l'utilisateur y voit un bug.

### Les réels d'essai fonctionnent (7 décembre, 8 h 45)
Confirmation du créateur : le Reel publié le 5 décembre à 19 h 56 par adresse web est bien dans ses réels d'essai, avec la musique. La voie `video_url` est donc la bonne. Comme il n'arrivait pas à répondre à la question du bot sur Telegram (4 Reels validés attendaient), sa confirmation est inscrite dans les réglages (`essai_confirme`) : au passage suivant, le blocage est levé et tout ce qui attendait part, même validé depuis plusieurs heures.

### Bouton « Sans légende » sous chaque Reel (13 décembre)
L'option existait déjà, cachée derrière ✏️ Légende : le créateur ne l'a pas trouvée et l'a redemandée. Elle est maintenant directement sous chaque aperçu (🚫 Sans légende), et devient ↩️ Remettre une légende une fois choisie. Leçon : une option qu'il faut chercher derrière un autre bouton n'existe pas pour l'utilisateur.

### Le bot muet de 11 h à 16 h 30, et des échecs sans trace (14 décembre)
En relisant la mémoire du bot : deux Reels en échec (7 h 22 après deux tentatives, 14 h interrompu), et aucun enregistrement pendant tout un passage du veilleur (10 h 56 → 16 h 37). Cause probable de la coupure : une récupération du dépôt restée coincée au milieu (« rebase » interrompu) ; ensuite plus rien ne s'enregistre jusqu'à la fin du passage. Reproduit sur deux copies du dépôt, corrigé : le veilleur détecte et annule une récupération coincée avant chaque enregistrement, et se rabat sur une fusion en cas de conflit. Les raisons exactes des échecs n'étaient gardées nulle part (seulement dans un message Telegram) : elles vont maintenant dans `logs/erreurs.csv` (contexte, message, codes Meta), et dans le Reel concerné (`erreur`).

### « Il m'envoie tout le temps la même chose » (22 décembre)
Vérification faite, le créateur avait raison, et la cause était grave : **la veille des tendances tournait à vide depuis le premier jour**. Zéro compte suivi, zéro Reel analysé, zéro capture reçue. Le bot étiquetait pourtant ses idées « US » ou « FR ». Sur 199 phrases proposées en trois semaines, 18 commencent par « J'ai… » et 7 par « Green flag », et tout tourne autour de la salle, des soirées annulées et du célibat.

| Cause | Correction |
|---|---|
| La veille attendait que le créateur envoie des captures ; sans captures, elle ne faisait rien et ne le disait pas. | Chaque matin, Claude cherche sur le web (articles et rapports datés, jamais l'appli Instagram) les formats américains « une personne, une phrase ». Sans source datée, un format est jeté ; il expire au bout de 14 jours. |
| Aucun petit compte suivi. | Comptes de moins de 100 000 abonnés trouvés sur le web, puis vérifiés un par un par l'API officielle ; les comptes cités par ceux qui marchent s'ajoutent seuls. Un Reel est retenu si ses vues dépassent 2 fois l'audience du compte ou 2 fois sa moyenne, classé par interactions, et seulement s'il tient en une phrase. |
| Le bot ne se souvenait que des Reels **publiés**, pas des proposés. | Mémoire de tout ce qui a été proposé (reconstituée depuis l'historique). Le code refuse une même entame en 7 jours, une phrase trop proche d'une ancienne, et trop de fois le même thème par jour. S'il manque d'idées neuves, il en envoie moins. |
| Le bilan du dimanche prescrivait « Green flag au moins 1 fois par jour » (et même des Reels normaux, contre la règle). | Anciennes consignes effacées ; le bilan ne peut plus donner de quotas ni contredire les règles du créateur. |

Essai réel : 7 formats américains sourcés en 72 secondes, puis 10 phrases à partir de 7 sources différentes. Leçon : une étiquette (« US ») ne prouve rien ; montrer la source de chaque idée sous l'aperçu, et faire dire au bot quand une de ses sources est vide.

### Relecture complète du bot, à partir des vrais chiffres (22 décembre)
Constat : les Reels faits à la main par le créateur font 34 000 à 62 000 vues, ceux du bot 1 450 à 5 700. Et sur 199 propositions, il n'en a publié que 16. Le bot écrivait l'inverse de ce qui marche chez lui.

| Constat dans les chiffres | Changement |
|---|---|
| Son n°1 (62 215 vues, 2 635 partages) est un texte en deux temps de 20 mots. Le bot s'interdisait plus de 12 mots et supprimait les retours à la ligne. | Une phrase courte, ou deux temps séparés par une ligne vide (26 mots au plus). Lignes équilibrées, plus de mot seul. |
| Une question sur lui a fait 444 commentaires ; la vanne de salle pure plafonne à 2 000 vues. | Consignes réécrites à partir de ses résultats : autodérision, ego ironique, questions au public ; le sport comme décor. |
| Le clip était tiré au hasard, sans rapport avec le texte. | Claude a décrit les 19 clips (lieu, action, expression) ; il choisit celui dont l'attitude renforce la blague. |
| Son meilleur Reel est regardé 13 s pour une vidéo de 7,5 s (revu en boucle). | La durée est calée sur le temps de lecture, 5 à 9 s. |
| 183 propositions ignorées n'apprenaient rien au bot. | Ce qu'il choisit et ce qu'il ignore est transmis à Claude et au jury. |
| Une publication coupée finissait en échec (14 décembre, 14 h), par peur du doublon. | Le conteneur Meta est noté avant de publier : après une coupure, le bot demande à Meta s'il est sorti, sinon il publie ce même conteneur. |
| À la validation, le montage était refait pour rien. | La vidéo de l'aperçu est publiée telle quelle (environ 30 s de gagnées). Aperçus montés deux par deux. |

Modèle passé à Claude Opus 5.6. Leçon : lire les résultats avant d'ajouter des fonctions ; le problème n'était pas l'outil mais ce qu'on lui demandait d'écrire.

### Il a une copine, et une recherche plus large (22 décembre)
- **Problème** : le bot écrivait des blagues de célibataire (« ma vie amoureuse est en sèche ») alors que le créateur a une copine. **Cause** : son meilleur Reel et l'étude du compte parlaient de célibat, et la consigne écrite le jour même l'avait repris sans lui demander. **Solution** : consigne corrigée, et filtre dans le code (célibat, ex, rencontres, alcool) sur les textes et les légendes.
- **Problème** : toujours les mêmes idées. **Solution** : trois recherches web en parallèle sur des angles qui changent à chaque tour (neuf angles : couple, mèmes, trentaine, salle, questions au public…), refaites quand la dernière a plus de 3 h ; les formats les moins utilisés passent en premier.
- **Essai réel sur le Mac** : 19 formats trouvés, 13 nouveaux gardés en 86 s ; 10 textes, 9 tirés d'une tendance, chacun d'un format différent.
- **Leçon** : un fait sur la vie du créateur se demande, il ne se déduit pas de ses anciens Reels.

### Recherche tombée en panne sur GitHub (22 décembre, 19 h 57)
- **Problème** : 0 tendance trouvée, un seul Reel proposé le soir. `logs/erreurs.csv` : « Installation de Claude Code impossible ».
- **Cause** : la recherche lance quatre appels en même temps ; sur une machine GitHub neuve, chacun installait Claude Code, et les installations se gênaient. Reproduit sur le Mac : une sur quatre échoue. En plus, cette recherche vide était notée comme faite.
- **Solution** : une seule installation à la fois, trois essais, raison exacte gardée ; une recherche ratée est refaite au passage suivant.
- **Leçon** : sur le Mac, Claude était déjà installé, donc mon essai ne pouvait pas voir la panne. Tester aussi le départ sur une machine vide.

### Skills de la bibliothèque Claude et de GitHub (23 décembre)
Une « skill » est une fiche de méthode pour Claude. Le bot tourne seul sur GitHub : on ne les y installe pas, on reprend leurs bonnes idées dans ses consignes et son code. Lues sans rien exécuter ni installer.

| Source | Idée reprise |
|---|---|
| `social-media-skills` (bibliothèque Claude, 106 skills) | Démonter un Reel qui a marché : quel élément est indispensable, qui l'envoie à qui. Écarter une tendance déjà finie. |
| `Jakeschincariol/instagram-agent-skill` (GitHub) | Comparer un Reel à un Reel ordinaire du même compte (médiane, 3 fois plus), pas à la moyenne que le Reel lui-même gonfle. |
| `Virlo-AI/openshortform` (GitHub) | Écarter les vues sans likes (moins de 0,5 %), sans doute achetées. |
| `comedy-writing` (alex_plug_in, GitHub) | Le mot drôle en tout dernier, rien après. |
| `sergebulaev/instagram-skills` (GitHub) | Pas d'appel à commenter ou à taguer : ces Reels seraient moins montrés. |

- **Vu dès le premier passage sur GitHub** (10 h 57) : la veille a trouvé 2 nouveaux Reels à une phrase, mais la même blague republiée trois fois par un compte comptait pour trois sources, et le bot oubliait d'un jour à l'autre quels Reels il avait déjà imités. Corrigé : une phrase = une source, utilisée deux fois au plus (quatre pour un format).
- **Écarté** : les programmateurs de publication (le bot publie déjà, en essai, par l'API officielle), les outils de récupération automatique d'Instagram (risque pour le compte), les outils payants, les styles d'humoristes connus.
- **Leçon** : une skill utile donne une méthode précise ; la plupart répètent des généralités.

### « Améliore tout » : la relecture du 24 décembre
Point de départ : sur 229 Reels proposés, 16 publiés, et plus un seul geste sur Telegram depuis le 18 décembre. Dix aperçus à ouvrir et à valider un par un chaque matin, c'est trop de travail. Et en regardant les Reels image par image, deux défauts que personne n'avait signalés.

| Constat, mesuré | Changement |
|---|---|
| **Couleurs grises.** Ses vidéos d'iPhone sont en HDR ; le bot les mettait dans un fichier ordinaire sans convertir les couleurs. Selon l'écran : peau pâle, image terne. | Table de couleurs relevée sur le rendu d'Apple lui-même (écart avec Apple : 36 avant, 4 après). Le Reel sort avec les couleurs qu'il voit sur son iPhone. |
| **Texte sur le visage dans un montage sur deux**, enseignes écrites à l'envers dans un sur trois. Le bot mesurait le visage une seule fois par clip, sur une seule image. | Une fiche par clip : position de la tête du début à la fin, mots visibles dans le décor. Sur 60 montages : 0 texte sur le visage, 0 enseigne à l'envers. |
| **Une vidéo sans rapport avec le texte** (« Moi qui reprends un café » sur un terrain de padel) : les premiers textes servis prenaient les vidéos des suivants. | Claude donne cinq choix par texte, et le bot cherche la répartition qui contente les dix. À l'essai suivant : dix sur dix. |
| **Le jury notait au hasard** : comparé aux vraies vues de 27 textes, ses notes n'avaient aucun rapport avec le succès. | Deux jurys (« je l'envoie à qui ? » et « est-ce que je m'arrête ? »), notes sur 100. Lien avec les partages réels : 0,45. Petit échantillon, à revérifier. |
| **Dix décisions par matin.** | Un seul message qui sonne : le tableau du jour. On touche les numéros, puis 🚀 Tout de suite ou ⏱ Étaler. 🤖 Choisis pour moi prend les 3 mieux notés. |
| Ajouter une vidéo demandait le Mac, un dossier et GitHub Desktop. | Il envoie la vidéo sur Telegram : elle devient un clip. Avec une phrase en légende : un Reel prêt. En réponse à un aperçu : ce Reel l'utilise. |
| Une phrase à lui devait remplacer celle d'un autre Reel. | Il écrit une phrase : le bot en fait un Reel avec la vidéo et la musique qui vont avec. |
| Le bot n'apprenait rien quand il corrigeait un texte. | Chaque phrase réécrite devient une leçon (avant / après) pour les suivantes. |
| Un Reel qui marchait passait inaperçu. | Alerte à 24 h quand un Reel dépasse nettement l'ordinaire, avec un bouton pour préparer la suite. |

- **Pilote automatique** (`/pilote`) : le bot publie seul ses 3, 5 ou 10 préférés, bien espacés. **Éteint d'office** : publier sans son accord, c'est à lui de le décider.
- **Vidéos et dépôt public** : ses vidéos sont rangées dans un dépôt que tout le monde peut voir. Le bot le lui dit et attend son oui avant la première.
- **Écarté** : mesurer le visage avec un logiciel spécialisé (téléchargement en plus, panne possible) ; Claude le fait déjà bien. Refaire les 19 clips depuis les originaux : gain de couleur presque invisible pour 100 Mo de plus.
- **Leçon** : regarder le résultat final avec les yeux du public. Tous les tests passaient depuis trois semaines, et les couleurs étaient fausses. Et quand quelqu'un ne se sert plus d'un outil, compter ses gestes avant d'ajouter des fonctions.

### « Il va bien chercher des phrases trending ? » (24 décembre, après-midi)
La question revenait. Oui, le bot cherchait ; mais il cherchait mal, et rien ne le montrait.

- **Mesure** : à 13 h 26, 19 tendances trouvées, 2 gardées, aucune phrase chez les petits comptes. En rejouant la recherche : 20 tendances, mais 2 ou 3 seulement avec leur phrase exacte. Le reste était des descriptions (« aucun exemple dans l'extrait consulté »).
- **Cause** : Claude avait le droit de chercher sur le web, pas d'ouvrir les pages. Il ne voyait que les extraits du moteur de recherche.
- **Solution** :
  - il ouvre les pages, sauf Instagram, Threads et Facebook (règle du créateur) ;
  - chaque matin, il lit d'abord un classement mis à jour en continu, qui compte les créateurs reprenant chaque phrase ;
  - une tendance sans sa phrase exacte, dépassée, ou déjà connue sous un autre nom est refusée, et la raison est notée ;
  - une phrase sans date récente passe en « valeur sûre », limitée à une idée sur cinq ;
  - une phrase jamais servie passe avant celles déjà utilisées ;
  - recherche de petits comptes doublée tant qu'on en suit moins de 80, vérification 25 par 25 à chaque passage, plus une centaine de comptes trouvés ce jour-là ;
  - si la couverture d'un Reel n'affiche pas le texte, le bot regarde une image de la vidéo.
- **Ce que le créateur voit** : sous chaque vidéo, la phrase d'origine, ses vues et un lien « voir » ; dans le tableau, combien de Reels viennent d'une tendance et l'heure de la recherche.
- **Résultat de l'essai réel** : 17 phrases gardées sur 29, et 8 Reels sur 10 écrits à partir d'une tendance identifiée.
- **Piège évité** : une page affichait « 24 décembre » dans son code, mais son relevé datait du 20 novembre. Il faut lire la date écrite à côté des chiffres.
- **Leçon** : quand quelqu'un repose la même question, il ne demande pas une fonction de plus. Il dit qu'il ne voit pas le travail, ou que le résultat ne le prouve pas. Mesurer d'abord, puis rendre la preuve visible.

### La première nuit de la nouvelle recherche (25 décembre)
Les 10 Reels du matin partaient tous d'une vraie phrase tendance. Mais la mémoire du bot, relue ligne par ligne, montrait trois pertes silencieuses.

| Ce que la nuit a montré | Cause | Ce qui a changé |
|---|---|---|
| 42 Reels de petits comptes repérés entre 18 h 26 et 21 h 26, aucun lu. | Le bot les notait « vus » avant de les faire lire. Claude ne répondait pas (sans doute la limite de l'abonnement, partagée avec le travail fait sur le Mac), et l'échec n'était écrit nulle part. | Un Reel n'est noté « lu » qu'une fois lu. Si Claude est absent, il attend son retour. Chaque échec laisse sa raison dans `logs/erreurs.csv`. |
| 12 comptes suivis ont disparu, dont un qui avait déjà donné trois phrases. | La liste s'arrêtait à 120 et jetait les plus anciens, bons ou pas. | 200 par pays. S'il faut faire de la place, seuls partent ceux qui n'ont rien donné, jamais ceux que le créateur a ajoutés. |
| Deux Reels du même jour avec la même musique, chaque jour depuis le 22 décembre. | Les textes sont écrits en deux moitiés en même temps : aucune ne sait ce que l'autre a choisi. | Claude donne trois musiques par Reel, dans l'ordre ; le bot prend la première encore libre ce jour-là. |

- **Trouvé en cherchant plus loin** : si Claude était absent vers 7 h, le bot abandonnait après trois essais, donc une journée sans Reels. Il réessaie maintenant à chaque passage, prévient une seule fois, et fait pareil pour le bilan du dimanche.
- **Tri plus juste** : un Reel moins vu que l'ordinaire de son propre compte n'est pas un succès, une phrase en hindi n'est pas une tendance américaine, et un même compte ne donne que deux phrases à la fois.
- **Essais** : 224 vérifications. En les écrivant, j'ai rempli le disque du Mac (116 dossiers temporaires, 15 Go). Ils s'effacent maintenant tout seuls.
- **Leçon** : « fait » ne s'écrit qu'après avoir réussi. L'erreur avait déjà été commise le 5 décembre, ailleurs dans le bot : une leçon n'est retenue que si on relit tout le programme avec elle. Et une fonction neuve se juge le lendemain matin, sur ce qu'elle a vraiment produit.

## Chiffres semaine par semaine

| Semaine | Abonnés | Reels publiés | Vues moyennes à 24 h | Décisions de la semaine |
|---|---|---|---|---|
| 2026-S49 | 11507 | 0 | 0 | pas assez de données, réglages inchangés |
| 2026-S50 | 12582 | 8 | 2074 | Priorité absolue : publier vraiment 10 Reels par jour sur les créneaux prévus. Cette semaine, seulement 9 Reels sont sortis, à 08:56, 13:21, 19:56 et 23:03. Il faut vérifier la file de publication avant d'ajuster quoi que ce soit d'autre. ; Ne plus rien publier après 22:30 : les 2 Reels de 23:03 font 1 869 vues en moyenne, en dessous de la moyenne. ; Faire plus de « casanier qui fuit les sorties » : dire oui pour annuler, préférer la séance ou le plaid à la soirée. C'est le thème le plus partagé (9 et 5 partages) : viser 3 Reels par jour sur cet angle, avec des variantes. |
| 2026-S51 | 12820 | 6 | 2874 | D'abord, appliquer le planning. On a publié environ 1 Reel par jour au lieu de 10, souvent groupés : 4 à 08:56 le 07/12, puis 2 à 23:03. Ces Reels se concurrencent entre eux. Objectif : 1 Reel par créneau, jamais 2 dans la même heure. ; Faire plus de Reels sur le thème du casanier assumé : sortie annulée, excuse pour rester chez soi, préférer sa séance ou son canapé à une soirée. Objectif : 3 Reels par jour sur ce thème, c'est celui qui fait partager. ; Refaire du « Green flag : » au moins 1 fois par jour, avec une chute qui arrange le créateur (« elle… avant moi »). La version gentille (attendre la fin de ma série) n'a fait que 1 639 vues et 0 partage. |
| 2026-S52 | 13423 | 4 | 2998 | Partir d'abord du couple et de la vie d'adulte : une petite scène vécue cette semaine, avec un détail précis (les pieds glacés, les règles du jeu de société). ; Garder le sport en décor ou en détail, comme la montre à 160 bpm. Couper les textes qui demandent de connaître la salle : PR, séries, matériel de récupération. ; Privilégier la mauvaise foi ou la petite lâcheté que tout le monde partage. Avant de valider, savoir à qui on l'enverrait : sa copine, son mec, le pote qui n'écoute jamais les règles. |
