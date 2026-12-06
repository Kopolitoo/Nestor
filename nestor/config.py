"""Lecture de config/appareils.yaml (personnel, jamais publié)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

RACINE = Path(__file__).resolve().parent.parent
FICHIER = RACINE / "config" / "appareils.yaml"
PORT_DEFAUT = 8765

# si_consomme : question Oui / Non avant d'éteindre seulement si la prise consomme plus de
# `seuil_w` watts (un appareil en marche), ou si sa consommation est inconnue.
PROTECTIONS = ("aucune", "si_consomme", "confirmer", "interdit")
SEUIL_W_DEFAUT = 4.0


@dataclass
class ConfigAppareil:
    nom: str
    type: str                      # "prise" ou "ampoule"
    id: str = ""
    cle: str = ""
    ip: str = ""
    version: float = 3.3
    alias: list[str] = field(default_factory=list)
    genre: str = "f"               # f / m : accord de « allumé(e) »
    protection: str = "aucune"     # pour « éteindre »
    seuil_w: float = SEUIL_W_DEFAUT
    avertissement: str = ""
    alimente_par: str = ""         # nom de la prise qui l'alimente (appareils imbriqués)
    piece: str = ""                # pièce de la maison (pour regrouper les boutons)
    verrou: bool = False           # protection non modifiable depuis la page de réglages
    dps: dict = field(default_factory=dict)   # code -> {dp, echelle}


@dataclass
class ConfigImprimante:
    nom: str
    type: str                      # "creality_ws" ou "sans_reseau" (Ender : boîtier Wi-Fi fermé)
    ip: str = ""
    alias: list[str] = field(default_factory=list)
    genre: str = "f"
    prise: str = ""                # nom de la prise qui l'alimente (protection pendant une impression)
    piece: str = ""


@dataclass
class Config:
    port: int = PORT_DEFAUT
    pieces: list[str] = field(default_factory=list)
    appareils: list[ConfigAppareil] = field(default_factory=list)
    imprimantes: list[ConfigImprimante] = field(default_factory=list)


def _liste(valeur) -> list[str]:
    if not valeur:
        return []
    if isinstance(valeur, str):
        return [valeur]
    return [str(v) for v in valeur]


def depuis_dict(donnees: dict) -> Config:
    donnees = donnees or {}
    cfg = Config(port=int((donnees.get("serveur") or {}).get("port", PORT_DEFAUT)),
                 pieces=_liste(donnees.get("pieces")))
    for a in donnees.get("appareils") or []:
        protection = str(a.get("protection", "aucune"))
        if protection not in PROTECTIONS:
            protection = "confirmer"   # une faute de frappe ne doit pas enlever la protection
        cfg.appareils.append(ConfigAppareil(
            nom=str(a["nom"]),
            type=str(a.get("type", "prise")),
            id=str(a.get("id", "")),
            cle=str(a.get("cle", "")),
            ip=str(a.get("ip", "")),
            version=float(a.get("version", 3.3)),
            alias=_liste(a.get("alias")),
            genre=str(a.get("genre", "f")),
            protection=protection,
            seuil_w=float(a.get("seuil_w", SEUIL_W_DEFAUT)),
            avertissement=str(a.get("avertissement", "")),
            alimente_par=str(a.get("alimente_par", "")),
            piece=str(a.get("piece") or ""),
            verrou=a.get("verrou") is True,
            dps=dict(a.get("dps") or {}),
        ))
    for p in donnees.get("imprimantes") or []:
        cfg.imprimantes.append(ConfigImprimante(
            nom=str(p["nom"]),
            type=str(p.get("type", "creality_ws")),
            ip=str(p.get("ip", "")),
            alias=_liste(p.get("alias")),
            genre=str(p.get("genre", "f")),
            # « alimente_par » (nom commun à tous les appareils) ou « prise » (ancien nom)
            prise=str(p.get("alimente_par") or p.get("prise") or ""),
            piece=str(p.get("piece") or ""),
        ))
    return cfg


def charger(fichier: Path = FICHIER) -> Config:
    if not fichier.exists():
        return Config()
    with open(fichier, encoding="utf-8") as f:
        return depuis_dict(yaml.safe_load(f))
