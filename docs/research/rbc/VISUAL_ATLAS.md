# Contact Atlas

Open `output/rbc-visual-gallery/contact-atlas.html` in a WebGL browser.
The HTML embeds its renderer and source data. Drag to orbit, scroll to zoom,
and use the timeline to inspect individual saved states. MP4 and PNG exports
are in the same directory.

| View | What it shows |
|---|---|
| Contours | The maximum absolute percentage change of incident edge lengths at each vertex, relative to the initial mesh of that run. The renderer interpolates the values on the actual triangles and draws isolines. The shared color scale saturates at its labeled upper bound. |
| Particle motion | Native cloth vertices colored by displacement per saved frame. Every fourth vertex has a trail through up to ten preceding recorded positions. |
| Geometry comparison | The prepared rounded fold and the initially overlapping control, with a shared frame, camera, and color scale. The initial states differ. The recorded endpoint counts agree with the independent Run 4 audit. |
| Solver timing | The first preregistered `fold` seed pair from Run 3. V4 and Flat share the audited SAP positions and display each policy's recorded audit-off step and broad-phase times. The viewer also reports the nine-trial result. |
| Workload map | Run 2's 54 discrete material, motion, and budget cells. Each column shows the geometric mean over four seed bundles. Height is the base-two logarithm of V4 time divided by Flat time, with the parity plane at 1×. |

The color fields describe captured motion and geometry. The independent
geometry audit enumerates strict crossings at sampled states. The
[frozen result](FROZEN_FINAL_RESULT.md) describes the comparison scope and the
separate external challenge that favored V4.

## Rebuild from the archived runs

The exporter requires Python with NumPy and the existing Run 2–4 output
directories. It validates all twenty policy mesh files against their
recorded hashes. Download the Three.js runtime into an ignored output
directory. The renderer uses the standalone Three.js 0.160.1 distribution
under the MIT license.

```sh
mkdir -p output/rbc-visual-gallery
curl -fsSL https://cdn.jsdelivr.net/npm/three@0.160.1/build/three.min.js \
  -o output/rbc-visual-gallery/three-r160.1.min.js
python3 scripts/build_rbc_visual_atlas.py \
  --run2 output/rbc-final-run02-heldout-01/RUN02_HELDOUT_RESULTS.json \
  --run3 output/rbc-final-run03-coupled-01 \
  --run4 output/rbc-final-run04-geometry-01 \
  --three output/rbc-visual-gallery/three-r160.1.min.js \
  --output output/rbc-visual-gallery/contact-atlas.html
node scripts/capture_rbc_visual_atlas.cjs \
  output/rbc-visual-gallery/contact-atlas.html output/rbc-visual-gallery \
  /absolute/path/to/playwright
```

Capture uses installed Chrome, the Playwright Node module, and FFmpeg. The
camera motion is for presentation. Playback uses the original saved states
in order, with repeated frames for display pacing. Outputs are 1440 × 810
H.264 clips at 24 fps. Both commands protect existing output files from
overwrite.

Visual references: [Offset Geometric Contact](https://graphics.cs.utah.edu/research/projects/ogc/)
for aligned simulation comparisons and [ParaView](https://docs.paraview.org/en/latest/ReferenceManual/colorMapping.html)
for scalar transfer functions and legends.
