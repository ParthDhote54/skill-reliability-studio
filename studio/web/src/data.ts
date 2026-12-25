import { useQuery } from "@tanstack/react-query";

export type Experiment = {
  experiment: string;
  descriptions: number;
  tp: number;
  fp: number;
  fn: number;
  precision: number | null;
  recall: number | null;
  f1: number | null;
  missed_skill_rate: number | null;
  exact_match_rate: number | null;
  unmapped: number;
  resolved: number;
  regressions: number;
  median_batch_ms: number;
  p95_batch_ms: number;
  peak_python_bytes: number;
  repetitions: number;
  incremental_model_calls: number;
  incremental_tokens: number;
  incremental_usd: number;
};
export type Sample = {
  id: string;
  name: string;
  context: string;
  records: boolean;
  experiments: Experiment[];
};
export type Summary = {
  samples: Sample[];
  errors: Record<string, number>;
  taxonomy_size: number;
  public: boolean;
  modes: string[];
  reference_reviewed: number;
  local_completed: number;
};
export type Skill = {
  skill: string;
  modality: "required" | "optional";
  evidence: string;
  alternative_group?: string | null;
  note?: string | null;
};
export type LiveSkill = Skill & {
  span: { start: number; end: number } | null;
  phrase: string | null;
  source: string;
  validation: string;
};
export type Finding = { term: string; reason: string; evidence: string | null };
export type Extraction = {
  skills: LiveSkill[];
  review: Finding[];
  rejected: Finding[];
  elapsed_ms: number;
  mode: string;
  calls: number;
  tokens: number | null;
  cost_usd: number | null;
};
export type Job = {
  id: string;
  title: string;
  description: string;
  original: string;
  optimized: Skill[];
  review: Finding[];
  required: string[];
  optional: string[];
  fp: string[];
  fn: string[];
  exact: boolean;
  evidence: Skill[];
  notes: string[];
  stage?: string;
};
export type Audit = {
  jd_id: string;
  pattern: string;
  skill: string;
  original_predictions: string;
  expected: string;
  evidence: string;
  diagnosis: string;
  proposed_action: string;
  applicability: string;
  regression_risk: string;
  combined_outcome: string;
  review_notes: string;
};
export type QueueItem = { id: string; title: string; stage: string };
export type ReviewEvent = {
  version: number;
  stage: string;
  action: string;
  reviewer: string;
  comment: string;
  created: string;
  skills: Skill[];
};
export type Review = {
  id: string;
  title: string;
  description: string;
  events: ReviewEvent[];
  reference: Skill[] | null;
  notes: string[];
};
export type Document = { id: string; title: string; text: string };
export type Run = Pick<
  Extraction,
  "elapsed_ms" | "calls" | "tokens" | "cost_usd" | "mode"
> & { at: string };

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}
export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const options = {
    ...init,
    headers: { "Content-Type": "application/json", ...init.headers },
  };
  const response = await fetch("/api" + path, {
    ...options,
    signal: init.signal
      ? AbortSignal.any([init.signal, AbortSignal.timeout(55000)])
      : AbortSignal.timeout(55000),
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(
      typeof body?.detail === "string"
        ? body.detail
        : response.status === 422
          ? "Check the fields and try again."
          : "The Studio API could not complete this request.",
      response.status,
    );
  }
  return response.json() as Promise<T>;
}
export function useApi<T>(path: string, enabled = true) {
  return useQuery({
    queryKey: [path],
    queryFn: ({ signal }) => api<T>(path, { signal }),
    enabled,
  });
}
export function useSummary() {
  return useApi<Summary>("/summary");
}
export const pct = (value: number | null | undefined) =>
  value == null
    ? "—"
    : new Intl.NumberFormat("en", {
        style: "percent",
        maximumFractionDigits: 1,
      }).format(value);
export const armNames: Record<string, string> = {
  baseline: "Original baseline",
  taxonomy: "Taxonomy only",
  synonyms: "Synonym normalization",
  taxonomy_synonyms: "Normalize + filter",
  evidence: "Evidence filter",
  recall: "Recall pass",
  combined: "Combined extractor",
};
export const patternNames: Record<string, string> = {
  outside_taxonomy: "Out of taxonomy",
  unsupported_approved: "Unsupported skill",
  missed_requirement: "Missed requirement",
};
export const stageNames: Record<string, string> = {
  pending: "Pending",
  annotated: "Blind annotation saved",
  flagged: "Flagged",
  completed: "Adjudicated",
  synthetic: "Synthetic",
};
export function readRuns(): Run[] {
  try {
    return JSON.parse(sessionStorage.getItem("studio-runs") || "[]") as Run[];
  } catch {
    return [];
  }
}
export function captureRun(run: Extraction) {
  const { mode, elapsed_ms, calls, tokens, cost_usd } = run;
  try {
    sessionStorage.setItem(
      "studio-runs",
      JSON.stringify(
        [
          {
            mode,
            elapsed_ms,
            calls,
            tokens,
            cost_usd,
            at: new Date().toISOString(),
          },
          ...readRuns(),
        ].slice(0, 100),
      ),
    );
  } catch {
    /* Extraction remains available when browser storage is disabled. */
  }
}
