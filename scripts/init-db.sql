-- =============================================================================
-- PostgreSQL Initialization Script
-- =============================================================================

-- Create extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";
CREATE EXTENSION IF NOT EXISTS "btree_gin";

-- Set default timezone
SET timezone = 'UTC';

-- Grant privileges (in case custom user is used)
-- GRANT ALL PRIVILEGES ON DATABASE green_power TO postgres;
