"""Tests de l'authentification et des rôles."""

import os
import tempfile

import pytest

os.environ.setdefault("ALERTEPGX_AUDIT_DB",
                      os.path.join(tempfile.gettempdir(), "alertepgx_test_audit.db"))

from alertepgx.auth import (  # noqa: E402
    PERMISSIONS, authentifier, hash_password, verify_password,
)
from app import app as flask_app  # noqa: E402


@pytest.fixture
def client():
    flask_app.config["TESTING"] = True
    flask_app.secret_key = "cle-de-test"
    with flask_app.test_client() as c:
        yield c


def connecter(client, identifiant, mot_de_passe="demo1234"):
    return client.post("/api/auth/connexion",
                       json={"identifiant": identifiant, "mot_de_passe": mot_de_passe})


# --- hachage ---------------------------------------------------------------

def test_le_mot_de_passe_nest_jamais_stocke_en_clair():
    empreinte = hash_password("motdepasse")
    assert "motdepasse" not in empreinte
    assert empreinte.startswith("pbkdf2_sha256$")


def test_verification_du_mot_de_passe():
    empreinte = hash_password("correct")
    assert verify_password("correct", empreinte)
    assert not verify_password("incorrect", empreinte)


def test_deux_empreintes_du_meme_mot_de_passe_different():
    """Chaque empreinte a son propre sel."""
    assert hash_password("x") != hash_password("x")


@pytest.mark.parametrize("corrompu", ["", "n'importe quoi", "md5$1$aa$bb", "a$b$c"])
def test_empreinte_corrompue_refusee(corrompu):
    assert not verify_password("x", corrompu)


# --- authentification ------------------------------------------------------

def test_authentification_valide():
    u = authentifier("l.ammar", "demo1234")
    assert u is not None and u.role == "anesthesiste"


@pytest.mark.parametrize("ident, mdp", [
    ("l.ammar", "mauvais"), ("inconnu", "demo1234"), ("", ""),
])
def test_authentification_refusee(ident, mdp):
    assert authentifier(ident, mdp) is None


def test_connexion_et_session(client):
    r = connecter(client, "l.ammar")
    assert r.status_code == 200
    assert r.get_json()["utilisateur"]["role"] == "anesthesiste"
    assert client.get("/api/auth/session").status_code == 200


def test_connexion_refusee_ne_revele_pas_le_compte(client):
    inconnu = connecter(client, "fantome").get_json()["error"]
    mauvais = connecter(client, "l.ammar", "faux").get_json()["error"]
    assert inconnu == mauvais


def test_deconnexion(client):
    connecter(client, "l.ammar")
    assert client.post("/api/auth/deconnexion").get_json()["deconnecte"] is True
    assert client.get("/api/auth/session").status_code == 401


def test_le_mot_de_passe_nest_pas_renvoye(client):
    utilisateur = connecter(client, "l.ammar").get_json()["utilisateur"]
    assert "mot_de_passe" not in utilisateur


# --- protection des routes -------------------------------------------------

ROUTES_PROTEGEES = [
    ("get", "/api/patient/P-0412"),
    ("get", "/api/patients"),
    ("get", "/api/dossier/P-0412"),
    ("get", "/api/audit/stats"),
    ("get", "/api/audit/recent"),
]


@pytest.mark.parametrize("methode, route", ROUTES_PROTEGEES)
def test_sans_session_401(client, methode, route):
    r = getattr(client, methode)(route)
    assert r.status_code == 401
    assert r.get_json()["code"] == "non_authentifie"


def test_evaluate_exige_une_session(client):
    r = client.post("/api/evaluate",
                    json={"allele1": "*1", "allele2": "*1", "drug": "codeine"})
    assert r.status_code == 401


def test_avec_session_les_routes_repondent(client):
    connecter(client, "l.ammar")
    for methode, route in ROUTES_PROTEGEES:
        assert getattr(client, methode)(route).status_code == 200


# --- rôles -----------------------------------------------------------------

def test_liade_peut_lancer_une_evaluation(client):
    connecter(client, "e.benbrika")
    r = client.post("/api/evaluate",
                    json={"allele1": "*1", "allele2": "*4", "drug": "codeine"})
    assert r.status_code == 200


def test_liade_ne_peut_pas_decider_dune_alerte(client):
    """L'IADE ne décide pas de la stratégie anesthésique."""
    connecter(client, "e.benbrika")
    saved = client.post("/api/save_result",
                        json={"pid": "P-0412",
                              "result": {"level": "rouge", "alerts": []}}).get_json()
    r = client.post("/api/decision",
                    json={"entry_id": saved["entry_id"], "decision": "outrepassee"})
    assert r.status_code == 403
    assert r.get_json()["code"] == "droit_insuffisant"


def test_lanesthesiste_peut_decider(client):
    connecter(client, "l.ammar")
    saved = client.post("/api/save_result",
                        json={"pid": "P-0412",
                              "result": {"level": "rouge", "alerts": []}}).get_json()
    r = client.post("/api/decision",
                    json={"entry_id": saved["entry_id"], "decision": "outrepassee"})
    assert r.status_code == 200


def test_le_pharmacien_ne_lance_pas_devaluation(client):
    connecter(client, "pharmacie")
    assert client.post("/api/evaluate",
                       json={"allele1": "*1", "allele2": "*1",
                             "drug": "codeine"}).status_code == 403
    assert client.get("/api/audit/stats").status_code == 200


def test_coherence_des_permissions():
    """Seul l'anesthésiste porte le droit de décider."""
    porteurs = [r for r, p in PERMISSIONS.items() if "alerte:decider" in p]
    assert porteurs == ["anesthesiste"]
