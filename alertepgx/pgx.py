"""Moteur de règles pharmacogénétiques CYP2D6 (implémentation de référence).

Périmètre volontairement restreint (cf. « Ajustement du périmètre ») :
un gène, CYP2D6, et les opioïdes prescrits en périopératoire.

Traduction génotype → phénotype selon le consensus d'activity score
CPIC/DPWG (Caudle et al., Clin Transl Sci 2020).
Règles gène–médicament : CPIC Guideline for Opioids and CYP2D6 (2021).

Aucune E/S ici : fonctions pures, testables, identiques au port TypeScript
du frontend (`src/lib/pharmacogenomics.ts`). Toute modification doit être
répercutée des deux côtés.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

from .evidence import REFERENCES, justifier

Level = Literal["nc", "vert", "jaune", "orange", "rouge"]
Phenotype = Literal["UM", "NM", "IM", "PM"]

# Ordre de sévérité : sert à trier les alertes et à choisir le niveau global.
LEVELS: dict[str, int] = {"nc": 0, "vert": 1, "jaune": 2, "orange": 3, "rouge": 4}

# Valeur d'activité par allèle (CPIC CYP2D6 allele functionality table).
ALLELE_ACTIVITY: dict[str, float] = {
    "*1": 1.0,
    "*2": 1.0,
    "*35": 1.0,
    "*17": 0.5,
    "*41": 0.5,
    "*10": 0.25,
    "*3": 0.0,
    "*4": 0.0,
    "*5": 0.0,  # délétion du gène
    "*6": 0.0,
}

# Prodrogues : leur effet antalgique dépend de la bioactivation par CYP2D6.
PRODRUGS = ("codeine", "tramadol")
# Opioïdes du périmètre (morphine et oxycodone ne sont pas des prodrogues 2D6).
OPIOIDS = ("codeine", "tramadol", "morphine", "oxycodone")
# Inhibiteurs puissants du CYP2D6 → phénoconversion.
STRONG_INHIBITORS = ("paroxetine", "fluoxetine", "bupropion", "quinidine", "terbinafine")

_ALLELE_RE = re.compile(r"^(\*\d+)(?:x(\d))?$")
_DIPLOTYPE_RE = re.compile(r"(\*\d+(?:x\d)?)\s*/\s*(\*\d+(?:x\d)?)")

CPIC_OPIOID = "CPIC Guideline for Opioids and CYP2D6 (2021)"
CPIC_PHENOTYPE = "CPIC/DPWG CYP2D6 activity score consensus (2020)"


def allele_score(allele: str) -> float | None:
    """Score d'activité d'un allèle. « *1 » → 1.0, « *2x2 » → 2.0, inconnu → None."""
    match = _ALLELE_RE.match(allele.strip())
    if match is None:
        return None
    base = match.group(1)
    if base not in ALLELE_ACTIVITY:
        return None
    copies = int(match.group(2)) if match.group(2) else 1
    return ALLELE_ACTIVITY[base] * copies


def phenotype_from_score(score: float | None) -> Phenotype | None:
    """Phénotype à partir de l'activity score total (seuils CPIC 2020)."""
    if score is None:
        return None
    if score > 2.25:
        return "UM"
    if score >= 1.25:
        return "NM"
    if score >= 0.25:
        return "IM"
    return "PM"


def diplotype(allele1: str, allele2: str) -> tuple[float | None, Phenotype | None]:
    """(activity score, phénotype). Les deux sont None si un allèle est inconnu :
    un VUS ne doit jamais produire une alerte, seulement « non concluant »."""
    s1 = allele_score(allele1)
    s2 = allele_score(allele2)
    if s1 is None or s2 is None:
        return None, None
    total = s1 + s2
    return total, phenotype_from_score(total)


def parse_report_alleles(text: str) -> tuple[str | None, str | None]:
    """Extrait « *1/*4 » d'un compte rendu de génotypage (repli hors IA)."""
    match = _DIPLOTYPE_RE.search(text or "")
    if match is None:
        return None, None
    return match.group(1), match.group(2)


@dataclass(frozen=True)
class Alternative:
    """Molécule proposée en remplacement, avec la raison du choix.

    `rang` ordonne les propositions : 1 = premier choix.
    `pharmacologie` expose le mécanisme qui justifie le remplacement ;
    `references` renvoie aux sources vérifiables.
    """

    molecule: str
    rang: int
    justification: str
    pharmacologie: str = ""
    reserve: str | None = None  # contre-indication résiduelle à vérifier
    references: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "molecule": self.molecule,
            "rang": self.rang,
            "justification": self.justification,
        }
        if self.pharmacologie:
            out["pharmacologie"] = self.pharmacologie
        if self.reserve:
            out["reserve"] = self.reserve
        if self.references:
            out["references"] = [REFERENCES[c].to_dict() for c in self.references
                                 if c in REFERENCES]
        return out


@dataclass(frozen=True)
class Rule:
    code: str
    level: Level
    title: str
    message: str
    source: str
    conditions: tuple[tuple[str, str, Any], ...]


# Les conditions sont déclaratives (champ, opérateur, valeur) : la table de
# règles reste lisible par un pharmacologue et modifiable sans toucher au code.
RULES: tuple[Rule, ...] = (
    Rule(
        code="PGX-UM",
        level="rouge",
        title="Contre-indication pharmacogénétique",
        message=(
            "Métaboliseur ultra-rapide CYP2D6 : bioactivation accélérée, "
            "pic de morphine imprévisible et risque de dépression respiratoire. "
            "Éviter ce médicament ; préférer un opioïde non dépendant du CYP2D6 "
            "(morphine, hydromorphone) avec surveillance de la sédation."
        ),
        source=CPIC_OPIOID,
        conditions=(("phenotype", "==", "UM"), ("drug", "in", PRODRUGS)),
    ),
    Rule(
        code="PGX-PM",
        level="orange",
        title="Alerte : efficacité insuffisante",
        message=(
            "Métaboliseur lent CYP2D6 : bioactivation quasi absente, "
            "analgésie insuffisante et risque de réveil douloureux. "
            "Éviter ce médicament ; choisir un antalgique non dépendant du CYP2D6."
        ),
        source=CPIC_OPIOID,
        conditions=(("phenotype", "==", "PM"), ("drug", "in", PRODRUGS)),
    ),
    Rule(
        code="PGX-IM",
        level="jaune",
        title="Prudence : activité CYP2D6 réduite",
        message=(
            "Métaboliseur intermédiaire : dose habituelle selon le RCP, "
            "surveiller l'efficacité analgésique ; si insuffisante, "
            "envisager un opioïde non dépendant du CYP2D6."
        ),
        source=CPIC_OPIOID,
        conditions=(("phenotype", "==", "IM"), ("drug", "in", PRODRUGS)),
    ),
    Rule(
        code="PGX-NM",
        level="vert",
        title="Aucune alerte génétique",
        message="Métaboliseur normal : dose standard selon le RCP.",
        source=CPIC_OPIOID,
        conditions=(("phenotype", "==", "NM"), ("drug", "in", PRODRUGS)),
    ),
    Rule(
        code="PGX-NC",
        level="nc",
        title="Données non concluantes",
        message=(
            "Phénotype CYP2D6 indéterminé (allèle absent de la table ou VUS) : "
            "aucune alerte génétique ne peut être émise. "
            "Protocole standard et proposer un génotypage."
        ),
        source=CPIC_PHENOTYPE,
        conditions=(("phenotype", "==", None), ("drug", "in", PRODRUGS)),
    ),
    Rule(
        code="BIO-SPO2",
        level="rouge",
        title="SpO2 basse (< 92 %)",
        message=(
            "Hypoxémie préopératoire : risque majoré de dépression respiratoire "
            "avec tout opioïde. Réévaluer l'indication, titrer, "
            "et renforcer la surveillance en SSPI."
        ),
        source="Donnée clinique temps réel (moniteur) — hors CPIC",
        conditions=(("spo2", "<", 92), ("drug", "in", OPIOIDS)),
    ),
    Rule(
        code="BIO-EGFR",
        level="orange",
        title="DFG < 30 mL/min",
        message=(
            "Insuffisance rénale sévère : accumulation des métabolites actifs "
            "(morphine-6-glucuronide, O-desméthyltramadol). "
            "Adapter la posologie ou changer d'antalgique."
        ),
        source="Donnée biologique — hors CPIC",
        conditions=(("egfr", "<", 30), ("drug", "in", ("codeine", "tramadol", "morphine"))),
    ),
    Rule(
        code="DDI-2D6",
        level="orange",
        title="Interaction médicamenteuse (phénoconversion)",
        message=(
            "Un inhibiteur puissant du CYP2D6 est co-prescrit : le phénotype réel "
            "peut être plus lent que le phénotype génotypique. "
            "Réévaluer le choix de l'antalgique."
        ),
        source="FDA — Table of Inhibitors and Inducers ; phénoconversion CPIC",
        conditions=(
            ("strong_inhibitor", "==", True),
            ("drug", "in", PRODRUGS),
            ("phenotype", "in", ("NM", "IM")),
        ),
    ),
)


# --------------------------------------------------------------------------
# Alternatives thérapeutiques
# --------------------------------------------------------------------------
# Une alerte qui dit « éviter » sans dire « faire quoi » déplace le problème
# sur le prescripteur. Chaque molécule écartée propose donc un remplacement,
# filtré ensuite par le contexte clinique du patient.

# Molécules candidates, indépendantes du CYP2D6 pour leur effet antalgique.
# (justification, pharmacologie détaillée, réserve par défaut, références)
_CANDIDATS: dict[str, tuple[str, str, str | None, tuple[str, ...]]] = {
    "morphine": (
        "Opioïde de référence : actif par lui-même, son effet ne dépend pas "
        "de la bioactivation par le CYP2D6.",
        "La morphine est un agoniste μ actif sous sa forme administrée : elle "
        "ne requiert aucune activation enzymatique préalable. Son métabolisme "
        "est une glucuronoconjugaison hépatique par l'UGT2B7, voie "
        "indépendante du CYP2D6. Le phénotype CYP2D6 du patient, quel qu'il "
        "soit, n'influence donc ni le délai ni l'intensité de l'analgésie — "
        "ce qui rend la réponse prévisible là où la codéine ne l'est pas.",
        None,
        ("cpic_opioides",),
    ),
    "oxycodone": (
        "Oxycodone : active par elle-même ; le CYP2D6 ne produit qu'un "
        "métabolite accessoire (oxymorphone), sans impact clinique majeur.",
        "L'oxycodone possède une activité agoniste μ intrinsèque. Le CYP2D6 la "
        "convertit en oxymorphone, plus puissante, mais cette voie reste "
        "minoritaire : la voie principale est la N-déméthylation par le CYP3A4 "
        "en noroxycodone, peu active. Les études d'exposition montrent que la "
        "variation du phénotype CYP2D6 modifie peu l'effet analgésique global, "
        "ce qui vaut à l'oxycodone une recommandation CPIC moins restrictive "
        "que celle de la codéine.",
        None,
        ("cpic_opioides",),
    ),
    "paracetamol": (
        "Analgésie multimodale non opioïde, à associer pour réduire la dose "
        "d'opioïde nécessaire.",
        "Le paracétamol n'agit pas sur le récepteur opioïde et son métabolisme "
        "ne fait pas intervenir le CYP2D6. Son intérêt ici est l'épargne "
        "morphinique : associé à un opioïde, il réduit la dose nécessaire, donc "
        "l'exposition aux effets dépresseurs respiratoires. Il ne remplace pas "
        "un opioïde dans une analgésie post-opératoire, d'où son rang.",
        "Respecter la dose maximale et adapter en cas d'insuffisance hépatique.",
        (),
    ),
}

# Molécules à écarter d'office pour un phénotype donné (quel que soit le
# médicament initialement envisagé).
_A_EVITER = {
    "UM": ("codeine", "tramadol"),
    "PM": ("codeine", "tramadol"),
}


def alternatives(drug: str, phenotype: Phenotype | None,
                 egfr: float | None = None, spo2: float | None = None) -> list[Alternative]:
    """Propose un remplacement pour `drug`, selon le phénotype et le contexte.

    Renvoie une liste vide si la molécule envisagée ne pose pas de problème :
    l'interface ne doit pas suggérer de changer une prescription correcte.
    """
    molecule = drug.strip().lower()
    a_eviter = set(_A_EVITER.get(phenotype or "", ()))
    # On ne propose une alternative que si la molécule est elle-même écartée.
    if molecule not in a_eviter:
        return []

    propositions: list[Alternative] = []
    for candidat, (justification, pharmacologie, reserve, refs) in _CANDIDATS.items():
        if candidat == molecule or candidat in a_eviter:
            continue

        # Le contexte clinique peut disqualifier un candidat ou le nuancer.
        references = refs
        if candidat == "morphine" and egfr is not None and egfr < 30:
            reserve = ("Insuffisance rénale sévère (DFG "
                       f"{egfr:g} mL/min/1,73 m²) : accumulation de "
                       "morphine-6-glucuronide, métabolite actif à élimination "
                       "rénale. Réduire la dose, espacer les prises et prolonger "
                       "la surveillance respiratoire.")
            references = refs + ("m6g_renal",)
        if candidat in ("morphine", "oxycodone") and spo2 is not None and spo2 < 92:
            reserve = (f"Hypoxémie préopératoire (SpO2 {spo2:g} %) : la réserve "
                       "en oxygène est réduite. Titration prudente et "
                       "surveillance respiratoire renforcée en SSPI, quel que "
                       "soit l'opioïde retenu.")
            references = references + ("opioides_respiratoire",)

        propositions.append(
            Alternative(candidat, 0, justification, pharmacologie, reserve, references)
        )

    # Ordre de préférence : le non-opioïde en appoint, jamais en premier choix
    # d'une analgésie de remplacement d'un opioïde.
    ordre = {"morphine": 1, "oxycodone": 2, "paracetamol": 3}
    propositions.sort(key=lambda a: ordre.get(a.molecule, 99))
    return [
        Alternative(a.molecule, i + 1, a.justification, a.pharmacologie,
                    a.reserve, a.references)
        for i, a in enumerate(propositions)
    ]


def _matches(facts: dict[str, Any], condition: tuple[str, str, Any]) -> bool:
    key, op, expected = condition
    actual = facts.get(key)
    if op == "==":
        return actual == expected
    if op == "<":
        return isinstance(actual, (int, float)) and actual < expected
    if op == "in":
        return actual in expected
    raise ValueError(f"Opérateur inconnu : {op}")


@dataclass(frozen=True)
class Evaluation:
    phenotype: Phenotype | None
    activity_score: float | None
    level: Level
    alerts: list[dict[str, str]] = field(default_factory=list)
    inhibitors: list[str] = field(default_factory=list)
    alternatives: list[Alternative] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Contrat JSON consommé par le frontend (ne pas renommer ces clés)."""
        return {
            "phenotype": self.phenotype,
            "activity_score": self.activity_score,
            "level": self.level,
            "alerts": self.alerts,
            "alternatives": [a.to_dict() for a in self.alternatives],
        }


def evaluate(
    allele1: str,
    allele2: str,
    drug: str,
    spo2: float | None = None,
    egfr: float | None = None,
    comed: list[str] | tuple[str, ...] = (),
) -> Evaluation:
    """Évalue un génotype CYP2D6 et le contexte clinique pour un médicament.

    Les alertes sont triées de la plus grave à la moins grave ; le niveau
    global est celui de la plus grave (« nc » si aucune règle ne s'applique).
    """
    score, phenotype = diplotype(allele1, allele2)
    inhibitors = sorted(
        {m.strip().lower() for m in comed if m.strip().lower() in STRONG_INHIBITORS}
    )
    facts: dict[str, Any] = {
        "phenotype": phenotype,
        "drug": drug.strip().lower(),
        "spo2": spo2,
        "egfr": egfr,
        "strong_inhibitor": bool(inhibitors),
    }

    matched = [r for r in RULES if all(_matches(facts, c) for c in r.conditions)]
    matched.sort(key=lambda r: LEVELS[r.level], reverse=True)

    # Chaque alerte porte sa justification : mécanisme, constatations tracées
    # au DMI, conduite à tenir et références vérifiables.
    contexte = {
        "genotype": f"{allele1}/{allele2}",
        "phenotype": phenotype,
        "activity_score": score,
        "drug": facts["drug"],
        "spo2": spo2,
        "egfr": egfr,
        "inhibiteurs": inhibitors,
    }
    alerts = []
    for r in matched:
        alerte = {
            "code": r.code,
            "level": r.level,
            "title": r.title,
            "message": r.message,
            "source": r.source,
        }
        justification = justifier(r.code, contexte)
        if justification:
            alerte["justification"] = justification
        alerts.append(alerte)
    return Evaluation(
        phenotype=phenotype,
        activity_score=score,
        level=alerts[0]["level"] if alerts else "nc",
        alerts=alerts,
        inhibitors=inhibitors,
        alternatives=alternatives(facts["drug"], phenotype, egfr, spo2),
    )
