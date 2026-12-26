import { useEffect } from "react";
import { X } from "lucide-react";
import IdPill from "./IdPill";
import JsonViewer from "./JsonViewer";
import { formatDateTime, formatScore } from "../utils/format";

export default function EvidenceDrawer({ item, onClose }) {
  useEffect(() => {
    if (!item) return;
    const handleKeyDown = (e) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [item, onClose]);

  if (!item) return null;

  const metaRows = [
    ["Evidence ID", <IdPill id={item.evidence_id} short={false} />],
    ["Evidence Type", <span className="font-mono text-[12px]">{item.evidence_type}</span>],
    ["Source Type", item.source_type || "—"],
    ["Source Name", item.source_name || "—"],
    [
      "Source Record ID",
      item.source_record_id ? (
        <IdPill id={item.source_record_id} short={false} />
      ) : (
        "—"
      ),
    ],
    [
      "Event Time",
      <span className="font-mono text-[12px]">
        {formatDateTime(item.event_time)}
      </span>,
    ],
    [
      "Ingested At",
      <span className="font-mono text-[12px]">
        {formatDateTime(item.ingested_at)}
      </span>,
    ],
    [
      "Reliability Score",
      <span className="font-mono text-[12px] text-accent font-medium">
        {formatScore(item.reliability_score)}
      </span>,
    ],
    [
      "Original Reference",
      <span className="font-mono text-[12px] break-all">
        {item.original_ref || "—"}
      </span>,
    ],
    [
      "Content Hash",
      item.content_hash ? <IdPill id={item.content_hash} /> : "—",
    ],
  ];

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div
        className="fixed inset-0 backdrop-blur-xs"
        style={{ backgroundColor: "var(--rw-scrim)" }}
        onClick={onClose}
        aria-hidden="true"
      />
      <aside
        role="dialog"
        aria-label="Evidence details"
        className="relative z-10 w-full max-w-xl bg-bg border-l border-border h-full flex flex-col shadow-2xl"
      >
        <div className="flex items-center justify-between px-5 py-4 border-b border-border bg-surface">
          <div className="flex items-center gap-2.5 min-w-0">
            <h2 className="text-[15px] font-semibold text-ink truncate">
              Evidence Details
            </h2>
            <IdPill id={item.evidence_id} />
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close details"
            className="p-1.5 rounded-[8px] text-muted hover:text-ink hover:bg-surface-2 cursor-pointer transition-colors"
          >
            <X size={16} />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          <div className="rw-card rounded-[12px] overflow-hidden">
            <table className="w-full border-collapse text-[13px]">
              <tbody className="divide-y divide-border">
                {metaRows.map(([label, value]) => (
                  <tr key={label}>
                    <th className="w-36 py-2 px-3.5 text-left text-[12px] font-medium text-muted bg-surface-muted align-top">
                      {label}
                    </th>
                    <td className="py-2 px-3.5 text-ink">{value}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {item.excerpt && (
            <div className="space-y-1.5">
              <div className="text-[12px] font-semibold text-muted">
                Evidence Excerpt
              </div>
              <div className="p-3.5 bg-surface border border-border rounded-[10px] font-mono text-[12px] text-ink whitespace-pre-wrap break-words">
                {item.excerpt}
              </div>
            </div>
          )}

          <div className="space-y-1.5">
            <div className="text-[12px] font-semibold text-muted">Raw Payload</div>
            <JsonViewer data={item.payload ?? {}} label="payload" />
          </div>
        </div>
      </aside>
    </div>
  );
}
