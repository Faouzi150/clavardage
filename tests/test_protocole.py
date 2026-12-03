"""Tests unitaires du protocole CLAVARDAGE/1, sans réseau.

Référence : guide du projet, étape 2.
Aide à la rédaction : ChatGPT (OpenAI).
"""
import pytest

from protocole import (
    ErreurProtocole,
    LecteurLignes,
    decoder,
    encoder,
    valider_pseudo,
    valider_texte,
    MAL_FORME,
    PSEUDO_INVALIDE,
    TROP_LONG,
    TAILLE_MAX_LIGNE,
)


# Encodage

def test_encoder_un_seul_saut_de_ligne():
    donnees = encoder({"type": "message", "texte": "ligne1\nligne2"})
    assert donnees.endswith(b"\n")
    assert donnees.count(b"\n") == 1


def test_encoder_decoder_avec_emoji_et_accent():
    message = {"type": "message", "texte": "Bonjour 😀 été"}
    donnees = encoder(message)
    assert "😀".encode("utf-8") in donnees
    assert decoder(donnees[:-1]) == message


# Décodage

def test_decoder_json_invalide():
    with pytest.raises(ErreurProtocole) as erreur:
        decoder(b"{pas du json")
    assert erreur.value.code == MAL_FORME


def test_decoder_type_absent_ou_invalide():
    for ligne in (b'{"texte":"salut"}', b'{"type":5}', b'[1,2]'):
        with pytest.raises(ErreurProtocole) as erreur:
            decoder(ligne)
        assert erreur.value.code == MAL_FORME


def test_decoder_octet_de_controle():
    with pytest.raises(ErreurProtocole) as erreur:
        decoder(b'{"type":"message","texte":"a\x01b"}')
    assert erreur.value.code == MAL_FORME


def test_decoder_octets_non_utf8():
    with pytest.raises(ErreurProtocole) as erreur:
        decoder(b"\xff\xfe")
    assert erreur.value.code == MAL_FORME


def test_decoder_ligne_trop_longue():
    with pytest.raises(ErreurProtocole) as erreur:
        decoder(b"x" * (TAILLE_MAX_LIGNE + 1))
    assert erreur.value.code == TROP_LONG


# Validation des pseudos

def test_pseudos_valides():
    for pseudo in ("abc", "Naima", "user_01", "a-b", "x" * 20):
        assert valider_pseudo(pseudo) == pseudo


def test_pseudos_invalides():
    for pseudo in ("ab", "x" * 21, "Naima Test", "Émilie", "", None, 123):
        with pytest.raises(ErreurProtocole) as erreur:
            valider_pseudo(pseudo)
        assert erreur.value.code == PSEUDO_INVALIDE


# Validation du texte

def test_texte_exactement_500_caracteres():
    assert valider_texte("a" * 500) == "a" * 500


def test_texte_501_caracteres_refuse():
    with pytest.raises(ErreurProtocole) as erreur:
        valider_texte("a" * 501)
    assert erreur.value.code == TROP_LONG


def test_texte_vide_ou_mauvais_type():
    for texte in ("", "   ", None, 42):
        with pytest.raises(ErreurProtocole) as erreur:
            valider_texte(texte)
        assert erreur.value.code == MAL_FORME


# Découpage du flux TCP

def test_message_coupe_en_deux():
    lecteur = LecteurLignes()
    assert lecteur.ajouter(b'{"type":') == []
    assert lecteur.ajouter(b'"liste"}\n') == [b'{"type":"liste"}']


def test_message_coupe_en_trois():
    lecteur = LecteurLignes()
    assert lecteur.ajouter(b'{"ty') == []
    assert lecteur.ajouter(b'pe":"li') == []
    assert lecteur.ajouter(b'ste"}\n') == [b'{"type":"liste"}']


def test_deux_messages_groupes_et_un_debut_de_message():
    lecteur = LecteurLignes()
    lignes = lecteur.ajouter(
        b'{"type":"liste"}\n{"type":"quitter"}\n{"ty'
    )
    assert lignes == [b'{"type":"liste"}', b'{"type":"quitter"}']
    assert lecteur.tampon == b'{"ty'


def test_ligne_trop_longue_sans_saut_de_ligne():
    lecteur = LecteurLignes()
    assert lecteur.ajouter(b"x" * TAILLE_MAX_LIGNE) == []
    with pytest.raises(ErreurProtocole) as erreur:
        lecteur.ajouter(b"x")
    assert erreur.value.code == TROP_LONG
