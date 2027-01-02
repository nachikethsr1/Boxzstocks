import type { LoadResult, SimulationState } from "./types";

const REQUIRED_KEYS = [
  "schema_version",
  "mode",
  "cash",
  "equity",
  "positions",
  "trades",
  "symbols",
  "risk",
  "stats",
] as const;

/**
 * Fetch the engine snapshot served at /state.json (generated into public/
 * by scripts/run_pipeline.py). Absence is reported honestly — the dashboard
 * never fabricates a portfolio.
 */
export async function fetchState(): Promise<LoadResult> {
  let response: Response;
  try {
    response = await fetch("/state.json", { cache: "no-store" });
  } catch {
    return {
      status: "missing",
      message:
        "Could not reach /state.json. Run `python3 scripts/run_pipeline.py` to generate a simulation state.",
    };
  }
  if (!response.ok) {
    return {
      status: "missing",
      message: `No simulation state found (HTTP ${response.status}). Run \`python3 scripts/run_pipeline.py\` first.`,
    };
  }
  let data: unknown;
  try {
    data = await response.json();
  } catch {
    return { status: "invalid", message: "/state.json is not valid JSON." };
  }
  const obj = data as Record<string, unknown>;
  for (const key of REQUIRED_KEYS) {
    if (!(key in obj)) {
      return { status: "invalid", message: `/state.json is missing required field '${key}'.` };
    }
  }
  return { status: "ok", state: data as SimulationState };
}

export const fmtUsd = (v: number, digits = 2): string =>
  v.toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });

export const fmtNum = (v: number, digits = 2): string =>
  v.toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });

export const fmtPct = (v: number, digits = 2): string =>
  `${v >= 0 ? "+" : ""}${v.toFixed(digits)}%`;

export const pnlClass = (v: number): string => (v > 0 ? "pos" : v < 0 ? "neg" : "");
