/** Tournaments — port of pages/3_Tournaments.py. */

import { useEffect, useMemo, useState } from "react";

import { getJson } from "../api";
import { Footer } from "../components/Footer";
import { Alert, Caption, Cols, ColsEqual, Divider, Metric, Subheader, Title } from "../components/ui";
import { NumberInput, SelectBox } from "../components/controls";
import { DataTable, PlotlyChart } from "../components/widgets";

interface TournamentEntry {
  name: string;
  count: number;
}

interface MatchesPayload {
  empty?: boolean;
  metrics?: { total: number; first_date: string; last_date: string };
  year_chart?: any;
  top_players?: any;
  page?: number;
  total_pages?: number;
  caption?: string;
  matches_table?: any;
}

export default function Tournaments() {
  const [tournaments, setTournaments] = useState<TournamentEntry[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [page, setPage] = useState(1);
  const [data, setData] = useState<MatchesPayload | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getJson<{ tournaments: TournamentEntry[] }>("/api/tournaments")
      .then((res) => {
        setTournaments(res.tournaments);
        // Preselect the first tournament so the page shows content on load
        // (Streamlit starts unselected; the React port defaults to index 0).
        setSelected((current) => current ?? res.tournaments[0]?.name ?? null);
      })
      .catch((e) => setError(String(e)));
  }, []);

  useEffect(() => {
    if (!selected) {
      setData(null);
      return;
    }
    getJson<MatchesPayload>(`/api/tournaments/matches?name=${encodeURIComponent(selected)}&page=${page}`)
      .then(setData)
      .catch((e) => setError(String(e)));
  }, [selected, page]);

  const options = useMemo(
    () => tournaments.map((t) => ({ value: t.name, label: `${t.name}  (${t.count.toLocaleString("en-US")} matches)` })),
    [tournaments],
  );

  const selectTournament = (name: string | null) => {
    setSelected(name);
    setPage(1);
  };

  return (
    <div>
      <Title>🏆 Tournaments</Title>
      {error && <Alert kind="error">{error}</Alert>}

      <SelectBox label="Tournament" options={options} value={selected} onChange={selectTournament} placeholder="Type to search…" />

      {!selected && <Alert kind="info">Select a tournament above to get started.</Alert>}
      {data?.empty && <Alert kind="info">No matches found.</Alert>}
      {selected && !data && <div className="st-spinner"><div className="spinner-ring" />Loading…</div>}

      {data && !data.empty && (
        <>
          <ColsEqual count={3}>
            <Metric label="Total matches" value={data.metrics!.total.toLocaleString("en-US")} />
            <Metric label="First played" value={data.metrics!.first_date} />
            <Metric label="Last played" value={data.metrics!.last_date} />
          </ColsEqual>

          <Divider />

          <Cols ratios={[3, 2]}>
            <div>
              <Subheader>Matches per year</Subheader>
              <PlotlyChart figure={data.year_chart} />
            </div>
            <div>
              <Subheader>Top players / teams</Subheader>
              <DataTable table={data.top_players} />
            </div>
          </Cols>

          <Divider />

          <Subheader>Results</Subheader>
          <NumberInput
            label="Page"
            value={data.page ?? 1}
            onChange={setPage}
            min={1}
            max={data.total_pages ?? 1}
            step={1}
          />
          <Caption>{data.caption}</Caption>
          <DataTable table={data.matches_table} />
          <Footer />
        </>
      )}
    </div>
  );
}