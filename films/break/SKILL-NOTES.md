# SKILL-NOTES: break (written while working, in order)

Start 21:42 UTC. Task limit 70 min (the brief says 80; the task message says 70, I used 70).

## Findings, one line each

- SKILL.md step 1 "Write the shot list before any code": done first, as told; it is the right order (the story times HIT, S2..S4 fell out of it before a line of C++).
- SILENT (skill + ARCHITECTURE.md + rigid.md): how to slow the story down. rigid.md line 155 says "a shot that slows the story down plays the fall in slow motion" and its recipe uses hand arithmetic in `apply`, but nothing names `Shot::rate(story_s_per_film_s)` and `Shot::story(start)`. Found only by reading `struct Shot` in film.h (lines 308-327). For any impact film this is the first thing needed.
- SILENT (rigid.md "Scene glue"): `add_objects` gives every brick its own name ("brick.0007"), and check.md says every *named* object is measured per frame. Nothing warns that a wall is then ~340 measured objects, or says how to measure "the wall" as one thing. Worked out from check.md line 56 ("Objects that share a name are measured as one"): rename them all after `add_objects`.
- SILENT (cine.md `sun_sky`): whether the sun is a visible disc. Read cine.h: the sky is `Sky::Gradient` (no disc, no glow round the sun; `sun_dir` is only used by `Physical`). A backlit shot therefore has no sun in it unless the light is made visible or fog scatters it.
- SILENT (cine.md): the azimuth formula. "Azimuth 0 looks along +Z and grows toward +X" is there, but I had to read `dir_from_angles` (cine.h:40) to be sure it is the direction *toward* the sun: (sin az cos el, sin el, cos az cos el).
- SILENT (ARCHITECTURE/scene): `Material::shader`, `ShadeCtx::po` (object-space point) are the only way to texture anything; no page lists them. Found in scene.h 366-412.
- SKILL.md Module map row "Meshes, materials, lights, camera | scene.h | ARCHITECTURE.md": ARCHITECTURE.md has no list of shapes, materials, lights or camera fields at all. True source is scene.h (shape:: at 95-238, Material at 393-430, Camera at 540-557).
