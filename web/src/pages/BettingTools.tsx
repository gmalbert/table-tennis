/** Betting Tools — port of pages/9_Betting_Tools.py. */

import { useEffect, useState } from "react";

import { getJson, Table } from "../api";
import { Footer } from "../components/Footer";
import { Alert, ColsEqual, Metric, Title, Caption } from "../components/ui";
import { SelectBox, Slider } from "../components/controls";
import { DataTable, PlotlyChart, Tabs } from "../components/widgets";

interface GatesPayload {
  mode: string;
  frozen_forecasts: number;
  settled_bets: number;
}

interface ValuePayload {
  kind: "no_fixtures" | "no_odds" | "rows";
  warning?: string;
  table?: Table;
}

interface MovementPayload {
  kind: "empty" | "rows";
  table?: Table;
}

interface FixturesPayload {
  fixtures: { label: string; home_win_probability: number; event_key: string }[];
}

interface PropsPayload {
  kind: "ok" | "no_fixtures";
  warning?: string;
  prop_table?: Table;
  prices_table?: Table | null;
  prices_caption?: string | null;
}

interface RoiPayload {
  kind: "empty" | "rows";
  chart?: any;
  best_day?: { day: string; delta: string };
  worst_day?: { day: string; delta: string };
}

/** Format probability columns as percentages, like st.column_config.NumberColumn(format="percent"). */
function toPercentTable(t: Table | undefined): Table | undefined {
  if (!t) return undefined;
  const percentCols = new Set(["Model probability", "Market probability", "Edge"]);
  const idxs = t.columns.map((c, i) => (percentCols.has(c) ? i : -1)).filter((i) => i >= 0);
  if (idxs.length === 0) return t;
  return {
    columns: t.columns,
    rows: t.rows.map((row) =>
      row.map((cell, i) => (idxs.includes(i) && typeof cell === "number" ? `${(cell * 100).toFixed(1)}%` : cell)),
    ),
  };
}

const deltaTone = (delta: string): "positive" | "negative" => (delta.startsWith("-") ? "negative" : "positive");

export default function BettingTools() {
  const [gates, setGates] = useState<GatesPayload | null>(null);

  // Value finder
  const [minEdge, setMinEdge] = useState(3);
  const [value, setValue] = useState<ValuePayload | null>(null);

  // Odds tracker
  const [movement, setMovement] = useState<MovementPayload | null>(null);

  // Set props
  const [fixtures, setFixtures] = useState<FixturesPayload | null>(null);
  const [fixtureIdx, setFixtureIdx] = useState(0);
  const [props, setProps] = useState<PropsPayload | null>(null);

  // Paper ROI
  const [roi, setRoi] = useState<RoiPayload | null>(null);

  useEffect(() => {
    getJson<GatesPayload>("/api/betting/gates").then(setGates).catch(() => {});
    getJson<MovementPayload>("/api/betting/odds-movement").then(setMovement).catch(() => {});
    getJson<FixturesPayload>("/api/betting/fixtures").then(setFixtures).catch(() => {});
    getJson<RoiPayload>("/api/betting/roi").then(setRoi).catch(() => {});
  }, []);

  useEffect(() => {
    getJson<ValuePayload>(`/api/betting/value?min_edge=${minEdge}`).then(setValue).catch(() => {});
  }, [minEdge]);

  useEffect(() => {
    getJson<PropsPayload>(`/api/betting/props?index=${fixtureIdx}`).then(setProps).catch(() => {});
  }, [fixtureIdx]);

  const fixtureOptions = fixtures?.fixtures ?? [];

  return (
    <div>
      <Title>🧰 Betting Tools</Title>
      <Caption>Price comparison and paper-tracking tools governed by the current-model audit</Caption>

      {gates && (
        <Alert kind="info">
          Match-winner mode: <strong>{gates.mode}</strong> ·{" "}
          {gates.frozen_forecasts.toLocaleString("en-US")}/1,000 frozen forecasts ·{" "}
          {gates.settled_bets.toLocaleString("en-US")}/500 settled paper bets · staking remains flat-paper only.
        </Alert>
      )}

      <Tabs labels={["Value finder", "Odds tracker", "Set props", "Paper ROI calendar"]}>
        {/* ── Value finder ── */}
        <div>
          <Slider label="Minimum model edge" min={0} max={20} step={0.5} value={minEdge} onChange={setMinEdge} />
          {value?.kind === "no_fixtures" && <Alert kind="warning">No precomputed fixtures are available.</Alert>}
          {value?.kind === "no_odds" && (
            <Alert kind="warning">
              No immutable odds snapshots exist yet. Configure <code>ODDS_API_IO_KEY</code> and run{" "}
              <code>python scripts/odds_sync.py</code>; model probabilities are intentionally not presented as value
              without a price.
            </Alert>
          )}
          {value?.kind === "rows" && <DataTable table={toPercentTable(value.table)} />}
        </div>

        {/* ── Odds tracker ── */}
        <div>
          {movement?.kind === "empty" && (
            <Alert kind="info">Opening/current line tracking begins after at least two archived snapshots.</Alert>
          )}
          {movement?.kind === "rows" && <DataTable table={movement.table} />}
        </div>

        {/* ── Set props ── */}
        <div>
          <Alert kind="warning">
            Set totals, handicaps, and correct scores are research-only. The calculations below expose marginal
            probabilities, but placement remains blocked until exact-format settlement and point-level validation pass.
          </Alert>
          {fixtures && fixtureOptions.length === 0 && (
            <Alert kind="info">No upcoming fixtures are available for prop research.</Alert>
          )}
          {fixtureOptions.length > 0 && (
            <>
              <SelectBox
                label="Fixture"
                options={fixtureOptions.map((f) => f.label)}
                value={fixtureOptions[Math.min(fixtureIdx, fixtureOptions.length - 1)].label}
                onChange={(label) => {
                  const idx = fixtureOptions.findIndex((f) => f.label === label);
                  setFixtureIdx(idx >= 0 ? idx : 0);
                }}
              />
              {props?.kind === "ok" && (
                <>
                  <DataTable table={props.prop_table} progressColumns={["Model probability"]} />
                  {props.prices_table ? (
                    <DataTable table={props.prices_table} />
                  ) : (
                    props.prices_caption && <Caption>{props.prices_caption}</Caption>
                  )}
                </>
              )}
            </>
          )}
        </div>

        {/* ── Paper ROI calendar ── */}
        <div>
          {roi?.kind === "empty" && (
            <Alert kind="info">
              No settled paper bets exist yet. The calendar will activate after settlement records are archived.
            </Alert>
          )}
          {roi?.kind === "rows" && (
            <>
              <PlotlyChart figure={roi.chart} />
              <ColsEqual count={2}>
                <Metric label="Best day" value={roi.best_day!.day} delta={roi.best_day!.delta} deltaTone={deltaTone(roi.best_day!.delta)} />
                <Metric label="Worst day" value={roi.worst_day!.day} delta={roi.worst_day!.delta} deltaTone={deltaTone(roi.worst_day!.delta)} />
              </ColsEqual>
            </>
          )}
        </div>
      </Tabs>

      <Footer />
    </div>
  );
}