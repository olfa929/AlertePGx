"""Tests du moteur de règles — les 5 scénarios patients (UM, NM, IM, PM, NC)
plus les règles biologiques et l'interaction."""

import pytest

from alertepgx.pgx import (
    allele_score,
    diplotype,
    evaluate,
    parse_report_alleles,
    phenotype_from_score,
)


# --- traduction génotype → phénotype --------------------------------------

@pytest.mark.parametrize("allele, expected", [
    ("*1", 1.0), ("*2", 1.0), ("*35", 1.0),
    ("*17", 0.5), ("*41", 0.5), ("*10", 0.25),
    ("*3", 0.0), ("*4", 0.0), ("*5", 0.0), ("*6", 0.0),
    ("*2x2", 2.0), ("*1x3", 3.0),
    (" *4 ", 0.0),
])
def test_allele_score(allele, expected):
    assert allele_score(allele) == expected


@pytest.mark.parametrize("allele", ["*9", "*999", "", "abc", "*", "1", "*1x"])
def test_allele_inconnu(allele):
    assert allele_score(allele) is None


@pytest.mark.parametrize("score, expected", [
    (3.0, "UM"), (2.5, "UM"),
    (2.25, "NM"), (2.0, "NM"), (1.25, "NM"),
    (1.0, "IM"), (0.5, "IM"), (0.25, "IM"),
    (0.0, "PM"),
])
def test_phenotype_from_score(score, expected):
    assert phenotype_from_score(score) == expected


def test_un_seul_allele_inconnu_rend_tout_indetermine():
    """Un VUS ne doit jamais produire un phénotype approximatif."""
    assert diplotype("*1", "*9") == (None, None)
    assert diplotype("*9", "*1") == (None, None)


# --- les cinq scénarios de la soutenance ----------------------------------

def test_scenario_UM_codeine_contre_indique():
    r = evaluate("*2x2", "*1", "codeine")
    assert (r.phenotype, r.activity_score, r.level) == ("UM", 3.0, "rouge")
    assert r.alerts[0]["code"] == "PGX-UM"


def test_scenario_NM_codeine_pas_d_alerte():
    r = evaluate("*1", "*1", "codeine")
    assert (r.phenotype, r.level) == ("NM", "vert")
    assert r.alerts[0]["code"] == "PGX-NM"


def test_scenario_IM_codeine_vigilance():
    r = evaluate("*1", "*4", "codeine")  # activity score 1.0 → IM (CPIC 2020)
    assert (r.phenotype, r.activity_score, r.level) == ("IM", 1.0, "jaune")
    assert r.alerts[0]["code"] == "PGX-IM"


def test_scenario_PM_codeine_precaution_forte():
    r = evaluate("*4", "*4", "codeine")
    assert (r.phenotype, r.activity_score, r.level) == ("PM", 0.0, "orange")
    assert r.alerts[0]["code"] == "PGX-PM"


def test_scenario_NC_allele_inconnu():
    r = evaluate("*1", "*9", "codeine")
    assert r.phenotype is None and r.activity_score is None
    assert r.level == "nc"
    assert [a["code"] for a in r.alerts] == ["PGX-NC"]


# --- périmètre des règles génétiques --------------------------------------

def test_morphine_n_est_pas_une_prodrogue_2d6():
    """Aucune règle PGX ne doit se déclencher : la morphine ne dépend pas du CYP2D6."""
    r = evaluate("*4", "*4", "morphine")
    assert [a["code"] for a in r.alerts] == []
    assert r.level == "nc"


def test_oxycodone_sans_alerte_genetique():
    assert evaluate("*2x2", "*1", "oxycodone").alerts == []


# --- règles cliniques et interaction --------------------------------------

def test_spo2_basse_prime_sur_le_genotype():
    r = evaluate("*1", "*1", "codeine", spo2=89)
    assert r.level == "rouge"
    assert [a["code"] for a in r.alerts] == ["BIO-SPO2", "PGX-NM"]


def test_spo2_limite_92_ne_declenche_pas():
    assert all(a["code"] != "BIO-SPO2" for a in evaluate("*1", "*1", "codeine", spo2=92).alerts)


def test_dfg_bas_declenche_pour_la_morphine():
    r = evaluate("*1", "*1", "morphine", egfr=22)
    assert [a["code"] for a in r.alerts] == ["BIO-EGFR"]


def test_dfg_bas_ne_declenche_pas_pour_oxycodone():
    assert evaluate("*1", "*1", "oxycodone", egfr=22).alerts == []


def test_phenoconversion_inhibiteur_puissant():
    r = evaluate("*1", "*1", "codeine", comed=["paroxetine"])
    codes = [a["code"] for a in r.alerts]
    assert codes == ["DDI-2D6", "PGX-NM"]
    assert r.level == "orange"
    assert r.inhibitors == ["paroxetine"]


def test_phenoconversion_ignoree_si_deja_PM():
    """Le patient est déjà lent : l'alerte d'interaction n'ajoute rien."""
    assert all(a["code"] != "DDI-2D6"
               for a in evaluate("*4", "*4", "codeine", comed=["paroxetine"]).alerts)


def test_comedication_non_inhibitrice_sans_effet():
    assert evaluate("*1", "*1", "codeine", comed=["atorvastatine"]).alerts[0]["code"] == "PGX-NM"


def test_inhibiteur_insensible_a_la_casse():
    assert evaluate("*1", "*1", "tramadol", comed=["Paroxetine"]).inhibitors == ["paroxetine"]


# --- tri, niveau global, contrat de sortie --------------------------------

def test_alertes_triees_de_la_plus_grave_a_la_moins_grave():
    r = evaluate("*1", "*1", "codeine", spo2=85, egfr=20, comed=["paroxetine"])
    niveaux = [a["level"] for a in r.alerts]
    assert niveaux == ["rouge", "orange", "orange", "vert"]
    assert r.level == "rouge"


def test_contrat_json_stable():
    """Le frontend dépend de ces clés exactement."""
    d = evaluate("*1", "*4", "codeine").to_dict()
    assert set(d) == {"phenotype", "activity_score", "level", "alerts", "alternatives"}
    assert set(d["alerts"][0]) == {"code", "level", "title", "message",
                                   "source", "justification"}


def test_medicament_insensible_a_la_casse():
    assert evaluate("*4", "*4", "  CODEINE ").level == "orange"


def test_medicament_hors_perimetre():
    assert evaluate("*4", "*4", "paracetamol").alerts == []


# --- lecture d'un compte rendu --------------------------------------------

@pytest.mark.parametrize("texte, attendu", [
    ("Génotype : *1/*4", ("*1", "*4")),
    ("resultat *2x2 / *41 fin", ("*2x2", "*41")),
    ("aucun diplotype ici", (None, None)),
])
def test_parse_report_alleles(texte, attendu):
    assert parse_report_alleles(texte) == attendu
