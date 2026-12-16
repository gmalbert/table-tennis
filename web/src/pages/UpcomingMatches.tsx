/** Upcoming Matches — port of pages/6_Upcoming_Matches.py (precomputed JSON only). */

import { useEffect, useMemo, useState } from "react";

import { getJson } from "../api";
import { SidebarWidgetPortal } from "../components/Sidebar";
import {
  Alert,
  Caption,
  ColsEqual,
  Divider,
  Metric,
  Subheader,
  Title,
} from "../components/ui";
import { Radio, Slider, TextInput } from "../components/controls";
import { DataTable, Expander, Tabs } from "../components/widgets";

interface Fixture {
  [key: string]: unknown;
}

interface TickerResponse {
  kind: string;
  caption?: string;
  table?: { columns: string[]; rows: (string | number | boolean | null)[][] };
}

interface UpcomingPayload {
  empty: boolean;
  generated_at?: string;
  warning?: string;
  fixtures?: Fixture[];
}

const DISPLAY_COLS = [
  "Time ET", "Home", "Away",
  "Favorite", "Win %", "Confidence",
  "Context", "Reliability", "Coverage", "Coverage Tier", "Interval", "Abstain",
  "DraftKings Opening", "DraftKings Odds", "Market Implied %", "Model Edge", "Value Alert",
  "Sample Size", "Model Explain", "Best Set Score", "Same-day Fatigue", "Market Mode", "AI Preview",
  "H2H (home W-L)", "Home Recent", "Away Recent",
  "Home Overall", "Away Overall",
];

const PROGRESS_COLS = ["Model Edge"];

function toNumber(value: unknown): number | null {
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  if (typeof value !== "string") return null;
  const cleaned = value.replace(/[%+]/g, "").trim();
  const n = parseFloat(cleaned);
  return Number.isFinite(n) ? n : null;
}

function buildTable(rows: Fixture[], rename: boolean) {
  const headerFor = (c: string) => {
    if (c === "Time ET") return "Time (ET)";
    if (c === "Confidence") return "Conf.";
    if (c === "Model Explain") return "Why";
    return c;
  };
  const columns = DISPLAY_COLS.map(headerFor);
  const source = (row: Fixture) => {
    if (!rename) return row;
    const out: Fixture = { ...row };
    if ("Time" in out) {
      out["Time ET"] = out["Time"];
      delete out["Time"];
    }
    if ("Favourite" in out) {
      out["Favorite"] = out["Favourite"];
      delete out["Favourite"];
    }
    return out;
  };
  return {
    columns,
    rows: rows.map((raw) => {
      const row = source(raw);
      return DISPLAY_COLS.map((col) => {
        const v = row[col];
        if (v === undefined || v === null) return null;
        if (typeof v === "boolean") return v;
        if (typeof v === "number") return v;
        return String(v);
      });
    }),
  };
}

export default function UpcomingMatches() {
  const [payload, setPayload] = useState<UpcomingPayload | null>(null);
  const [ticker, setTicker] = useState<TickerResponse | null>(null);

  // Sidebar filter state (widgets are portaled into the sidebar).
  const [minConfidence, setMinConfidence] = useState("All");
  const [tournamentSearch, setTournamentSearch] = useState("");
  const [minCoverage, setMinCoverage] = useState("All");
  const [minSample, setMinSample] = useState(0);

  useEffect(() => {
    getJson<UpcomingPayload>("/api/upcoming").then(setPayload).catch(() => {});
  }, []);

  // 60s live ticker fragment.
  useEffect(() => {
    const load = () => getJson<TickerResponse>("/api/upcoming/ticker").then(setTicker).catch(() => {});
    load();
    const timer = setInterval(load, 60_000);
    return () => clearInterval(timer);
  }, []);

  const df = useMemo(() => {
    let rows = payload?.fixtures ?? [];
    if (minConfidence === "High only") {
      rows = rows.filter((r) => r["_conf_label"] === "High");
    } else if (minConfidence === "Medium +") {
      rows = rows.filter((r) => r["_conf_label"] === "High" || r["_conf_label"] === "Medium");
    }
    if (tournamentSearch) {
      const q = tournamentSearch.toLowerCase();
      rows = rows.filter((r) => String(r["Tournament"] ?? "").toLowerCase().includes(q));
    }
    if (minCoverage === "High only") {
      rows = rows.filter((r) => r["Coverage Tier"] === "High");
    } else if (minCoverage === "Medium +") {
      rows = rows.filter((r) => r["Coverage Tier"] === "High" || r["Coverage Tier"] === "Medium");
    }
    rows = rows.filter((r) => (toNumber(r["Sample Size"]) ?? 0) >= minSample);
    return rows;
  }, [payload, minConfidence, tournamentSearch, minCoverage, minSample]);

  const bestForecast = useMemo(() => {
    const eligible = df.filter((r) => !r["Abstain"]);
    if (eligible.length === 0) return null;
    const edges = eligible.map((r) => toNumber(r["Model Edge"]));
    const anyEdge = edges.some((e) => e !== null);
    let bestIndex = -1;
    if (anyEdge) {
      let best = -Infinity;
      edges.forEach((e, i) => {
        if (e !== null && e > best) {
          best = e;
          bestIndex = i;
        }
      });
    } else {
      let best = -Infinity;
      eligible.forEach((r, i) => {
        const w = toNumber(r["Win %"]) ?? -Infinity;
        if (w > best) {
          best = w;
          bestIndex = i;
        }
      });
    }
    return bestIndex >= 0 ? eligible[bestIndex] : null;
  }, [df]);

  if (!payload) return null;

  if (payload.empty) {
    return (
      <div>
        <Title>📅 Upcoming Matches</Title>
        {payload.warning && <Alert kind="warning">{payload.warning}</Alert>}
      </div>
    );
  }

  const fixtures = df;
  const allDates = Array.from(new Set((payload.fixtures ?? []).map((r) => String(r["_date"])))).sort();
  const datesPresent = allDates.filter((d) => fixtures.some((r) => String(r["_date"]) === d));
  const todayStr = new Date().toISOString().slice(0, 10);

  const sidebarWidgets = (
    <div>
      <h2 className="st-header-widget">Filters</h2>
      <Radio label="Confidence" options={["All", "Medium +", "High only"]} value={minConfidence} onChange={setMinConfidence} />
      <TextInput
        label="Tournament search"
        placeholder="e.g. ETTU, WTT..."
        value={tournamentSearch}
        onChange={setTournamentSearch}
      />
      <Radio label="Coverage" options={["All", "Medium +", "High only"]} value={minCoverage} onChange={setMinCoverage} />
      <Slider label="Min sample size" min={0} max={200} step={5} value={minSample} onChange={setMinSample} />
    </div>
  );

  if (fixtures.length === 0) {
    return (
      <div>
        <Title>📅 Upcoming Matches</Title>
        <SidebarWidgetPortal>{sidebarWidgets}</SidebarWidgetPortal>
        <Alert kind="info">No matches match the current filters.</Alert>
      </div>
    );
  }

  const metricCards = (
    <ColsEqual count={4}>
      <Metric label="Fixtures" value={fixtures.length} />
      <Metric label="Tournaments" value={new Set(fixtures.map((r) => r["Tournament"])).size} />
      <Metric label="Days" value={new Set(fixtures.map((r) => r["_date"])).size} />
      <Metric label="High confidence" value={fixtures.filter((r) => r["_conf_label"] === "High").length} />
    </ColsEqual>
  );

  const fatigueRows = [...fixtures]
    .sort((a, b) =>
      `${a["_date"]} ${a["Time"]}`.localeCompare(`${b["_date"]} ${b["Time"]}`),
    )
    .map((r) => [r["_date"], r["Time"], r["Home"], r["Away"], r["Same-day Fatigue"], r["Tournament"]]);

  const fatigueTable = {
    columns: ["_date", "Time", "Home", "Away", "Same-day Fatigue", "Tournament"],
    rows: fatigueRows as (string | number | boolean | null)[][],
  };

  const tabLabels = datesPresent.map((d) => (d === todayStr ? "🗓 Today" : `🗓 ${d}`));

  const tabContents = datesPresent.map((dayStr) => {
    const dayRows = fixtures.filter((r) => r["_date"] === dayStr);
    const total = dayRows.length;
    const hCount = dayRows.filter((r) => r["_conf_label"] === "High").length;
    const mCount = dayRows.filter((r) => r["_conf_label"] === "Medium").length;

    // Tournaments sorted by most matches first (stable, insertion order on ties).
    const counts = new Map<string, number>();
    dayRows.forEach((r) => {
      const t = String(r["Tournament"]);
      counts.set(t, (counts.get(t) ?? 0) + 1);
    });
    const tournaments = Array.from(counts.entries()).sort((a, b) => b[1] - a[1]);

    return (
      <div key={dayStr}>
        <Caption>
          {total} fixture{total !== 1 ? "s" : ""} · 🟢 {hCount} high · 🟡 {mCount} medium
        </Caption>
        {tournaments.map(([tourney, count]) => {
          const rows = dayRows.filter((r) => String(r["Tournament"]) === tourney);
          const tHigh = rows.filter((r) => r["_conf_label"] === "High").length;
          const tMedium = rows.filter((r) => r["_conf_label"] === "Medium").length;
          let badges = "";
          if (tHigh) badges += ` · 🟢 ${tHigh}`;
          if (tMedium) badges += ` · 🟡 ${tMedium}`;
          const suffix = count !== 1 ? "matches" : "match";
          return (
            <Expander
              key={tourney}
              defaultOpen={tHigh > 0}
              label={
                <span>
                  <strong>{tourney}</strong> — {count} {suffix}
                  {badges}
                </span>
              }
            >
              <DataTable table={buildTable(rows, true)} progressColumns={PROGRESS_COLS} />
            </Expander>
          );
        })}
      </div>
    );
  });

  return (
    <div>
      <Title>📅 Upcoming Matches</Title>
      <SidebarWidgetPortal>{sidebarWidgets}</SidebarWidgetPortal>

      {payload.generated_at && (
        <Caption>Last updated: {payload.generated_at.slice(0, 16).replace("T", " ")} UTC</Caption>
      )}

      {/* Live ticker (60s refresh) */}
      {ticker && ticker.kind !== "ok" && <Caption>{ticker.caption}</Caption>}
      {ticker && ticker.kind === "ok" && <DataTable table={ticker.table} />}

      {bestForecast ? (
        <Alert kind="success">
          Best paper forecast: <strong>{String(bestForecast["Favourite"])}</strong> · {String(bestForecast["Win %"])} ·{" "}
          {String(bestForecast["Context"])} · edge {String(bestForecast["Model Edge"])} ·{" "}
          {String(bestForecast["Reliability"])} reliability
        </Alert>
      ) : (
        <Alert kind="warning">
          All current fixtures are abstentions because coverage intervals cross 50% or data coverage is sparse.
        </Alert>
      )}

      {metricCards}
      <Divider />

      <Expander label="Same-day fatigue timeline">
        <DataTable table={fatigueTable} />
        <Caption>
          Counts are prior scheduled matches for each participant on the same calendar day; travel distance is used
          only when a verified venue sequence exists.
        </Caption>
      </Expander>

      <Tabs labels={tabLabels}>{tabContents}</Tabs>
    </div>
  );
}