/** Recent Matches — port of pages/5_Recent_Matches.py (Flashscore JSON, no DB). */

import { useEffect, useMemo, useState } from "react";

import { getJson } from "../api";
import { Alert, Caption, ColsEqual, Divider, Metric, Subheader, Title } from "../components/ui";
import { MultiSelect, Slider } from "../components/controls";
import { DataTable, Expander } from "../components/widgets";

interface Row {
  Date: string;
  Tournament: string;
  Home: string;
  Away: string;
  Score: string;
  Sets: string;
}

interface RecentPayload {
  kind: string;
  warning?: string;
  info?: string;
  metrics?: { days_loaded: number; matches: number; tournaments: number };
  dates?: string[];
  tournament_options?: string[];
  rows?: Row[];
}

export default function RecentMatches() {
  const [daysBack, setDaysBack] = useState(7);
  const [payload, setPayload] = useState<RecentPayload | null>(null);
  const [dayFilter, setDayFilter] = useState<string[]>([]);
  const [tournFilter, setTournFilter] = useState<string[]>([]);

  useEffect(() => {
    setPayload(null);
    setDayFilter([]);
    setTournFilter([]);
    getJson<RecentPayload>(`/api/recent?days=${daysBack}`).then(setPayload).catch(() => {});
  }, [daysBack]);

  const filtered = useMemo(() => {
    let rows = payload?.rows ?? [];
    if (dayFilter.length) rows = rows.filter((r) => dayFilter.includes(r.Date));
    if (tournFilter.length) rows = rows.filter((r) => tournFilter.includes(r.Tournament));
    return rows;
  }, [payload, dayFilter, tournFilter]);

  const groupedDays = useMemo(() => {
    const days = Array.from(new Set(filtered.map((r) => r.Date))).sort().reverse();
    return days.map((d) => ({ day: d, rows: filtered.filter((r) => r.Date === d) }));
  }, [filtered]);

  return (
    <div>
      <Title>📡 Recent Matches</Title>
      <Caption>Live data from Flashscore — last 7 days</Caption>

      <Slider label="Days to show" min={1} max={7} value={daysBack} onChange={setDaysBack} />

      {payload?.kind === "no_data" && <Alert kind="warning">{payload.warning}</Alert>}
      {payload?.kind === "no_rows" && <Alert kind="info">{payload.info}</Alert>}

      {payload?.kind === "ok" && (
        <>
          <ColsEqual count={3}>
            <Metric label="Days loaded" value={payload.metrics!.days_loaded} />
            <Metric label="Matches" value={payload.metrics!.matches} />
            <Metric label="Tournaments" value={payload.metrics!.tournaments} />
          </ColsEqual>

          <Expander label="Filters">
            <MultiSelect
              label="Date"
              options={payload.dates ?? []}
              value={dayFilter.length ? dayFilter : payload.dates ?? []}
              onChange={setDayFilter}
            />
            <MultiSelect label="Tournament" options={payload.tournament_options ?? []} value={tournFilter} onChange={setTournFilter} />
          </Expander>

          <Divider />

          {groupedDays.map(({ day, rows }) => (
            <div key={day}>
              <Subheader>{day}</Subheader>
              <DataTable
                table={{
                  columns: ["Tournament", "Home", "Away", "Score", "Sets"],
                  rows: rows.map((r) => [r.Tournament, r.Home, r.Away, r.Score, r.Sets]),
                }}
              />
            </div>
          ))}
        </>
      )}
    </div>
  );
}