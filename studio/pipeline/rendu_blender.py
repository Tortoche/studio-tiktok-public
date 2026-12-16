"""Studio render profile, run inside the engine's bounce/render/blender_render.py (engine patch 03) with its names
(scene, ee, cam, rigs, LOOK, bsets, frames). Set by studio.py: STUDIO_QUALITY_SCRIPT = this file,
STUDIO_QUALITE = brouillon | normal | haute (samples and preview/final come from the command line).

    every profile   CC0 Poly Haven textures (STUDIO_ASSETS/polyhaven/textures) on the sets' flat-colour walls,
                    ceilings, wood floors, wood and fabric props (the set's own colour kept, the texture adds grain,
                    roughness and relief); Roblox-plastic characters (roughness varies a little, soft specular,
                    no subsurface); a rim light behind the characters (light linking: the set is not lit by it)
    brouillon       no raytracing, cheap shadows, no motion blur
    normal          raytraced reflections at half resolution, soft shadows, AO / fast GI
    haute           full-resolution raytracing, more shadow rays, 4 motion-blur steps
"""
import os

import numpy as np

PROFIL = os.environ.get("STUDIO_QUALITE", "normal")
HAUTE, BROUILLON = PROFIL == "haute", PROFIL == "brouillon"
TEXDIR = os.path.join(bsets.ASSETS_LIBRES, "polyhaven", "textures")  # noqa: F821  (blender_render.py names)


def _set(obj, **kv):
    for k, v in kv.items():
        try:
            setattr(obj, k, v)
        except Exception:      # an EEVEE option this Blender does not have
            pass


# ------------------------------------------------------------------ EEVEE
_set(ee, use_raytracing=not BROUILLON, shadow_ray_count=4 if HAUTE else (1 if BROUILLON else 2),  # noqa: F821
     shadow_step_count=16 if HAUTE else (4 if BROUILLON else 8), shadow_resolution_scale=1.0 if not BROUILLON else 0.5,
     use_fast_gi=True, fast_gi_method="GLOBAL_ILLUMINATION", fast_gi_resolution="1" if HAUTE else "2",
     fast_gi_distance=6.0, horizon_quality=0.75 if HAUTE else 0.5, motion_blur_steps=4 if HAUTE else 1)
_set(ee.ray_tracing_options, resolution_scale="1" if HAUTE else "2", use_denoise=True)  # noqa: F821
if BROUILLON:
    scene.render.use_motion_blur = False  # noqa: F821
# AgX tried (2026-12): duller colours and dimmer lamps than Standard on these sets, so Standard stays


# ------------------------------------------------------------------ set textures
# material name (without .001) -> (Poly Haven texture, tile in studs, colour detail 0..1, relief)
TEXTURES = {}
for _names, _tex in ((("room_wall", "wall_upper", "end_wall", "wall_lower_s", "wall_lower_n", "caf_upper", "caf_band",
                       "room_door"), ("painted_plaster_wall", 10.0, 0.35, 0.35)),
                     (("ceiling",), ("ceiling_interior", 8.0, 0.3, 0.3)),
                     (("planks",), ("laminate_floor_02", 7.0, 0.9, 0.5)),
                     (("bed_frame", "headboard", "desk_wood", "frame_wood", "door_wood", "menu_frame"),
                      ("wood_table_001", 5.0, 0.7, 0.3)),
                     (("blanket", "mattress", "pillow", "curtain", "rug", "rug2", "beanbag", "hamper"),
                      ("rough_linen", 1.5, 0.45, 0.6))):
    for _n in _names:
        TEXTURES[_n] = _tex
_MEAN = {}


def _image(tex, suffix, data=False):
    """Poly Haven map loaded once, with its mean grey (the texture is used as a detail around 1.0)."""
    path = os.path.join(TEXDIR, tex, "%s_%s_1k.jpg" % (tex, suffix))
    if not os.path.exists(path):
        return None, 1.0
    img = bpy.data.images.load(path, check_existing=True)
    if data:
        img.colorspace_settings.name = "Non-Color"
    if path not in _MEAN:
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        px = px.reshape(-1, 4)[:, :3]
        if not data:          # pixels are the file's sRGB values; the shader sees them linear
            px = np.where(px > 0.04045, ((px + 0.055) / 1.055) ** 2.4, px / 12.92)
        _MEAN[path] = max(1e-3, float(px.mean()))
    return img, _MEAN[path]


def _base_colour(b):
    """The material's flat colour: Base Color's value, or the mean of the colour ramp feeding it (noise mats)."""
    s = b.inputs["Base Color"]
    if not s.is_linked:
        return tuple(s.default_value)
    n = s.links[0].from_node
    if n.type == "VALTORGB":
        els = n.color_ramp.elements
        return tuple(sum(e.color[i] for e in els) / len(els) for i in range(4))
    return None


def texture_material(m, tex, tile, detail, relief):
    """Base colour x (texture grey / its mean) blended by `detail`; roughness the same way; normal map x relief."""
    nt = m.node_tree
    b = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    col, mean = _image(tex, "diff")
    base = _base_colour(b) if b else None
    if col is None or base is None:
        return False
    N, L = nt.nodes, nt.links.new
    tc = N.new("ShaderNodeTexCoord")
    mp = N.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1.0 / tile,) * 3
    L(tc.outputs["Object"], mp.inputs["Vector"])        # sets sit at the origin: object space = studs in the world

    def sample(img):
        t = N.new("ShaderNodeTexImage")
        t.image, t.projection, t.projection_blend = img, "BOX", 0.25    # no UVs on set boxes: box projection
        L(mp.outputs["Vector"], t.inputs["Vector"])
        return t

    def around_one(sock, mean, amount):           # 1 + amount * (x / mean - 1)
        ma = N.new("ShaderNodeMath")
        ma.operation, ma.use_clamp = "MULTIPLY_ADD", False
        L(sock, ma.inputs[0])
        ma.inputs[1].default_value = amount / mean
        ma.inputs[2].default_value = 1.0 - amount
        return ma.outputs[0]

    bw = N.new("ShaderNodeRGBToBW")
    L(sample(col).outputs["Color"], bw.inputs["Color"])
    mix = N.new("ShaderNodeMix")
    mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
    mix.inputs[0].default_value = 1.0
    mix.inputs[6].default_value = base
    L(around_one(bw.outputs["Val"], mean, detail), mix.inputs[7])
    L(mix.outputs[2], b.inputs["Base Color"])
    rimg, rmean = _image(tex, "rough", True)
    r = b.inputs["Roughness"]
    if rimg is not None and not r.is_linked:
        mul = N.new("ShaderNodeMath")
        mul.operation, mul.use_clamp = "MULTIPLY", True
        L(around_one(sample(rimg).outputs["Color"], rmean, 0.6), mul.inputs[0])
        mul.inputs[1].default_value = r.default_value
        L(mul.outputs[0], r)
    nimg, _ = _image(tex, "nor_gl", True)
    if nimg is not None and relief and not b.inputs["Normal"].is_linked:
        nm = N.new("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = relief
        L(sample(nimg).outputs["Color"], nm.inputs["Color"])
        L(nm.outputs["Normal"], b.inputs["Normal"])
    bsets.ASSETS_USED.add("polyhaven/textures/%s/%s_diff_1k.jpg" % (tex, tex))  # noqa: F821  (credits)
    return True


_rig_mats = {s.material for r in rigs.values() for o in r["collection"].objects if o.type == "MESH"  # noqa: F821
             for s in o.material_slots if s.material}
_done = 0
for _m in list(bpy.data.materials):
    _key = _m.name.split(".")[0]
    if _key in TEXTURES and _m not in _rig_mats and _m.node_tree:
        _done += texture_material(_m, *TEXTURES[_key])


# ------------------------------------------------------------------ characters: Roblox plastic
def plastic(m):
    """Roughness 0.45-0.62 in soft patches (not a flat sheen), soft specular, no subsurface."""
    nt = m.node_tree
    b = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None) if nt else None
    if b is None:
        return
    _set(b.inputs["Specular IOR Level"], default_value=0.4)
    if "Subsurface Weight" in b.inputs:
        b.inputs["Subsurface Weight"].default_value = 0.0
    if b.inputs["Roughness"].is_linked:
        return
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 3.0
    nz.inputs["Detail"].default_value = 2.0
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = 0.45, 0.62
    nt.links.new(nz.outputs["Fac"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], b.inputs["Roughness"])


for _m in _rig_mats:
    plastic(_m)

# rim light: a sun on the camera shining back toward it over the characters only (light linking)
if rigs:  # noqa: F821
    from mathutils import Vector
    _recv = bpy.data.collections.new("rim_receivers")
    for _r in rigs.values():  # noqa: F821
        for _o in _r["collection"].objects:
            if _o.type == "MESH" and _o.name not in _recv.objects:
                _recv.objects.link(_o)
    _night = LOOK["name"] in ("night", "hall_night")  # noqa: F821
    _L = bpy.data.lights.new("rim", "SUN")
    _L.energy = 8.0 if _night else 10.0
    _L.color = (0.75, 0.82, 1.0) if _night else (1.0, 0.95, 0.88)
    _L.angle = 0.15
    _set(_L, use_shadow=False)
    _rim = bpy.data.objects.new("rim", _L)
    scene.collection.objects.link(_rim)  # noqa: F821
    _rim.parent = cam  # noqa: F821
    _rim.rotation_mode = "QUATERNION"            # camera space: light travels toward the camera (+z), down, from the side
    _rim.rotation_quaternion = Vector((0, 0, -1)).rotation_difference(Vector((-0.45, -0.55, 1.0)).normalized())
    _rim.light_linking.receiver_collection = _recv


# light probes tried (2026-12, a baked volume probe over the room): faces and shirts came out muddier, not better
print("rendu profile", PROFIL, "textured materials", _done, "characters", len(_rig_mats))
