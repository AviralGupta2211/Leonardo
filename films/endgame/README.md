# endgame

A tabletop macro film: the last move of a chess game. A brass queen glides to the back rank,
the focus goes from the glass king to her, and the king is laid down. It is built to show what the
path tracer does best: solid glass that refracts the board and the pieces behind it, turned brass,
polished marble, one soft box and a warm strip of rim light, and a lens open wide enough that the
room behind melts into ovals. The position is a real mate (Qe8#, king g8 behind f7 g7 h7, rook e1
behind the queen), so the move means what the picture says it means.

Build and run from the repository root:

    g++ -std=c++17 -O3 -march=native -ffp-contract=off -pthread -I films films/endgame/film.cpp -o films/build/endgame
    ./films/build/endgame --mode final --resume --keep-cache
    ./films/build/endgame --mode final --frame 150 --png f.png --temporal 0     one frame, quickly
    ./films/build/endgame --score-only out.wav        the soundtrack alone
    EG_STATS=1 ./films/build/endgame --mode final --frame 40 --png f.png     rays and seconds for a frame

## Shot list

1920x804, 24 fps, 10.0 s, 240 frames. All three cameras sit on the glass side of the board, so the
light stays behind the pieces in every shot and the cuts keep screen direction.

| # | Shot | Frames | Size | Lens | Camera move | Light | Feeling | Sound |
|---|---|---|---|---|---|---|---|---|
| 1 | 01-quiet | 0-77 (3.25 s) | Close-up of the glass king on the left third; its pawns, the brass army and the lamps soft behind | 65 mm, f/2.4, focus 0.58 m | Slow truck and push, 6 cm in all, linear so it is already moving at the fade-in | Soft box top-back, warm strip from the right, lamps as bokeh | Stillness; the game is already decided | Room tone, dark pad swelling in |
| 2 | 02-the-move | 78-155 (3.25 s) | Two-shot down the back rank from the corner: king near, the queen's square 9 cm behind it | 50 mm, f/2.2 | Creep of 2.5 cm; the queen glides four squares (frames 85-122) and passes behind the glass king, which bends her; rack focus king to queen (frames 125-144) | Same rig, now raking the frame of the board | The decisive move, seen through the loser | Stone slide, a knock and a bell (A5) on the stop at frame 122; a second tone (E6) as the focus arrives |
| 3 | 03-resign | 156-239 (3.5 s) | King and queen side by side on the same rank | 65 mm, f/2.4 | Slow push-in; the king is tipped from frame 168, falls, hits at frame 195, rocks twice and rests; focus follows it down; fade from frame 226 | Same rig | Release; it is over | The pad thins out before the fall; glass on stone at each impact, a low bell (A4), tail |

## Look, and why

- **Scale and lens.** Pieces are life size (king 104 mm with its cross, squares 55 mm), so the
  f-numbers mean what they say: at 0.5 to 0.6 m a 65 mm lens at f/2.4 holds about one piece in
  focus and turns a lamp two metres back into an oval about a sixteenth of the frame width tall.
  `Camera::squeeze = 1.8` narrows the pupil, which gives the tall anamorphic ovals.
- **Pieces.** Each is a `shape::lathe` of a profile I drew in millimetres; three rounds of corner
  cutting (`turned()`) round every corner of the profile, so no edge on a piece is sharp. The
  king's cross is the lathed rod plus one small capsule.
- **Board.** 64 separate tiles with rounded corners and edges (`rounded_slab`, exact normals), a
  polished brass inlay and a walnut frame with a 2.5 mm round. The grooves between tiles are what
  make it read as stone and not as a texture.
- **Glass.** IOR 1.52 with a slight cool tint. Caustics stay off: at 16 samples the focused light
  would be noise, and with them off the glass still shows the board, the queen and the soft box.
- **Light.** One 1.3 x 0.8 m soft box above and behind the board (from every camera), so the
  stone is lit toward the lens and every piece gets a top edge; one warm strip (0.07 x 0.5 m,
  2900 K) behind right, which draws the long orange line down the queen. A custom sky gives a
  barely visible warm band at the horizon so the glass has something darker than black to cut
  against. The lamps are one mesh whose shader emits: the renderer shows, refracts and reflects
  them, but spends no light samples on them.
- **Grade.** AgX, +0.35 stop, slight warmth, 7% bloom, a little halation and vignette, fine grain.
- **Noise.** Every final frame also uses the samples of three frames on each side
  (`film.temporal.radius = 3`, `kit/docs/temporal.md`), so glass and brass that hold still carry
  112 samples and change far less from frame to frame. Out-of-focus areas are where even that
  falls short, so `film.denoise` runs the kit's denoiser and then `defocus_smooth`: each pixel is
  averaged over a small ellipse that is a share of its own circle of confusion, counting only
  samples whose own blur reaches it, with the radius tapering to zero at anything in focus. Sharp
  pixels are never touched.
- **Motion.** The king's fall is simulated once (`fall()`): a slow push to the tipping angle, an
  inverted pendulum, three rebounds. The same table gives the picture its angle and the sound
  its impact times. The piece is dropped to contact at every angle, so it never floats or sinks.

## Sound, and why

Stereo, 48 kHz, mastered by the kit to -14.0 LUFS integrated and -1.1 dBTP (measured with
`tools/sound.py`: loudness range 4.4 LU, no clipping, no DC). Room tone (two unrelated pink noises
between 70 Hz and 1.4 kHz), a dark pad on A with its fifth and, from the queen's move, the ninth,
low-passed at 1.5 kHz. The pad swells toward the move and drops by 8 dB before the king falls, so
the loudest moments are the two events: the bell at 5.1 s and the glass at 8.12 s. Every event is
placed from the same constants as the picture (`SLIDE_1`, `RACK_0`, `fall().hit_time`).

## Review rounds

Scores are 1 to 10, judged harshly on stills at 960 px and on consecutive preview frames.

| Round | Light | Composition | Motion | Materials | Sound | Overall | What I changed next |
|---|---|---|---|---|---|---|---|
| 1 (blocking, 8 spp) | 5 | 5 | not judged | 5 | not written | 5 | Lamps were ragged dots and everything out of focus was speckle: opened the lens to f/2.4, added `defocus_smooth`, made the lamps larger, gave the room a faint glow. Cameras were so low that the board was a sliver and the side of the frame a black bar: raised all three. |
| 2 (final-mode stills) | 6.5 | 6.5 | 6 | 6.5 | 5 | 6.5 | Wood read as pale laminate: darker walnut, less gloss, thinner frame. Rim light was two dots: replaced the spot with a tall strip. The mix was a wall (2.2 LU): darkened and shaped the pad, cut the slide noise by 6 dB. The falling king had a stair-stepped outline (kit denoiser, see below): kept raw samples around moving pieces and tripled the samples on the 7 fastest frames. Baked the marble (a fifth of the frame time) and turned the lamps from lights into an emitting mesh. |
| 3 (final stills at 960x402, the whole preview, review tools) | 7.5 | 7 | 6.5 | 7 | 7 | 7 | The king's cross was 3% from the top edge in shot 2 (metrics): raised the aim by 7 mm. `review.py` failed the film for two black frames at the head: the picture now comes up from half and sinks to a fifth, never to black. Shots 1 and 3 were rendered again and the tool now reports no faults. |

What the tools measured on the delivered preview (`review.py`, last run after the final join;
`renders/endgame/preview/review/review.md`): probe, cuts, flicker, sound and shots all ok, no
measured faults. Both cuts are found on their frames (78, 156); no black, frozen or flash frames
and no luma jumps; worst clipped white 0.05% of a frame (shot 2). From the metrics files the king
stays inside the frame in every shot (box y 0.09 to 0.89 in shot 1, 0.10 to 0.98 in shot 2, 0.10
to 0.85 in shot 3) and so does the queen. Sound: -14.0 LUFS, -1.1 dBTP, loudness range 4.4 LU,
and the two loudest moments sit on the fall (8.3 s) and the bell (5.3 s). Motion was checked on
strips of consecutive preview frames (`renders/endgame/r1/shot2-sheet.png`, `fall-sheet.png`):
the slide, the rack and the fall are continuous, with no popping.

The preview was rendered one shot at a time (`--shot N`, to stay under four minutes a command)
and joined with `--mode preview --resume`.

Round 4 was the first viewing by someone else, and the verdict was that the film had too much
shimmer and noise and that its quality was degraded a lot. Both were true and neither showed in
the three rounds above, which judged stills at 960 px and a shimmer figure averaged over the
whole frame (2.1 against a limit of 3). At full size, frame against frame, the glass pieces
changed by 7 to 11 8-bit steps, and the picture was soft because it was rendered at 1280x536 and
enlarged. What changed: the film is rendered at full size, every frame uses its six neighbours,
and the grain went from 0.018 to 0.010.

Two more faults showed when that second version was looked at in full size, three frames in a
row. The falling king was speckled for eight frames, because blur is the one thing frames cannot
share; the kit now finds those pixels, draws them again and smooths the blur (`temporal.h`). And
a band along the front of the board, about 60 pixels high, sparkled in every shot. The board's
inlay ends in triangles a thousand times longer than wide, on which the renderer worked out a
false motion: 45 pixels of a board that stands still reported up to 27 pixels of it, and
`keep_moving_raw` gave everything within reach of them its unfiltered samples back. The renderer
now takes the motion of such triangles from the ray (`render.h`, with a test). Nothing in the
film's source changed for either repair.

Mean change of the picture from one frame to the next, in 8-bit steps of luma, inside five boxes
over frames 20 to 60 of each delivered file. That is shot 1, where the camera creeps and nothing
else moves, so part of what is left is the picture itself and its grain:

| Box, in pixels of the frame | First version | Second | Now |
|---|---|---|---|
| Glass king, head and neck (640,150 to 720,440) | 9.2 | 4.3 | 4.3 |
| Glass pawn on the left (290,420 to 370,620) | 9.8 | 2.7 | 2.9 |
| Glass pawn right of the king (885,410 to 960,590) | 6.9 | 1.5 | 1.6 |
| The king's base (600,560 to 760,640) | 10.7 | 3.9 | 3.9 |
| Front of the board (880,640 to 1140,715) | 11.8 | 4.3 | 3.0 |

The second version brought the large step. Between it and this one only the front of the board
moved, which is where the false motion had put the unfiltered samples back. The worst patch of
the picture shimmers 1.66, 1.58 and 1.07 steps in the three shots against 4.66, 4.64 and 2.85 in
the first version (limit 4, `tools/flicker.py`). `review.py renders/endgame --mode final`
reports no measured fault (`evidence/80-cpp-films/reviews/endgame-review.md`).

Why not higher than 7: the light is handsome but safe; shot 1 has a busy background (five brass
shapes and a dozen lamps behind one glass king); the fall has no cause and its fastest frames are
rough; the brass has no visible machining.

## Render time

Final mode: 1920x804, 16 spp, depth 10, three frames on each side, denoised.

The whole film was rendered on four cores in 63.2 minutes (26.2, 17.7 and 19.2 for the three
shots), 57.3 of them in the renderer. A frame takes 9 to 22 seconds, and the seven frames in
which the king falls fastest (190 to 195 and 197) take 37 to 44, because the film gives them
three times the samples. Other work shared the machine for the first ten minutes of shot 1. A
lone still renders its six neighbours too and takes about four minutes, so look development uses
`--temporal 0`.

| Version | Setting | Minutes | Shots |
|---|---|---|---|
| First, turned down | 1280x536 enlarged to 1920x804, 16 samples | 25.6 | 9.0, 7.7, 8.8 |
| Second | full size, three frames on each side | 47.6 | 16.5, 14.0, 17.0 |
| Now | the same, with blurred pixels drawn again and smoothed | 63.2 | 26.2, 17.7, 19.2 |

At 16 samples a frame traces about 29 million rays at 1280x536 (`EG_STATS=1`), whatever else
the machine is doing.

## Kit problems met

Nothing in the kit was edited while the film was made. Since then items 1 and 2 are handled in
the kit, by `temporal.h`: it marks the pixels that blur mixed from two surfaces, has the renderer
draw them again and smooths the blur. The film's two workarounds are also in `post.h` as options
of the denoiser (`keep_motion`, `defocus`); the film still uses its own. Item 5 is repaired:
render sizes are rounded to even numbers. A ninth problem was found on the second full-size
version and repaired in the kit: the motion buffer on sliver triangles (see round 4 under
"Review rounds").

1. **`post.h` `lk::denoise_frame` with motion blur** (with the buffers `render.h` `rt::centre_ray`
   fills). The outline of an object that moves during the exposure comes out in ragged steps
   along its unblurred shutter-open silhouette, where a smooth streak was expected: frames 186 to
   197 here; `renders/endgame/r1/g190-nosmooth.png` shows it with nothing but the kit's
   denoiser. `Frame::depth`, `id` and `motion` come from one pinhole ray through the pixel centre
   at shutter open, while the colour is averaged over lens and shutter, which is probably why.
   Worked around in `keep_moving_raw` (undenoised samples wherever something moves, plus three
   times the samples on those frames).
2. **`post.h` `lk::denoise_frame` with depth of field.** Out-of-focus areas keep coarse speckle at
   16 spp (the same still shows it on the brass pieces at the back); I expected the denoiser to
   smooth what the lens has already blurred. Worked around in `defocus_smooth`. A depth-of-field
   aware pass like it would be worth having in the kit.
3. **`render.h` `rt::absorption`** clamps `Material::transmission_color` at 1e-6 per metre, so
   absorption is at most 13.8 per metre and a piece 3 cm thick cannot be darker than 66%. Smoked
   or coloured glass at tabletop scale cannot be made with the documented field; I expected a
   colour-at-distance pair or no clamp that binds at centimetres. Tinted through `base_color`.
4. **`render.h` adaptive sampling** (`Quality::adaptive`, min 8, max 40, target 0.06 and 0.10) on
   this scene traced 14.9 M and 14.5 M rays against 7.3 M for a fixed 16 spp at 640x268, with no
   visible gain: nearly every pixel stays active to the cap, and the target hardly matters. I
   expected the black background and the sharp glass to stop early. Not used.
5. **`film.h` `Film::render_frame`** rounds the render size to an odd width: `final_q.scale =
   0.667` (the value the brief suggests) gives 1281x536. Use 2/3; rounding to even would be safer.
6. **`film.h` stills** print wall seconds only. On a shared machine that says nothing; `Frame::rays`
   is filled but never printed, and `on_frame` is not called for stills. I print it from my
   denoise hook (`EG_STATS=1`).
7. **`proc.h` `marble` + `worn`** cost a fifth of the frame on a flat board (8.3 against 6.5
   CPU-seconds for a 640x268 frame with plain stone). There is no helper to bake a procedural
   material to a texture; `baked_top` in the film does it.
8. **Undocumented, and I rely on it:** `render.h` registers an object as a light only when
   `Material::emission` is set. An object whose shader sets `Surface::emission` is shown and
   reflected but never light-sampled. That is exactly right for my lamps, but it should be stated.

## Still wrong

- The falling king is still the weakest picture. From frame 185 to 195 a line of gold grain runs
  along one edge of its head and the blur of its collar breaks into comb-like ribs, and in the
  three fastest frames (193 to 195) thin dark lines are drawn along the glass where a smooth
  streak belongs. It lasts under half a second. Before the kit's blur repair the whole piece was
  speckled in those frames (`evidence/80-cpp-films/before-now.jpg`, middle row).
- Out-of-focus glass is a little waxy, and bokeh rims are softer than a real lens gives, because
  the defocus filter averages what 16 samples left speckled. More samples would be the honest fix.
- No caustics: the glass casts only pale, even shadows and focuses no light onto the stone.
- The turning marks on the brass are too fine to read; it reads as satin brass.
- Beside the queen's foot in shot 2 the soft box's reflection on the board, seen through glass
  that is out of focus, keeps a fine sparkle at full size.
- In shot 2 a dotted line stays where the king's base meets the board, and a few gold specks sit
  on the dark area at the upper left. Both hold still from frame to frame.
- At these low camera angles the far half of the board washes into beige; the chequer pattern
  only reads in the near two ranks.
- The king is tipped by nobody. A hand was out of scope.
- The first eight frames come up from half brightness and the last 0.6 s sink to a fifth; if the
  reel wants hard cuts at both ends, set `l.fade = 0` in `film.grade`.
- In shot 2 the base of the nearest pawn (h7) is cut by the bottom edge of the frame, and the
  king's own base ends 2.5% above it: the shot is tight at the bottom.
- The limiter takes about 6 dB off the bell and glass transients to reach -14 LUFS.
- The preview (480x201, 10 spp) is much noisier than the final-mode stills.
- The film on disk was rendered before a saved frame could say what had made it. A build from
  this revision renders the same bytes (frame 190 without shared samples and frame 31 with them
  were compared with the build that rendered it), but it does not take the saved frames for
  current and would render the film again, which takes 63 minutes.
