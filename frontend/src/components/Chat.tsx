import { FormEvent, KeyboardEvent, useEffect, useRef, useState } from "react";
import { api, Citation } from "../api";
import { AssistantMessage } from "./AssistantMessage";

export type ChatMessage =
  | { kind: "user"; id: string; text: string }
  | {
      kind: "assistant";
      id: string;
      question: string;
      answer: string;
      standaloneQuestion: string;
      citations: Citation[];
    }
  | { kind: "error"; id: string; text: string };

interface Props {
  documentIds: string[] | null;
  scopeLabel: string;
  hasDocuments: boolean;
}

let localId = 0;
const nextId = () => `local-${++localId}`;

export function Chat({ documentIds, scopeLabel, hasDocuments }: Props) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [pending, setPending] = useState(false);
  const listRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  // Guards against a stale response landing after "New conversation".
  const generation = useRef(0);

  useEffect(() => {
    const el = listRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, pending]);

  const send = async () => {
    const question = input.trim();
    if (!question || pending) return;
    const gen = generation.current;
    setInput("");
    setMessages((prev) => [...prev, { kind: "user", id: nextId(), text: question }]);
    setPending(true);
    try {
      const res = await api.chat({
        question,
        conversation_id: conversationId,
        document_ids: documentIds,
      });
      if (gen !== generation.current) return;
      setConversationId(res.conversation_id);
      setMessages((prev) => [
        ...prev,
        {
          kind: "assistant",
          id: res.message_id || nextId(),
          question,
          answer: res.answer,
          standaloneQuestion: res.standalone_question,
          citations: res.citations,
        },
      ]);
    } catch (e) {
      if (gen !== generation.current) return;
      setMessages((prev) => [...prev, { kind: "error", id: nextId(), text: (e as Error).message }]);
    } finally {
      if (gen === generation.current) {
        setPending(false);
        inputRef.current?.focus();
      }
    }
  };

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    void send();
  };

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void send();
    }
  };

  const reset = () => {
    generation.current += 1;
    setMessages([]);
    setConversationId(null);
    setPending(false);
    setInput("");
    inputRef.current?.focus();
  };

  return (
    <main className="chat">
      <div className="chat-head">
        <h2>Chat</h2>
        <div className="chat-head-right">
          <span className="muted small">Searching {scopeLabel}</span>
          <button
            className="btn btn-secondary"
            onClick={reset}
            disabled={messages.length === 0 && !pending}
          >
            New conversation
          </button>
        </div>
      </div>

      <div className="messages" ref={listRef}>
        {messages.length === 0 && !pending && (
          <div className="empty-state">
            <div className="empty-icon" aria-hidden>
              ❝
            </div>
            <h3>Ask your documents anything</h3>
            <p>Upload a PDF, Word or Excel file, then ask a question.</p>
            <p className="muted small">
              Answers cite the exact pages they come from. Follow-up questions keep the context
              of the conversation.
            </p>
            {!hasDocuments && (
              <p className="muted small">Start by dropping a file into the Documents panel.</p>
            )}
          </div>
        )}

        {messages.map((m) => {
          if (m.kind === "user") {
            return (
              <div key={m.id} className="msg msg-user">
                <div className="bubble">{m.text}</div>
              </div>
            );
          }
          if (m.kind === "error") {
            return (
              <div key={m.id} className="msg msg-error" role="alert">
                <div className="bubble">
                  <strong>Error:</strong> {m.text}
                </div>
              </div>
            );
          }
          return <AssistantMessage key={m.id} message={m} />;
        })}

        {pending && (
          <div className="msg msg-assistant">
            <div className="bubble typing" aria-label="Assistant is typing">
              <span />
              <span />
              <span />
            </div>
          </div>
        )}
      </div>

      <form className="composer" onSubmit={onSubmit}>
        <textarea
          ref={inputRef}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder="Ask a question about your documents…"
          rows={2}
          aria-label="Question"
        />
        <button type="submit" className="btn btn-primary" disabled={!input.trim() || pending}>
          Send
        </button>
      </form>
      <div className="composer-hint muted small">Enter to send · Shift+Enter for a new line</div>
    </main>
  );
}
