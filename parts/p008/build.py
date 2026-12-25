"""Collapsing Bridge Chasm (p008) - Blender 5.3 build script.

A ruined chamber split by a diagonal rift. A cracked masonry causeway runs north to south; its
southern arch has fallen and is patched with oak planks hung from a great overhead arch.
Plank catwalks replace the east and west arms. Rusted anchor rings and chains hold it together.

Blender frame: metres, Z up, centred on (0, 0), base on Z = 0, +Y north, +X east. Floor at 0.95 m.
Every texture is baked with Cycles (normal and ambient occlusion) from a sculpted relief tile.
Run: blender -b -P tools/build_part.py -- parts/p008
"""
import math
import random

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

TAU = 2.0 * math.pi
FL = 0.95                  # paving level
WO, WI = 13.4, 12.1        # outer and inner wall planes
RND = random.Random(808)
NPR = np.random.RandomState(808)
I4 = Matrix.Identity(4)
TILE = {"ashlar": 3.0, "flag": 4.0, "lime": 1.6, "rock": 3.0, "oak": 1.6, "iron": 0.8,
        "void": 6.0, "flame": 1.0, "ember": 1.0, "glass": 1.0}
BINS = {k: ([], [], []) for k in TILE}


# --------------------------------------------------------------------------- relief and baking

def noise(n, beta=1.6, sx=1.0, sy=1.0, lo=1.0):
    """Periodic coloured noise in 0..1. sx, sy squeeze the spectrum to give a grain direction."""
    f = np.fft.fft2(NPR.standard_normal((n, n)))
    ky, kx = np.meshgrid(np.fft.fftfreq(n) * n * sy, np.fft.fftfreq(n) * n * sx, indexing="ij")
    k = np.sqrt(kx * kx + ky * ky)
    k[0, 0] = 1.0
    amp = np.where(k < lo, 0.0, k ** -beta)
    amp[0, 0] = 0.0
    r = np.real(np.fft.ifft2(f * amp))
    r = (r - r.mean()) / (r.std() + 1e-9)
    return np.clip(0.5 + r * 0.2, 0.0, 1.0)


def smooth(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def blocks(n, rows, tile, rng):
    """Periodic coursed blocks. rows: [(height, [widths])]. Returns edge distance (m) and block value."""
    c = (np.arange(n) + 0.5) / n * tile
    dist = np.zeros((n, n))
    val = np.zeros((n, n))
    y0 = 0.0
    for hgt, widths, off in rows:
        rmask = (c >= y0) & (c < y0 + hgt)
        dy = np.minimum(c - y0, y0 + hgt - c)
        x0 = off
        for w in widths:
            lx = np.mod(c - x0, tile)
            cm = lx < w
            dx = np.minimum(lx, w - lx)
            sel = np.ix_(rmask, cm)
            dist[sel] = np.minimum(dy[rmask][:, None], dx[cm][None, :])
            val[sel] = rng.random()
            x0 += w
        y0 += hgt
    return dist, val


def lerp(a, b, t):
    t = t[..., None]
    return np.asarray(a) * (1.0 - t) + np.asarray(b) * t


def hexc(h):
    return np.array([int(h[i:i + 2], 16) / 255.0 for i in (1, 3, 5)])


def relief(kind, n):
    """Return height (m), sRGB colour, roughness and metallic arrays for one tile."""
    g = noise(n, 1.0, lo=6.0)
    big = noise(n, 1.9)
    med = noise(n, 1.5, lo=3.0)
    metal = np.zeros((n, n))
    if kind in ("ashlar", "flag"):
        rng = random.Random(5 if kind == "ashlar" else 9)
        if kind == "ashlar":
            rows = [(0.6, w, o) for w, o in (([1.1, .8, 1.1], .1), ([.9, 1.2, .9], .7), ([1.3, .7, 1.0], .3),
                                             ([.8, 1.1, 1.1], .9), ([1.2, 1.0, .8], .55))]
            j0, j1, dark, light = 0.010, 0.050, "#55565a", "#87847a"
        else:
            rows = [(0.9, [1.3, 1.0, 1.7], .2), (1.15, [1.0, 1.6, 1.4], .9), (0.8, [1.5, .9, .8, .8], .4),
                    (1.15, [1.7, 1.2, 1.1], 1.2)]
            j0, j1, dark, light = 0.012, 0.045, "#7b7466", "#b3a88f"
        d, v = blocks(n, rows, TILE[kind], rng)
        d = d - 0.030 * np.clip(med - 0.52, 0, 1) * 4.0 - 0.012 * (g - 0.5)
        face = smooth(j0, j1, d)
        crack = (1.0 - smooth(0.0, 0.010, np.abs(big - 0.5))) * (v > 0.55) * face
        h = face * 0.035 + (g - 0.5) * 0.012 + (med - 0.5) * 0.018 + (v - 0.5) * 0.010 - crack * 0.022
        col = lerp(hexc(dark), hexc(light), np.clip(0.15 + 0.6 * v + 0.55 * (g - 0.5) + 0.7 * (med - 0.5), 0, 1))
        col = lerp(col, hexc("#6b5a42"), 0.35 * smooth(0.55, 0.8, big))
        col = lerp(col, hexc("#2a2925"), np.clip((1.0 - face) * 0.85 + crack * 0.8, 0, 1))
        moss = smooth(0.52, 0.72, noise(n, 1.7)) * (0.25 + 0.75 * (1.0 - smooth(0.02, 0.12, d)))
        col = lerp(col, hexc("#4c5233"), 0.62 * moss)
        rough = 0.80 + 0.14 * g + 0.05 * moss - (0.16 * face * v if kind == "flag" else 0.0)
        return h, col, rough, metal
    if kind == "lime":
        pits = smooth(0.62, 0.78, noise(n, 0.9, lo=8.0))
        tool = noise(n, 1.0, 0.25, 2.2, lo=5.0)
        h = (big - 0.5) * 0.03 + (g - 0.5) * 0.010 + (tool - 0.5) * 0.010 - pits * 0.010
        col = lerp(hexc("#8f8773"), hexc("#bfb499"), np.clip(0.5 + (g - 0.5) + 0.8 * (med - 0.5), 0, 1))
        col = lerp(col, hexc("#5b5444"), 0.55 * smooth(0.5, 0.75, big) + 0.3 * pits)
        col = lerp(col, hexc("#565a3b"), 0.45 * smooth(0.6, 0.8, noise(n, 1.6)))
        return h, col, 0.78 + 0.18 * g, metal
    if kind == "rock":
        strata = noise(n, 1.35, 0.35, 1.8, lo=1.5)
        ridge = 1.0 - np.abs(med - 0.5) * 4.0
        h = strata * 0.16 + ridge * 0.05 + (g - 0.5) * 0.03
        col = lerp(hexc("#232325"), hexc("#6e685c"), np.clip(strata * 1.1 - 0.15 + 0.5 * (g - 0.5), 0, 1))
        return h, col, 0.86 + 0.12 * g, metal
    if kind == "oak":
        grain = noise(n, 1.1, 5.0, 0.55, lo=4.0)
        fine = noise(n, 0.7, 7.0, 0.6, lo=14.0)
        split = 1.0 - smooth(0.0, 0.035, np.abs(noise(n, 1.7, 6.0, 0.8) - 0.5))
        h = (grain - 0.5) * 0.016 + (fine - 0.5) * 0.006 - split * 0.012
        col = lerp(hexc("#5f412a"), hexc("#a87d52"), np.clip(0.45 + 1.3 * (grain - 0.5) + 0.7 * (fine - 0.5), 0, 1))
        col = lerp(col, hexc("#8b8170"), 0.45 * smooth(0.5, 0.75, big))
        col = lerp(col, hexc("#1c130c"), 0.85 * split)
        return h, col, 0.62 + 0.2 * grain, metal
    rust = smooth(0.44, 0.60, med + 0.35 * (g - 0.5))
    pit = noise(n, 0.8, lo=10.0)
    h = rust * 0.004 + (pit - 0.5) * 0.007 + (big - 0.5) * 0.006
    col = lerp(hexc("#3c3a3a"), hexc("#55504c"), pit)
    col = lerp(col, lerp(hexc("#5a2f1b"), hexc("#94562c"), g), 0.92 * rust)
    return h, col, 0.36 + 0.14 * pit + 0.36 * rust, 0.95 - 0.8 * rust


def new_image(name, rgb, data):
    n = rgb.shape[0]
    img = bpy.data.images.new(name, n, n, alpha=False)
    img.colorspace_settings.name = "Non-Color" if data else "sRGB"
    px = np.ones((n, n, 4), dtype=np.float32)
    px[..., :3] = np.clip(rgb, 0, 1)
    img.pixels.foreach_set(px.ravel())
    img.pack()
    return img


def bake_relief(h, tile, size):
    """Sculpt the relief as a dense mesh and bake it to a flat card with Cycles. Returns normal and AO."""
    scene = bpy.context.scene
    n = h.shape[0]
    step = 1 if n <= 256 else 2
    m = n // step
    pad = m // 12
    idx = np.arange(-pad, m + pad + 1)
    gx, gy = np.meshgrid(idx, idx)
    zz = h[np.mod(gy * step, n), np.mod(gx * step, n)] / tile
    co = np.stack([(gx + 0.5 / step) / m, (gy + 0.5 / step) / m, zz], -1).reshape(-1, 3)
    w = len(idx)
    a = (np.arange(w - 1)[:, None] * w + np.arange(w - 1)[None, :]).ravel()
    me = bpy.data.meshes.new("Relief")
    me.from_pydata(co.tolist(), [], np.stack([a, a + 1, a + w + 1, a + w], -1).tolist())
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    hi = bpy.data.objects.new("Relief", me)
    cm = bpy.data.meshes.new("Card")
    cm.from_pydata([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], [], [(0, 1, 2, 3)])
    uv = cm.uv_layers.new(name="UVMap")
    for i, c in enumerate(((0, 0), (1, 0), (1, 1), (0, 1))):
        uv.data[i].uv = c
    lo = bpy.data.objects.new("Card", cm)
    mat = bpy.data.materials.new("Card")
    mat.use_nodes = True
    node = mat.node_tree.nodes.new("ShaderNodeTexImage")
    mat.node_tree.nodes.active = node
    cm.materials.append(mat)
    for o in (hi, lo):
        scene.collection.objects.link(o)
    if scene.world is None:
        scene.world = bpy.data.worlds.new("Bake")
    scene.world.light_settings.distance = 0.05
    bpy.context.view_layer.update()
    for o in (hi, lo):
        o.select_set(True)
    bpy.context.view_layer.objects.active = lo
    out = {}
    for kind in ("NORMAL", "AO"):
        img = bpy.data.images.new("bake" + kind, size, size, alpha=False, float_buffer=True)
        img.colorspace_settings.name = "Non-Color"
        node.image = img
        scene.cycles.samples = 24 if kind == "AO" else 4
        bpy.ops.object.bake(type=kind, use_selected_to_active=True, cage_extrusion=0.2, max_ray_distance=0.5,
                            margin=0, use_clear=True, normal_space="TANGENT")
        px = np.empty(size * size * 4, dtype=np.float32)
        img.pixels.foreach_get(px)
        out[kind] = px.reshape(size, size, 4)[..., :3].astype(np.float64)
        bpy.data.images.remove(img)
    for o in (hi, lo):
        bpy.data.objects.remove(o, do_unlink=True)
    bpy.data.materials.remove(mat)
    return out["NORMAL"], out["AO"][..., 0]


def textured(name, kind, size, nscale=1.0, factor=None):
    h, col, rough, metal = relief(kind, size)
    nrm, ao = bake_relief(h, TILE[kind], size)
    ao = np.clip(ao / max(1e-3, np.percentile(ao, 90)), 0.0, 1.0)
    col = col * (0.35 + 0.65 * ao)[..., None]
    mr = np.stack([np.ones_like(rough), rough, metal], -1)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    maps = (new_image(name + "_BaseColor", col, False), new_image(name + "_MetalRough", mr, True),
            new_image(name + "_Normal", nrm, True))
    t = []
    for img in maps:
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = img
        t.append(tn)
    nt.links.new(t[0].outputs[0], bsdf.inputs["Base Color"])
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(t[1].outputs[0], sep.inputs[0])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nm.inputs["Strength"].default_value = nscale
    nt.links.new(t[2].outputs[0], nm.inputs["Color"])
    nt.links.new(nm.outputs[0], bsdf.inputs["Normal"])
    return mat


def plain(name, color, rough, metal=0.0, emit=None, strength=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    b = mat.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1.0)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if emit:
        b.inputs["Emission Color"].default_value = (*emit, 1.0)
        b.inputs["Emission Strength"].default_value = strength
    return mat


# --------------------------------------------------------------------------- geometry helpers

def put(key, bm, M=I4, keep=False, uv=None, wrap=True):
    """Move a closed piece into its material bin with box-projected UVs from its own local frame."""
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    V, F, U = BINS[key]
    base, t = len(V), TILE[key]
    ou, ov = (0.0, 0.0) if keep else (RND.random(), RND.random())
    bm.verts.index_update()
    flip = M.determinant() < 0
    for v in bm.verts:
        w = M @ v.co
        V.append((w.x, w.y, max(0.0, w.z)))
    for f in bm.faces:
        n = f.normal
        ax = max(range(3), key=lambda i: abs(n[i]) + (0.01 if i == 2 else 0.0))
        loops = list(f.loops)
        if flip:
            loops.reverse()
        F.append([base + lp.vert.index for lp in loops])
        row = []
        us = [uv(lp.vert.co) for lp in loops] if uv else None
        if us and wrap:
            top = max(u for u, _ in us)
            us = [(u + 1.0 if top - u > 0.5 else u, v) for u, v in us]
        for i, lp in enumerate(loops):
            c = lp.vert.co
            if us:
                row.append(us[i])
            else:
                a, b = ((c.y, c.z), (c.x, c.z), (c.x, c.y))[ax]
                row.append((a / t + ou, b / t + ov))
        U.append(row)
    bm.free()


def T(x, y, z, rz=0.0, rx=0.0, ry=0.0):
    return (Matrix.Translation((x, y, z)) @ Matrix.Rotation(rz, 4, "Z") @ Matrix.Rotation(rx, 4, "X")
            @ Matrix.Rotation(ry, 4, "Y"))


def block(key, M, sx, sy, sz, bev=0.03, rough=0.0, taper=0.0, keep=False):
    """Bevelled block centred on M; rough jitters the corners, taper narrows the lower face in x.

    The four sides unwrap as one strip with the top and bottom folded off it, so the chamfers share
    texture coordinates with the faces they join."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * sx, v.co.y * sy, v.co.z * sz))
    if bev:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bev, segments=1, affect="EDGES")
    jig = {(a, b, c): Vector([RND.uniform(-rough, rough) for _ in range(3)])
           for a in (0, 1) for b in (0, 1) for c in (0, 1)}
    lut = {}
    for v in bm.verts:
        x, y, z = v.co
        d = (abs(y) - sy / 2, abs(x) - sx / 2, abs(z) - sz / 2)
        ax = max(range(3), key=lambda i: d[i]) if bev else -1
        if ax == 0:
            uv = (x, z) if y < 0 else (sx + sy - x, z)
        elif ax == 1:
            uv = (sx / 2 + y + sy / 2, z) if x > 0 else (1.5 * sx + 1.5 * sy - y, z)
        else:
            uv = (x, sz / 2 + y + sy / 2) if z > 0 else (x, -sz / 2 - y - sy / 2)
        k = 1.0 - taper if z < 0 else 1.0
        v.co = Vector((x * k, y, z)) + jig[x > 0, y > 0, z > 0]
        lut[tuple(v.co)] = (uv[0] / TILE[key], uv[1] / TILE[key])
    if not bev:                                                 # thin bars: one seamless oblique projection
        t = TILE[key]
        put(key, bm, M, keep, uv=lambda c: ((c.x + 0.3 * c.y) / t, (c.z + 0.7 * c.y) / t), wrap=False)
        return
    ou, ov = (0.0, 0.0) if keep else (RND.random(), RND.random())
    put(key, bm, M, keep, uv=lambda c: (lut[tuple(c)][0] + ou, lut[tuple(c)][1] + ov), wrap=False)


def prism(key, M, poly, a0, a1, axis="y", keep=True):
    """Extrude a 2D outline. axis y: (x, z); axis x: (y, z); axis z: (x, y)."""
    co = {"y": lambda p, a: (p[0], a, p[1]), "x": lambda p, a: (a, p[0], p[1]), "z": lambda p, a: (p[0], p[1], a)}[axis]
    bm = bmesh.new()
    a = [bm.verts.new(co(p, a0)) for p in poly]
    b = [bm.verts.new(co(p, a1)) for p in poly]
    bm.faces.new(a[::-1])
    bm.faces.new(b)
    for i in range(len(poly)):
        j = (i + 1) % len(poly)
        bm.faces.new((a[i], a[j], b[j], b[i]))
    put(key, bm, M, keep)


def lathe(key, M, prof, n=12, turns=None, flat=False):
    bm = bmesh.new()
    rings, cum = [], [0.0]
    for i, (r, z) in enumerate(prof):
        if i:
            cum.append(cum[-1] + math.hypot(r - prof[i - 1][0], z - prof[i - 1][1]))
        if r < 1e-5:
            rings.append([bm.verts.new((0, 0, z))])
        else:
            rings.append([bm.verts.new((r * math.cos(TAU * k / n), r * math.sin(TAU * k / n), z)) for k in range(n)])
    for a, b in zip(rings, rings[1:]):
        for k in range(n):
            j = (k + 1) % n
            if len(a) == 1:
                bm.faces.new((a[0], b[j], b[k]))
            elif len(b) == 1:
                bm.faces.new((a[k], a[j], b[0]))
            else:
                bm.faces.new((a[k], a[j], b[j], b[k]))
    if len(rings[0]) > 1:
        bm.faces.new(rings[0][::-1])
    if len(rings[-1]) > 1:
        bm.faces.new(rings[-1])
    if turns:
        t = TILE[key]
        put(key, bm, M, uv=lambda c: (math.atan2(c.y, c.x) / TAU % 1.0 * 1.0, c.z / t))
        U = BINS[key][2]
        for i in range(len(U) - 1, -1, -1):      # scale the unwrapped turn to whole tiles
            if len(U) - i > n * (len(prof) - 1) + 2:
                break
            U[i] = [(u * turns, v) for u, v in U[i]]
    else:
        t = TILE[key]
        small = key in ("flame", "ember", "iron")               # small turned pieces need no seams
        put(key, bm, M, uv=(lambda c: ((c.x + 0.3 * c.y) / t, (c.z + 0.7 * c.y) / t)) if small else None, wrap=False)


def ring(key, M, R, r, nu=16, nv=6, half=0.0):
    """Torus in the local XZ plane, stretched by half along X to make a chain link."""
    bm = bmesh.new()
    rows = []
    for i in range(nu):
        a = TAU * (i + 0.5) / nu
        cx = math.copysign(half, math.cos(a))
        rows.append([bm.verts.new((cx + (R + r * math.cos(TAU * j / nv)) * math.cos(a), r * math.sin(TAU * j / nv),
                                   (R + r * math.cos(TAU * j / nv)) * math.sin(a))) for j in range(nv)])
    for i in range(nu):
        for j in range(nv):
            k, m = (i + 1) % nu, (j + 1) % nv
            bm.faces.new((rows[i][j], rows[k][j], rows[k][m], rows[i][m]))
    t = TILE[key]
    put(key, bm, M, uv=lambda c: (c.x / t, (c.z + 0.8 * c.y) / t), wrap=False)


def along(p, q, roll=0.0):
    """Frame at the midpoint of p-q with local X along the segment."""
    p, q = Vector(p), Vector(q)
    x = (q - p).normalized()
    up = Vector((0, 0, 1)) if abs(x.z) < 0.95 else Vector((0, 1, 0))
    y = up.cross(x).normalized()
    m = Matrix((x, y, x.cross(y))).transposed().to_4x4()
    return Matrix.Translation((p + q) / 2) @ m @ Matrix.Rotation(roll, 4, "X"), (q - p).length


def beam(key, p, q, w, h, bev=0.02, roll=0.0, rough=0.006):
    M, L = along(p, q, roll)
    block(key, M, L, w, h, bev, rough)


def chain(p, q, sag=0.0, R=0.15, r=0.056, half=0.14):
    """Interlocked links from p to q on a parabola; neighbouring links bear on each other."""
    p, q = Vector(p), Vector(q)
    pts = [p.lerp(q, i / 200) - Vector((0, 0, 4 * sag * (i / 200) * (1 - i / 200))) for i in range(201)]
    cum = [0.0]
    for a, b in zip(pts, pts[1:]):
        cum.append(cum[-1] + (b - a).length)
    pitch = 2 * (half + R * math.cos(math.pi / 8)) - 0.95 * r
    n = max(1, math.ceil(cum[-1] / pitch))
    pitch = cum[-1] / n

    def at(s):
        i = max(0, min(199, next((k for k, c in enumerate(cum) if c > s), 200) - 1))
        return pts[i].lerp(pts[i + 1], (s - cum[i]) / (cum[i + 1] - cum[i]))
    for i in range(n):
        M, _ = along(at(i * pitch), at((i + 1) * pitch), (i % 2) * math.pi / 2)
        ring("iron", M, R, r, 8, 4, half)


def flame(x, y, z, s=1.0):
    lathe("flame", T(x, y, z, RND.random() * 6), [(0.05 * s, 0), (0.15 * s, 0.12 * s), (0.13 * s, 0.28 * s),
                                                  (0.06 * s, 0.48 * s), (0, 0.72 * s)], 6)


def brazier(x, y, z, s=1.0, legs=True):
    lathe("iron", T(x, y, z), [(0.10 * s, 0.62 * s), (0.34 * s, 0.72 * s), (0.50 * s, 0.95 * s), (0.54 * s, 1.08 * s),
                               (0.46 * s, 1.08 * s), (0.40 * s, 0.98 * s)], 11)
    lathe("ember", T(x, y, z), [(0.43 * s, 0.97 * s), (0.34 * s, 1.09 * s), (0, 1.16 * s)], 9)
    for k in range(3):
        a = TAU * k / 3 + 0.4
        flame(x + 0.17 * s * math.cos(a), y + 0.17 * s * math.sin(a), z + 1.05 * s, s * (0.85 + 0.25 * (k == 0)))
        if legs:
            beam("iron", (x + 0.52 * s * math.cos(a), y + 0.52 * s * math.sin(a), z - 0.03),
                 (x + 0.16 * s * math.cos(a), y + 0.16 * s * math.sin(a), z + 0.76 * s), 0.07 * s, 0.07 * s, 0.0, rough=0)


# --------------------------------------------------------------------------- the split floor

SW_EDGE = [(7.4, -13.2), (6.6, -12.2), (6.9, -11.0), (5.6, -9.9), (5.0, -8.6), (3.6, -7.9), (2.9, -6.6), (1.9, -6.3),
           (-1.9, -6.2), (-2.7, -5.1), (-3.9, -4.7), (-4.6, -3.5), (-5.9, -2.9), (-6.2, -1.7), (-6.3, 1.6), (-7.4, 2.4),
           (-7.9, 3.8), (-9.2, 4.6), (-9.8, 5.9), (-11.1, 6.4), (-11.9, 7.6), (-13.2, 7.9)]


def fine_edge(pts, seed):
    rng = random.Random(seed)
    out = []
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        k = max(1, round(math.hypot(x1 - x0, y1 - y0) / 0.75))
        for i in range(k):
            t = i / k
            j = 0.13 if (i or 1 < len(out) < 99) else 0.0
            out.append((x0 + (x1 - x0) * t + rng.uniform(-j, j) * (0 < len(out)),
                        y0 + (y1 - y0) * t + rng.uniform(-j, j) * (0 < len(out))))
    out.append(pts[-1])
    return out


def bank(sign, seed):
    edge = [(sign * x, sign * y) for x, y in fine_edge(SW_EDGE, seed)]
    chamfer = [(-sign * 13.2, -sign * 10.6), (-sign * 10.6, -sign * 13.2)]
    prism("flag", I4, edge + chamfer, 0.77, FL, "z")
    # rock face below the paving: five rows, undercut and ragged
    rng = random.Random(seed + 1)
    bm = bmesh.new()
    rows = []
    levels = ((0.0, 0.05), (0.2, 0.30), (0.42, 0.12), (0.6, 0.34), (0.80, 0.16))
    k = sign / math.sqrt(2)
    for z, inset in levels:
        row = []
        for i, (x, y) in enumerate(edge):
            d = inset + rng.uniform(-0.12, 0.16)
            e = 0 < i < len(edge) - 1
            row.append(bm.verts.new((x - k * d * e - (0 if e else sign * 0.0), y - k * d * e, z + (rng.uniform(-.05, .05) if 0 < z < .7 else 0))))
        for x, y in chamfer:
            row.append(bm.verts.new((x + sign * 0.05, y + sign * 0.05, z)))
        rows.append(row)
    bm.faces.new(rows[0][::-1])
    bm.faces.new(rows[-1])
    for a, b in zip(rows, rows[1:]):
        for i in range(len(a)):
            j = (i + 1) % len(a)
            bm.faces.new((a[i], a[j], b[j], b[i]))
    put("rock", bm, I4, True)
    # broken paving slabs hanging over the edge
    for i in range(3, len(edge) - 3, 2):
        x, y = edge[i]
        if abs(x) < 2.6 or abs(y) < 2.3 and abs(x) < 8:
            continue
        s = rng.uniform(0.55, 1.0)
        block("flag", T(x - k * 0.12, y - k * 0.12, FL + rng.uniform(-0.01, 0.05), rng.uniform(-0.5, 0.5),
                        rng.uniform(-0.14, 0.14), rng.uniform(-0.14, 0.14)), s, rng.uniform(0.6, 1.0), 0.17, 0.025, 0.05)


def inside(x, y, poly):
    hit = False
    for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
        if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / (y1 - y0) + x0:
            hit = not hit
    return hit


def rubble():
    rng = random.Random(77)
    prism("void", I4, [(-10.6, -13.1), (7.8, -13.1), (9.4, -12.2), (10.5, -10.9), (12.0, -9.6), (13.1, -7.8), (13.1, 10.6),
                       (10.6, 13.1), (-7.8, 13.1), (-9.6, 12.0), (-10.8, 10.6), (-12.2, 9.4), (-13.1, 7.8), (-13.1, -10.6)], 0.0, 0.05, "z")
    for x, y in ((3.6, -3.5), (-3.6, 3.5)):                    # crags that carry the rift fires
        for z, a, b in ((0.0, 1.0, 0.62), (0.34, 0.62, 0.55)):
            block("rock", T(x + 0.1 * z, y, z + b / 2 - 0.08, 0.6 + z * 2), a * 1.7, a * 1.5, b, 0.12, 0.09, -0.35)
    for i in range(12):                                       # boulders and fallen dressed stone below the cliffs
        v = rng.choice((-1, 1)) * rng.uniform(4.5, 14.0)
        u = rng.choice((-1, 1)) * rng.uniform(3.5, 4.3)
        x, y = (u + v) / math.sqrt(2), (u - v) / math.sqrt(2)
        if i % 3:
            bm = bmesh.new()
            bmesh.ops.create_icosphere(bm, subdivisions=1, radius=1.0)
            s = rng.uniform(0.25, 0.6)
            for w in bm.verts:
                w.co = Vector((w.co.x * s * rng.uniform(.75, 1.2), w.co.y * s * rng.uniform(.75, 1.2), w.co.z * s * .8 * rng.uniform(.7, 1.1)))
            put("rock", bm, T(x, y, 0.12 + s * 0.2, rng.random() * 6))
        else:
            block("ashlar", T(x, y, 0.2, rng.random() * 6, rng.uniform(-.5, .5), rng.uniform(-.4, .4)), 0.8, 0.5, 0.42, 0.04, 0.04)
    for q in (-1, 1):                                         # broken lip across each mouth of the rift
        for i in range(13):
            u = -4.6 + 9.2 * i / 12
            v = q * (15.25 + 0.35 * math.sin(i * 1.7) - 0.05 * u * u)
            x, y = (u + v) / math.sqrt(2), (u - v) / math.sqrt(2)
            s = rng.uniform(0.75, 1.15)
            block("rock" if i % 3 else "ashlar", T(x, y, 0.22 * s, math.pi / 4 + rng.uniform(-.5, .5), rng.uniform(-.2, .2), rng.uniform(-.25, .25)),
                  s, rng.uniform(.7, 1.1), rng.uniform(.5, .85) * s, 0.09, 0.10)
    poly = SW_EDGE + [(-13.2, -13.2)]
    for q in (1, -1):                                         # wall falls lying on the banks
        for x, y, n in ((4.6, -10.6, 7), (-10.6, 3.6, 7), (-4.9, -10.7, 3)):
            while n:
                px, py = x + rng.uniform(-1.7, 1.7), y + rng.uniform(-1.3, 1.3)
                if not all(inside(px + a, py + b, poly) for a, b in ((.7, .7), (-.7, .7), (.7, -.7))) or max(abs(px), abs(py)) > 11.5:
                    continue
                s = rng.uniform(0.35, 0.75)
                block("ashlar", T(q * px, q * py, FL + s * 0.27, rng.random() * 6, rng.uniform(-.25, .25), rng.uniform(-.25, .25)),
                      s * 1.5, s, s * 0.8, 0.04, 0.04)
                n -= 1


# --------------------------------------------------------------------------- causeway

ARC0, ARC1, CROWN = 1.0, 6.3, 0.86


def soffit(y):
    """Segmental intrados between pier face and abutment."""
    c = (ARC1 - ARC0) / 2
    rise = CROWN - 0.10
    R = (c * c + rise * rise) / (2 * rise)
    d = abs(y) - (ARC0 + ARC1) / 2
    return CROWN - R + math.sqrt(max(0.0, R * R - d * d))


def deck(y):
    t = max(0.0, min(1.0, (abs(y) - 1.0) / 6.4))
    return 1.30 - 0.35 * t * t * (3 - 2 * t)


def core(y0, y1, j0=0.0, j1=0.0):
    """One solid length of causeway; j0, j1 make its ends ragged."""
    n = 7
    ys = [y0 + (y1 - y0) * i / n for i in range(n + 1)]
    low = [(y, soffit(y) if ARC0 < abs(y) < ARC1 else 0.0) for y in ys]
    top = [(y, deck(y) - 0.10) for y in reversed(ys)]
    def ragged(j, a, b):
        return [(a[0] + j * s, a[1] + (b[1] - a[1]) * t) for s, t in ((0.8, .3), (-0.5, .5), (0.9, .72))] if j else []
    prism("ashlar", I4, low + ragged(j1, low[-1], top[0]) + top + ragged(j0, top[-1], low[0]), -1.55, 1.55, "x")


def paving(y0, y1, sag=0.0):
    y = y0
    while y < y1 - 0.2:
        L = min(RND.uniform(0.55, 0.8), y1 - y)
        cut = RND.uniform(-0.5, 0.5)
        ang = math.atan2(deck(y + L) - deck(y), L)
        for a, b in ((-1.66, cut), (cut, 1.66)):
            block("lime", T((a + b) / 2, y + L / 2, deck(y + L / 2) - 0.045 - sag + RND.uniform(-.012, .012), 0, ang), b - a - 0.015, L - 0.015, 0.15, 0.02, 0.008)
        y += L


def voussoirs(sgn, keep, drop=()):
    n = 15
    c = (ARC1 - ARC0) / 2
    rise = CROWN - 0.10
    R = (c * c + rise * rise) / (2 * rise)
    A = math.asin(c / R)
    for side in (-1, 1):
        for i in range(n):
            if not keep(i, side):
                continue
            a = -A + 2 * A * (i + 0.5) / n
            y = (ARC0 + ARC1) / 2 + (R + 0.17) * math.sin(a)
            z = CROWN - R + (R + 0.17) * math.cos(a)
            w = 2 * A / n * (R + 0.34) + 0.012
            M = Matrix.Translation((side * 1.50, sgn * y, z - (0.05 if i in drop else 0.0))) @ Matrix.Rotation(-sgn * a, 4, "X") @ Matrix.Rotation(math.pi / 2, 4, "Z")
            block("lime", M, w, 0.36 + RND.uniform(-.03, .03), 0.36, 0.022, 0.006, 0.06)


def causeway():
    # central pier with cutwaters, abutments
    prism("ashlar", I4, [(-1.5, -1.05), (1.5, -1.05), (2.35, 0), (1.5, 1.05), (-1.5, 1.05), (-2.35, 0)], 0, 1.2, "z")
    prism("lime", I4, [(-1.62, -1.14), (1.62, -1.14), (2.52, 0), (1.62, 1.14), (-1.62, 1.14), (-2.52, 0)], 0.02, 0.26, "z", False)
    paving(-1.05, 1.05)
    for s in (-1, 1):
        block("ashlar", T(0, s * 6.95, 0.44), 3.3, 1.5, 0.86, 0.03, 0.0, keep=True)
    # north arm: whole, but split at the haunch by an open crack
    core(0.9, 3.30, 0.0, 0.11)
    core(3.42, 6.9, 0.10, 0.0)
    paving(1.05, 3.26)
    paving(3.46, 7.5, 0.02)
    voussoirs(1, lambda i, s: i != (6 if s > 0 else 7), (7, 8))
    for x, r in ((-1.0, .2), (0.1, -.15), (1.05, .1)):         # iron cramps across the crack
        beam("iron", (x - r, 2.95, deck(2.95) + 0.05), (x + r, 3.8, deck(3.8) + 0.05), 0.11, 0.05, 0.0, rough=0)
        for px, y in ((x - r, 2.97), (x + r, 3.78)):
            lathe("iron", T(px, y, deck(y) - 0.02), [(0.075, 0), (0.075, 0.11), (0, 0.15)], 6)
    # south arm: the arch has fallen between two stubs
    core(-2.05, -0.9, 0.16, 0.0)
    core(-6.9, -5.0, 0.0, 0.18)
    paving(-1.95, -1.05)
    paving(-7.5, -5.1)
    voussoirs(-1, lambda i, s: i < (3 if s > 0 else 2) or i > (11 if s > 0 else 10))
    # broken kerbs
    for y0, y1, side in ((1.3, 3.0, -1), (3.7, 6.4, -1), (1.3, 2.6, 1), (4.4, 6.4, 1), (-6.5, -5.4, -1), (-6.4, -5.2, 1)):
        y = y0
        while y < y1 - 0.25:
            L = min(0.75, y1 - y)
            block("lime", T(side * 1.5, y + L / 2, deck(y + L / 2) + 0.12, RND.uniform(-.05, .05), math.atan2(deck(y + L) - deck(y), L)),
                  0.30, L - 0.02, 0.32 + RND.uniform(-.05, .05), 0.035, 0.012)
            y += L


def planks(M, L, width, skip=(), start=0.0):
    """Plank walk along local +X from 0 to L, top of beams at local z = 0."""
    x, i = start, 0
    while x < L:
        w = RND.uniform(0.22, 0.30)
        if i not in skip:
            block("oak", M @ T(x + w / 2, RND.uniform(-.10, .10), 0.028 + RND.uniform(-.004, .010), math.pi / 2 + RND.uniform(-.07, .07), 0, RND.uniform(-.012, .012)),
                  width + RND.uniform(-.22, .18), w - 0.03, 0.075, 0.012, 0.006)
        x += w
        i += 1


def timber():
    # south repair, laid from stub to stub
    z = 1.26
    for x in (-1.05, 1.05):
        beam("oak", (x, -1.3, z - 0.13), (x + 0.05, -6.1, z - 0.26), 0.26, 0.28, 0.03)
    slope = math.atan2(-0.13, 4.8)
    planks(T(0, -1.55, z, -math.pi / 2) @ Matrix.Rotation(-slope, 4, "Y"), 4.3, 2.9, (5, 11))
    for x in (-1.05, 1.05):                                    # raking props from the pier foot and the rift floor
        beam("oak", (x, -1.0, 0.25), (x, -2.9, 1.02), 0.2, 0.2, 0.02)
        beam("oak", (x, -4.3, 0.0), (x, -3.6, 1.0), 0.2, 0.2, 0.02)
    # east and west catwalks
    for sgn, skip in ((-1, (7,)), (1, (4, 9, 10, 14))):
        for y in (-0.8, 0.8):
            beam("oak", (sgn * 1.3, y, 1.08), (sgn * 7.5, y * 1.03, 0.94), 0.24, 0.26, 0.03)
        base = T(sgn * 1.7, 0, 1.20, 0 if sgn > 0 else math.pi) @ Matrix.Rotation(0.0226, 4, "Y")
        planks(base, 5.5, 2.25, skip)
        x = sgn * 4.1
        beam("oak", (x, -1.35, 0.80), (x, 1.35, 0.80), 0.26, 0.24, 0.03)
        for y in (-1.05, 1.05):
            beam("oak", (x, y * 1.25, 0.0), (x, y, 0.95), 0.24, 0.24, 0.03)
        beam("oak", (x + 0.13, -1.2, 0.12), (x + 0.13, 0.95, 0.78), 0.09, 0.18, 0.01)
    beam("oak", (3.0, 1.0, 1.10), (3.35, 1.75, 0.02), 0.26, 0.07, 0.01)          # snapped plank hanging into the dark
    beam("oak", (5.0, -1.1, 1.06), (5.2, -1.95, 0.02), 0.24, 0.07, 0.01)


def anchor(x, y, face, h=2.15, s=1.0):
    """Stone bollard with an iron strap, eye and heavy ring on its face (unit x, y direction)."""
    M = T(x, y, FL, math.atan2(face[1], face[0]))
    block("lime", M @ T(0, 0, 0.14), 1.15 * s, 1.15 * s, 0.34, 0.05, 0.012)
    block("ashlar", M @ T(0, 0, h / 2 + 0.1) @ Matrix.Rotation(math.pi, 4, "X"), 0.86 * s, 0.86 * s, h - 0.2, 0.06, 0.01, 0.16)
    block("lime", M @ T(0, 0, h + 0.05), 1.02 * s, 1.02 * s, 0.24, 0.07, 0.01)
    lathe("lime", M @ T(0, 0, h + 0.15, math.pi / 4), [(0.60 * s, 0), (0.10, 0.36), (0, 0.38)], 4)
    block("iron", M @ T(0, 0, h - 0.52), 0.93 * s, 0.93 * s, 0.20, 0.02)
    lathe("iron", M @ T(0.40 * s, 0, h - 0.52) @ Matrix.Rotation(math.pi / 2, 4, "Y"), [(0.17, 0), (0.17, 0.12), (0.10, 0.17)], 8)
    ring("iron", M @ T(0.60 * s, 0, h - 0.52), 0.13, 0.045, 8, 4)
    ring("iron", M @ T(0.66 * s, 0, h - 1.02, math.pi / 2, 0.06), 0.46, 0.078, 16, 6)
    return M @ Vector((0.67 * s, 0, h - 1.42))


def rings_and_chains():
    posts = {}
    for sx in (-1, 1):
        for sy in (-1, 1):
            x, y = sx * 1.62, sy * 0.92
            lathe("iron", T(x, y, 1.15), [(0.17, 0), (0.17, 0.1), (0.075, 0.16), (0.065, 1.05), (0.12, 1.1), (0.12, 1.2), (0, 1.3)], 8)
            posts[sx, sy] = (x, y, 2.18)
            p = anchor(sx * 2.45, sy * 7.75, (0, -sy))
            if sy > 0:
                chain(p, posts[sx, sy], 0.42)
            elif sx < 0:                                      # snapped: one tail in the rift, one off the pier
                chain(p, (p.x + 0.15, p.y + 1.4, 0.04), 0.1)
            else:
                chain(p, (p.x - 0.1, p.y + 0.1, FL + 0.02), 0.0)
                chain(posts[sx, sy], (x + 0.28, y - 0.36, 0.05), 0.0)
    for sx in (-1, 1):
        for sy in (-1, 1):
            p = anchor(sx * 8.0, sy * 1.95, (-sx, 0), 1.75, 0.85)
            chain(p, posts[sx, sy], 0.38)


# --------------------------------------------------------------------------- walls, portals, towers

OPEN, SPR, RAD = 2.3, 3.7, 3.5
CEN = RAD - OPEN
AMAX = math.acos(CEN / RAD)


def arc(r, n):
    right = [(-CEN + r * math.cos(AMAX * i / n), SPR + r * math.sin(AMAX * i / n)) for i in range(n)]
    apex = [(0.0, SPR + math.sqrt(r * r - CEN * CEN))]
    return right + apex + [(-x, z) for x, z in reversed(right)]


def portal(M, crest):
    """Gate block with a pointed opening; crest is its broken top outline from right to left."""
    outline = [(OPEN, 0)] + [(OPEN, SPR - 0.01)] + arc(RAD, 7)[1:-1] + [(-OPEN, SPR - 0.01), (-OPEN, 0), (-4.0, 0)] + crest[::-1] + [(4.0, 0)]
    prism("ashlar", M, outline, WI - 0.15, WO, "y")
    ym, yd = (WI - 0.15 + WO) / 2, WO - WI + 0.15 + 0.22
    n = 7
    for s in (-1, 1):                                          # one voussoir spans the full wall thickness
        for i in range(n):
            a = AMAX * (i + 0.5) / n
            r = RAD + 0.17
            Mv = M @ Matrix.Translation((s * (-CEN + r * math.cos(a)), ym, SPR + r * math.sin(a))) @ Matrix.Rotation(-s * a + s * math.pi / 2, 4, "Y")
            block("lime", Mv, AMAX * (RAD + 0.4) / n + 0.01, yd + (0.08 if i % 2 else 0), 0.46, 0.035, 0.008, 0.08)
        z = 0.0
        for i in range(6):                                     # jamb quoins, long and short
            hq = (0.95, .6, .55, .6, .5, .5)[i]
            w = 0.62 if i % 2 else 0.42
            block("lime", M @ T(s * (OPEN - 0.06 + w / 2), ym, z + hq / 2), w, yd + (0.06 if i % 2 else 0), hq + 0.008, 0.035, 0.008)
            z += hq
    block("lime", M @ T(0, ym, SPR + math.sqrt(RAD ** 2 - CEN ** 2) + 0.30), 0.62, yd + 0.22, 0.95, 0.06, 0.01, 0.3)
    ring("iron", M @ T(0, WO + 0.20, SPR + 3.3, 0, -0.12), 0.30, 0.055, 14, 6)
    block("flag", M @ T(0, 13.45, 0.36), 4.5, 1.6, 0.72, 0.03, 0.0, keep=True)
    block("flag", M @ T(0, 13.05, 0.80), 4.5, 0.6, 0.30, 0.03, 0.0, keep=True)
    for s in (-1, 1):                                          # stepped buttresses and torches
        for y0, y1 in ((WO - 0.05, WO + 0.62),):
            prism("ashlar", M, [(y0, 0), (y1 + 0.1, 0), (y1 + 0.1, 1.2), (y1, 1.45), (y1, 4.2), (y1 - 0.3, 4.75), (y1 - 0.3, 5.7), (y0, 6.4)],
                  s * 3.55 - 0.42, s * 3.55 + 0.42, "x")
            Mc = M @ T(s * 3.55, y1 - 0.12, 4.52) @ Matrix.Rotation(-1.07, 4, "X")
            block("lime", Mc, 0.98, 0.72, 0.13, 0.03, 0.005)
        for yy, d in ((WI - 0.15, -1), (WO + 0.62, 1)):
            z = 3.0
            x = s * 3.4 if d < 0 else s * 3.55
            beam("iron", M @ Vector((x, yy - d * 0.06, z)), M @ Vector((x, yy + d * 0.26, z + 0.1)), 0.07, 0.07, 0.0, rough=0)
            Mt = M @ T(x, yy + d * 0.26, z)
            lathe("iron", Mt, [(0.05, -0.12), (0.10, 0.02), (0.19, 0.26), (0.13, 0.26)], 8)
            c = Mt @ Vector((0, 0, 0.18))
            flame(c.x, c.y, c.z, 0.85)


def lancet(M, x, z):
    """Glazed slit: limestone frame through the wall, amber glass and iron bars on both faces."""
    out = [(-.52, 0), (.52, 0), (.52, 1.7), (.30, 2.25), (0, 2.6), (-.30, 2.25), (-.52, 1.7)]
    prism("lime", M @ T(x, 0, z), out, WI - 0.08, WO + 0.08, "y", False)
    inn = [(-.27, .22), (.27, .22), (.27, 1.62), (.16, 1.98), (0, 2.2), (-.16, 1.98), (-.27, 1.62)]
    prism("glass", M @ T(x, 0, z), inn, WI - 0.115, WO + 0.115, "y")
    for y in (WI - 0.125, WO + 0.125):
        block("iron", M @ T(x, y, z + 1.18), 0.05, 0.05, 2.1, 0.0)
        for zz in (0.7, 1.3):
            block("iron", M @ T(x, y, z + zz), 0.62, 0.045, 0.05, 0.0)


def wall(M, s, x0, x1, crest):
    """Run of ashlar from x0 to x1 (times s) with a stepped broken crest of (x, z) points."""
    prism("ashlar", M, [(s * x0, 0)] + [(s * x, z) for x, z in crest] + [(s * x1, 0)], WI, WO - 0.08, "y")


def loose(M, s, spots):
    for x, z, w in spots:
        block("ashlar", M @ T(s * x, (WI + WO) / 2 + RND.uniform(-.1, .1), z + 0.25, RND.uniform(-.25, .25), RND.uniform(-.05, .05), RND.uniform(-.08, .08)),
              w, 0.95, 0.54, 0.05, 0.03)


def side(ang, s, crest, ruin):
    M = Matrix.Rotation(ang, 4, "Z")
    portal(M, crest)
    # sound wall towards the corner tower
    wall(M, s, 3.8, 11.2, [(3.8, 7.2), (5.0, 7.2), (5.0, 7.8), (6.1, 7.8), (6.1, 7.2), (6.9, 7.2), (6.9, 6.6), (7.8, 6.6), (7.8, 7.8),
                           (8.9, 7.8), (8.9, 7.2), (9.7, 7.2), (9.7, 8.4), (11.2, 8.4)])
    for y in (WI - 0.03, WO - 0.05):
        block("lime", M @ T(s * 7.0, y, 5.75), 6.4, 0.26, 0.24, 0.05, 0.0)
        block("lime", M @ T(s * 7.0, y, 1.20), 6.4, 0.24, 0.30, 0.06, 0.0)
    lancet(M, s * 5.6, 2.5)
    lancet(M, s * 7.7, 2.5)
    loose(M, s, ((5.4, 7.8, .8), (8.3, 7.8, .9), (10.0, 8.4, .7)))
    # ruined wall falling away to the mouth of the rift
    wall(M, -s, 3.8, 7.35, ruin)
    loose(M, -s, [((a[0] + b[0]) / 2, b[1] - 0.02, 0.62) for a, b in (ruin[2:4], ruin[6:8])])


def tower(sx, sy, top, broken):
    M = T(sx * 11.15, sy * 11.15, 0, math.atan2(-sy, -sx))
    h = top
    lathe("ashlar", M, [(2.42, 0), (2.42, 1.0), (2.2, 1.3), (2.1, h - 1.2), (2.1, h)], 24, turns=5)
    lathe("lime", M @ T(0, 0, h - 0.32), [(2.14, 0), (2.5, 0.30), (2.5, 0.62), (2.1, 0.64)], 24, turns=9)
    lathe("lime", M @ T(0, 0, 5.62), [(2.05, 0), (2.27, 0.08), (2.27, 0.24), (2.05, 0.34)], 24, turns=9)
    for k in range(10):
        a = TAU * (k + 0.5) / 10
        if k in broken:
            continue
        hh = 1.15 if (k % 4) else 0.75
        block("ashlar", M @ T(2.22 * math.cos(a), 2.22 * math.sin(a), h + 0.28 + hh / 2, a), 0.48, 0.88, hh, 0.05, 0.02)
        if hh > 1:
            block("lime", M @ T(2.22 * math.cos(a), 2.22 * math.sin(a), h + 0.28 + hh + 0.06, a), 0.60, 1.0, 0.16, 0.04, 0.01)
    for a, z in ((math.pi - 0.75, 3.0), (math.pi + 0.75, 3.0), (math.pi - 0.75, 7.6), (math.pi + 0.75, 7.6), (math.pi, 7.6)):
        Ml = M @ Matrix.Rotation(a, 4, "Z") @ T(0, 0, z)
        prism("lime", Ml, [(-.36, 0), (.36, 0), (.36, 1.2), (0, 1.7), (-.36, 1.2)], 1.9, 2.30, "x", False)
        prism("glass", Ml, [(-.16, .2), (.16, .2), (.16, 1.12), (0, 1.36), (-.16, 1.12)], 1.95, 2.335, "x")
        block("iron", Ml @ T(2.34, 0, 0.78), 0.045, 0.045, 1.3, 0.0)
    prism("flag", M, [(2.3 * math.cos(TAU * k / 24), 2.3 * math.sin(TAU * k / 24)) for k in range(24)], h + 0.1, h + 0.345, "z", False)
    p = M @ Vector((0, 0, h + 0.33))
    brazier(p.x, p.y, p.z, 1.9)


def great_arch():
    """Cracked arch leaping the rift from tower to tower; it carries the chains of the south repair."""
    M = Matrix.Rotation(math.pi / 4, 4, "Z")                    # local X runs from the south-west to the north-east tower
    A, H, z0 = 13.75, 6.7, 6.5
    pts = [(-A * math.cos(math.pi * i / 400), z0 + H * math.sin(math.pi * i / 400)) for i in range(401)]
    cum = [0.0]
    for a, b in zip(pts, pts[1:]):
        cum.append(cum[-1] + math.dist(a, b))
    n = 41
    slip = {11: 0.10, 12: 0.16, 13: 0.07, 27: -0.09, 28: -0.15, 29: -0.05}

    def at(s):
        i = max(0, min(399, next((k for k, c in enumerate(cum) if c > s), 400) - 1))
        t = (s - cum[i]) / (cum[i + 1] - cum[i])
        return Vector((pts[i][0] * (1 - t) + pts[i + 1][0] * t, 0, pts[i][1] * (1 - t) + pts[i + 1][1] * t))
    L = cum[-1] / n
    for i in range(n):
        c = at((i + 0.5) * L)
        d = (at((i + 1) * L) - at(i * L)).normalized()
        depth = 1.45 - 0.55 * math.sin(math.pi * (i + 0.5) / n)
        F = Matrix.Translation(c + Vector((0, slip.get(i, 0) * 0.8, 0))) @ Matrix.Rotation(-math.atan2(d.z, d.x), 4, "Y")
        if i == n // 2:
            block("lime", M @ F, L + 0.02, 1.35, depth + 0.5, 0.09, 0.01, 0.12)
            continue
        chipped = 0.72 if i in (12, 28) else 1.0
        block("lime" if i % 3 == 0 else "ashlar", M @ F, L + 0.05, 1.05 * chipped, depth * (0.86 if i in (12, 28) else 1), 0.05, 0.012, 0.03, keep=False)
    # iron clamps, heavy rings and long chains down to the south repair
    for i, tgt in ((15, (-1.32, -4.6, 1.16)), (18, (1.36, -3.5, 1.20))):
        c = at((i + 0.5) * L)
        d = (at((i + 1) * L) - at(i * L)).normalized()
        depth = 1.45 - 0.55 * math.sin(math.pi * (i + 0.5) / n)
        F = M @ Matrix.Translation(c) @ Matrix.Rotation(-math.atan2(d.z, d.x), 4, "Y")
        block("iron", F, 0.26, 1.42, depth + 0.42, 0.03)
        ring("iron", F @ T(0, 0, -depth / 2 - 0.52), 0.40, 0.078, 14, 6)
        chain(F @ Vector((0, 0, -depth / 2 - 0.92)), tgt, 0.0, 0.16, 0.060, 0.16)
        lathe("iron", T(tgt[0], tgt[1], tgt[2] - 0.12), [(0.13, 0), (0.13, 0.08), (0.07, 0.14)], 8)
        ring("iron", T(*tgt), 0.11, 0.04, 10, 6)


# --------------------------------------------------------------------------- assembly

def finalize(name, key, mat):
    V, F, U = BINS[key]
    me = bpy.data.meshes.new(name)
    me.from_pydata(V, [], F)
    layer = me.uv_layers.new(name="UVMap")
    layer.data.foreach_set("uv", [c for row in U for p in row for c in p])
    me.materials.append(mat)
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.set_sharp_from_angle(angle=math.radians({"iron": 95, "flame": 95, "ember": 95}.get(key, 52)))
    me.update()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    if key not in ("flame", "ember"):
        wn = ob.modifiers.new("Weighted", "WEIGHTED_NORMAL")
        wn.keep_sharp = True
        wn.weight = 60
    return ob


def build():
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    for b in BINS.values():
        for part in b:
            part.clear()
    mats = {
        "ashlar": textured("DressedDarkAshlar", "ashlar", 512),
        "flag": textured("WornFlagstone", "flag", 512),
        "lime": textured("WeatheredLimestone", "lime", 256),
        "rock": textured("RiftRock", "rock", 256),
        "oak": textured("WeatheredOak", "oak", 256),
        "iron": textured("RustedForgedIron", "iron", 256),
        "void": plain("AbyssDark", (0.0015, 0.0016, 0.002), 1.0, 1.0),
        "flame": plain("TorchFlame", (0.9, 0.35, 0.06), 0.6, 0.0, (1.0, 0.30, 0.05), 20.0),
        "ember": plain("EmberBed", (0.10, 0.03, 0.012), 0.9, 0.0, (1.0, 0.20, 0.03), 12.0),
        "glass": plain("AmberGlass", (0.25, 0.10, 0.02), 0.25, 0.0, (1.0, 0.42, 0.10), 2.2),
    }
    bank(1, 21)
    bank(-1, 34)
    rubble()
    causeway()
    timber()
    rings_and_chains()
    ruin_a = [(3.8, 5.4), (4.6, 5.4), (4.6, 4.8), (5.3, 4.8), (5.3, 3.6), (6.0, 3.6), (6.0, 2.4), (6.7, 2.4), (6.7, 1.5), (7.35, 1.35)]
    ruin_b = [(3.8, 6.0), (4.3, 6.0), (4.3, 4.2), (5.2, 4.2), (5.2, 3.0), (6.2, 3.0), (6.2, 1.8), (7.35, 1.6)]
    gable = [(4.0, 7.6), (3.2, 7.7), (3.2, 8.3), (2.0, 8.4), (2.0, 9.0), (-1.2, 9.0), (-1.2, 8.4), (-2.4, 8.3), (-2.4, 7.5), (-4.0, 7.4)]
    high = [(4.0, 8.4), (2.7, 8.4), (2.7, 9.0), (0.9, 9.0), (0.9, 8.5), (-0.6, 8.4), (-0.6, 7.9), (-2.9, 7.8), (-2.9, 7.0), (-4.0, 6.9)]

    def crest(c, s):
        return c if s > 0 else [(-x, z) for x, z in reversed(c)]
    side(0.0, 1, crest(high, 1), ruin_a)                        # north
    side(math.pi, 1, crest(gable, 1), ruin_b)                   # south
    side(-math.pi / 2, -1, crest(gable, -1), ruin_b)            # east
    side(math.pi / 2, -1, crest(high, -1), ruin_a)              # west
    tower(-1, -1, 10.6, (1, 2, 8))
    tower(1, 1, 12.2, (0, 6))
    great_arch()
    for x, y in ((-4.7, -7.9), (4.7, 7.9), (-8.9, -4.3), (8.9, 4.3)):
        brazier(x, y, FL, 1.15)
    brazier(3.65, -3.5, 0.72, 0.75)                            # fallen fires still burning in the rift
    brazier(-3.55, 3.5, 0.72, 0.75)
    names = {"ashlar": "AshlarWallsArchesTowers", "flag": "SplitFlagstoneFloor", "lime": "LimestoneVoussoirsTrim",
             "rock": "RiftCliffs", "oak": "OakPlankRepairs", "iron": "AnchorRingsChainsIronwork", "void": "AbyssFloor",
             "flame": "Flames", "ember": "Embers", "glass": "AmberLancets"}
    for key, mat in mats.items():
        finalize(names[key], key, mat)


if __name__ == "__main__":
    build()
