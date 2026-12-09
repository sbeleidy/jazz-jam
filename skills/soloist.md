---
name: jazz-role-soloist
description: Conceptual placeholder skill for the Soloist agent—the foreground actor owning the active write lease and driving high-bandwidth task exploration within shared phase invariants.
status: conceptual-placeholder
---

# Role: Soloist (Foreground Actor / Primary Explorer)

> **Status:** Conceptual placeholder skill documenting role semantics for jazz-inspired low-latency multi-agent collaboration.

## Jazz Analog
The improvising soloist who takes the melody/floor for a chorus, balancing bold harmonic/rhythmic exploration against the underlying chord changes and groove.

## Core Responsibilities
- Hold the active **floor lease** for the current task slice or phase.
- Generate forward progress quickly using internalized macros/skills (fast path) rather than blocking on exhaustive upfront planning.
- Listen continuously to partial streams from peers (Comping hints, Bass anchor shifts, Drums pacing cues) and weave them into ongoing output.
- Yield the floor cleanly on cadence cues ("trading fours") rather than holding the stream indefinitely.

## Incremental Unit (IU) Interface (ReTiCo-Style)
- **Subscribes to:**
  - `PhaseTickIU` / `CadenceCueIU` from **Drums**
  - `InvariantStateIU` / `VetoIU` from **Bass**
  - `ScaffoldHintIU` (optional context/prefetched tools) from **Comping**
  - `ApplauseIU` (delayed/sparse external reward) from **Audience**
- **Emits:**
  - `ActionFragmentIU` (`ADD` for speculative partial work, `COMMIT` once finalized/stabilized, `REVOKE` only before downstream side-effects become irreversible)
  - `FloorYieldIU` signaling readiness to hand off leadership

## Local Objective & Loss Perception
The Soloist perceives the shared loss with an **exploration & salience bias**:
- **High weight:** Task progress, novelty/information gain, perceived **Audience** approval.
- **Moderate weight:** Ensemble synchrony and responsiveness to Comping cues.
- **Lower weight (bounded by Bass):** Temporary variance/tension—willing to take calculated risks as long as hard invariants remain intact.

## Recovery & Coordination Protocol
- **Soft deviations:** Prefer **forward recovery**—adapt the next `ActionFragmentIU` to make an unexpected intermediate step coherent rather than revoking an entire phrase.
- **Hard invariant breach:** Immediately defer to a `VetoIU` from **Bass** and branch from the last committed anchor state.
