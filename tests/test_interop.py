"""Tests de la page d'interoperabilite et de la chaine executee en direct."""

import os
import tempfile

import pytest

os.environ.setdefault("ALERTEPGX_AUDIT_DB",
                      os.path.join(tempfile.gettempdir(), "alertepgx_test_audit.db"))

from app import app as flask_app  # noqa: E402


@pytest.fixture
def client():
    flask_app.config["TESTING"] = True
    flask_app.secret_key = "cle-de-test"
    with flask_app.test_client() as c:
        c.post("/api/auth/connexion",
               json={"identifiant": "l.ammar", "mot_de_passe": "demo1234"})
        yield c


def test_la_page_repond(client):
    r = client.get("/interoperabilite")
    assert r.status_code == 200
    assert "Interopérabilité" in r.get_data(as_text=True)


def test_la_page_est_dans_la_navigation(client):
    js = client.get("/static/js/app.js").get_data(as_text=True)
    assert "/interoperabilite" in js


# --- chaine ----------------------------------------------------------------

def test_la_chaine_execute_six_etapes(client):
    d = client.get("/api/interop/chaine?patient=PAT-002").get_json()
    assert [e["numero"] for e in d["etapes"]] == [1, 2, 3, 4, 5, 6]
    assert all(e["statut"] == "ok" for e in d["etapes"])
    assert d["duree_totale_ms"] > 0


def test_les_acteurs_et_normes_sont_nommes(client):
    etapes = client.get("/api/interop/chaine?patient=PAT-002").get_json()["etapes"]
    assert etapes[0]["acteur"] == "Laboratoire"
    assert "ORU^R01" in etapes[0]["norme"]
    assert "CDS Hooks" in etapes[5]["norme"]
    assert etapes[5]["acteur"] == "Prescripteur"


def test_le_moteur_est_alimente_par_le_message_pas_par_la_base(client):
    """Le point de la demonstration : le diplotype vient du message HL7."""
    d = client.get("/api/interop/chaine?patient=PAT-002").get_json()
    c = d["coherence"]
    assert c["identique"] is True
    assert c["diplotype_relu_du_message"] == c["diplotype_dossier"] == "*2x2/*1"


def test_letape_1_porte_un_vrai_message_hl7(client):
    etape = client.get("/api/interop/chaine?patient=PAT-002").get_json()["etapes"][0]
    assert etape["format"] == "hl7"
    assert etape["charge"].startswith("MSH|^~\\&|")
    assert "\r" in etape["charge"]


def test_letape_2_accuse_reception(client):
    etape = client.get("/api/interop/chaine?patient=PAT-002").get_json()["etapes"][1]
    assert "MSA|AA|" in etape["charge"]
    assert etape["extrait"]["allele1"] == "*2x2"


def test_letape_3_declenche_lalerte_attendue(client):
    etape = client.get("/api/interop/chaine?patient=PAT-002").get_json()["etapes"][2]
    assert etape["charge"]["level"] == "rouge"
    assert etape["charge"]["alerts"][0]["code"] == "PGX-UM"


def test_letape_5_produit_un_detected_issue(client):
    etape = client.get("/api/interop/chaine?patient=PAT-002").get_json()["etapes"][4]
    assert etape["charge"]["resourceType"] == "DetectedIssue"
    assert etape["charge"]["severity"] == "high"


def test_letape_6_produit_une_carte_critique(client):
    etape = client.get("/api/interop/chaine?patient=PAT-002").get_json()["etapes"][5]
    assert etape["charge"]["cards"][0]["indicator"] == "critical"


def test_la_chaine_reste_coherente_sur_un_allele_hors_table(client):
    """PAT-005 (*1/*9) : le laboratoire ne transmet aucun phenotype, et le
    moteur ne fabrique aucune alerte genetique — mais la regle clinique
    SpO2 < 92 % s'applique quand meme. Les deux couches sont distinctes."""
    d = client.get("/api/interop/chaine?patient=PAT-005").get_json()

    # Le message HL7 ne porte pas d'OBX de phenotype
    assert "53040-2" not in d["etapes"][0]["charge"]
    assert "indetermine" in d["etapes"][0]["charge"].lower()

    evaluation = d["etapes"][2]["charge"]
    assert evaluation["phenotype"] is None
    codes = [a["code"] for a in evaluation["alerts"]]
    assert "PGX-NC" in codes          # couche genetique : non concluante
    assert "BIO-SPO2" in codes        # couche clinique : SpO2 91 %
    # Le niveau global vient de la regle clinique, pas d'une deduction genetique
    nc = next(a for a in evaluation["alerts"] if a["code"] == "PGX-NC")
    assert nc["level"] == "nc"


def test_la_chaine_sur_un_patient_inconnu(client):
    assert client.get("/api/interop/chaine?patient=XXX").status_code == 404


def test_la_chaine_exige_une_session():
    flask_app.config["TESTING"] = True
    with flask_app.test_client() as anonyme:
        assert anonyme.get("/api/interop/chaine").status_code == 401


# --- inventaire des normes -------------------------------------------------

def test_inventaire_des_normes(client):
    n = client.get("/api/interop/normes").get_json()
    normes = {e["norme"] for e in n["echange"]}
    assert any("HL7 v2.5.1" in x for x in normes)
    assert any("FHIR R4" in x for x in normes)
    assert any("CDS Hooks" in x for x in normes)


def test_linventaire_est_construit_sur_les_vraies_constantes(client):
    """S'il derive du code, il ne peut pas se desynchroniser."""
    n = client.get("/api/interop/normes").get_json()
    par_systeme = {t["systeme"]: t for t in n["terminologies"]}
    loinc = {c["code"] for c in par_systeme["LOINC"]["codes"]}
    assert {"53040-2", "2708-6", "59408-5", "33914-3"} <= loinc
    rxnorm = {c["code"] for c in par_systeme["RxNorm"]["codes"]}
    assert "2670" in rxnorm          # codeine
    assert par_systeme["SNOMED CT"]["codes"][0]["code"] == "119297000"


def test_linventaire_declare_ce_qui_manque(client):
    manques = {m["norme"] for m in
               client.get("/api/interop/normes").get_json()["non_implemente"]}
    assert any("CDA" in m for m in manques)
    assert any("SMART" in m for m in manques)
    assert any("meta.profile" in m for m in manques)


# --- rapport de validation -------------------------------------------------

def test_rapport_de_validation_absent_renvoie_404_explicite(client, monkeypatch):
    import app as module
    monkeypatch.setattr(module.Path, "exists", lambda self: False)
    r = client.get("/api/validation/rapport")
    assert r.status_code == 404
    assert "valider_fhir" in r.get_json()["commande"]
