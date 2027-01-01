import type { ReactNode } from "react";

/** Shared V1.4 design-system primitives (dark research terminal). */

export function SectionHeader({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="v14-section-head">
      <h3>{title}</h3>
      {hint && <p className="hint">{hint}</p>}
    </div>
  );
}

export function MetricCard({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="v14-metric-card">
      <span className="v14-metric-label">{label}</span>
      <span className="v14-metric-value">{value}</span>
      {sub && <span className="v14-metric-sub">{sub}</span>}
    </div>
  );
}

export function LoadingState({ message = "Loading measured results…" }: { message?: string }) {
  return <p className="hint v14-state">⏳ {message}</p>;
}

export function EmptyState({ message }: { message: string }) {
  return <p className="hint v14-state">📭 {message}</p>;
}

export function ErrorState({ message }: { message: string }) {
  return (
    <p className="hint v14-state v14-error">
      ⚠ {message}
    </p>
  );
}

export function ChartCard({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="v14-chart-card">
      <h4>{title}</h4>
      {children}
    </section>
  );
}

export function Selector({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string;
  options: string[];
  onChange: (v: string) => void;
}) {
  return (
    <label className="v14-selector">
      {label}
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map((o) => (
          <option key={o} value={o}>{o}</option>
        ))}
      </select>
    </label>
  );
}
