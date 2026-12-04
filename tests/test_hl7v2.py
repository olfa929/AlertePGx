"""Tests de la messagerie HL7 v2.5.1 (ORU^R01)."""

import os
import tempfile

import pytest

os.environ.setdefault("ALERTEPGX_AUDIT_DB",
                      os.path.join(tempfile.gettempdir(), "alertepgx_test_audit.db"))

from alertepgx import ehr, hl7v2  # noqa: E402
from alertepgx.hl7v2 import (  # noqa: E402
    MessageInvalide, analyser_oru, construire_ack, construire_oru,
    desechapper, echapper,
)
from app import app as flask_app  # noqa: E402


@pytest.fixture
def client():
    flask_app.config["TESTING"] = True
    flask_app.secret_key = "cle-de-test"
    with flask_app.test_client() as c:
        c.post("/api/auth/connexion",
               json={"identifiant": "l.ammar", "mot_de_passe": "demo1234"})
        yield c


def segments(message):
    return [s for s in message.split("\r") if s]


def segment(message, nom):
    return next(s for s in segments(message) if s.startswith(nom + "|"))


def champs(seg):
    return seg.split("|")


# --- encodage --------------------------------------------------------------

@pytest.mark.parametrize("brut, attendu", [
    ("simple", "simple"),
    ("a|b", "a\\F\\b"),
    ("a^b", "a\\S\\b"),
    ("a~b", "a\\R\\b"),
    ("a&b", "a\\T\\b"),
    ("a\\b", "a\\E\\b"),
])
def test_echappement_des_separateurs(brut, attendu):
    assert echapper(brut) == attendu


def test_echappement_reversible():
    for brut in ["Dupont|Jean", "a^b~c&d\\e", "Ben Ali", "*1/*4"]:
        assert desechapper(echapper(brut)) == brut


def test_antislash_echappe_en_premier():
    """Sinon les séquences produites seraient ré-échappées."""
    assert echapper("\\F\\") == "\\E\\F\\E\\"


# --- structure du message --------------------------------------------------

def test_segments_termines_par_cr_seul():
    """Un validateur rejette CRLF à la place de CR."""
    message = construire_oru(ehr.get_patient("P-0412"))
    assert "\r\n" not in message
    assert "\n" not in message
    assert message.endswith("\r")


def test_ordre_des_segments():
    message = construire_oru(ehr.get_patient("P-0412"))
    noms = [s.split("|")[0] for s in segments(message)]
    assert noms[:4] == ["MSH", "PID", "ORC", "OBR"]
    assert "OBX" in noms and "SPM" in noms
    assert noms.index("OBR") < noms.index("OBX")


def test_entete_msh():
    message = construire_oru(ehr.get_patient("P-0412"))
    f = champs(segment(message, "MSH"))
    assert f[1] == "^~\\&"            # MSH-2 caractères d'encodage
    assert f[8] == "ORU^R01^ORU_R01"  # MSH-9 type de message
    assert f[11] == "2.5.1"           # MSH-12 version
    assert f[10] == "T"               # MSH-11 données synthétiques
    assert f[17] == "UNICODE UTF-8"   # MSH-18 jeu de caractères


def test_identification_patient_pid():
    dossier = ehr.get_patient("P-0412")
    f = champs(segment(construire_oru(dossier), "PID"))
    assert f[3] == "P-0412^^^ALERTEPGX^MR"   # PID-3 avec autorité et type
    assert f[5] == "Ben Ali^Ahmed"           # PID-5 nom^prénom
    assert f[7] == "19610314"                # PID-7 naissance
    assert f[8] == "M"                       # PID-8 sexe


def test_obx_portent_les_codes_loinc():
    message = construire_oru(ehr.get_patient("P-0412"))
    obx = [s for s in segments(message) if s.startswith("OBX|")]
    codes = {champs(s)[3].split("^")[0] for s in obx}
    assert "48018-6" in codes    # gène étudié
    assert "84413-4" in codes    # génotype
    assert "53040-2" in codes    # phénotype métaboliseur


def test_obx_statut_definitif():
    message = construire_oru(ehr.get_patient("P-0412"))
    for s in segments(message):
        if s.startswith("OBX|"):
            assert champs(s)[11] == "F"


def test_gene_code_en_hgnc():
    message = construire_oru(ehr.get_patient("P-0412"))
    gene = next(s for s in segments(message)
                if s.startswith("OBX|") and "48018-6" in s)
    assert champs(gene)[5] == "HGNC:2625^CYP2D6^HGNC"


def test_prelevement_code_en_snomed():
    message = construire_oru(ehr.get_patient("P-0412"))
    assert champs(segment(message, "SPM"))[4] == "119297000^Blood specimen^SCT"


def test_phenotype_indetermine_nemet_pas_dobx_phenotype():
    """PAT-005 porte un allèle hors table : rien ne doit être affirmé."""
    message = construire_oru(ehr.get_patient("PAT-005"))
    assert "53040-2" not in message
    assert "indetermine" in message.lower()


def test_phenotype_transmis_pour_un_genotype_connu():
    message = construire_oru(ehr.get_patient("PAT-002"))   # *2x2/*1 = UM
    phen = next(s for s in segments(message)
                if s.startswith("OBX|") and "53040-2" in s)
    assert champs(phen)[5].startswith("UM^Ultrarapid metabolizer")


# --- analyse (réception) ---------------------------------------------------

def test_aller_retour_sur_tous_les_patients():
    """Le DMI doit relire exactement ce que le laboratoire a émis."""
    for pid in ehr.all_patient_ids():
        dossier = ehr.get_patient(pid)
        lu = analyser_oru(construire_oru(dossier))
        assert lu.patient_id == dossier.id
        assert lu.nom == dossier.nom and lu.prenom == dossier.prenom
        assert lu.naissance == dossier.naissance
        assert lu.allele1 == dossier.allele1, pid
        assert lu.allele2 == dossier.allele2, pid


def test_analyse_recupere_le_score_et_le_phenotype():
    lu = analyser_oru(construire_oru(ehr.get_patient("PAT-002")))
    assert lu.phenotype_transmis == "UM"
    assert lu.activity_score == 3.0
    assert lu.gene == "CYP2D6"


def test_analyse_tolere_crlf():
    """Un fichier passé par un éditeur Windows reste exploitable."""
    message = construire_oru(ehr.get_patient("P-0412"))
    assert analyser_oru(message.replace("\r", "\r\n")).allele1 == "*1"
    assert analyser_oru(message.replace("\r", "\n")).allele2 == "*4"


def test_analyse_dun_message_non_hl7():
    for mauvais in ["", "bonjour", "PID|1|", "{\"json\": true}"]:
        with pytest.raises(MessageInvalide):
            analyser_oru(mauvais)


def test_analyse_refuse_un_type_non_oru():
    adt = "MSH|^~\\&|A|B|C|D|20261204|" "|ADT^A01^ADT_A01|1|T|2.5.1\rPID|1||X^^^A^MR\r"
    with pytest.raises(MessageInvalide, match="non géré"):
        analyser_oru(adt)


def test_analyse_refuse_un_message_sans_pid():
    sans_pid = ("MSH|^~\\&|A|B|C|D|20261204||ORU^R01^ORU_R01|1|T|2.5.1\r"
                "OBR|1\r")
    with pytest.raises(MessageInvalide, match="PID"):
        analyser_oru(sans_pid)


def test_les_separateurs_dans_un_nom_survivent_a_laller_retour():
    dossier = ehr.get_patient("P-0412")
    import dataclasses
    piege = dataclasses.replace(dossier, nom="Ben|Ali^Test")
    assert analyser_oru(construire_oru(piege)).nom == "Ben|Ali^Test"


# --- accusé de réception ---------------------------------------------------

def test_ack_accepte():
    ack = construire_ack("PGX123")
    assert champs(segment(ack, "MSH"))[8] == "ACK^R01^ACK"
    msa = champs(segment(ack, "MSA"))
    assert msa[1] == "AA" and msa[2] == "PGX123"


def test_ack_erreur_porte_le_motif():
    msa = champs(segment(construire_ack("X", code="AE", texte="segment PID absent"),
                         "MSA"))
    assert msa[1] == "AE" and "PID" in msa[3]


# --- routes ----------------------------------------------------------------

def test_route_oru(client):
    r = client.get("/hl7v2/oru/P-0412")
    assert r.status_code == 200
    assert r.headers["Content-Type"].startswith("x-application/hl7-v2+er7")
    assert r.get_data(as_text=True).startswith("MSH|^~\\&|")


def test_route_oru_telechargement(client):
    r = client.get("/hl7v2/oru/P-0412?telecharger=1")
    assert "ORU_R01_P-0412.hl7" in r.headers["Content-Disposition"]


def test_route_oru_patient_inconnu(client):
    assert client.get("/hl7v2/oru/INEXISTANT").status_code == 404


def test_route_oru_exige_une_session():
    flask_app.config["TESTING"] = True
    with flask_app.test_client() as anonyme:
        assert anonyme.get("/hl7v2/oru/P-0412").status_code == 401


def test_ingestion_repond_un_ack(client):
    message = construire_oru(ehr.get_patient("PAT-002"))
    r = client.post("/hl7v2/oru", data=message.encode("utf-8"),
                    content_type="text/plain")
    assert r.status_code == 200
    corps = r.get_data(as_text=True)
    assert "MSA|AA|" in corps


def test_ingestion_message_invalide_repond_ae(client):
    r = client.post("/hl7v2/oru", data=b"pas du hl7", content_type="text/plain")
    assert r.status_code == 400
    assert "MSA|AE|" in r.get_data(as_text=True)


def test_ingestion_en_json_expose_ce_que_le_dmi_a_compris(client):
    message = construire_oru(ehr.get_patient("PAT-002"))
    r = client.post("/hl7v2/oru", data=message.encode("utf-8"),
                    content_type="text/plain", headers={"Accept": "application/json"})
    corps = r.get_json()
    assert corps["resultat"]["allele1"] == "*2x2"
    # La chaîne complète : message du labo -> diplotype -> alerte CPIC
    assert corps["evaluation_codeine"]["level"] == "rouge"
    assert corps["evaluation_codeine"]["alerts"][0]["code"] == "PGX-UM"
