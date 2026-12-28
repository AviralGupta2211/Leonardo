# Replay a parent cut and a shorter version

Leonardo can revise timing while preserving the source identity of every retained
picture. Run this synthetic example from the checkout root with Python 3.11+.

```python
from experiments.portrait_cut import Shot, compile_edit, diff_edit, verify_edit

shots = [Shot("open", 96), Shot("pass", 144)]
parent = [("open", 0, 96), ("pass", 0, 144)]
cut = [("open", 0, 72), ("pass", 24, 144)]
plan = compile_edit(shots, cut, fps=24, sample_rate=48000)
verify_edit(shots, cut, plan)
assert len(plan) == 192
assert (plan[72].shot, plan[72].source, plan[72].master) == ("pass", 24, 120)
assert plan[72].sample_start == 144000
assert plan[-1].sample_end == 384000

delta = diff_edit(shots, parent, cut, after_titles={72: "Arrival", 73: "Arrival"})
assert delta.changed == ((72, 240),)
assert delta.rebuild == ((72, 74),)
```

Keep the same ordered catalog for both cuts. Each shot has a unique ASCII id
matching `[A-Za-z0-9][A-Za-z0-9_-]*` and a positive integer frame count. Select
at most one nonempty interval per shot in catalog order. All indices start at
zero and all stops are exclusive. The edit must contain at least one interval.

`master` counts through full sources, including skipped frames. Output frame
`i` starts at PCM sample `i * sample_rate // fps` and ends at the next boundary.
Rates are positive integers with at least one sample per frame. The defaults
are 24 and 48000. Pass the same rates to `verify_edit` and supply the intended
edit independently. It raises `ValueError` for missing, extra or mismatched records.

`changed` covers output positions that differ, including removed frames.
`rebuild` covers new output positions whose source picture and title combination
was unavailable anywhere in the parent. Use `before_titles` and `after_titles`
to map each cut's output indices to text. Omitted text means an empty string.
Reuse assumes unchanged sources, styling and frame-independent processing.
Recompile the output clock after a trim. These checks cover mappings only.
A production still needs to check decoded pictures and audio against a full rebuild.

Run the synthetic controls, including deliberately misaligned records, with

```sh
python3 -B -m unittest discover -s tests -p test_portrait_cut.py
```
