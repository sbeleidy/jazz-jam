"""Zero-dependency Standard MIDI File (.mid) and WAV audio export for committed ReTiCo jazz IUs."""

from __future__ import annotations

import array
import math
import os
import random
import struct
import wave

_TICKS_PER_BEAT = 480


def _encode_vlq(value: int) -> bytes:
    """Encode a non-negative integer as a MIDI Variable-Length Quantity."""
    value = max(0, int(value))
    out = [value & 0x7F]
    value >>= 7
    while value:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    return bytes(reversed(out))


def _build_track(events: list[tuple[int, bytes]]) -> bytes:
    """Sort absolute-tick MIDI events and serialize into an MTrk chunk."""
    sorted_events = sorted(events, key=lambda item: item[0])
    body = bytearray()
    last_tick = 0
    for abs_tick, payload in sorted_events:
        delta = max(0, abs_tick - last_tick)
        body.extend(_encode_vlq(delta))
        body.extend(payload)
        last_tick = abs_tick
    # End of Track meta-event
    body.extend(b"\x00\xFF\x2F\x00")
    return b"MTrk" + struct.pack(">I", len(body)) + bytes(body)


def _program_change(channel: int, program: int) -> bytes:
    return bytes([0xC0 | (channel & 0x0F), program & 0x7F])


def _note_on(channel: int, pitch: int, velocity: int) -> bytes:
    return bytes([0x90 | (channel & 0x0F), pitch & 0x7F, velocity & 0x7F])


def _note_off(channel: int, pitch: int) -> bytes:
    return bytes([0x80 | (channel & 0x0F), pitch & 0x7F, 0])


def export_session_midi(recorder, output_path: str, bpm: float = 136.0) -> str:
    """Export committed Bass, Soloist, Comping, and Drums IUs into a 4-track Standard MIDI File."""
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    us_per_beat = int(round(60_000_000 / max(40.0, bpm)))
    tempo_meta = b"\xFF\x51\x03" + struct.pack(">I", us_per_beat)[1:]

    # Track 0 (Channel 0): Acoustic Bass (GM Program 32)
    bass_events: list[tuple[int, bytes]] = [(0, tempo_meta), (0, _program_change(0, 32))]
    for b in recorder.committed_bass:
        start = (b.bar * 4 + b.beat) * _TICKS_PER_BEAT
        end = start + int(_TICKS_PER_BEAT * 0.92)
        bass_events.append((start, _note_on(0, b.pitch, b.velocity)))
        bass_events.append((end, _note_off(0, b.pitch)))

    # Track 1 (Channel 1): Tenor Sax Soloist (GM Program 66)
    solo_events: list[tuple[int, bytes]] = [(0, _program_change(1, 66))]
    for s in recorder.committed_solo:
        if s.is_rest:
            continue
        # Subtle swing micro-timing offset on offbeats
        swing_offset = int(_TICKS_PER_BEAT * 0.08) if s.beat in (1, 3) else 0
        start = (s.bar * 4 + s.beat) * _TICKS_PER_BEAT + swing_offset
        end = start + int(_TICKS_PER_BEAT * max(0.35, s.duration_beats * 0.85))
        solo_events.append((start, _note_on(1, s.pitch, s.velocity)))
        solo_events.append((end, _note_off(1, s.pitch)))

    # Track 2 (Channel 2): Rhodes Electric Piano Comping (GM Program 4)
    comp_events: list[tuple[int, bytes]] = [(0, _program_change(2, 4))]
    for c in recorder.committed_comping:
        start = (c.bar * 4 + c.beat) * _TICKS_PER_BEAT
        end = start + int(_TICKS_PER_BEAT * max(0.4, c.duration_beats * 0.85))
        for p in c.pitches:
            comp_events.append((start, _note_on(2, p, c.velocity)))
            comp_events.append((end, _note_off(2, p)))

    # Track 3 (Channel 9 = MIDI ch 10): Jazz Drum Kit (Ride 51, Hi-Hat Pedal 44, Kick 36, Snare 38)
    drum_events: list[tuple[int, bytes]] = []
    for t in recorder.committed_ticks:
        start = (t.bar * 4 + t.beat) * _TICKS_PER_BEAT
        # Ride cymbal on every beat + swing skip on beats 1 and 3
        drum_events.append((start, _note_on(9, 51, 74)))
        drum_events.append((start + 120, _note_off(9, 51)))
        if t.beat in (1, 3):
            drum_events.append((start, _note_on(9, 44, 68)))  # Hi-hat chick on 2 & 4
            drum_events.append((start + 100, _note_off(9, 44)))
            skip_tick = start + int(_TICKS_PER_BEAT * 0.66)
            drum_events.append((skip_tick, _note_on(9, 51, 58)))
            drum_events.append((skip_tick + 90, _note_off(9, 51)))
        if t.drum_hit == "ride_kick":
            drum_events.append((start, _note_on(9, 36, 62)))
            drum_events.append((start + 120, _note_off(9, 36)))
        elif t.drum_hit == "fill":
            drum_events.append((start + 240, _note_on(9, 38, 82)))
            drum_events.append((start + 340, _note_off(9, 38)))

    tracks = [
        _build_track(bass_events),
        _build_track(solo_events),
        _build_track(comp_events),
        _build_track(drum_events),
    ]
    header = b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks), _TICKS_PER_BEAT)
    with open(output_path, "wb") as f:
        f.write(header)
        for trk in tracks:
            f.write(trk)
    return output_path


def _midi_to_freq(midi_pitch: int) -> float:
    return 440.0 * (2.0 ** ((midi_pitch - 69) / 12.0))


def _mix_tone(
    buf: list[float],
    sample_rate: int,
    start_sec: float,
    dur_sec: float,
    freq: float,
    amp: float,
    harmonics: tuple[tuple[float, float], ...],
    decay: float,
):
    start_idx = int(start_sec * sample_rate)
    num_samples = int(dur_sec * sample_rate)
    buf_len = len(buf)
    attack = max(1, int(0.012 * sample_rate))
    for i in range(num_samples):
        idx = start_idx + i
        if idx >= buf_len:
            break
        t = i / sample_rate
        env = min(1.0, i / attack) * math.exp(-decay * t)
        val = 0.0
        for mult, weight in harmonics:
            val += weight * math.sin(2.0 * math.pi * freq * mult * t)
        buf[idx] += amp * env * val


def export_session_wav(
    recorder,
    output_path: str,
    bpm: float = 136.0,
    sample_rate: int = 22050,
) -> str:
    """Render committed ReTiCo jazz IUs to a playable 16-bit mono WAV file using pure Python."""
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    beat_sec = 60.0 / max(40.0, bpm)
    total_beats = max(4, len(recorder.committed_ticks) + 2)
    total_samples = int(total_beats * beat_sec * sample_rate)
    buf = [0.0] * total_samples

    # 1. Acoustic walking bass (warm fundamental + gentle 2nd harmonic pluck)
    for b in recorder.committed_bass:
        start = (b.bar * 4 + b.beat) * beat_sec
        _mix_tone(
            buf, sample_rate, start, beat_sec * 0.9,
            _midi_to_freq(b.pitch), amp=0.28,
            harmonics=((1.0, 0.8), (2.0, 0.25), (3.0, 0.08)), decay=2.8,
        )

    # 2. Rhodes-like comping voicings (soft bell-like overtones)
    for c in recorder.committed_comping:
        start = (c.bar * 4 + c.beat) * beat_sec
        per_note_amp = 0.14 / max(1, len(c.pitches))
        for p in c.pitches:
            _mix_tone(
                buf, sample_rate, start, beat_sec * max(0.5, c.duration_beats * 0.9),
                _midi_to_freq(p), amp=per_note_amp,
                harmonics=((1.0, 0.75), (2.0, 0.2), (4.0, 0.08)), decay=2.2,
            )

    # 3. Soloist horn-like voice (richer odd/even harmonics with swing offset)
    for s in recorder.committed_solo:
        if s.is_rest:
            continue
        swing = 0.08 * beat_sec if s.beat in (1, 3) else 0.0
        start = (s.bar * 4 + s.beat) * beat_sec + swing
        _mix_tone(
            buf, sample_rate, start, beat_sec * max(0.4, s.duration_beats * 0.85),
            _midi_to_freq(s.pitch), amp=0.24,
            harmonics=((1.0, 0.65), (2.0, 0.30), (3.0, 0.18), (5.0, 0.07)), decay=1.8,
        )

    # 4. Subtle brush/ride cymbal pulse on every beat + hi-hat chick on 2 & 4
    rng = random.Random(101)
    for t in recorder.committed_ticks:
        start = (t.bar * 4 + t.beat) * beat_sec
        start_idx = int(start * sample_rate)
        burst = int(0.045 * sample_rate)
        amp = 0.07 if t.beat in (1, 3) else 0.04
        for i in range(burst):
            idx = start_idx + i
            if idx >= total_samples:
                break
            env = math.exp(-55.0 * (i / sample_rate))
            buf[idx] += amp * env * rng.uniform(-1.0, 1.0)

    # Soft normalize and write 16-bit PCM WAV
    peak = max((abs(x) for x in buf), default=1.0)
    scale = 0.88 / peak if peak > 0.88 else 1.0
    pcm = array.array("h", (max(-32767, min(32767, int(x * scale * 32767))) for x in buf))
    with wave.open(output_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return output_path
