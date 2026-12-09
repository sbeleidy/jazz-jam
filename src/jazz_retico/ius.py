"""ReTiCo Incremental Unit (IU) definitions for a jazz multi-agent ensemble.

Each role emits a typed subclass of its role parent IU (all inheriting from
``JazzIU(IncrementalUnit)``), ensuring strict compatibility with ReTiCo's
``output_iu()`` and ``input_ius()`` type checks while preserving ``grounded_in``
and ``previous_iu`` causal provenance across the cyclic jam bus.
"""

from __future__ import annotations

from jazz_retico.music import ChordSymbol, midi_to_note_name
from jazz_retico.retico_core_compat import IncrementalUnit


class JazzIU(IncrementalUnit):
    """Base IU carrying bar/beat coordinates on the shared Lead Sheet."""

    @staticmethod
    def type():
        return "Jazz IU"

    def __init__(
        self,
        creator=None,
        iuid=None,
        previous_iu=None,
        grounded_in=None,
        bar: int = 0,
        beat: int = 0,
        **kwargs,
    ):
        super().__init__(
            creator=creator,
            iuid=iuid,
            previous_iu=previous_iu,
            grounded_in=grounded_in,
            **kwargs,
        )
        self.bar = bar
        self.beat = beat


# --- Drums IUs ---


class DrumsEventIU(JazzIU):
    """Parent IU for all pacing, clock, and cadence cues emitted by Drums."""

    @staticmethod
    def type():
        return "Drums Event IU"


class PhaseTickIU(DrumsEventIU):
    """Shared pulse tick carrying bar/beat, active chord, tempo, and room energy."""

    @staticmethod
    def type():
        return "Phase Tick IU"

    def __init__(
        self,
        creator=None,
        iuid=None,
        previous_iu=None,
        grounded_in=None,
        tick: int = 0,
        bar: int = 0,
        beat: int = 0,
        chord: ChordSymbol | None = None,
        next_chord: ChordSymbol | None = None,
        bpm: float = 136.0,
        energy: float = 0.6,
        active_soloist: str = "soloist",
        drum_hit: str = "ride",
        **kwargs,
    ):
        super().__init__(
            creator=creator,
            iuid=iuid,
            previous_iu=previous_iu,
            grounded_in=grounded_in,
            bar=bar,
            beat=beat,
            **kwargs,
        )
        self.tick = tick
        self.chord = chord
        self.next_chord = next_chord
        self.bpm = bpm
        self.energy = energy
        self.active_soloist = active_soloist
        self.drum_hit = drum_hit


class CadenceCueIU(DrumsEventIU):
    """Upcoming section-boundary or floor-handoff ('trading fours') cue."""

    @staticmethod
    def type():
        return "Cadence Cue IU"

    def __init__(
        self,
        creator=None,
        iuid=None,
        previous_iu=None,
        grounded_in=None,
        next_soloist: str = "soloist",
        beats_until_handoff: int = 4,
        bar: int = 0,
        beat: int = 0,
        **kwargs,
    ):
        super().__init__(
            creator=creator,
            iuid=iuid,
            previous_iu=previous_iu,
            grounded_in=grounded_in,
            bar=bar,
            beat=beat,
            **kwargs,
        )
        self.next_soloist = next_soloist
        self.beats_until_handoff = beats_until_handoff


# --- Bass IUs ---


class BassEventIU(JazzIU):
    """Parent IU for Bass walking notes, soft drift advisories, and hard vetoes."""

    @staticmethod
    def type():
        return "Bass Event IU"


class BassLineIU(BassEventIU):
    """Walking bass note anchoring the harmonic root/guide tones on each beat."""

    @staticmethod
    def type():
        return "Bass Line IU"

    def __init__(
        self,
        creator=None,
        iuid=None,
        previous_iu=None,
        grounded_in=None,
        pitch: int = 46,
        velocity: int = 86,
        chord: ChordSymbol | None = None,
        bar: int = 0,
        beat: int = 0,
        **kwargs,
    ):
        super().__init__(
            creator=creator,
            iuid=iuid,
            previous_iu=previous_iu,
            grounded_in=grounded_in,
            bar=bar,
            beat=beat,
            **kwargs,
        )
        self.pitch = pitch
        self.velocity = velocity
        self.chord = chord

    def __repr__(self):
        return f"BassLineIU({midi_to_note_name(self.pitch)} @ {self.bar}:{self.beat})"


class DriftWarningIU(BassEventIU):
    """Soft advisory emitted by Bass when a melody drifts from guide tones (encourages forward repair)."""

    @staticmethod
    def type():
        return "Drift Warning IU"

    def __init__(
        self,
        creator=None,
        iuid=None,
        previous_iu=None,
        grounded_in=None,
        severity: float = 0.5,
        target_pitch: int = 62,
        bar: int = 0,
        beat: int = 0,
        **kwargs,
    ):
        super().__init__(
            creator=creator,
            iuid=iuid,
            previous_iu=previous_iu,
            grounded_in=grounded_in,
            bar=bar,
            beat=beat,
            **kwargs,
        )
        self.severity = severity
        self.target_pitch = target_pitch


class VetoIU(BassEventIU):
    """Hard synchronous invariant veto emitted by Bass on out-of-bounds / safety-breaking emissions."""

    @staticmethod
    def type():
        return "Veto IU"

    def __init__(
        self,
        creator=None,
        iuid=None,
        previous_iu=None,
        grounded_in=None,
        reason: str = "hard_invariant_violation",
        safe_pitch: int = 62,
        bar: int = 0,
        beat: int = 0,
        **kwargs,
    ):
        super().__init__(
            creator=creator,
            iuid=iuid,
            previous_iu=previous_iu,
            grounded_in=grounded_in,
            bar=bar,
            beat=beat,
            **kwargs,
        )
        self.reason = reason
        self.safe_pitch = safe_pitch


# --- Soloist IUs ---


class SoloistEventIU(JazzIU):
    """Parent IU for Soloist speculative/committed notes and floor yields."""

    @staticmethod
    def type():
        return "Soloist Event IU"


class NoteHypothesisIU(SoloistEventIU):
    """A melodic note emitted speculatively (ADD) then finalized (COMMIT) or retracted (REVOKE)."""

    @staticmethod
    def type():
        return "Note Hypothesis IU"

    def __init__(
        self,
        creator=None,
        iuid=None,
        previous_iu=None,
        grounded_in=None,
        pitch: int = 62,
        velocity: int = 92,
        duration_beats: float = 1.0,
        bar: int = 0,
        beat: int = 0,
        is_repair: bool = False,
        is_curveball: bool = False,
        is_rest: bool = False,
        **kwargs,
    ):
        super().__init__(
            creator=creator,
            iuid=iuid,
            previous_iu=previous_iu,
            grounded_in=grounded_in,
            bar=bar,
            beat=beat,
            **kwargs,
        )
        self.pitch = pitch
        self.velocity = velocity
        self.duration_beats = duration_beats
        self.is_repair = is_repair
        self.is_curveball = is_curveball
        self.is_rest = is_rest

    def __repr__(self):
        label = "REST" if self.is_rest else midi_to_note_name(self.pitch)
        flags = ""
        if self.is_curveball:
            flags += "!"
        if self.is_repair:
            flags += "->R"
        return f"NoteHypothesisIU({label}{flags} @ {self.bar}:{self.beat})"


class FloorYieldIU(SoloistEventIU):
    """Explicit signal that the Soloist is yielding the floor on the next phrase boundary."""

    @staticmethod
    def type():
        return "Floor Yield IU"

    def __init__(
        self,
        creator=None,
        iuid=None,
        previous_iu=None,
        grounded_in=None,
        bar: int = 0,
        beat: int = 0,
        **kwargs,
    ):
        super().__init__(
            creator=creator,
            iuid=iuid,
            previous_iu=previous_iu,
            grounded_in=grounded_in,
            bar=bar,
            beat=beat,
            **kwargs,
        )


class HumanAudioIU(NoteHypothesisIU):
    """Live pitch + RMS amplitude increment extracted from an external audio/mic stream."""

    @staticmethod
    def type():
        return "Human Audio IU"

    def __init__(
        self,
        creator=None,
        iuid=None,
        previous_iu=None,
        grounded_in=None,
        pitch: int = 62,
        rms: float = 0.5,
        bar: int = 0,
        beat: int = 0,
        **kwargs,
    ):
        super().__init__(
            creator=creator,
            iuid=iuid,
            previous_iu=previous_iu,
            grounded_in=grounded_in,
            pitch=pitch,
            velocity=int(min(120, max(55, 60 + 60 * rms))),
            bar=bar,
            beat=beat,
            **kwargs,
        )
        self.rms = rms


# --- Comping IUs ---


class CompingEventIU(JazzIU):
    """Parent IU for reactive piano/guitar comping voicings and forward-repair adapters."""

    @staticmethod
    def type():
        return "Comping Event IU"


class ChordVoicingIU(CompingEventIU):
    """Reactive comping chord voicing (or harmonic re-voicing adapter) dropped into open space."""

    @staticmethod
    def type():
        return "Chord Voicing IU"

    def __init__(
        self,
        creator=None,
        iuid=None,
        previous_iu=None,
        grounded_in=None,
        pitches: tuple[int, ...] = (53, 57, 60),
        velocity: int = 72,
        duration_beats: float = 1.0,
        bar: int = 0,
        beat: int = 0,
        is_repair_adapter: bool = False,
        counterfactual_lift: float = 0.0,
        **kwargs,
    ):
        super().__init__(
            creator=creator,
            iuid=iuid,
            previous_iu=previous_iu,
            grounded_in=grounded_in,
            bar=bar,
            beat=beat,
            **kwargs,
        )
        self.pitches = tuple(pitches)
        self.velocity = velocity
        self.duration_beats = duration_beats
        self.is_repair_adapter = is_repair_adapter
        self.counterfactual_lift = counterfactual_lift


# --- Audience IUs ---


class AudienceEventIU(JazzIU):
    """Parent IU for sparse, delayed external evaluative feedback from the Audience."""

    @staticmethod
    def type():
        return "Audience Event IU"


class ApplauseIU(AudienceEventIU):
    """Sparse external 'goodness' signal emitted after earned tension-resolution or phrases."""

    @staticmethod
    def type():
        return "Applause IU"

    def __init__(
        self,
        creator=None,
        iuid=None,
        previous_iu=None,
        grounded_in=None,
        score: float = 0.5,
        bar: int = 0,
        beat: int = 0,
        reason: str = "",
        **kwargs,
    ):
        super().__init__(
            creator=creator,
            iuid=iuid,
            previous_iu=previous_iu,
            grounded_in=grounded_in,
            bar=bar,
            beat=beat,
            **kwargs,
        )
        self.score = score
        self.reason = reason


class AttentionShiftIU(AudienceEventIU):
    """Implicit steering cue when Audience detects stalls, monotony, or incoherence."""

    @staticmethod
    def type():
        return "Attention Shift IU"

    def __init__(
        self,
        creator=None,
        iuid=None,
        previous_iu=None,
        grounded_in=None,
        delta_energy: float = 0.1,
        bar: int = 0,
        beat: int = 0,
        reason: str = "",
        **kwargs,
    ):
        super().__init__(
            creator=creator,
            iuid=iuid,
            previous_iu=previous_iu,
            grounded_in=grounded_in,
            bar=bar,
            beat=beat,
            **kwargs,
        )
        self.delta_energy = delta_energy
        self.reason = reason
