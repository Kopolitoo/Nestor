"""Sous-tâches : dans le fichier, dans les opérations de la liste, et avec Google Tasks."""

from datetime import datetime

import pytest

from nestor.google_taches import synchroniser_liste
from nestor.notes import Carnet, RefusNote
from test_google import FauxGoogle


@pytest.fixture
def carnet(tmp_path):
    (tmp_path / "Notes").mkdir()
    c = Carnet(tmp_path / "Notes")
    c.creer_liste("Tâches")
    c.creer_liste("Autre")
    return c


def arbre(carnet, chemin="Tâches"):
    """[(texte, fait, texte de sa tâche ou None)]"""
    els = carnet.lire(chemin)["elements"]
    par_ligne = {e["ligne"]: e["texte"] for e in els}
    return [(e["texte"], e["fait"], par_ligne.get(e.get("parent"))) for e in els]


def el(carnet, texte, chemin="Tâches"):
    return next(e for e in carnet.lire(chemin)["elements"] if e["texte"] == texte)


def demenagement(carnet):
    carnet.ajouter("Tâches", "Déménagement")
    carnet.ajouter("Tâches", "Payer le loyer")
    d = el(carnet, "Déménagement")
    carnet.ajouter_sous_tache("Tâches", d["ligne"], d["texte"], "Réserver le camion")
    d = el(carnet, "Déménagement")
    carnet.ajouter_sous_tache("Tâches", d["ligne"], d["texte"], "Cartons\nau supermarché")


def test_dans_le_fichier(carnet):
    demenagement(carnet)
    texte = (carnet.racine / "Tâches.md").read_text(encoding="utf-8")
    assert "- [ ] Déménagement\n  - [ ] Réserver le camion\n  - [ ] Cartons\n    au supermarché\n" \
           "- [ ] Payer le loyer\n" in texte
    assert arbre(carnet) == [("Déménagement", False, None), ("Réserver le camion", False, "Déménagement"),
                             ("Cartons\nau supermarché", False, "Déménagement"), ("Payer le loyer", False, None)]
    assert el(carnet, "Déménagement")["sous"] == [0, 2]
    # Une sous-tâche ajoutée « à une sous-tâche » va à sa tâche.
    r = el(carnet, "Réserver le camion")
    carnet.ajouter_sous_tache("Tâches", r["ligne"], r["texte"], "Prévenir la banque")
    assert arbre(carnet)[3] == ("Prévenir la banque", False, "Déménagement")


def test_cocher_trier_supprimer_avec_les_sous_taches(carnet):
    demenagement(carnet)
    r = el(carnet, "Réserver le camion")
    carnet.cocher("Tâches", r["ligne"], r["texte"], True)
    assert el(carnet, "Déménagement")["sous"] == [1, 2]
    # Cocher la tâche coche ses sous-tâches (comme Google Tasks).
    d = el(carnet, "Déménagement")
    carnet.cocher("Tâches", d["ligne"], d["texte"], True)
    assert all(f for _, f, p in arbre(carnet) if p == "Déménagement")
    # Trier : la tâche part en bas avec ses sous-tâches.
    carnet.trier("Tâches", "faits_en_bas")
    assert [t for t, _, _ in arbre(carnet)][:2] == ["Payer le loyer", "Déménagement"]
    assert arbre(carnet)[2][2] == "Déménagement"
    # Ranger : la tâche monte avec ses sous-tâches.
    d = el(carnet, "Déménagement")
    assert carnet.placer("Tâches", d["ligne"], d["texte"], 0)["total"] == 2
    assert [t for t, _, _ in arbre(carnet)] == ["Déménagement", "Réserver le camion", "Cartons\nau supermarché",
                                                "Payer le loyer"]
    # Une sous-tâche se range parmi celles de sa tâche.
    c = el(carnet, "Cartons\nau supermarché")
    carnet.placer("Tâches", c["ligne"], c["texte"], 0)
    assert [t for t, _, _ in arbre(carnet)][1:3] == ["Cartons\nau supermarché", "Réserver le camion"]
    # Effacer les cochés : la tâche faite emporte ses sous-tâches.
    assert carnet.vider_faits("Tâches") == 3
    assert arbre(carnet) == [("Payer le loyer", False, None)]


def test_deplacer_imbriquer(carnet):
    demenagement(carnet)
    d = el(carnet, "Déménagement")
    carnet.deplacer("Tâches", d["ligne"], d["texte"], "Autre")
    assert arbre(carnet, "Autre") == [("Déménagement", False, None), ("Réserver le camion", False, "Déménagement"),
                                      ("Cartons\nau supermarché", False, "Déménagement")]
    assert arbre(carnet) == [("Payer le loyer", False, None)]
    # Sortir une sous-tâche : juste après sa tâche ; la remettre sous la tâche du dessus.
    r = el(carnet, "Réserver le camion", "Autre")
    carnet.imbriquer("Autre", r["ligne"], r["texte"], False)
    assert arbre(carnet, "Autre") == [("Déménagement", False, None), ("Cartons\nau supermarché", False, "Déménagement"),
                                      ("Réserver le camion", False, None)]
    r = el(carnet, "Réserver le camion", "Autre")
    carnet.imbriquer("Autre", r["ligne"], r["texte"], True)
    assert arbre(carnet, "Autre")[2] == ("Réserver le camion", False, "Déménagement")
    d = el(carnet, "Déménagement", "Autre")
    with pytest.raises(RefusNote):              # pas de tâche au-dessus
        carnet.imbriquer("Autre", d["ligne"], d["texte"], True)
    # Supprimer la tâche : ses sous-tâches avec.
    assert carnet.supprimer("Autre", d["ligne"], d["texte"])["sous"] == 2
    assert arbre(carnet, "Autre") == []


# ---------------------------------------------------------------- Google
class GoogleSousTaches(FauxGoogle):
    def inserer(self, liste_id, corps, parent=None):
        t = super().inserer(liste_id, corps)
        if parent:
            t["parent"] = parent
        return t

    def rattacher(self, liste_id, tache_id, parent):
        t = self.taches_dict[tache_id]
        if parent:
            t["parent"] = parent
        else:
            t.pop("parent", None)
        self.appels.append(("rattacher", tache_id, parent))
        return t

    def supprimer(self, liste_id, tache_id):        # comme Google : la tâche emporte ses sous-tâches
        super().supprimer(liste_id, tache_id)
        for i in [i for i, t in self.taches_dict.items() if t.get("parent") == tache_id]:
            del self.taches_dict[i]


def synchro(carnet, g, inst):
    return synchroniser_liste(carnet, "Tâches", g, "LISTE1", inst)


def test_sous_taches_avec_google(carnet):
    g = GoogleSousTaches()
    demenagement(carnet)
    inst, c = synchro(carnet, g, {})
    assert c["vers_google"] == 4
    assert {t["title"]: t.get("parent") for t in g.taches_dict.values()} == {
        "Déménagement": None, "Réserver le camion": "g1", "Cartons": "g1", "Payer le loyer": None}
    assert synchro(carnet, g, inst)[1] == {"vers_google": 0, "depuis_google": 0}

    # Dans Google : une nouvelle sous-tâche, et « Payer le loyer » mis sous « Déménagement ».
    g.taches_dict["g9"] = {"id": "g9", "title": "Résilier internet", "parent": "g1", "status": "needsAction"}
    g.taches_dict["g4"]["parent"] = "g1"
    inst, c = synchro(carnet, g, inst)
    assert c["depuis_google"] == 2
    assert arbre(carnet) == [("Déménagement", False, None), ("Réserver le camion", False, "Déménagement"),
                             ("Cartons\nau supermarché", False, "Déménagement"),
                             ("Payer le loyer", False, "Déménagement"), ("Résilier internet", False, "Déménagement")]
    assert synchro(carnet, g, inst)[1] == {"vers_google": 0, "depuis_google": 0}

    # Ici : « Payer le loyer » redevient une tâche -> déplacée dans Google aussi.
    p = el(carnet, "Payer le loyer")
    carnet.imbriquer("Tâches", p["ligne"], p["texte"], False)
    inst, c = synchro(carnet, g, inst)
    assert ("rattacher", "g4", None) in g.appels and "parent" not in g.taches_dict["g4"]
    # Supprimer la tâche ici : supprimée dans Google, ses sous-tâches avec.
    d = el(carnet, "Déménagement")
    carnet.supprimer("Tâches", d["ligne"], d["texte"])
    inst, c = synchro(carnet, g, inst)
    assert [t["title"] for t in g.taches_dict.values()] == ["Payer le loyer"]
    assert synchro(carnet, g, inst)[1] == {"vers_google": 0, "depuis_google": 0}


def test_glisser_sur_une_tache(carnet):
    """Étape 37 : glisser un élément sur le « ↳ » d'une tâche en fait une sous-tâche ;
    le poser sur un élément d'un autre niveau le met à sa place, à ce niveau."""
    demenagement(carnet)
    carnet.ajouter("Tâches", "Appeler EDF ⏫")

    def rattacher(x, cible, dedans):
        a, c = el(carnet, x), el(carnet, cible)
        return carnet.rattacher("Tâches", a["ligne"], a["texte"], c["ligne"], c["texte"], dedans)

    # Une tâche (sans sous-tâches) devient la dernière sous-tâche de « Payer le loyer ».
    r = rattacher("Appeler EDF", "Payer le loyer", True)
    assert r["tache"] == "Payer le loyer"
    assert arbre(carnet)[-2:] == [("Payer le loyer", False, None),
                                  ("Appeler EDF", False, "Payer le loyer")]
    assert el(carnet, "Appeler EDF").get("priorite") == "haute"           # rien de perdu
    # Une sous-tâche posée sur une autre tâche : sous-tâche de cette autre tâche.
    rattacher("Réserver le camion", "Payer le loyer", True)
    assert arbre(carnet) == [("Déménagement", False, None),
                             ("Cartons\nau supermarché", False, "Déménagement"),
                             ("Payer le loyer", False, None),
                             ("Appeler EDF", False, "Payer le loyer"),
                             ("Réserver le camion", False, "Payer le loyer")]
    # Une sous-tâche posée sur une tâche : elle en sort, à la place de cette tâche.
    r = rattacher("Réserver le camion", "Déménagement", False)
    assert r["sorti"] and not r["tache"]
    assert [t for t, _, p in arbre(carnet) if p is None] == ["Réserver le camion", "Déménagement",
                                                            "Payer le loyer"]
    # Une tâche posée sur une sous-tâche : elle y entre, à sa place.
    rattacher("Réserver le camion", "Appeler EDF", False)
    assert arbre(carnet)[-2:] == [("Réserver le camion", False, "Payer le loyer"),
                                  ("Appeler EDF", False, "Payer le loyer")]
    # Refus : un seul niveau ; une tâche dans ses propres sous-tâches ; sur elle-même.
    with pytest.raises(RefusNote):
        rattacher("Déménagement", "Payer le loyer", True)          # a des sous-tâches
    with pytest.raises(RefusNote):
        rattacher("Payer le loyer", "Appeler EDF", False)          # ses propres sous-tâches
    with pytest.raises(RefusNote):
        rattacher("Cartons\nau supermarché", "Appeler EDF", True)  # cible = sous-tâche
    with pytest.raises(RefusNote):
        rattacher("Payer le loyer", "Payer le loyer", True)
    # Les identifiants Google suivent (la synchro envoie le nouveau parent).
    g = GoogleSousTaches()
    inst, _ = synchro(carnet, g, {})
    gid = next(t["id"] for t in g.taches_dict.values() if t["title"] == "Appeler EDF")
    assert g.taches_dict[gid].get("parent")
    rattacher("Appeler EDF", "Déménagement", False)
    inst, _ = synchro(carnet, g, inst)
    assert ("rattacher", gid, None) in g.appels and "parent" not in g.taches_dict[gid]
    assert synchro(carnet, g, inst)[1] == {"vers_google": 0, "depuis_google": 0}
