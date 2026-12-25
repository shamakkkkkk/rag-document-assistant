# Document Assistant

**Ask questions about your own PDF and TXT files and get answers grounded in them, with the exact source passages shown.** If the answer isn't in your documents, the app says so instead of making something up.

It runs with a single command, works fully offline with a built-in local AI, or can use OpenAI if you prefer.

**Stack:** Python · FastAPI · PostgreSQL + pgvector · React (Vite) · Ollama · OpenAI API · Docker Compose

---

## Contents

- [Highlights](#highlights)
- [Quick start](#quick-start)
- [Try it in two minutes](#try-it-in-two-minutes)
- [How it works](#how-it-works)
- [Local AI or OpenAI](#local-ai-or-openai)
- [Configuration](#configuration)
- [API](#api)
- [Testing](#testing)
- [Deployment](#deployment)
- [Troubleshooting](#troubleshooting)
- [Limitations and security](#limitations-and-security)
- [Project structure](#project-structure)

---

## Highlights

- **Grounded answers with sources.** Every answer shows the passages it came from: file name, page and text.
- **Honest "not found".** Two independent checks stop the app from guessing when your documents don't contain the answer.
- **Two interchangeable AI backends.** A local model that never leaves your machine, or OpenAI. Switch in the Settings page.
- **Zero manual setup.** `docker compose up --build` starts the database, the local AI, the API and the web app. The local models download themselves, with live progress in the UI.
- **Your data persists.** Documents and their search index survive restarts.
- **Tested.** Unit tests for the core logic and API tests against a real PostgreSQL with pgvector.

## Quick start

**You need:** [Docker](https://docs.docker.com/get-docker/) with Compose v2, about 6 GB of free RAM and 4 GB of free disk space. Nothing else.

```bash
cp .env.example .env      # optional, the defaults work
docker compose up --build
```

Then open **http://localhost:3000**.

> **First start:** the local AI models (about 2.3 GB) download automatically in the background. You don't need to run anything. The app opens right away, and Settings shows progress such as *"Downloading the local AI model llama3.2 (42%)…"* until it says *"Local AI is ready."* This happens once; later starts are instant. If the connection drops, it retries on its own.

Useful commands:

| Task | Command |
|---|---|
| Stop | `docker compose down` |
| Start again | `docker compose up` |
| Watch logs | `docker compose logs -f backend` |
| Delete everything (documents and models) | `docker compose down -v` |

API documentation (Swagger) is available at http://localhost:8000/docs.

## Try it in two minutes

1. Open **Settings** and wait for *"Local AI is ready."* Press **Save and test connection** to see four green checks.
2. Open **Documents** and upload a PDF with selectable text (a CV, a paper, a manual). Wait for the badge to turn **Ready**.
3. Open **Chat** and ask something the document answers. The answer appears with the source passage below it.
4. Ask something the document does **not** cover. You get *"Not found in your documents"*, not an invented answer.
5. Delete the document in **Documents**. Its search data is removed with it.

## How it works

```mermaid
flowchart LR
  subgraph Indexing
    A["Upload PDF or TXT"] --> B["Extract text"] --> C["Split into chunks"] --> D["Create embeddings"] --> E[("PostgreSQL + pgvector")]
  end
  subgraph Asking
    Q["Question"] --> QE["Embed the question"] --> S["Find the 5 most similar chunks"] --> G{"Similar enough?"}
    G -- "no" --> NF["Not found"]
    G -- "yes" --> L["LLM sees only those passages"] --> R{"Says NOT_FOUND?"}
    R -- "yes" --> NF
    R -- "no" --> ANS["Answer + source passages"]
  end
  E --- S
```

**Indexing.** Text is extracted with `pypdf` (PDF pages keep their numbers) and split into overlapping chunks of about 1,000 characters, cut at paragraph or sentence boundaries where possible. Each chunk is turned into a 768-dimension vector and stored in PostgreSQL with pgvector. Processing runs in the background, and the document moves from *Processing* to *Ready* or *Failed* (with the reason shown).

**Asking.** The question is embedded the same way and compared with every stored chunk by cosine similarity. Then two gates protect against made-up answers:

1. **Similarity gate.** If no chunk is similar enough, the language model is never called.
2. **Model gate.** The model receives only the matching passages and a strict instruction: answer only from them, otherwise reply `NOT_FOUND`.

The model tags the passages it used. The app uses those tags only to decide which sources to show, and removes them from the displayed answer. If a model replies with tags and no text, the question is retried once and then reported as not found.

### Architecture

```
Browser ──► frontend (nginx, :3000) ──/api──► backend (FastAPI)
                                               ├──► db      PostgreSQL + pgvector
                                               ├──► ollama  local AI (default)
                                               └──► OpenAI API (optional)
```

### Design decisions

- **pgvector instead of a separate vector database.** Documents, chunks, settings and vectors live in one PostgreSQL, so deleting a document removes its vectors in the same transaction, and there is one thing to back up.
- **Exact search, no approximate index.** For thousands of chunks an exact scan is fast and never misses a result. An index would only matter at a much larger scale.
- **Documents remember how they were indexed.** Vectors from different embedding models can't be compared, so a document is searchable only with the provider that indexed it. This is shown in the UI instead of silently returning bad results.
- **Automatic model download inside the backend.** A small background task pulls missing models through Ollama's HTTP API, retries on failure, and reports progress. There is no manual `ollama pull`.
- **Local AI is intentionally not configurable.** The model choice is fixed and managed, so there is nothing for a user to misconfigure.
- **The API key never reaches the browser.** The key is accepted once, stored server-side, and only a masked form is ever returned.

## Local AI or OpenAI

| | Local AI (default) | OpenAI |
|---|---|---|
| Privacy | Documents never leave your machine | Document text is sent to the OpenAI API |
| Cost | Free | Billed by OpenAI per use |
| Setup | None | API key |
| Speed | Depends on your hardware (CPU by default) | Fast |
| Models | `llama3.2` (answers), `nomic-embed-text` (search) | `gpt-4o-mini` and `text-embedding-3-small` by default, selectable |
| Answer quality | Good for simple questions; follows "answer only from the text" less strictly | Generally stronger |

**Using OpenAI:** open **Settings → OpenAI**, paste your API key (create one at https://platform.openai.com/api-keys), choose models and press **Save and test connection**. Alternatively set `OPENAI_API_KEY` in `.env`.

**Switching providers:** documents are searchable only with the provider that indexed them, so upload your documents again after switching.

## Configuration

Everything is optional. Copy `.env.example` to `.env` to change anything.

| Variable | Default | Meaning |
|---|---|---|
| `POSTGRES_PASSWORD` | `rag` | Database password (letters and digits only) |
| `OPENAI_API_KEY` | empty | OpenAI key (can also be entered in the UI) |
| `DEFAULT_PROVIDER` | `local` | Provider on first start: `local` or `openai` |
| `LOCAL_AI_ENABLED` | `1` | Set to `0` on hosted deployments without the local AI: hides "Local AI" and skips model downloads |
| `DATABASE_URL` | set by Compose | PostgreSQL URL (`postgres://` and `postgresql://` forms are accepted) |
| `CORS_ORIGINS` | empty | Frontend origins allowed to call the API from another domain, comma-separated (only if the frontend is hosted separately) |
| `VITE_API_URL` | empty | Frontend build variable: API URL when the frontend is hosted separately (not needed on Render or Docker Compose) |
| `MIN_SIMILARITY_LOCAL` | `0.40` | Minimum similarity for the local AI |
| `MIN_SIMILARITY_OPENAI` | `0.22` | Minimum similarity for OpenAI |
| `TOP_K` | `5` | Passages given to the model per question |

The similarity thresholds are tuned heuristics. If good questions return *not found*, lower the value; if unrelated questions get answers, raise it.

## API

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/documents` | List documents with status |
| `POST` | `/api/documents` | Upload a PDF or TXT (up to 20 MB) |
| `DELETE` | `/api/documents/{id}` | Delete a document and its vectors |
| `POST` | `/api/chat` | Ask a question, returns answer and sources |
| `GET` / `PUT` | `/api/settings` | Read or change provider settings |
| `POST` | `/api/settings/test` | Test the selected provider with real requests |
| `GET` | `/api/settings/local-status` | Local AI readiness and download progress |
| `GET` | `/api/stats` | Counts and provider status |
| `GET` | `/api/health` | Health check |

`POST /api/chat` returns `status` (`answered`, `not_found` or `no_documents`), `answer` and `sources` (file, page, text). Full interactive docs: http://localhost:8000/docs.

## Testing

Backend unit tests plus API tests against a real PostgreSQL with pgvector. The AI providers are replaced by deterministic fakes, so no models or API keys are needed:

```bash
docker compose run --rm \
  -e TEST_DATABASE_URL=postgresql+psycopg2://rag:rag@db:5432/rag_test \
  backend pytest -q
```

This uses a separate `rag_test` database, so your data is untouched. If you changed `POSTGRES_PASSWORD`, use it in the URL. Without `TEST_DATABASE_URL` the database tests are skipped and only unit tests run.

Frontend tests (needs Docker only):

```bash
docker run --rm -v "$PWD/frontend":/app -w /app node:20-alpine \
  sh -c "npm install --no-audit --no-fund && npm test"
```

## Deployment

Two ways, depending on whether you want the local AI.

| | **A. Free hosting (Render + Neon + Gemini)** | **B. One server with Docker** |
|---|---|---|
| Best for | Portfolio demo, no server to manage, $0 | Local AI, full control |
| AI | Google Gemini free tier (or OpenAI) | Local AI or OpenAI |
| Cost | Free, no time limit (see caveats) | A VPS (8 GB RAM for the local AI) |

### A. Free hosting: Render + Neon + Gemini

Three free services, none of which expires:

- **Render** runs the web app and the API as **one free web service** (the `Dockerfile` in the repository root builds the React app and serves it from the API, so there is one URL).
- **Neon** hosts PostgreSQL with pgvector. Render's own free database is deleted after 30 days, so it is not used.
- **Google Gemini** answers questions and builds the search index through its OpenAI-compatible API, on the free tier. The local AI cannot run on free hosting.

**1. Database (Neon, 2 minutes)**

1. Sign up at [neon.com](https://neon.com) and create a project (pick the region closest to your Render region, e.g. *Frankfurt* or *US East*).
2. On the project dashboard press **Connect** and copy the connection string. It looks like `postgresql://user:password@ep-....neon.tech/neondb?sslmode=require`.

The app enables pgvector and creates its tables on the first start.

**2. AI key (Gemini, 1 minute)**

Open [aistudio.google.com/apikey](https://aistudio.google.com/apikey) and press **Create API key**. No card is needed for the free tier.

**3. Web app (Render, 5 minutes)**

1. Push the project to a GitHub repository.
2. In Render: **New → Blueprint**, select the repository.
3. Render reads `render.yaml` and asks for two values: `DATABASE_URL` (the Neon string) and `OPENAI_API_KEY` (the Gemini key).
4. Click **Apply**. The first build takes several minutes.
5. Open the service URL (`https://rag-assistant-….onrender.com`), go to **Settings** and press **Save and test connection**.

The Blueprint points the app at Gemini with `OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai`, chat model `gemini-flash-latest` and embedding model `gemini-embedding-001`. Gemini returns 3072-dimension vectors; the app keeps the first 768 and re-normalizes them, which this model is designed for. If Google renames the chat model, change it in **Settings** (the list of names is at [ai.google.dev/gemini-api/docs/models](https://ai.google.dev/gemini-api/docs/models)).

*Prefer OpenAI? Delete `OPENAI_BASE_URL`, `OPENAI_CHAT_MODEL` and `OPENAI_EMBED_MODEL` from `render.yaml` and paste an OpenAI key. OpenAI is paid. Switching the embedding provider later means re-uploading the documents, because the old index was built with the other model.*

**Things to know about the free tiers**

- **Cold starts.** A free Render service sleeps after 15 minutes without traffic and takes about a minute to wake up. Open the URL a minute before a demo. Neon also pauses an idle database and wakes it in about a second.
- **Limits.** Neon's free plan gives about 0.5 to 1 GB per project, plenty for hundreds of documents. Gemini's free tier has per-minute and per-day request limits; large PDFs may hit them, and on the free tier Google may use the requests to improve its products, so don't upload private documents.
- **Anyone with the link can use the app.** There is no login, so uploads, deletions and your AI quota are open to whoever finds the URL. Share the link only with people you trust.
- **Free plans change.** Check the current limits on the Render, Neon and Gemini pricing pages.

*Hosting the frontend separately (for example on Vercel) also works: set the build variable `VITE_API_URL` to the API URL and `CORS_ORIGINS` on the API to the frontend URL. You don't need this with the setup above.*

### B. One server with Docker

For the local AI, or if you want everything on one machine. You need a Linux server with Docker (for the local AI: at least 8 GB RAM and 10 GB disk).

```bash
curl -fsSL https://get.docker.com | sh          # install Docker (Ubuntu)
git clone <your-repository-url> && cd <repository-folder>
cp .env.example .env                            # set a new POSTGRES_PASSWORD
docker compose up -d --build
```

For an OpenAI-only server, also set `OPENAI_API_KEY` and `LOCAL_AI_ENABLED=0` in `.env`, and start without the local AI: `docker compose up -d --build db backend frontend`.

The app has no login, so do not expose it directly. In `docker-compose.yml` change the frontend port to `"127.0.0.1:3000:80"` and put a reverse proxy with a password and HTTPS in front, for example [Caddy](https://caddyserver.com/docs/install). Point a DNS `A` record to the server, create a hash with `caddy hash-password` and use this `Caddyfile`:

```
rag.example.com {
    basic_auth {
        admin <paste-the-hash-here>
    }
    reverse_proxy 127.0.0.1:3000
}
```

Update and back up:

```bash
git pull && docker compose up -d --build                        # update
docker compose exec db pg_dump -U rag rag > backup.sql          # back up
docker compose exec -T db psql -U rag rag < backup.sql          # restore
```

## Troubleshooting

| Symptom | What to do |
|---|---|
| Uploads or chat say *"models are downloading"* | Wait. The first start downloads about 2.3 GB; progress is shown in Settings. |
| Download seems stuck | Check the internet connection. It retries every 10 seconds. See `docker compose logs backend`. |
| A document shows **Failed** | The reason is shown under its name. Scanned PDFs have no text and are not supported (no OCR). |
| Real questions answer *not found* | Lower `MIN_SIMILARITY_LOCAL` (or `_OPENAI`) in `.env`, then `docker compose up -d`. Be specific in the question. |
| OpenAI test fails with 401 | The API key is wrong or expired. Enter it again in Settings. |
| OpenAI test fails with 429 | The account is out of quota or rate-limited. |
| Port 3000 is already in use | Change `"3000:80"` in `docker-compose.yml`, for example to `"3100:80"`. |
| Local answers are very slow | The model runs on CPU. Give Docker more memory and CPUs, or use OpenAI. |
| Documents don't appear in answers after switching provider | Upload them again; each document is searchable only with the provider that indexed it. |
| Render build or start fails | Open the service **Logs** in Render. Check that `DATABASE_URL` is set and that the service and database are in the same region. |
| First request after a pause is very slow (Render free) | The free service is waking up (about a minute). Try again. |
| Start from scratch | `docker compose down -v` (deletes documents and models). |

## Limitations and security

**Limitations**

- Text-based PDFs and TXT files only. Scanned or image-only PDFs have no extractable text and fail with a clear message; there is no OCR. Tables and multi-column layouts are read as plain text.
- Each question is answered on its own. There is no conversation memory, and chats aren't saved.
- Answers are not streamed. Speed and quality of the local AI depend on your hardware.
- Embeddings are fixed at 768 dimensions. Documents are searchable only with the provider that indexed them.
- Exact vector search is ideal for thousands of chunks, not millions.
- Processing runs inside the API process. A restart during processing marks that document as failed; upload it again.
- No evaluation dashboard in this version.

**Security**

- **There is no user authentication.** The app is built for a single user. Never expose it to the internet without a password in front of it (see [Deployment](#deployment)).
- An OpenAI key entered in the UI is stored **unencrypted** in the app's database and is never returned by the API. Prefer `.env` or a secrets manager if that matters to you. `.env` is excluded from version control.
- The database and the local AI are reachable only inside the Docker network. The API is published on `127.0.0.1` only.

## Project structure

```
docker-compose.yml          db (pgvector) + ollama + backend + frontend
.env.example                optional settings
Dockerfile                  single-image build for hosting (React app served by the API)
render.yaml                 Render Blueprint: web service + PostgreSQL
backend/
  app/
    main.py                 startup: database, tables, model downloader
    models.py               Document, Chunk (vector 768), Setting
    routers/                documents, chat, settings, stats
    services/
      extraction.py         PDF / TXT text extraction
      chunking.py           overlapping chunks
      providers.py          Ollama and OpenAI (embeddings, chat, connection tests)
      model_manager.py      automatic local model download
      ingestion.py          background indexing job
      rag_core.py           prompt, "not found" logic, source selection (pure, unit-tested)
      rag.py                vector search in PostgreSQL
  tests/                    unit tests and API tests
frontend/
  src/pages/                Dashboard, Documents, Chat, Settings
  nginx.conf                serves the app and proxies /api to the backend
```
