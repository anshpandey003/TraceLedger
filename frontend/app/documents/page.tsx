"use client";

import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { apiGet, apiGetBlob, apiUpload } from "@/lib/api/client";
import AppShell from "@/components/layout/AppShell";

type DocumentItem = {
  id: string;
  name: string;
  created_at: string;
  updated_at: string;
};

type DocumentUploadResponse = DocumentItem & {
  upload_status: "document_created" | "version_created" | "duplicate";
  version_number: number;
};

type DocumentVersion = {
  id: string;
  document_id: string;
  version_number: number;
  original_filename: string;
  content_type: string;
  size_bytes: number;
  processing_status: "pending" | "processing" | "completed" | "failed";
  error_message: string | null;
  created_at: string;
  processed_at: string | null;
};

type DocumentDetail = DocumentItem & {
  versions: DocumentVersion[];
};

type DocumentListResponse = {
  items: DocumentItem[];
  total: number;
  limit: number;
  offset: number;
};

type DocumentRow = {
  document: DocumentItem;
  latestVersion: DocumentVersion | null;
  versions: DocumentVersion[];
};

function formatDate(value: string) {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}

function formatSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function statusLabel(status?: string) {
  if (!status) return "Unknown";
  return status.charAt(0).toUpperCase() + status.slice(1);
}

export default function DocumentsPage() {
  const [rows, setRows] = useState<DocumentRow[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [duplicateDocumentId, setDuplicateDocumentId] = useState<string | null>(null);
  const [highlightedDocumentId, setHighlightedDocumentId] = useState<string | null>(null);
  const [expandedDocumentIds, setExpandedDocumentIds] = useState<Set<string>>(() => new Set());
  const fileInputRef = useRef<HTMLInputElement>(null);

  const loadDocuments = useCallback(async () => {
    setLoading(true);
    setError("");

    try {
      const result = await apiGet<DocumentListResponse>(
        "/documents?limit=100&offset=0",
      );

      const details = await Promise.all(
        result.items.map((item) =>
          apiGet<DocumentDetail>(`/documents/${item.id}`),
        ),
      );

      setRows(
        details.map((detail) => {
          const versions = [...detail.versions].sort(
            (a, b) => b.version_number - a.version_number,
          );
          return {
            document: detail,
            latestVersion: versions[0] ?? null,
            versions,
          };
        }),
      );
      setTotal(result.total);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Unable to load documents.",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadDocuments();
    }, 0);

    return () => window.clearTimeout(timer);
  }, [loadDocuments]);

  function toggleDocument(documentId: string) {
    setExpandedDocumentIds((current) => {
      const next = new Set(current);
      if (next.has(documentId)) next.delete(documentId);
      else next.add(documentId);
      return next;
    });
  }

  useEffect(() => {
    if (!highlightedDocumentId) return;
    const timer = window.setTimeout(() => setHighlightedDocumentId(null), 7000);
    return () => window.clearTimeout(timer);
  }, [highlightedDocumentId]);

  async function openDocument(document: DocumentItem, version: DocumentVersion) {
    const extension = version.original_filename.split(".").pop()?.toLowerCase();
    const supported =
      version.content_type === "application/pdf" ||
      version.content_type === "text/plain" ||
      extension === "pdf" ||
      extension === "txt";

    if (!supported) {
      setError("Only PDF and TXT documents can be previewed.");
      return;
    }

    const viewer = window.open("about:blank", "_blank");

    if (!viewer) {
      setError("Your browser blocked the new tab. Please allow pop-ups and try again.");
      return;
    }

    viewer.document.title = `Opening ${version.original_filename}`;
    viewer.document.body.textContent = "Loading document…";
    viewer.opener = null;

    try {
      const blob = await apiGetBlob(
        `/documents/${document.id}/versions/${version.id}/content`,
      );
      const objectUrl = URL.createObjectURL(blob);

      viewer.location.replace(objectUrl);
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
    } catch (err) {
      viewer.close();
      setError(
        err instanceof Error ? err.message : "Unable to open document.",
      );
    }
  }

  async function downloadDocument(
    document: DocumentItem,
    version: DocumentVersion,
  ) {
    try {
      setError("");

      const blob = await apiGetBlob(
        `/documents/${document.id}/versions/${version.id}/content`,
      );
      const objectUrl = URL.createObjectURL(blob);
      const link = window.document.createElement("a");

      link.href = objectUrl;
      link.download = version.original_filename;
      window.document.body.appendChild(link);
      link.click();
      link.remove();

      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Unable to download document.",
      );
    }
  }

  async function handleUpload(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;

    setError("");
    setSuccess("");
    setDuplicateDocumentId(null);

    const extension = file.name.split(".").pop()?.toLowerCase();
    if (!["pdf", "txt"].includes(extension ?? "")) {
      setError("Only PDF and TXT files are supported.");
      event.target.value = "";
      return;
    }

    setUploading(true);

    try {
      const result = await apiUpload<DocumentUploadResponse>(
        "/documents",
        file,
      );

      if (result.upload_status === "document_created") {
        setSuccess(`"${file.name}" uploaded successfully as version 1.`);
      } else if (result.upload_status === "version_created") {
        setSuccess(
          `"${file.name}" was added as version ${result.version_number}.`,
        );
      } else {
        setSuccess(`"${file.name}" already exists in your workspace.`);
        setDuplicateDocumentId(result.id);
      }

      await loadDocuments();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploading(false);
      event.target.value = "";
    }
  }

  return (
    <AppShell>
      <section className="documents-page">
      <header className="documents-header">
        <div>
          <div className="eyebrow">Knowledge workspace</div>
          <h1>Documents</h1>
          <p className="page-description">
            Upload and manage the source material used by TraceLedger
            investigations.
          </p>
        </div>

        <button
          type="button"
          className="primary-button"
          onClick={() => fileInputRef.current?.click()}
          disabled={uploading}
        >
          {uploading ? "Processing..." : "+ Upload document"}
        </button>

        <input
          ref={fileInputRef}
          className="documents-file-input"
          type="file"
          accept=".pdf,.txt,application/pdf,text/plain"
          onChange={handleUpload}
          disabled={uploading}
          aria-label="Choose a PDF or TXT document"
        />
      </header>

      <div className="documents-upload-hint">
        Supported formats: PDF and TXT
      </div>

      {uploading && (
        <div className="documents-upload-progress" role="status" aria-live="polite">
          <div className="documents-upload-progress-content">
            <span className="documents-upload-progress-title">
              Uploading and processing document…
            </span>
            <span className="documents-upload-progress-subtitle">
              Extracting content and preparing evidence for your workspace
            </span>
            <div className="documents-loading-dots" aria-hidden="true">
              <span />
              <span />
              <span />
            </div>
          </div>
        </div>
      )}

      {error && (
        <div className="documents-alert documents-alert-error" role="alert">
          {error}
        </div>
      )}

      {success && (
        <div className="documents-alert documents-alert-success" role="status">
          {success}
          {duplicateDocumentId && (
            <>
              {" "}
              <a
                className="documents-duplicate-link"
                href={`#document-${duplicateDocumentId}`}
                onClick={() => setHighlightedDocumentId(duplicateDocumentId)}
              >
                View existing document
              </a>
            </>
          )}
        </div>
      )}

      <section className="panel documents-panel">
        <div className="panel-header">
          <div>
            <h2>Your documents</h2>
            <p className="documents-count">
              {total} {total === 1 ? "document" : "documents"} in your workspace
            </p>
          </div>

          <button
            type="button"
            className="secondary-button"
            onClick={() => void loadDocuments()}
            disabled={loading}
          >
            Refresh
          </button>
        </div>

        {loading ? (
          <div className="documents-empty">Loading documents...</div>
        ) : rows.length === 0 ? (
          <div className="documents-empty">
            <div className="documents-empty-icon">▤</div>
            <h3>No documents yet</h3>
            <p>
              Upload a PDF or TXT file to start building your evidence
              library.
            </p>
            <button
              type="button"
              className="primary-button"
              onClick={() => fileInputRef.current?.click()}
            >
              Upload your first document
            </button>
          </div>
        ) : (
          <div className="documents-table-wrap">
            <table className="documents-table">
              <thead>
                <tr>
                  <th className="documents-serial-heading">S. No.</th>
                  <th>Document</th>
                  <th>Version</th>
                  <th>Size</th>
                  <th>Processing</th>
                  <th>Uploaded</th>
                </tr>
              </thead>
              <tbody>
                {rows.map(({ document, latestVersion, versions }, index) => {
                  const expanded = expandedDocumentIds.has(document.id);
                  return (
                    <Fragment key={document.id}>
                      <tr
                        id={`document-${document.id}`}
                        className={highlightedDocumentId === document.id ? "document-highlight" : ""}
                      >
                        <td className="documents-serial">{index + 1}</td>
                        <td>
                          <div className="documents-name documents-tree-parent">
                            <button
                              type="button"
                              className="document-tree-toggle"
                              onClick={() => toggleDocument(document.id)}
                              aria-expanded={expanded}
                              aria-label={`${expanded ? "Collapse" : "Expand"} ${document.name} versions`}
                              title={`${expanded ? "Collapse" : "Expand"} version history`}
                            >
                              <span className="document-tree-chevron" aria-hidden="true">
                                {expanded ? "▾" : "▸"}
                              </span>
                            </button>
                            <strong>{document.name}</strong>
                            <span className="document-version-count">
                              {versions.length} {versions.length === 1 ? "version" : "versions"}
                            </span>
                          </div>
                          <div className="documents-id">ID: {document.id.slice(0, 8)}</div>
                        </td>
                        <td>{latestVersion ? `v${latestVersion.version_number}` : "—"}</td>
                        <td>{latestVersion ? formatSize(latestVersion.size_bytes) : "—"}</td>
                        <td>
                          <span className={`document-status status-${latestVersion?.processing_status ?? "unknown"}`}>
                            {statusLabel(latestVersion?.processing_status)}
                          </span>
                          {latestVersion?.error_message && (
                            <div className="documents-error-detail">{latestVersion.error_message}</div>
                          )}
                        </td>
                        <td>{latestVersion ? formatDate(latestVersion.created_at) : formatDate(document.created_at)}</td>
                      </tr>
                      {expanded && versions.map((version) => (
                        <tr className="document-version-row" key={version.id}>
                          <td />
                          <td>
                            <div className="document-version-entry">
                              <span className="document-version-branch" aria-hidden="true">└</span>
                              <div className="document-version-file">
                                <strong>{version.original_filename}</strong>
                                <span className="document-version-actions">
                                  <button
                                    type="button"
                                    className="document-open-link"
                                    onClick={() => void openDocument(document, version)}
                                    title={`Open ${version.original_filename}`}
                                  >
                                    Open
                                  </button>
                                  <button
                                    type="button"
                                    className="document-download-button"
                                    onClick={() => void downloadDocument(document, version)}
                                    title={`Download ${version.original_filename}`}
                                  >
                                    Download
                                  </button>
                                </span>
                              </div>
                            </div>
                          </td>
                          <td>
                            <span className={`document-version-chip ${version.id === latestVersion?.id ? "latest" : ""}`}>
                              v{version.version_number}
                              {version.id === latestVersion?.id ? " · Latest" : ""}
                            </span>
                          </td>
                          <td>{formatSize(version.size_bytes)}</td>
                          <td>
                            <span className={`document-status status-${version.processing_status}`}>
                              {statusLabel(version.processing_status)}
                            </span>
                            {version.error_message && (
                              <div className="documents-error-detail">{version.error_message}</div>
                            )}
                          </td>
                          <td>{formatDate(version.created_at)}</td>
                        </tr>
                      ))}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
      </section>
    </AppShell>
  );
}
