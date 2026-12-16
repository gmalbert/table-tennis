/** Head to Head — port of pages/2_Head_to_Head.py. */

import { useEffect, useState } from "react";

import { getJson } from "../api";
import { Footer } from "../components/Footer";
import { Alert, Caption, ColsEqual, Divider, Metric, Subheader, Title } from "../components/ui";
import { SelectBox } from "../components/controls";
import { DataTable, PlotlyChart } from "../components/widgets";

interface H2HPayload {
  error?: string;
  empty?: boolean;
  name1?: string;
  name2?: string;
  w1?: number;
  w2?: number;
  total?: number;
  caption?: string;
  donut_chart?: any;
  year_chart?: any;
  breakdown_table?: any;
  history_table?: any;
}

export default function HeadToHead() {
  const [players, setPlayers] = useState<{ name: string; slug: string }[]>([]);
  const [p1, setP1] = useState<string | null>(null);
  const [p2, setP2] = useState<string | null>(null);
  const [data, setData] = useState<H2HPayload | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getJson<{ players: { name: string; slug: string }[] }>("/api/players")
      .then((res) => setPlayers(res.players))
      .catch((e) => setError(String(e)));
  }, []);

  useEffect(() => {
    if (!p1 || !p2) {
      setData(null);
      return;
    }
    getJson<H2HPayload>(`/api/h2h?slug1=${encodeURIComponent(p1)}&slug2=${encodeURIComponent(p2)}`)
      .then(setData)
      .catch((e) => setError(String(e)));
  }, [p1, p2]);

  const nameToSlug = new Map(players.map((p) => [p.name, p.slug]));
  const options = players.map((p) => p.name);

  return (
    <div>
      <Title>⚔️ Head to Head</Title>
      {error && <Alert kind="error">{error}</Alert>}

      <ColsEqual count={2}>
        <SelectBox
          label="Player 1"
          options={options}
          value={p1 ? players.find((p) => p.slug === p1)?.name ?? null : null}
          onChange={(name) => setP1(name ? nameToSlug.get(name) ?? null : null)}
          placeholder="Type to search…"
        />
        <SelectBox
          label="Player 2"
          options={options}
          value={p2 ? players.find((p) => p.slug === p2)?.name ?? null : null}
          onChange={(name) => setP2(name ? nameToSlug.get(name) ?? null : null)}
          placeholder="Type to search…"
        />
      </ColsEqual>

      {(!p1 || !p2) && <Alert kind="info">Select both players to see head-to-head history.</Alert>}

      {data?.error && <Alert kind="warning">{data.error}</Alert>}

      {data?.empty && (
        <Alert kind="info">
          No recorded matches between <strong>{data.name1}</strong> and <strong>{data.name2}</strong>.
        </Alert>
      )}

      {data && !data.empty && !data.error && (
        <>
          <Subheader>
            {data.name1}  vs  {data.name2}
          </Subheader>
          <ColsEqual count={3}>
            <Metric label={data.name1!} value={`${data.w1} wins`} />
            <Metric label="Total matches" value={data.total!} />
            <Metric label={data.name2!} value={`${data.w2} wins`} />
          </ColsEqual>
          <Caption>{data.caption}</Caption>

          <PlotlyChart figure={data.donut_chart} />
          <Divider />

          <Subheader>Wins per year</Subheader>
          <PlotlyChart figure={data.year_chart} />

          <Subheader>Tournament-level breakdown</Subheader>
          <DataTable table={data.breakdown_table} />

          <Divider />

          <Subheader>Match history</Subheader>
          <DataTable table={data.history_table} />
          <Footer />
        </>
      )}
    </div>
  );
}