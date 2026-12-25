# io.h: image files, model files and environment maps

## What it is for

`lk::io` reads and writes pictures (PNG, OpenEXR, Radiance HDR, PFM, PNM) and triangle models
(OBJ, PLY, STL, GLB), turns a panorama into a scene's sky, and saves every buffer of a rendered
frame in one EXR.

Do not use it for video, sound, animated models or textures stored inside model files. The
driver already writes PNG stills and video; this module is for everything else.

## Quick start

```cpp
#include "kit/kit.h"
namespace io = lk::io;

int main() {
  std::string err;
  lk::Image img;  // filled with scene-linear RGB whatever the file held
  if (!io::load_image("plate.png", img, &err)) {
    std::fprintf(stderr, "%s\n", err.c_str());  // a sentence that names the file and the reason
    return 1;
  }
  if (!io::save_exr("plate.exr", img, io::PixelType::Half, io::Compression::Zip, &err)) {
    std::fprintf(stderr, "%s\n", err.c_str());
    return 1;
  }
  return 0;
}
```

Every loader and writer returns `false` and fills `*err` instead of stopping the program. Test
the return value, not the string: a call that succeeds leaves an older message in place.

## Formats

| Format | Read | Write | Limits |
|---|---|---|---|
| PNG | yes | yes | reads 1 to 16 bits, grey, alpha, palette, interlaced; writes 8 or 16 bits |
| OpenEXR | yes | yes | scanline, one part; no compression, ZIPS or ZIP; half, float, uint |
| Radiance HDR | yes | yes | RGBE and XYZE; precision about 1/256 of the largest channel |
| PFM | yes | yes | 1 or 3 float channels, bit-exact |
| PNM (P2, P3, P5, P6) | yes | no | 8 or 16 bits |
| anything else | ffmpeg | no | needs the `ffmpeg` program; first frame, 16-bit RGB, no alpha |
| OBJ with MTL | yes | yes | polygons are triangulated; textures are named, not loaded |
| PLY | yes | yes | text or binary; positions, normals, uv; no vertex colours, no point clouds |
| STL | yes | yes | text or binary; corners are welded; no normals |
| GLB | yes | yes | static triangle meshes and material factors; no textures or animation |
| glTF as `.gltf` | no | no | refused with advice to export one `.glb` |

EXR files with tiles, several parts, deep data or PIZ, RLE, PXR24, B44 or DWA compression are
not read directly; `load_image` passes them to ffmpeg. PNG output clips values to 0..1; HDR
output turns negative values into 0. Pictures above 2^20 pixels a side or 2^28 pixels in all are
refused. No model format gets an axis conversion.

## Interface

### Pictures

| Call | Meaning |
|---|---|
| `load_image(path, img, &err, options, &info)` | any picture; the reader is chosen by content |
| `load_image(path)` | short form: prints the reason and returns an empty image on failure |
| `save_png(path, img, bits = 16, encode = true, &err)` | `encode` applies the sRGB curve |
| `save_exr(path, img, type, compression, &err)` | Y, RGB or RGBA from a 1, 3 or 4 channel image |
| `save_exr(path, exr_file, &err)`, `load_exr(path, exr_file, &err)` | any named channels |
| `save_hdr`, `load_hdr`, `save_pfm`, `load_pfm` | `(path, img, &err)` |
| `save_frame_exr(path, frame, &err, type, compression)` | all buffers of a `lk::Frame` |
| `load_frame_exr(path, frame, &err)` | reads such a file back |

`LoadOptions::transfer` is `Transfer::Auto` (integer files are decoded from sRGB to linear, float
files are left alone), `Srgb` or `Linear` (never decode: for height maps, masks and normal maps).
`channels` is 3 by default (grey repeated, alpha dropped), 4 for RGBA, 1 for luminance, 0 for
what the file has. `ffmpeg` (true) allows the fallback. `ImageInfo` reports `format`, `w`, `h`,
`channels`, `bits`, `maxval` and `encoded`. `PixelType` is `Half` (default), `Float` or `Uint`;
`Compression` is `Zip` (default), `Zips` or `None`.

### Models

| Call | Meaning |
|---|---|
| `load_model(path, model, &err)` | PLY and GLB by content, OBJ and STL by extension |
| `Model` | `parts` (`name`, `mesh`, `material`), `materials`, `textures`, `bounds()` |
| `fit(bounds, size, on_ground = true)` | a `Mat4` that scales and centres; see the recipe |
| `add_model(scene, model, name, xf)` | adds the parts as objects and returns their indices |
| `save_obj`, `save_ply`, `save_glb` | write a `Model` or a `Scene`; OBJ and PLY also a `Mesh` |
| `save_stl(path, mesh, &err, binary = true)` | writes one `Mesh` |
| `scene_model(scene, shutter = 0)` | the scene's meshes in world space, as a `Model` |

`size` is in metres. A model with one part becomes one object called `name`; with several parts
each object is called `name/part`.

### Environment maps

| Call | Meaning |
|---|---|
| `load_sky(path, sky, &err, strength = 1, rotation = 0)` | an equirectangular picture as sky |
| `set_sky_map(sky, img, strength, rotation)` | the same from an image in memory |
| `panorama(w, h, fn)` | builds such an image from `Vec3 fn(Vec3 dir)` |
| `brightest_direction(sky)` | a `SkyPeak`: `found`, `dir`, `radiance`, `irradiance`, `share` |
| `sun_from_sky(sky, gain = 1)` | a Sun light standing where the sky's bright patch is |
| `clamp_sky(sky, max_luminance)` | caps the map, so a replaced sun is not counted twice |
| `turn_sky_to(sky, toward)` | turns the sky's brightest part to the bearing of `toward` |
| `rotate_sky(sky, radians)`, `scale_sky(sky, factor)` | turn or brighten the sky |

`rotation` is in radians about +Y; `strength` multiplies the map.

## Recipes

### Write every frame's buffers to EXR

```cpp
std::string dir = "renders/my-film/buffers";
lk::make_dirs(dir);
film.on_frame = [dir](const lk::FrameCtx& f, const lk::Frame& frame, const lk::Image&) {
  std::string err, path = lk::strf("%s/f%05d.exr", dir.c_str(), f.frame);
  if (!io::save_frame_exr(path, frame, &err)) std::fprintf(stderr, "%s\n", err.c_str());
};
```

The file holds colour as `R G B`, albedo as `albedo.R albedo.G albedo.B`, the normal as
`N.X N.Y N.Z`, depth as `Z`, the object id as `id` and motion as `motion.X motion.Y`. Depth and id
are always 32-bit floats; the rest are half floats unless you pass `io::PixelType::Float`, which
makes the file bit-exact. Empty buffers are left out, and `half_a` and `half_b` are never written.
`on_frame` runs when the driver renders video, not for a `--frame` still. Buffers have the
render's size: 480×270 in the preview of a 1080p film.

### Read a frame back and write channels of your own

```cpp
lk::Frame frame;
if (!io::load_frame_exr(path, frame, &err)) { std::fprintf(stderr, "%s\n", err.c_str()); return; }
io::ExrFile x;  // the file as named channels
if (!io::load_exr(path, x, &err)) { std::fprintf(stderr, "%s\n", err.c_str()); return; }
lk::Image depth;
x.get({"Z"}, depth);  // one channel, metres along the ray, infinite for sky

io::ExrFile out;
out.add(frame.color, {"R", "G", "B"});
out.add(matte, {"A"});                        // any one-channel image
out.add(depth, {"Z"}, io::PixelType::Float);  // distances need 32 bits
if (!io::save_exr("custom.exr", out, &err)) std::fprintf(stderr, "%s\n", err.c_str());
```

### Load a model and place it in a scene

```cpp
film.build = [](lk::Scene& s) {
  std::string err;
  io::Model ship;
  if (!io::load_model("assets/ship.obj", ship, &err)) {
    std::fprintf(stderr, "%s\n", err.c_str());
    return;
  }
  // fit(): 4 m along its longest side, centred over the origin, resting on y = 0.
  // Then turn it 30 degrees and move it 1 m back. The rightmost transform applies first.
  lk::Mat4 place = lk::Mat4::translate(lk::Vec3(0, 0, -1)) *
                   lk::Mat4::rotate_y(lk::radians(30.0f)) * io::fit(ship.bounds(), 4.0f);
  for (int i : io::add_model(s, ship, "ship", place)) s.objects[(size_t)i].name = "ship";

  if (!io::load_sky("assets/sky.hdr", s.sky, &err)) std::fprintf(stderr, "%s\n", err.c_str());
  s.lights.push_back(io::sun_from_sky(s.sky));  // a Sun light where the picture's sun is
  io::clamp_sky(s.sky, 20.0f);                  // so the picture's own sun is not counted twice
};
```

The loop gives every part the one name "ship", so that the driver measures the model as a single
object. A Z-up file needs a turn before `fit`, and an STL needs normals:

```cpp
for (io::ModelPart& p : part.parts) {
  p.mesh.transform(lk::Mat4::rotate_x(-lk::PI / 2));  // the file's +Z becomes the kit's +Y
  p.mesh.compute_normals();                           // STL has no normals: smooth them
}
```

An OBJ's `map_Kd` picture is not loaded. Its path (the OBJ's folder plus the file name) is in
`model.textures[i]` for material `i`; load it and sample it in the material's shader:

```cpp
auto tex = std::make_shared<lk::Image>();
if (io::load_image(card.textures[i], *tex, &err))
  card.materials[i].shader = [tex](const lk::ShadeCtx& c, lk::Surface& s) {
    float u = c.uv.x - std::floor(c.uv.x), v = c.uv.y - std::floor(c.uv.y);
    s.base_color = tex->sample(u * (float)tex->w, v * (float)tex->h);  // v = 0 is the top row
  };
```

### Load a picture as data

```cpp
io::LoadOptions data;
data.transfer = io::Transfer::Linear;  // the stored numbers are the values: no sRGB decoding
data.channels = 1;
lk::Image height;
if (!io::load_image("height.png", height, &err, data)) std::fprintf(stderr, "%s\n", err.c_str());
```

## Speed

One thread, a 1920×1080 frame from the black hole renderer, which is mostly dark sky:
`save_frame_exr` 0.39 s and 8.3 MB as half ZIP, 0.67 s and 26.6 MB as float ZIP, 0.10 s and 62 MB
uncompressed; `load_frame_exr` 0.25 s. A 480×270 preview frame: 0.04 s, 0.85 MB. `save_png` of
the colour: 0.53 s and 6.3 MB at 16 bits, 0.18 s and 1.2 MB at 8 bits. A 146,688-triangle sphere
loads in 0.12 s from OBJ (15.8 MB), 0.02 s from PLY (4.3 MB), 0.03 s from STL (7.3 MB) and 0.01 s
from GLB (4.1 MB). The module's 110 checks run in 1.5 s.

## Limits and traps

- `err` comes after the format arguments in `save_exr` and `save_png` but before them in
  `save_frame_exr`, `save_ply` and `save_stl`.
- Half floats store finite values beyond ±65504 as that limit; infinite depth stays infinite.
- OBJ `vt` is flipped on loading, so v = 0 is the top row of the picture.
- OBJ normals are kept only if every corner has one.
