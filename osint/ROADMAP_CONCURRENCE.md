# TrackEye OSINT — étude concurrentielle et feuille de route

> Destinataire : Claude (ou tout développeur) qui reprend le code de `osint/`.
> Rédigé le 6 décembre 2026, à partir de l'état réel du dépôt (branche `trackeye-osint`, tests verts) et de recherches web sur les sept services cités par l'auteur, plus les références du métier.
> Lis ce document en entier avant de toucher au code. Il dit **quoi construire, dans quel ordre, et comment prouver que c'est mieux**.

---

## 0. Le verdict, sans détour

1. **On ne battra pas ces services sur le volume de données.** Quatre des sept (OathNet, OpenArchiveX, GhostEye, en partie Indicia et DuckINT) vendent surtout l'accès à des **bases de fuites et à des logs d'infostealers**. OpenArchiveX annonce plus de 950 milliards de lignes. Reproduire ça veut dire détenir et redistribuer des données personnelles volées. En France c'est du recel (art. 321-1 du Code pénal) et une violation frontale du RGPD. **Ce n'est pas une option, et ce n'est pas négociable.**
2. **On peut les battre sur tout le reste, et c'est là que se trouve un outil professionnel « jamais vu ».** Aucun de ces sept services ne livre un dossier **vérifiable** : ils renvoient des listes de comptes probables, sans capture de la page, sans chaîne de preuve, sans gestion des contradictions, et tournent sur le serveur de quelqu'un d'autre qui voit vos cibles. TrackEye a déjà une base que ces services n'ont pas : provenance par observation, statuts *observed / lead / input*, pièces jointes SHA-256, export vérifiable sur un autre ordinateur, version expurgée, tout en local.
3. **Le positionnement à tenir :** *le poste d'enquête OSINT local qui transforme des recherches en un dossier qu'un enquêteur, un avocat ou un policier peut vérifier lui-même.* Recherche large comme Fingerprint/OSINT Industries, rigueur de preuve comme Hunchly, graphe comme Maltego, rien qui quitte la machine sans qu'on le choisisse.

Chaque fonctionnalité ci-dessous doit servir ce positionnement. Si une idée ajoute du volume sans ajouter de vérifiabilité, elle passe après.

---

## 1. Les sept services cités

Les chiffres viennent surtout des sites des éditeurs et d'annuaires d'outils, souvent des pages promotionnelles. Ils sont **annoncés, pas mesurés**.

| Service | Ce que c'est | Point fort réel | À reprendre (en mieux) | À ne pas reprendre |
|---|---|---|---|---|
| **Fingerprint.to** | SaaS freemium : pseudo (~750 sites annoncés), email (~200 services), téléphone (65+), recherche de personne par nom. Jetons : Max 2 500 jetons / 100 $ par mois. | **Deep Search** : découverte récursive, chaque pseudo trouvé relance une recherche. Cartes de profil, filtres, export. | Le pivot récursif automatique, avec un budget et une profondeur. Les cartes de profil. | La promesse implicite « compte trouvé = personne trouvée ». Fingerprint lui-même ne confirme pas l'identité. |
| **DuckINT** (duckint.cc, sans doute le « Duckinet » cité) | Plateforme OSINT/CSINT gratuite avec plans : recherche universelle, historique, résultats sauvegardés, API Pro, contrôle de fuites, pseudo, IP/DNS/WHOIS, EXIF, analyseur de logs. | Une seule barre de recherche, historique, crédits décomptés seulement si un résultat sort. | L'historique des recherches par dossier, l'idée « pas de résultat = pas de coût » appliquée aux quotas d'API (Brave/Serper). | — |
| **OSINT Industries** | Le leader commercial (Londres). Email et téléphone → comptes liés, plus pseudo, nom, wallet. Environ 400 modules email, 90 téléphone, 400 pseudo d'après un revendeur. De 19 à 99 £ par mois, accès après vérification du client. | Couverture email/téléphone très large et résultats « no storage ». | Le niveau d'exigence : un module par service, chacun testé. La présentation en frise chronologique des comptes (dates de création). | Le modèle fermé. Ne pas utiliser leur service ni leurs résultats pour construire TrackEye (voir §6). |
| **OathNet** | API de recherche dans les fuites et logs d'infostealers, avec surveillance (alertes email/Discord/webhook) et quelques lookups (IP, Steam, Xbox, Discord, Roblox, Holehe, GHunt). SDK Python/Node/Go non officiels. | La **surveillance** : on enregistre une cible, on est prévenu quand elle réapparaît. | La surveillance, appliquée aux sources publiques d'un dossier (voir P1-4). | Le contenu des logs d'infostealers (identifiants, cookies, mots de passe). |
| **GhostEye.org** | Panneau de modules : fuites, HIBP, empreinte téléphone/email, WHOIS, VirusTotal, GitHub, Discord, Telegram, et des modules « Private Dox » et « Stealer Logs ». Opérateur inconnu. | Le catalogue tient sur un écran. | Rien de spécifique que TrackEye n'ait déjà, sauf les lookups Discord/Telegram. | Les modules de doxxing. Un outil qui affiche « Dox » ne sera jamais pris au sérieux par un tribunal ni par une université. |
| **Indicia.app** | SaaS (Aevant LLC) pour enquêteurs, à partir de 1 $ par recherche : recherche de personne, Discord, Roblox, fuites, 39+ sources, et surtout **un agent** qui mène l'enquête et **un serveur MCP** pour Claude/Cursor. | L'enquête conduite par un agent, et l'ouverture aux assistants IA via MCP. | Un **serveur MCP local** pour TrackEye, et un mode « enquête assistée » où l'agent propose les pivots mais où l'humain valide (voir P1-5). | Laisser l'agent conclure seul. Leur propre documentation dit que les résultats peuvent être faux ou périmés. |
| **OpenArchiveX** | Moteur de recherche de fuites : email, pseudo, téléphone, IP, ID Discord, 950 milliards de lignes annoncées, Telegram/Discord OSINT, API REST. Domaine très récent, score de confiance de 14/100 chez un éditeur antivirus, accusations d'arnaque évoquées par l'équipe elle-même. | Volume brut. | Rien. | Tout. Ne pas l'intégrer, même comme lien. |

**Ce que dit ce tableau :** le marché se divise en deux. D'un côté des **agrégateurs de comptes** (Fingerprint, OSINT Industries, Epieos), de l'autre des **vendeurs de fuites** (OathNet, OpenArchiveX, GhostEye). Aucun des deux ne livre une enquête vérifiable. C'est le trou à occuper.

---

## 2. Les références que l'auteur n'a pas citées et qui comptent plus

| Outil | Pourquoi il compte pour TrackEye |
|---|---|
| **Epieos** | Le standard pour l'email : compte Google lié (ID public, photo, avis Maps), 140+ services. TrackEye n'a aucun module Google. |
| **GHunt** (open source) | Email ou Gaia ID → compte Google. Instable depuis 2024 d'après le toolkit Bellingcat, et il faut un compte Google de recherche dédié. À intégrer en option désactivée par défaut, comme Holehe. |
| **Maltego** | La référence du graphe d'enquête avec « transforms ». TrackEye a déjà le graphe et le pivot par clic : il lui manque des types d'entités normalisés et une API de modules. |
| **SpiderFoot** (open source) | 200+ modules d'automatisation, auto-hébergé. Montre qu'une architecture à modules déclaratifs passe à l'échelle. Bonne source d'idées de modules, licence MIT. |
| **Hunchly** | Capture automatique de chaque page visitée pendant l'enquête, avec horodatage et hash. **C'est la fonctionnalité qui manque le plus à TrackEye**, et aucun des sept services ne l'a. |
| **Berkeley Protocol** (ONU / UC Berkeley) | Standard international des enquêtes numériques en sources ouvertes : enquête en ligne, évaluation, collecte, **préservation**, vérification, analyse. Aligner TrackEye dessus et le dire dans le README, c'est ce qui le rend défendable à l'université et devant un service de police. |
| **Bellingcat Online Investigation Toolkit** | Catalogue tenu à jour d'outils et de leurs limites. À utiliser pour enrichir la branche Framework. |

---

## 3. Où en est TrackEye (état vérifié du code)

Fichiers lus : `README.md`, `REVIEW_BRIEF.md`, `osint_app/store.py`, liste des modules de `osint_app/scans/`. Les tests (`python -m unittest discover -s tests`) passent.

### Déjà meilleur que les sept services

- **Provenance par observation** (`store.py` : `_obs`, statuts *observed/lead/input/legacy*) : chaque fait dit où, quand, par quel scan.
- **Décisions motivées** sur les relations (`decide`, raison obligatoire, gardée dans la chronologie).
- **Pièces jointes adressées par SHA-256**, archive `.zip` réimportable avec vérification, version expurgée avec aperçu.
- **Honnêteté des résultats** : « INCOMPLETE » quand une source bloque, deux moteurs sur la même URL ne comptent pas comme deux confirmations.
- **Crypto rigoureuse** : montants entiers, jetons identifiés par réseau + contrat, repérage des exchanges.
- **Local et verrouillé** : 127.0.0.1, protection DNS rebinding, cookie de session, sources sensibles désactivées par défaut.
- Modules Person/Handles (pseudos qui ne ressemblent pas au nom) : rare, même chez les payants.

### Corrigé le 6 décembre 2026 (après un test réel : le compte Instagram d'un ami n'était pas trouvé)

- **Instagram, Facebook, Threads, LinkedIn, Reddit** montrent hors connexion la même page vide (ou un 403) qu'un compte existe ou non. Sherlock déclarait donc Instagram « trouvé » pour n'importe quel pseudo, puis la vérification le classait « faux positif » pour n'importe quel pseudo aussi. Maigret, lui, se faisait refuser (429). Résultat : Instagram n'était jamais trouvé de façon fiable. Nouveau `scans/indexed.py` : on cherche le profil dans l'index Google/Brave, on n'accepte que l'URL exacte du profil (ou un post de ce compte), on lit le nom, les abonnés et la bio dans le résultat. Les annonces de Sherlock et Maigret pour ces sites sont ignorées.
- **Toutes les recherches web échouaient en silence avec une clé Serper gratuite** : l'appli demandait 20 résultats, ce que le plan gratuit refuse. Les mentions web, les dorks et la recherche de personne revenaient vides. `net.search_serper` demande maintenant 10 résultats par page.
- Nouveau tableau **Major platforms** en fin de scan Username : trouvé / absent / impossible à vérifier, pour 15 grands réseaux. « Absent » n'est jamais affiché quand la vérification n'a pas pu se faire.
- Les tests de `tests/test_indexed.py` couvrent ces trois points (56 tests en tout).

Limite qui reste : un compte récent ou privé peut ne pas être dans l'index. TrackEye le dit, mais ne peut pas le trouver sans connexion. Piste suivante : laisser l'utilisateur ouvrir le profil dans son propre navigateur connecté et rattacher la capture au dossier (P0-1).

### Fait le 6 décembre 2026 : Deep Search (le saut de niveau)

Nouveau module **Deep Search** (`scans/deep.py`), devenu le point d'entrée de la page d'accueil pour un pseudo ou un email :
- **P1-1 pivot récursif contrôlé** : fait. Seules les valeurs *observées* sur un profil deviennent des rebonds (jamais un *lead*), 1 à 3 niveaux, budget de 12 par défaut, rebonds restants proposés en un clic. Chaque rebond est un vrai scan du dossier, avec sa propre provenance.
- **P1-2 corrélation d'avatars** : fait (`identity.py`, dHash 64 bits, avatars plats ignorés, téléchargements limités aux hôtes publics).
- **P0-3 score expliqué** : fait pour les identités (chaque indice et son poids). Les poids restent à calibrer sur le banc d'essai (P0-4).
- **P0-2 contradictions** : fait à l'intérieur d'une identité (noms, lieux). Pas encore de décision motivée dans la vue Dossier.
- **P1-3 dates tirées des identifiants** : fait pour Discord, X et TikTok (`idtime.py`, vérifié sur l'exemple officiel Discord) et **chronologie des comptes**.
- **P0-1 capture locale** : fait pour les profils principaux (capture d'écran par le navigateur en headless, profil vide, SHA-256 dans les pièces jointes, section dans le rapport). Reste : le HTML/WARC et la capture de *chaque* page lue.
- **Lecteur navigateur** : Instagram, Threads et Facebook sont maintenant lus en affichant la page dans le navigateur local quand l'index Google ne les connaît pas. Un compte trop récent pour être indexé est donc trouvé.
- 75 tests hors réseau.

Essai réel (`natgeo`, 1 niveau) : 2 minutes, 3 rebonds, 69 comptes confirmés, une identité « high » de 10 comptes (même photo, même nom, même bio), un conflit de lieu détecté, 4 captures dans le dossier.

### Ce qui manque (classé par impact)

1. **Aucune capture locale des pages** : quand un profil disparaît, la preuve disparaît. Seule une capture urlscan distante existe (`scans/network.py`).
2. **Pas de pivot récursif automatique** : le pivot existe au clic seulement.
3. **Pas de détection de contradictions** : deux âges, deux villes, deux pays pour la même cible ne sont pas signalés comme conflit.
4. **Pas de corrélation d'avatars** : la même photo de profil sur deux comptes est l'un des meilleurs indices de même titulaire, et elle n'est pas exploitée.
5. **Pas de dates de création déduites des identifiants** : les ID Discord, X/Twitter et Instagram/TikTok contiennent un horodatage, calculable hors ligne.
6. **Pas de module Google** (Epieos/GHunt), **ni Discord, ni Telegram**.
7. **Pas de surveillance** d'un dossier dans le temps.
8. **Pas d'API de modules** : ajouter une source veut dire modifier le cœur.
9. **Pas de banc d'essai** : rien ne permet de dire « TrackEye trouve mieux » avec un chiffre.
10. Crypto : pas de Solana ni de LTC/XRP (liens seulement).

---

## 4. Feuille de route

Règles pour chaque tâche : un test hors réseau dans `tests/`, le README mis à jour, aucune donnée de fuite, aucune nouvelle dépendance lourde sans raison écrite. Termine une priorité avant d'attaquer la suivante.

### P0 — Ce qui fait de TrackEye un outil de preuve

**P0-1. Capture locale de chaque page lue (le « Hunchly intégré »).**
- Nouveau `osint_app/capture.py`. Pour toute URL marquée *observed*, enregistrer : le HTML brut tel que reçu, les en-têtes HTTP, l'heure UTC, l'URL finale après redirections, et une capture d'écran.
- Capture d'écran **sans nouvelle dépendance** : le lanceur trouve déjà Edge/Chrome/Chromium. Utiliser `<navigateur> --headless=new --disable-gpu --screenshot=<fichier> --window-size=1280,2000 <url>` dans un profil temporaire jetable. Si aucun navigateur, HTML seul, et le dire.
- Stocker via `store.add_file` (SHA-256 déjà géré) et lier le fichier à l'observation (nouvelle colonne `capture_sha` sur `observations`, migration dans `_migrate`).
- Option : export WARC (format des archives web) si `warcio` est installé.
- Respecter le réglage existant : rien n'est visité sans accord pour le module Domain.
- Critère : l'export d'un dossier contient, pour chaque fait *observed*, la page telle qu'elle était. Test : une observation avec capture survit à l'aller-retour export/import et le hash est vérifié.

**P0-2. Contradictions et corroboration.**
- Dans la fiche Identity, par champ (nom, âge/année de naissance, ville, pays, langue) : si deux sources indépendantes donnent des valeurs incompatibles, afficher un **conflit** et le garder ouvert tant que l'utilisateur ne l'a pas tranché avec une raison (même mécanisme que `decide`).
- Indépendance = domaines différents **et** pas de lien de copie évident (ex. Linktree qui reprend Instagram ne compte pas comme deux sources).
- Critère : test avec deux observations « Oslo » et « Lyon » → un conflit ouvert ; après décision, il apparaît dans la chronologie et dans le rapport.

**P0-3. Score de confiance expliqué, pas magique.**
- Chaque lien cible → compte reçoit un score dont **chaque point est justifié** par un indice nommé (pseudo identique, avatar identique, lien sortant réciproque, même ville, même date de création à quelques jours près…). L'interface montre la liste des indices, pas seulement le nombre.
- Les poids actuels de `handles.py` sont faits à la main : les garder, mais les calibrer avec le banc d'essai (§5) et documenter le résultat.

**P0-4. Banc d'essai reproductible (voir §5).** Sans lui, aucune affirmation « meilleur que X » n'est permise.

### P1 — Ce qui fait passer devant les agrégateurs

**P1-1. Pivot récursif contrôlé (équivalent du Deep Search de Fingerprint, en mieux).**
- Depuis une cible : chaque pseudo, email, lien ou wallet **observé** (jamais un *lead*) devient une cible de rang 2, puis 3. Profondeur max réglable (défaut 2), budget de requêtes affiché, arrêt possible.
- Chaque pivot est une relation avec sa justification. Les pivots de rang ≥ 2 sont marqués « hors cible initiale » et ne remontent pas dans la fiche Identity sans validation.
- Garde-fou : ne jamais pivoter vers une personne tierce trouvée dans une liste d'abonnés ou de contacts.

**P1-2. Corrélation d'avatars.**
- Hash perceptuel (dHash 64 bits) avec Pillow + numpy, déjà présents. Comparer tous les avatars du dossier, distance de Hamming ≤ 6 → indice « même image ».
- Écarter les avatars par défaut des plateformes (liste de hashes connus à constituer).
- Ne télécharger un avatar que si le réglage « contenu distant » le permet.

**P1-3. Dates tirées des identifiants (hors ligne, gratuit).**
- Discord : `(id >> 22) + 1420070400000` ms. X/Twitter : `(id >> 22) + 1288834974657` ms. TikTok (ID de vidéo) : `id >> 32` = secondes Unix. Vérifier chaque formule sur des ID publics avant de l'ajouter ; ne pas en inventer pour les plateformes dont le format n'est pas documenté.
- Afficher « compte créé vers le … (déduit de l'ID) » avec le statut *lead* calculé. Tests unitaires avec des ID publics connus.
- Ajouter une **frise chronologique des comptes** de la cible : qui a été créé en premier dit souvent quel pseudo est l'original.

**P1-4. Surveillance d'un dossier.**
- Relancer à intervalle choisi les scans *observed* d'un dossier, comparer avec l'état précédent (profil supprimé, bio changée, nouveau lien, nouvelle transaction du wallet) et inscrire chaque changement dans la chronologie, capture à l'appui (P0-1).
- Notification locale seulement (toast dans l'interface, éventuellement notification système). Pas de webhook vers l'extérieur par défaut.

**P1-5. Serveur MCP local et enquête assistée.**
- Exposer les scans et la lecture du dossier comme outils MCP (`stdio`), pour que Claude Desktop ou Claude Code puisse conduire une enquête sur TrackEye. Indicia le fait en SaaS ; le faire en local est un vrai avantage.
- L'agent **propose** des pivots et des hypothèses ; seules les actions de l'humain créent des faits confirmés. Chaque action de l'agent est journalisée dans la chronologie avec la mention « agent ».

**P1-6. Nouveaux modules, dans cet ordre.**
1. **Google** (comme Epieos) : à partir d'un email, ID Gaia, photo, avis Maps publics. Via GHunt en option, désactivé par défaut, compte de recherche dédié obligatoire, avertissement clair.
2. **Discord** : ID → date de création (P1-3), invitations publiques `discord.gg` trouvées sur les profils → nom et taille du serveur via l'API publique d'invitation.
3. **Telegram** : `t.me/<pseudo>` (nom, bio, photo), canaux publics via l'aperçu `t.me/s/<canal>`.
4. **Recherche d'image inversée** : liens préremplis Google Lens, Bing, Yandex, TinEye pour chaque avatar et chaque photo du dossier (on ouvre, on ne scrape pas).
5. **Wayback CDX** pour chaque profil trouvé : versions archivées, premier passage connu.
6. **Solana** (RPC public) dans `crypto.py`, puis LTC.

**P1-7. Architecture de modules déclarative.**
- Un module = un fichier qui déclare : nom, types d'entrée, types de sortie, sources contactées, sensible ou non, quota. Le cœur les découvre seul. Sert les contributions et le projet universitaire (schéma clair). S'inspirer de SpiderFoot (MIT) pour la forme, pas du code copié sans attribution.

### P2 — Finition professionnelle

- **Rapport** : sections alignées sur le Berkeley Protocol (collecte, préservation, vérification, analyse), annexe des hashes, méthodologie générée à partir des scans réellement lancés, liste des sources contactées.
- **Journal d'opsec** : quelles requêtes sont parties vers quels hôtes, depuis quelle IP publique (affichée), avec possibilité de passer par un proxy/Tor configuré.
- **Rate limiting par source** et reprise automatique : une source bloquée est réessayée plus tard au lieu d'être perdue.
- **Profil d'empreinte de la cible** : heures d'activité déduites des dates de publication visibles, langues, fuseau horaire probable (toujours en *lead*).
- **Interface débutant** : un assistant « victime d'arnaque » en 5 étapes qui produit directement le dossier à joindre à la plainte (Pharos, police, IC3), en réutilisant la branche *Report a scam*.

---

## 5. Le banc d'essai : comment prouver qu'on est meilleur

C'est ce qui distinguera TrackEye de tous les outils du tableau, qui publient des volumes et des vitesses mais aucun test comparable.

- `tests/bench/` : des **scénarios figés** construits uniquement à partir de pages publiques sauvegardées de personnes consentantes (l'auteur, l'ami, des comptes de test créés exprès) ou de **pages fictives** servies par un petit serveur local. Jamais de tiers non consentant.
- Scénario principal : une **enquête sur un faux site marchand** (domaine récent, wallet de paiement, pseudo du vendeur sur 3 réseaux, une photo réutilisée, un numéro), du premier signalement au dossier vérifié sur un autre ordinateur.
- Mesures, à afficher dans le README :
  - **rappel** : part des faits attendus retrouvés ;
  - **précision** : part des comptes proposés qui sont vraiment la cible ;
  - **contradictions détectées** / contradictions plantées ;
  - **temps jusqu'à la preuve** : minutes entre la saisie et un fait *observed* avec capture ;
  - **vérifiabilité** : l'archive importée ailleurs reproduit-elle chaque fait, hash compris (oui/non) ;
  - **fuites d'information** : nombre d'hôtes contactés sans accord (objectif : 0).
- Tous les tests du banc tournent hors réseau en CI (pages fictives) ; une variante « live » optionnelle tourne sur les comptes de test réels.

---

## 6. Règles à ne jamais enfreindre

1. **Aucune donnée de fuite brute** : pas de mots de passe, cookies, logs d'infostealers, ni de lignes de bases volées. Seulement le nom des fuites et les types de données exposées, comme aujourd'hui.
2. **Ne pas intégrer** OpenArchiveX, ni les modules « Dox » / « Stealer Logs » de GhostEye. OathNet seulement si son usage reste limité aux noms de fuites et à des sources légitimes, derrière le réglage « sources sensibles », et après lecture de leurs conditions.
3. **Conception indépendante** : ne pas copier le code, les textes, les listes de modules ou les résultats d'un service commercial. Ne pas se servir de leurs comptes ou de leurs sorties pour construire ou calibrer TrackEye. Le rapport précédent (GPT) affirme qu'OSINT Industries interdit explicitement cet usage dans ses conditions (§11) ; je n'ai **pas pu le vérifier** (leur page de conditions renvoyait une erreur 404 au moment de la recherche). Dans le doute, appliquer la règle quand même.
4. **Rien ne quitte la machine sans accord visible**, y compris dans les nouveaux modules (captures, avatars, surveillance).
5. **Un compte trouvé est une piste**, jamais une identité. L'interface et le rapport doivent toujours le dire.
6. Usage limité aux cibles qu'on a le droit d'étudier, rappelé à l'ouverture d'un dossier (case à cocher « base légale / motif de l'enquête », gardée dans la chronologie : c'est aussi ce que le RGPD attend).

---

## 7. Ordre de travail conseillé à Claude

1. P0-1 capture locale → P0-2 contradictions → P0-4 banc d'essai minimal (2 scénarios fictifs) → P0-3 score expliqué calibré sur le banc.
2. P1-3 dates d'ID et frise (rapide, gros effet) → P1-2 avatars → P1-1 pivot récursif → P1-6 modules → P1-4 surveillance → P1-7 architecture → P1-5 MCP.
3. P2 au fil de l'eau.

À chaque étape : tests verts, README à jour, une phrase dans le README qui dit ce qui a été mesuré sur le banc. Pas de « meilleur que X » sans chiffre.

---

## Sources

- Fingerprint.to : [fingerprint.to/osint](https://fingerprint.to/osint), [blog vs OSINT Industries](https://fingerprint.to/blog/fingerprint-vs-osint-industries-alternative-for-username-osint), [osinttools.io](https://osinttools.io/tools/fingerprint-to/)
- DuckINT : [duckint.cc](https://duckint.cc/)
- OSINT Industries : [osintverse.com](https://osintverse.com/integrations/osint-industries), [osint-s.com](https://osint-s.com/tools/osint-industries/), [cybervendorguide.com](https://www.cybervendorguide.com/tools/osint-industries)
- OathNet : [docs.oathnet.org](https://docs.oathnet.org/), [guide breach search](https://docs.oathnet.org/guides/breach-search)
- GhostEye : [ghosteye.org/panel](https://ghosteye.org/panel)
- Indicia : [indicia.app](https://indicia.app/), [confidentialité](https://indicia.app/legal/privacy), [tools.osintnewsletter.com](https://tools.osintnewsletter.com/osint-tools/indicia)
- OpenArchiveX : [openarchivex.net](https://openarchivex.net/), [Gridinsoft](https://gridinsoft.com/online-virus-scanner/url/openarchivex-net), [Trustpilot](https://uk.trustpilot.com/review/openarchivex.net)
- Epieos / GHunt : [Bellingcat toolkit — GHunt](https://bellingcat.gitbook.io/toolkit/more/all-tools/ghunt), [skrapp.io — Epieos](https://skrapp.io/blog/epieos)
- SpiderFoot vs Maltego : [osint.it.com](https://www.osint.it.com/articles/spiderfoot-vs-maltego-breadth-structure-and-workflow-maturity)
- Berkeley Protocol : [UC Berkeley Human Rights Center](https://humanrights.berkeley.edu/programs/investigations/berkeley-protocol)
