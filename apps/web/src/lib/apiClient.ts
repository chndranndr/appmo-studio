import type {
  AccompanyResponse, TransformRequest, TransformResponse,
  Blueprint,
  CandidateResult,
  GenerateResponse,
  HealthResponse,
  KeyRoot,
  ModeName,
  MutationSpec,
  PlanRequest,
  PlanResponse,
} from "./types";

const ENV_API_BASE = (import.meta.env.VITE_API_BASE as string | undefined)?.trim() ?? "";

function getApiBase(): string {
  if (ENV_API_BASE) return ENV_API_BASE.replace(/\/+$/, "");
  if (typeof window !== "undefined") {
    const host = window.location?.hostname ?? "";
    const hasJuceBridge = Boolean(
      (window as { __JUCE__?: { backend?: unknown } }).__JUCE__?.backend,
    );
    if (hasJuceBridge || host === "juce.backend" || window.location?.protocol === "file:") {
      return "http://127.0.0.1:8000";
    }
  }
  return "";
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${getApiBase()}${path}`, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`API ${res.status}: ${text}`);
  }
  return (await res.json()) as T;
}

export function getHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/health");
}

export function planBlueprint(payload: PlanRequest): Promise<PlanResponse> {
  return requestJson<PlanResponse>("/v1/plan", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export interface JobProgressEvent {
  job_id: string;
  stage: "queued" | "planning" | "generating" | "reranking" | "completed" | "error";
  progress: number;
  detail: string;
  result?: GenerateResponse;
}

export function generateCandidates(
  blueprint: Blueprint,
  numCandidates = 3,
): Promise<GenerateResponse> {
  return requestJson<GenerateResponse>("/v1/generate", {
    method: "POST",
    body: JSON.stringify({ blueprint, num_candidates: numCandidates, engine: "auto" }),
  });
}

export async function generateCandidatesStream(
  blueprint: Blueprint,
  numCandidates = 3,
  onProgress?: (event: JobProgressEvent) => void,
): Promise<GenerateResponse> {
  const accepted = await requestJson<{ job_id: string; status: string; events_url: string }>(
    "/v1/generate/async",
    {
      method: "POST",
      body: JSON.stringify({ blueprint, num_candidates: numCandidates, engine: "auto" }),
    },
  );

  return new Promise<GenerateResponse>((resolve, reject) => {
    const es = new EventSource(`${getApiBase()}${accepted.events_url}`);
    let settled = false;

    const handleStage = (raw: MessageEvent<string>) => {
      try {
        const parsed = JSON.parse(raw.data) as JobProgressEvent;
        onProgress?.(parsed);
        if (parsed.stage === "completed" && parsed.result) {
          settled = true;
          es.close();
          resolve(parsed.result);
        } else if (parsed.stage === "error") {
          settled = true;
          es.close();
          reject(new Error(parsed.detail || "Generation job failed."));
        }
      } catch (err) {
        settled = true;
        es.close();
        reject(err instanceof Error ? err : new Error("Invalid SSE payload"));
      }
    };

    for (const stage of ["queued", "planning", "generating", "reranking", "completed", "error"]) {
      es.addEventListener(stage, handleStage as EventListener);
    }

    es.onerror = () => {
      if (settled) return;
      settled = true;
      es.close();
      // Fallback to REST job status fetch if SSE drops
      requestJson<{ done: boolean; error?: string; result?: GenerateResponse }>(
        `/v1/jobs/${accepted.job_id}`,
      )
        .then((status) => {
          if (status.result) resolve(status.result);
          else reject(new Error(status.error || "SSE connection interrupted."));
        })
        .catch(reject);
    };
  });
}

export function mutateCandidate(
  blueprint: Blueprint,
  mutation: MutationSpec,
): Promise<CandidateResult> {
  return requestJson<CandidateResult>("/v1/mutate", {
    method: "POST",
    body: JSON.stringify({ blueprint, mutation, engine: "auto" }),
  });
}

export function logFeedback(params: {
  blueprint: Blueprint;
  chosen_generation_id: string;
  rejected_generation_ids: string[];
  event_type: "export" | "mutate" | "favorite";
}): Promise<{ feedback_id: string; logged: boolean }> {
  return requestJson("/v1/feedback", {
    method: "POST",
    body: JSON.stringify(params),
  });
}

export function getFeedbackStats(): Promise<{ total_preference_pairs: number }> {
  return requestJson("/v1/feedback/stats");
}

export function resolveMidiUrl(midiUrl: string): string {
  return `${getApiBase()}${midiUrl}`;
}

export function resolveStemPackUrl(generationId: string): string {
  return `${getApiBase()}/v1/generations/${generationId}/stem-pack`;
}

export async function accompanyMidi(
  file: File,
  options?: {
    prompt?: string;
    key_root?: KeyRoot;
    mode?: ModeName;
    harmonic_spice?: number;
    seamless_loop?: boolean;
  },
): Promise<AccompanyResponse> {
  const form = new FormData();
  form.append("file", file);
  if (options?.prompt) form.append("prompt", options.prompt);
  if (options?.key_root) form.append("key_root", options.key_root);
  if (options?.mode) form.append("mode", options.mode);
  if (options?.harmonic_spice !== undefined) {
    form.append("harmonic_spice", String(options.harmonic_spice));
  }
  if (options?.seamless_loop !== undefined) {
    form.append("seamless_loop", String(options.seamless_loop));
  }

  const res = await fetch(`${getApiBase()}/v1/accompany`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`API ${res.status}: ${text}`);
  }
  return (await res.json()) as AccompanyResponse;
}

export function transformCandidate(payload:TransformRequest) {
 return requestJson<TransformResponse>("/v1/transform",{method:"POST",body:JSON.stringify(payload)});
}
