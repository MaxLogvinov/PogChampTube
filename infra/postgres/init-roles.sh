#!/bin/sh
# Runs once, on the first start of an empty data directory (docker-entrypoint-initdb.d).
# Creates the roles from docs/database.md -> "Роли и права":
#   postgres    bootstrap superuser, used only here and by the image itself
#   pct_owner   owns the databases and schemas, runs migrations; NOT a superuser
#   pct_api     DML on all tables (default privileges), no DDL
#   pct_worker  only what each migration grants explicitly
# Two databases with identical permissions: the app's and "<db>_test" for the test suite,
# so tests can wipe their tables without ever touching real data.
set -eu

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    -v owner_password="$PG_OWNER_PASSWORD" \
    -v api_password="$PG_API_PASSWORD" \
    -v worker_password="$PG_WORKER_PASSWORD" \
    -v test_db="${POSTGRES_DB}_test" <<'SQL'
CREATE ROLE pct_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'owner_password';
CREATE ROLE pct_api LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'api_password';
CREATE ROLE pct_worker LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'worker_password';
CREATE DATABASE :"test_db" OWNER pct_owner;
SQL

for db in "$POSTGRES_DB" "${POSTGRES_DB}_test"; do
    psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$db" -v db="$db" <<'SQL'
ALTER DATABASE :"db" OWNER TO pct_owner;
ALTER SCHEMA public OWNER TO pct_owner;

REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db" TO pct_api, pct_worker;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO pct_api, pct_worker;

-- api: full DML on every table pct_owner creates from now on. No DDL.
ALTER DEFAULT PRIVILEGES FOR ROLE pct_owner IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO pct_api;
ALTER DEFAULT PRIVILEGES FOR ROLE pct_owner IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO pct_api;
-- worker: nothing by default; each migration grants exactly what it needs.
SQL
done
