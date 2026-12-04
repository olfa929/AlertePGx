# Déploiement

Cible : **Render** (plan gratuit), conformément à la feuille de route du projet.
`render.yaml` est prêt ; il ne contient aucun secret.

---

## 1. Avant de mettre en ligne

L'application **refuse de démarrer en production** si un mot de passe de
développement est encore actif. Ce n'est pas un avertissement que l'on peut
ignorer : le démarrage échoue avec un message explicite.

Trois variables sont indispensables, les autres ont une valeur sûre par défaut.

| Variable | Rôle | Si absente |
|---|---|---|
| `ALERTEPGX_ENV` | `production` | Cookies non `Secure`, garde-fous inactifs |
| `ALERTEPGX_MDP_DEFAUT` | Mot de passe des comptes | **Démarrage refusé** |
| `ALERTEPGX_SECRET_KEY` | Signature des sessions | Sessions perdues à chaque redéploiement |
| `ALERTEPGX_AUDIT_SALT` | Pseudonymisation du journal | Journal non corrélable entre redémarrages |
| `ALERTEPGX_CORS_ORIGINS` | Origines tierces, séparées par des virgules | Aucune — l'interface est servie par le même domaine |
| `ALERTEPGX_AUDIT_DB` | Chemin du journal | `alertepgx_audit.db` dans le dossier courant |

Pour des mots de passe distincts par compte, utiliser
`ALERTEPGX_MDP_L_AMMAR`, `ALERTEPGX_MDP_E_BENBRIKA`, `ALERTEPGX_MDP_PHARMACIE`.
Ils priment sur `ALERTEPGX_MDP_DEFAUT`.

---

## 2. Déployer sur Render

```bash
# 1. publier le dépôt
gh repo create AlertePGx --private --source=. --remote=origin --push

# 2. sur render.com : New > Blueprint, choisir le dépôt
#    Render lit render.yaml et crée le service.

# 3. renseigner les variables marquées « sync: false » dans le tableau
#    de bord Render (elles ne sont volontairement pas dans le fichier) :
#      ALERTEPGX_MDP_L_AMMAR
#      ALERTEPGX_MDP_E_BENBRIKA
#      ALERTEPGX_MDP_PHARMACIE
#      ALERTEPGX_CORS_ORIGINS   (laisser vide si l'interface est servie ici)
#
#    SECRET_KEY et AUDIT_SALT sont générés par Render (generateValue).
```

Vérifier ensuite :

```bash
curl https://<votre-service>.onrender.com/health
curl https://<votre-service>.onrender.com/fhir/metadata
```

`/health` doit répondre `{"status":"ok", ...}`. S'il répond 502, consulter les
logs Render : un démarrage refusé pour mot de passe par défaut y est écrit
en clair.

---

## 3. Limites du plan gratuit

| Limite | Conséquence | Contournement |
|---|---|---|
| Pas de disque persistant | Le journal d'audit repart à zéro à chaque redémarrage | Offre payante + bloc `disk` de `render.yaml`, ou base gérée |
| Mise en veille après inactivité | Première requête lente (~30 s) | Réveiller le service avant une démonstration |
| Conteneur éphémère | Rien d'écrit sur disque ne survit | Ne jamais y stocker de donnée utile |

Pour une soutenance : **ouvrir l'URL quelques minutes avant**, le temps que le
service sorte de veille.

---

## 4. Ce qui est volontairement absent

Ce déploiement convient à une démonstration, **pas à un usage clinique**.
Manquent, et ce n'est pas un oubli :

- **Hébergement de données de santé.** Les données sont synthétiques ; de
  vraies données imposeraient un hébergement agréé et l'autorisation INPDP.
- **Authentification forte et annuaire.** Le magasin de comptes est local ;
  un établissement utiliserait LDAP ou OIDC.
- **Journal d'audit durable.** Voir ci-dessus.
- **Chiffrement au repos.** SQLite en clair dans le conteneur.
- **Sauvegarde, supervision, plan de reprise.**

---

## 5. Exécuter en local

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
pytest -q                 # 238 tests
python app.py             # http://127.0.0.1:5000
```

En local, l'application démarre avec les valeurs de développement et affiche
un avertissement par défaut non configuré. C'est volontaire.

Pour reproduire le comportement de production sur sa machine :

```bash
set ALERTEPGX_ENV=production
set ALERTEPGX_MDP_DEFAUT=UnMotDePasseFort!2026
set ALERTEPGX_SECRET_KEY=...
set ALERTEPGX_AUDIT_SALT=...
gunicorn app:app --bind 0.0.0.0:5000
```

(`gunicorn` ne fonctionne pas sous Windows ; utiliser WSL, ou `python app.py`
qui lit les mêmes variables.)
