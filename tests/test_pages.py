"""Tests des pages de l'interface et des routes qui les alimentent."""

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


@pytest.mark.parametrize("route, marqueur", [
    ("/", "Programme opératoire"),
    ("/patients", "Patients"),
    ("/dossier", "Dossier patient"),
    ("/evaluation", "Évaluer une prescription"),
    ("/journal", "Journal des alertes"),
    ("/regles", "Règles CPIC"),
])
def test_les_pages_repondent(client, route, marqueur):
    r = client.get(route)
    assert r.status_code == 200
    assert marqueur in r.get_data(as_text=True)


def test_les_ressources_statiques_sont_servies(client):
    assert client.get("/static/css/app.css").status_code == 200
    assert client.get("/static/js/app.js").status_code == 200


def test_aucune_mention_de_demonstrateur_educatif(client):
    """La mention a été retirée à la demande de l'équipe."""
    for route in ("/", "/patients", "/journal", "/regles", "/health", "/api/rules"):
        texte = client.get(route).get_data(as_text=True).lower()
        assert "ne constitue pas un avis médical" not in texte
        assert "démonstrateur éducatif" not in texte


# --- roster ---------------------------------------------------------------

def test_liste_des_patients(client):
    patients = client.get("/api/patients").get_json()["patients"]
    assert len(patients) == 6  # P-0412 + PAT-001..005
    assert {"id", "nom_complet", "phenotype", "vigilance", "intervention"} <= set(patients[0])


def test_vigilance_haute_pour_um_et_pm(client):
    par_id = {p["id"]: p for p in client.get("/api/patients").get_json()["patients"]}
    assert par_id["PAT-002"]["vigilance"] == "haute"   # UM
    assert par_id["PAT-003"]["vigilance"] == "haute"   # PM
    assert par_id["PAT-001"]["vigilance"] == "basse"   # NM sans co-médication


def test_vigilance_moyenne_sur_inhibiteur(client):
    par_id = {p["id"]: p for p in client.get("/api/patients").get_json()["patients"]}
    # *1/*41 = NM, mais fluoxetine co-prescrite
    assert par_id["PAT-004"]["vigilance"] == "moyenne"
    assert par_id["PAT-004"]["inhibiteurs"] == ["fluoxetine"]


def test_vigilance_nc_sur_allele_hors_table(client):
    par_id = {p["id"]: p for p in client.get("/api/patients").get_json()["patients"]}
    assert par_id["PAT-005"]["vigilance"] == "nc"
    assert par_id["PAT-005"]["phenotype"] is None


def test_roster_trie_par_date_d_intervention(client):
    patients = client.get("/api/patients").get_json()["patients"]
    dates = [p["date_intervention"] for p in patients]
    assert dates == sorted(dates)


# --- journal --------------------------------------------------------------

def test_audit_recent(client):
    client.post("/api/save_result",
                json={"pid": "PAT-001", "drug": "codeine",
                      "result": {"level": "vert", "alerts": [{"code": "PGX-NM"}]}})
    entries = client.get("/api/audit/recent?limit=10").get_json()["entries"]
    assert entries and entries[0]["medicament"] == "codeine"
    assert "PAT-001" not in str(entries[0])


def test_audit_recent_limite_bornee(client):
    assert client.get("/api/audit/recent?limit=99999").status_code == 200
    assert client.get("/api/audit/recent?limit=abc").status_code == 200
