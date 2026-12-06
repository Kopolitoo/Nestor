"""Récupère les clés locales des appareils Tuya, une fois, par QR code (sans compte développeur).

1. Vous tapez (ou dictez) votre « code utilisateur » Smart Life.
2. Un QR code s'affiche : le scanner avec l'application Smart Life, puis confirmer.
3. L'outil lit la liste des appareils et leurs clés locales dans le nuage Tuya (seul moment où
   Nestor passe par Internet), cherche chaque appareil sur le réseau local, puis écrit
   config/appareils.yaml. Vos modifications de ce fichier (noms, alias, protections) sont gardées.

Le jeton de connexion au nuage n'est pas enregistré : il ne sert qu'à cette lecture.
Lancer : outils\\recuperer_cles.bat
"""

from __future__ import annotations

import argparse
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

import yaml  # noqa: E402

from nestor.config import FICHIER  # noqa: E402
from nestor.texte import normaliser  # noqa: E402

from nestor.tuya_nuage import (  # noqa: E402
    ENTETE, donnees_nuage, ips_tuya, lire_nuage, localiser, nouvelle_entree)

POLICE = ("Segoe UI", 18)
POLICE_TITRE = ("Segoe UI", 24, "bold")


# ------------------------------------------------------------------ fichier

def fusionner(nuage: list[dict]) -> dict:
    """Mélange ce qui vient du nuage avec le fichier existant (vos modifications gardées)."""
    ancien = {}
    if FICHIER.exists():
        ancien = yaml.safe_load(FICHIER.read_text(encoding="utf-8")) or {}
    anciens = {a.get("id"): a for a in ancien.get("appareils") or []}

    resultat = []
    for n in nuage:
        precedent = anciens.get(n["id"])
        if precedent:
            entree = dict(precedent)
            entree.update(donnees_nuage(n))
        else:
            entree = nouvelle_entree(n, {normaliser(e["nom"]) for e in resultat})
        resultat.append(entree)

    imprimantes = ancien.get("imprimantes") or [
        {"nom": "K1", "alias": ["imprimante", "impression"], "type": "creality_ws",
         "ip": "192.168.1.6", "prise": "3D"},
    ]
    return {**ancien, "serveur": ancien.get("serveur") or {"port": 8765},
            "appareils": resultat, "imprimantes": imprimantes}


def ecrire(donnees: dict) -> None:
    FICHIER.parent.mkdir(exist_ok=True)
    texte = yaml.safe_dump(donnees, allow_unicode=True, sort_keys=False, width=100)
    FICHIER.write_text(ENTETE + "\n" + texte, encoding="utf-8")


# ------------------------------------------------------------------ fenêtre

class Fenetre:
    def __init__(self, code_initial: str = ""):
        self.racine = tk.Tk()
        self.racine.title("Nestor — récupérer les clés des appareils")
        self.racine.configure(bg="black")
        self.racine.attributes("-topmost", True)
        self.racine.geometry("1100x950")
        self.messages: queue.Queue = queue.Queue()
        self.annule = threading.Event()
        self.image_qr = None

        tk.Label(self.racine, text="Clés des appareils Tuya", font=POLICE_TITRE,
                 fg="white", bg="black").pack(pady=(20, 10))
        self.consigne = tk.Label(
            self.racine, font=POLICE, fg="white", bg="black", justify="left", wraplength=1000,
            text=("1. Dans l'application Tuya (ou Smart Life) : Moi → ⚙ Paramètres → "
                  "Compte et sécurité → Code utilisateur.\n2. Tapez ou dictez ce code "
                  "ci-dessous, puis « Afficher le QR code »."))
        self.consigne.pack(pady=10)

        ligne = tk.Frame(self.racine, bg="black")
        ligne.pack(pady=10)
        self.code = tk.Entry(ligne, font=("Consolas", 26), width=16)
        self.code.insert(0, code_initial)
        self.code.pack(side="left", padx=10)
        self.code.focus_set()
        self.bouton = tk.Button(ligne, text="Afficher le QR code", font=POLICE, bg="#1e7d32",
                                fg="white", padx=30, pady=18, command=self.demarrer)
        self.bouton.pack(side="left", padx=10)
        self.code.bind("<Return>", lambda e: self.demarrer())

        self.zone_qr = tk.Label(self.racine, bg="black")
        self.zone_qr.pack(pady=10)
        self.journal = tk.Text(self.racine, font=("Segoe UI", 15), height=9, bg="#111",
                               fg="white", wrap="word", relief="flat")
        self.journal.pack(fill="x", padx=30, pady=10)
        tk.Button(self.racine, text="Fermer", font=POLICE, bg="#444", fg="white", padx=40,
                  pady=14, command=self.fermer).pack(pady=(0, 20))
        self.racine.protocol("WM_DELETE_WINDOW", self.fermer)
        self.racine.after(100, self._lire_messages)

    def ecrire(self, texte: str):
        self.messages.put(("texte", texte))
        # Copie dans la console (sans les clés : seuls des noms et adresses sont écrits ici).
        print(texte, flush=True)

    def _lire_messages(self):
        while not self.messages.empty():
            genre, valeur = self.messages.get()
            if genre == "texte":
                self.journal.insert("end", valeur + "\n")
                self.journal.see("end")
            elif genre == "qr":
                self._dessiner_qr(valeur)
            elif genre == "fin":
                self.zone_qr.configure(image="")
                self.bouton.configure(state="normal")
        self.racine.after(100, self._lire_messages)

    def _dessiner_qr(self, contenu: str):
        import qrcode
        from PIL import ImageTk
        image = qrcode.make(contenu, box_size=9, border=2).convert("RGB")
        self.image_qr = ImageTk.PhotoImage(image)
        self.zone_qr.configure(image=self.image_qr)
        self.consigne.configure(text=(
            "3. Dans l'application Tuya, touchez l'icône de scan (en haut à droite de "
            "l'accueil), scannez ce QR code, puis confirmez la connexion sur le téléphone."))

    def demarrer(self):
        code = self.code.get().strip().replace(" ", "")
        if not code:
            self.ecrire("Tapez d'abord le code utilisateur.")
            return
        self.bouton.configure(state="disabled")
        threading.Thread(target=self._travail, args=(code,), daemon=True).start()

    def _travail(self, code: str):
        try:
            self.ecrire("Demande du QR code…")
            nuage = lire_nuage(code, lambda c: self.messages.put(("qr", c)), self.ecrire,
                               self.annule)
            self.messages.put(("fin", None))
            self.ecrire(f"{len(nuage)} appareils dans Smart Life. Recherche sur le réseau "
                        "local (jusqu'à une minute)…")
            donnees = fusionner(nuage)
            localiser(donnees["appareils"], ips_tuya(), self.ecrire)
            ecrire(donnees)
            self.ecrire(f"Terminé. Fichier écrit : {FICHIER}")
            self.ecrire("Vous pouvez fermer cette fenêtre.")
        except Exception as e:
            self.messages.put(("fin", None))
            self.ecrire(f"Erreur : {e}")

    def fermer(self):
        self.annule.set()
        self.racine.destroy()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--code", default="", help="code utilisateur Smart Life")
    args = parser.parse_args()
    Fenetre(args.code).racine.mainloop()


if __name__ == "__main__":
    main()
