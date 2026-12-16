/** World Rankings — port of pages/8_World_Rankings.py. */

import { useEffect, useMemo, useState } from "react";

import { getJson, Table } from "../api";
import { Footer } from "../components/Footer";
import { Alert, Caption, Divider, Subheader, Title } from "../components/ui";
import { SelectBox } from "../components/controls";
import { DataTable, PlotlyChart } from "../components/widgets";

interface RankingRow {
  category: string;
  rank: number;
  trend: string;
  player: string;
  country: string | null;
  points: number | string | null;
}

interface RankingsPayload {
  official: boolean;
  categories?: string[];
  observed?: string;
  count?: number;
  rows?: RankingRow[];
  distribution_chart?: any;
  fallback_empty?: boolean;
  fallback_table?: Table;
  elo_table?: Table | null;
}

export default function WorldRankings() {
  const [data, setData] = useState<RankingsPayload | null>(null);
  const [category, setCategory] = useState<string | null>(null);

  useEffect(() => {
    getJson<RankingsPayload>("/api/rankings")
      .then((res) => {
        setData(res);
        if (res.official && res.categories && res.categories.length) setCategory(res.categories[0]);
      })
      .catch(() => {});
  }, []);

  const filtered = useMemo(() => {
    if (!data?.official || !category) return [];
    return (data.rows ?? [])
      .filter((r) => r.category === category)
      .sort((a, b) => a.rank - b.rank);
  }, [data, category]);

  const officialTable: Table | null = useMemo(
    () => ({
      columns: ["Rank", "Trend", "Player", "Country", "Points"],
      rows: filtered.map((r) => [r.rank, r.trend, r.player, r.country, r.points]),
    }),
    [filtered],
  );

  return (
    <div>
      <Title>🌍 World Rankings</Title>
      <Caption>Official ITTF snapshots when available, with a clearly labeled historical-data fallback</Caption>

      {data?.official && (
        <>
          <SelectBox
            label="Category"
            options={data.categories ?? []}
            value={category}
            onChange={setCategory}
          />
          <Alert kind="success">
            Official snapshot · {data.observed} UTC · {data.count?.toLocaleString("en-US")} players
          </Alert>
          <DataTable table={officialTable} />
        </>
      )}

      {data && !data.official && (
        <>
          <Alert kind="warning">
            No official ITTF snapshot has been synced yet. The table below is not an official ranking; it is a
            current-year results leaderboard. Run <code>python scripts/ittf_rankings.py</code> to replace it.
          </Alert>
          {data.fallback_empty ? (
            <Alert kind="info">No current-year matches are available.</Alert>
          ) : (
            <DataTable table={data.fallback_table} />
          )}
        </>
      )}

      <Divider />
      <Subheader>Local Elo vs official rank</Subheader>
      {data?.elo_table ? (
        <>
          <DataTable table={data.elo_table} />
          <Caption>
            Elo is the final state of the documented chronological replay; official matches appear only where identity
            resolution is exact.
          </Caption>
        </>
      ) : (
        <Alert kind="info">
          Run <code>python scripts/event_time_replay.py</code> to publish the local Elo leaderboard.
        </Alert>
      )}

      <Divider />
      <Subheader>Ranking distribution</Subheader>
      {data?.official ? (
        <PlotlyChart figure={data.distribution_chart} />
      ) : (
        <Caption>Official ranking trend history begins after the first weekly snapshot ({new Date().getFullYear()}).</Caption>
      )}

      <Footer />
    </div>
  );
}