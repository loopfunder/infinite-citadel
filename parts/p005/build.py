import math
import bpy
import bmesh
from mathutils import Vector, Matrix


def _clear_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for mesh in list(bpy.data.meshes):
        bpy.data.meshes.remove(mesh)
    for mat in list(bpy.data.materials):
        bpy.data.materials.remove(mat)
    for img in list(bpy.data.images):
        bpy.data.images.remove(img)


def _hash2(ix, iy, seed=0):
    n = (ix * 374761393 + iy * 668265263 + seed * 1442695041) & 0x7FFFFFFF
    n = (((n >> 13) ^ n) * 1274126177) & 0xFFFFFFFF
    return (((n >> 16) ^ n) & 0xFFFF) / 65535.0


def _vnoise(x, y, seed=0):
    ix, iy = math.floor(x), math.floor(y)
    fx, fy = x - ix, y - iy
    ux, uy = fx * fx * (3.0 - 2.0 * fx), fy * fy * (3.0 - 2.0 * fy)
    a, b = _hash2(ix, iy, seed), _hash2(ix + 1, iy, seed)
    c, d = _hash2(ix, iy + 1, seed), _hash2(ix + 1, iy + 1, seed)
    return a + (b - a) * ux + (c - a) * uy + (a - b - c + d) * ux * uy


def _fbm(x, y, seed=0, octaves=3):
    v, amp, freq = 0.0, 0.5, 1.0
    for i in range(octaves):
        v += amp * _vnoise(x * freq, y * freq, seed + i * 31)
        freq *= 2.03
        amp *= 0.5
    return v


def _make_pbr_maps(prefix, size, base_rgb, rough, metal, mode="stone", seed=1):
    n_px = size * size
    alb, mr, nrm = [0.0] * (n_px * 4), [0.0] * (n_px * 4), [0.0] * (n_px * 4)
    heights = [0.0] * n_px

    for py in range(size):
        v = py / size
        for px in range(size):
            u = px / size
            idx = py * size + px
            h = _fbm(u * 8.0, v * 8.0, seed, 3)
            grain = _fbm(u * 24.0, v * 24.0, seed + 97, 2)
            if mode == "stone":
                rows, cols = 6.0, 3.0
                ry = v * rows
                row_i = math.floor(ry)
                fx = (u * cols + (0.5 if row_i % 2 else 0.0)) % 1.0
                fy = ry - row_i
                edge = min(fx, 1.0 - fx, fy, 1.0 - fy)
                mortar = (0.045 - edge) / 0.045 if edge < 0.045 else 0.0
                tint = (_hash2(math.floor(u * cols + (0.5 if row_i % 2 else 0.0)), row_i, seed + 5) - 0.5) * 0.14
                shade = 0.85 + 0.30 * h + 0.12 * grain + tint - 0.42 * mortar
                r_val = max(0.05, min(0.98, rough + 0.12 * mortar + (grain - 0.5) * 0.12))
                m_val = metal
                heights[idx] = 0.7 * h + 0.3 * grain - 0.8 * mortar
            elif mode == "wood":
                ring = 0.5 + 0.5 * math.sin(v * 48.0 + 3.5 * _fbm(u * 6.0, v * 12.0, seed, 2))
                plank = 1.0 if (u * 4.0) % 1.0 < 0.04 else 0.0
                shade = 0.80 + 0.25 * ring + 0.15 * grain - 0.45 * plank
                r_val = max(0.15, min(0.95, rough + (0.5 - ring) * 0.12 + 0.1 * plank))
                m_val = metal
                heights[idx] = 0.5 * ring + 0.3 * grain - 0.6 * plank
            else:
                pit = _fbm(u * 18.0, v * 18.0, seed + 13, 3)
                shade = 0.82 + 0.32 * h + 0.15 * pit
                r_val = max(0.08, min(0.95, rough + (0.5 - pit) * 0.18))
                m_val = max(0.0, min(1.0, metal - max(0.0, 0.45 - pit) * 0.25))
                heights[idx] = 0.6 * h + 0.4 * pit

            o = idx * 4
            alb[o] = max(0.0, min(1.0, base_rgb[0] * shade))
            alb[o + 1] = max(0.0, min(1.0, base_rgb[1] * shade))
            alb[o + 2] = max(0.0, min(1.0, base_rgb[2] * shade))
            alb[o + 3] = 1.0
            mr[o], mr[o + 1], mr[o + 2], mr[o + 3] = 1.0, r_val, m_val, 1.0

    strength = 2.0 if mode == "stone" else 1.4
    for py in range(size):
        py0, py1 = (py - 1) % size, (py + 1) % size
        for px in range(size):
            px0, px1 = (px - 1) % size, (px + 1) % size
            dx = (heights[py * size + px1] - heights[py * size + px0]) * strength
            dy = (heights[py1 * size + px] - heights[py0 * size + px]) * strength
            nx, ny, nz = -dx, -dy, 1.0
            inv = 1.0 / math.sqrt(nx * nx + ny * ny + nz * nz)
            o = (py * size + px) * 4
            nrm[o], nrm[o + 1], nrm[o + 2], nrm[o + 3] = 0.5 + 0.5 * nx * inv, 0.5 + 0.5 * ny * inv, 0.5 + 0.5 * nz * inv, 1.0

    def _img(suffix, data, cs):
        im = bpy.data.images.new(f"{prefix}_{suffix}", width=size, height=size, alpha=True)
        im.colorspace_settings.name = cs
        im.pixels.foreach_set(data)
        im.pack()
        return im

    return _img("albedo", alb, "sRGB"), _img("mr", mr, "Non-Color"), _img("normal", nrm, "Non-Color")


def _make_textured_material(name, imgs, normal_scale=1.0, coat_weight=0.0, coat_rough=0.2):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    ta = nt.nodes.new("ShaderNodeTexImage")
    ta.image = imgs[0]
    nt.links.new(ta.outputs["Color"], bsdf.inputs["Base Color"])
    tmr = nt.nodes.new("ShaderNodeTexImage")
    tmr.image = imgs[1]
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(tmr.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    tn = nt.nodes.new("ShaderNodeTexImage")
    tn.image = imgs[2]
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nm.inputs["Strength"].default_value = normal_scale
    nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    if coat_weight > 0.0:
        bsdf.inputs["Coat Weight"].default_value = coat_weight
        bsdf.inputs["Coat Roughness"].default_value = coat_rough
    return mat


def _add_box(bm, cx, cy, cz, sx, sy, sz, rot_z=0.0):
    mat = Matrix.Translation((cx, cy, cz)) @ Matrix.Rotation(rot_z, 4, "Z") @ Matrix.Diagonal((sx, sy, sz, 1.0))
    return bmesh.ops.create_cube(bm, size=1.0, matrix=mat)["verts"]


def _add_bevel_box(bm, cx, cy, cz, sx, sy, sz, bev=0.05, rot_z=0.0):
    verts = _add_box(bm, cx, cy, cz, sx, sy, sz, rot_z=rot_z)
    edges = list({e for v in verts for e in v.link_edges})
    bmesh.ops.bevel(bm, geom=edges, offset=bev, segments=1, affect="EDGES")


def _add_frustum(bm, cx, cy, z0, z1, rx0, ry0, rx1, ry1):
    v = [
        bm.verts.new((cx - rx0, cy - ry0, z0)), bm.verts.new((cx + rx0, cy - ry0, z0)),
        bm.verts.new((cx + rx0, cy + ry0, z0)), bm.verts.new((cx - rx0, cy + ry0, z0)),
        bm.verts.new((cx - rx1, cy - ry1, z1)), bm.verts.new((cx + rx1, cy - ry1, z1)),
        bm.verts.new((cx + rx1, cy + ry1, z1)), bm.verts.new((cx - rx1, cy + ry1, z1)),
    ]
    bm.faces.new((v[0], v[3], v[2], v[1]))
    bm.faces.new((v[4], v[5], v[6], v[7]))
    for i in range(4):
        j = (i + 1) % 4
        bm.faces.new((v[i], v[j], v[4 + j], v[4 + i]))


def _add_pyramid_cap(bm, cx, cy, zb, hx, hy, zt):
    v = [
        bm.verts.new((cx - hx, cy - hy, zb)), bm.verts.new((cx + hx, cy - hy, zb)),
        bm.verts.new((cx + hx, cy + hy, zb)), bm.verts.new((cx - hx, cy + hy, zb)),
        bm.verts.new((cx, cy, zt)),
    ]
    bm.faces.new((v[0], v[3], v[2], v[1]))
    for i in range(4):
        bm.faces.new((v[i], v[(i + 1) % 4], v[4]))


def _add_cyl(bm, p0, p1, r0, r1, segs=8):
    v0, v1 = Vector(p0), Vector(p1)
    dv = v1 - v0
    if dv.length < 1e-6:
        return
    za = dv.normalized()
    up = Vector((0.0, 0.0, 1.0)) if abs(za.z) < 0.9 else Vector((1.0, 0.0, 0.0))
    xa = up.cross(za).normalized()
    ya = za.cross(xa).normalized()
    r_a, r_b = [], []
    for i in range(segs):
        ang = 2.0 * math.pi * i / segs
        d = xa * math.cos(ang) + ya * math.sin(ang)
        r_a.append(bm.verts.new(v0 + d * r0))
        r_b.append(bm.verts.new(v1 + d * r1))
    bm.faces.new(list(reversed(r_a)))
    bm.faces.new(r_b)
    for i in range(segs):
        j = (i + 1) % segs
        bm.faces.new((r_a[i], r_a[j], r_b[j], r_b[i]))


def _add_sweep_beam(bm, pts, hw, hh):
    rings = []
    n = len(pts)
    for i, pt in enumerate(pts):
        p = Vector(pt)
        if i == 0:
            tan = (Vector(pts[1]) - p).normalized()
        elif i == n - 1:
            tan = (p - Vector(pts[-2])).normalized()
        else:
            tan = (Vector(pts[i + 1]) - Vector(pts[i - 1])).normalized()
        up_ref = Vector((0.0, 0.0, 1.0)) if abs(tan.z) < 0.95 else Vector((1.0, 0.0, 0.0))
        side = tan.cross(up_ref).normalized()
        up = side.cross(tan).normalized()
        rings.append([
            bm.verts.new(p - side * hw - up * hh),
            bm.verts.new(p + side * hw - up * hh),
            bm.verts.new(p + side * hw + up * hh),
            bm.verts.new(p - side * hw + up * hh),
        ])
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])
    for i in range(n - 1):
        r0, r1 = rings[i], rings[i + 1]
        for k in range(4):
            nk = (k + 1) % 4
            bm.faces.new((r0[k], r0[nk], r1[nk], r1[k]))


def _add_gear(bm, cx, cy, cz, radius, thickness, teeth=16, spokes=6):
    hub_r = radius * 0.24
    rim_in = radius * 0.78
    rim_out = radius * 0.92
    half_t = thickness * 0.5
    _add_cyl(bm, (cx, cy - half_t * 1.3, cz), (cx, cy + half_t * 1.3, cz), hub_r, hub_r, 10)
    for s in range(spokes):
        ang = 2.0 * math.pi * s / spokes
        ca, sa = math.cos(ang), math.sin(ang)
        _add_cyl(bm, (cx + hub_r * 0.8 * ca, cy, cz + hub_r * 0.8 * sa),
                 (cx + (rim_in + 0.05) * ca, cy, cz + (rim_in + 0.05) * sa), thickness * 0.35, thickness * 0.30, 6)
    segs = teeth * 2
    rm = 0.5 * (rim_in + rim_out)
    for i in range(segs):
        a0, a1 = 2.0 * math.pi * i / segs, 2.0 * math.pi * (i + 1) / segs
        am = 0.5 * (a0 + a1)
        _add_sweep_beam(bm, [
            (cx + rm * math.cos(a0), cy, cz + rm * math.sin(a0)),
            (cx + rm * math.cos(a1), cy, cz + rm * math.sin(a1)),
        ], (rim_out - rim_in) * 0.5, half_t)
        if i % 2 == 0:
            _add_cyl(bm, (cx + (rim_out - 0.03) * math.cos(am), cy, cz + (rim_out - 0.03) * math.sin(am)),
                     (cx + radius * math.cos(am), cy, cz + radius * math.sin(am)), thickness * 0.32, thickness * 0.20, 4)


def _finalize_object(name, bm, mat, uv_scale=0.18):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    uv_layer = bm.loops.layers.uv.verify()
    for face in bm.faces:
        n = face.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in face.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                loop[uv_layer].uv = (co.x * uv_scale, co.y * uv_scale)
            elif ax >= ay and ax >= az:
                loop[uv_layer].uv = (co.y * uv_scale, co.z * uv_scale)
            else:
                loop[uv_layer].uv = (co.x * uv_scale, co.z * uv_scale)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.data.materials.append(mat)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def build():
    _clear_scene()

    sump_imgs = _make_pbr_maps("WetBasaltSump", 256, (0.118, 0.128, 0.150), 0.544, 0.032, "stone", 15)
    bronze_imgs = _make_pbr_maps("OiledBronzeRatchet", 256, (0.475, 0.356, 0.207), 0.291, 0.858, "metal", 29)
    iron_imgs = _make_pbr_maps("ForgedWardenIron", 256, (0.160, 0.169, 0.191), 0.364, 0.856, "metal", 43)
    granite_imgs = _make_pbr_maps("WeatheredGraniteTrim", 256, (0.396, 0.373, 0.339), 0.779, 0.031, "stone", 59)
    ashlar_imgs = _make_pbr_maps("DarkShaftAshlar", 256, (0.184, 0.192, 0.214), 0.883, 0.032, "stone", 73)
    oak_imgs = _make_pbr_maps("WeatheredHoistOak", 256, (0.324, 0.218, 0.128), 0.662, 0.019, "wood", 89)

    mat_sump = _make_textured_material("WetBasaltSump", sump_imgs, 1.0, coat_weight=0.45, coat_rough=0.22)
    mat_bronze = _make_textured_material("OiledBronzeRatchet", bronze_imgs, 0.85)
    mat_iron = _make_textured_material("ForgedWardenIron", iron_imgs, 0.85)
    mat_granite = _make_textured_material("WeatheredGraniteTrim", granite_imgs, 1.0)
    mat_ashlar = _make_textured_material("DarkShaftAshlar", ashlar_imgs, 1.0)
    mat_oak = _make_textured_material("WeatheredHoistOak", oak_imgs, 0.85)

    mat_flame = bpy.data.materials.new("WardenTorchFlame")
    mat_flame.use_nodes = True
    bsdf_f = mat_flame.node_tree.nodes.get("Principled BSDF")
    bsdf_f.inputs["Base Color"].default_value = (1.0, 0.52, 0.12, 1.0)
    bsdf_f.inputs["Metallic"].default_value = 0.0
    bsdf_f.inputs["Roughness"].default_value = 0.38
    bsdf_f.inputs["Emission Color"].default_value = (1.0, 0.55, 0.14, 1.0)
    bsdf_f.inputs["Emission Strength"].default_value = 14.0

    # 1. BasaltShaftPlinth: [-11.2, -11.2, 0] .. [11.2, 11.2, 0.75]
    bm = bmesh.new()
    _add_box(bm, 0.0, 0.0, 0.12, 22.4, 22.4, 0.24)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            _add_bevel_box(bm, sx * 7.8, sy * 7.8, 0.375, 6.8, 6.8, 0.75, 0.04)
    _finalize_object("BasaltShaftPlinth", bm, mat_sump, 0.16)

    # 2. OctagonalShaftMasonry: [-12.3667, -12.3667, 0] .. [12.3667, 12.3667, 16.045]
    bm = bmesh.new()
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            cx, cy = sx * 9.5, sy * 9.5
            _add_frustum(bm, cx, cy, 0.0, 3.0, 2.35, 2.35, 2.0, 2.0)
            _add_bevel_box(bm, cx, cy, 8.8, 3.9, 3.9, 12.6, 0.08)
            _add_frustum(bm, sx * 11.4, sy * 11.4, 0.0, 3.2, 0.96, 0.96, 0.86, 0.86)
            _add_bevel_box(bm, sx * 11.4, sy * 11.4, 6.4, 1.72, 1.72, 6.8, 0.08)
            for mx in (-1.35, 0.0, 1.35):
                for my in (-1.35, 0.0, 1.35):
                    if abs(mx) < 0.1 and abs(my) < 0.1:
                        continue
                    _add_bevel_box(bm, cx + mx, cy + my, 15.20, 0.95, 0.95, 1.65, 0.05)
    for rot in (0.0, math.pi * 0.5, math.pi, -math.pi * 0.5):
        cr, sr = math.cos(rot), math.sin(rot)
        def _r(lx, ly):
            return lx * cr - ly * sr, lx * sr + ly * cr
        for side in (-1.0, 1.0):
            px, py = _r(side * 4.75, 9.8)
            _add_bevel_box(bm, px, py, 7.0, 3.6, 2.0, 14.0, 0.07, rot)
        wx, wy = _r(0.0, 9.8)
        _add_bevel_box(bm, wx, wy, 7.5, 6.2, 2.0, 2.2, 0.05, rot)
        _add_bevel_box(bm, wx, wy, 13.0, 13.0, 2.0, 2.4, 0.06, rot)
        for mx in (-4.4, -2.2, 0.0, 2.2, 4.4):
            px, py = _r(mx, 9.8)
            _add_bevel_box(bm, px, py, 14.45, 0.95, 0.95, 1.25, 0.05, rot)
    _finalize_object("OctagonalShaftMasonry", bm, mat_ashlar, 0.18)

    # 3. GraniteArchesAndCornices: [-12.405, -12.405, 0] .. [12.38, 12.38, 17.50]
    bm = bmesh.new()
    # Octagonal sump pit curb
    for i in range(8):
        a0, a1 = 2.0 * math.pi * (i + 0.5) / 8, 2.0 * math.pi * (i + 1.5) / 8
        _add_sweep_beam(bm, [
            (4.85 * math.cos(a0), 4.85 * math.sin(a0), 0.55),
            (4.85 * math.cos(a1), 4.85 * math.sin(a1), 0.55),
        ], 0.45, 0.38)
    for rot in (0.0, math.pi * 0.5, math.pi, -math.pi * 0.5):
        cr, sr = math.cos(rot), math.sin(rot)
        def _r3(lx, ly):
            return lx * cr - ly * sr, lx * sr + ly * cr
        for st in range(3):
            sx, sy = _r3(0.0, 11.98 - st * 0.6)
            _add_bevel_box(bm, sx, sy, 0.16 * (st + 1), 6.8, 0.80, 0.32 * (st + 1), 0.03, rot)
        # Lower portal arch + upper gallery arch
        for base_z, span, rise in ((4.2, 2.75, 2.4), (9.8, 2.65, 2.1)):
            apts = []
            for s in range(11):
                ang = math.pi * (1.0 - s / 10.0)
                ax, ay = _r3(span * math.cos(ang), 9.8)
                apts.append((ax, ay, base_z + rise * math.sin(ang)))
            _add_sweep_beam(bm, apts, 1.20, 0.32)
        cx, cy = _r3(0.0, 9.8)
        _add_bevel_box(bm, cx, cy, 8.2, 13.0, 2.35, 0.36, 0.04, rot)
        _add_bevel_box(bm, cx, cy, 13.95, 13.0, 2.35, 0.36, 0.04, rot)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            cx, cy = sx * 9.5, sy * 9.5
            _add_bevel_box(bm, cx, cy, 14.9, 4.2, 4.2, 0.36, 0.04)
            _add_pyramid_cap(bm, cx, cy, 15.0, 1.80, 1.80, 16.20)
            _add_pyramid_cap(bm, sx * 11.4, sy * 11.4, 9.75, 0.90, 0.90, 10.85)
    # Roof cross-arches up to z=17.50
    for ang_deg in (0.0, 90.0):
        ang = math.radians(ang_deg)
        ca, sa = math.cos(ang), math.sin(ang)
        pts = []
        for s in range(15):
            t = (s / 14.0) * 2.0 - 1.0
            r = t * 9.8
            z = 14.2 + 3.15 * (1.0 - t * t)
            pts.append((r * ca, r * sa, z))
        _add_sweep_beam(bm, pts, 0.42, 0.36)
    _finalize_object("GraniteArchesAndCornices", bm, mat_granite, 0.18)

    # 4. IronGrateBalconies: [-10.20, -10.215, 0.70] .. [10.21, 10.205, 13.00]
    bm = bmesh.new()
    for gz in (5.30, 10.30):
        for i in range(8):
            a0, a1 = 2.0 * math.pi * i / 8, 2.0 * math.pi * (i + 1) / 8
            for r_ring in (4.5, 6.2, 7.6):
                _add_cyl(bm, (r_ring * math.cos(a0), r_ring * math.sin(a0), gz),
                         (r_ring * math.cos(a1), r_ring * math.sin(a1), gz), 0.10, 0.10, 6)
        for s in range(16):
            ang = 2.0 * math.pi * s / 16
            _add_cyl(bm, (4.4 * math.cos(ang), 4.4 * math.sin(ang), gz),
                     (9.9 * math.cos(ang), 9.9 * math.sin(ang), gz), 0.08, 0.08, 6)
    # Upper gallery window prison bars
    for rot in (0.0, math.pi * 0.5, math.pi, -math.pi * 0.5):
        cr, sr = math.cos(rot), math.sin(rot)
        for bx in (-1.8, -0.9, 0.0, 0.9, 1.8):
            px, py = bx * cr - 9.8 * sr, bx * sr + 9.8 * cr
            _add_cyl(bm, (px, py, 8.35), (px, py, 12.10), 0.06, 0.06, 6)
    _finalize_object("IronGrateBalconies", bm, mat_iron, 0.25)

    # 5. TimberLiftCageAndGantry: [-9.8, -2.89, 0.22] .. [9.8, 2.89, 15.775]
    bm = bmesh.new()
    # Floor guide skids inside pit (z=0.22..0.58) touching plinth
    for sy in (-1.0, 1.0):
        _add_bevel_box(bm, 0.0, sy * 2.35, 0.40, 5.2, 0.48, 0.36, 0.03)
    # Central suspended oak hoist cage (z=5.81..10.51)
    _add_bevel_box(bm, 0.0, 0.0, 6.00, 4.75, 4.75, 0.38, 0.03)
    _add_bevel_box(bm, 0.0, 0.0, 10.35, 4.75, 4.75, 0.32, 0.03)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            _add_bevel_box(bm, sx * 2.19, sy * 2.19, 8.18, 0.34, 0.34, 4.35, 0.02)
    # Overhead oak gantry beams spanning x=-9.8..9.8 with diagonal knee braces
    for sy in (-1.0, 1.0):
        _add_bevel_box(bm, 0.0, sy * 2.15, 15.35, 19.6, 0.85, 0.85, 0.04)
        for sx in (-1.0, 1.0):
            _add_sweep_beam(bm, [(sx * 9.1, sy * 2.15, 13.22), (sx * 6.5, sy * 2.15, 15.20)], 0.24, 0.28)
    _finalize_object("TimberLiftCageAndGantry", bm, mat_oak, 0.22)

    # 6. BronzeRatchetGearsAndSheaves: [-6.9455, -1.83, 11.38] .. [6.9455, 1.83, 17.3654]
    bm = bmesh.new()
    for gx in (-2.4, 0.0, 2.4):
        _add_gear(bm, gx, 0.0, 16.05, 0.96, 0.28, teeth=16, spokes=6)
    for sx in (-1.0, 1.0):
        _add_gear(bm, sx * 5.8, 0.0, 15.95, 0.52, 0.22, teeth=12, spokes=4)
        _add_gear(bm, sx * 3.8, 0.0, 11.80, 0.42, 0.22, teeth=10, spokes=4)
    _finalize_object("BronzeRatchetGearsAndSheaves", bm, mat_bronze, 0.25)

    # 7. IronWinchesAndGuideRails: [-12.36, -8.9889, 0.1] .. [12.36, 12.36, 17.9954]
    bm = bmesh.new()
    # 4 vertical cage guide rails connecting plinth (z=0.10) to overhead gantry (z=15.4)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            _add_cyl(bm, (sx * 2.35, sy * 2.35, 0.10), (sx * 2.35, sy * 2.35, 15.45), 0.11, 0.11, 8)
    # Overhead iron winch drum & A-frame trusses up to 17.9954
    _add_cyl(bm, (-6.2, 0.0, 16.05), (6.2, 0.0, 16.05), 0.34, 0.34, 12)
    _add_cyl(bm, (-4.1, 0.0, 11.80), (4.1, 0.0, 11.80), 0.14, 0.14, 8)
    for sx in (-1.0, 1.0):
        _add_cyl(bm, (sx * 3.8, 0.0, 11.80), (sx * 3.8, 0.0, 16.05), 0.10, 0.10, 6)
        for sy in (-1.0, 1.0):
            _add_cyl(bm, (sx * 5.2, sy * 2.15, 15.35), (sx * 3.0, 0.0, 17.88), 0.12, 0.12, 6)
            _add_cyl(bm, (sx * 5.2, sy * 2.15, 15.35), (sx * 5.8, 0.0, 16.05), 0.10, 0.10, 6)
    _add_cyl(bm, (-3.0, 0.0, 17.875), (3.0, 0.0, 17.875), 0.12, 0.12, 8)
    _add_cyl(bm, (0.0, 0.0, 16.05), (0.0, 0.0, 17.88), 0.10, 0.10, 6)
    # Octagonal balcony guardrails (z=5.30..6.40 and 10.30..11.40)
    for gz in (5.30, 10.30):
        for i in range(8):
            a0, a1 = 2.0 * math.pi * i / 8, 2.0 * math.pi * (i + 1) / 8
            p0 = (4.5 * math.cos(a0), 4.5 * math.sin(a0))
            p1 = (4.5 * math.cos(a1), 4.5 * math.sin(a1))
            _add_cyl(bm, (*p0, gz), (*p0, gz + 1.05), 0.06, 0.06, 6)
            _add_cyl(bm, (*p0, gz + 1.02), (*p1, gz + 1.02), 0.055, 0.055, 6)
    # Wall torch sconces
    for rot in (0.0, math.pi * 0.5, math.pi, -math.pi * 0.5):
        cr, sr = math.cos(rot), math.sin(rot)
        for side in (-1.0, 1.0):
            for tz in (4.35, 11.45):
                wx, wy = side * 3.8 * cr - 10.6 * sr, side * 3.8 * sr + 10.6 * cr
                bx, by = side * 3.8 * cr - 10.95 * sr, side * 3.8 * sr + 10.95 * cr
                _add_cyl(bm, (wx, wy, tz - 0.15), (bx, by, tz + 0.15), 0.05, 0.07, 6)
                _add_cyl(bm, (bx, by, tz - 0.20), (bx, by, tz + 0.25), 0.06, 0.13, 8)
    _finalize_object("IronWinchesAndGuideRails", bm, mat_iron, 0.25)

    # 8. CatenaryChainsAndManacles: [-8.4767, -8.4762, 2.6914] .. [8.4811, 8.4779, 16.7653]
    bm = bmesh.new()
    # Vertical lift chains from overhead winch down to hoist cage
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            _add_cyl(bm, (sx * 1.6, sy * 1.6, 10.45), (sx * 1.6, 0.0, 16.05), 0.06, 0.06, 6)
    # Horizontal catenary chain from central drum to outer sheaves
    for sx in (-1.0, 1.0):
        pts = []
        for s in range(9):
            t = s / 8.0
            x = sx * (0.2 + t * 5.6)
            z = 16.65 - 0.55 * math.sin(t * math.pi)
            pts.append((x, 0.0, z))
        for s in range(8):
            _add_cyl(bm, pts[s], pts[s + 1], 0.055, 0.055, 6)
    # Hanging wall manacles anchored directly into lower shaft masonry piers (y=±8.8, x=±4.75)
    for rot in (0.0, math.pi * 0.5, math.pi, -math.pi * 0.5):
        cr, sr = math.cos(rot), math.sin(rot)
        for side in (-1.0, 1.0):
            ax = side * 4.5 * cr - 9.05 * sr
            ay = side * 4.5 * sr + 9.05 * cr
            tx = side * 4.5 * cr - 8.35 * sr
            ty = side * 4.5 * sr + 8.35 * cr
            _add_cyl(bm, (ax, ay, 4.25), (tx, ty, 4.15), 0.06, 0.05, 6)
            _add_cyl(bm, (tx, ty, 4.15), (tx, ty, 2.75), 0.04, 0.04, 6)
            _add_cyl(bm, (tx, ty, 2.70), (tx, ty, 2.95), 0.14, 0.14, 8)
    _finalize_object("CatenaryChainsAndManacles", bm, mat_iron, 0.3)

    # 9. WardenTorchFlames: [-12.33, -12.33, 4.46] .. [12.33, 4.22, 12.20]
    bm = bmesh.new()
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            _add_cyl(bm, (sx * 2.19, sy * 2.19, 10.48), (sx * 2.19, sy * 2.19, 11.15), 0.16, 0.02, 8)
    for rot in (0.0, math.pi * 0.5, math.pi, -math.pi * 0.5):
        cr, sr = math.cos(rot), math.sin(rot)
        for side in (-1.0, 1.0):
            for tz in (4.55, 11.65):
                fx, fy = side * 3.8 * cr - 10.95 * sr, side * 3.8 * sr + 10.95 * cr
                _add_cyl(bm, (fx, fy, tz), (fx, fy, tz + 0.62), 0.13, 0.015, 8)
    _finalize_object("WardenTorchFlames", bm, mat_flame, 0.5)


if __name__ == "__main__":
    build()
