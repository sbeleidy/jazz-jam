# ADR-001: Assessing ReTiCo for All-to-All Live-Listening Multi-Agent Systems

**Status:** Accepted  
**Context:** We initially modeled our jazz improvisation multi-agent ensemble directly on ReTiCo (`retico-core`), which was designed for modular incremental spoken dialogue pipelines (`ASR → NLU → DM → NLG → TTS`). As we pushed toward **immediate all-to-all live listening**—where every agent continuously listens to every peer's sub-beat rhythm, melodic motifs, harmonic cloud, and phrase-ending cues—we audited where ReTiCo fits and where it creates friction.

---

## 1. What We Keep From ReTiCo (High Value)

1. **Incremental Unit (`IU`) Lifecycle (`ADD`, `UPDATE`, `REVOKE`, `COMMIT`):** Remains the cleanest abstraction for speculative partial proposals, pre-commit vetoes, and finalized actions.
2. **Causal Provenance (`grounded_in` / `previous_iu`):** Essential for cascading revocations (e.g., Comping revoking a prefetch grounded in a vetoed Soloist hypothesis) and delayed credit assignment (`ApplauseIU` → upstream micro-actions).
3. **Typed Role Boundaries (`input_ius` / `output_iu`):** Enforces safety/alignment invariants structurally (e.g., Bass excluding `AudienceEventIU`).

## 2. Where Upstream `retico-core` Struggles for All-to-All Live Listening

1. **$O(N^2)$ Point-to-Point Queues:** In `retico_core/abstract.py`, `subscribe()` allocates a dedicated `queue.Queue` per producer-consumer edge and `append()` copies each `UpdateMessage` into every queue. Moving from a 5-stage linear speech pipeline (4 edges) to an all-to-all band of 8–10 agents (72+ edges) multiplies message copying and loses a single globally ordered view of "what is happening right now."
2. **No Shared Continuous Field ("The Room"):** ReTiCo passes discrete point-to-point packets, with no built-in shared blackboard for continuous decaying signals (harmonic pitch-class belief clouds, rolling rhythmic density, arousal/energy, or joint turn-taking projections).
3. **Thread-per-Module Polling Jitter:** Upstream `retico-core` runs one Python thread per module with `time.sleep(sleep_interval)`, introducing GIL contention and timing jitter for sub-beat musical micro-timing or high-frequency control loops.
4. **Rollback-Only Error Model:** ReTiCo has `REVOKE`, but once a musical note (or external API/robot action) is committed into the world, it cannot be un-played—requiring an explicit forward-repair (`ADAPT` / `RESOLVE`) layer.

---

## 3. Architectural Decision: Hybrid **Shared Room Field + ReTiCo IU Bus**

We **retain ReTiCo's IU semantics**, while evolving the runtime topology into a two-layer architecture:

```text
+-------------------------------------------------------------------+
|             SHARED ROOM FIELD (O(1) Continuous Blackboard)        |
|  • 12-Bin Decaying Harmonic Belief Cloud (smooth tonal gravity)   |
|  • Episodic Motif & Contour Memory (call-and-response / echoes)   |
|  • Sub-Beat Density & Intensity Tracker (reactive drums/comping)  |
|  • Predictive Yield Model (VAP-lite phrase-ending lookahead)      |
+-------------------------------------------------------------------+
                 ^  (updated on every COMMIT / ADD)   | (O(1) read)
+-------------------------------------------------------------------+
|          BROADCAST ReTiCo IU BUS (ADD / REVOKE / COMMIT)          |
|   Drums   |   Bass (Firewall)   |   Soloists   |   Comping  | Aud |
+-------------------------------------------------------------------+
```

### Recommended Production Runtimes Beyond Pure Python Prototypes
- **Sub-10 ms Audio / Embodied Robotics:** Zero-copy shared-memory dataflow (**Dora-rs**, **ROS 2 DDS**, or **Rust lock-free ring buffers / Web Audio `AudioWorklet`**) carrying ReTiCo-typed IU payloads.
- **Distributed LLM / Agentic Swarms:** **NATS JetStream** or **Redis Streams** for the broadcast IU bus paired with an in-memory **Blackboard / CRDT** for the Shared Room Field.
