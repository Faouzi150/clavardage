"""Client de clavardage en ligne de commande — protocole CLAVARDAGE/1.

Usage :
    python client.py [--host 127.0.0.1] [--port 8888] [--pseudo PSEUDO]

Après la connexion, tapez vos messages puis Entrée.
Commandes locales : /liste, /prive <pseudo> <texte>, /aide, /quitter.

Un thread dédié lit les messages du serveur pendant que le thread
principal lit ce que vous tapez (stdin).
"""
import argparse
import socket
import sys
import threading

from protocole import (
    ErreurProtocole,
    LecteurLignes,
    decoder,
    encoder,
    valider_pseudo,
    valider_texte,
)

HOTE_DEFAUT = "127.0.0.1"
PORT_DEFAUT = 8888

AIDE = """Commandes :
  (texte)                   envoyer un message à toutes les personnes connectées
  /liste                    lister les personnes connectées
  /prive <pseudo> <texte>   envoyer un message privé
  /aide                     afficher cette aide
  /quitter                  quitter le clavardage"""


# -- Fonctions pures (testables sans réseau) ----------------------------------

def construire_message(ligne):
    """Transforme une saisie utilisateur en message du protocole.

    Retourne :
    - dict : message à envoyer au serveur ;
    - str  : message local à afficher (aide, erreur de saisie, validation) ;
    - None : rien à faire (ligne vide).
    """
    ligne = ligne.strip()
    if not ligne:
        return None
    if ligne == "/aide":
        return AIDE
    if ligne == "/liste":
        return {"type": "liste"}
    if ligne == "/quitter":
        return {"type": "quitter"}
    if ligne.startswith("/prive"):
        parties = ligne.split(maxsplit=2)
        if len(parties) < 3 or not parties[2].strip():
            return "Usage : /prive <pseudo> <texte>"
        return {"type": "message", "vers": parties[1], "texte": parties[2]}
    if ligne.startswith("/"):
        commande = ligne.split(maxsplit=1)[0]
        return f"Commande inconnue : {commande} (tapez /aide)"
    try:
        return {"type": "message", "texte": valider_texte(ligne)}
    except ErreurProtocole as erreur:
        return erreur.message


def formater(message, pseudo):
    """Transforme un message reçu du serveur en texte affichable.

    Retourne None si le message ne doit pas être affiché.
    """
    type_message = message.get("type")
    if type_message == "connexion_ok":
        return f"Bienvenue {message.get('pseudo')} ! Vous êtes connecté·e au clavardage."
    if type_message == "message":
        texte = message.get("texte", "")
        expediteur = message.get("de", "?")
        destinataire = message.get("vers")
        if expediteur == pseudo:
            if destinataire:
                return f"(vous → {destinataire}) {texte}"
            return f"[vous] {texte}"
        if destinataire == pseudo:
            return f"[privé] {expediteur} → vous : {texte}"
        return f"{expediteur} : {texte}"
    if type_message == "systeme":
        return f"* {message.get('texte', '')}"
    if type_message == "liste":
        pseudos = message.get("pseudos", [])
        return "Personnes connectées : " + (", ".join(pseudos) if pseudos else "(personne)")
    if type_message == "erreur":
        return f"! Erreur {message.get('code')} : {message.get('message', '')}"
    return None


# -- Client --------------------------------------------------------------------

class Client:
    """Client CLAVARDAGE/1 : socket TCP, réception dans un thread dédié."""

    def __init__(self, host=HOTE_DEFAUT, port=PORT_DEFAUT, timeout=10):
        self.connexion = socket.create_connection((host, port), timeout=timeout)
        # Le délai ne doit concerner que la connexion initiale : sans
        # settimeout(None), recv() lèverait un timeout après 10 s de
        # silence et le client croirait à une déconnexion intempestive.
        self.connexion.settimeout(None)
        self.lecteur = LecteurLignes()
        self.pseudo = None
        self.jeton = None
        self.actif = threading.Event()
        self.actif.set()
        self.evenement_connexion = threading.Event()
        self.connexion_reussie = False
        self.ferme_proprement = False

    def envoyer(self, message):
        """Envoie un message JSON au serveur."""
        self.connexion.sendall(encoder(message))

    def attente_connexion(self, timeout=10):
        """Attend la réponse du serveur à la connexion (True si réussie)."""
        recu = self.evenement_connexion.wait(timeout)
        return recu and self.connexion_reussie

    def recevoir(self):
        """Thread de réception : lit les lignes du serveur et les affiche."""
        try:
            while self.actif.is_set():
                donnees = self.connexion.recv(4096)
                if not donnees:
                    break                       # le serveur a fermé la socket
                try:
                    lignes = self.lecteur.ajouter(donnees)
                except ErreurProtocole as erreur:
                    print(f"! Erreur de protocole : {erreur.message}")
                    break
                for ligne in lignes:
                    try:
                        message = decoder(ligne)
                    except ErreurProtocole:
                        continue                # le serveur signale déjà l'erreur
                    affichage = formater(message, self.pseudo)
                    if affichage is not None:
                        print(affichage, flush=True)
                    type_message = message.get("type")
                    if type_message == "connexion_ok":
                        self.jeton = message.get("jeton")
                        self.connexion_reussie = True
                        self.evenement_connexion.set()
                    elif type_message == "erreur" and self.jeton is None:
                        # échec de connexion (pseudo pris, invalide, …)
                        self.connexion_reussie = False
                        self.evenement_connexion.set()
        except OSError:
            pass
        finally:
            self.actif.clear()
            if not self.ferme_proprement:
                print("* Déconnecté du serveur. (Appuyez sur Entrée pour quitter)", flush=True)
            self.evenement_connexion.set()

    def fermer(self):
        """Ferme proprement la connexion avec le serveur."""
        self.ferme_proprement = True
        self.actif.clear()
        try:
            self.connexion.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.connexion.close()
        except OSError:
            pass


def demander_pseudo():
    """Demande un pseudo valide à l'utilisateur (boucle jusqu'à acceptation)."""
    while True:
        try:
            brut = input("Choisissez un pseudo (3 à 20 caractères : lettres, chiffres, _ ou -) : ")
        except EOFError:
            raise
        try:
            return valider_pseudo(brut.strip())
        except ErreurProtocole as erreur:
            print(f"! {erreur.message}")


def principal(argv=None):
    analyseur = argparse.ArgumentParser(
        description="Client de clavardage — protocole CLAVARDAGE/1."
    )
    analyseur.add_argument("--host", default=HOTE_DEFAUT, help="hôte du serveur (défaut : 127.0.0.1)")
    analyseur.add_argument("--port", type=int, default=PORT_DEFAUT, help="port du serveur (défaut : 8888)")
    analyseur.add_argument("--pseudo", default=None, help="pseudo (sinon demandé)")
    args = analyseur.parse_args(argv)

    pseudo = args.pseudo
    if pseudo is not None:
        try:
            pseudo = valider_pseudo(pseudo)
        except ErreurProtocole as erreur:
            print(f"! {erreur.message}", file=sys.stderr)
            return 1

    try:
        client = Client(args.host, args.port)
    except OSError as erreur:
        print(f"! Impossible de joindre le serveur sur {args.host}:{args.port} ({erreur})",
              file=sys.stderr)
        return 1

    if pseudo is None:
        try:
            pseudo = demander_pseudo()
        except EOFError:
            print("! Aucun pseudo fourni.", file=sys.stderr)
            client.fermer()
            return 1
    client.pseudo = pseudo

    threading.Thread(target=client.recevoir, daemon=True).start()
    try:
        client.envoyer({"type": "connexion", "pseudo": pseudo})
    except OSError:
        print("! Impossible d'envoyer la connexion.", file=sys.stderr)
        client.fermer()
        return 1
    if not client.attente_connexion(timeout=10):
        # le thread de réception a déjà affiché l'erreur du serveur
        client.fermer()
        return 1

    print(AIDE)
    while client.actif.is_set():
        try:
            ligne = input("vous> ")
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not client.actif.is_set():
            break
        resultat = construire_message(ligne)
        if resultat is None:
            continue
        if isinstance(resultat, str):
            print(resultat if resultat is AIDE else f"! {resultat}")
            continue
        if resultat["type"] != "quitter":
            resultat["jeton"] = client.jeton
        try:
            client.envoyer(resultat)
        except OSError:
            print("* Connexion perdue avec le serveur.")
            break
        if resultat["type"] == "quitter":
            break
    client.fermer()
    return 0


if __name__ == "__main__":
    sys.exit(principal())