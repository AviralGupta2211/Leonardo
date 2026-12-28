# break

A wrecking ball goes through an old brick wall at the end of the day. Four shots, ten seconds: the
swing in real time, the hit close up at one eighth speed, what stood over the hole coming down at
half speed, and the breach with the sun in it while the ball swings back.

This is the second version. The first was rejected: perfect boxes with painted mortar lines,
everything in focus, and a dry-stacked wall that spilled like toy blocks. This one was rebuilt
around those three faults (surface, depth, physics). The list of what is still wrong is at the
end, and it is not short.

    make -C films film NAME=break
    ./films/build/break --list
    ./films/build/break --mode guide --check
    ./films/build/break --mode preview --check
    ./films/build/break --mode final --resume --keep-cache
    ./films/build/break --mode final --frame 96 --png f96.png --temporal 0    # one frame, quickly

Everything is C++ with the kit: no imported assets, no video model. The same inputs give the same
bytes. The first run simulates the wall (about 6 s) and keeps the result in
`renders/break/cache/`. Delete `masonry.bake` there after changing `kit/rigid.h`: the cache knows
the settings, not the code.

## Shot list (1920x804, 24 fps, 240 frames)

| # | Shot | Frames | Lens | Speed | Camera and action |
|---|---|---|---|---|---|
| 1 | 01-swing | 0-53 | 32 mm f/4 | real time | Wide and low from the wall's shadow, into the light. Handheld; finds the ball at the top of its back swing and follows it down onto the wall. Cut on the touch. |
| 2 | 02-hit | 54-131 | 50 mm f/2.8 | one eighth | Close and square to the sunlit face. Ten frames of standing brickwork, then the joints open, the face bulges and bursts and the ball comes through. Focus is pulled forward with the debris; the camera takes a jolt at the touch. |
| 3 | 03-fall | 132-179 | 40 mm f/2.8 | half | Medium, from the ground on the rubble side, sun behind us. The ball swings out overhead; what stood over the hole lets go in clumps and the camera tilts down with it into its own dust. Bricks pass the lens out of focus. |
| 4 | 04-breach | 180-239 | 40 mm f/4 | real time | Wide, the first axis again. The sun stands in the breach and comes through the dust; the ball swings back through its own hole and out of frame. |

The hit is shown twice: on the last frame of shot 1, and again from the far side eleven frames
into shot 2. Screen direction flips at that cut (the ball travels left to right in shot 1 and
comes toward us in shot 2). That was chosen so that shots 2 and 3 look at sunlit brick. From the
other side of the line they look at shadow sides and at the shadow of their own debris.

## What is in it

**The wall** is 16.2 m of English bond, 44 courses and a coping, one brick (215 mm) thick: 6,168
bricks. Each brick is its own mesh with worn arrises and knocked corners (six wear patterns per
kind, cut with `proc::bevel_box` and `proc::cut_convex`), and carries its own bed and end joint
of mortar, recessed 5 mm behind the face, so the mortar leaves with the brick. A `shader` gives
every brick its own clay (five families from pale to overburnt), kiln flashing, pits, lime blows,
mortar smears and a fine sandy relief through `Surface::normal`. Broken faces are a fresher,
rougher red.

**The physics** is `rigid::Masonry`, written for this film and now part of `kit/rigid.h`. The
wall is fixed until it fails. The ball's first touch breaks the joints around it, weak ones
farther out. What that leaves unattached is thrown outward. Later, bricks with too little under
them hang for a moment and let go, by clumps. Bricks hit hard break into two to four pieces along
planes chosen beforehand. Of 1,222 units (single bricks near the hit, runs of two to four farther
out) 748 move and 209 break. Nothing moves before the touch (the film aborts if it does), and the
wall left standing has a toothed edge and is exactly where it was.

**The air**: 3,010 puffs of dust (from the hit, from each brick as it tears free, from breaks and
landings) are splatted into a density grid each frame and rendered as up to 128 small volumes,
lit and shadowed by the sun. 2,150 chips are `proc::shard` meshes on ballistic paths. A haze with
height falloff gives the distance.

**The yard**: paving with grit, stains and a puddle, 237 pieces of rubble settled by a rigid-body
run of their own, hoarding on feet, a scaffold, a gutted mill with window openings, a crane jib.
The ball is dented and rusted and hangs from a shackle and chain.

## Look, and why

One look for the whole film: golden hour, sun 7 degrees up, AgX, white balance part of the way
to the sun (6700 K against a 3500 K sun), contrast 1.10, saturation 0.92, halation and a short
streak off the sun, vignette, grain 0.008. Only exposure changes from shot to shot (+1.2, +1.9,
+1.8, +1.5 stops), because two shots look into the light and two away from it.

- **Low sun** because raking light is what shows relief: 3 mm of bevel and 5 mm of mortar recess
  only read when the light crosses them.
- **Shots 1 and 4 against the light, 2 and 3 with it.** Against the light the wall is a dark mass
  and the haze and dust carry the picture; with it, the brick does.
- **Shallow focus in the slow shots** (f/2.8) and a pull toward the lens as the debris comes
  forward. Motion blur is on everywhere (180 degrees); the shutter sees story time, so slow motion
  is sharp where it should be.
- **Rendered at full size**, 4 samples a pixel, with `film.temporal.radius = 3`: each frame also
  uses the samples of its six neighbours, which brings a surface that holds still to 28. At two
  thirds size the enlargement softened every arris.
- **Blur is drawn four times over** (`film.temporal.streak = 4`). Frames cannot share what blur
  mixed: the ball's streak, a brick in flight, the soft rim of a brick out of focus in front of
  the wall. The kit marks those pixels, gives them 16 samples and smooths the blur over what the
  other frames show of the wall behind (`kit/docs/temporal.md`). The first stills of this
  version, made before the kit did that, showed the ball frozen with faint arcs beside it and
  speckled bricks in the air. On a crop of frame 146, seven times the samples looked the same as
  four, so the film uses four. It is what makes the slow-motion shots expensive.
- **Denoiser `keep_motion = 100`**: at the suggested 3 the panning first shot got no filtering at
  all behind the ball, at 10 every brick in the air and the returning ball kept the grain of four
  samples, and at 40 the faster bricks still wore a fringe of it. Only streaks longer than 100
  pixels keep their unfiltered samples now: the ball in the last frames before the hit.
- **The denoiser is told about the dust, the crane and the far mills** (next section). Without
  that, nothing behind dust was filtered at all.
- **Dust**: paths stop after four bounces and the sky is dim, so dust in the shadow of the debris
  rendered as a dark veil, like smoke. It now gives off a little light of its own in proportion to
  its density (`g_dust_glow`), which makes it paler than the brick behind it, as dust is. That
  is a stand-in, not physics. Its density is 2.5 in shot 2, 5 in shot 3 and 1 in shot 4, where
  it leans forward (`anisotropy` 0.5) to carry the sun; with the sun behind the camera it leans
  back (-0.25), because the kit's volumes have one lobe.
- **Mortar on the hidden faces.** A brick does not come out of a wall clean. Beds, ends and the
  side that faced the other leaf carry a film of lime and patches of mortar, so a flying brick
  shows pale and red faces, not six red ones.

## What the denoiser is told

The owner's complaint about an earlier film was shimmer. Looked at pixel for pixel, the first
full-quality stills of this one had it too: salt and pepper all through the dust, sparkle on the
crane, speckled bands on the mills. Three causes were found, all in what the kit's denoiser is
given to steer by, and all three are repaired in `film.cpp` just before the filter runs
(`dust_guides`, `crane_as_sky`, `far_as_one`; `BREAK_GUIDES=0` switches them off). A fourth was
found on the finished film and is repaired the same way in the two shots that look into the
light (the kit's `flat_normal`, added for this film; `BREAK_FLATN=0` switches it off).

- **Dust.** A sample that scatters in a volume reports the volume's albedo and no normal
  (`render.h`, `trace_path`). Behind dust a pixel's albedo is therefore a chance mix of dust and
  brick, and its normal is shorter than 1 by the share of samples the dust took. The filter
  multiplies two pixels' normals and raises the product to the 32nd power: with a tenth of the
  samples scattered that is 0.001, so nothing with dust in front of it was filtered. The repair
  works out from the frame's own dust grid how much of the light the dust takes on the way to each
  pixel's surface, reads the share it took of that pixel's samples off the normal's length, and
  rewrites albedo and normal to what endless samples would have left.
- **The crane** is a lattice two or three pixels wide in the haze. A strut has too few pixels of
  its own kind to borrow from, so the noise of the lit haze stayed on it. For the filter it is
  made part of the sky.
- **Beyond 30 m** a pierced wall seen at a slant changes depth and normal from pixel to pixel.
  Those three guides are replaced by their local averages there, so that far pixels are told apart
  by brightness alone. The skyline stays sharp because sky and not-sky never mix.
- **Rough brick.** The normal the filter steers by is the shading normal, sandy relief included.
  On a brick face two neighbouring pixels then rarely count as the same surface, and almost
  nothing is averaged: on the dark wall of shot 1 the filter took the noise of one four-sample
  frame down by half where it should take nearly all of it. That face has only bounced light,
  and in the first finished film it was covered in bright specks: on frame 41, 4.5% of its pixels
  stood more than 10 steps above their surroundings. Where a 7 x 7 neighbourhood agrees on a
  direction, the pixel is now steered by that direction, and the count on that frame is 0 (on frame
  207 in shot 4, 1.8% became 0.3% on the wall in shade and 5.2% became 2.7% where the sun
  grazes it). The brick's texture is in its albedo, which the filter divides out, and stays: a
  frame of the sunlit wall rendered both ways shows the same pits and the same clay. Shots 1
  and 4 were rendered again with it. Shots 2 and 3 look at sunlit brick, where a trial frame
  showed next to no difference, and were not; `BREAK_FLATN_ALL=1` applies the repair there too.

The first three were measured on twelve consecutive final-quality frames of a 480x300 window in
shot 4 (frames 186 to 197), as the mean change of a pixel from frame to frame beyond its steady drift, in 8-bit levels:
3.26 before, 1.85 after, and what is left sits on edges that the handheld camera really moves.
The same window in shot 2 went from 6.3 to 4.2. Against a 160-sample render of the same frames
the repaired picture is the closer of the two. The three repairs together cost about a second a
frame.

Two things this does not get right. A wall in shade behind sunlit dust comes out of the filter a
little clearer than 160 samples show it, because the wall's pattern is printed onto the dust's
light. And scaffold tubes on the far mill are smoothed away with the speckle.

## Cost

The final was rendered here on four cores with all four threads, at 1920x804 and 4 samples a
pixel: **2 hours 3 minutes** for the 240 frames. 116 of the 123 minutes are rendering; the
filter, the grade and the encoder are the rest, and the score and the join take 2 s. The limit
set for this film was 60 minutes. It is over by a factor of two.

The film on disk is from two runs. Shots 2 and 3 are from the first full run. Shots 1 and 4
were rendered again afterwards (`--shot 1,4`, 20.6 minutes) with the fourth denoiser repair and
with the kit's corrected motion buffer, and the table gives those times; in the first run they
took 6.1 and 14.2 minutes.

| Shot | Frames | Minutes | Seconds of rendering a frame |
|---|---|---|---|
| 1, the swing | 54 | 7.2 | 5 to 10 |
| 2, the hit at one eighth speed | 78 | 59.0 | 12 to 22 while the wall stands and opens, 28 to 40 as it bursts, 42 to 72 once bricks in flight fill the picture |
| 3, the fall at half speed | 48 | 43.6 | 45 to 63 |
| 4, the breach | 60 | 13.3 | 10 to 15 |

The two slow-motion shots are 84% of the time. In them nearly every pixel holds something in
flight or out of focus (loose bricks cover up to 85% of the picture in shot 2), and those are the
pixels the kit gives four times the samples (`film.temporal.streak = 4`, see "Look, and why").
Frame 116 rendered alone without them (`--temporal 0`) takes 18.7 s on four threads; in the film
it took 63 s. The estimate made before the kit did this, 56 minutes, was for a picture with the
ball frozen and the flying bricks speckled.

What would buy time, none of it tried on the finished film: `BREAK_STREAK=2` (the film reads
`film.temporal.streak` from it), judged on three frames in a row of the burst at full size and
not on a still; dust blocks of 32 nodes instead of 20 (`Dust::BLOCK`), which took 7.5% off shot 3
and nothing off shot 2 when it was measured on stills; and leaving out the chips
(`BREAK_CHIPS=0`), which took 7% off a burst frame.

The guide (960x402) takes 2.8 minutes and the preview (480x201, 8 samples, with the score) about
12 minutes on two threads. The wall's simulation takes 5.2 s and is cached.

What the air costs, on frame 96 (shot 2, one frame alone with `--temporal 0`, two threads, timed
before the kit gave blurred pixels more samples):

| | Seconds | |
|---|---|---|
| as it is: dust volumes and chips | 31.3 | |
| without dust (`BREAK_DUST=0`) | 26.5 | the volumes are 18% of the frame |
| without chips (`BREAK_CHIPS=0`) | 29.2 | 2,150 chips are 7% |
| dust as 3,000 soft cards with `Surface::opacity` (`BREAK_DUST=2`) | 184.9 | six times the whole frame |

Soft cards were the cheaper idea on paper. They are not: a ray through the burst crosses dozens
of half-transparent cards and every crossing is another surface hit. Volumes were chosen on this
measurement.

## Checks

`--check` passes on this source in all three modes: 40 expectations written before rendering, 17
of them about exposure, which the guide does not measure (guide: 23 passed, 17 skipped; preview
and final: 40 passed). That nothing in the wall moves before the ball touches it is checked in
the simulation itself, in world space, because the first camera pans and the kit's `still()`
measures drift on the screen.

The kit's review of the finished film (`tools/review.py renders/break --mode final`) **fails
it on one count: shimmer in shot 3**, 4.28 steps against a limit of 3, with the worst patch at
6.33 (column 7, row 2). Shots 1, 2 and 4 read 1.98, 3.00 and 1.40, so shot 2 sits on the limit.
Before shots 1 and 4 were rendered again they read 2.36 and 1.68, and their worst patches 3.70
and 2.65 where they now read 2.37 and 1.80.
The failing patch is standing wall under a camera that tilts 7 to 10 pixels a frame. With three
frames lined up on that patch, flat brick faces change by 2.3 steps from frame to frame, against
1.5 to 1.8 on the wall of shot 2 while its camera holds still; with single-pixel grain averaged
out, 0.9 to 1.7 against 0.4. Three frames in a row of the patch at full size show the same
bricks with nothing crawling on them (frames 147 to 149). So most of the reading is brick texture
sliding under a measure that takes slow movement for stillness, and the remainder is no larger
than the error of lining frames up by a shift when the camera really turns. The review's number
for a shot with a moving camera is an upper bound; it is left failing here, because a measure
that cannot tell this from noise should not be argued into passing.

The score comes out at -14.0 LUFS and -1.57 dBTP, and the finished file, after the AAC encoder,
reads -14.1 LUFS and -1.4 dBTP. Mastered to the kit's default ceiling of -1 dBTP the file read
-0.9, over the review's limit of -1: the encoder adds a fraction of a decibel. `score()`
therefore sets `mix.master.ceiling_db = -1.5f`.

What the simulation says of its own last second: of 3,806 bodies, 42 still creep, all under
30 mm/s. 36 of them are one patch at the edge of the breach, 2 to 3.4 m up, that moves 5 to 10 mm
in that second and is gathering speed; the others lie in the heap. One brick is still falling,
and two shiver where they lie, by 6 and 7 mm of path in the second. All of that is under a pixel
in the wide last shot, but a longer film would have to show that patch come down or hold.

The same inputs give the same bytes: the binary that made shots 1 and 4 rendered frame 20 twice
more as a full-quality still, once on four threads and once on two, and the two files are equal
byte for byte. The film's own frame 20, graded again from the cache with `--regrade`, differs
from those stills by one step of 255 in 2.8% of the pixels and by nothing more, because the
cache holds half floats. Shots 2 and 3 were made by the binary before it, and the corrected
motion buffer may change single pixels of them, so they are not claimed to repeat from this
source to the byte.

The masonry and the cut shapes have their own tests in `kit/tests/rigid_test.cpp` (17 checks) and
`kit/tests/proc_test.cpp` (15 checks). Both pass.

## What is still wrong

The film on disk is not a current build. Its shots were rendered by two builds of the kit,
before a saved frame could say what had made it. The film now declares `scene_revision`, and
every `BREAK_` variable that is set becomes part of what its saved frames are (the three read by
the grade alone, `BREAK_TEMP`, `BREAK_SAT` and `BREAK_EV`, of what its clips are). A build from
this revision would render all four shots again, which takes about two hours.

Worst first. Judged on the finished film, as three frames in a row at full size in each shot
(frames 71 to 73, 86 to 88, 98 to 100, 104 to 108, 112 to 116, 122 to 131, 134 to 136, 144 to
149, 154 to 179, 186 to 188, 206 to 208) and on whole frames. The judge here reads stills: nobody
has watched the film play.

1. **The flying bricks still look manufactured.** Every brick is the same box, a break is a flat
   plane, and the pieces are two to four tidy blocks. There are no crumbs, no spalled faces, no
   brick that loses a corner in the air. Where the filter works hard (out of focus, behind dust)
   the sandy grain of a face goes and it turns smooth, nearer painted than fired. In frame 116
   this is the first thing a critical eye sees.
2. **The dust is a soft haze, not a cloud.** It has no billow, no rolling edge, no dense core
   coming out of the hole, and it does not settle on anything. Its brightness in shadow is a
   constant added by hand (`g_dust_glow`), standing in for light the render does not follow. In
   shot 2 it is thin, and the shadow it throws on the sunlit wall in a sun 7 degrees up is a
   soft dark patch that can be taken for dirt on the lens. A wall in shade behind it comes out
   clearer than it should (see "What the denoiser is told").
3. **The wall bulges like a sheet.** What the shock frees is thrown outward by a smooth rule, so
   for a tenth of a second the bricks leave in bond, as a dome, before they tumble. Real
   brickwork tears into wedges and slabs. Clumps are separate bricks let go together: they keep
   formation only until something touches them. Nothing leans, nothing cracks away from the hole
   through standing work, and no bonded panel of a square metre drops whole.
4. **It takes two hours to render**, twice the limit set for it (see "Cost"). Ten seconds of
   film at that price cannot be revised more than once or twice a day on this machine.
5. **The ball is hard to find in the close shot.** It is there, dark and dusty behind the bricks
   it pushes, and by frames 122 to 131 it is a large dark sphere, but the frame where it "comes
   through" shows debris and a dark shape rather than nearly eight tonnes of steel. It is also
   not slowed by what it hits: it keeps 86% of its speed by a constant, and its chain never
   slackens.
6. **The review fails shot 3 on shimmer**, and shot 2 passes by nothing (see "Checks"). The
   evidence says the tilting camera and not noise, but that is a reading of crops and of numbers
   made for the purpose, not a pass.
7. **Blur is soft where it should be clean.** Bricks out of focus keep a faintly rough outline
   (frames 144 to 146), bricks close to the lens are a smear with no texture left (134 to 136),
   and the ball's outline is grainy against the bright haze in shot 4 (frame 206).
8. **Through the breach in shot 3 there is a flat pale sky.** The camera is low and looks up, so
   the hole shows haze and nothing that stands in it. It reads as a backdrop.
9. **Against the light the wall is nearly black** (shots 1 and 4). That is the look, but it means
   half the film shows little brick texture. The foot of the breach in shot 4 is lost in the dark:
   the heap that should lie there cannot be seen. In the first finished film that dark face was
   also covered in fine bright specks; that is repaired (see "Rough brick" above), and what is
   left is on the part of the wall the sun grazes, left of the breach in shot 4: 2.7% of its
   pixels still stand more than 10 steps above their surroundings on frame 207.
10. **The background is thin.** The mills are slabs with window openings and the crane a lattice
    of a few bars. The scaffold on the near mill is smoothed away by the far-distance repair. At
    native size the mills look painted: the filter leaves soft blotches where the haze was noisy
    and tears the edges of the window openings (frames 206 to 208), and the shadow one mill
    throws through the haze lies across the other as dark slanting bands that not everyone will
    read as shadow (frame 20). No machine swings the ball: the chain just leaves the top of the
    frame. No figure gives scale.
11. **Screen direction flips at the first cut**, to keep shots 2 and 3 in sunlight. Some will read
    it as a mistake.
12. **The collapse still fans.** Over the hole, courses that have lost one end swing down like
    flaps for a few frames (shot 3, around frame 158) before the clumps break up.
13. **Nothing marks the ground.** Bricks land on paving that takes no dust, no scuffs and no
    shadow of the cloud's grit; the heap after the collapse is a pile of clean bricks.
14. **The last half second is still**: the ball has left and nothing moves but the fade.
15. **The sound has not been heard by anyone.** The score is generated and its hits are placed
    from the simulation's own impacts, but it was only measured, not listened to. The limiter
    takes 6.4 dB off the loudest moment, which is a lot.

[SKILL-NOTES.md](SKILL-NOTES.md) belongs to the first version of this film: notes a fresh agent
kept on what the `cpp-film` skill failed to tell it.
