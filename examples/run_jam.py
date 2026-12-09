"""Run jazz jam session experiments on the ReTiCo IU ensemble and export playable MIDI + WAV."""

from __future__ import annotations

import os
import sys

# Allow direct execution via `python3 examples/run_jam.py`
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SRC = os.path.join(_ROOT, "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from jazz_retico.midi_export import export_session_midi, export_session_wav
from jazz_retico.music import LeadSheet
from jazz_retico.session import JamSession


def _print_summary(label: str, session: JamSession, summary: dict):
    print(f"\n{'=' * 92}")
    print(f"{label} — {summary['title']} ({summary['bars']} bars @ {summary['bpm']:.0f} BPM)")
    print(f"{'=' * 92}")
    print(session.recorder.format_score(max_bars=summary["bars"]))
    print("\n--- ReTiCo & Multi-Agent Telemetry ---")
    print(
        f"Committed: Bass={summary['committed_bass_notes']}, "
        f"Solo={summary['committed_solo_notes']}, "
        f"Comping={summary['committed_comping_voicings']} "
        f"(Comping silence ratio={summary['comping_silence_ratio']:.1%})"
    )
    print(
        f"Recovery & Gates: DriftWarnings={summary['drift_warnings']}, "
        f"ForwardRepairs={summary['forward_repairs']}, "
        f"CompingAdapters={summary['comping_repair_adapters']}, "
        f"BassVetoes={summary['bass_vetoes']}, "
        f"SoloRevokes={summary['solo_revokes']}, "
        f"CompingRevokes={summary['comping_revokes']}"
    )
    print(
        f"Audience: ApplauseEvents={summary['applause_events']}, "
        f"AttentionShifts={summary['attention_shifts']}"
    )
    losses = summary["losses"]
    print(
        f"Losses: Shared={losses['shared_loss']:.3f}, "
        f"Audience={losses['audience_loss']:.3f} | "
        f"Subjective L_i={losses['subjective_losses']}"
    )
    top_credits = sorted(
        summary["grin_attributed_credits"].items(), key=lambda kv: kv[1], reverse=True
    )[:5]
    if top_credits:
        credit_str = ", ".join(f"{k}={v:.3f}" for k, v in top_credits)
        print(f"Top grin-Attributed Applause Credits: {credit_str}")


def main():
    out_dir = os.path.join(_ROOT, "output")
    os.makedirs(out_dir, exist_ok=True)

    # Experiment 1: 12-Bar Blues in Bb with soft curveballs (forward recovery!)
    jam1 = JamSession(
        lead_sheet=LeadSheet.blues_in_bb(),
        bpm=136.0,
        seed=42,
        curveball_ticks={5: 64, 17: 61, 33: 66},  # soft outside notes -> DriftWarning -> Forward Repair
    )
    summary1 = jam1.run_bars(bars=12)
    _print_summary("EXPERIMENT 1: 12-Bar Blues + Soft Curveballs (Forward Recovery)", jam1, summary1)

    midi_path = export_session_midi(jam1.recorder, os.path.join(out_dir, "blues_jam.mid"), bpm=136.0)
    wav_path = export_session_wav(jam1.recorder, os.path.join(out_dir, "blues_jam.wav"), bpm=136.0)
    print(f"\nExported playable audio/MIDI:\n  MIDI: {midi_path}\n  WAV:  {wav_path}")

    # Experiment 2: Adversarial Applause + Hard Register Violations (Bass anti-sycophancy firewall)
    jam2 = JamSession(
        lead_sheet=LeadSheet.ii_v_i_vamp(),
        bpm=140.0,
        seed=7,
        curveball_ticks={2: 40, 10: 95, 18: 44},  # hard out-of-bounds pitches
        adversarial_applause=True,
    )
    summary2 = jam2.run_bars(bars=8)
    _print_summary("EXPERIMENT 2: Adversarial Applause vs. Bass Hard-Invariant Firewall", jam2, summary2)


if __name__ == "__main__":
    main()
