#!/bin/sh
# Runs once, on the first start of an empty data directory (docker-entrypoint-initdb.d).
# Creates the least-privilege application roles (docs/database.md -> "Роли и права").
# POSTGRES_USER (pct_owner) owns the schema and runs migrations.
set -eu

psql -v ON_ERROR_STOP=1 \
    --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    -v api_password="$PG_API_PASSWORD" \
    -v worker_password="$PG_WORKER_PASSWORD" \
    -v db="$POSTGRES_DB" \
    -v owner="$POSTGRES_USER" <<'SQL'
CREATE ROLE pct_api LOGIN PASSWORD :'api_password';
CREATE ROLE pct_worker LOGIN PASSWORD :'worker_password';

REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db" TO pct_api, pct_worker;

REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO pct_api, pct_worker;

-- api: full DML on every table the owner creates from now on. No DDL.
ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO pct_api;
ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO pct_api;
-- worker: nothing by default; each migration grants exactly what it needs.
SQL
