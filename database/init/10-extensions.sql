-- Executed only when PostgreSQL initializes an empty data volume.
\connect uhai
CREATE EXTENSION IF NOT EXISTS postgis;
ALTER DATABASE uhai SET timezone TO 'UTC';
