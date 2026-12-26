
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  FileText,
  Loader2,
  Upload,
  X,
} from "lucide-react";
import { listEvidence, uploadEvidence } from "../api/client";
import IdPill from "./IdPill";
import EvidenceDrawer from "./EvidenceDrawer";
import { EmptyState, ErrorBanner, LoadingState } from "./StateFeedback";
import { formatDateTime, formatScore } from "../utils/format";

const PAGE_LIMIT = 200;

const EVIDENCE_TYPE_OPTIONS = [
  { value: "ticket", label: "Jira Tickets" },
  { value: "slack_message", label: "Slack Messages" },
  { value: "application_log", label: "Application Logs" },
  { value: "metric", label: "Metrics" },
  { value: "deployment_log", label: "Deployment Log" },
  { value: "generic", label: "Generic" },
];

function guessEvidenceType(filename = "") {
  const name = filename.toLowerCase();
  if (name.includes("jira") || name.includes("ticket")) return "ticket";
  if (name.includes("slack")) return "slack_message";
  if (name.includes("metric") || name.includes("datadog") || name.includes("prometheus") || name.endsWith(".csv")) {
    return "metric";
  }
  if (
    name.includes("deploy") ||
    name.includes("git") ||
    name.includes("pr") ||
    name.includes("release") ||
    name.includes("commit")
  ) {
    return "deployment_log";
  }
  if (name.includes("log") || name.includes("error") || name.includes("oom") || name.endsWith(".log") || name.endsWith(".jsonl")) {
    return "application_log";
  }
  return "generic";
}

export default function EvidenceTab({ incidentId, onEvidenceUploaded }) {
  const fileInputRef = useRef(null);
  const [items, setItems] = useState([]);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const [dragging, setDragging] = useState(false);
  const [deduplicate, setDeduplicate] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState(null);
  const [uploadResult, setUploadResult] = useState(null);

  const [pendingFiles, setPendingFiles] = useState([]);
  const [selectedFile, setSelectedFile] = useState(null);
  const [selectedItem, setSelectedItem] = useState(null);

  useEffect(() => {
    setPendingFiles([]);
    setSelectedFile(null);
    setSelectedItem(null);
    setOffset(0);
  }, [incidentId]);

  const fetchEvidence = useCallback(
    async (targetOffset) => {
      setLoading(true);
      setError(null);
      try {
        const data = await listEvidence(incidentId, {
          limit: PAGE_LIMIT,
          offset: targetOffset,
        });
        setItems(Array.isArray(data) ? data : []);
      } catch (err) {
        setError(err.message || "Unable to load evidence records");
      } finally {
        setLoading(false);
      }
    },
    [incidentId]
  );

  useEffect(() => {
    fetchEvidence(offset);
  }, [fetchEvidence, offset]);

  const handleStageFiles = (fileList) => {
    const incoming = Array.from(fileList || []);
    if (incoming.length === 0) return;
    setUploadError(null);
    setUploadResult(null);

    setPendingFiles((prev) => {
      const seen = new Set(prev.map((entry) => `${entry.file.name}:${entry.file.size}`));
      const next = [...prev];
      for (const f of incoming) {
        const key = `${f.name}:${f.size}`;
        if (!seen.has(key)) {
          seen.add(key);
          next.push({ file: f, fileType: guessEvidenceType(f.name) });
        }
      }
      return next;
    });

    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  };

  const handlePendingFileTypeChange = (targetFile, nextType) => {
    setPendingFiles((prev) =>
      prev.map((entry) =>
        entry.file.name === targetFile.name && entry.file.size === targetFile.size
          ? { ...entry, fileType: nextType }
          : entry
      )
    );
  };

  const handleRemovePendingFile = (targetFile) => {
    setPendingFiles((prev) =>
      prev.filter(
        (entry) =>
          !(entry.file.name === targetFile.name && entry.file.size === targetFile.size)
      )
    );
  };

  const handleUploadPending = async () => {
    if (pendingFiles.length === 0 || uploading) return;

    setUploading(true);
    setUploadError(null);
    setUploadResult(null);

    try {
      const res = await uploadEvidence(
        incidentId,
        pendingFiles.map((entry) => entry.file),
        {
          deduplicate,
          evidenceTypes: pendingFiles.map((entry) => entry.fileType),
        }
      );
      const added = res.inserted_count ?? 0;
      const skipped = res.skipped_count ?? 0;
      setUploadResult(
        `${added} added, ${skipped} ${
          skipped === 1 ? "duplicate" : "duplicates"
        } skipped`
      );
      setPendingFiles([]);
      setOffset(0);
      await fetchEvidence(0);
      if (onEvidenceUploaded) {
        onEvidenceUploaded();
      }
    } catch (err) {
      setUploadError(err.message || "Unable to upload evidence files");
    } finally {
      setUploading(false);
    }
  };

  const handleDrop = (e) => {
    e.preventDefault();
    setDragging(false);
    if (uploading) return;
    handleStageFiles(e.dataTransfer.files);
  };

  const hasPrev = offset > 0;
  const hasNext = items.length === PAGE_LIMIT;

  const groupedFiles = useMemo(() => {
    const map = new Map();
    for (const item of items) {
      const fileName = item.source_name || item.source_type || "Unknown Source";
      if (!map.has(fileName)) {
        map.set(fileName, {
          fileName,
          evidenceTypes: new Set(),
          records: [],
          latestIngestedAt: item.ingested_at || item.event_time || null,
        });
      }
      const group = map.get(fileName);
      if (item.evidence_type) {
        group.evidenceTypes.add(item.evidence_type);
      }
      group.records.push(item);
      const ts = item.ingested_at || item.event_time;
      if (ts && (!group.latestIngestedAt || ts > group.latestIngestedAt)) {
        group.latestIngestedAt = ts;
      }
    }
    return Array.from(map.values()).map((g) => ({
      ...g,
      evidenceTypes: Array.from(g.evidenceTypes),
    }));
  }, [items]);

  const activeFileGroup = useMemo(() => {
    if (!selectedFile) return null;
    return groupedFiles.find((g) => g.fileName === selectedFile) || null;
  }, [groupedFiles, selectedFile]);

  return (
    <div className="space-y-4">
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
        className={`bg-surface border border-dashed rounded-[8px] p-4 ${
          dragging ? "border-accent bg-surface-muted" : "border-border-strong"
        }`}
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <button
              type="button"
              disabled={uploading || pendingFiles.length === 0}
              onClick={handleUploadPending}
              title={
                pendingFiles.length > 0
                  ? `Upload ${pendingFiles.length} selected file(s)`
                  : "Select files first to upload"
              }
              className={`p-2 rounded-[4px] border transition-colors ${
                pendingFiles.length > 0 && !uploading
                  ? "bg-accent border-accent text-accent-contrast hover:bg-accent-hover cursor-pointer"
                  : "bg-bg border-border text-accent opacity-70 cursor-default"
              }`}
            >
              {uploading ? (
                <Loader2 size={16} className="animate-spin" />
              ) : (
                <Upload size={16} />
              )}
            </button>
            <div>
              <div className="text-[13px] font-medium text-ink">
                {uploading
                  ? "Uploading evidence files..."
                  : pendingFiles.length > 0
                    ? `${pendingFiles.length} ${
                        pendingFiles.length === 1 ? "file" : "files"
                      } ready to upload`
                    : "Drop files here or select files to upload"}
              </div>
              <div className="text-[12px] text-muted">
                Supported formats: .json, .jsonl, .csv, .log, and .txt
              </div>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <label className="inline-flex items-center gap-1.5 text-[12px] text-muted cursor-pointer">
              <input
                type="checkbox"
                checked={deduplicate}
                onChange={(e) => setDeduplicate(e.target.checked)}
                className="rounded border-border-strong accent-accent"
              />
              <span>Skip duplicate files</span>
            </label>

            <input
              ref={fileInputRef}
              type="file"
              multiple
              accept=".json,.jsonl,.csv,.txt,.log"
              onChange={(e) => handleStageFiles(e.target.files)}
              className="hidden"
            />
            <button
              type="button"
              disabled={uploading}
              onClick={() => fileInputRef.current?.click()}
              className="px-3 py-1.5 text-[13px] font-medium text-ink bg-surface border border-border-strong hover:bg-neutral-bg rounded-[5px] disabled:opacity-60 disabled:cursor-not-allowed cursor-pointer"
            >
              Select Files
            </button>
          </div>
        </div>

        {pendingFiles.length > 0 && (
          <div className="mt-3 pt-3 border-t border-border space-y-3">
            <div className="space-y-2">
              {pendingFiles.map(({ file, fileType }) => (
                <div
                  key={`${file.name}:${file.size}`}
                  className="flex flex-wrap items-center justify-between gap-2 px-2.5 py-1.5 rounded-[5px] bg-bg border border-border"
                >
                  <span className="inline-flex items-center gap-1.5 text-[12px] font-mono text-ink min-w-0 truncate">
                    <FileText size={13} className="text-accent shrink-0" />
                    <span className="truncate">{file.name}</span>
                  </span>

                  <div className="flex items-center gap-2 shrink-0">
                    <select
                      aria-label={`File type for ${file.name}`}
                      disabled={uploading}
                      value={fileType}
                      onChange={(e) =>
                        handlePendingFileTypeChange(file, e.target.value)
                      }
                      className="px-2 py-1 text-[12px] text-ink bg-surface border border-border-strong rounded-[4px] focus:outline-none focus:border-accent disabled:opacity-60 cursor-pointer"
                    >
                      {EVIDENCE_TYPE_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>

                    <button
                      type="button"
                      disabled={uploading}
                      onClick={() => handleRemovePendingFile(file)}
                      aria-label={`Remove ${file.name}`}
                      className="p-0.5 text-muted hover:text-danger cursor-pointer"
                    >
                      <X size={13} />
                    </button>
                  </div>
                </div>
              ))}
            </div>

            <div className="flex items-center justify-end gap-2">
              <button
                type="button"
                disabled={uploading}
                onClick={() => setPendingFiles([])}
                className="px-2.5 py-1.5 text-[12px] font-medium text-muted hover:text-ink cursor-pointer"
              >
                Clear
              </button>
              <button
                type="button"
                disabled={uploading}
                onClick={handleUploadPending}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-[13px] font-medium text-accent-contrast bg-accent hover:bg-accent-hover rounded-[5px] disabled:opacity-60 disabled:cursor-not-allowed cursor-pointer"
              >
                {uploading ? (
                  <Loader2 size={14} className="animate-spin" />
                ) : (
                  <Upload size={14} />
                )}
                <span>Upload Files ({pendingFiles.length})</span>
              </button>
            </div>
          </div>
        )}

        {uploadResult && (
          <div className="mt-3 pt-2.5 border-t border-border text-[12px] font-medium text-success">
            {uploadResult}
          </div>
        )}
      </div>

      {uploadError && <ErrorBanner error={uploadError} />}
      {error && (
        <ErrorBanner error={error} onRetry={() => fetchEvidence(offset)} />
      )}

      {loading ? (
        <LoadingState message="Loading evidence records..." />
      ) : items.length === 0 && !error ? (
        <EmptyState
          title="No Evidence Added"
          description="Upload log or telemetry files above to attach supporting evidence to this incident."
        />
      ) : !activeFileGroup ? (
        <div className="bg-surface border border-border rounded-[8px] overflow-hidden">
          <div className="px-3 py-2 border-b border-border bg-surface-muted flex items-center justify-between text-[12px] font-medium text-muted">
            <span>Uploaded Evidence Files ({groupedFiles.length})</span>
            <span>Click a file to view normalized records</span>
          </div>
          <div className="divide-y divide-border">
            {groupedFiles.map((fileGroup) => (
              <button
                key={fileGroup.fileName}
                type="button"
                onClick={() => setSelectedFile(fileGroup.fileName)}
                className="w-full text-left px-4 py-3 hover:bg-bg flex items-center justify-between gap-4 cursor-pointer transition-colors"
              >
                <div className="flex items-center gap-3 min-w-0">
                  <div className="p-2 rounded-[4px] bg-bg border border-border text-accent shrink-0">
                    <FileText size={16} />
                  </div>
                  <div className="min-w-0">
                    <div className="text-[13px] font-medium text-ink truncate">
                      {fileGroup.fileName}
                    </div>
                    <div className="text-[12px] text-muted font-mono truncate">
                      {fileGroup.evidenceTypes.join(", ") || "generic"}
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-4 shrink-0 text-[12px]">
                  <span className="px-2 py-0.5 rounded-[4px] bg-surface-muted border border-border font-mono text-ink">
                    {fileGroup.records.length}{" "}
                    {fileGroup.records.length === 1 ? "record" : "records"}
                  </span>
                  <span className="text-muted font-mono hidden sm:inline">
                    {formatDateTime(fileGroup.latestIngestedAt)}
                  </span>
                  <ChevronRight size={16} className="text-muted" />
                </div>
              </button>
            ))}
          </div>

          {(hasPrev || hasNext) && (
            <div className="flex items-center justify-between px-3 py-2 border-t border-border bg-surface-muted text-[12px] text-muted">
              <span>
                Showing {items.length} items{offset > 0 ? ` (offset ${offset})` : ""}
              </span>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  disabled={!hasPrev}
                  onClick={() => setOffset((prev) => Math.max(0, prev - PAGE_LIMIT))}
                  className="inline-flex items-center gap-1 px-2 py-1 rounded-[4px] bg-surface border border-border text-ink disabled:opacity-40 disabled:cursor-not-allowed hover:bg-neutral-bg cursor-pointer"
                >
                  <ChevronLeft size={16} />
                  <span>Previous</span>
                </button>
                <button
                  type="button"
                  disabled={!hasNext}
                  onClick={() => setOffset((prev) => prev + PAGE_LIMIT)}
                  className="inline-flex items-center gap-1 px-2 py-1 rounded-[4px] bg-surface border border-border text-ink disabled:opacity-40 disabled:cursor-not-allowed hover:bg-neutral-bg cursor-pointer"
                >
                  <span>Next</span>
                  <ChevronRight size={16} />
                </button>
              </div>
            </div>
          )}
        </div>
      ) : (
        <div className="bg-surface border border-border rounded-[8px] overflow-hidden">
          <div className="px-3 py-2.5 border-b border-border bg-surface-muted flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2.5 min-w-0">
              <button
                type="button"
                onClick={() => setSelectedFile(null)}
                className="inline-flex items-center gap-1 px-2 py-1 text-[12px] font-medium rounded-[4px] bg-surface border border-border text-ink hover:bg-neutral-bg cursor-pointer"
              >
                <ArrowLeft size={14} />
                <span>Back to Files</span>
              </button>
              <span className="text-[13px] font-medium text-ink truncate">
                {activeFileGroup.fileName}
              </span>
            </div>
            <span className="text-[12px] font-mono text-muted">
              {activeFileGroup.records.length}{" "}
              {activeFileGroup.records.length === 1 ? "record" : "records"}
            </span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left">
              <thead>
                <tr className="border-b border-border bg-surface-muted text-[12px] font-medium text-muted">
                  <th className="py-2 px-3 w-36">Evidence Type</th>
                  <th className="py-2 px-3 w-40">Source</th>
                  <th className="py-2 px-3 w-36">Source Record ID</th>
                  <th className="py-2 px-3 w-40">Event Time</th>
                  <th className="py-2 px-3">Evidence Excerpt</th>
                  <th className="py-2 px-3 w-24 text-right">Reliability Score</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-[13px]">
                {activeFileGroup.records.map((item) => (
                  <tr
                    key={item.evidence_id}
                    onClick={() => setSelectedItem(item)}
                    className="hover:bg-bg cursor-pointer"
                  >
                    <td className="py-2 px-3 font-mono text-[12px] text-ink whitespace-nowrap">
                      {item.evidence_type}
                    </td>
                    <td className="py-2 px-3 text-muted truncate max-w-[160px]">
                      {item.source_name || item.source_type || "—"}
                    </td>
                    <td className="py-2 px-3">
                      {item.source_record_id ? (
                        <IdPill id={item.source_record_id} short={false} />
                      ) : (
                        <span className="text-muted">—</span>
                      )}
                    </td>
                    <td className="py-2 px-3 font-mono text-[12px] text-muted whitespace-nowrap">
                      {formatDateTime(item.event_time)}
                    </td>
                    <td className="py-2 px-3 text-muted max-w-md truncate">
                      {item.excerpt || "—"}
                    </td>
                    <td className="py-2 px-3 font-mono text-[12px] text-ink text-right">
                      {formatScore(item.reliability_score)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <EvidenceDrawer
        item={selectedItem}
        onClose={() => setSelectedItem(null)}
      />
    </div>
  );
}
