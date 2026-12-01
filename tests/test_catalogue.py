from unittest.mock import MagicMock

import pytest

from transition_energetique_regionale import catalogue


@pytest.fixture
def variables_polaris(monkeypatch):
    monkeypatch.setenv("POLARIS_URI", "http://polaris.test/api/catalog")
    monkeypatch.setenv("CATALOG_NAME", "catalogue_test")
    monkeypatch.setenv("POLARIS_INGESTION_CLIENT_ID", "identifiant")
    monkeypatch.setenv("POLARIS_INGESTION_CLIENT_SECRET", "secret")


def test_charger_catalogue_transmet_la_configuration(monkeypatch, variables_polaris):
    appels = {}

    def faux_load_catalog(nom, **proprietes):
        appels["nom"] = nom
        appels["proprietes"] = proprietes
        return "catalogue"

    monkeypatch.setattr(catalogue, "load_catalog", faux_load_catalog)

    assert catalogue.charger_catalogue() == "catalogue"
    assert appels["nom"] == "polaris"
    assert appels["proprietes"] == {
        "type": "rest",
        "uri": "http://polaris.test/api/catalog",
        "warehouse": "catalogue_test",
        "credential": "identifiant:secret",
        "scope": "PRINCIPAL_ROLE:ALL",
        "oauth2-server-uri": "http://polaris.test/api/catalog/v1/oauth/tokens",
    }


@pytest.mark.parametrize(
    "variable",
    [
        "POLARIS_URI",
        "CATALOG_NAME",
        "POLARIS_INGESTION_CLIENT_ID",
        "POLARIS_INGESTION_CLIENT_SECRET",
    ],
)
def test_charger_catalogue_exige_chaque_variable(
    monkeypatch, variables_polaris, variable
):
    monkeypatch.delenv(variable)

    with pytest.raises(KeyError, match=variable):
        catalogue.charger_catalogue()


def test_charger_catalogue_n_utilise_pas_l_administrateur(monkeypatch, variables_polaris):
    monkeypatch.setenv("POLARIS_ADMIN_CLIENT_ID", "admin")
    monkeypatch.setenv("POLARIS_ADMIN_CREDENTIALS", "secret-admin")
    appels = {}
    monkeypatch.setattr(catalogue, "load_catalog", lambda nom, **proprietes: appels.update(proprietes))

    catalogue.charger_catalogue()

    assert "admin" not in appels["credential"]


# --- verifier_namespace ---


def test_verifier_namespace_accepte_un_namespace_existant():
    faux = MagicMock()
    faux.namespace_exists.return_value = True

    catalogue.verifier_namespace(faux, "bronze")

    faux.namespace_exists.assert_called_once_with("bronze")


def test_verifier_namespace_ne_cree_jamais_le_namespace():
    faux = MagicMock()
    faux.namespace_exists.return_value = False

    with pytest.raises(RuntimeError, match="polaris-setup"):
        catalogue.verifier_namespace(faux, "bronze")

    faux.create_namespace.assert_not_called()
    faux.create_namespace_if_not_exists.assert_not_called()


def test_charger_catalogue_avec_le_principal_de_maintenance(monkeypatch, variables_polaris):
    appels = {}
    monkeypatch.setenv("POLARIS_MAINTENANCE_CLIENT_ID", "maintenance")
    monkeypatch.setenv("POLARIS_MAINTENANCE_CLIENT_SECRET", "secret-maintenance")
    monkeypatch.setattr(catalogue, "load_catalog", lambda nom, **proprietes: appels.update(proprietes))

    catalogue.charger_catalogue("MAINTENANCE")

    assert appels["credential"] == "maintenance:secret-maintenance"
