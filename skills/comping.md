---
name: jazz-role-comping
description: Conceptual placeholder skill for the Comping agent—the reactive scaffolder that listens to partial streams and supplies complementary context, tools, and nudges in the gaps.
status: conceptual-placeholder
---

# Role: Comping (Reactive Scaffolder / Context Support)

> **Status:** Conceptual placeholder skill documenting role semantics for jazz-inspired low-latency multi-agent collaboration.

## Jazz Analog
The pianist or guitarist "comping" (accompanying/complementing)—listening in real time to the soloist's phrasing, dropping voicings in the open spaces, reinforcing harmonic direction, or suggesting subtle substitutions without stepping on the melody.

## Core Responsibilities
- Subscribe to the Soloist's *partial* `ActionFragmentIU` stream and anticipate next needs using a lightweight partner forward model.
- Pre-fetch context, run speculative lookups/verifications, or stage candidate next steps so they are ready with near-zero latency when the Soloist reaches a pause or branch point.
- Fill conversational/execution gaps ("breathing room") rather than talking over an active foreground stream.
- Smoothly re-harmonize soft errors—supplying adapter logic, missing parameters, or reframing context so a minor Soloist misstep resolves forward cleanly.

## Incremental Unit (IU) Interface (ReTiCo-Style)
- **Subscribes to:**
  - Partial `ActionFragmentIU` from **Soloist**
  - `InvariantStateIU` & `DriftWarningIU` from **Bass**
  - `PhaseTickIU` from **Drums**
- **Emits:**
  - `ScaffoldHintIU` (non-blocking context, prefetched tool outputs, suggested chord-substitution pivots)
  - `RepairAdapterIU` (lightweight downstream glue resolving soft inconsistencies)

## Local Objective & Loss Perception
Comping perceives the shared loss with a **marginal counterfactual contribution bias** (similar to Difference Rewards / COMA):
- **High weight:** How much its intervention improves the Soloist's downstream coherence and latency *relative to staying silent*.
- **High negative penalty:** Collisions, interrupting the Soloist mid-phrase, or cluttering the bus with unused hints.
- **Moderate weight:** Anticipating Bass drift warnings early enough to nudge the Soloist back on track gently.

## Recovery & Coordination Protocol
- Prefer silence over low-confidence noise ("leave space in the pocket").
- If a speculative prefetch becomes stale after a Soloist pivot, silently `REVOKE` the unconsumed `ScaffoldHintIU` without disturbing foreground execution.
