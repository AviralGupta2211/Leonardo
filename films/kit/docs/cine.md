# cine.h: framing, camera moves, focus, exposure and light

`cine.h` (`lk::cine`) turns a cinematographer's words into numbers. You say "medium close-up on
the left third, 50 mm" and get a camera; you say "push in", "three-point, 4:1" or "golden hour"
and get the move, the lights or the sky. It also holds the arithmetic for depth of field,
exposure, pan speed and beats. Everything is a pure function: a camera in, a camera out.

Do not use it to render or measure pictures (`check.h` measures what a frame really shows), and
do not use the solvers when a shot needs a camera at an exact place: set `cam.pos` and
`cam.target` yourself.

Units are metres, seconds and radians; lenses are in millimetres and f-stops. Azimuth 0 looks
along +Z and grows toward +X. Screen positions run from (0, 0) at the top left to (1, 1).

## Quick start: a medium close-up on the left third, a push in, three lights

```cpp
#include "kit/kit.h"
namespace cine = lk::cine;
namespace rig = lk::rig;

int main(int argc, char** argv) {
  rig::Mannequin hero(1.75f);
  cine::Subject who = cine::Subject::person_at({0, 0, 0}, 1.75f);  // feet, height; faces +Z

  cine::Framing fr;
  fr.size = cine::ShotSize::MediumCloseUp;
  fr.screen_x = cine::left_third;   // eyes on the left third
  fr.azimuth = lk::radians(-30);    // camera 30 degrees round to the subject's right
  const lk::Camera start = cine::frame(who, fr, cine::lens(50, 2.8f));  // 50 mm at f/2.8, for 16:9

  lk::Film film("mcu", 640, 360, 24);
  film.build = [&](lk::Scene& s) {
    s.sky.kind = lk::Sky::Uniform;
    s.sky.zenith = lk::Vec3(0.02f);
    s.add("ground", lk::shape::plane(30, 30), lk::Material::diffuse(lk::Vec3(0.18f)));
    s.add("wall", lk::shape::box(6, 2, 0.1f), lk::Material::diffuse(lk::Vec3(0.3f)),
          lk::Mat4::translate({0, 2, -3}));
    hero.add_to(s, "hero", rig::key::blue());
    hero.apply(s, rig::stand(hero));
    cine::three_point(s, who, start);  // adds the lights "key", "fill" and "back"
  };
  film.shot("01-push-in", 2.0, [&](const lk::FrameCtx& f, lk::Scene&, lk::Camera& cam) {
    cam = cine::push_in(start, 0.4f, (float)f.u);  // 0.4 m toward the target, eased at both ends
  }).lens(50);
  return lk::run(film, argc, argv);
}
```

Measured on this film: the eyes land at x = 0.335, the camera is 1.30 m from them, and the key
puts an irradiance of π on a card that faces it, so white reads 1.0. A solved camera is a start
position. Compute it once, outside the shot, and derive every frame from it.

## Subjects and framing

A `Subject` is what the solver measures: a base point, a height, a width and a facing direction.

| Call | Use |
|---|---|
| `Subject::person_at(feet, height = 1.75, facing = +Z)` | A person. Width is 0.28 of the height. |
| `Subject::object_at(base, height, width = 0, facing = +Z)` | A thing, by size. |
| `Subject::from_box(aabb, facing)`, `subject_of(scene, name, facing)` | A thing, from a box or a scene object. |

`at(fraction)`, `top()`, `centre()` and `eyes()` return points on it; `eyes()` is at 0.936 of a
person's height and at the middle of a thing. `cine::body` names the other fractions: `chin`
0.870, `shoulders` 0.818, `chest` 0.720, `waist` 0.560, `thigh` 0.330, `knees` 0.285.

`frame(subject, framing, lens, aspect = 16/9)` returns the camera. `lens` is a `Camera` from
`cine::lens(focal_mm, fstop = 0, sensor_mm = 36)` or a bare focal length. The result focuses on
its target, which lies at the depth of the eyes. `Framing` fields:

| Field | Default | Meaning |
|---|---|---|
| `size` | `Medium` | A named shot size (next table). |
| `screen_x` | 0.5 | Where the subject sits across the frame; `left_third`, `right_third`. |
| `azimuth` | 0 | Camera position round the subject: 0 frontal, positive toward the subject's left, π/2 profile, π behind. |
| `elevation` | 0 | Positive looks down on the subject; clamped to ±60°. |
| `headroom` | `AUTO` | Gap above the subject as a fraction of frame height; `AUTO` uses the size's own, negative crops the head. |
| `roll` | 0 | Dutch angle. |
| `scale` | 1 | 1.2 is 20% looser. |
| `pivot` | `AUTO` | Height fraction that azimuth and elevation are measured from; `AUTO` is the eyes of a person, the middle of a thing. |

With a positive azimuth the subject looks toward screen left. `lead_x(azimuth, amount = 1/6)`
gives the `screen_x` that leaves room in front of the nose (0.417 for -30°).

To measure a framing, `screen_box(cam, subject_or_aabb, aspect)` returns a `ScreenBox`: the
outline `lo` to `hi` with `width()`, `height()` and `centre()`; `in_frame`, `in_action` and
`in_title`, the shares of its area inside the frame, the 93% action-safe area and the 90%
title-safe area; and `in_front`. `measured_height(cam, subject, aspect)` returns the subject's
height in frame heights.

### Shot sizes

People are hung from the top of the framed part; things are framed about their middle. Numbers
are for a 1.75 m person on a 50 mm lens at 16:9, from `size_spec`, `frame_heights` and `frame`.

| `ShotSize::` | Short | Shows, as fractions of height | Frame top, bottom | Frame height in subject heights | Camera distance |
|---|---|---|---|---|---|
| `ExtremeWide` | EWS | 0 to 1 | 0.56, 0.68 | 8.33 | 36.08 m |
| `Wide` | WS | 0 to 1 | 0.30, 0.70 | 2.50 | 10.75 m |
| `Full` | FS | 0 to 1 | 0.08, 0.94 | 1.16 | 4.91 m |
| `MediumWide` | MWS | 0.33 to 1 (thighs up) | 0.08, 1.00 | 0.73 | 3.08 m |
| `Medium` | MS | 0.56 to 1 (waist up) | 0.08, 1.00 | 0.48 | 2.03 m |
| `MediumCloseUp` | MCU | 0.72 to 1 (chest up) | 0.07, 1.00 | 0.30 | 1.29 m |
| `CloseUp` | CU | 0.80 to 1 | 0.05, 1.00 | 0.21 | 0.91 m |
| `BigCloseUp` | BCU | 0.86 to 0.985 | 0.00, 1.00 | 0.125 | 0.54 m |
| `ExtremeCloseUp` | ECU | 0.91 to 0.96 (the eyes) | 0.00, 1.00 | 0.05 | 0.22 m |

`screen_height(size)` is the inverse of the fifth column: how many frame heights the whole
subject would span (3.32 for a medium close-up). Distance scales with focal length and height.

### Two people

- `over_shoulder(near, far, OverShoulder(), lens)` looks past `near` at `far`. `OverShoulder`
  has `size = MediumCloseUp`, `side = 1`, `far_x` and `near_x` (`AUTO`: 0.60 and 0.14 for side 1),
  `back = 0.7` m, `lift = 0.05` m and `fit_lens = true`, which lets the solver lengthen the lens.
- `reverse_pair(a, b, OverShoulder(), lens)` returns a `CameraPair`: `.a` looks over b's shoulder
  onto a, `.b` the reverse, both on one side of the line.
- `two_shot(a, b, TwoShot(), lens)` holds both; `TwoShot` has `size`, `side`, `angle`,
  `elevation` and `spread = 0.36`, the most frame width allowed between the two (the shot is
  loosened to fit; their eyes landed at x = 0.32 and 0.68).
- `same_side(cam1, cam2, a, b)` is true when a cut between two cameras does not cross the line.

## Camera moves

Each move takes the start camera, an amount, progress `u` from 0 to 1 and an optional ease
(default `ease::smooth`), and returns a new camera; at `u = 0` it returns the start camera.

| Move | Amount | What it does |
|---|---|---|
| `dolly(cam, metres, u)` | m, positive forward | Along the ground; view direction and focus kept. |
| `truck(cam, metres, u)` | m, positive right | Sideways. |
| `crane(cam, metres, u, e, hold_target = true)` | m, positive up | Rises and keeps aiming at the target; `false` lifts the target too. |
| `push_in`, `pull_out(cam, metres, u)` | m | Along the view axis; stops 5 cm short of the target; focus follows. |
| `push_in_on`, `pull_out_from(cam, point_or_subject, metres, u)` | m | Straight at a point, holding it at the same place on screen; the camera does not turn. Use it for a subject composed off centre. |
| `pan(cam, angle, u)` | rad, positive right | Turns about the camera. |
| `tilt(cam, angle, u)` | rad, positive up | Stops 1° short of vertical. |
| `whip_pan(cam, angle, u)` | rad | A pan with `ease::in_out_expo`. |
| `arc(cam, centre, angle, u)` | rad | Circles `centre`; positive carries the camera to its right. |
| `zoom(cam, to_focal_mm, u)` | mm | Changes focal length, eased in ratio. |
| `dolly_zoom(cam, subject, to_focal_mm, u)` | mm | Zooms and moves so the subject keeps its size. |
| `rack_focus(cam, from, to, u)` | m or two points | Moves focus; even in 1 / distance. |
| `blend(a, b, u)` | | Between two whole cameras. |
| `handheld(cam, t, Hold::Shoulder, seed = 0, amount = 1)` | | Adds shake, a function of time and seed. |

`Hold` is `LockedOff`, `Tripod`, `Shoulder` or `Running`; `shake_spec(hold)` returns the
`ShakeSpec` to edit (shoulder: about 0.9° and 12 mm; running: 2.5°, 30 mm and 2.8 steps a second).

## Focus, exposure and motion arithmetic

| Call | Returns |
|---|---|
| `hyperfocal_m(focal_mm, fstop, coc = 0.030)` | Metres. `coc_mm(sensor_mm)` is sensor / 1200. |
| `dof_limits(focal_mm, fstop, focus_m)` or `dof_limits(cam)` | `near_m`, `far_m`, `depth()`. |
| `blur_frac(cam, depth_m)` | Blur of a point at that depth, as a fraction of the frame width. |
| `fstop_for_blur(cam, background_m, frac)` | The stop that blurs the background that much (0.01 soft, 0.03 melted). |
| `fstop_to_hold(focal_mm, near_m, far_m, coc, &focus_m)` | The stop, and the focus distance, that keep a range sharp. |
| `focus_on(cam, point)`, `focus_on(cam, scene, name)` | The camera focused there. |
| `shutter_seconds(fps = 24, deg = 180)` | Exposure time. |
| `ev100(fstop, seconds, iso = 100)`, `stops_between(a, b)`, `stops_to_gain(stops)` | Exposure values and ratios. |
| `exposure_compensation(linear_image, target = 0.18)` | Stops to add; positive means the picture is dark. |
| `max_pan_speed(lens, fps = 24, cross_seconds = 7)` | rad/s for a pan that does not judder. |
| `judge_pan(speed, lens, fps)` | `PanFeel::Smooth`, `Judder` or `Whip`. |
| `min_pan_seconds(angle, lens)`, `pan_px_per_frame(speed, lens, width_px)` | Time a smooth pan needs; its smear. |
| `motion_blur_px(px_per_second, shutter_deg, fps)` | Blur length in pixels. |
| `frames_per_beat(bpm, fps)`, `beat_frame(beat, bpm, fps)`, `snap_bpm(bpm, fps)` | Cutting to music. |

Here `lens` is a `Camera`, for example `cine::lens(35)`.

## Light

`kelvin(K, white_kelvin = 5600)` is the colour of a source under a white balance, with luminance
1; `cine::kelvins` names common values (`candle` 1900, `tungsten` 3200, `golden_hour` 3500,
`daylight` 5600, `overcast` 6800, `shade` 7500). `key_irradiance(level = 1)` is π × level: the
irradiance that renders white as `level`. `irradiance(light_or_scene, p, n)` and
`white_card(scene, p, n)` predict the light on a surface without shadows, and
`set_irradiance(light, p, wanted)` scales a light to a level.

| Rig | Adds |
|---|---|
| `three_point(scene, subject, cam, ThreePoint())` | Quad lights `key` and `fill` and a spot `back`, aimed at the eyes. Returns their indices. |
| `rim_light(scene, subject, cam, side = 1, stops = 1)` | One light from behind. |
| `overhead_softbox(scene, subject)` | A soft top light. |
| `product_shot(scene, subject, cam, ProductShot())` | A curved white backdrop object, a key and a fill. |
| `practical(kind, pos, stops = 0)` | Returns a visible point light (candle, fire, bulb, screen, ...); add it yourself. |
| `sun_sky(scene, TimeOfDay, elevation = AUTO, azimuth = AUTO, level = 1, world_scale = 1)` | Sky, fog and one sun. |

`ThreePoint` defaults: `key_side = 1` (camera right), key 40° round and 35° up, fill 25° round on
the other side and 5° up, back 150° round and 45° up, `ratio_stops = 2` (key to fill 4:1; 1 is
2:1, 3 is 8:1), `back_stops = 0`, `distance` 2.2 subject heights, all three at 5600 K, `level = 1`.

`TimeOfDay` is `Noon` (sun 60° up), `GoldenHour` (6°, 3500 K), `BlueHour` (sun below the horizon,
the sky is the key), `Overcast` or `Moonlight` (40°, returns `mood_stops = -2` for the look to
apply). Each is scaled so a white card facing the key renders as `level`.

## Recipes

Hold the third while moving closer: blend two solved framings instead of pushing in.

```cpp
cine::Framing tight = fr;
tight.size = cine::ShotSize::CloseUp;
const lk::Camera close = cine::frame(who, tight, cine::lens(50, 2.8f));
// in a shot: cam = cine::blend(start, close, (float)f.u);
lk::Camera held = cine::blend(start, close, 1.0f);
```

A conversation:

```cpp
// feet, height, facing
cine::Subject a = cine::Subject::person_at({-0.6f, 0, 0}, 1.75f, {1, 0, 0});
cine::Subject b = cine::Subject::person_at({0.6f, 0, 0}, 1.68f, {-1, 0, 0});
cine::CameraPair pair = cine::reverse_pair(a, b, cine::OverShoulder(), cine::lens(50));
bool one_side = cine::same_side(pair.a, pair.b, a, b);    // true: the cut does not cross the line
lk::Camera both = cine::two_shot(a, b, cine::TwoShot(), cine::lens(35));
```

Moves that are more than a slide:

```cpp
lk::Camera vertigo = cine::dolly_zoom(start, who, 24.0f, 1.0f);       // ends on 24 mm, same size
lk::Camera racked = cine::rack_focus(pair.a, b.eyes(), a.eyes(), 0.5f);  // half way from b to a
lk::Camera shaky = cine::handheld(start, t, cine::Hold::Shoulder, 7);  // seed 7
lk::Camera round = cine::arc(start, who.eyes(), lk::radians(45), 1.0f);
```

Depth of field and a pan check, with the values this code returned:

```cpp
cine::DofLimits sharp = cine::dof_limits(50, 2.8f, 3.0f);             // 50 mm, f/2.8, focus 3 m
float focus_m = 0;
float hold = cine::fstop_to_hold(50, 2.0f, 4.0f, 0.030f, &focus_m);   // keep 2 m to 4 m sharp
lk::Camera soft = start;
soft.fstop = cine::fstop_for_blur(start, 6.0f, 0.02f);                // 6 m away: blur 2% of width

lk::Camera lens35 = cine::lens(35);
float pan_speed = lk::radians(90) / 4.0f;                             // 90 degrees in 4 s, in rad/s
cine::PanFeel feel = cine::judge_pan(pan_speed, lens35);              // Judder
float need = cine::min_pan_seconds(lk::radians(90), lens35);          // seconds a smooth pan needs
int cut_on = cine::beat_frame(8, 120);                                // frame of beat 8 at 120 bpm
```

`sharp` is 2.729 m to 3.330 m, `hold` is f/10.5 focused at 2.67 m, `soft.fstop` is 2.13, `need`
is 11.6 s (the limit on 35 mm is 7.78° a second) and `cut_on` is 96.

A moody key, a rim and a candle that flickers:

```cpp
cine::ThreePoint moody;
moody.ratio_stops = 3;                                  // 8:1, key to fill
moody.key_side = -1;                                    // key on camera left
moody.key_kelvin = cine::kelvins::tungsten;             // warm key under a daylight balance
cine::ThreePointIds ids = cine::three_point(stage, who, start, moody);
int rim = cine::rim_light(stage, who, start, 1, 1.0f);  // camera right, one stop over key
lk::Light candle = cine::practical(cine::Practical::Candle, {0.4f, 1.0f, 0.3f});
int flame = stage.add_light(candle);
// every frame, in film.animate:
stage.lights[(size_t)flame].intensity = candle.intensity * cine::flicker(t, 3);
```

An exterior and a product on a backdrop:

```cpp
cine::SunSkyIds day = cine::sun_sky(field, cine::TimeOfDay::GoldenHour);

cine::Subject ball = cine::subject_of(table, "ball");
cine::Framing pf;
pf.size = cine::ShotSize::Full;
pf.elevation = lk::radians(15);                         // look down 15 degrees
lk::Camera pc = cine::frame(ball, pf, cine::lens(85, 4.0f));
cine::ProductIds prod = cine::product_shot(table, ball, pc);
```

## Speed and cost

The solvers are arithmetic: `frame` followed by `push_in` took 0.5 to 0.7 µs per call at `-O2`,
and the module's test runs its 231 checks in 0.58 s. The cost of a shot is its rendering: the
quick start took 18 to 25 s for 48 preview frames at 640x360 on four shared cores.

## Limits and traps

- `push_in` moves along the view axis, as a dolly on a straight track does, so a subject that is
  off centre slides outward: in the quick start the eyes go from x = 0.335 to 0.260. To hold the
  composition use `push_in_on(start, who, 0.4f, u)`, which travels along the line of sight to the
  subject, or blend two framings (first recipe).
- Moves are functions of the start camera. Pass the same start every frame; do not feed a move
  its own result from the frame before.
- Assigning a solved camera to `cam` replaces everything the driver set, including the focal
  length from `.lens()`. The shot list prints the `.lens()` value, so give both the same number.
- `frame` assumes 16:9. Pass the film's width / height for any other shape.
- Rigs add lights each time they are called. Call `three_point`, `rim_light`, `product_shot` and
  `sun_sky` once, in `film.build`. `sun_sky` also replaces `scene.sky` and `scene.fog`.
- `over_shoulder` and `reverse_pair` lengthen the lens when the one you gave would put the camera
  in front of the near person, unless `fit_lens` is false: a 50 mm request came back as 73 mm and
  78 mm for two people 1.2 m apart.
- `measured_height` gives the size the picture shows: when the frame cuts the subject it measures
  the part of the axis inside the frame and scales it up, so a medium close-up reads 3.32 whatever
  the tilt or roll. `projected_height` is the plain projection of feet and head, which reads low
  in tight shots (3.07 for the same framing) because the feet are deeper than the head.
- Use the `dolly_zoom` that takes a subject. The form without one drifted 21.7% in the module's
  test when the camera looked down 20°.
- A `Subject` is a description. Nothing checks that the scene has anything there, or that a wall
  does not hide it; `check.h` does.

Every example on this page is compiled and run by `renders/_scratch/docs/cine_examples.cpp`.
