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

    strength = 2.2 if mode == "stone" else 1.5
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


def _add_gear(bm, cx, cy, cz, radius, thickness, teeth=16, spokes=6, axis="X"):
    hub_r = radius * 0.24
    rim_in = radius * 0.78
    rim_out = radius * 0.92
    tip_r = radius

    def _pt(r, ang, off):
        ca, sa = math.cos(ang), math.sin(ang)
        if axis == "X":
            return (cx + off, cy + r * ca, cz + r * sa)
        return (cx + r * ca, cy + off, cz + r * sa)

    half_t = thickness * 0.5
    # Hub cylinder
    _add_cyl(bm, _pt(0.0, 0.0, -half_t * 1.3), _pt(0.0, 0.0, half_t * 1.3), hub_r, hub_r, 10)
    # Spokes
    for s in range(spokes):
        ang = 2.0 * math.pi * s / spokes
        _add_cyl(bm, _pt(hub_r * 0.8, ang, 0.0), _pt(rim_in + 0.05, ang, 0.0), thickness * 0.35, thickness * 0.30, 6)
    # Rim ring
    segs = teeth * 2
    for i in range(segs):
        a0, a1 = 2.0 * math.pi * i / segs, 2.0 * math.pi * (i + 1) / segs
        am = 0.5 * (a0 + a1)
        _add_sweep_beam(bm, [_pt(0.5 * (rim_in + rim_out), a0, 0.0), _pt(0.5 * (rim_in + rim_out), a1, 0.0)],
                        (rim_out - rim_in) * 0.5, half_t)
        if i % 2 == 0:
            _add_cyl(bm, _pt(rim_out - 0.03, am, 0.0), _pt(tip_r, am, 0.0), thickness * 0.32, thickness * 0.20, 4)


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

    basalt_imgs = _make_pbr_maps("p003_dark_basalt", 256, (0.214, 0.217, 0.229), 0.773, 0.001, "stone", 19)
    bronze_imgs = _make_pbr_maps("p003_counterweight_bronze", 256, (0.529, 0.408, 0.217), 0.276, 0.868, "metal", 31)
    iron_imgs = _make_pbr_maps("p003_pendulum_iron", 256, (0.358, 0.360, 0.389), 0.253, 0.872, "metal", 43)
    sand_imgs = _make_pbr_maps("p003_aged_sandstone", 256, (0.486, 0.386, 0.269), 0.836, 0.002, "stone", 61)

    mat_flame = bpy.data.materials.new("PendulumHallFlame")
    mat_flame.use_nodes = True
    bsdf = mat_flame.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (1.0, 0.46, 0.10, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.4
    bsdf.inputs["Emission Color"].default_value = (1.0, 0.52, 0.12, 1.0)
    bsdf.inputs["Emission Strength"].default_value = 6.8

    mat_basalt = _make_textured_material("DarkBasaltFloor", basalt_imgs, 1.05)
    mat_bronze = _make_textured_material("CounterweightBronze", bronze_imgs, 1.0)
    mat_iron = _make_textured_material("ForgedPendulumIron", iron_imgs, 1.05)
    mat_sand = _make_textured_material("WeatheredSandstone", sand_imgs, 1.18)

    pier_ys = [-8.7, -2.9, 2.9, 8.7]

    # 1. BasaltCorridorFloor: [-10.2, -11.8, 0] .. [10.2, 11.8, 15.03]
    bm = bmesh.new()
    _add_frustum(bm, 0.0, 0.0, 0.0, 0.48, 10.2, 11.8, 10.05, 11.65)
    for sx in (-1.0, 1.0):
        for py in pier_ys:
            _add_frustum(bm, sx * 6.95, py, 0.40, 2.05, 1.58, 1.28, 1.42, 1.18)
    for py in pier_ys:
        pts = []
        for s in range(15):
            ang = math.pi * (1.0 - s / 14.0)
            pts.append((6.6 * math.cos(ang), py, 9.6 + 5.43 * math.sin(ang)))
        _add_sweep_beam(bm, pts, 0.35, 0.25)
    _finalize_object("BasaltCorridorFloor", bm, mat_basalt, 0.16)

    # 2. VaultedSandstoneHall: [-11.425, -13.625, 0] .. [11.425, 13.625, 16.1745]
    bm = bmesh.new()
    # Central corridor sandstone paving + N/S entry stairs + E/W side entry steps
    _add_bevel_box(bm, 0.0, 0.0, 0.48, 11.0, 23.6, 0.18, 0.03)
    for sy in (-1.0, 1.0):
        for st in range(3):
            yc = sy * (13.225 - st * 0.65)
            zh = 0.18 * (st + 1)
            _add_bevel_box(bm, 0.0, yc, zh * 0.5, 8.2, 0.80, zh, 0.03)
    for sx in (-1.0, 1.0):
        for st in range(2):
            xc = sx * (11.025 - st * 0.6)
            zh = 0.22 * (st + 1)
            _add_bevel_box(bm, xc, 0.0, zh * 0.5, 0.80, 6.2, zh, 0.03)

    # 8 main sandstone piers + upper cornice + pinnacles + side alcove arches
    for sx in (-1.0, 1.0):
        for py in pier_ys:
            _add_bevel_box(bm, sx * 6.95, py, 6.60, 2.75, 2.25, 9.25, 0.08)
            _add_bevel_box(bm, sx * 6.95, py, 11.40, 3.05, 2.55, 0.45, 0.05)
            _add_bevel_box(bm, sx * 7.25, py, 12.25, 1.45, 1.45, 1.30, 0.05)
            _add_pyramid_cap(bm, sx * 7.25, py, 12.88, 0.78, 0.78, 13.95)
        # Side alcove arches & low parapet walls between pier pairs
        for ay in (-5.8, 0.0, 5.8):
            _add_bevel_box(bm, sx * 8.15, ay, 1.45, 1.45, 4.2, 2.10, 0.05)
            apts = []
            for s in range(11):
                ang = math.pi * (1.0 - s / 10.0)
                apts.append((sx * 7.65, ay + 2.0 * math.cos(ang), 6.4 + 2.6 * math.sin(ang)))
            _add_sweep_beam(bm, apts, 0.75, 0.45)
            _add_bevel_box(bm, sx * 7.65, ay, 9.85, 1.85, 4.2, 1.90, 0.06)
        # Longitudinal cornice & upper buttress wall
        _add_bevel_box(bm, sx * 7.35, 0.0, 11.20, 2.45, 19.8, 0.55, 0.05)

    # 4 massive transverse sandstone vault arches up to z=16.1745
    for py in pier_ys:
        apts = []
        for s in range(17):
            ang = math.pi * (1.0 - s / 16.0)
            apts.append((7.25 * math.cos(ang), py, 9.80 + 5.75 * math.sin(ang)))
        _add_sweep_beam(bm, apts, 0.85, 0.62)
    # Longitudinal ridge spine
    _add_bevel_box(bm, 0.0, 0.0, 15.65, 1.15, 19.2, 1.05, 0.06)
    _finalize_object("VaultedSandstoneHall", bm, mat_sand, 0.18)

    # 3. IronTracksAndAxles: [-9.14, -10.80, 0.48] .. [9.14, 10.80, 15.10]
    bm = bmesh.new()
    # Two floor pendulum rail tracks + cross-ties
    for sx in (-1.0, 1.0):
        _add_box(bm, sx * 5.76, 0.0, 0.60, 0.22, 21.4, 0.20)
    for ti in range(-10, 11):
        _add_box(bm, 0.0, ti * 1.0, 0.53, 11.7, 0.18, 0.12)
    # Overhead horizontal pendulum pivot axles & side brackets at 3 bays
    for by in (-5.8, 0.0, 5.8):
        _add_cyl(bm, (-6.8, by, 11.45), (6.8, by, 11.45), 0.18, 0.18, 10)
        _add_cyl(bm, (-6.8, by, 13.8), (6.8, by, 13.8), 0.14, 0.14, 8)
        for sx in (-1.0, 1.0):
            _add_cyl(bm, (sx * 5.6, by, 11.45), (sx * 5.6, by, 15.10), 0.12, 0.12, 8)
    # 4 corner alcove brazier stands
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            bx, by = sx * 7.2, sy * 5.8
            _add_cyl(bm, (bx, by, 1.95), (bx, by, 2.22), 0.22, 0.45, 10)
            for k in range(3):
                ang = k * (2.0 * math.pi / 3.0)
                _add_cyl(bm, (bx + 0.35 * math.cos(ang), by + 0.35 * math.sin(ang), 0.50),
                         (bx + 0.20 * math.cos(ang), by + 0.20 * math.sin(ang), 2.05), 0.05, 0.05, 6)
    # Wall torch sconces on piers
    for sx in (-1.0, 1.0):
        for py in pier_ys:
            wx = sx * 5.55
            bx = sx * 5.15
            _add_cyl(bm, (wx, py, 4.45), (bx, py, 4.78), 0.05, 0.07, 6)
            _add_cyl(bm, (bx, py, 4.38), (bx, py, 4.86), 0.06, 0.13, 8)
        for sy in (-1.0, 1.0):
            _add_cyl(bm, (sx * 7.0, sy * 9.65, 4.45), (sx * 7.0, sy * 10.15, 4.78), 0.05, 0.07, 6)
            _add_cyl(bm, (sx * 7.0, sy * 10.15, 4.38), (sx * 7.0, sy * 10.15, 4.86), 0.06, 0.13, 8)
    _finalize_object("IronTracksAndAxles", bm, mat_iron, 0.25)

    # 4. BronzeCounterweightGears: [-8.16, -9.125, 0.71] .. [8.16, 9.125, 15.38]
    bm = bmesh.new()
    for sx in (-1.0, 1.0):
        for by in (-5.8, 0.0, 5.8):
            gx = sx * 5.3
            _add_gear(bm, gx, by, 11.45, 1.75, 0.28, teeth=18, spokes=6, axis="X")
            _add_gear(bm, gx, by + 1.45, 13.80, 1.25, 0.22, teeth=14, spokes=5, axis="X")
            _add_cyl(bm, (gx, by, 11.45), (gx, by + 1.45, 13.80), 0.10, 0.10, 8)
            # Counterweight drums suspended from upper axle
            cx = sx * 7.8
            _add_cyl(bm, (sx * 5.6, by, 13.80), (cx, by, 13.80), 0.06, 0.06, 6)
            _add_cyl(bm, (cx, by, 13.80), (cx, by, 2.8), 0.05, 0.05, 6)
            _add_cyl(bm, (cx, by, 0.71), (cx, by, 2.85), 0.45, 0.45, 10)
            _add_cyl(bm, (cx, by, 0.45), (cx, by, 0.75), 0.30, 0.45, 8)
    _finalize_object("BronzeCounterweightGears", bm, mat_bronze, 0.25)

    # 5. ForgedIronPendulums: [-5.66, -6.11, 2.32] .. [5.24, 6.11, 11.97]
    bm = bmesh.new()
    pend_specs = [(-5.8, -0.44), (0.0, 0.38), (5.8, -0.31)]
    for by, swing_rad in pend_specs:
        piv = Vector((0.0, by, 11.45))
        dir_v = Vector((math.sin(swing_rad), 0.0, -math.cos(swing_rad)))
        arm_len = 8.1
        tip = piv + dir_v * arm_len
        # Double pendulum arms attached to overhead pivot collar
        _add_cyl(bm, piv - Vector((0.0, 0.32, 0.0)), piv + Vector((0.0, 0.32, 0.0)), 0.32, 0.32, 10)
        for dy in (-0.22, 0.22):
            p0 = piv + Vector((0.0, dy, 0.0))
            p1 = tip + Vector((0.0, dy, 0.0))
            _add_cyl(bm, p0, p1, 0.10, 0.09, 6)
        # Curved crescent axe blade at bottom
        tangent = Vector((math.cos(swing_rad), 0.0, math.sin(swing_rad)))
        blade_pts = []
        for s in range(9):
            t = (s / 8.0) * 2.0 - 1.0
            p = tip + tangent * (t * 2.15) - dir_v * (0.55 * (1.0 - t * t))
            blade_pts.append(p)
        _add_sweep_beam(bm, blade_pts, 0.16, 0.42)
    _finalize_object("ForgedIronPendulums", bm, mat_iron, 0.25)

    # 6. AlcoveBrazierFlames: [-9.02, -10.68, 2.10] .. [9.02, 10.68, 5.72]
    bm = bmesh.new()
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            _add_cyl(bm, (sx * 7.2, sy * 5.8, 2.10), (sx * 7.2, sy * 5.8, 2.75), 0.30, 0.02, 8)
    for sx in (-1.0, 1.0):
        for py in pier_ys:
            _add_cyl(bm, (sx * 5.15, py, 4.83), (sx * 5.15, py, 5.72), 0.13, 0.015, 8)
        for sy in (-1.0, 1.0):
            _add_cyl(bm, (sx * 7.0, sy * 10.15, 4.83), (sx * 7.0, sy * 10.15, 5.65), 0.13, 0.015, 8)
    _finalize_object("AlcoveBrazierFlames", bm, mat_flame, 0.5)


if __name__ == "__main__":
    build()
