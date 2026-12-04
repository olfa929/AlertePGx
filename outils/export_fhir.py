"""Exporte les ressources FHIR produites par AlertePGx, une par fichier.

Les fichiers obtenus sont directement televersables dans un validateur
externe (Matchbox, validator.fhir.org, EVSClient pour les formats qu'il
accepte).

    python outils/export_fhir.py [dossier_de_sortie]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from alertepgx import ehr, fhir  # noqa: E402
from alertepgx.pgx import evaluate  # noqa: E402

BASE = "https://alertepgx.tn/fhir"


def ressources() -> dict[str, dict]:
    """Un jeu representatif : chaque type de ressource au moins une fois."""
    patient = ehr.get_patient("P-0412")
    pm = ehr.get_patient("PAT-003")          # metaboliseur lent, DFG bas
    ev = evaluate(patient.allele1, patient.allele2, "codeine",
                  spo2=ehr.valeur(patient, "spo2"),
                  egfr=ehr.valeur(patient, "dfg"),
                  comed=list(patient.comed))
    ev_pm = evaluate(pm.allele1, pm.allele2, "codeine",
                     spo2=ehr.valeur(pm, "spo2"), egfr=ehr.valeur(pm, "dfg"))

    sortie = {
        "Patient": fhir.patient_resource(patient),
        "Observation-genotype": fhir.genotype_observation(patient),
        "Observation-phenotype": fhir.phenotype_observation(patient, ev),
        "MedicationRequest": fhir.medication_request(patient, "codeine"),
        "DetectedIssue": fhir.detected_issue(patient, "codeine", ev),
        "DetectedIssue-PM": fhir.detected_issue(pm, "codeine", ev_pm),
        "Bundle-everything": fhir.patient_everything(patient, ev, BASE),
        "OperationOutcome": fhir.operation_outcome(
            "error", "not-found", "Patient/INCONNU introuvable."),
    }
    for i, obs in enumerate(fhir.vital_sign_observations(patient)):
        sortie[f"Observation-{obs['id'].split('-')[-1]}"] = obs
    for i, ms in enumerate(fhir.medication_statements(patient)):
        sortie[f"MedicationStatement-{i}"] = ms
    return sortie


def main() -> int:
    dossier = Path(sys.argv[1] if len(sys.argv) > 1 else "out/fhir")
    dossier.mkdir(parents=True, exist_ok=True)

    total = 0
    for nom, res in ressources().items():
        chemin = dossier / f"{nom}.json"
        chemin.write_text(json.dumps(res, ensure_ascii=False, indent=2),
                          encoding="utf-8")
        taille = chemin.stat().st_size
        print(f"  {res['resourceType']:<18} {nom + '.json':<34} {taille:>6} o")
        total += 1

    print(f"\n{total} ressources ecrites dans {dossier.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
