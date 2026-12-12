"""Rusted Aqueduct Valve Room  /  ~loopfunder-team

Run build() inside an empty Blender 5.3 scene. All surfaces, UVs and material
images are generated here. Share the piece under CC-BY-4.0.
"""

import bpy
from math import cos, sin, pi, tau, sqrt, floor, acos, atan2, hypot
from mathutils import Matrix, Vector

# All construction is in metres and Z up. The material tiles and the geometry
# are generated locally. This file requires no textures, add-ons or file access.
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


def field(n, xfreq, yfreq, seed):
    # Periodic bicubic blending, with both edges completely tileable.
    g = [[hash2(i+seed, j+3*seed) - .5 for i in range(xfreq)] for j in range(yfreq)]
    def stripe(freq):
        result = []
        for i in range(n):
            p = (i+.5) * freq/n
            j = floor(p)
            t = p-j
            result.append((j, (j+1) % freq, t*t*(3-2*t)))
        return result
    values = []
    xs = stripe(xfreq)
    for j, k, a in stripe(yfreq):
        row = [u+(v-u)*a for u, v in zip(g[j], g[k])]
        values.extend(row[x] + (row[y]-row[x])*t for x,y,t in xs)
    return values


def relief(kind, n):
    wood = kind == 'wood'
    w = 7 if wood else 1
    low = field(n, 4, 4, 162)
    middle = field(n, 12, 12*w, 701)
    high = field(n, 40, 40, 345)
    grit = field(n, n, n, 618)
    levels, colour, rough = [], [], []
    for i in range(n*n):
        x, y = (i % n + .5)/n, (i // n + .5)/n
        a, b, c, d = low[i], middle[i], high[i], grit[i]
        # Chromatic weathering, with a different spatial spectrum for each finish.
        hue = 0
        if kind in ('ashlar', 'brick', 'paving'):
            nx,ny = {'ashlar':(4,7), 'brick':(7,14), 'paving':(4,4)}[kind]
            v = y*ny + .032*c + .016*d
            u = x*nx + (.5 if floor(v)%2 and nx!=ny else 0) + .025*b + .012*d
            edge = min(abs(u-round(u)),abs(v-round(v))*nx/ny)
            seam = min(1,max(0,(.046-edge)*29))
            block = hash2(floor(u)%nx+6, floor(v)%ny+47)-.5
            l = .75 + .23*a + .17*b + .165*c + .12*d + .26*block - .30*seam
            h = .1*a + .08*b + .06*c + .05*d + .12*block - .31*seam
            hue = .06*block + .06*a
        elif kind=='glass':
            ripple = sin(6*tau*x + 4*a + 3*b + .48*c)
            flint = sin(13*tau*y + .7*ripple + 6*b)
            vein = max(0,1-abs((a+.39*b+.21*c)*14))
            l = .70 + .14*ripple + .18*flint + .29*b + .12*d - .32*vein
            h = .24*b+.15*flint+.09*ripple
            hue = .18*ripple
        elif kind=='wood':
            cut = y*38 + 1.1*a + .08*b + .022*c
            grain = sin(tau*cut)
            h = .08*a + .11*b + .05*c + .03*d + .055*grain
            l = .64 + .21*a + .24*b + .11*c + .08*d + .15*grain
            hue = .09*grain
        elif kind in ('titanium','ceramic'):
            brush = hash2(i//n,122)-.5
            stain = max(0.0,(-.25-a-b*.20-.18*c)*1.3)
            h = .031*a + .016*b + .009*c + .037*d + .042*brush
            l = .845 + .072*a + .045*b + .060*c + .082*d + .094*brush - stain*.34
            if kind=='ceramic':
                l = .87 + .075*a + .06*b + .047*d - stain*.22
                h *= .40
            hue = .024*stain
        elif kind=='metal':
            spot = max(0,.5-(a+b*.55+c*.23+.10*d)*1.5)
            h = .08*a + .032*b + .021*c + .024*d - .044*spot
            l = .88 - .25*spot + .12*b + .08*c + .13*d
            hue = .07*spot
        elif kind=='water':
            wave = sin(y*tau*15+5*a+1.5*b)
            h = .25*wave+.40*a+.15*b+.07*c
            l = .76+.09*wave+.2*a+.08*c
        else:
            vein = max(0, 1-abs((a + .34*b + .19*c + .035*d)*11))
            h = .14*a+.095*b+.075*c+.07*d-.04*vein
            l = .70+.32*a+.21*b+.16*c+.19*d-.135*vein
            hue = .09*a-.04*b
        levels.append(h)
        colour.append((l+hue, l+.06*b, l-hue))
        rough.append(.11*c+.05*d-.22*h-.075*a)
    return levels, colour, rough


def bake_cavities(levels, n, resolution=64):
    """Cycles AO on a small relief coupon, repeated into each finish's UVs."""
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 6
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.seed = 11
    scene.render.bake.margin = 0
    mesh = bpy.data.meshes.new('Relief proof')
    # Padding around the coupon lets the sampler see the adjacent repeat.
    m = resolution+5
    points = []
    faces = []
    for j in range(m):
        for i in range(m):
            x, y = (i-2)/resolution, (j-2)/resolution
            h = levels[(round(y*n)%n)*n+round(x*n)%n]
            points.append((x, y, h*.047))
            if i and j:
                k = j*m+i
                faces.append((k-m-1, k-m, k, k-1))
    mesh.from_pydata(points, [], faces)
    uv = mesh.uv_layers.new()
    for l in mesh.loops:
        uv.data[l.index].uv = points[l.vertex_index][:2]
    ob = bpy.data.objects.new('Patina proof', mesh)
    scene.collection.objects.link(ob)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    mat = bpy.data.materials.new('Cavity bake')
    mat.use_nodes = True
    mesh.materials.append(mat)
    tex = mat.node_tree.nodes.new('ShaderNodeTexImage')
    img = bpy.data.images.new('Baked occlusion', n, n, alpha=False, float_buffer=True)
    img.colorspace_settings.name = 'Non-Color'
    tex.image = img
    mat.node_tree.nodes.active = tex
    bpy.ops.object.bake(type='AO', use_clear=True, margin=0)
    ambient = img.pixels[:][::4]
    bpy.data.objects.remove(ob, do_unlink=True)
    bpy.data.meshes.remove(mesh)
    bpy.data.materials.remove(mat)
    bpy.data.images.remove(img)
    return ambient


def image(name, values, n, linear):
    img = bpy.data.images.new(name, n, n, alpha=False)
    if linear:
        img.colorspace_settings.name = 'Non-Color'
    img.pixels.foreach_set(values)
    img.update()
    img.pack()
    return img


def finish(kind, roughness, metal, n=256):
    height, colours, rough = relief(kind, n)
    ao = bake_cavities(height, n)
    rgb, arm, normal = [], [], []
    for i in range(n*n):
        x, y = i % n, i // n
        u = (height[y*n+(x-1)%n]-height[y*n+(x+1)%n])*1.1
        v = (height[(i-n)%(n*n)]-height[(i+n)%(n*n)])*1.1
        norm = .5/sqrt(1+u*u+v*v)
        normal.extend((.5+u*norm, .5+v*norm, .5+norm, 1.0))
        weather = .79+.21*ao[i]
        red, green, blue = colours[i]
        rgb.extend((red*weather, green*weather, blue*weather, 1.0))
        arm.extend((ao[i], max(.045,min(.99,roughness+rough[i])), metal, 1.0))
    return (image(kind+' colour', rgb, n, False),
            image(kind+' roughness metal', arm, n, True),
            image(kind+' normal', normal, n, True))


def linear_rgb(s):
    return tuple((int(s[i:i+2],16)/255)**2.2 for i in (0,2,4))


def materials(finishes, palette):
    for name, settings in finishes.items():
        tiles[name] = finish(*settings)
    for label, spec in palette.items():
        style, hue, scale = spec[:3]
        matscale[label] = scale
        mat = bpy.data.materials.new(label)
        mat.use_nodes = True
        mats[label] = mat
        tree = mat.node_tree
        node = tree.nodes.new
        wire = tree.links.new
        shader = tree.nodes.get('Principled BSDF')
        shader.location = 180, 80
        base = linear_rgb(hue)
        mat.diffuse_color = (*base,1.0)
        colour, packed, relief_map = tiles[style]
        def source(img, y):
            q = node('ShaderNodeTexImage')
            q.image = img
            q.location = -640, y
            return q.outputs['Color']
        tint = node('ShaderNodeMix')
        tint.data_type = 'RGBA'
        tint.location = -240, 360
        tint.blend_type = 'MULTIPLY'
        tint.inputs[0].default_value = 1
        tint.inputs[7].default_value = (*base,1)
        wire(source(colour, 360), tint.inputs[6])
        wire(tint.outputs[2], shader.inputs['Base Color'])
        if len(spec)>4:
            shader.inputs['Roughness'].default_value = spec[4]
        else:
            split = node('ShaderNodeSeparateColor')
            split.location = -220, 60
            wire(source(packed, 60), split.inputs[0])
            wire(split.outputs[1], shader.inputs['Roughness'])
            wire(split.outputs[2], shader.inputs['Metallic'])
            bump = node('ShaderNodeNormalMap')
            bump.location = -240,-210
            bump.inputs['Strength'].default_value = .72
            wire(source(relief_map,-250), bump.inputs['Color'])
            wire(bump.outputs[0], shader.inputs['Normal'])
        if len(spec)>3:
            shader.inputs['Emission Color'].default_value = (*base,1)
            shader.inputs['Emission Strength'].default_value = spec[3]


# The solids below are made out of oriented profiles rather than collections of
# unscaled default primitives. Curved bands receive arc-length UVs, while cut
# faces and blocks use a world-metre projector in the local construction frame.
mats, matscale, tiles = {}, {}, {}
pieces = {}
frame = I


def solid(mat, points, faces, transform=I, smooth=(), uvs=None):
    vert, face, attrs = pieces.setdefault(mat, ([], [], []))
    offset = len(vert)
    s = matscale[mat]
    coords = [transform @ Vector(p) for p in points]
    vert.extend(coords)
    for i, f in enumerate(faces):
        face.append(tuple(k+offset for k in f))
        explicit = uvs[i] if uvs and i<len(uvs) else None
        if explicit is None:
            a,b,c = [coords[k] for k in f[:3]]
            n = (b-a).cross(c-a)
            ax = max(range(3),key=lambda k: abs(n[k]))
            u,v = ((1,2),(0,2),(0,1))[ax]
            sign = 1 if (n[ax]<0)==(ax==1) else -1
            explicit = [(sign*coords[k][u],coords[k][v]) for k in f]
        attrs.append((i in smooth, [(u/s,v/s) for u,v in explicit]))


def install(label, placements=(I,)):
    """Publish a kit module as shared Blender mesh data, once per placement."""
    for mat,(verts,faces,attrs) in pieces.items():
        mesh = bpy.data.meshes.new(label+' | '+mat)
        mesh.from_pydata(verts, [], faces)
        mesh.materials.append(mats[mat])
        layer = mesh.uv_layers.new(name='Metres')
        for face, (smooth, uvs) in zip(mesh.polygons,attrs):
            face.use_smooth = smooth
            for i,pair in zip(face.loop_indices,uvs):
                layer.data[i].uv = pair
        mesh.update()
        for tr in placements:
            ob = bpy.data.objects.new(mesh.name, mesh)
            bpy.context.scene.collection.objects.link(ob)
            ob.matrix_world = tr
    pieces.clear()


def poly(mat, outline, h, tr=I, top=None):
    # Outline winds counterclockwise as seen from above.
    n = len(outline)
    points = [(x,y,-h*.5) for x,y in outline]+[(x,y,h*.5) for x,y in (top or outline)]
    faces = [(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)]
    faces.extend([tuple(reversed(range(n))),tuple(range(n,2*n))])
    solid(mat,points,faces,tr)


def box(mat, c, dims, tr=I, bevel=0):
    x,y,h = dims[0]/2,dims[1]/2,dims[2]
    tf = tr @ place(*c)
    if bevel:
        b = min(bevel, .86*x,.86*y,.39*h)
        loop = [(-x+b,-y),(x-b,-y),(x,-y+b),(x,y-b),(x-b,y),(-x+b,y),(-x,y-b),(-x,-y+b)]
        poly(mat,loop,h,tf)
    else:
        poly(mat, [(-x,-y),(x,-y),(x,y),(-x,y)],h,tf)


def strut(mat, a, b, width, depth=None, tr=I, bevel=0):
    # Make the beam's long axis track the endpoints.
    a,b = Vector(a), Vector(b)
    w = b-a
    norm = w.normalized()
    side = norm.cross(Y if abs(norm.y)<.998 else X).normalized()
    down = norm.cross(side)
    axes = Matrix((side, down, norm)).transposed().to_4x4()
    box(mat,(0,0,0),(width,depth or width,w.length),tr @ Matrix.Translation((a+b)*.5) @ axes,bevel)


def lathe(mat, profile, tr=I, n=24, closed=False, smooth=True, phase=0, span=tau):
    """Ordered (radius, height) section from bottom to top, spun around Z."""
    m = len(profile)
    full = abs(span-tau)<1e-6
    pts, fs, uv, sm = [], [], [], set()
    for i in range(n if full else n+1):
        t = phase+span*i/n
        pts.extend((r*cos(t),r*sin(t),z) for r,z in profile)
    distances = [0]
    for (r,z),(r1,z1) in zip(profile,profile[1:]+profile[:1]):
        distances.append(distances[-1]+hypot(r1-r,z1-z))
    for i in range(n):
        k = i*m
        l = (i+1)*m%len(pts)
        for j in range(m if closed else m-1):
            h = (j+1)%m
            fs.append((k+j,l+j,l+h,k+h))
            if smooth and abs(profile[j][1]-profile[h][1])>1e-5:
                sm.add(len(fs)-1)
            r = .5*(profile[j][0]+profile[h][0])
            u,v = span*i*r/n, span*(i+1)*r/n
            uv.append([(u,distances[j]),(v,distances[j]),(v,distances[j+1]),(u,distances[j+1])])
    if not closed:
        fs.extend([tuple(reversed(range(0,len(pts),m))),tuple(range(m-1,len(pts),m))])
    elif not full:
        fs.extend([tuple(range(m)),tuple(reversed(range(n*m,(n+1)*m)))])
    solid(mat,pts,fs,tr,sm,uv)


def rod(mat, a, b, radius, n=12, tr=I, smooth=True, upper=None):
    a,b = Vector(a),Vector(b)
    d = b-a
    tf = tr @ Matrix.Translation(a) @ d.to_track_quat('Z','Y').to_matrix().to_4x4()
    lathe(mat,[(radius,0),(upper if upper is not None else radius,d.length)],tf,n,smooth=smooth)


def ring(mat, r, w, depth, tr, n=48, phase=0, span=tau, smooth=True):
    r0,r1 = r-w*.5,r+w*.5
    d = depth*.5
    lathe(mat,[(r1,-d),(r1,d),(r0,d),(r0,-d)],tr,n,True,smooth,phase,span)


def rib(mat, path, radius, tr=I, n=8, smooth=True):
    """Follow a curve in the local XZ plane with an octagonal or round section."""
    verts, fs,uvs = [],[],[]
    arc = [0]
    for i,(x,z) in enumerate(path):
        if i:
            arc.append(arc[-1]+hypot(x-path[i-1][0],z-path[i-1][1]))
        p,q = path[max(i-1,0)],path[min(i+1,len(path)-1)]
        v = Vector((q[0]-p[0],0,q[1]-p[1])).normalized()
        right = v.cross(Y)
        for j in range(n):
            t = j*tau/n
            verts.append(Vector((x,0,z))+radius*(cos(t)*Y+sin(t)*right))
    for i in range(len(path)-1):
        for j in range(n):
            k = i*n+j
            l = i*n+(j+1)%n
            fs.append((k,l,l+n,k+n))
            a,b = tau*j*radius/n,tau*(j+1)*radius/n
            uvs.append([(a,arc[i]),(b,arc[i]),(b,arc[i+1]),(a,arc[i+1])])
    fs.extend([tuple(reversed(range(n))),tuple(range(len(verts)-n,len(verts)))])
    solid(mat,verts,fs,tr,range(len(uvs)) if smooth else (),uvs)


# Each quadrant is a wet chamber behind a wall of dressings. Two channels
# pass under the planked routes. The dial and wheel are read from the centre.
S='Damp limestone'
D='Oxidised lead'
R='Pitted cast iron'
V='Copper patina'
W='Oak heartwood'
A='Deep green water'
B='Brass'
C='Mantle'
M='Tide mark'
Q='Dial enamel'
L='Aerated water'
CARD=[place(angle=i*pi/2) for i in range(4)]
CORNER=[p @ place(7.04,7.04,0,-pi/4) for p in CARD]
SIDES=(-1,1)


def water():
    # Octagonal reservoir sunk below the gangways. A handful of coherent
    # wave trains catch highlights from moving lamps at head height.
    lathe(S,[(13.792,0),(13.794,.148),(13.63,.209)],I,8,smooth=False,phase=pi/8)
    n=34
    pts,fs=[],[]
    for j in range(n):
        y=24.446*(j/(n-1)-.5)
        for i in range(n):
            x=24.446*(i/(n-1)-.5)
            z=.323+.048*sin(4.17*y+2*x)+.027*cos(4*x+y)+.015*sin(1.65*x*y)
            if abs(x)+abs(y)>16.83:
                z=.096
                r=abs(x)+abs(y)
                scale=(16.83+.1*(r-16.83))/r
                x*=scale
                y1=y*scale
            else:
                y1=y
            pts.append((x,y1,z))
            if i and j:
                k=i+n*j
                fs.append((k-n-1,k-n,k,k-1))
    solid(A,pts,fs,I,range(len(fs)))
    install('Undercroft | reservoir')
    box(D,(0,9.281,.302),(5.978,6.847,.354),I,.29)
    for s in SIDES:
        box(W,(2.514*s,7.832,.461),(.457,10.764,.388))
        box(R,(2.866*s,8.101,.547),(.156,10.362,.17))
    for i in range(22):
        y=2.89+i*.471
        box(W,(0,y,.619),(5.748+.084*hash2(i,6),.451,.214+.038*hash2(i,31)))
        for s in SIDES:
            if i%2:
                rod(B,(2.558*s,y,.714),(2.558*s,y,.761),.064,6,I,False)
    # Mitered square crossing with flush iron frame.
    for i in range(6):
        y=.24+.476*i
        k=.242+.477*i
        poly(W,[(-k+.203,y-.22),(k-.203,y-.22),(k+.24,y+.22),(-k-.24,y+.22)],.187,place(z=.638))
    box(R,(0,2.845,.658),(5.714,.113,.208))
    strut(R,(0,0,.711),(2.85,2.85,.711),.087,.101)
    install('Gangways | spiked planks',CARD)
    lathe(D,[(1.189,.132),(1.171,.72),(1.028,.769)],I,32)
    ring(B,.918,.092,.059,place(z=.777),32)
    for i in range(8):
        t=place(angle=tau*i/8)
        poly(V,[(-.081,.199),(0,.021),(.081,.199),(0,.809)],.054,t @ place(z=.766))
    install('Gangways | drain badge')


def channels():
    # Damp lower course, splayed cheeks, oak stops and a stone spill apron.
    box(S,(0,1.25,.674),(8.317,4.367,1.331),I,.376)
    box(M,(0,1.561,1.202),(8.444,4.142,.717),I,.383)
    box(S,(0,2.23,4.468),(7.911,2.476,7.864),I,.442)
    for s in SIDES:
        x=3.35*s
        box(S,(x,.383,4.891),(1.195,3.916,9.659),I,.227)
        box(M,(x,.483,1.136),(1.36,4.245,1.75),I,.261)
        box(S,(x,.432,.452),(1.478,4.371,.765),I,.247)
        box(S,(x,.359,2.087),(1.48,4.348,.365),I,.257)
        box(S,(x,.338,8.98),(1.46,4.303,.491),I,.283)
        box(M,(x,.411,9.377),(1.307,4.298,.313),I,.218)
        box(S,(x,.34,9.762),(1.578,4.452,.546),I,.312)
        box(D,(2.333*s,-.369,4.221),(.377,1.346,5.971),I,.073)
        box(D,(2.333*s,-.413,7.225),(.577,1.519,.384),I,.083)
        # Spill stone, dipping into open water.
        strut(S,(1.817*s,-.072,1.43),(1.801*s,-3.619,.379),.611,.422)
    for i in range(13):
        box(W,((i-6)*.361,.235,3.817),(.35,1.589,4.73))
    for z in (1.88,3.433,5.818):
        box(D,(0,-.562,z),(4.702,.193,.203))
    # Pierced masonry band runs over the gate.
    box(S,(0,.988,8.277),(7.157,3.554,2.677),I,.217)
    box(M,(0,.809,9.377),(7.422,3.729,.286),I,.264)
    box(S,(0,.897,9.784),(7.586,3.838,.52),I,.238)
    for i in range(9):
        x=(i-4)*.592
        box(S,(x,-.886,7.969),(.395,.64,1.383),I,.056)
        box(M,(x,-1.083,7.532),(.438,.424,.287),I,.043)
    install('Sluice | damp courses and throat',CORNER)


def wheel():
    t=place(0,-1.82,4.499) @ rotation(pi/2)
    # Stub spindle projects from the travelling gate to the access bridge.
    lathe(D,[(.846,-1.431),(.933,-1.304),(.739,-1.113),(.51,-1.08),(.471,.532)],t,24)
    lathe(R,[(.571,-.223),(.743,-.06),(.635,.306),(.478,.437)],t,24)
    lathe(B,[(.358,.372),(.339,.52),(.31,.638)],t,8,smooth=False)
    rod(D,(0,0,.625),(0,0,.712),.19,8,t,False)
    # Turned cast rim. A brass waterline is cut into the worn front edge.
    lathe(R,[(2.436,-.172),(2.531,-.074),(2.538,.127),(2.437,.241),
             (2.202,.237),(2.115,.124),(2.117,-.061),(2.196,-.177)],t,52,True)
    ring(B,2.386,.045,.039,t @ place(z=.237),52)
    ring(R,1.356,.19,.247,t,32)
    for i in range(8):
        p=t @ place(angle=tau*i/8)
        path=[(.457,.024),(.728,.078),(1.388,.275),(1.849,.271),(2.278,.168)]
        rib(R,path,.158,p @ rotation(-pi/2),8)
        rod(B,(.524,0,.105),(.524,0,.418),.075,6,p,False)
        rod(B,(2.241,.194,.137),(2.241,.194,.301),.086,6,p,False)
    t=t @ place(angle=-.586)
    lathe(D,[(.166,.174),(.162,.41),(.11,.587),(.115,.988),(.15,1.016)],
          t @ place(2.281,.14),12)
    lathe(W,[(.184,.519),(.214,.668),(.188,1.047),(.132,1.123)],t @ place(2.281,.14),12)
    install('Wheel | cast hand rim and rotating grip',CORNER)


def aqueduct():
    # Wide segmental openings preserve both entrance axes. A recessed
    # arch and individually cut stones give the bridge depth at eye level.
    tf=place(0,9.262,3.795) @ rotation(pi/2)
    for s in SIDES:
        box(S,(5.067*s,9.312,4.865),(1.69,3.013,9.706),I,.28)
        box(M,(4.937*s,9.337,.868),(2.218,3.463,1.692),I,.216)
        box(S,(4.958*s,9.328,1.798),(2.239,3.594,.291),I,.226)
        box(S,(5.025*s,9.313,3.662),(2.139,3.528,.356),I,.236)
        box(M,(5.129*s,9.329,3.416),(2.171,3.348,.186),I,.152)
        box(S,(5.247*s,9.334,8.749),(2.518,3.651,.446),I,.304)
    pts,faces=[],[]
    n=23
    for i in range(n+1):
        t=i*pi/n
        x,z=-4.373*cos(t),4.373*sin(t)
        pts.extend(((x,z,-1.364),(x,z,1.364),(x,5.494,1.364),(x,5.494,-1.364)))
        if i:
            for k in range(4):
                a,b=4*i+k,4*i+(k+1)%4
                faces.append((a-4,b-4,b,a))
    faces.extend([(3,2,1,0),(4*n,4*n+1,4*n+2,4*n+3)])
    solid(S,pts,faces,tf)
    for i in range(n):
        a,b=(i+.013)*pi/n,(i+.987)*pi/n
        r=5.121 if i!=n//2 else 5.411
        poly(M if i%5==0 else S,[(4.11*cos(a),4.11*sin(a)),(r*cos(a),r*sin(a)),
            (r*cos(b),r*sin(b)),(4.11*cos(b),4.11*sin(b))],3.197 if i!=n//2 else 3.363,tf)
    box(S,(0,9.241,9.388),(11.615,3.463,.496),I,.186)
    box(M,(0,9.255,9.788),(11.528,3.383,.389),I,.194)
    box(S,(0,9.238,10.165),(11.682,3.821,.397),I,.176)
    for y in (7.785,10.601):
        box(S,(0,y,10.805),(11.128,.559,.939))
        box(M,(0,y,11.249),(11.253,.63,.213))
        for i in range(11):
            box(S,((i-5)*.998,y,11.438),(.976,.808,.237),I,.053)
    box(A,(0,9.201,10.58),(11.476,2.853,.712))
    install('Aqueduct | voussoirs and channel',CARD)


def leadwork():
    # Hammered lead piping turns out of each header, with raised flanges
    # on the straight and a short vent over the inspection tee.
    t=place(0,9.195,12.213)
    rod(V,(-5.652,0,0),(5.652,0,0),.956,24,t)
    for x in (-5.361,5.361):
        rod(R,(x-.128,0,0),(x+.128,0,0),1.064,16,t)
    for x in (-3.654,3.654):
        box(S,(x,0,-1.095),(1.155,1.94,1.636),t,.119)
        box(M,(x,0,-.73),(1.33,2.16,.379),t,.133)
    for i in range(2):
        x=3.657 if i else -3.657
        tf=t @ place(x,0,0) @ rotation(pi/2,'Y')
        lathe(D,[(1.121,-.229),(1.19,-.181),(1.191,-.035),(1.185,.04),
                 (1.19,.191),(1.124,.236),(.926,.237),(.926,-.247)],tf,20,True)
        for j in range(10):
            p=tf @ place(angle=tau*j/10)
            rod(B,(1.063,0,-.334),(1.063,0,.332),.083,6,p,False)
    install('Lead main | riveted couplings',CARD)
    t=place(0,0,9.953)
    lathe(D,[(2.711,-.148),(2.763,.432),(2.531,.626),(2.282,1.749),
             (2.393,1.914),(2.411,2.447),(2.564,2.697),(2.515,3.231)],t,24)
    ring(R,2.514,.283,.397,t @ place(z=2.877),24)
    ring(B,2.416,.164,.194,t @ place(z=1.987),24)
    lathe(V,[(2.504,3.202),(2.701,3.298),(2.427,3.532),(1.619,3.956),
             (.848,4.403),(.734,4.716),(.342,4.854)],t,24)
    for i in range(14):
        p=t @ place(angle=i*tau/14)
        rod(B,(2.579,0,2.971),(2.699,0,2.971),.119,6,p,False)
    install('Lead main | hammered copper cisterns',CORNER)


def meters():
    t=place(0,-1.251,8.451) @ rotation(pi/2)
    rod(D,(0,0,-.674),(0,0,.398),1.166,24,t)
    lathe(B,[(1.288,.216),(1.266,.486),(1.177,.572),(1.069,.576),
             (1.029,.311),(.992,.205)],t,24,True)
    rod(Q,(0,0,.307),(0,0,.473),1.069,24,t)
    ring(R,.781,.128,.058,t @ place(z=.48),12,-.27,1.055)
    ring(V,.781,.128,.054,t @ place(z=.48),12,1.017,2.692)
    for i in range(17):
        f=t @ place(angle=-.476+4.076*i/16)
        box(D,(.874,0,.493),(.243 if i%4==0 else .127,.042,.066),f)
    rod(B,(0,0,.436),(0,0,.592),.177,10,t)
    install('Level | engraved gauge',CORNER)
    for i,p in enumerate(CORNER):
        f=t @ place(z=.518,angle=.84+.683*i)
        poly(D,[(-.197,-.073),(.918,0),(-.197,.073)],.063,f)
        install('Level | needle '+str(i+1),[p])


def lights():
    a=place(3.341,-2.152,3.273)
    strut(D,(0,0,0),(0,.734,.066),.171,.237,a)
    lathe(B,[(.118,-.308),(.335,-.143),(.313,.073),(.232,.124)],a,10)
    lathe(C,[(.22,.044),(.337,.309),(.298,.811),(.215,1.102)],a,10)
    lathe(R,[(.278,.967),(.413,1.106),(.206,1.361),(.047,1.492)],a,10)
    for i in range(5):
        t=a @ place(angle=i*tau/5)
        strut(B,(.259,0,.046),(.34,0,1.142),.056,.057,t)
    install('Lamps | warden lights',[q @ p for q in CORNER for p in (I,Matrix.Diagonal((-1,1,1,1)))])



def overflows():
    # A pair of gooseneck returns run down the outboard face of each wall.
    # Directional straps tie the lead to the stone. Planar caps project
    # just enough to catch oblique light on the reverse approach.
    for z,w in ((.597,1.194),(1.79,.261),(8.875,.416),(9.19,.228)):
        box(M if z<1 or z>9 else S,(0,3.46,z),(7.964,.824,w),I,.104)
    for s in SIDES:
        t=place(2.697*s,0,0,pi/2)
        path=[(3.058,1.144),(3.78,1.144),(4.155,1.237),(4.328,1.545),
              (4.331,8.204),(4.239,8.571),(3.912,8.793),(3.177,8.802)]
        rib(V,path,.487,t,11)
        for z in (2.119,5.546,7.976):
            rod(D,(4.333,0,z-.144),(4.333,0,z+.148),.563,14,t)
            box(R,(3.827,0,z),(1.05,.78,.173),t,.071)
            rod(B,(4.796,0,z),(4.941,0,z),.097,6,t,False)
    # A bolted inspection cap and four locking dogs on the back.
    t=place(0,3.519,5.416) @ rotation(-pi/2)
    lathe(D,[(1.781,-.359),(1.692,.273),(1.372,.411),(1.216,.422)],t,24)
    ring(R,1.608,.284,.197,t @ place(z=.327),24)
    ring(B,1.167,.091,.149,t @ place(z=.409),24)
    for i in range(8):
        p=t @ place(angle=tau*i/8)
        rod(B,(1.603,0,.329),(1.603,0,.509),.116,6,p,False)
        if i%2==1:
            box(V,(.747,0,.492),(1.353,.174,.171),p)
    rod(B,(0,0,.37),(0,0,.616),.389,8,t,False)
    install('Outer walls | return elbows and inspection caps',CORNER)
    t=place(0,0,14.493)
    lathe(D,[(.589,-.396),(.452,.128),(.453,.572),(.613,.676),(.61,.796)],t,18)
    for i in range(5):
        p=t @ place(angle=i*tau/5)
        rod(R,(.457,0,.78),(.457,0,1.136),.063,6,p)
    lathe(V,[(.807,1.049),(.814,1.14),(.123,1.434),(.056,1.613)],t,16)
    install('Header | relief vents',[CORNER[0],CORNER[2]])


def handrails():
    # Keep the crossings clear. Short runs of chain end on the last
    # timber inside the portal, before the communal bridge takes over.
    for i in range(4):
        t=place(2.699,3.081+i*2.412,.692)
        lathe(R,[(.139,-.127),(.128,.136),(.074,.192),(.072,1.046),
                 (.113,1.093),(.106,1.226)],t,8,smooth=False)
        rod(B,(0,0,1.184),(0,0,1.268),.098,8,t)
        if i==3: continue
        chain=[(j*.3015,1.127-.31*sin(j*pi/8)) for j in range(9)]
        rib(D,chain,.048,t @ place(angle=pi/2),6)
    install('Gangways | pendant chain',[p @ q for p in CARD for q in (I,Matrix.Diagonal((-1,1,1,1)))])


def overflow_sheet():
    # The green sheet runs down a solid wet stone apron. A few fine
    # streaks of foam trace the current and turn out at the foot.
    strut(M,(0,-.734,1.116),(0,-3.641,.131),3.311,.273)
    n,m=16,8
    pts,fs=[],[]
    for j in range(m):
        f=j/(m-1)
        for i in range(n):
            x=(i/(n-1)-.5)*(3.199+.384*f)
            y=-.711-3.195*f
            z=1.459-1.135*f+.084*sin(4*f)+.052*sin(15*x+.8*f)+.053*hash2(i,j)
            pts.append((x,y,z))
            if i and j:
                k=i+j*n
                fs.append((k-1,k,k-n,k-n-1))
    solid(A,pts,fs,I,range(len(fs)))
    for i in range(7):
        x=(i-3)*.435
        path=[]
        for j in range(7):
            f=j/6
            path.append((-.764-3.127*f,1.465-1.161*f+.092*sin(4*f)+.052*sin(15*x+.8*f)))
        rib(L if i in (1,5) else A,path,.039+.057*hash2(i,97),place(x,0,0,pi/2),5)
    install('Sluice | rolling sheet',CORNER)


def build():
    materials({'ashlar':('ashlar',.713,.026,384),'lead':('metal',.274,.812,256),
               'rust':('metal',.597,.471,256),'verdigris':('metal',.401,.505,256),
               'oak':('wood',.503,.03,288),'water':('water',.136,.216,256)},
              {S:('ashlar','B2AA88',4.713),D:('lead','676969',1.892),
               R:('rust','A14F24',2.157),V:('verdigris','3D8573',2.412),
               W:('oak','906445',2.39),A:('water','195954',3.428),
               B:('lead','CE9D56',1.487,.087,.312),C:('lead','FF9F35',1.171,3.571,.176),
               M:('ashlar','485737',4.719,.015,.63),Q:('lead','DFC99C',1.551,.138,.422),
               L:('water','6FB4AB',1.228,.145,.152)})
    water()
    channels()
    wheel()
    aqueduct()
    leadwork()
    meters()
    lights()
    overflows()
    handrails()
    overflow_sheet()


if __name__ == "__main__":
    build()
