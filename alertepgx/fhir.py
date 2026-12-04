"""Couche d'interopérabilité HL7 FHIR R4.

Contrat du connecteur (cf. schéma d'architecture) :
  lecture  : Patient · Observation (génétique + constantes) · MedicationRequest
  écriture : DetectedIssue (l'alerte)

Le même contrat vaut en phase 1 (DMI de démonstration) et en phase 2
(DMI réel) : seuls l'URL et l'authentification changent. Un adaptateur
par DMI se branche ici.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from .ehr import DossierPatient, valeur
from .pgx import Evaluation
from .terminology import (
    CS_ALERT_LEVEL,
    CS_PHENOTYPE,
    CS_RULE,
    CYP2D6_HGNC,
    HGNC,
    LNC_BP_DIASTOLIC,
    LNC_BP_PANEL,
    LNC_BP_SYSTOLIC,
    LNC_GENE_STUDIED,
    LNC_GENOTYPE,
    LNC_METABOLIZER,
    LNC_SPO2,
    LNC_SPO2_ARTERIEL,
    LOINC,
    NS_PATIENT,
    OBS_CATEGORY,
    UCUM,
    V2_0203,
    loinc_concept,
    medication_concept,
)

FHIR_VERSION = "4.0.1"

# DetectedIssue.severity est lié à la ValueSet FHIR detectedissue-severity.
_SEVERITY = {"rouge": "high", "orange": "moderate", "jaune": "low", "vert": "low", "nc": "low"}


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _category(code: str, display: str) -> list[dict[str, Any]]:
    return [{"coding": [{"system": OBS_CATEGORY, "code": code, "display": display}]}]


def patient_resource(d: DossierPatient) -> dict[str, Any]:
    """FHIR Patient. En phase 2, `identifier` portera l'INS tunisien."""
    return {
        "resourceType": "Patient",
        "id": d.id,
        "meta": {"lastUpdated": _now()},
        "identifier": [{
            "use": "usual",
            "type": {"coding": [{"system": V2_0203, "code": "MR",
                                 "display": "Medical record number"}]},
            "system": NS_PATIENT,
            "value": d.id,
        }],
        "active": True,
        "name": [{"use": "official", "family": d.nom, "given": [d.prenom]}],
        "gender": d.sexe,
        "birthDate": d.naissance,
    }


def _observation(obs_id: str, patient_id: str, code: dict, **kwargs) -> dict[str, Any]:
    obs: dict[str, Any] = {
        "resourceType": "Observation",
        "id": obs_id,
        "status": "final",
        "code": code,
        "subject": {"reference": f"Patient/{patient_id}"},
        "effectiveDateTime": _now(),
    }
    obs.update(kwargs)
    return obs


def genotype_observation(d: DossierPatient) -> dict[str, Any]:
    """Observation du génotype CYP2D6 (profil Genotype, Genomics Reporting IG)."""
    obs = _observation(
        f"{d.id}-cyp2d6-genotype",
        d.id,
        loinc_concept(LNC_GENOTYPE, "Génotype CYP2D6"),
        category=_category("laboratory", "Laboratory"),
        valueCodeableConcept={"text": f"CYP2D6 {d.allele1}/{d.allele2}"},
        component=[{
            "code": loinc_concept(LNC_GENE_STUDIED, "Gène étudié"),
            "valueCodeableConcept": {
                "coding": [{"system": HGNC, "code": CYP2D6_HGNC, "display": "CYP2D6"}]
            },
        }],
    )
    obs["effectiveDateTime"] = d.date_genotypage
    obs["performer"] = [{"display": d.laboratoire}]
    return obs


def phenotype_observation(d: DossierPatient, ev: Evaluation) -> dict[str, Any]:
    """Observation du phénotype métaboliseur (LOINC 53040-2)."""
    if ev.phenotype is None:
        value = {"text": "Phénotype indéterminé (données non concluantes)"}
        status = "preliminary"
    else:
        value = {
            "coding": [{"system": CS_PHENOTYPE, "code": ev.phenotype,
                        "display": _PHENOTYPE_FR[ev.phenotype]}],
            "text": _PHENOTYPE_FR[ev.phenotype],
        }
        status = "final"
    obs = _observation(
        f"{d.id}-cyp2d6-phenotype",
        d.id,
        loinc_concept(LNC_METABOLIZER, "Phénotype métaboliseur CYP2D6"),
        category=_category("laboratory", "Laboratory"),
        valueCodeableConcept=value,
        derivedFrom=[{"reference": f"Observation/{d.id}-cyp2d6-genotype"}],
    )
    obs["status"] = status
    if ev.activity_score is not None:
        obs["component"] = [{
            "code": {"text": "Activity score CYP2D6"},
            "valueQuantity": {"value": ev.activity_score, "system": UCUM, "code": "1"},
        }]
    obs["note"] = [{"text": "Traduction selon le consensus CPIC/DPWG (2020)."}]
    return obs


_PHENOTYPE_FR = {
    "UM": "Métaboliseur ultra-rapide",
    "NM": "Métaboliseur normal",
    "IM": "Métaboliseur intermédiaire",
    "PM": "Métaboliseur lent",
}


# Codes relevant de la catégorie « vital-signs » au sens de FHIR : la
# catégorie dépend de la nature de la mesure, pas de l'appareil qui la produit.
# (Le poids et la fréquence respiratoire sont des signes vitaux même saisis
# au dossier ; le DFG reste une donnée de laboratoire même affiché au bloc.)
_LOINC_VITAUX = frozenset({
    "2708-6", "59408-5",   # SpO2
    "8867-4",              # fréquence cardiaque
    "9279-1",              # fréquence respiratoire
    "8310-5",              # température
    "85354-9", "8480-6", "8462-4",   # pression artérielle
    "29463-7",             # poids
    "19889-5",             # EtCO2
})


def _quantite(m) -> dict[str, Any]:
    return {
        "value": m.valeur,
        "unit": m.unite,
        "system": UCUM,
        "code": _UCUM_CODE.get(m.unite or "", m.unite or "1"),
    }


def vital_sign_observations(d: DossierPatient) -> list[dict[str, Any]]:
    """Constantes et biologie, en Observation FHIR codées LOINC.

    Conforme aux profils FHIR R4 des signes vitaux :
      - la SpO2 porte le code 2708-6 exigé par le profil « oxygensat »,
        complété par 59408-5 qui précise la méthode (oxymétrie de pouls) ;
      - la pression artérielle est **une** Observation panel 85354-9 portant
        systolique et diastolique en composants, et non deux Observations
        séparées, comme l'impose le profil « bp » ;
      - la catégorie découle du code LOINC, pas de la source de la mesure.
    """
    out: list[dict[str, Any]] = []
    par_cle = {m.cle: m for m in d.mesures}

    for m in d.mesures:
        if m.loinc is None or m.cle in ("pas", "pad"):
            continue  # la pression est regroupée en panel plus bas

        if m.cle == "spo2":
            code = {
                "coding": [
                    {"system": LOINC, "code": LNC_SPO2_ARTERIEL[0],
                     "display": LNC_SPO2_ARTERIEL[1]},
                    {"system": LOINC, "code": LNC_SPO2[0], "display": LNC_SPO2[1]},
                ],
                "text": m.libelle,
            }
        else:
            code = loinc_concept(m.loinc, m.libelle)

        vital = m.loinc[0] in _LOINC_VITAUX
        obs = _observation(
            f"{d.id}-{m.cle}", d.id, code,
            category=_category(*(("vital-signs", "Vital Signs") if vital
                                 else ("laboratory", "Laboratory"))),
            valueQuantity=_quantite(m),
        )
        if m.horodatage:
            obs["effectiveDateTime"] = m.horodatage
        if m.source == "moniteur":
            obs["device"] = {"display": "Moniteur de bloc opératoire"}
        if m.commentaire:
            obs["note"] = [{"text": m.commentaire}]
        out.append(obs)

    pas, pad = par_cle.get("pas"), par_cle.get("pad")
    if pas and pad:
        out.append(_pression_arterielle(d, pas, pad))
    return out


def _pression_arterielle(d: DossierPatient, pas, pad) -> dict[str, Any]:
    """Panel de pression artérielle (profil FHIR « bp »)."""
    obs = _observation(
        f"{d.id}-pa", d.id,
        loinc_concept(LNC_BP_PANEL, "Pression artérielle"),
        category=_category("vital-signs", "Vital Signs"),
        component=[
            {"code": loinc_concept(LNC_BP_SYSTOLIC, "Pression systolique"),
             "valueQuantity": _quantite(pas)},
            {"code": loinc_concept(LNC_BP_DIASTOLIC, "Pression diastolique"),
             "valueQuantity": _quantite(pad)},
        ],
    )
    if pas.horodatage:
        obs["effectiveDateTime"] = pas.horodatage
    if pas.source == "moniteur":
        obs["device"] = {"display": "Moniteur de bloc opératoire"}
    return obs


_UCUM_CODE = {
    "%": "%",
    "mL/min/1,73 m²": "mL/min/{1.73_m2}",
    "/min": "/min",
    "mmHg": "mm[Hg]",
    "°C": "Cel",
    "kg": "kg",
}


def medication_statements(d: DossierPatient) -> list[dict[str, Any]]:
    """Traitements en cours (MedicationStatement, codés RxNorm)."""
    return [
        {
            "resourceType": "MedicationStatement",
            "id": f"{d.id}-med-{i}",
            "status": "active",
            "medicationCodeableConcept": medication_concept(name),
            "subject": {"reference": f"Patient/{d.id}"},
            "dateAsserted": _now(),
        }
        for i, name in enumerate(d.comed)
    ]


def medication_request(d: DossierPatient, drug: str) -> dict[str, Any]:
    """La prescription envisagée par l'anesthésiste (intent « proposal »)."""
    return {
        "resourceType": "MedicationRequest",
        "id": f"{d.id}-mr-{drug.lower()}",
        "status": "draft",
        "intent": "proposal",
        "medicationCodeableConcept": medication_concept(drug),
        "subject": {"reference": f"Patient/{d.id}"},
        "authoredOn": _now(),
    }


def detected_issue(d: DossierPatient, drug: str, ev: Evaluation,
                   practitioner: str | None = None) -> dict[str, Any]:
    """L'alerte, écrite dans le DMI sous forme de DetectedIssue FHIR.

    Une seule ressource porte le niveau global ; chaque règle déclenchée
    devient une `evidence` tracée par son code.
    """
    issue: dict[str, Any] = {
        "resourceType": "DetectedIssue",
        "id": f"{d.id}-pgx-{drug.lower()}",
        "status": "final" if ev.level != "nc" else "preliminary",
        "code": {
            "coding": [{"system": CS_ALERT_LEVEL, "code": ev.level,
                        "display": _LEVEL_FR[ev.level]}],
            "text": f"AlertePGx — niveau {_LEVEL_FR[ev.level]}",
        },
        "severity": _SEVERITY[ev.level],
        "patient": {"reference": f"Patient/{d.id}"},
        "identifiedDateTime": _now(),
        "author": {"display": practitioner or "AlertePGx (système d'aide à la décision)"},
        "implicated": [{"reference": f"MedicationRequest/{d.id}-mr-{drug.lower()}",
                        "display": drug}],
        "detail": " | ".join(a["message"] for a in ev.alerts) or "Aucune règle déclenchée.",
        "evidence": [
            {
                "code": [{
                    "coding": [{"system": CS_RULE, "code": a["code"], "display": a["title"]}],
                    "text": a["title"],
                }],
                "detail": [{"display": a["source"]}],
            }
            for a in ev.alerts
        ],
    }
    if ev.alerts:
        issue["mitigation"] = [{
            "action": {"text": ev.alerts[0]["message"]},
            "date": _now(),
        }]
    return issue


_LEVEL_FR = {
    "rouge": "Contre-indiqué",
    "orange": "Précaution forte",
    "jaune": "Vigilance",
    "vert": "Pas d'alerte",
    "nc": "Non concluant",
}


def bundle(resources: list[dict[str, Any]], bundle_type: str = "collection",
           base: str = "") -> dict[str, Any]:
    """Enveloppe un jeu de ressources dans un Bundle FHIR R4."""
    return {
        "resourceType": "Bundle",
        "type": bundle_type,
        "timestamp": _now(),
        "total": len(resources),
        "entry": [
            {"fullUrl": f"{base}/{r['resourceType']}/{r['id']}", "resource": r}
            for r in resources
        ],
    }


def patient_everything(d: DossierPatient, ev: Evaluation | None = None,
                       base: str = "") -> dict[str, Any]:
    """Tout le dossier pertinent pour l'anesthésie, en un Bundle (`$everything`)."""
    resources: list[dict[str, Any]] = [patient_resource(d), genotype_observation(d)]
    if ev is not None:
        resources.append(phenotype_observation(d, ev))
    resources.extend(vital_sign_observations(d))
    resources.extend(medication_statements(d))
    return bundle(resources, "searchset", base)


def operation_outcome(severity: str, code: str, diagnostics: str) -> dict[str, Any]:
    """Erreur au format FHIR OperationOutcome."""
    return {
        "resourceType": "OperationOutcome",
        "issue": [{"severity": severity, "code": code, "diagnostics": diagnostics}],
    }
