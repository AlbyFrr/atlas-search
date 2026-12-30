const STYLES: Record<string, string> = {
  completed: "border-signal-400/25 bg-signal-400/10 text-signal-300",
  indexed: "border-signal-400/25 bg-signal-400/10 text-signal-300",
  running: "border-accent-400/25 bg-accent-400/10 text-accent-200",
  queued: "border-accent-400/25 bg-accent-400/10 text-accent-200",
  failed: "border-danger-400/30 bg-danger-500/10 text-danger-300",
  stopped: "border-white/10 bg-white/5 text-mist-300",
  duplicate: "border-white/10 bg-white/5 text-mist-300",
  unchanged: "border-white/10 bg-white/5 text-mist-300",
};

export default function StatusBadge({ status }: { status: string }) {
  const style = STYLES[status] ?? "border-white/10 bg-white/5 text-mist-300";
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium tracking-wide uppercase ${style}`}
    >
      <span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden="true" />
      {status}
    </span>
  );
}
