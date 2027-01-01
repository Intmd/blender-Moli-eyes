"""Per-object, per-material jelly binding using a single reversible modifier."""
import bpy
from . import motion, regions
from .graph import Graph, connect


TAG = 'jelly_material_controller'


def bindings(obj):
    if not obj or obj.type!='MESH':
        return
    for mod in obj.modifiers:
        if mod.type=='NODES' and mod.node_group:
            ctrl = mod.node_group.get(TAG)
            if ctrl and ctrl.get('cache') and ctrl.get('face')==obj:
                yield mod, ctrl


def bound(obj, material):
    if material:
        for mod, ctrl in bindings(obj):
            if ctrl.get('iris')==material:
                return ctrl
            if any(ctrl.get('glint'+str(i))==material for i in range(ctrl['glint_count'])):
                return ctrl
    return None


def material_mask(g, obj, materials, label):
    mask = None
    for mat in materials:
        slots = [i for i,s in enumerate(obj.material_slots) if s.material==mat]
        if any(obj.material_slots[i].link=='OBJECT' for i in slots):
            index = g.node('GeometryNodeInputMaterialIndex',label+' · 槽位').outputs[0]
            targets = [g.op('COMPARE',index,i,.1,label=mat.name) for i in slots]
        else:
            n = g.node('GeometryNodeMaterialSelection',label+' · '+mat.name)
            n.inputs['Material'].default_value = mat
            targets = [n.outputs[0]]
        for out in targets:
            mask = out if mask is None else g.op('MAXIMUM',mask,out,label=label)
    return mask


def blink_gate(g, obj):
    keys = obj.data.shape_keys
    if keys is None:
        return 1.0
    channels = [k for k in keys.key_blocks if regions.normalized(k.name) in
                {'まばたき','笑い','笑い2','瞳小','恐ろしい子!','blink','eyeblink','眨眼','闭眼','両目閉じ'}]
    if not channels:
        return 1.0
    variables = {'key'+str(i):(keys,k.path_from_id('value')) for i,k in enumerate(channels[:12])}
    blink = motion.value_node(g,'闭眼保护','min(1,'+'+'.join(variables)+')',variables)
    return g.map(blink,.11,.89,1,0,'眨眼衰减')


def movement(g, ctrl, scene, highlights):
    components = ['ix','iy','px','py','squash']
    if highlights:
        components.extend(['gx','gy'])
    m = motion.components(g,ctrl,scene,components)
    def look(key):
        return motion.value_node(g, motion.PROPS[key][0], 'enabled*value',
             {'enabled':motion.prop(ctrl,'enabled'),'value':motion.prop(ctrl,key)})
    gate = blink_gate(g,ctrl['face'])
    m['x'] = g.mad(look('lookx'),.152,m['ix'],'水平注视')
    m['y'] = g.mad(look('looky'),.133,m['iy'],'垂直注视')
    m['squash'] = motion.limit(g,m['squash'],.19)
    m['gate'] = gate
    return m


def eye_fields(g, eye, p, m, glint, use_uv):
    """All amplitudes are relative to the measured semi-axes, in the local tangent plane."""
    delta = g.vec('SUBTRACT',p,eye.center,'眼球局部坐标')
    u = g.mul(g.vec('DOT_PRODUCT',delta,eye.x),1/eye.rx)
    v = g.mul(g.vec('DOT_PRODUCT',delta,eye.y),1/eye.ry)
    radius2 = g.add(g.square(u),g.square(v))
    core = g.map(radius2,.012,.92,1,0,'瞳心向外衰减')
    protected = eye.curved or eye.shared
    base = .28 if protected else .64
    sx = g.mul(m['squash'],base*.76)
    sy = g.mul(m['squash'],-base)
    x = g.mad(u,sx,m['x'],'水平拉伸')
    y = g.mad(v,sy,m['y'],'垂直挤压')
    push = None
    if glint is not None:
        # Small highlights can lag. A second full iris overlay must stay close to the cornea.
        x = g.mad(glint,g.mul(m['gx'],.49),x,'高光横向延迟')
        y = g.mad(glint,g.mul(m['gy'],.51),y,'高光纵向延迟')
        depth = g.add(g.abs(m['gx']),g.abs(m['gy']))
        push = g.prod(glint,g.op('MINIMUM',depth,.24),.39,min(eye.rx,eye.ry))
    if not use_uv:
        x = g.mad(core,g.mul(m['px'],.64),x,'瞳心偏移')
        y = g.mad(core,g.mul(m['py'],.64),y,'瞳心偏移')
    x = g.mul(motion.limit(g,x,.285),eye.rx)
    y = g.mul(motion.limit(g,y,.255),eye.ry)
    offset = g.vec('ADD',g.vec('SCALE',eye.x,x),g.vec('SCALE',eye.y,y),'切平面偏移')
    if push is not None:
        offset = g.vec('ADD',offset,g.vec('SCALE',eye.normal,push),'高光表层')
    if protected:
        offset = g.vec('SCALE',offset,g.map(radius2,.15,.97,1,0),'共边保护')
    offset = g.vec('SCALE',offset,m['gate'],'眼睑保护')
    warp = None
    if use_uv:
        # Sparse cards may have only boundary loops. Leave a small UV contribution there.
        phase = g.prod(g.mad(core,.94,.06),m['gate'],-1.)
        du = g.mad(u,g.mul(m['squash'],.54),m['px'])
        dv = g.mad(v,g.mul(m['squash'],-.54),m['py'])
        if protected:
            du = g.add(du,m['x'])
            dv = g.add(dv,m['y'])
        vec = g.vec('ADD',g.vec('SCALE',eye.uv_x,du),g.vec('SCALE',eye.uv_y,dv),'贴图切线位移')
        warp = g.vec('SCALE',vec,phase,'瞳心折射')
    return offset,warp


def choose(g, position, eyes, outputs, label):
    if len(eyes)==1:
        return outputs[0]
    a,b = (g.vec('DISTANCE',position,e.center) for e in eyes)
    node = g.node('GeometryNodeSwitch',label)
    node.input_type = 'VECTOR'
    connect(g.t,g.op('GREATER_THAN',a,b),node.inputs['Switch'])
    connect(g.t,outputs[0],node.inputs['False'])
    connect(g.t,outputs[1],node.inputs['True'])
    return node.outputs[0]


def make_group(scene,ctrl,eyes,uv_name,highlights):
    material = ctrl['iris']
    use_uv = bool(uv_name and all(e.uv_x.length+e.uv_y.length>1e-7 for e in eyes))
    ctrl['uv_mode'] = uv_name if use_uv else ''
    geo = ('几何','Geometry')
    g = Graph('果冻眼 · '+material.name,[geo],[geo],
              '从指定材质的网格自动测量双眼，保持其余部位和原始着色器。','GeometryNodeTree')
    g.t[TAG] = ctrl
    g.t.is_modifier = True
    position = g.node('GeometryNodeInputPosition','原始位置').outputs[0]
    main = material_mask(g,ctrl['face'],[material],'虹膜')
    glint = material_mask(g,ctrl['face'],highlights,'高光')
    mask = main if glint is None else g.op('MAXIMUM',main,glint,label='目标材质')
    m = movement(g,ctrl,scene,highlights)
    values = [eye_fields(g,e,position,m,glint,use_uv) for e in eyes]
    inputs = g['几何']
    if use_uv:
        warp = choose(g,position,eyes,[v[1] for v in values],'左右眼 UV')
        uv = g.node('GeometryNodeInputNamedAttribute','原始 UV')
        uv.data_type = 'FLOAT_VECTOR'
        uv.inputs['Name'].default_value = uv_name
        write = g.node('GeometryNodeStoreNamedAttribute','仅写入虹膜面角')
        write.data_type = 'FLOAT2'
        write.domain = 'CORNER'
        write.inputs['Name'].default_value = uv_name
        connect(g.t,inputs,write.inputs['Geometry'])
        connect(g.t,main,write.inputs['Selection'])
        connect(g.t,g.vec('ADD',uv.outputs['Attribute'],warp),write.inputs['Value'])
        inputs = write.outputs[0]
    offset = choose(g,position,eyes,[v[0] for v in values],'左右眼形变')
    # Adapt a face float mask to the point domain and exclude vertices shared with other slots.
    faces = g.node('GeometryNodeFieldOnDomain','面域权重')
    faces.data_type = 'FLOAT'
    faces.domain = 'FACE'
    connect(g.t,mask,faces.inputs[0])
    move = g.node('GeometryNodeSetPosition','仅移动眼部独立顶点')
    connect(g.t,inputs,move.inputs['Geometry'])
    connect(g.t,g.op('GREATER_THAN',faces.outputs[0],.9999,label='排除共享边界'),move.inputs['Selection'])
    connect(g.t,offset,move.inputs['Offset'])
    g.output(move.outputs[0])
    return g.t


def bind(context, material=None, auto_glints=True):
    obj = context.object
    if not obj or obj.type!='MESH':
        raise ValueError('先选中带有眼睛材质的网格物体')
    if obj.mode!='OBJECT':
        raise ValueError('请切换到物体模式后绑定')
    material = material or obj.active_material
    if not material:
        raise ValueError('请选择虹膜材质槽')
    previous = bound(obj,material)
    if previous:
        return previous
    if not obj.is_editable:
        raise ValueError('当前物体为只读链接，请先为它建立库覆盖')
    eyes,uv_name = regions.measure(obj,material)
    highlights = regions.glints(obj,material,eyes) if auto_glints else []
    highlights = [mat for mat in highlights if not bound(obj,mat)]
    scene = context.scene
    before = set(bpy.data.node_groups)
    mod = None
    ctrl = None
    try:
        ctrl = motion.create_controls(scene,obj)
        ctrl.name = '果冻眼 · '+obj.name+' · '+material.name
        ctrl['cache'].name = '回弹 · '+obj.name+' · '+material.name
        ctrl['yyb_jelly_version'] = 3
        ctrl['iris'] = material
        ctrl['eye_count'] = len(eyes)
        ctrl['glint_count'] = len(highlights)
        ctrl['radius'] = sum(e.rx+e.ry for e in eyes)/(2*len(eyes))
        for i,mat in enumerate(highlights):
            ctrl['glint'+str(i)] = mat
        tree = make_group(scene,ctrl,eyes,uv_name,highlights)
        mod = obj.modifiers.new('果冻眼 · '+material.name,'NODES')
        mod.node_group = tree
        obj.modifiers.move(len(obj.modifiers)-1,0)
        obj.active_material_index = next(i for i,slot in enumerate(obj.material_slots) if slot.material==material)
        context.view_layer.update()
        return ctrl
    except Exception:
        if mod:
            obj.modifiers.remove(mod)
        for tree in set(bpy.data.node_groups)-before:
            if tree.get(TAG)==ctrl and tree.users==0:
                bpy.data.node_groups.remove(tree)
        if ctrl:
            cache = ctrl['cache']
            bpy.data.objects.remove(ctrl,do_unlink=True)
            bpy.data.objects.remove(cache,do_unlink=True)
        raise


def unbind(obj,ctrl):
    mod = next((m for m,c in bindings(obj) if c==ctrl),None)
    if not mod:
        raise ValueError('当前材质尚未绑定')
    tree = mod.node_group
    cache = ctrl['cache']
    obj.modifiers.remove(mod)
    if tree.users:
        return
    bpy.data.node_groups.remove(tree)
    if ctrl.users>len(ctrl.users_collection) or ctrl.animation_data:
        return
    bpy.data.objects.remove(ctrl,do_unlink=True)
    if cache.users<=len(cache.users_collection):
        action = cache.animation_data.action if cache.animation_data else None
        bpy.data.objects.remove(cache,do_unlink=True)
        if action and not action.users and action.get('yyb_jelly_cache'):
            bpy.data.actions.remove(action)

