"use client";

import { useCallback, useEffect, useState } from "react";
import { apiDelete, apiGet, apiPost } from "@/lib/api/client";

type DocumentItem = {
  id: string;
  name: string;
  created_at: string;
  updated_at: string;
};

type DocumentListResponse = {
  items: DocumentItem[];
  total: number;
  limit: number;
  offset: number;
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

type InvestigationDocument = {
  id: string;
  investigation_id: string;
  document_version_id: string;
  selected_at: string;
  document_id: string;
  document_name: string;
  version_number: number;
  original_filename: string;
  content_type: string;
  size_bytes: number;
  processing_status: string;
  error_message: string | null;
  created_at: string;
  processed_at: string | null;
};

type Props = {
  investigationId: string;
  disabled?: boolean;
};

function formatSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDate(value: string) {
  return new Intl.DateTimeFormat("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}

function statusLabel(status: string) {
  return status.charAt(0).toUpperCase() + status.slice(1);
}

export default function InvestigationDocuments({
  investigationId,
  disabled = false,
}: Props) {
  const [attached, setAttached] = useState<InvestigationDocument[]>([]);
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [expandedDocumentIds, setExpandedDocumentIds] = useState<Set<string>>(new Set());
  const [versionsByDocumentId, setVersionsByDocumentId] = useState<Record<string, DocumentVersion[]>>({});
  const [loadingDocumentId, setLoadingDocumentId] = useState<string | null>(null);
  const [selectedVersionId, setSelectedVersionId] = useState("");
  const [revealedTimestampId, setRevealedTimestampId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [attaching, setAttaching] = useState(false);
  const [removingId, setRemovingId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [duplicateToast, setDuplicateToast] = useState("");

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");

    try {
      const [attachedData, documentData] = await Promise.all([
        apiGet<InvestigationDocument[]>(
          `/investigations/${investigationId}/documents`,
        ),
        apiGet<DocumentListResponse>("/documents?limit=100&offset=0"),
      ]);

      setAttached(attachedData);
      setDocuments(documentData.items);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Unable to load investigation documents.",
      );
    } finally {
      setLoading(false);
    }
  }, [investigationId]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadData();
    }, 0);

    return () => window.clearTimeout(timer);
  }, [loadData]);

  useEffect(() => {
    if (!duplicateToast) return;
    const timer = window.setTimeout(() => setDuplicateToast(""), 3000);
    return () => window.clearTimeout(timer);
  }, [duplicateToast]);

  async function handleDocumentToggle(documentId: string) {
    setError("");
    setSuccess("");

    if (expandedDocumentIds.has(documentId)) {
      setExpandedDocumentIds((current) => {
        const next = new Set(current);
        next.delete(documentId);
        return next;
      });
      return;
    }

    setExpandedDocumentIds((current) => new Set(current).add(documentId));

    if (versionsByDocumentId[documentId]) return;

    setLoadingDocumentId(documentId);
    try {
      const detail = await apiGet<DocumentDetail>(`/documents/${documentId}`);
      const sortedVersions = [...detail.versions].sort(
        (a, b) => a.version_number - b.version_number,
      );
      setVersionsByDocumentId((current) => ({
        ...current,
        [documentId]: sortedVersions,
      }));
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Unable to load document versions.",
      );
      setExpandedDocumentIds((current) => {
        const next = new Set(current);
        next.delete(documentId);
        return next;
      });
    } finally {
      setLoadingDocumentId(null);
    }
  }

  function handleVersionChange(versionId: string) {
    setSelectedVersionId(versionId);
    setError("");
    setSuccess("");
    const alreadyAttached = attachedVersionIds.has(versionId);
    setDuplicateToast(
      alreadyAttached
        ? "All versions of this document are already attached."
        : "",
    );
  }

  async function handleAttach() {
    if (!selectedVersionId || disabled || attaching) return;

    setAttaching(true);
    setError("");
    setSuccess("");
    setDuplicateToast("");

    try {
      await apiPost<InvestigationDocument, { document_version_id: string }>(
        `/investigations/${investigationId}/documents`,
        { document_version_id: selectedVersionId },
      );

      setSuccess("Document version attached to this investigation.");
      setSelectedVersionId("");
      setRevealedTimestampId(null);
      await loadData();
    } catch (err) {
      const message = err instanceof Error ? err.message : "Unable to attach document.";
      if (/already attached|duplicate/i.test(message)) {
        setDuplicateToast(message);
      } else {
        setError(message);
      }
    } finally {
      setAttaching(false);
    }
  }

  async function handleRemove(item: InvestigationDocument) {
    if (disabled || removingId) return;

    const confirmed = window.confirm(
      `Remove "${item.original_filename}" (version ${item.version_number}) from this investigation?`,
    );
    if (!confirmed) return;

    setRemovingId(item.document_version_id);
    setError("");
    setSuccess("");

    try {
      await apiDelete(
        `/investigations/${investigationId}/documents/${item.document_version_id}`,
      );
      setSuccess("Document version removed from this investigation.");
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to remove document.");
    } finally {
      setRemovingId(null);
    }
  }

  const attachedVersionIds = new Set(
    attached.map((item) => item.document_version_id),
  );

  const selectedVersion = Object.values(versionsByDocumentId)
    .flat()
    .find((version) => version.id === selectedVersionId);

  return (
    <section className="panel investigation-documents">
      <div className="panel-header">
        <div>
          <p className="eyebrow">Evidence library</p>
          <h2>Investigation documents</h2>
          <p>Attach specific document versions as sources for this investigation.</p>
        </div>
        <span className="text-button">
          {attached.length} {attached.length === 1 ? "source" : "sources"}
        </span>
      </div>

      {disabled && (
        <div className="investigation-documents-notice">
          Document changes are disabled while this investigation is running.
        </div>
      )}

      {error && <div className="investigation-documents-message error">{error}</div>}
      {success && (
        <div className="investigation-documents-message success">{success}</div>
      )}

      <div className="investigation-version-library">
        <div className="investigation-version-library-heading">
          <div>
            <strong>Select evidence versions</strong>
            <p>Expand a document and choose the exact version to attach.</p>
          </div>
          <span>{documents.length} {documents.length === 1 ? "document" : "documents"}</span>
        </div>

        {loading ? (
          <div className="empty-search">Loading your document library...</div>
        ) : documents.length === 0 ? (
          <div className="empty-search">Your document library is empty.</div>
        ) : (
          <div className="investigation-version-document-list">
            {documents.map((document) => {
              const expanded = expandedDocumentIds.has(document.id);
              const documentVersions = versionsByDocumentId[document.id] ?? [];
              const attachedCount = documentVersions.filter((version) =>
                attachedVersionIds.has(version.id)
              ).length;

              return (
                <article className="investigation-version-document" key={document.id}>
                  <button
                    type="button"
                    className="investigation-version-document-toggle"
                    onClick={() => void handleDocumentToggle(document.id)}
                    disabled={disabled || loadingDocumentId === document.id}
                    aria-expanded={expanded}
                  >
                    <span className="investigation-version-document-chevron" aria-hidden="true">
                      {expanded ? "▾" : "▸"}
                    </span>
                    <span className="investigation-version-document-name">{document.name}</span>
                    <span className="investigation-version-document-meta">
                      {loadingDocumentId === document.id
                        ? "Loading..."
                        : versionsByDocumentId[document.id]
                          ? `${documentVersions.length} ${documentVersions.length === 1 ? "version" : "versions"}`
                          : "View versions"}
                    </span>
                  </button>

                  {expanded && (
                    <div className="investigation-version-chip-area">
                      {loadingDocumentId === document.id ? (
                        <span className="investigation-version-loading">Loading versions...</span>
                      ) : documentVersions.length === 0 ? (
                        <span className="investigation-version-loading">No versions found.</span>
                      ) : (
                        <>
                          <div className="investigation-version-chips">
                            {documentVersions.map((version) => {
                              const isAttached = attachedVersionIds.has(version.id);
                              const isSelected = selectedVersionId === version.id;

                              return (
                                <button
                                  key={version.id}
                                  type="button"
                                  className={[
                                    "investigation-version-chip",
                                    isSelected ? "selected" : "",
                                    isAttached ? "attached" : "",
                                  ].filter(Boolean).join(" ")}
                                  disabled={disabled || isAttached}
                                  title={`Uploaded ${formatDate(version.created_at)} · ${statusLabel(version.processing_status)}`}
                                  onClick={() => {
                                    handleVersionChange(version.id);
                                    setRevealedTimestampId((current) =>
                                      current === version.id ? null : version.id
                                    );
                                  }}
                                  aria-pressed={isSelected}
                                >
                                  <span>v{version.version_number}</span>
                                  {isAttached && <span className="investigation-version-chip-status">Attached</span>}
                                  {!isAttached && (
                                    <span className="investigation-version-chip-status">
                                      {statusLabel(version.processing_status)}
                                    </span>
                                  )}
                                </button>
                              );
                            })}
                          </div>

                          {revealedTimestampId && documentVersions.some(
                            (version) => version.id === revealedTimestampId
                          ) && (
                            <p className="investigation-version-timestamp">
                              Uploaded {formatDate(
                                documentVersions.find(
                                  (version) => version.id === revealedTimestampId
                                )!.created_at
                              )}
                            </p>
                          )}

                          {attachedCount === documentVersions.length && (
                            <p className="investigation-documents-hint">
                              All versions of this document are already attached.
                            </p>
                          )}
                        </>
                      )}
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        )}

        <div className="investigation-version-attach-row">
          <div className="investigation-version-selection">
            {selectedVersion ? (
              <>
                <strong>Selected: {selectedVersion.original_filename}</strong>
                <span>Version {selectedVersion.version_number} · {statusLabel(selectedVersion.processing_status)}</span>
              </>
            ) : (
              <span>Choose an available version above.</span>
            )}
          </div>
          <button
            type="button"
            className="primary-button"
            onClick={() => void handleAttach()}
            disabled={
              disabled ||
              attaching ||
              !selectedVersionId ||
              attachedVersionIds.has(selectedVersionId)
            }
          >
            {attaching ? "Attaching..." : "Attach version"}
          </button>
        </div>
      </div>

      {duplicateToast && (
        <div className="investigation-duplicate-toast" role="status" aria-live="polite">
          <span className="investigation-duplicate-toast-icon" aria-hidden="true">!</span>
          <span>{duplicateToast}</span>
        </div>
      )}

      {loading ? (
        <div className="empty-search">Loading attached documents...</div>
      ) : attached.length === 0 ? (
        <div className="empty-search">
          No documents attached yet. Choose a document above to add it to this investigation.
        </div>
      ) : (
        <div className="investigation-attached-documents">
          {attached.map((item) => (
            <article
              className="investigation-attached-document"
              key={item.document_version_id}
            >
              <div className="investigation-attached-document-main">
                <div className="investigation-attached-document-title">
                  <strong>{item.original_filename}</strong>
                  <span className={`document-status status-${item.processing_status}`}>
                    {statusLabel(item.processing_status)}
                  </span>
                </div>
                <p className="detail-value">
                  {item.document_name} · Version {item.version_number} ·{" "}
                  {formatSize(item.size_bytes)}
                </p>
                <span className="investigation-attached-document-date">
                  Attached {formatDate(item.selected_at)}
                </span>
                {item.error_message && (
                  <p className="investigation-documents-error-detail">
                    {item.error_message}
                  </p>
                )}
              </div>

              <button
                type="button"
                className="secondary-button investigation-document-remove"
                onClick={() => void handleRemove(item)}
                disabled={disabled || removingId !== null}
              >
                {removingId === item.document_version_id ? "Removing..." : "Remove"}
              </button>
            </article>
          ))}
        </div>
      )}

      {!loading && documents.length === 0 && (
        <p className="investigation-documents-hint">
          Your document library is empty. Upload documents from the Documents page first.
        </p>
      )}


    </section>
  );
}
