"""Tests des fonctions pures du client (aucun réseau nécessaire).

Aide à la rédaction : assistant IA (Arena.ai).
"""
from client import AIDE, construire_message, formater


# -- construire_message : saisie -> protocole ----------------------------------

def test_texte_simple_devient_message():
    assert construire_message("Bonjour !") == {"type": "message", "texte": "Bonjour !"}


def test_espaces_inutiles_nettoyes():
    assert construire_message("  salut  ") == {"type": "message", "texte": "salut"}


def test_commandes_familieres():
    assert construire_message("/liste") == {"type": "liste"}
    assert construire_message("/quitter") == {"type": "quitter"}
    assert construire_message("/aide") is AIDE


def test_message_prive_complet():
    assert construire_message("/prive Bob coucou !") == {
        "type": "message",
        "vers": "Bob",
        "texte": "coucou !",
    }


def test_message_prive_incomplet():
    assert construire_message("/prive Bob") == "Usage : /prive <pseudo> <texte>"
    assert isinstance(construire_message("/prive Bob"), str)


def test_commande_inconnue():
    resultat = construire_message("/danse")
    assert isinstance(resultat, str)
    assert "inconnue" in resultat


def test_ligne_vide_ignoree():
    assert construire_message("") is None
    assert construire_message("   ") is None


def test_texte_trop_long_signale_localement():
    resultat = construire_message("a" * 501)
    assert isinstance(resultat, str)
    assert "trop long" in resultat


def test_texte_exactement_500_accepte():
    assert construire_message("a" * 500) == {"type": "message", "texte": "a" * 500}


# -- formater : protocole -> affichage ------------------------------------------

def test_formater_message_de_groupe():
    message = {"type": "message", "de": "Alice", "texte": "salut"}
    assert formater(message, "Bob") == "Alice : salut"


def test_formater_message_prive_recu():
    message = {"type": "message", "de": "Alice", "vers": "Bob", "texte": "coucou"}
    assert formater(message, "Bob") == "[privé] Alice → vous : coucou"


def test_formater_message_prive_envoye():
    message = {"type": "message", "de": "Bob", "vers": "Alice", "texte": "coucou"}
    assert formater(message, "Bob") == "(vous → Alice) coucou"


def test_formater_echo_de_soi():
    message = {"type": "message", "de": "Bob", "texte": "moi"}
    assert formater(message, "Bob") == "[vous] moi"


def test_formater_message_systeme():
    assert formater({"type": "systeme", "texte": "Alice a rejoint"}, "Bob") == \
        "* Alice a rejoint"


def test_formater_liste():
    message = {"type": "liste", "pseudos": ["Alice", "Bob"]}
    assert "Alice" in formater(message, "Bob")
    assert "Bob" in formater(message, "Bob")


def test_formater_erreur():
    message = {"type": "erreur", "code": 409, "message": "pseudo déjà utilisé"}
    affiche = formater(message, "Bob")
    assert "409" in affiche
    assert "pseudo déjà utilisé" in affiche


def test_formater_connexion_ok():
    message = {"type": "connexion_ok", "pseudo": "Bob", "jeton": "abc"}
    assert "Bob" in formater(message, "Bob")


def test_formater_type_inconnu_ignore():
    assert formater({"type": "danse"}, "Bob") is None