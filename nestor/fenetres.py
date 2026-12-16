"""Ouvrir un fichier avec son logiciel habituel, et mettre sa fenêtre devant.

Nestor tourne en fond (pythonw) : Windows ne laisse pas un tel programme mettre une fenêtre
au premier plan. Le logiciel s'ouvre donc derrière le navigateur, invisible (vu le
16/12/2026 avec une image ouverte par IrfanView). Après l'ouverture, on cherche quelques
secondes une fenêtre dont le titre contient le nom du fichier, et on la met devant.
"""

from __future__ import annotations

import ctypes
import logging
import os
import sys
import threading
import time
from pathlib import Path

log = logging.getLogger("nestor.fenetres")

ATTENTE_S = 10.0          # le temps qu'un logiciel lent (Word…) affiche sa fenêtre
PAS_S = 0.25


def ouvrir_devant(chemin: str) -> None:
    """Ouvre `chemin` (fichier ou dossier) et met sa fenêtre devant dès qu'elle paraît."""
    os.startfile(chemin)
    p = Path(chemin)
    # Un dossier : l'Explorateur l'affiche sous son nom ; un fichier : son nom, souvent sans
    # l'extension (« Devis - Word »).
    indice = p.name if p.is_dir() else p.stem
    threading.Thread(target=amener_devant, args=(indice,), name="devant", daemon=True).start()


def _titres() -> list[tuple[int, str]]:
    """Les fenêtres visibles, de la plus en avant à la plus en arrière, avec leur titre."""
    user32 = ctypes.windll.user32
    out: list[tuple[int, str]] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def chaque(hwnd, _):
        if user32.IsWindowVisible(ctypes.c_void_p(hwnd)):
            n = user32.GetWindowTextLengthW(ctypes.c_void_p(hwnd))
            if n:
                tampon = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(ctypes.c_void_p(hwnd), tampon, n + 1)
                out.append((hwnd, tampon.value))
        return True

    user32.EnumWindows(chaque, 0)
    return out


def trouver(indice: str, titres: list[tuple[int, str]]) -> int | None:
    """La première fenêtre (la plus en avant) dont le titre contient `indice`."""
    cherche = indice.casefold().strip()
    if not cherche:
        return None
    for hwnd, titre in titres:
        if cherche in titre.casefold():
            return hwnd
    return None


def amener_devant(indice: str, attente: float = ATTENTE_S) -> bool:
    if sys.platform != "win32":
        return False
    fin = time.monotonic() + attente
    while time.monotonic() < fin:
        hwnd = trouver(indice, _titres())
        if hwnd:
            premier_plan(hwnd)
            return True
        time.sleep(PAS_S)
    log.info("Fenêtre de « %s » pas trouvée : laissée où Windows l'a mise", indice)
    return False


def premier_plan(hwnd: int) -> None:
    """Met la fenêtre devant, bien que Nestor ne soit pas au premier plan : on s'attache un
    instant au fil de la fenêtre qui l'est (le navigateur), ce que Windows accepte."""
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    user32.GetForegroundWindow.restype = ctypes.c_void_p     # identifiants 64 bits
    hwnd = ctypes.c_void_p(hwnd)
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)                      # SW_RESTORE
    devant = user32.GetForegroundWindow()
    fil_devant = user32.GetWindowThreadProcessId(ctypes.c_void_p(devant), None)
    fil_ici = kernel32.GetCurrentThreadId()
    attache = bool(fil_devant) and fil_devant != fil_ici and \
        user32.AttachThreadInput(fil_ici, fil_devant, True)
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if attache:
            user32.AttachThreadInput(fil_ici, fil_devant, False)
    if user32.GetForegroundWindow() != hwnd.value:
        user32.SwitchToThisWindow(hwnd, True)           # dernier recours
