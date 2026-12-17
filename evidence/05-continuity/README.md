# 05 · Protect the camera pan and repair one bad frame

The challenge adds one anomalous key to an otherwise smooth horizontal sensor shift. The detector sees the rendered sequence and the camera projection of the evaluated robot. It searches for an abrupt reversal in the projected center and separately searches horizontal alignments of the neighboring PNGs over ±25% of the picture width. It requires agreement in direction and magnitude. A correction is only allowed if the editable track explains the observation.

```sh
leonardo improve --case jolt --frames 96 --width 960 --samples 16 --out output/jolt
```

[Independent motion evidence](motion.json) · [Cost, measurements and proposal](report.json)

On frame 47 the projection shifted −12.5124% of the width and image alignment estimated −12.5%. The measured shift is 120 pixels at 960 × 540. Alignment reduced the two-neighbor error to 14% of its original value. Leonardo estimated the intermediate key from its neighbors. Only index 47 (one-based) in the sensor shift track changed, from 0.126981 to 0.001977. All other keys and scene parameters were preserved. The second full sequence contained no confirmed jump. Two complete takes cost 51.04 s on the Mac.

![The camera jumps for a single frame](before.png)
![Corrected camera key at the same time](after.png)

The model covers isolated horizontal timing errors. It leaves unexplained jumps unresolved. It does not judge cuts, camera shake as artistic intent, vertical shifts or arbitrary temporal artifacts. For an intentionally abrupt move, choose another contract. The fixture was designed to be solvable. Passing it is a regression result.
