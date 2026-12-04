# AlertePGx — backend

Aide à la décision pharmacogénomique au moment de la prescription, en anesthésie.
Gène **CYP2D6**, opioïdes du périmètre périopératoire.

> **Démonstrateur éducatif — ne constitue pas un avis médical.**
> Données patients entièrement synthétiques.

---

## Démarrer

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements.txt
python app.py                   # http://127.0.0.1:5000
pytest -q                       # 74 tests
```

## Architecture

```
app.py                  routes Flask : /api, /fhir, /cds-services
alertepgx/
  pgx.py                moteur de règles — fonctions pures, sans E/S
  ehr.py                DMI de démonstration + pertinence anesthésique
  fhir.py               connecteur HL7 FHIR R4
  terminology.py        LOINC · RxNorm · HGNC · HL7 Terminology
  audit.py              journal des alertes (sans donnée de santé)
tests/                  test_pgx.py (moteur) · test_api.py (routes)
```

Le moteur est **séparé des données patients** et de la couche transport :
la table de règles peut être mise à jour indépendamment, et `/api/rules`
l'expose telle quelle pour qu'elle reste auditable par un pharmacologue.

## Moteur de règles

Génotype → activity score → phénotype, selon le consensus **CPIC/DPWG 2020** :

| Activity score | Phénotype |
|---|---|
| > 2,25 | UM — ultra-rapide |
| 1,25 – 2,25 | NM — normal |
| 0,25 – 1,0 | IM — intermédiaire |
| 0 | PM — lent |

Un allèle absent de la table (VUS) rend le phénotype **indéterminé** :
le moteur renvoie « non concluant », **jamais une alerte approximative**.

| Code | Niveau | Déclenchement |
|---|---|---|
| `PGX-UM` | rouge | UM + prodrogue (codéine, tramadol) |
| `PGX-PM` | orange | PM + prodrogue |
| `PGX-IM` | jaune | IM + prodrogue |
| `PGX-NM` | vert | NM + prodrogue |
| `PGX-NC` | nc | phénotype indéterminé + prodrogue |
| `BIO-SPO2` | rouge | SpO2 < 92 % + tout opioïde |
| `BIO-EGFR` | orange | DFG < 30 + codéine / tramadol / morphine |
| `DDI-2D6` | orange | inhibiteur puissant du CYP2D6 + prodrogue + NM ou IM |

Le niveau global est celui de l'alerte la plus grave.
Morphine et oxycodone ne sont pas des prodrogues du CYP2D6 : aucune règle
génétique ne s'y applique, seulement les règles cliniques.

## Routes

### Contrat historique (frontend Lovable)

Les noms de champs sont figés : le frontend en dépend.

| Méthode | Route | Rôle |
|---|---|---|
| GET | `/api/patient/<id>` | `{id, name, age, allele1, allele2, comed, spo2, dfg}` |
| POST | `/api/evaluate` | `{phenotype, activity_score, level, alerts}` |
| POST | `/api/save_result` | trace l'évaluation → `{saved, entry_id}` |
| POST | `/api/decision` | alerte `acceptee` ou `outrepassee` |
| GET | `/api/dossier/<id>` | dossier annoté par pertinence anesthésique |
| GET | `/api/rules` · `/api/drugs` · `/api/audit/stats` | |

### HL7 FHIR R4 (4.0.1)

| Méthode | Route |
|---|---|
| GET | `/fhir/metadata` — CapabilityStatement |
| GET | `/fhir/Patient/<id>` |
| GET | `/fhir/Patient/<id>/$everything` — Bundle du dossier |
| GET | `/fhir/Observation?patient=<id>` |
| POST | `/fhir/$pgx-evaluate` — Bundle : MedicationRequest + Observation + **DetectedIssue** |

Contrat du connecteur : lecture `Patient` · `Observation` · `MedicationRequest`,
écriture `DetectedIssue`. Le même contrat vaut en phase 1 (DMI de démonstration)
et en phase 2 (DMI réel) : seuls l'URL et l'authentification changent.

### CDS Hooks 2.0

`GET /cds-services` · `POST /cds-services/alertepgx-opioid-prescribe`

Permet au DMI de déclencher l'alerte **au moment de la prescription**,
sans que le médecin ait à ouvrir une application séparée.
Niveaux traduits en indicateurs CDS Hooks : rouge → `critical`,
orange/jaune → `warning`, vert/nc → `info`.

## Terminologies

| Concept | Système | Code |
|---|---|---|
| Phénotype métaboliseur | LOINC | 53040-2 |
| Gène étudié | LOINC | 48018-6 |
| SpO2 (oxymétrie) | LOINC | 59408-5 |
| DFG estimé | LOINC | 33914-3 |
| CYP2D6 | HGNC | HGNC:2625 |
| Codéine / tramadol / morphine / oxycodone | RxNorm | 2670 / 10689 / 7052 / 7804 |
| Unités | UCUM | `%`, `mL/min/{1.73_m2}`, `mm[Hg]`, `Cel` |

Les concepts sans binding international stable (niveau d'alerte, code de règle,
phénotype CYP2D6) utilisent des CodeSystem locaux `https://alertepgx.tn/...`.

> Les codes doivent être revalidés contre les versions courantes de LOINC et
> RxNorm avant tout usage clinique. `LNC_GENOTYPE` (84413-4) est marqué
> PROVISOIRE : le binding du HL7 Genomics Reporting IG doit être confirmé.

## Patients de démonstration

| ID | Génotype | Phénotype | Particularité |
|---|---|---|---|
| `P-0412` | *1/*4 | IM | paroxétine → phénoconversion |
| `PAT-001` | *1/*1 | NM | cas de référence |
| `PAT-002` | *2x2/*1 | UM | contre-indication codéine |
| `PAT-003` | *4/*4 | PM | DFG 26 → double alerte |
| `PAT-004` | *1/*41 | NM | fluoxétine → phénoconversion |
| `PAT-005` | *1/*9 | — | allèle hors table → non concluant |

## Confidentialité

- Aucune donnée de santé n'est persistée. Les dossiers sont en mémoire.
- Le journal d'audit n'enregistre que : horodatage, praticien, identifiant
  patient **pseudonymisé par HMAC-SHA256**, médicament, niveau, codes de règles,
  décision. Ni nom, ni génotype, ni constantes.
- `ALERTEPGX_AUDIT_SALT` doit être fixé en production : un sel régénéré à
  chaque démarrage rendrait le journal non corrélable.

## Variables d'environnement

| Variable | Défaut | Rôle |
|---|---|---|
| `PORT` | `5000` | port d'écoute |
| `ALERTEPGX_CORS_ORIGINS` | `*` | origines autorisées — **à restreindre** |
| `ALERTEPGX_AUDIT_DB` | `alertepgx_audit.db` | base SQLite du journal |
| `ALERTEPGX_AUDIT_SALT` | aléatoire | sel HMAC de pseudonymisation |
| `ALERTEPGX_DEBUG` | — | `1` pour le mode debug Flask |

## Déploiement

`render.yaml` est prêt pour Render (gunicorn, health check `/health`,
disque persistant pour le journal). Penser à renseigner
`ALERTEPGX_CORS_ORIGINS` avec l'URL exacte du frontend.

## Limites assumées

- Données synthétiques uniquement, aucun DMI réel connecté.
- Un seul gène (CYP2D6), quatre opioïdes.
- Le moteur Python et le port TypeScript du frontend
  (`src/lib/pharmacogenomics.ts`) doivent être modifiés **ensemble** :
  rien ne garantit automatiquement leur parité.
- Les règles `BIO-SPO2` et `BIO-EGFR` ne viennent pas du CPIC ; leurs seuils
  sont des choix de prototype et doivent être validés cliniquement.
