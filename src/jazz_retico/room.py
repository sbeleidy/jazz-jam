"""SharedRoomField: O(1) continuous blackboard for all-to-all agent live listening.

Pairs with ReTiCo's discrete IU lifecycle (ADD/REVOKE/COMMIT) by maintaining four
shared continuous perceptual summaries readable by every agent without O(N^2)
point-to-point queue explosions:
1. 12-bin exponentially decaying harmonic pitch-class belief cloud (smooth tonal gravity).
2. Episodic inter-agent motif & contour memory (echo / invert / answer peer phrases).
3. Rolling sub-beat rhythmic density & dynamic climax intensity tracker.
4. VAP-lite predictive partner model estimating upcoming phrase-yield probability.
"""

from __future__ import annotations

from dataclasses import dataclass

from jazz_retico.music import ChordSymbol, nearest_chord_tone


@dataclass(frozen=True)
class MotifSnapshot:
    actor: str
    pitches: tuple[int, ...]
    intervals: tuple[int, ...]
    contour: str  # "rising" | "falling" | "flat"


class SharedRoomField:
    """Shared continuous acoustic/belief blackboard read in O(1) by all ensemble agents."""

    def __init__(self, decay: float = 0.82, initial_root_pc: int = 10, max_history: int = 16):
        self.decay = decay
        self.max_history = max_history
        self.pitch_cloud: list[float] = [0.05] * 12
        self.pitch_cloud[initial_root_pc % 12] = 0.65
        self._current_root_pc = initial_root_pc % 12

        # Rolling sub-beat activity log: (tick, actor, pitch_or_None)
        self._events: list[tuple[float, str, int | None]] = []
        self._by_actor: dict[str, list[int]] = {}

    def tick_decay(self):
        """Decay harmonic belief cloud by one sub-beat step."""
        for i in range(12):
            self.pitch_cloud[i] = max(0.01, self.pitch_cloud[i] * self.decay)

    def observe_note(self, actor: str, pitch: int, tick: float, weight: float = 1.0):
        """Ingest a committed peer note into the harmonic belief cloud and motif memory."""
        pc = pitch % 12
        # Inject pitch-class energy + gentle harmonic overtone support (5th & 3rd)
        self.pitch_cloud[pc] += weight
        self.pitch_cloud[(pc + 7) % 12] += 0.22 * weight
        self.pitch_cloud[(pc + 4) % 12] += 0.12 * weight

        self._events.append((tick, actor, pitch))
        if len(self._events) > self.max_history:
            self._events.pop(0)

        hist = self._by_actor.setdefault(actor, [])
        hist.append(pitch)
        if len(hist) > 8:
            hist.pop(0)

        self._update_inferred_root()

    def observe_rest(self, actor: str, tick: float):
        """Record an intentional rest/pause in the rolling sub-beat density window."""
        self._events.append((tick, actor, None))
        if len(self._events) > self.max_history:
            self._events.pop(0)

    def _update_inferred_root(self):
        """Infer tonal center smoothly via chord-template correlation with hysteresis."""
        # Score each candidate root pc by major/minor/dom7 chord template overlap
        scores = []
        for r in range(12):
            root_e = self.pitch_cloud[r]
            fifth_e = self.pitch_cloud[(r + 7) % 12]
            third_e = max(self.pitch_cloud[(r + 4) % 12], self.pitch_cloud[(r + 3) % 12])
            seventh_e = max(self.pitch_cloud[(r + 10) % 12], self.pitch_cloud[(r + 11) % 12])
            score = 1.45 * root_e + 0.65 * fifth_e + 0.50 * third_e + 0.35 * seventh_e
            if r == self._current_root_pc:
                score *= 1.12  # Hysteresis prevents twitchy jumping on passing notes
            scores.append(score)
        best_r = max(range(12), key=lambda r: scores[r])
        self._current_root_pc = best_r

    def inferred_root_pc(self) -> int:
        return self._current_root_pc

    def inferred_quality(self) -> str:
        """Infer minor7 vs dominant7 vs major7 from the decaying belief cloud around root."""
        r = self._current_root_pc
        m3 = self.pitch_cloud[(r + 3) % 12]
        M3 = self.pitch_cloud[(r + 4) % 12]
        b7 = self.pitch_cloud[(r + 10) % 12]
        M7 = self.pitch_cloud[(r + 11) % 12]
        if m3 > M3 * 1.05:
            return "m7"
        return "maj7" if M7 > b7 * 1.1 else "7"

    def latest_motif(self, exclude_actor: str | None = None, length: int = 3) -> MotifSnapshot | None:
        """Return the most recent melodic motif from another active peer."""
        # Scan recent events backwards to pick the most recently active other actor
        chosen_actor = None
        for _, actor, pitch in reversed(self._events):
            if pitch is None or actor == exclude_actor:
                continue
            if len(self._by_actor.get(actor, [])) >= 2:
                chosen_actor = actor
                break
        if chosen_actor is None:
            return None
        pitches = tuple(self._by_actor[chosen_actor][-length:])
        intervals = tuple(pitches[i + 1] - pitches[i] for i in range(len(pitches) - 1))
        net = pitches[-1] - pitches[0]
        contour = "rising" if net > 1 else ("falling" if net < -1 else "flat")
        return MotifSnapshot(actor=chosen_actor, pitches=pitches, intervals=intervals, contour=contour)

    def answer_motif(
        self,
        start_pitch: int,
        chord: ChordSymbol,
        exclude_actor: str | None = None,
        mode: str = "echo",
    ) -> list[int]:
        """Generate a harmonized echo or melodic inversion of another peer's latest motif."""
        motif = self.latest_motif(exclude_actor=exclude_actor)
        if motif is None or not motif.intervals:
            return [nearest_chord_tone(start_pitch, chord, prefer_guide=True)]

        sign = -1 if mode == "invert" else 1
        out = [nearest_chord_tone(start_pitch, chord, prefer_guide=False)]
        cur = out[0]
        for iv in motif.intervals:
            target = max(56, min(82, cur + sign * iv))
            # Snap gently to nearest scale/chord tone so the echo fits the current harmony
            snapped = nearest_chord_tone(target, chord, prefer_guide=False)
            if sign > 0 and snapped <= cur and iv > 0:
                snapped = min(82, cur + max(2, iv))
            elif sign < 0 and snapped >= cur and iv > 0:
                snapped = max(56, cur - max(2, iv))
            out.append(snapped)
            cur = snapped
        return out

    def rolling_density(self, window: int = 6) -> float:
        """Fraction of recent sub-beats containing active notes (0.0 = quiet, 1.0 = dense)."""
        recent = self._events[-window:]
        if not recent:
            return 0.0
        active = sum(1 for _, _, p in recent if p is not None)
        return round(active / len(recent), 3)

    def predict_phrase_yield(self, bar_in_phrase: int, beat: float) -> float:
        """VAP-lite forward projection estimating probability the active soloist is yielding soon."""
        recent = self._events[-6:]
        trailing_rests = 0
        for _, _, p in reversed(recent):
            if p is None:
                trailing_rests += 1
            else:
                break

        played = [p for _, _, p in recent if p is not None]
        descending = 1.0 if (len(played) >= 2 and played[-1] < played[0] - 1) else 0.0
        rest_signal = min(1.0, trailing_rests / 2.0)
        density_drop = max(0.0, 1.0 - self.rolling_density(window=4))
        phrase_pos = min(1.0, max(0.0, (bar_in_phrase * 4.0 + beat) / 16.0))

        prob = 0.35 * rest_signal + 0.25 * descending + 0.20 * density_drop + 0.20 * (phrase_pos ** 2)
        return round(min(0.99, max(0.02, prob)), 3)
