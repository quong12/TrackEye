# TrackEye OSINT — présentation pour une review

> Ce document sert à présenter le projet à un relecteur (humain ou IA) et à cadrer la review demandée.
> Le code complet est dans le dossier `osint/` (fichiers listés plus bas).

## 1. Contexte et objectifs

TrackEye OSINT est une application **locale** d'OSINT (renseignement en sources ouvertes), écrite en Python + une interface web servie en local. Elle a trois usages :

1. **Projet universitaire** : il doit être propre, compréhensible et défendable techniquement.
2. **Outil réel pour un ami passionné d'OSINT**, qui cherche en ce moment à identifier des personnes ayant escroqué une de ses proches. L'outil doit donc être **réellement utile**, pas seulement joli.
3. **Contenu vidéo (TikTok)** : l'interface doit impressionner un non-initié. Le style visuel est sobre, noir et blanc, typographie fine, couleurs réservées aux détails, avec une esthétique « hacker » assumée. Un œil en ASCII (projet antérieur, `trackEye.py`) suit la souris.

Contraintes : fonctionne sous **Windows et Linux** (l'ami est sous Linux), uniquement des **données publiques**, rien n'est exposé sur le réseau (serveur lié à 127.0.0.1).

## 2. Lancement

```
pip install -r requirements.txt
python osint.py              # ouvre une fenêtre Edge/Chrome/Chromium en mode app
python osint.py --no-window  # serveur seul
```

Optionnel mais fortement conseillé : une clé gratuite **Brave Search API** ou **Serper.dev** (bouton *Settings*), car Google, Bing et DuckDuckGo bloquent les recherches automatisées.

## 3. Architecture

```
osint.py                 lanceur : vérifie les dépendances, démarre le serveur, ouvre la fenêtre, s'arrête quand on la ferme
trackEye.py              rendu de l'œil ASCII (pygame + numpy)
osint_app/
  server.py              ThreadingHTTPServer (stdlib) : fichiers statiques, API JSON, flux SSE, flux MJPEG de l'œil
  jobs.py                chaque scan = un thread ; événements poussés sur un bus unique (log, progress, hit, table,
                         links, map, image, fact, results, verify, end)
  eye.py                 rend l'œil à 30 i/s et le sert en MJPEG ; la position de la souris est envoyée par la page
  net.py                 HTTP, DNS-over-HTTPS, recherche web (Brave/Serper, repli DDG/Bing + filtre de pertinence),
                         extraction d'indices (emails, téléphones, wallets, réseaux sociaux, IDs de tracking)
  scans/
    username.py          Maigret + Sherlock en parallèle, extraction de profils, vérification des faux positifs,
                         Wayback, logs d'infostealers (Hudson Rock), variantes du pseudo
    profiles.py          21 extracteurs de profils publics (GitHub, TikTok, X, YouTube, Snapchat, Telegram, Steam…)
    person.py            prénom + nom (+ ville, pays, chiffres) → pseudos et emails probables, annuaires, GitHub
    handles.py           pseudos qui ne ressemblent pas au nom (ex. jean_jcq22 pour Jean Jacques) : recherche des
                         noms affichés (avec drapeau du pays), abréviations testées sur TikTok, score de chaque compte
    email.py             fuites (noms des fuites seulement), infostealers, commits GitHub, Gravatar, Holehe
    phone.py             libphonenumber, mentions web, annuaires inversés, signalements d'arnaque
    crypto.py            traçage de wallets BTC / EVM (Ethereum, Base, Polygon, Arbitrum) / TRON-USDT,
                         contreparties, repérage des exchanges (KYC) dans le circuit de l'argent
    network.py           domaine (âge, RDAP, crt.sh, urlscan, Wayback, trackers, reverse IP) et IP
    photo.py             EXIF, GPS + géocodage inverse, analyse ELA
    dorks.py             requêtes avancées exécutées et classées par catégorie
  web/                   index.html, style.css, app.js (vues, flux d'événements), graph.js (graphe « Case »
                         en canvas + export de rapport), framework.js (arbre d'outils), fx.js (effets)
```

Choix techniques notables :
- **Aucune dépendance web côté serveur** (pas de Flask) : stdlib uniquement.
- **Une seule connexion SSE** pour tous les scans (les navigateurs limitent à ~6 connexions par hôte), avec reprise via `Last-Event-ID`.
- Chaque trouvaille alimente un **graphe d'enquête** persistant (localStorage) ; un clic sur un nœud relance un scan à partir de lui (« pivot »).
- **Export** du dossier en rapport HTML + JSON.

## 4. Logique OSINT (le cœur à évaluer)

- **Username** : on combine plusieurs moteurs (Maigret ~15 000 entrées, Sherlock ~400 sites), puis on **lit** les profils trouvés pour en extraire des attributs (nom, pays, date de création, bio, liens, autres pseudos). Une fiche « Identity » regroupe les attributs ; une valeur vue sur plusieurs sites est mise en avant. Les comptes trouvés par un seul moteur sont re-vérifiés.
- **Person** : on génère des pseudos et emails probables, on ne retient que les profils qui portent vraiment le nom ; les correspondances partielles sont listées mais signalées « probablement quelqu'un d'autre ».
- **Handles** : score par indices (nom dans le nom affiché +4, abréviation du nom dans le pseudo +2, drapeau du pays +2, pays du compte TikTok ±3, ville dans la bio +2…). Détection du blocage anti-bot de TikTok (sinon on confondrait « bloqué » et « n'existe pas »).
- **Crypto** : l'objectif pratique pour une victime d'arnaque est d'identifier un **exchange** dans le circuit des fonds, car c'est lui que la police peut réquisitionner. L'appli oriente vers le dépôt de plainte (branche « Report a scam »).

## 5. Limites connues

- Sans clé API de recherche, tout ce qui passe par les moteurs web revient presque vide.
- TikTok et d'autres plateformes limitent les requêtes ; les extracteurs reposent sur le HTML public et peuvent casser quand les sites changent.
- GitHub non authentifié : 60 requêtes/heure.
- Pas de tests automatisés (tests faits à la main via un petit script et dans le navigateur).
- Le score des candidats est heuristique, les poids ont été choisis à la main.
- Pas de traçage automatique pour LTC, XRP, SOL (liens vers les explorateurs seulement).

## 6. Éthique et cadre

- Uniquement des sources publiques ; aucune connexion à un compte, aucun contournement d'authentification.
- Pour les fuites de données, seuls les **noms** des fuites et les types de données exposées sont affichés, jamais les mots de passe.
- Holehe : les modules qui déclenchent un vrai email de réinitialisation sont exclus.
- Les résultats sont présentés comme des **pistes**, pas des preuves ; l'outil renvoie vers la police pour l'identification formelle.

## 7. Ce qu'on attend de la review

Merci de donner un avis franc et concret, idéalement avec des priorités (critique / important / bonus) :

1. **Valeur OSINT réelle** : la méthodologie est-elle pertinente pour retrouver une personne ou suivre une arnaque ? Quelles sources ou techniques importantes manquent ?
2. **Fiabilité** : risques de faux positifs / faux négatifs, robustesse face aux blocages et aux changements des sites, pertinence des heuristiques de score.
3. **Code et architecture** : lisibilité, découpage, gestion des threads et des erreurs, sécurité du serveur local (origine des requêtes, chemins de fichiers, ouverture de liens).
4. **Portabilité** Windows / Linux et facilité d'installation pour un non-développeur.
5. **Légalité et éthique** (cadre français / européen, RGPD) : points à surveiller ou à afficher dans l'interface.
6. **Projet universitaire** : ce qui renforcerait la note (tests, documentation, schémas, démonstration).
7. **Interface** : clarté pour un débutant, idées pour rendre l'outil plus utile sans perdre le style.

Fichiers les plus importants à lire en priorité : `osint_app/scans/username.py`, `osint_app/scans/handles.py`, `osint_app/scans/person.py`, `osint_app/scans/crypto.py`, `osint_app/net.py`, `osint_app/server.py`, `osint_app/web/app.js`.
