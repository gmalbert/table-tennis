/** Home page — port of home_page() in predictions.py. */

import { useCallback, useEffect, useState } from "react";

import { getJson, postJson } from "../api";
import { Footer } from "../components/Footer";
import {
  Alert,
  Caption,
  Cols,
  ColsEqual,
  Divider,
  LogoImage,
  Metric,
  ProgressBar,
  Subheader,
} from "../components/ui";
import { DataTable, PlotlyChart } from "../components/widgets";
import { SelectBox, Slider } from "../components/controls";

interface DownloadStatus {
  downloading: boolean;
  progress: number;
  text: string;
  error: string | null;
  completed: boolean;
}

interface HomePayload {
  db_ready: boolean;
  info?: string;
  feed_caption?: string | null;
  best?: { favorite: string; win_pct: string; tournament: string; why: string };
  bets?: { columns: string[]; rows: (string | number | boolean | null)[][] };
  release_caption?: string;
  stats?: { matches: number; players: number; tournaments: number; date_range: string };
  matches_per_year_chart?: any;
  top_tournaments_chart?: any;
}

export default function Home() {
  const [minConf, setMinConf] = useState("Low");
  const [minCov, setMinCov] = useState("Low");
  const [minSample, setMinSample] = useState(0);
  const [downloading, setDownloading] = useState<DownloadStatus | null>(null);
  const [payload, setPayload] = useState<HomePayload | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadHome = useCallback(() => {
    const qs = `?min_confidence=${encodeURIComponent(minConf)}&min_coverage=${encodeURIComponent(
      minCov,
    )}&min_sample_size=${minSample}`;
    getJson<HomePayload>(`/api/home${qs}`).then(setPayload).catch((e) => setError(String(e)));
  }, [minConf, minCov, minSample]);

  // Mirror db.ensure_db(): check the release once, download with progress if needed.
  useEffect(() => {
    postJson<{ needs_update: boolean; status: DownloadStatus }>("/api/db/check", {})
      .then((res) => {
        if (res.needs_update || res.status.downloading) {
          setDownloading(res.status);
        } else {
          loadHome();
        }
      })
      .catch(() => loadHome());
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Poll download progress while a release download runs.
  useEffect(() => {
    if (!downloading || (!downloading.downloading && !downloading.completed)) return;
    const timer = setInterval(() => {
      getJson<DownloadStatus>("/api/db/status")
        .then((status) => {
          setDownloading(status);
          if (!status.downloading && status.completed) {
            setDownloading(null);
            loadHome();
          }
        })
        .catch(() => {});
    }, 2000);
    return () => clearInterval(timer);
  }, [downloading?.downloading, downloading?.completed, loadHome]);

  useEffect(() => {
    if (payload || downloading) loadHome();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [minConf, minCov, minSample]);

  return (
    <div>
      <LogoImage />
      <Caption>Auditable table tennis forecasting, rankings, match context, and paper betting research</Caption>

      {downloading && (
        <div className="vblock">
          <Alert kind="info">
            ⬇️ Downloading database (~1.4 GB) — this only happens when a new release is published.
          </Alert>
          <ProgressBar value={downloading.progress} text={downloading.text || "Connecting…"} />
          {downloading.error && <Alert kind="error">{downloading.error}</Alert>}
        </div>
      )}

      {error && <Alert kind="error">{error}</Alert>}

      {payload && !payload.db_ready && !downloading && (
        <Alert kind="error">Database not available. Check the GitHub release and try again.</Alert>
      )}

      {payload && payload.db_ready && (
        <>
          <div className="vblock">
            <Subheader>🔥 Match Day — top upcoming forecasts</Subheader>
            <Caption>Paper-only until the release gates are satisfied; probabilities are not prices.</Caption>
            <ColsEqual count={3}>
              <SelectBox label="Min confidence" options={["Low", "Medium", "High"]} value={minConf} onChange={setMinConf} />
              <SelectBox label="Min coverage" options={["Low", "Medium", "High"]} value={minCov} onChange={setMinCov} />
              <Slider label="Min sample size" min={0} max={200} step={5} value={minSample} onChange={setMinSample} />
            </ColsEqual>

            {payload.info ? (
              <Alert kind="info">{payload.info}</Alert>
            ) : (
              <>
                {payload.feed_caption && <Caption>{payload.feed_caption}</Caption>}
                {payload.best && (
                  <Alert kind="success">
                    Best paper forecast: <strong>{payload.best.favorite}</strong> · {payload.best.win_pct} ·{" "}
                    {payload.best.tournament} · {payload.best.why}
                  </Alert>
                )}
                <DataTable table={payload.bets} />
              </>
            )}
          </div>

          {payload.release_caption && <Caption>{payload.release_caption}</Caption>}

          <Divider />

          {payload.stats && (
            <ColsEqual count={4}>
              <Metric label="Matches" value={payload.stats.matches.toLocaleString("en-US")} />
              <Metric label="Players / Teams" value={payload.stats.players.toLocaleString("en-US")} />
              <Metric label="Tournaments" value={payload.stats.tournaments.toLocaleString("en-US")} />
              <Metric label="Date range" value={payload.stats.date_range} />
            </ColsEqual>
          )}

          <Divider />

          <Cols ratios={[3, 2]}>
            <div>
              <Subheader>Matches per year</Subheader>
              <PlotlyChart figure={payload.matches_per_year_chart} />
            </div>
            <div>
              <Subheader>Top 15 tournaments</Subheader>
              <PlotlyChart figure={payload.top_tournaments_chart} />
            </div>
          </Cols>

          <Footer />
        </>
      )}
    </div>
  );
}