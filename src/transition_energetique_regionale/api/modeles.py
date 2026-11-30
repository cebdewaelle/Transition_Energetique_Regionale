from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

# Modèles des réponses : FastAPI en tire les schémas de la documentation OpenAPI.

TypeJour = Literal["férié", "dimanche", "samedi", "ouvré"]


class Jeton(BaseModel):
    access_token: str = Field(description="Jeton JWT, à envoyer dans l'en-tête Authorization: Bearer <jeton>")
    token_type: Literal["bearer"] = "bearer"
    expire_dans: int = Field(description="Durée de validité du jeton, en secondes", examples=[1800])


class Sante(BaseModel):
    api: Literal["ok"] = "ok"
    clickhouse: Literal["ok", "indisponible"]
    referentiel: Literal["ok", "indisponible"]


class Region(BaseModel):
    code_region: str = Field(examples=["28"])
    nom_region: str = Field(examples=["Normandie"])
    population: int = Field(examples=[3317023])
    nb_departements: int = Field(examples=[5])


class CouvertureMensuelle(BaseModel):
    mois: date = Field(description="Premier jour du mois", examples=["2025-06-01"])
    consommation_gwh: float
    production_enr_gwh: float
    taux_couverture_enr: float = Field(description="Part de la consommation couverte par les renouvelables, en %")
    part_eolien: float = Field(description="en % de la consommation")
    part_solaire: float = Field(description="en % de la consommation")
    part_hydraulique: float = Field(description="en % de la consommation")
    part_bioenergies: float = Field(description="en % de la consommation")
    nb_heures: int
    nb_heures_suspectes: int = Field(description="Heures dont les deux demi-heures se contredisent dans la source")


class CouvertureAnnuelle(BaseModel):
    code_region: str
    nom_region: str
    consommation_gwh: float
    production_enr_gwh: float
    taux_couverture_enr: float = Field(description="Rapport des sommes de l'année, en %")
    nb_mois: int = Field(description="Nombre de mois de l'année présents dans les données")
    nb_heures_suspectes: int


class ConsommationJour(BaseModel):
    date_jour: date
    type_jour: TypeJour
    nom_ferie: str | None = Field(description="Nom du jour férié national, vide pour un autre jour")
    consommation_mwh: float
    consommation_kwh_par_habitant: float
    dju: float = Field(description="Degrés-jours unifiés, méthode « météo », base 18 °C")
    temperature_min: float
    temperature_max: float


class PageConsommation(BaseModel):
    total: int = Field(description="Nombre total de jours correspondant aux filtres")
    limite: int
    decalage: int
    elements: list[ConsommationJour]
