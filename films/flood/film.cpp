// flood: open ocean at dawn. A low camera skims a heavy swell toward a lighthouse, passes a bell
// buoy, and rises as the sun comes out from behind the lantern and the beam swings onto the lens.
// The sea is the kit's closed-form ocean (fluid.h), so every frame is a function of time alone.
#include "kit/kit.h"

// Film grain of the look; a define so a test build can switch it off to measure shimmer.
#ifndef FLOOD_GRAIN
#define FLOOD_GRAIN 0.009f
#endif

using namespace lk;
namespace au = lk::audio;

namespace {

// ---------------------------------------------------------------------------------------------
// The world
// ---------------------------------------------------------------------------------------------
const Vec3 SUN = normalize(Vec3(1.0f, 0.085f, 0.28f));  // toward the sun: 4.7 degrees up
const Vec3 ROCK(440, 0, 48);                             // the lighthouse rock at sea level
const float TOWER_BASE = 4.5f;                           // height of the tower's foot above the sea
const float LAMP_Y = TOWER_BASE + 29.6f;
const Vec2 BUOY(132, 30);                                // rest position of the bell buoy (x, z)
const double BEAM_RATE = TAU / 14.0;                     // one turn in 14 s, two beams: a flash every 7 s
const double SHOT1 = 4.5, SHOT2 = 3.0, SHOT3 = 3.5;
const double FILM = SHOT1 + SHOT2 + SHOT3;
const double SEA1 = 20.0, SEA2 = 41.5, SEA3 = 63.0;      // the sea's clock at the start of each shot

fluid::Ocean sea;
int sea_mesh = -1;

// What the shaders need to know about the instant being drawn.
struct Now {
  double sea_t = 0;     // the sea's clock
  double film_t = 0;
  Vec3 cam;             // camera position
  Vec2 buoy;            // where the buoy floats (x, z)
  float beam = 0;       // heading of the first beam, radians
  float lamp_gain = 1;
} now;

Vec2 sun_h() { return normalize(Vec2(SUN.x, SUN.z)); }
Vec2 sun_side() { Vec2 s = sun_h(); return Vec2(-s.y, s.x); }  // screen right for a camera that faces the sun

// Height of the swell at a point, leaving out waves shorter than min_wavelength.
float swell(float x, float z, double t, float min_wavelength) { return sea.displace(x, z, t, min_wavelength).disp.y; }

float beam_heading(double film_t) {
  // The beam meets the lens of the last shot just before the film ends.
  Vec2 end_cam = Vec2(ROCK.x, ROCK.z) - sun_h() * 165.0f + sun_side() * 3.4f;
  float toward = std::atan2(end_cam.y - ROCK.z, end_cam.x - ROCK.x);
  return toward + (float)((film_t - (FILM - 0.06)) * BEAM_RATE);
}

Mat4 buoy_xf(double t) {
  fluid::OceanPoint a = sea.displace(BUOY.x, BUOY.y, t, 5.0f);
  fluid::OceanPoint b = sea.displace(BUOY.x, BUOY.y, t - 0.3, 9.0f);  // the hull leans a moment after the slope
  Vec3 up = normalize(lerp(Vec3(0, 1, 0), b.normal, 1.15f));
  Vec3 x = normalize(cross(up, Vec3(0, 0, 1)));
  Vec3 z = cross(x, up);
  return Mat4::frame(x, up, z, Vec3(BUOY.x + a.disp.x, a.disp.y - 0.1f, BUOY.y + a.disp.z));
}

// ---------------------------------------------------------------------------------------------
// Cameras, as functions of shot time, so the picture and the soundtrack read the same motion
// ---------------------------------------------------------------------------------------------
Camera cam_skim(double t) {
  double T = SEA1 + t;
  Camera c;
  float x = 14.0f * (float)t;
  float y = std::max(0.85f * swell(x, 0, T, 40.0f) + 1.7f, swell(x, 0, T, 10.0f) + 0.9f);
  // No crest may reach the lens. Crests lean ahead of where their water rests, so this asks for
  // the true surface, over the stretch the camera covers in the next second and a little to each side.
  float top = -1e9f;
  for (int k = -2; k <= 10; ++k)
    for (int j = -1; j <= 1; ++j) top = std::max(top, sea.at(x + 1.2f * (float)k, 1.5f * (float)j, T, 0.0f, 3).pos.y);
  y = std::max(y, top + 0.75f);
  Vec3 sh = shake(t, 0.03f, 1.6f, 5);
  c.pos = Vec3(x, y, 0) + sh;
  float az = radians(11.0f), pitch = -0.035f + 0.012f * std::sin((float)t * 0.9f);
  c.target = c.pos + Vec3(std::cos(az), pitch, std::sin(az)) * 100.0f;
  c.roll = 0.018f * std::sin((float)t * 1.1f + 0.6f);
  c.focal_mm = 24;
  return c;
}

Camera cam_buoy(double t) {
  double T = SEA2 + t;
  Camera c;
  float u = (float)(t / SHOT2);
  Vec2 b = BUOY - sun_h() * lerp(13.5f, 11.5f, u) + sun_side() * lerp(-2.6f, -0.6f, u);
  float y = std::max(swell(b.x, b.y, T, 14.0f) + 0.95f, swell(b.x, b.y, T, 3.0f) + 0.5f);
  c.pos = Vec3(b.x, y, b.y);
  Mat4 M = buoy_xf(T);
  Vec3 bp = xf_point(M, Vec3(0, 1.7f, 0));
  Vec2 s = sun_side();
  c.target = bp - Vec3(s.x, 0, s.y) * 1.6f + Vec3(0, 0.1f, 0);
  c.focus = distance(c.pos, bp);
  c.fstop = 4.0f;
  c.roll = 0.02f * std::sin((float)t * 1.3f);
  c.focal_mm = 35;
  return c;
}

Camera cam_light(double t) {
  double T = SEA3 + t;
  Camera c;
  float u = ease::in_out_sine((float)(t / SHOT3));
  float D = lerp(215.0f, 165.0f, u), lat = lerp(-1.2f, 3.4f, ease::in_quad((float)(t / SHOT3))), h = lerp(2.6f, 19.5f, u);
  Vec2 b = Vec2(ROCK.x, ROCK.z) - sun_h() * D + sun_side() * lat;
  float y = h + 0.6f * (1.0f - u) * swell(b.x, b.y, T, 50.0f);
  c.pos = Vec3(b.x, y, b.y);
  Vec2 s = sun_side();
  c.target = ROCK + Vec3(s.x * 12.0f, lerp(13.0f, 21.0f, u), s.y * 12.0f);
  c.focal_mm = 32;
  return c;
}

// ---------------------------------------------------------------------------------------------
// Models
// ---------------------------------------------------------------------------------------------
Mesh at(Mesh m, Vec3 t) { m.transform(Mat4::translate(t)); return m; }

Mesh tower_shaft() {
  Mesh m = shape::lathe({{0, 2}, {4.0f, 2}, {4.0f, 2}, {3.55f, 10}, {3.15f, 18}, {2.8f, 26.2f}, {2.8f, 26.2f}, {3.75f, 27.2f}, {3.75f, 27.2f}, {3.75f, 27.6f}, {3.75f, 27.6f}, {0, 27.6f}}, 64);
  m.append(shape::cylinder(2.0f, 0.9f, 32), Mat4::translate(Vec3(0, 28.05f, 0)));
  m.append(shape::cylinder(5.0f, 5.0f, 48), Mat4::translate(Vec3(0, -0.5f, 0)));  // the plinth, set into the rock
  return m;
}
Mesh tower_iron() {
  Mesh m;
  for (int k = 0; k < 16; ++k) {  // railing posts
    float a = TAU * (float)k / 16.0f;
    m.append(shape::cylinder(0.04f, 1.1f, 6), Mat4::translate(Vec3(3.6f * std::cos(a), 28.15f, 3.6f * std::sin(a))));
  }
  m.append(shape::torus(3.6f, 0.045f, 48, 6), Mat4::translate(Vec3(0, 28.7f, 0)));
  m.append(shape::torus(3.6f, 0.03f, 48, 6), Mat4::translate(Vec3(0, 28.2f, 0)));
  for (int k = 0; k < 8; ++k) {   // lantern mullions
    float a = TAU * ((float)k + 0.5f) / 8.0f;
    m.append(shape::box(0.07f, 1.1f, 0.07f), Mat4::translate(Vec3(2.0f * std::cos(a), 29.55f, 2.0f * std::sin(a))) * Mat4::rotate_y(-a));
  }
  m.append(shape::torus(2.0f, 0.08f, 32, 6), Mat4::translate(Vec3(0, 30.6f, 0)));
  m.append(shape::cone(2.35f, 0.25f, 1.7f, 32), Mat4::translate(Vec3(0, 31.5f, 0)));
  m.append(shape::sphere(0.3f, 16, 8), Mat4::translate(Vec3(0, 32.55f, 0)));
  m.append(shape::cylinder(0.03f, 1.6f, 6), Mat4::translate(Vec3(0, 33.5f, 0)));
  return m;
}
Mesh buoy_hull() {
  Mesh m = shape::lathe({{0, -4.0f}, {0.22f, -4.0f}, {0.22f, -2.4f}, {0.45f, -2.4f}, {1.25f, -0.9f}, {1.25f, -0.9f}, {1.25f, 0.55f}, {1.25f, 0.55f}, {1.05f, 0.62f}, {0, 0.62f}}, 40);
  m.append(shape::torus(1.25f, 0.07f, 40, 8), Mat4::translate(Vec3(0, 0.55f, 0)));
  for (int k = 0; k < 4; ++k) {
    float a = TAU * ((float)k + 0.5f) / 4.0f, c = std::cos(a), s = std::sin(a);
    m.append(shape::tube({Vec3(0.95f * c, 0.6f, 0.95f * s), Vec3(0.36f * c, 3.3f, 0.36f * s)}, 0.055f, 8));
    float a2 = TAU * ((float)k + 1.5f) / 4.0f, c2 = std::cos(a2), s2 = std::sin(a2);
    m.append(shape::tube({Vec3(0.95f * c, 0.6f, 0.95f * s), Vec3(0.66f * c2, 1.95f, 0.66f * s2)}, 0.03f, 6));
    m.append(shape::tube({Vec3(0.66f * c, 1.95f, 0.66f * s), Vec3(0.36f * c2, 3.3f, 0.36f * s2)}, 0.03f, 6));
  }
  m.append(shape::torus(0.66f, 0.035f, 24, 6), Mat4::translate(Vec3(0, 1.95f, 0)));
  m.append(shape::cylinder(0.52f, 0.07f, 24), Mat4::translate(Vec3(0, 3.33f, 0)));
  m.append(shape::cylinder(0.15f, 0.42f, 16), Mat4::translate(Vec3(0, 3.57f, 0)));
  m.append(shape::cone(0.2f, 0.05f, 0.14f, 16), Mat4::translate(Vec3(0, 4.03f, 0)));
  return m;
}
Mesh buoy_bell() {
  Mesh m = shape::lathe({{0.36f, 1.55f}, {0.33f, 1.62f}, {0.24f, 1.85f}, {0.2f, 2.1f}, {0.12f, 2.22f}, {0, 2.25f}}, 24);
  m.append(shape::cylinder(0.02f, 0.9f, 6), Mat4::translate(Vec3(0, 2.7f, 0)));
  m.append(shape::sphere(0.07f, 10, 6), Mat4::translate(Vec3(0.1f, 1.62f, 0)));
  return m;
}

// ---------------------------------------------------------------------------------------------
// Materials
// ---------------------------------------------------------------------------------------------
// The sea. The mesh carries the swell; this works out the surface under each pixel from the wave
// trains (down to what a pixel can show), adds wind ripples finer than the trains, and widens the
// reflection where waves have become smaller than a pixel. Clear with refraction near the lens,
// a dark body with a mirror skin further out, white and rough where there is foam.
Material sea_material() {
  Material m = fluid::water_material(Vec3(0.55f, 0.85f, 0.84f));
  m.name = "sea";
  m.ior = 1.333f;
  m.shader = [](const ShadeCtx& c, Surface& s) {
    if (c.ng.y < 0) {  // seen from under water (light on its way back up): the mesh normal will do
      s.base_color = Vec3(1); s.transmission = 1; s.roughness = 0.1f;
      return;
    }
    float fp = std::max(std::max(c.footprint, 0.0006f * distance(c.p, now.cam)), 0.004f);
    fluid::OceanPoint pt = sea.at(c.p.x, c.p.z, now.sea_t, 2.0f * fp, 1);
    Vec2 q(c.p.x, c.p.z);
    float fine = 1.0f - smoothstep(0.05f, 0.5f, fp);
    Vec3 n = pt.normal;
    if (fine > 0) {
      float t = (float)now.sea_t;
      noise::N2 r = noise::fbm_d(q * 2.3f + Vec2(-0.9f, 0.5f) * t, 3, 7);
      noise::N2 r2 = noise::fbm_d(q * 7.0f + Vec2(0.6f, -1.3f) * t, 2, 9);
      n = normalize(n + Vec3(-(r.d.x * 0.075f + r2.d.x * 0.022f), 0, -(r.d.y * 0.075f + r2.d.y * 0.022f)) * fine);
    }
    s.normal = n;
    // Foam from the wave trains, torn into lace, and a ring of surf where the swell meets the rocks.
    float lace = noise::fbm(q * 0.9f, 4, 3);
    float foam = smoothstep(0.30f, 0.72f, pt.foam * (0.85f + 1.1f * lace) + 0.25f * pt.foam);
    float dr = length(Vec2((c.p.x - ROCK.x) / 1.3f, c.p.z - ROCK.z));
    if (dr < 40.0f) {
      float surf = (1.0f - smoothstep(13.0f, 27.0f, dr + 6.0f * lace - 2.0f * pt.disp.y)) * (0.55f + 0.9f * noise::fbm(q * 0.45f + Vec2(0.3f, 0.2f) * (float)now.sea_t, 3, 12));
      foam = std::max(foam, smoothstep(0.25f, 0.75f, surf));
    }
    float db = length(q - now.buoy);
    if (db < 4.0f) foam = std::max(foam, (1.0f - smoothstep(1.35f, 2.3f, db + 1.6f * lace)) * 0.9f);  // froth where the hull works in the water
    foam = saturate(foam);
    float near = 1.0f - smoothstep(5.0f, 12.0f, distance(c.p, now.cam));
    Vec3 body(0.012f, 0.045f, 0.055f);
    s.base_color = lerp(lerp(body, Vec3(1), near), Vec3(0.86f, 0.88f, 0.88f), foam);
    s.transmission = near * (1.0f - foam);
    // Beyond where paths are followed down, the same glow from the deep, less at a glancing view
    // where the surface is all mirror.
    float cv = saturate(dot(n, c.wo)), fres = 0.02f + 0.98f * std::pow(1.0f - cv, 5.0f);
    s.emission = Vec3(0.004f, 0.021f, 0.024f) * ((1.0f - near) * (1.0f - foam) * (1.0f - fres));
    s.specular = 0.25f;
    // Waves too small for the pixel still tilt the mirror: they carry most of a sea's slope, and
    // they are what stretches the sun into a path of light.
    float rough = lerp(0.07f, 0.34f, smoothstep(0.004f, 0.3f, fp)) + 0.1f * smoothstep(0.3f, 3.0f, fp);
    s.roughness = lerp(rough, 0.75f, foam);
  };
  return m;
}

Material tower_paint() {
  Material m = Material::diffuse(Vec3(0.80f, 0.79f, 0.75f), 0.65f);
  m.shader = [](const ShadeCtx& c, Surface& s) {
    float y = c.po.y;
    float band = smoothstep(9.8f, 10.0f, y) * (1.0f - smoothstep(15.0f, 15.2f, y)) + smoothstep(21.0f, 21.2f, y) * (1.0f - smoothstep(26.2f, 26.4f, y));
    Vec3 col = lerp(Vec3(0.80f, 0.79f, 0.75f), Vec3(0.50f, 0.045f, 0.035f), saturate(band));
    if (y < 2.2f || y > 26.3f) col = Vec3(0.30f, 0.29f, 0.27f);
    // Rain streaks and salt.
    float a = std::atan2(c.po.z, c.po.x);
    float streak = noise::fbm(Vec2(a * 9.0f, y * 0.35f), 4, 21), blot = noise::fbm(Vec3(c.po.x, y, c.po.z) * 0.7f, 3, 22);
    col *= 0.82f + 0.3f * streak + 0.18f * blot;
    col = lerp(col, Vec3(0.16f, 0.17f, 0.13f), (1.0f - smoothstep(2.0f, 7.0f, y + 2.5f * streak)) * 0.7f);
    s.base_color = col;
    if (y > 2.4f && y < 26.0f) {  // a few dark windows up the seaward side
      float wy = std::fabs(fract((y - 5.0f) / 6.5f) - 0.5f) * 6.5f, wa = std::fabs(a - 3.0f);
      if (wy < 0.55f && wa * 3.2f < 0.32f && y > 5.0f) { s.base_color = Vec3(0.02f); s.roughness = 0.15f; s.specular = 0.6f; }
    }
  };
  return m;
}

Material rock_material() {
  Material m = Material::plastic(Vec3(0.055f, 0.05f, 0.048f), 0.32f);
  m.shader = [](const ShadeCtx& c, Surface& s) {
    float n = noise::fbm(c.p * 0.8f, 4, 31);
    float wet = 1.0f - smoothstep(1.0f, 4.5f, c.p.y + 1.5f * n);
    s.base_color = lerp(Vec3(0.11f, 0.10f, 0.09f), Vec3(0.03f, 0.03f, 0.03f), wet) * (0.8f + 0.5f * n);
    s.base_color = lerp(s.base_color, Vec3(0.10f, 0.12f, 0.05f), smoothstep(0.1f, 0.5f, noise::fbm(c.p * 0.3f, 3, 33)) * 0.5f * (1 - wet));
    s.roughness = lerp(0.75f, 0.22f, wet);
  };
  return m;
}

Material buoy_paint() {
  Material m = Material::plastic(Vec3(0.55f, 0.04f, 0.03f), 0.38f);
  m.shader = [](const ShadeCtx& c, Surface& s) {
    float y = c.po.y;
    float n = noise::fbm(c.po * 2.2f, 4, 41), fine = noise::fbm(c.po * 9.0f, 3, 43);
    Vec3 col = Vec3(0.55f, 0.04f, 0.03f) * (0.8f + 0.35f * n);
    float rust = smoothstep(0.12f, 0.4f, n + 0.5f * fine - 0.12f * y);
    col = lerp(col, Vec3(0.17f, 0.07f, 0.03f), 0.75f * rust);
    float weed = 1.0f - smoothstep(-0.25f, 0.35f, y + 0.25f * n);   // dark and green at and below the waterline
    col = lerp(col, Vec3(0.03f, 0.05f, 0.025f), weed * 0.9f);
    s.base_color = col;
    s.roughness = lerp(0.3f, 0.75f, saturate(rust + weed));
  };
  return m;
}

// The lamp: a steady glow, and the flash when a beam points at whoever is looking.
Material lamp_material() {
  Material m = Material::diffuse(Vec3(0.9f), 0.5f);
  m.shader = [](const ShadeCtx& c, Surface& s) {
    Vec2 w = normalize(Vec2(c.wo.x, c.wo.z) + Vec2(1e-6f, 0));
    float ca = std::fabs(w.x * std::cos(now.beam) + w.y * std::sin(now.beam));
    float flash = std::exp(-(1.0f - ca) / 0.0045f);
    s.emission = Vec3(1.0f, 0.86f, 0.62f) * (30.0f + 9000.0f * flash) * now.lamp_gain;
    s.base_color = Vec3(0);
  };
  return m;
}

// A beam is a long thin cone of glass with no bend in it that glows most where the eye looks
// through the most of it. Fog would show a real beam the same way; this costs one hit and no noise.
Material beam_material() {
  Material m = Material::glass(1.0f);
  m.name = "beam";
  m.thin = true;
  m.specular = 0;
  m.shader = [](const ShadeCtx& c, Surface& s) {
    float along = 1.0f - saturate(c.uv.y);  // 0 at the lamp, 1 at the far end (lathe v runs from 1 at the bottom)
    float facing = std::fabs(dot(c.ng, c.wo));
    float glow = std::pow(facing, 2.6f) * (1.0f - along) * (1.0f - along) * (0.3f + 0.7f * std::exp(-along * 7.0f));
    s.emission = Vec3(1.0f, 0.86f, 0.62f) * (0.11f * glow) * now.lamp_gain;
    s.base_color = Vec3(1);
    s.specular = 0;
    s.roughness = 0;
  };
  return m;
}

// High cloud: one sheet far overhead that dims the sky behind it and glows where the low sun
// lights it from beneath, brightest toward the sun. No bend, no reflection, so it costs one hit.
Material cloud_material() {
  Material m = Material::glass(1.0f);
  m.name = "cloud";
  m.thin = true;
  m.specular = 0;
  m.shader = [](const ShadeCtx& c, Surface& s) {
    Vec2 q(c.p.x, c.p.z);
    Vec2 r(q.x * 0.8f + q.y * 0.6f, -q.x * 0.6f + q.y * 0.8f);
    float n = noise::fbm(Vec2(r.x / 5200.0f, r.y / 1500.0f), 5, 51) + 0.35f * noise::fbm(q / 700.0f, 4, 52);
    float cov = smoothstep(0.0f, 0.4f, n);
    cov *= 1.0f - smoothstep(16000.0f, 34000.0f, length(q - Vec2(now.cam.x, now.cam.z)));  // gone before the sheet's edge
    float toward = std::pow(saturate(dot(-c.wo, SUN)), 6.0f);
    Vec3 lit = Vec3(1.0f, 0.46f, 0.22f) * (0.22f + 1.5f * toward) + Vec3(0.5f, 0.3f, 0.36f) * 0.12f;
    s.emission = lit * (cov * 1.0f);
    s.base_color = lerp(Vec3(1), Vec3(0.50f, 0.46f, 0.54f), cov);
    s.specular = 0;
    s.roughness = 0;
  };
  return m;
}

const float BEAM_LEN = 280.0f;
Mat4 beam_xf(float heading) {
  Vec3 d(std::cos(heading), 0, std::sin(heading));
  Vec3 x(-std::sin(heading), 0, std::cos(heading));
  Vec3 lamp = ROCK + Vec3(0, LAMP_Y, 0);
  return Mat4::frame(x, d, Vec3(0, 1, 0), lamp + d * (BEAM_LEN * 0.5f + 1.0f));
}

void build(Scene& s) {
  s.sky.kind = Sky::Physical;
  s.sky.sun_dir = SUN;
  s.sky.turbidity = 2.6f;   // clear air above the mist, so the low sun still has some strength
  s.sky.ground = Vec3(0.02f, 0.03f, 0.035f);
  s.fog.density = 0.0021f;
  s.fog.color = Vec3(1.0f, 0.94f, 0.88f);
  s.fog.height_falloff = 0.028f;
  s.fog.base_height = 0;
  s.fog.anisotropy = 0.72f;

  sea_mesh = s.add_mesh(Mesh());
  s.add("sea", sea_mesh, s.add_material(sea_material()));
  s.objects.back().guide_color = Vec3(0.1f, 0.3f, 0.5f);
  // Shadow rays toward a sun five degrees up skim the swell for hundreds of metres and were most
  // of the render time. The sea therefore casts no shadow: crests do not shade troughs.
  s.objects.back().casts_shadow = false;
  // The deep: light that comes back up out of the sea, as a faint glow at the end of every path
  // that goes down into it. Absorption along the way gives the water its colour.
  Material deep = Material::emissive(Vec3(0));
  deep.name = "deep";
  deep.shader = [](const ShadeCtx&, Surface& sf) { sf.emission = Vec3(0.03f, 0.115f, 0.125f); sf.base_color = Vec3(0); sf.specular = 0; };
  s.add("seabed", shape::plane(60000, 60000), deep, Mat4::translate(Vec3(0, -7, 0)));
  s.objects.back().casts_shadow = false;

  int rock_mat = s.add_material("rock", rock_material());
  s.add("rock", s.add_mesh(proc::rock(3, 13.0f, 48, 0.5f)), rock_mat, Mat4::translate(ROCK + Vec3(0, -3.6f, 0)) * Mat4::scale(Vec3(1.35f, 0.72f, 1.1f)));

  Mat4 tower = Mat4::translate(ROCK + Vec3(0, TOWER_BASE, 0));
  s.add("tower", tower_shaft(), tower_paint(), tower);
  s.add("tower-iron", tower_iron(), Material::metal(Vec3(0.05f, 0.055f, 0.05f), 0.45f), tower);
  s.add("lamp", shape::sphere(0.6f, 24, 12), lamp_material(), Mat4::translate(ROCK + Vec3(0, LAMP_Y, 0)));
  Mesh cone = shape::cone(0.6f, 13.0f, BEAM_LEN, 64, false);
  int beam_mesh = s.add_mesh(cone), beam_mat = s.add_material(beam_material());
  for (int k = 0; k < 2; ++k) {
    int o = s.add(k == 0 ? "beam-a" : "beam-b", beam_mesh, beam_mat);
    s.objects[(size_t)o].casts_shadow = false;
    s.objects[(size_t)o].guide_color = Vec3(1.0f, 0.9f, 0.5f);
    // Not drawn: the denoiser leaves a bright outline along the cone's silhouette (see README).
    s.objects[(size_t)o].visible = false;
  }

  // The sheet reaches far past the horizon: the denoiser draws a line where a sheet of glass ends
  // against open sky (README), so its edge has to sit where the mist hides it.
  s.add("cloud", shape::plane(4.0e6f, 4.0e6f), cloud_material(), Mat4::translate(Vec3(0, 2400, 0)));
  s.objects.back().casts_shadow = false;
  s.objects.back().guide_color = Vec3(0.8f, 0.7f, 0.7f);

  s.add("buoy", buoy_hull(), buoy_paint());
  s.add("buoy-bell", buoy_bell(), Material::metal(Vec3(0.62f, 0.42f, 0.18f), 0.32f));
  Material red = Material::emissive(Vec3(0));
  red.name = "buoy-lamp";
  s.add("buoy-lamp", s.add_mesh(at(shape::sphere(0.13f, 16, 8), Vec3(0, 3.9f, 0))), s.add_material(red));
}

// Moves the world to one instant. Called from every shot once its camera is known.
void stage(const FrameCtx& f, Scene& s, const Camera& cam, double sea_t, const fluid::OceanMeshOpts& opts) {
  bool shutter_open = f.t * f.fps - (double)f.local < 1e-6;
  Mat4 B = buoy_xf(sea_t);
  s["buoy"].xf = s["buoy-bell"].xf = s["buoy-lamp"].xf = B;
  float heading = beam_heading(f.film_time);
  s["beam-a"].xf = beam_xf(heading);
  s["beam-b"].xf = beam_xf(heading + PI);
  // The buoy's lamp: a quarter-second flash every second and a half.
  double ph = std::fmod(f.film_time + 0.35, 1.5);
  float on = ph < 0.25 ? 1.0f : 0.0f;
  s.materials[(size_t)s["buoy-lamp"].material].emission = Vec3(60.0f, 3.0f, 1.5f) * on + Vec3(0.02f, 0, 0);
  if (!shutter_open) return;  // the pass at shutter close only needs transforms and the camera
  now.sea_t = sea_t;
  now.film_t = f.film_time;
  now.cam = cam.pos;
  now.buoy = Vec2(B.m[0][3], B.m[2][3]);
  now.beam = heading;
  fluid::ocean_mesh(sea, cam, sea_t, 1920.0f / 804.0f, *s.meshes[(size_t)sea_mesh], opts);
}

// ---------------------------------------------------------------------------------------------
// Sound
// ---------------------------------------------------------------------------------------------
// Noise shaped by a level given once per film frame: louder is also brighter, as water is.
au::Buffer shaped_noise(const std::vector<float>& level, double lo_hz, double hi_hz, uint32_t seed) {
  size_t n = (size_t)au::to_samples((double)level.size() / 24.0);
  au::Buffer out(n);
  au::Noise nl(hash4(seed, 1), au::NoiseColor::Pink), nr(hash4(seed, 2), au::NoiseColor::Pink);
  double yl = 0, yr = 0, hl = 0, hr = 0;
  const double hp = 1.0 - std::exp(-TAU * 90.0 / au::RATE_D);
  for (size_t i = 0; i < n; ++i) {
    double ft = (double)i / au::RATE_D * 24.0;
    size_t k = std::min((size_t)ft, level.size() - 1), k1 = std::min(k + 1, level.size() - 1);
    double e = lerp((double)level[k], (double)level[k1], ft - (double)k);
    double a = 1.0 - std::exp(-TAU * (lo_hz + (hi_hz - lo_hz) * e * e) / au::RATE_D);
    yl += a * ((double)nl.tick() - yl);
    yr += a * ((double)nr.tick() - yr);
    hl += hp * (yl - hl);
    hr += hp * (yr - hr);
    out.l[i] = (float)((yl - hl) * e);
    out.r[i] = (float)((yr - hr) * e);
  }
  return out;
}
void shape(au::Buffer& b, const std::function<float(double)>& gain) {
  for (size_t i = 0; i < b.size(); ++i) {
    float g = gain((double)i / au::RATE_D);
    b.l[i] *= g; b.r[i] *= g;
  }
}

bool score(const std::string& wav) {
  const int frames = (int)std::llround(FILM * 24.0);
  // The sea's own motion drives the water sounds, so they sit on the picture.
  std::vector<float> wash((size_t)frames), surf((size_t)frames), lap((size_t)frames);
  std::vector<double> strikes;
  float prev_tilt = 0, prev_rate = 0;
  for (int k = 0; k < frames; ++k) {
    double ft = k / 24.0;
    float w = 0, sf = 0, lp = 0;
    if (ft < SHOT1) {
      Camera c = cam_skim(ft);
      double T = SEA1 + ft;
      float h = swell(c.pos.x, c.pos.z, T, 20.0f), h2 = swell(c.pos.x + 0.5f, c.pos.z, T + 1.0 / 24.0, 20.0f);
      w = saturate(0.30f + 0.20f * h + 0.5f * std::fabs(h2 - h) * 24.0f / 6.0f);   // loud on the crest and where the water rushes past
      sf = 0.08f;
    } else if (ft < SHOT1 + SHOT2) {
      double t = ft - SHOT1, T = SEA2 + t;
      float tilt = sea.displace(BUOY.x, BUOY.y, T - 0.3, 9.0f).normal.x;
      float rate = (tilt - prev_tilt) * 24.0f;
      if (k > (int)(SHOT1 * 24) + 1 && rate * prev_rate < 0 && (strikes.empty() || ft - strikes.back() > 0.45)) strikes.push_back(ft);
      prev_rate = rate; prev_tilt = tilt;
      float h = swell(BUOY.x, BUOY.y, T, 5.0f), h2 = swell(BUOY.x, BUOY.y, T + 1.0 / 24.0, 5.0f);
      lp = saturate(0.35f + 0.5f * std::fabs(h2 - h) * 24.0f);
      w = 0.18f;
      sf = 0.06f;
    } else {
      double t = ft - SHOT1 - SHOT2, T = SEA3 + t;
      float h = swell(ROCK.x - 22.0f, ROCK.z - 6.0f, T, 30.0f);
      sf = saturate(0.35f + 0.2f * h + 0.45f * (float)(t / SHOT3));
      w = 0.25f + 0.3f * (float)(t / SHOT3);
    }
    wash[(size_t)k] = w; surf[(size_t)k] = sf; lap[(size_t)k] = lp;
  }
  if (strikes.size() < 2) { strikes.clear(); strikes.push_back(SHOT1 + 0.55); strikes.push_back(SHOT1 + 1.9); }

  au::Mixer mix(FILM);
  mix.reverb.decay = 2.8f; mix.reverb.size = 1.4f; mix.reverb.damp_hz = 3800;
  mix.reverb_return_db = -4;

  // Water: the wash of the swell under the camera, surf on the rock, and lapping at the buoy.
  mix.add("wash", shaped_noise(wash, 250, 5200, 11), 0, -10.0f);
  mix.add("surf", shaped_noise(surf, 120, 2400, 12), 0, -8.0f);
  mix.add("lap", shaped_noise(lap, 500, 7500, 13), 0, -12.0f);
  au::Buffer gurgle = au::water(SHOT2 + 0.3, 420, 0.55f, 14);
  mix.add("lap", gurgle, SHOT1 - 0.1, -9.0f);
  au::Buffer rumble = au::rumble(FILM, 38, 0.35f, 15);
  shape(rumble, [](double t) { return 0.55f + 0.45f * smoothstep((float)(SHOT1 + SHOT2 - 0.5), (float)FILM, (float)t) + 0.25f * (float)std::exp(-sqr((t - 2.0) / 0.9)); });
  mix.add("rumble", rumble, 0, -8.0f);
  // The crest passing under the camera in the first shot, and a breath on each cut.
  mix.add("wash", au::whoosh(2.2, 320, 0.35f, 16), 1.0, -12.0f, 0.0f);
  mix.add("wash", au::whoosh(0.9, 420, 0.5f, 17), SHOT1 - 0.55, -13.0f, 0.2f);
  mix.add("wash", au::whoosh(1.0, 380, 0.45f, 18), SHOT1 + SHOT2 - 0.6, -13.0f, -0.2f);
  mix.send("wash", -16.0f).send("surf", -12.0f);

  // Wind: steady, thinner down by the water in the buoy shot.
  au::Buffer wind = au::wind(FILM, 330, 0.35f, 21);
  shape(wind, [](double t) { return t > SHOT1 && t < SHOT1 + SHOT2 ? 0.55f : 1.0f; });
  mix.add("wind", wind, 0, -20.0f);

  // The bell: struck when the buoy's roll turns over; far off in the wide shots.
  for (size_t k = 0; k < strikes.size(); ++k)
    mix.add("bell", au::bell(2.6, 587.33f, 0.55f, 30 + (uint32_t)k), strikes[k], k % 2 ? -11.0f : -8.5f, 0.15f);
  mix.add("bell-far", au::bell(2.4, 587.33f, 0.3f, 37), 1.35, -24.0f, 0.3f);
  mix.add("bell-far", au::bell(2.4, 587.33f, 0.3f, 38), 3.2, -26.0f, 0.35f);
  mix.add("bell-far", au::bell(2.4, 587.33f, 0.3f, 39), SHOT1 + SHOT2 + 1.1, -27.0f, -0.4f);
  mix.send("bell", -9.0f).send("bell-far", -3.0f);

  // The bed: D, low and open, that climbs to the flash. D1 drone; D2 A2 from the start; F3 with the
  // buoy; A3 D4 E4 as the camera rises.
  au::Buffer drone = au::drone(FILM + 2.5, 36.71f, 0.3f, 41);
  shape(drone, [](double t) { return 0.6f + 0.4f * smoothstep(0.0f, (float)FILM, (float)t); });
  mix.add("bed", drone, 0, -5.0f);
  mix.add("bed", au::pad(FILM + 2.5, 73.42f, 0.3f, 42), 0, -8.0f, -0.2f);
  mix.add("bed", au::pad(FILM + 2.5, 110.0f, 0.3f, 43), 0.4, -10.0f, 0.2f);
  mix.add("bed", au::pad(FILM - SHOT1 + 2.6, 174.61f, 0.4f, 44), SHOT1 - 0.6, -10.0f, 0.1f);
  au::Buffer hi1 = au::pad(SHOT3 + 3.0, 220.0f, 0.55f, 45), hi2 = au::pad(SHOT3 + 2.6, 293.66f, 0.6f, 46), hi3 = au::pad(SHOT3 + 2.2, 329.63f, 0.65f, 47);
  auto rise = [](double t) { return (float)sqr(saturate((float)(t / (SHOT3 + 0.6)))); };
  shape(hi1, rise); shape(hi2, rise); shape(hi3, rise);
  mix.add("swell", hi1, SHOT1 + SHOT2 - 1.0, -4.0f, -0.3f);
  mix.add("swell", hi2, SHOT1 + SHOT2 - 0.6, -4.0f, 0.3f);
  mix.add("swell", hi3, SHOT1 + SHOT2 - 0.2, -5.0f, 0.0f);
  mix.add("swell", au::riser(2.6, 180, 0.5f, 48), FILM - 2.65, -19.0f);
  mix.add("hit", au::boom(1.2, 42, 0.45f, 49), FILM - 0.42, -1.0f);
  mix.add("hit", au::sub_drop(1.6, 55, 0.3f, 50), 1.25, -14.0f);
  mix.send("bed", -10.0f).send("swell", -8.0f);

  mix.master.target_lufs = -14;
  mix.master.ceiling_db = -1;
  mix.fade(0.25, 0.02);
  bool ok = mix.render(wav);
  std::fprintf(stderr, "score: %s\n", mix.summary().c_str());
  return ok;
}

}  // namespace

int main(int argc, char** argv) {
  fluid::OceanParams op;
  op.significant_height = 3.6f;   // a heavy swell
  op.peak_wavelength = 88;        // 7.5 s between crests: the clock of a big sea
  op.spread = 14;
  op.wind_dir = 2.75f;            // toward the camera and to its left, so crests are back-lit
  op.min_wavelength = 1.0f;      // finer ripples come from the shader
  op.waves = 48;
  op.choppiness = 0.95f;
  op.foam = 0.45f;
  op.seed = 4;
  sea = fluid::Ocean::make(op);

  // flood --score-only out.wav writes the soundtrack alone, for working on the mix.
  if (argc == 3 && std::string(argv[1]) == "--score-only") return score(argv[2]) ? 0 : 1;

  Film film("flood", 1920, 804, 24);
  // What a saved frame of this film is: raise it with any change to this file that can alter a
  // rendered frame, so that frames saved before are rendered again and never taken for current.
  film.scene_revision = "1";
  film.seed = 7;
  film.build = build;

  fluid::OceanMeshOpts wide;
  wide.segments = 150; wide.rings = 250; wide.far = 3200;

  film.shot("skim", SHOT1, [wide](const FrameCtx& f, Scene& s, Camera& cam) {
    cam = cam_skim(f.t);
    now.lamp_gain = 1.0f;
    // This close to the water the waves' sideways push is wider than ocean_mesh's default margin
    // round the view, and the mesh then ends inside the bottom corners of the frame.
    fluid::OceanMeshOpts o = wide;
    o.margin = 0.5f;
    o.segments = 210;
    stage(f, s, cam, SEA1 + f.t, o);
  }).lens(24).story(SEA1).describe("Low and fast over the swell toward the lighthouse; a crest lifts the camera and the sun and tower come clear.");

  film.shot("buoy", SHOT2, [wide](const FrameCtx& f, Scene& s, Camera& cam) {
    cam = cam_buoy(f.t);
    now.lamp_gain = 1.0f;
    fluid::OceanMeshOpts o = wide;
    o.near = 0.6f;
    stage(f, s, cam, SEA2 + f.t, o);
  }).lens(35).story(SEA2).describe("Close past the bell buoy at water level as the swell heaves it; glitter and the far light behind.");

  film.shot("light", SHOT3, [wide](const FrameCtx& f, Scene& s, Camera& cam) {
    cam = cam_light(f.t);
    now.lamp_gain = 1.0f;
    stage(f, s, cam, SEA3 + f.t, wide);
  }).lens(32).story(SEA3).describe("Crane up and push in on the rock; the sun comes out beside the lantern as the beam swings onto the lens.");

  film.preview_q.scale = 0.25f; film.preview_q.spp = 8; film.preview_q.max_depth = 4;
  film.final_q.scale = 0.667f; film.final_q.spp = 8; film.final_q.max_depth = 4;
  film.score = score;

  Look look;
  look.exposure = 0.5f;
  look.contrast = 1.14f;
  look.saturation = 1.18f;
  look.bloom = 0.09f;
  look.halation = 0.2f;
  look.streaks = 0.18f;
  look.streak_threshold = 6.0f;
  look.vignette = 0.26f;
  look.grain = FLOOD_GRAIN;
  look.tint = 0.18f;               // the model's dawn sky leans green; this takes it to gold and peach
  // No fade up: the film opens on a full picture (a short fade reads as a flash frame).
  return run(film, look, argc, argv);
}
