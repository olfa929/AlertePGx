"""DMI de démonstration : dossiers patients synthétiques.

Données entièrement fictives (limite assumée du prototype).
Chaque élément du dossier porte une « pertinence anesthésique » qui permet
à l'interface de ne mettre en évidence que ce qui compte avant l'induction,
au lieu d'afficher un dossier complet illisible.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

# critique : conditionne la stratégie anesthésique ou déclenche une règle
# utile    : à lire avant l'induction, sans déclencher d'alerte à lui seul
# contexte : administratif ou historique, affiché replié
Pertinence = Literal["critique", "utile", "contexte"]


@dataclass(frozen=True)
class Mesure:
    """Une valeur du dossier, codée LOINC quand elle existe."""

    cle: str
    libelle: str
    valeur: Any
    unite: str | None = None
    loinc: tuple[str, str] | None = None
    pertinence: Pertinence = "utile"
    source: str = "dossier"  # « moniteur » pour le temps réel
    horodatage: str | None = None
    commentaire: str | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "cle": self.cle,
            "libelle": self.libelle,
            "valeur": self.valeur,
            "pertinence": self.pertinence,
            "source": self.source,
        }
        if self.unite:
            out["unite"] = self.unite
        if self.loinc:
            out["loinc"] = {"code": self.loinc[0], "display": self.loinc[1]}
        if self.horodatage:
            out["horodatage"] = self.horodatage
        if self.commentaire:
            out["commentaire"] = self.commentaire
        return out


@dataclass(frozen=True)
class DossierPatient:
    id: str
    nom: str
    prenom: str
    naissance: str  # ISO 8601
    sexe: Literal["male", "female", "other", "unknown"]
    age: int
    allele1: str
    allele2: str
    laboratoire: str
    date_genotypage: str
    comed: tuple[str, ...]
    allergies: tuple[str, ...]
    antecedents: tuple[str, ...]
    intervention: str
    date_intervention: str
    asa: int
    mesures: tuple[Mesure, ...] = field(default_factory=tuple)

    @property
    def nom_complet(self) -> str:
        return f"{self.prenom} {self.nom}"


from .terminology import (  # noqa: E402  (import tardif : évite un cycle)
    LNC_BP_DIASTOLIC,
    LNC_BP_SYSTOLIC,
    LNC_EGFR,
    LNC_ETCO2,
    LNC_HEART_RATE,
    LNC_RESP_RATE,
    LNC_SPO2,
    LNC_TEMPERATURE,
    LNC_WEIGHT,
)


def _monitor(cle, libelle, valeur, unite, loinc, pertinence="utile", commentaire=None):
    """Mesure issue d'un moniteur de bloc : horodatée à la lecture."""
    return Mesure(
        cle=cle,
        libelle=libelle,
        valeur=valeur,
        unite=unite,
        loinc=loinc,
        pertinence=pertinence,
        source="moniteur",
        horodatage=datetime.now(UTC).isoformat(timespec="seconds"),
        commentaire=commentaire,
    )


def _constantes(spo2, fc, pas, pad, temp, etco2=None, spo2_comment=None):
    mesures = [
        _monitor("spo2", "SpO2", spo2, "%", LNC_SPO2,
                 "critique" if spo2 < 94 else "utile", spo2_comment),
        _monitor("fc", "Fréquence cardiaque", fc, "/min", LNC_HEART_RATE),
        _monitor("pas", "Pression artérielle systolique", pas, "mmHg", LNC_BP_SYSTOLIC),
        _monitor("pad", "Pression artérielle diastolique", pad, "mmHg", LNC_BP_DIASTOLIC),
        _monitor("temperature", "Température", temp, "°C", LNC_TEMPERATURE),
    ]
    if etco2 is not None:
        mesures.append(_monitor("etco2", "EtCO2", etco2, "mmHg", LNC_ETCO2))
    return mesures


def _biologie(dfg, poids, fr):
    return [
        Mesure("dfg", "DFG estimé (CKD-EPI)", dfg, "mL/min/1,73 m²", LNC_EGFR,
               "critique" if dfg < 30 else "utile", "laboratoire"),
        Mesure("poids", "Poids", poids, "kg", LNC_WEIGHT, "utile", "dossier"),
        Mesure("fr", "Fréquence respiratoire", fr, "/min", LNC_RESP_RATE, "utile", "dossier"),
    ]


_PATIENTS: dict[str, DossierPatient] = {}


def _ajouter(dossier: DossierPatient) -> None:
    _PATIENTS[dossier.id.upper()] = dossier


_ajouter(DossierPatient(
    id="P-0412", nom="Ben Ali", prenom="Ahmed", naissance="1961-03-14", sexe="male", age=65,
    allele1="*1", allele2="*4", laboratoire="Laboratoire de pharmacogénétique, Tunis",
    date_genotypage="2026-11-02",
    comed=("paroxetine", "atorvastatine"),
    allergies=("pénicilline",),
    antecedents=("hypertension artérielle", "syndrome d'apnées du sommeil"),
    intervention="Prothèse totale de hanche", date_intervention="2026-12-11", asa=2,
    mesures=tuple(_constantes(96, 72, 148, 86, 36.6) + _biologie(78, 84, 14)),
))

_ajouter(DossierPatient(
    id="PAT-001", nom="Ben Ammara", prenom="Ali", naissance="1978-07-22", sexe="male", age=48,
    allele1="*1", allele2="*1", laboratoire="Laboratoire de pharmacogénétique, Tunis",
    date_genotypage="2026-10-18",
    comed=(),
    allergies=(),
    antecedents=("tabagisme sevré",),
    intervention="Chirurgie ambulatoire — hernie inguinale",
    date_intervention="2026-12-09", asa=1,
    mesures=tuple(_constantes(99, 64, 124, 78, 36.8) + _biologie(96, 79, 13)),
))

_ajouter(DossierPatient(
    id="PAT-002", nom="Mehrzi", prenom="Ayda", naissance="1989-01-09", sexe="female", age=37,
    allele1="*2x2", allele2="*1", laboratoire="Laboratoire de pharmacogénétique, Tunis",
    date_genotypage="2026-11-20",
    comed=(),
    allergies=("latex",),
    antecedents=("migraine",),
    intervention="Amygdalectomie", date_intervention="2026-12-12", asa=1,
    mesures=tuple(_constantes(98, 70, 112, 70, 36.9) + _biologie(104, 61, 15)),
))

_ajouter(DossierPatient(
    id="PAT-003", nom="Trabelsi", prenom="Mohamed", naissance="1954-05-30", sexe="male", age=72,
    allele1="*4", allele2="*4", laboratoire="Laboratoire de pharmacogénétique, Tunis",
    date_genotypage="2026-11-05",
    comed=("furosemide", "bisoprolol"),
    allergies=(),
    antecedents=("insuffisance rénale chronique stade 4", "insuffisance cardiaque"),
    intervention="Prothèse totale de genou", date_intervention="2026-12-15", asa=3,
    mesures=tuple(_constantes(93, 88, 136, 74, 36.4) + _biologie(26, 71, 18)),
))

_ajouter(DossierPatient(
    id="PAT-004", nom="Gharbi", prenom="Sonia", naissance="1996-11-12", sexe="female", age=30,
    allele1="*1", allele2="*41", laboratoire="Laboratoire de pharmacogénétique, Tunis",
    date_genotypage="2026-11-28",
    comed=("fluoxetine",),
    allergies=(),
    antecedents=("épisode dépressif caractérisé",),
    intervention="Craniotomie programmée", date_intervention="2026-12-18", asa=2,
    mesures=tuple(_constantes(97, 76, 118, 72, 36.7, etco2=38) + _biologie(88, 58, 14)),
))

_ajouter(DossierPatient(
    id="PAT-005", nom="Khelifi", prenom="Nour", naissance="2014-04-03", sexe="female", age=12,
    allele1="*1", allele2="*9",  # *9 absent de la table → phénotype indéterminé
    laboratoire="Laboratoire de pharmacogénétique, Tunis",
    date_genotypage="2026-11-30",
    comed=(),
    allergies=(),
    antecedents=("hypertrophie amygdalienne", "apnées obstructives du sommeil"),
    intervention="Amygdalectomie pédiatrique", date_intervention="2026-12-16", asa=2,
    mesures=tuple(
        _constantes(91, 98, 104, 64, 37.0,
                    spo2_comment="Désaturation nocturne documentée (SAOS).")
        + _biologie(112, 38, 20)
    ),
))


def get_patient(pid: str) -> DossierPatient | None:
    return _PATIENTS.get((pid or "").strip().upper())


def mesure(dossier: DossierPatient, cle: str) -> Mesure | None:
    for m in dossier.mesures:
        if m.cle == cle:
            return m
    return None


def valeur(dossier: DossierPatient, cle: str) -> Any:
    m = mesure(dossier, cle)
    return None if m is None else m.valeur


def dossier_resume(dossier: DossierPatient) -> dict[str, Any]:
    """Dossier complet, annoté par pertinence anesthésique.

    L'interface affiche d'abord `critique`, puis `utile`, et replie `contexte`.
    """
    from .pgx import STRONG_INHIBITORS, diplotype

    score, phenotype = diplotype(dossier.allele1, dossier.allele2)
    inhibiteurs = [m for m in dossier.comed if m.lower() in STRONG_INHIBITORS]

    pharmacogenetique = [
        Mesure("genotype", "Génotype CYP2D6",
               f"{dossier.allele1}/{dossier.allele2}", None, None, "critique", "laboratoire",
               dossier.date_genotypage).to_dict(),
        Mesure("phenotype", "Phénotype CYP2D6",
               phenotype or "Indéterminé", None, None, "critique", "calcul AlertePGx", None,
               None if phenotype else "Allèle absent de la table CPIC : "
               "aucune alerte génétique ne sera émise.").to_dict(),
        Mesure("activity_score", "Activity score",
               score, None, None, "utile", "calcul AlertePGx").to_dict(),
    ]

    traitements = [
        Mesure(f"comed_{i}", m.capitalize(), m, None, None,
               "critique" if m.lower() in STRONG_INHIBITORS else "utile", "dossier",
               None,
               "Inhibiteur puissant du CYP2D6 — phénoconversion possible."
               if m.lower() in STRONG_INHIBITORS else None).to_dict()
        for i, m in enumerate(dossier.comed)
    ]

    return {
        "id": dossier.id,
        "identite": {
            "nom_complet": dossier.nom_complet,
            "nom": dossier.nom,
            "prenom": dossier.prenom,
            "naissance": dossier.naissance,
            "sexe": dossier.sexe,
            "age": dossier.age,
        },
        "intervention": {
            "acte": dossier.intervention,
            "date": dossier.date_intervention,
            "asa": dossier.asa,
        },
        "sections": {
            "pharmacogenetique": pharmacogenetique,
            "traitements_en_cours": traitements,
            "constantes_temps_reel": [
                m.to_dict() for m in dossier.mesures if m.source == "moniteur"
            ],
            "biologie": [
                m.to_dict() for m in dossier.mesures if m.source != "moniteur"
            ],
            "allergies": [
                Mesure(f"allergie_{i}", a.capitalize(), a, None, None, "critique",
                       "dossier").to_dict()
                for i, a in enumerate(dossier.allergies)
            ],
            "antecedents": [
                Mesure(f"atcd_{i}", a.capitalize(), a, None, None, "utile",
                       "dossier").to_dict()
                for i, a in enumerate(dossier.antecedents)
            ],
        },
        "a_surveiller": _points_de_vigilance(dossier, phenotype, inhibiteurs),
        "source_donnees": "Données synthétiques.",
    }


def _points_de_vigilance(dossier, phenotype, inhibiteurs) -> list[str]:
    """Résumé en une ligne de ce qui mérite l'attention avant l'induction."""
    points: list[str] = []
    if phenotype is None:
        points.append(
            f"Phénotype CYP2D6 indéterminé ({dossier.allele1}/{dossier.allele2}) : "
            "aucune alerte génétique possible."
        )
    elif phenotype in ("UM", "PM"):
        libelle = "ultra-rapide" if phenotype == "UM" else "lent"
        points.append(f"Métaboliseur CYP2D6 {libelle} : prodrogues (codéine, tramadol) à éviter.")
    if inhibiteurs:
        points.append(
            "Inhibiteur puissant du CYP2D6 en cours : "
            + ", ".join(inhibiteurs)
            + " — phénoconversion possible."
        )
    spo2 = valeur(dossier, "spo2")
    if spo2 is not None and spo2 < 94:
        points.append(f"SpO2 {spo2} % : risque de dépression respiratoire sous opioïde.")
    dfg = valeur(dossier, "dfg")
    if dfg is not None and dfg < 60:
        points.append(f"DFG {dfg} mL/min/1,73 m² : adaptation posologique à prévoir.")
    if dossier.allergies:
        points.append("Allergies : " + ", ".join(dossier.allergies) + ".")
    return points


def all_patient_ids() -> list[str]:
    return sorted(_PATIENTS)


def roster() -> list[dict[str, Any]]:
    """Programme opératoire : une ligne synthétique par patient.

    Suffisant pour la liste et les vignettes ; le dossier complet n'est
    chargé que lorsque l'anesthésiste ouvre un patient.
    """
    from .pgx import STRONG_INHIBITORS, diplotype

    lignes = []
    for d in sorted(_PATIENTS.values(), key=lambda x: (x.date_intervention, x.nom)):
        score, phenotype = diplotype(d.allele1, d.allele2)
        inhibiteurs = [m for m in d.comed if m.lower() in STRONG_INHIBITORS]
        spo2 = valeur(d, "spo2")
        dfg = valeur(d, "dfg")
        # Niveau de vigilance du programme, indépendant d'une prescription :
        # il signale un dossier à ouvrir en priorité, pas une contre-indication.
        if phenotype is None:
            vigilance = "nc"
        elif phenotype in ("UM", "PM") or (spo2 is not None and spo2 < 92):
            vigilance = "haute"
        elif inhibiteurs or (dfg is not None and dfg < 30):
            vigilance = "moyenne"
        else:
            vigilance = "basse"
        lignes.append({
            "id": d.id,
            "nom_complet": d.nom_complet,
            "age": d.age,
            "sexe": d.sexe,
            "genotype": f"{d.allele1}/{d.allele2}",
            "phenotype": phenotype,
            "activity_score": score,
            "intervention": d.intervention,
            "date_intervention": d.date_intervention,
            "asa": d.asa,
            "spo2": spo2,
            "dfg": dfg,
            "comed": list(d.comed),
            "inhibiteurs": inhibiteurs,
            "vigilance": vigilance,
        })
    return lignes
