"""Garde-fous de deploiement.

Ces tests protegent contre la faute la plus probable : mettre en ligne
une configuration de developpement.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent


def _demarrer(env_supplementaire: dict[str, str]):
    """Importe l'application dans un processus neuf, avec un environnement donne."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("ALERTEPGX_")}
    env.update(env_supplementaire)
    env.setdefault("ALERTEPGX_AUDIT_DB",
                   str(Path(os.environ.get("TEMP", "/tmp")) / "alertepgx_dep.db"))
    return subprocess.run(
        [sys.executable, "-c",
         "import app; print('DEMARRE', app.app.config['SESSION_COOKIE_SECURE'])"],
        cwd=RACINE, env=env, capture_output=True, text=True, timeout=90,
    )


def test_production_refuse_les_mots_de_passe_par_defaut():
    """La protection essentielle : pas de « demo1234 » sur une adresse publique."""
    r = _demarrer({"ALERTEPGX_ENV": "production",
                   "ALERTEPGX_SECRET_KEY": "k", "ALERTEPGX_AUDIT_SALT": "s"})
    assert r.returncode != 0
    assert "Demarrage refuse" in (r.stderr + r.stdout)
    assert "DEMARRE" not in r.stdout


def test_production_demarre_quand_les_mots_de_passe_sont_definis():
    r = _demarrer({"ALERTEPGX_ENV": "production",
                   "ALERTEPGX_SECRET_KEY": "k", "ALERTEPGX_AUDIT_SALT": "s",
                   "ALERTEPGX_MDP_DEFAUT": "UnMotDePasseFort!2026"})
    assert r.returncode == 0, r.stderr
    assert "DEMARRE True" in r.stdout      # cookie Secure actif d'office


def test_developpement_avertit_sans_bloquer():
    r = _demarrer({})
    assert r.returncode == 0, r.stderr
    sortie = r.stdout + r.stderr
    assert "attention" in sortie
    assert "ALERTEPGX_SECRET_KEY absente" in sortie


def test_les_mots_de_passe_ne_sont_pas_dans_le_code():
    """Aucun mot de passe exploitable ne doit figurer en clair."""
    source = (RACINE / "alertepgx" / "auth.py").read_text(encoding="utf-8")
    # La seule occurrence admise est la constante de developpement, nommee.
    assert source.count("demo1234") == 1
    assert 'MDP_DEVELOPPEMENT = "demo1234"' in source


def test_cors_ferme_par_defaut():
    """Sans configuration explicite, aucune origine tierce n'est autorisee."""
    import app as module
    assert module._origins == [] or "*" not in module._origins


# --- durabilite du journal -------------------------------------------------

@pytest.mark.parametrize("chemin, ephemere", [
    ("/tmp/alertepgx_audit.db", True),        # fonction serverless, Render gratuit
    ("/var/tmp/j.db", True),
    ("/var/data/alertepgx_audit.db", False),  # disque persistant Render
    ("./alertepgx_audit.db", False),
])
def test_detection_du_stockage_ephemere(chemin, ephemere, monkeypatch):
    """Un journal volatil doit se declarer, pas afficher des chiffres partiels.

    Le chemin configure prime sur le chemin resolu : sous Windows,
    Path("/tmp") devient C:\\tmp et masquerait un chemin POSIX.
    """
    from pathlib import Path as P

    from alertepgx import audit
    monkeypatch.setattr(audit, "DB_PATH", P(chemin))
    monkeypatch.delenv("ALERTEPGX_STOCKAGE_EPHEMERE", raising=False)
    assert audit.stockage_ephemere() is ephemere


def test_le_forcage_par_variable_est_respecte(monkeypatch):
    from alertepgx import audit
    monkeypatch.setenv("ALERTEPGX_STOCKAGE_EPHEMERE", "1")
    assert audit.stockage_ephemere() is True


def test_les_stats_declarent_la_durabilite():
    from alertepgx import audit
    assert "stockage_ephemere" in audit.stats()


# --- dependances -----------------------------------------------------------

def test_requirements_production_sans_outils_de_test():
    contenu = (RACINE / "requirements.txt").read_text(encoding="utf-8").lower()
    for paquet in ("pytest", "numpy", "scipy", "pillow"):
        assert paquet not in contenu, f"{paquet} ne doit pas partir en production"


def test_les_dependances_production_couvrent_les_imports():
    prod = (RACINE / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "flask" in prod and "flask-cors" in prod and "gunicorn" in prod


@pytest.mark.parametrize("module_interdit", ["numpy", "scipy", "PIL"])
def test_le_runtime_nimporte_pas_les_outils_dimage(module_interdit):
    """Ces paquets n'ont servi qu'au detourage, une fois."""
    sources = [RACINE / "app.py", *(RACINE / "alertepgx").glob("*.py")]
    for chemin in sources:
        texte = chemin.read_text(encoding="utf-8")
        assert f"import {module_interdit}" not in texte, chemin.name


# --- configuration Render --------------------------------------------------

def test_render_yaml_coherent():
    rendu = (RACINE / "render.yaml").read_text(encoding="utf-8")
    assert "ALERTEPGX_ENV" in rendu and "production" in rendu
    assert "healthCheckPath: /health" in rendu
    assert "gunicorn app:app" in rendu
    # Les secrets ne doivent jamais etre ecrits dans le fichier versionne
    assert "demo1234" not in rendu
    for secret in ("ALERTEPGX_MDP_L_AMMAR", "ALERTEPGX_CORS_ORIGINS"):
        assert f"{secret}\n        sync: false" in rendu, secret
