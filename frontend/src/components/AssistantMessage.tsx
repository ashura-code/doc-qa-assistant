import { useEffect, useMemo, useRef, useState } from "react";
import { parseAnswer } from "../citations";
import type { ChatMessage } from "./Chat";

type Props = { message: Extract<ChatMessage, { kind: "assistant" }> };

const normalize = (s: string) => s.trim().replace(/\s+/g, " ").toLowerCase();

export function AssistantMessage({ message }: Props) {
  const { id, question, answer, standaloneQuestion, citations } = message;
  const [highlight, setHighlight] = useState<number | null>(null);
  const cardRefs = useRef(new Map<number, HTMLLIElement>());
  const timer = useRef<number | undefined>(undefined);

  const segments = useMemo(
    () => parseAnswer(answer, citations.map((c) => c.index)),
    [answer, citations],
  );

  useEffect(() => () => window.clearTimeout(timer.current), []);

  const focusCitation = (index: number) => {
    cardRefs.current.get(index)?.scrollIntoView?.({ behavior: "smooth", block: "nearest" });
    setHighlight(index);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setHighlight(null), 2000);
  };

  const showRewrite =
    !!standaloneQuestion && normalize(standaloneQuestion) !== normalize(question);

  return (
    <div className="msg msg-assistant">
      <div className="bubble">
        {showRewrite && (
          <div className="rewrite muted small">Searched for: {standaloneQuestion}</div>
        )}
        <div className="answer">
          {segments.map((seg, i) =>
            seg.type === "text" ? (
              <span key={i}>{seg.text}</span>
            ) : (
              <sup key={i}>
                <button
                  type="button"
                  className={`cite-chip${highlight === seg.index ? " active" : ""}`}
                  onClick={() => focusCitation(seg.index)}
                  aria-label={`Show source ${seg.index}`}
                >
                  {seg.index}
                </button>
              </sup>
            ),
          )}
        </div>

        {citations.length > 0 && (
          <div className="sources">
            <div className="sources-title muted small">Sources</div>
            <ol className="citation-list">
              {citations.map((c) => (
                <li
                  key={c.index}
                  id={`cite-${id}-${c.index}`}
                  ref={(el) => {
                    if (el) cardRefs.current.set(c.index, el);
                    else cardRefs.current.delete(c.index);
                  }}
                  className={`citation-card${highlight === c.index ? " highlighted" : ""}`}
                >
                  <div className="citation-head">
                    <span className="citation-num">{c.index}</span>
                    <span className="citation-source" title={c.filename}>
                      {c.filename} · {c.page_label}
                    </span>
                    <span className="score" title="Relevance score">
                      {c.score.toFixed(2)}
                    </span>
                  </div>
                  <p className="snippet">{c.snippet}</p>
                </li>
              ))}
            </ol>
          </div>
        )}
      </div>
    </div>
  );
}
