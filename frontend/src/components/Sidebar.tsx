import { DragEvent, useRef, useState } from "react";
import { ACCEPTED_EXTENSIONS, DocumentInfo } from "../api";
import { DocumentsState } from "../useDocuments";

interface Props {
  docs: DocumentsState;
  selected: Set<string>;
  onToggleSelected: (id: string) => void;
  onClearSelected: () => void;
}

export function Sidebar({ docs, selected, onToggleSelected, onClearSelected }: Props) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    docs.upload(Array.from(e.dataTransfer.files));
  };

  return (
    <aside className="sidebar">
      <div className="sidebar-head">
        <h2>Documents</h2>
        {selected.size > 0 && (
          <button className="link-btn" onClick={onClearSelected}>
            Clear selection
          </button>
        )}
      </div>

      <div
        className={`dropzone${dragging ? " dragging" : ""}`}
        role="button"
        tabIndex={0}
        onClick={() => inputRef.current?.click()}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            inputRef.current?.click();
          }
        }}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
      >
        <div className="dropzone-icon" aria-hidden>
          ⇪
        </div>
        <div>
          <strong>Drop files here</strong> or click to browse
        </div>
        <div className="muted small">PDF, Word, Excel, PNG, JPG, TIFF</div>
        {docs.uploading > 0 && (
          <div className="small uploading">Uploading {docs.uploading}…</div>
        )}
        <input
          ref={inputRef}
          type="file"
          multiple
          hidden
          accept={ACCEPTED_EXTENSIONS.join(",")}
          onChange={(e) => {
            docs.upload(Array.from(e.target.files ?? []));
            e.target.value = "";
          }}
        />
      </div>

      {docs.uploadIssues.map((issue) => (
        <div key={issue.id} className="notice notice-error small">
          <span>
            <strong>{issue.filename}</strong>: {issue.message}
          </span>
          <button
            className="icon-btn"
            aria-label="Dismiss"
            onClick={() => docs.dismissIssue(issue.id)}
          >
            ×
          </button>
        </div>
      ))}

      {docs.loadError && (
        <div className="notice notice-error small">{docs.loadError}</div>
      )}

      <p className="muted small scope-hint">
        {selected.size === 0
          ? "Questions search all documents. Tick documents to narrow the scope."
          : `Questions are limited to ${selected.size} selected document${
              selected.size === 1 ? "" : "s"
            }.`}
      </p>

      <ul className="doc-list">
        {docs.documents.map((doc) => (
          <DocumentRow
            key={doc.id}
            doc={doc}
            checked={selected.has(doc.id)}
            onToggle={() => onToggleSelected(doc.id)}
            onDelete={docs.remove}
          />
        ))}
        {docs.documents.length === 0 && !docs.loadError && (
          <li className="muted small empty-docs">No documents yet.</li>
        )}
      </ul>
    </aside>
  );
}

function DocumentRow({
  doc,
  checked,
  onToggle,
  onDelete,
}: {
  doc: DocumentInfo;
  checked: boolean;
  onToggle: () => void;
  onDelete: (id: string) => Promise<void>;
}) {
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleDelete = async () => {
    if (!window.confirm(`Delete "${doc.filename}"?`)) return;
    setDeleting(true);
    setError(null);
    try {
      await onDelete(doc.id);
    } catch (e) {
      setError((e as Error).message);
      setDeleting(false);
    }
  };

  const meta: string[] = [];
  if (doc.num_pages != null) {
    const unit = doc.file_type === "xlsx" ? "sheet" : "page";
    meta.push(`${doc.num_pages} ${unit}${doc.num_pages === 1 ? "" : "s"}`);
  }
  if (doc.num_chunks != null) {
    meta.push(`${doc.num_chunks} chunk${doc.num_chunks === 1 ? "" : "s"}`);
  }
  if (doc.ocr_pages > 0) meta.push(`OCR: ${doc.ocr_pages} page${doc.ocr_pages === 1 ? "" : "s"}`);

  return (
    <li className={`doc${checked ? " doc-selected" : ""}${deleting ? " doc-deleting" : ""}`}>
      <input
        type="checkbox"
        className="doc-check"
        checked={checked}
        onChange={onToggle}
        disabled={doc.status !== "ready"}
        aria-label={`Limit questions to ${doc.filename}`}
        title={doc.status === "ready" ? "Limit questions to this document" : undefined}
      />
      <div className="doc-main">
        <div className="doc-name" title={doc.filename}>
          {doc.filename}
        </div>
        <div className="doc-meta">
          <span className={`type-tag type-${doc.file_type}`}>{doc.file_type.toUpperCase()}</span>
          <span
            className={`badge badge-${doc.status}`}
            title={doc.status === "failed" ? doc.error ?? "Processing failed" : undefined}
          >
            {doc.status === "processing" && <span className="spinner" aria-hidden />}
            {doc.status}
          </span>
        </div>
        {meta.length > 0 && <div className="muted small">{meta.join(" · ")}</div>}
        {error && <div className="error-text small">{error}</div>}
      </div>
      <button
        className="icon-btn delete-btn"
        onClick={handleDelete}
        disabled={deleting}
        aria-label={`Delete ${doc.filename}`}
        title="Delete"
      >
        ×
      </button>
    </li>
  );
}
