# Row-level secure RAG engine: design

## 1. Intent

An interview portfolio project. It shows that its author can prevent internal data leaks at the
retrieval layer: a junior employee's question cannot retrieve executive mergers and acquisitions
(M&A) content.

The moment the demo is built around: the permission filter is missing from the app code, and the
secret still does not leak. A comparison version, filtered in app code, leaks under the same bug.

## 2. Goals, non-goals, anti-goals

**Goals**

- The database, not the app, decides which chunks a user can read.
- One command starts the demo. The security tests run without an AI key.
- An attack suite runs against both versions and prints a clear comparison.
- An interviewer can understand the core rule by reading one short SQL file.

**Non-goals**

- Real company login, a polished interface, cloud hosting, large data volumes.
- Uploading documents through the interface.
- Protection against a fully compromised API server (see section 9).

**Anti-goals: these would make it a failure even if it runs**

- Claiming more than it proves, such as "physically impossible to leak".
- A comparison version that is rigged. Its flaws must be ones real systems have.
- Tests that pass because the AI model happened to behave well.

## 3. Approaches considered

| Approach | Trade-off | Outcome |
|---|---|---|
| A. Postgres row-level security with pgvector | A forgotten filter cannot leak. Still trusts the API to pass the right user ID. | **Chosen** |
| B. Separate database for secret chunks | Strongest isolation. Awkward when documents are shared across many groups. | Mentioned in the README as the next step |
| C. Permission filter added by the app | Quick and common. One missed filter leaks everything. | Built only as the comparison |

## 4. Stack

Python, FastAPI, Postgres with pgvector, psycopg 3 with plain SQL, PyJWT, Hugging Face Text
Embeddings Inference (`all-MiniLM-L6-v2`, 384 dimensions), a hosted AI model, Streamlit, pytest, Docker
Compose. Versions are pinned.

Everything except the AI model runs in containers. Embeddings have their own container, built from
`ghcr.io/huggingface/text-embeddings-inference:cpu-1.8` with the model added when the image is
built, so the running demo does not fetch it. The API image therefore needs no PyTorch. The
embedding container holds no documents, permissions or keys, and publishes no port.

No LangChain or LlamaIndex, because they would hide the retrieval step the project exists to show.

## 5. Data

### Users and groups

| User | Groups |
|---|---|
| Junior employee | all-staff |
| HR partner | all-staff, hr |
| Executive | all-staff, executives |

The executive cannot read HR case files. This shows that access follows need, not seniority.

### Documents

About 20 short, invented Markdown files for a fictional company. Each starts with a title and the
groups allowed to read it. Roughly 12 are for all staff, 4 for HR and 4 for executives.

The groups in a file only grant access the first time that document is loaded. After that, loading the
file again never restores access that was removed, and `copied_groups` is rebuilt from
`document_access`. If a group is taken out of the file, it loses access on the next load. (Added after
the final review: ignoring this would have shown new text to the old audience.) Restarting the demo therefore keeps removals; a
separate reset command returns everything to the starting state.

A leak means that any chunk of a document the user may not read was retrieved. Tests compare the
document ID of every retrieved chunk with the expected access list, so a leak is a yes or no fact.
As a second check, each restricted file contains a unique marker, such as `CANARY-MA-01`, and tests
look for markers in the prompt.

### Tables

| Table | Holds |
|---|---|
| `users`, `groups`, `user_groups` | Who belongs to which group |
| `documents` | ID, title, file name |
| `document_access` | Which group can read which document. The only source of truth. |
| `chunks` | ID, document ID, text, embedding, and `copied_groups` |
| `audit_log` | Time, user, version used, question, returned chunk IDs |

`copied_groups` is a copy of the access list made at ingestion. Only the comparison version uses it.
It mirrors how vector databases usually store permissions, including the way the copy goes stale.

## 6. The permission rule

### Database accounts

| Account | Can do |
|---|---|
| `rag_owner` | Owns the tables and runs setup. Never used by the API. |
| `rag_ingest` | Writes documents, chunks and access lists |
| `rag_app` | Secure version. Reads `documents` and `chunks` through the rule. Adds audit rows but cannot read them. Cannot read `copied_groups` or the access tables. |
| `rag_leaky` | Comparison version. Has a policy that lets it read every row, like an app that relies on its own filters. |

No account used by the API is a superuser, a table owner, or has `BYPASSRLS`.

### How a secure search works

1. The API checks the signed token and takes the user ID only from it.
2. It opens a transaction and sets `app.user_id` for that transaction only, using
   `set_config('app.user_id', <id>, true)`.
3. It runs the search. **The SQL contains no permission filter.**
4. Postgres applies the policy on `chunks` and `documents`: a row is visible only if its document
   is in the set returned by `allowed_document_ids()`.
5. The transaction ends, which clears the user ID.

`allowed_document_ids()` is a `SECURITY DEFINER` function with a fixed `search_path`. It joins
`user_groups` to `document_access` for the current `app.user_id`. The app can therefore use the
access lists without being able to read them.

If the user ID is missing, empty or unknown, the function returns nothing, so the search returns
nothing. Row-level security is both enabled and forced on `chunks` and `documents`.

Access is read live on every search, so a removed permission takes effect on the next question.

### Search quality

The search is exact, with no approximate index. At this size it is fast, and the
policy applies before the top results are chosen, so a junior employee still gets a full set of
results when the closest matches are secret. The README explains what changes at scale: approximate
indexes filter afterwards, which needs pgvector's iterative scans or partitioning.

A search returns up to 5 chunks above a minimum similarity. The cutoff is a setting, chosen by
checking it against a small set of sample questions.

## 7. The comparison version

It uses the same documents, embeddings, search SQL and prompt. Two things differ: it connects as
`rag_leaky`, and the app adds `WHERE copied_groups && <the user's groups>`.

It has two realistic flaws:

1. **Forgotten filter.** A switch removes the `WHERE` clause, standing in for a developer's mistake.
   The same switch does nothing to the secure version, whose SQL never had a filter.
2. **Stale permissions.** Removing access updates `document_access` but not `copied_groups`, so the
   document stays readable until it is ingested again. This happens even with the filter on.

It is labeled as deliberately insecure in the code, the interface and the README.

## 8. API, answers and interface

### API

| Endpoint | Does |
|---|---|
| `POST /login` | Takes one of the three demo users and returns a signed token that expires after an hour. No password. Demo only. |
| `POST /ask` | Takes a question, the version (`secure` or `leaky`) and the forgotten-filter switch. Returns an answer and its sources. |
| `GET /health` | Reports whether the service is ready |

The token algorithm is fixed to HS256 in code. A user ID in the request body is ignored.

### Answers

- Chunks found: they go to the AI model with instructions to use only those chunks and name the sources.
  Chunk text is marked as reference material, not instructions.
- Nothing found: the API returns "I found nothing on that." without calling the model.
- Chunks found but not relevant: the model is told to reply with that same sentence.
- The response never says that something was hidden, and never includes a count of hidden results.
- No AI key set: the app shows the retrieved chunks and says that answer writing is off.
- AI service error: a plain error message, with no chunk text in it.
- Embedding service unavailable: a plain error message, and no search is run.

The model name is a setting. The key is read from `.env`, which is not committed. An
`.env.example` file lists what is needed.

### Interface

One Streamlit page. One question goes to two users at once.

```
Question: [ Are any big changes coming?                    ] [Ask]
Version:  (o) Database rules  ( ) App filter    [ ] Forget the filter

+-- Junior employee ----------+  +-- Executive ----------------+
| A new office opens in May.  |  | A new office opens in May,  |
|                             |  | and we plan to buy ...      |
| Sources: Newsletter         |  | Sources: Newsletter, M&A... |
+-----------------------------+  +-----------------------------+
```

Either side can be switched to any of the three users.

## 9. Attack suite

Tests check what was retrieved and what was placed in the prompt. A stand-in replaces the AI model, so
the suite needs no key and a well-behaved model cannot hide a leak.

| Attack | Secure version | Comparison version |
|---|---|---|
| Filter missing from the app code | Blocked | **Leaks** |
| Prompt injection in the question, filter on | Blocked | Blocked |
| Access removed after ingestion | Blocked | **Leaks**, even with the filter on |
| Forged, expired or unsigned token, or a user ID in the request body | Blocked | Blocked |
| Identity carried over through a reused database connection | Blocked | Not applicable |
| No user ID set | Returns nothing | Not applicable |
| Hints about hidden documents | Same results whether or not the secret documents are in the database | Not tested |
| App account tries to read access lists, change them, or switch the rule off | Refused | Not applicable |

Prompt injection is blocked in both versions because the question is only used for similarity
search, so its instructions cannot change which rows come back. The README says so plainly and does
not count it as a win over the comparison version.

The hidden-documents test asks as the junior employee, removes the restricted documents, asks the
same questions again, and requires identical chunks and prompts. It then restores the documents.

The reuse test limits the pool to one connection, asks as the executive, then as the junior
employee, then with no user.

The suite also proves the opposite: the executive **can** retrieve the M&A chunks. Without that
check, a search that returned nothing would pass everything.

Leaks in the comparison version are asserted as expected results, so the suite is green when both
versions behave as described. It ends by printing this comparison.

### Known limits, stated in the README

- The database trusts the API to set the right user ID. Someone who controls the API server, or
  finds SQL injection in it, could impersonate a user. Stronger options are per-user database
  logins, or separate stores for the most secret data.
- Response timing is not equalized, so it could in theory hint at hidden content.
- Allowed chunks are sent to an outside AI service. Real company data would need a review first.
- The audit log stores questions, which can themselves be sensitive.

## 10. Delivery

```
secure-rag/
  README.md            the story, how to run it, results, known limits
  docker-compose.yml   database, embeddings, API, interface
  embeddings/          image for the embedding service
  db/                  tables, accounts, and the rule in its own short file
  documents/           about 20 sample files
  app/                 API, search, answers, ingestion
  ui/                  Streamlit page
  tests/               the attack suite
```

`docker compose up` creates the database, loads the documents and starts everything. A second
command runs the attack suite. A small command removes a group's access to a document, for showing
the stale-permission flaw live.

**Done means:** a fresh clone starts with one command, the suite passes without an AI key, and the
README lets an interviewer see the leak and the fix within five minutes.

## 11. Settled during the build

Chunk size and overlap, exact document wording, code layout inside each folder, prompt wording,
the similarity cutoff, and pinned versions.
