-- plsql-lint: disable-file=LG06 justify=Postgres demo project

-- Which documents may the current user read? Looked up live on every search.
CREATE FUNCTION allowed_document_ids() RETURNS SETOF INT
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT document_access.document_id
  FROM document_access
  JOIN user_groups ON user_groups.group_id = document_access.group_id
  WHERE user_groups.user_id = NULLIF(current_setting('app.user_id', TRUE), '')
$$;
ALTER FUNCTION allowed_document_ids() OWNER TO rag_owner;
REVOKE ALL ON FUNCTION allowed_document_ids() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION allowed_document_ids() TO rag_app;

ALTER TABLE documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE documents FORCE ROW LEVEL SECURITY;
ALTER TABLE chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE chunks FORCE ROW LEVEL SECURITY;

-- Secure version: only permitted rows exist for this account.
CREATE POLICY app_reads_allowed ON documents FOR SELECT TO rag_app
  USING (id IN (SELECT allowed_document_ids()));
CREATE POLICY app_reads_allowed ON chunks FOR SELECT TO rag_app
  USING (document_id IN (SELECT allowed_document_ids()));

-- DELIBERATELY INSECURE: the comparison version sees every row.
CREATE POLICY leaky_reads_all ON documents FOR SELECT TO rag_leaky USING (TRUE);
CREATE POLICY leaky_reads_all ON chunks FOR SELECT TO rag_leaky USING (TRUE);

-- The loader manages all documents. The API never uses this account.
CREATE POLICY ingest_all ON documents TO rag_ingest USING (TRUE) WITH CHECK (TRUE);
CREATE POLICY ingest_all ON chunks TO rag_ingest USING (TRUE) WITH CHECK (TRUE);
