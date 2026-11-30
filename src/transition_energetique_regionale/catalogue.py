import os

from pyiceberg.catalog import Catalog, load_catalog


def charger_catalogue() -> Catalog:
    """Charge le catalogue Polaris avec le principal de l'ingestion.

    Ce principal (rôle alimentation_source) crée, écrit et relit les tables du namespace
    bronze. Il ne peut ni supprimer une table, ni créer un namespace, ni écrire ailleurs.

    Returns:
        Catalog: Le catalogue Polaris chargé.
    """
    return load_catalog(
        "polaris",
        **{
            "type": "rest",
            "uri": os.environ["POLARIS_URI"],
            "warehouse": os.environ["CATALOG_NAME"],
            "credential": f"{os.environ['POLARIS_INGESTION_CLIENT_ID']}:{os.environ['POLARIS_INGESTION_CLIENT_SECRET']}",
            "scope": "PRINCIPAL_ROLE:ALL",
        },
    )


def verifier_namespace(catalogue: Catalog, namespace: str) -> None:
    """Vérifie qu'un namespace existe, sans chercher à le créer.

    Le principal de l'ingestion n'a pas le droit de créer un namespace : Polaris refuse même
    create_namespace_if_not_exists sur un namespace existant. Le namespace bronze est créé
    par la mise en place (polaris-setup).

    Args:
        catalogue (Catalog): Le catalogue Polaris.
        namespace (str): Le nom du namespace, par exemple bronze.

    Raises:
        RuntimeError: Si le namespace n'existe pas.
    """
    if not catalogue.namespace_exists(namespace):
        raise RuntimeError(
            f"Namespace {namespace} absent du catalogue : relancer la mise en place (polaris-setup)"
        )
