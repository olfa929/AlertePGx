"""Valide les ressources exportees contre un serveur FHIR $validate.

Par defaut : Matchbox (instance publique ahdis), le moteur que le banc
de test IHE Gazelle appelle pour valider les ressources HL7 FHIR.

    python outils/valider_fhir.py [dossier] [--serveur URL]

Code de sortie : 0 si aucune ressource n'a d'erreur fatale ou d'erreur.
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

SERVEUR = "https://test.ahdis.ch/matchbox/fhir"
GRAVITES = ("fatal", "error", "warning", "information")


def valider(serveur: str, resource: dict) -> dict | None:
    """POST {serveur}/{Type}/$validate ; renvoie l'OperationOutcome."""
    url = f"{serveur}/{resource['resourceType']}/$validate"
    corps = json.dumps(resource, ensure_ascii=False).encode("utf-8")
    requete = urllib.request.Request(
        url, data=corps, method="POST",
        headers={"Content-Type": "application/fhir+json",
                 "Accept": "application/fhir+json"},
    )
    try:
        with urllib.request.urlopen(requete, timeout=90) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        # Le serveur renvoie souvent 400 AVEC un OperationOutcome exploitable.
        charge = e.read()
        try:
            return json.loads(charge)
        except ValueError:
            print(f"    HTTP {e.code} : {charge[:200]!r}")
            return None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        print(f"    reseau : {e}")
        return None


def compter(outcome: dict) -> dict[str, int]:
    compte = dict.fromkeys(GRAVITES, 0)
    for issue in outcome.get("issue", []):
        g = issue.get("severity", "information")
        compte[g] = compte.get(g, 0) + 1
    return compte


def main() -> int:
    args = sys.argv[1:]
    serveur = SERVEUR
    if "--serveur" in args:
        i = args.index("--serveur")
        serveur = args[i + 1]
        del args[i:i + 2]
    dossier = Path(args[0] if args else "out/fhir")

    fichiers = sorted(dossier.glob("*.json"))
    if not fichiers:
        print(f"aucun fichier dans {dossier}")
        return 2

    print(f"Validateur : {serveur}")
    print(f"{len(fichiers)} ressources\n")
    print(f"{'fichier':<34}{'type':<20}{'fatal':>6}{'err':>6}{'warn':>6}{'info':>6}")
    print("-" * 78)

    total = dict.fromkeys(GRAVITES, 0)
    details: list[tuple[str, list[str]]] = []

    for f in fichiers:
        resource = json.loads(f.read_text(encoding="utf-8"))
        outcome = valider(serveur, resource)
        if outcome is None:
            print(f"{f.name:<34}{resource['resourceType']:<20}{'—':>6}")
            continue
        c = compter(outcome)
        for g in GRAVITES:
            total[g] += c[g]
        print(f"{f.name:<34}{resource['resourceType']:<20}"
              f"{c['fatal']:>6}{c['error']:>6}{c['warning']:>6}{c['information']:>6}")

        graves = [
            f"[{i.get('severity')}] {(i.get('details') or {}).get('text') or i.get('diagnostics')}"
            for i in outcome.get("issue", [])
            if i.get("severity") in ("fatal", "error")
        ]
        if graves:
            details.append((f.name, graves))

    print("-" * 78)
    print(f"{'TOTAL':<54}{total['fatal']:>6}{total['error']:>6}"
          f"{total['warning']:>6}{total['information']:>6}")

    if details:
        print("\nErreurs a corriger :")
        for nom, graves in details:
            print(f"\n  {nom}")
            for g in graves[:8]:
                print(f"    - {g}")
    else:
        print("\nAucune erreur bloquante.")

    return 0 if (total["fatal"] + total["error"]) == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
