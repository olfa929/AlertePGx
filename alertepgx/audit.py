"""Journal d'audit : traÃ§abilitÃ© des alertes, sans donnÃ©e de santÃ©.

Principe retenu dans l'architecture : Â« aucun stockage de donnÃ©es patient ;
journal des appels (alerte acceptÃ©e ou outrepassÃ©e) Â».

On n'enregistre donc jamais le nom, le gÃ©notype ni les constantes.
L'identifiant patient est pseudonymisÃ© par HMAC-SHA256 avec un sel de
service : deux Ã©valuations du mÃªme patient restent corrÃ©lables pour l'audit,
mais l'identifiant d'origine n'est pas reconstituable depuis le journal.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import sqlite3
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DB_PATH = Path(os.environ.get("ALERTEPGX_AUDIT_DB", "alertepgx_audit.db"))
# Sans disque persistant (offre gratuite Render, conteneur ephemere), le
# journal repart a zero a chaque redemarrage. C'est acceptable pour une
# demonstration, pas pour un usage reel : une base geree est alors requise.
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

# En production, ALERTEPGX_AUDIT_SALT doit Ãªtre fourni par l'environnement :
# un sel Ã©phÃ©mÃ¨re rendrait le journal non corrÃ©lable entre deux redÃ©marrages.
_SALT = os.environ.get("ALERTEPGX_AUDIT_SALT", "").encode() or os.urandom(32)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS alerts_log (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    horodatage    TEXT    NOT NULL,
    praticien     TEXT,
    patient_pseudo TEXT   NOT NULL,
    medicament    TEXT    NOT NULL,
    niveau_alerte TEXT    NOT NULL,
    regles        TEXT    NOT NULL,
    decision      TEXT
);
CREATE INDEX IF NOT EXISTS idx_alerts_horodatage ON alerts_log (horodatage);
"""


def pseudonymize(patient_id: str) -> str:
    return hmac.new(_SALT, (patient_id or "").strip().upper().encode(),
                    hashlib.sha256).hexdigest()[:32]


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _connect() as conn:
        conn.executescript(_SCHEMA)


def log_alert(patient_id: str, drug: str, level: str, rule_codes: list[str],
              practitioner: str | None = None, decision: str | None = None) -> int:
    """Enregistre une Ã©valuation. `decision` : Â« acceptee Â» | Â« outrepassee Â» | None."""
    with _connect() as conn:
        cur = conn.execute(
            "INSERT INTO alerts_log "
            "(horodatage, praticien, patient_pseudo, medicament, niveau_alerte, regles, decision) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                datetime.now(UTC).isoformat(timespec="seconds"),
                practitioner,
                pseudonymize(patient_id),
                drug.strip().lower(),
                level,
                ",".join(rule_codes),
                decision,
            ),
        )
        return int(cur.lastrowid or 0)


def set_decision(entry_id: int, decision: str) -> bool:
    with _connect() as conn:
        cur = conn.execute("UPDATE alerts_log SET decision = ? WHERE id = ?",
                           (decision, entry_id))
        return cur.rowcount > 0


def recent(limit: int = 50) -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM alerts_log ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def stockage_ephemere() -> bool:
    """Le journal survit-il au redÃ©marrage, et est-il partagÃ© ?

    Faux dÃ¨s que la base vit dans un rÃ©pertoire temporaire : c'est le cas
    d'une fonction serverless (Vercel) et d'un conteneur sans disque
    persistant. Les Ã©critures rÃ©ussissent, mais elles sont locales Ã 
    l'instance et perdues Ã  l'arrÃªt â€” le dire vaut mieux que d'afficher
    un journal partiel sans prÃ©venir.
    """
    if os.environ.get("ALERTEPGX_STOCKAGE_EPHEMERE") == "1":
        return True
    # Le chemin tel qu'il a ete configure : sous Windows, Path("/tmp")
    # se resout en C:\tmp, ce qui masquerait un chemin POSIX.
    brut = str(DB_PATH).replace("\\", "/")
    if brut.startswith(("/tmp/", "/var/tmp/")):
        return True
    try:
        temporaire = Path(tempfile.gettempdir()).resolve()
        return temporaire in DB_PATH.resolve().parents
    except OSError:
        return False


def stats() -> dict[str, Any]:
    """Indicateurs d'usage : volume par niveau, taux d'outrepassement."""
    with _connect() as conn:
        par_niveau = {
            r["niveau_alerte"]: r["n"]
            for r in conn.execute(
                "SELECT niveau_alerte, COUNT(*) AS n FROM alerts_log GROUP BY niveau_alerte"
            )
        }
        total = conn.execute("SELECT COUNT(*) AS n FROM alerts_log").fetchone()["n"]
        outrepassees = conn.execute(
            "SELECT COUNT(*) AS n FROM alerts_log WHERE decision = 'outrepassee'"
        ).fetchone()["n"]
    return {
        "total": total,
        "par_niveau": par_niveau,
        "outrepassees": outrepassees,
        "taux_outrepassement": round(outrepassees / total, 3) if total else 0.0,
        "stockage_ephemere": stockage_ephemere(),
    }
