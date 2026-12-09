"""Jazz music theory primitives: chords, guide tones, Lead Sheets, and harmonic scoring."""

from __future__ import annotations

from dataclasses import dataclass
import re

_NOTE_TO_PC = {
    "C": 0,
    "B#": 0,
    "C#": 1,
    "Db": 1,
    "D": 2,
    "D#": 3,
    "Eb": 3,
    "E": 4,
    "Fb": 4,
    "E#": 5,
    "F": 5,
    "F#": 6,
    "Gb": 6,
    "G": 7,
    "G#": 8,
    "Ab": 8,
    "A": 9,
    "A#": 10,
    "Bb": 10,
    "B": 11,
    "Cb": 11,
}

_PC_TO_NAME = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]

# Intervals relative to root: (chord tones, scale/color tones)
_QUALITY_INTERVALS = {
    "maj7": ((0, 4, 7, 11), (0, 2, 4, 6, 7, 9, 11)),  # Lydian/Ionian jazz colors (9, #11, 13)
    "7": ((0, 4, 7, 10), (0, 2, 4, 5, 7, 9, 10)),     # Mixolydian
    "m7": ((0, 3, 7, 10), (0, 2, 3, 5, 7, 9, 10)),    # Dorian
    "m7b5": ((0, 3, 6, 10), (0, 2, 3, 5, 6, 8, 10)),  # Locrian nat2
    "dim7": ((0, 3, 6, 9), (0, 2, 3, 5, 6, 8, 9, 11)),
}

_CHORD_RE = re.compile(r"^([A-G](?:#|b)?)(maj7|m7b5|m7|dim7|7)$")


@dataclass(frozen=True)
class ChordSymbol:
    """Immutable jazz chord with root, chord tones, guide tones (3rd & 7th), and scale colors."""

    name: str
    root_pc: int
    quality: str
    chord_pcs: tuple[int, ...]
    guide_tone_pcs: tuple[int, int]
    scale_pcs: tuple[int, ...]

    @classmethod
    def parse(cls, symbol: str) -> "ChordSymbol":
        match = _CHORD_RE.match(symbol.strip())
        if not match:
            raise ValueError(f"Unsupported chord symbol: {symbol!r}")
        root_str, quality = match.groups()
        root_pc = _NOTE_TO_PC[root_str]
        chord_ints, scale_ints = _QUALITY_INTERVALS[quality]
        chord_pcs = tuple((root_pc + iv) % 12 for iv in chord_ints)
        guide_tone_pcs = (chord_pcs[1], chord_pcs[3])  # 3rd and 7th
        scale_pcs = tuple((root_pc + iv) % 12 for iv in scale_ints)
        return cls(
            name=symbol.strip(),
            root_pc=root_pc,
            quality=quality,
            chord_pcs=chord_pcs,
            guide_tone_pcs=guide_tone_pcs,
            scale_pcs=scale_pcs,
        )


@dataclass(frozen=True)
class LeadSheet:
    """Minimal shared harmonic contract (the 'Lead Sheet') for a jazz jam session."""

    title: str
    chords_per_bar: tuple[ChordSymbol, ...]
    beats_per_bar: int = 4
    default_bpm: float = 132.0

    @property
    def bars(self) -> int:
        return len(self.chords_per_bar)

    def chord_at(self, bar: int, beat: int = 0) -> ChordSymbol:
        del beat  # One chord per bar in standard forms; easily extensible to half-bar grids.
        return self.chords_per_bar[bar % self.bars]

    def next_chord(self, bar: int) -> ChordSymbol:
        return self.chords_per_bar[(bar + 1) % self.bars]

    @classmethod
    def blues_in_bb(cls) -> "LeadSheet":
        progression = [
            "Bb7", "Eb7", "Bb7", "Bb7",
            "Eb7", "Eb7", "Bb7", "G7",
            "Cm7", "F7",  "Bb7", "F7",
        ]
        return cls(
            title="12-Bar Jazz Blues in Bb",
            chords_per_bar=tuple(ChordSymbol.parse(c) for c in progression),
            beats_per_bar=4,
            default_bpm=136.0,
        )

    @classmethod
    def ii_v_i_vamp(cls) -> "LeadSheet":
        progression = ["Dm7", "G7", "Cmaj7", "Cmaj7", "Fm7", "Bb7", "Ebmaj7", "A7"]
        return cls(
            title="8-Bar Modulating ii-V-I Cycle",
            chords_per_bar=tuple(ChordSymbol.parse(c) for c in progression),
            beats_per_bar=4,
            default_bpm=140.0,
        )


def is_guide_tone(midi_pitch: int, chord: ChordSymbol) -> bool:
    """Return True if midi_pitch is the 3rd or 7th of chord."""
    return (midi_pitch % 12) in chord.guide_tone_pcs


def harmonic_consonance(midi_pitch: int, chord: ChordSymbol) -> float:
    """Score pitch compatibility in [0.0, 1.0] relative to chord guide tones and scale."""
    pc = midi_pitch % 12
    if pc in chord.guide_tone_pcs:
        return 1.0
    if pc in chord.chord_pcs:
        return 0.9
    if pc in chord.scale_pcs:
        return 0.65
    # Chromatic approach note (semitone from a chord tone) has controlled tension;
    # avoid notes far from guide tones score lower.
    min_semitone_to_chord = min(min((pc - c) % 12, (c - pc) % 12) for c in chord.chord_pcs)
    if min_semitone_to_chord == 1:
        # Check if it's a harsh minor-9th clash against root or 3rd
        interval_from_root = (pc - chord.root_pc) % 12
        if interval_from_root == 1 and chord.quality == "maj7":
            return 0.15
        return 0.35
    return 0.2


def nearest_chord_tone(midi_pitch: int, chord: ChordSymbol, prefer_guide: bool = False) -> int:
    """Find the closest chord tone (or guide tone) in MIDI pitch for chromatic forward resolution."""
    targets = chord.guide_tone_pcs if prefer_guide else chord.chord_pcs
    best_pitch = midi_pitch
    best_dist = 99
    for delta in range(0, 7):
        for candidate in (midi_pitch + delta, midi_pitch - delta):
            if (candidate % 12) in targets:
                if delta < best_dist:
                    best_dist = delta
                    best_pitch = candidate
                    return best_pitch
    return best_pitch


def chord_voicing_pitches(chord: ChordSymbol, center_midi: int = 58) -> tuple[int, ...]:
    """Build a compact rootless/shell jazz comping voicing (3rd, 7th, 9th/5th) near center_midi."""
    third_pc, seventh_pc = chord.guide_tone_pcs
    ninth_pc = (chord.root_pc + 2) % 12
    fifth_pc = chord.chord_pcs[2]
    pcs = [third_pc, fifth_pc, seventh_pc, ninth_pc]

    voicing = []
    for pc in pcs:
        # Place each pitch class near center_midi
        base = center_midi - (center_midi % 12) + pc
        if base < center_midi - 6:
            base += 12
        elif base > center_midi + 6:
            base -= 12
        voicing.append(base)
    return tuple(sorted(set(voicing)))


def midi_to_note_name(midi_pitch: int) -> str:
    """Convert MIDI pitch number (e.g., 60 -> 'C4') to human-readable note name."""
    octave = (midi_pitch // 12) - 1
    return f"{_PC_TO_NAME[midi_pitch % 12]}{octave}"
