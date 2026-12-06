"""Le cœur : la liste des appareils, les ordres, les protections et les réponses à dire."""

from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from . import appareils as mod_appareils
from . import imprimantes as mod_imprimantes
from .appareils import AmpouleTuya, Appareil, ErreurAppareil
from .config import Config
from .phrases import Comprehension, Intention
from .texte import nom_couleur, normaliser, trouver_couleur

log = logging.getLogger("nestor")

INTERVALLE_RELEVE = 15     # secondes entre deux relevés automatiques de l'état
PAS_LUMINOSITE = 20        # « monte / baisse la lumière »


@dataclass
class Resultat:
    ok: bool
    reponse: str                              # phrase à dire ou afficher
    confirmation: str | None = None           # question à poser avant d'agir (Oui / Non)
    etat: dict | None = None
    details: dict = field(default_factory=dict)

    def en_dict(self) -> dict:
        d = {"ok": self.ok, "reponse": self.reponse}
        if self.confirmation:
            d["confirmation"] = self.confirmation
        if self.etat is not None:
            d["etat"] = self.etat
        if self.details:
            d.update(self.details)
        return d


def _majuscule(texte: str) -> str:
    return texte[:1].upper() + texte[1:]


def _le(appareil) -> str:
    """« la galaxie », « le radiateur », « l'ordinateur », « la 3D »."""
    nom = appareil.nom
    if normaliser(nom)[:1] in tuple("aeiouyh"):
        return f"l'{nom}"
    return ("la " if getattr(appareil.cfg, "genre", "f") == "f" else "le ") + nom


def _de(appareil) -> str:
    """« de la galaxie », « du radiateur », « de l'ordinateur »."""
    le = _le(appareil)
    return "du " + le[3:] if le.startswith("le ") else "de " + le


def _liste(noms: list[str]) -> str:
    """« K1 », « K1 et Ender », « A, B et C »."""
    noms = list(noms)
    return noms[0] if len(noms) == 1 else ", ".join(noms[:-1]) + " et " + noms[-1]


def _accord(appareil, mot: str) -> str:
    """« allumé » + e si l'appareil est au féminin."""
    return mot + ("e" if getattr(appareil.cfg, "genre", "f") == "f" else "")


def _duree(secondes) -> str:
    if not isinstance(secondes, (int, float)) or secondes <= 0:
        return ""
    minutes = int(secondes // 60)
    h, m = divmod(minutes, 60)
    if h and m:
        return f"{h} h {m:02d}"
    if h:
        return f"{h} h"
    return f"{m} min"


class Maison:
    def __init__(self, cfg: Config, fabrique_appareil=mod_appareils.creer,
                 fabrique_imprimante=mod_imprimantes.creer, historique=None):
        # Historique de la consommation (maison.historique.Historique), ou None.
        self.historique = historique
        self._fabrique_appareil = fabrique_appareil
        self._fabrique_imprimante = fabrique_imprimante
        self.appareils: dict[str, Appareil] = {}
        self.imprimantes = {}
        self._arret = threading.Event()
        self._fil = None
        self.recharger(cfg)

    def recharger(self, cfg: Config) -> None:
        """(Re)construit les appareils depuis la configuration, sans arrêter le service : la
        page de réglages s'en sert après avoir écrit config/appareils.yaml. Le dernier état
        connu de chaque appareil est gardé (même après un changement de nom)."""
        def cle(objet):
            return getattr(objet.cfg, "id", "") or objet.slug

        anciens = {cle(o): o for o in self._tous()}
        appareils: dict[str, Appareil] = {}
        for c in cfg.appareils:
            a = self._fabrique_appareil(c)
            appareils[a.slug] = a
        imprimantes = {}
        for c in cfg.imprimantes:
            p = self._fabrique_imprimante(c)
            imprimantes[p.slug] = p
        for objet in [*appareils.values(), *imprimantes.values()]:
            ancien = anciens.get(cle(objet))
            if ancien is not None and type(ancien) is type(objet):
                objet.dernier_etat, objet.date_etat = ancien.dernier_etat, ancien.date_etat
                if self.historique is not None and ancien.slug != objet.slug:
                    # Une prise renommée garde son historique de consommation.
                    try:
                        self.historique.renommer(ancien.slug, objet.slug)
                    except Exception:
                        log.exception("Historique : renommage de %s impossible", ancien.slug)

        ampoules = [s for s, a in appareils.items() if a.type == "ampoule"]
        comprehension = Comprehension(
            # Les imprimantes sont aussi des cibles : « allume la K1 » allume sa prise.
            {**{s: [a.nom, *a.cfg.alias] for s, a in appareils.items()},
             **{s: [p.nom, *p.cfg.alias] for s, p in imprimantes.items()}},
            ampoule=ampoules[0] if ampoules else None,
            imprimantes={s: [p.nom, *p.cfg.alias] for s, p in imprimantes.items()},
            ampoules=set(ampoules),
        )
        # Appareils imbriqués : qui est alimenté par quelle prise (« alimente_par »).
        enfants: dict[str, list] = {}
        for objet in [*appareils.values(), *imprimantes.values()]:
            objet.parent = None
            nom_parent = getattr(objet.cfg, "alimente_par", "") or getattr(objet.cfg, "prise", "")
            if not nom_parent:
                continue
            parent = appareils.get(comprehension.appareil(normaliser(nom_parent)) or "")
            if parent is None or parent is objet:
                log.warning("%s : alimenté par « %s », appareil inconnu", objet.nom, nom_parent)
                continue
            objet.parent = parent
            enfants.setdefault(parent.slug, []).append(objet)
        # Tout est prêt : on remplace d'un coup.
        self.cfg, self.appareils, self.imprimantes = cfg, appareils, imprimantes
        self.comprehension, self.enfants = comprehension, enfants

    # ------------------------------------------------------------ relevés
    def _tous(self) -> list:
        return list(self.appareils.values()) + list(self.imprimantes.values())

    def relever_tout(self) -> None:
        """Lit l'état de tout le monde en parallèle (un appareil lent ne bloque pas les autres)."""
        tous = self._tous()
        if not tous:
            return
        with ThreadPoolExecutor(max_workers=min(8, len(tous))) as pool:
            list(pool.map(lambda x: x.etat(), tous))
        if self.historique is not None:
            try:
                self.historique.noter(self.mesures())
            except Exception:
                log.exception("Historique : enregistrement impossible")

    def mesures(self) -> dict[str, float]:
        """La puissance (W) de chaque prise qui répond et la mesure (dernier relevé)."""
        mesures = {}
        for slug, a in self.appareils.items():
            etat = a.dernier_etat
            w = etat.get("puissance_w")
            if a.type == "prise" and etat.get("en_ligne") and isinstance(w, (int, float)):
                mesures[slug] = w
        return mesures

    def prises_mesurees(self) -> list[dict]:
        """Les prises qui mesurent (maintenant ou dans l'historique), dans l'ordre de la config."""
        connues = set(self.mesures())
        if self.historique is not None:
            connues |= set(self.historique.prises())
        return [{"slug": s, "nom": a.nom} for s, a in self.appareils.items() if s in connues]

    def demarrer_releves(self) -> None:
        def boucle():
            while not self._arret.is_set():
                try:
                    self.relever_tout()
                except Exception:
                    log.exception("Relevé automatique")
                self._arret.wait(INTERVALLE_RELEVE)
        self._fil = threading.Thread(target=boucle, name="releves", daemon=True)
        self._fil.start()

    def arreter(self) -> None:
        self._arret.set()

    def _description(self, objet) -> dict:
        d = objet.description()
        d["piece"] = objet.cfg.piece
        if objet.parent is not None:
            d["alimente_par"] = objet.parent.nom
        if self.enfants.get(objet.slug):
            d["alimente"] = [e.nom for e in self.enfants[objet.slug]]
        return d

    def etat_general(self) -> dict:
        return {
            "pieces": list(self.cfg.pieces),
            "appareils": [self._description(a) for a in self.appareils.values()],
            "imprimantes": [self._description(p) for p in self.imprimantes.values()],
            "heure": time.time(),
        }

    # ------------------------------------------------------------ recherche
    def trouver(self, slug_ou_nom: str | None):
        """Appareil (ou imprimante) par son slug ou son nom dit."""
        if not slug_ou_nom:
            return None
        if slug_ou_nom in self.appareils:
            return self.appareils[slug_ou_nom]
        if slug_ou_nom in self.imprimantes:
            return self.imprimantes[slug_ou_nom]
        slug = self.comprehension.appareil(normaliser(slug_ou_nom)) or ""
        return self.appareils.get(slug) or self.imprimantes.get(slug)

    def _en_impression(self, prise: Appareil) -> list[tuple[object, dict]]:
        """Imprimantes (même branchées plus loin) alimentées par cette prise qui impriment."""
        trouvees = []
        for enfant in self.enfants.get(prise.slug, []):
            if enfant.type == "imprimante":
                etat = enfant.etat()
                if etat.get("en_impression"):
                    trouvees.append((enfant, etat))
            trouvees += self._en_impression(enfant) if enfant.slug in self.enfants else []
        return trouvees

    # ------------------------------------------------------------ ordres
    def executer(self, action: str, cible: str | None = None, valeur=None,
                 confirme: bool = False) -> Resultat:
        """Point d'entrée commun de Vocea (par une phrase) et de Prunel (par un bouton)."""
        try:
            if action == "impression":
                return self._impression(cible)
            appareil = self.trouver(cible)
            if action in ("luminosite", "couleur", "blanc") and appareil is None:
                appareil = self.appareils.get(self.comprehension.ampoule or "")
            if appareil is None:
                return Resultat(False, "Je ne sais pas quel appareil vous voulez.")
            if appareil.type == "imprimante":
                return self._imprimante(appareil, action, confirme)
            if action == "allumer":
                return self._allumer(appareil, True, confirme)
            if action == "eteindre":
                return self._allumer(appareil, False, confirme)
            if action == "basculer":
                allume = appareil.etat().get("allume")
                return self._allumer(appareil, not allume, confirme)
            if action == "etat":
                return self._dire_etat(appareil)
            if action == "consommation":
                return self._consommation(appareil)
            if action in ("luminosite", "couleur", "blanc"):
                return self._regler_ampoule(appareil, action, valeur)
            return Resultat(False, f"Je ne connais pas l'ordre « {action} ».")
        except ErreurAppareil as e:
            log.warning("%s %s : %s", action, cible, e)
            return Resultat(False, "L'appareil ne répond pas.")
        except (TypeError, ValueError) as e:
            log.warning("%s %s %r : valeur incorrecte (%s)", action, cible, valeur, e)
            return Resultat(False, "Valeur incorrecte.")
        except Exception:
            log.exception("%s %s : erreur imprévue", action, cible)
            return Resultat(False, "Erreur imprévue, voir le journal de Nestor.")

    def comprendre(self, texte: str) -> dict:
        """Dit si la phrase est un ordre pour la maison, SANS rien exécuter (Vocea s'en sert
        pour savoir si une phrase de Whisper est une commande ou du texte à taper)."""
        i = self.comprehension.comprendre(texte)
        if i is None:
            return {"compris": False}
        return {"compris": True, "intention": {"action": i.action, "cible": i.cible,
                                               "valeur": i.valeur}}

    def listes(self) -> dict:
        """Noms à reconnaître : appareils, ampoules (réglables), imprimantes, couleurs."""
        def noms(objets):
            return sorted({n for o in objets for n in (o.nom, *o.cfg.alias)})
        from .texte import BLANCS, COULEURS
        return {
            # « allume la K1 » allume sa prise : les imprimantes sont aussi des appareils.
            "appareils": noms(self._tous()),
            "ampoules": noms(a for a in self.appareils.values() if a.type == "ampoule"),
            "imprimantes": noms(self.imprimantes.values()),
            "couleurs": sorted(set(COULEURS) | set(BLANCS)),
        }

    def phrase(self, texte: str, confirme: bool = False) -> Resultat:
        intention: Intention | None = self.comprehension.comprendre(texte)
        if intention is None:
            return Resultat(False, "Je n'ai pas compris.", details={"compris": False})
        log.info("Phrase comprise : %s %s %s", intention.action, intention.cible,
                 intention.valeur)
        r = self.executer(intention.action, intention.cible, intention.valeur, confirme)
        r.details.setdefault("compris", True)
        r.details["intention"] = {"action": intention.action, "cible": intention.cible,
                                  "valeur": intention.valeur}
        return r

    # ------------------------------------------------------------ détails
    @staticmethod
    def _phrase_impressions(impressions) -> str:
        """« K1 est en train d'imprimer (45 %). »"""
        morceaux = []
        for p, etat in impressions:
            pct = etat.get("progression")
            morceaux.append(f"{p.nom} est en train d'imprimer"
                            f"{f' ({pct} %)' if pct is not None else ''}.")
        return " ".join(morceaux)

    def _imprimante(self, imp, action: str, confirme: bool) -> Resultat:
        """Une imprimante n'a pas d'interrupteur : on agit sur la prise qui l'alimente."""
        nom = _majuscule(imp.nom)
        if action == "etat":
            return self._impression(imp.slug)
        prise = imp.parent
        if action == "consommation":
            if prise is None:
                return Resultat(False, f"Je ne connais pas la consommation {_de(imp)}.")
            r = self._consommation(prise)
            if r.ok:
                r.reponse = f"{nom}, par {_le(prise)} : {r.reponse.split(' : ', 1)[-1]}"
            return r
        if action not in ("allumer", "eteindre", "basculer"):
            return Resultat(False, f"{nom} ne se règle pas.")
        if prise is None:
            return Resultat(False, f"Je ne sais pas quelle prise alimente {_le(imp)}.")
        if action == "basculer":
            action = "eteindre" if prise.etat().get("allume") else "allumer"
        if action == "allumer":
            r = self._allumer(prise, True, confirme)
            if r.ok:
                r.reponse = f"{r.reponse} {nom} est {_accord(imp, 'alimenté')}."
            return r
        # Éteindre une imprimante = couper sa prise, et donc tout ce qu'elle alimente.
        autres = [e.nom for e in self.enfants.get(prise.slug, []) if e is not imp]
        if prise.cfg.protection != "interdit" and autres and not confirme:
            question = (f"Éteindre {imp.nom} coupe {_le(prise)}, qui alimente aussi "
                        f"{_liste(autres)}.")
            impressions = self._en_impression(prise)
            if impressions:
                question += " " + self._phrase_impressions(impressions)
            question += " Continuer ?"
            return Resultat(False, question, confirmation=question,
                            etat=self._description(prise))
        return self._allumer(prise, False, confirme)

    def _allumer(self, a: Appareil, allumer: bool, confirme: bool) -> Resultat:
        nom = _majuscule(a.nom)
        etat = None
        if not allumer:
            if a.cfg.protection == "interdit":
                texte = f"Je ne peux pas éteindre {_le(a)} : c'est une protection."
                if a.cfg.avertissement:
                    texte += " " + a.cfg.avertissement
                return Resultat(False, texte)
            impressions = [] if confirme else self._en_impression(a)
            consomme, demander_conso = None, False
            if a.cfg.protection == "si_consomme" and not confirme:
                watts = a.etat().get("puissance_w")
                # Consommation inconnue : on demande aussi, par prudence.
                demander_conso = watts is None or watts > a.cfg.seuil_w
                consomme = watts if demander_conso else None
            if not confirme and (a.cfg.protection == "confirmer" or impressions
                                 or demander_conso):
                question = f"Éteindre {_le(a)} ?"
                if consomme is not None:
                    question = f"{nom} consomme {round(consomme)} watts. L'éteindre ?"
                enfants = [e.nom for e in self.enfants.get(a.slug, [])]
                if enfants:
                    question = question.replace(
                        " ?", f" ({'elle' if a.cfg.genre == 'f' else 'il'} alimente "
                              f"{_liste(enfants)}) ?", 1)
                if impressions:
                    question = (f"{self._phrase_impressions(impressions)} "
                                f"Éteindre {_le(a)} quand même ?")
                elif a.cfg.avertissement:
                    question = f"{a.cfg.avertissement} {question}"
                return Resultat(False, question, confirmation=question,
                                etat=self._description(a))
        elif a.parent is not None and a.parent.etat().get("allume") is False:
            # Appareil branché sur une prise éteinte : on allume d'abord la prise.
            r = self._allumer(a.parent, True, confirme)
            if not r.ok:
                return r
            try:
                etat = a.allumer(True)
            except ErreurAppareil:
                etat = {"en_ligne": False}
            if not etat.get("en_ligne"):
                # Normal : il lui faut quelques secondes pour se connecter au Wi-Fi.
                return Resultat(True, f"{_majuscule(_le(a.parent))} est allumée : {a.nom} "
                                      f"sera prêt{'e' if a.cfg.genre == 'f' else ''} dans "
                                      f"quelques secondes.", etat=etat)
        if etat is None:
            etat = a.allumer(allumer)
        if not etat.get("en_ligne"):
            return Resultat(False, f"{nom} ne répond pas.", etat=etat)
        if bool(etat.get("allume")) != allumer:
            return Resultat(False, f"{nom} n'a pas obéi.", etat=etat)
        mot = _accord(a, "allumé" if allumer else "éteint")
        return Resultat(True, f"{nom} {mot}.", etat=etat)

    def _dire_etat(self, a: Appareil) -> Resultat:
        etat = a.etat()
        nom = _majuscule(a.nom)
        if not etat.get("en_ligne"):
            return Resultat(False, f"{nom} ne répond pas.", etat=etat)
        mot = _accord(a, "allumé" if etat.get("allume") else "éteint")
        texte = f"{nom} est {mot}."
        if etat.get("puissance_w") is not None and etat.get("allume"):
            texte += f" {round(etat['puissance_w'])} watts."
        return Resultat(True, texte, etat=etat)

    def _consommation(self, a: Appareil) -> Resultat:
        etat = a.etat()
        nom = _majuscule(a.nom)
        if not etat.get("en_ligne"):
            return Resultat(False, f"{nom} ne répond pas.", etat=etat)
        watts = etat.get("puissance_w")
        if watts is None:
            return Resultat(False, f"Je ne connais pas la consommation {_de(a)}.", etat=etat)
        return Resultat(True, f"{nom} : {round(watts)} watt{'s' if round(watts) > 1 else ''}.",
                        etat=etat)

    def _regler_ampoule(self, a: Appareil, action: str, valeur) -> Resultat:
        if not isinstance(a, AmpouleTuya):
            return Resultat(False, f"{_majuscule(a.nom)} n'est pas une ampoule réglable.")
        nom = _majuscule(a.nom)
        if action == "luminosite":
            if valeur in ("+", "-"):
                actuel = a.etat().get("luminosite") or 50
                if not a.dernier_etat.get("allume"):
                    actuel = 0 if valeur == "+" else actuel
                valeur = actuel + (PAS_LUMINOSITE if valeur == "+" else -PAS_LUMINOSITE)
            valeur = max(0, min(100, int(valeur)))
            etat = a.regler_luminosite(valeur)
            texte = f"{nom} à {valeur} %." if valeur else f"{nom} {_accord(a, 'éteint')}."
        elif action == "couleur" and isinstance(valeur, str) and not valeur.startswith("#"):
            # Nom de couleur envoyé par un bouton : « bleu », « blanc chaud »…
            trouve = trouver_couleur(normaliser(valeur))
            if trouve is None:
                return Resultat(False, f"Je ne connais pas la couleur « {valeur} ».")
            r = self._regler_ampoule(a, "couleur" if trouve[0] == "couleur" else "blanc",
                                     trouve[1])
            if r.ok:
                r.reponse = f"{nom} en {nom_couleur(normaliser(valeur))}."
            return r
        elif action == "couleur":
            rgb = tuple(int(c) for c in valeur) if not isinstance(valeur, str) else _hex(valeur)
            etat = a.regler_couleur(rgb)
            texte = f"{nom} en couleur."
        else:
            etat = a.regler_blanc(int(valeur if valeur is not None else 50))
            texte = f"{nom} en blanc."
        if not etat.get("en_ligne"):
            return Resultat(False, f"{nom} ne répond pas.", etat=etat)
        return Resultat(True, texte, etat=etat)

    def _impression(self, cible: str | None) -> Resultat:
        p = self.imprimantes.get(cible or "") or next(iter(self.imprimantes.values()), None)
        if p is None:
            return Resultat(False, "Aucune imprimante n'est configurée.")
        p.etat()
        etat = self._description(p)
        prise = p.parent
        prise_allumee = prise.etat().get("allume") if prise is not None else None
        if etat.get("en_ligne") is None:
            # Imprimante que l'on ne peut pas interroger (Ender) : on dit ce que l'on sait.
            texte = f"Je ne peux pas interroger {_le(p)}."
            if prise is not None and prise_allumee is not None:
                texte += (f" {_majuscule(_le(prise))} est "
                          f"{_accord(prise, 'allumé' if prise_allumee else 'éteint')}.")
            return Resultat(False, texte, etat=etat)
        if not etat.get("en_ligne"):
            if prise is not None and prise_allumee is False:
                texte = f"{p.nom} est éteinte : {_le(prise)} est coupée."
            else:
                texte = f"{p.nom} ne répond pas."
            return Resultat(False, texte, etat=etat)
        morceaux = [f"{p.nom} : {etat.get('etat') or 'état inconnu'}"]
        if etat.get("en_impression"):
            if etat.get("progression") is not None:
                morceaux.append(f"{etat['progression']} %")
            reste = _duree(etat.get("temps_restant_s"))
            if reste:
                morceaux.append(f"encore {reste}")
        texte = ", ".join(morceaux) + "."
        if etat.get("buse_c") is not None:
            texte += f" Buse {round(etat['buse_c'])} degrés"
            if etat.get("plateau_c") is not None:
                texte += f", plateau {round(etat['plateau_c'])}"
            texte += "."
        return Resultat(True, texte, etat=etat)


def _hex(code: str) -> tuple[int, int, int]:
    code = code.lstrip("#")
    if len(code) != 6:
        raise ValueError("couleur attendue sous la forme #rrggbb")
    return tuple(int(code[i:i + 2], 16) for i in (0, 2, 4))
