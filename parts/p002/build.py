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
            elif mode == "water":
                wave = 0.5 + 0.5 * math.sin(u * 18.0 + 2.5 * _fbm(u * 6.0, v * 6.0, seed, 2)) * math.cos(v * 18.0)
                shade = 0.85 + 0.28 * wave + 0.12 * h
                r_val = max(0.04, min(0.30, rough + (0.5 - wave) * 0.05))
                m_val = metal
                heights[idx] = 0.6 * wave + 0.4 * h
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

    strength = 2.2 if mode == "stone" else 1.2 if mode == "water" else 1.5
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


def _make_textured_material(name, imgs, normal_scale=1.0):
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

    bronze_imgs = _make_pbr_maps("p002_patina_bronze", 256, (0.458, 0.360, 0.207), 0.307, 0.849, "metal", 17)
    ashlar_imgs = _make_pbr_maps("p002_cistern_ashlar", 256, (0.213, 0.234, 0.243), 0.791, 0.002, "stone", 29)
    water_imgs = _make_pbr_maps("p002_cistern_water", 256, (0.065, 0.132, 0.155), 0.086, 0.052, "water", 41)
    granite_imgs = _make_pbr_maps("p002_weathered_granite", 256, (0.442, 0.428, 0.387), 0.763, 0.001, "stone", 59)
    iron_imgs = _make_pbr_maps("p002_chain_iron", 256, (0.249, 0.248, 0.268), 0.312, 0.861, "metal", 71)

    mat_bronze = _make_textured_material("PatinatedBronze", bronze_imgs, 0.95)
    mat_ashlar = _make_textured_material("DarkCisternAshlar", ashlar_imgs, 1.15)
    mat_water = _make_textured_material("DeepCisternWater", water_imgs, 0.90)
    mat_granite = _make_textured_material("WeatheredGranite", granite_imgs, 1.05)
    mat_iron = _make_textured_material("WroughtBalustradeIron", iron_imgs, 1.05)

    mat_flame = bpy.data.materials.new("CisternAmberFlame")
    mat_flame.use_nodes = True
    bsdf = mat_flame.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.98, 0.46, 0.10, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.4
    bsdf.inputs["Emission Color"].default_value = (1.0, 0.52, 0.12, 1.0)
    bsdf.inputs["Emission Strength"].default_value = 7.0

    mat_cascade = bpy.data.materials.new("PouringWaterCascade")
    mat_cascade.use_nodes = True
    nt_c = mat_cascade.node_tree
    bsdf_c = nt_c.nodes.get("Principled BSDF")
    bsdf_c.inputs["Base Color"].default_value = (0.24, 0.33, 0.36, 1.0)
    bsdf_c.inputs["Metallic"].default_value = 0.05
    bsdf_c.inputs["Roughness"].default_value = 0.12
    tn_c = nt_c.nodes.new("ShaderNodeTexImage")
    tn_c.image = water_imgs[2]
    nm_c = nt_c.nodes.new("ShaderNodeNormalMap")
    nm_c.inputs["Strength"].default_value = 0.80
    nt_c.links.new(tn_c.outputs["Color"], nm_c.inputs["Color"])
    nt_c.links.new(nm_c.outputs["Normal"], bsdf_c.inputs["Normal"])

    # 1. CisternBasinWalls: [-12.075, -12.075, 0] .. [12.075, 12.075, 12.075]
    bm = bmesh.new()
    _add_box(bm, 0.0, 0.0, 0.30, 23.2, 23.2, 0.60)
    _add_frustum(bm, 0.0, 0.0, 0.50, 3.00, 4.02, 4.02, 2.25, 2.25)
    # Perimeter basin walls
    for rot in (0.0, math.pi * 0.5, math.pi, -math.pi * 0.5):
        cr, sr = math.cos(rot), math.sin(rot)
        _add_bevel_box(bm, -11.0 * sr, 11.0 * cr, 1.05, 22.8, 2.15, 2.10, 0.08, rot)
        # N/S/E/W arched gateway piers
        for side in (-1.0, 1.0):
            px = side * 3.1 * cr - 10.2 * sr
            py = side * 3.1 * sr + 10.2 * cr
            _add_bevel_box(bm, px, py, 5.4, 2.0, 2.3, 6.8, 0.08, rot)
        _add_bevel_box(bm, -10.2 * sr, 10.2 * cr, 8.75, 8.2, 2.3, 1.45, 0.06, rot)
    # 4 corner towers
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            cx, cy = sx * 9.5, sy * 9.5
            _add_frustum(bm, cx, cy, 0.0, 2.6, 2.15, 2.15, 1.72, 1.72)
            _add_bevel_box(bm, cx, cy, 6.65, 2.75, 2.75, 8.2, 0.08)
            _add_bevel_box(bm, cx, cy, 11.375, 3.15, 3.15, 1.40, 0.06)
    _finalize_object("CisternBasinWalls", bm, mat_ashlar, 0.18)

    # 2. FloodedCisternWater: [-9.95, -9.95, 0.51] .. [9.95, 9.95, 1.65]
    bm = bmesh.new()
    _add_box(bm, 0.0, 0.0, 1.08, 19.90, 19.90, 1.14)
    _finalize_object("FloodedCisternWater", bm, mat_water, 0.14)

    # 3. GraniteWalkwaysAndGargoyles: [-13.025, -13.025, 0] .. [13.025, 13.94, 13.025]
    bm = bmesh.new()
    for rot in (0.0, math.pi * 0.5, math.pi, -math.pi * 0.5):
        cr, sr = math.cos(rot), math.sin(rot)
        def _r(lx, ly):
            return lx * cr - ly * sr, lx * sr + ly * cr
        # Perimeter coping deck
        wx, wy = _r(0.0, 10.95)
        _add_bevel_box(bm, wx, wy, 2.25, 23.8, 2.35, 0.42, 0.04, rot)
        # 4-step entry stairs reaching +/-13.025
        for st in range(4):
            yc = 12.60 - st * 0.55
            zh = 0.58 * (st + 1)
            sx, sy = _r(0.0, yc)
            _add_bevel_box(bm, sx, sy, zh * 0.5, 5.2, 0.85, zh, 0.03, rot)
        # Arched stone footbridge from perimeter deck to central platform
        pts = []
        for s in range(11):
            t = s / 10.0
            ly = 10.2 - t * 8.4
            lz = 2.35 + 0.78 * math.sin(t * math.pi * 0.5)
            bx, by = _r(0.0, ly)
            pts.append((bx, by, lz))
        _add_sweep_beam(bm, pts, 1.25, 0.25)
        # Gateway arch voussoirs + parapet cap
        apts = []
        for s in range(13):
            ang = math.pi * (1.0 - s / 12.0)
            lx = 2.2 * math.cos(ang)
            lz = 5.4 + 2.8 * math.sin(ang)
            ax, ay = _r(lx, 10.2)
            apts.append((ax, ay, lz))
        _add_sweep_beam(bm, apts, 1.25, 0.30)
        cx, cy = _r(0.0, 10.2)
        _add_bevel_box(bm, cx, cy, 9.55, 8.6, 2.6, 0.35, 0.04, rot)

    # Central crossing platform (2.84 x 2.84 at z=3.07)
    _add_bevel_box(bm, 0.0, 0.0, 2.95, 4.4, 4.4, 0.36, 0.06)
    _add_bevel_box(bm, 0.0, 0.0, 3.05, 2.84, 2.84, 0.24, 0.04, math.pi * 0.25)

    # Corner tower caps (up to 13.94), diagonal aqueduct ribs, central oculus, and gargoyle spouts
    oc_segs, oc_r = 16, 1.77
    for i in range(oc_segs):
        a0, a1 = 2.0 * math.pi * i / oc_segs, 2.0 * math.pi * (i + 1) / oc_segs
        _add_sweep_beam(bm, [
            (oc_r * math.cos(a0), oc_r * math.sin(a0), 13.55),
            (oc_r * math.cos(a1), oc_r * math.sin(a1), 13.55),
        ], 0.36, 0.34)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            cx, cy = sx * 9.5, sy * 9.5
            _add_bevel_box(bm, cx, cy, 12.15, 3.55, 3.55, 0.34, 0.05)
            _add_pyramid_cap(bm, cx, cy, 12.30, 1.50, 1.50, 13.94)
            # Diagonal aqueduct arch rib from corner tower to central oculus
            ang = math.atan2(sy, sx)
            ca, sa = math.cos(ang), math.sin(ang)
            r0 = math.hypot(cx, cy) - 1.0
            r1 = oc_r - 0.1
            rpts = []
            for s in range(11):
                t = s / 10.0
                r = r0 + (r1 - r0) * t
                z = 10.4 + 3.20 * math.sin(t * math.pi * 0.5)
                rpts.append((r * ca, r * sa, z))
            _add_sweep_beam(bm, rpts, 0.30, 0.34)
            # Carved diagonal gargoyle spout projecting from corner tower inward
            g_base = Vector((cx - sx * 1.1, cy - sy * 1.1, 6.2))
            g_tip = Vector((sx * 5.45, sy * 5.45, 5.85))
            _add_sweep_beam(bm, [g_base, g_tip], 0.42, 0.32)
            _add_frustum(bm, g_base.x - sx * 0.4, g_base.y - sy * 0.4, 5.4, 6.7, 0.65, 0.65, 0.35, 0.35)
            # Sculpted gargoyle wings
            perp = Vector((-sa, ca, 0.0))
            mid = g_base.lerp(g_tip, 0.45)
            for ws in (-1.0, 1.0):
                w_end = mid + perp * (ws * 1.15) + Vector((0.0, 0.0, 0.75))
                _add_sweep_beam(bm, [mid, w_end], 0.14, 0.22)
    _finalize_object("GraniteWalkwaysAndGargoyles", bm, mat_granite, 0.18)

    # 4. BronzeAqueductAccents: [-9.745, -9.76, 3.05] .. [9.745, 9.76, 13.68]
    bm = bmesh.new()
    for i in range(oc_segs):
        a0, a1 = 2.0 * math.pi * i / oc_segs, 2.0 * math.pi * (i + 1) / oc_segs
        _add_sweep_beam(bm, [
            (oc_r * math.cos(a0), oc_r * math.sin(a0), 13.60),
            (oc_r * math.cos(a1), oc_r * math.sin(a1), 13.60),
        ], 0.16, 0.08)
    # Central deck bronze inlay ring (z=3.05..3.18)
    for i in range(12):
        a0, a1 = 2.0 * math.pi * i / 12, 2.0 * math.pi * (i + 1) / 12
        _add_sweep_beam(bm, [
            (1.65 * math.cos(a0), 1.65 * math.sin(a0), 3.13),
            (1.65 * math.cos(a1), 1.65 * math.sin(a1), 3.13),
        ], 0.12, 0.06)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            # Gargoyle bronze mouth collar
            _add_cyl(bm, (sx * 5.75, sy * 5.75, 5.95), (sx * 5.35, sy * 5.35, 5.82), 0.26, 0.22, 10)
            # Corner spire base collar (grounded on tower pyramid cap, r_pyr at z=13.45 is 0.45)
            _add_cyl(bm, (sx * 9.5, sy * 9.5, 13.35), (sx * 9.5, sy * 9.5, 13.68), 0.56, 0.22, 8)
    _finalize_object("BronzeAqueductAccents", bm, mat_bronze, 0.25)

    # 5. GargoyleWaterCascades: [-5.555, -5.555, 1.45] .. [5.555, 5.555, 5.92]
    bm = bmesh.new()
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            pts = []
            for s in range(13):
                t = s / 12.0
                r_xy = 5.45 - t * 2.05
                z = 5.85 - (5.85 - 1.45) * (t ** 1.7)
                pts.append((sx * r_xy, sy * r_xy, z))
            for i in range(len(pts) - 1):
                r0 = 0.16 + 0.08 * (i / len(pts))
                r1 = 0.16 + 0.08 * ((i + 1) / len(pts))
                _add_cyl(bm, pts[i], pts[i + 1], r0, r1, 8)
            # Splash foam rings on water surface
            fx, fy = sx * 3.40, sy * 3.40
            for ring_r in (0.48, 0.82):
                for i in range(12):
                    a0, a1 = 2.0 * math.pi * i / 12, 2.0 * math.pi * (i + 1) / 12
                    _add_cyl(bm, (fx + ring_r * math.cos(a0), fy + ring_r * math.sin(a0), 1.66),
                             (fx + ring_r * math.cos(a1), fy + ring_r * math.sin(a1), 1.66), 0.09, 0.09, 6)
    _finalize_object("GargoyleWaterCascades", bm, mat_cascade, 0.3)

    # 6. IronBalustradeChains: [-9.79, -9.79, 3.05] .. [9.79, 9.79, 4.56]
    bm = bmesh.new()
    for rot in (0.0, math.pi * 0.5, math.pi, -math.pi * 0.5):
        cr, sr = math.cos(rot), math.sin(rot)
        def _r6(lx, ly):
            return lx * cr - ly * sr, lx * sr + ly * cr
        for side in (-1.0, 1.0):
            post_ys = [2.2, 4.7, 7.2, 9.75]
            posts = []
            for py in post_ys:
                px, pwy = _r6(side * 1.15, py)
                z_base = 2.35 + 0.78 * math.sin(((10.2 - py) / 8.4) * math.pi * 0.5) if py < 9.7 else 2.40
                _add_cyl(bm, (px, pwy, z_base - 0.20), (px, pwy, z_base + 1.15), 0.07, 0.055, 6)
                posts.append((px, pwy, z_base + 0.95))
            for i in range(len(posts) - 1):
                p0, p1 = Vector(posts[i]), Vector(posts[i + 1])
                cpts = []
                for s in range(7):
                    t = s / 6.0
                    c = p0.lerp(p1, t)
                    c.z -= 0.22 * math.sin(t * math.pi)
                    cpts.append(c)
                for s in range(6):
                    _add_cyl(bm, cpts[s], cpts[s + 1], 0.035, 0.035, 6)
    # 4 corner iron tripod braziers around central platform
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            bx, by = sx * 1.95, sy * 1.95
            _add_cyl(bm, (bx, by, 2.90), (bx, by, 4.02), 0.20, 0.14, 8)
            _add_cyl(bm, (bx, by, 3.96), (bx, by, 4.38), 0.15, 0.42, 10)
            for k in range(3):
                ang = k * (2.0 * math.pi / 3.0)
                _add_cyl(bm, (bx + 0.24 * math.cos(ang), by + 0.24 * math.sin(ang), 2.90),
                         (bx + 0.24 * math.cos(ang), by + 0.24 * math.sin(ang), 4.05), 0.045, 0.045, 6)
    _finalize_object("IronBalustradeChains", bm, mat_iron, 0.25)

    # 7. CisternBrazierFlames: [-2.535, -2.555, 4.26] .. [2.535, 2.555, 4.85]
    bm = bmesh.new()
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            _add_cyl(bm, (sx * 1.95, sy * 1.95, 4.26), (sx * 1.95, sy * 1.95, 4.85), 0.30, 0.02, 8)
    _finalize_object("CisternBrazierFlames", bm, mat_flame, 0.5)


if __name__ == "__main__":
    build()
