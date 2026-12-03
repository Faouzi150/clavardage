"""Serveur de clavardage — protocole CLAVARDAGE/1.

Un thread par client. Chaque ligne reçue est un message JSON
(UTF-8, terminé par \\n — voir protocole.py). Le serveur :
  - accepte les connexions avec un pseudo (unique parmi les connecté·e·s) ;
  - délivre un jeton de session (« jeton ») à la connexion ;
  - relaie les messages de groupe à tout le monde (« diffusion ») ;
  - gère les messages privés et la liste des utilisateur·rice·s connecté·e·s ;
  - se protège du raz-de-marée de messages (anti-délai).

Usage :
    python serveur.py [--host 0.0.0.0] [--port 8888]
"""
import argparse
import secrets
import select
import socket
import sys
import threading
import time
from collections import deque

from protocole import (
    DELAI_DEPASSE,
    ERREUR_INTERNE,
    INTROUVABLE,
    JETON_INVALIDE,
    MAL_FORME,
    NON_CONNECTE,
    PSEUDO_PRIS,
    TROP_LONG,
    ErreurProtocole,
    LecteurLignes,
    decoder,
    encoder,
    valider_pseudo,
    valider_texte,
)

HOTE_DEFAUT = "0.0.0.0"
PORT_DEFAUT = 8888
FENETRE_ANTIDELAI = 10.0   # durée de la fenêtre glissante (secondes)
LIMITE_MESSAGES = 20       # messages maximum par client dans cette fenêtre


class Session:
    """État d'un client connecté (pseudo, jeton, socket, anti-délai)."""

    def __init__(self, connexion, adresse):
        self.connexion = connexion
        self.adresse = adresse               # (hôte, port) du client
        self.pseudo = None                   # renseigné après une connexion réussie
        self.jeton = secrets.token_urlsafe(16)
        self.verrou_envoi = threading.Lock()  # évite les écritures entrelacées
        self.horodatages = deque(maxlen=LIMITE_MESSAGES)

    def envoyer(self, message):
        """Envoie un message JSON ; lève OSError si la connexion est morte."""
        with self.verrou_envoi:
            self.connexion.sendall(encoder(message))


class Serveur:
    """Serveur CLAVARDAGE/1 : socket TCP + un thread par connexion."""

    def __init__(self, host=HOTE_DEFAUT, port=PORT_DEFAUT):
        self.hote = host
        self.port_demande = port
        self._sessions = {}   # pseudo -> Session
        self._jetons = {}     # jeton  -> Session
        self._verrou = threading.RLock()   # protège les deux registres
        self._socket_ecoute = None
        self._en_service = threading.Event()
        self._thread = None

    # -- Cycle de vie -----------------------------------------------------

    @property
    def port(self):
        """Port effectif (utile quand le serveur démarre avec port=0)."""
        if self._socket_ecoute is None:
            return self.port_demande
        return self._socket_ecoute.getsockname()[1]

    def demarrer(self):
        """Lie le socket d'écoute et lance la boucle d'acceptation en arrière-plan."""
        ecoute = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        ecoute.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        ecoute.bind((self.hote, self.port_demande))
        ecoute.listen(16)
        self._socket_ecoute = ecoute
        self._en_service.set()
        self._thread = threading.Thread(target=self._boucle_acceptation, daemon=True)
        self._thread.start()

    def arreter(self):
        """Arrête la boucle d'acceptation et ferme toutes les connexions clients."""
        self._en_service.clear()
        with self._verrou:
            sessions = list(self._sessions.values())
            self._sessions.clear()
            self._jetons.clear()
        for session in sessions:
            try:
                session.connexion.close()
            except OSError:
                pass
        if self._socket_ecoute is not None:
            try:
                self._socket_ecoute.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=5)

    # -- Boucle principale --------------------------------------------------

    def _boucle_acceptation(self):
        """Attend les connexions et lance un thread par client."""
        while self._en_service.is_set():
            try:
                autorisees, _, _ = select.select([self._socket_ecoute], [], [], 0.5)
            except (OSError, ValueError):
                break
            if not autorisees:
                continue
            try:
                connexion, adresse = self._socket_ecoute.accept()
            except OSError:
                break
            threading.Thread(
                target=self._gerer_client, args=(connexion, adresse), daemon=True
            ).start()

    def _gerer_client(self, connexion, adresse):
        """Lit les lignes d'un client jusqu'à déconnexion (thread dédié)."""
        session = Session(connexion, adresse)
        lecteur = LecteurLignes()
        fermer = False
        self._journal(f"Connexion de {adresse[0]}:{adresse[1]}")
        try:
            while self._en_service.is_set() and not fermer:
                donnees = connexion.recv(4096)
                if not donnees:
                    break                       # le client a fermé sa socket
                try:
                    lignes = lecteur.ajouter(donnees)
                except ErreurProtocole as erreur:
                    self._envoyer_erreur(session, erreur)
                    if erreur.code == TROP_LONG:
                        fermer = True           # flux plus fiable après une telle ligne
                    continue
                for ligne in lignes:
                    try:
                        message = decoder(ligne)
                    except ErreurProtocole as erreur:
                        self._envoyer_erreur(session, erreur)
                        continue
                    try:
                        reponse = self._traiter(session, message)
                    except ErreurProtocole as erreur:
                        self._envoyer_erreur(session, erreur)
                        continue
                    except Exception:           # imprévu : on ne tue pas le serveur
                        self._journal(
                            f"Erreur interne pour {session.pseudo or adresse}"
                        )
                        self._envoyer_erreur(
                            session,
                            ErreurProtocole(ERREUR_INTERNE, "erreur interne du serveur"),
                        )
                        continue
                    if reponse is not None:
                        self._envoyer_reponse(session, reponse)
                    if message.get("type") == "quitter":
                        fermer = True
                        break
        except OSError:
            pass                                # déconnexion brutale : normal
        finally:
            self._deconnecter(session)
            try:
                connexion.close()
            except OSError:
                pass

    # -- Traitement des messages --------------------------------------------

    def _traiter(self, session, message):
        """Traite un message décodé; retourne la réponse (dict) ou None.

        Lève ErreurProtocole en cas d'erreur de protocole.
        """
        type_message = message.get("type")
        if type_message == "connexion":
            return self._connexion(session, message)
        self._authentifier(session, message)
        self._verifier_anti_delai(session)
        if type_message == "message":
            return self._message(session, message)
        if type_message == "liste":
            return self._liste(session)
        if type_message == "quitter":
            self._quitter(session)
            return None
        raise ErreurProtocole(MAL_FORME, f"type de message inconnu : {type_message!r}")

    def _connexion(self, session, message):
        """Valide le pseudo, réserve le pseudo et délivre le jeton."""
        if session.pseudo is not None:
            raise ErreurProtocole(MAL_FORME, "cette connexion est déjà ouverte")
        pseudo = valider_pseudo(message.get("pseudo"))
        with self._verrou:
            if pseudo in self._sessions:
                raise ErreurProtocole(
                    PSEUDO_PRIS, f"le pseudo « {pseudo} » est déjà utilisé"
                )
            session.pseudo = pseudo
            self._sessions[pseudo] = session
            self._jetons[session.jeton] = session
        self._diffuser(
            {"type": "systeme", "texte": f"{pseudo} a rejoint le clavardage"},
            sauf=session,
        )
        self._journal(f"{pseudo} ({session.adresse[0]}:{session.adresse[1]}) connecté·e")
        return {"type": "connexion_ok", "pseudo": pseudo, "jeton": session.jeton}

    def _authentifier(self, session, message):
        """Vérifie que le client est connecté et présente un jeton valide."""
        if session.pseudo is None:
            raise ErreurProtocole(
                NON_CONNECTE, "connectez-vous d'abord (message de type « connexion »)"
            )
        jeton = message.get("jeton")
        if not isinstance(jeton, str) or not jeton:
            raise ErreurProtocole(NON_CONNECTE, "jeton de session manquant")
        with self._verrou:
            cible = self._jetons.get(jeton)
        if cible is None or cible is not session:
            raise ErreurProtocole(JETON_INVALIDE, "jeton de session invalide")

    def _verifier_anti_delai(self, session):
        """Refuse (408) trop de messages dans la fenêtre glissante."""
        maintenant = time.monotonic()
        while session.horodatages and maintenant - session.horodatages[0] > FENETRE_ANTIDELAI:
            session.horodatages.popleft()
        if len(session.horodatages) >= LIMITE_MESSAGES:
            raise ErreurProtocole(
                DELAI_DEPASSE, "trop de messages : ralentissez (20 messages / 10 s)"
            )
        session.horodatages.append(maintenant)

    def _message(self, session, message):
        """Diffuse un message de groupe ou envoie un message privé."""
        texte = valider_texte(message.get("texte"))
        vers = message.get("vers")
        if vers is None:
            self._diffuser({"type": "message", "de": session.pseudo, "texte": texte})
            return None
        if not isinstance(vers, str) or not vers.strip():
            raise ErreurProtocole(MAL_FORME, "champ « vers » invalide")
        with self._verrou:
            destinataire = self._sessions.get(vers)
        if destinataire is None:
            raise ErreurProtocole(INTROUVABLE, f"utilisateurice « {vers} » introuvable")
        prive = {"type": "message", "de": session.pseudo, "vers": vers, "texte": texte}
        self._envoyer_reponse(destinataire, prive)
        if destinataire is not session:
            self._envoyer_reponse(session, prive)   # copie pour l'expéditeur
        return None

    def _liste(self, session):
        """Retourne la liste triée des pseudos connecté·e·s."""
        with self._verrou:
            pseudos = sorted(self._sessions)
        return {"type": "liste", "pseudos": pseudos}

    def _quitter(self, session):
        """Retire le client de la liste des connecté·e·s et le déconnecte."""
        self._deconnecter(session)

    # -- Diffusion et envoi ---------------------------------------------------

    def _diffuser(self, message, sauf=None):
        """Envoie un message à toutes les sessions connectées (sauf « sauf »)."""
        with self._verrou:
            cibles = [s for s in self._sessions.values() if s is not sauf]
        for cible in cibles:
            self._envoyer_reponse(cible, message)

    def _deconnecter(self, session):
        """Retire une session des registres (idempotent) et prévient le monde."""
        with self._verrou:
            pseudo = session.pseudo
            if pseudo is not None and self._sessions.get(pseudo) is session:
                del self._sessions[pseudo]
            self._jetons.pop(session.jeton, None)
            session.pseudo = None
        if pseudo is not None:
            self._diffuser({"type": "systeme", "texte": f"{pseudo} a quitté le clavardage"})
            self._journal(f"{pseudo} déconnecté·e")

    def _envoyer_reponse(self, session, message):
        try:
            session.envoyer(message)
        except OSError:
            self._journal(f"Connexion perdue avec {session.pseudo or session.adresse}")

    def _envoyer_erreur(self, session, erreur):
        try:
            session.envoyer({"type": "erreur", "code": erreur.code, "message": erreur.message})
        except OSError:
            pass

    def _journal(self, texte):
        print(f"[{time.strftime('%H:%M:%S')}] {texte}", flush=True)


# -- Point d'entrée -----------------------------------------------------------

def principal(argv=None):
    analyseur = argparse.ArgumentParser(
        description="Serveur de clavardage — protocole CLAVARDAGE/1."
    )
    analyseur.add_argument(
        "--host", default=HOTE_DEFAUT, help=f"hôte d'écoute (défaut : {HOTE_DEFAUT})"
    )
    analyseur.add_argument(
        "--port", type=int, default=PORT_DEFAUT, help=f"port d'écoute (défaut : {PORT_DEFAUT})"
    )
    args = analyseur.parse_args(argv)

    serveur = Serveur(args.host, args.port)
    try:
        serveur.demarrer()
    except OSError as erreur:
        print(
            f"! Impossible d'écouter sur {args.host}:{args.port} ({erreur})",
            file=sys.stderr,
        )
        return 1
    serveur._journal(f"Serveur en écoute sur {args.host}:{serveur.port} — Ctrl+C pour arrêter")
    try:
        while serveur._en_service.is_set():
            time.sleep(0.2)
    except KeyboardInterrupt:
        pass
    finally:
        serveur.arreter()
        serveur._journal("Serveur arrêté.")
    return 0


if __name__ == "__main__":
    sys.exit(principal())