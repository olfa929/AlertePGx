"""Exporte un ORU^R01 par patient, pret a soumettre a un validateur HL7 v2.

    python outils/export_hl7v2.py [dossier_de_sortie]

Les fichiers sont ecrits en terminaisons CR strictes et en UTF-8 sans BOM :
un validateur HL7 rejette CRLF a la place de CR, et un BOM fait echouer la
lecture du segment MSH.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from alertepgx import ehr, hl7v2  # noqa: E402


def main() -> int:
    dossier = Path(sys.argv[1] if len(sys.argv) > 1 else "out/hl7v2")
    dossier.mkdir(parents=True, exist_ok=True)

    print(f"{'fichier':<30}{'patient':<22}{'genotype':<14}{'octets':>7}")
    print("-" * 74)

    for pid in ehr.all_patient_ids():
        patient = ehr.get_patient(pid)
        message = hl7v2.construire_oru(patient)

        # newline="" : aucune traduction de fin de ligne par Python.
        chemin = dossier / f"ORU_R01_{pid}.hl7"
        with open(chemin, "w", encoding="utf-8", newline="") as f:
            f.write(message)

        octets = chemin.stat().st_size
        print(f"{chemin.name:<30}{patient.nom_complet:<22}"
              f"{patient.allele1 + '/' + patient.allele2:<14}{octets:>7}")

        # Verification immediate : le message doit se relire sans perte.
        relu = hl7v2.analyser_oru(chemin.read_text(encoding="utf-8"))
        if (relu.allele1, relu.allele2) != (patient.allele1, patient.allele2):
            print(f"  ECHEC de l'aller-retour pour {pid}")
            return 1
        brut = chemin.read_bytes()
        if b"\r\n" in brut or brut.startswith(b"\xef\xbb\xbf"):
            print(f"  {chemin.name} : CRLF ou BOM detecte")
            return 1

    print("-" * 74)
    print(f"Messages ecrits dans {dossier.resolve()}")
    print("Terminaisons CR strictes, UTF-8 sans BOM, aller-retour verifie.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
