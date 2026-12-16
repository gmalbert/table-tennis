/** Predict — port of pages/4_Predict.py. */

import { useEffect, useState } from "react";

import { getJson, postJson } from "../api";
import { Footer } from "../components/Footer";
import { Alert, Caption, ColsEqual, Metric, Subheader, Title } from "../components/ui";
import { Checkbox, NumberInput, Radio, SelectBox, TextInput } from "../components/controls";
import { DataTable, Expander, PlotlyChart } from "../components/widgets";

const STYLES = ["Unknown", "Aggressive Attacker", "Defensive Looper", "All-Round"];

interface PredictPayload {
  db_error?: string;
  warning?: string;
  name1?: string;
  name2?: string;
  winner?: string;
  win_probability?: string;
  confidence?: string;
  decision?: string;
  caption?: string;
  chart?: any;
  breakdown_table?: any;
  score_table?: any;
  note?: string;
}

export default function Predict() {
  const [players, setPlayers] = useState<{ name: string }[]>([]);
  const [name1, setName1] = useState<string | null>(null);
  const [name2, setName2] = useState<string | null>(null);

  // Match context state
  const [tournament, setTournament] = useState("");
  const [bestOf, setBestOf] = useState("5");
  const [sameDay1, setSameDay1] = useState(0);
  const [sameDay2, setSameDay2] = useState(0);
  const [style1, setStyle1] = useState("Unknown");
  const [style2, setStyle2] = useState("Unknown");
  const [rubber1, setRubber1] = useState(false);
  const [rubber2, setRubber2] = useState(false);

  const [computing, setComputing] = useState(false);
  const [data, setData] = useState<PredictPayload | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getJson<{ players: { name: string }[] }>("/api/players")
      .then((res) => setPlayers(res.players))
      .catch((e) => setError(String(e)));
  }, []);

  useEffect(() => {
    if (!name1 || !name2) {
      setData(null);
      return;
    }
    setComputing(true);
    postJson<PredictPayload>("/api/predict", {
      name1,
      name2,
      tournament,
      best_of: parseInt(bestOf, 10),
      same_day_1: sameDay1,
      same_day_2: sameDay2,
      style_1: style1,
      style_2: style2,
      rubber_1: rubber1,
      rubber_2: rubber2,
    })
      .then(setData)
      .catch((e) => setError(String(e)))
      .finally(() => setComputing(false));
  }, [name1, name2, tournament, bestOf, sameDay1, sameDay2, style1, style2, rubber1, rubber2]);

  const options = players.map((p) => p.name);

  return (
    <div>
      <Title>🔮 Match Prediction</Title>
      <Caption>Elo/logistic blend with H2H, recent form, style, fatigue, equipment, tournament pressure, and abstention</Caption>

      {error && <Alert kind="error">{error}</Alert>}
      {data?.db_error && <Alert kind="error">{data.db_error}</Alert>}
      {data?.warning && <Alert kind="warning">{data.warning}</Alert>}

      <ColsEqual count={2}>
        <SelectBox label="Player 1" options={options} value={name1} onChange={setName1} placeholder="Type to search…" />
        <SelectBox label="Player 2" options={options} value={name2} onChange={setName2} placeholder="Type to search…" />
      </ColsEqual>

      {(!name1 || !name2) && !data?.db_error && (
        <>
          <Alert kind="info">Select both players to generate a prediction.</Alert>
          <Footer />
        </>
      )}

      {name1 && name2 && (
        <>
          <Expander label="Match context" defaultOpen>
            <ColsEqual count={3}>
              <TextInput label="Tournament" placeholder="e.g. WTT Grand Smash" value={tournament} onChange={setTournament} />
              <Radio label="Format" options={[5, 7]} value={bestOf} onChange={setBestOf} horizontal />
              <NumberInput
                label={`${name1} prior same-day matches`}
                value={sameDay1}
                onChange={setSameDay1}
                min={0}
                max={6}
              />
            </ColsEqual>
            <ColsEqual count={3}>
              <SelectBox label={`${name1} style`} options={STYLES} value={style1} onChange={setStyle1} />
              <SelectBox label={`${name2} style`} options={STYLES} value={style2} onChange={setStyle2} />
              <NumberInput
                label={`${name2} prior same-day matches`}
                value={sameDay2}
                onChange={setSameDay2}
                min={0}
                max={6}
              />
            </ColsEqual>
            <Checkbox label={`${name1} recent equipment/rubber change`} checked={rubber1} onChange={setRubber1} />
            <Checkbox label={`${name2} recent equipment/rubber change`} checked={rubber2} onChange={setRubber2} />
          </Expander>

          {computing && (
            <div className="st-spinner">
              <div className="spinner-ring" />
              Computing event-time features…
            </div>
          )}

          {data && data.winner && !computing && (
            <>
              <Subheader>
                {data.name1} vs {data.name2}
              </Subheader>
              <ColsEqual count={4}>
                <Metric label="Predicted winner" value={data.winner!} />
                <Metric label="Win probability" value={data.win_probability!} />
                <Metric label="Confidence" value={data.confidence!} />
                <Metric label="Decision" value={data.decision!} />
              </ColsEqual>
              <Caption>{data.caption}</Caption>

              <PlotlyChart figure={data.chart} />

              <Subheader>Factor breakdown</Subheader>
              <DataTable table={data.breakdown_table} />

              <Subheader>Set-score distribution</Subheader>
              <DataTable table={data.score_table} progressColumns={["Probability"]} />
              <Caption>{data.note}</Caption>
            </>
          )}

          <Footer />
        </>
      )}
    </div>
  );
}