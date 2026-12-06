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


def _add_sphere(bm, cx, cy, cz, rx, ry, rz, segs=8):
    mat = Matrix.Translation((cx, cy, cz)) @ Matrix.Diagonal((rx, ry, rz, 1.0))
    bmesh.ops.create_icosphere(bm, subdivisions=1, radius=1.0, matrix=mat)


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

    limestone_imgs = _make_pbr_maps("DarkCryptLimestone", 256, (0.210, 0.205, 0.195), 0.875, 0.031, "stone", 13)
    basalt_imgs = _make_pbr_maps("BasaltFlagstone", 256, (0.151, 0.160, 0.177), 0.686, 0.032, "stone", 27)
    copper_imgs = _make_pbr_maps("PatinatedCopper", 256, (0.568, 0.308, 0.181), 0.277, 0.872, "metal", 41)
    oak_imgs = _make_pbr_maps("OiledDarkOak", 256, (0.224, 0.148, 0.091), 0.662, 0.019, "wood", 57)
    bone_imgs = _make_pbr_maps("AgedOssuaryBone", 256, (0.607, 0.544, 0.424), 0.717, 0.021, "metal", 73)
    trim_imgs = _make_pbr_maps("CarvedLimestoneTrim", 256, (0.451, 0.416, 0.358), 0.787, 0.031, "stone", 89)
    iron_imgs = _make_pbr_maps("ForgedWroughtIron", 256, (0.153, 0.158, 0.177), 0.395, 0.839, "metal", 103)

    mat_flame = bpy.data.materials.new("AmberAlchemicalFlame")
    mat_flame.use_nodes = True
    bsdf_f = mat_flame.node_tree.nodes.get("Principled BSDF")
    bsdf_f.inputs["Base Color"].default_value = (1.0, 0.52, 0.12, 1.0)
    bsdf_f.inputs["Metallic"].default_value = 0.0
    bsdf_f.inputs["Roughness"].default_value = 0.38
    bsdf_f.inputs["Emission Color"].default_value = (1.0, 0.55, 0.14, 1.0)
    bsdf_f.inputs["Emission Strength"].default_value = 14.0

    mat_glass = bpy.data.materials.new("AlchemicalGlass")
    mat_glass.use_nodes = True
    bsdf_g = mat_glass.node_tree.nodes.get("Principled BSDF")
    bsdf_g.inputs["Base Color"].default_value = (0.09, 0.27, 0.22, 1.0)
    bsdf_g.inputs["Metallic"].default_value = 0.08
    bsdf_g.inputs["Roughness"].default_value = 0.08
    bsdf_g.inputs["Coat Weight"].default_value = 0.95
    bsdf_g.inputs["Coat Roughness"].default_value = 0.04

    mat_dark = _make_textured_material("DarkCryptLimestone", limestone_imgs, 1.0)
    mat_basalt = _make_textured_material("BasaltFlagstone", basalt_imgs, 1.0)
    mat_copper = _make_textured_material("PatinatedCopper", copper_imgs, 0.85)
    mat_oak = _make_textured_material("OiledDarkOak", oak_imgs, 0.85)
    mat_bone = _make_textured_material("AgedOssuaryBone", bone_imgs, 0.75)
    mat_trim = _make_textured_material("CarvedLimestoneTrim", trim_imgs, 1.0)
    mat_iron = _make_textured_material("ForgedWroughtIron", iron_imgs, 0.85)

    # 1. BasaltFlagstoneFloor: [-11.2, -11.2, 0] .. [11.2, 11.2, 1.29]
    bm = bmesh.new()
    _add_frustum(bm, 0.0, 0.0, 0.0, 0.99, 11.2, 11.2, 11.05, 11.05)
    _add_bevel_box(bm, 0.0, 2.0, 1.14, 8.96, 8.96, 0.30, 0.04)
    _finalize_object("BasaltFlagstoneFloor", bm, mat_basalt, 0.16)

    # 2. AshlarCryptWalls: [-12.2743, -12.2743, 0] .. [12.2743, 12.2743, 14.78]
    bm = bmesh.new()
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            cx, cy = sx * 9.3, sy * 9.3
            _add_frustum(bm, cx, cy, 0.0, 2.8, 2.35, 2.35, 2.0, 2.0)
            _add_bevel_box(bm, cx, cy, 7.6, 3.85, 3.85, 10.8, 0.08)
            _add_frustum(bm, sx * 11.4, sy * 11.4, 0.0, 2.8, 0.95, 0.95, 0.85, 0.85)
            _add_bevel_box(bm, sx * 11.4, sy * 11.4, 5.4, 1.65, 1.65, 5.6, 0.08)
            for mx in (-1.35, 0.0, 1.35):
                for my in (-1.35, 0.0, 1.35):
                    if abs(mx) < 0.1 and abs(my) < 0.1:
                        continue
                    _add_bevel_box(bm, cx + mx, cy + my, 13.05, 0.95, 0.95, 1.45, 0.05)
    # Walls with N/E/W arched portals (rot 0 = +Y back ossuary wall; rot pi/2, pi, -pi/2 = portals)
    for rot in (math.pi * 0.5, math.pi, -math.pi * 0.5):
        cr, sr = math.cos(rot), math.sin(rot)
        def _rw(lx, ly):
            return lx * cr - ly * sr, lx * sr + ly * cr
        for side in (-1.0, 1.0):
            px, py = _rw(side * 4.5, 9.5)
            _add_bevel_box(bm, px, py, 5.5, 3.6, 2.1, 9.8, 0.07, rot)
        wx, wy = _rw(0.0, 9.5)
        _add_bevel_box(bm, wx, wy, 9.75, 13.0, 2.0, 1.75, 0.06, rot)
        for mx in (-4.4, -2.2, 0.0, 2.2, 4.4):
            px, py = _rw(mx, 9.5)
            _add_bevel_box(bm, px, py, 11.15, 0.95, 0.95, 1.45, 0.05, rot)
    # Back ossuary wall (+Y = 9.5) solid backing + flanking piers
    _add_bevel_box(bm, 0.0, 10.35, 5.6, 15.6, 1.4, 10.8, 0.08)
    for bx in (-5.6, -1.8, 1.8, 5.6):
        _add_bevel_box(bm, bx, 9.25, 5.2, 1.1, 1.6, 9.2, 0.06)
    _add_bevel_box(bm, 0.0, 9.5, 9.95, 13.0, 2.0, 1.65, 0.06)
    for mx in (-4.4, -2.2, 0.0, 2.2, 4.4):
        _add_bevel_box(bm, mx, 9.5, 11.15, 0.95, 0.95, 1.45, 0.05)
    # Central vaulted oculus cap (5.36 x 5.36 at z=14.20..14.78)
    _add_bevel_box(bm, 0.0, 0.0, 14.49, 5.36, 5.36, 0.58, 0.06)
    _finalize_object("AshlarCryptWalls", bm, mat_dark, 0.18)

    # 3. VaultRibsAndArchTrim: [-12.405, -12.30, 0] .. [12.405, 12.405, 14.95]
    bm = bmesh.new()
    for rot in (math.pi * 0.5, math.pi, -math.pi * 0.5):
        cr, sr = math.cos(rot), math.sin(rot)
        def _r3(lx, ly):
            return lx * cr - ly * sr, lx * sr + ly * cr
        for st in range(3):
            sx, sy = _r3(0.0, 12.00 - st * 0.6)
            _add_bevel_box(bm, sx, sy, 0.16 * (st + 1), 6.8, 0.80, 0.32 * (st + 1), 0.03, rot)
        for side in (-1.0, 1.0):
            jx, jy = _r3(side * 2.85, 9.5)
            _add_bevel_box(bm, jx, jy, 2.7, 0.55, 2.4, 4.4, 0.04, rot)
        apts = []
        for s in range(13):
            ang = math.pi * (1.0 - s / 12.0)
            ax, ay = _r3(2.85 * math.cos(ang), 9.5)
            apts.append((ax, ay, 4.8 + 4.1 * math.sin(ang)))
        _add_sweep_beam(bm, apts, 1.25, 0.35)
        cx, cy = _r3(0.0, 9.5)
        _add_bevel_box(bm, cx, cy, 10.65, 13.0, 2.35, 0.34, 0.04, rot)
    # Back ossuary arch trim & shelf ledges (at y=8.9..9.6)
    for nx in (-3.7, 0.0, 3.7):
        apts = []
        for s in range(11):
            ang = math.pi * (1.0 - s / 10.0)
            apts.append((nx + 1.45 * math.cos(ang), 9.15, 5.2 + 1.8 * math.sin(ang)))
        _add_sweep_beam(bm, apts, 0.32, 0.25)
        for sz in (2.55, 3.85, 5.15):
            _add_bevel_box(bm, nx, 9.15, sz, 2.8, 0.85, 0.18, 0.02)
    # Side wall ossuary shelf ledges (x=±7.95, y=4.0..7.0)
    for sx in (-1.0, 1.0):
        for sz in (2.55, 3.85):
            _add_bevel_box(bm, sx * 8.15, 5.5, sz, 0.85, 3.0, 0.18, 0.02)
    # Corner turret caps & buttress caps
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            cx, cy = sx * 9.3, sy * 9.3
            _add_bevel_box(bm, cx, cy, 12.75, 4.2, 4.2, 0.36, 0.04)
            _add_pyramid_cap(bm, cx, cy, 12.90, 1.85, 1.85, 14.85)
            _add_pyramid_cap(bm, sx * 11.4, sy * 11.4, 8.15, 0.88, 0.88, 9.25)
    # 8 sweeping vault ribs converging to central oculus ring (top z=14.95)
    oc_r = 2.4
    for i in range(16):
        a0, a1 = 2.0 * math.pi * i / 16, 2.0 * math.pi * (i + 1) / 16
        _add_sweep_beam(bm, [
            (oc_r * math.cos(a0), oc_r * math.sin(a0), 14.55),
            (oc_r * math.cos(a1), oc_r * math.sin(a1), 14.55),
        ], 0.36, 0.40)
    for k in range(8):
        ang = k * math.pi * 0.25
        ca, sa = math.cos(ang), math.sin(ang)
        r0 = 9.0 if k % 2 == 0 else 10.6
        pts = []
        for s in range(11):
            t = s / 10.0
            r = r0 + (oc_r - 0.15 - r0) * t
            z = 10.5 + 4.10 * math.sin(t * math.pi * 0.5)
            pts.append((r * ca, r * sa, z))
        _add_sweep_beam(bm, pts, 0.28, 0.32)
    _finalize_object("VaultRibsAndArchTrim", bm, mat_trim, 0.18)

    # 4. OssuaryRelicsAndSkulls: [-9.16, -6.66, 1.86] .. [9.16, 9.62, 6.02]
    bm = bmesh.new()
    for nx in (-3.7, 0.0, 3.7):
        for sz in (2.55, 3.85, 5.15):
            for kx in (-0.9, -0.3, 0.3, 0.9):
                _add_sphere(bm, nx + kx, 9.10, sz + 0.24, 0.16, 0.19, 0.20)
                _add_box(bm, nx + kx, 8.95, sz + 0.12, 0.14, 0.16, 0.12)
    for sx in (-1.0, 1.0):
        for sz in (2.55, 3.85):
            for ky in (4.5, 5.2, 5.9, 6.5):
                _add_sphere(bm, sx * 8.15, ky, sz + 0.24, 0.19, 0.16, 0.20)
                _add_cyl(bm, (sx * 8.15, ky, sz + 0.06), (sx * 8.15, ky, sz + 0.20), 0.10, 0.14, 8)
    _finalize_object("OssuaryRelicsAndSkulls", bm, mat_bone, 0.35)

    # 5. OakWorkbenchesAndCrates: [-7.0, -0.525, 0.73] .. [7.0, 6.125, 2.85]
    bm = bmesh.new()
    # Main central alchemist workbench (y=2.0, z=1.29..2.85)
    _add_bevel_box(bm, 0.0, 2.0, 2.70, 7.6, 2.75, 0.30, 0.03)
    _add_bevel_box(bm, 0.0, 2.0, 1.80, 6.8, 2.15, 0.14, 0.02)
    for lx in (-3.4, 0.0, 3.4):
        for ly in (0.85, 3.15):
            _add_bevel_box(bm, lx, ly, 1.95, 0.30, 0.30, 1.50, 0.02)
    # 2 side preparation tables & crates (grounded on basalt floor z=0.99)
    for sx in (-1.0, 1.0):
        _add_bevel_box(bm, sx * 5.6, 4.5, 2.15, 2.8, 1.45, 0.22, 0.02)
        for dx in (-1.15, 1.15):
            for dy in (-0.52, 0.52):
                _add_box(bm, sx * 5.6 + dx, 4.5 + dy, 1.50, 0.20, 0.20, 1.18)
        _add_bevel_box(bm, sx * 6.5, 0.1, 1.35, 0.95, 0.95, 0.76, 0.03)
    _finalize_object("OakWorkbenchesAndCrates", bm, mat_oak, 0.25)

    # 6. CopperAlembicStills: [-3.71, -0.36, 2.82] .. [2.32, 2.28, 10.07]
    bm = bmesh.new()
    # Copper boiler vessel on workbench
    _add_sphere(bm, -1.6, 2.0, 3.85, 0.72, 0.72, 0.85)
    _add_cyl(bm, (-1.6, 2.0, 2.82), (-1.6, 2.0, 3.30), 0.52, 0.65, 12)
    # Swan-neck pipe -> helical condenser coil
    _add_sweep_beam(bm, [(-1.6, 2.0, 4.65), (-1.1, 2.0, 5.45), (0.1, 2.0, 5.15), (0.8, 2.0, 4.35)], 0.11, 0.11)
    coil_pts = []
    for s in range(37):
        t = s / 36.0
        ang = t * 5.0 * 2.0 * math.pi
        coil_pts.append((0.8 + 0.42 * math.cos(ang), 2.0 + 0.42 * math.sin(ang), 3.10 + 1.85 * t))
    _add_sweep_beam(bm, coil_pts, 0.08, 0.08)
    _add_cyl(bm, (0.8, 2.0, 2.82), (0.8, 2.0, 3.20), 0.48, 0.48, 10)
    # Tall chimney flue up to 10.07
    _add_cyl(bm, (-1.6, 2.0, 4.50), (-1.6, 2.0, 10.07), 0.22, 0.16, 10)
    _finalize_object("CopperAlembicStills", bm, mat_copper, 0.35)

    # 7. GlassRetortsAndFlasks: [-6.53, -0.22, 1.85] .. [6.49, 9.44, 4.46]
    bm = bmesh.new()
    for fx in (-2.9, -0.4, 1.9, 2.7, 3.3):
        _add_sphere(bm, fx, 1.65, 3.12, 0.24, 0.24, 0.28)
        _add_cyl(bm, (fx, 1.65, 2.82), (fx, 1.65, 3.65), 0.08, 0.09, 8)
    for sx in (-1.0, 1.0):
        for dx in (-0.8, 0.0, 0.8):
            _add_sphere(bm, sx * 5.6 + dx, 4.5, 2.48, 0.20, 0.20, 0.24)
            _add_cyl(bm, (sx * 5.6 + dx, 4.5, 2.24), (sx * 5.6 + dx, 4.5, 2.88), 0.07, 0.08, 8)
    _finalize_object("GlassRetortsAndFlasks", bm, mat_glass, 0.5)

    # 8. WroughtIronFixtures: [-12.29, -12.29, 1.33] .. [12.29, 8.75, 14.55]
    bm = bmesh.new()
    # Tripod stand under copper still & condenser
    for cx_s in (-1.6, 0.8):
        for k in range(3):
            ang = k * (2.0 * math.pi / 3.0)
            _add_cyl(bm, (cx_s + 0.58 * math.cos(ang), 2.0 + 0.58 * math.sin(ang), 2.80),
                     (cx_s + 0.42 * math.cos(ang), 2.0 + 0.42 * math.sin(ang), 3.65), 0.045, 0.045, 6)
    # Hanging iron lantern cages from crossbeam anchored in E/W upper walls
    _add_cyl(bm, (-9.2, 2.0, 9.85), (9.2, 2.0, 9.85), 0.09, 0.09, 8)
    for lx in (-4.2, 4.2):
        _add_cyl(bm, (lx, 2.0, 9.90), (lx, 2.0, 6.15), 0.045, 0.045, 6)
        _add_bevel_box(bm, lx, 2.0, 5.75, 0.72, 0.72, 0.90, 0.03)
    # Overhead oculus iron grille
    for g in (-1.4, -0.7, 0.0, 0.7, 1.4):
        _add_cyl(bm, (g, -2.5, 14.48), (g, 2.5, 14.48), 0.05, 0.05, 6)
        _add_cyl(bm, (-2.5, g, 14.52), (2.5, g, 14.52), 0.05, 0.05, 6)
    # Wall torch sconces
    for rot in (0.0, math.pi * 0.5, math.pi, -math.pi * 0.5):
        cr, sr = math.cos(rot), math.sin(rot)
        y_in = 10.95 if rot == 0.0 else 10.40
        y_out = 11.40 if rot == 0.0 else 10.75
        for side in (-1.0, 1.0):
            wx = side * 3.8 * cr - y_in * sr
            wy = side * 3.8 * sr + y_in * cr
            bx = side * 3.8 * cr - y_out * sr
            by = side * 3.8 * sr + y_out * cr
            _add_cyl(bm, (wx, wy, 4.4), (bx, by, 4.7), 0.05, 0.07, 6)
            _add_cyl(bm, (bx, by, 4.3), (bx, by, 4.78), 0.06, 0.13, 8)
    _finalize_object("WroughtIronFixtures", bm, mat_iron, 0.25)

    # 9. AmberSconceFlames: [-12.26, -8.38, 2.99] .. [12.26, 12.26, 6.20]
    bm = bmesh.new()
    _add_cyl(bm, (-1.6, 2.0, 2.82), (-1.6, 2.0, 3.45), 0.22, 0.02, 8)
    for lx in (-4.2, 4.2):
        _add_cyl(bm, (lx, 2.0, 5.45), (lx, 2.0, 6.15), 0.16, 0.02, 8)
    for rot in (0.0, math.pi * 0.5, math.pi, -math.pi * 0.5):
        cr, sr = math.cos(rot), math.sin(rot)
        y_out = 11.40 if rot == 0.0 else 10.75
        for side in (-1.0, 1.0):
            fx = side * 3.8 * cr - y_out * sr
            fy = side * 3.8 * sr + y_out * cr
            _add_cyl(bm, (fx, fy, 4.72), (fx, fy, 5.45), 0.13, 0.015, 8)
    _finalize_object("AmberSconceFlames", bm, mat_flame, 0.5)


if __name__ == "__main__":
    build()
