# Procédure de tri des données

Comment la plateforme se met et reste en conformité avec le RGPD : quelles données sont
triées, par quel traitement, à quelle fréquence, et si le tri est automatisé ou manuel. Les
traitements de données personnelles sont décrits dans le [registre](registre_traitements.md).

Toutes les durées viennent d'un seul fichier, `docker/maintenance/cycle_de_vie.yml`, lu par la
maintenance du lac, par le tri des comptes et par le catalogue de données (propriété « Durée de
conservation » de chaque table). Changer une durée, c'est changer ce fichier.

## Vue d'ensemble

| # | Donnée | Traitement appliqué | Fréquence | Mode | Outil |
|---|---|---|---|---|---|
| 1 | Comptes de l'API inactifs | désactivation après 12 mois sans connexion | mensuelle (le 1er, à 4 h) | **automatisé** | flow Prefect `pipeline-rgpd` |
| 2 | Comptes de l'API désactivés | suppression 3 mois après la désactivation | mensuelle | **automatisé** | flow Prefect `pipeline-rgpd` |
| 3 | Compte de l'API, sur demande | suppression immédiate | à la demande, sous un mois | manuel | `api.comptes supprimer` |
| 4 | Donnée du lac, sur demande | effacement de la table, de son historique et des fichiers du stockage | à la demande, sous un mois | manuel, vérifié | `maintenance effacer`, puis `maintenance chercher` |
| 5 | Journaux de requêtes de ClickHouse | suppression au-delà de 90 jours (30 pour les journaux techniques) | continue | **automatisé** | durées des tables système de ClickHouse |
| 6 | Comptes nominatifs (ClickHouse, OpenMetadata) | suppression au départ de la personne, revue de tous les comptes | à chaque départ, et une fois par an | manuel | administrateur de chaque outil |
| 7 | Historique des tables du lac (time travel) | expiration des snapshots, puis suppression des fichiers devenus inutiles | hebdomadaire (dimanche, 3 h) | **automatisé** | flow Prefect `pipeline-maintenance` |
| 8 | Données temps réel de plus de 13 mois | purge des lignes | hebdomadaire | **automatisé** | flow Prefect `pipeline-maintenance` |
| 9 | Messages du topic, métriques | suppression au-delà de 7 jours (topic) et de 15 jours (métriques) | continue | **automatisé** | rétention de Redpanda et de Prometheus |

Les points 1, 2, 3 et 6 concernent des données personnelles. Les autres limitent la durée de vie
des données en général : une donnée sans limite de conservation finit par en contenir une qui
n'aurait pas dû rester.

## 1 et 2. Tri des comptes de l'API

Le flow `pipeline-rgpd` lance `trier_comptes`, chaque mois :
- un compte actif dont la dernière connexion (ou la création, s'il n'a jamais servi) date de plus
  de 12 mois est **désactivé** : il ne peut plus obtenir de jeton ;
- un compte désactivé depuis plus de 3 mois est **supprimé**, avec toutes ses données.

Le délai de 3 mois laisse à la personne le temps de demander la réactivation. Le journal de
Prefect ne garde que le nombre de comptes traités, jamais leurs identifiants.

Pour voir ce que ferait le tri, sans rien modifier :

```bash
uv run python -c "from dotenv import load_dotenv; load_dotenv()
from datetime import timedelta
from transition_energetique_regionale.api.comptes import trier_comptes
print(trier_comptes(timedelta(days=365), timedelta(days=90)))"
```

## 3. Demande d'effacement d'un compte de l'API

1. Vérifier l'identité de la personne qui demande (adresse de l'organisme signataire de la convention).
2. Supprimer le compte : `uv run python -m transition_energetique_regionale.api.comptes supprimer <identifiant>`.
3. Répondre à la personne dans le mois (art. 12). Le compte n'est copié nulle part ailleurs : ni dans
   le lac, ni dans les journaux de l'API, qui ne sont pas conservés.

Sa trace dans les journaux de requêtes de ClickHouse, s'il en a, disparaît au bout de 90 jours.

## 4. Demande d'effacement d'une donnée du lac

Le lac ne contient aujourd'hui aucune donnée personnelle. La procédure est prête pour le jour où
il en recevrait, et elle est démontrée sur la table `bronze.temoin_effacement`, qui contient des
personnes fictives.

Sur un lac Iceberg, **supprimer une ligne ne suffit pas** :

| Après… | La table | L'historique (time travel) | Les fichiers du stockage |
|---|---|---|---|
| une suppression (`delete`) | ne la contient plus | la contient encore | la contiennent encore |
| l'expiration des snapshots | ne la contient plus | ne la contient plus | la contiennent encore |
| la suppression des fichiers orphelins | ne la contient plus | ne la contient plus | ne la contiennent plus |

La procédure enchaîne donc les trois étapes, sur la seule table concernée :

```bash
# Simulation : ce qui serait supprimé
uv run python -m transition_energetique_regionale.maintenance effacer temoin_effacement "personne_id = 'P-001'"
# Effacement
uv run python -m transition_energetique_regionale.maintenance effacer temoin_effacement "personne_id = 'P-001'" --appliquer
# Preuve : la valeur n'est plus nulle part (les trois listes sont vides)
uv run python -m transition_energetique_regionale.maintenance chercher temoin_effacement personne_id P-001
```

Deux précautions :
- **Personne ne doit écrire dans la table pendant l'effacement**, car les fichiers devenus inutiles sont
  supprimés sans délai. Pour le flux temps réel, arrêter le consommateur avant.
- **Un tag retient l'historique** : la procédure refuse de s'exécuter tant qu'un tag existe sur la
  table. Retirer le tag, ou justifier le refus de la demande (par exemple une obligation légale de
  conservation), est une décision du responsable du traitement.

Les tables Silver et Gold sont reconstruites par dbt à partir de Bronze : une donnée effacée en
Bronze disparaît en aval au `dbt build` suivant, à lancer juste après l'effacement.

## 5. Journaux de ClickHouse

Les tables système de ClickHouse ont une durée de conservation
(`docker/clickhouse/config.d/journaux.xml`) : 90 jours pour `query_log` et `query_thread_log`,
qui gardent l'utilisateur et l'adresse IP de chaque requête ; 30 jours pour les journaux
techniques. ClickHouse supprime les lignes plus anciennes de lui-même.

Seul l'administrateur lit ces journaux : le compte du catalogue de données, par exemple, n'a accès
qu'aux tables système de métadonnées.

## 6. Comptes nominatifs

À chaque départ, l'administrateur supprime :
- l'utilisateur ClickHouse de la personne (`DROP USER`), et retire sa ligne de `create-access.sh` ;
- son compte OpenMetadata (Settings → Users), ce qui ne supprime pas ses modifications du catalogue,
  rattachées à son nom.

Une fois par an, la liste des comptes de chaque outil est relue, et les comptes sans titulaire
connu sont supprimés.

## 7 et 8. Maintenance du lac

Le flow `pipeline-maintenance` applique, chaque semaine et pour chaque table Bronze :
1. la **purge** des lignes au-delà de leur durée de conservation (temps réel : 13 mois) ;
2. le **compactage** des partitions passées trop fragmentées ;
3. l'**expiration** des snapshots plus anciens que l'historique prévu, en gardant les plus récents et
   ceux qu'un tag protège (la version annuelle du registre, citée dans les rapports) ;
4. la suppression des **fichiers orphelins** de plus de 3 jours.

Une donnée purgée disparaît donc de l'historique au bout de la durée d'historique de sa table
(7 jours pour le temps réel), puis de ses fichiers 3 jours plus tard. Les snapshots gardés au
minimum (5 au plus) peuvent la conserver plus longtemps sur une table rarement modifiée : pour une
donnée personnelle, c'est la procédure d'effacement (point 4) qui s'applique, et non la
maintenance.

Simulation, sans rien modifier :

```bash
uv run python -m transition_energetique_regionale.maintenance maintenir
```

## Contrôles

| Contrôle | Commande |
|---|---|
| Le tri des comptes choisit les bons comptes | `uv run pytest tests/test_comptes_rgpd.py` |
| Un effacement ne laisse rien, ni dans l'historique ni dans les fichiers | `uv run pytest tests/test_maintenance.py` |
| Le compte du catalogue ne lit pas les journaux de requêtes | `bash docker/tester-acces-sources.sh` |
| Les flows de tri ont tourné | interface Prefect, et l'alerte `TraitementBatchEnEchec` en cas d'échec |
