"""Tests des routes : contrat historique, FHIR R4, CDS Hooks."""

import os
import tempfile

import pytest

os.environ.setdefault("ALERTEPGX_AUDIT_DB",
                      os.path.join(tempfile.gettempdir(), "alertepgx_test_audit.db"))

from app import app as flask_app  # noqa: E402


@pytest.fixture
def client():
    """Client déjà authentifié en anesthésiste : ces tests portent sur le
    contenu des routes, pas sur le contrôle d'accès (cf. test_auth.py)."""
    flask_app.config["TESTING"] = True
    flask_app.secret_key = "cle-de-test"
    with flask_app.test_client() as c:
        c.post("/api/auth/connexion",
               json={"identifiant": "l.ammar", "mot_de_passe": "demo1234"})
        yield c


# --- contrat historique (le frontend Lovable en dépend) -------------------

def test_health(client):
    assert client.get("/health").get_json()["status"] == "ok"


def test_patient_contrat_de_champs(client):
    body = client.get("/api/patient/P-0412").get_json()
    assert {"id", "name", "age", "allele1", "allele2", "comed"} <= set(body)
    assert body["name"] == "Ahmed Ben Ali"
    assert (body["allele1"], body["allele2"]) == ("*1", "*4")
    assert "paroxetine" in body["comed"]


def test_patient_id_insensible_a_la_casse(client):
    assert client.get("/api/patient/p-0412").status_code == 200


def test_patient_introuvable(client):
    r = client.get("/api/patient/INEXISTANT")
    assert r.status_code == 404 and "error" in r.get_json()


def test_evaluate(client):
    r = client.post("/api/evaluate", json={
        "allele1": "*2x2", "allele2": "*1", "drug": "codeine",
        "spo2": 97, "dfg": 90, "comed": [],
    })
    body = r.get_json()
    assert body["phenotype"] == "UM" and body["level"] == "rouge"
    assert body["alerts"][0]["code"] == "PGX-UM"


def test_evaluate_accepte_comed_en_chaine(client):
    body = client.post("/api/evaluate", json={
        "allele1": "*1", "allele2": "*1", "drug": "codeine",
        "comed": "paroxetine, atorvastatine",
    }).get_json()
    assert body["alerts"][0]["code"] == "DDI-2D6"


def test_evaluate_champs_manquants(client):
    assert client.post("/api/evaluate", json={"allele1": "*1"}).status_code == 400


def test_save_result_puis_decision(client):
    saved = client.post("/api/save_result", json={
        "pid": "P-0412",
        "result": {"level": "rouge", "alerts": [{"code": "PGX-UM"}]},
    }).get_json()
    assert saved["saved"] is True
    entry_id = saved["entry_id"]

    assert client.post("/api/decision",
                       json={"entry_id": entry_id, "decision": "outrepassee"}
                       ).get_json()["updated"] is True
    assert client.get("/api/audit/stats").get_json()["outrepassees"] >= 1


def test_journal_ne_contient_pas_l_identifiant_patient(client):
    """Exigence : aucun stockage de donnée patient dans le journal."""
    from alertepgx import audit
    client.post("/api/save_result",
                json={"pid": "PAT-002", "result": {"level": "vert", "alerts": []}})
    entries = audit.recent(5)
    assert all("PAT-002" not in str(e.values()) for e in entries)


# --- dossier annoté --------------------------------------------------------

def test_dossier_marque_la_pertinence_anesthesique(client):
    body = client.get("/api/dossier/P-0412").get_json()
    pgx = body["sections"]["pharmacogenetique"]
    assert any(m["cle"] == "phenotype" and m["pertinence"] == "critique" for m in pgx)
    assert any("paroxetine" in p for p in body["a_surveiller"])


def test_dossier_signale_un_phenotype_indetermine(client):
    body = client.get("/api/dossier/PAT-005").get_json()
    assert any("indéterminé" in p for p in body["a_surveiller"])


def test_constantes_temps_reel_viennent_du_moniteur(client):
    body = client.get("/api/dossier/PAT-003").get_json()
    temps_reel = body["sections"]["constantes_temps_reel"]
    assert temps_reel and all(m["source"] == "moniteur" for m in temps_reel)
    assert any(m["cle"] == "spo2" and m["pertinence"] == "critique" for m in temps_reel)


# --- FHIR R4 ---------------------------------------------------------------

def test_capability_statement(client):
    r = client.get("/fhir/metadata")
    body = r.get_json()
    assert body["resourceType"] == "CapabilityStatement"
    assert body["fhirVersion"] == "4.0.1"
    assert r.headers["Content-Type"].startswith("application/fhir+json")


def test_fhir_patient(client):
    body = client.get("/fhir/Patient/P-0412").get_json()
    assert body["resourceType"] == "Patient"
    assert body["name"][0]["family"] == "Ben Ali"
    assert body["identifier"][0]["type"]["coding"][0]["code"] == "MR"


def test_fhir_patient_introuvable_renvoie_operation_outcome(client):
    r = client.get("/fhir/Patient/XXX")
    assert r.status_code == 404
    assert r.get_json()["resourceType"] == "OperationOutcome"


def test_patient_everything_bundle(client):
    body = client.get("/fhir/Patient/P-0412/$everything").get_json()
    assert body["resourceType"] == "Bundle" and body["type"] == "searchset"
    types = [e["resource"]["resourceType"] for e in body["entry"]]
    assert "Patient" in types and "Observation" in types and "MedicationStatement" in types


def test_observations_codees_loinc(client):
    body = client.get("/fhir/Observation?patient=P-0412").get_json()
    codes = {c["code"]
             for e in body["entry"]
             for c in e["resource"]["code"]["coding"]}
    assert "2708-6" in codes           # SpO2 — code exigé par le profil oxygensat
    assert "59408-5" in codes          # SpO2 — méthode (oxymétrie de pouls)
    assert "53040-2" in codes          # phénotype métaboliseur
    assert "85354-9" in codes          # panel de pression artérielle


def test_pression_arterielle_en_panel_avec_composants(client):
    """Le profil FHIR « bp » impose un panel à composants, pas deux Observations."""
    body = client.get("/fhir/Observation?patient=P-0412").get_json()
    observations = [e["resource"] for e in body["entry"]]

    # Aucune Observation isolée de systolique ou de diastolique
    isolees = [o for o in observations
               if o["code"]["coding"][0]["code"] in ("8480-6", "8462-4")]
    assert isolees == []

    panel = next(o for o in observations
                 if o["code"]["coding"][0]["code"] == "85354-9")
    composants = {c["code"]["coding"][0]["code"] for c in panel["component"]}
    assert composants == {"8480-6", "8462-4"}
    assert "valueQuantity" not in panel      # la valeur est dans les composants


def test_categorie_vitale_selon_le_code_non_la_source(client):
    """Le poids et la fréquence respiratoire sont des signes vitaux même
    saisis au dossier : le profil FHIR l'exige."""
    body = client.get("/fhir/Observation?patient=P-0412").get_json()
    par_code = {e["resource"]["code"]["coding"][0]["code"]: e["resource"]
                for e in body["entry"]}
    for code in ("29463-7", "9279-1"):       # poids, fréquence respiratoire
        categories = {c["code"] for cat in par_code[code]["category"]
                      for c in cat["coding"]}
        assert categories == {"vital-signs"}, code
    # le DFG reste une donnée de laboratoire
    dfg = {c["code"] for cat in par_code["33914-3"]["category"]
           for c in cat["coding"]}
    assert dfg == {"laboratory"}


def test_pgx_evaluate_produit_un_detected_issue(client):
    body = client.post("/fhir/$pgx-evaluate",
                       json={"patient": "P-0412", "medication": "codeine"}).get_json()
    par_type = {e["resource"]["resourceType"]: e["resource"] for e in body["entry"]}
    assert set(par_type) == {"MedicationRequest", "Observation", "DetectedIssue"}
    issue = par_type["DetectedIssue"]
    # *1/*4 = IM, mais paroxetine co-prescrite → phénoconversion, niveau orange
    assert issue["severity"] == "moderate"
    assert any(e["code"][0]["coding"][0]["code"] == "DDI-2D6" for e in issue["evidence"])


def test_pgx_evaluate_medicament_manquant(client):
    r = client.post("/fhir/$pgx-evaluate", json={"patient": "P-0412"})
    assert r.status_code == 400
    assert r.get_json()["resourceType"] == "OperationOutcome"


# --- CDS Hooks -------------------------------------------------------------

def test_cds_discovery(client):
    service = client.get("/cds-services").get_json()["services"][0]
    assert service["hook"] == "medication-prescribe"
    assert service["id"] == "alertepgx-opioid-prescribe"


def test_cds_carte_critique_pour_um(client):
    cards = client.post("/cds-services/alertepgx-opioid-prescribe", json={
        "hook": "medication-prescribe",
        "context": {"patientId": "PAT-002", "medication": "codeine"},
    }).get_json()["cards"]
    assert cards[0]["indicator"] == "critical"
    assert "cpicpgx.org" in cards[0]["source"]["url"]


def test_cds_silencieux_hors_perimetre(client):
    cards = client.post("/cds-services/alertepgx-opioid-prescribe", json={
        "context": {"patientId": "PAT-002", "medication": "paracetamol"},
    }).get_json()["cards"]
    assert cards == []
