import json
import stat
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import requests
import yaml
from dotenv import dotenv_values

from transition_energetique_regionale import temps_reel
from transition_energetique_regionale.catalogue_donnees import api, connecteurs, documentation, mise_en_place

RACINE = Path(__file__).resolve().parents[1]
ORGANISATION = yaml.safe_load((RACINE / "docker" / "openmetadata" / "organisation.yml").read_text())
COMPLEMENTS = yaml.safe_load((RACINE / "docker" / "openmetadata" / "complements.yml").read_text())
SOURCES = yaml.safe_load((RACINE / "dbt" / "models" / "sources.yml").read_text())["sources"][0]
PROJET_DBT = yaml.safe_load((RACINE / "dbt" / "dbt_project.yml").read_text())
REQUETE_RESEAU = requests.sessions.Session.request  # avant le blocage du réseau (conftest)


class FauxOpenMetadata:
    """Catalogue en mémoire : entités par route et par nom, et journal des écritures."""

    def __init__(self, entites=None):
        self.entites = entites or {}
        self.ecritures, self.patchs = [], []

    def lire(self, chemin, **parametres):
        return self.entites.get(chemin)

    def ecrire(self, chemin, contenu):
        self.ecritures.append((chemin, contenu))
        return contenu

    def modifier(self, chemin, operations):
        self.patchs.append((chemin, operations))
        return {}

    def appel(self, methode, chemin, **options):
        self.ecritures.append((f"{methode} {chemin}", options.get("json")))
        return {}


# --- configurations des connecteurs ---


def variables_factices():
    """Une valeur factice pour chaque variable utilisée par les connecteurs."""
    noms = set()
    for fichier in connecteurs.DOSSIER_CONNECTEURS.glob("*.yml"):
        noms |= set(connecteurs.VARIABLE.findall(fichier.read_text()))
    return {nom: f"<{nom}>" for nom in noms} | {"OPENMETADATA_URL": "http://om/api", "OPENMETADATA_JWT_TOKEN": "<jeton>"}


def test_chaque_connecteur_a_sa_configuration():
    attendus = {nom for nom in connecteurs.CONNECTEURS if nom != "complements"}

    assert {f.stem for f in connecteurs.DOSSIER_CONNECTEURS.glob("*.yml")} == attendus


@pytest.mark.parametrize("nom", [n for n in connecteurs.CONNECTEURS if n != "complements"])
def test_la_configuration_se_complete_sans_variable_manquante(nom):
    configuration = connecteurs.charger_configuration(nom, variables_factices())

    assert "${" not in json.dumps(configuration)
    assert configuration["workflowConfig"]["openMetadataServerConfig"]["securityConfig"]["jwtToken"] == "<jeton>"
    assert configuration["sink"]["type"] == "metadata-rest"


@pytest.mark.parametrize("fichier", sorted(connecteurs.DOSSIER_CONNECTEURS.glob("*.yml")), ids=lambda f: f.stem)
def test_aucun_secret_n_est_ecrit_en_clair(fichier):
    def valeurs_sensibles(noeud):
        if isinstance(noeud, dict):
            for cle, valeur in noeud.items():
                if any(mot in cle.lower() for mot in ("password", "secret", "token")) and isinstance(valeur, str):
                    yield cle, valeur
                yield from valeurs_sensibles(valeur)
        elif isinstance(noeud, list):
            for valeur in noeud:
                yield from valeurs_sensibles(valeur)

    for cle, valeur in valeurs_sensibles(yaml.safe_load(fichier.read_text())):
        assert valeur.startswith("${"), f"{cle} doit venir de l'environnement"


def test_une_variable_absente_arrete_le_lancement():
    with pytest.raises(KeyError, match="CLICKHOUSE_OPENMETADATA_PASSWORD"):
        connecteurs.remplacer_variables({"a": ["${CLICKHOUSE_OPENMETADATA_PASSWORD}"]}, {})


def test_le_manifeste_du_stockage_suit_les_tables_de_polaris(monkeypatch):
    def table(chemin, partitions):
        return SimpleNamespace(
            location=lambda: f"s3://lac/bronze/{chemin}",
            spec=lambda: SimpleNamespace(fields=[SimpleNamespace(name=p) for p in partitions]),
        )

    tables = {("bronze", "registre"): table("registre", []), ("bronze", "meteo"): table("meteo", ["mois"])}
    catalogue = SimpleNamespace(list_tables=lambda ns: list(tables), load_table=tables.get)
    monkeypatch.setattr(connecteurs, "charger_catalogue", lambda: catalogue)

    entrees = connecteurs.manifeste_stockage()["entries"]

    assert entrees == [
        {"containerName": "lac", "dataPath": "bronze/meteo/data", "structureFormat": "parquet",
         "isPartitioned": True, "partitionColumns": [{"name": "mois", "dataType": "STRING"}]},
        {"containerName": "lac", "dataPath": "bronze/registre/data", "structureFormat": "parquet"},
    ]


# --- lancement des connecteurs ---


@pytest.fixture
def lancement(monkeypatch):
    """Remplace uvx : garde la commande, et le fichier de configuration tel qu'il existait."""
    appel = {}

    def faux_run(commande, **options):
        chemin = Path(commande[commande.index("-c") + 1])
        appel.update(commande=commande, mode=stat.S_IMODE(chemin.stat().st_mode),
                     configuration=yaml.safe_load(chemin.read_text()), chemin=chemin)
        return SimpleNamespace(returncode=appel.get("code", 0), stdout="Workflow Success %: 100.0", stderr="")

    monkeypatch.setattr(connecteurs.subprocess, "run", faux_run)
    for nom, valeur in variables_factices().items():
        monkeypatch.setenv(nom, valeur)
    return appel


def test_le_connecteur_tourne_dans_un_environnement_isole(lancement):
    connecteurs.executer("clickhouse")

    assert lancement["commande"][:5] == ["uvx", "--python", "3.12", "--from", connecteurs.PAQUET]
    assert lancement["commande"][5:7] == ["metadata", "ingest"]


def test_le_profil_utilise_la_commande_profile(lancement):
    connecteurs.executer("profilage")

    assert lancement["commande"][5:7] == ["metadata", "profile"]


def test_la_configuration_complete_est_privee_et_supprimee(lancement):
    connecteurs.executer("clickhouse")

    assert lancement["mode"] == 0o600
    assert lancement["configuration"]["source"]["serviceConnection"]["config"]["password"] == "<CLICKHOUSE_OPENMETADATA_PASSWORD>"
    assert "<CLICKHOUSE_OPENMETADATA_PASSWORD>" not in " ".join(lancement["commande"])
    assert not lancement["chemin"].exists()


def test_un_connecteur_en_echec_leve_une_erreur(lancement):
    lancement["code"] = 1

    with pytest.raises(RuntimeError, match="Connecteur redpanda en échec"):
        connecteurs.executer("redpanda")


MANIFESTE_DBT = {
    "sources": {"source.p.bronze.registre": {"identifier": "bronze.registre"},
                "source.p.autre.table": {"identifier": "table_sans_point"}},
    "nodes": {
        "test.p.unique_registre": {"resource_type": "test", "attached_node": "source.p.bronze.registre",
                                   "depends_on": {"nodes": ["source.p.bronze.registre"]}},
        "test.p.silver_dedoublonnage": {"resource_type": "test", "attached_node": None,
                                        "depends_on": {"nodes": ["source.p.bronze.registre", "model.p.silver"]}},
        "test.p.not_null_silver": {"resource_type": "test", "attached_node": "model.p.silver",
                                   "depends_on": {"nodes": ["model.p.silver"]}},
        "test.p.unique_autre": {"resource_type": "test", "attached_node": "source.p.autre.table",
                                "depends_on": {"nodes": ["source.p.autre.table"]}},
        "model.p.silver": {"resource_type": "model"},
    },
}
RESULTATS_DBT = {"metadata": {}, "results": [{"unique_id": uid, "status": "pass"} for uid in MANIFESTE_DBT["nodes"]]}


def test_seuls_les_tests_rattaches_a_une_table_bronze_sont_retires():
    filtres, retires = documentation.resultats_rattachables(MANIFESTE_DBT, RESULTATS_DBT)

    assert retires == 2
    assert [r["unique_id"] for r in filtres["results"]] == ["test.p.not_null_silver", "test.p.unique_autre", "model.p.silver"]


def test_dbt_recoit_des_resultats_filtres_puis_complete_les_colonnes_bronze(lancement, monkeypatch, tmp_path):
    cible = tmp_path / "dbt" / "target"
    cible.mkdir(parents=True)
    (cible / "manifest.json").write_text(json.dumps(MANIFESTE_DBT))
    (cible / "run_results.json").write_text(json.dumps(RESULTATS_DBT))
    monkeypatch.setattr(connecteurs, "RACINE", tmp_path)
    lus = []

    def faux_run(commande, **options):
        configuration = yaml.safe_load(Path(commande[commande.index("-c") + 1]).read_text())
        chemin = configuration["source"]["sourceConfig"]["config"]["dbtConfigSource"]["dbtRunResultsFilePath"]
        lus.append((configuration, json.loads(Path(chemin).read_text())))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(connecteurs.subprocess, "run", faux_run)
    monkeypatch.setattr(connecteurs, "completer_colonnes_sources", MagicMock(return_value=26))
    monkeypatch.setattr(connecteurs, "client_robot", MagicMock())

    fin = connecteurs.executer("dbt")

    (configuration, resultats), = lus
    assert configuration["source"]["sourceConfig"]["config"]["dbtConfigSource"]["dbtManifestFilePath"] == str(cible / "manifest.json")
    assert len(resultats["results"]) == 3
    assert "Colonnes Bronze documentées depuis les sources dbt : 26" in fin
    assert "Résultats de tests non transmis (tables Bronze) : 2" in fin


# --- compléments de documentation ---


@pytest.mark.parametrize(
    ("schema", "table", "attendu"),
    [
        pytest.param("polaris", "bronze.registre", 'lakehouse-clickhouse.default.polaris."bronze.registre"', id="avec_point"),
        pytest.param("gold", "dim_region", "lakehouse-clickhouse.default.gold.dim_region", id="sans_point"),
    ],
)
def test_nom_complet_table(schema, table, attendu):
    assert documentation.nom_complet_table(schema, table) == attendu


def test_les_colonnes_bronze_recoivent_les_descriptions_manquantes(tmp_path):
    manifeste = tmp_path / "manifest.json"
    manifeste.write_text(json.dumps({"sources": {"s": {
        "schema": "polaris", "identifier": "bronze.registre",
        "columns": {"commune": {"description": "Commune"}, "filiere": {"description": "Filière"}, "x": {"description": ""}},
    }}}))
    fqn = documentation.nom_complet_table("polaris", "bronze.registre")
    om = FauxOpenMetadata({f"v1/tables/name/{documentation.quote(fqn, safe='')}": {"id": "t1", "columns": [
        {"name": "filiere", "description": "Déjà saisie dans le catalogue"}, {"name": "commune"}, {"name": "x"},
    ]}})

    assert documentation.completer_colonnes_sources(om, manifeste) == 1
    assert om.patchs == [("v1/tables/t1", [{"op": "add", "path": "/columns/1/description", "value": "Commune"}])]


def test_les_metadonnees_declarees_sont_appliquees():
    om = FauxOpenMetadata({
        "v1/tables/name/pg.api.utilisateur": {"id": "t1", "columns": [{"name": "profil"}, {"name": "identifiant"}],
                                              "tags": [{"tagFQN": "Tier.Tier1"}, {"tagFQN": "Sensibilite.Publique"}],
                                              "extension": {"licence": "aucune"}},
        "v1/teams/name/IngenierieDonnees": {"id": "e1"},
        "v1/metadata/types/name/table": {"customProperties": [
            {"name": "frequenceCollecte", "propertyType": {"name": "enum"}}, {"name": "source", "propertyType": {"name": "string"}},
        ]},
    })

    documentation.appliquer_metadonnees(om, [{
        "type": "table", "nom": "pg.api.utilisateur", "description": "Comptes\n", "proprietaire": "IngenierieDonnees",
        "tags": ["Sensibilite.Personnelle"], "proprietes": {"frequenceCollecte": "Ponctuelle", "source": "API"},
        "colonnes": {"identifiant": ["Sensibilite.Personnelle"]},
    }])

    (chemin, operations), = om.patchs
    valeurs = {op["path"]: op["value"] for op in operations}
    assert chemin == "v1/tables/t1"
    assert valeurs["/description"] == "Comptes"
    assert valeurs["/owners"] == [{"id": "e1", "type": "team"}]
    # La sensibilité est remplacée, les tags des autres classifications restent.
    assert [t["tagFQN"] for t in valeurs["/tags"]] == ["Tier.Tier1", "Sensibilite.Personnelle"]
    assert valeurs["/extension"] == {"licence": "aucune", "frequenceCollecte": ["Ponctuelle"], "source": "API"}
    assert [t["tagFQN"] for t in valeurs["/columns/1/tags"]] == ["Sensibilite.Personnelle"]
    assert "/columns/0/tags" not in valeurs


def test_une_entite_absente_du_catalogue_est_signalee():
    with pytest.raises(KeyError, match="Entité absente"):
        documentation.appliquer_lignage(FauxOpenMetadata(), COMPLEMENTS["liens"])


def test_le_lignage_relie_les_entites_declarees():
    entites = {}
    for lien in COMPLEMENTS["liens"]:
        for extremite in (lien["de"], lien["vers"]):
            route = documentation.ROUTES[extremite["type"]]
            entites[f"v1/{route}/name/{documentation.quote(extremite['nom'], safe='')}"] = {"id": extremite["nom"]}
    om = FauxOpenMetadata(entites)

    assert documentation.appliquer_lignage(om, COMPLEMENTS["liens"]) == 3
    aretes = [(c["edge"]["fromEntity"]["id"], c["edge"]["toEntity"]["id"]) for _, c in om.ecritures]
    assert ("flux-redpanda.eco2mix-temps-reel", 'lakehouse-clickhouse.default.polaris."bronze.eco2mix_temps_reel"') in aretes


# --- mise en place ---


def test_le_mot_de_passe_par_defaut_est_remplace(monkeypatch):
    jetons = {"secret-de-env": None, "admin": "jeton-initial"}
    monkeypatch.setattr(mise_en_place, "se_connecter", lambda url, email, mdp: jetons[mdp])
    appels = []
    monkeypatch.setattr(api.OpenMetadata, "appel", lambda self, methode, chemin, **o: appels.append((methode, chemin, o["json"])))

    mise_en_place.connecter_admin("http://om/api", "secret-de-env")

    (methode, chemin, contenu), = appels
    assert (methode, chemin) == ("PUT", "v1/users/changePassword")
    assert contenu["newPassword"] == contenu["confirmPassword"] == "secret-de-env"


def test_aucun_changement_si_le_mot_de_passe_de_env_est_accepte(monkeypatch):
    monkeypatch.setattr(mise_en_place, "se_connecter", lambda url, email, mdp: "jeton")
    monkeypatch.setattr(api.OpenMetadata, "appel", MagicMock(side_effect=AssertionError("aucun appel attendu")))

    assert mise_en_place.connecter_admin("http://om/api", "secret").session.headers["Authorization"] == "Bearer jeton"


def test_un_mot_de_passe_inconnu_arrete_la_mise_en_place(monkeypatch):
    monkeypatch.setattr(mise_en_place, "se_connecter", lambda *a: None)

    with pytest.raises(api.ErreurOpenMetadata, match="refusé"):
        mise_en_place.connecter_admin("http://om/api", "faux")


def test_le_jeton_du_robot_est_ecrit_dans_env(tmp_path, monkeypatch):
    fichier = tmp_path / ".env"
    fichier.write_text("AUTRE=1\nOPENMETADATA_JWT_TOKEN=\n")
    monkeypatch.delenv("OPENMETADATA_JWT_TOKEN", raising=False)
    om = FauxOpenMetadata({
        "v1/bots/name/ingestion-bot": {"botUser": {"id": "u1"}},
        "v1/users/auth-mechanism/u1": {"config": {"JWTToken": "jeton-robot"}},
    })

    mise_en_place.enregistrer_jeton_robot(om, fichier)

    assert dotenv_values(fichier) == {"AUTRE": "1", "OPENMETADATA_JWT_TOKEN": "jeton-robot"}


def test_les_droits_sont_appliques_dans_l_ordre_sans_vider_les_equipes():
    om = FauxOpenMetadata({f"v1/roles/name/{nom}": {"id": f"r-{nom}"} for e in ORGANISATION["equipes"] for nom in e["roles"]}
                          | {"v1/teams/name/Analyse": {"users": [{"id": "u-analyste"}]}})

    mise_en_place.appliquer_droits(om, ORGANISATION)

    routes = [chemin for chemin, _ in om.ecritures]
    assert routes.index("v1/policies") < routes.index("v1/roles") < routes.index("v1/teams")
    equipes = {c["name"]: c for chemin, c in om.ecritures if chemin == "v1/teams"}
    assert equipes["Analyse"]["users"] == ["u-analyste"]
    assert equipes["Analyse"]["defaultRoles"] == ["r-DataConsumer", "r-AnalysteRestreint"]
    regles = {r["name"]: r for chemin, c in om.ecritures if chemin == "v1/policies" for r in c["rules"]}
    assert "condition" not in regles["refuser-suppression"]


def test_un_compte_existant_n_est_pas_recree(monkeypatch):
    compte = ORGANISATION["utilisateurs"][1]
    om = FauxOpenMetadata({f"v1/teams/name/{compte['equipe']}": {"id": "e-analyse"},
                           f"v1/users/name/{compte['name']}": {"id": "u1", "teams": [{"id": "e-analyse"}]}})

    mise_en_place.appliquer_utilisateurs(om, [compte])

    assert om.ecritures == [] and om.patchs == []


def test_un_nouveau_compte_est_cree_dans_son_equipe(monkeypatch):
    compte = ORGANISATION["utilisateurs"][1]
    monkeypatch.setenv(compte["mot_de_passe"], "Mot-de-passe-1!")
    om = FauxOpenMetadata({f"v1/teams/name/{compte['equipe']}": {"id": "e-analyse"}})

    mise_en_place.appliquer_utilisateurs(om, [compte])

    (route, contenu), = om.ecritures
    assert route == "POST v1/users"
    assert contenu["teams"] == ["e-analyse"] and contenu["createPasswordType"] == "ADMIN_CREATE"


def test_un_schema_incompatible_est_refuse_clairement(monkeypatch):
    monkeypatch.setattr(mise_en_place.requests, "post", lambda *a, **o: SimpleNamespace(status_code=409))

    with pytest.raises(api.ErreurOpenMetadata, match="pas rétrocompatible"):
        mise_en_place.enregistrer_schema_message("http://registre")


# --- schéma des messages du topic ---


def test_le_schema_couvre_chaque_champ_du_message():
    schema = temps_reel.schema_message()

    assert set(schema["properties"]) == set(temps_reel.CHAMPS_SOURCE) | {"date_publication"}
    assert set(schema["required"]) <= set(schema["properties"])


def test_le_schema_n_utilise_que_des_types_simples():
    # Le catalogue ignore les types multiples comme ["integer", "null"].
    assert all(isinstance(p["type"], str) for p in temps_reel.schema_message()["properties"].values())


# --- cohérence des métadonnées versionnées ---

TAGS_SENSIBILITE = {f"Sensibilite.{t['name']}" for t in ORGANISATION["classification"]["tags"]}
FREQUENCES = next(p["valeurs"] for p in ORGANISATION["proprietes"] if p["name"] == "frequenceCollecte")
EQUIPES = {e["name"] for e in ORGANISATION["equipes"]}


@pytest.mark.parametrize("table", SOURCES["tables"], ids=lambda t: t["name"])
def test_chaque_source_bronze_est_documentee_pour_le_catalogue(table):
    meta = table["config"]["meta"]
    proprietes = meta["openmetadata"]["customProperties"]

    assert table.get("description"), "description"
    assert meta["owner"] in EQUIPES
    assert len(set(meta["openmetadata"]["tags"]) & TAGS_SENSIBILITE) == 1
    assert proprietes["source"]
    # Une liste à choix unique : une valeur simple, sinon le connecteur dbt l'ignore.
    assert isinstance(proprietes["frequenceCollecte"], str) and proprietes["frequenceCollecte"] in FREQUENCES
    assert any(c.get("description") for c in table.get("columns", [])), "au moins une colonne clé documentée"


def test_les_modeles_dbt_heritent_des_metadonnees_du_projet():
    meta = PROJET_DBT["models"]["transition_energetique_regionale"]["+meta"]

    assert meta["owner"] in EQUIPES
    assert set(meta["openmetadata"]["tags"]) <= TAGS_SENSIBILITE
    assert meta["openmetadata"]["customProperties"]["frequenceCollecte"] in FREQUENCES


def test_l_organisation_est_coherente():
    politiques = {p["name"] for p in ORGANISATION["politiques"]}
    roles = {r["name"] for r in ORGANISATION["roles"]} | {"DataConsumer", "DataSteward"}
    variables = dotenv_values(RACINE / ".env.example")

    assert all(set(r["politiques"]) <= politiques for r in ORGANISATION["roles"])
    assert all(set(e["roles"]) <= roles for e in ORGANISATION["equipes"])
    assert all(u["equipe"] in EQUIPES and u["mot_de_passe"] in variables for u in ORGANISATION["utilisateurs"])


def test_les_complements_n_utilisent_que_des_valeurs_connues():
    for entite in COMPLEMENTS["entites"]:
        assert entite["proprietaire"] in EQUIPES
        assert set(entite["tags"]) <= TAGS_SENSIBILITE
        frequence = entite.get("proprietes", {}).get("frequenceCollecte")
        assert frequence is None or frequence in FREQUENCES
        for tags in entite.get("colonnes", {}).values():
            assert set(tags) <= TAGS_SENSIBILITE


# --- sur le vrai catalogue (ignoré s'il ne répond pas, comme en CI) ---


@pytest.fixture
def catalogue_reel(monkeypatch):
    env = dotenv_values(RACINE / ".env")
    if not env.get("OPENMETADATA_DEMO_ANALYSTE_PASSWORD"):
        pytest.skip("comptes de démonstration du catalogue absents")
    monkeypatch.setattr(requests.sessions.Session, "request", REQUETE_RESEAU)
    try:
        requests.get(f"{env['OPENMETADATA_URL']}/v1/system/version", timeout=5).raise_for_status()
    except requests.RequestException:
        pytest.skip("OpenMetadata ne répond pas")

    def connecter(compte):
        email = next(u["email"] for u in ORGANISATION["utilisateurs"] if u["name"] == compte)
        variable = next(u["mot_de_passe"] for u in ORGANISATION["utilisateurs"] if u["name"] == compte)
        return api.OpenMetadata(env["OPENMETADATA_URL"], api.se_connecter(env["OPENMETADATA_URL"], email, env[variable]))

    return connecter


COMPTES_API = "referentiel-postgres.referentiel.api.utilisateur"


def permissions(om, fqn):
    reponse = om.lire(f"v1/permissions/table/name/{documentation.quote(fqn, safe='')}")
    return {p["operation"]: p["access"] for p in reponse["permissions"]}


def test_l_analyste_ne_voit_pas_le_contenu_des_donnees_personnelles(catalogue_reel):
    acces = permissions(catalogue_reel("analyste.demo"), COMPTES_API)

    assert acces["ViewBasic"] == "allow"
    assert acces["ViewSampleData"] == acces["ViewDataProfile"] == "deny"


def test_l_analyste_ne_peut_rien_modifier(catalogue_reel):
    analyste = catalogue_reel("analyste.demo")
    table = analyste.lire(f"v1/tables/name/{documentation.quote(COMPTES_API, safe='')}")

    with pytest.raises(api.ErreurOpenMetadata, match="403"):
        analyste.modifier(f"v1/tables/{table['id']}", [{"op": "add", "path": "/description", "value": "modifiée"}])


def test_l_ingenieur_modifie_mais_ne_supprime_pas(catalogue_reel):
    acces = permissions(catalogue_reel("ingenieur.demo"), "lakehouse-clickhouse.default.gold.fact_energie_horaire")

    assert acces["EditDescription"] == acces["EditTags"] == "allow"
    assert acces["Delete"] == "deny"


def test_la_recherche_trouve_les_tables_de_chaque_couche(catalogue_reel):
    resultats = catalogue_reel("analyste.demo").lire("v1/search/query", q="consommation", index="table_search_index", size=50)
    noms = {r["_source"]["fullyQualifiedName"] for r in resultats["hits"]["hits"]}

    for couche in ("polaris.", "silver.", "gold.", "marts."):
        assert any(f".default.{couche}" in nom for nom in noms), couche


def test_la_duree_de_conservation_vient_du_cycle_de_vie():
    from transition_energetique_regionale.maintenance import lire_cycle_de_vie

    cycle = lire_cycle_de_vie()
    durees = {e["nom"]: e["proprietes"]["dureeConservation"] for e in documentation.durees_conservation(cycle)}

    assert durees['lakehouse-clickhouse.default.polaris."bronze.eco2mix_temps_reel"'] == \
        "Lignes : 395 jours, puis purge. Historique (time travel) : 7 jours."
    assert durees['lakehouse-clickhouse.default.polaris."bronze.registre"'].startswith("Lignes : illimitée.")
    assert "365 jours sans connexion" in durees[documentation.COMPTES_API]
    # Les tables que le connecteur ne catalogue pas sont ignorées.
    assert not any("sentinelle" in nom for nom in durees)
    assert len(durees) == len(cycle["tables"]) - len(documentation.HORS_CATALOGUE) + 1
