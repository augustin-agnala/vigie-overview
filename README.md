# Vigie : vue d'ensemble d'une plateforme de trading automatisé pilotée par l'IA

Architecture, infrastructure, garde-fous et méthode de développement d'une plateforme de bots de trading crypto exploitée en continu sur un lab personnel. Le code est privé ; ce dépôt présente l'ingénierie, pas le moteur.

![Étude de cas](https://img.shields.io/badge/type-étude_de_cas-334155)
![Python](https://img.shields.io/badge/Python-3.12-3776AB)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17-336791)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED)
![React](https://img.shields.io/badge/React-19-149ECA)

![Architecture en blocs](docs/diagrams/architecture.svg)

> **English summary.** Overview of Vigie, an automated crypto trading platform driven by large language models, running on a home lab as isolated services in a single Docker Compose stack, with compute agents on other machines that pull research jobs and adapt their load. This repository documents the architecture, infrastructure choices, safety (kill switch, locked live trading, decision audit trail), observability and AI-agent development workflow. Source code, strategies, parameters and trading results are deliberately not published.

## Vue d'ensemble

Projet personnel commencé le 02/11/2026 : des bots de trading crypto dont l'analyse s'appuie sur des modèles de langage (Claude, avec d'autres fournisseurs en repli), en service continu sur le mini PC du lab, à côté d'autres services de production. Fonctionnement **en compte de démonstration** ; le passage en réel est verrouillé dans le code du moteur et demande un accord explicite.

| Version | Date | Changement principal |
|---|---|---|
| Vigie 1 | 02/11/2026 | première plateforme, construite en une journée par une équipe d'agents IA supervisée |
| Vigie 2 | 17/11/2026 | refonte du moteur et de l'interface, bascule de production répétée sur une pile isolée |
| Vigie 3 | 21/11/2026 | deux moteurs isolés, machines de calcul et interface refaites, journal et alertes communs |

Périmètre volontairement exclu de ce dépôt :

- aucune stratégie, aucun indicateur, aucun paramètre, aucun réglage de risque chiffré ;
- aucun résultat de trading (ni gain, ni perte, ni rendement, ni capital, ni nombre de positions) ;
- aucun nom de plateforme d'échange ni de marché ;
- aucune clé, aucune adresse, aucun nom d'hôte.

## Points clés

- **Découpage en services** : une seule image Python lancée avec une commande différente par rôle (collecte, moteurs, analyse, recherche, API, machines), une interface web séparée, une base PostgreSQL.
- **Infrastructure** : pile Docker Compose derrière Traefik, conteneurs non root en lecture seule, plafonds mémoire et CPU par service, réseaux isolés, images étiquetées au commit, sauvegardes nocturnes, script unique de vérification et de déploiement.
- **Sûreté** : chaîne de garde-fous obligatoire avant toute exécution, arrêt d'urgence à plusieurs niveaux, verrou du réel, clés d'API chiffrées et refusées si elles autorisent un retrait, trace complète de chaque décision.
- **Observabilité** : pouls de chaque service, journal commun en base, règles d'alerte, page de santé.
- **Calcul réparti** : agent installé par SSH sur les autres machines du lab, qui tire des travaux de recherche et adapte sa charge à la machine.

## Architecture

### Blocs

| Bloc | Rôle |
|---|---|
| Collecte | lit les données de marché publiques et les range en base ; un retard de collecte déclenche une alerte |
| Moteurs de décision | plusieurs moteurs indépendants, **un conteneur chacun** : un moteur qui plante ou sature sa mémoire n'arrête pas l'autre |
| Garde-fous de risque | toute intention d'ordre passe par un contrôle de coût puis par un « directeur des risques » avant l'exécution ; rien ne le contourne |
| Exécution | courtier de démonstration qui simule les coûts d'exécution ; les mêmes règles servent en direct, en rejeu et pour les comptes témoins |
| Analyse et veille | appels aux modèles de langage par un client unique, avec budget plafonné par moteur et choix automatique du modèle selon la tâche |
| Recherche | backtests et essais déposés dans une file de travaux, exécutés sur le serveur ou sur les machines du lab |
| API et interface | API FastAPI à contrat versionné (OpenAPI), interface React consultée surtout sur téléphone |
| Supervision | pouls, journal, alertes, page de santé |

### Réseaux et ressources

![Réseaux Docker](docs/diagrams/reseaux.svg)

- **Seul Traefik est exposé** : interface et API publiées derrière TLS, en-têtes de sécurité et limite de débit. Base uniquement sur un réseau `internal: true`, sans route vers Internet ; second réseau dédié pour les services qui sortent (données de marché, appels d'IA).
- **Plafonds partout** : serveur partagé avec une forge Git, un SaaS en production et d'autres services ; `mem_limit` et quota CPU par conteneur, journaux Docker plafonnés, bases de test jetables lancées avec `--memory`.
- **Socle de conteneur durci** : utilisateur non root, `read_only`, `cap_drop: [ALL]`, `no-new-privileges`, `init: true`. Voir [extraits/compose.exemple.yml](extraits/compose.exemple.yml).
- **Sous-réseaux fixés à la main** : avec beaucoup de piles sur l'hôte, les réservoirs d'adresses automatiques de Docker s'épuisent.

### Calcul réparti

![Calcul réparti](docs/diagrams/calcul-reparti.svg)

- Ajout d'une machine depuis l'interface (nom, adresse, utilisateur) : le service `machines` s'y connecte par SSH avec une clé dédiée, installe l'agent en service systemd utilisateur (sans droits root) et attend son premier pouls.
- Agent **« pull »** : uniquement des appels HTTPS sortants (pouls, demande de travail, résultat), aucun port ouvert sur les machines du lab.
- **Identité** indépendante de l'adresse IP (identifiant de machine, clé de l'agent, empreinte de la clé SSH de l'hôte) : un portable qui change de réseau est retrouvé.
- **Charge automatique** : mémoire disponible mesurée en tenant compte du plafond du cgroup, nombre de travaux parallèles ajusté ; le réglage de l'interface n'est qu'un plafond facultatif. Voir [extraits/charge_auto.py](extraits/charge_auto.py).
- Travaux à baux, priorité, durée et taille de résultat bornées ; code exécuté pris à un commit précis.

### Sûreté

| Mesure | Détail |
|---|---|
| Chaîne obligatoire | intention d'ordre, contrôle de coût, directeur des risques, exécution, trace en base ; un seul point d'entrée pour toutes les sources (moteur, interface, assistant) |
| Arrêt d'urgence | du plus doux au plus dur : pause de tous les bots et annulation des ordres ouverts par une commande, arrêt du conteneur du moteur, arrêt de la pile, désactivation de la clé côté plateforme (effet immédiat quoi qu'il arrive au serveur) ; procédure écrite pour le faire sans l'interface |
| Verrou du réel | le moteur refuse le passage en réel (HTTP 423) tant qu'il n'a pas été déverrouillé manuellement par le propriétaire |
| Clés | chiffrées en base (AES-GCM, clé maîtresse hors base, montée en lecture seule), clé avec droit de retrait refusée à l'enregistrement |
| Accès | mot de passe argon2id et double authentification TOTP, nouvelle vérification exigée sur les routes sensibles, jeton anti-CSRF, blocage après plusieurs échecs |
| Trace | chaque décision est enregistrée avec ses étapes, son verdict, sa raison et l'empreinte du code qui l'a prise (commit de l'image), pour rejouer et expliquer après coup |

### Observabilité

- **Pouls** : battement de chaque service toutes les 15 s, cadence propre à chaque tâche périodique ; service « muet » au-delà de deux périodes et une minute. Le `HEALTHCHECK` Docker de chaque conteneur appelle la même logique. Voir [extraits/pouls.py](extraits/pouls.py).
- **Journal commun** : services et agents distants écrivent dans une même table, par lots, sans jamais bloquer le service ; l'interface lit par pages, suit le flux en direct et regroupe les répétitions. Voir [extraits/journal.sql](extraits/journal.sql) et [extraits/journal_lots.py](extraits/journal_lots.py).
- **Alertes** : « machine perdue », « échecs de travaux », « service muet », « retard de collecte », « sauvegarde », « disque », « mémoire » ; une seule alerte ouverte par objet, fermée après deux passes sans cause.

### Déploiement

Un seul script fait passer un changement en production ([extraits/verifier-deployer.sh](extraits/verifier-deployer.sh)) : contrôle de la mémoire disponible, lint, format, types, tests sur base jetable, construction de l'interface, commit, images étiquetées au commit, sauvegarde avant migration, bascule, attente de la santé de chaque service, ménage des anciennes images. Migrations rejouées d'abord sur une copie de la base. Chaque grosse bascule (Vigie 1 vers 2, puis 2 vers 3) répétée sur une pile isolée avant la production, avec un script de retour arrière prêt.

### Développement par agents IA

Code écrit en grande partie par des agents Claude Code dirigés :

- **Chantiers parallèles** : pour Vigie 3, quatre sessions simultanées (moteur, machines de calcul, interface, puis recherche), chacune sur sa branche et dans son worktree Git.
- **Territoires écrits fichier par fichier** dans le document de cadrage ; migrations de base préfixées par chantier, lignées fusionnées à l'intégration.
- **Fusion et déploiement réservés à l'intégrateur** : les agents ne redémarrent aucun conteneur et n'accèdent à la base de production qu'en lecture seule (`default_transaction_read_only`, délai maximal par requête). Relecture de chaque diff, en particulier sur les limites de risque.
- **Contrat d'API d'abord** : schéma OpenAPI régénéré et testé à chaque changement de route, types de l'interface générés depuis ce schéma.
- **Traçabilité écrite** : fiche de cadrage, fichier de suivi par chantier avec une ligne « État » en tête, bilan par lot, pour qu'une session reprenne le travail d'une autre (y compris après une coupure de quota).
- **Pas de façade** : un écran ou un chiffre n'est affiché que s'il y a un fonctionnement réel derrière ; une fonction n'est « faite » qu'une fois vérifiée de bout en bout en production.

## Stack

| Domaine | Outils |
|---|---|
| Services | Python 3.12, uv, FastAPI, SQLAlchemy 2 (async, asyncpg), Alembic, pydantic, structlog, typer |
| Calcul | pandas, pyarrow, numba |
| IA | API Claude, autres fournisseurs en repli, client unique avec budget |
| Interface | React 19, TypeScript, Vite, Tailwind CSS 4, TanStack Query, client typé depuis OpenAPI |
| Tests et qualité | pytest, ruff, mypy, vitest, oxlint, Playwright, MSW |
| Données | PostgreSQL 17 |
| Exploitation | Docker Compose, Traefik, GitLab CE, systemd (agents), sauvegardes nocturnes |

## Structure du dépôt

```
.
├── README.md
├── LICENSE                 MIT, pour les extraits de code seulement
├── extraits/               code réécrit pour ce dépôt, sans rien du moteur
│   ├── compose.exemple.yml      forme de la pile : socle durci, plafonds, réseaux
│   ├── pouls.py                 pouls des services et seuil « muet »
│   ├── charge_auto.py           mémoire disponible (cgroup v1/v2) et charge adaptative
│   ├── journal.sql              journal commun et alertes
│   ├── journal_lots.py          écriture du journal par lots, sans perte
│   └── verifier-deployer.sh     porte unique vers la production
└── docs/diagrams/          sources Graphviz (.dot) et SVG
```

Régénération des schémas : `for f in docs/diagrams/*.dot; do dot -Tsvg "$f" -o "${f%.dot}.svg"; done`.

## Performances

Aucun résultat de trading publié. Mesures d'ingénierie relevées sur la plateforme :

| Mesure | Résultat |
|---|---|
| Interruption pendant la bascule de Vigie 2 à Vigie 3 (21/11/2026) | 4 s, neuf services sains ensuite |
| Arrêt d'urgence logiciel (Vigie 1, 02/11/2026) | 0,12 s pour tout mettre en pause |
| Installation de l'agent sur une machine du lab, par la plateforme seule | 17 s, 8 étapes |
| Réaction de l'agent à une saturation mémoire | baisse de charge en 7 s, remontée en 13 à 18 s, aucun travail perdu |
| Journal avec un million de lignes | écriture 34 à 55 ms, lecture d'une page 3 à 39 ms |
| Alertes (service arrêté, disque rempli, sauvegarde vieillie) | ouverture en moins de 20 s, fermeture en moins de 40 s |
| Suite de tests au 27/11/2026 | 572 tests |

## Incidents

| Incident | Cause | Mesures |
|---|---|---|
| Saturation mémoire du serveur (22/11/2026) : production arrêtée quatre minutes, repartie seule | sept à huit essais lancés en parallèle par des agents, chacun avec sa base jetable en mémoire vive ; le tueur de processus en cas de manque de mémoire ne libère pas un tmpfs | budget mémoire pour la recherche, deux essais à la fois au plus, toute base jetable plafonnée, lecture de la mémoire disponible avant chaque lot, calculs lourds envoyés sur les autres machines |
| Agent aveugle à sa propre saturation dans son conteneur | lecture de la mémoire de l'hôte | lecture du plafond du cgroup |
| Contrôle de format en échec avec un code de sortie à 0 | sortie filtrée par un tube | `pipefail` et lecture systématique de la fin de la sortie |
| Écrans « façade » hérités | indicateurs figés en base et réglages lus par personne, relevés par un audit à la refonte | retirés ou rebranchés sur un vrai fonctionnement ; test qui vérifie que la liste des réglages sans effet reste celle du code |

## État du projet

- En service en compte de démonstration ; passage en réel verrouillé.
- Code, stratégies, paramètres et résultats de trading non publiés.
- Extraits de [extraits/](extraits/) réécrits pour ce dépôt : forme de pièces d'infrastructure réelles (pouls des services, charge des agents, journal, porte de déploiement), sans rien du moteur de décision. Ils illustrent l'infrastructure et ne forment pas une application exécutable.

## Mon rôle

- Projet personnel : conception de l'architecture et du découpage en services, infrastructure, sûreté, observabilité, calcul réparti.
- Découpage en lots et supervision de l'équipe d'agents IA (Claude Code).
- Intégration, mise en production et décisions de risque.

---

Le texte et les schémas de ce dépôt sont publiés à titre de portfolio, tous droits réservés. Les extraits de code de `extraits/` sont sous licence MIT. Le code de Vigie est privé.
