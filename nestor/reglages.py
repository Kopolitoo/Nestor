"""Réglages depuis la page web : écrit config/appareils.yaml sans le modifier à la main.

- Seuls les champs que l'on règle sont changés : clés locales, points de données et tout ce
  que l'utilisateur a écrit lui-même sont gardés tels quels.
- Ce qui part vers le navigateur est choisi champ par champ (`_public`) : jamais de clé
  locale ni d'identifiant d'appareil.
- Avant chaque écriture, l'ancien fichier est copié dans appareils.precedent.yaml ; puis
  Nestor recharge la configuration sans redémarrer.
- La protection « interdit » de la prise de l'ordinateur est verrouillée : la page ne peut
  pas la retirer (seulement le fichier, à la main). Retirer « interdit » d'un autre appareil
  demande une confirmation.
"""

from __future__ import annotations

import base64
import io
import logging
import os
import shutil
import threading
from pathlib import Path

import yaml

from . import config, tuya_nuage
from .config import PROTECTIONS, SEUIL_W_DEFAUT
from .texte import normaliser, slug

log = logging.getLogger("nestor.reglages")

NOMS_ORDINATEUR = {"ordinateur", "ordi", "pc"}
TAILLE_NOM = 40
SEUIL_MAX_W = 4000
GENRES = ("f", "m")


class RefusReglage(Exception):
    """Réglage refusé : le message est à afficher tel quel."""


def verrouille(entree: dict) -> bool:
    """Protection non modifiable depuis la page : `verrou: true`, ou la prise de l'ordinateur
    en « interdit » (reconnue à son nom, à son nom dans l'application ou à ses alias)."""
    if entree.get("verrou") is True:
        return True
    noms = [entree.get("nom", ""), entree.get("nom_smart_life", ""),
            *config._liste(entree.get("alias"))]
    return (entree.get("protection") == "interdit"
            and any(slug(str(n)) in NOMS_ORDINATEUR for n in noms))


def _texte(valeur, champ: str, vide_permis: bool = True) -> str:
    if valeur is None:
        valeur = ""
    if not isinstance(valeur, str):
        raise RefusReglage(f"{champ} : texte attendu.")
    valeur = " ".join(valeur.split())
    if len(valeur) > TAILLE_NOM * 4:
        raise RefusReglage(f"{champ} : trop long.")
    if not valeur and not vide_permis:
        raise RefusReglage(f"{champ} : ne peut pas être vide.")
    return valeur


def _alias(valeur) -> list[str]:
    if isinstance(valeur, str):
        valeur = valeur.split(",")
    if not isinstance(valeur, list):
        raise RefusReglage("Alias : liste attendue.")
    resultat = []
    for a in valeur:
        a = _texte(a, "Alias")
        if a and normaliser(a) and normaliser(a) not in {normaliser(x) for x in resultat}:
            resultat.append(a)
    return resultat


def _png_qr(contenu: str) -> str:
    """Image du QR code, en data: URL (la page n'a le droit de charger rien d'autre)."""
    import qrcode
    image = qrcode.make(contenu, box_size=8, border=2)
    tampon = io.BytesIO()
    image.save(tampon, format="PNG")
    return "data:image/png;base64," + base64.b64encode(tampon.getvalue()).decode("ascii")


def _rechercher(appareils: list[dict], journal, exclure=()) -> None:
    """`exclure` : adresses d'appareils qui répondent déjà (inutile d'y essayer les autres)."""
    ips = [ip for ip in tuya_nuage.ips_tuya() if ip not in set(exclure)]
    tuya_nuage.localiser(appareils, ips, journal)


class Reglages:
    def __init__(self, maison, fichier: Path = config.FICHIER,
                 lire_nuage=tuya_nuage.lire_nuage, rechercher=_rechercher, image_qr=_png_qr):
        self.maison = maison
        self.fichier = Path(fichier)
        self._verrou = threading.RLock()
        self._lire_nuage = lire_nuage
        self._rechercher = rechercher
        self._image_qr = image_qr
        self.tuya = {"etape": "", "qr": "", "journal": [], "trouves": []}
        self._nuage: list[dict] = []          # avec les clés : ne quitte jamais Nestor
        self._annule = threading.Event()
        self._fil = None

    # ------------------------------------------------------------ fichier
    def lire(self) -> dict:
        if not self.fichier.exists():
            return {}
        return yaml.safe_load(self.fichier.read_text(encoding="utf-8")) or {}

    def ecrire(self, brut: dict) -> None:
        """Vérifie, sauvegarde l'ancien fichier, écrit le nouveau, recharge Maison."""
        cfg = config.depuis_dict(brut)            # une erreur ici : rien n'est écrit
        self.fichier.parent.mkdir(parents=True, exist_ok=True)
        if self.fichier.exists():
            shutil.copyfile(self.fichier, self.fichier.with_name("appareils.precedent.yaml"))
        texte = yaml.safe_dump(brut, allow_unicode=True, sort_keys=False, width=100)
        provisoire = self.fichier.with_name(self.fichier.name + ".nouveau")
        provisoire.write_text(tuya_nuage.ENTETE + "\n" + texte, encoding="utf-8")
        os.replace(provisoire, self.fichier)      # jamais de fichier à moitié écrit
        log.info("Configuration écrite (%d appareils)", len(cfg.appareils))
        self.maison.recharger(cfg)

    # ------------------------------------------------------------ vue pour la page
    @staticmethod
    def _public(entree: dict, categorie: str) -> dict:
        d = {
            "categorie": categorie,
            "ref": slug(str(entree.get("nom", ""))),
            "nom": str(entree.get("nom", "")),
            "type": str(entree.get("type") or ("prise" if categorie == "appareil"
                                                else "creality_ws")),
            "alias": config._liste(entree.get("alias")),
            "genre": str(entree.get("genre") or "f"),
            "piece": str(entree.get("piece") or ""),
            "alimente_par": str(entree.get("alimente_par") or entree.get("prise") or ""),
            "ip": str(entree.get("ip") or ""),
        }
        if categorie == "appareil":
            protection = str(entree.get("protection") or "aucune")
            d.update({
                "protection": protection if protection in PROTECTIONS else "confirmer",
                "seuil_w": float(entree.get("seuil_w", SEUIL_W_DEFAUT)),
                "avertissement": str(entree.get("avertissement") or ""),
                "verrou": verrouille(entree),
                "produit": str(entree.get("produit") or ""),
                "nom_application": str(entree.get("nom_smart_life") or ""),
            })
        return d

    def donnees(self) -> dict:
        with self._verrou:
            brut = self.lire()
        return {
            "pieces": config._liste(brut.get("pieces")),
            "appareils": [self._public(a, "appareil") for a in brut.get("appareils") or []],
            "imprimantes": [self._public(p, "imprimante")
                            for p in brut.get("imprimantes") or []],
            "protections": list(PROTECTIONS),
        }

    # ------------------------------------------------------------ appareils
    @staticmethod
    def _trouver(brut: dict, categorie: str, ref: str) -> dict:
        liste = brut.get("appareils" if categorie == "appareil" else "imprimantes") or []
        for e in liste:
            if slug(str(e.get("nom", ""))) == ref:
                return e
        raise RefusReglage("Appareil introuvable : la page n'est plus à jour, rechargez-la.")

    def modifier(self, corps: dict) -> dict:
        """corps : {categorie, ref, et les champs à changer : nom, alias, genre, piece,
        alimente_par, protection, seuil_w, avertissement ; confirme}."""
        categorie = corps.get("categorie", "appareil")
        if categorie not in ("appareil", "imprimante"):
            raise RefusReglage("Catégorie inconnue.")
        with self._verrou:
            brut = self.lire()
            e = self._trouver(brut, categorie, str(corps.get("ref") or ""))
            ancien_nom = str(e.get("nom", ""))
            anciens_noms = {normaliser(ancien_nom),
                            *(normaliser(a) for a in config._liste(e.get("alias")))}
            tous = [*(brut.get("appareils") or []), *(brut.get("imprimantes") or [])]
            autres = [x for x in tous if x is not e]

            nom = _texte(corps["nom"], "Nom", False) if "nom" in corps else ancien_nom
            if len(nom) > TAILLE_NOM:
                raise RefusReglage("Nom : trop long.")
            if not slug(nom):
                raise RefusReglage("Nom : il faut au moins une lettre ou un chiffre.")
            alias = (_alias(corps["alias"]) if "alias" in corps
                     else config._liste(e.get("alias")))
            # Un nom ou un alias ne doit désigner qu'un seul appareil.
            pris = {}
            for x in autres:
                for n in [x.get("nom", ""), *config._liste(x.get("alias"))]:
                    pris[normaliser(str(n))] = str(x.get("nom", ""))
            for n in [nom, *alias]:
                if normaliser(n) in pris:
                    raise RefusReglage(f"« {n} » désigne déjà {pris[normaliser(n)]}.")
            if slug(nom) in {slug(str(x.get("nom", ""))) for x in autres}:
                raise RefusReglage(f"« {nom} » ressemble trop au nom d'un autre appareil.")

            genre = corps.get("genre", e.get("genre", "f"))
            if genre not in GENRES:
                raise RefusReglage("Genre : f ou m.")
            piece = (_texte(corps["piece"], "Pièce") if "piece" in corps
                     else str(e.get("piece") or ""))
            pieces = config._liste(brut.get("pieces"))
            if piece and piece not in pieces:
                raise RefusReglage(f"La pièce « {piece} » n'existe pas.")

            mere = (_texte(corps["alimente_par"], "Prise mère") if "alimente_par" in corps
                    else str(e.get("alimente_par") or e.get("prise") or ""))
            if mere:
                mere = self._verifier_mere(brut, e, mere)

            reponse_question = None
            if categorie == "appareil":
                protection = corps.get("protection", e.get("protection") or "aucune")
                if protection not in PROTECTIONS:
                    raise RefusReglage("Protection inconnue.")
                ancienne = e.get("protection") or "aucune"
                if verrouille(e) and protection != ancienne:
                    raise RefusReglage(
                        f"La protection de {ancien_nom} est verrouillée : elle ne se change "
                        "pas depuis cette page.")
                if (ancienne == "interdit" and protection != "interdit"
                        and corps.get("confirme") is not True):
                    reponse_question = (f"Retirer la protection « interdit d'éteindre » de "
                                        f"{ancien_nom} ? On pourra alors l'éteindre.")
                seuil = corps.get("seuil_w", e.get("seuil_w", SEUIL_W_DEFAUT))
                if isinstance(seuil, bool) or not isinstance(seuil, (int, float)):
                    raise RefusReglage("Seuil : nombre de watts attendu.")
                if not 0 <= seuil <= SEUIL_MAX_W:
                    raise RefusReglage(f"Seuil : entre 0 et {SEUIL_MAX_W} watts.")
                avertissement = (_texte(corps["avertissement"], "Avertissement")
                                 if "avertissement" in corps
                                 else str(e.get("avertissement") or ""))
            if reponse_question:
                return {"ok": False, "reponse": reponse_question,
                        "confirmation": reponse_question, "forte": True}

            # ---- tout est valable : on modifie l'entrée (et seulement les champs réglés)
            if verrouille(e):
                e["verrou"] = True        # le verrou suit l'appareil même s'il est renommé
            e["nom"] = nom
            _mettre(e, "alias", alias)
            e["genre"] = genre
            _mettre(e, "piece", piece)
            e.pop("prise", None)          # ancien nom de « alimente_par »
            _mettre(e, "alimente_par", mere)
            if categorie == "appareil":
                _mettre(e, "protection", "" if protection == "aucune" else protection)
                if protection == "si_consomme" or "seuil_w" in e or "seuil_w" in corps:
                    e["seuil_w"] = int(seuil) if float(seuil).is_integer() else float(seuil)
                _mettre(e, "avertissement", avertissement)
            if normaliser(nom) != normaliser(ancien_nom):
                # Les appareils branchés sur celui-ci suivent son nouveau nom.
                for x in autres:
                    for champ in ("alimente_par", "prise"):
                        if x.get(champ) and normaliser(str(x[champ])) in anciens_noms:
                            x[champ] = nom
            self.ecrire(brut)
        return {"ok": True, "reponse": f"{nom[:1].upper()}{nom[1:]} : enregistré.",
                "ref": slug(nom)}

    @staticmethod
    def _verifier_mere(brut: dict, e: dict, mere: str) -> str:
        """La prise mère doit être une prise, pas l'appareil lui-même, sans boucle."""
        prises = {normaliser(str(x.get("nom", ""))): x for x in brut.get("appareils") or []
                  if (x.get("type") or "prise") == "prise"}
        trouvee = prises.get(normaliser(mere))
        if trouvee is None:
            raise RefusReglage(f"« {mere} » n'est pas une prise.")
        if trouvee is e:
            raise RefusReglage("Un appareil ne peut pas s'alimenter lui-même.")
        vues, x = set(), trouvee
        while x is not None and id(x) not in vues:
            vues.add(id(x))
            suivante = x.get("alimente_par") or x.get("prise")
            x = prises.get(normaliser(str(suivante))) if suivante else None
            if x is e:
                raise RefusReglage(f"{trouvee['nom']} est déjà branchée sur "
                                   f"{e.get('nom')} : ce serait une boucle.")
        return str(trouvee["nom"])

    # ------------------------------------------------------------ pièces
    def pieces(self, corps: dict) -> dict:
        """corps : {action: creer | renommer | supprimer | monter | descendre, nom, nouveau}."""
        action = corps.get("action")
        with self._verrou:
            brut = self.lire()
            pieces = config._liste(brut.get("pieces"))
            nom = _texte(corps.get("nom"), "Pièce", False)
            entrees = [*(brut.get("appareils") or []), *(brut.get("imprimantes") or [])]
            if action == "creer":
                if len(nom) > TAILLE_NOM:
                    raise RefusReglage("Nom de pièce trop long.")
                if normaliser(nom) in {normaliser(p) for p in pieces}:
                    raise RefusReglage(f"La pièce « {nom} » existe déjà.")
                pieces.append(nom)
                reponse = f"Pièce « {nom} » créée."
            elif nom not in pieces:
                raise RefusReglage(f"La pièce « {nom} » n'existe pas.")
            elif action == "renommer":
                nouveau = _texte(corps.get("nouveau"), "Nouveau nom", False)
                if len(nouveau) > TAILLE_NOM:
                    raise RefusReglage("Nom de pièce trop long.")
                if normaliser(nouveau) in {normaliser(p) for p in pieces if p != nom}:
                    raise RefusReglage(f"La pièce « {nouveau} » existe déjà.")
                pieces[pieces.index(nom)] = nouveau
                for x in entrees:
                    if x.get("piece") == nom:
                        x["piece"] = nouveau
                reponse = f"Pièce renommée : « {nouveau} »."
            elif action == "supprimer":
                pieces.remove(nom)
                for x in entrees:
                    if x.get("piece") == nom:
                        x.pop("piece")
                reponse = f"Pièce « {nom} » supprimée ; ses appareils sont sans pièce."
            elif action in ("monter", "descendre"):
                i = pieces.index(nom)
                j = i - 1 if action == "monter" else i + 1
                if 0 <= j < len(pieces):
                    pieces[i], pieces[j] = pieces[j], pieces[i]
                reponse = "Ordre des pièces changé."
            else:
                raise RefusReglage("Action inconnue.")
            _mettre(brut, "pieces", pieces)
            self.ecrire(brut)
        return {"ok": True, "reponse": reponse}

    # ------------------------------------------------------------ compte Tuya
    def tuya_etat(self) -> dict:
        with self._verrou:
            return {"etape": self.tuya["etape"], "qr": self.tuya["qr"],
                    "journal": list(self.tuya["journal"][-40:]),
                    "trouves": [dict(t) for t in self.tuya["trouves"]]}

    def _journal(self, texte: str) -> None:
        with self._verrou:
            self.tuya["journal"].append(texte)
        log.info("Tuya : %s", texte)

    def tuya_demarrer(self, code: str) -> dict:
        code = "".join(str(code or "").split())
        if not code or len(code) > 64:
            raise RefusReglage("Tapez d'abord le code utilisateur.")
        with self._verrou:
            if self._fil is not None and self._fil.is_alive():
                raise RefusReglage("Une connexion est déjà en cours.")
            self._annule = threading.Event()
            self.tuya = {"etape": "qr_demande", "qr": "", "journal": ["Demande du QR code…"],
                         "trouves": []}
            self._nuage = []
            self._fil = threading.Thread(target=self._travail, args=(code, self._annule),
                                         name="tuya", daemon=True)
            self._fil.start()
        return {"ok": True, "reponse": "Demande du QR code…"}

    def tuya_annuler(self) -> dict:
        self._annule.set()
        return {"ok": True, "reponse": "Annulé."}

    def _travail(self, code: str, annule: threading.Event) -> None:
        def montrer_qr(contenu):
            image = self._image_qr(contenu)
            with self._verrou:
                self.tuya.update(etape="qr", qr=image)
            self._journal("Scannez le QR code avec l'application, puis confirmez.")

        try:
            nuage = self._lire_nuage(code, montrer_qr, self._journal, annule)
            with self._verrou:
                self.tuya.update(etape="recherche", qr="")
            self._journal(f"{len(nuage)} appareils dans le compte. Recherche sur le réseau "
                          "local (jusqu'à une minute)…")
            with self._verrou:
                brut = self.lire()
            connus = {a.get("id"): a for a in brut.get("appareils") or []}
            a_chercher = []
            for n in nuage:
                ancien = connus.get(n["id"], {})
                a_chercher.append({"id": n["id"], "cle": n["cle"],
                                   "nom": ancien.get("nom") or n["nom_app"],
                                   "ip": ancien.get("ip") or ""})
            self._rechercher(a_chercher, self._journal)
            places = {a["id"]: a for a in a_chercher}
            with self._verrou:
                # Relu : la page a pu changer le fichier pendant la recherche.
                brut = self.lire()
                connus = {a.get("id"): a for a in brut.get("appareils") or []}
                mis_a_jour = 0
                for n in nuage:
                    p = places[n["id"]]
                    n["ip"], n["version"] = p.get("ip") or "", p.get("version")
                    e = connus.get(n["id"])
                    if e is not None:
                        # Clé (change si l'appareil est réappairé), adresse, points de données.
                        e.update(tuya_nuage.donnees_nuage(n))
                        if n["ip"]:
                            e["ip"] = n["ip"]
                        if n["version"]:
                            e["version"] = n["version"]
                        mis_a_jour += 1
                if mis_a_jour:
                    self.ecrire(brut)
                self._nuage = nuage
                self.tuya["trouves"] = [self._trouve_public(i, n, n["id"] in connus)
                                        for i, n in enumerate(nuage)]
                self.tuya["etape"] = "fini"
            nouveaux = sum(1 for t in self.tuya["trouves"] if not t["deja"])
            self._journal(f"Terminé : {mis_a_jour} déjà dans Nestor (clés et adresses mises "
                          f"à jour), {nouveaux} à ajouter.")
        except Exception as e:
            log.warning("Compte Tuya : %s", e)
            with self._verrou:
                self.tuya.update(etape="erreur", qr="")
            self._journal(f"Erreur : {e}")

    def chercher_absents(self) -> dict:
        """Sans le nuage : cherche sur le réseau local les appareils qui ne répondent pas
        (sans adresse, ou dont l'adresse a changé), avec les clés déjà connues."""
        with self._verrou:
            if self._fil is not None and self._fil.is_alive():
                raise RefusReglage("Une recherche est déjà en cours.")
            brut = self.lire()
            absents, occupees = [], []
            for e in brut.get("appareils") or []:
                objet = self.maison.appareils.get(slug(str(e.get("nom", ""))))
                en_ligne = objet is not None and objet.dernier_etat.get("en_ligne") is True
                if en_ligne and e.get("ip"):
                    occupees.append(e["ip"])
                elif not en_ligne and e.get("id") and e.get("cle"):
                    absents.append({"id": e["id"], "cle": e["cle"], "nom": e["nom"],
                                    "ip": e.get("ip") or ""})
            if not absents:
                return {"ok": True, "reponse": "Tous les appareils répondent."}
            self._annule = threading.Event()
            noms = ", ".join(a["nom"] for a in absents)
            self.tuya = {"etape": "recherche", "qr": "", "trouves": [],
                         "journal": [f"Recherche sur le réseau local : {noms} "
                                     "(jusqu'à une minute)…"]}
            self._fil = threading.Thread(target=self._travail_absents,
                                         args=(absents, occupees),
                                         name="recherche", daemon=True)
            self._fil.start()
        return {"ok": True, "reponse": "Recherche en cours…"}

    def _travail_absents(self, absents: list[dict], occupees: list[str]) -> None:
        try:
            self._rechercher(absents, self._journal, exclure=occupees)
            trouves = {a["id"]: a for a in absents if a.get("ip") and a.get("version")}
            with self._verrou:
                if trouves:
                    brut = self.lire()
                    for e in brut.get("appareils") or []:
                        a = trouves.get(e.get("id"))
                        if a is not None:
                            e["ip"], e["version"] = a["ip"], a["version"]
                    self.ecrire(brut)
                self.tuya["etape"] = "fini"
            reste = len(absents) - len(trouves)
            texte = f"Terminé : {len(trouves)} retrouvé{'s' if len(trouves) > 1 else ''}."
            if reste:
                texte += (" Pour les autres : vérifiez qu'ils sont branchés ; s'ils ont été "
                          "réappairés dans l'application, leur clé a changé : relisez le "
                          "compte Tuya (QR code).")
            self._journal(texte)
            # Les retrouvés répondent tout de suite sur la page, sans attendre le relevé.
            for a in trouves.values():
                objet = self.maison.appareils.get(slug(a["nom"]))
                if objet is not None:
                    objet.etat()
        except Exception as e:
            log.warning("Recherche des absents : %s", e)
            with self._verrou:
                self.tuya["etape"] = "erreur"
            self._journal(f"Erreur : {e}")

    @staticmethod
    def _trouve_public(i: int, n: dict, deja: bool) -> dict:
        return {"ref": str(i), "nom_application": str(n.get("nom_app") or ""),
                "produit": str(n.get("produit") or ""),
                "type": "ampoule" if tuya_nuage.est_lumiere(n) else "prise",
                "ip": str(n.get("ip") or ""), "deja": deja}

    def tuya_ajouter(self, ref: str) -> dict:
        with self._verrou:
            try:
                n = self._nuage[int(ref)]
            except (ValueError, IndexError, TypeError):
                raise RefusReglage("Appareil introuvable : recommencez la connexion.") from None
            brut = self.lire()
            appareils = brut.setdefault("appareils", []) or []
            brut["appareils"] = appareils
            if any(a.get("id") == n["id"] for a in appareils):
                raise RefusReglage("Cet appareil est déjà ajouté.")
            noms = {normaliser(str(x.get("nom", ""))) for x in
                    [*appareils, *(brut.get("imprimantes") or [])]}
            entree = tuya_nuage.nouvelle_entree(n, noms)
            entree["ip"] = n.get("ip") or ""
            if n.get("version"):
                entree["version"] = n["version"]
            appareils.append(entree)
            self.ecrire(brut)
            for t in self.tuya["trouves"]:
                if t["ref"] == str(ref):
                    t["deja"] = True
        return {"ok": True, "reponse": f"{entree['nom']} ajouté.", "ref": slug(entree["nom"])}


def _mettre(d: dict, cle: str, valeur) -> None:
    """Écrit la valeur, ou retire la clé si la valeur est vide (fichier plus lisible)."""
    if valeur in ("", None, []):
        d.pop(cle, None)
    else:
        d[cle] = valeur
