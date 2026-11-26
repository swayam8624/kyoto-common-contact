# Kyoto certified candidate reuse

The nine paired native cloth trials on one Apple M2 Pro measured lower mean
whole-step time with RBC Flat in every scene. The V4/Flat geometric mean
was **1.16981×** (about **14.5% less time**). Guard/Flat was **1.15407×**.
Strict and timing captures agreed on mesh positions and contact counters.
This supports a result for the tested XPBD-style solver on scenes with
sphere contact. All nine scored scenes had zero same-sheet corrections and
the coupled session had no identical-policy timing arm.

## Evidence by experiment slot

| Slot | Source and measurement | Result |
|---|---|---|
| 1 | 36 previously inspected source trajectories, exact current pairs | V4/Flat **1.05243×** query GM, 22/36 wins. Guard A/A **0.8548–1.1561×** across scenes. |
| 2 | 216 held-out source trajectories, exact current pairs | All 11 methods matched fresh SAP. V4/Flat **1.03823×**, 122/216 wins. Guard/Flat **1.12996×**, 137/216 wins. Flat lost to V4 in 21/54 strata. |
| 3 | Nine free/pull/fold trials in one coupled solver with separate strict and timing sessions | V4/Flat **1.16981×**, Guard/Flat **1.15407×**, 9/9 wins against each. Position and contact parity affirmed for the recorded states. |
| 4 | Three native geometry cases, 80 frames and 560 sampled subframes per case | Driven fold had no same-sheet corrections. Prepared rounded fold had 134. Both had zero detected piercings. The overlapping control had 51 initial, 2,504 endpoint and 17,594 sampled-subframe piercings. |
| 5 | Six external ClothTransformer cloth-side triangle-AABB sequences, 1,922–6,962 triangles | All 11 methods matched fresh SAP. V4/Flat **0.37252×**, 0/6 Flat wins. Flat took **2.68×** V4's query time by geometric mean. |

Run 2's bootstrap interval was **1.01930–1.05758×** over four seed
bundles. Treat it as exploratory. The identical Guard arms ranged from
**0.61372× to 2.37568×** across scenes. At budget 1024, the four-seed
V4/Flat geometric means were **0.51036×** for cushion shear and **2.25713×**
for sponge impact. The raw reports retain every stratum and scene.

## Claim boundary

The envelope-containment argument establishes completeness under its
real-arithmetic assumptions. The measured build has a binary64
counterexample at the skin boundary. The source now includes conservative
residual invalidation for that counterexample. A separate disagreement
between rounded reach filtering and cache construction remains open. Keep
the performance result tied to the measured binaries and cohorts. See
[Candidate completeness](CANDIDATE_COMPLETENESS.md).

The selected engineering release remains Frozen V4. A broad performance
claim needs the same pair contract against IPC Toolkit LBVH and the
closest solver-integrated BVH, independent timing sessions, and a second
solver. Novelty depends on a distinct mechanism beyond envelope reuse
and displacement bounds established in prior work.

## Local evidence and build identity

- `output/rbc-final-run01-evidence.tar.gz` preserves the original Run 1 data.
- `output/rbc-final-run02-heldout-01/RUN02_HELDOUT_RESULTS.json` contains
  the paired query data, control variability, and per-stratum scores.
- `output/rbc-final-run03-coupled-01/RUN03_RESULTS.json` includes strict
  and timing receipts and per-scene mean and p95 step times.
- `output/rbc-final-run04-geometry-01/RUN4_GEOMETRY.json` records all
  three outcomes and hashes the native meshes, checks, and 3D replays.
- `output/rbc-run05-clothtransformer-prepared-01/RUN05_RESULTS.json` records
  the adverse external challenge result, dataset revision and native pair
  receipts. The challenge excludes collider geometry. Its six selected clips
  were size-screened from [ClothTransformer](https://huggingface.co/datasets/YuCrazing/ClothTransformer-dataset).
- `output/rbc-timed-method-source-and-binaries.tar.gz` contains the timed
  sources and native executables. Its SHA-256 is
  `03e5d32b867c56bde9928d09135c07149df21c734cd9cec819e76d4dd14636a9`.
