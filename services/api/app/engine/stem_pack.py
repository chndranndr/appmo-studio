"""Vertical Layering Stem-Pack Builder (V1 / Phase 3).

Generates harmonically locked multi-file MIDI packs (`_calm.mid`, `_exploration.mid`,
`_combat.mid`) plus a `manifest.json` ready for FMOD/Wwise adaptive game audio.
"""

from __future__ import annotations

import io
import json
import zipfile

from symusic import Score

from app.schemas.blueprint import Blueprint, LayerName

LAYERS: tuple[LayerName, ...] = ("calm", "exploration", "combat")


def filter_score_for_layer(
    score: Score,
    track_layers: dict[str, list[LayerName]],
    layer: LayerName,
) -> Score:
    """Return a clean SMF Type 1 Score containing only tracks active in `layer`.

    Preserves tempo, time signature, and ticks_per_quarter identically across layers
    so FMOD/Wwise vertical remixing stays phase- and bar-locked.
    """
    layer_score = Score(score.ticks_per_quarter or 480)
    for tempo in score.tempos:
        layer_score.tempos.append(tempo.copy())
    for ts in score.time_signatures:
        layer_score.time_signatures.append(ts.copy())

    for tr in score.tracks:
        allowed = track_layers.get(tr.name, ["calm", "exploration", "combat"])
        if layer in allowed:
            layer_score.tracks.append(tr.copy())

    return layer_score


def build_stem_pack_zip(
    *,
    generation_id: str,
    score: Score,
    blueprint: Blueprint | None = None,
    tracks_meta: list[dict] | None = None,
) -> bytes:
    """Build an in-memory `.zip` archive with `_calm.mid`, `_exploration.mid`, `_combat.mid` + `manifest.json`."""
    track_layers: dict[str, list[LayerName]] = {}
    if blueprint is not None:
        for t in blueprint.tracks:
            track_layers[t.id] = list(t.active_layers)
    elif tracks_meta is not None:
        for t in tracks_meta:
            tid = str(t.get("track_id", ""))
            if tid:
                track_layers[tid] = list(t.get("active_layers", ["calm", "exploration", "combat"]))

    ppq = score.ticks_per_quarter or 480
    tempo_bpm = (
        blueprint.global_.tempo_bpm
        if blueprint is not None
        else (round(score.tempos[0].qpm, 2) if score.tempos else 120.0)
    )
    ts_dict = (
        blueprint.global_.time_signature.model_dump()
        if blueprint is not None
        else {
            "numerator": score.time_signatures[0].numerator if score.time_signatures else 4,
            "denominator": score.time_signatures[0].denominator if score.time_signatures else 4,
        }
    )
    num_bars = blueprint.global_.num_bars if blueprint is not None else 8
    total_ticks = (
        num_bars * blueprint.global_.time_signature.ticks_per_bar(ppq)
        if blueprint is not None
        else max((int(n.time) + int(n.duration) for tr in score.tracks for n in tr.notes), default=ppq * 16)
    )

    manifest: dict = {
        "schema_version": "1.1",
        "generation_id": generation_id,
        "format": "fmod_wwise_vertical_stem_pack",
        "ppq": ppq,
        "tempo_bpm": tempo_bpm,
        "time_signature": ts_dict,
        "num_bars": num_bars,
        "total_ticks": total_ticks,
        "seamless_loop": blueprint.global_.seamless_loop if blueprint is not None else True,
        "key": (
            f"{blueprint.global_.key_root} {blueprint.global_.mode}"
            if blueprint is not None
            else "unknown"
        ),
        "layers": {},
    }

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for layer in LAYERS:
            layer_score = filter_score_for_layer(score, track_layers, layer)
            filename = f"appmo_{generation_id}_{layer}.mid"
            midi_bytes = layer_score.dumps_midi()
            zf.writestr(filename, midi_bytes)
            manifest["layers"][layer] = {
                "filename": filename,
                "tracks": [tr.name for tr in layer_score.tracks],
                "note_count": sum(len(tr.notes) for tr in layer_score.tracks),
            }

        zf.writestr("manifest.json", json.dumps(manifest, indent=2))

    return buf.getvalue()
