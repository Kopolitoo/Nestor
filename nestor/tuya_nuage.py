"""Compte Tuya : lecture des appareils et de leurs clés locales, une fois, par QR code.

Partagé par la page de réglages (Nestor) et par outils\\recuperer_cles.py (fenêtre à part).

1. Le « code utilisateur » de l'application Tuya / Smart Life (Moi → ⚙ Paramètres → Compte et
   sécurité → Code utilisateur).
2. Un QR code à scanner avec l'application, puis confirmer sur le téléphone.
3. La liste des appareils et leurs clés locales est lue dans le nuage Tuya (seul moment où
   Nestor passe par Internet), puis chaque appareil est cherché sur le réseau local.

Le jeton de connexion au nuage n'est pas enregistré : il ne sert qu'à cette lecture.
"""

from __future__ import annotations

import json
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from .texte import normaliser

# Identifiants publics de l'application « Home Assistant » chez Tuya : la connexion par QR code
# n'existe que pour elle (c'est ce que font aussi les intégrations Tuya de la communauté).
CLIENT_ID = "HA_3y9q4ak7g4ephrvke"
SCHEMA = "haauthorize"
PORT_TUYA = 6668
VERSIONS = (3.5, 3.4, 3.3, 3.1)
DUREE_QR = 180               # secondes pour scanner

# Réglages proposés la première fois, selon le nom donné dans Smart Life (normalisé).
DEFAUTS = {
    "television": {"nom": "télévision", "alias": ["télé", "tv"], "genre": "f"},
    "tele": {"nom": "télévision", "alias": ["télé", "tv"], "genre": "f"},
    "chaine": {"nom": "chaîne", "alias": ["chaîne hifi", "hifi"], "genre": "f"},
    "chaine hifi": {"nom": "chaîne", "alias": ["chaîne hifi", "hifi"], "genre": "f"},
    "galaxie": {"nom": "galaxie", "alias": ["galaxy"], "genre": "f"},
    "table basse": {"nom": "table basse", "genre": "f"},
    "3d": {"nom": "3D", "alias": ["trois d", "prise 3D"], "genre": "f",
           "protection": "si_consomme", "seuil_w": 4},
    "ordinateur": {"nom": "ordinateur", "alias": ["ordi", "pc"], "genre": "m",
                   "protection": "interdit", "verrou": True,
                   "avertissement": "Elle alimente l'ordinateur lui-même."},
}
DEFAUTS["ordi"] = DEFAUTS["pc"] = DEFAUTS["ordinateur"]
CATEGORIES_LUMIERE = {"dj", "dd", "fwd", "xdd", "dc"}


# ------------------------------------------------------------------ réseau local

def ip_locale() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.168.1.254", 9))        # aucun paquet envoyé (UDP sans données)
        return s.getsockname()[0]
    except OSError:
        return "192.168.1.2"
    finally:
        s.close()


def ips_tuya() -> list[str]:
    """Adresses du réseau local (/24) qui ont le port Tuya (6668) ouvert."""
    base = ip_locale().rsplit(".", 1)[0]

    def essai(n):
        ip = f"{base}.{n}"
        try:
            with socket.create_connection((ip, PORT_TUYA), timeout=1.5):
                return ip
        except OSError:
            return None

    with ThreadPoolExecutor(max_workers=64) as pool:
        return [ip for ip in pool.map(essai, range(1, 255)) if ip]


def essayer(appareil: dict, ip: str):
    """Renvoie la version qui marche avec cette adresse, ou None."""
    import tinytuya
    for version in VERSIONS:
        d = tinytuya.Device(appareil["id"], ip, appareil["cle"], version=version,
                            connection_timeout=2, connection_retry_limit=1,
                            connection_retry_delay=0)
        try:
            reponse = d.status()
        except Exception:
            reponse = None
        finally:
            try:
                d.close()
            except Exception:
                pass
        if isinstance(reponse, dict) and "dps" in reponse:
            return version
    return None


def localiser(appareils: list[dict], ips: list[str], journal) -> None:
    """Trouve l'adresse et la version de chaque appareil (en parallèle sur les adresses ;
    sur une même adresse, un essai à la fois car beaucoup d'appareils n'acceptent qu'une
    connexion). `journal` ne reçoit que des noms et des adresses, jamais de clé."""
    restants = {a["id"]: a for a in appareils}
    # Commencer par l'adresse déjà connue de chaque appareil (fichier existant).
    for a in appareils:
        if a.get("ip") in ips:
            v = essayer(a, a["ip"])
            if v:
                a["version"] = v
                restants.pop(a["id"], None)
                journal(f"  {a['nom']} : {a['ip']} (version {v})")
    libres = [ip for ip in ips if ip not in {a.get("ip") for a in appareils
                                            if a["id"] not in restants}]
    verrou = threading.Lock()

    def sur_une_ip(ip):
        for id_, a in list(restants.items()):
            with verrou:
                if id_ not in restants:
                    continue
            v = essayer(a, ip)
            if v:
                with verrou:
                    if id_ in restants:
                        a["ip"], a["version"] = ip, v
                        restants.pop(id_)
                        journal(f"  {a['nom']} : {ip} (version {v})")
                return

    with ThreadPoolExecutor(max_workers=max(1, len(libres))) as pool:
        list(pool.map(sur_une_ip, libres))
    for a in restants.values():
        a["ip"] = a.get("ip") or ""
        journal(f"  {a['nom']} : PAS TROUVÉ sur le réseau (éteint ou débranché ?)")


# ------------------------------------------------------------------ nuage Tuya

def lire_nuage(code_utilisateur: str, montrer_qr, journal, annule: threading.Event):
    """Renvoie [{id, cle, nom_app, categorie, produit, dps}] après le scan du QR code.
    `montrer_qr(contenu)` reçoit le texte à mettre dans le QR code."""
    from tuya_sharing import LoginControl, Manager

    login = LoginControl()
    reponse = login.qr_code(CLIENT_ID, SCHEMA, code_utilisateur)
    if not reponse.get("success"):
        raise RuntimeError("Code utilisateur refusé : vérifiez-le dans l'application "
                           f"({reponse.get('msg') or reponse.get('code')}).")
    jeton_qr = reponse["result"]["qrcode"]
    montrer_qr(f"tuyaSmart--qrLogin?token={jeton_qr}")

    fin = time.time() + DUREE_QR
    ok, info = False, None
    while time.time() < fin and not annule.is_set() and not ok:
        annule.wait(2)
        if annule.is_set():
            break
        ok, info = login.login_result(jeton_qr, CLIENT_ID, code_utilisateur)
    if annule.is_set():
        raise RuntimeError("Annulé.")
    if not ok:
        raise RuntimeError("Temps écoulé : le QR code n'a pas été scanné. Recommencez.")
    journal("Connecté. Lecture des appareils…")

    jeton = {k: info[k] for k in ("t", "uid", "expire_time", "access_token", "refresh_token")}
    manager = Manager(CLIENT_ID, code_utilisateur, info["terminal_id"], info["endpoint"], jeton)
    manager.update_device_cache()
    appareils = []
    for d in manager.device_map.values():
        dps = {}
        for dp_id, strat in (d.local_strategy or {}).items():
            code = strat.get("status_code")
            echelle = 0
            try:
                echelle = int(json.loads(strat["config_item"]["valueDesc"] or "{}")
                              .get("scale", 0))
            except Exception:
                pass
            if code:
                dps[code] = {"dp": int(dp_id), "echelle": echelle}
        appareils.append({
            "id": d.id, "cle": d.local_key, "nom_app": d.name, "categorie": d.category,
            "produit": d.product_name, "dps": dps,
        })
    try:
        manager.unload()          # le jeton est rendu au nuage : il ne servira plus
    except Exception:
        pass
    return appareils


# ------------------------------------------------------------------ fichier

def est_lumiere(n: dict) -> bool:
    return n.get("categorie") in CATEGORIES_LUMIERE


def nouvelle_entree(n: dict, noms_pris: set[str]) -> dict:
    """Entrée de config/appareils.yaml pour un appareil vu pour la première fois.
    `noms_pris` : noms normalisés déjà utilisés."""
    nom_n = normaliser(n["nom_app"]).removeprefix("prise ").strip()
    lumiere = est_lumiere(n)
    if lumiere and "lumiere" not in noms_pris and nom_n in ("lumiere", "ampoule", "lampe"):
        entree = {"nom": "lumière", "alias": ["lampe", "ampoule"], "genre": "f"}
    elif lumiere:
        entree = {"nom": f"lampe {n['nom_app']}", "alias": [n["nom_app"]], "genre": "f"}
    else:
        entree = json.loads(json.dumps(DEFAUTS.get(nom_n, {"nom": n["nom_app"], "genre": "f"})))
    entree["type"] = "ampoule" if lumiere else "prise"
    # Deux appareils du même nom : on ajoute un numéro (le nom se change ensuite).
    base, k = entree["nom"], 2
    while normaliser(entree["nom"]) in noms_pris:
        entree["nom"] = f"{base} {k}"
        k += 1
    entree.update(donnees_nuage(n))
    return entree


def donnees_nuage(n: dict) -> dict:
    """Ce qui vient du nuage et remplace l'ancien (la clé change si l'appareil est réappairé)."""
    d = {"id": n["id"], "cle": n["cle"], "nom_smart_life": n["nom_app"], "produit": n["produit"]}
    if n.get("dps"):
        d["dps"] = n["dps"]
    return d


ENTETE = """\
# Appareils de la maison — PERSONNEL : contient les clés locales, ne jamais publier.
# Écrit par la page de réglages de Nestor (http://127.0.0.1:8765/reglages) ou par
# outils\\recuperer_cles.bat ; vos modifications de nom, alias, genre, pièce, protection et
# avertissement sont gardées. Modèle commenté : appareils.exemple.yaml
"""
