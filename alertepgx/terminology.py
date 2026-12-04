"""Codages terminologiques internationaux utilisés par AlertePGx.

Systèmes : LOINC (observations), RxNorm (médicaments), HGNC (gènes),
HL7 Terminology (catégories, sévérités), ISO 3166 / HL7 v2 (identifiants).

ATTENTION : les codes ci-dessous doivent être revalidés contre les versions
courantes de LOINC / RxNorm / SNOMED CT avant tout usage clinique réel.
Ceux marqués PROVISOIRE n'ont pas de binding officiel stable dans le
HL7 Genomics Reporting IG au moment de l'écriture.
"""

# --- Systèmes (URI canoniques FHIR R4) ------------------------------------
LOINC = "http://loinc.org"
RXNORM = "http://www.nlm.nih.gov/research/umls/rxnorm"
SNOMED = "http://snomed.info/sct"
HGNC = "http://www.genenames.org"
UCUM = "http://unitsofmeasure.org"
OBS_CATEGORY = "http://terminology.hl7.org/CodeSystem/observation-category"
V2_0203 = "http://terminology.hl7.org/CodeSystem/v2-0203"  # types d'identifiants
DETECTED_ISSUE_CODE = "http://terminology.hl7.org/CodeSystem/v3-ActCode"

# Systèmes locaux AlertePGx (pas de binding international pour ces concepts)
CS_PHENOTYPE = "https://alertepgx.tn/CodeSystem/cyp2d6-phenotype"
CS_ALERT_LEVEL = "https://alertepgx.tn/CodeSystem/niveau-alerte"
CS_RULE = "https://alertepgx.tn/CodeSystem/regle-cpic"
NS_PATIENT = "https://alertepgx.tn/identifiant-patient"

# --- Gène -----------------------------------------------------------------
CYP2D6_HGNC = "HGNC:2625"

# --- Observations LOINC ---------------------------------------------------
# Génomique
LNC_METABOLIZER = ("53040-2", "Genetic variation's effect on drug metabolism")
LNC_GENOTYPE = ("84413-4", "Genotype display name")  # PROVISOIRE
LNC_GENE_STUDIED = ("48018-6", "Gene studied [ID]")

# Signes vitaux (moniteur de bloc opératoire) et biologie
LNC_SPO2 = ("59408-5", "Oxygen saturation in Arterial blood by Pulse oximetry")
# Le profil FHIR « oxygensat » impose la presence du code 2708-6 ; 59408-5,
# plus precis sur la methode, est conserve en second codage.
LNC_SPO2_ARTERIEL = ("2708-6", "Oxygen saturation in Arterial blood")
LNC_EGFR = ("33914-3", "Glomerular filtration rate/1.73 sq M.predicted")
LNC_HEART_RATE = ("8867-4", "Heart rate")
LNC_RESP_RATE = ("9279-1", "Respiratory rate")
LNC_TEMPERATURE = ("8310-5", "Body temperature")
LNC_BP_PANEL = ("85354-9", "Blood pressure panel with all children optional")
LNC_BP_SYSTOLIC = ("8480-6", "Systolic blood pressure")
LNC_BP_DIASTOLIC = ("8462-4", "Diastolic blood pressure")
LNC_WEIGHT = ("29463-7", "Body weight")
LNC_ETCO2 = ("19889-5", "Carbon dioxide [Partial pressure] in Exhaled gas")

# Unités UCUM
U_PERCENT = ("%", "%")
U_EGFR = ("mL/min/{1.73_m2}", "mL/min/1,73 m²")
U_BPM = ("/min", "/min")
U_MMHG = ("mm[Hg]", "mmHg")
U_CELSIUS = ("Cel", "°C")
U_KG = ("kg", "kg")

# --- Médicaments (RxNorm RXCUI) -------------------------------------------
RXCUI = {
    "codeine": ("2670", "Codeine"),
    "tramadol": ("10689", "Tramadol"),
    "morphine": ("7052", "Morphine"),
    "oxycodone": ("7804", "Oxycodone"),
    "paroxetine": ("32937", "Paroxetine"),
    "fluoxetine": ("4493", "Fluoxetine"),
    "bupropion": ("42347", "Bupropion"),
    "quinidine": ("9068", "Quinidine"),
    "terbinafine": ("37801", "Terbinafine"),
}


def medication_concept(name: str) -> dict:
    """CodeableConcept RxNorm pour un médicament ; texte seul si inconnu."""
    key = name.strip().lower()
    entry = RXCUI.get(key)
    if entry is None:
        return {"text": name}
    code, display = entry
    return {
        "coding": [{"system": RXNORM, "code": code, "display": display}],
        "text": name,
    }


def loinc_concept(loinc: tuple[str, str], text: str | None = None) -> dict:
    code, display = loinc
    return {
        "coding": [{"system": LOINC, "code": code, "display": display}],
        "text": text or display,
    }
