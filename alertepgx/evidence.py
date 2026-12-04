"""Justification médicale détaillée des alertes.

Une alerte qui affirme sans démontrer n'est pas opposable : l'anesthésiste
doit pouvoir vérifier *pourquoi* elle se déclenche avant de la suivre ou de
l'outrepasser. Chaque règle porte donc ici :

  - le **mécanisme** pharmacologique, expliqué en termes médicaux ;
  - les **constatations** qui l'ont déclenchée, chacune tracée à sa source
    dans le DMI (génotype du laboratoire, constante du moniteur, biologie,
    traitement en cours) ;
  - la **conduite à tenir** ;
  - les **références** bibliographiques, avec identifiant vérifiable
    (PMID, DOI, source réglementaire).

Les références sont volontairement peu nombreuses et de premier rang :
recommandation CPIC, notice réglementaire, revue de référence. Elles doivent
pouvoir être retrouvées par le lecteur ; aucune n'est générée à la volée.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# --------------------------------------------------------------------------
# Références bibliographiques
# --------------------------------------------------------------------------
# Identifiants à revérifier avant tout usage clinique : ils sont donnés pour
# permettre la vérification, pas pour en tenir lieu.


@dataclass(frozen=True)
class Reference:
    cle: str
    citation: str
    identifiant: str  # PMID, DOI ou référence réglementaire
    url: str
    type: str  # recommandation | reglementaire | revue

    def to_dict(self) -> dict[str, str]:
        return {
            "citation": self.citation,
            "identifiant": self.identifiant,
            "url": self.url,
            "type": self.type,
        }


REFERENCES: dict[str, Reference] = {
    "cpic_opioides": Reference(
        "cpic_opioides",
        "Crews KR, Monte AA, Huddart R, et al. Clinical Pharmacogenetics "
        "Implementation Consortium Guideline for CYP2D6, OPRM1 and COMT "
        "Genotypes and Select Opioid Therapy. Clin Pharmacol Ther. 2021;110(4):888-896.",
        "PMID 33387367",
        "https://cpicpgx.org/guidelines/guideline-for-codeine-and-cyp2d6/",
        "recommandation",
    ),
    "cpic_phenotype": Reference(
        "cpic_phenotype",
        "Caudle KE, Sangkuhl K, Whirl-Carrillo M, et al. Standardizing CYP2D6 "
        "Genotype to Phenotype Translation: Consensus Recommendations from the "
        "CPIC and DPWG. Clin Transl Sci. 2020;13(1):116-124.",
        "PMID 31647186",
        "https://cpicpgx.org/resources/cyp2d6-genotype-to-phenotype/",
        "recommandation",
    ),
    "codeine_deces": Reference(
        "codeine_deces",
        "Kelly LE, Rieder M, van den Anker J, et al. More codeine fatalities "
        "after tonsillectomy in North American children. Pediatrics. 2012;129(5):e1343-7.",
        "PMID 22492761",
        "https://pubmed.ncbi.nlm.nih.gov/22492761/",
        "revue",
    ),
    "ema_codeine": Reference(
        "ema_codeine",
        "Agence européenne des médicaments — Restriction d'usage de la codéine "
        "chez l'enfant après amygdalectomie et chez le métaboliseur ultra-rapide "
        "du CYP2D6 (référé article 31, 2013).",
        "EMA/385716/2013",
        "https://www.ema.europa.eu/en/medicines/human/referrals/codeine-containing-medicinal-products-children",
        "reglementaire",
    ),
    "fda_interactions": Reference(
        "fda_interactions",
        "U.S. Food and Drug Administration. Drug Development and Drug "
        "Interactions: Table of Substrates, Inhibitors and Inducers.",
        "FDA — Clinical Drug Interaction Studies",
        "https://www.fda.gov/drugs/drug-interactions-labeling/drug-development-and-drug-interactions-table-substrates-inhibitors-and-inducers",
        "reglementaire",
    ),
    "phenoconversion": Reference(
        "phenoconversion",
        "Shah RR, Smith RL. Addressing phenoconversion: the Achilles' heel of "
        "personalized medicine. Br J Clin Pharmacol. 2015;79(2):222-240.",
        "PMID 24913012",
        "https://pubmed.ncbi.nlm.nih.gov/24913012/",
        "revue",
    ),
    "m6g_renal": Reference(
        "m6g_renal",
        "Dean M. Opioids in renal failure and dialysis patients. "
        "J Pain Symptom Manage. 2004;28(5):497-504.",
        "PMID 15504625",
        "https://pubmed.ncbi.nlm.nih.gov/15504625/",
        "revue",
    ),
    "opioides_respiratoire": Reference(
        "opioides_respiratoire",
        "Gupta K, Nagappa M, Prasad A, et al. Risk factors for opioid-induced "
        "respiratory depression in surgical patients: a systematic review and "
        "meta-analyses. BMJ Open. 2018;8(12):e024086.",
        "PMID 30552274",
        "https://pubmed.ncbi.nlm.nih.gov/30552274/",
        "revue",
    ),
    "tramadol_odesmethyl": Reference(
        "tramadol_odesmethyl",
        "Stamer UM, Stüber F, Muders T, Musshoff F. Respiratory depression with "
        "tramadol in a patient with renal impairment and CYP2D6 gene duplication. "
        "Anesth Analg. 2008;107(3):926-929.",
        "PMID 18713907",
        "https://pubmed.ncbi.nlm.nih.gov/18713907/",
        "revue",
    ),
}


# --------------------------------------------------------------------------
# Mécanisme et conduite à tenir, par règle
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Dossier:
    """Justification complète d'une règle déclenchée."""

    mecanisme: str
    conduite: tuple[str, ...]
    references: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "mecanisme": self.mecanisme,
            "conduite": list(self.conduite),
            "references": [REFERENCES[c].to_dict() for c in self.references
                           if c in REFERENCES],
        }


DOSSIERS: dict[str, Dossier] = {
    "PGX-UM": Dossier(
        mecanisme=(
            "La codéine et le tramadol sont des prodrogues : leur effet antalgique "
            "n'existe qu'après O-déméthylation par le CYP2D6, qui les convertit "
            "respectivement en morphine et en O-desméthyltramadol, métabolites "
            "actifs 50 à 200 fois plus affins pour le récepteur opioïde μ que la "
            "molécule mère. Chez le métaboliseur ultra-rapide, cette conversion "
            "est accélérée : le pic plasmatique de morphine est atteint plus tôt "
            "et plus haut, pour une dose standard. Le risque n'est pas l'échec "
            "analgésique mais le surdosage — dépression respiratoire, sédation "
            "profonde, retard de réveil — d'autant plus dangereux en "
            "péri-opératoire où l'effet dépresseur s'ajoute à celui des agents "
            "anesthésiques résiduels."
        ),
        conduite=(
            "Ne pas administrer de codéine ni de tramadol.",
            "Choisir un opioïde actif par lui-même (morphine, hydromorphone), "
            "titré sur l'effet.",
            "Si une prodrogue a déjà été administrée : surveillance respiratoire "
            "continue, naloxone immédiatement disponible.",
        ),
        references=("cpic_opioides", "ema_codeine", "codeine_deces"),
    ),

    "PGX-PM": Dossier(
        mecanisme=(
            "Le métaboliseur lent ne dispose d'aucun allèle CYP2D6 fonctionnel. "
            "La bioactivation de la codéine en morphine est quasi nulle : les "
            "concentrations de morphine restent sous le seuil analgésique quelle "
            "que soit la dose administrée. Augmenter la posologie n'améliore pas "
            "l'analgésie mais expose aux effets de la molécule mère et des "
            "métabolites inactifs — nausées, constipation, sédation. En "
            "péri-opératoire, le risque est le réveil douloureux, avec recours "
            "tardif à un opioïde de secours et prolongation du séjour en SSPI."
        ),
        conduite=(
            "Ne pas compter sur la codéine ou le tramadol pour l'analgésie.",
            "Prévoir d'emblée un antalgique non dépendant du CYP2D6.",
            "Renforcer l'analgésie multimodale (paracétamol, AINS si indiqués, "
            "anesthésie locorégionale).",
        ),
        references=("cpic_opioides", "cpic_phenotype"),
    ),

    "PGX-IM": Dossier(
        mecanisme=(
            "L'activité CYP2D6 résiduelle est réduite mais non nulle. La "
            "bioactivation a lieu, à un rendement inférieur et surtout "
            "difficilement prévisible d'un patient à l'autre : à activity score "
            "égal, l'exposition à la morphine varie sensiblement. La "
            "recommandation CPIC n'interdit pas la prescription mais impose de "
            "ne pas présumer de son efficacité."
        ),
        conduite=(
            "Posologie habituelle conforme au RCP.",
            "Évaluer l'analgésie à heure fixe en SSPI plutôt qu'à la demande.",
            "En cas d'efficacité insuffisante, ne pas augmenter la dose : "
            "changer pour un opioïde indépendant du CYP2D6.",
        ),
        references=("cpic_opioides", "cpic_phenotype"),
    ),

    "PGX-NM": Dossier(
        mecanisme=(
            "Les deux allèles sont fonctionnels : la O-déméthylation de la "
            "prodrogue par le CYP2D6 suit la cinétique attendue et la relation "
            "dose-effet publiée dans le RCP reste valable. Le patient se situe "
            "dans la population de référence sur laquelle ces posologies ont "
            "été établies ; aucune adaptation pharmacogénétique n'est requise. "
            "Ce résultat ne dispense pas de la surveillance habituelle : le "
            "génotype ne renseigne ni sur la fonction rénale, ni sur la "
            "réserve respiratoire, ni sur les interactions médicamenteuses, "
            "qui font l'objet de règles distinctes."
        ),
        conduite=(
            "Posologie standard selon le RCP.",
            "Surveillance péri-opératoire habituelle.",
            "Vérifier séparément la fonction rénale et les traitements en cours.",
        ),
        references=("cpic_opioides", "cpic_phenotype"),
    ),

    "PGX-NC": Dossier(
        mecanisme=(
            "Au moins un allèle du génotype ne figure pas dans la table de "
            "fonctionnalité CPIC : il s'agit d'un variant rare ou de "
            "signification incertaine (VUS). Lui attribuer une valeur d'activité "
            "par défaut produirait un phénotype faux, donc une alerte fausse — "
            "dans un sens comme dans l'autre. Le système s'abstient : l'absence "
            "d'alerte n'est pas une autorisation, c'est une absence d'information."
        ),
        conduite=(
            "Appliquer le protocole analgésique standard du service.",
            "Ne tirer aucune conclusion pharmacogénétique de ce résultat.",
            "Demander l'interprétation du laboratoire si la molécule envisagée "
            "dépend du CYP2D6.",
        ),
        references=("cpic_phenotype",),
    ),

    "BIO-SPO2": Dossier(
        mecanisme=(
            "Tout agoniste μ déprime la commande ventilatoire centrale : baisse "
            "de la réponse au CO₂, diminution de la fréquence respiratoire et du "
            "volume courant. Une saturation déjà basse en préopératoire traduit "
            "une réserve en oxygène réduite : la même dépression respiratoire y "
            "provoque une désaturation plus rapide et plus profonde que chez un "
            "patient normoxique. Cette vulnérabilité est indépendante du "
            "génotype et s'additionne au risque pharmacogénétique."
        ),
        conduite=(
            "Rechercher et corriger la cause de l'hypoxémie avant l'induction.",
            "Titrer l'opioïde sur l'effet, par doses fractionnées.",
            "Surveillance continue de la SpO2 et de la capnographie en SSPI ; "
            "envisager l'oxygénothérapie et le dépistage d'un SAOS.",
        ),
        references=("opioides_respiratoire",),
    ),

    "BIO-EGFR": Dossier(
        mecanisme=(
            "Les métabolites actifs des opioïdes sont éliminés par voie rénale. "
            "La morphine-6-glucuronide, plus puissante que la morphine elle-même, "
            "et l'O-desméthyltramadol s'accumulent lorsque la filtration "
            "glomérulaire s'effondre. L'effet clinique devient alors retardé et "
            "prolongé : la dépression respiratoire peut survenir plusieurs heures "
            "après la dernière administration, au moment où la surveillance se "
            "relâche. Le risque est majoré si un phénotype ultra-rapide accélère "
            "par ailleurs la production de ces métabolites."
        ),
        conduite=(
            "Réduire la posologie et espacer les administrations.",
            "Préférer un opioïde à métabolites inactifs si disponible.",
            "Prolonger la surveillance respiratoire au-delà de la durée habituelle.",
        ),
        references=("m6g_renal", "tramadol_odesmethyl"),
    ),

    "DDI-2D6": Dossier(
        mecanisme=(
            "Le phénotype observé n'est pas toujours celui que prédit le "
            "génotype : un inhibiteur puissant du CYP2D6 administré "
            "conjointement convertit fonctionnellement un métaboliseur normal en "
            "métaboliseur lent. C'est la phénoconversion. Pour une prodrogue, la "
            "conséquence est une analgésie insuffisante alors que le génotype "
            "laissait attendre une réponse normale. L'inhibition par la "
            "paroxétine ou la fluoxétine est durable : leur demi-vie longue et "
            "celle de leurs métabolites maintiennent l'effet plusieurs semaines "
            "après l'arrêt, ce qui interdit de compter sur une simple fenêtre "
            "thérapeutique préopératoire."
        ),
        conduite=(
            "Considérer le patient comme métaboliseur lent pour cette "
            "prescription, quel que soit son génotype.",
            "Choisir un antalgique dont l'activation ne dépend pas du CYP2D6.",
            "Ne pas interrompre l'inhibiteur sans avis spécialisé : "
            "l'inhibition persiste des semaines après l'arrêt.",
        ),
        references=("fda_interactions", "phenoconversion", "cpic_opioides"),
    ),
}


# --------------------------------------------------------------------------
# Constatations : ce qui, dans le DMI, a déclenché la règle
# --------------------------------------------------------------------------

def constatations(code: str, contexte: dict[str, Any]) -> list[dict[str, str]]:
    """Données ayant déclenché la règle, chacune tracée à sa source.

    `contexte` : genotype, phenotype, activity_score, drug, spo2, egfr,
    inhibiteurs. Les valeurs absentes sont simplement omises.
    """
    g = contexte.get("genotype")
    ph = contexte.get("phenotype")
    score = contexte.get("activity_score")
    drug = contexte.get("drug")
    spo2 = contexte.get("spo2")
    egfr = contexte.get("egfr")
    inhibiteurs = contexte.get("inhibiteurs") or []

    def fait(libelle, valeur, source, seuil=None):
        f = {"libelle": libelle, "valeur": str(valeur), "source": source}
        if seuil:
            f["seuil"] = seuil
        return f

    genetique = [
        fait("Génotype CYP2D6", g, "DMI — compte rendu de génotypage"),
        fait("Activity score", score, "Calcul AlertePGx (table CPIC)"),
        fait("Phénotype déduit", ph or "indéterminé",
             "Calcul AlertePGx (consensus CPIC/DPWG 2020)"),
    ]
    prodrogue = [fait("Molécule envisagée", drug,
                      "Saisie du prescripteur", "prodrogue du CYP2D6")]

    if code in ("PGX-UM", "PGX-PM", "PGX-IM", "PGX-NM"):
        return genetique + prodrogue
    if code == "PGX-NC":
        return [
            fait("Génotype CYP2D6", g, "DMI — compte rendu de génotypage"),
            fait("Allèle hors table CPIC", "oui",
                 "Table de fonctionnalité CPIC", "variant non répertorié"),
        ] + prodrogue
    if code == "BIO-SPO2":
        return [
            fait("SpO2", f"{spo2} %", "DMI — moniteur, LOINC 59408-5", "< 92 %"),
            fait("Molécule envisagée", drug, "Saisie du prescripteur", "opioïde"),
        ]
    if code == "BIO-EGFR":
        return [
            fait("DFG estimé", f"{egfr} mL/min/1,73 m²",
                 "DMI — biologie, LOINC 33914-3", "< 30 mL/min/1,73 m²"),
            fait("Molécule envisagée", drug, "Saisie du prescripteur",
                 "métabolites actifs à élimination rénale"),
        ]
    if code == "DDI-2D6":
        return [
            fait("Traitement en cours", ", ".join(inhibiteurs) or "—",
                 "DMI — traitements en cours (RxNorm)",
                 "inhibiteur puissant du CYP2D6"),
            fait("Phénotype génotypique", ph or "indéterminé",
                 "Calcul AlertePGx"),
            fait("Phénotype fonctionnel attendu", "abaissé (phénoconversion)",
                 "FDA — table des inhibiteurs"),
        ] + prodrogue
    return []


def justifier(code: str, contexte: dict[str, Any]) -> dict[str, Any] | None:
    """Justification complète d'une règle, ou None si la règle est inconnue."""
    dossier = DOSSIERS.get(code)
    if dossier is None:
        return None
    return {
        "constatations": constatations(code, contexte),
        **dossier.to_dict(),
    }
