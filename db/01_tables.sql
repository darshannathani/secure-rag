-- plsql-lint: disable-file=LG06 justify=Postgres demo project
-- Runs once, when the database is first created.
CREATE EXTENSION vector;

-- Owns every table. Nobody can log in with it, and the API never uses it.
CREATE ROLE rag_owner NOLOGIN;
GRANT USAGE, CREATE ON SCHEMA public TO rag_owner;
SET ROLE rag_owner;

CREATE TABLE users (
  id   text PRIMARY KEY,
  name text NOT NULL
);

CREATE TABLE groups (
  id text PRIMARY KEY
);

CREATE TABLE user_groups (
  user_id  text REFERENCES users,
  group_id text REFERENCES groups,
  PRIMARY KEY (user_id, group_id)
);

CREATE TABLE documents (
  id        INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  file_name text NOT NULL UNIQUE,
  title     text NOT NULL
);

-- The only source of truth for who can read what.
CREATE TABLE document_access (
  document_id INT  REFERENCES documents ON DELETE CASCADE,
  group_id    text REFERENCES groups,
  PRIMARY KEY (document_id, group_id)
);

CREATE TABLE chunks (
  id            INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  document_id   INT NOT NULL REFERENCES documents ON DELETE CASCADE,
  text          text NOT NULL,
  embedding     vector(384) NOT NULL,
  -- A copy of the access list made at loading time. Used only by the
  -- deliberately insecure comparison version. It goes stale.
  copied_groups text[] NOT NULL
);

CREATE TABLE audit_log (
  id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  at        timestamptz NOT NULL DEFAULT now(),
  user_id   text NOT NULL,
  version   text NOT NULL,
  question  text NOT NULL,
  chunk_ids INT[] NOT NULL
);

RESET ROLE;
