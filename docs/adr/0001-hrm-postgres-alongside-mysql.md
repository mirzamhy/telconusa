# HRM uses PostgreSQL alongside MySQL

The HRM implementation comes from `raphaeladikara/hrm-iak`, which is built on PostgreSQL (schema
`hrm`, `jsonb`, `on conflict`, plpgsql triggers) and cannot run on the repo's MySQL without a
rewrite. We run one `postgres:16` service in `docker-compose.yml` for HRM only, with schema files
`services/hrm-api/db/01..08.sql` applied on first boot; CRM, SCM, and Finance keep MySQL.

Considered options: port the schema to MySQL (weeks of work, loses the tested triggers), use the
upstream Supabase database (external dependency, project pauses after 7 days idle), or run HRM
outside compose (breaks one-command demo and CI). The chosen path costs a second database engine
in the demo stack and a Postgres service in CI; the MySQL `telconusa_hrm` database is left
unused and can be removed later without data loss.
