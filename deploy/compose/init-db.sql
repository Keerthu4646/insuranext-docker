-- One database per service (database-per-service pattern). Same Postgres instance for local/dev only.
CREATE DATABASE auth_db;
CREATE DATABASE customer_db;
CREATE DATABASE premium_db;
CREATE DATABASE policy_db;
CREATE DATABASE payment_db;
CREATE DATABASE notification_db;
CREATE DATABASE admin_db;
CREATE DATABASE document_db;
CREATE DATABASE claims_db;
