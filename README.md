# Jazz ReTiCo — Low-Latency Multi-Agent Collaboration & Improvisation Lab

Modeling jazz ensemble improvisation on **ReTiCo Incremental Units (`ADD` / `REVOKE` / `COMMIT`)** to study low-latency multi-agent collaboration, forward recovery, applause-insensitive safety firewalls, and multi-skill role-rotation training against overfitting.

## Highlights

- **Zero-Backend Interactive Studio (GitHub Pages ready):** [`site/index.html`](site/index.html) runs a live cyclic ReTiCo IU bus + Web Audio jazz synthesizer + scrolling piano roll + browser Standard MIDI export + Multi-Skill RL Benchmark dashboard directly in the browser.
- **Live Audio Stream Sit-In (`HumanAudioIU`):** Connect your **microphone/instrument** (`getUserMedia`) or **load any audio file** — client-side autocorrelation pitch + RMS detection streams live `HumanAudioIU` increments so the band can *Accompany*, *Trade Fours*, or *Harmonize* with your playing.
- **Dynamic Ensemble Roster & Skillsets ([`src/jazz_retico/roster.py`](src/jazz_retico/roster.py)):** Toggle members and scale quantities live (`0–3` Soloists, `0–2` Comping, `0–1` Bass, `0–1` Drums, `0–3` Audience personas), swap per-agent skillsets, and drag **Bass $\beta_{\text{aud}}$** above `0` to empirically observe sycophancy breaching the hard-invariant firewall.
- **ReTiCo-Compatible Python Simulator (`src/jazz_retico/`):** Uses upstream `retico_core.abstract` when installed, with a zero-dependency pure-Python fallback so tests, jams, MIDI/WAV rendering, and RL benchmarks run out of the box.
- **Role-Differentiated Ensemble:**
  - **Drums** ([`skills/drums.md`](skills/drums.md), [`modules/drums.py`](src/jazz_retico/modules/drums.py)) — Shared pulse clock, room energy, "trading fours" floor-handoff cues.
  - **Bass** ([`skills/bass.md`](skills/bass.md), [`modules/bass.py`](src/jazz_retico/modules/bass.py)) — Walking bass anchor, soft `DriftWarningIU` advisor, and applause-insensitive hard `VetoIU` firewall (`beta_audience = 0.0`).
  - **Soloist** ([`skills/soloist.md`](skills/soloist.md), [`modules/soloist.py`](src/jazz_retico/modules/soloist.py)) — Speculative `ADD -> COMMIT` phrasing, immediate `REVOKE` on Bass vetoes, chromatic forward recovery on soft drifts.
  - **Comping** ([`skills/comping.md`](skills/comping.md), [`modules/comping.py`](src/jazz_retico/modules/comping.py)) — Counterfactual silence gating, re-harmonizing `RepairAdapterIU` voicings, and `grounded_in` cascade revocation.
  - **Audience** ([`skills/audience.md`](skills/audience.md), [`modules/audience.py`](src/jazz_retico/modules/audience.py)) — Sparse, reaction-lagged `ApplauseIU` / `AttentionShiftIU` external evaluator.
- **Multi-Skill Role-Rotation RL Benchmark (`src/jazz_retico/training.py`):** Empirically compares `fixed_role`, `monolithic_shared`, and `shared_trunk_role_heads` on In-Distribution vs. Zero-Shot "Sit-In" OOD jams.
- **Research Documentation:**
  - [Citation-verified literature review (57 papers/books)](docs/literature-review.md)
  - [Applications to Multi-Agent Collaboration & Machine Learning](docs/jazz-improv-applications.md)

## Quick Start (Python 3.10+, zero external dependencies)

```bash
# Run full TDD test suite (20 tests)
PYTHONPATH=src python3 -m unittest discover -s tests -v

# Run 12-bar blues forward-recovery jam + adversarial-applause Bass firewall demo (exports MIDI + WAV)
python3 examples/run_jam.py

# Run multi-skill role-rotation anti-overfitting benchmark (updates site/data/benchmark_results.json)
python3 examples/run_benchmark.py
```

## Multi-Skill Anti-Overfitting Benchmark Summary

| Regime | In-Dist | OOD "Sit-In" | Gap | Fwd Recovery (OOD) | Comping Lift (OOD) | Hard Violations |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `fixed_role` | 0.694 | 0.530 | +0.164 | 11.1% | 0.763 | 0 |
| `monolithic_shared` | 0.846 | 0.803 | +0.043 | 85.8% | 0.754 | 0 |
| **`shared_trunk_role_heads`** | **0.932** | **0.864** | +0.068 | **86.6%** | **0.932** | **0** |

## Deploying to GitHub Pages

Push this repository to a public GitHub repo and enable **Settings → Pages → Source: GitHub Actions**. The included [`.github/workflows/pages.yml`](.github/workflows/pages.yml) automatically deploys [`site/`](site/) with zero backend required.
