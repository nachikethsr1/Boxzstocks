import { useEffect, useMemo, useState } from "react";
import type { CorrelationMatrixResponse, RollingResponse } from "../../api/v14";
import { fetchCorrelationMatrix, fetchPairCorrelation, fetchRollingCorrelation } from "../../api/v14";
import { ChartCard, EmptyState, ErrorState, LoadingState, SectionHeader, Selector } from "./ui";
import { CorrelationHeatmap, LineChart } from "./charts";

export default function CorrelationExplorerPage() {
  const [method, setMethod] = useState("pearson");
  const [tf, setTf] = useState("5m");
  const [matrix, setMatrix] = useState<CorrelationMatrixResponse | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [pairA, setPairA] = useState("");
  const [pairB, setPairB] = useState("");
  const [window, setWindow] = useState("50");
  const [pairValue, setPairValue] = useState<string>("—");
  const [rolling, setRolling] = useState<RollingResponse | null>(null);

  useEffect(() => {
    let cancelled = false;
    setState("loading");
    fetchCorrelationMatrix(method, tf).then((res) => {
      if (cancelled) return;
      if (res) {
        setMatrix(res);
        setState("ready");
        setPairA((cur) => cur || res.assets[0]);
        setPairB((cur) => cur || res.assets[1] || res.assets[0]);
      } else setState("error");
    });
    return () => { cancelled = true; };
  }, [method, tf]);

  useEffect(() => {
    if (!pairA || !pairB || pairA === pairB) return;
    let cancelled = false;
    fetchPairCorrelation(pairA, pairB, method, tf).then((res) => {
      if (!cancelled && res) {
        setPairValue(res.value != null ? `${res.value.toFixed(3)} (n=${res.count})` : `insufficient (${res.reason ?? "n/a"})`);
      }
    });
    fetchRollingCorrelation(pairA, pairB, Number(window), method, tf).then((res) => {
      if (!cancelled) setRolling(res);
    });
    return () => { cancelled = true; };
  }, [pairA, pairB, window, method, tf]);

  const assets = useMemo(() => matrix?.assets ?? [], [matrix]);

  const exportCsv = () => {
    if (!matrix) return;
    const header = ["asset", ...matrix.assets].join(",");
    const lines = matrix.assets.map((a, i) =>
      [a, ...matrix.matrix[i].map((v) => (v == null ? "" : v.toFixed(6)))].join(","),
    );
    const csv = [header, ...lines].join("\n");
    const blob = new Blob([csv], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `correlation_${method}_${tf}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div>
      <SectionHeader
        title="Correlation Explorer"
        hint="Timestamp-aligned strict-grid log-returns. Cells show the measured correlation; hover for paired counts. Missing bars are absent — never zero-filled. Click a cell to inspect that pair."
      />
      <div className="v14-controls">
        <Selector label="Method" value={method} options={["pearson", "spearman"]} onChange={setMethod} />
        <Selector label="Timeframe" value={tf} options={["5m", "15m", "1h"]} onChange={setTf} />
        <Selector label="Asset A" value={pairA} options={assets} onChange={setPairA} />
        <Selector label="Asset B" value={pairB} options={assets} onChange={setPairB} />
        <Selector label="Rolling window" value={window} options={["20", "50", "100", "200"]} onChange={setWindow} />
        <button type="button" className="v14-button" onClick={exportCsv} disabled={!matrix}>
          Export matrix CSV
        </button>
      </div>
      {state === "loading" && <LoadingState message="Computing aligned correlation matrix…" />}
      {state === "error" && <ErrorState message="Correlation matrix unavailable. Ensure the synthetic datasets are generated and the REST API is running." />}
      {state === "ready" && matrix && (
        <>
          <ChartCard title={`${method === "pearson" ? "Pearson" : "Spearman"} correlation matrix (${matrix.observations} aligned observations)`}>
            <CorrelationHeatmap
              assets={matrix.assets}
              matrix={matrix.matrix}
              counts={matrix.counts}
              onSelect={(a, b) => { setPairA(a); setPairB(b); }}
            />
            <p className="hint">
              Pair {pairA.replace("SYNTH_", "")} × {pairB.replace("SYNTH_", "")}: <strong>{pairValue}</strong>
              {matrix.dataset_hash ? ` · universe hash ${matrix.dataset_hash.slice(0, 12)}…` : ""}
              {matrix.cached ? " · served from calculation cache" : ""}
            </p>
          </ChartCard>
          <ChartCard title={`Rolling ${method} correlation — ${pairA.replace("SYNTH_", "")} × ${pairB.replace("SYNTH_", "")} (window ${window})`}>
            {rolling && rolling.points.some((p) => p.value != null) ? (
              <LineChart
                series={[{
                  label: "rolling corr",
                  color: "#5aa9e6",
                  points: rolling.points
                    .filter((p) => p.value != null)
                    .map((p) => ({ ts: p.ts, value: p.value as number })),
                }]}
                yLabel="correlation"
              />
            ) : (
              <EmptyState message="No rolling windows have enough paired observations yet (insufficient data is reported, not hidden)." />
            )}
            {rolling && (
              <p className="hint">
                Windows with insufficient pairs: {rolling.insufficient_windows} of {rolling.points.length}.
              </p>
            )}
          </ChartCard>
        </>
      )}
    </div>
  );
}
