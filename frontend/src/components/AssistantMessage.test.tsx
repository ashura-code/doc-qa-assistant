import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { AssistantMessage } from "./AssistantMessage";

afterEach(cleanup);

const base = {
  kind: "assistant" as const,
  id: "m1",
  question: "and in 2023?",
  answer: "Revenue was $3.1M [1].",
  standaloneQuestion: "What was revenue in 2023?",
  citations: [
    {
      index: 1,
      document_id: "d1",
      filename: "report.pdf",
      page_number: 4,
      page_label: "Page 4",
      snippet: "Revenue for 2023 was $3.1M.",
      score: 0.876,
    },
  ],
};

describe("AssistantMessage", () => {
  it("renders chips, citation cards and the rewritten question", () => {
    const { container } = render(<AssistantMessage message={base} />);
    expect(screen.getByText("Searched for: What was revenue in 2023?")).toBeTruthy();
    expect(screen.getByText("report.pdf · Page 4")).toBeTruthy();
    expect(screen.getByText("0.88")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Show source 1" }));
    expect(container.querySelector(".citation-card.highlighted")).not.toBeNull();
  });

  it("hides the rewrite line when the question was not changed", () => {
    render(<AssistantMessage message={{ ...base, question: "What was revenue in 2023?" }} />);
    expect(screen.queryByText(/Searched for:/)).toBeNull();
  });
});
