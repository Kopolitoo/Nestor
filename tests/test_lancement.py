"""python -m nestor --ouvrir : ouvre la page, que Nestor tourne déjà ou non."""

from __future__ import annotations

import nestor.__main__ as principal


class _Rien:
    appareils: list = []
    imprimantes: list = []

    def __init__(self, *a, **k):
        pass

    def __getattr__(self, nom):
        return lambda *a, **k: None


def _preparer(monkeypatch, ouvertes):
    for nom in ("Carnet", "Agenda", "Google", "Historique", "Maison", "Reglages", "Rappels"):
        monkeypatch.setattr(principal, nom, _Rien)
    monkeypatch.setattr(principal, "preparer_journal", lambda console: None)
    monkeypatch.setattr(principal.webbrowser, "open", ouvertes.append)


def test_deja_lance_ouvre_la_page(monkeypatch):
    ouvertes = []
    _preparer(monkeypatch, ouvertes)

    def port_pris(*a, **k):
        raise OSError("port pris")
    monkeypatch.setattr(principal, "creer_serveur", port_pris)
    assert principal.main(["--ouvrir", "--port", "8799"]) == 0
    assert ouvertes == ["http://127.0.0.1:8799/"]


def test_deja_lance_sans_ouvrir(monkeypatch):
    ouvertes = []
    _preparer(monkeypatch, ouvertes)

    def port_pris(*a, **k):
        raise OSError("port pris")
    monkeypatch.setattr(principal, "creer_serveur", port_pris)
    assert principal.main(["--port", "8799"]) == 1
    assert ouvertes == []


def test_demarrage_ouvre_la_page(monkeypatch):
    ouvertes = []
    _preparer(monkeypatch, ouvertes)

    class Serveur:
        def serve_forever(self):
            raise KeyboardInterrupt

        def server_close(self):
            pass
    monkeypatch.setattr(principal, "creer_serveur", lambda *a, **k: Serveur())

    class Minuteur:
        def __init__(self, delai, fonction, args):
            self.fonction, self.args = fonction, args

        def start(self):
            self.fonction(*self.args)
    monkeypatch.setattr(principal.threading, "Timer", Minuteur)
    assert principal.main(["--ouvrir", "--port", "8799"]) == 0
    assert ouvertes == ["http://127.0.0.1:8799/"]
