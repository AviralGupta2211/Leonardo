# Create a shot from any brief

`leonardo create` turns an open brief into an editable Blender project. A language model writes
the scene as a Python program. Leonardo builds it, reopens it in a new process, measures it
and returns the failures for repair.

```bash
export LEONARDO_BPY_PYTHON=/path/to/python   # Python 3.11 with bpy==4.5.18, or use --blender
leonardo create output/kettle --brief "A copper kettle comes to the boil on a stone stove"
```

## The loop

1. **Requirements.** The author turns the brief into checks. Each one quotes the brief, and a word
   the checks do not cover is listed in the result. They are locked before the first program.
2. **Program.** The author writes `build(kit)`. [`kit.py`](../src/leonardo/create/kit.py) offers
   parts, materials, light, cameras, physics, fur, water and seamless organic bodies. Plain `bpy`
   is available too.
3. **Build.** The program runs in its own Blender process with a time limit, a minimal environment
   and, where Linux allows it, no network.
4. **Measure.** A new process opens the saved project and tests it. Every scene must also
   have attached parts, materials and a sane face count.
   `visible` accepts a partly cropped object. `framed` requires the whole object in the picture.
   For either requirement, `always` and `some` examine frames in order until the answer is
   known. Whole-object framing checks every evaluated vertex unless all eight corners of its
   bounding box already prove inclusion. Near and far clipping apply in both perspective and
   orthographic views. Visibility remains a sampled surface and screen-coverage estimate.
   Advisory crop notes check the start, middle and end. Use `framed` explicitly for every part
   the camera must keep in view. [See the red-lens replay](../evidence/157-framing/README.md).
5. **Test frames.** Four small frames are rendered and checked for exposure, contrast and motion.
6. **Repair.** Failures go back to the author with the observed values. When everything passes, the
   author looks at the frames once and may ask for one more take.

The result is `checked` or `unresolved`. Both keep every take. `creative_acceptance` always says
`not reviewed`, because no check here measures beauty.

## Choose an author

- **Any command:** `--author "my-model-cli"` sends each request on stdin and reads the answer from
  stdout. A text-only author gets no look at the frames unless you pass `--looks`.
- **A coding agent or a person:** without `--author`, the command exits with code 4 and prints which
  file to read and which to write. Run `leonardo create <folder>` again to continue.

Add `--film 1920x1080` to render every frame. Use `--device METAL`, `OPTIX`, `CUDA` or `HIP` for a
GPU.

## Safety

[`guard.py`](../src/leonardo/create/guard.py) refuses files, network, private names and most
operators before a program runs. This is a filter, not a full sandbox. Run programs from an author
you do not trust in a container or a separate account.

## Evidence

[Twelve unseen briefs](../evidence/79-create/README.md): all 12 ended `checked`, with the author's
independence and the remaining visual faults stated there.
