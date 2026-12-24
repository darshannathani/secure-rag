-- plsql-lint: disable-file=LG06 justify=Postgres demo project
INSERT INTO groups (id) VALUES ('all-staff'), ('hr'), ('executives');

INSERT INTO users (id, name) VALUES
  ('junior', 'Junior employee'),
  ('hr', 'HR partner'),
  ('executive', 'Executive');

-- The executive is not in hr: access follows need, not seniority.
INSERT INTO user_groups (user_id, group_id) VALUES
  ('junior', 'all-staff'),
  ('hr', 'all-staff'),
  ('hr', 'hr'),
  ('executive', 'all-staff'),
  ('executive', 'executives');
