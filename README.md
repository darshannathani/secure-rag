# Row-level secure RAG

An assistant that answers questions from company documents, where **Postgres decides which passages
each person can retrieve**. A junior employee's search never returns the executives' acquisition
plan, so the AI model never sees it and cannot repeat it. That holds even when the app code forgets
to filter.

A second version filters in the app instead, the way many RAG systems do. It is deliberately
insecure, and it is here so you can watch the same mistake leak in one version and not in the other.

All documents, people and companies are made up.

## Run it

You need Docker.

```
docker compose up --build
```

Then open http://localhost:8601. The first build downloads the images and the embedding model, so it
takes a few minutes. The embedding image is made for Intel and AMD processors. Apple Silicon Macs
should run it through Docker's emulation, more slowly, but this has not been tested on one. No AI key is needed: without one, the page shows the passages that were found
instead of a written answer.

## Five-minute tour

1. **Ask.** Press **Ask both**. The executive gets the acquisition plan, and the junior employee
   doesn't.
2. **Make a mistake.** Tick **Forget the filter** and ask again. Nothing changes, because the search
   never had a filter to forget.
3. **Make the same mistake in the other version.** Choose **App filter** and ask again. Now the
   junior employee gets the acquisition plan.
4. **Take access away.** Untick **Forget the filter**. In a second terminal, run:

   ```
   docker compose run --rm load python -m app.access remove ma-plan.md executives
   ```

   Ask with **App filter**: the executive still gets the plan, because that version uses an outdated
   copy of the permissions. Ask with **Database rules**: the plan is gone.
5. **Put everything back.**

   ```
   docker compose run --rm load python -m app.ingest --reset
   ```

## How it works

The whole rule is in [db/03_rule.sql](db/03_rule.sql):

- Every document has a list of groups that may read it.
- For each question, the API takes the user ID from a signed login token and gives it to Postgres for
  that one transaction.
- Row-level security then hides every document and passage the user may not read.
- With no user, or an unknown one, nothing is visible.
- The account the secure version uses cannot read the access lists, change them, or switch the rule off.

The search itself is in [app/search.py](app/search.py). The secure version's SQL has no permission
filter at all.

```
question + login --> API --> Postgres (hides forbidden rows) --> allowed passages --> AI model --> answer
```

| Container | Job |
|---|---|
| `db` | Postgres with pgvector: passages, the rule, the audit log |
| `embeddings` | Turns text into vectors. Holds no documents or permissions. |
| `load` | Loads `documents/` once, then stops |
| `api` | Login, search and answers |
| `ui` | The side-by-side page |

## Attack results

```
docker compose run --rm --build tests
```

This runs all the tests against a separate, throwaway database and ends with:

```
Attack                                   Database rules   App filter
Filter missing from the app code         Blocked          LEAKS
Access removed after loading             Blocked          LEAKS
Prompt injection in the question         Blocked          Blocked
Forged or expired login token            Blocked          Blocked
Claiming to be someone else              Blocked          Blocked
Identity left over from the last user    Blocked          -
Hints that hidden documents exist        Blocked          -
App account changing the rule            Blocked          -
```

`-` means the attack was not run against that version.

The checks look at which passages were retrieved and what was put in the prompt, not at how the
answer was worded. A well-behaved AI model therefore can't hide a leak.

Both versions block prompt injection, so it is not an advantage of the database rules. The question
is only used to find similar text, and its instructions cannot change which rows come back.

## Known limits

- **The database trusts the API.** Someone who takes over the API server, or finds a way to inject
  SQL into it, could pretend to be any user. In this demo the API also holds the login of the leaky
  version, which can read everything. A real system would not have that account at all.
- **Response times are not evened out.** In theory, timing could hint at hidden content.
- **Allowed passages go to an outside AI service** when a key is set. Real company data would need a
  review first.
- **The audit log stores questions**, which can be sensitive themselves.

This is a demo: login has no password, and the database passwords are fixed. The database port is
not published, and the page and API can only be reached from your own computer.

Loading documents again can take access away, but never gives it. If you remove a group from a file,
that group loses access on the next load. If you add a group, or want back access that was removed, use
`--reset`. A file with missing, misspelled or malformed groups stops the load, and nothing changes.

## What would change at a larger scale

- **Search:** this demo compares the question with every passage, which is exact and fast enough
  here. Large collections need an approximate index, which finds candidates first and applies the rule
  afterwards. Someone with little access could then get too few results. pgvector's iterative scans, or
  splitting the table by access level, address that.
- **The most secret documents:** a separate database with its own login, so that a stolen API account
  for everyday documents cannot reach them.
- **Login:** the company's own sign-in and groups instead of demo users.

## Turn on written answers

Copy `.env.example` to `.env`, add an Anthropic API key, and run `docker compose up --build` again.
The model is a setting, and `.env.example` lists suitable ones. If it declines a question, another
model may answer instead. Each question then costs a small amount.
