export type FileType = "pdf" | "docx" | "xlsx" | "image";
export type DocumentStatus = "processing" | "ready" | "failed";

export interface DocumentInfo {
  id: string;
  filename: string;
  file_type: FileType;
  status: DocumentStatus;
  error: string | null;
  num_pages: number | null;
  num_chunks: number | null;
  ocr_pages: number;
  created_at: string;
}

export interface Health {
  status: string;
  llm: "anthropic" | "extractive";
}

export interface Citation {
  index: number;
  document_id: string;
  filename: string;
  page_number: number;
  page_label: string;
  snippet: string;
  score: number;
}

export interface ChatRequest {
  question: string;
  conversation_id?: string | null;
  document_ids?: string[] | null;
}

export interface ChatResponse {
  conversation_id: string;
  message_id: string;
  answer: string;
  standalone_question: string;
  citations: Citation[];
}

export interface ConversationMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
  created_at: string;
}

export interface Conversation {
  id: string;
  messages: ConversationMessage[];
}

export const ACCEPTED_EXTENSIONS = [
  ".pdf",
  ".docx",
  ".xlsx",
  ".xlsm",
  ".png",
  ".jpg",
  ".jpeg",
  ".tiff",
];

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, init);
  } catch {
    throw new ApiError(0, "Could not reach the server.");
  }
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body && body.detail) {
        message =
          typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
      }
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, message);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  health: () => request<Health>("/health"),

  listDocuments: () => request<DocumentInfo[]>("/documents"),

  getDocument: (id: string) =>
    request<DocumentInfo>(`/documents/${encodeURIComponent(id)}`),

  uploadDocument: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<DocumentInfo>("/documents", { method: "POST", body: form });
  },

  deleteDocument: (id: string) =>
    request<void>(`/documents/${encodeURIComponent(id)}`, { method: "DELETE" }),

  chat: (body: ChatRequest) =>
    request<ChatResponse>("/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),

  getConversation: (id: string) =>
    request<Conversation>(`/conversations/${encodeURIComponent(id)}`),
};
