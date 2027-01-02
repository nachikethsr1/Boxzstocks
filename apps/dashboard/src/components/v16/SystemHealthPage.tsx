import { useEffect, useState } from "react";
import type { AnyObj } from "../../api/v16";
import { fetchFreshness16, fetchV16Overview, fmtTs } from "../../api/v16";
import { ChartCard, ErrorState, LoadingState, SectionHeader } from "../v14/ui";
import { ASSETS, DecisionChip, Sel, TIMEFRAMES } from "./ui16";

export default function SystemHealthPage() {
  const [overview, setOverview] = useState<AnyObj | null>(null);
  const [phase, setPhase] = useState<"loading" | "ready" | "error">("loading");
  const [symbol, setSymbol] = useState(ASSETS[0]);
  const [tf, setTf] = useState("5m");
  const [fresh, setFresh] = useState<AnyObj | null>(null);

  useEffect(() => {
    fetchV16Overview().then((res) => {
      if (res) {
        setOverview(res);
        setPhase("ready");
      } else {
        setPhase("error");
      }
    });
  }, []);

  useEffect(() => {
    fetchFreshness16(symbol, tf).then((res) => setFresh(res));
  }, [symbol, tf]);

  const counts: AnyObj = overview?.table_counts ?? {};
  const states: AnyObj = overview?.instrument_states ?? {};
  const latest = overview?.latest_decision ?? null;
  const replay = overview?.latest_replay ?? null;

  return (
    <div>
      <SectionHeader
        title="System Health"
        hint="Decision-store tables, per-instrument simulated states, observation freshness and data quality. Stale or missing observations are classified — never silently treated as fresh news."
      />
      {phase === "loading" && <LoadingState />}
      {phase === "error" && <ErrorState message="Overview unavailable — is the REST API running (python3 -m data.rest_api)?" />}
      {phase === "ready" && overview && (
        <>
          <ChartCard title="Decision store tables">
            <div className="intel-table-wrap">
              <table className="intel-table" aria-label="Decision table counts">
                <tbody>
                  {Object.entries(counts).map(([k, v]) => (
                    <tr key={k}>
                      <td>{k}</td>
                      <td>{String(v)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </ChartCard>
          <ChartCard title="Instrument simulated states">
            <ul className="intel-list">
              {Object.entries(states).map(([sym, st]) => (
                <li key={sym}>
                  <strong>{sym}</strong>: {String(st)}
                </li>
              ))}
            </ul>
            <p className="hint">
              NO_POSITION = no simulated research position · SIMULATED_POSITION_OPEN = hypothetical
              position open (simulated) · INSUFFICIENT_DATA = warm-up incomplete · OBSERVATION_ONLY =
              observation-only policy. None of these are real positions.
            </p>
          </ChartCard>
          <ChartCard title="Latest stored decision & replay">
            {latest ? (
              <p>
                <DecisionChip decision={latest.decision} /> {latest.instrument} · {fmtTs(latest.ts)} · score{" "}
                {String(latest.score)} · confidence {String(latest.confidence)} · uncertainty{" "}
                {String(latest.uncertainty)} · condition {String(latest.condition ?? "—")} ·{" "}
                <span className="dim">{latest.decision_id}</span>
              </p>
            ) : (
              <p className="hint">No decisions stored yet.</p>
            )}
            {replay ? (
              <p className="hint">
                Latest replay {replay.replay_id} · {replay.symbol} {replay.timeframe} H={replay.horizon} ·{" "}
                {fmtTs(replay.created_at)}
              </p>
            ) : (
              <p className="hint">No replay stored yet.</p>
            )}
          </ChartCard>
          <div className="v16-controls">
            <Sel label="Instrument" value={symbol} onChange={setSymbol} options={ASSETS} />
            <Sel label="Timeframe" value={tf} onChange={setTf} options={TIMEFRAMES} />
          </div>
          <ChartCard title="Freshness & quality">
            {fresh ? (
              <ul className="intel-list">
                <li>
                  Observation freshness: <strong>{fresh.freshness?.status ?? "—"}</strong> (latest bar
                  classified {fresh.freshness?.classification_of_latest_bar ?? "—"})
                </li>
                <li>
                  Data quality: <strong>{fresh.quality?.overall_status ?? "—"}</strong> · {fresh.quality?.bar_count ?? "—"} bars
                  · simulated source labelling only
                </li>
                <li>Simulated state: {fresh.state ?? "—"}</li>
              </ul>
            ) : (
              <p className="hint">Loading freshness…</p>
            )}
          </ChartCard>
          <ChartCard title="Boundaries (unchanged)">
            <ul className="intel-list">
              <li>No broker connection, no real orders, no deposits/withdrawals, no credential collection.</li>
              <li>Decisions are hypothetical research labels on stored data — never presented as transactions.</li>
              <li>No live market-data connection: the licensed provider remains <strong>not configured</strong>; only synthetic/user-CSV data exists.</li>
              <li>MCP tools for V1.6 are read-only; replay execution is a REST simulation action.</li>
            </ul>
          </ChartCard>
        </>
      )}
    </div>
  );
}
