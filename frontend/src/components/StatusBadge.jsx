const SEVERITY_STYLES = {
  SEV1: "bg-danger-bg text-danger border-danger-border",
  SEV2: "bg-warning-bg text-warning border-warning-border",
  SEV3: "bg-accent-soft text-accent-glow border-accent-border",
  SEV4: "bg-neutral-bg text-neutral border-border",
  UNKNOWN: "bg-neutral-bg text-neutral border-border",
};

const INCIDENT_STATUS_STYLES = {
  OPEN: "bg-accent-soft text-accent-glow border-accent-border",
  INVESTIGATING: "bg-warning-bg text-warning border-warning-border",
  RESOLVED: "bg-success-bg text-success border-success-border",
  CLOSED: "bg-neutral-bg text-neutral border-border",
};

const WORKFLOW_STATUS_STYLES = {
  READY: "bg-success-bg text-success border-success-border",
  Completed: "bg-success-bg text-success border-success-border",
  COMPLETED: "bg-success-bg text-success border-success-border",
  SCHEDULED: "bg-success-bg text-success border-success-border",
  GENERATED: "bg-success-bg text-success border-success-border",
  Done: "bg-success-bg text-success border-success-border",
  PARTIALLY_READY: "bg-warning-bg text-warning border-warning-border",
  received: "bg-accent-soft text-accent-glow border-accent-border",
  validated: "bg-accent-soft text-accent-glow border-accent-border",
  prepared: "bg-accent-soft text-accent-glow border-accent-border",
  IN_PROGRESS: "bg-accent-soft text-accent-glow border-accent-border",
  PENDING: "bg-neutral-bg text-neutral border-border",
  Running: "bg-accent-soft text-accent-glow border-accent-border",
  RUNNING: "bg-accent-soft text-accent-glow border-accent-border",
  BLOCKED: "bg-danger-bg text-danger border-danger-border",
  failed: "bg-danger-bg text-danger border-danger-border",
  Failed: "bg-danger-bg text-danger border-danger-border",
  FAILED: "bg-danger-bg text-danger border-danger-border",
  Planned: "bg-neutral-bg text-neutral border-border",
  "Not run": "bg-neutral-bg text-neutral border-border",
  "Not yet executed": "bg-neutral-bg text-neutral border-border",
  "Not yet implemented": "bg-neutral-bg text-neutral border-border",
  "Coming Soon": "bg-accent-soft/60 text-accent-glow border-accent-border/70",
  "In Development": "bg-warning-bg text-warning border-warning-border",
};

export function SeverityBadge({ severity }) {
  const key = severity || "UNKNOWN";
  const cls = SEVERITY_STYLES[key] || SEVERITY_STYLES.UNKNOWN;
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-[6px] border text-[11px] font-mono font-medium leading-4 tracking-tight ${cls}`}
    >
      {key}
    </span>
  );
}

export function IncidentStatusBadge({ status }) {
  const key = status || "OPEN";
  const cls = INCIDENT_STATUS_STYLES[key] || INCIDENT_STATUS_STYLES.OPEN;
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-[6px] border text-[11px] font-medium leading-4 ${cls}`}
    >
      {key}
    </span>
  );
}

export function WorkflowStatusBadge({ status }) {
  const key =
    typeof status === "string"
      ? status
      : status && typeof status === "object" && typeof status.status === "string"
        ? status.status
        : "Not run";
  const cls =
    WORKFLOW_STATUS_STYLES[key] ||
    "bg-neutral-bg text-neutral border-border";
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-[6px] border text-[11px] font-medium leading-4 ${cls}`}
    >
      {key}
    </span>
  );
}
