/** Player Stats — port of pages/1_Player_Stats.py. */

import { useEffect, useState } from "react";

import { getJson, Table } from "../api";
import { Footer } from "../components/Footer";
import { Alert, Caption, Cols, ColsEqual, Divider, Metric, Subheader, Title } from "../components/ui";
import { SelectBox } from "../components/controls";
import { DataTable, PlotlyChart, Tabs } from "../components/widgets";

interface PlayerEntry {
  name: string;
  slug: string;
}

interface PlayerDetail {
  empty: boolean;
  name?: string;
  metrics?: { total: number; wins: number; losses: number; win_pct: string };
  team_caption?: string;
  finals_caption?: string;
  tier_table?: Table;
  elo_chart?: any;
  form_chart?: any;
  elo_caption?: string;
  year_chart?: any;
  top_opponents?: Table;
  recent_table?: Table;
}

export default function PlayerStats() {
  const [players, setPlayers] = useState<PlayerEntry[]>([]);
  const [tab, setTab] = useState(0);
  const [year, setYear] = useState(new Date().getFullYear());
  const [top100, setTop100] = useState<{ empty: boolean; table?: Table; latest_date?: string | null } | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<PlayerDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getJson<{ players: PlayerEntry[] }>("/api/players").then((res) => setPlayers(res.players)).catch((e) => setError(String(e)));
    getJson("/api/players/top100").then(setTop100).catch(() => {});
  }, []);

  useEffect(() => {
    if (!selected) {
      setDetail(null);
      return;
    }
    setDetail(null);
    getJson<PlayerDetail>(`/api/players/${encodeURIComponent(selected)}`).then(setDetail).catch((e) => setError(String(e)));
  }, [selected]);

  const nameToSlug = new Map(players.map((p) => [p.name, p.slug]));
  const options = players.map((p) => p.name);

  const tabOne = (
    <div>
      <Subheader>Top 100 players by current-year win percentage ({year})</Subheader>
      {top100 && top100.empty && <Alert kind="info">No ended matches found for the current year.</Alert>}
      {top100 && !top100.empty && (
        <>
          <Caption>
            Players are ranked by win percentage with a minimum of 4 matches.
            {top100.latest_date ? ` Latest ended match in DB for ${year}: ${top100.latest_date}.` : ""}
          </Caption>
          <DataTable table={top100.table} />
        </>
      )}
      <Footer />
    </div>
  );

  const tabTwo = (
    <div>
      <SelectBox
        label="Player"
        options={options}
        value={selected ? players.find((p) => p.slug === selected)?.name ?? null : null}
        onChange={(name) => setSelected(name ? nameToSlug.get(name) ?? null : null)}
        placeholder="Type to search…"
      />
      {!selected && <Alert kind="info">Select a player above to get started.</Alert>}
      {selected && detail?.empty && <Alert kind="warning">No completed matches found for this player.</Alert>}
      {detail && !detail.empty && (
        <>
          <Subheader>{detail.name}</Subheader>
          <ColsEqual count={4}>
            <Metric label="Total matches" value={detail.metrics!.total.toLocaleString("en-US")} />
            <Metric label="Wins" value={detail.metrics!.wins.toLocaleString("en-US")} />
            <Metric label="Losses" value={detail.metrics!.losses.toLocaleString("en-US")} />
            <Metric label="Win rate" value={detail.metrics!.win_pct} />
          </ColsEqual>
          <Caption>{detail.team_caption}</Caption>
          <Caption>{detail.finals_caption}</Caption>
          <DataTable table={detail.tier_table} />

          <Divider />

          <Subheader>Rating history and rolling form</Subheader>
          <Cols ratios={[1, 1]}>
            <PlotlyChart figure={detail.elo_chart} />
            <PlotlyChart figure={detail.form_chart} />
          </Cols>
          <Caption>{detail.elo_caption}</Caption>

          <Divider />

          <Cols ratios={[3, 2]}>
            <div>
              <Subheader>Wins &amp; losses by year</Subheader>
              <PlotlyChart figure={detail.year_chart} />
            </div>
            <div>
              <Subheader>Top opponents</Subheader>
              <DataTable table={detail.top_opponents} />
            </div>
          </Cols>

          <Divider />

          <Subheader>Recent 30 matches</Subheader>
          <DataTable table={detail.recent_table} />
          <Footer />
        </>
      )}
      {selected && !detail && <div className="st-spinner"><div className="spinner-ring" />Loading matches…</div>}
    </div>
  );

  return (
    <div>
      <Title>👤 Player Stats</Title>
      {error && <Alert kind="error">{error}</Alert>}
      <Tabs labels={[`Top 100 — ${year}`, "Player search"]}>{[tabOne, tabTwo]}</Tabs>
    </div>
  );
}