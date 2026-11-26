# Candidate completeness for certified broad-phase reuse

Let each primitive have a stable ID, a declared nonnegative reach, and a
closed axis-aligned box covering the geometry requested by the caller. A
discrete request covers a single state. A swept request requires the caller
to supply a bound covering its entire requested motion interval. Each
cached envelope must contain the corresponding box expanded by its reach.
The cache contains every pair of intersecting envelopes, irrespective of
the current collision mask.

**Completeness.** If two reach-expanded query boxes intersect, a point in
their intersection also lies in both cached envelopes. The pair therefore
appears in the exhaustive envelope relation. If an envelope expires, all
incident edges must be rebuilt against the current envelopes before any
result can be consumed. Unchanged envelopes retain exactly the same edges
between themselves. This argument applies inductively after each repair,
including simultaneous expiry at both ends of an edge. Filtering by the
current collision masks and the current query predicate then yields the
exact requested pair set when the predicate is evaluated exactly and
the envelope bounds are conservative. Stable IDs and a consistent query contract
are preconditions. Changes that violate those preconditions require a
new index or a complete reference query.

The proof is in real arithmetic. A corresponding floating-point guarantee
must justify outward rounding of composed padding and motion bounds and
check boundary decisions with an independent higher-precision oracle.
A failed rebuild must preserve the previous complete state or invalidate
it before a caller can submit another query. Primitive-level continuous
contact and penetration are properties of the downstream geometry and
solver contract.

## Observed floating-point boundary failure

In both experimental frontiers, initialize point A at $x=-1$ with skin
1 and point B at $x=10^{-17}$ with skin 0. Both have zero reach, matching
masks, and identical other coordinates. The upper end of A's initial
envelope is the floating-point successor of zero, so the initial pair is
absent. Move A to B's position. Binary64 subtraction rounds A's face
displacement to exactly 1 and the comparison fails to invalidate A. The
points now overlap while the cache still omits the pair. Common-translation
normalization introduces an additional subtraction whose rounding must be
included in any implementation proof.

This fixture sets the boundary of the experimental evidence. Candidate
parity in the native timing cohorts is an observation on those inputs.
The later source revision checks a conservative bound on the normalized
face residual and has regressions for both ordinary and translated motion.
The archived timed executables precede this correction.

For a separate stationary case, move the skin budget of A into its reach
and leave both points stationary. Rounded gap evaluation accepts the pair
because the gap rounds to 1. The initial envelope relation can still omit
it. This mismatch between the rounded final predicate and envelope
construction remains open. An independent binary-rational boundary oracle
is needed for a general floating-point completeness claim.

The work avoided between queries is the maintenance of certified pairs
between unchanged envelopes. Include the cost of detecting violations,
finding all incident edges, and emitting the complete pair stream in
any performance comparison. Dense candidate output has a quadratic
worst case even when every envelope remains valid.

The containment argument also applies to fat AABBs. A research claim needs
to identify an additional property, such as a cheaper composable expiry
schedule across solver requests, and demonstrate it under the same
candidate semantics. OGC already uses solver displacement bounds and
solver-integrated BVH updates already target localized deformation.
IPC Toolkit provides a concrete external LBVH comparison once the
primitive, filtering, precision, and output contracts agree.

- [Offset Geometric Contact](https://ankachan.github.io/Projects/OGC/)
- [Solver-integrated deformation-aware BVH](https://pubmed.ncbi.nlm.nih.gov/42672017/)
- [IPC Toolkit LBVH release documentation](https://github.com/ipc-sim/ipc-toolkit/releases)
