-- plsql-lint: disable-file=LG06 justify=Postgres demo project
-- Fixed demo passwords. Acceptable only because the database port is never
-- published outside Docker and all the data is made up.
CREATE ROLE rag_ingest LOGIN PASSWORD 'demo-ingest';
CREATE ROLE rag_app    LOGIN PASSWORD 'demo-app';
CREATE ROLE rag_leaky  LOGIN PASSWORD 'demo-leaky';

-- Loads documents and manages access. Used by the loader, never by the API.
GRANT SELECT, INSERT, UPDATE, DELETE ON documents, document_access, chunks TO rag_ingest;
GRANT SELECT ON groups TO rag_ingest;

-- Secure version. No access to the access lists or to copied_groups.
GRANT SELECT (id, file_name, title) ON documents TO rag_app;
GRANT SELECT (id, document_id, text, embedding) ON chunks TO rag_app;
GRANT INSERT ON audit_log TO rag_app;

-- DELIBERATELY INSECURE comparison version.
GRANT SELECT ON documents, chunks, user_groups TO rag_leaky;
GRANT INSERT ON audit_log TO rag_leaky;
