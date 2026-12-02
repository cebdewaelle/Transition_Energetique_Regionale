import importlib.util
import re
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[1]
DOCUMENTS = [RACINE / "README.md", *sorted((RACINE / "docs").rglob("*.md"))]


def charger_generateur():
    spec = importlib.util.spec_from_file_location("generer_env", RACINE / "docker" / "generer-env.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def variables(texte):
    return dict(ligne.split("=", 1) for ligne in texte.splitlines() if "=" in ligne and not ligne.startswith("#"))


# --- générateur de .env ---


def test_le_fichier_genere_a_toutes_les_variables_de_l_exemple_dans_le_meme_ordre():
    exemple = (RACINE / ".env.example").read_text()

    assert list(variables(charger_generateur().generer(exemple))) == list(variables(exemple))


def test_chaque_secret_est_remplace_et_les_valeurs_produites_plus_tard_restent_vides():
    exemple = variables((RACINE / ".env.example").read_text())
    genere = variables(charger_generateur().generer((RACINE / ".env.example").read_text()))

    for nom, valeur in genere.items():
        if re.match(r"^POLARIS_(CLICKHOUSE|INGESTION|MAINTENANCE)_CLIENT_(ID|SECRET)$|^OPENMETADATA_JWT_TOKEN$", nom):
            assert valeur == "", nom
        elif re.search(r"PASSWORD|SECRET|CREDENTIALS|CLE_JETON|FERNET", nom):
            assert valeur and valeur != exemple[nom], nom
        else:
            assert valeur == exemple[nom], nom


def test_deux_generations_donnent_des_secrets_differents():
    generateur, exemple = charger_generateur(), (RACINE / ".env.example").read_text()

    assert variables(generateur.generer(exemple))["POSTGRES_PASSWORD"] != variables(generateur.generer(exemple))["POSTGRES_PASSWORD"]


def test_aucun_mot_de_passe_ne_commence_par_un_tiret():
    # clickhouse-client --password "-abc" prendrait la valeur pour une option. Un tirage sur 32
    # environ commence par un tiret : 200 tirages en rencontrent presque sûrement.
    generateur = charger_generateur()

    assert all(generateur.valeur_secrete("CLICKHOUSE_PASSWORD")[0].isalnum() for _ in range(200))


def test_les_mots_de_passe_d_openmetadata_respectent_sa_politique():
    valeur = charger_generateur().valeur_secrete("OPENMETADATA_ADMIN_PASSWORD")

    assert re.search(r"[A-Z]", valeur) and re.search(r"[a-z]", valeur) and re.search(r"\d", valeur)
    assert re.search(r"[^A-Za-z0-9]", valeur) and len(valeur) >= 8


def test_un_env_existant_n_est_jamais_ecrase(tmp_path, monkeypatch):
    generateur = charger_generateur()
    (tmp_path / ".env").write_text("SECRET=a-garder\n")
    (tmp_path / ".env.example").write_text("SECRET=exemple\n")
    monkeypatch.setattr(generateur, "RACINE", tmp_path)
    monkeypatch.setattr("sys.argv", ["generer-env.py"])

    with pytest.raises(SystemExit, match="existe déjà"):
        exec(compile((RACINE / "docker" / "generer-env.py").read_text(), "generer-env.py", "exec"),
             {"__name__": "__main__", "__file__": str(tmp_path / "docker" / "generer-env.py")})

    assert (tmp_path / ".env").read_text() == "SECRET=a-garder\n"


# --- liens de la documentation ---


@pytest.mark.parametrize("document", DOCUMENTS, ids=lambda d: str(d.relative_to(RACINE)))
def test_chaque_lien_relatif_mene_a_un_fichier_existant(document):
    liens = re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", document.read_text())
    cassés = [lien for lien in liens if "://" not in lien and not (document.parent / lien).exists()]

    assert cassés == []


@pytest.mark.parametrize("document", DOCUMENTS, ids=lambda d: str(d.relative_to(RACINE)))
def test_chaque_ancre_du_sommaire_existe(document):
    texte = document.read_text()

    def ancre(titre):
        # Règle de GitHub : minuscules, ponctuation retirée, espaces en tirets.
        return re.sub(r"\s", "-", re.sub(r"[^\w\s-]", "", titre.strip().lower()))

    ancres = {ancre(t) for t in re.findall(r"^#+ (.+)$", texte, re.M)}
    liens = re.findall(r"\]\(#([^)]+)\)", texte)

    assert [lien for lien in liens if lien not in ancres] == []


# --- sources des images des schémas ---

SCHEMAS = {
    "flux_de_donnees": ("architecture.md", 0),
    "service_exploitation": ("architecture.md", 1),
    "constellation": ("modeles.md", 0),
}


@pytest.mark.parametrize("nom", SCHEMAS)
def test_chaque_source_d_image_est_identique_au_schema_du_document(nom):
    # Les images des rapports sont exportées depuis ces fichiers : un schéma modifié dans un
    # document doit l'être aussi dans sa source, puis réexporté.
    document, rang = SCHEMAS[nom]
    blocs = re.findall(r"```mermaid\n(.*?)```", (RACINE / "docs" / document).read_text(), re.S)

    assert (RACINE / "docs" / "screenshots" / f"{nom}.mmd").read_text() == blocs[rang]


# --- documentation des accès ---


def noms_crees_par_les_scripts_de_droits():
    """Chaque rôle, compte, groupe ou équipe que les scripts de droits créent."""
    docker = RACINE / "docker"
    noms = set(re.findall(r"CREATE ROLE IF NOT EXISTS (\w+)", (docker / "clickhouse" / "create-access.sh").read_text()))
    exemple = dict(l.split("=", 1) for l in (RACINE / ".env.example").read_text().splitlines() if "=" in l and not l.startswith("#"))
    noms |= {exemple[v] for v in re.findall(r"CREATE USER IF NOT EXISTS \$(\w+)", (docker / "clickhouse" / "create-access.sh").read_text())}
    polaris = (docker / "polaris" / "create-access.sh").read_text()
    noms |= set(re.findall(r'"(?:catalogRole|principalRole)": \{"name": "(\w+)"\}', polaris))
    noms |= set(re.findall(r'"group\\?": \\?"([\w-]+)', (docker / "rustfs" / "create-access.sh").read_text()))
    noms |= {exemple[v] for v in re.findall(r"-v \w+_user=\"\$(\w+)\"", (docker / "postgres" / "create-referentiel.sh").read_text())}
    import yaml
    organisation = yaml.safe_load((docker / "openmetadata" / "organisation.yml").read_text())
    noms |= {e["name"] for cle in ("equipes", "roles", "politiques", "utilisateurs") for e in organisation[cle]}
    return noms


def test_chaque_role_et_compte_cree_est_documente():
    documentation = (RACINE / "docs" / "acces.md").read_text()
    noms = noms_crees_par_les_scripts_de_droits()

    assert len(noms) > 25
    assert sorted(n for n in noms if f"`{n}`" not in documentation) == []
