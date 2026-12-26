# Writing a film file

A film is one JavaScript file that exports a description: who is in it, what the place looks like,
and for each shot where everything stands and where the camera is at any second. Start from
[films/template/film.js](films/template/film.js), which is short and uses most of what is here.
Two full ones are [films/signal/film.js](films/signal/film.js), a man and a train at night, and
[films/high-pass/film.js](films/high-pass/film.js), a motorbike in open mountains by day.

The draft has two readers. A video model sees plain shapes in flat colours and takes framing,
movement and timing from them. The prompt compiler reads the words and writes the prompts. So
anything that matters has to be said twice: once as a shape, once as a sentence.

## The film

| Field | What it is |
|---|---|
| `name` | Small letters, digits and dashes. Names the output folder |
| `title`, `logline` | For people |
| `size`, `fps` | `[1680, 720]` and `24` for Muse Video 2 at 21:9. Any even size works |
| `look` | `medium`, `light`, `palette`, `texture`: one sentence each |
| `places` | A name for each place, with `is` (what it is) and `shapes` (what its grey shapes stand for). A cast member may not have the same name |
| `cast` | Everyone and everything that matters, see below |
| `sheets` | Reference sheets to make: `{ id, of, kind }`, with `kind` one of `person`, `face`, `prop`, `vehicle`, `animal`, `place`, and `also` or `light` to add a sentence |
| `sound` | `{ bed }`: the sound under the whole film |
| `draft` | `{ sky, key, strength, fog }`: light for the grey world, only if the default hides something. `shadow: true` draws shadows. Leave them off: a model takes a hard shadow for a thing |
| `build(k)` | Makes the world, once |
| `act(T, w)` | Moves it by story time, for things that go on across shots, such as a train |
| `shots` | The shots, in order |

## The cast

Every entry needs a `colour` that nothing else in the film has. Strong, plain colours work best, and
the main colour of the real thing is a good choice: blue for the man in the blue jacket.

| Field | What it is |
|---|---|
| `label` | How sentences name it: `the signalman` |
| `is` | What it looks like: age, build, hair, clothes, wear. One long phrase without a full stop |
| `class` | The everyday name a detector knows: `person`, `dog`, `train`, `car`. Leave it out if there is none, or if the scenery has more of them |
| `one` | `one man`. The prompt says "in the whole scene there is exactly one man", so nobody is doubled |
| `count: false` | Leaves it out of that sentence |
| `reads` | What its shape looks like when "the yellow shape" is not clear: `the small red shape in his hand` |
| `part` | The larger thing it belongs to: carriages are part of the engine |
| `glow` | The light it throws, for shots in which it is out of the picture: `a strong white beam of light` |
| `height` | Metres, for a person |
| `still: true` | Leaves out which way it faces |

## A shot

| Field | What it is |
|---|---|
| `id`, `name`, `seconds` | One idea, 2 to 10 seconds. A shot under 4 s is generated with a tail that is cut away |
| `main`, `place` | Whom the shot is about, and where |
| `act(t, w, s)` | Puts everyone where they are `t` seconds into the shot |
| `camera` | A rig, see below |
| `action` | `[{ at, does, sound }]`: what happens and from which second, in present tense, one or two sentences each. `contact: true` beside a `sound` marks a hit or a slam, and the film checker then listens for it at that second |
| `says` | `[{ who, line, language, at, to, manner }]`. Up to 3 words a second |
| `sound` | What is heard, as a list |
| `key` | The second whose frame becomes the realistic picture. Pick one with everybody in it. The request also says the last `action` that began by then |
| `ends` | What the last frame shows. Only the request without a clip says it: the clip shows it |
| `unseen` | Names of things that are heard or felt but not in the picture |
| `light` | Only if the light differs from the film's |
| `story`, `speed` | Which story second the shot starts at, and how fast story time runs |
| `allow` | Draft faults that are there on purpose, by the name in brackets in the report |

Everything in `act` must depend on `t` alone. Nothing may be added up from frame to frame, because
any frame can be asked for first.

## The world

`+Y` is up, one unit is a metre, headings are degrees: 0 faces `+Z`, 90 faces `+X`.

```js
build(k) {
  const yard = k.set('yard', { tone: 0.35 });          // scenery: grey, unnamed
  yard.box({ size: [20, 0.2, 20], at: [0, -0.1, 0] });
  yard.bar({ from: [0, 0, 0], to: [0, 3, 1], width: 0.1 });
  yard.many('cone', { radius: 1, height: 5 }, trees);  // trees: [{ at, turn, scale }]
  k.person('asha', { arms: true });                    // from the cast: flat colour
  k.animal('moti', { height: 0.5 });
  const cart = k.thing('cart', { tall: 1.4 });         // any other shape, built like scenery
  cart.box({ size: [1, 0.6, 2], at: [0, 0.9, 0] });
}
```

| Shape | Its own options, in metres |
|---|---|
| `box` | `size: [across, up, deep]` |
| `sphere`, `ellipsoid` | `radius`, or `radii: [x, y, z]`. `fine: 9` for a rough one with few faces |
| `capsule`, `cylinder`, `cone` | `radius`, `height`. They stand upright |
| `bar` | `from`, `to`, `width`, `depth`: a rail, a beam, a rope, a pole |
| `lathe` | `profile: [[radius, height], ...]` from the bottom up, `flatten`: jars, kettles, coats |
| `many(shape, sizes, places, options)` | Hundreds of copies as one mesh. `places` is `[{ at, turn, scale }]` |
| `terrain` | `width`, `depth`, `height(x, z)`, `cells`: land. `field(x, z, 'name')` gives smooth chance for hills |
| `ribbon` | `way`, `width`, `from`, `to`, `lift`: a road, a river or a footpath along a `path([...])` |
| `mesh` | `geometry`: anything else that `k.THREE` can make |
| `part({ at, turn })` | A group that moves on its own, such as a wheel or a door |

All of them also take `at`, `turn` (degrees about Y, or `[x, y, z]`), a `name`, and `tone` or `colour`.
Only a `bar` has no `at` and no `turn`, since its two ends say where it is. The land and the ribbon can
be seen from above only, and every other shape only from outside.

What `build` returns is what `act` gets as `w`, together with every person, animal and thing by name.
Return the parts you want to move: `return { wheel, lamp }`.

| Figures | |
|---|---|
| `w.asha.at([x, y, z], yaw)` | Stand there, facing that way |
| `w.asha.go(way, metres, { gait: 'run' })` | Walk or run along `path([...])`. Steps follow the distance, so feet never slide |
| `.look(left, down)`, `.lookAt(point)`, `.lean(forward)` | Head and body, in degrees |
| `.reach('left', point)`, `.reachLocal('left', [side, up, ahead])` | A hand to a point. Needs `arms: true`. An arm is 0.375 of their height long, and `check` says when it stops short. `{ elbow: [1, 0, 0] }` as a last argument turns the elbow outwards |
| `.hand('left')` | Where that hand is now. Put what it holds there |
| `.sit(0.45, { ahead, apart, rest })` | On something 45 cm high, feet `ahead` of the hips. `rest` lifts them onto pegs or a step. Needs `legs: true` |
| `.crouch(0.7)`, `.crouch(0).lean(60)` | Down on both feet, 0 straight to 1 squatting, and bent over from the hips. Needs `legs: true` |
| `.foot('right', point)` | A foot to a point, such as the ground beside a motorbike |
| `.show(false)` | Not in this shot |

Call `at` or `go` first, then `sit` or `crouch`, then `lean`, and `reach` last, because a hand starts
from where the shoulder is. Leave arms and legs off unless a hand does something or somebody sits or
bends: a video model walks a plain figure naturally and copies stiff limbs. Put somebody on a bench, a
cart or a motorbike by giving them the same `at` as the thing they sit on.

`distance(t, [[0, 5], [3, 0]])` gives metres covered while the speed goes from 5 to 0 in 3 seconds.
`ramp(t, from, to)` runs from 0 to 1. `k.rng('name')` gives chance that is the same in every run.
`Math.random` would make every page draw another film.

### Open country

- **Build mountains small and near**: a tenth of the size at a tenth of the distance looks the same.
- **Make the land in rings**: fine `terrain` where the feet are, coarse behind it, the far range as one
  mesh. A land of 100,000 triangles still checks in seconds.
- **Give each distance its own tone**, dark in the middle and white for snow, or the shapes run into
  each other. `draft: { fog: 0.0004 }` helps with the rest.
- Put a road on the land with `ribbon`, and let the land under it take the height of the road.

## The camera

A rig is a function of time. Lenses are millimetres on a 36 mm wide sensor.

| Rig | Use |
|---|---|
| `cam.frame('asha', { size, lens, looks, turn, x, y, height })` | The way a director asks: `size` from `extreme close-up` to `extreme wide`, `looks` left or right, `turn` degrees between their front and the camera, `height` metres above the ground they stand on. A thing without a head is framed as a person of its height would be |
| `cam.still({ pos, look, lens })` | Fixed |
| `cam.between(a, b)` | From one rig to another: push in, pull out, crane |
| `cam.through([{ at, pos, look, lens }, ...])` | Through several points |
| `cam.ride('asha', { ahead, left, up })` | Alongside, in front of or behind somebody who moves |
| `cam.orbit('asha', { radius, from, to })` | Round something |
| `cam.move(rig, { by })`, `cam.zoom(rig, keys)`, `cam.aim(rig, who, { x, y })` | Change a rig |
| `cam.handheld(rig, { amount, steps })` | Shake: 0.2 a calm operator, 0.6 walking |

A setting that does not exist is refused, and a field that nobody reads is reported by `check`, so a
slip of the keyboard never passes for a choice.

Keep the camera on one side of the action for the whole film. The checker says when somebody who
looked right before a cut looks left after it.

## Words that work

- **Say what a camera sees.** "His breath is white in the cold", not "he feels lonely".
- **Do not name what is out of the picture.** A model that reads "the train is coming" draws a train.
  Put the name in `unseen` and give it a `glow`: the prompt then says where its light comes from and
  that nothing else of it can be seen.
- **Keep noises out of `does`.** They belong in `sound`. "A whistle sounds and his head snaps round" put a
  train into three pictures of four. "His head snaps round and he listens" did not.
- **Say what the grey shapes are**, or the model invents something for them. Say it exactly: "the thin
  posts with one bar along the top are a plain iron railing" keeps the railing the same in every shot,
  "the railing" gives another one each time.
- **Say only the shapes that are in the picture.** Give `shapes` as a list by the name of the scenery,
  `shapes: { road: 'the dark band is the road', bench: 'the low pale block is a bench' }`, and each
  request gets the ones that its shot can see. A hidden one still counts as seen: give such a shot a
  place of its own.
- **Draw a thing the way its words and its sheet show it.** A motorbike whose draft had a round roll
  behind the seat and whose sheet had a square bag got the bag in one shot and the roll in the next.
- **Describe a place by its materials and weather.** What stands where is the draft's business.
- **Leave out** Blender, render, 3D, mannequin and placeholder. `check` lists words like these with the
  reason.
- **Speech**: one short line per shot, in the language it is spoken in. The model may say it earlier
  than drafted.
- **Never name a real person, film, studio or brand.** Describe an invented one.
