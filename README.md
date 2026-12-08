# Document Q&A Assistant

Ask questions about your PDF, Word and Excel files and get answers that cite the **exact page** each fact came from.

Upload documents, even scanned ones, and ask questions in plain language. Follow-up questions work as they would in a conversation ("and how many staff did *they* have?"). Every claim in an answer carries a numbered marker such as **[1]**, which links to the file, the page (or Excel sheet) and the passage it came from.

![CI](https://github.com/ashura-code/doc-qa-assistant/actions/workflows/ci.yml/badge.svg)

```mermaid
flowchart LR
    subgraph index["1 · Index your documents"]
        direction TB
        files["📄 PDF · Word · Excel · scans"] --> extract["Extract text page by page<br/>(OCR for scanned pages)"]
        extract --> split["Split into chunks<br/>that keep their page number"]
        split --> embed["Embed and store<br/>in Postgres + pgvector"]
    end

    subgraph ask["2 · Ask questions"]
        direction TB
        q["💬 Question<br/>(follow-ups rewritten)"] --> search["Hybrid search<br/>vector + keyword → RRF"]
        search --> rr["Rerank with a<br/>cross-encoder"]
        rr --> llm["Claude writes the answer<br/>from numbered sources"]
        llm --> out["✅ Answer with [1] [2] citations<br/>→ file + page + passage"]
    end

    embed -.-> search
```

| | |
|---|---|
| **Backend** | FastAPI · SQLAlchemy · PostgreSQL 16 + pgvector |
| **AI pipeline** | LangGraph workflow · Claude (Anthropic API) · local ONNX embeddings and cross-encoder reranker (fastembed) |
| **Document parsing** | PyMuPDF · python-docx · openpyxl · Tesseract OCR |
| **Frontend** | React 18 · TypeScript · Vite |
| **Deployment** | Docker Compose (Postgres, API, nginx serving the UI) · GitHub Actions CI |

---

## Contents

- [Features](#features)
- [Quick start (Docker)](#quick-start-docker)
- [How it works](#how-it-works)
  - [System architecture](#system-architecture)
  - [Ingestion pipeline](#ingestion-pipeline)
  - [Question-answering workflow (LangGraph)](#question-answering-workflow-langgraph)
  - [Hybrid search and reranking](#hybrid-search-and-reranking)
  - [How page-level citations are guaranteed](#how-page-level-citations-are-guaranteed)
  - [Follow-up questions](#follow-up-questions)
  - [Data model](#data-model)
- [Local development](#local-development)
- [Configuration](#configuration)
- [API](#api)
- [Testing](#testing)
- [Project structure](#project-structure)
- [Design decisions](#design-decisions)
- [Limitations and next steps](#limitations-and-next-steps)

---

## Features

- **Many formats:** PDF, Word (`.docx`), Excel (`.xlsx`/`.xlsm`) and images (`.png`, `.jpg`, `.tiff`).
- **OCR:** scanned PDF pages and images are read with Tesseract. A page is OCR'd only when it has no usable text layer, so normal PDFs stay fast.
- **Page-level citations:** every answer cites its sources as `[n]` markers, each mapped to a file plus a page number (or a sheet name for Excel), with the supporting passage.
- **Hybrid search:** semantic vector search (pgvector) and keyword full-text search (Postgres `tsvector`) are merged with Reciprocal Rank Fusion. This finds both paraphrases and exact terms such as product codes and names.
- **Reranking:** a cross-encoder re-scores the candidates, and passages it judges irrelevant are dropped before the LLM sees them.
- **Follow-up questions:** the conversation is kept, and a follow-up is rewritten into a standalone question before searching.
- **Grounded answers:** Claude is told to answer only from the sources, to say when the documents don't cover the question, and to flag sources that disagree.
- **Scoping:** you can limit a question to selected documents.
- **Works without an API key:** in *extractive mode* the app still searches, reranks and cites, and shows the best passages instead of a written answer.

---

## Quick start (Docker)

Requirements: Docker with Compose v2.

```bash
git clone https://github.com/ashura-code/doc-qa-assistant.git
cd doc-qa-assistant
cp .env.example .env          # then set ANTHROPIC_API_KEY in .env (optional, see below)
docker compose up --build
```

Then open **http://localhost:3000**. The API is at http://localhost:8000 (interactive docs at http://localhost:8000/docs).

The first build downloads the embedding and reranker models (about 100 MB) into the backend image, so later starts don't need internet access to Hugging Face.

**About the API key:** create one in the [Claude Console](https://platform.claude.com/) and put it in `.env` as `ANTHROPIC_API_KEY=...`. Without it the app runs in extractive mode (the header shows which mode is active).

---

## How it works

### System architecture

```mermaid
flowchart LR
    user([User]) --> ui

    subgraph frontend["Frontend container (nginx)"]
        ui["React app<br/>upload · chat · citation cards"]
    end

    subgraph backend["Backend container (FastAPI)"]
        api["REST API<br/>/api/documents · /api/chat"]
        ingest["Ingestion pipeline<br/>(background task)"]
        qa["LangGraph<br/>Q&A workflow"]
        models["Local ONNX models<br/>embedder · reranker"]
        ocr["Tesseract OCR"]
    end

    subgraph db["PostgreSQL + pgvector"]
        docs[(documents)]
        chunks[(chunks<br/>vector + tsvector)]
        conv[(conversations<br/>messages)]
    end

    claude{{"Claude API<br/>(Anthropic)"}}
    files[("Upload volume")]

    ui -- "/api (proxied by nginx)" --> api
    api --> ingest
    api --> qa
    ingest --> ocr
    ingest --> models
    ingest --> files
    ingest --> docs
    ingest --> chunks
    qa --> models
    qa --> chunks
    qa --> claude
    api --> conv
```

The browser only talks to nginx, which serves the built React app and forwards `/api/*` to FastAPI. An upload returns right away; extraction, OCR, chunking and embedding run in a background task while the UI polls the document's status.

### Ingestion pipeline

```mermaid
flowchart TD
    up["POST /api/documents<br/>(file saved to disk, row status = processing)"] --> type{File type}

    type -- PDF --> pdf["PyMuPDF: text layer per page"]
    pdf --> few{"Page has fewer than<br/>40 chars of text?"}
    few -- yes --> ocrp["Render page at 300 DPI<br/>→ Tesseract OCR"]
    few -- no --> pages
    ocrp --> pages

    type -- DOCX --> docx["python-docx: paragraphs + tables in order<br/>split at Word's page-break markers"]
    type -- XLSX --> xlsx["openpyxl: one 'page' per sheet<br/>rows as 'Column: value' pairs"]
    type -- Image --> img["Tesseract OCR<br/>(one page per TIFF frame)"]

    docx --> pages
    xlsx --> pages
    img --> pages

    pages["List of pages<br/>(number, label, text, ocr flag)"] --> norm["Normalise text<br/>(whitespace, hyphenation)"]
    norm --> chunk["Recursive chunking<br/>~900 chars, 150 overlap,<br/>never crossing a page"]
    chunk --> embed["Embed chunks<br/>BAAI/bge-small-en-v1.5 (384-d)"]
    embed --> store[("chunks table<br/>embedding → HNSW index<br/>tsvector → GIN index")]
    store --> ready["status = ready"]
```

- **PDF:** each physical page is a page. Its printed label (for example "iv") is used when the PDF defines one.
- **Word:** `.docx` files don't store page numbers. The extractor uses the `lastRenderedPageBreak` markers Word writes on save, plus explicit page breaks, so pages match what the author saw. If a file has neither, it estimates pages by length and labels them `Page ~N`, so an estimate is never shown as exact.
- **Excel:** each worksheet is a citable unit (`Sheet: Q2`). Rows are written as `Region: North; Units: 150; Revenue: 45000`, so both keyword and semantic search can match the column names.

### Question-answering workflow (LangGraph)

```mermaid
flowchart TD
    start((START)) --> condense
    condense["<b>condense</b><br/>follow-up → standalone question<br/>(Claude, low effort; skipped on the first turn)"] --> retrieve
    retrieve["<b>retrieve</b><br/>vector top-25 + keyword top-25<br/>→ Reciprocal Rank Fusion → top 20"] --> rerank
    rerank["<b>rerank</b><br/>cross-encoder scores (0–1)<br/>drop irrelevant, keep top 6"] --> route{passages left?}
    route -- no --> none["<b>no_answer</b><br/>'not found in your documents'"]
    route -- yes --> generate
    generate["<b>generate</b><br/>Claude answers from numbered sources<br/>(or extractive fallback without API key)"] --> cite
    cite["<b>cite</b><br/>keep cited sources, renumber [n],<br/>attach file + page + snippet"] --> finish((END))
    none --> finish
```

The workflow is a compiled `StateGraph` in [`backend/app/rag/graph.py`](backend/app/rag/graph.py). Each node is a small function that reads and updates a shared `QAState`. That makes the steps easy to test on their own, to rearrange, or to extend, for example with a query-expansion node or a self-check node.

A complete request:

```mermaid
sequenceDiagram
    autonumber
    participant U as React UI
    participant A as FastAPI /api/chat
    participant G as LangGraph
    participant P as Postgres (pgvector)
    participant M as ONNX models
    participant C as Claude

    U->>A: question + conversation_id
    A->>P: load last messages of the conversation
    A->>G: invoke(question, history, document_ids)
    G->>C: rewrite follow-up as standalone question
    C-->>G: "What was Acme's revenue in 2024?"
    G->>M: embed query
    G->>P: vector search (cosine, HNSW)
    G->>P: keyword search (ts_rank_cd)
    G->>G: Reciprocal Rank Fusion
    G->>M: cross-encoder rerank
    G->>C: question + numbered sources
    C-->>G: "Revenue was $4.2M [2] ..."
    G->>G: keep cited sources, renumber, map to pages
    G-->>A: answer + citations
    A->>P: store user and assistant messages
    A-->>U: answer, citations, standalone_question
```

### Hybrid search and reranking

Neither kind of search is enough alone:

| Query | Vector search | Keyword search |
|---|---|---|
| "How much money did the company make?" (paraphrase of *revenue*) | ✅ understands meaning | ❌ no shared words |
| "Error code `E-4471`", a person's name, a SKU | ❌ rare tokens blur in embeddings | ✅ exact match |

Both run on every question. Keyword search turns the question into an **OR** query of stemmed terms (`'revenu' | '2024'`), so long natural-language questions still match chunks that contain only some of their words. `ts_rank_cd` then rewards chunks that contain more of them, close together.

The two ranked lists are merged with **Reciprocal Rank Fusion**:

$$\text{score}(c) = \sum_{\text{list } L} \frac{1}{k + \text{rank}_L(c)}, \quad k = 60$$

RRF uses only ranks, so the two incompatible score scales (cosine distance and `ts_rank`) never need calibrating. Chunks found by both searches rise to the top.

The top 20 fused candidates are then scored by a **cross-encoder** (`ms-marco-MiniLM-L-6-v2`). Unlike the embedding model, it reads the question and the passage *together*, which makes it much more accurate at judging relevance. Scores are mapped to 0–1. Passages below `MIN_RERANK_SCORE` are discarded, and the best `FINAL_TOP_K` (6) go to Claude. If nothing survives, the graph takes the `no_answer` branch instead of letting the model guess.

### How page-level citations are guaranteed

1. **Chunks never cross a page boundary.** Each chunk row stores exactly one `page_number` and `page_label`, so whatever passage is retrieved, its page is known exactly.
2. **Claude sees numbered sources:**
   ```xml
   <source id="2" document="annual-report.pdf" location="Page 2">
   Total revenue for fiscal year 2024 was $4.2 million …
   </source>
   ```
   The system prompt requires a `[n]` marker after every claim, and allows only sources that support it.
3. **The answer is post-processed** ([`citations.py`](backend/app/rag/citations.py)):
   - markers are parsed, including forms like `[1, 3]` and `[2-4]`;
   - markers that point at sources that don't exist are removed rather than shown;
   - sources the answer never cites are dropped;
   - the remaining sources are renumbered `1..m` in order of first appearance, and each becomes a citation object with file, page, label, snippet and reranker score.

The UI turns each `[n]` into a clickable chip that scrolls to the matching citation card.

### Follow-up questions

Search works on one question at a time, but people ask things like *"what about the year before?"*. The `condense` node sends the recent conversation (the last 6 messages) and the new question to Claude at **low effort**, which returns a standalone question with the references filled in. The UI shows this rewritten question as "Searched for: …", so you can see what was actually searched. The answer step also receives the conversation history, so the reply stays consistent with earlier answers.

Without an API key, a simple fallback adds the previous question as context when the new one is short or uses pronouns.

### Data model

```mermaid
erDiagram
    documents ||--o{ chunks : "split into"
    conversations ||--o{ messages : contains

    documents {
        uuid id PK
        string filename
        string file_type "pdf | docx | xlsx | image"
        string status "processing | ready | failed"
        text error
        int num_pages
        int num_chunks
        int ocr_pages
        timestamptz created_at
    }
    chunks {
        int id PK
        uuid document_id FK
        int page_number
        string page_label "Page 4 / Sheet: Q2"
        int chunk_index
        text content
        vector_384 embedding "HNSW cosine index"
        tsvector tsv "generated, GIN index"
    }
    conversations {
        uuid id PK
        timestamptz created_at
    }
    messages {
        uuid id PK
        uuid conversation_id FK
        string role "user | assistant"
        text content
        jsonb citations
        timestamptz created_at
    }
```

`tsv` is a **generated column** (`to_tsvector('english', content)`), so Postgres keeps the keyword index in sync automatically. Deleting a document cascades to its chunks.

---

## Local development

Requirements: Python 3.12+, Node 22+, PostgreSQL 16 with the `pgvector` extension, Tesseract (`apt install tesseract-ocr` / `brew install tesseract`).

The quickest way to get the database is to run it from the compose file:

```bash
docker compose up -d db
```

**Backend**

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
export DATABASE_URL=postgresql+psycopg://docqa:docqa@localhost:5432/docqa
export ANTHROPIC_API_KEY=...            # optional
uvicorn app.main:app --reload --port 8000
```

On first start the backend creates the tables and indexes, and downloads the two ONNX models (about 100 MB, cached afterwards).

**Frontend**

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173, proxies /api to :8000
```

---

## Configuration

All settings are environment variables (or entries in `.env`), defined in [`backend/app/config.py`](backend/app/config.py).

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | *(empty)* | Enables Claude. Empty means extractive mode. |
| `LLM_MODEL` | `claude-opus-5-5` | Claude model used for rewriting and answering. |
| `LLM_EFFORT` | `medium` | Reasoning effort for answers (`low` … `max`). Rewriting always uses `low`. |
| `LLM_REFUSAL_FALLBACK` | `true` | If the model declines on safety-policy grounds, the API retries on a fallback model. |
| `HISTORY_TURNS` | `6` | Previous messages used for follow-ups. |
| `DATABASE_URL` | `postgresql+psycopg://docqa:docqa@localhost:5432/docqa` | Postgres connection. |
| `UPLOAD_DIR` | `./data/uploads` | Where uploaded files are kept. |
| `MAX_UPLOAD_MB` | `50` | Upload size limit. |
| `EMBEDDING_MODEL` / `EMBEDDING_DIM` | `BAAI/bge-small-en-v1.5` / `384` | Embedding model (change both together, then re-index). |
| `RERANKER_MODEL` | `Xenova/ms-marco-MiniLM-L-6-v2` | Cross-encoder reranker. |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | `900` / `150` | Chunk length and overlap in characters. |
| `VECTOR_TOP_K` / `KEYWORD_TOP_K` | `25` / `25` | Candidates from each search. |
| `RERANK_CANDIDATES` | `20` | Fused candidates sent to the reranker. |
| `FINAL_TOP_K` | `6` | Passages given to Claude. |
| `MIN_RERANK_SCORE` | `0.02` | Passages scoring below this are treated as irrelevant. |
| `OCR_ENABLED` / `OCR_LANGUAGE` / `OCR_DPI` | `true` / `eng` / `300` | OCR settings. Add languages with `tesseract-ocr-<lang>` packages, e.g. `OCR_LANGUAGE=eng+deu`. |
| `OCR_MIN_CHARS` | `40` | A PDF page with less text than this is OCR'd. |

---

## API

Full contract: [`docs/API.md`](docs/API.md). Interactive OpenAPI docs: `http://localhost:8000/docs`.

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/documents` | Upload a file (multipart `file`). Returns `201` and indexes it in the background. |
| `GET` | `/api/documents` | List documents with status, page, chunk and OCR counts. |
| `GET` | `/api/documents/{id}` | One document. |
| `DELETE` | `/api/documents/{id}` | Delete a document, its chunks and its file. |
| `POST` | `/api/chat` | Ask a question: `{question, conversation_id?, document_ids?}`. |
| `GET` | `/api/conversations/{id}` | Conversation history with citations. |
| `GET` | `/api/health` | `{"status": "ok", "llm": "anthropic" \| "extractive"}` |

Example:

```bash
curl -F file=@annual-report.pdf http://localhost:8000/api/documents
curl -s http://localhost:8000/api/chat -H 'content-type: application/json' \
     -d '{"question": "What was revenue in 2024?"}' | jq
```

```json
{
  "conversation_id": "…",
  "answer": "Total revenue for fiscal year 2024 was $4.2 million, up 12% from 2023 [1].",
  "standalone_question": "What was revenue in 2024?",
  "citations": [
    {
      "index": 1,
      "filename": "annual-report.pdf",
      "page_number": 2,
      "page_label": "Page 2",
      "snippet": "Financial results. Total revenue for fiscal year 2024 was $4.2 million, up 12% from 2023…",
      "score": 0.9993
    }
  ]
}
```

---

## Testing

```bash
# Backend: unit tests always run; integration tests need Postgres + pgvector
cd backend
TEST_DATABASE_URL=postgresql+psycopg://docqa:docqa@localhost:5432/docqa_test pytest -q

# Same suite against the real ONNX models instead of the fast stand-ins
USE_REAL_MODELS=1 pytest -q

# Frontend
cd frontend && npm test && npm run build
```

The backend suite generates its own sample files: a 3-page PDF, a scanned (image-only) PDF, a Word file with a page break and a table, and a two-sheet workbook. It then checks the following:

- **Extraction:** every format is extracted correctly, and OCR reads the scanned page.
- **Chunking:** chunks never cross pages.
- **Citations:** markers are parsed and renumbered, and invalid ones are removed.
- **Fusion:** Reciprocal Rank Fusion orders results correctly.
- **Claude call:** the request carries the right model, effort and refusal fallback, and a refusal is handled without an error (using a stub client, no network).
- **End to end:** upload → index → ask, with the answer citing the correct **page** (PDF), **sheet** (Excel) and **OCR'd page**. Also covered: follow-up questions keeping context, scoping to selected documents, "not found" for unrelated questions, and deletion.

The unit and integration tests never call the Claude API.

CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs the backend tests against a pgvector service container, the frontend tests and build, and `docker compose build`.

---

## Project structure

```
doc-qa-assistant/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app, startup, health
│   │   ├── config.py            # settings (env vars)
│   │   ├── db.py                # engine, sessions, pgvector + index setup
│   │   ├── models.py            # documents, chunks, conversations, messages
│   │   ├── schemas.py           # API request/response models
│   │   ├── api/
│   │   │   ├── documents.py     # upload / list / delete
│   │   │   └── chat.py          # ask, conversation history
│   │   ├── ingestion/
│   │   │   ├── extractors.py    # PDF, DOCX, XLSX, image → pages (+ OCR)
│   │   │   ├── chunking.py      # page-aware recursive chunking
│   │   │   └── pipeline.py      # extract → chunk → embed → store
│   │   └── rag/
│   │       ├── embeddings.py    # fastembed embedder + cross-encoder
│   │       ├── retrieval.py     # vector, keyword, RRF, rerank
│   │       ├── llm.py           # Claude calls (rewrite, answer)
│   │       ├── citations.py     # numbered sources, marker resolution
│   │       └── graph.py         # LangGraph workflow
│   ├── tests/
│   ├── Dockerfile
│   └── requirements*.txt
├── frontend/
│   ├── src/
│   │   ├── App.tsx, api.ts, citations.ts, useDocuments.ts
│   │   └── components/          # Sidebar, Chat, AssistantMessage
│   ├── Dockerfile, nginx.conf
│   └── package.json
├── docs/API.md
├── docker-compose.yml
└── .env.example
```

---

## Design decisions

| Decision | Why |
|---|---|
| **pgvector instead of a separate vector database** | One database holds documents, vectors, the keyword index and chat history. Search filters and deletes are ordinary SQL with real transactions, and there's one less service to run. |
| **Local ONNX models (fastembed) for embeddings and reranking** | No per-document API cost, documents never leave the server for indexing, and no PyTorch, which keeps the image small. bge-small is a strong small English embedder; a cross-encoder reranker gives a large precision gain at low cost. |
| **Hybrid search + RRF** | Each search covers the other's blind spots (see above). RRF needs no score calibration and no tuning beyond `k`. |
| **Chunks bounded by pages** | Page citations are exact by construction instead of guessed after the fact. The cost is some very short chunks at page ends, which is acceptable. |
| **`[n]` markers rather than free-form references** | Easy for the model to produce and for code to check. Invalid or unused references are caught and removed, never shown. |
| **LangGraph for the workflow** | The pipeline is explicit: inspectable nodes and conditional routing (the no-answer branch), and easy to extend with steps such as query expansion, answer verification or streaming. |
| **Claude with low effort for rewriting, medium for answers** | Rewriting is simple, so low effort keeps it fast. Answering from several passages benefits from more reasoning. Both are configurable. |
| **Extractive mode** | The whole pipeline can be demonstrated and tested without an API key, and it degrades gracefully if the key is missing. |
| **Background ingestion with status polling** | Uploads return immediately even for large scanned PDFs. FastAPI `BackgroundTasks` avoids running a separate queue. |

---

## Limitations and next steps

- **Ingestion runs in the API process.** For heavy or concurrent workloads, move it to a worker queue (Celery, RQ or Arq) so OCR doesn't compete with queries.
- **English-tuned defaults:** the embedder, the Postgres text-search config and the OCR language are all English. Multilingual corpora need a multilingual embedder (e.g. `intfloat/multilingual-e5-small`), the `simple` text-search config, and more Tesseract languages.
- **Word page numbers** are as accurate as Word's last layout; files produced by other tools may only get estimated pages (`Page ~N`).
- **No streaming yet:** answers arrive in one piece. LangGraph and the Anthropic SDK both support streaming, so the next step would be streaming tokens to the UI over SSE.
- **No authentication or multi-tenancy:** all documents are shared. Add user accounts and an `owner_id` filter on queries before exposing the app publicly.
- **Tables in PDFs** are extracted as plain text; a layout-aware parser would help with complex tables.
