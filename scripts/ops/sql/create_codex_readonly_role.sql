-- Run this file with psql while connected to the target database.
-- The owner sets the password interactively with: \password codex_ro

CREATE ROLE codex_ro LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;

SELECT format('GRANT CONNECT ON DATABASE %I TO codex_ro', current_database())
\gexec
GRANT USAGE ON SCHEMA public TO codex_ro;
-- PUBLIC has CREATE on public by default on PostgreSQL versions before 15.
REVOKE CREATE ON SCHEMA public FROM codex_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO codex_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO codex_ro;
SELECT format('GRANT TEMPORARY ON DATABASE %I TO codex_ro', current_database())
\gexec

ALTER ROLE codex_ro SET statement_timeout = '10min';
