"""Tests des alternatives thérapeutiques proposées avec l'alerte."""

import pytest

from alertepgx.pgx import alternatives, evaluate


def molecules(liste):
    return [a.molecule for a in liste]


# --- quand proposer, quand se taire ---------------------------------------

@pytest.mark.parametrize("phenotype", ["UM", "PM"])
def test_codeine_ecartee_propose_un_remplacement(phenotype):
    props = alternatives("codeine", phenotype)
    assert molecules(props) == ["morphine", "oxycodone", "paracetamol"]
    assert [a.rang for a in props] == [1, 2, 3]


def test_tramadol_ecarte_propose_un_remplacement():
    assert "morphine" in molecules(alternatives("tramadol", "UM"))


@pytest.mark.parametrize("phenotype", ["NM", "IM"])
def test_aucune_proposition_si_la_molecule_convient(phenotype):
    """Ne jamais suggérer de changer une prescription correcte."""
    assert alternatives("codeine", phenotype) == []


def test_aucune_proposition_si_phenotype_indetermine():
    assert alternatives("codeine", None) == []


def test_aucune_proposition_pour_une_molecule_deja_sure():
    assert alternatives("morphine", "PM") == []
    assert alternatives("oxycodone", "UM") == []


def test_la_molecule_ecartee_ne_se_propose_pas_elle_meme():
    assert "codeine" not in molecules(alternatives("codeine", "UM"))


def test_lautre_prodrogue_nest_jamais_proposee():
    """Tramadol et codéine partagent la même voie : l'un ne remplace pas l'autre."""
    assert "tramadol" not in molecules(alternatives("codeine", "PM"))
    assert "codeine" not in molecules(alternatives("tramadol", "PM"))


# --- le contexte clinique nuance la proposition ---------------------------

def test_insuffisance_renale_assortit_la_morphine_dune_reserve():
    morphine = alternatives("codeine", "UM", egfr=22)[0]
    assert morphine.molecule == "morphine"
    assert "morphine-6-glucuronide" in morphine.reserve


def test_sans_insuffisance_renale_la_morphine_na_pas_cette_reserve():
    assert alternatives("codeine", "UM", egfr=90)[0].reserve is None


def test_hypoxemie_assortit_les_opioides_dune_reserve():
    props = {a.molecule: a for a in alternatives("codeine", "PM", spo2=88)}
    assert "surveillance" in props["morphine"].reserve
    assert "surveillance" in props["oxycodone"].reserve


def test_le_paracetamol_garde_sa_reserve_hepatique():
    para = {a.molecule: a for a in alternatives("codeine", "UM")}["paracetamol"]
    assert "hépatique" in para.reserve


# --- intégration dans l'évaluation ----------------------------------------

def test_evaluation_um_expose_les_alternatives():
    r = evaluate("*2x2", "*1", "codeine")
    assert r.level == "rouge"
    assert molecules(r.alternatives)[0] == "morphine"


def test_evaluation_nm_nexpose_aucune_alternative():
    assert evaluate("*1", "*1", "codeine").alternatives == []


def test_contrat_json_contient_les_alternatives():
    d = evaluate("*4", "*4", "codeine").to_dict()
    assert "alternatives" in d
    assert set(d["alternatives"][0]) >= {"molecule", "rang", "justification"}


def test_la_reserve_est_omise_quand_il_ny_en_a_pas():
    d = evaluate("*2x2", "*1", "codeine", egfr=95).to_dict()
    morphine = d["alternatives"][0]
    assert morphine["molecule"] == "morphine"
    assert "reserve" not in morphine


def test_les_alternatives_tiennent_compte_du_contexte_saisi():
    d = evaluate("*4", "*4", "codeine", spo2=85, egfr=20).to_dict()
    assert all("reserve" in a for a in d["alternatives"])
