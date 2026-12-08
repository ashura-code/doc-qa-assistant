import { describe, expect, it } from "vitest";
import { citedIndices, parseAnswer } from "./citations";

describe("parseAnswer", () => {
  it("returns a single text segment when there are no markers", () => {
    expect(parseAnswer("No citations here.")).toEqual([
      { type: "text", text: "No citations here." },
    ]);
  });

  it("splits text and markers", () => {
    expect(parseAnswer("Revenue grew [1], driven by sales [2].")).toEqual([
      { type: "text", text: "Revenue grew " },
      { type: "cite", index: 1 },
      { type: "text", text: ", driven by sales " },
      { type: "cite", index: 2 },
      { type: "text", text: "." },
    ]);
  });

  it("handles adjacent and grouped markers", () => {
    expect(parseAnswer("A[1][2] B [3, 4]")).toEqual([
      { type: "text", text: "A" },
      { type: "cite", index: 1 },
      { type: "cite", index: 2 },
      { type: "text", text: " B " },
      { type: "cite", index: 3 },
      { type: "cite", index: 4 },
    ]);
  });

  it("leaves unknown indices and non-numeric brackets as text", () => {
    expect(parseAnswer("See [1] and [9] and [note].", [1])).toEqual([
      { type: "text", text: "See " },
      { type: "cite", index: 1 },
      { type: "text", text: " and [9] and [note]." },
    ]);
  });

  it("handles an empty answer", () => {
    expect(parseAnswer("")).toEqual([]);
  });
});

describe("citedIndices", () => {
  it("returns unique indices in order of first appearance", () => {
    expect(citedIndices("x [2] y [1] z [2]")).toEqual([2, 1]);
  });
});
