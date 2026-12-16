export type KeyRoot =
  | "C" | "C#" | "Db" | "D" | "D#" | "Eb" | "E"
  | "F" | "F#" | "Gb" | "G" | "G#" | "Ab" | "A" | "A#" | "Bb" | "B";

export type ModeName =
  | "major_pentatonic"
  | "minor_pentatonic"
  | "blues"
  | "phrygian_dominant"
  | "lydian_dominant"
  | "locrian"
  | "melodic_minor"
  | "whole_tone"
  | "diminished"
  | "altered"
  | "ionian"
  | "dorian"
  | "phrygian"
  | "lydian"
  | "mixolydian"
  | "aeolian"
  | "harmonic_minor";

export type LayerName = "calm" | "exploration" | "combat";
export type TrackRole = "pad_chords" | "bass" | "lead_motif" | "percussion" | "keys" | "arp";
export type MutationOperation = "infill_bars" | "regenerate_track" | "reharmonize" | "mutate_rhythm";

export interface TimeSignatureSpec {
  numerator: number;
  denominator: 2 | 4 | 8 | 16;
  grouping: number[];
  pulse_unit: "denominator";
}

export interface ChordEvent {
  beat: number;
  symbol: string;
}

export interface BarSpec {
  bar_index: number;
  section: string;
  chords: ChordEvent[];
  tension: number;
  cadence_hint: string | null;
}

export interface TrackSpec {
  id: string;
  role: TrackRole;
  active_layers: LayerName[];
  gm_program: number | null;
  is_drum: boolean;
  pitch_range: [number, number];
  density: number;
  polyphony: number;
  locked: boolean;
}

export interface MutationSpec {
  parent_generation_id: string | null;
  seed: number | null;
  operation: MutationOperation | null;
  target_tracks: string[];
  target_bars: number[];
  preserve_harmony: boolean;
  temperature: number;
}

export interface Blueprint {
  schema_version: "1.1";
  meta: {
    prompt: string;
    seed: number;
    tags: string[];
  };
  global: {
    tempo_bpm: number;
    time_signature: TimeSignatureSpec;
    key_root: KeyRoot;
    mode: ModeName;
    num_bars: number;
    seamless_loop: boolean;
    harmonic_spice: number;
    swing: number;
  };
  bars: BarSpec[];
  tracks: TrackSpec[];
  mutation: MutationSpec;
}

export interface AntiClicheReport {
  is_cliche: boolean;
  matched_patterns: string[];
  novelty_score: number;
  plain_triad_ratio: number;
  applied_upgrade: boolean;
}

export interface PlanRequest {
  prompt: string;
  key_root: KeyRoot;
  mode: ModeName;
  numerator: number;
  denominator: 2 | 4 | 8 | 16;
  grouping: number[];
  tempo_bpm: number;
  num_bars: number;
  harmonic_spice: number;
  seamless_loop: boolean;
  swing: number;
}

export interface PlanResponse {
  blueprint: Blueprint;
  anti_cliche: AntiClicheReport;
  planner_source: "openai" | "theory_fallback";
}

export interface NoteEvent {
  pitch: number;
  start_tick: number;
  duration_tick: number;
  velocity: number;
}

export interface TrackEvents {
  track_id: string;
  gm_program: number | null;
  is_drum: boolean;
  active_layers: LayerName[];
  notes: NoteEvent[];
}

export interface CandidateScores {
  harmonic_consistency: number;
  anti_cliche_score: number;
  loop_smoothness: number;
}

export interface CandidateResult {
  generation_id: string;
  parent_generation_id: string | null;
  engine_used: string;
  seed: number;
  ppq: number;
  total_ticks: number;
  scores: CandidateScores;
  midi_url: string;
  tracks: TrackEvents[];
}

export interface GenerateResponse {
  job_id: string;
  blueprint_id: string;
  candidates: CandidateResult[];
}

export interface HealthResponse {
  status: string;
  version: string;
  planner: {
    provider: string;
    model: string;
    openai_configured: boolean;
  };
  engines: Record<string, boolean>;
}

export interface AccompanyResponse {
  blueprint_id: string;
  blueprint: Blueprint;
  candidate: CandidateResult;
}

export interface DawSyncEvent {
  bpm: number;
  numerator: number;
  denominator: 2 | 4 | 8 | 16;
  isPlaying: boolean;
}

export type TransformMode = "instant" | "ai_polish" | "ai_regroove";
export interface TransformRequest {
 parent_generation_id:string;
 blueprint:Blueprint;
 target_key_root?:KeyRoot;
 target_mode?:ModeName;
 target_time_signature?:TimeSignatureSpec;
 transform_mode?:TransformMode;
 engine?:"auto"|"hybrid"|"midigpt"|"midirwkv";
}
export interface TransformResponse { blueprint_id:string; blueprint:Blueprint; candidate:CandidateResult }
