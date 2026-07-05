import { cn } from "@/lib/utils";

interface ConfidenceBarProps {
  value: number | null | undefined;
  className?: string;
}

export function ConfidenceBar({ value, className }: ConfidenceBarProps) {
  if (value == null) return <span className="text-sm text-muted-foreground">—</span>;

  const pct = Math.round(value * 100);
  const color =
    pct >= 90 ? "bg-green-500" : pct >= 70 ? "bg-yellow-500" : "bg-red-500";

  return (
    <div className={cn("flex items-center gap-2", className)}>
      <div className="h-2 w-24 overflow-hidden rounded-full bg-muted">
        <div
          className={cn("h-full rounded-full transition-all", color)}
          style={{ width: `${pct}%` }}
          role="progressbar"
          aria-valuenow={pct}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-label={`Confidence: ${pct}%`}
        />
      </div>
      <span className="text-sm tabular-nums">{pct}%</span>
    </div>
  );
}
