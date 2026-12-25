# gfx2d.h: 2D drawing, type, titles and overlays

## What it is for

`lk::g2d` draws anti-aliased shapes and text on a transparent `Canvas` and composites the canvas
over a picture. Use it for titles, name captions, credits, counters, charts and review overlays.

Do not use it for anything that must sit inside the 3D scene, or for scripts that need shaping,
such as Arabic or Devanagari. Guides must carry no text; the grade-step pattern below guarantees
that.

## Quick start

```cpp
#include "kit/kit.h"
namespace g2d = lk::g2d;

int main() {
  lk::Image display(1920, 1080, 3);     // any display-encoded RGB picture, such as a grade's
  g2d::Canvas c(display.w, display.h);  // transparent, same size as the picture
  g2d::TitleCard card;
  card.title = "LEONARDO";
  card.subtitle = "A FILM WRITTEN IN C++";
  g2d::title_card(c, card);             // no time given: the finished card, for a still
  g2d::over(display, c);                // blends in linear light, leaves display encoded
  lk::write_png("title.png", display, false);  // false: already display-encoded
}
```

The result matches `renders/_scratch/gfx2d/title_builtin.png`: thin, widely spaced capitals.

## A title in the grade step

The driver skips the denoiser and the grade in guide mode, so whatever a grade draws can never
reach a guide. Put every title there:

```cpp
const double seconds = 4.0;  // the length of shot 0
lk::Look look;
g2d::TitleCard card;
card.title = "LEONARDO";
card.subtitle = "A FILM WRITTEN IN C++";
film.grade = [=](const lk::PostCtx& pc, const lk::Frame& frame, lk::Image& display) {
  lk::grade_frame(look, pc, frame, display);  // the look first; display is now encoded RGB
  if (pc.f.shot != 0) return;                 // the title belongs to the first shot
  g2d::Canvas c(display.w, display.h);        // size the canvas from display, not from frame
  g2d::title_card(c, card, pc.f.t, seconds);  // pc.f.t: seconds since the shot began
  g2d::over(display, c);
};
```

Checked: a guide still of this film is byte-identical with and without the title, and the preview
still shows it. `grade_frame` returns `display` at the film's full size even when the preview
renders at quarter size, so the type stays sharp; `frame` is the smaller render.

## Interface

Coordinates are pixels, origin top left, y down. Angles are radians; positive turns clockwise on
screen. `Affine m * n` applies `n` first. Sizes given "at 1080p" scale with `Canvas::unit()`, which
is height / 1080; multiply your own design pixels by it.

### Canvas, paint and compositing

| Call | Meaning |
|---|---|
| `Canvas(w, h)`, `clear(color)` | premultiplied linear RGBA, transparent at first |
| `fill(path, paint, rule)` | `FillRule::NonZero` (default) or `EvenOdd` |
| `stroke(path, paint, style)` | `StrokeStyle(width, cap, join)`, plus `dash`, `dash_offset` |
| `fill_rect(x, y, w, h, paint)` | a filled rectangle |
| `save()`, `restore()` | transform, alpha, blend and clip |
| `translate`, `scale`, `rotate`, `concat` | change the transform |
| `set_alpha(a)`, `set_blend(mode)` | `Blend::Normal`, `Add`, `Multiply`, `Screen` |
| `clip(path)`, `clip_rect(x, y, w, h)` | limit drawing until `restore()` |
| `push_layer()`, `pop_layer(opacity, mode)` | draw a group, then blend it as one |
| `blur(sigma)` | Gaussian blur of the whole canvas, sigma in pixels |
| `soft_shape(path, color, sigma, offset)` | a blurred shape: shadow or glow |
| `draw_image(img, m, opacity, encoded)` | a picture under transform `m` |
| `over(display, canvas, opacity, mode)` | composite onto display-encoded RGB |
| `over_linear(frame, canvas, ...)` | composite onto scene-linear RGB, before the look |
| `flatten_to_display(canvas, background)` | an encoded image of the canvas alone |

`Color(r, g, b, a)` is scene-linear with straight alpha; `Color::display(r, g, b, a)` and
`Color::hex(0xRRGGBB, a)` take display values. A `Paint` is a colour, `Paint::linear(a, b, ca, cb)`
or `Paint::radial(centre, r, inner, outer)`. A `Path` is built with `move_to`, `line_to`,
`quad_to`, `cubic_to`, `close`, or whole shapes: `line`, `rect`, `round_rect`, `circle`, `ellipse`,
`arc`, `polygon`, `star`. `stroke_path`, `trim_path(path, u0, u1)` and `path_length2d` work on
paths directly.

### Text

| Call | Meaning |
|---|---|
| `Font()`, `Font::builtin(weight)` | built-in font; weight 0.065 light, 0.10 regular, 0.16 bold |
| `Font::load(path)`, `Font::find({names})` | a TrueType file; `find` searches the system folders |
| `TextStyle(font, size_px, tracking_em, align)` | plus `line_height` 1.25, `max_width` 0 |
| `layout_text(utf8, style)` | a `TextLayout`: `width`, `height`, `glyphs`, `lines`, `cap()` |
| `draw_text(c, utf8, pos, style, paint)` | `pos` is on the first baseline |
| `text_path(layout)`, `glyph_path(layout, i)` | outlines, for effects of your own |

`size` is pixels per em. `Align::Left`, `Center` or `Right` says which part of each line sits on
`pos.x`. `max_width` in pixels wraps lines at spaces; `\n` starts a new line.

**Built-in font coverage.** 165 glyphs besides the space: printable ASCII except the backtick
and the two braces; – — ‘ ’ “ ” © · • … ° × → ←; and the lower-case and capital forms of
á à â ä ã å é è ê ë í ì î ï ó ò ô ö õ ø ú ù û ü ñ ç š ž č, with lower-case ý and ÿ.
There is no ß, æ, œ, €, £, ¿, ¡ or Ý. A missing character draws as a box. Digits share one
width, and about 100 letter pairs are kerned.

**TrueType loader limits.** It reads `.ttf` files and the first face of a `.ttc`. It rejects
CFF outlines, which is most `.otf` files. It uses the `cmap` table (formats 4 and 12) and the old
`kern` table only: no GPOS kerning, no ligatures, no shaping, no right-to-left text, no combining
marks, no hinting, no variable or colour fonts. When loading fails the font silently becomes the
built-in one, so check `font.loaded()`.

### Motion graphics

Everything is a function of time; nothing is remembered between frames.

| Call | Meaning |
|---|---|
| `title_card(c, card, t, seconds)` | centred title, short rule and subtitle |
| `lower_third(c, caption, t, seconds)` | name and role beside an accent bar at the lower left |
| `credits_roll(c, rows, t, style)` | rolling credits lasting `credits_seconds(rows, style)` |
| `review_slate(c, slate)` | shot, frame, timecode and safe-area guides, for review copies |
| `draw_reveal(c, layout, pos, color, t, reveal)` | glyphs rise and fade in one after another |
| `count_value(from, to, t, t0, t1)` | an eased number; `count_string(v)` gives "1,234,567" |
| `draw_bar(c, x, y, w, h, u, paint, radius)` | a bar filled to fraction `u` |
| `draw_on(c, path, u, paint, style)` | a stroke that draws itself up to fraction `u` |
| `timecode(frame, fps)` | "HH:MM:SS:FF", no drop-frame |

With `seconds` at 0 a card is drawn complete. Otherwise the title card reveals from 0.2 s and
fades over its last 0.6 s, and a card draws nothing before `t` 0 or after `seconds`.
`TitleCard` defaults: `title_size` 150 and `sub_size` 34 at 1080p, `tracking` 0.16 em, `y` 0.5,
`max_width` 0.84 of the width, `rule` true, `glow` 0. `LowerThird` defaults: `x` 0.075, `y` 0.815,
`title_size` 60, `sub_size` 30, gold `accent`, half-transparent black `plate`. `Reveal` defaults:
`stagger` 0.035 s, `duration` 0.45 s, `rise` 0.22 em. `CreditsStyle` defaults: `size` 40, `speed`
110 design pixels per second.

## Recipes

A name caption 1.2 s into a 5 s hold, as in `renders/_scratch/gfx2d/lower_third.png`:

```cpp
g2d::LowerThird name;
name.title = "Ada Verne";
name.subtitle = "DIRECTOR OF PHOTOGRAPHY";
g2d::lower_third(c, name, 1.2, 5.0);
```

Credits. A row with a role and a name sets two columns; a name alone is centred; a role alone is
a heading; an empty row is a gap:

```cpp
std::vector<g2d::Credit> rows = {{"", "LEONARDO"}, {"", ""}, {"CREW", ""},
                                 {"Director", "Ada Verne"}, {"Music", "Émile Šustr"}};
g2d::CreditsStyle style;
double seconds = g2d::credits_seconds(rows, style);  // give the credits shot this length
g2d::credits_roll(c, rows, t, style);
```

A counter, a bar and a line that draws itself:

```cpp
float u = c.unit();
g2d::Font font = g2d::Font::builtin(0.13f);
double value = g2d::count_value(0, 1234567, t, 0.0, 2.0);  // eases to the total in 2 s
g2d::TextStyle big(font, 120 * u, 0.02f, g2d::Align::Right);
g2d::draw_text(c, g2d::count_string(value), lk::Vec2(1700 * u, 300 * u), big, g2d::Color(1, 1, 1));
g2d::draw_bar(c, 220 * u, 380 * u, 1480 * u, 18 * u, lk::span(t, 0.0, 2.0),
              g2d::Color::hex(0xF2B544), 9 * u);
g2d::Path line;
line.move_to(220 * u, 900 * u).cubic_to(600 * u, 880 * u, 900 * u, 520 * u, 1700 * u, 560 * u);
g2d::StrokeStyle pen(6 * u, g2d::Cap::Round, g2d::Join::Round);
g2d::draw_on(c, line, lk::ease::in_out_cubic(lk::span(t, 0.3, 2.3)), g2d::Color::hex(0x6FC3FF),
             pen);
```

A TrueType font, with the check that it loaded:

```cpp
g2d::Font font = g2d::Font::find({"Inter-Regular", "DejaVuSans", "LiberationSans-Regular"});
if (!font.loaded()) std::printf("no font found, drawing with the built-in one\n");
card.font = font;
card.tracking = 0.0f;  // the default 0.16 em suits the built-in capitals
```

A review overlay: call `g2d::review_slate(c, pc.f, "01-title", "v2")` inside the grade. Given a
guide frame's context it draws nothing.

## Speed

One thread, 1920×1080, two runs on this machine: a finished title card 12 ms, with `glow` 39 to
44 ms, a lower third 15 to 17 ms, a review slate 8 to 9 ms, a 40-row credits frame 14 to 17 ms;
creating the canvas is 6 ms of each. `over` took 1 to 11 ms, and nothing for an empty canvas. A
full-canvas `blur(12)` added 14 to 33 ms. `Font::find` took 1 ms. The module's test runs in
0.04 s.

## Limits and traps

- Size the canvas from `display`, and scale by `c.unit()`; a canvas sized from `frame` is a
  quarter of the size in preview.
- `over` expects display-encoded RGB. Use `over_linear` on `frame.color`.
- `Font::load` and `Font::find` never report failure; an `.otf` gave `loaded() == false` and
  built-in glyphs.
- `Font::find` rescans the font folders on every call. Find fonts once, outside the grade.
- A title drawn by the grade is not in `frame.color`, so it is absent from EXR files of the frame.
