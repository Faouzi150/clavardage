Clavardage

Système de clavardage (chat) client-serveur — projet étudiant.

Protocole CLAVARDAGE/1 : par ligne TCP, un objet JSON en UTF-8,
terminé par \n. Chaque message est court et lisible ; les erreurs
utilisent des codes inspirés du HTTP (400, 401, 403, …).

Fonctionnalités

Serveur multi-clients (un thread par connexion) ;
Connexion avec un pseudo unique (3 à 20 caractères : lettres,
chiffres, _ ou -) et jeton de session délivré par le serveur ;
Clavardage de groupe (diffusion à tout·e·s), messages privés,
liste des connecté·e·s ;
Messages système (« X a rejoint / a quitté le clavardage ») ;
Limites : 500 caractères par message, 4096 octets par ligne ;
Protection anti-raz-de-marée : 20 messages maximum par 10 secondes ;
Détection des déconnexions brutales (fermeture de la socket).
Structure du projet

text

clavardage/
├── serveur.py              # serveur TCP (un thread par client)
├── client.py               # client en ligne de commande
├── protocole.py            # protocole CLAVARDAGE/1 : encodage, décodage,
│                           # validations, lecteur de lignes, codes d'erreur
├── tests/
│   ├── test_protocole.py   # tests unitaires du protocole (sans réseau)
│   ├── test_serveur.py     # tests d'intégration du serveur (vrais sockets TCP)
│   └── test_client.py      # tests des fonctions pures du client
├── docs/
│   └── declaration_ia_sources.md   # déclaration d'utilisation de l'IA
├── requirements.txt        # dépendances (pytest)
└── pytest.ini              # configuration de pytest
Exigences

Python 3.10 ou plus (uniquement la bibliothèque standard) ;
Pour les tests : pip install -r requirements.txt.
Lancement

Serveur (dans un premier terminal) :

Bash

python serveur.py                    # écoute sur 0.0.0.0:8888
python serveur.py --port 5000        # port personnalisé
Clients (un terminal par personne, au moins deux) :

Bash

python client.py                     # demande le pseudo
python client.py --pseudo Naima      # port par défaut : 8888
python client.py --host 192.168.1.10 --pseudo Naima   # serveur distant
Commandes du client

Commande	Effet
(texte libre)	envoyer un message à tout le monde
/liste	lister les personnes connectées
/prive <pseudo> <texte>	envoyer un message privé
/aide	afficher l'aide
/quitter	quitter le clavardage
Protocole CLAVARDAGE/1

Client → serveur

Message	Rôle
{"type":"connexion","pseudo":"Naima"}	se connecter (premier message)
{"type":"message","jeton":"…","texte":"…"}	message de groupe
{"type":"message","jeton":"…","vers":"Bob","texte":"…"}	message privé à Bob
{"type":"liste","jeton":"…"}	demander la liste des connecté·e·s
{"type":"quitter","jeton":"…"}	se déconnecter
Serveur → client

Message	Rôle
{"type":"connexion_ok","pseudo":"…","jeton":"…"}	connexion réussie + jeton
{"type":"message","de":"…","texte":"…"}	message de groupe reçu
{"type":"message","de":"…","vers":"…","texte":"…"}	message privé reçu
{"type":"liste","pseudos":["…"]}	liste triée des pseudos
{"type":"systeme","texte":"…"}	notification (arrivées, départs)
{"type":"erreur","code":409,"message":"…"}	erreur
Exemple de conversation

JSON

→ {"type":"connexion","pseudo":"Alice"}
← {"type":"connexion_ok","pseudo":"Alice","jeton":"dF3…"}
→ {"type":"message","jeton":"dF3…","texte":"Bonjour !"}
← {"type":"message","de":"Alice","texte":"Bonjour !"}          (à tout·e·s)
→ {"type":"message","jeton":"dF3…","vers":"Bob","texte":"Salut Bob"}
← {"type":"message","de":"Alice","vers":"Bob","texte":"Salut Bob"}
→ {"type":"liste","jeton":"dF3…"}
← {"type":"liste","pseudos":["Alice","Bob"]}
→ {"type":"quitter","jeton":"dF3…"}
Codes d'erreur

Code	Constante	Signification
400	MAL_FORME	JSON invalide, champ type absent, texte vide, type inconnu
401	NON_CONNECTE	message envoyé avant la connexion (ou jeton manquant)
403	JETON_INVALIDE	jeton de session inconnu
404	INTROUVABLE	destinataire d'un message privé inexistant
408	DELAI_DEPASSE	trop de messages (20 / 10 s)
409	PSEUDO_PRIS	pseudo déjà utilisé par quelqu'un d'autre
413	TROP_LONG	message > 500 caractères ou ligne > 4096 octets
422	PSEUDO_INVALIDE	format de pseudo invalide
500	ERREUR_INTERNE	erreur imprévue du serveur
Une erreur 413 sur la ligne elle-même (trop d'octets) ferme la
connexion, car le flux n'est plus fiable ; les autres erreurs laissent
la session ouverte.

Lancer les tests

Bash

python -m pytest -v
51 tests : 16 sur le protocole, 17 sur le serveur (vrais sockets TCP
sur un port éphémère), 18 sur les fonctions du client.

Choix de conception et limites

Le serveur renvoie l'écho des messages de groupe et privés à
l'expéditeur : le client n'affiche que ce que le serveur confirme
(pas de doublon à gérer côté client) ;
Les pseudos sont sensibles à la casse (« Alice » ≠ « alice ») ;
Pas d'historique des messages (pas de base de données) ;
La protection anti-délai refuse le message excédentaire (408) sans
fermer la connexion ;
Un seul serveur : pas de fédération entre serveurs.