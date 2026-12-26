import { AlertCircle, Loader2 } from "lucide-react";

export function LoadingState({ message = "Loading..." }) {
  return (
    <div className="flex items-center gap-2.5 py-8 px-5 rw-bento-card rounded-[14px] text-muted">
      <Loader2 size={16} className="animate-spin text-accent-bright" />
      <span>{message}</span>
    </div>
  );
}

export function ErrorBanner({ error, onRetry }) {
  if (!error) return null;
  const text =
    typeof error === "string" ? error : error.message || "Something went wrong.";

  return (
    <div
      role="alert"
      className="flex items-start justify-between gap-3 px-4 py-3 bg-danger-bg border border-danger-border rounded-[12px] text-danger"
    >
      <div className="flex items-start gap-2.5 min-w-0">
        <AlertCircle size={16} className="shrink-0 mt-0.5" />
        <span className="break-words whitespace-pre-wrap text-[13px]">{text}</span>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="shrink-0 px-3 py-1 text-[12px] font-medium rounded-[8px] bg-surface border border-danger-border text-danger hover:bg-danger-bg cursor-pointer transition-colors"
        >
          Try Again
        </button>
      )}
    </div>
  );
}

export function EmptyState({ title, description, action }) {
  return (
    <div className="py-12 px-5 text-center rw-bento-card rounded-[16px]">
      <p className="text-[14px] font-semibold text-ink">{title}</p>
      {description && (
        <p className="mt-1.5 text-[13px] text-muted max-w-md mx-auto">
          {description}
        </p>
      )}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
