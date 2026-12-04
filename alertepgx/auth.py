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


# Comptes du prototype. En production, ce magasin est remplacé par
# l'annuaire de l'établissement (LDAP / OIDC).
#
# Les mots de passe ne sont jamais écrits ici : chacun se lit dans
# l'environnement, sous ALERTEPGX_MDP_<IDENTIFIANT> (points et tirets
# remplacés par des soulignés), à défaut ALERTEPGX_MDP_DEFAUT.
# Sans configuration, un mot de passe de développement est utilisé et
# l'application le signale au démarrage : il ne doit jamais atteindre
# une adresse publique.
MDP_DEVELOPPEMENT = "demo1234"

_COMPTES = [
    ("l.ammar", "Dr Lina Ammar", "anesthesiste"),
    ("e.benbrika", "Emna Ben Brika", "iade"),
    ("pharmacie", "Pharmacie hospitalière", "pharmacien"),
]


def _variable_env(identifiant: str) -> str:
    return "ALERTEPGX_MDP_" + identifiant.upper().replace(".", "_").replace("-", "_")


def _mot_de_passe(identifiant: str) -> tuple[str, bool]:
    """(mot de passe, est_le_defaut_de_developpement)."""
    depuis_env = (os.environ.get(_variable_env(identifiant))
                  or os.environ.get("ALERTEPGX_MDP_DEFAUT"))
    if depuis_env:
        return depuis_env, False
    return MDP_DEVELOPPEMENT, True


_UTILISATEURS: dict[str, Utilisateur] = {}
comptes_non_configures: list[str] = []

for _ident, _nom, _role in _COMPTES:
    _mdp, _defaut = _mot_de_passe(_ident)
    if _defaut:
        comptes_non_configures.append(_ident)
    _UTILISATEURS[_ident] = Utilisateur(_ident, _nom, _role, hash_password(_mdp))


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


def identifiants_connus() -> list[str]:
    """Identifiants enregistrés (sans les mots de passe) — usage administratif."""
    return sorted(_UTILISATEURS)
