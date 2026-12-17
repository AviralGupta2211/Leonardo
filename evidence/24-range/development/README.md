# Rebuilding the eight failed requests from study 4

These examples follow disclosure of the requests. The original [results](../../23-field/) stand. All examples use procedural assets. The six general movies took 419.66 s after two preview batches of 26.15 and 24.46 s. The two optical examples took 26.44 s. Each movie has 96 frames. The Blender projects remained local. There was no blind review or matched speed measurement here.

- [Suitcase](a.mp4) and [sneaker](b.mp4) use an extending rail mechanism and shaped footwear.
- [Icicle](c.mp4) and [cloud](d.mp4) use a growing drop with a narrowing neck and an animated volume. These are authored approximations.
- [Magnet](e.mp4) and [ring](f.mp4) use constrained motion and contact positions.
- [Boot](g.mp4) and [fork](h.mp4) exercise the existing optical pipeline.

The first previews informed changes to the ice tip, cloud, support surfaces and desk color. Earlier preview receipts document development cost. For the revised examples run from the repository root with the [study dependencies](../../../docs/TAKE_STUDY_3.md) and fresh output paths.

```sh
P=evidence/23-field
python -m experiments.take_run "$P/general.json" "$OUT/probes" --blender "$BLENDER" --assets procedural --modes probe
python -m experiments.take_run "$P/general.json" "$OUT/films" --blender "$BLENDER" --assets procedural --modes on
python -m experiments.take_run "$P/optics.json" "$OUT/optics" --blender "$BLENDER" --assets procedural --modes aperture
```

The general movies use 16 samples per pixel. Optical examples use 64. Compare the movie hashes in `general-films.json` and `optics-first.json` with the corresponding letters in this folder. Rerenders on other hardware can differ. Subsequent lens parsing changes do not target these subjects.
