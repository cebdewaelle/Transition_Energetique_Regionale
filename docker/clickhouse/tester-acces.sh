#!/bin/bash
#
# Matrice des accès ClickHouse : chaque cas est joué avec l'utilisateur concerné, et le
# résultat obtenu est comparé au résultat attendu. Code de sortie 1 si un cas échoue.
#
#   docker compose exec clickhouse bash /scripts/tester-acces.sh
#
# Aucun cas n'écrit réellement : les tentatives d'écriture visent des actions refusées.
#
echecs=0

cas() {
  local utilisateur="$1" mot_de_passe="$2" description="$3" attendu="$4" requete="$5"
  local resultat obtenu statut
  resultat=$(clickhouse-client --user "$utilisateur" --password "$mot_de_passe" -q "$requete" 2>&1)
  if echo "$resultat" | grep -q "ACCESS_DENIED"; then
    obtenu="refusé"
  elif echo "$resultat" | grep -q "Exception"; then
    obtenu="erreur"
  else
    obtenu="autorisé"
  fi
  if [ "$obtenu" = "$attendu" ]; then statut="OK"; else statut="ÉCHEC"; echecs=$((echecs + 1)); fi
  printf '%-16s %-48s attendu %-9s obtenu %-9s %s\n' "$utilisateur" "$description" "$attendu" "$obtenu" "$statut"
}

A="$CLICKHOUSE_CEB_USER"; AP="$CLICKHOUSE_CEB_PASSWORD"
cas "$A" "$AP" "lire un datamart (couverture mensuelle)" autorisé "SELECT count() FROM marts.mart_couverture_mensuelle"
cas "$A" "$AP" "lire un datamart (consommation et DJU)" autorisé "SELECT count() FROM marts.mart_consommation_dju"
cas "$A" "$AP" "lire les faits Gold" refusé "SELECT count() FROM gold.fact_energie_horaire"
cas "$A" "$AP" "lire Silver" refusé "SELECT count() FROM silver.silver_eco2mix"
cas "$A" "$AP" "lire les sources Iceberg (Bronze)" refusé 'SELECT count() FROM polaris.`bronze.eco2mix_regional`'
cas "$A" "$AP" "créer une table dans marts" refusé "CREATE TABLE marts.essai (x UInt8) ENGINE = Memory"
cas "$A" "$AP" "supprimer un datamart" refusé "DROP VIEW marts.mart_couverture_mensuelle"
cas "$A" "$AP" "créer un utilisateur" refusé "CREATE USER essai_acces"

G="$CLICKHOUSE_GRAFANA_USER"; GP="$CLICKHOUSE_GRAFANA_PASSWORD"
cas "$G" "$GP" "lire un datamart (parc installé)" autorisé "SELECT count() FROM marts.mart_parc_installe"
cas "$G" "$GP" "lire les faits Gold" refusé "SELECT count() FROM gold.fact_parc_installe"
cas "$G" "$GP" "lire le journal des requêtes" refusé "SELECT count() FROM system.query_log"
cas "$G" "$GP" "modifier un datamart" refusé "DROP VIEW marts.mart_parc_installe"

D="$CLICKHOUSE_DBT_USER"; DP="$CLICKHOUSE_DBT_PASSWORD"
cas "$D" "$DP" "lire les sources Iceberg (Bronze)" autorisé 'SELECT count() FROM polaris.`bronze.ref_departements`'
cas "$D" "$DP" "lire les faits Gold" autorisé "SELECT count() FROM gold.fact_energie_horaire"
cas "$D" "$DP" "créer une table hors de ses schémas" refusé "CREATE TABLE default.essai (x UInt8) ENGINE = Memory"
cas "$D" "$DP" "créer un utilisateur" refusé "CREATE USER essai_acces"

echo
if [ "$echecs" -eq 0 ]; then echo "Tous les cas sont conformes."; else echo "$echecs cas non conformes."; exit 1; fi
