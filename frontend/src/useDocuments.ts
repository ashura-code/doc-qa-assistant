import { useCallback, useEffect, useRef, useState } from "react";
import { ACCEPTED_EXTENSIONS, api, DocumentInfo } from "./api";

export interface UploadIssue {
  id: number;
  filename: string;
  message: string;
}

export interface DocumentsState {
  documents: DocumentInfo[];
  loadError: string | null;
  uploading: number;
  uploadIssues: UploadIssue[];
  upload: (files: File[]) => void;
  remove: (id: string) => Promise<void>;
  dismissIssue: (id: number) => void;
}

const POLL_MS = 2000;

function extensionOf(name: string): string {
  const dot = name.lastIndexOf(".");
  return dot >= 0 ? name.slice(dot).toLowerCase() : "";
}

export function useDocuments(): DocumentsState {
  const [documents, setDocuments] = useState<DocumentInfo[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(0);
  const [uploadIssues, setUploadIssues] = useState<UploadIssue[]>([]);
  const issueId = useRef(0);

  const refresh = useCallback(async () => {
    try {
      setDocuments(await api.listDocuments());
      setLoadError(null);
    } catch (e) {
      setLoadError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const anyProcessing = documents.some((d) => d.status === "processing");
  useEffect(() => {
    if (!anyProcessing) return;
    const timer = window.setInterval(() => void refresh(), POLL_MS);
    return () => window.clearInterval(timer);
  }, [anyProcessing, refresh]);

  const addIssue = (filename: string, message: string) =>
    setUploadIssues((prev) => [...prev, { id: ++issueId.current, filename, message }]);

  const upload = useCallback(
    (files: File[]) => {
      for (const file of files) {
        if (!ACCEPTED_EXTENSIONS.includes(extensionOf(file.name))) {
          addIssue(file.name, "Unsupported file type");
          continue;
        }
        setUploading((n) => n + 1);
        api
          .uploadDocument(file)
          .then((doc) =>
            setDocuments((prev) => [doc, ...prev.filter((d) => d.id !== doc.id)]),
          )
          .catch((e: Error) => addIssue(file.name, e.message))
          .finally(() => {
            setUploading((n) => n - 1);
            void refresh();
          });
      }
    },
    [refresh],
  );

  const remove = useCallback(async (id: string) => {
    await api.deleteDocument(id);
    setDocuments((prev) => prev.filter((d) => d.id !== id));
  }, []);

  const dismissIssue = (id: number) =>
    setUploadIssues((prev) => prev.filter((i) => i.id !== id));

  return { documents, loadError, uploading, uploadIssues, upload, remove, dismissIssue };
}
