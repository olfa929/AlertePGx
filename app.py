"""AlertePGx — serveur Flask.

Trois familles de routes :

  /api/...          contrat historique consommé par le frontend Lovable
                    (ne pas renommer les champs : le frontend en dépend)
  /fhir/...         connecteur HL7 FHIR R4 (Patient, Observation,
                    MedicationRequest, DetectedIssue)
  /cds-services/... CDS Hooks 2.0 — pour un déclenchement depuis le DMI
                    au moment de la prescription
"""

from __future__ import annotations

import json
import os
from datetime import timedelta
from pathlib import Path
from time import perf_counter
from typing import Any

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS

from alertepgx import __version__
from alertepgx import audit, auth, ehr, fhir, hl7v2, terminology
from alertepgx.pgx import OPIOIDS, RULES, evaluate

app = Flask(__name__)

# « production » dès qu'on n'est pas explicitement en développement local.
PRODUCTION = os.environ.get("ALERTEPGX_ENV", "developpement").lower() == "production"

# Clé de session. En production elle DOIT venir de l'environnement : une clé
# régénérée au démarrage invalide toutes les sessions à chaque redéploiement.
_cle = os.environ.get("ALERTEPGX_SECRET_KEY")
app.secret_key = _cle or os.urandom(32)

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    # Derrière HTTPS le cookie doit être « Secure » ; on l'active d'office en
    # production plutôt que d'attendre une variable que l'on oubliera.
    SESSION_COOKIE_SECURE=(PRODUCTION
                           or os.environ.get("ALERTEPGX_COOKIE_SECURE") == "1"),
    PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
)

# Render et les reverse-proxies terminent TLS en amont : sans cela Flask
# croit parler en clair et construit des URL http:// dans les Bundle FHIR.
if PRODUCTION:
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

# CORS : aucune origine tierce par défaut. Le navigateur qui sert l'interface
# est de même origine et n'en a pas besoin ; seul un DMI externe en requiert,
# et il doit alors être nommé explicitement.
_origins = [o.strip() for o in
            (os.environ.get("ALERTEPGX_CORS_ORIGINS") or "").split(",") if o.strip()]
if _origins:
    CORS(
        app,
        resources={r"/api/*": {"origins": _origins},
                   r"/fhir/*": {"origins": _origins},
                   r"/cds-services/*": {"origins": _origins}},
        allow_headers=["Content-Type", "Authorization"],
    )

audit.init_db()


def _controle_de_deploiement() -> list[str]:
    """Défauts de configuration dangereux sur une adresse publique."""
    alertes = []
    if not _cle:
        alertes.append("ALERTEPGX_SECRET_KEY absente : les sessions seront "
                       "invalidées à chaque redémarrage.")
    if not os.environ.get("ALERTEPGX_AUDIT_SALT"):
        alertes.append("ALERTEPGX_AUDIT_SALT absent : le journal d'audit ne "
                       "sera pas corrélable entre deux redémarrages.")
    if auth.comptes_non_configures:
        alertes.append(
            "Mot de passe de développement encore actif pour : "
            + ", ".join(auth.comptes_non_configures)
            + ". Définir ALERTEPGX_MDP_<IDENTIFIANT> ou ALERTEPGX_MDP_DEFAUT.")
    if "*" in _origins:
        alertes.append("ALERTEPGX_CORS_ORIGINS vaut « * » : toute origine "
                       "peut interroger l'API.")
    return alertes


_ALERTES_DEPLOIEMENT = _controle_de_deploiement()
for _alerte in _ALERTES_DEPLOIEMENT:
    print(f"[AlertePGx] {'ERREUR' if PRODUCTION else 'attention'} : {_alerte}",
          flush=True)

# En production, un mot de passe de développement actif est une faute de
# configuration, pas un avertissement : on refuse de démarrer.
if PRODUCTION and auth.comptes_non_configures:
    raise SystemExit(
        "[AlertePGx] Demarrage refuse : mot de passe de developpement actif "
        f"pour {', '.join(auth.comptes_non_configures)}. "
        "Definir ALERTEPGX_MDP_DEFAUT ou ALERTEPGX_MDP_<IDENTIFIANT>.")

FHIR_JSON = "application/fhir+json"


def _base_url() -> str:
    return request.url_root.rstrip("/") + "/fhir"


def _fhir_response(resource: dict[str, Any], status: int = 200):
    response = jsonify(resource)
    response.status_code = status
    response.headers["Content-Type"] = FHIR_JSON
    return response


def _json_body() -> dict[str, Any]:
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _number(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None


def _as_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str):
        return [p.strip() for p in value.replace(";", ",").split(",") if p.strip()]
    return []


# --------------------------------------------------------------------------
# Service
# --------------------------------------------------------------------------

_PAGES = {
    "/": "index.html",
    "/connexion": "connexion.html",
    "/patients": "patients.html",
    "/dossier": "dossier.html",
    "/evaluation": "evaluation.html",
    "/journal": "journal.html",
    "/regles": "regles.html",
    "/interoperabilite": "interoperabilite.html",
}


def _page(filename: str):
    """Sert une page de l'interface (HTML statique, sans étape de build)."""
    return send_from_directory(app.static_folder, filename)


for _route, _file in _PAGES.items():
    app.add_url_rule(
        _route,
        endpoint=f"page_{_file.removesuffix('.html')}",
        view_func=(lambda f=_file: _page(f)),
    )


@app.get("/health")
def health():
    """Sonde de disponibilité. Ne divulgue aucun détail de configuration."""
    return jsonify({
        "status": "ok",
        "service": "AlertePGx",
        "version": __version__,
        "fhir": fhir.FHIR_VERSION,
        "hl7v2": hl7v2.VERSION,
    })


# --------------------------------------------------------------------------
# Authentification et rôles
# --------------------------------------------------------------------------

@app.post("/api/auth/connexion")
def api_connexion():
    body = _json_body()
    utilisateur = auth.authentifier(
        str(body.get("identifiant", "")), str(body.get("mot_de_passe", ""))
    )
    if utilisateur is None:
        # Message volontairement identique pour un identifiant inconnu et un
        # mot de passe faux : ne pas révéler quels comptes existent.
        return jsonify({"error": "Identifiant ou mot de passe incorrect."}), 401
    auth.ouvrir_session(utilisateur)
    return jsonify({"utilisateur": utilisateur.to_dict()})


@app.post("/api/auth/deconnexion")
def api_deconnexion():
    auth.fermer_session()
    return jsonify({"deconnecte": True})


@app.get("/api/auth/session")
def api_session():
    utilisateur = auth.utilisateur_courant()
    if utilisateur is None:
        return jsonify({"utilisateur": None}), 401
    return jsonify({"utilisateur": utilisateur.to_dict()})


@app.get("/api/drugs")
def drugs():
    """Liste déroulante du formulaire de prescription."""
    return jsonify({"drugs": list(OPIOIDS)})


@app.get("/api/rules")
def rules():
    """Table de règles exposée telle quelle : elle doit rester auditable."""
    return jsonify({
        "rules": [
            {"code": r.code, "level": r.level, "title": r.title,
             "message": r.message, "source": r.source}
            for r in RULES
        ],
    })


# --------------------------------------------------------------------------
# Contrat historique (frontend Lovable) — champs à ne pas renommer
# --------------------------------------------------------------------------

@app.get("/api/patient/<pid>")
@auth.exige("patient:lire")
def api_patient(pid: str):
    dossier = ehr.get_patient(pid)
    if dossier is None:
        return jsonify({"error": f"Patient « {pid} » introuvable."}), 404
    return jsonify({
        "id": dossier.id,
        "name": dossier.nom_complet,
        "age": dossier.age,
        "allele1": dossier.allele1,
        "allele2": dossier.allele2,
        "comed": list(dossier.comed),
        # Pré-remplissage depuis le moniteur : l'anesthésiste peut corriger.
        "spo2": ehr.valeur(dossier, "spo2"),
        "dfg": ehr.valeur(dossier, "dfg"),
    })


@app.post("/api/evaluate")
@auth.exige("evaluation:lancer")
def api_evaluate():
    body = _json_body()
    allele1 = str(body.get("allele1", "")).strip()
    allele2 = str(body.get("allele2", "")).strip()
    drug = str(body.get("drug", "")).strip()
    if not allele1 or not allele2 or not drug:
        return jsonify({"error": "allele1, allele2 et drug sont obligatoires."}), 400

    result = evaluate(
        allele1, allele2, drug,
        spo2=_number(body.get("spo2")),
        egfr=_number(body.get("dfg", body.get("egfr"))),
        comed=_as_list(body.get("comed")),
    )
    return jsonify(result.to_dict())


@app.post("/api/save_result")
@auth.exige("evaluation:lancer")
def api_save_result():
    """Trace l'évaluation dans le journal d'audit (aucune donnée de santé)."""
    body = _json_body()
    pid = str(body.get("pid", "")).strip()
    result = body.get("result")
    if not pid or not isinstance(result, dict):
        return jsonify({"error": "pid et result sont obligatoires."}), 400

    alerts = result.get("alerts") if isinstance(result.get("alerts"), list) else []
    entry_id = audit.log_alert(
        patient_id=pid,
        drug=str(body.get("drug", result.get("drug", "non precise"))),
        level=str(result.get("level", "nc")),
        rule_codes=[str(a.get("code")) for a in alerts if isinstance(a, dict)],
        practitioner=body.get("practitioner"),
        decision=body.get("decision"),
    )
    return jsonify({"saved": True, "entry_id": entry_id,
                    "message": "Résultat enregistré dans le DMI"})


@app.post("/api/decision")
@auth.exige("alerte:decider")
def api_decision():
    """L'anesthésiste accepte ou outrepasse l'alerte : indicateur clé d'usage."""
    body = _json_body()
    entry_id = body.get("entry_id")
    decision = str(body.get("decision", "")).strip().lower()
    if decision not in ("acceptee", "outrepassee"):
        return jsonify({"error": "decision doit valoir « acceptee » ou « outrepassee »."}), 400
    if not isinstance(entry_id, int):
        return jsonify({"error": "entry_id (entier) est obligatoire."}), 400
    if not audit.set_decision(entry_id, decision):
        return jsonify({"error": "Entrée de journal introuvable."}), 404
    return jsonify({"updated": True})


@app.get("/api/audit/stats")
@auth.exige("journal:lire")
def api_audit_stats():
    return jsonify(audit.stats())


@app.get("/api/audit/recent")
@auth.exige("journal:lire")
def api_audit_recent():
    try:
        limit = min(max(int(request.args.get("limit", 50)), 1), 200)
    except ValueError:
        limit = 50
    return jsonify({"entries": audit.recent(limit)})


# --------------------------------------------------------------------------
# Dossier annoté : ce que l'anesthésiste doit voir avant l'induction
# --------------------------------------------------------------------------

@app.get("/api/dossier/<pid>")
@auth.exige("patient:lire")
def api_dossier(pid: str):
    dossier = ehr.get_patient(pid)
    if dossier is None:
        return jsonify({"error": f"Patient « {pid} » introuvable."}), 404
    return jsonify(ehr.dossier_resume(dossier))


@app.get("/api/patients")
@auth.exige("patient:lire")
def api_patients():
    """Programme opératoire : la liste des patients à préparer.

    En production, cette route doit être filtrée par service et par
    habilitation du praticien ; ici les données sont synthétiques.
    """
    return jsonify({"patients": ehr.roster()})


# --------------------------------------------------------------------------
# Démonstration de la chaîne d'interopérabilité
# --------------------------------------------------------------------------

@app.get("/api/interop/chaine")
@auth.exige("patient:lire")
def api_interop_chaine():
    """Exécute la chaîne complète et rend compte de chaque étape.

    Rien n'est simulé : chaque étape appelle le code réellement utilisé en
    production par les routes correspondantes. Le message HL7 est relu par
    l'analyseur, et c'est le diplotype *extrait du message* qui alimente le
    moteur de règles — pas celui du dossier.
    """
    pid = (request.args.get("patient") or "PAT-002").strip()
    dossier = ehr.get_patient(pid)
    if dossier is None:
        return jsonify({"error": f"Patient « {pid} » introuvable."}), 404

    etapes: list[dict[str, Any]] = []

    def etape(numero, acteur, titre, norme, debut, **detail):
        etapes.append({
            "numero": numero, "acteur": acteur, "titre": titre, "norme": norme,
            "duree_ms": round((perf_counter() - debut) * 1000, 2),
            "statut": "ok", **detail,
        })

    # 1 — le laboratoire émet le compte rendu de génotypage
    t = perf_counter()
    message = hl7v2.construire_oru(dossier)
    etape(1, "Laboratoire", "Émission du compte rendu de génotypage",
          "HL7 v2.5.1 ORU^R01", t,
          resume=f"{len(message)} octets, "
                 f"{len([s for s in message.split(chr(13)) if s])} segments",
          charge=message,
          format="hl7")

    # 2 — le DMI reçoit, analyse et accuse réception
    t = perf_counter()
    lu = hl7v2.analyser_oru(message)
    ack = hl7v2.construire_ack(lu.control_id)
    etape(2, "DMI", "Réception, analyse et accusé de réception",
          "HL7 v2.5.1 ACK^R01", t,
          resume=f"diplotype extrait du message : "
                 f"{lu.allele1 or '?'}/{lu.allele2 or '?'}",
          charge=ack, format="hl7",
          extrait=lu.to_dict())

    # 3 — le moteur évalue, à partir du diplotype extrait du message
    t = perf_counter()
    if lu.allele1 and lu.allele2:
        evaluation = evaluate(lu.allele1, lu.allele2, "codeine",
                              spo2=ehr.valeur(dossier, "spo2"),
                              egfr=ehr.valeur(dossier, "dfg"),
                              comed=list(dossier.comed)).to_dict()
        resume = (f"niveau {evaluation['level']} — "
                  f"{len(evaluation['alerts'])} règle(s) déclenchée(s)")
    else:
        evaluation = {"level": "nc", "alerts": [], "phenotype": None,
                      "activity_score": None, "alternatives": []}
        resume = "diplotype non exploitable : non concluant"
    etape(3, "AlertePGx", "Évaluation pharmacogénétique (codéine)",
          "Règles CPIC 2021", t,
          resume=resume, charge=evaluation, format="json")

    # 4 — exposition FHIR du dossier
    t = perf_counter()
    bundle = fhir.patient_everything(dossier, None, _base_url())
    types = sorted({e["resource"]["resourceType"] for e in bundle["entry"]})
    etape(4, "DMI", "Exposition du dossier", "HL7 FHIR R4 (4.0.1)", t,
          resume=f"Bundle de {bundle['total']} ressources — {', '.join(types)}",
          charge=bundle, format="json")

    # 5 — l'alerte, écrite dans le DMI comme DetectedIssue
    t = perf_counter()
    ev = evaluate(dossier.allele1, dossier.allele2, "codeine",
                  spo2=ehr.valeur(dossier, "spo2"),
                  egfr=ehr.valeur(dossier, "dfg"), comed=list(dossier.comed))
    issue = fhir.detected_issue(dossier, "codeine", ev)
    etape(5, "AlertePGx", "Écriture de l'alerte dans le DMI",
          "HL7 FHIR R4 — DetectedIssue", t,
          resume=f"severity « {issue['severity']} », "
                 f"{len(issue['evidence'])} élément(s) de preuve",
          charge=issue, format="json")

    # 6 — la carte présentée au prescripteur
    t = perf_counter()
    cartes = [{
        "uuid": f"{dossier.id}-codeine-{a['code']}",
        "summary": a["title"][:140], "detail": a["message"],
        "indicator": _CDS_INDICATOR[a["level"]],
        "source": {"label": a["source"], "url": "https://cpicpgx.org/guidelines/"},
    } for a in ev.alerts]
    etape(6, "Prescripteur", "Alerte au moment de la prescription",
          "CDS Hooks 2.0 — medication-prescribe", t,
          resume=f"{len(cartes)} carte(s)" + (
              f", la plus grave « {cartes[0]['indicator']} »" if cartes else ""),
          charge={"cards": cartes}, format="json")

    return jsonify({
        "patient": {"id": dossier.id, "nom": dossier.nom_complet,
                    "genotype": f"{dossier.allele1}/{dossier.allele2}"},
        "etapes": etapes,
        "duree_totale_ms": round(sum(e["duree_ms"] for e in etapes), 2),
        "coherence": {
            "diplotype_dossier": f"{dossier.allele1}/{dossier.allele2}",
            "diplotype_relu_du_message": f"{lu.allele1}/{lu.allele2}"
                                         if lu.allele1 else None,
            "identique": (lu.allele1, lu.allele2) == (dossier.allele1,
                                                      dossier.allele2),
        },
    })


@app.get("/api/interop/normes")
def api_interop_normes():
    """Inventaire des normes, construit à partir des constantes réelles."""
    return jsonify({
        "echange": [
            {"norme": "HL7 v2.5.1", "usage": "Compte rendu de génotypage "
             "(ORU^R01) et accusé de réception (ACK^R01)",
             "ou": "alertepgx/hl7v2.py", "portee": "Laboratoire → DMI"},
            {"norme": f"HL7 FHIR R4 ({fhir.FHIR_VERSION})",
             "usage": "Patient, Observation, MedicationStatement, "
                      "MedicationRequest, DetectedIssue, Bundle, "
                      "OperationOutcome, CapabilityStatement",
             "ou": "alertepgx/fhir.py", "portee": "DMI ↔ AlertePGx"},
            {"norme": "CDS Hooks 2.0",
             "usage": "Hook medication-prescribe, découverte et cartes",
             "ou": "app.py /cds-services", "portee": "AlertePGx → prescripteur"},
        ],
        "terminologies": [
            {"systeme": "LOINC", "uri": terminology.LOINC,
             "codes": [{"code": c, "libelle": d} for c, d in [
                 terminology.LNC_METABOLIZER, terminology.LNC_GENOTYPE,
                 terminology.LNC_GENE_STUDIED, terminology.LNC_SPO2_ARTERIEL,
                 terminology.LNC_SPO2, terminology.LNC_EGFR,
                 terminology.LNC_HEART_RATE, terminology.LNC_RESP_RATE,
                 terminology.LNC_TEMPERATURE, terminology.LNC_BP_PANEL,
                 terminology.LNC_BP_SYSTOLIC, terminology.LNC_BP_DIASTOLIC,
                 terminology.LNC_WEIGHT, terminology.LNC_ETCO2,
             ]]},
            {"systeme": "RxNorm", "uri": terminology.RXNORM,
             "codes": [{"code": c, "libelle": d}
                       for c, d in sorted(terminology.RXCUI.values())],
             "note": "9/9 RXCUI vérifiés contre l'API RxNav du NLM."},
            {"systeme": "HGNC", "uri": terminology.HGNC,
             "codes": [{"code": terminology.CYP2D6_HGNC, "libelle": "CYP2D6"}]},
            {"systeme": "SNOMED CT", "uri": terminology.SNOMED,
             "codes": [{"code": "119297000", "libelle": "Blood specimen"}],
             "note": "Type de prélèvement, segment SPM-4 du message HL7 v2."},
            {"systeme": "UCUM", "uri": terminology.UCUM,
             "codes": [{"code": c, "libelle": lib} for c, lib in [
                 terminology.U_PERCENT, terminology.U_EGFR, terminology.U_BPM,
                 terminology.U_MMHG, terminology.U_CELSIUS, terminology.U_KG,
             ]]},
        ],
        "locaux": [
            {"uri": terminology.CS_PHENOTYPE, "usage": "Phénotype CYP2D6"},
            {"uri": terminology.CS_ALERT_LEVEL, "usage": "Niveau d'alerte"},
            {"uri": terminology.CS_RULE, "usage": "Code de règle CPIC"},
        ],
        "non_implemente": [
            {"norme": "C-CDA / CDA R2",
             "raison": "Norme d'échange documentaire ; CDS Hooks est le "
                       "motif adapté à l'alerte au moment de la prescription."},
            {"norme": "SMART on FHIR",
             "raison": "Authentification locale ; pas de fédération OAuth2."},
            {"norme": "Déclaration meta.profile",
             "raison": "Les ressources sont conformes dans la forme aux "
                       "profils de base, sans revendication de conformité à "
                       "un Implementation Guide."},
            {"norme": "AuditEvent / Provenance",
             "raison": "Le journal d'audit est local, non exprimé en FHIR."},
        ],
    })


@app.get("/api/validation/rapport")
@auth.exige("patient:lire")
def api_validation_rapport():
    """Dernier rapport de validation externe, s'il a été produit."""
    chemin = Path("out/validation/rapport.json")
    if not chemin.exists():
        return jsonify({"disponible": False,
                        "commande": "python outils/valider_fhir.py"}), 404
    rapport = json.loads(chemin.read_text(encoding="utf-8"))
    rapport["disponible"] = True
    return jsonify(rapport)


# --------------------------------------------------------------------------
# Messagerie HL7 v2.5.1 — le laboratoire alimente le DMI
# --------------------------------------------------------------------------
# Segment amont de la chaîne d'interopérabilité :
#   Laboratoire --ORU^R01--> DMI --FHIR R4--> AlertePGx --CDS Hooks--> prescripteur
#
# En production, ce flux passerait par un canal MLLP authentifié (compte
# machine, mTLS ou VPN), pas par HTTP avec une session utilisateur.

HL7_MIME = "x-application/hl7-v2+er7"


def _reponse_hl7(message: str, status: int = 200):
    response = app.response_class(message, status=status)
    response.headers["Content-Type"] = f"{HL7_MIME}; charset=utf-8"
    return response


@app.get("/hl7v2/oru/<pid>")
@auth.exige("patient:lire")
def hl7v2_oru(pid: str):
    """Compte rendu de génotypage du patient, en ORU^R01.

    Sert aussi bien à alimenter un DMI de test qu'à soumettre le message
    à un validateur externe (Gazelle HL7 Validator).
    """
    dossier = ehr.get_patient(pid)
    if dossier is None:
        return jsonify({"error": f"Patient « {pid} » introuvable."}), 404
    message = hl7v2.construire_oru(dossier)
    reponse = _reponse_hl7(message)
    if request.args.get("telecharger") == "1":
        reponse.headers["Content-Disposition"] = (
            f'attachment; filename="ORU_R01_{dossier.id}.hl7"')
    return reponse


@app.post("/hl7v2/oru")
@auth.exige("patient:lire")
def hl7v2_ingestion():
    """Réception d'un ORU^R01 : le DMI extrait le diplotype et accuse réception.

    Répond un ACK^R01 (MSA|AA) si le message est exploitable, MSA|AE sinon.
    Avec `Accept: application/json`, renvoie plutôt le résultat extrait —
    pratique pour inspecter ce que le DMI a réellement compris.
    """
    message = request.get_data(as_text=True)
    veut_json = "application/json" in (request.headers.get("Accept") or "")
    try:
        resultat = hl7v2.analyser_oru(message)
    except hl7v2.MessageInvalide as erreur:
        if veut_json:
            return jsonify({"error": str(erreur)}), 400
        return _reponse_hl7(
            hl7v2.construire_ack(None, code="AE", texte=str(erreur)), 400)

    if not veut_json:
        return _reponse_hl7(hl7v2.construire_ack(resultat.control_id))

    charge: dict[str, Any] = {"resultat": resultat.to_dict()}
    # Si le diplotype est exploitable, on montre ce que le moteur en ferait.
    if resultat.allele1 and resultat.allele2:
        charge["evaluation_codeine"] = evaluate(
            resultat.allele1, resultat.allele2, "codeine").to_dict()
    return jsonify(charge)


# --------------------------------------------------------------------------
# Connecteur HL7 FHIR R4
# --------------------------------------------------------------------------

@app.get("/fhir/metadata")
def fhir_metadata():
    """CapabilityStatement : ce que ce serveur sait faire."""
    def rest_resource(rtype, interactions, operations=None):
        entry: dict[str, Any] = {
            "type": rtype,
            "interaction": [{"code": i} for i in interactions],
        }
        if operations:
            entry["operation"] = operations
        return entry

    return _fhir_response({
        "resourceType": "CapabilityStatement",
        "status": "active",
        "date": fhir._now(),
        "publisher": "AlertePGx",
        "kind": "instance",
        "software": {"name": "AlertePGx", "version": __version__},
        "fhirVersion": fhir.FHIR_VERSION,
        "format": ["json"],
        "rest": [{
            "mode": "server",
            "resource": [
                rest_resource("Patient", ["read"], [
                    {"name": "everything",
                     "definition": "http://hl7.org/fhir/OperationDefinition/Patient-everything"}
                ]),
                rest_resource("Observation", ["read", "search-type"]),
                rest_resource("MedicationStatement", ["search-type"]),
                rest_resource("DetectedIssue", ["create"]),
            ],
            "operation": [{"name": "pgx-evaluate",
                           "definition": "https://alertepgx.tn/OperationDefinition/pgx-evaluate"}],
        }],
    })


@app.get("/fhir/Patient/<pid>")
def fhir_patient(pid: str):
    dossier = ehr.get_patient(pid)
    if dossier is None:
        return _fhir_response(
            fhir.operation_outcome("error", "not-found", f"Patient/{pid} introuvable."), 404)
    return _fhir_response(fhir.patient_resource(dossier))


@app.get("/fhir/Patient/<pid>/$everything")
def fhir_patient_everything(pid: str):
    dossier = ehr.get_patient(pid)
    if dossier is None:
        return _fhir_response(
            fhir.operation_outcome("error", "not-found", f"Patient/{pid} introuvable."), 404)
    result = evaluate(dossier.allele1, dossier.allele2, "codeine")
    return _fhir_response(fhir.patient_everything(dossier, result, _base_url()))


@app.get("/fhir/Observation")
def fhir_observations():
    pid = (request.args.get("patient") or request.args.get("subject") or "").split("/")[-1]
    dossier = ehr.get_patient(pid)
    if dossier is None:
        return _fhir_response(
            fhir.operation_outcome("error", "not-found",
                                   "Paramètre « patient » requis et connu."), 404)
    result = evaluate(dossier.allele1, dossier.allele2, "codeine")
    resources = [
        fhir.genotype_observation(dossier),
        fhir.phenotype_observation(dossier, result),
        *fhir.vital_sign_observations(dossier),
    ]
    return _fhir_response(fhir.bundle(resources, "searchset", _base_url()))


@app.post("/fhir/$pgx-evaluate")
def fhir_pgx_evaluate():
    """Opération métier : prescription envisagée → Bundle (MedicationRequest + DetectedIssue)."""
    body = _json_body()
    pid = str(body.get("patient", body.get("pid", ""))).split("/")[-1]
    drug = str(body.get("medication", body.get("drug", ""))).strip()
    dossier = ehr.get_patient(pid)
    if dossier is None:
        return _fhir_response(
            fhir.operation_outcome("error", "not-found", f"Patient/{pid} introuvable."), 404)
    if not drug:
        return _fhir_response(
            fhir.operation_outcome("error", "required", "« medication » est obligatoire."), 400)

    result = evaluate(
        dossier.allele1, dossier.allele2, drug,
        spo2=_number(body.get("spo2", ehr.valeur(dossier, "spo2"))),
        egfr=_number(body.get("dfg", ehr.valeur(dossier, "dfg"))),
        comed=_as_list(body.get("comed")) or list(dossier.comed),
    )
    practitioner = body.get("practitioner")
    entry_id = audit.log_alert(
        patient_id=dossier.id, drug=drug, level=result.level,
        rule_codes=[a["code"] for a in result.alerts], practitioner=practitioner,
    )
    issue = fhir.detected_issue(dossier, drug, result, practitioner)
    issue["meta"] = {"tag": [{"system": "https://alertepgx.tn/journal", "code": str(entry_id)}]}
    return _fhir_response(fhir.bundle(
        [fhir.medication_request(dossier, drug),
         fhir.phenotype_observation(dossier, result),
         issue],
        "collection", _base_url(),
    ))


# --------------------------------------------------------------------------
# CDS Hooks 2.0 — l'alerte au moment de la prescription, dans le DMI
# --------------------------------------------------------------------------

_CDS_INDICATOR = {"rouge": "critical", "orange": "warning", "jaune": "warning",
                  "vert": "info", "nc": "info"}


@app.get("/cds-services")
def cds_discovery():
    return jsonify({"services": [{
        "hook": "medication-prescribe",
        "id": "alertepgx-opioid-prescribe",
        "title": "AlertePGx — opioïdes et CYP2D6",
        "description": ("Alerte pharmacogénétique CPIC lors de la prescription "
                        "d'un opioïde en périopératoire."),
        "prefetch": {"patient": "Patient/{{context.patientId}}"},
    }]})


@app.post("/cds-services/alertepgx-opioid-prescribe")
def cds_opioid_prescribe():
    body = _json_body()
    context = body.get("context") if isinstance(body.get("context"), dict) else {}
    pid = str(context.get("patientId", "")).split("/")[-1]
    dossier = ehr.get_patient(pid)
    if dossier is None:
        return jsonify({"cards": []})

    drug = str(context.get("medication", context.get("drug", ""))).strip().lower()
    if drug not in OPIOIDS:
        return jsonify({"cards": []})

    result = evaluate(
        dossier.allele1, dossier.allele2, drug,
        spo2=_number(ehr.valeur(dossier, "spo2")),
        egfr=_number(ehr.valeur(dossier, "dfg")),
        comed=list(dossier.comed),
    )
    cards = [{
        "uuid": f"{dossier.id}-{drug}-{a['code']}",
        "summary": a["title"][:140],
        "detail": a["message"],
        "indicator": _CDS_INDICATOR[a["level"]],
        "source": {"label": a["source"], "url": "https://cpicpgx.org/guidelines/"},
    } for a in result.alerts]
    return jsonify({"cards": cards})


# --------------------------------------------------------------------------

@app.errorhandler(404)
def not_found(_):
    return jsonify({"error": "Route inconnue."}), 404


if __name__ == "__main__":
    app.run(
        host=os.environ.get("ALERTEPGX_HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "5000")),
        debug=os.environ.get("ALERTEPGX_DEBUG") == "1",
    )
