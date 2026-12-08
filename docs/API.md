# HTTP API

Base path: `/api`. All bodies are JSON unless noted. The frontend reaches the
backend through the same origin (`/api/...`), proxied by Vite in development
and by nginx in Docker.

## Health

`GET /api/health` → `{"status": "ok", "llm": "anthropic" | "extractive"}`

`llm` is `extractive` when no `ANTHROPIC_API_KEY` is configured: answers are
then built from the best-matching passages instead of being written by Claude.

## Documents

### Upload

`POST /api/documents` — `multipart/form-data`, field `file` (one file per request).

Accepted extensions: `.pdf`, `.docx`, `.xlsx`, `.xlsm`, `.png`, `.jpg`, `.jpeg`, `.tiff`.

Returns `201` with a `Document`. Processing (extraction, OCR, chunking,
embedding) runs in the background; poll the document until `status` is
`ready` or `failed`.

### Document object

```json
{
  "id": "6f1c…",                 // UUID string
  "filename": "annual-report.pdf",
  "file_type": "pdf",            // pdf | docx | xlsx | image
  "status": "processing",        // processing | ready | failed
  "error": null,                 // string when status == failed
  "num_pages": 12,               // pages, sheets (xlsx) or estimated pages (docx); null until ready
  "num_chunks": 48,              // null until ready
  "ocr_pages": 2,                // pages whose text came from OCR
  "created_at": "2026-12-08T20:15:00Z"
}
```

### List / get / delete

- `GET /api/documents` → `Document[]` (newest first)
- `GET /api/documents/{id}` → `Document`
- `DELETE /api/documents/{id}` → `204`

## Chat

### Ask

`POST /api/chat`

```json
{
  "question": "What was revenue in 2024?",
  "conversation_id": null,        // omit/null to start a new conversation
  "document_ids": null            // optional: restrict search to these documents
}
```

Response `200`:

```json
{
  "conversation_id": "a2b…",
  "message_id": "c9d…",
  "answer": "Revenue grew to $4.2M in 2024 [1], driven by … [2].",
  "standalone_question": "What was the company's revenue in 2024?",
  "citations": [
    {
      "index": 1,                     // matches the [1] marker in `answer`
      "document_id": "6f1c…",
      "filename": "annual-report.pdf",
      "page_number": 4,               // 1-based page (or sheet number for xlsx)
      "page_label": "Page 4",         // human label, e.g. "Page 4" or "Sheet: Q3"
      "snippet": "Total revenue for fiscal 2024 was $4.2M…",
      "score": 0.91                   // reranker relevance, 0..1
    }
  ]
}
```

Only sources the answer actually cites are returned, renumbered from 1 in the
order they first appear. If nothing relevant is found the answer says so and
`citations` is empty.

### Conversation history

`GET /api/conversations/{id}` →

```json
{
  "id": "a2b…",
  "messages": [
    {"id": "…", "role": "user", "content": "…", "citations": [], "created_at": "…"},
    {"id": "…", "role": "assistant", "content": "…", "citations": [/* Citation */], "created_at": "…"}
  ]
}
```

### Errors

Errors use FastAPI's shape: `{"detail": "message"}` with status 400 (bad
input), 404 (unknown id), 413 (file too large), 415 (unsupported type) or 502
(the language model call failed).
