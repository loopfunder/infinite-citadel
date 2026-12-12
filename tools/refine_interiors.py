"""Rebuild the architectural detailing in the first seven rooms.

From the project root, use Blender 5.3 in background mode.
  blender -b --factory-startup --disable-autoexec --offline-mode --python-exit-code 1 -P tools/refine_interiors.py -- --check
  blender -b --factory-startup --disable-autoexec --offline-mode --python-exit-code 1 -P tools/refine_interiors.py -- --write p001

The accepted scene is a versioned input inside part.gltf. Its original arrays,
material assignments, images and embedded buffer remain intact. The manifest
locks that portion, the original Blender source if supplied, and part.json.
This script builds a new second buffer from local Blender meshes. It runs
no contributor code and uses no external textures, plug-ins or services.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import struct
import sys

import bpy
from math import cos, sin, pi, tau, sqrt, floor, acos, atan2, hypot
from mathutils import Matrix, Vector

# All construction is in metres and Z up. Distances are in the same local space as
# the original slot. Angles are in radians. Linked meshes share placements.
Z = Vector((0, 0, 1))
X = Vector((1, 0, 0))
Y = Vector((0, 1, 0))
I = Matrix.Identity(4)


def place(x=0, y=0, z=0, angle=0):
    return Matrix.Translation((x, y, z)) @ Matrix.Rotation(angle, 4, 'Z')


def rotation(angle, axis='X'):
    return Matrix.Rotation(angle, 4, axis)


def hash2(x, y):
    # Deterministic two-dimensional integer hash for stone, patina and grain.
    n = (x * 1327217885 ^ y * 2246822519) & 0xffffffff
    n = ((n ^ (n >> 15)) * 2246822519) & 0xffffffff
    n = ((n ^ (n >> 13)) * 3266489917) & 0xffffffff
    return (n ^ (n >> 16)) / 4294967296

ROOT = Path(__file__).resolve().parents[1]
CARD = [place(angle=i*pi/2) for i in range(4)]
PAIR = CARD[::2]
SIDES = (-1, 1)
pieces, matscale = {}, {}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encoded(document):
    return json.dumps(document, separators=(',', ':'), allow_nan=False).encode()+b'\n'


def read_base(path, record):
    """Reject upstream changes to the accepted source before generating."""
    source = path.parent/'build.py'
    credit = path.parent/'part.json'
    if digest(credit.read_bytes()) != record['creditSHA256']:
        raise ValueError('Review the changed contributor credit and metadata')
    if (digest(source.read_bytes()) if source.is_file() else None) != record['sourceSHA256']:
        raise ValueError('Review the changed original Blender builder')
    doc = json.loads(path.read_bytes())
    counts = record['originalCounts']
    if len(doc['buffers']) > counts['buffers']:
        if len(doc['buffers']) != counts['buffers']+1 or doc['buffers'][-1].get('name') != 'Architectural details':
            raise ValueError('Unrecognised additional scene data')
        for field, size in counts.items():
            del doc[field][size:]
        del doc['scenes'][0]['nodes'][counts['nodes']:]
        if record.get('liftMetres'):
            # Only reverse the exact, recorded site correction. The digest
            # below must still match the original scene after removal.
            for node in doc['nodes']:
                if node.get('translation') == [0, record['liftMetres'], 0]:
                    del node['translation']
    canonical = json.dumps(doc, sort_keys=True, separators=(',', ':')).encode()
    if digest(canonical) != record['baseSHA256']:
        raise ValueError('Review the changed accepted scene')
    return doc


class Layer:
    """Append Blender primitives, keeping Y-up glTF buffers self-contained."""
    def __init__(self, doc, record):
        self.doc = doc
        self.bounds = record['boundsXYZ']
        self.lift = record.get('liftMetres', 0)
        self.buffer = bytearray()
        self.triangles = 0
        self.materials = {}
        self.views = doc['bufferViews']
        self.accessors = doc['accessors']
        self.index = len(doc['buffers'])
        matscale.clear()
        for i in range(len(doc['materials'])):
            matscale[i] = 3.5

    def material(self, index):
        if index not in self.materials:
            self.materials[index] = bpy.data.materials.new(self.doc['materials'][index]['name'])
        return self.materials[index]

    def view(self, data, attributes):
        self.buffer += bytes((-len(self.buffer)) % 4)
        self.views.append({'buffer':self.index, 'byteOffset':len(self.buffer),
                           'byteLength':len(data), **attributes})
        self.buffer += data
        return len(self.views)-1

    def accessor(self, view, count, kind, component=5126, offset=0, **extra):
        self.accessors.append({'bufferView':view, 'componentType':component, 'count':count,
                               'type':kind, 'byteOffset':offset, **extra})
        return len(self.accessors)-1

    def primitive(self, name, material, placements):
        verts, faces, attrs = pieces[material]
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(verts, [], faces)
        mesh.materials.append(self.material(material))
        uv = mesh.uv_layers.new(name='Metres')
        for face, (smooth, coords) in zip(mesh.polygons, attrs):
            face.use_smooth = smooth
            for j, pair in zip(face.loop_indices, coords):
                uv.data[j].uv = pair
        mesh.update()
        mesh.calc_loop_triangles()
        for frame in placements:
            obj = bpy.data.objects.new(name, mesh)
            bpy.context.scene.collection.objects.link(obj)
            obj.matrix_world = frame
            for v in mesh.vertices:
                for axis, x in enumerate(frame @ v.co):
                    lo, hi = self.bounds[axis*2:axis*2+2]
                    if x < lo-.00001 or x > hi+.00001:
                        raise ValueError(f'{name}, axis {axis}, {x:.3f} outside original bounds [{lo}, {hi}]')
        normals = mesh.corner_normals
        positions = []
        lookup = {}
        attributes = bytearray()
        indices = bytearray()
        # Keep hard edges and UV seams. Reuse a vertex only where every
        # attribute matches after conversion to the exported float format.
        for tri in mesh.loop_triangles:
            for corner in tri.loops:
                x, y, z = mesh.vertices[mesh.loops[corner].vertex_index].co
                a, b, c = normals[corner].vector
                u, v = uv.data[corner].uv
                vertex = struct.pack('<8f', x, z, -y, a, c, -b, u, 1-v)
                if vertex not in lookup:
                    lookup[vertex] = len(lookup)
                    attributes.extend(vertex)
                    positions.append((x, z, -y))
                indices.extend(struct.pack('<H', lookup[vertex]))
        self.triangles += len(placements)*len(indices)//6
        vertex_view = self.view(attributes, {'byteStride':32, 'target':34962})
        index_view = self.view(indices, {'target':34963})
        n = len(positions)
        return {'material':material,
                'attributes':{
                    'POSITION':self.accessor(vertex_view, n, 'VEC3', min=list(map(min, zip(*positions))), max=list(map(max, zip(*positions)))),
                    'NORMAL':self.accessor(vertex_view, n, 'VEC3', offset=12),
                    'TEXCOORD_0':self.accessor(vertex_view, n, 'VEC2', offset=24)},
                'indices':self.accessor(index_view, len(indices)//2, 'SCALAR', component=5123)}

    def finish(self):
        if pieces or not self.triangles:
            raise ValueError('Incomplete Blender geometry')
        if self.lift:
            # Move every root by the same amount. This keeps the authored
            # dimensions, texture coordinates and all joints unchanged.
            for node in self.doc['nodes']:
                if 'matrix' in node:
                    node['matrix'][13] = round(node['matrix'][13] + self.lift, 7)
                else:
                    node['translation'] = [0, self.lift, 0]
        self.doc['buffers'].append({'name':'Architectural details', 'byteLength':len(self.buffer),
                'uri':'data:application/octet-stream;base64,'+base64.b64encode(self.buffer).decode()})
        result = encoded(self.doc)
        if len(result) > 2095000:
            raise ValueError(f'Reduce the room. File size is {len(result)} bytes.')
        return result


def tint(name, colour, rough=.41, metal=.22, glow=0, surface=None, repeat=2.271):
    """A new PBR finish, optionally using a baked surface from the source."""
    rgb = [round((int(colour[i:i+2], 16)/255)**2.2, 6) for i in (0, 2, 4)]
    pbr = {'baseColorFactor':rgb+[1], 'metallicFactor':metal, 'roughnessFactor':rough}
    mat = {'name':name, 'pbrMetallicRoughness':pbr}
    if surface is not None:
        src = layer.doc['materials'][surface]
        old = src['pbrMetallicRoughness']
        if 'baseColorTexture' in old:
            pbr['baseColorTexture'] = old['baseColorTexture']
        if 'normalTexture' in src:
            mat['normalTexture'] = src['normalTexture']
    if glow:
        mat['emissiveFactor'] = [min(1, round(c*glow, 6)) for c in rgb]
    index = len(layer.doc['materials'])
    layer.doc['materials'].append(mat)
    matscale[index] = repeat
    return index


def install(label, placements=(I,)):
    """Publish the pending geometry as one multi-material linked mesh."""
    placements = tuple(placements)
    primitives = [layer.primitive(label, mat, placements) for mat in pieces]
    index = len(layer.doc['meshes'])
    layer.doc['meshes'].append({'name':label, 'primitives':primitives})
    y_up = Matrix(((1, 0, 0, 0), (0, 0, 1, 0), (0, -1, 0, 0), (0, 0, 0, 1)))
    for frame in placements:
        world = y_up @ frame @ y_up.transposed()
        node = {'mesh':index}
        if frame != I:
            node['matrix'] = [round(n, 7) for col in world.col for n in col]
        layer.doc['scenes'][0]['nodes'].append(len(layer.doc['nodes']))
        layer.doc['nodes'].append(node)
    pieces.clear()

def solid(mat, points, faces, transform=I, smooth=(), uvs=None):
    vert, face, attrs = pieces.setdefault(mat, ([], [], []))
    offset = len(vert)
    s = matscale[mat]
    coords = [transform @ Vector(p) for p in points]
    vert.extend(coords)
    for i, f in enumerate(faces):
        face.append(tuple(k+offset for k in f))
        explicit = uvs[i] if uvs and i < len(uvs) else None
        if explicit is None:
            a, b, c = [coords[k] for k in f[:3]]
            n = (b-a).cross(c-a)
            ax = max(range(3), key=lambda k: abs(n[k]))
            u, v = ((1, 2), (0, 2), (0, 1))[ax]
            sign = 1 if (n[ax] < 0) == (ax == 1) else -1
            explicit = [(sign*coords[k][u], coords[k][v]) for k in f]
        attrs.append((i in smooth, [(u/s, v/s) for u, v in explicit]))


def poly(mat, outline, h, tr=I, top=None):
    # Outline winds counterclockwise as seen from above.
    n = len(outline)
    points = [(x, y, -h*.5) for x, y in outline]+[(x, y, h*.5) for x, y in (top or outline)]
    faces = [(i, (i+1)%n, (i+1)%n+n, i+n) for i in range(n)]
    faces.extend([tuple(reversed(range(n))), tuple(range(n, 2*n))])
    solid(mat, points, faces, tr)


def box(mat, c, dims, tr=I, bevel=0):
    x, y, h = dims[0]/2, dims[1]/2, dims[2]
    tf = tr @ place(*c)
    if bevel:
        b = min(bevel, .86*x, .86*y, .39*h)
        loop = [(-x+b, -y), (x-b, -y), (x, -y+b), (x, y-b), (x-b, y), (-x+b, y), (-x, y-b), (-x, -y+b)]
        poly(mat, loop, h, tf)
    else:
        poly(mat, [(-x, -y), (x, -y), (x, y), (-x, y)], h, tf)


def strut(mat, a, b, width, depth=None, tr=I, bevel=0):
    # Make the beam's long axis track the endpoints.
    a, b = Vector(a), Vector(b)
    w = b-a
    norm = w.normalized()
    side = norm.cross(Y if abs(norm.y) < .998 else X).normalized()
    down = norm.cross(side)
    axes = Matrix((side, down, norm)).transposed().to_4x4()
    box(mat, (0, 0, 0), (width, depth or width, w.length), tr @ Matrix.Translation((a+b)*.5) @ axes, bevel)


def lathe(mat, profile, tr=I, n=24, closed=False, smooth=True, phase=0, span=tau):
    """Ordered (radius, height) section from bottom to top, spun around Z."""
    m = len(profile)
    full = abs(span-tau) < 1e-6
    pts, fs, uv, sm = [], [], [], set()
    for i in range(n if full else n+1):
        t = phase+span*i/n
        pts.extend((r*cos(t), r*sin(t), z) for r, z in profile)
    distances = [0]
    for (r, z), (r1, z1) in zip(profile, profile[1:]+profile[:1]):
        distances.append(distances[-1]+hypot(r1-r, z1-z))
    for i in range(n):
        k = i*m
        l = (i+1)*m%len(pts)
        for j in range(m if closed else m-1):
            h = (j+1)%m
            fs.append((k+j, l+j, l+h, k+h))
            if smooth and abs(profile[j][1]-profile[h][1]) > 1e-5:
                sm.add(len(fs)-1)
            r = .5*(profile[j][0]+profile[h][0])
            u, v = span*i*r/n, span*(i+1)*r/n
            uv.append([(u, distances[j]), (v, distances[j]), (v, distances[j+1]), (u, distances[j+1])])
    if not closed:
        fs.extend([tuple(reversed(range(0, len(pts), m))), tuple(range(m-1, len(pts), m))])
    elif not full:
        fs.extend([tuple(range(m)), tuple(reversed(range(n*m, (n+1)*m)))])
    solid(mat, pts, fs, tr, sm, uv)


def rod(mat, a, b, radius, n=12, tr=I, smooth=True, upper=None):
    a, b = Vector(a), Vector(b)
    d = b-a
    tf = tr @ Matrix.Translation(a) @ d.to_track_quat('Z', 'Y').to_matrix().to_4x4()
    lathe(mat, [(radius, 0), (upper if upper is not None else radius, d.length)], tf, n, smooth=smooth)


def ring(mat, r, w, depth, tr, n=48, phase=0, span=tau, smooth=True):
    r0, r1 = r-w*.5, r+w*.5
    d = depth*.5
    lathe(mat, [(r1, -d), (r1, d), (r0, d), (r0, -d)], tr, n, True, smooth, phase, span)


def rib(mat, path, radius, tr=I, n=8, smooth=True):
    """Follow a curve in the local XZ plane with an octagonal or round section."""
    verts, fs, uvs = [], [], []
    arc = [0]
    for i, (x, z) in enumerate(path):
        if i:
            arc.append(arc[-1]+hypot(x-path[i-1][0], z-path[i-1][1]))
        p, q = path[max(i-1, 0)], path[min(i+1, len(path)-1)]
        v = Vector((q[0]-p[0], 0, q[1]-p[1])).normalized()
        right = v.cross(Y)
        for j in range(n):
            t = j*tau/n
            verts.append(Vector((x, 0, z))+radius*(cos(t)*Y+sin(t)*right))
    for i in range(len(path)-1):
        for j in range(n):
            k = i*n+j
            l = i*n+(j+1)%n
            fs.append((k, l, l+n, k+n))
            a, b = tau*j*radius/n, tau*(j+1)*radius/n
            uvs.append([(a, arc[i]), (b, arc[i]), (b, arc[i+1]), (a, arc[i+1])])
    fs.extend([tuple(reversed(range(n))), tuple(range(len(verts)-n, len(verts)))])
    solid(mat, verts, fs, tr, range(len(uvs)) if smooth else (), uvs)

def symmetric(placements):
    """Reflect a right-hand assembly on the opposite side of each axis."""
    mirror = Matrix.Diagonal((-1, 1, 1, 1))
    return [p @ q for p in placements for q in (I, mirror)]


def jewel(mat, x, y, z, w, h, depth, tr=I):
    f = tr @ place(x, y, z) @ rotation(pi/2)
    poly(mat, [(0, -h), (w, 0), (0, h), (-w, 0)], depth, f)

def room_p001():
    """Gatehouse Portcullis Vault."""
    # Gatehouse. Banner cloth turns gently around the brass suspension bar.
    gold = tint('Beaten bronze', 'DBA662', .325, .71, .036)
    cloth = tint('Madder velvet', '972236', .822, .016, .032)
    edge = tint('Gold thread', 'F4C977', .485, .437, .147)
    enamel = tint('Gatehouse enamel', '214C55', .318, .396, .04)
    t = place(5.192, 8.012, 0)
    rod(gold, (-1.03, 0, 9.152), (1.03, 0, 9.152), .081, 10, t)
    for s in SIDES:
        x = .744*s
        rod(4, (x, -.075, 9.152), (x, .644, 9.147), .116, 8, t)
        rod(gold, (.952*s, 0, 9.152), (1.119*s, 0, 9.152), .143, 8, t)
    # Folded facings and backs, edged with an inverted chevron.
    mat = cloth
    for i in range(12):
        def point(j, u):
            x = (j-6)*.134
            return x, -.073+.072*cos(j*1.52), 2.936+abs(x)*1.037+u
        p, q = point(i, 0), point(i+1, 0)
        points = [p, q, (q[0], q[1], 9.179), (p[0], p[1], 9.179)]
        points += [(x, y+.057, z) for x, y, z in points]
        solid(edge if i in (0, 11) else cloth, points,
              [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)], t)
        strut(edge, point(i, .293), point(i+1, .293), .133, .098, t)
    p = t @ place(y=-.173)
    jewel(edge, 0, 0, 6.01, .663, 1.829, .119, p)
    jewel(enamel, 0, -.049, 6.01, .517, 1.433, .098, p)
    jewel(gold, 0, -.105, 6.01, .292, .838, .093, p)
    for z in (4.327, 7.761):
        rod(gold, (0, -.172, z), (0, .209, z), .13, 8, p, False)
    install('The keep | woven standards', symmetric(CARD))
    # Exterior companions facing the four approaches.
    t = place(8.236, 10.71, 0)
    lathe(3, [(1.235, .206), (1.24, .957), (1.041, 1.418), (.749, 8.869),
             (.893, 9.294), (.974, 9.696), (1.031, 10.23)], t, 8, smooth=False, phase=pi/8)
    lathe(4, [(1.154, 9.705), (1.148, 10.157), (.886, 10.217)], t, 8, smooth=False)
    lathe(5, [(.698, 10.147), (.661, 11.538)], t, 8, smooth=False, phase=pi/8)
    for i in range(8):
        f = t @ place(angle=(i+.5)*tau/8)
        box(4, (.68, 0, 10.866), (.137, .138, 1.458), f)
    lathe(enamel, [(1.191, 11.463), (1.097, 11.751), (.529, 12.684),
                  (.157, 13.226)], t, 8, smooth=False, phase=pi/8)
    lathe(gold, [(.276, 12.919), (.184, 13.417), (.296, 13.591), (.051, 14.341)], t, 8, smooth=False)
    ring(gold, .843, .138, .207, t @ place(z=9.152), 12)
    install('The keep | watch turrets', symmetric(CARD))
    # The meridian picks up the existing overlapping square masonry.
    rod(4, (0, 0, .73), (0, 0, .784), 1.912, 40)
    ring(gold, 1.846, .124, .089, place(z=.778), 40)
    ring(gold, 1.451, .069, .107, place(z=.764), 40)
    ring(enamel, .753, .321, .077, place(z=.784), 32)
    rod(gold, (0, 0, .761), (0, 0, .813), .492, 12, I, False)
    for i in range(8):
        p = place(z=.811, angle=tau*i/8)
        poly(gold, [(.317, 0), (.865, -.245), (1.759, 0), (.888, .219)], .067, p)
    install('The keep | floor seal')
    # A broad sloping cornice casts a shadow beneath the upper battlements.
    box(3, (0, 10.41, 12.135), (13.183, .808, .383), I, .119)
    box(4, (0, 10.674, 11.809), (13.074, .325, .303))
    for i in range(-7, 8):
        strut(3, (i*.853, 10.33, 11.18), (i*.853, 10.782, 12.037), .274, .361)
    t = place(0, 10.885, 10.968) @ rotation(-pi/2)
    rod(4, (0, 0, -.511), (0, 0, .235), 1.228, 16, t)
    ring(gold, 1.129, .111, .179, t @ place(z=.224), 16)
    for i in range(8):
        f = t @ place(z=.235, angle=i*pi/4)
        poly(gold, [(.18, -.119), (1.047, 0), (.18, .132)], .107, f)
    rod(5, (0, 0, .15), (0, 0, .352), .293, 8, t)
    install('The keep | threshold seals', CARD)
    # Crown the four existing bronze floor braziers.
    t = place(4.65, 4.65, 2.19)
    ring(gold, .438, .097, .136, t, 16)
    ring(gold, .199, .073, .092, t @ place(z=.681), 16)
    lathe(4, [(.231, .708), (.216, .773), (.091, .887), (.03, 1.024)], t, 8)
    for i in range(8):
        f = t @ place(angle=pi*i/4)
        rib(4, [(.423, -.038), (.361, .314), (.179, .72)], .026, f, 5)
    install('The keep | crown lamps', CARD)


def room_p002():
    """Sunken Cistern Crossing."""
    tile = tint('Peacock majolica', '196C69', .263, .216, .057)
    brass = tint('Old gauge brass', 'BC9358', .312, .744, .051)
    foam = tint('Mineral foam', 'ADE7D1', .283, .02, .188)
    water = tint('Aerated pool', '337B86', .137, .12, .101)
    # Twin water niches sit between the stair gate and the corner piers.
    t = place(6.062, 10.29, 0)
    box(1, (0, .338, 4.572), (3.609, 1.435, 4.717), t, .158)
    box(5, (0, .386, 2.799), (3.87, 1.996, .797), t, .157)
    box(5, (0, .23, 6.835), (3.688, 1.949, .331), t, .156)
    for x in (-1.497, 1.497):
        lathe(5, [(.451, 2.616), (.439, 3.289), (.261, 3.47), (.239, 6.081),
                 (.359, 6.197), (.408, 6.811)], t @ place(x, -.403), 10)
        rod(brass, (x, -.403, 3.293), (x, -.403, 3.548), .337, 10, t)
        rod(brass, (x, -.403, 6.097), (x, -.403, 6.339), .382, 10, t)
    f = t @ place(0, 0, 6.859) @ rotation(pi/2)
    rod(tile, (0, 0, -.858), (0, 0, .687), 1.551, 24, f)
    ring(5, 1.539, .359, 1.867, f, 18, 0, pi, False)
    for i in range(11):
        p = f @ place(angle=(i+.5)*pi/11)
        for s in SIDES:
            poly(brass, [(.186, -.056), (1.351, 0), (.186, .062)], .134,
                 p @ place(z=.699 if s > 0 else -.867))
    rod(2, (0, 0, -.932), (0, 0, .883), .333, 12, f)
    # Curved bowl, a low pool and a moulded lip.
    b = t @ place(0, -1.545)
    lathe(5, [(.497, 1.286), (.664, 1.938), (1.188, 2.178), (1.373, 2.654),
             (1.383, 2.889), (1.172, 2.928), (1.02, 2.411)], b, 24)
    ring(brass, 1.38, .127, .143, b @ place(z=2.754), 24)
    rod(3, (0, 0, 2.368), (0, 0, 2.867), 1.13, 24, b)
    # A shaded curved face of water, closed on all four edges.
    box(tile, (0, -.414, 5.569), (2.139, .719, .988), t, .171)
    box(brass, (0, -.701, 5.423), (2.056, .404, .223), t, .097)
    pts, fs = [], []
    nx, ny = 14, 7
    for i in range(ny):
        k = i/(ny-1)
        for j in range(nx):
            x = (j/(nx-1)-.5)*(1.732-.212*k)
            y = -.784-.891*k+.043*sin(19*x+2*k)
            z = 5.432-2.666*k*k+.043*sin(9*x+4*k)
            pts.extend(((x, y, z), (x, y+.073, z)))
            if i and j:
                a = 2*(i*nx+j)
                m = 2*nx
                fs.extend([(a-m-2, a-2, a, a-m), (a+1, a-1, a-m-1, a-m+1)])
    for i in range(ny-1):
        a = 2*i*nx
        b = a+2*(nx-1)
        fs.extend([(a, a+1, a+2*nx+1, a+2*nx), (b, b+2*nx, b+2*nx+1, b+1)])
    for j in range(nx-1):
        a = 2*j
        b = a+2*nx*(ny-1)
        fs.extend([(a, a+2, a+3, a+1), (b, b+1, b+3, b+2)])
    solid(water, pts, fs, t, range(2*(ny-1)*(nx-1)))
    for i in range(5):
        t1 = t @ place((i-2)*.319, 0, 0, pi/2)
        path = [(-.753-.918*j/6, 5.433-2.63*(j/6)**2) for j in range(7)]
        rib(foam if i%2 else 4, path, .033+.021*hash2(78, i), t1, 5)
    install('Spring | fluted overflows', symmetric(CARD))
    # Cornice rain heads picked out against the open corners.
    t = place(9.496, 9.496, 0)
    for s in SIDES:
        box(tile, (0, s*1.401, 6.993), (1.092, .211, 6.567), t)
        for x in (-.535, .535):
            box(brass, (x, s*1.441, 6.997), (.077, .215, 6.692), t)
        for z in (4.116, 6.668, 9.28):
            jewel(brass, 0, s*1.539, z, .407, .816, .105, t)
            jewel(2, 0, s*1.579, z, .181, .405, .112, t)
    lathe(tile, [(1.721, 9.573), (1.939, 9.934), (2.021, 10.351), (2.084, 10.729)], t, 12, smooth=False)
    ring(brass, 2.048, .098, .21, t @ place(z=10.562), 12)
    lathe(5, [(1.566, 11.809), (1.992, 12.17), (2.247, 12.603), (2.288, 12.786),
             (1.712, 12.812), (1.636, 12.442)], t, 12, smooth=False)
    ring(tile, 2.239, .171, .222, t @ place(z=12.671), 12)
    ring(brass, 1.854, .122, .106, t @ place(z=12.793), 12)
    rod(3, (0, 0, 12.401), (0, 0, 12.737), 1.739, 16, t)
    install('Spring | shallow rain heads', CARD)
    # The graduated rods remain visible beneath the original torch line.
    t = place(3.29, 8.971, 0)
    box(tile, (0, 0, 5.556), (.863, .374, 5.407), t, .081)
    rod(brass, (0, -.156, 2.906), (0, -.156, 8.147), .106, 8, t)
    for i in range(21):
        z = 3.147+i*.227
        box(foam if i%4 == 0 else brass, (.094, -.201, z), (.541 if i%4 == 0 else .256, .055, .056), t)
    install('Spring | waterline gauges', symmetric(CARD))
    t = place(1.95, 1.95, 4.272)
    ring(brass, .342, .092, .116, t, 16)
    ring(brass, .215, .081, .076, t @ place(z=.409), 12)
    lathe(tile, [(.263, .45), (.267, .512), (.128, .598), (.024, .783)], t, 8)
    for i in range(6):
        f = t @ place(angle=pi*i/3)
        rod(6, (.34, 0, 0), (.192, 0, .507), .028, 6, f)
    install('Spring | bridge lamps', CARD)


def room_p003():
    """Hall of the Iron Pendulums."""
    brass = tint('Polished brass rim', 'D6A855', .288, .714, .048)
    blue = tint('Night blue enamel', '1E4054', .273, .312, .057)
    lume = tint('Opal clock face', 'EFD4A6', .32, .112, .485)
    glass = tint('Azure clerestory', '287594', .195, .193, .225)
    copper = tint('Aged roof copper', '366C65', .462, .531, .013)
    # Fluted end piers and a pair of radial arches.
    for s in SIDES:
        p = place(s*5.439, 10.933, 0)
        lathe(4, [(.967, .184), (1.073, 1.143), (.889, 1.409), (.667, 4.179),
                 (.883, 4.529), (.937, 4.936)], p, 8, smooth=False)
        lathe(2, [(.943, 1.229), (.916, 1.472), (.741, 1.657)], p, 8, smooth=False)
        lathe(blue, [(.623, 4.43), (.763, 4.812), (.823, 5.498), (.459, 5.689)], p, 8, smooth=False)
        for i in range(10):
            f = p @ place(angle=i*tau/10)
            rod(brass, (.79, 0, 1.334), (.639, 0, 4.476), .059, 6, f)
        lathe(lume, [(.436, 5.384), (.472, 6.322), (.173, 6.845)], p, 8, smooth=False)
        lathe(brass, [(.487, 6.418), (.532, 6.62), (.163, 7.026), (.046, 7.556)], p, 8)
    path = [(5.422*cos(i*pi/26), 4.543+4.965*sin(i*pi/26)) for i in range(27)]
    rib(4, path, .444, place(y=10.936), 10, False)
    for dy in (-.373, .373):
        rib(brass, path, .139, place(y=10.936+dy), 8)
    install('Meridian | opal end lights', PAIR)
    # Two enamel dials share a through shaft. The stationary hands point
    # to the same local hour from both faces.
    t = place(0, 10.928, 9.126) @ rotation(pi/2)
    rod(3, (0, 0, -.634), (0, 0, .625), 2.186, 40, t)
    ring(brass, 2.043, .186, 1.508, t, 40)
    rod(blue, (0, 0, -.705), (0, 0, .704), 1.972, 40, t)
    ring(lume, 1.526, .604, 1.477, t, 40)
    ring(brass, 1.145, .112, 1.501, t, 40)
    ring(lume, .501, .041, 1.433, t, 32)
    for i in range(24):
        q = t @ place(angle=i*tau/24)
        box(3, (1.597, 0, 0), (.371 if i%2 == 0 else .123, .089, 1.541), q)
        if i%2 == 0:
            poly(brass, [(.118, 0), (.701, -.116), (1.136, 0), (.701, .116)], 1.483, q)
    for s in SIDES:
        for a, r in ((.681, 1.747), (2.47, 1.183)):
            q = t @ place(z=.779*s, angle=a if s == 1 else pi-a)
            poly(3, [(-.332, -.107), (r, 0), (-.332, .107)], .105, q)
    rod(brass, (0, 0, -.863), (0, 0, .863), .236, 16, t)
    rod(0, (0, 0, -.915), (0, 0, .914), .133, 12, t)
    install('Meridian | double-faced astronomical clocks', PAIR)
    # A row of blue glass fins between the vault ribs. The crown stays
    # open so the sky is always visible from the transverse crossing.
    for j in range(4):
        a, b = .16+.156*j, .303+.156*j
        def point(f, r):
            return ((7.27+r)*cos(f), (9.81+(5.71+r)*sin(f)))
        p = place(0, 0, 0) @ rotation(pi/2)
        poly(copper if j%2 == 0 else glass, [point(a, -.092), point(a, .062), point(b, .062), point(b, -.092)], 17.817, p)
        u, v = point(a, .134)
        rod(brass, (u, -8.955, v), (u, 8.955, v), .083, 10)
    install('Meridian | clerestory', PAIR)
    for x in (5.527, 8.335):
        box(2, (x, 0, 2.691), (.299, 2.365, .167))
        box(3, (x, 0, 9.023), (.296, 2.361, .252))
        for y in (-.896, .896):
            rod(brass, (x, y, 2.628), (x, y, 9.147), .114, 8)
            for z in (2.759, 8.815):
                rod(blue, (x, y, z-.278), (x, y, z+.28), .198, 8)
    # Enamel plaques in the shadow of the colonnade.
    f = place(8.378, 0, 6.036, pi/2) @ rotation(pi/2)
    rod(blue, (0, 0, -.27), (0, 0, .124), .793, 16, f)
    ring(brass, .714, .091, .484, f, 16)
    for i in range(8):
        q = f @ place(angle=i*pi/4)
        poly(lume, [(.06, -.077), (.689, 0), (.066, .092)], .461, q)
    install('Meridian | colonnade badges', [p @ place(y=y) for p in PAIR for y in (-8.7, -2.9, 2.9, 8.7)])


def room_p004():
    """Alchemist Ossuary Lab."""
    brass = tint('Alembic brass', 'D9A45F', .294, .783, .061)
    aqua = tint('Malachite glass', '379E83', .233, .231, .315)
    amber = tint('Saffron glass', 'BB7832', .224, .148, .272)
    violet = tint('Violet crystal', '756694', .233, .236, .262)
    page = tint('Deckle edges', 'DAC799', .823, .033, .038)
    binding = tint('Oxblood vellum', '892D29', .527, .153, .026)
    patina = tint('Weathered copper', '296965', .389, .495, .046)
    roof = tint('Bottle glass', '35635E', .211, .233, .124)
    # Leather-bound volumes on the open shelf beneath the bench.
    for i in range(13):
        t = place(-2.977+.428*i+(.448 if i >= 7 else 0), 2.808, 1.868)
        h = .458+.198*hash2(i, 8)
        colour = (binding, 5, patina)[i%3]
        box(colour, (0, 0, h*.5), (.372, .584, h), t, .044)
        box(page, (0, .265, h*.52), (.317, .112, h*.776), t)
        for z in (.094, h-.073):
            box(brass, (0, .301, z), (.357, .055, .021), t)
    box(3, (0, 3.378, 2.711), (7.266, .093, .205), I, .061)
    for i in range(17):
        x = (i-8)*.396
        rod(brass, (x, 3.371, 2.722), (x, 3.462, 2.722), .047, 6, I, False)
    # Bronze straps and a little glass sight-bowl on the standing vessel.
    for z, r in ((3.107, .674), (3.966, .599), (4.487, .276)):
        ring(brass, r, .116, .089, place(-1.6, 2, z), 20)
    f = place(-1.601, 2.602, 3.857) @ rotation(-pi/2)
    rod(3, (0, 0, -.307), (0, 0, .148), .417, 18, f)
    ring(brass, .368, .082, .089, f @ place(z=.136), 18)
    lathe(aqua, [(.322, .127), (.292, .198), (.061, .237)], f, 14)
    install('Laboratory | scrolls and sight glass')
    # A dozen individually scaled, corked specimen jars.
    for k, col in enumerate((aqua, amber, violet)):
        profile = [(.176, -.031), (.23, .043), (.224, .219), (.159, .37), (.086, .422),
                 (.094, .584), (.119, .616), (.106, .671)]
        lathe(col, profile, I, 12)
        ring(brass, .221, .029, .035, place(z=.108), 12)
        rod(5, (0, 0, .636), (0, 0, .749), .081, 8, I, False)
        ring(brass, .093, .024, .043, place(z=.526), 12)
        positions = [(-3.16, 2.743, 2.847), (-2.616, 2.872, 2.847), (-.608, 2.817, 2.847),
                   (1.743, 2.836, 2.847), (2.302, 2.977, 2.847), (2.93, 2.759, 2.847),
                   (-5.988, -7.321, 3.183), (-5.379, -7.33, 3.183), (-4.743, -7.346, 3.183),
                   (4.804, -7.313, 3.183), (5.456, -7.341, 3.183), (5.941, -7.328, 3.183)]
        install('Laboratory | prepared specimens '+str(k), [
            place(*positions[i]) @ Matrix.Diagonal((1, 1, .766+.567*hash2(i, 26), 1))
            for i in range(k, len(positions), 3)])
    # Illuminated specimen cabinets flank the rear portal.
    t = place(5.458, -7.657, 0)
    box(5, (0, 0, 3.998), (2.384, .754, 6.199), t, .131)
    box(8, (0, .418, 5.014), (2.082, .179, 3.485), t, .078)
    for s in SIDES:
        x = s*1.083
        lathe(3, [(.189, 1.04), (.235, 1.368), (.117, 1.736), (.136, 6.892), (.247, 7.104)],
              t @ place(x, .354), 10)
    for z in (1.38, 3.123, 4.997, 6.927):
        box(5, (0, .257, z), (2.625, 1.249, .155), t, .059)
        box(brass, (0, .879, z), (2.322, .064, .068), t)
    for x in (-.672, 0, .672):
        f = t @ place(x, .68, 5.053)
        lathe(aqua if x else violet, [(.111, -.04), (.227, .124), (.269, .445),
             (.207, .672), (.104, .758), (.136, 1.138)], f, 10)
        lathe(brass, [(.153, 1.079), (.159, 1.234), (.088, 1.339)], f, 10)
    for i in range(6):
        x = -.804+.317*i
        box(binding if i%2 else patina, (x, .614, 3.922), (.291, .329, 1.348+.136*hash2(i, 7)), t, .036)
        box(brass, (x, .771, 3.641), (.266, .039, .076), t)
    install('Laboratory | specimen cabinets', symmetric((I,)))
    # Delicate suspended balance, its pans flanking the copper flue.
    rod(brass, (0, 2, 7.053), (0, 2, 9.891), .089, 10)
    t = place(0, 2, 7.417)
    rod(3, (-2.849, 0, 0), (2.849, 0, 0), .076, 10, t)
    f = t @ rotation(pi/2)
    ring(brass, .62, .086, .17, f, 24)
    rod(3, (0, 0, -.182), (0, 0, .161), .212, 12, f)
    for x in (-2.624, 2.624):
        p = t @ place(x, 0, -2.155)
        for i in range(3):
            a = p @ place(angle=i*tau/3)
            rod(brass, (.636, 0, .189), (0, 0, 2.155), .023, 6, a)
        lathe(brass, [(.194, -.065), (.486, .012), (.7, .197), (.702, .249), (.601, .228), (.169, .018)], p, 16)
        lathe(aqua, [(.233, -.029), (.29, .367), (.186, .531), (.072, .605), (.086, .908)], p, 12)
    install('Laboratory | suspended balance')
    # Curved bottle-glass roof lobes give the lab its own silhouette.
    pts, fs = [], []
    for i in range(12):
        u = i/11
        x = 8.913-6.636*u
        h = 10.557+4.071*sin(u*pi*.5)
        w = x*(.146+.171*sin(pi*u))
        pts.extend(((x, -w, h-.061), (x, w, h-.061), (x, w, h+.088), (x, -w, h+.088)))
        if i:
            for j in range(4):
                k, l = 4*i+j, 4*i+(j+1)%4
                fs.append((k-4, k, l, l-4))
    fs.extend([(3, 2, 1, 0), (44, 45, 46, 47)])
    solid(roof, pts, fs)
    rib(patina, [(x, z+.032) for x, y, z in pts[2::4]], .196, I, 8)
    for i in (1, 4, 7, 9):
        x, y, h = pts[4*i+2]
        rod(brass, (x, -y, h), (x, y, h), .063, 8)
    install('Laboratory | roof lobes', [place(angle=i*pi/4) for i in range(8)])


def room_p005():
    """Warden Chain-Lift Shaft."""
    brass = tint('Dented brass edging', 'C8873D', .318, .704, .049)
    patina = tint('Oxide green', '245B53', .412, .478, .047)
    amber = tint('Amber landing light', 'FFA12E', .254, .199, .851)
    green = tint('Jade indicator', '51D49B', .199, .153, .977)
    maroon = tint('Red enamel', '9B3C2B', .341, .365, .101)
    # Octagonal drain at the base of the open landing. Bronze strips
    # cross the tread without changing the walk elevation.
    rod(2, (0, 0, .209), (0, 0, .334), 1.923, 24)
    ring(brass, 1.87, .121, .176, place(z=.327), 24)
    ring(patina, 1.666, .133, .139, place(z=.308), 24)
    for i in range(-6, 7):
        y = i*.236
        length = sqrt(1.804**2-y*y)*2
        box(1, (0, y, .331), (length, .109, .089))
    ring(1, 3.816, .247, .35, place(z=.391), 8, pi/8, smooth=False)
    ring(brass, 4.125, .103, .378, place(z=.388), 8, pi/8, smooth=False)
    install('Landing | cast vent and sump')
    t = place(2.773, 2.773)
    # Brackets on the outboard side of the original guide.
    lathe(2, [(.593, .173), (.596, .63), (.471, .724), (.251, 1.02), (.204, 4.534),
             (.346, 4.798), (.38, 5.249)], t, 10)
    for z in (1.171, 4.631):
        rod(brass, (0, 0, z-.109), (0, 0, z+.139), .303, 10, t)
    for z in (.663, 1.143, 4.503, 5.123):
        strut(1, (0, 0, z), (-.417, -.417, z), .14, .158, t)
    f = t @ place(z=2.983, angle=-pi/4)
    box(patina, (0, .127, 0), (.736, .39, 2.307), f, .123)
    for i in range(3):
        z = .59*(i-1)
        rod(brass, (0, .19, z), (0, .446, z), .266, 12, f)
        rod(green if i == 0 else maroon, (0, .399, z), (0, .507, z), .185, 12, f)
    for x in (-.278, .278):
        box(brass, (x, .32, 0), (.049, .08, 2.109), f)
    # Lantern guard, with a perforated shade just below each gallery.
    lathe(brass, [(.211, 3.713), (.422, 3.857), (.406, 4.064)], t, 12)
    lathe(amber, [(.326, 4.021), (.392, 4.226), (.329, 4.608)], t, 12)
    for i in range(7):
        p = t @ place(angle=tau*i/7)
        rod(2, (.371, 0, 4.017), (.316, 0, 4.723), .029, 6, p)
    lathe(brass, [(.47, 4.537), (.408, 4.686), (.176, 4.886)], t, 12)
    install('Landing | call boxes', CARD)
    # Open lattice leaves on the oak upper car.
    t = place(0, 2.298, 0)
    for z in (6.373, 7.211, 9.638, 10.026):
        box(1, (0, .04, z), (4.545, .19, .148), t)
    for x in (-1.934, 0, 1.934):
        box(2, (x, .062, 8.183), (.153, .165, 4.064), t)
    for j in range(5):
        x = -1.929+.772*j
        for y, sgn in ((.026, 1), (.123, -1)):
            strut(1, (x, y, 8.383-1.202*sgn), (x+.772, y, 8.383+1.202*sgn), .074, .056, t)
        box(patina, (x+.391, .071, 6.811), (.707, .146, .75), t)
    box(2, (0, .118, 5.901), (4.741, .226, .437), t)
    for i in range(-7, 8):
        x = .275*i
        p = t @ place(x, .241, 5.914) @ rotation(pi/2)
        poly(brass, [(-.127, -.138), (.015, -.138), (.122, .138), (-.015, .138)], .056, p)
    for x in (-1.751, 1.751):
        lathe(amber, [(.116, 5.264), (.248, 5.436), (.237, 5.785)], t @ place(x, 0), 10)
    install('Car | brass lattice and lamps', CARD)
    # Broad copper hoods shade each of the gallery arches.
    t = place(0, 11.203, 8.144)
    box(5, (0, -.46, -.093), (8.878, .893, .412), t)
    a = t @ rotation(-.387)
    box(patina, (0, 0, .269), (9.592, 1.863, .198), a)
    box(brass, (0, .927, .295), (9.624, .164, .204), a)
    for i in range(-8, 9):
        box(1, (i*.557, 0, .371), (.079, 1.823, .11), a)
    for s in SIDES:
        x = 4.038*s
        strut(5, (x, -.773, -1.437), (x, .798, .029), .298, .284, t)
        p = place(5.776*s, 10.896, 0)
        box(2, (0, 0, 6.969), (.616, .261, 11.462), p, .092)
        for z in (1.529, 3.129, 4.729, 6.329, 9.569, 11.169, 12.769):
            box(1, (0, 0, z), (.779, .468, .207), p, .083)
            rod(brass, (0, .159, z), (0, .332, z), .123, 6, p, False)
    install('Landing | copper hoods', CARD)


def room_p006():
    """Cinder Forge Anvil Chamber."""
    brass = tint('Hot brass', 'DA863E', .343, .731, .086)
    copper = tint('Worked copper', '78412D', .414, .518, .038)
    embers = tint('Heart of fire', 'FF4922', .226, .196, .976)
    slate = tint('Vent cover', '334958', .433, .494, .019)
    orange = tint('Amber plume', 'FF9428', .374, .121, 1.198)
    # Asymmetric flames turn in a low draught and spring from the coal bed.
    for i in range(19):
        x = -1.859+i*.207
        y = .071+.863*hash2(15, i)
        h = .233+.916*hash2(123, i)
        lean = .237*(hash2(49, i)-.612)
        pts, faces = [], []
        for k, (z, r, dx) in enumerate(((2.163, .089, 0), (2.472, .207, -.044),
                                     (2.511+.233*h, .184, .059),
                                     (2.563+.541*h, .108, .095+lean),
                                     (2.563+.803*h, .047, .022+lean),
                                     (2.561+h, .008, .047+2*lean))):
            for j in range(5):
                a = tau*j/5+.146*k
                pts.append((x+r*cos(a)+dx, y+.853*r*sin(a)+.057*cos(3*k), z))
                if k:
                    m, n = k*5+j, k*5+(j+1)%5
                    faces.append((m-5, n-5, n, m))
        faces.extend([(4, 3, 2, 1, 0), (25, 26, 27, 28, 29)])
        solid((orange, 12, embers, orange, 12)[i%5], pts, faces, smooth=range(25))
    install('Hearth | firelight', PAIR)
    # Half-width repeating copper apron panels with small coal doors.
    box(3, (1.465, 2.298, 1.51), (2.837, .192, .826), I, .084)
    box(copper, (1.465, 2.418, 1.54), (2.54, .113, .644), I, .045)
    for i in range(6):
        x = .513+.384*i
        box(3, (x, 2.479, 1.532), (.141, .083, .437))
        box(embers, (x, 2.531, 1.483), (.064, .037, .295))
    # Raised seams articulate the converging planes of the existing hood.
    strut(brass, (3.277, 3.498, 6.016), (1.26, 1.86, 9.57), .12, .131)
    strut(3, (.546, 3.518, 6.016), (.241, 1.88, 9.57), .166, .153)
    box(copper, (2.136, 3.517, 6.153), (4.232, .186, .366))
    for i in range(6):
        x = .43+i*.695
        rod(brass, (x, 3.537, 6.144), (x, 3.717, 6.144), .079, 6, I, False)
    t = place(4.046, 3.253, 0)
    lathe(copper, [(.313, 1.215), (.331, 1.574), (.234, 1.847), (.159, 2.619)], t, 10)
    lathe(brass, [(.177, 4.312), (.301, 4.611), (.324, 4.732)], t, 10)
    rod(0, (0, 0, 4.714), (0, 0, 5.453), .242, 10, t)
    lathe(copper, [(.367, 5.402), (.38, 5.592), (.171, 5.793)], t, 10)
    for j in range(6):
        f = t @ place(angle=tau*j/6)
        rod(3, (.267, 0, 4.686), (.289, 0, 5.477), .032, 5, f)
    install('Hearth | pierced apron and lanterns', symmetric(PAIR))
    # Three broad ridge bands and a louvred clerestory, sitting directly
    # on the pitch of the original roof.
    for y in (4.228, 7.387, 11.212):
        z = 12.62+.55*(12.35-y)
        box(copper, (0, y, z), (2*y, .172, .169))
    t = place(4.991, 8.583, 0)
    box(2, (0, 0, 15.321), (3.518, 2.838, 1.866), t, .069)
    box(3, (0, 1.417, 15.57), (3.227, .181, 1.123), t)
    for i in range(5):
        box(0, ((i-2)*.549, 1.497, 15.543), (.312, .119, .89), t)
    box(slate, (0, .066, 16.372), (4.144, 3.368, .261), t, .129)
    for s in SIDES:
        strut(copper, (1.897*s, 1.766, 16.493), (0, 1.766, 17.081), .171, .159, t)
    poly(slate, [(-1.909, 16.431), (1.909, 16.431), (0, 17.086)], 3.419, t @ rotation(pi/2))
    install('Roof | furnace dormers', CARD)


def room_p007():
    """Crypt of the Four Sarcophagi."""
    bronze = tint('Weathered tomb bronze', 'BA8441', .382, .731, .046)
    enamel = tint('Midnight blue enamel', '1F3E71', .197, .341, .077)
    lapis = tint('Lapis lazuli', '286188', .268, .212, .163)
    ivory = tint('Beeswax', 'E1BD83', .511, .096, .057)
    flame = tint('Votive light', 'FFB657', .179, .116, .994)
    silver = tint('Pale gilt wire', 'ECD3A3', .337, .678, .106)
    # Turn each panel into a miniature enamel reliquary.
    t = place(2.558, 3.817, 1.602, pi/2)
    for j in (-1, 0, 1):
        p = t @ place(1.101*j, 0, 0)
        box(enamel, (0, .024, 0), (.711, .109, .623), p, .078)
        jewel(bronze, 0, .09, 0, .282, .277, .104, p)
        jewel(lapis, 0, .131, 0, .143, .196, .051, p)
        for x in (-.302, .302):
            for z in (-.231, .231):
                rod(silver, (x, .041, z), (x, .129, z), .041, 6, p, False)
    for z in (1.178, 2.126):
        box(bronze, (2.571, 3.798, z), (.113, 3.649, .063))
    for y in (2.177, 5.421):
        box(bronze, (3.606, y, 2.219), (2.291, .122, .128))
    # Blue and gold ledger at the foot of each effigy.
    box(enamel, (3.593, 5.613, 1.592), (1.676, .117, .768), I, .075)
    for i in range(3):
        x = 3.593+.51*(i-1)
        jewel(bronze, x, 5.674, 1.593, .218, .307, .103)
        jewel(silver, x, 5.723, 1.593, .081, .22, .049)
    install('Crypt | memorial panels', symmetric(PAIR))
    # Votive candles of different heights on a turned stone plinth.
    t = place(3.057, 6.439)
    lathe(3, [(.465, .243), (.469, .67), (.312, .81), (.202, 1.14),
             (.211, 1.813), (.338, 2.082), (.46, 2.153)], t, 10)
    lathe(bronze, [(.364, 2.047), (.534, 2.177), (.526, 2.239)], t, 12)
    for i in range(5):
        f = t @ place(angle=i*tau/5) @ place(.293, 0)
        h = 2.418+.47*hash2(i, 102)
        rod(ivory, (0, 0, 2.186), (0, 0, h), .097, 10, f)
        rod(0, (0, 0, h-.027), (0, 0, h+.091), .022, 6, f)
        lathe(flame, [(.052, h+.036), (.082, h+.136), (.019, h+.312)], f, 8)
    install('Crypt | votives', symmetric(PAIR))
    # A hanging star under the flat stone ceiling. The ceiling is
    # intentionally left intact in the original scene.
    lathe(0, [(.792, 6.736), (1.698, 6.977), (2.533, 7.313), (2.652, 7.883)], I, 24)
    ring(bronze, 2.316, .166, .224, place(z=7.226), 24)
    ring(bronze, 1.579, .11, .183, place(z=6.989), 24)
    lathe(lapis, [(.126, 5.711), (.669, 6.318), (.539, 6.869)], I, 12, smooth=False)
    for i in range(12):
        q = place(angle=tau*i/12)
        rib(bronze, [(.034, 5.723), (.636, 6.289), (.809, 6.745), (2.322, 7.249)], .062, q, 6)
    install('Crypt | canopy boss')
    # Rail and hanging Gothic leaflets along the walls.
    for x in (2.245, 6.902):
        lathe(0, [(.366, .253), (.31, .891), (.189, 1.216), (.188, 5.106),
                 (.311, 5.463), (.406, 5.797)], place(x, 9.465), 10)
        for z in (1.014, 4.946, 5.574):
            rod(bronze, (x, 9.465, z-.104), (x, 9.465, z+.104), .318, 10)
    box(enamel, (4.645, 9.517, 6.575), (5.145, .541, 1.567), I, .143)
    f = place(4.657, 9.237) @ rotation(pi/2)
    for i in range(7):
        x = .681*(i-3)
        poly(bronze, [(x-.33, 6.817), (x, 5.154), (x+.33, 6.817)], .172, f)
        poly(lapis, [(x-.18, 6.5), (x, 5.6), (x+.18, 6.5)], .222, f)
    box(bronze, (4.689, 9.176, 6.846), (5.125, .217, .175))
    install('Crypt | foil valance', symmetric(CARD))
    # Pinnacles stay inside the wall envelope and below the vault boss.
    t = place(9.431, 9.433, 0)
    lathe(3, [(1.159, 8.229), (1.139, 9.467), (.79, 9.682), (.746, 10.429)], t, 8, smooth=False)
    lathe(bronze, [(.801, 10.247), (.982, 10.474), (.943, 10.632)], t, 8, smooth=False)
    rod(flame, (0, 0, 10.546), (0, 0, 11.788), .636, 8, t, False)
    for i in range(8):
        p = t @ place(angle=i*pi/4)
        rod(0, (.719, 0, 10.475), (.714, 0, 11.922), .083, 8, p)
    lathe(enamel, [(1.011, 11.67), (1.027, 11.894), (.583, 12.403), (.201, 13.683)], t, 8, smooth=False)
    lathe(bronze, [(.297, 13.418), (.21, 13.824), (.279, 13.978), (.032, 14.782)], t, 8)
    box(enamel, (0, 10.636, 6.967), (16.633, .127, .553))
    for i in range(21):
        jewel(bronze, (i-10)*.761, 10.706, 6.946, .356, .258, .129)
    for x in (-5.185, 5.185):
        box(enamel, (x, 10.591, 3.691), (2.831, .141, 4.517))
        p = place(x, 10.699, 4.386) @ rotation(-pi/2)
        ring(bronze, 1.308, .223, .206, p, 16, 0, pi)
        for s in SIDES:
            box(bronze, (x+1.306*s, 10.672, 2.921), (.221, .195, 3.012))
        for j in range(3):
            jewel(bronze, x+.637*(j-1), 10.67, 3.592, .272, 1.294-.438*abs(j-1), .161)
            jewel(lapis, x+.637*(j-1), 10.75, 3.592, .143, .908-.432*abs(j-1), .093)
    install('Crypt | lanterns and exterior arcade', CARD)
    # Reeded ledger strips follow the joints of the flagstones.
    for x in (1.571, 1.763):
        box(bronze, (x, 0, .399), (.058, 19.532, .037))
    for i in range(-4, 5):
        p = place(1.671, 2.136*i, .399)
        poly(bronze, [(-.313, 0), (0, -.428), (.314, 0), (0, .428)], .041, p)
        poly(enamel, [(-.221, 0), (0, -.266), (.221, 0), (0, .266)], .052, p)
        poly(silver, [(-.104, 0), (0, -.167), (.104, 0), (0, .167)], .064, p)
    install('Crypt | ledger strips', PAIR)

def main():
    global layer
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--write', action='store_true', help='Replace the generated layer')
    mode.add_argument('--check', action='store_true', help='Verify the published layer, the default')
    parser.add_argument('rooms', nargs='*', help='Room IDs, default all seven')
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
    manifest = json.loads((ROOT/'tools/interiors-manifest.json').read_text())
    rooms = manifest['rooms']
    pending = []
    for key in args.rooms or rooms:
        if key not in rooms:
            parser.error(f'No room {key} in the interiors manifest')
        path = ROOT/'parts'/key/'part.gltf'
        if path.is_symlink() or path.resolve().parent != ROOT/'parts'/key:
            raise ValueError('Unexpected output path')
        record = rooms[key]
        doc = read_base(path, record)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        layer = Layer(doc, record)
        globals()['room_'+key]()
        result = layer.finish()
        if not args.write and path.read_bytes() != result:
            raise ValueError(f'{key} requires a rebuild')
        print(f'{key} | {record["title"]} | +{layer.triangles} triangles | {len(result)} bytes')
        if args.write:
            pending.append((path, result))
    # Check every requested input and size before replacing any file.
    for path, result in pending:
        path.write_bytes(result)


if __name__ == '__main__':
    main()
