/** Backtesting — displays the precomputed report from scripts/tt_backtest.py
 *  (run nightly/weekly by GitHub Actions). The replay never runs in the app. */

import { useEffect, useState } from "react";

import { getJson, Table } from "../api";
import { Alert, Caption, Cols, Divider, Metric, Subheader, Title, JsonView } from "../components/ui";
import { DataTable, PlotlyChart, Tabs } from "../components/widgets";

interface BacktestPayload {
  pending?: boolean;
  message?: string;
  generated_at?: string;
  window_days?: number;
  summary?: {
    matches: number;
    accuracy: number;
    brier: number;
    log_loss: number;
    coverage: number;
    method: string;
    evaluation_start: string;
    ece: number;
    quarantined_rows_excluded: number;
  };
  accuracy_chart?: any;
  brier_chart?: any;
  bucket_table?: Table;
  report?: {
    by_tournament_tier: Table;
    by_source: Table;
    by_top_tournament: Table;
    robustness_excluding_tier4: Record<string, unknown>;
    candidate_comparison: Table;
  } | null;
}

function formatGeneratedAt(iso: string): string {
  if (!iso) return "";
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed.toLocaleString("en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export default function Backtesting() {
  const [payload, setPayload] = useState<BacktestPayload | null>(null);

  useEffect(() => {
    getJson<BacktestPayload>("/api/backtesting")
      .then(setPayload)
      .catch(() => {});
  }, []);

  const s = payload?.summary;

  const reportTabs = payload?.report ? (
    <>
      <Divider />
      <Tabs
        labels={["Tournament tiers", "Sources", "Top tournaments", "Model candidates"]}
      >
        <div>
          <DataTable table={payload.report.by_tournament_tier} />
          <Caption>Tier 1 major rows may be absent in the selected source/time block; absence is reported, not imputed.</Caption>
        </div>
        <DataTable table={payload.report.by_source} />
        <div>
          <DataTable table={payload.report.by_top_tournament} />
          {Object.keys(payload.report.robustness_excluding_tier4 ?? {}).length > 0 && (
            <JsonView data={{ "Robustness after excluding Tier 4": payload.report.robustness_excluding_tier4 }} />
          )}
        </div>
        <div>
          <DataTable table={payload.report.candidate_comparison} />
          <Caption>
            Candidate selection uses a chronological outer holdout, participant-pair grouped inner folds, and a
            separate deterministic tournament holdout.
          </Caption>
        </div>
      </Tabs>
    </>
  ) : null;

  return (
    <div>
      <Title>📈 Backtesting</Title>
      <Caption>Leakage-safe event-time replay: every forecast is emitted before that match updates ratings or form</Caption>

      {payload?.pending && (
        <Alert kind="info">{payload.message ?? "No backtest report has been published yet."}</Alert>
      )}

      {payload && !payload.pending && s && (
        <>
          <Caption>
            Precomputed backtest window: {payload.window_days ?? 180} days
            {payload.generated_at ? ` · results generated ${formatGeneratedAt(payload.generated_at)} by the scheduled GitHub job` : ""}
          </Caption>
          <ColsEqualCount5>
            <Metric label="Matches" value={s.matches.toLocaleString("en-US")} />
            <Metric label="Accuracy" value={`${(s.accuracy * 100).toFixed(1)}%`} />
            <Metric label="Brier" value={s.brier.toFixed(4)} />
            <Metric label="Log loss" value={s.log_loss.toFixed(4)} />
            <Metric label="Coverage" value={`${(s.coverage * 100).toFixed(1)}%`} />
          </ColsEqualCount5>
          <Caption>
            {s.method} · evaluation begins {s.evaluation_start} · calibration error (ECE): {s.ece.toFixed(4)} ·
            quarantined rows excluded: {s.quarantined_rows_excluded.toLocaleString("en-US")}
          </Caption>
          <Alert kind="warning">
            This is a model replay, not a betting backtest. No historical price snapshots exist for most rows, so ROI,
            CLV, and claims about the current deployed model remain unavailable.
          </Alert>

          <Divider />

          <Cols ratios={[1, 1]}>
            <div>
              <Subheader>Accuracy by confidence</Subheader>
              <PlotlyChart figure={payload.accuracy_chart} />
            </div>
            <div>
              <Subheader>Brier score by confidence</Subheader>
              <PlotlyChart figure={payload.brier_chart} />
            </div>
          </Cols>

          <Subheader>Bucket details</Subheader>
          <DataTable table={payload.bucket_table} />

          {reportTabs}
        </>
      )}
    </div>
  );
}

function ColsEqualCount5({ children }: { children: React.ReactNode[] }) {
  return (
    <div className="cols" style={{ gridTemplateColumns: "repeat(5, minmax(0, 1fr))" }}>
      {children.map((child, i) => (
        <div key={i}>{child}</div>
      ))}
    </div>
  );
}