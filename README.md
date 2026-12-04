# rag-platform

![CI](https://github.com/DHarikaRao/rag-platform/actions/workflows/ci.yml/badge.svg)

A multi-user backend for asking questions about your own PDF documents. Users register, upload PDFs, and a background worker turns each PDF into searchable chunks that keep their file name and page number, so every result can be cited. Keyword search works today. Embeddings, hybrid search, answer generation and a measured evaluation come next.

**Status: work in progress.** The sections below say what is done, what is not, and what has been measured.

## How it differs from v1

[multi-document-rag](https://github.com/DHarikaRao/multi-document-rag) was a local command-line prototype (LangChain, ChromaDB, Ollama with Llama 3) with hybrid search over a handful of PDFs, source citations and an "I don't know" answer for out-of-scope questions.

This project turns the idea into a service: accounts and per-user isolation, a database (Postgres with pgvector), background ingestion with retries, an HTTP API, tests and CI. The goal is to make each retrieval choice measurable instead of guessing.

## Architecture

```
Client
  |
  v
FastAPI  --(register / login / upload / list / search)-->  Postgres (users, documents, chunks)
  |                                                              ^
  | enqueue document id                                          | chunks + status
  v                                                              |
Redis queue (rq) ------> Worker: extract text per page -> chunk -> store
```

- **Postgres** with the pgvector extension holds users, documents and chunks.
- **Redis** holds the ingestion queue.
- The **worker** is a separate process, so a slow or failing PDF never blocks the API.

## What works today

- Register and log in (Argon2 password hashes, JWT tokens)
- Upload PDFs, with per-user deduplication by content hash
- Background ingestion with retries; per-page chunks that keep their page number
- Keyword search over your own chunks only, with file name and page number
- Per-user isolation, covered by tests

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/auth/register` | Create an account |
| POST | `/auth/login` | Get a JWT access token |
| GET | `/auth/me` | Who am I (needs a token) |
| POST | `/documents` | Upload a PDF (max 25 MB, checked by its `%PDF-` header) |
| GET | `/documents` | List my documents and their status |
| GET | `/documents/{id}` | One of my documents (404 if it is not mine) |
| GET | `/search?q=...&limit=5` | Keyword search over my chunks |
| GET | `/health` | API, Postgres and Redis status |

Document status moves through `pending` → `processing` → `ready`, or `failed` with an error message.

## Data model

- **users**: id, unique email, password hash
- **documents**: owner, file name, content hash, status, error, page count. Unique on `(owner_id, content_hash)`.
- **chunks**: document, owner (copied for fast per-user filtering), chunk index, page number, text, `embedding vector(384)`, `embedding_model`, `chunker_version`, and a generated full-text column. Indexes: HNSW on the embedding, GIN on the full-text column, and `(owner_id, document_id)`.

## Run it locally

You need Docker and Python 3.11 or newer.

```bash
docker compose up -d db redis
docker compose exec -T db psql -U rag -d rag < db/schema.sql
pip install -r requirements.txt

python -m uvicorn app.main:app --host 0.0.0.0 --port 8000   # terminal 1: API
python -m app.run_worker                                     # terminal 2: worker
```

Try it:

```bash
curl -s -X POST localhost:8000/auth/register -H "Content-Type: application/json" -d '{"email":"me@example.com","password":"correct-horse-battery"}'
TOKEN=$(curl -s -X POST localhost:8000/auth/login -H "Content-Type: application/json" -d '{"email":"me@example.com","password":"correct-horse-battery"}' | python -c "import sys,json; print(json.load(sys.stdin)['access_token'])")
curl -s -F "file=@paper.pdf;type=application/pdf" -H "Authorization: Bearer $TOKEN" localhost:8000/documents
curl -s -G --data-urlencode "q=multi-head attention" -H "Authorization: Bearer $TOKEN" localhost:8000/search
```

Run the tests (Postgres must be running):

```bash
python -m pytest -q tests
```

## Results so far

All 21 tests pass: accounts, upload and isolation, chunking, the worker's database logic, and search isolation between users. CI builds the Docker stack on every push and checks `/health`.

I ran the full flow with the real queue and worker on the "Attention Is All You Need" paper. The worker finished the document in about 1 second in my test environment. Keyword search for `multi-head attention` returned results with correct page numbers, but the ranking shows the limit of keyword matching: the figure caption ranked first, and the actual definition (section 3.2.2, page 4) ranked last. The author footnote on page 1 outranked it too, because it uses the same words. This is the baseline that vector search, hybrid ranking and a reranker have to improve, measured on an evaluation set.

## Design decisions

**Accounts**
- Passwords are stored only as Argon2 hashes. If the database leaks, the passwords do not, and Argon2 is deliberately slow and memory-hungry, which makes guessing expensive.
- Login returns the same error for an unknown email and a wrong password, so nobody can find out which emails are registered.
- Tokens expire (60 minutes by default), so a stolen token stops working. `JWT_SECRET` comes from the environment and is never committed. The default in the code is for local development only.
- Each request gets one database connection, and `register` commits explicitly, so a write is saved only when the request succeeds.

**Documents**
- Uploading the same file twice returns the existing document. This is idempotent, so a client retry is safe and nothing is processed twice. It is enforced by the unique `(owner_id, content_hash)` pair.
- The uniqueness is per user, not global. Two users can upload the same file independently, and one user can never learn that another has it.
- A document that belongs to someone else returns 404, not 403, so its existence is not revealed.
- Files are stored under their content hash. The client's file name never reaches the file system, and identical bytes always map to the same path.
- Uploads are checked by their `%PDF-` header and size, because the file name and content type come from the client and can be wrong.

**Schema**
- `owner_id` is copied onto every chunk so the per-user filter is a simple indexed condition, with no join.
- `embedding_model` and `chunker_version` are stored on each chunk, so chunks made with older settings can be found and rebuilt. Moving to a 768-dimension model means changing the vector column, re-embedding every chunk and rebuilding the index.

**Ingestion worker**
- Chunks are cut per page (1000 characters, 150 overlap), so every chunk has exactly one page number for citation. The cost is that a sentence or a table that crosses a page break gets split. The sizes are a starting point to be tuned on the evaluation set.
- A PDF with no text layer (a scan) is marked `failed` with a clear message. OCR comes later.
- Failed jobs are retried three times, waiting 10 seconds, 1 minute and 5 minutes, which suits temporary problems such as a database or Redis hiccup.
- Re-running a document is safe: a `ready` document is skipped, and chunks are replaced, not duplicated.
- `embedding_model` is `"none"` until the embedding step exists, because the column cannot be empty. It marks chunks that still need a vector.

## Known limitations

- Search is keyword-only, with the ranking problem described above.
- Scanned PDFs fail instead of being read with OCR.
- Every error is retried, including permanent ones such as a corrupt PDF. These should fail straight away.
- Uploaded files are stored on local disk, which a real deployment would replace with object storage.
- Per-page chunking splits content that spans a page break.
- In some GitHub Codespaces networks the API image build times out while installing Python packages. CI builds it successfully, and locally the API can also run outside Docker.

## Build log

A short record of how this was built, in order, including what broke.

**Day 1: the stack and CI** (`c2c7305`, `97e353e`)
- Set up Docker Compose with Postgres (pgvector image), Redis and a FastAPI app with a `/health` endpoint that checks all three. Confirmed the `vector` extension loads.
- In GitHub Codespaces, the API image build kept failing: `pip install` timed out inside the build container, even though the Codespace itself reached PyPI in 0.2 s. Raising pip's timeout and retries did not fix it, and Compose's build step refused `network: host` ("additional privileges requested").
- Workaround: ran Postgres and Redis in Docker and the API directly in the Codespace, which works. To still prove the real Docker build, I added a GitHub Actions workflow that runs `docker compose up --build` on GitHub's runners and checks `/health`. It passes.
- Lesson: a failing environment is not always a failing project. Verify the build in CI, and keep a fallback for local development.

**Day 2: schema, accounts, upload** (`f753dd4`, `92b1d94`, `4c160c1`)
- Designed the schema first: users, documents, chunks, with a content hash for deduplication and `embedding_model` / `chunker_version` on every chunk.
- Added registration, login (Argon2 + JWT) and a protected `/auth/me`. Tests cover wrong passwords, duplicate emails and missing tokens.
- Added PDF upload: content hashing, an idempotent duplicate response, per-user listing, and 404 for other users' documents. Tests prove user B cannot see user A's files. 12 tests passing.
- A silent environment issue: the JWT library warned that my development secret was too short for HS256. I lengthened it, and documented that real secrets come from the environment.

**Day 3-4: the ingestion worker** (`e7d230b`)
- Upload now puts a document ID on a Redis queue (`rq`). A separate worker extracts text page by page, cuts it into overlapping chunks that keep their page number, stores them, and sets the status. Failures are marked clearly, retried with growing waits, and safe to re-run.
- Added keyword search over a user's own chunks (Postgres full-text search). 21 tests passing.
- First end-to-end run with the real queue and worker on the Attention paper: the document was `ready` about 1 second after upload, and search returned correct page numbers.
- Finding: keyword ranking put a figure caption first and the actual definition of multi-head attention (section 3.2.2) last. This is the baseline that vector search, hybrid ranking and a reranker must beat, measured on an evaluation set.
- Mistakes worth recording: twice I committed before the tests passed or the file was saved, so CI and `git status` became my check. I now read the last pytest line before every commit.

- **CI caught a breaking dependency** (Dec 4)
- After a README-only commit, CI turned red: `/health` returned HTTP 500. The API logs showed a `TypeError` inside FastAPI's OpenTelemetry support, caused by a newer `opentelemetry-api` release that my unpinned `requirements.txt` had pulled in.
- Fix: pinned every direct dependency (and the culprit) to the versions my tests had passed with. Lesson: unpinned dependencies make builds non-reproducible, so a working project can break with no code change.

## Roadmap

1. Embeddings and vector search, then hybrid ranking with a reranker
2. An evaluation set with recall@k and MRR, and a results table for each change (chunk size, top-k, hybrid vs vector, reranker)
3. Query rewriting (for example, expanding acronyms)
4. Answer generation with citations, and an "I don't know" threshold tuned on the evaluation set
5. Redis caching, rate limiting, and load tests with per-stage latency
6. A `worker` service in Docker Compose, and the tests running in CI
