# Registre des traitements de données personnelles

Registre tenu au titre de l'article 30 du RGPD, pour la plateforme « Transition énergétique
régionale » (lac de données, entrepôt, API REST et outils d'exploitation). Mis à jour à chaque
nouveau traitement ou changement de durée.

**Responsable du traitement** : le porteur du projet (projet de certification, environnement de
développement local). **Sous-traitant** : aucun. **Transfert hors de l'Union européenne** : aucun,
tout est hébergé sur la machine locale. **Durées** : celles de
`docker/maintenance/cycle_de_vie.yml`, appliquées par la [procédure de tri](procedure_tri.md).

## Ce qui n'est pas un traitement de données personnelles

Les données du lac et de l'entrepôt ne concernent aucune personne physique :

| Donnée | Pourquoi elle n'est pas personnelle |
|---|---|
| éCO2mix (consolidé et temps réel) | consommation et production à la maille régionale |
| Météo (Open-Meteo) | mesures au centre de chaque département |
| Registre national des installations | publié **agrégé** par l'ODRE : les petites installations, celles des particuliers, sont regroupées par commune sous un seuil de confidentialité |
| Référentiels (régions, départements, filières, jours fériés) | données publiques de référence |

La table `bronze.temoin_effacement` contient des personnes **fictives**. Elle sert à démontrer la
procédure d'effacement, et elle est classée « Personnelle » dans le catalogue de données pour
être protégée comme une vraie.

Les alertes de la supervision sont envoyées à une adresse fonctionnelle (équipe data), et non
nominative. Les journaux de l'API REST (uvicorn) ne sont pas conservés : ils ne s'affichent que
dans le terminal qui la lance.

---

## T1. Comptes de l'API REST

| Rubrique | Contenu |
|---|---|
| Finalité | Authentifier les utilisateurs de l'API et limiter les données accessibles selon leur profil (agrégats pour un partenaire, détail journalier pour un analyste). |
| Base légale | Exécution d'un contrat (art. 6.1.b) : la convention d'accès aux données signée avec le partenaire ou l'organisme de l'analyste. |
| Personnes concernées | Partenaires et analystes qui utilisent l'API. |
| Données | Identifiant, hachage Argon2 du mot de passe (jamais le mot de passe), profil, état du compte, dates de création, de dernière connexion et de désactivation. |
| Origine | Comptes créés par l'administrateur de la plateforme, à la demande de l'organisme. |
| Destinataires | L'administrateur de la plateforme. L'API elle-même lit le compte au moment de la connexion (rôle `api_lecture`). |
| Durée de conservation | Tant que le compte sert. **Désactivé après 12 mois sans connexion, supprimé 3 mois après sa désactivation**, ou immédiatement sur demande (droit à l'effacement). |
| Où | PostgreSQL, base `referentiel`, table `api.utilisateur`. |
| Sécurité | Schéma séparé du référentiel. Rôle de l'API : lecture, plus l'écriture de la seule date de connexion. Le catalogue de données ne voit que la structure de la table, jamais son contenu, et la classe « Personnelle ». Jetons JWT de 30 minutes. Base accessible depuis la machine locale seulement. |

## T2. Comptes nominatifs d'accès aux données et au catalogue

| Rubrique | Contenu |
|---|---|
| Finalité | Donner aux analystes et aux ingénieurs un accès personnel, et donc traçable, aux datamarts (ClickHouse) et au catalogue de données (OpenMetadata). |
| Base légale | Intérêt légitime (art. 6.1.f) : gérer les habilitations et tracer les accès aux données. |
| Personnes concernées | Membres des équipes « Ingénierie des données » et « Analyse ». |
| Données | ClickHouse : identifiant et rôle. OpenMetadata : nom, adresse e-mail, équipe, rôle, et l'historique de ses modifications du catalogue. |
| Destinataires | Les administrateurs de ClickHouse et d'OpenMetadata. |
| Durée de conservation | Durée de la mission de la personne. Compte supprimé à son départ, et revue annuelle des comptes. |
| Où | ClickHouse (utilisateurs SQL, par exemple `clickhouseCeb`) ; base d'OpenMetadata. |
| Sécurité | Droits donnés à des rôles et à des équipes, jamais à la personne. Mots de passe hachés par chaque outil. Accès depuis la machine locale seulement. |

## T3. Journaux d'accès aux données

| Rubrique | Contenu |
|---|---|
| Finalité | Sécurité de la plateforme : savoir qui a consulté quoi, et diagnostiquer une panne ou une lenteur. |
| Base légale | Intérêt légitime (art. 6.1.f), en lien avec l'obligation de sécurité (art. 32). |
| Personnes concernées | Toute personne ou application qui interroge ClickHouse. |
| Données | Utilisateur, adresse IP du client, texte de la requête, date et durée (`system.query_log`, `system.query_thread_log`). |
| Destinataires | L'administrateur de la plateforme. |
| Durée de conservation | **90 jours** pour les journaux de requêtes, **30 jours** pour les journaux techniques, supprimés automatiquement par ClickHouse. |
| Où | ClickHouse, base `system`. Durées dans `docker/clickhouse/config.d/journaux.xml`. |
| Sécurité | Lisibles par l'administrateur seulement : aucun rôle (`transformation`, `analyste`, `catalogage`) n'a de droit sur ces tables. Le rôle du catalogue ne lit que les tables système de métadonnées (bases, tables, colonnes). |

---

## Droits des personnes

| Droit | Comment il s'exerce |
|---|---|
| Accès, rectification | Sur demande à l'administrateur : lecture ou correction du compte (T1, T2). |
| Effacement | T1 : `uv run python -m transition_energetique_regionale.api.comptes supprimer <identifiant>`. Donnée du lac : procédure d'effacement (`maintenance effacer`), qui retire aussi la donnée de l'historique et des fichiers du stockage. Délai : un mois au plus (art. 12). |
| Opposition, limitation | Désactivation du compte (`comptes desactiver`) : il ne peut plus se connecter, sans être supprimé. |
