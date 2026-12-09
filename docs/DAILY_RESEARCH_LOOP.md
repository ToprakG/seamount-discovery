# Daily Research Loop

The seamount program borrows the operating rhythm of the MAG-generation work:
**agents crunch all day, failed cases are reconstructed by hand, both agent and
human review the evidence, and the next day's research directions are seeded
before the loop closes.** The difference is the object of study: here the
"genome" is a 5° VGG tile, the "MAG" is a candidate seamount reconstruction,
and the failure mode is a tectonic or sedimentary false positive rather than a
missing bin.

## The cadence

### 1. Daytime crunch — `ScanEngine`

The scanner runs continuously. Every 3.5 seconds it processes a 5° tile:

- synthesize or read the VGG field;
- detect closed positive anomalies;
- reject linear fracture zones, ridges, small noise blobs and catalog matches;
- invert amplitude and width to height, base depth and volume;
- score confidence and novelty;
- emit at most one discovery to the public feed;
- append every reject to `data/scan_history.jsonl`.

The public feed is deliberately throttled. The internal queue keeps the
throttled candidates (`sampled_out`) so the research loop can ask whether the
feed is hiding real discoveries.

### 2. Failed-case reconstruction — `FailureMinerAgent`

This is the analogue of "send off agents to manually generate MAGs for failed
cases." For each sampled failure the agent writes a **case file**:

| Field | Meaning |
|---|---|
| `reason` | `small_area`, `elongated`, `linear_fabric`, `poor_gaussian_fit`, `off_center_peak`, `aligned_chain`, `low_confidence`, `known_catalog`, `sampled_out`, `no_candidate` |
| `tile`, `lon`, `lat` | Where the failure occurred |
| `peak_e`, `area_km2`, `aspect_ratio` | The evidence that triggered the reject |
| `metrics` | Structure-tensor coherence, Gaussian R², centre fraction, axis ratio |
| `hypothesis` | The most likely geological or algorithmic cause |
| `experiment` | A falsifiable next step |

The current build writes the case notes deterministically. The production
version should re-open the 33×33 km VGG patch, run the full 3-D forward model at
higher fidelity, overlay GEBCO/TID and multibeam coverage, and attach a
human-readable panel. That is the seamount equivalent of manually finishing a
failed MAG: slower, higher-fidelity, and used to mine insight rather than to
scale.

### 3. Speed search — `SpeedAgent`

Every day the speed agent asks: **where is the iteration time going?**

The current benchmark compares:

- **optimized path** — SciPy filters + vectorized component labeling +
  analytic inversion;
- **naive path** — Python pixel loop for local maxima + grid-search profile
  inversion for each candidate.

On the digital-twin tile the measured speedup is **~100×** (the exact value is
written to `latest.json` and shown in the UI). That number is a synthetic
microbenchmark, not a claim about MEGAHIT/COMEBin. The **conservative production
target is 10–20× vs the manual VGG workflow**, which is the relevant baseline
for a human picking peaks and fitting profiles by hand.

The agent records:

- optimized ms/tile and ms/candidate;
- naive ms/tile and ms/candidate;
- candidate count and peak count in the benchmark tile;
- the baseline definition, so the number is never quoted without context.

### 4. Review and seeding — `ResearchDirectorAgent` + human

The director merges three inputs:

1. the day's scan summary (tiles, candidates, reject rate, sector);
2. the failure-miner's case notes and reason histogram;
3. the speed agent's benchmark and bottleneck.

It produces a memo with:

- **What we scanned** — coverage, candidate count, reject share;
- **What failed** — top reasons, five case notes, hypotheses;
- **What got faster** — optimized vs naive, conservative target;
- **Tomorrow's experiments** — three queued, each with a metric;
- **Open questions** — the things a human should decide.

The human review is deliberately outside the automation: read the memo, accept
or reject the proposed experiments, add a direction the agents missed, and seed
the next day's queue. The agents do not silently change thresholds; they propose
and measure.

### 5. Next day

`data/research/ideas.jsonl` is the hand-off:

```json
{"date":"2026-12-04","id":"EXP-001","title":"Attack the top reject class: small_area","rationale":"28 rejects (39% of the mined set).","metric":"false-positive rate on 20 hand-checked cases","status":"queued"}
```

The next scan day starts with those experiments in the queue. The loop is
closed: every failure becomes a case, every case becomes a hypothesis, every
hypothesis becomes an experiment with a metric.

## Loop pseudocode

```python
while True:
    scan_tiles_continuously()                  # ScanEngine
    failures = mine_failed_cases()              # FailureMinerAgent
    speed = benchmark_optimized_vs_naive()      # SpeedAgent
    memo = merge(scan_summary, failures, speed) # ResearchDirectorAgent
    experiments = propose_experiments(failures, speed)
    write_memo(memo)
    append_ideas(experiments)
    human_review(memo, experiments)             # the part that stays human
    seed_next_day(experiments)
    sleep_until_next_day()
```

## Agent roster

| Agent | Input | Output | Guardrail |
|---|---|---|---|
| `ScanEngine` | tile plan, synthetic/real VGG | discoveries, rejects, metrics | throttles public feed; keeps internal queue |
| `FailureMinerAgent` | last 2,500 rejects | reason histogram, five case files | never changes a threshold; only proposes |
| `SpeedAgent` | benchmark tile | optimized/naive timings, speedup | records the baseline definition |
| `ResearchDirectorAgent` | scan + failures + speed | memo, three experiments | separates observation from hypothesis |
| `Human curator` | memo, case files | accepted/rejected experiments | owns threshold changes and public claims |

## Cadence

| Mode | Setting | Behaviour |
|---|---|---|
| Demo | `DAILY_REFRESH_SECONDS=300` (default) | refresh the memo every 5 minutes so the UI shows the loop in motion |
| Production | `DAILY_REFRESH_SECONDS=0` | run at 23:55 UTC every day |

The daily memo is still a daily artifact in production; the demo cadence only
shortens the feedback loop for evaluation.

## What stays honest

- The scanner reports `mode: "synthetic"` until a real SWOT/GEBCO adapter is
  staged.
- The speed number always carries its baseline; the 10–20× target is the
  production comparison, not the synthetic microbenchmark.
- A failure case is a **research lead**, not a discovery.
- The public feed says “candidate”, never “confirmed discovery”.
- Human review owns any threshold change that affects what the public sees.

## Plugging in LLM agents

Each worker has a narrow `run(...) -> dict` contract. To replace a deterministic
worker with an LLM agent:

1. serialize the worker input (failures, timings, scan snapshot) as JSON;
2. give the model the failure taxonomy and the guardrails above;
3. require a structured output (case notes, hypotheses, experiments, metrics);
4. validate the output against the same schema;
5. keep the human review step.

The deterministic workers remain the fallback and the regression baseline.
