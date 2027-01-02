import { useEffect, useState } from "react";
import type { ClusterResponse } from "../../api/v14";
import { fetchClusters } from "../../api/v14";
import { ChartCard, EmptyState, ErrorState, LoadingState, MetricCard, SectionHeader, Selector } from "./ui";
import { Dendrogram } from "./charts";

const CLUSTER_COLORS = ["#5aa9e6", "#e8a13a", "#4cc38a", "#e5534b", "#9a7ee6"];

export default function ClusterPage() {
  const [k, setK] = useState("2");
  const [data, setData] = useState<ClusterResponse | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [highlight, setHighlight] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setState("loading");
    fetchClusters(Number(k)).then((res) => {
      if (cancelled) return;
      if (res) { setData(res); setState("ready"); }
      else setState("error");
    });
    return () => { cancelled = true; };
  }, [k]);

  return (
    <div>
      <SectionHeader
        title="Cluster Explorer"
        hint="Deterministic Ward hierarchical clustering on standardized features. Clusters are statistical groupings of synthetic assets — not real-world sectors."
      />
      <div className="v14-controls">
        <Selector label="Clusters (k)" value={k} options={["2", "3", "4"]} onChange={setK} />
        <span className="hint">Click an asset chip to highlight its cluster.</span>
      </div>
      {state === "loading" && <LoadingState message="Clustering standardized features…" />}
      {state === "error" && <ErrorState message="Clustering unavailable. Build asset profiles first." />}
      {state === "ready" && data && data.status !== "ok" && (
        <EmptyState message={`Insufficient data for clustering at k=${k}.`} />
      )}
      {state === "ready" && data?.status === "ok" && (
        <>
          <div className="v14-metric-grid">
            <MetricCard
              label="Mean silhouette"
              value={data.quality.mean_silhouette != null ? data.quality.mean_silhouette.toFixed(3) : "—"}
              sub="near 1 = tight & separated; near 0 = overlapping"
            />
            <MetricCard label="Clusters" value={String(data.clusters.length)} sub={`k=${k} requested`} />
            <MetricCard label="Assets clustered" value={String(data.assets.length)} sub={data.assets.join(", ")} />
          </div>
          <div className="v14-cluster-grid">
            {data.clusters.map((c, ci) => {
              const dimmed = highlight && !c.members.includes(highlight);
              return (
                <section
                  key={c.cluster_id}
                  className="v14-chart-card"
                  style={{ opacity: dimmed ? 0.45 : 1, borderTop: `3px solid ${CLUSTER_COLORS[ci % CLUSTER_COLORS.length]}` }}
                >
                  <h4>{c.cluster_id} — {c.members.length} asset{c.members.length === 1 ? "" : "s"}</h4>
                  <div className="v14-chip-row">
                    {c.members.map((m) => (
                      <button
                        key={m}
                        type="button"
                        className={`v14-chip${highlight === m ? " selected" : ""}`}
                        onClick={() => setHighlight(highlight === m ? null : m)}
                      >
                        {m.replace("SYNTH_", "")}
                      </button>
                    ))}
                  </div>
                  <div className="intel-table-wrap">
                    <table className="intel-table" aria-label={`Cluster ${c.cluster_id} characteristics`}>
                      <thead><tr><th>Feature</th><th>Cluster mean (raw)</th><th>Centroid z</th><th>Silhouette</th></tr></thead>
                      <tbody>
                        {Object.entries(c.characteristics).slice(0, 8).map(([feat, v]) => (
                          <tr key={feat}>
                            <td>{feat}</td>
                            <td>{v.cluster_mean_raw.toFixed(4)}</td>
                            <td>{v.centroid_z.toFixed(2)}</td>
                            <td>{c.members.map((m) => data.quality.per_asset[m]).filter((x) => x != null).map((x) => (x as number).toFixed(2)).join(", ") || "—"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>
              );
            })}
          </div>
          <ChartCard title="Ward dendrogram (merge heights)">
            <Dendrogram assets={data.assets} merges={data.dendrogram_merges} />
            <p className="hint">
              Merge height = Ward criterion (within-cluster variance increase). Cutting at k={k} gives the
              clusters above. Silhouette values are descriptive on a 5-asset universe — treat as coarse.
            </p>
          </ChartCard>
        </>
      )}
    </div>
  );
}
