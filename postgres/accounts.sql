-- Účty v PostgreSQL. Spúšťa ich `just accounts`; dá sa spustiť opakovane.
-- Premenné (psql -v): grafana_user, grafana_password, participant_user, participant_password
--
--   lektor    – superpoužívateľ (POSTGRES_USER), vytvorí ho kontajner
--   grafana   – iba čítanie všetkého, čo vytvorí lektor alebo účastník
--   ucastnik  – spoločný účet účastníkov; každý si vytvorí vlastnú schému (u_priezvisko)

\set ON_ERROR_STOP on

-- Role (heslo sa vždy zosynchronizuje s .env)
SELECT format('CREATE ROLE %I LOGIN', :'grafana_user')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'grafana_user') \gexec
SELECT format('CREATE ROLE %I LOGIN', :'participant_user')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'participant_user') \gexec
SELECT format('ALTER ROLE %I LOGIN PASSWORD %L', :'grafana_user', :'grafana_password') \gexec
SELECT format('ALTER ROLE %I LOGIN PASSWORD %L', :'participant_user', :'participant_password') \gexec

-- Prístup k databáze; účastník môže vytvárať vlastné schémy
SELECT format('GRANT CONNECT ON DATABASE %I TO %I, %I',
              current_database(), :'grafana_user', :'participant_user') \gexec
SELECT format('GRANT CREATE ON DATABASE %I TO %I', current_database(), :'participant_user') \gexec

-- Existujúce schémy a tabuľky: Grafana a účastník čítajú všetko
SELECT format('GRANT USAGE ON SCHEMA %I TO %I, %I', nspname, :'grafana_user', :'participant_user')
FROM pg_namespace
WHERE nspname NOT LIKE 'pg\_%' AND nspname <> 'information_schema' \gexec
SELECT format('GRANT SELECT ON ALL TABLES IN SCHEMA %I TO %I, %I', nspname, :'grafana_user', :'participant_user')
FROM pg_namespace
WHERE nspname NOT LIKE 'pg\_%' AND nspname <> 'information_schema' \gexec

-- Budúce schémy a tabuľky lektora: čítajú Grafana aj účastník
SELECT format('ALTER DEFAULT PRIVILEGES FOR ROLE %I GRANT USAGE ON SCHEMAS TO %I, %I',
              current_user, :'grafana_user', :'participant_user') \gexec
SELECT format('ALTER DEFAULT PRIVILEGES FOR ROLE %I GRANT SELECT ON TABLES TO %I, %I',
              current_user, :'grafana_user', :'participant_user') \gexec

-- Budúce schémy a tabuľky účastníkov: číta Grafana
SELECT format('ALTER DEFAULT PRIVILEGES FOR ROLE %I GRANT USAGE ON SCHEMAS TO %I',
              :'participant_user', :'grafana_user') \gexec
SELECT format('ALTER DEFAULT PRIVILEGES FOR ROLE %I GRANT SELECT ON TABLES TO %I',
              :'participant_user', :'grafana_user') \gexec
