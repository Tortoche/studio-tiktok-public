"""« Cartoon 3D » look: run by the engine's renderer (bounce/render/blender_render.py, engine patch 03) after the scene
is built and before the render, when STUDIO_LOOK_SCRIPT points here. It runs with the renderer's own names
(bpy, scene, rigs, face_nodes, face_imgs, LOOK...).

- toon shading: every lit opaque material becomes 3 flat bands of its own colour (shadow tinted violet, a warm
  sun band on top), driven by the scene's real lights and shadows (EEVEE Shader to RGB), so the window sun
  still draws its patches on the floor;
- black ink outline: inverted hull (Solidify, flipped, backface-culled black): ~0.05 s a frame more at 540x960;
  Grease Pencil Line Art was measured at ~4.8 s a frame and crashed Blender 5.3 on the school front set;
- faces: our big-eyed cartoon faces (studio/look/faces, made by faces.py) instead of the engine's decals.
"""
import os

import bpy

_HERE = os.path.dirname(os.path.abspath(os.environ["STUDIO_LOOK_SCRIPT"]))
# (lighting relative to the shot's usual lit white, colour it multiplies)
_BANDS = ((0.0, (0.50, 0.46, 0.66)),                  # shadow: darker, tinted violet
          (0.78, (0.80, 0.78, 0.84)),                 # half light
          (1.02, (1.00, 0.98, 0.95)),                 # lit
          (1.45, (1.22, 1.10, 0.92)))                 # direct sun (window patches): warm
_INK = (0.012, 0.01, 0.014, 1.0)


def _faces():
    import importlib.util
    spec = importlib.util.spec_from_file_location("cartoon_faces_map", os.path.join(_HERE, "faces.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    face_of = mod.FACE_OF
    img = {}
    for e in set(face_of.values()) | {"neutre"}:
        p = os.path.join(_HERE, "faces", e + ".png")
        img[e] = bpy.data.images.load(p, check_existing=True) if os.path.exists(p) else None
    if not img["neutre"]:
        print("CARTOON faces missing: run python studio/look/faces.py")
        return
    # the renderer's face lookup (bake "face" name -> image), replaced: engine name -> our expression
    globals()["face_image"] = lambda name: img.get(face_of.get(name, "neutre")) or img["neutre"]
    for actor, (node, _orig) in list(face_nodes.items()):
        face_nodes[actor] = (node, img["neutre"])      # no face in the bake = our neutral face, not the decal
        node.image = img["neutre"]
        node.interpolation = "Cubic"


def _toon_group():
    ng = bpy.data.node_groups.new("cartoon_toon", "ShaderNodeTree")
    ng.interface.new_socket("Base Color", in_out="INPUT", socket_type="NodeSocketColor")
    ng.interface.new_socket("Shader", in_out="OUTPUT", socket_type="NodeSocketShader")
    N, L = ng.nodes, ng.links.new
    gi, go = N.new("NodeGroupInput"), N.new("NodeGroupOutput")
    s2r = N.new("ShaderNodeShaderToRGB")
    L(N.new("ShaderNodeBsdfDiffuse").outputs[0], s2r.inputs[0])
    bw = N.new("ShaderNodeRGBToBW")
    L(s2r.outputs["Color"], bw.inputs[0])
    k = N.new("ShaderNodeMath")
    k.operation = "MULTIPLY"
    k.inputs[1].default_value = 1.0      # 1 / lit-white brightness (_calibrate)
    L(bw.outputs[0], k.inputs[0])
    ramp = N.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "CONSTANT"
    els = ramp.color_ramp.elements
    while len(els) < len(_BANDS):
        els.new(0.5)
    for el, (pos, col) in zip(els, _BANDS):
        el.position, el.color = min(pos, 1.0), (*col, 1.0)
    L(k.outputs[0], ramp.inputs["Fac"])
    # ColorRamp positions stop at 1: the warm sun band is a second step above it
    sun = N.new("ShaderNodeMath")
    sun.operation = "GREATER_THAN"
    sun.inputs[1].default_value = _BANDS[-1][0]
    L(k.outputs[0], sun.inputs[0])
    lit = N.new("ShaderNodeMix")
    lit.data_type = "RGBA"
    L(sun.outputs[0], lit.inputs[0])
    L(ramp.outputs["Color"], lit.inputs[6])
    lit.inputs[7].default_value = (*_BANDS[-1][1], 1.0)
    mul = N.new("ShaderNodeMix")
    mul.data_type, mul.blend_type = "RGBA", "MULTIPLY"
    mul.inputs[0].default_value = 1.0
    L(gi.outputs["Base Color"], mul.inputs[6])
    L(lit.outputs[2], mul.inputs[7])
    em = N.new("ShaderNodeEmission")
    em.name = "out"
    L(mul.outputs[2], em.inputs["Color"])
    L(em.outputs[0], go.inputs[0])
    k.name, bw.name, mul.name = "key", "lum", "col"
    return ng


def _calibrate(ng):
    """Lit-white brightness of this set and shot: a tiny render of the lighting alone (first frame); its median
    percentile becomes 1.0, so the bands fall at the same place in bright exteriors and dim rooms."""
    import tempfile
    N, r = ng.nodes, scene.render
    ng.links.new(N["lum"].outputs[0], N["out"].inputs["Color"])
    keep = (r.resolution_percentage, r.use_compositing, scene.eevee.taa_render_samples, r.use_motion_blur,
            r.image_settings.file_format, r.image_settings.color_depth)
    r.resolution_percentage, r.use_compositing, scene.eevee.taa_render_samples, r.use_motion_blur = 12, False, 1, False
    r.image_settings.file_format, r.image_settings.color_depth = "OPEN_EXR", "32"
    p = os.path.join(tempfile.gettempdir(), "cartoon_key_%d.exr" % os.getpid())
    scene.frame_set(scene.frame_start)
    bpy.ops.render.render(write_still=False)
    bpy.data.images["Render Result"].save_render(p)
    im = bpy.data.images.load(p)
    px = sorted(im.pixels[0::4])           # red of the grey lum = lum
    bpy.data.images.remove(im)
    os.remove(p)
    key = max(0.05, px[len(px) // 2]) if px else 1.0
    (r.resolution_percentage, r.use_compositing, scene.eevee.taa_render_samples, r.use_motion_blur,
     r.image_settings.file_format, r.image_settings.color_depth) = keep
    ng.links.new(N["col"].outputs[2], N["out"].inputs["Color"])
    N["key"].inputs[1].default_value = 1.0 / key
    return key


def _plain(b):
    """A Principled BSDF that is lit, opaque and not glowing (windows, screens, glass, effects stay as they are)."""
    def val(n):
        s = b.inputs.get(n)
        return None if s is None else (None if s.is_linked else s.default_value)
    return (val("Alpha") in (None, 1.0) and not b.inputs["Alpha"].is_linked
            and not (val("Emission Strength") or 0) > 0 and not (val("Transmission Weight") or 0) > 0)


def _toon_materials(ng):
    done = set()
    for m in bpy.data.materials:
        if not m.use_nodes or not m.node_tree or m.is_grease_pencil:
            continue
        for b in [n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"]:
            if not _plain(b) or not b.outputs[0].is_linked:
                continue
            g = m.node_tree.nodes.new("ShaderNodeGroup")
            g.node_tree = ng
            bc = b.inputs["Base Color"]
            if bc.is_linked:
                m.node_tree.links.new(bc.links[0].from_socket, g.inputs[0])
            else:
                g.inputs[0].default_value = bc.default_value
            for ln in list(b.outputs[0].links):
                m.node_tree.links.new(g.outputs[0], ln.to_socket)
            done.add(m)
    return done


def _ink_material():
    m = bpy.data.materials.new("cartoon_ink")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = _INK
    nt.links.new(em.outputs[0], nt.nodes.new("ShaderNodeOutputMaterial").inputs["Surface"])
    m.use_backface_culling = True                     # the flipped hull only shows its far side: the rim
    return m


def _hull(toon):
    ink, meshes, n = _ink_material(), {}, 0
    actors = {o for rig in rigs.values() for o in rig["collection"].objects}
    for o in list(scene.objects):
        if o.type != "MESH" or not o.data.materials or not any(m in toon for m in o.data.materials if m):
            continue
        sc = max(o.matrix_world.to_scale())
        if sc <= 1e-6:
            continue
        if o.data not in meshes:                     # one ink slot per mesh (meshes can be shared)
            o.data.materials.append(ink)
            meshes[o.data] = len(o.data.materials) - 1
        md = o.modifiers.new("cartoon_outline", "SOLIDIFY")
        md.thickness = (0.05 if o in actors else 0.07) / sc
        md.offset, md.use_flip_normals, md.use_rim = 1.0, True, False
        md.material_offset = meshes[o.data]
        md.material_offset_rim = meshes[o.data]
        n += 1
    return n


_faces()
_ng = _toon_group()
_toon = _toon_materials(_ng)
_key = _calibrate(_ng) if _toon else 1.0
_n = _hull(_toon)
scene.view_settings.view_transform = "Standard"
print("CARTOON look: %d toon materials, key %.2f, %d outlined objects" % (len(_toon), _key, _n))
