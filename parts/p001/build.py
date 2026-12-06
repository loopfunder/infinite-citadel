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
    ix = math.floor(x)
    iy = math.floor(y)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    a = _hash2(ix, iy, seed)
    b = _hash2(ix + 1, iy, seed)
    c = _hash2(ix, iy + 1, seed)
    d = _hash2(ix + 1, iy + 1, seed)
    return a + (b - a) * ux + (c - a) * uy + (a - b - c + d) * ux * uy


def _fbm(x, y, seed=0, octaves=3):
    v = 0.0
    amp = 0.5
    freq = 1.0
    for i in range(octaves):
        v += amp * _vnoise(x * freq, y * freq, seed + i * 31)
        freq *= 2.03
        amp *= 0.5
    return v


def _make_pbr_maps(prefix, size, base_rgb, rough, metal, mode="stone", seed=1):
    n_px = size * size
    alb = [0.0] * (n_px * 4)
    mr = [0.0] * (n_px * 4)
    nrm = [0.0] * (n_px * 4)
    heights = [0.0] * n_px

    for py in range(size):
        v = py / size
        for px in range(size):
            u = px / size
            idx = py * size + px
            h = _fbm(u * 8.0, v * 8.0, seed, 3)
            grain = _fbm(u * 24.0, v * 24.0, seed + 97, 2)
            mortar = 0.0
            if mode == "stone":
                rows, cols = 6.0, 3.0
                ry = v * rows
                row_i = math.floor(ry)
                fx = (u * cols + (0.5 if row_i % 2 else 0.0)) % 1.0
                fy = ry - row_i
                edge = min(fx, 1.0 - fx, fy, 1.0 - fy)
                if edge < 0.045:
                    mortar = (0.045 - edge) / 0.045
                block_tint = (_hash2(math.floor(u * cols + (0.5 if row_i % 2 else 0.0)), row_i, seed + 5) - 0.5) * 0.14
                shade = 0.85 + 0.30 * h + 0.12 * grain + block_tint - 0.42 * mortar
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
            mr[o] = 1.0
            mr[o + 1] = r_val
            mr[o + 2] = m_val
            mr[o + 3] = 1.0

    strength = 2.2 if mode == "stone" else 1.5
    for py in range(size):
        py0 = (py - 1) % size
        py1 = (py + 1) % size
        for px in range(size):
            px0 = (px - 1) % size
            px1 = (px + 1) % size
            dx = (heights[py * size + px1] - heights[py * size + px0]) * strength
            dy = (heights[py1 * size + px] - heights[py0 * size + px]) * strength
            nx, ny, nz = -dx, -dy, 1.0
            inv = 1.0 / math.sqrt(nx * nx + ny * ny + nz * nz)
            o = (py * size + px) * 4
            nrm[o] = 0.5 + 0.5 * nx * inv
            nrm[o + 1] = 0.5 + 0.5 * ny * inv
            nrm[o + 2] = 0.5 + 0.5 * nz * inv
            nrm[o + 3] = 1.0

    def _img(suffix, data, colorspace):
        im = bpy.data.images.new(f"{prefix}_{suffix}", width=size, height=size, alpha=True)
        im.colorspace_settings.name = colorspace
        im.pixels.foreach_set(data)
        im.pack()
        return im

    return _img("albedo", alb, "sRGB"), _img("mr", mr, "Non-Color"), _img("normal", nrm, "Non-Color")


def _make_textured_material(name, imgs, normal_scale=1.0):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")

    tex_a = nt.nodes.new("ShaderNodeTexImage")
    tex_a.image = imgs[0]
    nt.links.new(tex_a.outputs["Color"], bsdf.inputs["Base Color"])

    tex_mr = nt.nodes.new("ShaderNodeTexImage")
    tex_mr.image = imgs[1]
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(tex_mr.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])

    tex_n = nt.nodes.new("ShaderNodeTexImage")
    tex_n.image = imgs[2]
    nmap = nt.nodes.new("ShaderNodeNormalMap")
    nmap.inputs["Strength"].default_value = normal_scale
    nt.links.new(tex_n.outputs["Color"], nmap.inputs["Color"])
    nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def _make_flame_material(name, base_rgb, emissive_rgb, strength):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*base_rgb, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.4
    bsdf.inputs["Emission Color"].default_value = (*emissive_rgb, 1.0)
    bsdf.inputs["Emission Strength"].default_value = strength
    return mat


def _add_box(bm, cx, cy, cz, sx, sy, sz, rot_z=0.0):
    mat = Matrix.Translation((cx, cy, cz)) @ Matrix.Rotation(rot_z, 4, "Z") @ Matrix.Diagonal((sx, sy, sz, 1.0))
    res = bmesh.ops.create_cube(bm, size=1.0, matrix=mat)
    return res["verts"]


def _add_bevel_box(bm, cx, cy, cz, sx, sy, sz, bev=0.05, rot_z=0.0):
    verts = _add_box(bm, cx, cy, cz, sx, sy, sz, rot_z=rot_z)
    edges = list({e for v in verts for e in v.link_edges})
    bmesh.ops.bevel(bm, geom=edges, offset=bev, segments=1, affect="EDGES")


def _add_frustum(bm, cx, cy, cz_bot, cz_top, rx_bot, ry_bot, rx_top, ry_top):
    v = [
        bm.verts.new((cx - rx_bot, cy - ry_bot, cz_bot)),
        bm.verts.new((cx + rx_bot, cy - ry_bot, cz_bot)),
        bm.verts.new((cx + rx_bot, cy + ry_bot, cz_bot)),
        bm.verts.new((cx - rx_bot, cy + ry_bot, cz_bot)),
        bm.verts.new((cx - rx_top, cy - ry_top, cz_top)),
        bm.verts.new((cx + rx_top, cy - ry_top, cz_top)),
        bm.verts.new((cx + rx_top, cy + ry_top, cz_top)),
        bm.verts.new((cx - rx_top, cy + ry_top, cz_top)),
    ]
    bm.faces.new((v[0], v[3], v[2], v[1]))
    bm.faces.new((v[4], v[5], v[6], v[7]))
    for i in range(4):
        j = (i + 1) % 4
        bm.faces.new((v[i], v[j], v[4 + j], v[4 + i]))


def _add_pyramid_cap(bm, cx, cy, z_base, hx, hy, z_tip):
    v = [
        bm.verts.new((cx - hx, cy - hy, z_base)),
        bm.verts.new((cx + hx, cy - hy, z_base)),
        bm.verts.new((cx + hx, cy + hy, z_base)),
        bm.verts.new((cx - hx, cy + hy, z_base)),
        bm.verts.new((cx, cy, z_tip)),
    ]
    bm.faces.new((v[0], v[3], v[2], v[1]))
    for i in range(4):
        j = (i + 1) % 4
        bm.faces.new((v[i], v[j], v[4]))


def _add_cyl(bm, p0, p1, r0, r1, segs=8):
    v0, v1 = Vector(p0), Vector(p1)
    dv = v1 - v0
    if dv.length < 1e-6:
        return
    z_axis = dv.normalized()
    up = Vector((0.0, 0.0, 1.0)) if abs(z_axis.z) < 0.9 else Vector((1.0, 0.0, 0.0))
    x_axis = up.cross(z_axis).normalized()
    y_axis = z_axis.cross(x_axis).normalized()
    ring0, ring1 = [], []
    for i in range(segs):
        ang = 2.0 * math.pi * i / segs
        dir_v = x_axis * math.cos(ang) + y_axis * math.sin(ang)
        ring0.append(bm.verts.new(v0 + dir_v * r0))
        ring1.append(bm.verts.new(v1 + dir_v * r1))
    bm.faces.new(list(reversed(ring0)))
    bm.faces.new(ring1)
    for i in range(segs):
        j = (i + 1) % segs
        bm.faces.new((ring0[i], ring0[j], ring1[j], ring1[i]))


def _add_sweep_beam(bm, pts, half_w, half_h):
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
            bm.verts.new(p - side * half_w - up * half_h),
            bm.verts.new(p + side * half_w - up * half_h),
            bm.verts.new(p + side * half_w + up * half_h),
            bm.verts.new(p - side * half_w + up * half_h),
        ])
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])
    for i in range(n - 1):
        r0, r1 = rings[i], rings[i + 1]
        for k in range(4):
            nk = (k + 1) % 4
            bm.faces.new((r0[k], r0[nk], r1[nk], r1[k]))


def _apply_box_uv(bm, scale=0.18):
    uv_layer = bm.loops.layers.uv.verify()
    for face in bm.faces:
        n = face.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in face.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                u, v = co.x * scale, co.y * scale
            elif ax >= ay and ax >= az:
                u, v = co.y * scale, co.z * scale
            else:
                u, v = co.x * scale, co.z * scale
            loop[uv_layer].uv = (u, v)


def _finalize_object(name, bm, mat, uv_scale=0.18):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    _apply_box_uv(bm, uv_scale)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.data.materials.append(mat)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _arch_pts(span_half, z_spring, z_apex, steps=12):
    pts = []
    for i in range(steps + 1):
        t = i / steps
        ang = math.pi * (1.0 - t)
        x = span_half * math.cos(ang)
        z = z_spring + (z_apex - z_spring) * (math.sin(ang) ** 0.82)
        pts.append((x, z))
    return pts


def build():
    _clear_scene()

    ashlar_imgs = _make_pbr_maps("p001_dark_ashlar", 256, (0.243, 0.248, 0.264), 0.832, 0.002, "stone", 11)
    granite_imgs = _make_pbr_maps("p001_granite_trim", 256, (0.410, 0.391, 0.351), 0.784, 0.002, "stone", 23)
    oak_imgs = _make_pbr_maps("p001_aged_oak", 256, (0.194, 0.122, 0.066), 0.765, 0.005, "wood", 37)
    iron_imgs = _make_pbr_maps("p001_wrought_iron", 256, (0.279, 0.276, 0.295), 0.304, 0.858, "metal", 53)

    mat_oak = _make_textured_material("AgedOakTimber", oak_imgs, 1.0)
    mat_ashlar = _make_textured_material("DarkAshlarStone", ashlar_imgs, 1.15)
    mat_basalt = _make_textured_material("BasaltFlagstone", ashlar_imgs, 0.95)
    mat_granite = _make_textured_material("WeatheredGraniteTrim", granite_imgs, 1.05)
    mat_iron = _make_textured_material("RustedWroughtIron", iron_imgs, 1.10)
    mat_flame = _make_flame_material("AmberTorchFlame", (0.95, 0.42, 0.08), (1.0, 0.48, 0.10), 6.5)

    # 1. FlagstonePlinth: [-11.3, -11.3, 0] .. [11.3, 11.3, 0.77]
    bm = bmesh.new()
    _add_frustum(bm, 0.0, 0.0, 0.0, 0.44, 11.3, 11.3, 11.15, 11.15)
    _add_frustum(bm, 0.0, 0.0, 0.40, 0.72, 10.3, 10.3, 10.18, 10.18)
    _add_bevel_box(bm, 0.0, 0.0, 0.71, 4.1, 4.1, 0.12, 0.04)
    _add_bevel_box(bm, 0.0, 0.0, 0.71, 4.1, 4.1, 0.12, 0.04, math.pi * 0.25)
    _finalize_object("FlagstonePlinth", bm, mat_basalt, 0.15)

    # 2. DarkAshlarWalls: [-11.395, -11.395, 0] .. [11.395, 11.395, 14.90]
    bm = bmesh.new()
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            cx, cy = sx * 8.3, sy * 8.3
            _add_frustum(bm, cx, cy, 0.0, 3.0, 2.38, 2.38, 2.08, 2.08)
            _add_bevel_box(bm, cx, cy, 8.05, 4.15, 4.15, 10.3, 0.12)
            _add_frustum(bm, sx * 10.62, sy * 10.62, 0.0, 2.6, 0.85, 0.85, 0.775, 0.775)
            _add_bevel_box(bm, sx * 10.62, sy * 10.62, 5.8, 1.55, 1.55, 6.8, 0.12)
            for mx in (-1.5, 0.0, 1.5):
                for my in (-1.5, 0.0, 1.5):
                    if abs(mx) < 0.1 and abs(my) < 0.1:
                        continue
                    _add_bevel_box(bm, cx + mx, cy + my, 13.70, 1.15, 1.15, 2.40, 0.08)
    arch_profile = _arch_pts(2.8, 5.0, 9.2, 12)
    for rot in (0.0, math.pi * 0.5, math.pi, -math.pi * 0.5):
        cr, sr = math.cos(rot), math.sin(rot)
        def _rot(lx, ly):
            return lx * cr - ly * sr, lx * sr + ly * cr
        for side in (-1.0, 1.0):
            px, py = _rot(side * 4.55, 9.5)
            _add_bevel_box(bm, px, py, 6.25, 3.5, 2.2, 12.1, 0.10, rot)
            # Winch beam masonry corbels connecting wall piers (|y|=8.6) to winch beams (|y|=7.1)
            cx, cy = _rot(side * 3.1, 7.75)
            _add_frustum(bm, cx, cy, 8.2, 9.35, 0.40, 0.95, 0.55, 0.95)
        for i in range(len(arch_profile) - 1):
            x0, z0 = arch_profile[i]
            x1, z1 = arch_profile[i + 1]
            # Angled masonry spandrel wedge from arch extrados to parapet base
            p00 = _rot(x0, 8.4)
            p01 = _rot(x0, 10.6)
            p10 = _rot(x1, 8.4)
            p11 = _rot(x1, 10.6)
            zt = 12.35
            vs = [
                bm.verts.new((p00[0], p00[1], z0)), bm.verts.new((p01[0], p01[1], z0)),
                bm.verts.new((p11[0], p11[1], z1)), bm.verts.new((p10[0], p10[1], z1)),
                bm.verts.new((p00[0], p00[1], zt)), bm.verts.new((p01[0], p01[1], zt)),
                bm.verts.new((p11[0], p11[1], zt)), bm.verts.new((p10[0], p10[1], zt)),
            ]
            bm.faces.new((vs[0], vs[3], vs[2], vs[1]))
            bm.faces.new((vs[4], vs[5], vs[6], vs[7]))
            for k in range(4):
                nk = (k + 1) % 4
                bm.faces.new((vs[k], vs[nk], vs[4 + nk], vs[4 + k]))
        wx, wy = _rot(0.0, 9.5)
        _add_bevel_box(bm, wx, wy, 12.75, 12.8, 1.9, 1.1, 0.05, rot)
        for mx in (-4.4, -2.2, 0.0, 2.2, 4.4):
            px, py = _rot(mx, 9.5)
            _add_bevel_box(bm, px, py, 14.05, 0.95, 0.95, 1.65, 0.05, rot)
    _finalize_object("DarkAshlarWalls", bm, mat_ashlar, 0.18)

    # 3. GraniteArchTrimAndRibs: [-12.45, -12.45, 0] .. [12.45, 12.45, 15.31]
    bm = bmesh.new()
    for rot in (0.0, math.pi * 0.5, math.pi, -math.pi * 0.5):
        cr, sr = math.cos(rot), math.sin(rot)
        def _rot3(lx, ly):
            return lx * cr - ly * sr, lx * sr + ly * cr
        for st in range(3):
            y_c = 12.05 - st * 0.6
            z_h = 0.24 * (st + 1)
            sx, sy = _rot3(0.0, y_c)
            _add_bevel_box(bm, sx, sy, z_h * 0.5, 7.4, 0.80, z_h, 0.03, rot)
        for side in (-1.0, 1.0):
            jx, jy = _rot3(side * 2.95, 9.5)
            _add_cyl(bm, (jx, jy, 0.4), (jx, jy, 5.1), 0.34, 0.32, 8)
            _add_bevel_box(bm, jx, jy, 2.85, 0.52, 2.55, 4.6, 0.04, rot)
            _add_bevel_box(bm, jx, jy, 5.1, 0.72, 2.7, 0.35, 0.04, rot)
        v_pts = []
        for lx, lz in _arch_pts(2.95, 5.1, 9.45, 14):
            vx, vy = _rot3(lx, 9.5)
            v_pts.append((vx, vy, lz))
        _add_sweep_beam(bm, v_pts, 1.32, 0.36)
        cx, cy = _rot3(0.0, 9.5)
        _add_bevel_box(bm, cx, cy, 12.35, 13.0, 2.45, 0.34, 0.04, rot)
        for mx in (-4.4, -2.2, 0.0, 2.2, 4.4):
            px, py = _rot3(mx, 9.5)
            _add_pyramid_cap(bm, px, py, 14.80, 0.54, 0.54, 15.18)

    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            cx, cy = sx * 8.3, sy * 8.3
            _add_bevel_box(bm, cx, cy, 12.35, 4.65, 4.65, 0.46, 0.05)
            _add_pyramid_cap(bm, sx * 10.62, sy * 10.62, 9.15, 0.84, 0.84, 10.25)
            for mx in (-1.5, 0.0, 1.5):
                for my in (-1.5, 0.0, 1.5):
                    if abs(mx) < 0.1 and abs(my) < 0.1:
                        continue
                    _add_pyramid_cap(bm, cx + mx, cy + my, 14.82, 0.64, 0.64, 15.31)

    oc_segs, oc_r = 16, 2.35
    for i in range(oc_segs):
        a0 = 2.0 * math.pi * i / oc_segs
        a1 = 2.0 * math.pi * (i + 1) / oc_segs
        _add_sweep_beam(bm, [
            (oc_r * math.cos(a0), oc_r * math.sin(a0), 14.70),
            (oc_r * math.cos(a1), oc_r * math.sin(a1), 14.70),
        ], 0.38, 0.42)
    for k in range(8):
        ang = k * math.pi * 0.25
        ca, sa = math.cos(ang), math.sin(ang)
        r_start = 9.2 if (k % 2 == 0) else 10.4
        pts = []
        for s in range(11):
            t = s / 10.0
            r = r_start + (oc_r - 0.15 - r_start) * t
            z = 11.1 + 3.60 * math.sin(t * math.pi * 0.5)
            pts.append((r * ca, r * sa, z))
        _add_sweep_beam(bm, pts, 0.28, 0.32)
    _finalize_object("GraniteArchTrimAndRibs", bm, mat_granite, 0.18)

    # 4. PortcullisAndIronwork: [-10.74, -10.74, 0.60] .. [10.74, 10.74, 14.58]
    bm = bmesh.new()
    for rot in (0.0, math.pi * 0.5, math.pi, -math.pi * 0.5):
        cr, sr = math.cos(rot), math.sin(rot)
        def _rot4(lx, ly):
            return lx * cr - ly * sr, lx * sr + ly * cr
        for bx in (-2.0, -1.2, -0.4, 0.4, 1.2, 2.0):
            top_z = min(9.35, 5.0 + 4.2 * math.sqrt(max(0.0, 1.0 - (bx / 2.8) ** 2)) + 0.15)
            px, py = _rot4(bx, 9.45)
            _add_cyl(bm, (px, py, 4.65), (px, py, top_z), 0.08, 0.08, 6)
            _add_cyl(bm, (px, py, 4.65), (px, py, 4.15), 0.10, 0.015, 6)
        for hz in (4.85, 6.05, 7.25, 8.35):
            half_w = 2.65 if hz < 5.5 else 2.25 if hz < 7.5 else 1.55
            p0x, p0y = _rot4(-half_w, 9.45)
            p1x, p1y = _rot4(half_w, 9.45)
            _add_cyl(bm, (p0x, p0y, hz), (p1x, p1y, hz), 0.07, 0.07, 6)
        for side in (-1.0, 1.0):
            bx, by = _rot4(side * 3.85, 10.65)
            wx, wy = _rot4(side * 3.85, 10.35)
            _add_cyl(bm, (wx, wy, 4.45), (bx, by, 4.75), 0.06, 0.08, 6)
            _add_cyl(bm, (bx, by, 4.35), (bx, by, 4.82), 0.07, 0.14, 8)
            ix0, iy0 = _rot4(side * 3.85, 8.65)
            ix1, iy1 = _rot4(side * 3.85, 8.05)
            _add_cyl(bm, (ix0, iy0, 4.45), (ix1, iy1, 4.75), 0.06, 0.08, 6)
            _add_cyl(bm, (ix1, iy1, 4.35), (ix1, iy1, 4.82), 0.07, 0.14, 8)

    for g in (-5.8, -4.4, -3.0, 3.0, 4.4, 5.8):
        _add_cyl(bm, (g, -8.6, 12.6), (g, 8.6, 12.6), 0.07, 0.07, 6)
        _add_cyl(bm, (-8.6, g, 12.8), (8.6, g, 12.8), 0.07, 0.07, 6)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            bx, by = sx * 4.65, sy * 4.65
            _add_cyl(bm, (bx, by, 0.60), (bx, by, 1.88), 0.28, 0.16, 8)
            _add_cyl(bm, (bx, by, 1.82), (bx, by, 2.26), 0.18, 0.56, 10)
            for k in range(3):
                ang = k * (2.0 * math.pi / 3.0)
                _add_cyl(bm, (bx + 0.52 * math.cos(ang), by + 0.52 * math.sin(ang), 0.60),
                         (bx + 0.35 * math.cos(ang), by + 0.35 * math.sin(ang), 1.95), 0.05, 0.05, 6)
    _finalize_object("PortcullisAndIronwork", bm, mat_iron, 0.25)

    # 5. AgedOakGatesAndWinch: [-3.289, -7.46, 0.70] .. [3.289, 7.46, 9.91]
    bm = bmesh.new()
    for sy in (-1.0, 1.0):
        for side in (-1.0, 1.0):
            _add_bevel_box(bm, side * 2.55, sy * 6.55, 2.95, 0.22, 1.82, 4.5, 0.02)
        _add_bevel_box(bm, 0.0, sy * 7.1, 9.55, 6.578, 0.72, 0.72, 0.04)
    _finalize_object("AgedOakGatesAndWinch", bm, mat_oak, 0.22)

    # 6. TorchAndBrazierFlames: [-10.61, -10.63, 2.18] .. [10.61, 10.63, 5.43]
    bm = bmesh.new()
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            _add_cyl(bm, (sx * 4.65, sy * 4.65, 2.18), (sx * 4.65, sy * 4.65, 2.91), 0.36, 0.02, 8)
    for rot in (0.0, math.pi * 0.5, math.pi, -math.pi * 0.5):
        cr, sr = math.cos(rot), math.sin(rot)
        for side in (-1.0, 1.0):
            for ly in (10.63, 8.05):
                fx = side * 3.85 * cr - ly * sr
                fy = side * 3.85 * sr + ly * cr
                _add_cyl(bm, (fx, fy, 4.72), (fx, fy, 5.43), 0.14, 0.015, 8)
    _finalize_object("TorchAndBrazierFlames", bm, mat_flame, 0.5)


if __name__ == "__main__":
    build()
