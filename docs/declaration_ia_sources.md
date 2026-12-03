Déclaration d’utilisation de l’IA et des sources

Outil d’IA utilisé

ChatGPT — OpenAI.

Aide reçue

Explication du sujet et organisation du travail par étapes.
Explication des commandes Git et du terminal.
Propositions de configuration et de code à vérifier progressivement.
Vérifications

Les vérifications, tests et corrections seront consignés au fur et à mesure
du développement.

Complétion du projet : serveur, client, tests d'intégration, README

Outil d'IA utilisé

Assistant IA d'Arena.ai (mode Agent).

Aide reçue

Implémentation de serveur.py : serveur CLAVARDAGE/1 multi-clients
(threads, jetons de session, diffusion, messages privés, anti-délai) ;
Implémentation de client.py : client en ligne de commande
(réception dans un thread dédié, commandes /liste, /prive, /quitter) ;
Rédaction des tests d'intégration (tests/test_serveur.py,
tests/test_client.py) et du README.md ;
Débogage : correction d'un test d'intégration (ordre de connexion
incorrect dans le test, pas dans le code).
Vérifications

Tous les tests exécutés avec python -m pytest -v :
51 tests réussis (16 protocole, 17 serveur, 18 client) ;
Démonstration manuelle : serveur lancé en réel avec deux clients
(messages de groupe, message privé, liste, départs) — comportement
conforme au protocole.
Sources

Guide du projet « Système de clavardage client-serveur »,
fourni par Mme Wissam BENLALA.
