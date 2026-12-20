-- Exécuté une seule fois, au premier démarrage de PostgreSQL (volume vide).
-- Une base et un utilisateur par service : rides ne peut pas lire les factures, invoicing ne peut pas lire les courses.
CREATE USER rides WITH PASSWORD 'rides';
CREATE DATABASE rides OWNER rides;
CREATE USER invoicing WITH PASSWORD 'invoicing';
CREATE DATABASE invoicing OWNER invoicing;
REVOKE CONNECT ON DATABASE rides FROM PUBLIC;
REVOKE CONNECT ON DATABASE invoicing FROM PUBLIC;
