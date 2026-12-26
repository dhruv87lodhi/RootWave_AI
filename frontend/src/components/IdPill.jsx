export default function IdPill({ id, short = true }) {
  if (!id) {
    return <span className="text-muted">—</span>;
  }
  const full = String(id);
  const label = short && full.length > 8 ? full.slice(0, 8) : full;

  return (
    <span
      title={full}
      className="inline-block font-mono text-[11px] leading-4 px-2 py-0.5 rounded-[6px] bg-surface-2 text-text border border-border align-middle"
    >
      {label}
    </span>
  );
}
