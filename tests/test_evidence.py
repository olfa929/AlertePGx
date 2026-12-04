"""Tests de la justification médicale : mécanisme, constatations, sources."""

import pytest

from alertepgx.evidence import DOSSIERS, REFERENCES, justifier
from alertepgx.pgx import RULES, evaluate


# --- intégrité de la base de justification --------------------------------

def test_chaque_regle_a_sa_justification():
    """Aucune alerte ne doit s'afficher sans pouvoir s'expliquer."""
    codes_regles = {r.code for r in RULES}
    assert codes_regles <= set(DOSSIERS), codes_regles - set(DOSSIERS)


def test_aucune_justification_orpheline():
    assert set(DOSSIERS) <= {r.code for r in RULES}


@pytest.mark.parametrize("code", sorted(DOSSIERS))
def test_chaque_justification_est_complete(code):
    d = DOSSIERS[code]
    assert len(d.mecanisme) > 200, "le mécanisme doit être explicite"
    assert d.conduite, "une conduite à tenir est attendue"
    assert d.references, "une alerte doit citer au moins une source"


@pytest.mark.parametrize("code", sorted(DOSSIERS))
def test_les_references_citees_existent(code):
    for cle in DOSSIERS[code].references:
        assert cle in REFERENCES, f"{code} cite une référence inconnue : {cle}"


@pytest.mark.parametrize("cle", sorted(REFERENCES))
def test_chaque_reference_est_verifiable(cle):
    r = REFERENCES[cle]
    assert r.identifiant, "un identifiant vérifiable est requis (PMID, DOI...)"
    assert r.url.startswith("https://")
    assert r.type in ("recommandation", "reglementaire", "revue")


def test_les_regles_pharmacogenetiques_citent_le_cpic():
    for code in ("PGX-UM", "PGX-PM", "PGX-IM", "PGX-NM"):
        refs = DOSSIERS[code].references
        assert any("cpic" in c for c in refs), code


# --- constatations tracées au DMI -----------------------------------------

def test_les_constatations_portent_leur_source():
    j = justifier("PGX-UM", {
        "genotype": "*2x2/*1", "phenotype": "UM", "activity_score": 3.0,
        "drug": "codeine",
    })
    assert j["constatations"]
    for c in j["constatations"]:
        assert c["source"], "chaque constatation doit être traçable"


def test_la_constatation_spo2_cite_le_moniteur_et_son_loinc():
    j = justifier("BIO-SPO2", {"spo2": 88, "drug": "codeine"})
    spo2 = j["constatations"][0]
    assert "88" in spo2["valeur"]
    assert "moniteur" in spo2["source"] and "59408-5" in spo2["source"]
    assert spo2["seuil"] == "< 92 %"


def test_la_constatation_dfg_cite_la_biologie_et_son_loinc():
    j = justifier("BIO-EGFR", {"egfr": 22, "drug": "morphine"})
    dfg = j["constatations"][0]
    assert "22" in dfg["valeur"] and "33914-3" in dfg["source"]


def test_la_constatation_interaction_nomme_le_traitement():
    j = justifier("DDI-2D6", {
        "phenotype": "NM", "drug": "codeine", "inhibiteurs": ["paroxetine"],
    })
    assert "paroxetine" in j["constatations"][0]["valeur"]
    assert "DMI" in j["constatations"][0]["source"]


def test_regle_inconnue_ne_fabrique_pas_de_justification():
    assert justifier("REGLE-FANTOME", {}) is None


# --- intégration dans l'évaluation ----------------------------------------

def test_lalerte_porte_sa_justification_complete():
    r = evaluate("*2x2", "*1", "codeine")
    j = r.alerts[0]["justification"]
    assert "prodrogue" in j["mecanisme"]
    assert j["conduite"] and j["references"]
    assert j["references"][0]["identifiant"].startswith("PMID")


def test_la_justification_reprend_les_valeurs_reellement_saisies():
    r = evaluate("*1", "*1", "codeine", spo2=87)
    spo2 = next(a for a in r.alerts if a["code"] == "BIO-SPO2")
    valeurs = [c["valeur"] for c in spo2["justification"]["constatations"]]
    assert any("87" in v for v in valeurs)


def test_toutes_les_alertes_emises_sont_justifiees():
    r = evaluate("*1", "*1", "codeine", spo2=85, egfr=20, comed=["paroxetine"])
    assert len(r.alerts) == 4
    for a in r.alerts:
        assert a["justification"]["mecanisme"]
        assert a["justification"]["references"]


# --- justification des alternatives ---------------------------------------

def test_les_alternatives_expliquent_leur_pharmacologie():
    r = evaluate("*2x2", "*1", "codeine")
    morphine = r.alternatives[0]
    assert morphine.molecule == "morphine"
    assert "UGT2B7" in morphine.pharmacologie
    assert morphine.references


def test_loxycodone_explique_la_voie_cyp3a4():
    r = evaluate("*4", "*4", "codeine")
    oxy = next(a for a in r.alternatives if a.molecule == "oxycodone")
    assert "CYP3A4" in oxy.pharmacologie


def test_la_reserve_renale_cite_la_valeur_du_patient_et_sa_source():
    d = evaluate("*2x2", "*1", "codeine", egfr=24).to_dict()
    morphine = d["alternatives"][0]
    assert "24" in morphine["reserve"]
    assert any("PMID" in ref["identifiant"] for ref in morphine["references"])


def test_la_reserve_hypoxemie_cite_la_spo2_du_patient():
    d = evaluate("*4", "*4", "codeine", spo2=86).to_dict()
    oxy = next(a for a in d["alternatives"] if a["molecule"] == "oxycodone")
    assert "86" in oxy["reserve"]
