"""Shattered Stained-Glass Chancel  /  ~loopfunder-team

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
            u,v = (ax+1)%3, (ax+2)%3
            if n[ax]<0:
                u,v = v,u
            explicit = [(coords[k][u],coords[k][v]) for k in f]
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


# The rose has two skins. Stone tracery carries a receding web of lead and
# stained glass. The gap at seven o'clock sheds its colours onto the altar.
L='Bath limestone'
B='Ashlar'
F='Weathered flagstone'
D='Blue slate'
G='Fire-gilt bronze'
K='Tarnished lead'
R='Ruby flashed glass'
A='Amber glass'
C='Cobalt glass'
H='Honey glass'
S='Sea glass'
N='Alabaster'
SIDES=(-1,1)
CROSS=[place(angle=q*pi*.5) for q in range(4)]


def lancet(r, spring, rise, count=12):
    # A true two-centred arch, tangent to both jambs at the springing.
    circle = (r*r+rise*rise)/(2*r)
    a = acos((circle-r)/circle)
    left = [(circle-r-circle*cos(i*a/count),spring+circle*sin(i*a/count)) for i in range(count+1)]
    return left + [(-x,z) for x,z in reversed(left[:-1])]


def cutarch(x,y,r,h,d,mat=L):
    t = place(x,y,0)
    rib(mat, lancet(r,h,d),.34,t,8,False)
    for k in SIDES:
        rib(D,lancet(r-.21,h,d-.10),.138,place(x,y+.23*k,0),6)
        rib(L,lancet(r-.30,h,d-.22),.07,place(x,y+.26*k,0),6)


def rose():
    face = place(0,-9.48,14.47) @ rotation(pi/2)
    for mat,r,w,d,n in [(B,3.79,.49,1.02,64),(L,3.525,.13,1.12,64),
                         (K,3.4,.12,.33,64),(G,3.58,.072,1.20,64),
                         (L,.9,.19,.54,36),(K,.74,.27,.25,32)]:
        ring(mat,r,w,d,face,n)
    # Cinquefoil centre and small gilt roundels.
    lathe(A,[(.65,-.062),(.65,.062)],face,32)
    for i in range(8):
        t=face @ place(angle=i*pi/4)
        ring(G,.216,.064,.152,t @ place(.45,0,0),16)
    install('Rose | cinquefoil')
    # Keep repeated tracery as linked data for editing and a smaller glTF.
    stations=[face @ place(angle=i*pi/6) for i in range(12)]
    full=[t for i,t in enumerate(stations) if i not in (6,7,8,9)]
    spoke=[t for i,t in enumerate(stations) if i not in (7,8)]
    rod(K,(.88,0,0),(3.45,0,0),.071,6)
    for k in SIDES:
        rod(L,(.83,0,k*.128),(2.77,0,k*.128),.071,6)
    install('Lead and stone | intact spokes',spoke)
    teardrop=place(angle=pi/12)
    ring(L,.656,.126,.34,teardrop @ place(2.748,0,0),22)
    strut(K,(3.119,-.16,0),(3.34,.19,0),.051,.16)
    strut(K,(3.119,.16,0),(3.34,-.19,0),.051,.16)
    ring(K,.54,.10,.111,teardrop @ place(2.748,0,0),20)
    install('Rose | limestone tracery',stations)
    lathe(H,[(.245,-.07),(.245,.07)],teardrop @ place(2.748,0,0),14)
    ring(G,.237,.051,.171,teardrop @ place(2.748,0,0),16)
    for q in range(6):
        u=teardrop @ place(2.748,0,0,q*pi/3)
        poly(K,[(.17,-.018),(.55,-.028),(.55,.028),(.17,.018)],.158,u)
    for k in SIDES:
        strut(K,(1.13,0,0),(1.72,.412*k,0),.036,.122,teardrop)
        strut(K,(1.72,.412*k,0),(2.14,0,0),.033,.115,teardrop)
        strut(G,(.89,0,0),(2.25,.145*k,0),.074,.137,teardrop)
        strut(K,(1.16,.25*k,0),(2.21,.54*k,0),.082,.12,teardrop)
    install('Rose | gilded eyes',full)
    for i,t in enumerate(stations):
        if i in (7,8):
            rod(K,(2.78,0,0),(3.45,0,0),.074,6,t)
        teardrop=t @ place(angle=pi/12)
        if i not in (6,7,8,9):
            lathe([C,R,C,S][i%4],[(.516,-.045),(.516,.045)],teardrop @ place(2.748,0,0),20)
            poly(C if i%3 else R,[(.91,0),(1.36,-.33),(2.03,-.49),(2.22,0),(2.03,.49),(1.36,.33)],.075,teardrop)
        elif i!=7:
            poly(R,[(.88,0),(1.39,-.27),(1.28,.08),(1.52,.21),(1.25,.28)],.106,teardrop)
            poly(C,[(2.30,-.31),(2.57,-.47),(2.66,-.24),(3.15,-.18),(3.26,0),(3.05,.17),(2.65,.1)],.11,teardrop)
        poly(S if i%2 else A,[(2.62,0),(3.12,-.2),(3.4,-.26),(3.4,.26),(3.12,.2)],.092,t)
    install('Rose | missing lower lights')


def crossing():
    # The moulded base & bollards of each of the four portals. Leave the
    # lower 5.6 m clear at the centre so a separate bridge can dock.
    for q in SIDES:
        x=q*4.67
        p=place(x,-9.48,0)
        lathe(B,[(1.12,.49),(1.12,1.19),(.9,1.43),(.88,4.88),(.99,5.12),(.99,5.57)],p,8,smooth=False,phase=pi/8)
        for h,r,m in [(1.39,1.04,L),(4.73,.98,D),(4.98,1.05,L),(5.42,1.10,L)]:
            lathe(m,[(r-.1,h-.14),(r,h-.025),(r,h+.11)],p,8,smooth=False)
        for k in range(4):
            a=k*pi/2
            rod(L,(.78*cos(a),.78*sin(a),1.5),(.78*cos(a),.78*sin(a),4.94),.205,10,p)
    cutarch(0,-9.48,4.67,5.2,5.88)
    # Voussoirs follow the stone band to the keystone.
    path=lancet(4.67,5.2,5.88,10)
    for j,((x,z),(xx,zz)) in enumerate(zip(path,path[1:])):
        t=place(x,-9.48,z) @ rotation(-atan2(zz-z,xx-x),'Y')
        w=hypot(zz-z,xx-x)
        box(B if j%3==1 else L,(.5*w,0,.17),(w*.965,.83,.566),t,.027)
    for x in (-1,1):
        # Inner choir screen, split at the entrance.
        t=place(x*4.685,-8.47)
        strut(G,(0,-.31,2.21),(0,.43,3.38),.11,.14,t)
        box(K,(0,.17,3.27),(.5,1.02,.18),t,.08)
        lathe(G,[(.17,3.29),(.37,3.5),(.37,3.62)],t @ place(0,.48),10)
        lathe(A,[(.285,3.55),(.245,4.10),(.12,4.25)],t @ place(0,.48),10)
        lathe(K,[(.38,4.06),(.14,4.36)],t @ place(0,.48),10)
        for z in (3.592,3.85,4.047):
            ring(G,.298-.07*(z-3.58),.038,.03,t @ place(0,.48,z),12)
        rod(G,(0,.48,4.32),(0,.48,4.5),.067,6,t)
        for j in range(6):
            a=pi*j/3
            rod(K,(.30*cos(a),.48+.3*sin(a),3.5),(.26*cos(a),.48+.26*sin(a),4.15),.033,5,t)
    install('Four choir gates',CROSS)

    for x in SIDES:
        # Full quadripartite fan with a heavy stone web and a gold fillet.
        radius=hypot(4.67,9.48)
        yaw=atan2(-9.48,x*4.67)
        t=place(angle=yaw)
        line=[(radius*cos(i*pi/32),5.31+12.93*sin(i*pi/32)) for i in range(17)]
        rib(B,line,.285,t,8,False)
        rib(L,line,.153,place(0,0,-.25) @ t,6)
        rib(G,line,.066,place(0,0,-.395) @ t,6)
    install('Crossing | eight high ribs',CROSS)
    lathe(L,[(.61,17.71),(.89,18.04),(.89,18.49),(.31,18.89)],I,12,smooth=False)
    lathe(G,[(.23,17.49),(.76,17.73),(.76,17.92)],I,12)
    rod(K,(0,0,13.59),(0,0,17.68),.095,10)
    lathe(G,[(.36,13.29),(1.05,13.68),(.19,14.4)],I,10,smooth=False)
    lathe(A,[(.51,12.36),(.83,13.66)],I,10,smooth=False)
    lathe(G,[(.12,11.88),(.7,12.46),(.71,12.57)],I,10,smooth=False)
    for z in (12.6,12.87,13.47):
        ring(K,.64+.177*(z-12.60),.058,.06,place(z=z),20)
    for i in range(10):
        rod(K,(.61,0,12.4),(.86,0,13.78),.045,6,place(angle=tau*i/10))
    install('Pendant | bronze, lead and amber')


def chancel():
    for s in SIDES:
        x=s*4.67
        t=place(x,-9.48)
        box(B,(0,0,11.91),(1.234,1.54,13.31),t,.17)
        for x1 in SIDES:
            rod(L,(0,.794*x1,5.3),(0,.794*x1,18.41),.182,10,t)
        for h in (8.13,11.07,14.43,17.95,18.39):
            box(L,(0,0,h),(1.55,2.02,.19),t,.09)
        lathe(L,[(.99,18.46),(.785,18.91),(.73,19.34),(.074,22.33)],t,8,smooth=False)
        # Narrow interlocking lancets strengthen the window screen.
        for k in SIDES:
            rod(L,(4.08*s,.25*k,11.375),(4.08*s,.25*k,16.6),.176,8,place(0,-9.48))
        strut(B,(x,-9.48,15.62),(0,-9.48,21.125),.63,1.02)
        strut(L,(x,-9.48,16.04),(0,-9.48,21.49),.19,1.35)
        strut(K,(x,-9.48,15.14),(0,-9.48,20.64),.12,.47)
        strut(L,(x,-9.48,11.33),(s*2.1,-9.48,11.2),.35,.44)
        # Split pier and the lighter flying buttress reaching out to the west.
        p=place(9.92*s,-9.48)
        box(B,(0,0,4.52),(2.04,2.27,8.05),p,.28)
        box(D,(0,0,1.21),(2.52,2.67,1.15),p,.29)
        box(L,(0,0,8.52),(2.4,2.60,.42),p,.15)
        lathe(L,[(1.37,8.60),(.87,9.50),(.82,10.1),(.08,13.6)],p,8,smooth=False,phase=pi/8)
        for y0 in (-9.86,-9.1):
            curve=[(s*(9.92-5.26*sin(pi*i/22)),8.14+5.75*i/11) for i in range(12)]
            rib(L,curve,.205,place(0,y0),7,False)
        strut(B,(9.92*s,-9.48,7.88),(4.67*s,-9.48,12.44),.58,.79)
        strut(L,(9.92*s,-9.48,8.31),(4.67*s,-9.48,12.87),.20,1.21)
        # Hood mould of side aisle. Trace the broken panel in stained glass.
        cx=7.289*s
        for i in (-1,1):
            rod(L,(cx+i*1.97,-9.48,.54),(cx+i*1.97,-9.48,5.3),.248,10)
        rib(L,lancet(1.97,5.2,2.44,7),.275,place(cx,-9.48),7)
        box(D,(cx,-9.48,1.55),(4.05,.86,1.92),I,.1)
        box(L,(cx,-9.48,2.51),(4.38,1.05,.25),I,.1)
        for i in range(5):
            u=cx+(i-2)*.776
            t=place(u,-9.48,2.595) @ rotation(pi/2)
            h=(1.11,.49,2.46,3.26,2.45)[i if s==1 else (i+2)%5]
            poly([C,S,R,H,C][i],[(-.38,0),(.38,0),(.38,h+.07),(.29,h-.49),(.07,h-.21),(-.17,h-.28),(-.26,h+.36),(-.38,h)],.10,t)
            for row in range(int((h-.13)/.57)):
                mid=row*.57+.31
                poly(R if i%2 else C,[(0,mid-.28),(.35,mid),(0,mid+.276),(-.35,mid)],.124,t)
                for a in SIDES:
                    for b in SIDES:
                        strut(K,(0,mid+.28*a,0),(.36*b,mid,0),.045,.149,t)
            if i in [0,3]:
                strut(K,(.38,h-.38,0),(-.25,h-.01,0),.045,.146,t)
            rod(K,(.378,0,0),(.378,h+.24,0),.059,6,t)
    lathe(L,[(.65,20.95),(.32,21.64),(.05,22.62)],place(0,-9.48),8,smooth=False)
    ring(G,.6,.111,.32,place(0,-9.48,19.46) @ rotation(pi/2),20)
    strut(G,(0,-9.48,18.31),(0,-9.48,21.04),.12,.18)
    install('Great west screen | split gable')
    rose()


def nave():
    # Lower transepts enclose the space yet give the glass a clear silhouette.
    for s in SIDES:
        for x in SIDES:
            if s<0 and x<0:
                continue
            # Retaining wall below the recessed lancets.
            p=place(x*9.45,s*7.13,0,pi/2)
            box(B,(0,0,1.04),(4.76,1.26,1.04),p,.16)
            box(L,(0,0,1.59),(4.74,1.53,.21),p,.072)
            for k in SIDES:
                rod(L,(k*1.98,0,1.55),(k*1.98,0,5.84),.38,10,p)
            rib(L,lancet(1.98,5.64,2.55,7),.345,p,8,False)
            for k in (-1,0,1):
                t=p @ place(k*1.16,0)
                rod(D,(0,0,1.614),(0,0,5.84+(.70 if k==0 else 0)),.145,8,t)
            for k in (-1,1):
                rib(B,lancet(.58,5.73,1,5),.133,p @ place(.58*k,0),6)
        x=s*9.57
        t=place(x,9.48)
        box(B,(0,0,3.87),(1.96,2.32,6.69),t,.25)
        box(L,(0,0,7.27),(2.33,2.51,.37),t,.12)
        box(D,(0,0,1.12),(2.32,2.55,.99),t,.12)
        lathe(B,[(1.18,7.36),(.97,8.1),(.082,10.3)],t,8,smooth=False)
        strut(B,(x,9.48,7.38),(s*4.67,9.48,9.72),.54,.95)
        box(B,(s*4.67,9.48,7.595),(1.28,1.56,4.68),I,.2)
        box(L,(s*4.67,9.48,9.97),(1.57,1.91,.32),I,.12)
        lathe(L,[(.808,10),(.68,10.31),(.12,12.42)],place(s*4.67,9.48),8,smooth=False)
        rib(L,lancet(2.45,4.1,3.07,7),.38,place(s*7.12,9.48),7,False)
        box(B,(s*7.12,9.48,1.39),(4.75,1.29,1.71),I,.13)
        box(L,(s*7.12,9.48,2.27),(4.75,1.62,.19),I,.13)
        rod(B,(s*5,9.48,2.3),(s*5,9.48,4.34),.365,10)
        # Flying lantern posts at the crossing.
        t=place(s*9.48,0,0,pi/2)
        for k in SIDES:
            lathe(L,[(.76,5.32),(.62,5.96),(.085,8.78)],t @ place(k*4.67),8,smooth=False)
        lathe(L,[(.54,11.0),(.385,11.75),(.08,13.25)],t,8,smooth=False)
    install('Transepts | open triforium')


def altar():
    t=place(5.75,-5.89,0,pi/4)
    for i in range(4):
        box(L,(0,0,.785+i*.22),(5.0-i*.58,3.42-i*.46,.248),t,.12)
    for k in SIDES:
        lathe(B,[(.382,1.48),(.36,1.76),(.23,1.85),(.23,2.27),(.355,2.42)],t @ place(k*.982),8,smooth=False)
    box(L,(0,0,2.51),(3.62,1.32,.22),t,.071)
    box(D,(0,0,2.64),(3.43,1.23,.08),t,.052)
    # A bronze diaper frieze on the tabletop with individual cabochons.
    for s in SIDES:
        for h in (2.419,2.593):
            box(G,(0,s*.665,h),(3.578,.044,.033),t,.009)
        for i in range(-8,9):
            x=.195*i
            u=t @ place(x,s*.666,2.506) @ rotation(pi/2)
            poly(G,[(0,-.078),(.094,0),(0,.078),(-.094,0)],.036,u)
            poly(C if i%2 else R,[(0,-.05),(.06,0),(0,.05),(-.06,0)],.057,u)
    for k in SIDES:
        for h in (1.76,1.88,2.23,2.29):
            lathe(G,[(.25,h-.029),(.31,h),(.31,h+.029)],t @ place(k*.982),10)
    for i in range(8):
        x=1.38-i*.385
        h=.105+hash2(i,1)*.42
        lathe(G,[(.14,2.66),(.142,2.71),(.104,2.735)],t @ place(x,0),12)
        for j in range(3):
            a=j*tau/3+.3*i
            xx=x+.069*cos(a)
            yy=.069*sin(a)
            rod(N,(xx,yy,2.664+h-h*(.18+.49*hash2(i,j))),(xx,yy,2.683+h),.017,5,t)
        rod(N,(x,0,2.66),(x,0,2.68+h),.081,8,t)
        rod(K,(x,0,2.667+h),(x,0,2.733+h),.009,6,t)
        lathe(A,[(.013,0),(.035,.046),(.022,.085),(.006,.151)],t @ place(x,0,2.705+h) @ rotation(-.12+.18*hash2(i,14),'Y'),8)
    install('Altar | eight candles')
    for i in range(40):
        # Fallen fragments of the northern buttress with broken pieces of
        # came and coloured glass settling into the gravel at their feet.
        a,b,c=hash2(i,9),hash2(i,3),hash2(i,4)
        t=place(-3.72-6.6*a,-3.73-4.8*b,0,c*tau)
        h=.12+.75*c*c
        w=.19+.48*c
        poly(B if i%3==0 else L,[(-w,-.24),(.64*w,-.32),(w,.12),(.56*w,.27),(-.91*w,.19)],h,t @ place(0,0,.649+h/2),
             [(-.81*w,-.19),(.49*w,-.312),(.83*w,.12),(.31*w,.28),(-.82*w,.16)])
    for i in range(45):
        t=place(-2.81-5.4*hash2(i,30),-2.92-4*hash2(i,15),.685+hash2(i,8)*.008,tau*hash2(i,22))
        poly([R,A,C,S][i%4],[(-.15,-.1),(.15,-.17),(.04,.19)],.042,t)
    install('Fall | scattered stone and glass')


def build():
    materials({'lime':('stone',.74,.012,320),'glass':('glass',.18,.02,192),'wall':('ashlar',.83,0,384),
               'slate':('paving',.68,.02,320),'bronze':('metal',.255,.81,192)},
              {L:('lime','ECD9B5',1.82),B:('wall','C6B592',3.53),F:('slate','BAA895',4.44),
               D:('lime','465261',2.7),G:('bronze','F3B959',2.18),K:('bronze','5C5B65',1.45),
               R:('glass','A00929',1.25,.56,.22),A:('glass','FF9333',1.56,1.23,.20),
               C:('glass','153B9F',1.51,.47,.19),S:('glass','007367',1.44,.49,.20),
               H:('glass','C16C14',1.69,.47,.22),N:('lime','F0DFB4',.87,.04,.54)})
    box(B,(0,0,.268),(24.9,24.9,.536),I,.92)
    box(F,(0,0,.59),(24.72,24.72,.158),I,.86)
    lathe(D,[(3.343,.635),(3.343,.693)],I,48)
    ring(G,3.107,.091,.021,place(z=.696),48)
    ring(L,2.926,.071,.028,place(z=.699),48)
    for i in range(12):
        tr=place(0,0,.697,i*pi/6)
        poly(L if i%3 else G,[(.26,0),(.95,-.225),(2.81,0),(.95,.225)],.021,tr)
    for s in SIDES:
        for t in (I,place(angle=pi/2)):
            box(D,(0,s*2.32,.666),(20.84,.4,.041),t)
            box(G,(0,s*2.32,.69),(20.81,.054,.015),t)
    install('Compass | worn crossing')
    crossing()
    chancel()
    nave()
    altar()


if __name__ == "__main__":
    build()
