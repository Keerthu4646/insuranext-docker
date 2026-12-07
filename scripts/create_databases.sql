-- Local (non-Docker) databases: one per microservice, owned by user "insurance" (dev password "insurance").
CREATE USER insurance WITH PASSWORD 'insurance' CREATEDB;
CREATE DATABASE auth_db OWNER insurance;
CREATE DATABASE customer_db OWNER insurance;
CREATE DATABASE premium_db OWNER insurance;
CREATE DATABASE policy_db OWNER insurance;
CREATE DATABASE payment_db OWNER insurance;
CREATE DATABASE notification_db OWNER insurance;
CREATE DATABASE admin_db OWNER insurance;
CREATE DATABASE document_db OWNER insurance;
CREATE DATABASE claims_db OWNER insurance;
