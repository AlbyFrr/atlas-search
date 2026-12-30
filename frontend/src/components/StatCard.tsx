import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

interface StatCardProps {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  icon?: LucideIcon;
  tone?: "accent" | "signal" | "default";
}

const TONES = {
  accent: "text-accent-300 bg-accent-400/10 border-accent-400/20",
  signal: "text-signal-300 bg-signal-400/10 border-signal-400/20",
  default: "text-mist-300 bg-white/5 border-white/10",
};

export default function StatCard({ label, value, hint, icon: Icon, tone = "default" }: StatCardProps) {
  return (
    <div className="surface p-4 sm:p-5">
      <div className="flex items-start justify-between gap-3">
        <p className="text-xs font-medium tracking-wider text-mist-400 uppercase">{label}</p>
        {Icon && (
          <span className={`grid h-8 w-8 shrink-0 place-items-center rounded-lg border ${TONES[tone]}`}>
            <Icon className="h-4 w-4" aria-hidden="true" />
          </span>
        )}
      </div>
      <p className="mt-2 font-mono text-2xl font-semibold tracking-tight text-mist-50 sm:text-[28px]">
        {value}
      </p>
      {hint && <p className="mt-1.5 text-xs leading-relaxed text-mist-500">{hint}</p>}
    </div>
  );
}
