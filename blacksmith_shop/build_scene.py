"""
Кузнечная лавка (стилизация под toon/anime, средневековая Германия, фахверк).

Сцена целиком строится этим скриптом, ничего руками не правится:
    blender -b -P build_scene.py                 # собрать и сохранить .blend
    blender -b -P build_scene.py -- --render     # + отрендерить все камеры в renders/
    blender -b -P build_scene.py -- --render --fast   # быстрый превью-рендер

Система координат: X — восток, Y — север, Z — вверх, 1 юнит = 1 метр.
Река течёт с севера на юг (в сторону -Y), поэтому нижние лопасти колеса
уходят на юг, а колесо крутится вокруг оси X в отрицательную сторону.
"""
import bpy, bmesh, math, sys, os, json, random
from mathutils import Vector, Matrix

HERE = os.path.dirname(os.path.abspath(__file__))
ARGV = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
DO_RENDER = '--render' in ARGV
FAST = '--fast' in ARGV
RND = random.Random(7)
TAU = math.tau

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.fps = 24
scene.frame_start, scene.frame_end = 1, 480

# ---------------------------------------------------------------- collections
def coll(name, parent=None):
    c = bpy.data.collections.new(name)
    (parent or scene.collection).children.link(c)
    return c

C_TER = coll('Terrain')
C_RIV = coll('River')
C_STR = coll('Street_Lanes')
C_SHOP = coll('Shop_Laden')
C_WS = coll('Workshop_Schmiede')
C_TOW = coll('Tower_Living')
C_SHOP_UP = coll('Shop_UpperFloor_Living')
C_MECH = coll('Mechanism_Waterwheel')
C_YARD = coll('Yard_Hof')
C_ROOF = coll('Roofs_Ceilings')
C_PH = coll('Placeholders')
C_NAV = coll('Navigation')
C_NAV_R = coll('NAV_Routes', C_NAV)
C_NAV_Z = coll('NAV_Zones', C_NAV)
C_NAV_W = coll('NAV_Waypoints', C_NAV)
C_NAV_L = coll('NAV_Labels', C_NAV)
C_CHR = coll('Characters_Placeholders')
C_LC = coll('Lights_Cameras')
C_TMP = coll('_tmp')

# ---------------------------------------------------------------- materials
def lin(c):
    """Цвета в скрипте заданы как sRGB (как в пипетке), Blender ждёт линейные."""
    return tuple(max(0.0, x) ** 2.2 for x in c)


def _nt(m):
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    return nt, nt.nodes, nt.links


def toon(name, col, col2=None, pattern=None, scale=1.0, rot=(0, 0, 0), emit=0.0,
         shadow=(0.74, 0.68, 0.86), lit=(1.0, 0.98, 0.94), alpha=None, pat=None):
    """Toon-материал: Diffuse -> Shader to RGB -> ступенчатая рампа (тень с фиолетовым
    оттенком, как в genshin) -> * базовый цвет -> Emission. Работает в EEVEE."""
    m = bpy.data.materials.new(name)
    col, shadow, lit = lin(col), lin(shadow), lin(lit)
    col2 = lin(col2) if col2 else None
    nt, N, L = _nt(m)
    out = N.new('ShaderNodeOutputMaterial'); out.location = (1100, 0)
    diff = N.new('ShaderNodeBsdfDiffuse'); diff.location = (-500, 300)
    s2r = N.new('ShaderNodeShaderToRGB'); s2r.location = (-300, 300)
    L.new(diff.outputs[0], s2r.inputs[0])
    ramp = N.new('ShaderNodeValToRGB'); ramp.location = (-100, 300)
    cr = ramp.color_ramp
    cr.interpolation = 'LINEAR'
    cr.elements[0].position = 0.22; cr.elements[0].color = (*shadow, 1)
    cr.elements[1].position = 0.27; cr.elements[1].color = (*lit, 1)
    L.new(s2r.outputs[0], ramp.inputs[0])

    base = None
    if pattern:
        pat = pat or {}
        tc = N.new('ShaderNodeTexCoord'); tc.location = (-900, -100)
        mp = N.new('ShaderNodeMapping'); mp.location = (-700, -100)
        sc = scale if isinstance(scale, (tuple, list)) else (scale, scale, scale)
        mp.inputs['Scale'].default_value = sc
        mp.inputs['Rotation'].default_value = [math.radians(a) for a in rot]
        L.new(tc.outputs['Object'], mp.inputs['Vector'])
        if pattern == 'brick':
            tex = N.new('ShaderNodeTexBrick')
            tex.inputs['Color1'].default_value = (*col, 1)
            tex.inputs['Color2'].default_value = (*col2, 1)
            mort = lin(pat['mortar_col']) if 'mortar_col' in pat else [c * 0.5 for c in col]
            tex.inputs['Mortar'].default_value = (*mort, 1)
            tex.inputs['Scale'].default_value = 1.0
            tex.inputs['Mortar Size'].default_value = pat.get('mortar', 0.02)
            tex.inputs['Brick Width'].default_value = pat.get('bw', 0.5)
            tex.inputs['Row Height'].default_value = pat.get('rh', 0.25)
            tex.inputs['Bias'].default_value = 0.0
            L.new(mp.outputs[0], tex.inputs['Vector'])
            base = tex.outputs['Color']
        else:
            if pattern == 'wave':
                tex = N.new('ShaderNodeTexWave')
                tex.bands_direction = pat.get('dir', 'X')
                tex.inputs['Scale'].default_value = pat.get('s', 3.0)
                tex.inputs['Distortion'].default_value = pat.get('dist', 2.0)
                tex.inputs['Detail'].default_value = 1.0
            else:
                tex = N.new('ShaderNodeTexNoise')
                tex.inputs['Scale'].default_value = pat.get('s', 2.0)
                tex.inputs['Detail'].default_value = 1.0
            L.new(mp.outputs[0], tex.inputs['Vector'])
            mr = N.new('ShaderNodeMapRange')
            mr.inputs['From Min'].default_value = pat.get('lo', 0.35)
            mr.inputs['From Max'].default_value = pat.get('hi', 0.65)
            L.new(tex.outputs['Fac'], mr.inputs['Value'])
            mix = N.new('ShaderNodeMixRGB')
            mix.inputs['Color1'].default_value = (*col, 1)
            mix.inputs['Color2'].default_value = (*col2, 1)
            L.new(mr.outputs[0], mix.inputs['Fac'])
            base = mix.outputs['Color']

    mul = N.new('ShaderNodeMixRGB'); mul.location = (200, 200)
    mul.blend_type = 'MULTIPLY'; mul.inputs['Fac'].default_value = 1.0
    if base is not None:
        L.new(base, mul.inputs['Color1'])
    else:
        mul.inputs['Color1'].default_value = (*col, 1)
    L.new(ramp.outputs[0], mul.inputs['Color2'])
    em = N.new('ShaderNodeEmission'); em.location = (500, 200)
    em.inputs['Strength'].default_value = 1.0 + emit
    L.new(mul.outputs[0], em.inputs['Color'])
    if alpha is not None:
        tr = N.new('ShaderNodeBsdfTransparent')
        ms = N.new('ShaderNodeMixShader'); ms.location = (800, 100)
        ms.inputs[0].default_value = alpha
        L.new(tr.outputs[0], ms.inputs[1]); L.new(em.outputs[0], ms.inputs[2])
        L.new(ms.outputs[0], out.inputs['Surface'])
        try:
            m.surface_render_method = 'BLENDED'
        except Exception:
            m.blend_method = 'BLEND'
    else:
        L.new(em.outputs[0], out.inputs['Surface'])
    m.diffuse_color = (*col, 1)
    return m


def flat(name, col, strength=1.0, alpha=None):
    """Чистая эмиссия (огонь, фонари, навигационные линии)."""
    m = bpy.data.materials.new(name)
    col = lin(col)
    nt, N, L = _nt(m)
    out = N.new('ShaderNodeOutputMaterial')
    em = N.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = (*col, 1)
    em.inputs['Strength'].default_value = strength
    if alpha is not None:
        tr = N.new('ShaderNodeBsdfTransparent')
        ms = N.new('ShaderNodeMixShader')
        ms.inputs[0].default_value = alpha
        L.new(tr.outputs[0], ms.inputs[1]); L.new(em.outputs[0], ms.inputs[2])
        L.new(ms.outputs[0], out.inputs['Surface'])
        try:
            m.surface_render_method = 'BLENDED'
        except Exception:
            m.blend_method = 'BLEND'
    else:
        L.new(em.outputs[0], out.inputs['Surface'])
    m.diffuse_color = (*col, 1)
    return m


WALLROT = (-90, 0, 0)   # для вертикальных стен: кирпичный узор в плоскости XZ
M_PLASTER = toon('Plaster', (0.96, 0.89, 0.74), (0.92, 0.84, 0.68), 'noise', 1.0, pat={'s': 1.5})
M_TIMBER = toon('Timber', (0.36, 0.22, 0.13), (0.33, 0.20, 0.12), 'wave', 1.0, pat={'dir': 'X', 's': 3, 'dist': 1, 'lo': 0.1, 'hi': 0.9})
M_STONE = toon('StoneWall', (0.74, 0.68, 0.58), (0.66, 0.60, 0.52), 'brick', 1.0, WALLROT,
               pat={'bw': 0.62, 'rh': 0.30, 'mortar': 0.018})
M_STONE_D = toon('StoneDark', (0.56, 0.53, 0.50), (0.50, 0.47, 0.45), 'brick', 1.0, WALLROT,
                 pat={'bw': 0.5, 'rh': 0.32})
M_FLAG = toon('Flagstone', (0.58, 0.55, 0.52), (0.52, 0.50, 0.48), 'brick', 1.0, pat={'bw': 0.7, 'rh': 0.5})
M_BRICK = toon('Brick', (0.74, 0.38, 0.25), (0.64, 0.31, 0.21), 'brick', 1.0, WALLROT,
               pat={'bw': 0.25, 'rh': 0.085, 'mortar': 0.012, 'mortar_col': (0.75, 0.68, 0.6)})
M_THATCH = toon('Thatch', (0.82, 0.72, 0.40), (0.74, 0.64, 0.33), 'wave', 1.0,
                pat={'dir': 'Y', 's': 9, 'dist': 6, 'lo': 0.2, 'hi': 0.8})
M_TILE = toon('RoofTile', (0.84, 0.40, 0.23), (0.62, 0.26, 0.16), 'wave', 1.0,
              pat={'dir': 'X', 's': 2.6, 'dist': 0.3, 'lo': 0.15, 'hi': 0.85})
M_WOOD = toon('Wood', (0.64, 0.44, 0.27), (0.59, 0.40, 0.24), 'wave', 1.0, pat={'dir': 'X', 's': 3, 'dist': 1, 'lo': 0.1, 'hi': 0.9})
M_WOOD_D = toon('WoodDark', (0.42, 0.28, 0.17), (0.39, 0.26, 0.16), 'wave', 1.0, pat={'dir': 'X', 's': 3, 'dist': 1, 'lo': 0.1, 'hi': 0.9})
M_PLANK = toon('FloorPlanks', (0.72, 0.52, 0.32), (0.64, 0.45, 0.27), 'brick', 1.0,
               pat={'bw': 1.6, 'rh': 0.2, 'mortar': 0.01, 'mortar_col': (0.4, 0.27, 0.16)})
M_IRON = toon('Iron', (0.30, 0.32, 0.36))
M_STEEL = toon('Steel', (0.76, 0.80, 0.84), lit=(1.05, 1.05, 1.08))
M_BRASS = toon('Brass', (0.88, 0.70, 0.32))
M_GLASS = toon('Glass', (0.62, 0.82, 0.86), alpha=0.55)
M_GLASS_DARK = toon('WindowPane', (0.32, 0.42, 0.50))
M_YELLOW = toon('ClothYellow', (0.96, 0.78, 0.26))
M_RED = toon('ClothRed', (0.78, 0.22, 0.20))
M_LEATHER = toon('Leather', (0.45, 0.25, 0.14))
M_GRASS = toon('Grass', (0.50, 0.68, 0.27), (0.42, 0.60, 0.23), 'noise', 0.25, pat={'s': 1.0})
M_DIRT = toon('Dirt', (0.70, 0.58, 0.42), (0.64, 0.52, 0.37), 'noise', 0.5)
M_GRAVEL = toon('Gravel', (0.78, 0.73, 0.62), (0.72, 0.67, 0.57), 'noise', 2.0, pat={'s': 3})
M_COBBLE = toon('Cobble', (0.68, 0.66, 0.62), (0.60, 0.58, 0.55), 'brick', 1.0,
                pat={'bw': 0.35, 'rh': 0.26, 'mortar': 0.03, 'mortar_col': (0.45, 0.47, 0.4)})
M_COAL = toon('Coal', (0.13, 0.12, 0.13))
M_ORE = toon('IronOre', (0.52, 0.30, 0.22))
M_GRIND = toon('Grindstone', (0.62, 0.62, 0.55))
M_LEAF = toon('Leaves', (0.36, 0.58, 0.22))
M_FLOWER_R = toon('FlowerRed', (0.92, 0.32, 0.36))
M_FLOWER_Y = toon('FlowerYellow', (0.98, 0.86, 0.3))
M_SACK = toon('Sack', (0.80, 0.70, 0.52))
M_PH = toon('PLACEHOLDER', (0.64, 0.66, 0.70), lit=(1, 1, 1), shadow=(0.7, 0.7, 0.75))
M_EMBER = flat('Embers', (1.0, 0.42, 0.08), 6.0)
M_GLOW = flat('LanternGlow', (1.0, 0.82, 0.45), 4.0)
M_SMOKE = toon('Smoke', (0.85, 0.85, 0.88), alpha=0.45)
M_OUT = flat('Outline', (0.13, 0.08, 0.07), 1.0)
M_OUT.use_backface_culling = True

# вода: бирюзовая, с полосами пены, анимированными по течению (-Y)
def water_mat():
    m = bpy.data.materials.new('Water')
    nt, N, L = _nt(m)
    out = N.new('ShaderNodeOutputMaterial')
    tc = N.new('ShaderNodeTexCoord')
    mp = N.new('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (1.4, 0.35, 1.0)
    L.new(tc.outputs['Object'], mp.inputs['Vector'])
    nz = N.new('ShaderNodeTexNoise')
    nz.inputs['Scale'].default_value = 2.5
    nz.inputs['Detail'].default_value = 2.0
    L.new(mp.outputs[0], nz.inputs['Vector'])
    rp = N.new('ShaderNodeValToRGB')
    rp.color_ramp.interpolation = 'CONSTANT'
    rp.color_ramp.elements[0].color = (*lin((0.22, 0.52, 0.62)), 1)
    rp.color_ramp.elements[1].position = 0.64
    rp.color_ramp.elements[1].color = (*lin((0.80, 0.94, 0.97)), 1)
    e = rp.color_ramp.elements.new(0.48); e.color = (*lin((0.30, 0.64, 0.72)), 1)
    L.new(nz.outputs['Fac'], rp.inputs[0])
    em = N.new('ShaderNodeEmission')
    L.new(rp.outputs[0], em.inputs['Color'])
    L.new(em.outputs[0], out.inputs['Surface'])
    # течение: сдвиг шума вдоль +Y в пространстве текстуры = визуально вода бежит на юг
    loc = mp.inputs['Location']
    loc.default_value = (0, 0, 0); loc.keyframe_insert('default_value', frame=1)
    loc.default_value = (0, 6.0, 0); loc.keyframe_insert('default_value', frame=481)
    for fc in nt.animation_data.action.fcurves:
        for k in fc.keyframe_points:
            k.interpolation = 'LINEAR'
        fc.modifiers.new('CYCLES')
    m.diffuse_color = (0.22, 0.52, 0.62, 1)
    return m

M_WATER = water_mat()

NAV_COL = {
    'customer': (0.15, 0.50, 1.00),
    'smith': (1.00, 0.22, 0.18),
    'supplier': (1.00, 0.62, 0.08),
    'passer': (0.80, 0.80, 0.84),
    'family': (0.70, 0.35, 0.95),
}
M_NAV = {k: flat('NAV_' + k, v, 1.0) for k, v in NAV_COL.items()}
M_ZONE = {
    'public': flat('ZONE_public', (0.25, 0.55, 1.0), 1.0, alpha=0.28),
    'staff': flat('ZONE_staff', (1.0, 0.35, 0.3), 1.0, alpha=0.28),
    'service': flat('ZONE_service', (1.0, 0.7, 0.2), 1.0, alpha=0.28),
}
M_LABEL = flat('NAV_Label', (0.08, 0.06, 0.06), 1.0)

# ---------------------------------------------------------------- geometry helpers
def new_obj(name, data, c):
    o = bpy.data.objects.new(name, data)
    c.objects.link(o)
    return o


def _mesh(bm, name, mat):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for mm in (mat if isinstance(mat, (list, tuple)) else [mat]):
        if mm:
            me.materials.append(mm)
    return me


def _bevel(o, w, seg=2):
    b = o.modifiers.new('Bevel', 'BEVEL')
    b.width = w; b.segments = seg; b.limit_method = 'ANGLE'


def box(name, c, mn, mx, mat, bevel=0.0, outline=0.02, M=None):
    mn, mx = Vector(mn), Vector(mx)
    ctr, s = (mn + mx) / 2, mx - mn
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * s.x, v.co.y * s.y, v.co.z * s.z))
    o = new_obj(name, _mesh(bm, name, mat), c)
    if M is not None:
        o.matrix_world = M @ Matrix.Translation(ctr)
    else:
        o.location = ctr
    if bevel:
        _bevel(o, bevel)
    o['outline'] = outline
    return o


AXR = {'Z': Matrix.Identity(4), 'X': Matrix.Rotation(math.pi / 2, 4, 'Y'),
       'Y': Matrix.Rotation(-math.pi / 2, 4, 'X')}


def cyl(name, c, loc, r, depth, mat, axis='Z', seg=24, r2=None, outline=0.015, M=None, smooth=True):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=seg, radius1=r,
                          radius2=(r if r2 is None else r2), depth=depth)
    bm.normal_update()
    for f in bm.faces:
        f.smooth = smooth and abs(f.normal.z) < 0.5
    bmesh.ops.transform(bm, matrix=AXR[axis], verts=bm.verts)
    o = new_obj(name, _mesh(bm, name, mat), c)
    T = Matrix.Translation(Vector(loc))
    o.matrix_world = (M @ T) if M is not None else T
    o['outline'] = outline
    return o


def sphere(name, c, loc, r, mat, scale=(1, 1, 1), sub=2, outline=0.0):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=sub, radius=r)
    for f in bm.faces:
        f.smooth = True
    for v in bm.verts:
        v.co = Vector((v.co.x * scale[0], v.co.y * scale[1], v.co.z * scale[2]))
    o = new_obj(name, _mesh(bm, name, mat), c)
    o.location = loc
    o['outline'] = outline
    return o


def hull(name, c, pts, mat, outline=0.015, M=None, smooth=False):
    bm = bmesh.new()
    vs = [bm.verts.new(Vector(p)) for p in pts]
    res = bmesh.ops.convex_hull(bm, input=vs)
    junk = list({g for g in res['geom_interior'] + res['geom_unused'] if isinstance(g, bmesh.types.BMVert)})
    if junk:
        bmesh.ops.delete(bm, geom=junk, context='VERTS')
    bmesh.ops.dissolve_limit(bm, angle_limit=0.01, verts=bm.verts[:], edges=bm.edges[:])
    bm.normal_update()
    for f in bm.faces:
        f.smooth = smooth
    o = new_obj(name, _mesh(bm, name, mat), c)
    if M is not None:
        o.matrix_world = M
    o['outline'] = outline
    return o


def frame_from(d, side=None):
    X = Vector(d).normalized()
    if side is None:
        side = Vector((0, 0, 1)).cross(X) if abs(X.z) < 0.99 else Vector((1, 0, 0))
    side = Vector(side)
    Y = (side - side.dot(X) * X).normalized()
    Z = X.cross(Y)
    return Matrix((X, Y, Z)).transposed()


def beam(name, c, p1, p2, w, h, mat, side=None, ext=0.0, outline=0.012, bevel=0.0):
    """Брус от p1 до p2. w — размер вдоль вектора side, h — третий размер."""
    p1, p2 = Vector(p1), Vector(p2)
    d = p2 - p1
    Lb = d.length + 2 * ext
    o = box(name, c, (-Lb / 2, -w / 2, -h / 2), (Lb / 2, w / 2, h / 2), mat, bevel=bevel, outline=outline)
    o.matrix_world = Matrix.Translation((p1 + p2) / 2) @ frame_from(d, side).to_4x4()
    return o


def ring(name, c, center, r_out, r_in, width, mat, axis='X', seg=48, outline=0.015):
    bm = bmesh.new()
    rows = []
    for x in (-width / 2, width / 2):
        for r in (r_out, r_in):
            rows.append([bm.verts.new((r * math.cos(TAU * i / seg), r * math.sin(TAU * i / seg), x))
                         for i in range(seg)])
    oA, iA, oB, iB = rows
    for i in range(seg):
        j = (i + 1) % seg
        bm.faces.new((oA[i], oA[j], oB[j], oB[i]))
        bm.faces.new((iA[j], iA[i], iB[i], iB[j]))
        bm.faces.new((oA[j], oA[i], iA[i], iA[j]))
        bm.faces.new((oB[i], oB[j], iB[j], iB[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    for f in bm.faces:
        f.smooth = True
    bmesh.ops.transform(bm, matrix=AXR[axis], verts=bm.verts)
    o = new_obj(name, _mesh(bm, name, mat), c)
    o.location = center
    o['outline'] = outline
    return o


def grp(name, c, M):
    e = bpy.data.objects.new(name, None)
    c.objects.link(e)
    e.empty_display_size = 0.25
    e.matrix_world = M
    return e


def adopt(parent, objs, keep_world=False):
    bpy.context.view_layer.update()
    for o in objs:
        if keep_world:
            mw = o.matrix_world.copy()
            o.parent = parent
            o.matrix_world = mw
        else:
            o.parent = parent
            o.matrix_parent_inverse = Matrix.Identity(4)


def apply_mods(o):
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(o.evaluated_get(dg))
    old = o.data
    o.modifiers.clear()
    o.data = me
    me.name = o.name
    bpy.data.meshes.remove(old)


def cut(targets, cutters):
    for t in targets:
        for i, k in enumerate(cutters):
            m = t.modifiers.new(f'cut{i}', 'BOOLEAN')
            m.operation = 'DIFFERENCE'
            m.solver = 'EXACT'
            m.object = k
        apply_mods(t)
    for k in cutters:
        bpy.data.objects.remove(k, do_unlink=True)


def text(name, c, body, loc, size, mat, rot=(0, 0, 0), extrude=0.0):
    cu = bpy.data.curves.new(name, 'FONT')
    cu.body = body
    cu.size = size
    cu.extrude = extrude
    cu.align_x = 'CENTER'
    cu.align_y = 'CENTER'
    cu.materials.append(mat)
    o = new_obj(name, cu, c)
    o.location = loc
    o.rotation_euler = [math.radians(a) for a in rot]
    return o

# ---------------------------------------------------------------- architecture helpers
def wall_frame(a, b, n_in):
    a, b = Vector((a[0], a[1], 0)), Vector((b[0], b[1], 0))
    u = b - a
    L = u.length
    u.normalize()
    n = Vector((*n_in, 0)).normalized()
    assert u.cross(n).z > 0.9, 'стены обходим против часовой, интерьер слева'
    M = Matrix.Identity(4)
    for i in range(3):
        M[i][0], M[i][1], M[i][2], M[i][3] = u[i], n[i], (0, 0, 1)[i], a[i]
    return M, L, a, u


def wall(name, c, a, b, n_in, z0, z1, t, mat, openings=(), plinth=None, prefix=None):
    """Стена с проёмами. openings: dict(c=мировая координата вдоль стены, w, z0, h,
    arch, kind in window|door|hole|round, open=угол двери)."""
    M, L, a3, u = wall_frame(a, b, n_in)
    o = box(name, c, (0, 0, z0), (L, t, z1), mat, outline=0.03, M=M)
    targets = [o]
    if plinth:
        pz, pmat = plinth
        targets.append(box(name + '_Plinth', c, (0, -0.06, z0), (L, t * 0.5, pz), pmat, outline=0.025, M=M))
    ops, cutters = [], []
    for i, op in enumerate(openings):
        op = dict(op)
        P = Vector((op['c'], a3.y, 0)) if abs(u.x) > 0.5 else Vector((a3.x, op['c'], 0))
        uc = (P - a3).dot(u)
        op['u0'] = uc - op['w'] / 2
        ops.append(op)
        if op['kind'] == 'round':
            cutters.append(cyl(f'{name}_c{i}', C_TMP, (uc, t / 2, op['z0']), op['w'] / 2, t + 1.0,
                               None, axis='Y', M=M))
            continue
        cutters.append(box(f'{name}_c{i}', C_TMP, (op['u0'], -0.5, op['z0']),
                           (op['u0'] + op['w'], t + 0.5, op['z0'] + op['h']), None, M=M))
        if op.get('arch'):
            cutters.append(cyl(f'{name}_a{i}', C_TMP, (uc, t / 2, op['z0'] + op['h']), op['w'] / 2,
                               t + 1.0, None, axis='Y', seg=32, M=M))
    if cutters:
        cut(targets, cutters)
    pre = prefix or name
    for i, op in enumerate(ops):
        G = M @ Matrix.Translation((op['u0'], 0, op['z0']))
        if op['kind'] == 'window':
            window(f'{pre}_Win{i}', c, G, op['w'], op['h'], op.get('arch', False), t, op.get('flowers', False))
        elif op['kind'] == 'door':
            door(f'{pre}_Door{i}', c, G, op['w'], op['h'], op.get('arch', False), t, op.get('open', 0),
                 op.get('surround'))
        elif op['kind'] == 'hole':
            g = grp(f'{pre}_Jamb{i}', c, G)
            adopt(g, [box(f'{pre}_Jamb{i}_L', c, (-0.06, -0.04, 0), (0.06, t + 0.04, op['h']), M_WOOD_D),
                      box(f'{pre}_Jamb{i}_R', c, (op['w'] - 0.06, -0.04, 0), (op['w'] + 0.06, t + 0.04, op['h']), M_WOOD_D),
                      box(f'{pre}_Jamb{i}_T', c, (-0.06, -0.04, op['h'] - 0.1), (op['w'] + 0.06, t + 0.04, op['h'] + 0.05), M_WOOD_D)])
    return M, L, ops


def arc_pts(cx, cz, r, n=10, y=0.0):
    return [(cx + r * math.cos(math.pi * k / n), y, cz + r * math.sin(math.pi * k / n)) for k in range(n + 1)]


def window(name, c, G, w, h, arch, t, flowers=False):
    g = grp(name, c, G)
    parts = [box(name + '_Sill', c, (-0.08, -0.12, -0.07), (w + 0.08, 0.14, 0.0), M_WOOD_D, outline=0.01),
             box(name + '_FL', c, (0, 0.02, 0), (0.08, 0.14, h), M_WOOD_D, outline=0.008),
             box(name + '_FR', c, (w - 0.08, 0.02, 0), (w, 0.14, h), M_WOOD_D, outline=0.008)]
    top = h + (w / 2 if arch else 0)
    if arch:
        pts = arc_pts(w / 2, h, w / 2 - 0.04, 8, 0.08)
        for k in range(len(pts) - 1):
            parts.append(beam(f'{name}_Arc{k}', c, pts[k], pts[k + 1], 0.12, 0.08, M_WOOD_D,
                              side=(0, 1, 0), ext=0.03, outline=0.008))
        gl = [(0.04, y, 0.02) for y in (0.07, 0.09)] + [(w - 0.04, y, 0.02) for y in (0.07, 0.09)]
        for y in (0.07, 0.09):
            gl += [(p[0], y, p[2]) for p in arc_pts(w / 2, h, w / 2 - 0.06, 12)]
    else:
        parts.append(box(name + '_FT', c, (0, 0.02, h - 0.08), (w, 0.14, h), M_WOOD_D, outline=0.008))
        gl = [(x, y, z) for x in (0.04, w - 0.04) for y in (0.07, 0.09) for z in (0.02, h - 0.04)]
    parts.append(hull(name + '_Glass', c, gl, M_GLASS_DARK, outline=0))
    parts.append(box(name + '_MV', c, (w / 2 - 0.03, 0.05, 0), (w / 2 + 0.03, 0.11, top - 0.04), M_WOOD_D, outline=0))
    parts.append(box(name + '_MH', c, (0, 0.05, h * 0.58 - 0.03), (w, 0.11, h * 0.58 + 0.03), M_WOOD_D, outline=0))
    if flowers:
        parts.append(box(name + '_FBox', c, (-0.05, -0.42, -0.34), (w + 0.05, -0.10, -0.07), M_WOOD, outline=0.012))
        n = max(3, int(w / 0.22))
        for k in range(n):
            x = 0.05 + (w - 0.1) * (k + 0.5) / n
            parts.append(sphere(f'{name}_Leaf{k}', c, (x, -0.26, -0.02), 0.15, M_LEAF, (1, 0.9, 0.8), outline=0.008))
            parts.append(sphere(f'{name}_Fl{k}', c, (x + 0.04, -0.36, 0.05 + 0.04 * (k % 2)), 0.055,
                                M_FLOWER_R if k % 2 else M_FLOWER_Y, sub=1))
    adopt(g, parts)
    return g


def door(name, c, G, w, h, arch, t, open_deg=0, surround=None):
    g = grp(name, c, G)
    parts = []
    hinge = grp(name + '_Hinge', c, Matrix.Translation((0.05, t * 0.45, 0)))
    lw = w - 0.1
    pts = []
    for y in (-0.035, 0.035):
        pts += [(0, y, 0), (lw, y, 0)]
        if arch:
            pts += [(p[0], y, p[2]) for p in arc_pts(lw / 2, h, lw / 2, 12)]
        else:
            pts += [(0, y, h), (lw, y, h)]
    leaf = [hull(name + '_Leaf', c, pts, M_WOOD_D, outline=0.012)]
    for z in (0.35, h - 0.35):
        leaf.append(box(f'{name}_Strap{z:.1f}', c, (0.02, -0.055, z - 0.04), (lw * 0.85, -0.035, z + 0.04), M_IRON, outline=0))
    leaf.append(cyl(name + '_Knob', c, (lw - 0.14, -0.08, 1.0), 0.04, 0.06, M_BRASS, axis='Y', seg=12, outline=0))
    adopt(hinge, leaf)
    hinge.rotation_euler.z = math.radians(open_deg)
    parts.append(hinge)
    if surround and arch:
        sp = arc_pts(w / 2, h, w / 2 + 0.12, 9, -0.02)
        for k in range(len(sp) - 1):
            parts.append(beam(f'{name}_Vous{k}', c, sp[k], sp[k + 1], 0.16, 0.22, surround,
                              side=(0, 1, 0), ext=0.02, outline=0.01))
        for x0 in (-0.22, w):
            parts.append(box(f'{name}_Jamb{x0:.1f}', c, (x0, -0.1, 0), (x0 + 0.22, 0.06, h), surround, outline=0.01))
    adopt(g, parts)
    return g


def timber(name, c, M, L, z0, z1, ops, spacing=1.45, w=0.16, d=0.1):
    """Фахверк поверх наружной грани стены: стойки, пояса, раскосы,
    «андреевские кресты» под окнами (типичный немецкий узор)."""
    vo = -0.03
    n = M.col[1].xyz
    P = lambda uu, zz: M @ Vector((uu, vo, zz))
    B = lambda nm, p1, p2: beam(nm, c, p1, p2, d, w, M_TIMBER, side=n, outline=0.01)
    rel = []
    for op in ops:
        top = op['z0'] + op['h'] + (op['w'] / 2 if op.get('arch') else 0)
        if op['kind'] != 'round' and op['z0'] < z1 - 0.1 and top > z0 + 0.1:
            rel.append((op, top))
    us = {w / 2, L - w / 2}
    for op, _ in rel:
        us.add(op['u0'] - w / 2 - 0.03)
        us.add(op['u0'] + op['w'] + w / 2 + 0.03)
    us = sorted(x for x in us if w / 2 - 1e-6 <= x <= L - w / 2 + 1e-6)
    full = []
    for i, x in enumerate(us):
        full.append(x)
        if i + 1 < len(us):
            gap = us[i + 1] - x
            if gap > spacing * 1.25:
                k = math.ceil(gap / spacing)
                full += [x + gap * j / k for j in range(1, k)]
    full = sorted(full)
    cnt = 0
    for x in full:
        B(f'{name}_P{cnt}', P(x, z0), P(x, z1)); cnt += 1
    B(f'{name}_Sill', P(0, z0 + w / 2), P(L, z0 + w / 2))
    B(f'{name}_Head', P(0, z1 - w / 2), P(L, z1 - w / 2))
    for i in range(len(full) - 1):
        ua, ub = full[i] + w / 2, full[i + 1] - w / 2
        if ub - ua < 0.3:
            continue
        inside = [(op, top) for op, top in rel if op['u0'] < ub and op['u0'] + op['w'] > ua]
        if inside:
            op, top = inside[0]
            sill, lint = op['z0'] - w / 2 - 0.03, top + w / 2 + 0.03
            if sill > z0 + w:
                B(f'{name}_R{cnt}', P(ua, sill), P(ub, sill)); cnt += 1
                if sill - z0 > 0.4:
                    B(f'{name}_X{cnt}', P(ua, z0 + w), P(ub, sill - w / 2)); cnt += 1
                    B(f'{name}_X{cnt}', P(ub, z0 + w), P(ua, sill - w / 2)); cnt += 1
            if lint < z1 - w:
                B(f'{name}_R{cnt}', P(ua, lint), P(ub, lint)); cnt += 1
        else:
            first, last = i == 0, i == len(full) - 2
            if z1 - z0 > 2.0:
                zm = (z0 + z1) / 2
                B(f'{name}_M{cnt}', P(ua, zm), P(ub, zm)); cnt += 1
            if first:
                B(f'{name}_D{cnt}', P(ua, z0 + w), P(ub, z1 - w)); cnt += 1
            elif last:
                B(f'{name}_D{cnt}', P(ub, z0 + w), P(ua, z1 - w)); cnt += 1
            elif i % 2:
                B(f'{name}_X{cnt}', P(ua, z0 + w), P(ub, z1 - w)); cnt += 1
                B(f'{name}_X{cnt}', P(ub, z0 + w), P(ua, z1 - w)); cnt += 1


def roof_V(axis):
    if axis == 'X':
        return (lambda u, v, z: Vector((u, v, z))), Vector((1, 0, 0))
    return (lambda u, v, z: Vector((v, u, z))), Vector((0, 1, 0))


def gable_roof(name, c, u0, u1, v0, v1, ze, zr, axis, mat, oh=0.6, ohe=0.4, th=0.3, bevel=0.0, cap_mat=None):
    """Двускатная крыша; axis — направление конька. u — вдоль конька, v — поперёк."""
    V, side = roof_V(axis)
    vm, um = (v0 + v1) / 2, (u0 + u1) / 2
    Lu = (u1 - u0) + 2 * ohe
    for tag, vs in (('A', v0), ('B', v1)):
        e, r = V(um, vs, ze), V(um, vm, zr)
        dvec = (r - e).normalized()
        nrm = dvec.cross(side)
        if nrm.z < 0:
            nrm = -nrm
        p1 = e - dvec * oh + nrm * th / 2
        p2 = r + nrm * th / 2 + dvec * 0.02
        beam(f'{name}_{tag}', c, p1, p2, Lu, th, mat, side=side, outline=0.03, bevel=bevel)
    slope = math.atan2(zr - ze, (v1 - v0) / 2)
    ztop = zr + th / math.cos(slope)
    cap = cyl(f'{name}_Ridge', c, (0, 0, 0), 0.16 if bevel == 0 else 0.26, Lu, cap_mat or mat,
              axis=axis, seg=12, outline=0.02)
    cap.location = V(um, vm, ztop - (0.08 if bevel == 0 else 0.12))


def gable_end(name, c, axis, uf, out, v0, v1, ze, zr, t, mat, timber_on=True):
    V, side = roof_V(axis)
    vm, half = (v0 + v1) / 2, (v1 - v0) / 2
    pts = []
    for uu in (uf, uf - out * t):
        pts += [V(uu, v0, ze), V(uu, v1, ze), V(uu, vm, zr)]
    hull(name, c, pts, mat, outline=0.025)
    if not timber_on:
        return
    uo = uf + out * 0.03
    rz = lambda v: zr - (zr - ze) * abs(v - vm) / half
    B = lambda nm, p1, p2: beam(nm, c, p1, p2, 0.1, 0.16, M_TIMBER, side=side, outline=0.01)
    B(name + '_Tie', V(uo, v0, ze + 0.08), V(uo, v1, ze + 0.08))
    B(name + '_RafA', V(uo, v0 + 0.1, ze + 0.1), V(uo, vm, zr - 0.08))
    B(name + '_RafB', V(uo, v1 - 0.1, ze + 0.1), V(uo, vm, zr - 0.08))
    B(name + '_King', V(uo, vm, ze), V(uo, vm, zr - 0.1))
    zc = ze + (zr - ze) * 0.5
    dv = half * (zr - zc) / (zr - ze)
    B(name + '_Collar', V(uo, vm - dv, zc), V(uo, vm + dv, zc))
    for f in (-0.5, 0.5):
        v = vm + half * f
        B(f'{name}_Stud{f:+.1f}', V(uo, v, ze), V(uo, v, zc))
    B(name + '_BrA', V(uo, vm - half * 0.5, ze + 0.15), V(uo, vm - 0.08, zc - 0.1))
    B(name + '_BrB', V(uo, vm + half * 0.5, ze + 0.15), V(uo, vm + 0.08, zc - 0.1))

# ---------------------------------------------------------------- props
def weapon(kind, name, c, M):
    """Оружие строится вдоль локальной +Z (клинок вверх), плоскость клинка — XZ."""
    g = grp(name, c, M)
    p = []
    if kind == 'sword':
        p.append(cyl(name + '_Pommel', c, (0, 0, 0.03), 0.035, 0.06, M_BRASS, seg=10, outline=0.006))
        p.append(cyl(name + '_Grip', c, (0, 0, 0.15), 0.02, 0.2, M_LEATHER, seg=8, outline=0.006))
        p.append(box(name + '_Guard', c, (-0.16, -0.025, 0.25), (0.16, 0.025, 0.29), M_BRASS, outline=0.006))
        p.append(hull(name + '_Blade', c, [(-0.035, -0.008, 0.29), (0.035, -0.008, 0.29), (-0.035, 0.008, 0.29),
                                           (0.035, 0.008, 0.29), (-0.03, 0, 0.95), (0.03, 0, 0.95), (0, 0, 1.06)],
                      M_STEEL, outline=0.006))
    elif kind == 'spear':
        p.append(cyl(name + '_Shaft', c, (0, 0, 1.1), 0.022, 2.2, M_WOOD, seg=8, outline=0.006))
        p.append(hull(name + '_Head', c, [(0, 0, 2.18), (-0.07, 0, 2.35), (0.07, 0, 2.35), (0, 0.015, 2.35),
                                          (0, -0.015, 2.35), (0, 0, 2.62)], M_STEEL, outline=0.006))
    elif kind == 'axe':
        p.append(cyl(name + '_Shaft', c, (0, 0, 1.0), 0.025, 2.0, M_WOOD, seg=8, outline=0.006))
        p.append(hull(name + '_Blade', c, [(0.02, -0.01, 1.62), (0.02, 0.01, 1.62), (0.02, -0.01, 1.82),
                                           (0.02, 0.01, 1.82), (0.30, 0, 1.48), (0.30, 0, 1.96)], M_STEEL, outline=0.006))
        p.append(hull(name + '_Spike', c, [(0, 0, 1.98), (-0.04, 0, 2.05), (0.04, 0, 2.05), (0, 0, 2.25),
                                           (0, 0.02, 2.05), (0, -0.02, 2.05)], M_STEEL, outline=0.006))
    elif kind == 'shield':
        p.append(cyl(name + '_Disc', c, (0, 0, 0), 0.36, 0.05, M_WOOD, axis='Y', seg=24, outline=0.01))
        p.append(ring(name + '_Rim', c, (0, 0, 0), 0.37, 0.33, 0.07, M_IRON, axis='Y', seg=24, outline=0.006))
        p.append(sphere(name + '_Boss', c, (0, -0.03, 0), 0.08, M_IRON, (1, 0.6, 1), outline=0.006))
    elif kind == 'kite':
        p.append(hull(name + '_Body', c, [(-0.28, -0.03, 0.2), (0.28, -0.03, 0.2), (-0.28, 0.03, 0.2), (0.28, 0.03, 0.2),
                                          (-0.25, 0, -0.3), (0.25, 0, -0.3), (0, 0, -0.6), (0, -0.05, 0)],
                      M_RED, outline=0.01))
    adopt(g, p)
    return g


def rot_matrix(loc, rx=0, ry=0, rz=0):
    return (Matrix.Translation(loc) @ Matrix.Rotation(math.radians(rz), 4, 'Z') @
            Matrix.Rotation(math.radians(ry), 4, 'Y') @ Matrix.Rotation(math.radians(rx), 4, 'X'))


def bush(name, c, x, y, z=0.0, s=1.0):
    for k in range(3):
        sphere(f'{name}_{k}', c, (x + RND.uniform(-0.3, 0.3) * s, y + RND.uniform(-0.15, 0.15) * s,
                                  z + 0.25 * s + RND.uniform(0, 0.15) * s),
               0.38 * s, M_LEAF, (1.2, 0.9, 0.8), outline=0.012)


def barrel(name, c, x, y, z=0.0, r=0.3, h=0.8, water=False):
    o = cyl(name, c, (x, y, z + h / 2), r, h, M_WOOD, seg=16, r2=r * 0.92)
    for zz in (0.15, h - 0.15):
        ring(f'{name}_Hoop{zz:.2f}', c, (x, y, z + zz), r + 0.012, r - 0.05, 0.05, M_IRON, axis='Z', seg=16, outline=0)
    if water:
        cyl(name + '_W', c, (x, y, z + h - 0.06), r * 0.86, 0.02, M_WATER, seg=16, outline=0)
    return o


def lantern(name, c, loc, hang=0.0):
    x, y, z = loc
    if hang:
        beam(name + '_Chain', c, (x, y, z + 0.25), (x, y, z + 0.25 + hang), 0.02, 0.02, M_IRON, outline=0)
    box(name + '_Cap', c, (x - 0.12, y - 0.12, z + 0.18), (x + 0.12, y + 0.12, z + 0.26), M_IRON, outline=0.006)
    box(name + '_Glow', c, (x - 0.09, y - 0.09, z - 0.12), (x + 0.09, y + 0.09, z + 0.18), M_GLOW, outline=0.006)
    box(name + '_Base', c, (x - 0.11, y - 0.11, z - 0.16), (x + 0.11, y + 0.11, z - 0.12), M_IRON, outline=0)


def point_light(name, loc, energy, col=(1.0, 0.75, 0.45), radius=0.2):
    ld = bpy.data.lights.new(name, 'POINT')
    ld.energy = energy; ld.color = col; ld.shadow_soft_size = radius
    o = new_obj(name, ld, C_LC)
    o.location = loc
    return o


def fence(name, c, pts, h=1.1, step=2.0):
    for i in range(len(pts) - 1):
        a, b = Vector((*pts[i], 0)), Vector((*pts[i + 1], 0))
        L = (b - a).length
        n = max(1, round(L / step))
        for k in range(n + 1):
            if k == n and i + 1 < len(pts) - 1:
                continue
            p = a.lerp(b, k / n)
            box(f'{name}_{i}_P{k}', c, (p.x - 0.07, p.y - 0.07, 0), (p.x + 0.07, p.y + 0.07, h), M_WOOD_D, outline=0.01)
        for z in (0.45, h - 0.15):
            beam(f'{name}_{i}_R{z:.2f}', c, (a.x, a.y, z), (b.x, b.y, z), 0.06, 0.1, M_WOOD, ext=0.05, outline=0.008)

# ================================================================ TERRAIN / RIVER / STREET
# Река: русло x ∈ [-14,-10], подпорные стенки, вода на z=-0.45, дно -1.3
box('Ground_East', C_TER, (-10, -40, -1.5), (40, 40, 0), M_GRASS, outline=0)
box('Ground_West', C_TER, (-40, -40, -1.5), (-14, 40, 0), M_GRASS, outline=0)
box('River_Bed', C_RIV, (-14, -40, -1.6), (-10, 40, -1.3), M_STONE_D, outline=0)
box('River_Wall_E', C_RIV, (-10.4, -40, -1.5), (-10.0, 40, 0.06), M_STONE, outline=0.02)
box('River_Wall_W', C_RIV, (-14.0, -40, -1.5), (-13.6, 40, 0.06), M_STONE, outline=0.02)
water = box('River_Water', C_RIV, (-13.6, -40, -1.3), (-10.4, 40, -0.45), M_WATER, outline=0)
water.visible_shadow = False
# пена у колеса (вода разбивается о лопасти)
for k, (yy, s) in enumerate([(-8.4, 1.0), (-9.2, 0.8), (-7.6, 0.7), (-10.0, 0.6)]):
    sphere(f'River_Foam{k}', C_RIV, (-12 + RND.uniform(-0.4, 0.4), yy, -0.45), 0.5 * s,
           toon('Foam', (0.9, 0.97, 1.0)) if k == 0 else bpy.data.materials['Foam'], (1.4, 1.0, 0.25))

# Шлюз (Schütz) выше по течению: поднятый щит = колесо крутится; опустить — остановить
for x in (-13.85, -10.15):
    box(f'Sluice_Post{x}', C_RIV, (x - 0.15, 2.85, -1.3), (x + 0.15, 3.15, 1.7), M_WOOD_D)
beam('Sluice_TopBeam', C_RIV, (-14.1, 3.0, 1.6), (-9.9, 3.0, 1.6), 0.22, 0.22, M_WOOD_D)
box('Sluice_Gate', C_RIV, (-13.65, 2.93, -0.25), (-10.35, 3.07, 0.45), M_WOOD, outline=0.015)
for x in (-12.9, -11.1):
    beam(f'Sluice_Rack{x}', C_RIV, (x, 3.0, 0.45), (x, 3.0, 2.2), 0.05, 0.05, M_IRON)
cyl('Sluice_Crank', C_RIV, (-12.0, 3.0, 1.95), 0.28, 0.06, M_IRON, axis='Y', seg=16)
beam('Sluice_Axle', C_RIV, (-12.9, 3.0, 1.95), (-11.1, 3.0, 1.95), 0.06, 0.06, M_IRON)

# Улица (булыжник) с мостом через реку
box('Street_E', C_STR, (-10, -14, -0.05), (40, -10, 0.05), M_COBBLE, outline=0)
box('Street_W', C_STR, (-40, -14, -0.05), (-14, -10, 0.05), M_COBBLE, outline=0)
box('Forecourt', C_STR, (-10, -10, -0.04), (12, -8, 0.04), M_COBBLE, outline=0)
box('Bridge_Deck', C_STR, (-14.3, -13.9, 0.06), (-9.7, -10.1, 0.24), M_PLANK, outline=0.02)
for y in (-13.5, -12.0, -10.5):
    beam(f'Bridge_Beam{y}', C_STR, (-14.4, y, -0.05), (-9.6, y, -0.05), 0.25, 0.22, M_WOOD_D)
for side in (-13.95, -10.05):
    for x in (-14.1, -12.0, -9.9):
        box(f'Bridge_Post{side}{x}', C_STR, (x - 0.08, side - 0.08, 0.2), (x + 0.08, side + 0.08, 1.15), M_WOOD_D)
        cyl(f'Bridge_PostCap{side}{x}', C_STR, (x, side, 1.2), 0.1, 0.1, M_WOOD_D, seg=10)
    beam(f'Bridge_Rail{side}', C_STR, (-14.1, side, 1.05), (-9.9, side, 1.05), 0.1, 0.1, M_WOOD)
    for x0, x1 in ((-14.1, -12.0), (-12.0, -9.9)):
        pts = [Vector((x0 + (x1 - x0) * k / 8, side, 0.85 - 0.18 * math.sin(math.pi * k / 8))) for k in range(9)]
        for k in range(8):
            beam(f'Bridge_Chain{side}{x0}{k}', C_STR, pts[k], pts[k + 1], 0.025, 0.025, M_IRON, outline=0)
# Задний проезд для поставок и боковой переулок
box('Lane_Back', C_STR, (-9.8, 14.1, -0.03), (16, 17.9, 0.03), M_DIRT, outline=0)
box('Lane_East', C_STR, (12.1, -10, -0.03), (16, 14.1, 0.03), M_DIRT, outline=0)

# ================================================================ SHOP (Laden)
# Каменный цоколь + 2 этажа фахверка, соломенная крыша, конёк вдоль X.
S_T, S_EAVE, S_RIDGE = 0.3, 5.6, 9.2
FLOOR_SHOP = 0.3
sw_ops = [
    dict(c=0.9, w=1.8, z0=0.95, h=1.35, kind='window'),
    dict(c=3.0, w=1.2, z0=FLOOR_SHOP, h=2.0, arch=True, kind='door', open=78, surround=M_BRICK),
    dict(c=5.3, w=1.8, z0=0.95, h=1.35, kind='window'),
    dict(c=0.9, w=1.0, z0=3.6, h=1.0, arch=True, kind='window', flowers=True),
    dict(c=3.0, w=0.8, z0=3.6, h=0.9, arch=True, kind='window'),
    dict(c=5.3, w=1.0, z0=3.6, h=1.0, arch=True, kind='window', flowers=True),
]
se_ops = [dict(c=-5.6, w=1.2, z0=0.95, h=1.35, kind='window'),
          dict(c=-4.5, w=1.0, z0=3.6, h=1.0, arch=True, kind='window', flowers=True)]
sn_ops = [dict(c=6.0, w=1.0, z0=FLOOR_SHOP, h=2.1, kind='door', open=70),
          dict(c=2.5, w=1.0, z0=3.6, h=1.0, arch=True, kind='window'),
          dict(c=-0.5, w=0.8, z0=3.6, h=0.9, arch=True, kind='window')]
# западная стена общая с кузней: проём без двери (кузнец ходит туда-сюда с изделиями)
sw2_ops = [dict(c=-2.1, w=1.0, z0=FLOOR_SHOP, h=2.0, kind='hole')]
Z_STOREY = 3.05
SHOP_WALLS = [('S', (-2, -8), (8, -8), (0, 1), sw_ops, True), ('E', (8, -7.7), (8, -1.3), (-1, 0), se_ops, True),
              ('N', (8, -1), (-2, -1), (0, -1), sn_ops, True), ('W', (-2, -1.3), (-2, -7.7), (1, 0), sw2_ops, False)]
for tag, a, b, n_in, ops, tim in SHOP_WALLS:
    low = [o for o in ops if o['z0'] < Z_STOREY]
    up = [o for o in ops if o['z0'] >= Z_STOREY]
    # первый этаж (лавка) и второй этаж (жильё) — отдельными объектами, чтобы делать разрез
    M_, L_, O_ = wall(f'Shop_Wall_{tag}', C_SHOP, a, b, n_in, 0, Z_STOREY, S_T, M_PLASTER, low,
                      plinth=(0.9, M_STONE) if tim else None)
    M2, L2, O2 = wall(f'Shop_WallUp_{tag}', C_SHOP_UP, a, b, n_in, Z_STOREY, S_EAVE, S_T, M_PLASTER, up)
    if tim:
        timber(f'Shop_Tim{tag}1', C_SHOP, M_, L_, 0.9, Z_STOREY, O_)
        timber(f'Shop_Tim{tag}2', C_SHOP_UP, M2, L2, Z_STOREY, S_EAVE, O2)
    else:
        timber(f'Shop_Tim{tag}2', C_SHOP_UP, M2, L2, 4.55, S_EAVE, O2)
gable_roof('Shop_Roof', C_ROOF, -2, 8, -8, -1, S_EAVE, S_RIDGE, 'X', M_THATCH, oh=0.75, ohe=0.5, th=0.5, bevel=0.2)
gable_end('Shop_Gable_W', C_SHOP_UP, 'X', -2, -1, -8, -1, S_EAVE, S_RIDGE, S_T, M_PLASTER)
gable_end('Shop_Gable_E', C_SHOP_UP, 'X', 8, 1, -8, -1, S_EAVE, S_RIDGE, S_T, M_PLASTER)
# полы / перекрытие
box('Shop_Floor', C_SHOP, (-1.7, -7.7, 0), (7.7, -1.3, FLOOR_SHOP), M_PLANK, outline=0)
box('Shop_Ceiling', C_ROOF, (-1.7, -7.7, 3.0), (7.7, -1.3, 3.15), M_WOOD, outline=0)
for k in range(8):
    x = -1.2 + k * 1.25
    beam(f'Shop_Joist{k}', C_ROOF, (x, -7.7, 2.9), (x, -1.3, 2.9), 0.16, 0.2, M_WOOD_D)
box('Shop_Step', C_SHOP, (2.2, -8.65, 0), (3.8, -8.0, 0.16), M_STONE_D, outline=0.015)
box('Shop_BackStep', C_SHOP, (5.3, -1.0, 0), (6.7, -0.45, 0.16), M_STONE_D, outline=0.015)

# вывеска: кронштейн + медальон с наковальней и молотами (своя эмблема)
beam('Sign_Arm', C_SHOP, (4.1, -8.0, 3.05), (4.1, -9.15, 3.05), 0.07, 0.07, M_IRON)
beam('Sign_Brace', C_SHOP, (4.1, -8.0, 2.55), (4.1, -8.75, 3.05), 0.05, 0.05, M_IRON)
cyl('Sign_ArmTip', C_SHOP, (4.1, -9.17, 3.05), 0.05, 0.08, M_BRASS, axis='Y', seg=10)
for yy in (-8.55, -8.95):
    beam(f'Sign_Chain{yy}', C_SHOP, (4.1, yy, 3.02), (4.1, yy, 2.78), 0.025, 0.025, M_IRON, outline=0)
cyl('Sign_Disc', C_SHOP, (4.1, -8.75, 2.35), 0.46, 0.08, M_BRASS, axis='X', seg=32, outline=0.015)
for sx in (-1, 1):
    xo = 4.1 + sx * 0.045
    hull(f'Sign_Anvil{sx}', C_SHOP, [(xo, -8.98, 2.32), (xo, -8.52, 2.32), (xo, -8.62, 2.22), (xo, -8.88, 2.22),
                                     (xo, -8.72, 2.12), (xo, -8.78, 2.12), (xo, -8.98, 2.05), (xo, -8.52, 2.05),
                                     (xo, -9.08, 2.36), (xo + sx * 0.02, -8.75, 2.3)], M_IRON, outline=0.005)
    beam(f'Sign_HammerA{sx}', C_SHOP, (xo, -8.98, 2.45), (xo, -8.55, 2.72), 0.02, 0.04, M_IRON, outline=0)
    beam(f'Sign_HammerB{sx}', C_SHOP, (xo, -8.52, 2.45), (xo, -8.95, 2.72), 0.02, 0.04, M_IRON, outline=0)
box('Sign_NameBoard', C_SHOP, (2.05, -8.16, 2.98), (3.95, -8.08, 3.42), M_WOOD_D, outline=0.012)
text('Sign_NameText', C_SHOP, 'SCHMIEDE', (3.0, -8.17, 3.2), 0.25, M_BRASS, rot=(90, 0, 0), extrude=0.005)
lantern('Shop_DoorLantern', C_SHOP, (1.95, -8.35, 2.55))
beam('Shop_DoorLanternArm', C_SHOP, (1.95, -8.0, 2.85), (1.95, -8.35, 2.85), 0.04, 0.04, M_IRON, outline=0)
point_light('L_DoorLantern', (1.95, -8.45, 2.5), 25)

# кусты вдоль цоколя и скамья для ожидающих
for k, x in enumerate((-1.3, -0.2, 1.1, 5.0, 6.3, 7.4)):
    bush(f'Shop_Bush{k}', C_SHOP, x, -8.45, 0, 0.8)
box('Bench_Front_Seat', C_SHOP, (6.2, -9.2, 0.42), (7.8, -8.75, 0.5), M_WOOD)
for x in (6.35, 7.65):
    box(f'Bench_Front_Leg{x}', C_SHOP, (x - 0.06, -9.15, 0), (x + 0.06, -8.8, 0.42), M_WOOD_D)

# --- интерьер лавки
I = C_SHOP
box('Counter_Body', I, (-1.7, -3.9, FLOOR_SHOP), (5.9, -3.3, 1.3), M_WOOD, outline=0.02)
box('Counter_Top', I, (-1.75, -3.97, 1.3), (5.95, -3.23, 1.38), M_WOOD_D, outline=0.015)
box('Counter_Runner', I, (2.25, -3.99, 0.62), (3.75, -3.95, 1.395), M_YELLOW, outline=0.008)
box('Counter_RunnerTop', I, (2.25, -3.98, 1.38), (3.75, -3.24, 1.395), M_YELLOW, outline=0)
for x in (2.38, 3.62):
    box(f'Counter_RunnerStripe{x}', I, (x - 0.04, -4.0, 0.62), (x + 0.04, -3.94, 1.4), M_RED, outline=0)
box('Counter_Flap', I, (5.95, -3.9, 1.26), (7.7, -3.3, 1.36), M_WOOD_D, outline=0.012)
box('Counter_Gate', I, (5.98, -3.66, FLOOR_SHOP), (7.65, -3.56, 1.15), M_WOOD, outline=0.012)
cyl('Counter_InkPot', I, (1.3, -3.6, 1.43), 0.05, 0.1, M_IRON, seg=12)
box('Counter_Ledger', I, (0.4, -3.75, 1.38), (0.85, -3.45, 1.44), M_RED, outline=0.006)
cyl('Counter_PlantPot', I, (5.2, -3.6, 1.48), 0.09, 0.2, toon('Pot', (0.92, 0.9, 0.86)), seg=12)
sphere('Counter_Plant', I, (5.2, -3.6, 1.68), 0.16, M_LEAF, outline=0.008)
# стена за прилавком: копья, алебарды, мечи, щиты (как на витрине у оружейника)
NW = -1.32
for k, (kind, x, z) in enumerate([('spear', -1.3, 1.6), ('axe', -1.3, 1.95), ('spear', -1.3, 2.3),
                                  ('sword', -0.6, 2.62)]):
    weapon(kind, f'Wall_W{k}', I, rot_matrix((x, NW - 0.06, z), 0, 90, 0))
for k, (kind, x, z) in enumerate([('spear', 3.4, 1.6), ('axe', 3.4, 1.95), ('sword', 3.8, 2.35)]):
    weapon(kind, f'Wall_E{k}', I, rot_matrix((x, NW - 0.06, z), 0, 90, 0))
weapon('shield', 'Wall_Shield1', I, rot_matrix((6.6, NW - 0.05, 2.1)))
weapon('kite', 'Wall_Shield2', I, rot_matrix((6.6, NW - 0.05, 2.75 + 0.3)))
cyl('Wall_Medallion', I, (2.5, NW - 0.03, 2.4), 0.32, 0.05, M_IRON, axis='Y', seg=24)
for k, x in enumerate((1.0, 2.0, 3.0)):
    box(f'Wall_Hook{k}', I, (x - 0.02, NW - 0.08, 1.7), (x + 0.02, NW, 1.75), M_IRON, outline=0)
# мечи на западной стене (вертикально) над витриной
for k, y in enumerate((-6.9, -6.2, -5.5, -4.8)):
    weapon('sword', f'WallW_Sword{k}', I, rot_matrix((-1.66, y, 1.55), 0, 0, 90))
# витрины со стеклом
def showcase(name, x0, y0, x1, y1):
    for x in (x0 + 0.06, x1 - 0.06):
        for y in (y0 + 0.06, y1 - 0.06):
            box(f'{name}_Leg{x:.1f}{y:.1f}', I, (x - 0.05, y - 0.05, FLOOR_SHOP), (x + 0.05, y + 0.05, 0.92), M_WOOD_D, outline=0.008)
    box(name + '_Table', I, (x0, y0, 0.88), (x1, y1, 0.96), M_WOOD, outline=0.012)
    box(name + '_Cloth', I, (x0 + 0.06, y0 + 0.06, 0.96), (x1 - 0.06, y1 - 0.06, 0.97), M_RED, outline=0)
    g = box(name + '_Glass', I, (x0, y0, 0.97), (x1, y1, 1.28), M_GLASS, outline=0.006)
    g.visible_shadow = False
    long_x = (x1 - x0) > (y1 - y0)
    n = 3
    for k in range(n):
        if long_x:
            yy = y0 + (y1 - y0) * (k + 0.5) / n
            weapon('sword', f'{name}_Item{k}', I, rot_matrix((x0 + 0.12, yy, 0.99), 90, 0, 90))
        else:
            xx = x0 + (x1 - x0) * (k + 0.5) / n
            weapon('sword', f'{name}_Item{k}', I, rot_matrix((xx, y0 + 0.12, 0.99), -90, 0, 0))
showcase('Case_West', -1.62, -7.3, -0.72, -4.7)
showcase('Case_East', 6.72, -7.3, 7.62, -4.7)
showcase('Case_Island', 4.2, -6.7, 5.5, -5.6)
barrel('Shop_SpearBarrel', I, 0.7, -7.3, FLOOR_SHOP, 0.28, 0.75)
for k, (dx, dy, ang) in enumerate([(-0.08, 0.05, 6), (0.09, -0.04, -5), (0.0, 0.1, 2)]):
    weapon('spear', f'Barrel_Spear{k}', I, rot_matrix((0.7 + dx, -7.3 + dy, FLOOR_SHOP + 0.1), ang, ang, 0))
for k, (x, y) in enumerate([(1.2, -5.2), (4.6, -5.0)]):
    lantern(f'Shop_Lamp{k}', I, (x, y, 2.45), hang=0.25)
    point_light(f'L_Shop{k}', (x, y, 2.3), 120)

# ================================================================ WORKSHOP (Schmiede)
W_T, W_EAVE, W_RIDGE = 0.4, 4.2, 7.0
F_WS = 0.05
ws_ops = [dict(c=-4.4, w=1.4, z0=1.5, h=1.1, arch=True, kind='window'),
          dict(c=-7.6, w=0.9, z0=1.7, h=0.9, kind='window')]
M_wS, L_wS, O_wS = wall('WS_Wall_S', C_WS, (-9, -8), (-2, -8), (0, 1), 0, W_EAVE, W_T, M_STONE, ws_ops)
we_ops = [dict(c=-0.3, w=1.0, z0=F_WS, h=2.15, kind='door', open=-75),
          dict(c=1.0, w=0.6, z0=1.6, h=0.8, kind='window')]
wall('WS_Wall_E', C_WS, (-2, -1), (-2, 1.6), (-1, 0), 0, W_EAVE, W_T, M_STONE, we_ops)
wn_ops = [dict(c=-8.0, w=0.7, z0=1.9, h=0.8, kind='window')]
wall('WS_Wall_N', C_WS, (-2, 2), (-9, 2), (0, -1), 0, W_EAVE, W_T, M_STONE, wn_ops)
# в западной стене — круглый проём для вала водяного колеса
wwest_ops = [dict(c=-6.9, w=0.6, z0=1.1, h=0, kind='round'),
             dict(c=-1.0, w=0.9, z0=1.5, h=1.1, arch=True, kind='window')]
wall('WS_Wall_W', C_WS, (-9, 1.6), (-9, -7.6), (1, 0), 0, W_EAVE, W_T, M_STONE, wwest_ops)
gable_roof('WS_Roof', C_ROOF, -8, 2, -9, -2, W_EAVE, W_RIDGE, 'Y', M_TILE, oh=0.55, ohe=0.4, th=0.2,
           cap_mat=M_TILE)
gable_end('WS_Gable_S', C_ROOF, 'Y', -8, -1, -9, -2, W_EAVE, W_RIDGE, W_T, M_PLASTER)
gable_end('WS_Gable_N', C_ROOF, 'Y', 2, 1, -9, -2, W_EAVE, W_RIDGE, W_T, M_PLASTER)
box('WS_Floor', C_WS, (-8.6, -7.6, 0), (-2.0, 1.6, F_WS), M_FLAG, outline=0)
box('WS_DoorStep', C_WS, (-2.35, -2.65, 0), (-2.0, -1.55, 0.18), M_STONE_D, outline=0.01)
for k, y in enumerate((-6.0, -3.0, 0.0)):
    beam(f'WS_TieBeam{k}', C_ROOF, (-8.6, y, 4.0), (-2.4, y, 4.0), 0.22, 0.22, M_WOOD_D)
# горн, вытяжка, труба
box('Forge_Hearth', C_WS, (-7.2, 0.2, 0), (-4.8, 1.6, 0.85), M_BRICK, outline=0.02)
box('Forge_HearthTop', C_WS, (-7.25, 0.15, 0.85), (-4.75, 1.6, 0.93), M_STONE_D, outline=0.015)
box('Forge_Embers', C_WS, (-6.5, 0.5, 0.9), (-5.5, 1.3, 0.97), M_EMBER, outline=0)
for k in range(6):
    sphere(f'Forge_Coal{k}', C_WS, (-6.4 + k * 0.17, 0.6 + (k % 3) * 0.25, 0.97), 0.08, M_COAL, (1, 1, 0.6), sub=1)
hull('Forge_Hood', C_WS, [(-7.3, 0.1, 1.95), (-4.7, 0.1, 1.95), (-7.3, 1.6, 1.95), (-4.7, 1.6, 1.95),
                          (-6.5, 0.7, 3.3), (-5.5, 0.7, 3.3), (-6.5, 1.6, 3.3), (-5.5, 1.6, 3.3)], M_BRICK, outline=0.02)
box('Forge_HoodBeam', C_WS, (-7.35, 0.05, 1.82), (-4.65, 0.2, 1.98), M_WOOD_D, outline=0.01)
box('Forge_Chimney', C_WS, (-6.5, 0.7, 3.3), (-5.5, 1.6, 8.3), M_BRICK, outline=0.025)
box('Forge_ChimneyCap', C_WS, (-6.62, 0.58, 8.3), (-5.38, 1.72, 8.45), M_STONE_D, outline=0.015)
for k, (dz, s) in enumerate([(0.55, 0.35), (1.15, 0.5), (1.9, 0.62)]):
    sm = sphere(f'Forge_Smoke{k}', C_ROOF, (-6.0 + 0.25 * k, 1.15 - 0.2 * k, 8.45 + dz), s, M_SMOKE, sub=2)
    sm.visible_shadow = False
point_light('L_Forge', (-6.0, 0.6, 1.35), 260, (1.0, 0.5, 0.18), 0.4)
point_light('L_Workshop', (-5.0, -3.5, 3.4), 160, (1.0, 0.85, 0.65), 0.5)
# мехи (ручной рычаг) у горна, сопло уходит в бок горна
hull('Bellows_Body', C_WS, [(-8.5, 0.4, 0.7), (-8.5, 1.3, 0.7), (-8.5, 0.4, 1.15), (-8.5, 1.3, 1.15),
                            (-7.4, 0.75, 0.82), (-7.4, 0.95, 0.82), (-7.4, 0.75, 0.95), (-7.4, 0.95, 0.95)],
     M_LEATHER, outline=0.012)
box('Bellows_Board', C_WS, (-8.55, 0.35, 1.15), (-7.6, 1.35, 1.2), M_WOOD_D, outline=0.01)
cyl('Bellows_Nozzle', C_WS, (-7.3, 0.85, 0.88), 0.05, 0.25, M_IRON, axis='X', seg=10)
for x in (-8.45, -7.65):
    box(f'Bellows_Leg{x}', C_WS, (x - 0.05, 0.75, 0), (x + 0.05, 0.95, 0.7), M_WOOD_D, outline=0.008)
beam('Bellows_Lever', C_WS, (-8.0, 0.85, 1.2), (-8.0, -0.2, 2.1), 0.07, 0.07, M_WOOD_D)
beam('Bellows_Rope', C_WS, (-8.0, -0.2, 2.1), (-8.0, -0.25, 1.4), 0.02, 0.02, M_SACK, outline=0)
# наковальня на колоде
cyl('Anvil_Stump', C_WS, (-5.4, -1.2, 0.27), 0.32, 0.5, M_WOOD_D, seg=16)
hull('Anvil_Body', C_WS, [(-5.62, -1.32, 0.52), (-5.18, -1.32, 0.52), (-5.62, -1.08, 0.52), (-5.18, -1.08, 0.52),
                          (-5.5, -1.27, 0.68), (-5.3, -1.27, 0.68), (-5.5, -1.13, 0.68), (-5.3, -1.13, 0.68),
                          (-5.7, -1.3, 0.7), (-5.1, -1.3, 0.7), (-5.7, -1.1, 0.7), (-5.1, -1.1, 0.7),
                          (-5.7, -1.3, 0.82), (-5.1, -1.3, 0.82), (-5.7, -1.1, 0.82), (-5.1, -1.1, 0.82)],
     M_IRON, outline=0.012)
cyl('Anvil_Horn', C_WS, (-4.88, -1.2, 0.77), 0.09, 0.45, M_IRON, axis='X', seg=12, r2=0.01)
beam('Anvil_Hammer', C_WS, (-5.55, -1.0, 0.86), (-5.25, -0.95, 0.86), 0.05, 0.05, M_IRON, outline=0.006)
beam('Anvil_HammerHandle', C_WS, (-5.4, -0.97, 0.86), (-5.35, -0.6, 0.86), 0.03, 0.03, M_WOOD, outline=0.004)
# бочка-ванна для закалки, ящик угля, верстак, клещи
box('Quench_Trough', C_WS, (-3.9, 0.6, 0), (-2.75, 1.45, 0.6), M_WOOD, outline=0.015)
box('Quench_Water', C_WS, (-3.82, 0.68, 0.5), (-2.83, 1.37, 0.55), M_WATER, outline=0)
box('Coal_Bin', C_WS, (-4.72, 1.0, 0), (-4.05, 1.55, 0.5), M_WOOD_D, outline=0.012)
sphere('Coal_Bin_Heap', C_WS, (-4.38, 1.28, 0.5), 0.3, M_COAL, (1, 0.9, 0.4), sub=1)
box('Bench_Top', C_WS, (-8.6, -4.2, 0.85), (-7.85, -2.0, 0.95), M_WOOD, outline=0.015)
for y in (-4.1, -2.1):
    box(f'Bench_Leg{y}', C_WS, (-8.55, y - 0.05, 0), (-7.9, y + 0.05, 0.85), M_WOOD_D, outline=0.008)
box('Bench_Vise', C_WS, (-8.0, -2.4, 0.95), (-7.85, -2.2, 1.15), M_IRON, outline=0.008)
box('ToolRack_Board', C_WS, (-8.6, -4.0, 1.5), (-8.55, -2.0, 1.65), M_WOOD_D, outline=0.008)
for k in range(5):
    y = -3.8 + k * 0.42
    beam(f'ToolRack_Tongs{k}', C_WS, (-8.52, y, 1.6), (-8.52, y + 0.04 * (k % 2), 0.98), 0.03, 0.03, M_IRON, outline=0.004)
barrel('WS_RainBarrel', C_WS, -1.6, 1.9, 0, 0.35, 0.9, water=True)
lantern('WS_Lamp', C_WS, (-3.4, -4.5, 3.2), hang=0.5)

# ================================================================ TOWER (жилая лестничная башня)
TC = Vector((8.9, 0.0))
tw = cyl('Tower_Body', C_TOW, (TC.x, TC.y, 3.8), 1.5, 7.6, M_STONE, seg=32)
dcut = [box('TowerDoorCut', C_TMP, (TC.x - 0.5, TC.y + 1.15, 0), (TC.x + 0.5, TC.y + 1.8, 2.0), None),
        cyl('TowerDoorArc', C_TMP, (TC.x, TC.y + 1.5, 2.0), 0.5, 0.8, None, axis='Y', seg=24)]
cut([tw], dcut)
door('Tower_Door', C_TOW, rot_matrix((TC.x + 0.5, TC.y + 1.22, 0), 0, 0, 180), 1.0, 2.0, True, 0.0, 0)
for k, (ang, z) in enumerate([(40, 3.3), (-30, 5.4), (120, 5.4), (75, 3.3)]):
    a = math.radians(ang)
    p = Vector((TC.x + 1.6 * math.cos(a), TC.y + 1.6 * math.sin(a), z))
    window(f'Tower_Win{k}', C_TOW, rot_matrix(p, 0, 0, ang + 90) @ Matrix.Translation((-0.25, 0, 0)),
           0.5, 0.75, True, 0.1)
cyl('Tower_Roof', C_ROOF, (TC.x, TC.y, 9.2), 2.0, 3.3, M_TILE, seg=32, r2=0.0, outline=0.03)
cyl('Tower_RoofRing', C_ROOF, (TC.x, TC.y, 7.6), 1.62, 0.15, M_STONE_D, seg=32)
cyl('Tower_Finial', C_ROOF, (TC.x, TC.y, 11.1), 0.03, 0.6, M_BRASS, seg=8)
sphere('Tower_FinialBall', C_ROOF, (TC.x, TC.y, 11.0), 0.09, M_BRASS)

# ================================================================ WATERWHEEL & DRIVETRAIN
# Колесо стоит в реке у западной стены кузни. Вал проходит сквозь стену и приводит:
#  1) кулачки -> подъёмный молот (Aufwerfhammer), 2) шестерня -> цевочное колесо -> точило.
AX_Y, AX_Z = -6.9, 1.1
WHEEL_X, WHEEL_R = -12.0, 2.2
rotor = grp('Axle_Rotor', C_MECH, Matrix.Translation((WHEEL_X, AX_Y, AX_Z)))
rot_parts = []
rot_parts.append(cyl('Axle_Main', C_MECH, ((-13.95 - 5.0) / 2, AX_Y, AX_Z), 0.14, 8.95, M_WOOD_D, axis='X', seg=8))
for x in (-12.42, -11.58):
    rot_parts.append(ring(f'Wheel_Rim{x}', C_MECH, (x, AX_Y, AX_Z), WHEEL_R, WHEEL_R - 0.22, 0.1, M_WOOD))
    for k in range(8):
        a = TAU * k / 8 + 0.2
        d = Vector((0, math.cos(a), math.sin(a)))
        rot_parts.append(beam(f'Wheel_Spoke{x}_{k}', C_MECH, Vector((x, AX_Y, AX_Z)) + d * 0.3,
                              Vector((x, AX_Y, AX_Z)) + d * (WHEEL_R - 0.15), 0.1, 0.12, M_WOOD, side=(1, 0, 0)))
rot_parts.append(cyl('Wheel_Hub', C_MECH, (WHEEL_X, AX_Y, AX_Z), 0.36, 1.0, M_WOOD_D, axis='X', seg=12))
for k in range(16):
    a = TAU * k / 16
    d = Vector((0, math.cos(a), math.sin(a)))
    rot_parts.append(beam(f'Wheel_Paddle{k}', C_MECH, Vector((WHEEL_X, AX_Y, AX_Z)) + d * 1.72,
                          Vector((WHEEL_X, AX_Y, AX_Z)) + d * 2.38, 0.92, 0.05, M_WOOD, side=(1, 0, 0)))
# зубчатое колесо на валу внутри кузни
GX = -8.3
rot_parts.append(cyl('Gear_Disc', C_MECH, (GX, AX_Y, AX_Z), 0.56, 0.12, M_WOOD, axis='X', seg=24))
for k in range(20):
    a = TAU * k / 20
    d = Vector((0, math.cos(a), math.sin(a)))
    rot_parts.append(beam(f'Gear_Tooth{k}', C_MECH, Vector((GX, AX_Y, AX_Z)) + d * 0.52,
                          Vector((GX, AX_Y, AX_Z)) + d * 0.68, 0.12, 0.07, M_WOOD_D, side=(1, 0, 0), outline=0.006))
# три кулачка поднимают рукоять молота
CAM_X = -5.6
rot_parts.append(cyl('Cam_Collar', C_MECH, (CAM_X, AX_Y, AX_Z), 0.2, 0.28, M_IRON, axis='X', seg=12))
for k in range(3):
    a = TAU * k / 3
    pts = []
    for dx in (-0.1, 0.1):
        for aa, rr in ((a - 0.45, 0.18), (a + 0.45, 0.18), (a - 0.12, 0.30), (a + 0.05, 0.31)):
            pts.append((CAM_X + dx, AX_Y + rr * math.cos(aa), AX_Z + rr * math.sin(aa)))
    rot_parts.append(hull(f'Cam{k}', C_MECH, pts, M_IRON, outline=0.008))
adopt(rotor, rot_parts, keep_world=True)
# опоры вала: на обеих подпорных стенках реки и стойка в кузне
for nm, x0, x1 in (('W', -14.0, -13.6), ('E', -10.4, -10.0)):
    box(f'Axle_Pier_{nm}', C_MECH, (x0, AX_Y - 0.35, 0.06), (x1, AX_Y + 0.35, AX_Z - 0.14), M_STONE, outline=0.02)
    box(f'Axle_Bearing_{nm}', C_MECH, (x0 - 0.02, AX_Y - 0.22, AX_Z - 0.16), (x1 + 0.02, AX_Y + 0.22, AX_Z + 0.2), M_IRON, outline=0.01)
box('Axle_Post_In', C_MECH, (-5.1, AX_Y - 0.15, 0), (-4.88, AX_Y + 0.15, AX_Z - 0.12), M_WOOD_D)
box('Axle_Bearing_In', C_MECH, (-5.12, AX_Y - 0.2, AX_Z - 0.16), (-4.86, AX_Y + 0.2, AX_Z + 0.18), M_IRON, outline=0.008)
box('Axle_WallBearing', C_MECH, (-9.1, AX_Y - 0.25, AX_Z - 0.25), (-8.55, AX_Y + 0.25, AX_Z - 0.14), M_IRON, outline=0.008)
# защитный кожух/ограждение колеса со стороны берега (чтобы никто не упал в реку)
for y in (-9.6, -4.2):
    box(f'Wheel_GuardPost{y}', C_MECH, (-9.95, y - 0.06, 0), (-9.83, y + 0.06, 1.1), M_WOOD_D)
beam('Wheel_GuardRail', C_MECH, (-9.89, -9.6, 1.0), (-9.89, -4.2, 1.0), 0.08, 0.08, M_WOOD)
beam('Wheel_GuardRail2', C_MECH, (-9.89, -9.6, 0.55), (-9.89, -4.2, 0.55), 0.08, 0.08, M_WOOD)

# цевочная шестерня + точило (вращается быстрее и в обратную сторону)
PIN_Y = AX_Y + 0.86
pinion = grp('Pinion_Rotor', C_MECH, Matrix.Translation((GX, PIN_Y, AX_Z)))
pp = [cyl('Pinion_Shaft', C_MECH, (-7.65, PIN_Y, AX_Z), 0.06, 1.9, M_IRON, axis='X', seg=10)]
for x in (GX - 0.08, GX + 0.08):
    pp.append(cyl(f'Pinion_Disc{x}', C_MECH, (x, PIN_Y, AX_Z), 0.28, 0.04, M_WOOD_D, axis='X', seg=16))
for k in range(8):
    a = TAU * k / 8
    pp.append(cyl(f'Pinion_Stave{k}', C_MECH, (GX, PIN_Y + 0.22 * math.cos(a), AX_Z + 0.22 * math.sin(a)),
                  0.03, 0.16, M_WOOD, axis='X', seg=8, outline=0.004))
pp.append(cyl('Grindstone', C_MECH, (-7.4, PIN_Y, AX_Z), 0.55, 0.22, M_GRIND, axis='X', seg=32))
adopt(pinion, pp, keep_world=True)
for x in (-8.55, -6.75):
    box(f'Pinion_Post{x}', C_MECH, (x - 0.05, PIN_Y - 0.1, 0), (x + 0.05, PIN_Y + 0.1, AX_Z - 0.06), M_WOOD_D, outline=0.008)
box('Grind_Trough', C_MECH, (-7.65, PIN_Y - 0.5, 0.22), (-7.15, PIN_Y + 0.5, 0.62), M_WOOD, outline=0.01)
box('Grind_TroughWater', C_MECH, (-7.6, PIN_Y - 0.45, 0.5), (-7.2, PIN_Y + 0.45, 0.58), M_WATER, outline=0)
for y in (PIN_Y - 0.4, PIN_Y + 0.4):
    box(f'Grind_TroughLeg{y:.1f}', C_MECH, (-7.6, y - 0.05, 0), (-7.2, y + 0.05, 0.22), M_WOOD_D, outline=0.006)

# подъёмный молот: ось качания у южной стены, кулачок поднимает рукоять над валом
HP = Vector((CAM_X, -7.45, 1.38))
hammer = grp('Hammer_Pivot', C_MECH, Matrix.Translation(HP))
hp = [beam('Hammer_Helve', C_MECH, (CAM_X, -7.58, HP.z), (CAM_X, -4.25, HP.z), 0.2, 0.2, M_WOOD_D),
      box('Hammer_Head', C_MECH, (CAM_X - 0.16, -4.62, 0.74), (CAM_X + 0.16, -4.28, 1.3), M_IRON, outline=0.012),
      cyl('Hammer_Trunnion', C_MECH, HP, 0.07, 0.6, M_IRON, axis='X', seg=10)]
adopt(hammer, hp, keep_world=True)
for dx in (-0.25, 0.25):
    box(f'Hammer_Cheek{dx}', C_MECH, (CAM_X + dx - 0.06, -7.58, 0), (CAM_X + dx + 0.06, -7.3, 1.62), M_WOOD_D)
box('Hammer_AnvilBase', C_MECH, (CAM_X - 0.42, -4.95, 0), (CAM_X + 0.42, -3.95, 0.3), M_STONE_D, outline=0.012)
box('Hammer_Anvil', C_MECH, (CAM_X - 0.2, -4.68, 0.3), (CAM_X + 0.2, -4.22, 0.56), M_IRON, outline=0.01)

# --- анимация механизма (24 fps; 1 оборот колеса = 120 кадров ≈ 12 об/мин)
def anim_linear(obj, path, idx, pairs, cyc=True):
    for f, v in pairs:
        getattr(obj, path)[idx] = v
        obj.keyframe_insert(path, index=idx, frame=f)
    for fc in obj.animation_data.action.fcurves:
        for k in fc.keyframe_points:
            k.interpolation = 'LINEAR'
        if cyc and not fc.modifiers:
            fc.modifiers.new('CYCLES')

REV = 120
GEAR_RATIO = (0.68 + 0.52) / 2 / 0.22
anim_linear(rotor, 'rotation_euler', 0, [(1, 0.0), (1 + REV, -TAU)])
anim_linear(pinion, 'rotation_euler', 0, [(1, 0.0), (1 + REV, TAU * GEAR_RATIO)])
LIFT = 0.25
per = REV // 3
anim_linear(hammer, 'rotation_euler', 0,
            [(1, 0.0), (1 + int(per * 0.65), LIFT), (1 + int(per * 0.72), 0.0), (1 + per, 0.0)])

# ================================================================ YARD (Hof)
box('Yard_Gravel', C_YARD, (-9.6, 2.0, -0.02), (11.85, 13.85, 0.02), M_GRAVEL, outline=0)
box('Yard_Gravel2', C_YARD, (-2.0, -1.0, -0.02), (11.85, 2.0, 0.02), M_GRAVEL, outline=0)
fence('Fence_River', C_YARD, [(-9.7, 2.1), (-9.7, 13.9), (3.0, 13.9)])
fence('Fence_North', C_YARD, [(6.0, 13.9), (11.9, 13.9), (11.9, 7.4)])
fence('Fence_East', C_YARD, [(11.9, 6.0), (11.9, -0.9), (10.35, -0.9)])
# ворота для повозки (распахнуты во двор) и калитка в переулок
for nm, hx, sgn in (('L', 3.0, 1), ('R', 6.0, -1)):
    g = grp(f'Gate_{nm}', C_YARD, rot_matrix((hx, 13.9, 0), 0, 0, -sgn * 105 if sgn > 0 else 105))
    parts = []
    for z in (0.3, 0.75, 1.2):
        parts.append(box(f'Gate_{nm}_Rail{z}', C_YARD, (0, -0.04, z - 0.06), (sgn * 1.45, 0.04, z + 0.06), M_WOOD, outline=0.008))
    parts.append(beam(f'Gate_{nm}_Brace', C_YARD, (0.1 * sgn, 0, 0.3), (1.35 * sgn, 0, 1.2), 0.06, 0.1, M_WOOD_D, outline=0.008))
    adopt(g, parts)
    box(f'Gate_{nm}_Post', C_YARD, (hx - 0.1, 13.8, 0), (hx + 0.1, 14.0, 1.6), M_WOOD_D)
g = grp('Wicket', C_YARD, rot_matrix((11.9, 6.0, 0), 0, 0, 70))
adopt(g, [box(f'Wicket_Board{z}', C_YARD, (-0.04, 0, z - 0.06), (0.04, 1.35, z + 0.06), M_WOOD, outline=0.008)
          for z in (0.3, 0.7, 1.0)])

# угольный навес (уголь — топливо для горна), ближе всего к двери кузни
for x in (-8.8, -4.6):
    for y, h in ((9.0, 2.7), (12.8, 2.1)):
        box(f'Shed_Post{x}{y}', C_YARD, (x - 0.1, y - 0.1, 0), (x + 0.1, y + 0.1, h), M_WOOD_D)
beam('Shed_Roof', C_YARD, (-6.7, 8.5, 2.85), (-6.7, 13.25, 2.2), 4.9, 0.12, M_PLANK, side=(1, 0, 0), outline=0.02)
box('Shed_BackWall', C_YARD, (-8.9, 12.85, 0), (-4.5, 12.98, 2.05), M_WOOD, outline=0.015)
for k, (x, y, s) in enumerate([(-7.6, 11.6, 1.0), (-5.8, 11.9, 0.8), (-6.8, 10.6, 0.6)]):
    sphere(f'Shed_Coal{k}', C_YARD, (x, y, 0), 1.0 * s, M_COAL, (1.0, 0.9, 0.5), sub=2, outline=0.01)
for k, (x, y) in enumerate([(-5.2, 10.4), (-5.7, 10.8), (-8.3, 9.6)]):
    sphere(f'Shed_Sack{k}', C_YARD, (x, y, 0.3), 0.32, M_SACK, (1, 0.8, 1.1), outline=0.01)
# стеллаж с железными прутками и куча руды
for x in (-2.9, -0.7):
    box(f'Ore_RackPost{x}', C_YARD, (x - 0.07, 10.6, 0), (x + 0.07, 11.2, 1.5), M_WOOD_D)
for z in (0.5, 0.95, 1.4):
    beam(f'Ore_RackArm{z}', C_YARD, (-3.0, 10.9, z), (-0.6, 10.9, z), 0.6, 0.06, M_WOOD, side=(0, 1, 0))
    for k in range(6):
        y = 10.68 + k * 0.09
        beam(f'Ore_Bar{z}_{k}', C_YARD, (-3.1, y, z + 0.05), (-0.5, y, z + 0.05), 0.05, 0.05, M_IRON, outline=0.003)
for k in range(5):
    sphere(f'Ore_Pile{k}', C_YARD, (-1.6 + RND.uniform(-0.6, 0.6), 12.3 + RND.uniform(-0.3, 0.3), 0.05),
           0.35, M_ORE, (1, 1, 0.7), sub=1, outline=0.01)
# колодец с ручной помпой: вода для закалочной ванны и точила
cyl('Well_Ring', C_YARD, (3.2, 6.0, 0.4), 0.75, 0.8, M_STONE_D, seg=20)
cyl('Well_Water', C_YARD, (3.2, 6.0, 0.81), 0.6, 0.02, M_WATER, seg=20, outline=0)
for x in (2.55, 3.85):
    box(f'Well_Post{x}', C_YARD, (x - 0.07, 5.93, 0.8), (x + 0.07, 6.07, 2.0), M_WOOD_D)
cyl('Well_Roller', C_YARD, (3.2, 6.0, 1.75), 0.08, 1.3, M_WOOD, axis='X', seg=10)
hull('Well_Roof', C_YARD, [(2.4, 5.3, 2.0), (4.0, 5.3, 2.0), (2.4, 6.7, 2.0), (4.0, 6.7, 2.0),
                           (2.4, 6.0, 2.5), (4.0, 6.0, 2.5)], M_TILE, outline=0.015)
barrel('Well_Bucket', C_YARD, 3.2, 5.05, 0, 0.18, 0.3, water=True)
# поленница под навесом (растопка) и колода с топором
for row in range(4):
    for k in range(10 - row):
        x = 8.4 + k * 0.3 + row * 0.15
        cyl(f'Wood_Log{row}_{k}', C_YARD, (x, 2.9, 0.15 + row * 0.27), 0.14, 0.95, M_WOOD, axis='Y', seg=10, outline=0.006)
hull('Wood_Roof', C_YARD, [(8.1, 2.2, 1.6), (11.6, 2.2, 1.6), (8.1, 3.6, 1.35), (11.6, 3.6, 1.35),
                           (8.1, 2.2, 1.7), (11.6, 2.2, 1.7)], M_PLANK, outline=0.015)
for x in (8.1, 11.6):
    box(f'Wood_Post{x}', C_YARD, (x - 0.06, 2.15, 0), (x + 0.06, 2.27, 1.6), M_WOOD_D)
cyl('Chop_Block', C_YARD, (9.6, 4.6, 0.3), 0.32, 0.6, M_WOOD_D, seg=14)
beam('Chop_AxeHandle', C_YARD, (9.6, 4.55, 0.62), (9.8, 4.2, 1.05), 0.04, 0.04, M_WOOD, outline=0.004)
# телега поставщика у ворот
cart = grp('Supply_Cart', C_YARD, rot_matrix((4.5, 10.9, 0)))
cp = [box('Cart_Bed', C_YARD, (-0.75, -1.1, 0.62), (0.75, 1.1, 0.72), M_PLANK, outline=0.012)]
for sx in (-0.75, 0.75):
    cp.append(box(f'Cart_Side{sx}', C_YARD, (sx - 0.04, -1.1, 0.72), (sx + 0.04, 1.1, 1.05), M_WOOD, outline=0.01))
    cp.append(ring(f'Cart_Wheel{sx}', C_YARD, (sx * 1.18, 0.0, 0.52), 0.52, 0.44, 0.08, M_WOOD_D, axis='X', seg=20))
    for k in range(6):
        a = TAU * k / 6
        cp.append(beam(f'Cart_Spoke{sx}{k}', C_YARD, (sx * 1.18, 0, 0.52),
                       (sx * 1.18, 0.46 * math.cos(a), 0.52 + 0.46 * math.sin(a)), 0.04, 0.05, M_WOOD, outline=0.004))
    cp.append(beam(f'Cart_Shaft{sx}', C_YARD, (sx * 0.5, 1.0, 0.68), (sx * 0.45, 2.7, 0.5), 0.07, 0.07, M_WOOD_D))
cp.append(cyl('Cart_Axle', C_YARD, (0, 0, 0.52), 0.05, 2.5, M_IRON, axis='X', seg=8))
for k, (x, y) in enumerate([(-0.4, -0.6), (0.35, -0.5), (0.0, 0.3), (-0.35, 0.7)]):
    cp.append(sphere(f'Cart_Sack{k}', C_YARD, (x, y, 0.95), 0.3, M_SACK, (1, 0.75, 0.9), outline=0.01))
adopt(cart, cp)
# скамейка у башни, бочки
box('Bench_Yard_Seat', C_YARD, (4.6, 2.3, 0.42), (5.7, 2.75, 0.5), M_WOOD)
for x in (4.7, 5.6):
    box(f'Bench_Yard_Leg{x}', C_YARD, (x - 0.05, 2.35, 0), (x + 0.05, 2.7, 0.42), M_WOOD_D)
barrel('Yard_Barrel1', C_YARD, 0.6, -0.6, 0, 0.32, 0.85)
barrel('Yard_Barrel2', C_YARD, 1.4, -0.6, 0, 0.32, 0.85)
lantern('Yard_DoorLantern', C_YARD, (-1.75, -0.95, 2.55))

# ================================================================ PLACEHOLDERS
# Деревья и соседние дома — только серые заглушки (PH_*), их потом заменят.
def ph_tree(name, x, y, h=6.0, r=2.2, tall=False):
    cyl(name + '_Trunk', C_PH, (x, y, h * 0.18), 0.22, h * 0.36, M_PH, seg=8, outline=0)
    if tall:
        cyl(name + '_Crown', C_PH, (x, y, h * 0.62), r * 0.45, h * 0.8, M_PH, seg=12, r2=0.05, outline=0)
    else:
        sphere(name + '_Crown', C_PH, (x, y, h * 0.62), r, M_PH, (1, 1, 0.9), sub=1)


def ph_house(name, x0, y0, x1, y1, h=5.0, rise=3.0):
    box(name, C_PH, (x0, y0, 0), (x1, y1, h), M_PH, outline=0)
    xm = (x0 + x1) / 2
    hull(name + '_Roof', C_PH, [(x0 - 0.3, y0 - 0.3, h), (x1 + 0.3, y0 - 0.3, h), (x0 - 0.3, y1 + 0.3, h),
                                (x1 + 0.3, y1 + 0.3, h), (xm, y0 - 0.3, h + rise), (xm, y1 + 0.3, h + rise)],
         M_PH, outline=0)

for k, (x, y, h, r, tall) in enumerate([(-20, 6, 6, 2.2, False), (-22, -3, 7, 2.5, False), (-19, 17, 6, 2, False),
                                        (0, 22, 6.5, 2.4, False), (8, 23, 7, 2.6, False), (19, 10, 6, 2.2, False),
                                        (22, 0, 7, 2.4, False), (20, 22, 6, 2.2, False), (-6, 24, 6, 2.2, False),
                                        (10, 9.5, 4.0, 1.6, False), (-24, -9, 9, 2.4, True), (-18, 2, 10, 2.4, True),
                                        (24, -6, 9, 2.4, True), (-3.5, 19.5, 9, 2.4, True)]):
    ph_tree(f'PH_Tree{k:02d}', x, y, h, r, tall)
for k, (x0, y0, x1, y1) in enumerate([(-6, -24, 2, -17.5), (5, -23, 13, -17.5), (17, -24, 25, -17.5),
                                      (-30, -8, -19, -1), (-29, 4, -20, 12), (20, 13, 28, 20)]):
    ph_house(f'PH_House{k}', x0, y0, x1, y1)
cyl('PH_BellTower', C_PH, (-6, 32, 9), 2.0, 18, M_PH, seg=16, outline=0)

# ================================================================ NAVIGATION (маршруты людей)
def poly_curve(name, c, pts, mat, bevel=0.1, cyclic=False):
    cu = bpy.data.curves.new(name, 'CURVE')
    cu.dimensions = '3D'
    cu.bevel_depth = bevel
    cu.bevel_resolution = 1
    cu.use_path = True
    sp = cu.splines.new('POLY')
    sp.points.add(len(pts) - 1)
    for p, (x, y, z) in zip(sp.points, pts):
        p.co = (x, y, z, 1)
    sp.use_cyclic_u = cyclic
    cu.materials.append(mat)
    return new_obj(name, cu, c)


def arrows(name, c, pts, mat, cyclic=False, every=2.5):
    seq = pts + ([pts[0]] if cyclic else [])
    k = 0
    for a, b in zip(seq[:-1], seq[1:]):
        a, b = Vector(a), Vector(b)
        d = b - a
        n = int(d.length // every)
        for j in range(max(1, n)):
            if d.length < 0.9:
                break
            p = a + d * ((j + 0.5) / max(1, n))
            M = Matrix.Translation(p + Vector((0, 0, 0.02))) @ frame_from(d).to_4x4()
            cyl(f'{name}_Arrow{k}', c, (0, 0, 0), 0.22, 0.45, mat, axis='X', seg=10, r2=0.0, outline=0, M=M)
            k += 1

Z_OUT, Z_SHOP, Z_WS, Z_BR = 0.1, 0.36, 0.12, 0.3
ROUTES = {
    # Покупатель: по улице (через мост) -> крыльцо -> витрины -> прилавок -> обратно на улицу
    'customer': dict(cyclic=False, pts=[
        (-32, -11.3, Z_OUT), (-14.6, -11.3, Z_OUT), (-14.2, -11.3, Z_BR), (-9.8, -11.3, Z_BR), (-9.4, -11.3, Z_OUT),
        (1.8, -10.6, Z_OUT), (3.0, -9.3, Z_OUT), (3.0, -8.35, 0.22), (3.0, -7.55, Z_SHOP),
        (0.4, -6.3, Z_SHOP), (1.6, -4.5, Z_SHOP), (3.0, -4.3, Z_SHOP), (5.4, -4.5, Z_SHOP),
        (6.2, -5.6, Z_SHOP), (6.2, -6.9, Z_SHOP), (3.6, -7.5, Z_SHOP), (3.2, -8.35, 0.22),
        (3.6, -9.3, Z_OUT), (6.0, -10.7, Z_OUT), (32, -10.9, Z_OUT)]),
    # Кузнец, рабочий цикл в кузне: мехи -> горн -> наковальня -> закалка -> молот -> точило -> верстак
    'smith_work': dict(cyclic=True, pts=[
        (-7.9, -0.25, Z_WS), (-6.0, -0.35, Z_WS), (-6.3, -1.1, Z_WS), (-5.4, -1.95, Z_WS),
        (-3.3, 0.1, Z_WS), (-4.5, -3.3, Z_WS), (-6.3, -3.55, Z_WS), (-7.4, -4.75, Z_WS), (-7.4, -3.1, Z_WS)]),
    # Кузнец: кузня <-> прилавок (через внутренний проём)
    'smith_shop': dict(cyclic=False, pts=[
        (-5.4, -1.95, Z_WS), (-2.9, -2.1, Z_WS), (-2.2, -2.1, 0.22), (-1.2, -2.2, Z_SHOP),
        (2.0, -2.6, Z_SHOP), (3.0, -2.85, Z_SHOP)]),
    # Кузнец: двор — уголь, железо, вода, дрова, чёрный ход лавки
    'smith_yard': dict(cyclic=False, pts=[
        (-3.3, 0.1, Z_WS), (-3.0, -0.3, Z_WS), (-1.6, -0.3, Z_OUT), (-0.8, 1.0, Z_OUT), (-1.3, 5.0, Z_OUT),
        (-4.2, 7.9, Z_OUT), (-6.7, 8.4, Z_OUT), (-4.0, 9.6, Z_OUT), (-1.8, 9.95, Z_OUT), (1.9, 7.0, Z_OUT),
        (2.1, 5.2, Z_OUT), (6.5, 4.0, Z_OUT), (9.0, 4.0, Z_OUT), (7.0, 1.4, Z_OUT), (6.0, 0.2, Z_OUT),
        (6.0, -0.7, 0.22), (6.0, -1.7, Z_SHOP), (4.5, -2.6, Z_SHOP)]),
    # Семья кузнеца: жилой этаж через башню, выход во двор и к калитке в переулок
    'family': dict(cyclic=False, pts=[
        (8.9, 1.25, Z_OUT), (8.9, 2.0, Z_OUT), (10.5, 4.8, Z_OUT), (11.9, 6.7, Z_OUT), (14.0, 6.7, Z_OUT),
        (14.0, -9.0, Z_OUT), (13.0, -10.6, Z_OUT)]),
    # Поставщик угля/железа: переулок -> задние ворота -> разгрузка у навеса и стеллажа -> обратно
    'supplier': dict(cyclic=False, pts=[
        (15.0, -12.5, Z_OUT), (14.1, -9.0, Z_OUT), (14.1, 15.9, Z_OUT), (4.0, 15.9, Z_OUT), (3.3, 14.6, Z_OUT),
        (3.3, 13.9, Z_OUT), (3.2, 12.0, Z_OUT), (2.6, 9.3, Z_OUT), (-4.0, 8.4, Z_OUT), (-6.7, 8.4, Z_OUT),
        (-1.8, 9.95, Z_OUT), (0.2, 10.0, Z_OUT), (3.0, 12.4, Z_OUT), (3.3, 13.9, Z_OUT), (3.6, 14.8, Z_OUT),
        (5.0, 16.3, Z_OUT), (18.0, 16.3, Z_OUT)]),
    # Прохожие: по улице, мимо витрины и через мост
    'passer': dict(cyclic=False, pts=[
        (34, -12.9, Z_OUT), (-9.4, -12.9, Z_OUT), (-9.8, -12.9, Z_BR), (-14.2, -12.9, Z_BR),
        (-14.6, -12.9, Z_OUT), (-34, -12.9, Z_OUT)]),
}
ROUTE_COLOR = {'customer': 'customer', 'smith_work': 'smith', 'smith_shop': 'smith', 'smith_yard': 'smith',
               'family': 'family', 'supplier': 'supplier', 'passer': 'passer'}
route_objs = {}
for rn, rd in ROUTES.items():
    mat = M_NAV[ROUTE_COLOR[rn]]
    route_objs[rn] = poly_curve(f'NAV_Route_{rn}', C_NAV_R, rd['pts'], mat, cyclic=rd['cyclic'])
    arrows(f'NAV_Route_{rn}', C_NAV_R, rd['pts'], mat, rd['cyclic'])

# направление течения реки
for k, y in enumerate((14, 6, -2, -16, -24)):
    M = Matrix.Translation((-12, y, -0.3)) @ frame_from(Vector((0, -1, 0))).to_4x4()
    cyl(f'NAV_RiverFlow{k}', C_NAV_R, (0, 0, 0), 0.5, 1.2, M_NAV['customer'], axis='X', seg=12, r2=0.0, outline=0, M=M)

# точки интереса (станции), к которым привязываются ИИ-агенты
WAYPOINTS = {
    'street_west': ((-32, -11.3, 0), 'public', 'спавн/выход прохожих и покупателей с запада (через мост)'),
    'street_east': ((32, -10.9, 0), 'public', 'спавн/выход с востока'),
    'shop_entrance': ((3.0, -8.35, 0.16), 'public', 'крыльцо и главная дверь лавки'),
    'shop_showcase_w': ((0.4, -6.3, FLOOR_SHOP), 'public', 'витрина у западной стены'),
    'shop_showcase_e': ((6.2, -6.0, FLOOR_SHOP), 'public', 'витрина у восточной стены + островная'),
    'shop_counter_customer': ((3.0, -4.3, FLOOR_SHOP), 'public', 'покупатель у прилавка'),
    'shop_counter_smith': ((3.0, -2.85, FLOOR_SHOP), 'staff', 'кузнец за прилавком'),
    'shop_counter_gate': ((6.8, -3.6, FLOOR_SHOP), 'staff', 'откидная доска прилавка (только персонал)'),
    'door_shop_workshop': ((-2.1, -2.1, 0.2), 'staff', 'проём лавка <-> кузня'),
    'door_shop_back': ((6.0, -1.0, 0.2), 'staff', 'чёрный ход лавки во двор'),
    'door_workshop_yard': ((-2.0, -0.3, 0.05), 'staff', 'дверь кузни во двор'),
    'forge': ((-6.0, -0.35, F_WS), 'staff', 'горн'),
    'bellows': ((-7.9, -0.25, F_WS), 'staff', 'мехи (ручной рычаг)'),
    'anvil': ((-5.4, -1.95, F_WS), 'staff', 'наковальня'),
    'quench': ((-3.3, 0.1, F_WS), 'staff', 'закалочная ванна'),
    'trip_hammer': ((-4.5, -3.3, F_WS), 'staff', 'подъёмный молот от колеса'),
    'grindstone': ((-7.4, -4.75, F_WS), 'staff', 'точило от колеса'),
    'workbench': ((-7.4, -3.1, F_WS), 'staff', 'верстак, тиски, клещи'),
    'coal_shed': ((-6.7, 8.4, 0), 'staff', 'угольный навес'),
    'iron_rack': ((-1.8, 9.95, 0), 'staff', 'стеллаж с прутками, руда'),
    'well': ((2.1, 5.2, 0), 'staff', 'колодец'),
    'woodpile': ((9.0, 4.0, 0), 'staff', 'поленница, колода'),
    'tower_door': ((8.9, 1.25, 0), 'staff', 'вход в жилую башню (лестница наверх)'),
    'yard_gate': ((4.5, 13.9, 0), 'service', 'задние ворота для телеги'),
    'yard_wicket': ((11.9, 6.7, 0), 'service', 'калитка в переулок'),
    'cart_stop': ((4.5, 10.9, 0), 'service', 'стоянка телеги поставщика'),
    'sluice_gate': ((-12.0, 3.0, 1.6), 'staff', 'шлюз: поднять/опустить щит = пустить/остановить колесо'),
}
for nm, (p, zone, desc) in WAYPOINTS.items():
    e = bpy.data.objects.new(f'NAV_WP_{nm}', None)
    C_NAV_W.objects.link(e)
    e.empty_display_type = 'SINGLE_ARROW'
    e.empty_display_size = 0.8
    e.location = p
    e['zone'] = zone
    e['desc'] = desc

# зоны проходимости (мягкий navmesh): public / staff / service
ZONES = [
    ('public', 'Street', (-40, -14, 0.06), (40, -10, 0.08)),
    ('public', 'Forecourt', (-10, -10, 0.06), (12, -8.0, 0.08)),
    ('public', 'ShopFloor', (-1.7, -7.7, FLOOR_SHOP + 0.01), (7.7, -3.97, FLOOR_SHOP + 0.03)),
    ('staff', 'ShopBehindCounter', (-1.7, -3.23, FLOOR_SHOP + 0.01), (7.7, -1.3, FLOOR_SHOP + 0.03)),
    ('staff', 'Workshop', (-8.6, -7.6, F_WS + 0.01), (-2.0, 1.6, F_WS + 0.03)),
    ('staff', 'Yard', (-9.6, -1.0, 0.03), (11.85, 13.85, 0.05)),
    ('service', 'LaneBack', (-9.8, 14.1, 0.04), (16, 17.9, 0.06)),
    ('service', 'LaneEast', (12.1, -10, 0.04), (16, 14.1, 0.06)),
]
for zone, nm, mn, mx in ZONES:
    o = box(f'NAV_Zone_{zone}_{nm}', C_NAV_Z, mn, mx, M_ZONE[zone], outline=0)
    o.visible_shadow = False

LABELS = [('УЛИЦА', (22, -12, 6.0), 1.2), ('РЕКА', (-12, 10, 6.0), 1.2), ('ЛАВКА', (3, -5.5, 6.0), 1.0), ('КУЗНЯ', (-5.5, -2.5, 8.6), 1.0), ('ДВОР', (2.5, 8, 6.0), 1.2),
          ('БАШНЯ', (8.9, 0, 11.5), 0.6), ('ЗАДНИЙ ПРОЕЗД', (-2, 16, 6.0), 0.9), ('ПЕРЕУЛОК', (14.0, 2, 6.0), 0.8),
          ('КОЛЕСО', (-12, -6.9, 6.0), 0.7), ('МОСТ', (-12, -15.2, 6.0), 0.7), ('ШЛЮЗ', (-12, 4.2, 6.0), 0.6)]
for k, (t, p, s) in enumerate(LABELS):
    o = text(f'NAV_Label{k}', C_NAV_L, t, p, s, M_LABEL, rot=(0, 0, 90) if t in ('ПЕРЕУЛОК', 'РЕКА') else (0, 0, 0))

# ================================================================ CHARACTERS (заглушки + анимация по маршрутам)
CHR_MAT = {'smith': toon('CHR_Smith', (0.62, 0.22, 0.2)), 'customer': toon('CHR_Customer', (0.25, 0.42, 0.78)),
           'supplier': toon('CHR_Supplier', (0.86, 0.55, 0.18)), 'passer': toon('CHR_Passer', (0.55, 0.6, 0.55))}
M_SKIN = toon('CHR_Skin', (0.98, 0.82, 0.70))


def character(name, kind, route, f0, f1, cycles=1):
    e = bpy.data.objects.new(name, None)
    C_CHR.objects.link(e)
    parts = [cyl(name + '_Body', C_CHR, (0, 0, 0.75), 0.22, 1.1, CHR_MAT[kind], seg=16, r2=0.17),
             sphere(name + '_Head', C_CHR, (0, 0, 1.52), 0.2, M_SKIN, outline=0.01),
             box(name + '_Nose', C_CHR, (-0.05, 0.15, 1.45), (0.05, 0.27, 1.55), M_SKIN, outline=0.005)]
    if kind == 'smith':
        parts.append(box(name + '_Apron', C_CHR, (-0.17, 0.12, 0.45), (0.17, 0.2, 1.15), M_LEATHER, outline=0.006))
    adopt(e, parts)
    con = e.constraints.new('FOLLOW_PATH')
    con.name = 'Follow'
    con.target = route_objs[route]
    con.use_curve_follow = True
    con.use_fixed_location = True
    con.forward_axis = 'FORWARD_Y'
    con.up_axis = 'UP_Z'
    dp = 'constraints["Follow"].offset_factor'
    con.offset_factor = 0.0
    e.keyframe_insert(dp, frame=f0)
    con.offset_factor = 1.0
    e.keyframe_insert(dp, frame=f0 + (f1 - f0) // cycles)
    for fc in e.animation_data.action.fcurves:
        for k in fc.keyframe_points:
            k.interpolation = 'LINEAR'
        if cycles > 1:
            fc.modifiers.new('CYCLES')
    return e

character('PH_Char_Smith', 'smith', 'smith_work', 1, 481, cycles=2)
character('PH_Char_Customer', 'customer', 'customer', 1, 481)
character('PH_Char_Supplier', 'supplier', 'supplier', 1, 481)
character('PH_Char_Passerby', 'passer', 'passer', 1, 481)

# ================================================================ OUTLINES (inverted hull)
for o in list(scene.objects):
    if o.type == 'MESH' and o.get('outline', 0) > 0:
        n = len(o.data.materials)
        if n == 0:
            o.data.materials.append(M_PH)
            n = 1
        for _ in range(n):
            o.data.materials.append(M_OUT)
        m = o.modifiers.new('Outline', 'SOLIDIFY')
        m.thickness = o['outline']
        m.offset = 1.0
        m.use_flip_normals = True
        m.use_rim = False
        m.material_offset = n

bpy.data.collections.remove(C_TMP)

# ================================================================ WORLD / LIGHT / CAMERAS
world = bpy.data.worlds.new('SunsetSky')
scene.world = world
nt, N, L = _nt(world)
tc = N.new('ShaderNodeTexCoord')
sep = N.new('ShaderNodeSeparateXYZ')
L.new(tc.outputs['Generated'], sep.inputs[0])
rp = N.new('ShaderNodeValToRGB')
cr = rp.color_ramp
cr.elements[0].position = 0.0; cr.elements[0].color = (*lin((1.0, 0.80, 0.62)), 1)
cr.elements[1].position = 0.55; cr.elements[1].color = (*lin((0.45, 0.66, 0.95)), 1)
e = cr.elements.new(0.16); e.color = (*lin((1.0, 0.70, 0.62)), 1)
L.new(sep.outputs['Z'], rp.inputs[0])
bg = N.new('ShaderNodeBackground')
bg.inputs['Strength'].default_value = 1.0
L.new(rp.outputs[0], bg.inputs['Color'])
out = N.new('ShaderNodeOutputWorld')
L.new(bg.outputs[0], out.inputs['Surface'])

sun_d = bpy.data.lights.new('Sun', 'SUN')
sun_d.energy = 4.0
sun_d.angle = math.radians(1.5)
sun_d.color = (1.0, 0.9, 0.75)
sun = new_obj('Sun', sun_d, C_LC)
sun.rotation_euler = (math.radians(58), 0, math.radians(-40))


def camera(name, loc, target, lens=35, ortho=None):
    cd = bpy.data.cameras.new(name)
    cd.lens = lens
    cd.clip_end = 400
    if ortho:
        cd.type = 'ORTHO'
        cd.ortho_scale = ortho
    o = new_obj(name, cd, C_LC)
    o.location = loc
    o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    return o

CAMS = {
    'hero': camera('CAM_Hero', (12.8, -16.6, 2.4), (-1.0, -4.0, 4.0), 22),
    'wheel': camera('CAM_Wheel', (-19.5, -16.5, 2.4), (-11.2, -6.5, 1.6), 30),
    'yard': camera('CAM_Yard', (13.5, 18.5, 6.5), (0.5, 4.5, 1.0), 24),
    'shop_interior': camera('CAM_ShopInterior', (6.2, -7.25, 1.85), (1.6, -2.0, 1.25), 16),
    'forge_interior': camera('CAM_ForgeInterior', (-2.75, -7.1, 2.3), (-6.6, -0.6, 0.9), 15),
    'iso_cutaway': camera('CAM_IsoCutaway', (32, -34, 38), (0.5, -0.5, 0), 35, ortho=46),
    'plan_routes': camera('CAM_PlanRoutes', (1.0, 1.5, 60), (1.0, 1.5, 0), 35, ortho=60),
}
scene.camera = CAMS['hero']

# ================================================================ RENDER SETTINGS
scene.render.engine = 'BLENDER_EEVEE_NEXT'
scene.eevee.taa_render_samples = 8 if FAST else 24
scene.view_settings.view_transform = 'Standard'
scene.view_settings.look = 'None'
scene.render.resolution_x = 1600
scene.render.resolution_y = 900
scene.render.resolution_percentage = 50 if FAST else 100
scene.render.film_transparent = False
# лёгкое свечение огня и фонарей
scene.use_nodes = True
cnt = scene.node_tree
for n in list(cnt.nodes):
    cnt.nodes.remove(n)
rl = cnt.nodes.new('CompositorNodeRLayers')
gl = cnt.nodes.new('CompositorNodeGlare')
gl.glare_type = 'FOG_GLOW'
gl.threshold = 1.2
gl.size = 7
comp = cnt.nodes.new('CompositorNodeComposite')
cnt.links.new(rl.outputs['Image'], gl.inputs['Image'])
cnt.links.new(gl.outputs['Image'], comp.inputs['Image'])

scene.frame_set(150)

# ================================================================ EXPORT nav graph
nav = {'units': 'meters, Z up, X east, Y north', 'frame_rate': 24,
       'routes': {}, 'waypoints': {}, 'zones': []}
for rn, rd in ROUTES.items():
    nav['routes'][rn] = {'role': ROUTE_COLOR[rn], 'cyclic': rd['cyclic'], 'points': [list(p) for p in rd['pts']]}
for nm, (p, zone, desc) in WAYPOINTS.items():
    nav['waypoints'][nm] = {'pos': list(p), 'zone': zone, 'desc': desc}
for zone, nm, mn, mx in ZONES:
    nav['zones'].append({'name': nm, 'access': zone, 'min': list(mn), 'max': list(mx)})
nav['access_rules'] = {
    'public': 'все: покупатели, прохожие; в лавке только до прилавка',
    'staff': 'кузнец и семья; покупатели не заходят за прилавок, в кузню и во двор',
    'service': 'поставщики с телегой; во двор только через задние ворота',
}
with open(os.path.join(HERE, 'nav_graph.json'), 'w', encoding='utf-8') as f:
    json.dump(nav, f, ensure_ascii=False, indent=1)

blend_path = os.path.join(HERE, 'blacksmith_shop.blend')
bpy.ops.wm.save_as_mainfile(filepath=blend_path, compress=True)
print('SAVED', blend_path, 'objects:', len(scene.objects))

# ================================================================ RENDERS
def set_hidden(colls, hidden):
    for c in colls:
        c.hide_render = hidden

if DO_RENDER:
    outdir = os.path.join(HERE, 'renders')
    os.makedirs(outdir, exist_ok=True)
    only = [a.split('=', 1)[1] for a in ARGV if a.startswith('--only=')]
    for key, cam in CAMS.items():
        if only and key not in only[0].split(','):
            continue
        cut_view = key in ('iso_cutaway', 'plan_routes')
        set_hidden([C_NAV], not cut_view)
        set_hidden([C_ROOF, C_SHOP_UP, C_PH], cut_view)
        C_NAV_L.hide_render = key != 'plan_routes'
        scene.camera = cam
        scene.render.filepath = os.path.join(outdir, f'{key}.png')
        bpy.ops.render.render(write_still=True)
        print('RENDERED', key)
    set_hidden([C_NAV], False)
    set_hidden([C_ROOF, C_SHOP_UP, C_PH], False)
    scene.camera = CAMS['hero']
