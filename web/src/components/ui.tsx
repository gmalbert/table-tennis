/** Small Streamlit-equivalent UI primitives. */

import { ReactNode } from "react";

/* ── Typography ─────────────────────────────────────────────────────────── */

export function Title({ children }: { children: ReactNode }) {
  return <h1 className="st-title">{children}</h1>;
}

export function Subheader({ children }: { children: ReactNode }) {
  return <h3 className="st-subheader">{children}</h3>;
}

export function Caption({ children }: { children: ReactNode }) {
  return <p className="caption">{children}</p>;
}

export function Divider() {
  return <hr className="st-divider" />;
}

/** Stack of Streamlit vertical blocks with consistent spacing. */
export function VBox({ children }: { children: ReactNode }) {
  return <div>{children}</div>;
}

/** Column row, e.g. <Cols ratios={[3, 2]}>. */
export function Cols({ ratios, children }: { ratios: number[]; children: ReactNode[] }) {
  return (
    <div className="cols" style={{ gridTemplateColumns: ratios.map((r) => `${r}fr`).join(" ") }}>
      {children.map((child, i) => (
        <div key={i}>{child}</div>
      ))}
    </div>
  );
}

/** Equal-width column row. */
export function ColsEqual({ count, children }: { count: number; children: ReactNode[] }) {
  return (
    <div className="cols" style={{ gridTemplateColumns: `repeat(${count}, minmax(0, 1fr))` }}>
      {children.map((child, i) => (
        <div key={i}>{child}</div>
      ))}
    </div>
  );
}

/* ── Alerts ─────────────────────────────────────────────────────────────── */

export type AlertKind = "success" | "info" | "warning" | "error";

/** Renders text with `inline code`, **bold**, and ``` fenced blocks. */
export function renderRich(text: string): ReactNode {
  const parts = text.split(/```/);
  return parts.map((part, i) =>
    i % 2 === 1 ? (
      <pre key={i}>{part.replace(/^\n|\n$/g, "")}</pre>
    ) : (
      <span key={i}>
        {part.split("\n").map((line, j) => (
          <span key={j}>
            {j > 0 && <br />}
            {inlineFormat(line)}
          </span>
        ))}
      </span>
    ),
  );
}

function inlineFormat(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  const regex = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0;
  let match: RegExpExecArray | null;
  let key = 0;
  while ((match = regex.exec(text)) !== null) {
    if (match.index > last) out.push(text.slice(last, match.index));
    const token = match[0];
    if (token.startsWith("**")) {
      out.push(<strong key={key++}>{token.slice(2, -2)}</strong>);
    } else {
      out.push(
        <code className="inline" key={key++}>
          {token.slice(1, -1)}
        </code>,
      );
    }
    last = match.index + token.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export function Alert({ kind, children }: { kind: AlertKind; children: ReactNode }) {
  return (
    <div className={`st-alert st-alert-${kind}`} role="alert">
      <div>{typeof children === "string" ? renderRich(children) : children}</div>
    </div>
  );
}

/* ── Metrics ────────────────────────────────────────────────────────────── */

export function Metric({
  label,
  value,
  delta,
  deltaTone,
}: {
  label: string;
  value: string | number;
  delta?: string;
  deltaTone?: "positive" | "negative" | "neutral";
}) {
  return (
    <div className="metric">
      <div className="metric-label">{label}</div>
      <div className="metric-value">{value}</div>
      {delta !== undefined && <div className={`metric-delta ${deltaTone ?? "neutral"}`}>{delta}</div>}
    </div>
  );
}

/* ── Progress ───────────────────────────────────────────────────────────── */

export function ProgressBar({ value, text }: { value: number; text?: string }) {
  return (
    <div className="st-progress">
      {text !== undefined && <div className="progress-text">{text}</div>}
      <div className="progress-track">
        <div className="progress-fill" style={{ width: `${Math.min(1, Math.max(0, value)) * 100}%` }} />
      </div>
    </div>
  );
}

/* ── Spinner ────────────────────────────────────────────────────────────── */

export function Spinner({ text }: { text?: string }) {
  return (
    <div className="st-spinner">
      <div className="spinner-ring" />
      {text && <span>{text}</span>}
    </div>
  );
}

/* ── st.json ────────────────────────────────────────────────────────────── */

function jsonNode(value: unknown, indent: string): ReactNode {
  if (value === null) return <span className="jb">null</span>;
  if (typeof value === "boolean") return <span className="jb">{String(value)}</span>;
  if (typeof value === "number") return <span className="jn">{String(value)}</span>;
  if (typeof value === "string") return <span className="js">"{value}"</span>;
  if (Array.isArray(value)) {
    if (value.length === 0) return "[]";
    return (
      <>
        {"[}\n"}
        {value.map((item, i) => (
          <span key={i}>
            {indent}  {jsonNode(item, indent + "  ")}
            {i < value.length - 1 ? ",\n" : "\n"}
          </span>
        ))}
        {indent}]
      </>
    );
  }
  const entries = Object.entries(value as Record<string, unknown>);
  if (entries.length === 0) return "{}";
  return (
    <>
      {"{\n"}
      {entries.map(([key, item], i) => (
        <span key={key}>
          {indent}  <span className="jk">"{key}"</span>: {jsonNode(item, indent + "  ")}
          {i < entries.length - 1 ? ",\n" : "\n"}
        </span>
      ))}
      {indent}
      {"}"}
    </>
  );
}

export function JsonView({ data }: { data: unknown }) {
  return <pre className="json-view">{jsonNode(data, "")}</pre>;
}

/* ── st.image / st.markdown helpers ─────────────────────────────────────── */

export function LogoImage({ width = 160 }: { width?: number }) {
  return (
    <div className="vblock">
      <img src="/logo.png" alt="Pong Odds logo" style={{ width, display: "block" }} />
    </div>
  );
}