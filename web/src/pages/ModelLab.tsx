/** Model Lab — port of pages/11_Model_Lab.py. */

import { useEffect, useState } from "react";

import { getJson, postJson, Table } from "../api";
import { Footer } from "../components/Footer";
import { Caption, Cols, ColsEqual, Metric, Title, JsonView } from "../components/ui";
import { NumberInput, Radio, SelectBox, Slider } from "../components/controls";
import { DataTable, PlotlyChart, Tabs } from "../components/widgets";

const STYLES = ["Unknown", "Aggressive Attacker", "Defensive Looper", "All-Round"];
const HANDEDNESS = ["Unknown", "Right", "Left"];

interface MatchResult {
  p_a: number;
  p_b: number;
  decision: string;
  interval_text: string;
  caption: string;
}

export default function ModelLab() {
  // Match simulator state
  const [ratingA, setRatingA] = useState(2000);
  const [ratingB, setRatingB] = useState(2000);
  const [styleA, setStyleA] = useState("Unknown");
  const [styleB, setStyleB] = useState("Unknown");
  const [birthA, setBirthA] = useState(0);
  const [birthB, setBirthB] = useState(0);
  const [sameDayA, setSameDayA] = useState(0);
  const [sameDayB, setSameDayB] = useState(0);
  const [handedA, setHandedA] = useState("Unknown");
  const [handedB, setHandedB] = useState("Unknown");
  const [travelA, setTravelA] = useState(0);
  const [travelB, setTravelB] = useState(0);
  const [familiarityA, setFamiliarityA] = useState(0.5);
  const [familiarityB, setFamiliarityB] = useState(0.5);
  const [matchResult, setMatchResult] = useState<MatchResult | null>(null);

  // Set-score state
  const [pSet, setPSet] = useState(0.6);
  const [bestOf, setBestOf] = useState("5");
  const [scoreFig, setScoreFig] = useState<{ chart?: any; note?: string } | null>(null);

  // Release gates
  const [gates, setGates] = useState<{ gates_table?: Table; summary?: Record<string, unknown> } | null>(null);

  useEffect(() => {
    getJson("/api/model-lab/gates").then(setGates).catch(() => {});
  }, []);

  useEffect(() => {
    postJson<MatchResult>("/api/model-lab/match", {
      rating_a: ratingA,
      rating_b: ratingB,
      style_a: styleA,
      style_b: styleB,
      birth_a: birthA,
      birth_b: birthB,
      same_day_a: sameDayA,
      same_day_b: sameDayB,
      handed_a: handedA,
      handed_b: handedB,
      travel_a: travelA,
      travel_b: travelB,
      familiarity_a: familiarityA,
      familiarity_b: familiarityB,
    })
      .then(setMatchResult)
      .catch(() => {});
  }, [ratingA, ratingB, styleA, styleB, birthA, birthB, sameDayA, sameDayB, handedA, handedB, travelA, travelB, familiarityA, familiarityB]);

  useEffect(() => {
    postJson("/api/model-lab/set-score", { p_set: pSet, best_of: parseInt(bestOf, 10) })
      .then(setScoreFig)
      .catch(() => {});
  }, [pSet, bestOf]);

  const pct = (v: number) => `${(v * 100).toFixed(1)}%`;

  return (
    <div>
      <Title>🧪 Model Lab</Title>
      <Caption>Transparent set, serve/receive, style, fatigue, aging, and uncertainty experiments</Caption>

      <Tabs labels={["Match simulator", "Set-score model", "Release gates"]}>
        {/* ── Match simulator ── */}
        <div>
          <Cols ratios={[1, 1]}>
            <div>
              <Slider label="Player A Elo" min={1200} max={2600} step={10} value={ratingA} onChange={setRatingA} />
              <SelectBox label="Player A style" options={STYLES} value={styleA} onChange={setStyleA} />
              <NumberInput label="Player A birth year (0 = unknown)" value={birthA} onChange={setBirthA} min={0} max={2020} />
              <NumberInput label="Player A prior same-day matches" value={sameDayA} onChange={setSameDayA} min={0} max={6} />
              <SelectBox label="Player A handedness" options={HANDEDNESS} value={handedA} onChange={setHandedA} />
              <NumberInput label="Player A recent travel (km)" value={travelA} onChange={setTravelA} min={0} max={20000} step={100} />
            </div>
            <div>
              <Slider label="Player B Elo" min={1200} max={2600} step={10} value={ratingB} onChange={setRatingB} />
              <SelectBox label="Player B style" options={STYLES} value={styleB} onChange={setStyleB} />
              <NumberInput label="Player B birth year (0 = unknown)" value={birthB} onChange={setBirthB} min={0} max={2020} />
              <NumberInput label="Player B prior same-day matches" value={sameDayB} onChange={setSameDayB} min={0} max={6} />
              <SelectBox label="Player B handedness" options={HANDEDNESS} value={handedB} onChange={setHandedB} />
              <NumberInput label="Player B recent travel (km)" value={travelB} onChange={setTravelB} min={0} max={20000} step={100} />
            </div>
          </Cols>
          <Cols ratios={[1, 1]}>
            <Slider
              label="Player A familiarity with venue/equipment"
              min={0}
              max={1}
              step={0.05}
              value={familiarityA}
              onChange={setFamiliarityA}
              format={(v) => v.toFixed(2)}
            />
            <Slider
              label="Player B familiarity with venue/equipment"
              min={0}
              max={1}
              step={0.05}
              value={familiarityB}
              onChange={setFamiliarityB}
              format={(v) => v.toFixed(2)}
            />
          </Cols>

          {matchResult && (
            <>
              <ColsEqual count={3}>
                <Metric label="Player A" value={pct(matchResult.p_a)} />
                <Metric label="Player B" value={pct(matchResult.p_b)} />
                <Metric label="Decision" value={matchResult.decision} />
              </ColsEqual>
              <div className="st-progress">
                <div className="progress-track">
                  <div className="progress-fill" style={{ width: `${matchResult.p_a * 100}%` }} />
                </div>
                <div className="progress-text" style={{ marginTop: 4 }}>
                  {matchResult.interval_text}
                </div>
              </div>
              <Caption>{matchResult.caption}</Caption>
            </>
          )}
        </div>

        {/* ── Set-score model ── */}
        <div>
          <Slider
            label="Player A probability of winning a set"
            min={0.05}
            max={0.95}
            step={0.01}
            value={pSet}
            onChange={setPSet}
            format={(v) => v.toFixed(2)}
          />
          <Radio label="Format" options={[5, 7]} value={bestOf} onChange={setBestOf} horizontal />
          {scoreFig?.chart && (
            <>
              <PlotlyChart figure={scoreFig.chart} />
              <Caption>{scoreFig.note}</Caption>
            </>
          )}
        </div>

        {/* ── Release gates ── */}
        <div>
          {gates && (
            <>
              <DataTable table={gates.gates_table} />
              <JsonView data={gates.summary} />
              <Caption>
                Production requires forward-season/tournament-holdout metrics, 1,000+ frozen forecasts, 500+ settled
                bets, positive CLV, and robustness exclusions.
              </Caption>
            </>
          )}
        </div>
      </Tabs>

      <Footer />
    </div>
  );
}