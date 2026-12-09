-- Journal commun des services (extrait réécrit pour ce dépôt).
-- Tous les services et les agents distants écrivent ici par lots ; l'interface lit par pages
-- (curseur sur l'identifiant), suit le flux en direct (SSE) et regroupe les répétitions par empreinte.

CREATE TABLE journal (
    id          bigserial PRIMARY KEY,
    ts          timestamptz NOT NULL DEFAULT now(),
    niveau      text        NOT NULL CHECK (niveau IN ('debug', 'info', 'warning', 'error', 'critical')),
    service     text        NOT NULL,          -- collecte, api, agent:<machine>...
    evenement   text        NOT NULL,          -- clé stable, ex. 'pouls.echec'
    message     text,
    empreinte   text        NOT NULL,          -- hash(service, evenement, gabarit du message)
    contexte    jsonb       NOT NULL DEFAULT '{}'::jsonb,
    commit_code text                            -- version du code qui a écrit la ligne
);

-- Pagination par curseur et filtres usuels.
CREATE INDEX journal_ts_idx        ON journal (ts DESC, id DESC);
CREATE INDEX journal_service_idx   ON journal (service, ts DESC);
CREATE INDEX journal_niveau_idx    ON journal (niveau, ts DESC) WHERE niveau IN ('warning', 'error', 'critical');
CREATE INDEX journal_empreinte_idx ON journal (empreinte, ts DESC);

-- Rétention par niveau : les erreurs vivent plus longtemps que le bruit.
-- (lancé par une tâche périodique, par paquets pour ne pas verrouiller la table)
-- DELETE FROM journal WHERE id IN (
--   SELECT id FROM journal
--   WHERE (niveau = 'debug' AND ts < now() - interval '2 days')
--      OR (niveau = 'info'  AND ts < now() - interval '14 days')
--      OR (ts < now() - interval '90 days')
--   LIMIT 50000);

-- Alertes : une seule alerte ouverte par clé ; elle se ferme après deux passes sans cause.
CREATE TABLE alertes (
    id         bigserial PRIMARY KEY,
    regle      text        NOT NULL,           -- service_muet, disque, memoire, sauvegarde...
    cle        text        NOT NULL,           -- objet concerné (service, point de montage...)
    gravite    text        NOT NULL,
    ouverte_le timestamptz NOT NULL DEFAULT now(),
    fermee_le  timestamptz,
    passes_ok  int         NOT NULL DEFAULT 0,
    detail     jsonb       NOT NULL DEFAULT '{}'::jsonb
);
CREATE UNIQUE INDEX alertes_ouverte_unique ON alertes (regle, cle) WHERE fermee_le IS NULL;
