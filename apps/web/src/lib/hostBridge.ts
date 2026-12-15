import { resolveMidiUrl, resolveStemPackUrl } from "./apiClient";
import type { DawSyncEvent } from "./types";

type JuceEventToken = unknown;

declare global {
  interface Window {
    __JUCE__?: {
      backend?: {
        emitEvent: (eventName: string, payload: unknown) => void;
        addEventListener?: (
          eventName: string,
          listener: (payload: unknown) => void,
        ) => JuceEventToken;
        removeEventListener?: (token: JuceEventToken) => void;
      };
    };
  }
}

export function isJuceHost(): boolean {
  return Boolean(window.__JUCE__?.backend?.emitEvent);
}

/**
 * Subscribe to DAW transport updates (`bpm`, `numerator`, `denominator`, `isPlaying`)
 * emitted by the JUCE 8 `AudioPlayHead` bridge.
 */
export function subscribeDawSync(callback: (ev: DawSyncEvent) => void): () => void {
  const backend = window.__JUCE__?.backend;
  if (!backend?.addEventListener) {
    return () => {};
  }
  const token = backend.addEventListener("dawSync", (payload: unknown) => {
    if (!payload || typeof payload !== "object") return;
    const raw = payload as Record<string, unknown>;
    const bpm = Number(raw.bpm);
    const numerator = Number(raw.numerator);
    const denominator = Number(raw.denominator);
    if (
      Number.isFinite(bpm) &&
      Number.isFinite(numerator) &&
      (denominator === 2 || denominator === 4 || denominator === 8 || denominator === 16)
    ) {
      callback({
        bpm: Math.max(40, Math.min(240, Math.round(bpm))),
        numerator: Math.max(2, Math.min(16, Math.round(numerator))),
        denominator,
        isPlaying: Boolean(raw.isPlaying),
      });
    }
  });
  backend.emitEvent("requestDawSync", {});
  return () => {
    backend.removeEventListener?.(token);
  };
}

function triggerBrowserDownload(blob: Blob, filename: string): void {
  const objectUrl = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = objectUrl;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(objectUrl);
}

/**
 * Unified export / drag-and-drop bridge.
 * - In Web MVP: downloads a clean SMF Type 1 `.mid` file.
 * - In V1 JUCE 8 VST3/AU WebView: emits `startMidiDrag` to C++ `performExternalDragDropOfFiles`.
 */
export async function exportMidiFile(generationId: string, midiUrl: string): Promise<void> {
  if (isJuceHost()) {
    window.__JUCE__?.backend?.emitEvent("startMidiDrag", {
      generationId,
      midiUrl: resolveMidiUrl(midiUrl),
    });
    return;
  }

  const res = await fetch(resolveMidiUrl(midiUrl));
  if (!res.ok) {
    throw new Error(`Failed to download MIDI (${res.status})`);
  }
  const blob = await res.blob();
  triggerBrowserDownload(blob, `appmo_${generationId}.mid`);
}

/**
 * Explicit "Export to Disk" fallback for DAWs where external DnD is restricted.
 */
export async function exportMidiToDisk(generationId: string, midiUrl: string): Promise<void> {
  if (isJuceHost()) {
    window.__JUCE__?.backend?.emitEvent("exportToDisk", {
      generationId,
      midiUrl: resolveMidiUrl(midiUrl),
    });
    return;
  }
  await exportMidiFile(generationId, midiUrl);
}

/**
 * Export harmonically locked FMOD/Wwise Vertical Layering stem pack (.zip).
 */
export async function exportStemPack(generationId: string): Promise<void> {
  const res = await fetch(resolveStemPackUrl(generationId));
  if (!res.ok) {
    throw new Error(`Failed to export stem pack (${res.status})`);
  }
  const blob = await res.blob();
  triggerBrowserDownload(blob, `appmo_${generationId}_stem_pack.zip`);
}
