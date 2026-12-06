"""Les rappels des tâches : une notification Windows, avec son, à l'heure dite.

Un fil regarde les notes toutes les 20 secondes. Un rappel arrivé à échéance est montré une
seule fois : ceux déjà montrés sont notés dans `Documents\\Nestor\\rappels_montres.json` (hors
du dépôt). Si le PC était éteint à l'heure du rappel, il est montré au démarrage, en retard,
tant qu'il a moins de 24 heures. Sans Internet : tout se passe sur le PC.

Rendez-vous de l'agenda : prévenu AVANCE_AGENDA (1 heure) avant, jusqu'à l'heure du
rendez-vous (pas après). Les rendez-vous « toute la journée » ne sonnent pas.
"""

from __future__ import annotations

import base64
import json
import logging
import subprocess
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable
from urllib.parse import quote
from xml.sax.saxutils import escape

from . import dates

log = logging.getLogger("nestor.rappels")

INTERVALLE_S = 20
AVANCE_AGENDA = timedelta(hours=1)
RETARD_MAX = timedelta(hours=24)       # au-delà, un rappel manqué n'est plus montré
GARDER = timedelta(days=7)             # mémoire des rappels déjà montrés
# Identifiant d'application de PowerShell : permet une notification sans installer d'application.
APP_ID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"


def _cle(r: dict) -> str:
    return f"{r['chemin']}|{r['texte']}|{r['rappel']:%Y-%m-%d %H:%M}"


def xml_notification(titre: str, texte: str, lien: str) -> str:
    """La notification Windows : style « rappel » (reste affichée jusqu'à un clic), son de
    rappel, bouton « Voir » qui ouvre la page des notes, bouton « OK » qui la ferme."""
    t, x, u = escape(titre), escape(texte), escape(lien, {'"': "&quot;"})
    return (f'<toast scenario="reminder" activationType="protocol" launch="{u}">'
            f'<visual><binding template="ToastGeneric"><text>{t}</text><text>{x}</text>'
            f'</binding></visual>'
            f'<audio src="ms-winsoundevent:Notification.Reminder"/>'
            f'<actions><action content="Voir" activationType="protocol" arguments="{u}"/>'
            f'<action content="OK" activationType="system" arguments="dismiss"/></actions>'
            f'</toast>')


def notifier_windows(titre: str, texte: str, lien: str) -> None:
    """Montre la notification par PowerShell (aucune dépendance), sans fenêtre."""
    xml = xml_notification(titre, texte, lien).replace("'", "''")
    script = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, "
        "ContentType = WindowsRuntime] > $null;"
        "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, "
        "ContentType = WindowsRuntime] > $null;"
        "$x = New-Object Windows.Data.Xml.Dom.XmlDocument;"
        f"$x.LoadXml('{xml}');"
        "$n = New-Object Windows.UI.Notifications.ToastNotification $x;"
        f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{APP_ID}')"
        ".Show($n);")
    code = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", code],
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                   capture_output=True, timeout=30, check=False)


class Rappels:
    def __init__(self, carnet, port: int = 8765, agenda=None,
                 notifier: Callable[[str, str, str], None] = notifier_windows,
                 fichier: Path | None = None,
                 maintenant: Callable[[], datetime] = datetime.now) -> None:
        self.carnet = carnet
        self.agenda = agenda
        self.port = port
        self.notifier = notifier
        self.fichier = Path(fichier) if fichier else carnet.racine.parent / "rappels_montres.json"
        self.maintenant = maintenant
        self._arret = threading.Event()
        self._fil: threading.Thread | None = None
        self._montres = self._charger()

    # ------------------------------------------------------------ mémoire
    def _charger(self) -> dict[str, str]:
        try:
            donnees = json.loads(self.fichier.read_text(encoding="utf-8"))
            return {str(k): str(v) for k, v in donnees.items()}
        except (OSError, ValueError, AttributeError):
            return {}

    def _enregistrer(self) -> None:
        try:
            self.fichier.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.fichier.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._montres, ensure_ascii=False, indent=0),
                           encoding="utf-8")
            tmp.replace(self.fichier)
        except OSError:
            log.exception("Impossible d'enregistrer %s", self.fichier)

    # ------------------------------------------------------------ vérification
    def verifier(self) -> list[dict]:
        """Montre les rappels arrivés à échéance et pas encore montrés ; les renvoie."""
        maintenant = self.maintenant()
        montres = []
        for r in self.carnet.rappels():
            if r["rappel"] > maintenant:
                break                                       # triés : les suivants sont futurs
            cle = _cle(r)
            if cle in self._montres or maintenant - r["rappel"] > RETARD_MAX:
                continue
            retard = maintenant - r["rappel"] > timedelta(minutes=5)
            titre = f"⏰ Rappel — {r['nom']}"
            texte = r["texte"] + (f"\n(prévu {dates.dire(r['rappel'], maintenant)})" if retard else "")
            lien = f"http://127.0.0.1:{self.port}/notes#{quote(r['chemin'], safe='')}"
            try:
                self.notifier(titre, texte, lien)
            except Exception:                               # une notification ratée n'arrête rien
                log.exception("Notification impossible pour « %s »", r["texte"])
                continue
            log.info("Rappel montré : %s (%s)", r["texte"], r["rappel"])
            self._montres[cle] = maintenant.isoformat(timespec="minutes")
            montres.append(r)
        if self.agenda is not None:
            montres += self._verifier_agenda(maintenant)
        if montres:
            limite = maintenant - GARDER
            self._montres = {k: v for k, v in self._montres.items()
                             if datetime.fromisoformat(v) >= limite}
            self._enregistrer()
        return montres

    def _verifier_agenda(self, maintenant: datetime) -> list[dict]:
        montres = []
        try:
            evenements = self.agenda.evenements(maintenant.date(),
                                                (maintenant + AVANCE_AGENDA).date() + timedelta(days=1))
        except Exception:
            log.exception("Lecture de l'agenda")
            return []
        for e in evenements:
            if e.journee or not (e.debut - AVANCE_AGENDA <= maintenant < e.debut):
                continue
            cle = f"agenda|{e.chemin}|{e.titre}|{e.debut:%Y-%m-%d %H:%M}"
            if cle in self._montres:
                continue
            minutes = round((e.debut - maintenant).total_seconds() / 60)
            dans = "dans 1 heure" if minutes >= 55 else f"dans {minutes} minute{'s' if minutes > 1 else ''}"
            titre = f"📅 {e.titre} — {dans}"
            texte = f"{e.debut:%H:%M}-{e.fin:%H:%M}" + (f" · {e.lieu}" if e.lieu else "")
            lien = f"http://127.0.0.1:{self.port}/agenda#{e.debut:%Y-%m-%d}"
            try:
                self.notifier(titre, texte, lien)
            except Exception:
                log.exception("Notification impossible pour « %s »", e.titre)
                continue
            log.info("Rendez-vous annoncé : %s (%s)", e.titre, e.debut)
            self._montres[cle] = maintenant.isoformat(timespec="minutes")
            montres.append({"chemin": e.chemin, "texte": e.titre, "rappel": e.debut - AVANCE_AGENDA})
        return montres

    # ------------------------------------------------------------ fil
    def demarrer(self) -> None:
        self._fil = threading.Thread(target=self._boucle, name="rappels", daemon=True)
        self._fil.start()

    def arreter(self) -> None:
        self._arret.set()

    def _boucle(self) -> None:
        while not self._arret.is_set():
            try:
                self.verifier()
            except Exception:
                log.exception("Vérification des rappels")
            self._arret.wait(INTERVALLE_S)
