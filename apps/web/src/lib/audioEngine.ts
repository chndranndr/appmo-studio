import { WorkletSynthesizer } from "spessasynth_lib";
import workletUrl from "spessasynth_lib/dist/spessasynth_processor.min.js?url";
import type { CandidateResult, TrackEvents } from "./types";

export type SoundPreset = "indie_rhodes" | "analog_pad" | "chiptune_fm";
export type AudioBackendMode = "spessasynth_sf3" | "webaudio_fallback";

function midiToFreq(midi: number): number {
  return 440 * Math.pow(2, (midi - 69) / 12);
}

/**
 * Low-latency gapless loop playback engine for APPMO Studio.
 * Uses SpessaSynth AudioWorklet (.sf3/.sf2 SoundFont) when a soundbank is loaded,
 * with seamless fallback to a built-in Web Audio synth so preview always works offline.
 */
export class StudioAudioEngine {
  private ctx: AudioContext | null = null;
  private masterGain: GainNode | null = null;
  private workletSynth: WorkletSynthesizer | null = null;
  private workletRegistered = false;
  private soundFontLoaded = false;
  private soundFontName: string | null = null;
  private activeTimeouts: number[] = [];
  private isPlaying = false;
  private candidate: CandidateResult | null = null;
  private tempoBpm = 108;
  private preset: SoundPreset = "indie_rhodes";
  private mutedTracks = new Set<string>();

  private timerId: number | null = null;
  private rafId: number | null = null;
  private loopStartCtxTime = 0;
  private lastScheduledTick = -1;
  private onTickCallback: ((tick: number) => void) | null = null;

  getBackendMode(): AudioBackendMode {
    return this.soundFontLoaded && this.workletSynth ? "spessasynth_sf3" : "webaudio_fallback";
  }

  getSoundFontName(): string | null {
    return this.soundFontName;
  }

  async loadSoundFontBuffer(buffer: ArrayBuffer, label = "custom.sf3"): Promise<boolean> {
    const ctx = this.ensureContext();
    if (!ctx.audioWorklet) return false;
    if (!this.workletRegistered) {
      await ctx.audioWorklet.addModule(workletUrl);
      this.workletRegistered = true;
    }
    if (!this.workletSynth) {
      this.workletSynth = new WorkletSynthesizer(ctx);
      await this.workletSynth.isReady;
      if (this.masterGain) {
        this.workletSynth.connect(this.masterGain);
      }
    }
    await this.workletSynth.soundBankManager.addSoundBank(buffer, "main");
    this.soundFontLoaded = true;
    this.soundFontName = label;
    return true;
  }

  async tryLoadDefaultSoundFont(url = "./soundfonts/default.sf3"): Promise<boolean> {
    try {
      const res = await fetch(url);
      if (!res.ok) return false;
      const contentType = res.headers.get("content-type") ?? "";
      if (contentType.includes("text/html")) return false;
      const buf = await res.arrayBuffer();
      if (buf.byteLength < 64) return false;
      return await this.loadSoundFontBuffer(buf, url.split("/").pop() ?? "default.sf3");
    } catch {
      return false;
    }
  }

  private ensureContext(): AudioContext {
    if (!this.ctx) {
      this.ctx = new AudioContext();
      this.masterGain = this.ctx.createGain();
      this.masterGain.gain.value = 0.72;
      this.masterGain.connect(this.ctx.destination);
    }
    if (this.ctx.state === "suspended") {
      void this.ctx.resume();
    }
    return this.ctx;
  }

  setPreset(preset: SoundPreset): void {
    this.preset = preset;
  }

  setMutedTracks(muted: Set<string>): void {
    this.mutedTracks = new Set(muted);
  }

  onPlayheadTick(cb: (tick: number) => void): void {
    this.onTickCallback = cb;
  }

  start(candidate: CandidateResult, tempoBpm: number): void {
    this.stop();
    const ctx = this.ensureContext();
    this.candidate = candidate;
    this.tempoBpm = tempoBpm;
    this.isPlaying = true;
    this.loopStartCtxTime = ctx.currentTime + 0.04;
    this.lastScheduledTick = -1;

    this.timerId = window.setInterval(() => this.schedulerTick(), 25);
    const animate = () => {
      if (!this.isPlaying || !this.ctx || !this.candidate) return;
      const tick = this.getCurrentTick();
      this.onTickCallback?.(tick);
      this.rafId = window.requestAnimationFrame(animate);
    };
    this.rafId = window.requestAnimationFrame(animate);
  }

  updateCandidateLive(candidate: CandidateResult, tempoBpm: number): void {
    if (this.isPlaying && candidate.total_ticks !== this.candidate?.total_ticks) {
      this.start(candidate, tempoBpm);
      return;
    }
    this.candidate = candidate;
    this.tempoBpm = tempoBpm;
  }

  stop(): void {
    this.isPlaying = false;
    if (this.timerId !== null) {
      window.clearInterval(this.timerId);
      this.timerId = null;
    }
    if (this.rafId !== null) {
      window.cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
    for (const id of this.activeTimeouts) {
      window.clearTimeout(id);
    }
    this.activeTimeouts = [];
    this.workletSynth?.stopAll(true);
    this.onTickCallback?.(0);
  }

  getPlaying(): boolean {
    return this.isPlaying;
  }

  private ticksPerSecond(): number {
    const ppq = this.candidate?.ppq ?? 480;
    return (this.tempoBpm / 60) * ppq;
  }

  private getCurrentTick(): number {
    if (!this.ctx || !this.candidate) return 0;
    const elapsed = Math.max(0, this.ctx.currentTime - this.loopStartCtxTime);
    const totalTicks = this.candidate.total_ticks;
    const rawTick = Math.floor(elapsed * this.ticksPerSecond());
    return rawTick % totalTicks;
  }

  private schedulerTick(): void {
    if (!this.isPlaying || !this.ctx || !this.candidate) return;
    const tps = this.ticksPerSecond();
    const totalTicks = this.candidate.total_ticks;
    const lookaheadSec = 0.12;
    const now = this.ctx.currentTime;

    // Advance loop epoch cleanly on wrap-around
    const loopDurationSec = totalTicks / tps;
    while (now - this.loopStartCtxTime >= loopDurationSec) {
      this.loopStartCtxTime += loopDurationSec;
      this.lastScheduledTick = -1;
    }

    const windowEndTick = Math.min(
      totalTicks,
      Math.floor((now + lookaheadSec - this.loopStartCtxTime) * tps),
    );
    const windowStartTick = this.lastScheduledTick + 1;
    if (windowEndTick < windowStartTick) return;

    for (const track of this.candidate.tracks) {
      if (this.mutedTracks.has(track.track_id)) continue;
      for (const note of track.notes) {
        if (note.start_tick >= windowStartTick && note.start_tick <= windowEndTick) {
          const when = this.loopStartCtxTime + note.start_tick / tps;
          const durSec = Math.max(0.03, note.duration_tick / tps);
          this.triggerNote(track, note.pitch, when, durSec, note.velocity / 127);
        }
      }
    }

    this.lastScheduledTick = windowEndTick;
  }

  private triggerNote(
    track: TrackEvents,
    pitch: number,
    when: number,
    durSec: number,
    vel: number,
  ): void {
    if (!this.ctx || !this.masterGain) return;
    const ctx = this.ctx;

    if (this.soundFontLoaded && this.workletSynth) {
      const synth = this.workletSynth;
      const channel = track.is_drum
        ? 9
        : track.track_id === "chords"
          ? 0
          : track.track_id === "bass"
            ? 1
            : 2;
      if (!track.is_drum && track.gm_program !== null) {
        synth.programChange(channel, track.gm_program);
      }
      const midiVel = Math.max(1, Math.min(127, Math.round(vel * 127)));
      const delayMs = Math.max(0, Math.round((when - ctx.currentTime) * 1000));
      const offMs = delayMs + Math.max(30, Math.round(durSec * 1000));
      const onId = window.setTimeout(() => {
        if (this.isPlaying) synth.noteOn(channel, pitch, midiVel);
      }, delayMs);
      const offId = window.setTimeout(() => {
        synth.noteOff(channel, pitch);
      }, offMs);
      this.activeTimeouts.push(onId, offId);
      return;
    }

    if (track.is_drum) {
      this.triggerDrum(pitch, when, vel);
      return;
    }

    const osc = ctx.createOscillator();
    const filter = ctx.createBiquadFilter();
    const gain = ctx.createGain();
    const freq = midiToFreq(pitch);

    if (track.track_id === "bass") {
      osc.type = this.preset === "chiptune_fm" ? "square" : "triangle";
      osc.frequency.setValueAtTime(freq, when);
      filter.type = "lowpass";
      filter.frequency.setValueAtTime(520, when);
      gain.gain.setValueAtTime(0.001, when);
      gain.gain.linearRampToValueAtTime(vel * 0.34, when + 0.012);
      gain.gain.exponentialRampToValueAtTime(0.001, when + durSec + 0.08);
    } else if (track.track_id === "chords") {
      osc.type = this.preset === "chiptune_fm" ? "triangle" : "sawtooth";
      osc.frequency.setValueAtTime(freq, when);
      filter.type = "lowpass";
      filter.frequency.setValueAtTime(this.preset === "analog_pad" ? 1100 : 1650, when);
      gain.gain.setValueAtTime(0.001, when);
      gain.gain.linearRampToValueAtTime(vel * 0.13, when + 0.04);
      gain.gain.exponentialRampToValueAtTime(0.001, when + durSec + 0.18);
    } else {
      // Lead motif (Felt Rhodes / Analog / Chiptune)
      osc.type = this.preset === "chiptune_fm" ? "square" : "sine";
      osc.frequency.setValueAtTime(freq, when);
      filter.type = "lowpass";
      filter.frequency.setValueAtTime(this.preset === "chiptune_fm" ? 2800 : 2400, when);
      gain.gain.setValueAtTime(0.001, when);
      gain.gain.linearRampToValueAtTime(vel * 0.24, when + 0.008);
      gain.gain.exponentialRampToValueAtTime(vel * 0.09, when + Math.min(0.18, durSec));
      gain.gain.exponentialRampToValueAtTime(0.001, when + durSec + 0.12);
    }

    osc.connect(filter);
    filter.connect(gain);
    gain.connect(this.masterGain);
    osc.start(when);
    osc.stop(when + durSec + 0.2);
  }

  private triggerDrum(pitch: number, when: number, vel: number): void {
    if (!this.ctx || !this.masterGain) return;
    const ctx = this.ctx;

    if (pitch === 36) {
      // Kick
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(140, when);
      osc.frequency.exponentialRampToValueAtTime(42, when + 0.11);
      gain.gain.setValueAtTime(vel * 0.55, when);
      gain.gain.exponentialRampToValueAtTime(0.001, when + 0.16);
      osc.connect(gain);
      gain.connect(this.masterGain);
      osc.start(when);
      osc.stop(when + 0.18);
      return;
    }

    // Noise burst for snare / rim / hi-hat
    const bufferSize = Math.floor(ctx.sampleRate * 0.09);
    const buffer = ctx.createBuffer(1, bufferSize, ctx.sampleRate);
    const data = buffer.getChannelData(0);
    for (let i = 0; i < bufferSize; i++) {
      data[i] = Math.random() * 2 - 1;
    }
    const noise = ctx.createBufferSource();
    noise.buffer = buffer;

    const filter = ctx.createBiquadFilter();
    const gain = ctx.createGain();

    if (pitch === 38 || pitch === 37 || pitch === 39) {
      // Snare / Rim
      filter.type = "bandpass";
      filter.frequency.setValueAtTime(pitch === 37 ? 1800 : 1200, when);
      gain.gain.setValueAtTime(vel * 0.28, when);
      gain.gain.exponentialRampToValueAtTime(0.001, when + 0.11);
    } else {
      // Closed / Open Hi-Hat
      filter.type = "highpass";
      filter.frequency.setValueAtTime(7500, when);
      const decay = pitch === 46 ? 0.12 : 0.045;
      gain.gain.setValueAtTime(vel * 0.16, when);
      gain.gain.exponentialRampToValueAtTime(0.001, when + decay);
    }

    noise.connect(filter);
    filter.connect(gain);
    gain.connect(this.masterGain);
    noise.start(when);
  }
}

export const studioAudio = new StudioAudioEngine();
