import { useEffect, useState } from "react";
import { api, Health } from "./api";
import { Sidebar } from "./components/Sidebar";
import { Chat } from "./components/Chat";
import { useDocuments } from "./useDocuments";

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [healthError, setHealthError] = useState(false);
  const docs = useDocuments();
  const [selected, setSelected] = useState<Set<string>>(new Set());

  useEffect(() => {
    api
      .health()
      .then(setHealth)
      .catch(() => setHealthError(true));
  }, []);

  // Drop selections for documents that no longer exist.
  useEffect(() => {
    setSelected((prev) => {
      const ids = new Set(docs.documents.map((d) => d.id));
      const next = new Set([...prev].filter((id) => ids.has(id)));
      return next.size === prev.size ? prev : next;
    });
  }, [docs.documents]);

  const toggleSelected = (id: string) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  let pill: JSX.Element;
  if (health) {
    pill =
      health.llm === "anthropic" ? (
        <span className="pill pill-llm">Claude</span>
      ) : (
        <span className="pill pill-extractive">Extractive mode (no API key)</span>
      );
  } else if (healthError) {
    pill = <span className="pill pill-offline">Backend unreachable</span>;
  } else {
    pill = <span className="pill">Connecting…</span>;
  }

  const readyCount = docs.documents.filter((d) => d.status === "ready").length;

  return (
    <div className="app">
      <header className="header">
        <div className="brand">
          <span className="brand-mark" aria-hidden>
            ¶
          </span>
          <h1>Document Q&amp;A Assistant</h1>
        </div>
        {pill}
      </header>
      <div className="body">
        <Sidebar
          docs={docs}
          selected={selected}
          onToggleSelected={toggleSelected}
          onClearSelected={() => setSelected(new Set())}
        />
        <Chat
          documentIds={selected.size > 0 ? [...selected] : null}
          scopeLabel={
            selected.size > 0
              ? `${selected.size} selected document${selected.size === 1 ? "" : "s"}`
              : "all documents"
          }
          hasDocuments={readyCount > 0}
        />
      </div>
    </div>
  );
}
