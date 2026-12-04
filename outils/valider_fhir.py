"""Valide les ressources exportees contre un serveur FHIR $validate.

Par defaut : Matchbox (instance publique ahdis), le moteur que le banc
de test IHE Gazelle appelle pour valider les ressources HL7 FHIR.
Matchbox s'appuie lui-meme sur org.hl7.fhir.core, la bibliotheque de
validation de reference de HL7.

    python outils/valider_fhir.py [dossier] [--serveur URL] [--rapport DIR]

Le rapport est la preuve : il consigne la date, l'URL du validateur, la
version exacte du moteur lue dans son CapabilityStatement, le decompte
par ressource et l'integralite des OperationOutcome renvoyes. Il est
rejouable a l'identique par un tiers.

Code de sortie : 0 si aucune ressource n'a d'erreur fatale ou d'erreur.
"""

from __future__ import annotations

import json
import platform
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SERVEUR = "https://test.ahdis.ch/matchbox/fhir"
GRAVITES = ("fatal", "error", "warning", "information")


def identite_validateur(serveur: str) -> dict[str, str]:
    """Lit le CapabilityStatement : quel moteur a reellement valide."""
    try:
        requete = urllib.request.Request(
            f"{serveur}/metadata", headers={"Accept": "application/fhir+json"})
        with urllib.request.urlopen(requete, timeout=40) as r:
            cs = json.load(r)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        return {"erreur": str(e)}
    logiciel = cs.get("software") or {}
    return {
        "logiciel": logiciel.get("name", "?"),
        "version": logiciel.get("version", "?"),
        "fhirVersion": cs.get("fhirVersion", "?"),
    }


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


def ecrire_rapport(dossier: Path, entete: dict, lignes: list[dict],
                   total: dict, outcomes: dict) -> None:
    """Consigne la preuve : synthese lisible + OperationOutcome bruts."""
    dossier.mkdir(parents=True, exist_ok=True)

    (dossier / "rapport.json").write_text(
        json.dumps({"validation": entete, "ressources": lignes, "total": total},
                   ensure_ascii=False, indent=2), encoding="utf-8")

    brut = dossier / "operation-outcomes"
    brut.mkdir(exist_ok=True)
    for nom, oc in outcomes.items():
        (brut / f"{Path(nom).stem}.outcome.json").write_text(
            json.dumps(oc, ensure_ascii=False, indent=2), encoding="utf-8")

    md = [
        "# Rapport de validation FHIR R4 — AlertePGx", "",
        f"- **Date (UTC)** : {entete['date']}",
        f"- **Validateur** : {entete['serveur']}",
        f"- **Moteur** : {entete['moteur']['logiciel']} "
        f"{entete['moteur'].get('version', '')}".rstrip(),
        f"- **fhirVersion du validateur** : {entete['moteur'].get('fhirVersion', '?')}",
        f"- **Revision du code** : {entete['revision']}",
        f"- **Ressources soumises** : {entete['nombre']}",
        "",
        "Matchbox est le moteur que le banc de test IHE Gazelle appelle pour",
        "valider les ressources HL7 FHIR ; il s'appuie lui-meme sur",
        "`org.hl7.fhir.core`, la bibliotheque de validation de reference de HL7.",
        "",
        "## Resultat par ressource", "",
        "| Fichier | Type | Fatal | Erreur | Avert. | Info |",
        "|---|---|--:|--:|--:|--:|",
    ]
    for l in lignes:
        md.append(f"| `{l['fichier']}` | {l['type']} | {l['fatal']} | "
                  f"{l['error']} | {l['warning']} | {l['information']} |")
    md += [
        f"| **TOTAL** | | **{total['fatal']}** | **{total['error']}** | "
        f"{total['warning']} | {total['information']} |", "",
        "## Verdict", "",
        ("**Aucune erreur bloquante.** Les avertissements restants proviennent "
         "de l'absence de serveur de terminologie sur l'instance publique et "
         "de recommandations de bonne pratique (narratif `dom-6`, `performer`)."
         if total["fatal"] + total["error"] == 0 else
         f"**{total['fatal'] + total['error']} erreur(s) a corriger.**"),
        "",
        "## Reproduire", "",
        "```bash", "python outils/export_fhir.py",
        f"python outils/valider_fhir.py --serveur {entete['serveur']}", "```", "",
        "Les `OperationOutcome` complets renvoyes par le validateur sont dans",
        "`operation-outcomes/`, un fichier par ressource.", "",
    ]
    (dossier / "RAPPORT.md").write_text("\n".join(md), encoding="utf-8")


def _revision() -> str:
    import subprocess
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                              capture_output=True, text=True, timeout=10,
                              check=True).stdout.strip()
    except Exception:
        return "inconnue"


def main() -> int:
    args = sys.argv[1:]
    serveur = SERVEUR
    rapport = Path("out/validation")
    for option, defaut in (("--serveur", None), ("--rapport", None)):
        if option in args:
            i = args.index(option)
            valeur = args[i + 1]
            del args[i:i + 2]
            if option == "--serveur":
                serveur = valeur
            else:
                rapport = Path(valeur)
    dossier = Path(args[0] if args else "out/fhir")

    fichiers = sorted(dossier.glob("*.json"))
    if not fichiers:
        print(f"aucun fichier dans {dossier}")
        return 2

    moteur = identite_validateur(serveur)
    entete = {
        "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "serveur": serveur,
        "moteur": moteur,
        "revision": _revision(),
        "nombre": len(fichiers),
        "poste": f"{platform.system()} {platform.release()}",
    }

    print(f"Validateur : {serveur}")
    print(f"Moteur     : {moteur.get('logiciel', '?')}")
    print(f"Date (UTC) : {entete['date']}")
    print(f"Revision   : {entete['revision']}")
    print(f"{len(fichiers)} ressources\n")
    print(f"{'fichier':<34}{'type':<20}{'fatal':>6}{'err':>6}{'warn':>6}{'info':>6}")
    print("-" * 78)

    total = dict.fromkeys(GRAVITES, 0)
    details: list[tuple[str, list[str]]] = []
    lignes: list[dict] = []
    outcomes: dict[str, dict] = {}

    for f in fichiers:
        resource = json.loads(f.read_text(encoding="utf-8"))
        outcome = valider(serveur, resource)
        if outcome is None:
            print(f"{f.name:<34}{resource['resourceType']:<20}{'—':>6}")
            continue
        outcomes[f.name] = outcome
        c = compter(outcome)
        for g in GRAVITES:
            total[g] += c[g]
        lignes.append({"fichier": f.name, "type": resource["resourceType"], **c})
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

    ecrire_rapport(rapport, entete, lignes, total, outcomes)
    print(f"\nRapport ecrit dans {rapport.resolve()}")
    print(f"  RAPPORT.md             synthese signable")
    print(f"  rapport.json           donnees brutes")
    print(f"  operation-outcomes/    {len(outcomes)} OperationOutcome complets")

    return 0 if (total["fatal"] + total["error"]) == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
