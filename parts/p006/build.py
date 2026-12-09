"""Cinder Forge Anvil Chamber (p006) - Blender 5.3 build script.

Blackened basalt smithy with N/S/E/W pointed-arch portals, a glowing coal hearth under a
brick hood and chimney, a cast-iron bellows trestle, a quenched steel anvil on an oak stump,
a stone quench trough, oak roof trusses and a slate hip roof.

Blender frame: metres, Z up, centred on (0, 0), base on Z = 0. +Y is north, +X is east.
All PBR maps are baked with Cycles from tileable (4D torus-mapped) procedural shaders.
"""
import math
import bpy
import bmesh
from mathutils import Matrix, Vector

TAU = 2.0 * math.pi
FLOOR = 1.0
W_IN, W_OUT, W_TOP = 10.4, 12.2, 12.6
HALF, SPR, RAD = 2.85, 4.8, 4.6
CEN = RAD - HALF
TH_MAX = math.acos(CEN / RAD)
ROOF_EAVE, ROOF_Z0, ROOF_PITCH, ROOF_T = 12.35, 12.62, 0.55, 0.3
I4 = Matrix.Identity(4)


# ----------------------------------------------------------------------------- scene

def clear_scene():
    for coll in (bpy.data.objects, bpy.data.meshes, bpy.data.materials, bpy.data.images):
        for item in list(coll):
            coll.remove(item)


# ----------------------------------------------------------------------------- baking

def _node(nt, kind, **props):
    n = nt.nodes.new(kind)
    for k, v in props.items():
        if k in n.inputs:
            n.inputs[k].default_value = v
    return n


def _math(nt, op, a, b=None, clamp=False):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    n.use_clamp = clamp
    for i, v in enumerate((a, b)):
        if v is None:
            continue
        if isinstance(v, (int, float)):
            n.inputs[i].default_value = float(v)
        else:
            nt.links.new(v, n.inputs[i])
    return n.outputs[0]


def _mix(nt, fac, a, b, blend="MIX"):
    n = nt.nodes.new("ShaderNodeMix")
    n.data_type = "RGBA"
    n.blend_type = blend
    ins = {s.identifier: s for s in n.inputs}
    for key, v in (("Factor_Float", fac), ("A_Color", a), ("B_Color", b)):
        if isinstance(v, (int, float)):
            ins[key].default_value = float(v)
        elif isinstance(v, tuple):
            ins[key].default_value = (*v, 1.0)
        else:
            nt.links.new(v, ins[key])
    return next(s for s in n.outputs if s.identifier == "Result_Color")


def _torus(nt, uv, cu, cv):
    """Map UV to a 4D torus so noise tiles seamlessly with cu x cv cells per tile."""
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(uv, sep.inputs[0])
    au = _math(nt, "MULTIPLY", sep.outputs[0], TAU)
    av = _math(nt, "MULTIPLY", sep.outputs[1], TAU)
    ru, rv = cu / TAU, cv / TAU
    comb = nt.nodes.new("ShaderNodeCombineXYZ")
    nt.links.new(_math(nt, "MULTIPLY", _math(nt, "COSINE", au), ru), comb.inputs[0])
    nt.links.new(_math(nt, "MULTIPLY", _math(nt, "SINE", au), ru), comb.inputs[1])
    nt.links.new(_math(nt, "MULTIPLY", _math(nt, "COSINE", av), rv), comb.inputs[2])
    w = _math(nt, "MULTIPLY", _math(nt, "SINE", av), rv)
    return comb.outputs[0], w


def _noise(nt, uv, cu, cv, detail=4.0, rough=0.55, distort=0.0):
    vec, w = _torus(nt, uv, cu, cv)
    n = nt.nodes.new("ShaderNodeTexNoise")
    n.noise_dimensions = "4D"
    nt.links.new(vec, n.inputs["Vector"])
    nt.links.new(w, n.inputs["W"])
    n.inputs["Scale"].default_value = 1.0
    n.inputs["Detail"].default_value = detail
    n.inputs["Roughness"].default_value = rough
    n.inputs["Distortion"].default_value = distort
    return n.outputs["Fac"]


def _voronoi(nt, uv, cells, feature="F1"):
    vec, w = _torus(nt, uv, cells, cells)
    n = nt.nodes.new("ShaderNodeTexVoronoi")
    n.voronoi_dimensions = "4D"
    n.feature = feature
    nt.links.new(vec, n.inputs["Vector"])
    nt.links.new(w, n.inputs["W"])
    n.inputs["Scale"].default_value = 1.0
    return n


def _brick(nt, uv, cols, rows, mortar, smooth=0.1):
    n = nt.nodes.new("ShaderNodeTexBrick")
    n.offset = 0.5
    n.offset_frequency = 2
    nt.links.new(uv, n.inputs["Vector"])
    n.inputs["Color1"].default_value = (0.0, 0.0, 0.0, 1.0)
    n.inputs["Color2"].default_value = (1.0, 1.0, 1.0, 1.0)
    n.inputs["Mortar"].default_value = (0.0, 0.0, 0.0, 1.0)
    n.inputs["Scale"].default_value = 1.0
    n.inputs["Mortar Size"].default_value = mortar
    n.inputs["Mortar Smooth"].default_value = smooth
    n.inputs["Bias"].default_value = 0.0
    n.inputs["Brick Width"].default_value = 1.0 / cols
    n.inputs["Row Height"].default_value = 1.0 / rows
    return n


def _channels(kind, nt, uv):
    """Return (albedo colour socket, roughness, metallic, height, emission colour or None)."""
    em = None
    if kind in ("ashlar", "brick", "slate", "lime"):
        cols, rows, mortar, base, var, mort_col, r0, soot = {
            "ashlar": (3, 6, 0.011, (0.030, 0.031, 0.034), 0.75, (0.070, 0.066, 0.062), 0.80, 0.75),
            "brick": (6, 16, 0.016, (0.215, 0.064, 0.034), 0.55, (0.120, 0.108, 0.094), 0.84, 0.60),
            "slate": (5, 10, 0.012, (0.040, 0.050, 0.064), 0.40, (0.010, 0.011, 0.013), 0.60, 0.25),
            "lime": (2, 4, 0.010, (0.290, 0.250, 0.195), 0.30, (0.180, 0.160, 0.135), 0.82, 0.70),
        }[kind]
        b = _brick(nt, uv, cols, rows, mortar)
        per = b.outputs["Color"]
        mort = b.outputs["Fac"]
        grain = _noise(nt, uv, 24, 24, 6.0, 0.6)
        grime = _noise(nt, uv, 3, 3, 3.0, 0.5)
        streak = _noise(nt, uv, 10, 2, 4.0, 0.6)
        shade = _math(nt, "ADD", _math(nt, "MULTIPLY", _math(nt, "SUBTRACT", per, 0.5), var), 0.9)
        shade = _math(nt, "ADD", shade, _math(nt, "MULTIPLY", _math(nt, "SUBTRACT", grain, 0.5), 0.5))
        soot_mask = _math(nt, "MULTIPLY", _math(nt, "SUBTRACT", streak, 0.35), 2.0, True)
        dirt = _math(nt, "SUBTRACT", 1.0, _math(nt, "MULTIPLY", soot_mask, soot))
        col = _mix(nt, shade, (0.0, 0.0, 0.0), base)
        col = _mix(nt, dirt, (0.0, 0.0, 0.0), col)
        col = _mix(nt, _math(nt, "MULTIPLY", grime, 0.5), col, _mix(nt, 0.55, (0.0, 0.0, 0.0), col))
        col = _mix(nt, mort, col, mort_col)
        rough = _math(nt, "ADD", r0, _math(nt, "MULTIPLY", _math(nt, "SUBTRACT", grain, 0.5), 0.25))
        rough = _math(nt, "ADD", rough, _math(nt, "MULTIPLY", mort, 0.12), True)
        metal = 0.0
        if kind == "slate":
            sep = nt.nodes.new("ShaderNodeSeparateXYZ")
            nt.links.new(uv, sep.inputs[0])
            ramp = _math(nt, "FRACT", _math(nt, "MULTIPLY", sep.outputs[1], float(rows)))
            height = _math(nt, "SUBTRACT", _math(nt, "MULTIPLY", ramp, 0.7), _math(nt, "MULTIPLY", mort, 0.8))
        else:
            height = _math(nt, "ADD", _math(nt, "MULTIPLY", grain, 0.35),
                           _math(nt, "MULTIPLY", _math(nt, "SUBTRACT", 1.0, mort), 0.75))
        return col, rough, metal, height, em
    if kind == "flag":
        v = _voronoi(nt, uv, 5, "DISTANCE_TO_EDGE")
        v2 = _voronoi(nt, uv, 5, "F1")
        joint = _math(nt, "SUBTRACT", 1.0, _math(nt, "MULTIPLY", v.outputs["Distance"], 16.0, True))
        grain = _noise(nt, uv, 20, 20, 6.0, 0.6)
        per = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(v2.outputs["Color"], per.inputs[0])
        shade = _math(nt, "ADD", 0.78, _math(nt, "MULTIPLY", per.outputs[0], 0.35))
        shade = _math(nt, "ADD", shade, _math(nt, "MULTIPLY", _math(nt, "SUBTRACT", grain, 0.5), 0.5))
        col = _mix(nt, shade, (0.0, 0.0, 0.0), (0.062, 0.060, 0.057))
        col = _mix(nt, joint, col, (0.018, 0.017, 0.016))
        wear = _math(nt, "MULTIPLY", v.outputs["Distance"], 6.0, True)
        rough = _math(nt, "SUBTRACT", 0.9, _math(nt, "MULTIPLY", wear, 0.22))
        height = _math(nt, "SUBTRACT", _math(nt, "MULTIPLY", grain, 0.3), joint)
        return col, rough, 0.0, height, em
    if kind in ("iron", "steel"):
        rust_n = _noise(nt, uv, 5, 5, 6.0, 0.62, 0.3)
        pit = _noise(nt, uv, 40, 40, 4.0, 0.6)
        scratch = _noise(nt, uv, 60, 3, 3.0, 0.5)
        if kind == "iron":
            rust = _math(nt, "MULTIPLY", _math(nt, "SUBTRACT", rust_n, 0.55), 7.0, True)
            base = _mix(nt, _math(nt, "ADD", 0.75, _math(nt, "MULTIPLY", pit, 0.5)), (0.0, 0.0, 0.0), (0.040, 0.040, 0.043))
            col = _mix(nt, rust, base, (0.105, 0.042, 0.018))
            rough = _math(nt, "ADD", _math(nt, "ADD", 0.42, _math(nt, "MULTIPLY", pit, 0.2)), _math(nt, "MULTIPLY", rust, 0.35), True)
            metal = _math(nt, "SUBTRACT", 0.95, _math(nt, "MULTIPLY", rust, 0.8))
            height = _math(nt, "ADD", _math(nt, "MULTIPLY", pit, 0.5), _math(nt, "MULTIPLY", rust, 0.4))
        else:
            temper = _mix(nt, rust_n, (0.30, 0.31, 0.33), (0.36, 0.33, 0.30))
            col = _mix(nt, _math(nt, "ADD", 0.85, _math(nt, "MULTIPLY", scratch, 0.3)), (0.0, 0.0, 0.0), temper)
            rough = _math(nt, "ADD", 0.16, _math(nt, "MULTIPLY", scratch, 0.16))
            metal = 1.0
            height = _math(nt, "MULTIPLY", scratch, 0.3)
        return col, rough, metal, height, em
    if kind in ("oak", "leather"):
        warp = _noise(nt, uv, 3, 6, 3.0, 0.5)
        grain = _noise(nt, uv, 40, 40, 5.0, 0.6)
        if kind == "oak":
            sep = nt.nodes.new("ShaderNodeSeparateXYZ")
            nt.links.new(uv, sep.inputs[0])
            ring = _math(nt, "ADD", _math(nt, "MULTIPLY", sep.outputs[0], 18.0), _math(nt, "MULTIPLY", warp, 4.0))
            ring = _math(nt, "ADD", 0.5, _math(nt, "MULTIPLY", _math(nt, "SINE", _math(nt, "MULTIPLY", ring, TAU)), 0.5))
            plank = _math(nt, "LESS_THAN", _math(nt, "FRACT", _math(nt, "MULTIPLY", sep.outputs[0], 3.0)), 0.02)
            shade = _math(nt, "ADD", 0.72, _math(nt, "MULTIPLY", ring, 0.35))
            shade = _math(nt, "SUBTRACT", shade, _math(nt, "MULTIPLY", plank, 0.5))
            col = _mix(nt, shade, (0.0, 0.0, 0.0), (0.105, 0.050, 0.022))
            col = _mix(nt, _math(nt, "MULTIPLY", grain, 0.3), col, (0.03, 0.018, 0.010))
            rough = _math(nt, "ADD", 0.52, _math(nt, "MULTIPLY", ring, 0.18))
            height = _math(nt, "SUBTRACT", _math(nt, "MULTIPLY", ring, 0.4), _math(nt, "MULTIPLY", plank, 0.8))
        else:
            wrink = _noise(nt, uv, 14, 14, 8.0, 0.7, 0.4)
            col = _mix(nt, _math(nt, "ADD", 0.7, _math(nt, "MULTIPLY", wrink, 0.6)), (0.0, 0.0, 0.0), (0.072, 0.036, 0.018))
            rough = _math(nt, "ADD", 0.55, _math(nt, "MULTIPLY", wrink, 0.25))
            height = _math(nt, "ADD", wrink, _math(nt, "MULTIPLY", grain, 0.2))
        return col, rough, 0.0, height, em
    # glowing coals
    v = _voronoi(nt, uv, 9, "DISTANCE_TO_EDGE")
    v2 = _voronoi(nt, uv, 9, "F1")
    per = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(v2.outputs["Color"], per.inputs[0])
    crack = _math(nt, "SUBTRACT", 1.0, _math(nt, "MULTIPLY", v.outputs["Distance"], 9.0, True))
    hot = _math(nt, "MULTIPLY", _math(nt, "SUBTRACT", per.outputs[0], 0.62), 4.0, True)
    glow = _math(nt, "MAXIMUM", crack, hot)
    ash = _noise(nt, uv, 6, 6, 4.0, 0.6)
    col = _mix(nt, _math(nt, "MULTIPLY", _math(nt, "SUBTRACT", ash, 0.45), 3.0, True), (0.018, 0.016, 0.015), (0.16, 0.15, 0.14))
    col = _mix(nt, glow, col, (0.30, 0.09, 0.02))
    em = _mix(nt, glow, (0.0, 0.0, 0.0), (1.0, 0.36, 0.07))
    rough = _math(nt, "ADD", 0.7, _math(nt, "MULTIPLY", ash, 0.25))
    height = _math(nt, "SUBTRACT", 1.0, crack)
    return col, rough, 0.0, height, em


def _new_image(name, size, data):
    img = bpy.data.images.new(name, width=size, height=size, alpha=False)
    img.colorspace_settings.name = "Non-Color" if data else "sRGB"
    return img


def bake_set(name, kind, size=256, normal_strength=1.0, want_normal=True, want_mr=True):
    """Bake tileable albedo / roughness-metal / normal (and emission) maps with Cycles."""
    scene = bpy.context.scene
    card = bpy.data.objects["BakeCard"]
    mat = bpy.data.materials.new(f"bake_{name}")
    if hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    uv = tc.outputs["UV"]
    col, rough, metal, height, em = _channels(kind, nt, uv)
    emit = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(emit.outputs[0], out.inputs["Surface"])
    target = nt.nodes.new("ShaderNodeTexImage")
    nt.nodes.active = target
    card.data.materials.clear()
    card.data.materials.append(mat)
    bpy.context.view_layer.objects.active = card
    card.select_set(True)

    def run(src, img, btype="EMIT"):
        target.image = img
        if src is not None:
            if isinstance(src, (int, float)):
                for l in list(emit.inputs["Color"].links):
                    nt.links.remove(l)
                emit.inputs["Color"].default_value = (float(src), float(src), float(src), 1.0)
            else:
                nt.links.new(src, emit.inputs["Color"])
        bpy.ops.object.bake(type=btype, margin=0, use_clear=True, normal_space="TANGENT")
        img.pack()
        return img

    albedo = run(col, _new_image(f"{name}_BaseColor", size, False))
    result = {"albedo": albedo}
    if want_mr:
        r_img = run(rough, _new_image(f"{name}_tmpR", size, True))
        m_img = run(metal, _new_image(f"{name}_tmpM", size, True))
        rp, mp = list(r_img.pixels), list(m_img.pixels)
        mr = [1.0] * len(rp)
        mr[1::4] = rp[0::4]
        mr[2::4] = mp[0::4]
        mr_img = _new_image(f"{name}_MetalRough", size, True)
        mr_img.pixels.foreach_set(mr)
        mr_img.pack()
        bpy.data.images.remove(r_img)
        bpy.data.images.remove(m_img)
        result["mr"] = mr_img
    if em is not None:
        result["emit"] = run(em, _new_image(f"{name}_Emission", size, False))
    if want_normal:
        bsdf = nt.nodes.new("ShaderNodeBsdfDiffuse")
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = normal_strength
        bump.inputs["Distance"].default_value = 0.02
        nt.links.new(height, bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
        nt.links.new(bsdf.outputs[0], out.inputs["Surface"])
        result["normal"] = run(None, _new_image(f"{name}_Normal", size, True), "NORMAL")
    bpy.data.materials.remove(mat)
    return result


def pbr_material(name, maps, rough=0.6, metal=0.0, emit_strength=0.0, normal_scale=1.0):
    mat = bpy.data.materials.new(name)
    if hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    ta = nt.nodes.new("ShaderNodeTexImage")
    ta.image = maps["albedo"]
    nt.links.new(ta.outputs["Color"], bsdf.inputs["Base Color"])
    if "mr" in maps:
        tm = nt.nodes.new("ShaderNodeTexImage")
        tm.image = maps["mr"]
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(tm.outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    else:
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
    if "normal" in maps:
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = maps["normal"]
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = normal_scale
        nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    if "emit" in maps:
        te = nt.nodes.new("ShaderNodeTexImage")
        te.image = maps["emit"]
        nt.links.new(te.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = emit_strength
    return mat


def glow_material(name, color, strength, base=None):
    mat = bpy.data.materials.new(name)
    if hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*(base or color), 1.0)
    bsdf.inputs["Roughness"].default_value = 0.2
    bsdf.inputs["Emission Color"].default_value = (*color, 1.0)
    bsdf.inputs["Emission Strength"].default_value = strength
    return mat


def make_bake_card():
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 4
    bm = bmesh.new()
    vs = [bm.verts.new(p) for p in ((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0))]
    f = bm.faces.new(vs)
    uvl = bm.loops.layers.uv.verify()
    for loop in f.loops:
        loop[uvl].uv = (loop.vert.co.x, loop.vert.co.y)
    me = bpy.data.meshes.new("BakeCard")
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new("BakeCard", me)
    scene.collection.objects.link(ob)
    return ob


# ----------------------------------------------------------------------------- geometry

def P(M, x, y, z):
    return M @ Vector((x, y, z))


def ring_faces(bm, a, b, closed=True):
    n = len(a)
    for i in range(n if closed else n - 1):
        j = (i + 1) % n
        bm.faces.new((a[i], a[j], b[j], b[i]))


def box(bm, M, x0, x1, y0, y1, z0, z1, bev=0.0):
    m = M @ Matrix.Translation(((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)) @ Matrix.Diagonal(
        (abs(x1 - x0), abs(y1 - y0), abs(z1 - z0), 1.0))
    verts = bmesh.ops.create_cube(bm, size=1.0, matrix=m)["verts"]
    if bev > 0.0:
        edges = list({e for v in verts for e in v.link_edges})
        bmesh.ops.bevel(bm, geom=edges, offset=bev, segments=1, affect="EDGES")


def prism(bm, M, poly, a0, a1, axis="y"):
    """Extrude a 2D polygon. axis 'y': poly is (x, z); axis 'x': poly is (y, z); axis 'z': poly is (x, y)."""
    def co(p, a):
        if axis == "y":
            return P(M, p[0], a, p[1])
        if axis == "x":
            return P(M, a, p[0], p[1])
        return P(M, p[0], p[1], a)
    f = [bm.verts.new(co(p, a0)) for p in poly]
    b = [bm.verts.new(co(p, a1)) for p in poly]
    bm.faces.new(list(reversed(f)))
    bm.faces.new(b)
    ring_faces(bm, f, b)


def frustum(bm, M, cx, cy, z0, z1, hx0, hy0, hx1, hy1):
    a = [bm.verts.new(P(M, cx + sx * hx0, cy + sy * hy0, z0)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    b = [bm.verts.new(P(M, cx + sx * hx1, cy + sy * hy1, z1)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    bm.faces.new(list(reversed(a)))
    if hx1 > 1e-4:
        bm.faces.new(b)
        ring_faces(bm, a, b)
    else:
        apex = bm.verts.new(P(M, cx, cy, z1))
        for i in range(4):
            bm.faces.new((a[i], a[(i + 1) % 4], apex))


def shell(bm, M, cx, cy, z0, z1, hx0, hy0, hx1, hy1, t):
    """Open-ended thick rectangular frustum shell (hoods, roofs)."""
    def ring(z, hx, hy):
        return [bm.verts.new(P(M, cx + sx * hx, cy + sy * hy, z)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    oa, ob = ring(z0, hx0, hy0), ring(z1, hx1, hy1)
    ia, ib = ring(z0, hx0 - t, hy0 - t), ring(z1, hx1 - t, hy1 - t)
    ring_faces(bm, oa, ob)
    ring_faces(bm, ib, ia)
    ring_faces(bm, ia, oa)
    ring_faces(bm, ob, ib)


def frame(p0, p1):
    v0, v1 = Vector(p0), Vector(p1)
    za = (v1 - v0).normalized()
    up = Vector((0.0, 0.0, 1.0)) if abs(za.z) < 0.9 else Vector((1.0, 0.0, 0.0))
    xa = up.cross(za).normalized()
    return v0, v1, xa, za.cross(xa).normalized()


def cyl(bm, M, p0, p1, r0, r1, segs=12, caps=True):
    v0, v1, xa, ya = frame(p0, p1)
    ra, rb = [], []
    for i in range(segs):
        ang = TAU * i / segs
        d = xa * math.cos(ang) + ya * math.sin(ang)
        ra.append(bm.verts.new(M @ (v0 + d * r0)))
        rb.append(bm.verts.new(M @ (v1 + d * max(r1, 1e-3))))
    if caps:
        bm.faces.new(list(reversed(ra)))
        bm.faces.new(rb)
    ring_faces(bm, ra, rb)


def tube(bm, M, pts, r, segs=8):
    rings = []
    n = len(pts)
    for i, p in enumerate(pts):
        p = Vector(p)
        a = Vector(pts[max(i - 1, 0)])
        b = Vector(pts[min(i + 1, n - 1)])
        tan = (b - a).normalized()
        up = Vector((0.0, 0.0, 1.0)) if abs(tan.z) < 0.9 else Vector((1.0, 0.0, 0.0))
        xa = up.cross(tan).normalized()
        ya = tan.cross(xa).normalized()
        rings.append([bm.verts.new(M @ (p + (xa * math.cos(TAU * k / segs) + ya * math.sin(TAU * k / segs)) * r))
                      for k in range(segs)])
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])
    for i in range(n - 1):
        ring_faces(bm, rings[i], rings[i + 1])


def beam(bm, M, pts, hw, hh, side=None):
    """Rectangular section swept along pts; side fixes the width axis (else horizontal)."""
    rings = []
    n = len(pts)
    for i, p in enumerate(pts):
        p = Vector(p)
        tan = (Vector(pts[min(i + 1, n - 1)]) - Vector(pts[max(i - 1, 0)])).normalized()
        if side is not None:
            s = Vector(side).normalized()
        else:
            ref = Vector((0.0, 0.0, 1.0)) if abs(tan.z) < 0.95 else Vector((1.0, 0.0, 0.0))
            s = tan.cross(ref).normalized()
        u = s.cross(tan).normalized()
        rings.append([bm.verts.new(M @ (p + s * a * hw + u * b * hh)) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])
    for i in range(n - 1):
        ring_faces(bm, rings[i], rings[i + 1])


def ball(bm, M, c, r, subd=2):
    bmesh.ops.create_icosphere(bm, subdivisions=subd, radius=r, matrix=M @ Matrix.Translation(c))


def arch_pt(t, off=0.0):
    """Two-centred pointed arch; t 0 = west springing, 0.5 = apex, 1 = east springing."""
    if t <= 0.5:
        th = TH_MAX * (t / 0.5)
        nx, nz = -math.cos(th), math.sin(th)
        x = CEN + RAD * nx
    else:
        th = TH_MAX * ((1.0 - t) / 0.5)
        nx, nz = math.cos(th), math.sin(th)
        x = -CEN + RAD * nx
    return (x + off * nx, SPR + RAD * nz + off * nz)


def roof_z(x, y):
    return ROOF_Z0 + ROOF_PITCH * (ROOF_EAVE - max(abs(x), abs(y)))


# ----------------------------------------------------------------------------- chamber parts

def wall_side(B, M):
    """One wall (local +Y outward) with a pointed-arch portal; M rotates it into place."""
    wall, trim, iron, glow = B["wall"], B["trim"], B["iron"], B["glow"]
    f0 = FLOOR - 0.02
    poly = [(-9.5, f0), (-HALF, f0)] + [arch_pt(i / 24.0) for i in range(25)] + \
           [(HALF, f0), (9.5, f0), (9.5, W_TOP), (-9.5, W_TOP)]
    prism(wall, M, poly, W_IN, W_OUT)
    # voussoirs + keystone (weathered limestone)
    n, gap = 15, 0.004
    for i in range(n):
        t0, t1 = i / n, (i + 1) / n
        if i == n // 2:
            pts = [arch_pt(t0 + gap, -0.03), arch_pt(0.5, -0.03), arch_pt(t1 - gap, -0.03),
                   arch_pt(t1 - gap, 0.86), (0.0, arch_pt(0.5, 0.0)[1] + 1.02), arch_pt(t0 + gap, 0.86)]
            prism(trim, M, pts, W_IN - 0.2, W_OUT + 0.2)
            continue
        tm = (t0 + t1) / 2
        pts = [arch_pt(t0 + gap, -0.03), arch_pt(tm, -0.03), arch_pt(t1 - gap, -0.03),
               arch_pt(t1 - gap, 0.62), arch_pt(tm, 0.62), arch_pt(t0 + gap, 0.62)]
        prism(trim, M, pts, W_IN - 0.12, W_OUT + 0.12)
    # hood mould with label stops
    hp = [(x, W_OUT + 0.08, z) for x, z in (arch_pt(i / 20.0, 0.80) for i in range(21))]
    beam(trim, M, hp, 0.13, 0.085, side=(0.0, 1.0, 0.0))
    for s in (-1, 1):
        box(trim, M, s * 3.52, s * 3.86, W_OUT - 0.05, W_OUT + 0.24, SPR - 0.55, SPR + 0.08, 0.02)
    # jamb quoins and impost blocks
    for s in (-1, 1):
        for k in range(5):
            z0 = FLOOR + k * 0.76
            x1 = 3.75 if k % 2 == 0 else 3.35
            box(trim, M, s * 2.82, s * x1, W_IN - 0.1, W_OUT + 0.1, z0, z0 + 0.745, 0.02)
        box(trim, M, s * 2.74, s * 3.62, W_IN - 0.16, W_OUT + 0.16, SPR - 0.2, SPR + 0.02, 0.03)
    # battered plinth course, string course and cornice
    for s in (-1, 1):
        prism(wall, M, [(W_OUT - 0.25, FLOOR - 0.02), (W_OUT + 0.38, FLOOR - 0.02), (W_OUT, FLOOR + 1.45),
                        (W_OUT - 0.25, FLOOR + 1.45)], s * 9.45, s * 3.78, "x")
    prism(trim, M, [(W_OUT - 0.1, 10.28), (W_OUT + 0.2, 10.33), (W_OUT + 0.2, 10.5), (W_OUT - 0.1, 10.6)], -9.45, 9.45, "x")
    prism(trim, M, [(W_OUT - 0.2, 12.1), (W_OUT + 0.18, 12.2), (W_OUT + 0.4, 12.45), (W_OUT + 0.4, 12.78),
                    (W_OUT - 0.2, 12.78)], -9.45, 9.45, "x")
    # iron wall anchors and portal lanterns
    for s in (-1, 1):
        for ax in (6.2, 8.4):
            x = s * ax
            box(iron, M, x - 0.05, x + 0.05, W_OUT - 0.05, W_OUT + 0.07, 10.85, 11.95, 0.0)
            beam(iron, M, [(x - 0.32, W_OUT + 0.06, 11.62), (x, W_OUT + 0.06, 11.4), (x + 0.32, W_OUT + 0.06, 11.18)],
                 0.035, 0.035, side=(0.0, 1.0, 0.0))
        lx = s * 4.55
        cyl(iron, M, (lx, W_OUT - 0.05, 7.55), (lx, W_OUT + 0.72, 7.55), 0.045, 0.045, 6)
        box(iron, M, lx - 0.14, lx + 0.14, W_OUT - 0.04, W_OUT + 0.03, 7.25, 7.85, 0.0)
        cy = W_OUT + 0.72
        cyl(iron, M, (lx, cy, 7.6), (lx, cy, 7.12), 0.03, 0.03, 6)
        frustum(iron, M, lx, cy, 7.08, 7.42, 0.24, 0.24, 0.0, 0.0)
        box(iron, M, lx - 0.2, lx + 0.2, cy - 0.2, cy + 0.2, 6.38, 6.46, 0.0)
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            cyl(iron, M, (lx + sx * 0.17, cy + sy * 0.17, 6.42), (lx + sx * 0.17, cy + sy * 0.17, 7.12), 0.022, 0.022, 4)
        box(glow, M, lx - 0.16, lx + 0.16, cy - 0.16, cy + 0.16, 6.44, 7.1, 0.0)
    # interior torch sconces flanking the portal
    for s in (-1, 1):
        x = s * 5.2
        cyl(iron, M, (x, W_IN + 0.05, 5.0), (x, W_IN - 0.45, 5.3), 0.04, 0.04, 6)
        box(iron, M, x - 0.12, x + 0.12, W_IN - 0.04, W_IN + 0.04, 4.75, 5.25, 0.0)
        cyl(iron, M, (x, W_IN - 0.45, 5.22), (x, W_IN - 0.45, 5.44), 0.07, 0.17, 8)
        cyl(B["flame"], M, (x, W_IN - 0.45, 5.34), (x, W_IN - 0.45, 5.95), 0.13, 0.01, 8)
    # exterior steps down from the floor to the court
    box(wall, M, -3.7, 3.7, 12.75, 13.55, 0.0, 0.67, 0.03)
    box(wall, M, -3.9, 3.9, 13.5, 14.25, 0.0, 0.34, 0.03)
    box(trim, M, -2.8, 2.8, W_IN - 0.05, W_OUT + 0.05, FLOOR - 0.03, FLOOR + 0.07, 0.02)


def corner_tower(B, sx, sy):
    wall, trim, slate, iron, glow = B["wall"], B["trim"], B["slate"], B["iron"], B["glow"]
    cx, cy = sx * 11.0, sy * 11.0
    box(wall, I4, cx - 1.7, cx + 1.7, cy - 1.7, cy + 1.7, FLOOR - 0.02, 14.2, 0.06)
    frustum(wall, I4, cx, cy, FLOOR - 0.02, FLOOR + 1.3, 2.05, 2.05, 1.66, 1.66)
    for k in range(18):
        z0 = FLOOR + 1.3 + k * 0.7
        if z0 + 0.68 > 14.05:
            break
        a, b = (1.05, 0.55) if k % 2 == 0 else (0.55, 1.05)
        o, d = 1.78, 0.5
        L = [(o, o), (o - a, o), (o - a, o - d), (o - d, o - d), (o - d, o - b), (o, o - b)]
        poly = [(cx + sx * u, cy + sy * v) for u, v in L]
        if sx * sy < 0:
            poly.reverse()
        prism(trim, I4, poly, z0, z0 + 0.68, "z")
    frustum(trim, I4, cx, cy, 13.95, 14.35, 1.66, 1.66, 1.98, 1.98)
    box(trim, I4, cx - 1.98, cx + 1.98, cy - 1.98, cy + 1.98, 14.33, 14.52, 0.03)
    frustum(slate, I4, cx, cy, 14.5, 16.7, 1.9, 1.9, 0.0, 0.0)
    cyl(iron, I4, (cx, cy, 16.4), (cx, cy, 17.5), 0.08, 0.02, 8)
    ball(iron, I4, (cx, cy, 16.95), 0.13, 1)
    # glowing lancet windows on the two outward faces
    for axis in ("x", "y"):
        out = (cx + sx * 1.7) if axis == "x" else (cy + sy * 1.7)
        along = cy if axis == "x" else cx
        sgn = sx if axis == "x" else sy
        lan = [(along - 0.34, 7.3), (along + 0.34, 7.3), (along + 0.34, 8.6), (along, 9.15), (along - 0.34, 8.6)]
        sur = [(along - 0.62, 7.05), (along + 0.62, 7.05), (along + 0.62, 8.62), (along, 9.55), (along - 0.62, 8.62)]
        if axis == "x":
            prism(trim, I4, sur, out - sgn * 0.05, out + sgn * 0.1, "x")
            prism(glow, I4, lan, out - sgn * 0.09, out + sgn * 0.13, "x")
            box(iron, I4, out + sgn * 0.1, out + sgn * 0.16, along - 0.025, along + 0.025, 7.3, 9.0, 0.0)
        else:
            sur2 = [(p[0], p[1]) for p in sur]
            lan2 = [(p[0], p[1]) for p in lan]
            prism(trim, I4, sur2, out - sgn * 0.05, out + sgn * 0.1, "y")
            prism(glow, I4, lan2, out - sgn * 0.09, out + sgn * 0.13, "y")
            box(iron, I4, along - 0.025, along + 0.025, out + sgn * 0.1, out + sgn * 0.16, 7.3, 9.0, 0.0)


def roof_and_chimney(B):
    slate, brick, trim, iron = B["slate"], B["brick"], B["trim"], B["iron"]
    for sx, sy in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
        hip = []
        for i in range(13):
            h = ROOF_EAVE + (1.75 - ROOF_EAVE) * i / 12.0
            hip.append((sx * h, sy * h, roof_z(h, h) + 0.06))
        tube(iron, I4, hip, 0.11, 6)
    # chimney stack, bands, corbelled crown and iron rain cap
    box(brick, I4, -1.8, 1.8, -1.8, 1.8, 9.35, 20.6, 0.03)
    frustum(trim, I4, 0.0, 0.0, 18.2, 18.5, 1.86, 1.86, 1.98, 1.98)
    box(trim, I4, -1.98, 1.98, -1.98, 1.98, 18.48, 18.62, 0.02)
    frustum(trim, I4, 0.0, 0.0, 20.4, 20.75, 1.86, 1.86, 2.12, 2.12)
    box(trim, I4, -2.12, 2.12, -2.12, 2.12, 20.73, 20.95, 0.03)
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        cyl(iron, I4, (sx * 1.7, sy * 1.7, 20.9), (sx * 1.7, sy * 1.7, 21.75), 0.08, 0.08, 6)
    box(iron, I4, -1.95, 1.95, -1.95, 1.95, 21.7, 21.8, 0.0)
    frustum(iron, I4, 0.0, 0.0, 21.78, 22.55, 1.95, 1.95, 0.0, 0.0)
    cyl(iron, I4, (0, 0, 22.4), (0, 0, 23.1), 0.06, 0.015, 6)
    # smoke louvre dormers on the east and west slopes
    for s in (-1, 1):
        x0, x1 = s * 7.2, s * 9.0
        zb = roof_z(9.0, 0.0) - 0.4
        ztop = roof_z(7.2, 0.0) + 1.1
        box(B["wall"], I4, min(x0, x1), max(x0, x1), -1.0, 1.0, zb, ztop - 0.5, 0.03)
        prism(slate, I4, [(-1.25, ztop - 0.55), (1.25, ztop - 0.55), (0.0, ztop + 0.35)], min(x0, x1) - 0.15, max(x0, x1) + 0.25, "x")
        xf = x1 + s * 0.02
        for k in range(4):
            z = zb + 0.55 + k * 0.3
            beam(iron, I4, [(xf, -0.85, z), (xf, 0.85, z)], 0.12, 0.025, side=(1.0, 0.0, 0.25 * s))


def build_roof_solid(B):
    """Solid hip roof annulus: outer slope faces, inner soffit 0.3 m lower, eave and collar bands."""
    bm = B["slate"]
    def ring(h, dz):
        return [bm.verts.new((sx * h, sy * h, roof_z(h, 0.0) - dz)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    oa, ob = ring(ROOF_EAVE, 0.0), ring(1.72, 0.0)
    ia, ib = ring(ROOF_EAVE - 0.02, ROOF_T), ring(1.72, ROOF_T)
    ring_faces(bm, oa, ob)
    ring_faces(bm, ib, ia)
    ring_faces(bm, ia, oa)
    ring_faces(bm, ob, ib)


def hearth_and_hood(B):
    brick, flag, coal, iron = B["brick"], B["flag"], B["coal"], B["iron"]
    box(brick, I4, -3.0, 3.0, -2.3, 2.3, FLOOR - 0.02, 2.05, 0.04)
    frustum(flag, I4, 0.0, 0.0, 2.0, 2.26, 3.22, 2.52, 3.1, 2.4)
    # coal bed heightfield (closed solid)
    nx, ny, ex, ey = 16, 11, 2.2, 1.45
    top = []
    for j in range(ny + 1):
        row = []
        for i in range(nx + 1):
            x = -ex + 2 * ex * i / nx
            y = -ey + 2 * ey * j / ny
            q = max(0.0, 1.0 - (x / 2.3) ** 2 - (y / 1.55) ** 2)
            jitter = 0.05 * math.sin(x * 7.3 + y * 3.1) * math.cos(y * 6.7 - x * 2.3)
            z = 2.2 + 0.5 * q ** 0.75 + (jitter if 0 < i < nx and 0 < j < ny else 0.0)
            row.append(coal.verts.new((x, y, z)))
        top.append(row)
    for j in range(ny):
        for i in range(nx):
            coal.faces.new((top[j][i], top[j][i + 1], top[j + 1][i + 1], top[j + 1][i]))
    rim = [top[0][i] for i in range(nx)] + [top[j][nx] for j in range(ny)] + \
          [top[ny][i] for i in range(nx, 0, -1)] + [top[j][0] for j in range(ny, 0, -1)]
    low = [coal.verts.new((v.co.x, v.co.y, 2.12)) for v in rim]
    ring_faces(coal, low, rim)
    coal.faces.new(low)
    for a, b, c, d in ((-2.42, 2.42, -1.72, -1.56), (-2.42, 2.42, 1.56, 1.72), (-2.42, -2.26, -1.58, 1.58), (2.26, 2.42, -1.58, 1.58)):
        box(iron, I4, a, b, c, d, 2.2, 2.42, 0.015)
    # brick hood shell, iron band and four cast-iron columns
    shell(brick, I4, 0.0, 0.0, 6.0, 9.6, 4.3, 3.5, 1.85, 1.85, 0.26)
    shell(iron, I4, 0.0, 0.0, 5.92, 6.34, 4.36, 3.56, 4.3, 3.5, 0.32)
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        x, y = sx * 4.05, sy * 3.25
        box(iron, I4, x - 0.3, x + 0.3, y - 0.3, y + 0.3, FLOOR - 0.02, FLOOR + 0.28, 0.03)
        cyl(iron, I4, (x, y, FLOOR + 0.25), (x, y, 5.6), 0.17, 0.14, 12)
        frustum(iron, I4, x, y, 5.55, 6.05, 0.17, 0.17, 0.3, 0.3)
        for z in (FLOOR + 0.55, 3.4):
            cyl(iron, I4, (x, y, z), (x, y, z + 0.12), 0.2, 0.2, 12)
    # tuyere pipe from the bellows into the hearth wall
    tube(iron, I4, [(-5.75, 0.0, 2.92), (-4.6, 0.0, 2.7), (-3.6, 0.0, 1.9), (-2.85, 0.0, 1.75)], 0.12, 10)


def anvil_and_tools(B):
    steel, oak, iron = B["steel"], B["oak"], B["iron"]
    ax, ay = 0.3, -5.6
    cyl(oak, I4, (ax, ay, FLOOR - 0.02), (ax, ay, 1.86), 0.62, 0.56, 16)
    for z in (FLOOR + 0.12, 1.62):
        cyl(iron, I4, (ax, ay, z), (ax, ay, z + 0.09), 0.63, 0.6, 16)
    frustum(steel, I4, ax, ay, 1.84, 2.16, 0.5, 0.36, 0.34, 0.22)
    frustum(steel, I4, ax, ay, 2.14, 2.46, 0.34, 0.22, 0.26, 0.17)
    frustum(steel, I4, ax + 0.12, ay, 2.44, 2.62, 0.28, 0.17, 0.56, 0.21)
    box(steel, I4, ax - 0.44, ax + 0.72, ay - 0.21, ay + 0.21, 2.6, 2.8, 0.025)
    cyl(steel, I4, (ax - 0.42, ay, 2.66), (ax - 1.35, ay, 2.74), 0.19, 0.015, 14)
    # hammer resting on the face, tongs leaning on the hearth
    box(steel, I4, ax - 0.05, ax + 0.33, ay - 0.08, ay + 0.08, 2.79, 2.95, 0.02)
    cyl(oak, I4, (ax + 0.14, ay + 0.02, 2.87), (ax + 0.18, ay + 0.85, 2.84), 0.04, 0.035, 8)
    for dx in (-0.06, 0.06):
        tube(iron, I4, [(1.9 + dx, -3.6, FLOOR - 0.01), (2.1 + dx, -3.0, 1.2), (2.4 + dx * 1.5, -2.22, 1.95)], 0.03, 6)
    # quench trough (basalt) with dark water
    flag, water = B["flag"], B["water"]
    tx, ty = 5.6, -5.4
    box(flag, I4, tx - 1.45, tx + 1.45, ty - 0.65, ty + 0.65, FLOOR - 0.02, FLOOR + 0.12, 0.03)
    for a, b, c, d in ((-1.4, 1.4, -0.6, -0.42), (-1.4, 1.4, 0.42, 0.6), (-1.4, -1.22, -0.44, 0.44), (1.22, 1.4, -0.44, 0.44)):
        box(flag, I4, tx + a, tx + b, ty + c, ty + d, FLOOR + 0.1, FLOOR + 0.95, 0.02)
    box(water, I4, tx - 1.25, tx + 1.25, ty - 0.45, ty + 0.45, FLOOR + 0.1, FLOOR + 0.78, 0.0)
    # oak workbench with iron leg vice
    bx, by = 6.2, 6.4
    box(oak, I4, bx - 1.8, bx + 1.8, by - 0.6, by + 0.6, 2.12, 2.3, 0.03)
    box(oak, I4, bx - 1.6, bx + 1.6, by - 0.48, by + 0.48, 1.3, 1.4, 0.02)
    for sx in (-1.55, 1.55):
        for sy in (-0.45, 0.45):
            box(oak, I4, bx + sx - 0.1, bx + sx + 0.1, by + sy - 0.1, by + sy + 0.1, FLOOR - 0.02, 2.14, 0.015)
    box(iron, I4, bx - 1.25, bx - 0.95, by - 0.68, by - 0.5, FLOOR - 0.02, 2.55, 0.015)
    box(iron, I4, bx - 1.35, bx - 0.85, by - 0.72, by - 0.4, 2.28, 2.5, 0.015)
    cyl(iron, I4, (bx - 1.1, by - 0.95, 2.35), (bx - 1.1, by - 0.45, 2.35), 0.035, 0.035, 6)
    cyl(iron, I4, (bx - 1.45, by - 0.95, 2.35), (bx - 0.75, by - 0.95, 2.35), 0.03, 0.03, 6)
    # tool rack on the north-west wall
    box(oak, I4, -8.9, -4.4, W_IN - 0.3, W_IN + 0.05, 3.95, 4.2, 0.02)
    for k in range(6):
        x = -8.4 + k * 0.75
        cyl(iron, I4, (x, W_IN - 0.25, 4.07), (x, W_IN - 0.55, 4.12), 0.03, 0.03, 6)
        if k % 2 == 0:
            tube(iron, I4, [(x - 0.01, W_IN - 0.45, 4.1), (x - 0.1, W_IN - 0.5, 3.4), (x - 0.17, W_IN - 0.52, 2.75)], 0.025, 5)
            tube(iron, I4, [(x + 0.01, W_IN - 0.45, 4.1), (x + 0.1, W_IN - 0.5, 3.4), (x + 0.17, W_IN - 0.52, 2.75)], 0.025, 5)
        else:
            cyl(oak, I4, (x, W_IN - 0.5, 4.16), (x, W_IN - 0.5, 3.1), 0.035, 0.035, 6)
            box(steel, I4, x - 0.16, x + 0.16, W_IN - 0.58, W_IN - 0.42, 2.98, 3.14, 0.015)


def bellows(B):
    oak, leather, iron = B["oak"], B["leather"], B["iron"]
    cx, n = -7.2, 14

    def outline(scale):
        pts = []
        for i in range(n + 1):
            t = i / n
            hw = max(0.2, 0.98 * math.sin(math.pi * (0.16 + 0.84 * t)) ** 0.65) * scale
            pts.append((cx - 1.55 + 3.1 * t, hw))
        return [(u, h) for u, h in pts] + [(u, -h) for u, h in reversed(pts[1:-1])]

    def ztop(x):
        return 3.42 - 0.5 * (x - (cx - 1.55)) / 3.1

    ol = outline(1.0)
    prism(oak, I4, ol, 2.36, 2.48, "z")
    top_a = [oak.verts.new((x, y, ztop(x))) for x, y in ol]
    top_b = [oak.verts.new((x, y, ztop(x) + 0.12)) for x, y in ol]
    oak.faces.new(list(reversed(top_a)))
    oak.faces.new(top_b)
    ring_faces(oak, top_a, top_b)
    rings = []
    for f, sc in ((0.0, 0.95), (0.25, 1.06), (0.5, 0.97), (0.75, 1.06), (1.0, 0.95)):
        rings.append([leather.verts.new((x, y * sc, 2.44 + (ztop(x) + 0.04 - 2.44) * f)) for x, y in ol])
    for i in range(len(rings) - 1):
        ring_faces(leather, rings[i], rings[i + 1])
    leather.faces.new(list(reversed(rings[0])))
    leather.faces.new(rings[-1])
    # cast-iron trestle
    for u in (-0.95, 1.0):
        x = cx + u
        cyl(iron, I4, (x, -1.05, 2.3), (x, 1.05, 2.3), 0.08, 0.08, 8)
        for s in (-1, 1):
            cyl(iron, I4, (x, s * 1.2, FLOOR - 0.02), (x, s * 0.98, 2.36), 0.075, 0.06, 8)
            box(iron, I4, x - 0.16, x + 0.16, s * 1.2 - 0.16, s * 1.2 + 0.16, FLOOR - 0.02, FLOOR + 0.08, 0.0)
    cyl(iron, I4, (cx - 0.95, 1.1, 1.5), (cx + 1.0, 1.1, 1.5), 0.05, 0.05, 6)
    cyl(iron, I4, (cx - 0.95, -1.1, 1.5), (cx + 1.0, -1.1, 1.5), 0.05, 0.05, 6)
    # lever post, rocker arm, chain rod and handle
    px = cx - 2.1
    box(iron, I4, px - 0.25, px + 0.25, -0.25, 0.25, FLOOR - 0.02, FLOOR + 0.12, 0.02)
    cyl(iron, I4, (px, 0.0, FLOOR + 0.1), (px, 0.0, 4.75), 0.11, 0.09, 10)
    box(iron, I4, px - 0.16, px + 0.16, -0.16, 0.16, 4.6, 4.95, 0.02)
    beam(oak, I4, [(px - 1.6, 0.0, 5.05), (px, 0.0, 4.8), (cx + 0.6, 0.0, 4.32)], 0.09, 0.11)
    cyl(iron, I4, (cx - 0.4, 0.0, 4.5), (cx - 0.4, 0.0, ztop(cx - 0.4) + 0.08), 0.035, 0.035, 6)
    for k in range(5):
        z = 3.55 + k * 0.2
        cyl(iron, I4, (cx - 0.4, 0.0, z), (cx - 0.4, 0.0, z + 0.14), 0.07, 0.07, 6)
    cyl(oak, I4, (px - 1.55, -0.35, 5.04), (px - 1.55, 0.35, 5.04), 0.05, 0.05, 8)


def floor_and_trusses(B):
    flag, oak, iron = B["flag"], B["oak"], B["iron"]
    box(flag, I4, -12.95, 12.95, -12.95, 12.95, 0.0, 0.86, 0.0)
    frustum(flag, I4, 0.0, 0.0, 0.85, FLOOR, 12.95, 12.95, 12.8, 12.8)
    for y in (-6.0, 6.0):
        box(oak, I4, -10.6, 10.6, y - 0.18, y + 0.18, 11.4, 11.82, 0.03)
        for s in (-1, 1):
            pts = []
            for i in range(6):
                x = s * (10.5 - i * 0.88)
                pts.append((x, y, roof_z(x, y) - ROOF_T - 0.12))
            beam(oak, I4, pts, 0.16, 0.15, side=(0.0, 1.0, 0.0))
            box(oak, I4, s * 6.25 - 0.14, s * 6.25 + 0.14, y - 0.14, y + 0.14, 11.7, roof_z(6.3, y) - ROOF_T - 0.1, 0.02)
            box(iron, I4, s * 6.25 - 0.2, s * 6.25 + 0.2, y - 0.2, y + 0.2, 11.3, 11.92, 0.0)
        box(oak, I4, -6.4, 6.4, y - 0.15, y + 0.15, roof_z(6.0, y) - ROOF_T - 0.36, roof_z(6.0, y) - ROOF_T + 0.04, 0.02)
        cyl(iron, I4, (0.0, y, 11.82), (0.0, y, roof_z(6.0, y) - ROOF_T - 0.3), 0.06, 0.06, 6)


def finalize(name, bm, mat, tile, roof=False):
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.0005)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    uvl = bm.loops.layers.uv.verify()
    k = 1.0 / tile
    for face in bm.faces:
        nrm = face.normal
        ax, ay, az = abs(nrm.x), abs(nrm.y), abs(nrm.z)
        for loop in face.loops:
            c = loop.vert.co
            if az >= ax and az >= ay:
                uv = (c.y * k, c.x * k) if roof and abs(nrm.x) > abs(nrm.y) else (c.x * k, c.y * k)
            elif ax >= ay:
                uv = (c.y * k, c.z * k)
            else:
                uv = (c.x * k, c.z * k)
            loop[uvl].uv = uv
    bmesh.ops.triangulate(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if hasattr(me, "shade_smooth"):
        me.shade_smooth()
    if hasattr(me, "set_sharp_from_angle"):
        me.set_sharp_from_angle(angle=math.radians(32.0))
    ob = bpy.data.objects.new(name, me)
    ob.data.materials.append(mat)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def build():
    clear_scene()
    card = make_bake_card()
    maps = {
        "wall": bake_set("BlackenedBasaltAshlar", "ashlar", 512, 1.4),
        "flag": bake_set("BasaltFlagstone", "flag", 256, 1.2),
        "trim": bake_set("WeatheredLimestone", "lime", 256, 1.0),
        "brick": bake_set("SootedFiredBrick", "brick", 256, 1.3),
        "slate": bake_set("DarkSlateShingle", "slate", 256, 1.2, want_mr=False),
        "iron": bake_set("RustedCastIron", "iron", 256, 0.8),
        "steel": bake_set("QuenchedToolSteel", "steel", 256, 0.4, want_normal=False, want_mr=False),
        "oak": bake_set("OiledSmokedOak", "oak", 256, 0.8),
        "leather": bake_set("BellowsLeather", "leather", 256, 0.9, want_mr=False, want_normal=False),
        "coal": bake_set("GlowingCoalBed", "coal", 256, 1.0, want_mr=False, want_normal=False),
    }
    bpy.data.objects.remove(card, do_unlink=True)
    mats = {
        "wall": pbr_material("BlackenedBasaltAshlar", maps["wall"]),
        "flag": pbr_material("BasaltFlagstone", maps["flag"]),
        "trim": pbr_material("WeatheredLimestone", maps["trim"]),
        "brick": pbr_material("SootedFiredBrick", maps["brick"]),
        "slate": pbr_material("DarkSlateShingle", maps["slate"], rough=0.66),
        "iron": pbr_material("RustedCastIron", maps["iron"]),
        "steel": pbr_material("QuenchedToolSteel", maps["steel"], rough=0.24, metal=1.0),
        "oak": pbr_material("OiledSmokedOak", maps["oak"]),
        "leather": pbr_material("BellowsLeather", maps["leather"], rough=0.62),
        "coal": pbr_material("GlowingCoalBed", maps["coal"], rough=0.8, emit_strength=10.0),
        "water": glow_material("QuenchWater", (0.012, 0.016, 0.018), 0.0),
        "glow": glow_material("AmberForgeGlass", (1.0, 0.26, 0.04), 2.2, base=(0.035, 0.012, 0.004)),
        "flame": glow_material("TorchFlame", (1.0, 0.36, 0.07), 9.0),
    }
    mats["water"].node_tree.nodes.get("Principled BSDF").inputs["Roughness"].default_value = 0.06
    B = {k: bmesh.new() for k in mats}
    floor_and_trusses(B)
    for ang in (0.0, -0.5 * math.pi, math.pi, 0.5 * math.pi):
        wall_side(B, Matrix.Rotation(ang, 4, "Z"))
    for sx in (-1, 1):
        for sy in (-1, 1):
            corner_tower(B, sx, sy)
    build_roof_solid(B)
    roof_and_chimney(B)
    hearth_and_hood(B)
    anvil_and_tools(B)
    bellows(B)
    tiles = {"wall": 3.6, "flag": 4.0, "trim": 2.4, "brick": 1.44, "slate": 2.0, "iron": 1.0, "steel": 0.8,
             "oak": 1.5, "leather": 1.2, "coal": 1.6, "water": 2.0, "glow": 1.0, "flame": 1.0}
    names = {"wall": "BasaltAshlarWalls", "flag": "FlagstonePlinthHearthTrough", "trim": "LimestoneArchesQuoins",
             "brick": "BrickHearthHoodChimney", "slate": "SlateHipRoof", "iron": "CastIronworks",
             "steel": "QuenchedAnvilAndTools", "oak": "OakTrussesBenchBellows", "leather": "LeatherBellowsBag",
             "coal": "GlowingCoalBed", "water": "QuenchTroughWater", "glow": "AmberForgeLights", "flame": "TorchFlames"}
    for key, bm in B.items():
        finalize(names[key], bm, mats[key], tiles[key], roof=(key == "slate"))


if __name__ == "__main__":
    build()
