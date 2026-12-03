"""Tests d'intégration du serveur : vrais sockets TCP sur un port éphémère.

Référence : protocole CLAVARDAGE/1 (protocole.py).
Aide à la rédaction : assistant IA (Arena.ai).
"""
import socket
import threading
import time

import pytest

from protocole import (
    DELAI_DEPASSE,
    INTROUVABLE,
    JETON_INVALIDE,
    MAL_FORME,
    NON_CONNECTE,
    PSEUDO_INVALIDE,
    PSEUDO_PRIS,
    TROP_LONG,
    LecteurLignes,
    decoder,
    encoder,
)
from serveur import LIMITE_MESSAGES, Serveur


@pytest.fixture
def serveur():
    """Serveur sur un port libre (port 0), arrêté après chaque test."""
    serveur = Serveur("127.0.0.1", 0)
    serveur.demarrer()
    yield serveur
    serveur.arreter()


class ClientTest:
    """Client TCP minimal pour les tests (sockets bruts)."""

    def __init__(self, port):
        self.socket = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.lecteur = LecteurLignes()
        self._attente = []

    def envoyer(self, **message):
        self.socket.sendall(encoder(message))

    def envoyer_brut(self, donnees):
        self.socket.sendall(donnees)

    def recevoir(self):
        """Retourne le prochain message complet; None si le serveur a fermé."""
        while not self._attente:
            donnees = self.socket.recv(4096)
            if not donnees:
                return None
            self._attente.extend(self.lecteur.ajouter(donnees))
        return decoder(self._attente.pop(0))

    def recevoir_type(self, type_attendu):
        """Ignore les messages intermédiaires jusqu'au type demandé."""
        while True:
            message = self.recevoir()
            if message is None:
                pytest.fail(f"connexion fermée avant de recevoir « {type_attendu} »")
            if message.get("type") == type_attendu:
                return message

    def fermer(self):
        try:
            self.socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.socket.close()


def connecter(client, pseudo):
    """Connecte un client et retourne son jeton de session."""
    client.envoyer(type="connexion", pseudo=pseudo)
    reponse = client.recevoir()
    assert reponse is not None
    assert reponse["type"] == "connexion_ok"
    assert reponse["pseudo"] == pseudo
    assert isinstance(reponse["jeton"], str) and reponse["jeton"]
    return reponse["jeton"]


# -- Connexion ------------------------------------------------------------------

def test_connexion_reussie(serveur):
    client = ClientTest(serveur.port)
    try:
        jeton = connecter(client, "Naima")
        assert jeton
    finally:
        client.fermer()


def test_pseudo_invalide_refuse(serveur):
    client = ClientTest(serveur.port)
    try:
        client.envoyer(type="connexion", pseudo="ab")   # trop court
        erreur = client.recevoir()
        assert erreur["type"] == "erreur"
        assert erreur["code"] == PSEUDO_INVALIDE
    finally:
        client.fermer()


def test_pseudo_deja_pris(serveur):
    alice = ClientTest(serveur.port)
    bob = ClientTest(serveur.port)
    try:
        connecter(alice, "Alice")
        bob.envoyer(type="connexion", pseudo="Alice")
        erreur = bob.recevoir()
        assert erreur["code"] == PSEUDO_PRIS
    finally:
        alice.fermer()
        bob.fermer()


# -- Authentification -------------------------------------------------------------

def test_message_sans_connexion(serveur):
    client = ClientTest(serveur.port)
    try:
        client.envoyer(type="message", texte="salut")
        erreur = client.recevoir()
        assert erreur["code"] == NON_CONNECTE
    finally:
        client.fermer()


def test_jeton_manquant(serveur):
    client = ClientTest(serveur.port)
    try:
        connecter(client, "Alice")
        client.envoyer(type="liste")
        erreur = client.recevoir()
        assert erreur["code"] == NON_CONNECTE
    finally:
        client.fermer()


def test_jeton_invalide(serveur):
    client = ClientTest(serveur.port)
    try:
        connecter(client, "Alice")
        client.envoyer(type="liste", jeton="bidon")
        erreur = client.recevoir()
        assert erreur["code"] == JETON_INVALIDE
    finally:
        client.fermer()


# -- Messages de groupe -------------------------------------------------------------

def test_diffusion_a_toutes_les_personnes(serveur):
    alice = ClientTest(serveur.port)
    bob = ClientTest(serveur.port)
    try:
        jeton_alice = connecter(alice, "Alice")
        connecter(bob, "Bob")
        alice.envoyer(type="message", jeton=jeton_alice, texte="Bonjour à tous !")
        # Alice reçoit sa propre copie (écho) ; Bob reçoit la diffusion.
        echo_alice = alice.recevoir_type("message")
        assert echo_alice == {
            "type": "message",
            "de": "Alice",
            "texte": "Bonjour à tous !",
        }
        recu_bob = bob.recevoir_type("message")
        assert recu_bob["de"] == "Alice"
        assert recu_bob["texte"] == "Bonjour à tous !"
    finally:
        alice.fermer()
        bob.fermer()


def test_texte_vide_refuse(serveur):
    client = ClientTest(serveur.port)
    try:
        jeton = connecter(client, "Alice")
        client.envoyer(type="message", jeton=jeton, texte="   ")
        erreur = client.recevoir()
        assert erreur["code"] == MAL_FORME
    finally:
        client.fermer()


def test_texte_trop_long_refuse(serveur):
    client = ClientTest(serveur.port)
    try:
        jeton = connecter(client, "Alice")
        client.envoyer(type="message", jeton=jeton, texte="a" * 501)
        erreur = client.recevoir()
        assert erreur["code"] == TROP_LONG
        # la session continue de fonctionner après cette erreur
        client.envoyer(type="liste", jeton=jeton)
        assert client.recevoir_type("liste")["pseudos"] == ["Alice"]
    finally:
        client.fermer()


def test_type_inconnu_refuse(serveur):
    client = ClientTest(serveur.port)
    try:
        jeton = connecter(client, "Alice")
        client.envoyer(type="danse", jeton=jeton)
        erreur = client.recevoir()
        assert erreur["code"] == MAL_FORME
    finally:
        client.fermer()


# -- Liste des connecté·e·s ----------------------------------------------------------

def test_liste_des_pseudos(serveur):
    alice = ClientTest(serveur.port)
    bob = ClientTest(serveur.port)
    try:
        jeton_alice = connecter(alice, "Alice")
        connecter(bob, "Bob")
        alice.envoyer(type="liste", jeton=jeton_alice)
        reponse = alice.recevoir_type("liste")
        assert reponse["pseudos"] == ["Alice", "Bob"]   # triée
    finally:
        alice.fermer()
        bob.fermer()


# -- Messages privés -------------------------------------------------------------------

def test_message_prive(serveur):
    alice = ClientTest(serveur.port)
    bob = ClientTest(serveur.port)
    try:
        jeton_alice = connecter(alice, "Alice")
        connecter(bob, "Bob")
        alice.envoyer(type="message", jeton=jeton_alice, vers="Bob", texte="coucou")
        recu_bob = bob.recevoir_type("message")
        assert recu_bob["de"] == "Alice"
        assert recu_bob["vers"] == "Bob"
        assert recu_bob["texte"] == "coucou"
        copie_alice = alice.recevoir_type("message")
        assert copie_alice["vers"] == "Bob"
    finally:
        alice.fermer()
        bob.fermer()


def test_message_prive_introuvable(serveur):
    client = ClientTest(serveur.port)
    try:
        jeton = connecter(client, "Alice")
        client.envoyer(type="message", jeton=jeton, vers="Zoulou", texte="allô ?")
        erreur = client.recevoir()
        assert erreur["code"] == INTROUVABLE
    finally:
        client.fermer()


# -- Départ et libération du pseudo ------------------------------------------------------

def test_quitter_pousse_les_autres_a_se_deconnecter(serveur):
    alice = ClientTest(serveur.port)
    bob = ClientTest(serveur.port)
    try:
        # Bob se connecte en premier pour recevoir le message système
        # « Alice a rejoint le clavardage ».
        connecter(bob, "Bob")
        jeton_alice = connecter(alice, "Alice")
        assert "rejoint" in bob.recevoir_type("systeme")["texte"]
        alice.envoyer(type="quitter", jeton=jeton_alice)
        depart = bob.recevoir_type("systeme")
        assert "quitté" in depart["texte"]
        # la socket d'Alice est fermée par le serveur
        assert alice.recevoir() is None
        # le pseudo est libéré : un nouveau client peut s'appeler Alice
        nouvelle = ClientTest(serveur.port)
        try:
            assert connecter(nouvelle, "Alice")
        finally:
            nouvelle.fermer()
    finally:
        alice.fermer()
        bob.fermer()


# -- Robustesse ---------------------------------------------------------------------------

def test_json_invalide_puis_recuperation(serveur):
    client = ClientTest(serveur.port)
    try:
        client.envoyer_brut(b"{pas du json\n")
        erreur = client.recevoir()
        assert erreur["code"] == MAL_FORME
        # la session peut continuer après une ligne invalide
        assert connecter(client, "Alice")
    finally:
        client.fermer()


def test_ligne_trop_longue_ferme_la_connexion(serveur):
    client = ClientTest(serveur.port)
    client.envoyer_brut(b"x" * (4097) + b"\n")
    erreur = client.recevoir()
    assert erreur["code"] == TROP_LONG
    # le flux n'est plus fiable : le serveur ferme la connexion
    assert client.recevoir() is None
    client.fermer()


def test_protection_anti_delai(serveur):
    client = ClientTest(serveur.port)
    try:
        jeton = connecter(client, "Alice")
        for numero in range(LIMITE_MESSAGES):
            client.envoyer(type="message", jeton=jeton, texte=f"msg {numero}")
        # le message de trop doit être refusé avec DELAI_DEPASSE
        client.envoyer(type="message", jeton=jeton, texte="trop !")
        codes = []
        for _ in range(LIMITE_MESSAGES + 2):
            reponse = client.recevoir()
            assert reponse is not None
            codes.append(reponse.get("code"))
            if reponse.get("type") == "erreur":
                break
        assert DELAI_DEPASSE in codes
    finally:
        client.fermer()


# -- Persistance de la connexion côté client ------------------------------------

def test_le_client_ne_se_deconnecte_pas_apres_le_delai_initial(serveur):
    """Régression : create_connection(timeout=…) laissait aussi recv() en
    mode timeout ; après ce délai de silence, le client se croyait
    déconnecté. Le socket doit être repassé en mode bloquant."""
    from client import Client

    client = Client("127.0.0.1", serveur.port, timeout=0.3)
    threading.Thread(target=client.recevoir, daemon=True).start()
    try:
        client.envoyer({"type": "connexion", "pseudo": "Patiente"})
        assert client.attente_connexion(timeout=2)
        assert client.connexion.gettimeout() is None    # mode bloquant
        time.sleep(0.8)                                 # silence > ancien timeout
        assert client.actif.is_set()                    # toujours connecté
        client.envoyer({"type": "liste", "jeton": client.jeton})
        time.sleep(0.5)
        assert client.actif.is_set()                    # toujours connecté
    finally:
        client.fermer()