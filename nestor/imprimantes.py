"""Imprimantes 3D Creality (K1…) : état lu sur leur WebSocket local (port 9999), en lecture seule.

Cette interface n'est pas documentée par Creality : elle est connue par les intégrations de
la communauté. Une mise à jour de l'imprimante pourrait la changer.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import socket
import struct
import threading
import time

from .config import ConfigImprimante
from .texte import slug

log = logging.getLogger("nestor.imprimantes")

PORT_WS = 9999
DUREE_LECTURE = 3.0      # secondes au plus pour lire l'état

# Valeur « state » de la K1. 0 et 1 vérifiés (au repos / en impression selon la communauté) ;
# les autres viennent des intégrations de la communauté : NON VÉRIFIÉS sur votre K1.
ETATS = {0: "libre", 1: "impression", 2: "terminée", 3: "échec", 4: "arrêtée", 5: "pause"}


def lire_websocket(ip: str, port: int = PORT_WS, duree: float = DUREE_LECTURE,
                   cles_attendues=("printProgress", "nozzleTemp", "state")) -> dict:
    """Se connecte, fusionne les messages JSON reçus, et s'arrête dès que les clés attendues
    sont là (ou après `duree`). N'envoie aucun ordre à l'imprimante."""
    fin = time.time() + duree
    s = socket.create_connection((ip, port), timeout=min(2.0, duree))
    try:
        cle = base64.b64encode(os.urandom(16)).decode()
        s.sendall((
            f"GET / HTTP/1.1\r\nHost: {ip}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {cle}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        tampon = b""
        while b"\r\n\r\n" not in tampon:
            morceau = s.recv(4096)
            if not morceau:
                raise ConnectionError("connexion fermée pendant la poignée de main")
            tampon += morceau
        entete, tampon = tampon.split(b"\r\n\r\n", 1)
        if b" 101 " not in entete.split(b"\r\n")[0]:
            raise ConnectionError("WebSocket refusé")

        def lire(n):
            nonlocal tampon
            while len(tampon) < n:
                reste = fin - time.time()
                if reste <= 0:
                    raise TimeoutError
                s.settimeout(reste)
                morceau = s.recv(65536)
                if not morceau:
                    raise ConnectionError("connexion fermée")
                tampon += morceau
            donnees, tampon = tampon[:n], tampon[n:]
            return donnees

        fusion: dict = {}
        try:
            while time.time() < fin:
                b1, b2 = lire(2)
                n = b2 & 0x7F
                if n == 126:
                    n = struct.unpack(">H", lire(2))[0]
                elif n == 127:
                    n = struct.unpack(">Q", lire(8))[0]
                if b2 & 0x80:          # masque (jamais envoyé par un serveur, par sécurité)
                    lire(4)
                donnees = lire(n)
                if b1 & 0x0F == 1:     # trame de texte
                    try:
                        message = json.loads(donnees)
                    except ValueError:
                        continue
                    if isinstance(message, dict):
                        fusion.update(message)
                if all(k in fusion for k in cles_attendues):
                    break
        except (TimeoutError, socket.timeout):
            pass
        return fusion
    finally:
        s.close()


def _nombre(valeur):
    try:
        return round(float(valeur), 1)
    except (TypeError, ValueError):
        return None


def interpreter(brut: dict) -> dict:
    """Garde l'essentiel de l'état brut de la K1, avec des noms français."""
    code = brut.get("state")
    etat = ETATS.get(code, f"inconnu ({code})") if code is not None else None
    progression = brut.get("printProgress")
    fichier = brut.get("printFileName") or ""
    return {
        "etat": etat,
        "en_impression": code == 1,
        "progression": progression if isinstance(progression, (int, float)) else None,
        "temps_restant_s": brut.get("printLeftTime"),
        "fichier": os.path.basename(fichier) if fichier else "",
        "buse_c": _nombre(brut.get("nozzleTemp")),
        "buse_cible_c": _nombre(brut.get("targetNozzleTemp")),
        "plateau_c": _nombre(brut.get("bedTemp0")),
        "plateau_cible_c": _nombre(brut.get("targetBedTemp0")),
        "lumiere": bool(brut.get("lightSw")) if "lightSw" in brut else None,
        "modele": brut.get("model"),
    }


class ImprimanteCreality:
    type = "imprimante"

    def __init__(self, cfg: ConfigImprimante, lecteur=lire_websocket):
        self.cfg = cfg
        self.nom = cfg.nom
        self.slug = slug(cfg.nom)
        self._lecteur = lecteur
        self.verrou = threading.Lock()
        self.dernier_etat: dict = {"en_ligne": None}
        self.date_etat = 0.0

    def etat(self) -> dict:
        with self.verrou:
            try:
                brut = self._lecteur(self.cfg.ip)
                etat = {"en_ligne": bool(brut), **interpreter(brut)}
            except OSError as e:
                log.info("%s ne répond pas : %s", self.nom, e)
                etat = {"en_ligne": False}
        self.dernier_etat = etat
        self.date_etat = time.time()
        return self.description()

    def description(self) -> dict:
        return {"nom": self.nom, "slug": self.slug, "type": self.type, "prise": self.cfg.prise,
                "date_etat": self.date_etat, **self.dernier_etat}


class ImprimanteSansReseau(ImprimanteCreality):
    """Imprimante que l'on ne peut pas interroger (Ender-3 V3 et son boîtier Creality Wi-Fi) :
    connue seulement pour savoir quelle prise l'alimente."""

    def __init__(self, cfg: ConfigImprimante):
        super().__init__(cfg, lecteur=None)

    def etat(self) -> dict:
        self.dernier_etat = {"en_ligne": None, "etat": None, "en_impression": None}
        self.date_etat = time.time()
        return self.description()


def creer(cfg: ConfigImprimante) -> ImprimanteCreality:
    if cfg.type == "sans_reseau":
        return ImprimanteSansReseau(cfg)
    return ImprimanteCreality(cfg)
