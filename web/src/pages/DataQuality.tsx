/** Data Quality & Operations — port of pages/12_Data_Quality.py. */

import { useEffect, useState } from "react";

import { getJson, Table } from "../api";
import { Footer } from "../components/Footer";
import { Alert, Caption, ColsEqual, Metric, Title } from "../components/ui";
import { DataTable, Tabs } from "../components/widgets";

interface DataQualityPayload {
  summary: Record<string, number | boolean | string>;
  quality_table?: Table | null;
  feed?: { age_minutes: number; status: string } | null;
  sources_table?: Table;
  automation_table?: Table;
}

export default function DataQuality() {
  const [data, setData] = useState<DataQualityPayload | null>(null);

  useEffect(() => {
    getJson<DataQualityPayload>("/api/data-quality").then(setData).catch(() => {});
  }, []);

  const summary = data?.summary ?? {};
  const fmt = (key: string) => Number(summary[key] ?? 0).toLocaleString("en-US");

  return (
    <div>
      <Title>🛡️ Data Quality &amp; Operations</Title>
      <Caption>Source lineage, anomaly quarantine, feed latency, and automation readiness</Caption>

      <Tabs labels={["Integrity overview", "Source reliability", "Automation"]}>
        {/* ── Integrity overview ── */}
        <div>
          <ColsEqual count={4}>
            <Metric label="Frozen forecasts" value={fmt("frozen_forecasts")} />
            <Metric label="Settled paper bets" value={fmt("settled_bets")} />
            <Metric label="Open flags" value={fmt("open_quality_flags")} />
            <Metric label="Positive CLV" value={summary.positive_clv ? "Yes" : "Not established"} />
          </ColsEqual>

          {data?.quality_table && <DataTable table={data.quality_table} />}

          {data?.feed ? (
            <Metric
              label="Upcoming feed latency"
              value={`${data.feed.age_minutes.toFixed(0)} minutes`}
              delta={data.feed.status}
              deltaTone={data.feed.status === "Fresh" ? "positive" : "negative"}
            />
          ) : (
            data && <Alert kind="warning">Upcoming-feed timestamp is unavailable.</Alert>
          )}
        </div>

        {/* ── Source reliability ── */}
        <div>
          {data?.sources_table && <DataTable table={data.sources_table} />}
          <Caption>
            Unknown or low-integrity competitions are quarantined or cause model abstention; values are never silently
            corrected.
          </Caption>
        </div>

        {/* ── Automation ── */}
        <div>
          {data?.automation_table && <DataTable table={data.automation_table} />}
          <Caption>
            Configured means the current process can see the required credential; secret values are never displayed.
          </Caption>
        </div>
      </Tabs>

      <Footer />
    </div>
  );
}