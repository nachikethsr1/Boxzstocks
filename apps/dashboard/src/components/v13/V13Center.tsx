import { useEffect, useState } from "react";
import AssetExplorer from "./AssetExplorer";
import AssetProfilePanel from "./AssetProfilePanel";
import EventRadar from "./EventRadar";
import ForecastHistory from "./ForecastHistory";
import type { AssetSummary, EventEvaluation, EventRecord } from "../../api/v13";
import {
  fetchActiveEvents,
  fetchAssets,
  fetchEventEvaluation,
  fetchForecastHistory,
} from "../../api/v13";

/**
 * V1.3 Advanced Intelligence Center: Asset Explorer, per-asset profiles,
 * Event Radar and Forecast History over synthetic demo datasets.
 * Every screen carries a visible synthetic-data watermark.
 */
export default function V13Center() {
  const [assets, setAssets] = useState<AssetSummary[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [activeEvents, setActiveEvents] = useState<EventRecord[]>([]);
  const [history, setHistory] = useState<EventRecord[]>([]);
  const [evaluation, setEvaluation] = useState<EventEvaluation | null>(null);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    let cancelled = false;
    fetchAssets().then((res) => {
      if (cancelled) return;
      const list = res?.assets ?? [];
      setAssets(list);
      if (list.length && !selected) setSelected(list[0].asset_id);
      setLoaded(true);
    });
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!selected) return;
    let cancelled = false;
    Promise.all([
      fetchActiveEvents(selected),
      fetchForecastHistory(selected, 40),
      fetchEventEvaluation(selected),
    ]).then(([a, h, ev]) => {
      if (cancelled) return;
      setActiveEvents(a?.events ?? []);
      setHistory(h?.events ?? []);
      setEvaluation(ev);
    });
    return () => { cancelled = true; };
  }, [selected]);

  return (
    <section className="card v13-center">
      <div className="synthetic-watermark" role="note">
        SYNTHETIC EDUCATIONAL DATA — NOT REAL MARKET PRICES
      </div>
      <h2>Advanced Intelligence Center (V1.3)</h2>
      <p className="hint">
        Five synthetic demo assets (NVIDIA / AMD / Apple / Microsoft / BSE Sensex — educational
        names only). Datasets are deterministically generated simulations; profiles are calculated
        per asset and cached; event forecasts are timestamped possibilities with measured
        calibration — never guarantees.
      </p>

      {!loaded ? (
        <p className="hint">Loading asset catalog…</p>
      ) : (
        <>
          <h3>Asset Explorer</h3>
          <AssetExplorer assets={assets} selected={selected} onSelect={setSelected} />
          {selected && (
            <>
              <AssetProfilePanel assetId={selected} />
              <h3>Event Radar — active forecasts for {selected}</h3>
              <EventRadar events={activeEvents} />
              <ForecastHistory history={history} evaluation={evaluation} />
            </>
          )}
        </>
      )}
    </section>
  );
}
