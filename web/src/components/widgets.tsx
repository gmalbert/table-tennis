/** Streamlit-equivalent container widgets: tabs, expander, dataframe, plotly. */

import { ReactNode, useEffect, useRef, useState } from "react";
import Plotly from "plotly.js-dist-min";

import { Table, PlotlyFigure } from "../api";

/* ── Tabs (st.tabs) ─────────────────────────────────────────────────────── */

export function Tabs({ labels, children }: { labels: string[]; children: ReactNode[] }) {
  const [active, setActive] = useState(0);
  return (
    <div className="st-tabs">
      <div className="tab-list" role="tablist">
        {labels.map((label, i) => (
          <button
            key={label}
            type="button"
            role="tab"
            aria-selected={i === active}
            className={`tab-item${i === active ? " selected" : ""}`}
            onClick={() => setActive(i)}
          >
            {label}
          </button>
        ))}
      </div>
      <div className="tab-panel" role="tabpanel">
        {children[active]}
      </div>
    </div>
  );
}

/* ── Expander (st.expander) ─────────────────────────────────────────────── */

export function Expander({
  label,
  defaultOpen = false,
  children,
}: {
  label: ReactNode;
  defaultOpen?: boolean;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <details className="st-expander" open={open}>
      <summary className="expander-summary" onClick={(e) => { e.preventDefault(); setOpen((v) => !v); }}>
        <span className="expander-caret">▶</span>
        <span>{label}</span>
      </summary>
      {open && <div className="expander-body">{children}</div>}
    </details>
  );
}

/* ── DataFrame (st.dataframe) ───────────────────────────────────────────── */

function formatCell(value: string | number | boolean | null): ReactNode {
  if (value === null || value === undefined) return "";
  if (typeof value === "boolean") return value ? "True" : "False";
  if (typeof value === "number") {
    if (Number.isInteger(value)) return value.toLocaleString("en-US");
    const rounded = Math.round(value * 10000) / 10000;
    return rounded.toLocaleString("en-US", { maximumFractionDigits: 4 });
  }
  return value;
}

export function DataTable({
  table,
  progressColumns = [],
}: {
  table: Table | null | undefined;
  /** Column names rendered as Streamlit ProgressColumn-style bars. */
  progressColumns?: string[];
}) {
  if (!table || table.columns.length === 0) {
    return (
      <div className="dtable-wrap">
        <table className="dtable">
          <thead>
            <tr>
              <th style={{ width: "100%" }} />
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>N/A</td>
            </tr>
          </tbody>
        </table>
      </div>
    );
  }
  const progressIdx = new Map<number, number>();
  table.columns.forEach((col, i) => {
    if (progressColumns.includes(col)) progressIdx.set(i, 0);
  });
  // Streamlit right-aligns numeric columns — header *and* cells (glide-data-grid
  // number columns). A column is numeric when every non-null cell is a number
  // and at least one cell is present.
  const numericCols = new Set<number>();
  table.columns.forEach((col, i) => {
    if (progressColumns.includes(col)) return;
    let sawNumber = false;
    for (const row of table.rows) {
      const value = row[i];
      if (value === null || value === undefined) continue;
      if (typeof value !== "number") return;
      sawNumber = true;
    }
    if (sawNumber) numericCols.add(i);
  });
  return (
    <div className="dtable-wrap">
      <table className="dtable">
        <thead>
          <tr>
            {table.columns.map((col, i) => (
              <th key={col} className={numericCols.has(i) ? "num" : undefined}>
                {col}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {table.rows.map((row, r) => (
            <tr key={r}>
              {row.map((cell, c) => {
                if (progressIdx.has(c) && typeof cell === "number") {
                  const pct = Math.min(1, Math.max(0, cell)) * 100;
                  return (
                    <td key={c}>
                      <div className="dtable-progress">
                        <div className="track">
                          <div className="fill" style={{ width: `${pct}%` }} />
                        </div>
                        <span className="pct">{pct.toFixed(1)}%</span>
                      </div>
                    </td>
                  );
                }
                return (
                  <td key={c} className={typeof cell === "number" ? "num" : undefined}>
                    {formatCell(cell)}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/* ── Plotly chart (st.plotly_chart) ─────────────────────────────────────── */

export function PlotlyChart({ figure }: { figure: PlotlyFigure | null | undefined }) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!ref.current || !figure) return;
    const el = ref.current;
    Plotly.react(el, figure.data as never[], figure.layout as never, (figure.config ?? {}) as never);
    const onResize = () => Plotly.Plots.resize(el);
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
    };
  }, [figure]);

  useEffect(() => {
    return () => {
      if (ref.current) Plotly.purge(ref.current);
    };
  }, []);

  if (!figure) return null;
  const height = typeof figure.layout?.height === "number" ? figure.layout.height : 320;
  return <div className="plotly-chart" ref={ref} style={{ height }} />;
}