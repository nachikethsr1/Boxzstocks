import { useEffect, useState } from "react";

type ModeName = "LOW" | "BALANCED" | "HIGH" | "PRIME";

interface ModeDraft {
  minSignalStrength: number;
  minPredictionConfidence: number;
  maxUncertainty: number;
  targetPositionFraction: number;
  tradeCooldownTicks: number;
  requireTrendAgreement: boolean;
  allowMeanReversionTrades: boolean;
  maxTradesPerSymbol: number;
  primeAdaptationEnabled: boolean;
}

/** Mirrors configs/modes/<mode>.json — the files the C++ engine reads. */
const SHIPPED: Record<ModeName, { description: string } & ModeDraft> = {
  LOW: {
    description: "Conservative: strongest confirmation, fewer trades.",
    minSignalStrength: 0.65, minPredictionConfidence: 0.6, maxUncertainty: 0.6,
    targetPositionFraction: 0.05, tradeCooldownTicks: 25, requireTrendAgreement: true,
    allowMeanReversionTrades: false, maxTradesPerSymbol: 20, primeAdaptationEnabled: false,
  },
  BALANCED: {
    description: "Balanced: trend, volume and volatility with moderate confirmation.",
    minSignalStrength: 0.5, minPredictionConfidence: 0.5, maxUncertainty: 0.75,
    targetPositionFraction: 0.1, tradeCooldownTicks: 10, requireTrendAgreement: true,
    allowMeanReversionTrades: true, maxTradesPerSymbol: 60, primeAdaptationEnabled: false,
  },
  HIGH: {
    description: "Aggressive: weaker gates, more opportunities; global loss limits still bind.",
    minSignalStrength: 0.35, minPredictionConfidence: 0.4, maxUncertainty: 0.9,
    targetPositionFraction: 0.18, tradeCooldownTicks: 3, requireTrendAgreement: false,
    allowMeanReversionTrades: true, maxTradesPerSymbol: 200, primeAdaptationEnabled: false,
  },
  PRIME: {
    description: "Advanced: technicals + prediction + volatility + regime, bounded adaptation.",
    minSignalStrength: 0.45, minPredictionConfidence: 0.45, maxUncertainty: 0.8,
    targetPositionFraction: 0.12, tradeCooldownTicks: 6, requireTrendAgreement: true,
    allowMeanReversionTrades: true, maxTradesPerSymbol: 120, primeAdaptationEnabled: true,
  },
};

interface Props {
  activeMode: ModeName;
}

export default function ModePanel({ activeMode }: Props) {
  const [mode, setMode] = useState<ModeName>(activeMode);
  const [draft, setDraft] = useState<ModeDraft>(SHIPPED[activeMode]);

  useEffect(() => {
    setMode(activeMode);
    setDraft({ ...SHIPPED[activeMode] });
  }, [activeMode]);

  const pick = (m: ModeName) => {
    setMode(m);
    setDraft({ ...SHIPPED[m] });
  };

  const set = <K extends keyof ModeDraft>(key: K, value: ModeDraft[K]) =>
    setDraft((d) => ({ ...d, [key]: value }));

  const download = () => {
    const payload = {
      schema_version: 1,
      mode,
      description: SHIPPED[mode].description,
      min_signal_strength: draft.minSignalStrength,
      min_prediction_confidence: draft.minPredictionConfidence,
      max_uncertainty: draft.maxUncertainty,
      target_position_fraction: draft.targetPositionFraction,
      trade_cooldown_ticks: draft.tradeCooldownTicks,
      require_trend_agreement: draft.requireTrendAgreement,
      allow_mean_reversion_trades: draft.allowMeanReversionTrades,
      max_trades_per_symbol: draft.maxTradesPerSymbol,
      prime_adaptation_enabled: draft.primeAdaptationEnabled,
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${mode.toLowerCase()}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <section className="card">
      <h2>
        Simulation mode{" "}
        <span className="mode-badge">active run: {activeMode}</span>
      </h2>
      <div className="mode-tabs" role="tablist" aria-label="Simulation modes">
        {(Object.keys(SHIPPED) as ModeName[]).map((m) => (
          <button
            key={m}
            role="tab"
            aria-selected={mode === m}
            className={mode === m ? "mode-tab active" : "mode-tab"}
            onClick={() => pick(m)}
          >
            {m}
          </button>
        ))}
      </div>
      <p className="hint">{SHIPPED[mode].description}</p>

      <label className="slider-row">
        <span>Min signal strength ({draft.minSignalStrength.toFixed(2)})</span>
        <input type="range" min={0.1} max={0.9} step={0.01} value={draft.minSignalStrength}
          onChange={(e) => set("minSignalStrength", Number(e.target.value))} />
      </label>
      <label className="slider-row">
        <span>Target position / equity ({(draft.targetPositionFraction * 100).toFixed(0)}%)</span>
        <input type="range" min={0.02} max={0.3} step={0.01} value={draft.targetPositionFraction}
          onChange={(e) => set("targetPositionFraction", Number(e.target.value))} />
      </label>
      <label className="slider-row">
        <span>Cooldown ticks ({draft.tradeCooldownTicks})</span>
        <input type="range" min={0} max={60} step={1} value={draft.tradeCooldownTicks}
          onChange={(e) => set("tradeCooldownTicks", Number(e.target.value))} />
      </label>
      <label className="slider-row">
        <span>Max uncertainty ({draft.maxUncertainty.toFixed(2)})</span>
        <input type="range" min={0.2} max={1} step={0.01} value={draft.maxUncertainty}
          onChange={(e) => set("maxUncertainty", Number(e.target.value))} />
      </label>

      <button className="btn" onClick={download}>
        Download {mode.toLowerCase()}.json
      </button>
      <p className="hint">
        Controls edit a draft config. Save it to <code>configs/modes/{mode.toLowerCase()}.json</code>{" "}
        and rerun <code>scripts/run_pipeline.py --mode {mode.toLowerCase()}</code> — the dashboard
        always reflects the last engine run.
      </p>
    </section>
  );
}
