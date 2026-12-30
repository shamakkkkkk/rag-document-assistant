# Document Assistant

[![CI](https://github.com/shamakkkkkk/rag-document-assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/shamakkkkkk/rag-document-assistant/actions/workflows/ci.yml)

Ask questions about your own PDF and text files and see the exact sentence behind every answer. If the documents don't contain the answer, the app says so instead of guessing.

**[Live demo](https://rag-document-assistant-y3sa.onrender.com)** with two sample documents. It runs on free hosting that sleeps when nobody is there, so the first visit can take about a minute.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/answer-dark.png">
  <img src="docs/answer.png" alt="An answer with numbered sources. The sentences it is based on are highlighted in the document passages next to it.">
</picture>

- **Checked sources.** Every number in an answer leads to a passage with the supporting sentence highlighted. The app verifies these links itself and doesn't rely on what the model claims.
- **Private if you want.** With the local model nothing leaves your computer. OpenAI, Google Gemini or any other OpenAI-compatible API can be used instead.
- **Any language.** Ask in Russian about an English handbook and get the answer in Russian.
- **Ready for visitors.** A demo mode gives every browser its own private library, so the app can be put online without accounts.

Built with FastAPI, PostgreSQL + pgvector and React, without an LLM framework.

## Run it

You need [Docker](https://docs.docker.com/get-docker/) with 5 GB of memory for the local model.

```bash
git clone https://github.com/shamakkkkkk/rag-document-assistant.git
cd rag-document-assistant
docker compose up --build
```

Open <http://localhost:3000> and pick one of the two sample documents. On the first start the app downloads its models (2.6 GB) and shows the progress in the sidebar.

No configuration is needed. Everything that can be changed is described in [.env.example](.env.example), for example how to use the graphics chip on a Mac, which makes answers several times faster. The API documentation is at <http://localhost:3000/docs>.

## How it works

```mermaid
flowchart TB
  subgraph reading [Reading a file]
    direction LR
    A[PDF or TXT] --> B[Text per page] --> C[Passages of about<br>1,000 characters] --> D[Vectors]
  end
  subgraph answering [Answering a question]
    direction LR
    Q[Follow-up made<br>self-contained] --> S[Five closest<br>passages] --> M[Language<br>model] --> V[Sources checked,<br>sentences marked]
  end
  reading --> P[(PostgreSQL + pgvector)] --> answering
```

1. **Reading.** Text is extracted page by page and cut at sentence ends into overlapping passages. An embedding model turns each one into a vector.
2. **Searching.** A follow-up such as "and abroad?" is first rewritten so that it makes sense on its own. Then the five closest passages are fetched. If none is similar enough, the answer is "not in your documents" and the language model isn't even asked.
3. **Answering.** The model sees only these passages and must reply `NOT_FOUND` if they don't help. Its answer is streamed to the browser word by word, while the app checks and numbers the sources.

## Decisions worth explaining

**Sources are verified, not trusted.** Small models write correct answers but often put the wrong passage number behind them, or a single number behind facts from several pages. In the first version of this app, 5 of 23 correct answers pointed to a page without the fact. Now the model's number is only a hint: the app compares the words and numbers of every sentence with the passages, and the passage that shares the rare ones wins. The same comparison finds the sentences to highlight. It is plain text logic, so it costs nothing and is easy to test. See [citations.py](backend/app/services/citations.py).

**The database is the job queue.** An upload first stores all passages without vectors, then a background worker fills them in batch by batch. After a crash, a rate limit or a change of model the job just continues with the passages that have no vector yet. No Redis or Celery is needed for that. See [ingestion.py](backend/app/services/ingestion.py).

**Waiting for the model blocks nobody.** A local model can take a minute to answer. Meanwhile the request holds neither a thread nor a database connection. Pressing Stop or closing the page cancels it all the way down to the model, which is then free for the next question. See [rag.py](backend/app/services/rag.py).

**Every embedding model has its own similarity limit.** Unrelated questions score up to 0.49 with one model and 0.11 with another, so one threshold for all can't work. The limits are measured, see [config.py](backend/app/config.py).

**Document text is untrusted.** A file can contain instructions for the model. Answers therefore never load images: a picture address is an easy way to smuggle document text out to a stranger's server.

## Answer quality

`evals/` contains 47 questions about the two sample documents: direct ones, follow-ups, questions in other languages, some that need two pages and ten that the documents can't answer. They run through the same code as the app, which takes 5 minutes with a graphics chip and about half an hour without:

```bash
docker compose exec app python -m evals.run
```

| | First version, llama3.2 | Now, llama3.2 | Now, Gemini 3.5 Flash-Lite |
|---|---|---|---|
| Right answers | 23 of 26 | 35 of 37 | 37 of 37 |
| … that show the pages with the facts | 18 of 23 | 35 of 35 | 36 of 37 |
| Unanswerable questions refused | 10 of 10 | 10 of 10 | 10 of 10 |

llama3.2 runs locally, Gemini was measured on the live demo. Between the first two columns lie the checked sources, cleaner text from PDFs, another search model (embeddinggemma instead of nomic-embed-text) and other prompts. The first version was asked 36 of the 47 questions, the rest were added later. This is a small check that shows whether a change made things better or worse, not a benchmark.

Both wrong answers are limits of the small model. It says that a £700 flight needs no approval although the passage sets the limit at £500, and it doesn't see that "up to 20 working days" answers whether you can work from abroad for a month. Gemini gets both right. In one answer that draws on two pages it shows only the first.

## Tests

```bash
docker compose run --rm tests                             # backend, with a real PostgreSQL
cd frontend && npm ci && npm run lint && npm test         # frontend
```

The tests replace the AI with a predictable fake, so they need no model and no key. [CI](.github/workflows/ci.yml) runs all of them for every push, builds the image and checks that it starts.

## Put it online for free

The same image runs on any host with Docker. [render.yaml](render.yaml) describes a setup without monthly costs: Render runs the app, Neon the database, and Google Gemini is the AI.

1. Create a project on [neon.com](https://neon.com) in the region *AWS Europe (Frankfurt)* and copy its connection string.
2. Create a key on [aistudio.google.com/apikey](https://aistudio.google.com/apikey).
3. On [render.com](https://render.com) choose **New → Blueprint**, select this repository, paste both values and press **Deploy Blueprint**.

Demo mode is switched on there: visitors see only their own files, settings are locked, requests are limited per visitor and per day, and files are deleted after 7 days. The documents offered on the first page come from [backend/samples](backend/samples), where you can add your own.

- A free Render service sleeps after 15 minutes without visitors. The next visit takes about a minute.
- On Gemini's free tier Google may use the texts to improve its products. Its [terms](https://ai.google.dev/gemini-api/terms) also require a paid plan for apps offered to users in the EEA, Switzerland or the UK. Any other OpenAI-compatible service can be entered in `render.yaml` instead.

## If something doesn't work

| Problem | Solution |
|---|---|
| The download of the models stops | It continues by itself. The reason is in `docker compose logs app`. |
| The local AI runs out of memory | Give Docker more memory (Docker Desktop: *Settings → Resources*), or use a cloud AI. |
| Answers are slow | In Docker the local model runs on the processor. On an M1 an answer takes 10 to 40 seconds. [.env.example](.env.example) shows how to use the graphics chip of a Mac, then it takes 5. |
| Port 3000 is in use | Change `127.0.0.1:3000:8000` in `docker-compose.yml`, for example to `127.0.0.1:3100:8000`. |
| Start from scratch | `docker compose down -v` deletes all documents, settings and models. |

## Limits

- The default local model has 3 billion parameters. It finds and quotes facts reliably but is weak at comparing numbers. The highlighted sentence makes such mistakes easy to spot. A bigger one can be set with `OLLAMA_CHAT_MODEL`.
- Scanned PDFs need a text layer, there is no OCR.
- There are no user accounts. On your computer there is one library, and the port is only open to the computer itself.
- An API key entered in the app is stored unencrypted in its database. The API never returns it. Use `.env` if you prefer to keep it out of there.
- Search compares the question with every passage. That is exact and takes 0.06 seconds for 20,000 passages (about 6,000 pages). A much larger library would need an index (HNSW).

## Development

With [Ollama](https://ollama.com), Python 3.12 and Node 24 installed:

```bash
docker run -d --name rag-dev-db -p 127.0.0.1:5432:5432 \
  -e POSTGRES_USER=rag -e POSTGRES_PASSWORD=rag pgvector/pgvector:pg16

cd backend
python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
OLLAMA_BASE_URL=http://localhost:11434 .venv/bin/uvicorn app.main:app --reload

cd frontend                                               # in a second terminal
npm ci && npm run dev                                     # http://localhost:5173
```

## Project layout

```
backend/
  app/
    routers/        HTTP endpoints
    services/       reading files, indexing, search, answers, citations, AI providers
  migrations/       database schema (Alembic)
  evals/            answer quality with the real model
  samples/          the two sample documents
  tests/
frontend/src/
  pages/            home, conversation, documents, settings
  components/
  chats.js          conversations, kept in the browser
  library.js        documents, uploads and server status
```
