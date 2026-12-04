"""Messagerie HL7 v2.5.1 — compte rendu de génotypage (ORU^R01).

C'est le segment amont de la chaîne : le laboratoire de pharmacogénétique
transmet le résultat CYP2D6 au DMI. Le format n'est pas un artifice de
démonstration — un compte rendu de biologie circule en HL7 v2 dans la
quasi-totalité des établissements, et c'est la seule partie de la chaîne
que le banc de test IHE Gazelle sait valider (son validateur couvre
HL7 v2.x et v3, pas FHIR R4).

    Laboratoire ──ORU^R01──> DMI ──FHIR R4──> AlertePGx ──CDS Hooks──> prescripteur

Deux sens sont implémentés :
  - `construire_oru` : émission, pour validation externe et pour alimenter
    un DMI de test ;
  - `analyser_oru` : réception, pour que le DMI extraie réellement le
    diplotype du message au lieu de le supposer.

Règles d'encodage (HL7 v2.5.1, chapitre 2) : séparateur de champ « | »,
de composant « ^ », de répétition « ~ », d'échappement « \\ », de
sous-composant « & ». **Les segments se terminent par un retour chariot
seul (CR, 0x0D)**, jamais CRLF : un validateur rejette l'un pour l'autre.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .ehr import DossierPatient
from .pgx import diplotype
from .terminology import CYP2D6_HGNC

# --- séparateurs et encodage ---------------------------------------------
CHAMP = "|"
COMPOSANT = "^"
REPETITION = "~"
ECHAPPEMENT = "\\"
SOUS_COMPOSANT = "&"
CARACTERES_ENCODAGE = "^~\\&"
FIN_SEGMENT = "\r"          # CR seul — exigence du standard

VERSION = "2.5.1"
APPLICATION_LABO = "LABO-PGX"
ETABLISSEMENT_LABO = "ISTMT"
APPLICATION_DMI = "DMI"
ETABLISSEMENT_DMI = "CHU-TUNIS"

# Codes d'observation (cohérents avec la couche FHIR)
LN = "LN"
OBS_GENE = ("48018-6", "Gene studied", LN)
OBS_GENOTYPE = ("84413-4", "Genotype display name", LN)       # PROVISOIRE
OBS_PHENOTYPE = ("53040-2", "Genetic variation's effect on drug metabolism", LN)
OBS_PANEL = ("51969-4", "Genetic analysis summary report", LN)  # PROVISOIRE
OBS_SCORE = ("ACTSCORE", "Activity score CYP2D6", "L")          # code local
SPECIMEN_SANG = ("119297000", "Blood specimen", "SCT")

PHENOTYPE_LIBELLE = {
    "UM": "Ultrarapid metabolizer",
    "NM": "Normal metabolizer",
    "IM": "Intermediate metabolizer",
    "PM": "Poor metabolizer",
}
SEXE_HL7 = {"male": "M", "female": "F", "other": "O", "unknown": "U"}


def echapper(valeur: Any) -> str:
    """Échappe les séparateurs dans une valeur (HL7 v2.5.1 §2.7).

    L'antislash se traite en premier, sinon les séquences produites par les
    remplacements suivants seraient elles-mêmes ré-échappées.
    """
    texte = "" if valeur is None else str(valeur)
    return (texte.replace("\\", "\\E\\")
                 .replace("|", "\\F\\")
                 .replace("^", "\\S\\")
                 .replace("~", "\\R\\")
                 .replace("&", "\\T\\"))


def desechapper(texte: str) -> str:
    remplacements = {"\\F\\": "|", "\\S\\": "^", "\\R\\": "~",
                     "\\T\\": "&", "\\E\\": "\\"}
    for sequence, caractere in remplacements.items():
        texte = texte.replace(sequence, caractere)
    return texte


def _composants(*valeurs: Any) -> str:
    """Assemble des composants, sans séparateurs de fin inutiles."""
    parts = [echapper(v) for v in valeurs]
    while parts and parts[-1] == "":
        parts.pop()
    return COMPOSANT.join(parts)


def _segment(nom: str, champs: list[str]) -> str:
    ligne = CHAMP.join([nom, *champs])
    return ligne.rstrip(CHAMP)


def horodatage(moment: datetime | None = None) -> str:
    """HL7 DTM : AAAAMMJJHHMMSS."""
    return (moment or datetime.now()).strftime("%Y%m%d%H%M%S")


def _date_hl7(iso: str) -> str:
    """« 1961-03-14 » -> « 19610314 »."""
    return (iso or "").replace("-", "")[:8]


# --------------------------------------------------------------------------
# Émission
# --------------------------------------------------------------------------

def construire_oru(dossier: DossierPatient, *,
                   identifiant_message: str | None = None,
                   moment: datetime | None = None,
                   type_traitement: str = "T") -> str:
    """Compte rendu de génotypage CYP2D6 en ORU^R01.

    `type_traitement` : « T » (test) par défaut — les données sont
    synthétiques, l'annoncer dans MSH-11 est la position honnête.
    Un flux réel porterait « P ».
    """
    maintenant = horodatage(moment)
    control_id = identifiant_message or f"PGX{maintenant}"
    score, phenotype = diplotype(dossier.allele1, dossier.allele2)
    date_analyse = _date_hl7(dossier.date_genotypage)

    segments: list[str] = []

    # MSH — MSH-1 est le séparateur lui-même, MSH-2 les caractères d'encodage,
    # d'où la construction littérale de l'en-tête.
    msh = (f"MSH{CHAMP}{CARACTERES_ENCODAGE}{CHAMP}"
           + CHAMP.join([
               echapper(APPLICATION_LABO),        # MSH-3  application émettrice
               echapper(ETABLISSEMENT_LABO),      # MSH-4  établissement émetteur
               echapper(APPLICATION_DMI),         # MSH-5  application réceptrice
               echapper(ETABLISSEMENT_DMI),       # MSH-6  établissement récepteur
               maintenant,                        # MSH-7  date du message
               "",                                # MSH-8  sécurité
               _composants("ORU", "R01", "ORU_R01"),   # MSH-9  type de message
               echapper(control_id),              # MSH-10 identifiant de contrôle
               type_traitement,                   # MSH-11 type de traitement
               VERSION,                           # MSH-12 version
               "", "", "", "",                    # MSH-13..16
               "",                                # MSH-17 pays
               "UNICODE UTF-8",                   # MSH-18 jeu de caractères
           ]))
    segments.append(msh.rstrip(CHAMP))

    # PID — identification du patient
    segments.append(_segment("PID", [
        "1",                                                  # PID-1
        "",                                                   # PID-2 (déprécié)
        _composants(dossier.id, "", "", "ALERTEPGX", "MR"),   # PID-3 identifiants
        "",                                                   # PID-4 (déprécié)
        _composants(dossier.nom, dossier.prenom),             # PID-5 nom
        "",                                                   # PID-6
        _date_hl7(dossier.naissance),                         # PID-7 naissance
        SEXE_HL7.get(dossier.sexe, "U"),                      # PID-8 sexe
    ]))

    # ORC — contrôle de la demande
    segments.append(_segment("ORC", [
        "RE",                                     # ORC-1 observations suivent
        echapper(f"ORD-{dossier.id}"),            # ORC-2 n° demandeur
        echapper(f"LAB-{dossier.id}"),            # ORC-3 n° exécutant
    ]))

    # OBR — demande d'analyse
    segments.append(_segment("OBR", [
        "1",                                      # OBR-1
        echapper(f"ORD-{dossier.id}"),            # OBR-2
        echapper(f"LAB-{dossier.id}"),            # OBR-3
        _composants(*OBS_PANEL),                  # OBR-4 analyse demandée
        "", "",                                   # OBR-5, OBR-6
        date_analyse,                             # OBR-7 date d'observation
        "", "", "", "", "", "", "",               # OBR-8..14
        _composants(*SPECIMEN_SANG),              # OBR-15 source du prélèvement
        "", "", "", "", "", "", "",               # OBR-16..22
        "", "",                                   # OBR-23, OBR-24
        "F",                                      # OBR-25 résultat définitif
    ]))

    # OBX — les résultats, un par observation
    observations: list[tuple[str, tuple[str, str, str], str]] = [
        ("CWE", OBS_GENE, _composants(CYP2D6_HGNC, "CYP2D6", "HGNC")),
        ("ST", OBS_GENOTYPE, echapper(f"{dossier.allele1}/{dossier.allele2}")),
    ]
    if score is not None:
        observations.append(("NM", OBS_SCORE, echapper(f"{score:g}")))
    if phenotype is not None:
        observations.append((
            "CWE", OBS_PHENOTYPE,
            _composants(phenotype, PHENOTYPE_LIBELLE[phenotype], "L"),
        ))

    for rang, (type_valeur, code, valeur) in enumerate(observations, start=1):
        segments.append(_segment("OBX", [
            str(rang),                            # OBX-1
            type_valeur,                          # OBX-2 type de donnée
            _composants(*code),                   # OBX-3 identifiant d'observation
            "1",                                  # OBX-4 sous-identifiant
            valeur,                               # OBX-5 valeur
            "", "",                               # OBX-6 unités, OBX-7 bornes
            "", "", "",                           # OBX-8..10
            "F",                                  # OBX-11 statut définitif
            "", "",                               # OBX-12, OBX-13
            date_analyse,                         # OBX-14 date d'observation
            "",                                   # OBX-15
            "",                                   # OBX-16 responsable
            "",                                   # OBX-17 méthode
        ]))

    if phenotype is None:
        segments.append(_segment("NTE", [
            "1", "L",
            echapper("Allele hors table CPIC : phenotype indetermine. "
                     "Aucune interpretation pharmacogenetique possible."),
        ]))
    else:
        segments.append(_segment("NTE", [
            "1", "L",
            echapper("Traduction genotype-phenotype selon le consensus "
                     "CPIC/DPWG 2020."),
        ]))

    # SPM — prélèvement
    segments.append(_segment("SPM", [
        "1",                                      # SPM-1
        echapper(f"SPEC-{dossier.id}"),           # SPM-2 identifiant
        "",                                       # SPM-3
        _composants(*SPECIMEN_SANG),              # SPM-4 type de prélèvement
    ]))

    return FIN_SEGMENT.join(segments) + FIN_SEGMENT


# --------------------------------------------------------------------------
# Réception
# --------------------------------------------------------------------------

@dataclass
class ResultatLabo:
    """Ce que le DMI extrait du message, avant toute interprétation."""

    patient_id: str | None = None
    nom: str | None = None
    prenom: str | None = None
    naissance: str | None = None
    sexe: str | None = None
    gene: str | None = None
    diplotype: str | None = None
    allele1: str | None = None
    allele2: str | None = None
    phenotype_transmis: str | None = None
    activity_score: float | None = None
    date_analyse: str | None = None
    control_id: str | None = None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if v not in (None, [])}


class MessageInvalide(ValueError):
    """Le message n'est pas un ORU^R01 exploitable."""


_DIPLOTYPE = re.compile(r"^\s*(\*\d+(?:x\d+)?)\s*/\s*(\*\d+(?:x\d+)?)\s*$")


def _champs(segment: str) -> list[str]:
    return segment.split(CHAMP)


def _composant(champ: str, index: int) -> str:
    parts = champ.split(COMPOSANT)
    return desechapper(parts[index]) if index < len(parts) else ""


def analyser_oru(message: str) -> ResultatLabo:
    """Extrait le résultat de génotypage d'un ORU^R01.

    Tolère CRLF et LF en entrée — un fichier ayant transité par un éditeur
    Windows arrive souvent ainsi — mais l'émission reste en CR strict.
    """
    if not message or not message.lstrip().startswith("MSH"):
        raise MessageInvalide("Le message ne commence pas par un segment MSH.")

    normalise = message.replace("\r\n", "\r").replace("\n", "\r")
    segments = [s for s in normalise.split(FIN_SEGMENT) if s.strip()]
    resultat = ResultatLabo()

    entete = _champs(segments[0])
    # MSH-1 étant le séparateur, MSH-n se lit à l'indice n-1.
    type_message = entete[8] if len(entete) > 8 else ""
    if not type_message.startswith("ORU"):
        raise MessageInvalide(f"Type de message non géré : « {type_message} ».")
    resultat.control_id = entete[9] if len(entete) > 9 else None

    for segment in segments[1:]:
        champs = _champs(segment)
        nom = champs[0]

        if nom == "PID":
            if len(champs) > 3:
                resultat.patient_id = _composant(champs[3], 0) or None
            if len(champs) > 5:
                resultat.nom = _composant(champs[5], 0) or None
                resultat.prenom = _composant(champs[5], 1) or None
            if len(champs) > 7 and champs[7]:
                brut = champs[7]
                resultat.naissance = (f"{brut[0:4]}-{brut[4:6]}-{brut[6:8]}"
                                      if len(brut) >= 8 else brut)
            if len(champs) > 8:
                resultat.sexe = champs[8] or None

        elif nom == "OBX":
            if len(champs) <= 5:
                continue
            code = _composant(champs[3], 0)
            valeur = champs[5]
            if code == OBS_GENE[0]:
                resultat.gene = _composant(valeur, 1) or _composant(valeur, 0)
            elif code == OBS_GENOTYPE[0]:
                texte = desechapper(valeur).replace("CYP2D6", "").strip()
                resultat.diplotype = texte or None
                trouve = _DIPLOTYPE.match(texte)
                if trouve:
                    resultat.allele1, resultat.allele2 = trouve.groups()
            elif code == OBS_PHENOTYPE[0]:
                resultat.phenotype_transmis = _composant(valeur, 0) or None
            elif code == OBS_SCORE[0]:
                try:
                    resultat.activity_score = float(desechapper(valeur))
                except ValueError:
                    pass
            if len(champs) > 14 and champs[14] and not resultat.date_analyse:
                brut = champs[14]
                resultat.date_analyse = (f"{brut[0:4]}-{brut[4:6]}-{brut[6:8]}"
                                         if len(brut) >= 8 else brut)

        elif nom == "NTE" and len(champs) > 3 and champs[3]:
            resultat.notes.append(desechapper(champs[3]))

    if resultat.patient_id is None:
        raise MessageInvalide("Segment PID absent ou sans identifiant patient.")
    return resultat


# --------------------------------------------------------------------------
# Accusé de réception
# --------------------------------------------------------------------------

def construire_ack(control_id: str | None, *, code: str = "AA",
                   texte: str | None = None,
                   moment: datetime | None = None) -> str:
    """ACK^R01. `code` : AA (accepté), AE (erreur), AR (rejeté)."""
    maintenant = horodatage(moment)
    msh = (f"MSH{CHAMP}{CARACTERES_ENCODAGE}{CHAMP}"
           + CHAMP.join([
               echapper(APPLICATION_DMI), echapper(ETABLISSEMENT_DMI),
               echapper(APPLICATION_LABO), echapper(ETABLISSEMENT_LABO),
               maintenant, "",
               _composants("ACK", "R01", "ACK"),
               echapper(f"ACK{maintenant}"),
               "T", VERSION, "", "", "", "", "", "UNICODE UTF-8",
           ])).rstrip(CHAMP)
    msa = _segment("MSA", [code, echapper(control_id or ""),
                           echapper(texte or "")])
    return msh + FIN_SEGMENT + msa + FIN_SEGMENT
