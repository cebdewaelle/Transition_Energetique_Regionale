--
-- Comptes de l'API REST, dans un schéma séparé du référentiel.
--
-- Données personnelles (identifiant d'une personne) : inscrites au registre des traitements.
-- Le mot de passe n'est jamais stocké, seulement son hachage (Argon2).
--
-- Rejouable : le schéma et la table ne sont créés que s'ils n'existent pas.
--

CREATE SCHEMA IF NOT EXISTS api;

CREATE TABLE IF NOT EXISTS api.utilisateur (
    identifiant       varchar(64) PRIMARY KEY CHECK (identifiant ~ '^[a-z0-9_.-]{3,64}$'),
    hash_mot_de_passe text        NOT NULL CHECK (hash_mot_de_passe LIKE '$argon2%'),
    profil            text        NOT NULL CHECK (profil IN ('partenaire', 'analyste')),
    actif             boolean     NOT NULL DEFAULT true,
    cree_le           timestamptz NOT NULL DEFAULT now()
);

-- Dates du tri RGPD (docs/rgpd/procedure_tri.md) : un compte sans connexion depuis 12 mois est
-- désactivé, puis supprimé 3 mois après sa désactivation. Ajoutées après coup : IF NOT EXISTS.
ALTER TABLE api.utilisateur ADD COLUMN IF NOT EXISTS derniere_connexion timestamptz;
ALTER TABLE api.utilisateur ADD COLUMN IF NOT EXISTS desactive_le timestamptz;

COMMENT ON TABLE api.utilisateur IS 'Comptes de l''API REST. Le profil fixe les données accessibles.';
COMMENT ON COLUMN api.utilisateur.hash_mot_de_passe IS 'Hachage Argon2 du mot de passe, jamais le mot de passe lui-même.';
COMMENT ON COLUMN api.utilisateur.profil IS 'partenaire : agrégats mensuels ; analyste : agrégats mensuels et détail journalier.';
COMMENT ON COLUMN api.utilisateur.actif IS 'Un compte désactivé ne peut plus obtenir de jeton, sans perdre son historique.';
COMMENT ON COLUMN api.utilisateur.derniere_connexion IS 'Dernier jeton délivré : le tri RGPD désactive un compte inactif.';
COMMENT ON COLUMN api.utilisateur.desactive_le IS 'Date de désactivation : le compte est supprimé au bout du délai prévu.';
