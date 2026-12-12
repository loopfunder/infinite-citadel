"""The Citadel Heart Reliquary  /  ~loopfunder-team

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


# A reliquary as large as a cathedral crossing. All four passages share
# one ground plane. The high pointed arch on the long axis is the exit.
S='Blue limestone'
D='Basalt'
B='Gilded brass'
I2='Blackened iron'
P='Polished marble'
G='Garnet'
H='Garnet fire'
J='Garnet shadow'
F='Fireglass'
V='Indigo'
M='Pale gold'
Q='Dark crimson'
SIDES=(-1,1)
OCT=[place(angle=i*pi/4) for i in range(8)]
CARD=OCT[::2]
DIAG=OCT[1::2]


def pavement():
    lathe(S,[(14.32,0),(14.32,.241),(14.124,.379),(14.124,.677)],I,8,smooth=False,phase=pi/8)
    lathe(P,[(13.717,.621),(13.717,.723)],I,8,smooth=False,phase=pi/8)
    ring(B,12.893,.145,.073,place(z=.715),8,pi/8,smooth=False)
    lathe(D,[(5.191,.607),(5.082,.736)],I,56)
    for r,w in ((.98,.114),(2.162,.063),(4.558,.091),(4.891,.176)):
        ring(B,r,w,.042,place(z=.733),56)
    ring(V,3.746,.391,.054,place(z=.725),56)
    rod(G,(0,0,.699),(0,0,.767),.746,12,I,False)
    install('Sanctum | octagonal landing')
    # Two interlaced compass roses. The bright side of each point is a
    # separate piece of metal and catches the light as the visitor turns.
    for a,r,k in ((0,4.683,.846),(pi/8,3.275,.481)):
        t=place(z=.758,angle=a)
        poly(B,[(.856,-k*.412),(r,0),(1.356,0)],.041,t)
        poly(M,[(.856,k*.412),(1.356,0),(r,0)],.041,t)
    t=place(z=.731,angle=pi/8)
    poly(Q,[(3.631,0),(4.228,-.233),(4.646,0),(4.228,.233)],.058,t)
    for i in range(5):
        t=place(z=.742,angle=(i-2)*.066)
        box(B,(4.365,0,0),(.126,.048,.051),t)
    install('Sanctum | damascene compass',OCT)
    for s in SIDES:
        box(D,(1.913*s,8.598,.71),(.254,8.012,.066))
        box(B,(1.887*s,8.606,.732),(.044,8.008,.056))
        for i in range(7):
            t=place(1.896*s,5.647+i*1.006,.745,pi/4)
            box(B,(0,0,0),(.231,.231,.053),t)
    install('Sanctum | processional bands',CARD)


def piers():
    # Deep piers sit on the eight corners of the building, clear of the
    # diagonal plinths. A smaller shaft gathers the ribs on the inside.
    t=place(0,11.883,0,pi/8)
    lathe(S,[(1.544,.166),(1.538,1.153),(1.332,1.49),(1.184,2.649),
             (1.177,10.142),(1.42,10.513),(1.46,11.297),(1.541,11.83)],t,8,smooth=False,phase=pi/8)
    for z,r,d in ((1.292,1.497,.242),(2.488,1.349,.234),(9.694,1.348,.274),(11.005,1.567,.332)):
        rod(D,(0,0,z-d/2),(0,0,z+d/2),r,8,t,False)
    for i in (-1,0,1):
        u=place(0,11.883,0,.637*i) @ place(0,-1.058,0)
        lathe(P,[(.338,1.609),(.38,2.499),(.251,2.853),(.232,9.318),(.422,9.762),(.432,10.352)],u,10)
        for z in (2.622,9.505):
            rod(B,(0,0,z-.119),(0,0,z+.116),.381,10,u)
    lathe(V,[(1.452,11.334),(1.572,11.929),(1.467,12.164),(.916,13.196),(.451,13.597)],t,8,smooth=False,phase=pi/8)
    lathe(B,[(.579,13.423),(.457,13.817),(.138,14.077),(.055,15.114)],t,8,smooth=False,phase=pi/8)
    install('Vault | clustered piers',[p @ place(angle=pi/8) for p in OCT])


def portals():
    # The lower chord of each arch is open from threshold to threshold.
    t=place(0,10.973,0) @ rotation(pi/2)
    def rise(f,k):
        a=f*.5*pi
        return (3.368+.52*k)*cos(a),4.188+4.577*sin(a)+.994*f*f+k*.628*sin(a)
    for s in SIDES:
        q=t if s==1 else place(angle=pi) @ place(0,-10.973,0) @ rotation(pi/2)
        # Each half has a pair of stepped mouldings and jointed voussoirs.
        for i in range(11):
            a,b=(i+.012)/11,(i+.988)/11
            poly(P if i%3 else S,[rise(a,0),rise(a,1.694),rise(b,1.694),rise(b,0)],1.741,q)
        for k,dep,w,mat in ((.112,1.921,.155,B),(1.367,1.932,.189,D)):
            path=[rise(i/18,k) for i in range(19)]
            for y in (-dep/2,dep/2):
                rib(mat,path,w,q @ place(z=y) @ rotation(-pi/2),6)
        x=4.017*s
        box(S,(x,10.96,2.43),(1.506,1.68,3.725),I,.153)
        box(D,(x,10.969,1.096),(1.777,2.349,1.095),I,.197)
        box(P,(x,10.976,4.151),(1.976,2.489,.382),I,.153)
        for y in (10.078,11.881):
            rod(B,(3.486*s,y,1.348),(3.486*s,y,4.335),.152,10)
    poly(B,[(0,9.148),(.641,9.967),(0,11.582),(-.641,9.967)],2.236,t)
    box(D,(0,10.973,11.268),(9.066,1.814,1.166),I,.183)
    box(B,(0,10.974,11.61),(9.37,2.19,.122))
    install('Passages | jointed voussoirs',CARD)


def obelisks():
    # Four polished stone needles with gold astronomical indices.
    t=place(0,7.42,0)
    box(S,(0,0,1.064),(3.309,3.302,.947),t,.313)
    box(B,(0,0,1.586),(3.068,3.068,.193),t,.198)
    box(D,(0,0,1.952),(2.881,2.881,.667),t,.147)
    box(P,(0,0,2.351),(2.684,2.684,.211),t,.168)
    def square(w):
        return [(-w,-w),(w,-w),(w,w),(-w,w)]
    poly(D,square(1.103),7.632,t @ place(z=6.177),square(.524))
    poly(B,square(.53),1.836,t @ place(z=10.878),square(.021))
    box(B,(0,0,2.969),(2.251,2.251,.182),t,.071)
    box(B,(0,0,9.634),(1.199,1.199,.157),t,.037)
    for p in CARD:
        f=t @ p @ place(0,-1.146,2.314) @ rotation(-.0758)
        box(V,(0,0,4.039),(.631,.087,6.528),f)
        for x in (-.323,.323):
            box(B,(x,-.023,4.03),(.033,.056,6.373),f)
        g=f @ place(0,-.066,0) @ rotation(pi/2)
        poly(M,[(0,1.274),(.136,3.695),(0,6.822),(-.136,3.695)],.082,g)
        for u in (1.162,4.893):
            poly(B,[(0,u-.363),(.252,u),(0,u+.363),(-.252,u)],.134,g)
            poly(G,[(0,u-.253),(.146,u),(0,u+.253),(-.146,u)],.161,g)
    install('Obelisks | the four hours',DIAG)


def dome():
    # Octagonal drum and rising ribs. Open roof sections allow moonlight
    # to reach the floor and preserve a direct overhead view of the cage.
    ring(S,11.883,2.041,.651,place(z=11.693),8,pi/8,smooth=False)
    ring(B,11.343,1.342,.224,place(z=12.081),8,pi/8,smooth=False)
    ring(D,2.422,1.179,1.031,place(z=18.395),32)
    ring(B,2.402,1.442,.281,place(z=18.023),32)
    ring(B,2.389,1.404,.223,place(z=19.026),32)
    rod(I2,(0,0,17.696),(0,0,19.595),.423,16)
    lathe(B,[(.863,18.751),(.876,19.211),(.496,19.687),(.681,19.941),
             (.133,20.618),(.051,21.557)],I,12)
    install('Vault | pierced oculus')
    def arc(i):
        a=.5*pi*i/13
        return 2.316+9.295*cos(a),11.664+6.732*sin(a)
    path=[arc(i) for i in range(14)]
    rib(S,path,.497,I,8,False)
    rib(B,[(x-.248,z-.276) for x,z in path],.143,I,8)
    rib(V,[(x+.232,z+.296) for x,z in path],.275,I,8,False)
    # Rising copper-clad webs on each side of the gothic stone ribs.
    web=[(x+.117,z+.098) for x,z in path]
    for s in SIDES:
        pts,fs=[],[]
        for i,(x,z) in enumerate(web):
            w=x*(.088+.162*abs(i/6.5-1))
            pts.extend(((x,s*.056,z-.081),(x,w*s,z-.081),(x,w*s,z+.113),(x,s*.056,z+.113)))
            if i:
                for j in range(4):
                    k,l=i*4+j,i*4+(j+1)%4
                    fs.append((k-4,l-4,l,k))
        fs.extend([(0,1,2,3),(55,54,53,52)])
        solid(V,pts,fs if s<0 else [tuple(reversed(f)) for f in fs])
    strut(B,(0,0,18.842),(2.491,0,18.425),.173,.249)
    install('Vault | lapis ribs',[p @ place(angle=pi/8) for p in OCT])


def heart():
    # Facet the stone by hand. An asymmetric table and a narrow girdle
    # give it depth in both the door view and a full orbit of the cage.
    outline=[(0,5.344),(.549,5.777),(1.232,6.465),(1.664,7.157),(1.63,7.798),
             (1.333,8.277),(.867,8.496),(.427,8.428),(0,8.029)]
    outline+= [(-x,z) for x,z in reversed(outline[1:-1])]
    mid=[(x,0,z) for x,z in outline]
    def tri(mat,points,reverse):
        solid(mat,points,[(2,1,0) if reverse else (0,1,2)])
    for s in SIDES:
        inner=[(.627*x+.052,s*(.819+.126*cos(.866*i)),7.053+.629*(z-7.051)) for i,(x,z) in enumerate(outline)]
        for i,p in enumerate(mid):
            k=(i+1)%len(mid)
            a,b=inner[i],inner[k]
            f=(.112,s*1.155,7.128)
            tri([G,H,J,G,H][i%5],[p,mid[k],b],s>0)
            tri([H,J,G,G,J,H][i%6],[p,b,a],s>0)
            tri(H if (i+s)%4==0 else G,[a,b,f],s>0)
    # Claw setting with tiny supporting prongs under the cut gemstone.
    lathe(B,[(.154,5.133),(.241,5.406),(.398,5.643)],I,12)
    for s in SIDES:
        rib(B,[(0,5.248),(.396*s,5.538),(.832*s,5.916),(.829*s,6.151)],.062,I,8)
    install('Reliquary | faceted heart')


def cage():
    lathe(B,[(.064,4.603),(.321,4.972),(.689,5.121),(1.031,5.141),(1.753,5.227),
             (1.773,5.331),(.423,5.346)],I,28)
    ring(I2,1.624,.278,.257,place(z=5.211),32)
    ring(B,1.741,.209,.102,place(z=5.346),32)
    ring(B,2.295,.139,.226,place(0,-.876,7.563) @ rotation(pi/2),48)
    ring(I2,2.215,.067,.173,place(0,-.879,7.563) @ rotation(pi/2),48)
    ring(B,2.436,.054,.116,place(0,-.876,7.563) @ rotation(pi/2),48)
    t=place(0,-.876,7.563) @ rotation(pi/2)
    for i in range(32):
        f=t @ place(angle=i*tau/32)
        box(M,(2.391,0,0),(.405 if i%4==0 else .181,.066,.104),f)
    ring(I2,2.489,.367,.346,place(z=9.472),40)
    for z in (9.307,9.698):
        ring(B,2.482,.408,.108,place(z=z),40)
    lathe(I2,[(.318,10.864),(.871,11.286),(.865,11.569),(.487,11.926),(.458,12.426)],I,16)
    lathe(B,[(.716,11.557),(.751,11.733),(.463,11.964),(.573,12.143),
             (.446,12.466),(.17,12.991)],I,16)
    install('Reliquary | equatorial setting')
    path=[(1.172,5.204),(1.819,5.256),(2.333,5.67),(2.55,6.048),(2.627,6.648),
          (2.667,7.928),(2.576,8.734),(2.382,9.644),(2.126,10.061),
          (1.674,10.662),(.847,11.24),(.287,11.48)]
    rib(I2,path,.123,I,8)
    rib(B,[(x+.112,z) for x,z in path],.043,I,6)
    for y in (-.077,.077):
        rib(B,[(1.298,5.274),(1.932,5.072),(2.374,5.321),(2.476,5.547),
               (2.194,5.97),(1.911,5.761),(2.093,5.601)],.065,place(y=y),6)
    t=place(2.456,0,0) @ rotation(pi/2,'Y') @ rotation(pi/2)
    lathe(B,[(.103,9.443),(.148,9.874),(.236,10.116),(.081,10.415),(.048,10.811)],
          place(2.494,0),8,smooth=False)
    for z,r in ((5.75,2.381),(7.375,2.639),(9.463,2.473)):
        t=place(r,0,z) @ rotation(pi/2,'Y')
        lathe(B,[(.131,-.17),(.212,-.052),(.203,.146),(.139,.22)],t,10)
        lathe(G,[(.112,.149),(.137,.24),(.044,.364)],t,8,smooth=False)
    install('Reliquary | curled staves',[place(angle=i*tau/6) for i in range(6)])



def suspension():
    # The suspended jewel hangs just beyond the rose in the direction of
    # the axial exit. A high crossbar transfers the load to the rib vault.
    t=place(0,-2.768,0)
    z0,z1=11.308,17.956
    rod(I2,(0,0,z0),(0,0,z1),.097,10,t)
    for i in range(11):
        f=t @ place(0,0,z0+.617*i,pi/2*(i%2))
        ring(B if i%3==1 else I2,.339,.141,.139,f @ rotation(pi/2),16)
    ring(B,.36,.162,.179,t @ place(z=17.559),18)
    lathe(B,[(.154,17.304),(.322,17.568),(.586,17.791),(.591,18.161),
             (.371,18.283),(.241,18.741)],t,16)
    for s in SIDES:
        strut(B,(0,-2.78,18.081),(2.763*s,-.614,18.338),.192,.267)
        strut(I2,(0,-2.78,17.837),(2.763*s,-.614,18.181),.246,.276)
    for s in SIDES:
        for u in SIDES:
            a=(1.661*s,-2.768+.958*u,8.704)
            # Tie rods terminate in a diagonal cruciform hung under the dome.
            b=(3.884*s,-3.826 if u==-1 else 1.564,18.007 if u==-1 else 18.224)
            rod(I2,a,b,.061,8)
            rod(B,(b[0],b[1],b[2]-.159),(b[0],b[1],b[2]+.194),.169,10)
            strut(B,(0,-2.768,17.899),b,.141,.144)
    install('Suspension | overhead yoke and stays')


def procession():
    # Low votives bring the light down to the visitor. A pierced metal
    # canopy surrounds a cut fireglass flame.
    t=place(2.961,6.957,0)
    lathe(D,[(.557,.571),(.561,.977),(.408,1.056),(.25,1.351),
             (.192,1.881),(.432,2.123),(.458,2.224)],t,10,smooth=False)
    lathe(B,[(.394,1.041),(.335,1.187),(.236,1.231)],t,10)
    lathe(B,[(.303,2.003),(.634,2.266),(.641,2.351),(.407,2.441)],t,12)
    lathe(F,[(.299,2.395),(.354,2.661),(.31,2.952),(.077,3.39)],t,8,smooth=False)
    for i in range(5):
        p=t @ place(angle=tau*i/5)
        rib(B,[(.466,2.327),(.555,2.743),(.326,3.22),(.119,3.424)],.044,p,5)
    lathe(B,[(.198,3.292),(.169,3.439),(.021,3.719)],t,8,smooth=False)
    install('Procession | votives',[p @ q for p in CARD for q in (I,Matrix.Diagonal((-1,1,1,1)))])
    # Hang openwork leaves on the outer side of the raised exit.
    for s in SIDES:
        p=place(3.409*s,-10.847,0,-s*.263)
        x=.37*s
        box(I2,(x,-1.189,3.873),(.368,2.514,6.33),p,.089)
        for z in (1.122,2.022,4.648,6.962):
            box(B,(x,-1.214,z),(.539,2.543,.184),p,.046)
        for y in (-2.35,-1.209,-.1):
            box(B,(x,y,4.063),(.456,.086,5.964),p)
        for i in range(2):
            y=-1.812+i*1.125
            f=p @ place(x,y,3.345,pi/2) @ rotation(pi/2)
            poly(V,[(0,-1.251),(.392,0),(0,1.243),(-.392,0)],.471,f)
            poly(B,[(0,-.925),(.256,0),(0,.922),(-.256,0)],.493,f)
            poly(G,[(0,-.637),(.12,0),(0,.637),(-.12,0)],.518,f)
        # A wheel of golden pins punctuates the open end of each door.
        for i in range(8):
            f=p @ place(x,-1.221,5.833,pi/2) @ rotation(pi/2) @ place(angle=tau*i/8)
            poly(B,[(.118,-.158),(1.011,0),(.118,.158)],.498,f)
        rod(F,(x-.293,-1.221,5.833),(x+.292,-1.221,5.833),.291,10,p)
    install('Grand exit | open leaves')


def finials():
    # A crown of alternating points accents the sky beyond the outer drum.
    t=place(0,0,19.084)
    lathe(B,[(.149,-.233),(.207,.095),(.253,.276),(.121,.441),(.045,.869)],t,8,smooth=False)
    install('Vault | crown points',[place(angle=tau*i/16) @ place(2.545,0) for i in range(16)])
    t=place(0,12.112,0) @ rotation(pi/2)
    # Fine relief badge and flanking plaques on each oblique exterior.
    rod(D,(0,2.732,-.595),(0,2.732,.421),1.667,24,t)
    t=t @ place(0,2.732,-.611)
    ring(B,1.504,.13,.259,t,24)
    for i in range(8):
        f=t @ place(angle=tau*i/8)
        poly(B,[(.182,0),(.731,-.203),(1.361,0),(.727,.211)],.22,f)
    rod(G,(0,0,-.225),(0,0,.297),.452,8,t,False)
    install('Ambulatory | compass reliefs',DIAG)


def sanctuary():
    # Long stylised foil lights at each corner and a large beacon in
    # the exit portal. Visible in relief against the dim crown of the vault.
    t=place(0,11.103,0)
    for s in SIDES:
        x=2.692*s
        box(S,(x,0,5.819),(1.58,1.592,10.759),t,.183)
        box(S,(x,0,1.231),(2.041,1.868,1.576),t,.195)
        box(B,(x,0,2.137),(1.886,1.83,.264),t,.128)
        box(D,(x,-.719,6.415),(.819,.409,7.046),t,.069)
        box(F,(x,-.931,6.356),(.224,.092,6.557),t)
    box(S,(0,0,2.683),(5.461,1.286,4.354),t,.203)
    box(B,(0,0,4.979),(5.938,1.617,.268),t)
    # Deep glass lancets face the interior and the approach from outside.
    for i in range(3):
        x=(i-1)*1.133
        h=10.277-abs(x)*.856
        f=t @ place(x,0,0) @ rotation(pi/2)
        def shape(w,z):
            return [(-w,4.65),(w,4.65),(w,z-.877),(0,z),(-w,z-.877)]
        poly(B,shape(.534,h),.538,f)
        poly(V,shape(.431,h-.162),.592,f)
        poly(Q,shape(.319,h-.315),.639,f)
        poly(F,[(0,5.199),(.103,6.715),(0,h-.595),(-.103,6.715)],.709,f)
    install('Ambulatory | paired lancets',DIAG)
    t=place(0,-11.546,10.876) @ rotation(pi/2)
    rod(D,(0,0,-1.771),(0,0,1.147),1.861,24,t)
    ring(B,1.734,.243,3.059,t @ place(z=-.311),24)
    for s in SIDES:
        f=t @ place(z=1.224 if s>0 else -1.883)
        for i in range(12):
            a=f @ place(angle=tau*i/12)
            poly(M,[(.322,-.171),(1.77,0),(.322,.171)],.209,a)
        rod(F,(0,0,-.243),(0,0,.262),.644,12,f)
    install('Grand exit | radiant seal')


def build():
    materials({'stone':('ashlar',.748,.03,384),'basalt':('stone',.352,.176,288),
               'gold':('titanium',.26,.704,224),'iron':('metal',.314,.757,192),
               'marble':('paving',.292,.107,384),'gem':('glass',.149,.217,256)},
              {S:('stone','647888',4.312),D:('basalt','29333D',2.442),B:('gold','E5AE59',1.61),
               I2:('iron','374150',1.742),P:('marble','D5CFBE',4.396),G:('gem','E91428',2.019,.968),
               H:('gem','FF6137',2.019,1.632,.153),J:('gem','A30D33',1.923,.405,.171),
               F:('gem','FFB145',1.642,2.836,.177),V:('basalt','204376',2.238,.054,.378),
               M:('gold','FFE1A3',1.849,.116,.302),Q:('gem','721531',3.044,.259,.437)})
    pavement()
    piers()
    portals()
    obelisks()
    dome()
    before=list(bpy.context.scene.objects)
    heart()
    cage()
    cradle=place(0,-2.768,4.521) @ Matrix.Diagonal((.836,.836,.836,1)) @ place(z=-4.57)
    for obj in bpy.context.scene.objects:
        if obj not in before:
            obj.matrix_world=cradle @ obj.matrix_world
    suspension()
    sanctuary()
    procession()
    finials()


if __name__ == "__main__":
    build()
