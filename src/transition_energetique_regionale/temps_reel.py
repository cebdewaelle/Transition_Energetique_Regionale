"""Éléments communs au producteur et au consommateur du flux temps réel d'éCO2mix."""

import os

import pyarrow as pa

TOPIC = "eco2mix-temps-reel"
GROUPE_CONSOMMATEUR = "ecriture-bronze"
TABLE_BRONZE = "bronze.eco2mix_temps_reel"


def brokers() -> str:
    """Adresse de Redpanda, depuis la machine hôte par défaut."""
    return os.environ.get("REDPANDA_BROKERS", "localhost:19092")


# Champs de la source, avec les types qu'elle déclare : les champs déclarés en texte (pompage,
# batteries) restent du texte en Bronze et sont convertis en Silver.
CHAMPS_TEXTE = ["code_insee_region", "libelle_region", "nature", "date", "heure", "pompage",
                "stockage_batterie", "destockage_batterie"]
CHAMPS_ENTIERS = ["consommation", "thermique", "nucleaire", "eolien", "solaire", "hydraulique",
                  "bioenergies", "ech_physiques"]
CHAMPS_DECIMAUX = [f"{prefixe}_{filiere}" for filiere in
                   ["thermique", "nucleaire", "eolien", "solaire", "hydraulique", "bioenergies"]
                   for prefixe in ("tco", "tch")]
CHAMPS_SOURCE = CHAMPS_TEXTE + ["date_heure"] + CHAMPS_ENTIERS + CHAMPS_DECIMAUX

SCHEMA = pa.schema(
    [(champ, pa.string()) for champ in CHAMPS_TEXTE]
    + [("date_heure", pa.timestamp("us", tz="UTC"))]
    + [(champ, pa.int64()) for champ in CHAMPS_ENTIERS]
    + [(champ, pa.float64()) for champ in CHAMPS_DECIMAUX]
    + [
        # Traçabilité : quand et d'où vient chaque ligne.
        ("date_publication", pa.timestamp("us", tz="UTC")),
        ("date_reception", pa.timestamp("us", tz="UTC")),
        ("partition_kafka", pa.int32()),
        ("offset_kafka", pa.int64()),
    ]
)


def schema_message() -> dict:
    """Schéma JSON des messages du topic, publié dans le registre de schémas de Redpanda.

    Il documente le contrat entre le producteur et le consommateur, et le catalogue de données
    le reprend pour décrire le topic. Hors champs obligatoires, une valeur peut être nulle
    (quart d'heure non encore mesuré pour une filière) : le catalogue ne lit pas les types
    multiples comme ["integer", "null"], la nullité est donc indiquée dans la description.
    """
    proprietes = {champ: {"type": "string", "description": "Texte, peut être nul"} for champ in CHAMPS_TEXTE}
    proprietes |= {champ: {"type": "integer", "description": "En MW, peut être nul"} for champ in CHAMPS_ENTIERS}
    proprietes |= {champ: {"type": "number", "description": "En %, peut être nul"} for champ in CHAMPS_DECIMAUX}
    proprietes["code_insee_region"] = {"type": "string", "description": "Code Insee de la région (clé du message)"}
    proprietes["date_heure"] = {"type": "string", "format": "date-time", "description": "Début du quart d'heure"}
    proprietes["date_publication"] = {"type": "string", "format": "date-time",
                                      "description": "Heure de publication par le producteur"}
    return {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "title": "Relevé éCO2mix temps réel",
        "description": "Un relevé d'une région pour un quart d'heure, publié par le producteur.",
        "type": "object",
        "properties": proprietes,
        "required": ["code_insee_region", "date_heure", "consommation", "date_publication"],
    }
