"""Authentification et rôles.

Le périmètre fonctionnel distingue explicitement deux soignants :

  - le **médecin anesthésiste**, responsable de la prise en charge
    péri-opératoire : il décide la stratégie anesthésique ;
  - l'**infirmier anesthésiste (IADE)**, collaborateur direct : il prépare et
    surveille, mais ne décide pas de la stratégie.

Cette distinction est portée ici par les permissions : l'IADE consulte les
dossiers et le journal, et peut lancer une évaluation, mais ne peut pas
clore une alerte en l'outrepassant — cette décision engage le prescripteur.

Mise en œuvre : mots de passe hachés par PBKDF2-HMAC-SHA256 (hashlib de la
bibliothèque standard), session signée côté serveur par Flask.
Pour un déploiement réel, remplacer ce magasin en mémoire par l'annuaire
de l'établissement (LDAP / OIDC) et viser une authentification forte.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from dataclasses import dataclass
from functools import wraps
from typing import Any, Callable, Literal

from flask import jsonify, session

Role = Literal["anesthesiste", "iade", "pharmacien"]

# Permissions par rôle. Un rôle absent n'a aucun droit.
PERMISSIONS: dict[Role, frozenset[str]] = {
    # Décide la stratégie anesthésique : tous les droits cliniques.
    "anesthesiste": frozenset({
        "patient:lire", "evaluation:lancer", "alerte:decider", "journal:lire",
    }),
    # Prépare et surveille, sous la responsabilité du médecin.
    "iade": frozenset({
        "patient:lire", "evaluation:lancer", "journal:lire",
    }),
    # Valide les prescriptions et suit les indicateurs ; pas d'acte clinique.
    "pharmacien": frozenset({
        "patient:lire", "journal:lire",
    }),
}

ROLE_LIBELLE: dict[Role, str] = {
    "anesthesiste": "Médecin anesthésiste-réanimateur",
    "iade": "Infirmier anesthésiste (IADE)",
    "pharmacien": "Pharmacien hospitalier",
}

_ITERATIONS = 240_000


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _ITERATIONS)
    return f"pbkdf2_sha256${_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iterations, salt_hex, digest_hex = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        computed = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations)
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(computed.hex(), digest_hex)


@dataclass(frozen=True)
class Utilisateur:
    identifiant: str
    nom: str
    role: Role
    mot_de_passe: str  # empreinte, jamais le mot de passe en clair

    def to_dict(self) -> dict[str, Any]:
        return {
            "identifiant": self.identifiant,
            "nom": self.nom,
            "role": self.role,
            "role_libelle": ROLE_LIBELLE[self.role],
            "permissions": sorted(PERMISSIONS[self.role]),
        }


# Comptes de démonstration. Les mots de passe sont hachés au démarrage ;
# en production, ce magasin est remplacé par l'annuaire de l'établissement.
_COMPTES_DEMO = [
    ("l.ammar", "Dr Lina Ammar", "anesthesiste", "demo1234"),
    ("e.benbrika", "Emna Ben Brika", "iade", "demo1234"),
    ("pharmacie", "Pharmacie hospitalière", "pharmacien", "demo1234"),
]

_UTILISATEURS: dict[str, Utilisateur] = {
    ident: Utilisateur(ident, nom, role, hash_password(mdp))
    for ident, nom, role, mdp in _COMPTES_DEMO
}


def authentifier(identifiant: str, mot_de_passe: str) -> Utilisateur | None:
    """Vérifie un couple identifiant / mot de passe.

    Le hachage est calculé même pour un identifiant inconnu : sans cela, le
    temps de réponse révélerait quels comptes existent.
    """
    utilisateur = _UTILISATEURS.get((identifiant or "").strip().lower())
    reference = utilisateur.mot_de_passe if utilisateur else hash_password("—")
    valide = verify_password(mot_de_passe or "", reference)
    return utilisateur if (utilisateur and valide) else None


def ouvrir_session(utilisateur: Utilisateur) -> None:
    session.clear()
    session["utilisateur"] = utilisateur.identifiant
    session["jeton"] = secrets.token_urlsafe(16)
    session.permanent = True


def fermer_session() -> None:
    session.clear()


def utilisateur_courant() -> Utilisateur | None:
    ident = session.get("utilisateur")
    return _UTILISATEURS.get(ident) if ident else None


def a_le_droit(utilisateur: Utilisateur | None, permission: str) -> bool:
    return bool(utilisateur) and permission in PERMISSIONS[utilisateur.role]


def exige(permission: str) -> Callable:
    """Décorateur de route : exige une permission.

    401 si la session est absente, 403 si le rôle ne porte pas la permission —
    la distinction compte pour le client, qui doit rediriger ou expliquer.
    """
    def decorateur(vue: Callable) -> Callable:
        @wraps(vue)
        def enveloppe(*args, **kwargs):
            utilisateur = utilisateur_courant()
            if utilisateur is None:
                return jsonify({"error": "Authentification requise.",
                                "code": "non_authentifie"}), 401
            if not a_le_droit(utilisateur, permission):
                return jsonify({
                    "error": f"Action réservée : votre rôle "
                             f"({ROLE_LIBELLE[utilisateur.role]}) ne permet pas « {permission} ».",
                    "code": "droit_insuffisant",
                }), 403
            return vue(*args, **kwargs)
        return enveloppe
    return decorateur


def comptes_demo() -> list[dict[str, str]]:
    """Comptes affichés sur l'écran de connexion du prototype."""
    return [
        {"identifiant": ident, "nom": nom, "role": role,
         "role_libelle": ROLE_LIBELLE[role], "mot_de_passe": mdp}
        for ident, nom, role, mdp in _COMPTES_DEMO
    ]
