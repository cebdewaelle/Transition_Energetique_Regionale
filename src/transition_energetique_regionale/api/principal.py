from datetime import date
from typing import Annotated

import jwt
import psycopg
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Path, Query, status
from fastapi.responses import JSONResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm

from transition_energetique_regionale.api import comptes, requetes
from transition_energetique_regionale.api.modeles import (
    ConsommationJour,
    CouvertureAnnuelle,
    CouvertureMensuelle,
    Jeton,
    PageConsommation,
    Region,
    Sante,
    TypeJour,
)
from transition_energetique_regionale.api.securite import DROITS, DUREE_JETON, creer_jeton, lire_jeton, verifier

load_dotenv()

DESCRIPTION = """
Mise à disposition des datamarts de la plateforme : consommation d'électricité, production
renouvelable et météo, par région métropolitaine (12 régions couvertes par éCO2mix).

## Authentification

1. `POST /jeton` avec un identifiant et un mot de passe (formulaire OAuth2) : la réponse
   contient un jeton JWT, valable 30 minutes.
2. Chaque appel envoie ce jeton dans l'en-tête `Authorization: Bearer <jeton>`.

Sans jeton, ou avec un jeton invalide ou expiré : **401**.

## Autorisation

| Profil | Agrégats mensuels et annuels | Détail journalier |
|---|---|---|
| `partenaire` | oui | non (**403**) |
| `analyste` | oui | oui |

## Sources

RTE / ODRE (éCO2mix régional, registre national des installations), Open-Meteo, API Géo,
Wikipédia (jours fériés, licence CC BY-SA).
"""

app = FastAPI(
    title="Transition énergétique régionale",
    version="1.0.0",
    description=DESCRIPTION,
    openapi_tags=[
        {"name": "authentification", "description": "Obtention du jeton"},
        {"name": "supervision", "description": "État du service, sans authentification"},
        {"name": "régions", "description": "Référentiel des régions"},
        {"name": "couverture", "description": "Couverture de la consommation par les renouvelables"},
        {"name": "consommation", "description": "Consommation journalière, DJU et jours fériés (profil analyste)"},
    ],
)

schema_oauth2 = OAuth2PasswordBearer(tokenUrl="jeton")

NON_AUTHENTIFIE = {401: {"description": "Jeton absent, invalide ou expiré"}}
REGION_INCONNUE = {404: {"description": "Région inconnue"}}


def utilisateur_courant(jeton: Annotated[str, Depends(schema_oauth2)]) -> dict:
    """Vérifie le jeton de la requête et renvoie son contenu (identifiant et profil)."""
    try:
        return lire_jeton(jeton)
    except jwt.InvalidTokenError:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Jeton invalide ou expiré",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None


def exiger(droit: str):
    """Dépendance FastAPI : refuse (403) un profil qui n'a pas le droit demandé."""

    def controler(utilisateur: Annotated[dict, Depends(utilisateur_courant)]) -> dict:
        if droit not in DROITS[utilisateur["profil"]]:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, f"Le profil {utilisateur['profil']} n'a pas accès à ces données"
            )
        return utilisateur

    return controler


def verifier_region(code_region: str) -> None:
    if not requetes.region_existe(code_region):
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Région inconnue : {code_region}")


def verifier_periode(debut: date | None, fin: date | None) -> None:
    if debut and fin and fin < debut:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "La fin de la période précède son début")


CodeRegion = Annotated[str, Path(pattern=r"^\d{2}$", description="Code INSEE de la région", examples=["28"])]
Debut = Annotated[date | None, Query(description="Premier jour de la période (inclus)")]
Fin = Annotated[date | None, Query(description="Dernier jour de la période (inclus)")]


@app.post(
    "/jeton",
    response_model=Jeton,
    tags=["authentification"],
    summary="Obtenir un jeton d'accès",
    responses={401: {"description": "Identifiant ou mot de passe incorrect"}},
)
def obtenir_jeton(formulaire: Annotated[OAuth2PasswordRequestForm, Depends()]) -> Jeton:
    """Échange un identifiant et un mot de passe contre un jeton JWT valable 30 minutes."""
    compte = comptes.trouver_compte(formulaire.username)
    if not verifier(formulaire.password, compte["hash_mot_de_passe"] if compte else None):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Identifiant ou mot de passe incorrect",
            headers={"WWW-Authenticate": "Bearer"},
        )
    comptes.enregistrer_connexion(compte["identifiant"])
    return Jeton(
        access_token=creer_jeton(compte["identifiant"], compte["profil"]),
        expire_dans=int(DUREE_JETON.total_seconds()),
    )


@app.get(
    "/sante",
    response_model=Sante,
    tags=["supervision"],
    summary="État de l'API et de ses sources",
    responses={503: {"description": "Une source de données ne répond pas"}},
)
def sante():
    """Vérifie que ClickHouse et la base des comptes répondent. Sans authentification."""
    try:
        comptes.trouver_compte("verification")
        referentiel = "ok"
    except (psycopg.Error, KeyError):
        referentiel = "indisponible"
    etat = Sante(clickhouse="ok" if requetes.clickhouse_disponible() else "indisponible", referentiel=referentiel)
    code = 200 if etat.clickhouse == etat.referentiel == "ok" else 503
    return JSONResponse(etat.model_dump(), status_code=code)


@app.get(
    "/regions",
    response_model=list[Region],
    tags=["régions"],
    summary="Lister les régions",
    responses=NON_AUTHENTIFIE,
)
def lister_regions(_: Annotated[dict, Depends(exiger("mensuel"))]) -> list[dict]:
    """Les 12 régions métropolitaines couvertes par éCO2mix (la Corse n'y figure pas)."""
    return requetes.regions()


@app.get(
    "/regions/{code_region}/couverture",
    response_model=list[CouvertureMensuelle],
    tags=["couverture"],
    summary="Couverture mensuelle d'une région",
    responses=NON_AUTHENTIFIE | REGION_INCONNUE,
)
def couverture_region(
    _: Annotated[dict, Depends(exiger("mensuel"))], code_region: CodeRegion, debut: Debut = None, fin: Fin = None
) -> list[dict]:
    """Couverture de la consommation par les renouvelables, mois par mois, et part de chaque
    filière. Les mois de `debut` et de `fin` sont inclus."""
    verifier_periode(debut, fin)
    verifier_region(code_region)
    return requetes.couverture_mensuelle(code_region, debut, fin)


@app.get(
    "/couverture/{annee}",
    response_model=list[CouvertureAnnuelle],
    tags=["couverture"],
    summary="Couverture annuelle des 12 régions",
    responses=NON_AUTHENTIFIE | {404: {"description": "Aucune donnée pour cette année"}},
)
def couverture_annee(
    _: Annotated[dict, Depends(exiger("mensuel"))],
    annee: Annotated[int, Path(ge=2000, le=2100, examples=[2025])],
) -> list[dict]:
    """Taux de couverture de chaque région sur l'année : rapport des sommes, et non moyenne des mois."""
    lignes = requetes.couverture_annuelle(annee)
    if not lignes:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Aucune donnée pour {annee}")
    return lignes


@app.get(
    "/regions/{code_region}/consommation",
    response_model=PageConsommation,
    tags=["consommation"],
    summary="Consommation journalière d'une région (profil analyste)",
    responses=NON_AUTHENTIFIE | REGION_INCONNUE | {403: {"description": "Profil sans accès au détail journalier"}},
)
def consommation_region(
    _: Annotated[dict, Depends(exiger("journalier"))],
    code_region: CodeRegion,
    debut: Debut = None,
    fin: Fin = None,
    type_jour: Annotated[TypeJour | None, Query(description="Ne garder qu'un type de jour")] = None,
    limite: Annotated[int, Query(ge=1, le=1000, description="Nombre de jours par page")] = 100,
    decalage: Annotated[int, Query(ge=0, description="Nombre de jours à sauter")] = 0,
) -> PageConsommation:
    """Consommation, DJU, températures et jours fériés, jour par jour, avec pagination."""
    verifier_periode(debut, fin)
    verifier_region(code_region)
    total, page = requetes.consommation_journaliere(code_region, debut, fin, type_jour, limite, decalage)
    return PageConsommation(
        total=total, limite=limite, decalage=decalage, elements=[ConsommationJour(**ligne) for ligne in page]
    )
