"""Point d'entree Vercel.

Vercel execute l'application comme une fonction serverless : il detecte la
variable WSGI `app` dans ce module et lui transmet chaque requete. Il n'y a
ni gunicorn ni processus persistant.

Deux consequences assumees :

1. **Le systeme de fichiers est en lecture seule**, hors `/tmp`. Le journal
   d'audit doit donc s'ecrire dans `/tmp`, fixe ici par defaut.

2. **Chaque invocation peut atterrir sur une instance differente**, et `/tmp`
   n'est pas partage entre elles. Le journal d'audit devient donc local a
   une instance et volatil : la page Journal peut n'afficher qu'une partie
   des evaluations, voire aucune. Pour un journal fiable il faut une base
   geree (voir DEPLOIEMENT.md).

Le moteur de regles, les ressources FHIR, les messages HL7 v2 et les cartes
CDS Hooks ne sont pas concernes : ils sont sans etat.
"""

import os
import sys
from pathlib import Path

# La racine du depot doit etre importable : `api/` est un sous-dossier.
RACINE = Path(__file__).resolve().parent.parent
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

# Seul /tmp est inscriptible sur une fonction serverless.
os.environ.setdefault("ALERTEPGX_AUDIT_DB", "/tmp/alertepgx_audit.db")
os.environ.setdefault("ALERTEPGX_ENV", "production")

from app import app  # noqa: E402  (apres la preparation du chemin)

# Nom attendu par le runtime Python de Vercel.
application = app
