import pytest

from nestor.texte import nombre_en_lettres, trouver_pourcentage, normaliser
from nestor.phrases import Comprehension

NOMS = {
    "lumiere": ["lumière", "lampe", "ampoule"],
    "television": ["télévision", "télé", "tv"],
    "table-basse": ["table basse"],
    "galaxie": ["galaxie", "galaxy"],
    "chaine": ["chaîne", "chaîne hifi", "hifi"],
    "3d": ["3D", "trois d", "prise 3D"],
    "ordinateur": ["ordinateur", "pc"],
}
C = Comprehension(NOMS, ampoule="lumiere", imprimantes={"k1": ["K1", "imprimante"]})


def intention(phrase):
    i = C.comprendre(phrase)
    return None if i is None else (i.action, i.cible, i.valeur)


@pytest.mark.parametrize("phrase, attendu", [
    ("Allume la lumière.", ("allumer", "lumiere", None)),
    ("allume la lumière", ("allumer", "lumiere", None)),
    ("Nestor, allume la lumière", ("allumer", "lumiere", None)),
    ("Éteins la lumière", ("eteindre", "lumiere", None)),
    ("éteint la lumière", ("eteindre", "lumiere", None)),
    ("Allume la télé", ("allumer", "television", None)),
    ("Éteins la télévision s'il te plaît", ("eteindre", "television", None)),
    ("allume la table basse", ("allumer", "table-basse", None)),
    ("Allume la galaxie", ("allumer", "galaxie", None)),
    ("coupe la chaîne hi-fi", ("eteindre", "chaine", None)),
    ("allume la prise 3D", ("allumer", "3d", None)),
    ("Éteins l'ordinateur", ("eteindre", "ordinateur", None)),
    ("Est-ce que tu peux allumer la télé ?", ("allumer", "television", None)),
    # erreurs de reconnaissance
    ("Allume la télévisions", ("allumer", "television", None)),
    ("allume les lumières", ("allumer", "lumiere", None)),
])
def test_allumer_eteindre(phrase, attendu):
    assert intention(phrase) == attendu


@pytest.mark.parametrize("phrase, attendu", [
    ("Lumière à 30 %", ("luminosite", "lumiere", 30)),
    ("mets la lumière à 30 pour cent", ("luminosite", "lumiere", 30)),
    ("lumière à trente", ("luminosite", "lumiere", 30)),
    ("lumière à soixante-dix pour cent", ("luminosite", "lumiere", 70)),
    ("Lumière au maximum", ("luminosite", "lumiere", 100)),
    ("lumière à fond", ("luminosite", "lumiere", 100)),
    ("Baisse la lumière", ("luminosite", "lumiere", "-")),
    ("monte la lumière", ("luminosite", "lumiere", "+")),
    ("Lumière en bleu", ("couleur", "lumiere", "bleu")),
    ("mets la lumière en bleu ciel", ("couleur", "lumiere", "bleu ciel")),
    ("Lumière rouge", ("couleur", "lumiere", "rouge")),
    ("lumière blanche", ("couleur", "lumiere", "blanche")),
    ("lumière en blanc chaud", ("couleur", "lumiere", "blanc chaud")),
    ("Allume la lumière en vert", ("couleur", "lumiere", "vert")),
])
def test_ampoule(phrase, attendu):
    assert intention(phrase) == attendu


@pytest.mark.parametrize("phrase, attendu", [
    ("Combien consomme la télé ?", ("consommation", "television", None)),
    ("consommation de la prise 3D", ("consommation", "3d", None)),
    ("Est-ce que la télé est allumée ?", ("etat", "television", None)),
    ("l'ordinateur est allumé ?", ("etat", "ordinateur", None)),
    ("Où en est l'impression ?", ("impression", None, None)),
    ("état de l'imprimante", ("impression", "k1", None)),
])
def test_questions(phrase, attendu):
    assert intention(phrase) == attendu


@pytest.mark.parametrize("phrase", [
    "Bonjour, comment ça va ?",
    "allume",                         # appareil manquant : ne rien deviner
    "éteins tout",                    # « tout » n'est pas pris en charge
    "allume le frigo",
])
def test_rien_compris(phrase):
    assert intention(phrase) is None


def test_eteins_la_lumiere_bleue_eteint():
    assert intention("éteins la lumière bleue") == ("eteindre", "lumiere", None)


@pytest.mark.parametrize("texte, attendu", [
    ("vingt", 20), ("vingt deux", 22), ("soixante et onze", 71), ("soixante dix", 70),
    ("quatre vingt", 80), ("quatre vingt dix neuf", 99), ("cent", 100), ("cinq", 5),
])
def test_nombres(texte, attendu):
    assert nombre_en_lettres(texte.split())[0] == attendu


def test_3d_n_est_pas_un_nombre():
    assert trouver_pourcentage(normaliser("allume la 3D")) is None
