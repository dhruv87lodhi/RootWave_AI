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
      const seen = new Set(prev.map((f) => `${f.name}:${f.size}`));
      const next = [...prev];
      for (const f of incoming) {
        const key = `${f.name}:${f.size}`;
        if (!seen.has(key)) {
          seen.add(key);
          next.push(f);
        }
      }
      return next;
    });

    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  };

  const handleRemovePendingFile = (targetFile) => {
    setPendingFiles((prev) =>
      prev.filter(
        (f) => !(f.name === targetFile.name && f.size === targetFile.size)
      )
    );
  };

  const handleUploadPending = async () => {
    if (pendingFiles.length === 0 || uploading) return;

    setUploading(true);
    setUploadError(null);
    setUploadResult(null);

    try {
      const res = await uploadEvidence(incidentId, pendingFiles, { deduplicate });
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
    <div className="space-y-5">
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
        className={`rw-card border-dashed rounded-[14px] p-5 transition-colors ${
          dragging ? "border-accent bg-accent-soft/50" : "border-border-strong"
        }`}
      >
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3.5">
            <button
              type="button"
              disabled={uploading || pendingFiles.length === 0}
              onClick={handleUploadPending}
              title={
                pendingFiles.length > 0
                  ? `Upload ${pendingFiles.length} selected file(s)`
                  : "Select files first to upload"
              }
              className={`p-2.5 rounded-[9px] border transition-colors ${
                pendingFiles.length > 0 && !uploading
                  ? "bg-accent border-accent text-white hover:bg-accent-hover cursor-pointer"
                  : "bg-surface-muted border-border text-accent opacity-75 cursor-default"
              }`}
            >
              {uploading ? (
                <Loader2 size={16} className="animate-spin" />
              ) : (
                <Upload size={16} />
              )}
            </button>
            <div>
              <div className="text-[13.5px] font-semibold text-ink">
                {uploading
                  ? "Uploading evidence files..."
                  : pendingFiles.length > 0
                    ? `${pendingFiles.length} ${
                        pendingFiles.length === 1 ? "file" : "files"
                      } ready to upload`
                    : "Drop evidence files here or select files to upload"}
              </div>
              <div className="text-[12px] text-muted">
                Supported formats: .json, .jsonl, .csv, .log, and .txt
              </div>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <label className="inline-flex items-center gap-2 text-[12.5px] text-text cursor-pointer">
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
              className="px-3.5 py-2 text-[13px] font-medium text-ink bg-surface border border-border-strong hover:border-accent rounded-[9px] disabled:opacity-60 disabled:cursor-not-allowed cursor-pointer transition-colors"
            >
              Select Files
            </button>
          </div>
        </div>

        {pendingFiles.length > 0 && (
          <div className="mt-4 pt-4 border-t border-border flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              {pendingFiles.map((file) => (
                <span
                  key={`${file.name}:${file.size}`}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[8px] bg-surface-muted border border-border text-[12px] font-mono text-ink"
                >
                  <span>{file.name}</span>
                  <button
                    type="button"
                    disabled={uploading}
                    onClick={() => handleRemovePendingFile(file)}
                    aria-label={`Remove ${file.name}`}
                    className="text-muted hover:text-danger cursor-pointer"
                  >
                    <X size={13} />
                  </button>
                </span>
              ))}
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={uploading}
                onClick={() => setPendingFiles([])}
                className="px-3 py-1.5 text-[12.5px] font-medium text-muted hover:text-ink cursor-pointer"
              >
                Clear
              </button>
              <button
                type="button"
                disabled={uploading}
                onClick={handleUploadPending}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 text-[13px] font-semibold text-white bg-accent hover:bg-accent-hover rounded-[9px] disabled:opacity-60 disabled:cursor-not-allowed cursor-pointer"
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
          <div className="mt-3 pt-3 border-t border-border text-[12.5px] font-medium text-success">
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
          description="Upload log, metric, Jira, or Slack files above to attach supporting evidence to this incident."
        />
      ) : !activeFileGroup ? (
        <div className="rw-card rounded-[14px] overflow-hidden">
          <div className="px-4 py-3 border-b border-border bg-surface-muted flex items-center justify-between text-[12px]">
            <span className="text-ink font-semibold">
              Uploaded Evidence Sources ({groupedFiles.length})
            </span>
            <span className="text-muted">
              Click a file to inspect individual evidence records & IDs
            </span>
          </div>
          <div className="divide-y divide-border">
            {groupedFiles.map((fileGroup) => (
              <button
                key={fileGroup.fileName}
                type="button"
                onClick={() => setSelectedFile(fileGroup.fileName)}
                className="w-full text-left px-4 py-3.5 hover:bg-accent-soft/45 flex items-center justify-between gap-4 cursor-pointer transition-colors"
              >
                <div className="flex items-center gap-3 min-w-0">
                  <div className="p-2 rounded-[9px] bg-accent-soft border border-accent-border text-accent shrink-0">
                    <FileText size={16} />
                  </div>
                  <div className="min-w-0">
                    <div className="text-[13.5px] font-semibold text-ink truncate">
                      {fileGroup.fileName}
                    </div>
                    <div className="text-[12px] text-muted font-mono truncate">
                      {fileGroup.evidenceTypes.join(", ") || "generic"}
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-4 shrink-0 text-[12px]">
                  <span className="px-2.5 py-0.5 rounded-[6px] bg-surface-2 border border-border font-mono text-ink">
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
            <div className="flex items-center justify-between px-4 py-2.5 border-t border-border bg-surface-muted text-[12px] text-muted">
              <span>
                Showing {items.length} items{offset > 0 ? ` (offset ${offset})` : ""}
              </span>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  disabled={!hasPrev}
                  onClick={() => setOffset((prev) => Math.max(0, prev - PAGE_LIMIT))}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-[8px] bg-surface border border-border text-ink disabled:opacity-40 disabled:cursor-not-allowed hover:border-border-strong cursor-pointer"
                >
                  <ChevronLeft size={15} />
                  <span>Previous</span>
                </button>
                <button
                  type="button"
                  disabled={!hasNext}
                  onClick={() => setOffset((prev) => prev + PAGE_LIMIT)}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-[8px] bg-surface border border-border text-ink disabled:opacity-40 disabled:cursor-not-allowed hover:border-border-strong cursor-pointer"
                >
                  <span>Next</span>
                  <ChevronRight size={15} />
                </button>
              </div>
            </div>
          )}
        </div>
      ) : (
        <div className="rw-card rounded-[14px] overflow-hidden">
          <div className="px-4 py-3 border-b border-border bg-surface-muted flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-3 min-w-0">
              <button
                type="button"
                onClick={() => setSelectedFile(null)}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 text-[12px] font-medium rounded-[8px] bg-surface border border-border text-ink hover:border-border-strong cursor-pointer transition-colors"
              >
                <ArrowLeft size={14} />
                <span>Back to Sources</span>
              </button>
              <span className="text-[13.5px] font-semibold text-ink truncate">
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
                <tr className="border-b border-border bg-surface-muted text-[11.5px] font-semibold uppercase tracking-wider text-muted">
                  <th className="py-2.5 px-4 w-28">Evidence ID</th>
                  <th className="py-2.5 px-4 w-36">Type</th>
                  <th className="py-2.5 px-4 w-36">Source Ref</th>
                  <th className="py-2.5 px-4 w-40">Event Time</th>
                  <th className="py-2.5 px-4">Excerpt</th>
                  <th className="py-2.5 px-4 w-24 text-right">Reliability</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-[13px]">
                {activeFileGroup.records.map((item) => (
                  <tr
                    key={item.evidence_id}
                    onClick={() => setSelectedItem(item)}
                    className="hover:bg-accent-soft/45 cursor-pointer transition-colors"
                  >
                    <td className="py-2.5 px-4">
                      <IdPill id={item.evidence_id} />
                    </td>
                    <td className="py-2.5 px-4 font-mono text-[12px] text-ink whitespace-nowrap">
                      {item.evidence_type}
                    </td>
                    <td className="py-2.5 px-4">
                      {item.source_record_id ? (
                        <IdPill id={item.source_record_id} short={false} />
                      ) : item.original_ref ? (
                        <IdPill id={item.original_ref} />
                      ) : (
                        <span className="text-muted">—</span>
                      )}
                    </td>
                    <td className="py-2.5 px-4 font-mono text-[12px] text-muted whitespace-nowrap">
                      {formatDateTime(item.event_time)}
                    </td>
                    <td className="py-2.5 px-4 text-text max-w-md truncate">
                      {item.excerpt || "—"}
                    </td>
                    <td className="py-2.5 px-4 font-mono text-[12px] text-accent font-medium text-right">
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
