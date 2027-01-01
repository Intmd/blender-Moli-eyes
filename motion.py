import math
import bpy
from .graph import Graph, connect
from .vectors import xyz


CONTROL='Moli · 果冻眼控制'
CACHE='Moli · 弹性缓存'
MODIFIER='Moli · 果冻眼'
MOTION_OUTPUTS=('瞳心横','瞳心纵','反光横','反光纵','形变','闪烁')
CHANNELS=('px','py','gx','gy','squash','shine','ix','iy')
PROPS={
    'enabled':('启用果冻眼',True,0,1),
    'amount':('弹性幅度',1.0,0,2),
    'idle':('待机微动',.60,0,1.5),
    'speed':('待机速度',1.0,.2,3),
    'gloss':('高光惯性',1.0,0,2),
    'focus':('瞳心惯性',1.0,0,2),
    'stretch':('挤压形变',1.0,0,1.6),
    'lookx':('水平注视',0.,-1,1),
    'looky':('垂直注视',0.,-1,1),
    'hit':('弹跳起始帧',-10000.,-1048574.,1048574.),
    'impulse':('弹跳力度',.92,0,1.6),
    'use_bake':('叠加动作缓存',False,0,1),
    'head':('头部跟随',.80,0,2),
    'gaze':('转眼跟随',.90,0,2),
    'blink':('眨眼回弹',.80,0,2),
    'frequency':('回弹频率 Hz',3.35,1.4,6),
    'damping':('阻尼比',.43,.16,.95),
}


def make_empty(scene,name):
    obj=bpy.data.objects.new(name,None)
    scene.collection.objects.link(obj)
    obj.empty_display_type='PLAIN_AXES'
    obj.empty_display_size=.018
    obj.hide_render=True
    obj.hide_select=True
    obj.hide_set(True)
    return obj


def create_controls(scene,face):
    ctrl=make_empty(scene,CONTROL)
    for key,(label,value,lo,hi) in PROPS.items():
        ctrl[key]=value
        if type(value) is float:
            ctrl.id_properties_ui(key).update(min=float(lo),max=float(hi),default=value,description=label)
    cache=make_empty(scene,CACHE)
    for key in CHANNELS:cache[key]=0.0
    ctrl['yyb_jelly_version']=2
    ctrl['cache']=cache
    ctrl['face']=face
    return ctrl


def drive(socket,expr,variables):
    driver=socket.driver_add('default_value').driver
    driver.type='SCRIPTED'
    for name,(obj,path) in variables.items():
        var=driver.variables.new()
        var.name=name
        target=var.targets[0]
        target.id_type=obj.id_type
        target.id=obj
        target.data_path=path
    driver.expression=expr
    if len(expr)>250 or not driver.is_simple_expression:
        raise ValueError('驱动表达式超出范围 '+expr)


def value_node(g,label,expr,variables):
    n=g.node('ShaderNodeValue',label)
    drive(n.outputs[0],expr,variables)
    return n.outputs[0]


def prop(obj,key):
    return obj,'["'+key+'"]'


def components(g,ctrl,scene,keys):
    def scalar(label,key):
        return value_node(g,label,'val',{'val':prop(ctrl,key)})
    fps={'rate':(scene,'render.fps'),'base':(scene,'render.fps_base')}
    # Blender passes the retimed action frame to drivers, but a kick uses the timeline frame.
    clock = dict(fps, oldMap=(scene,'render.frame_map_old'), newMap=(scene,'render.frame_map_new'))
    seconds=value_node(g,'时钟 · 秒','frame*newMap/oldMap*base/rate',clock)
    tick=g.mul(seconds,scalar('待机速度','speed'))
    start=value_node(g,'起始时刻','hit*base/rate',dict(fps,hit=prop(ctrl,'hit')))
    elapsed=g.op('MAXIMUM',g.sub(seconds,start),0,label='触发后时间')
    phase=g.prod(elapsed,scalar('回弹频率','frequency'),math.tau)
    decay=g.op('EXPONENT',g.prod(phase,-1,scalar('阻尼比','damping')),label='指数衰减')
    impact=g.mul(decay,scalar('弹跳力度','impulse'))
    idle=scalar('待机幅度','idle')
    amount=g.mul(scalar('总开关','enabled'),scalar('弹性幅度','amount'))
    # A two-frequency drift and a damped kick are analytic in time and safe to scrub.
    recipe={
        'px':(.047,3.60,-.46,.14,1.04,'focus'),
        'py':(.041,5.20,-.64,-.19,.96,'focus'),
        'gx':(.085,3.60,-1.24,-.18,.89,'gloss'),
        'gy':(.090,5.20,-1.38,.29,.81,'gloss'),
        'squash':(.043,5.20,-.94,.245,1.19,'stretch'),
        'shine':(.14,5.20,-1.16,.66,1.01,'gloss'),
        'ix':(.052,3.60,.12,.077,1.28,None),
        'iy':(.041,5.20,.04,-.121,1.16,None),
    }
    result={}
    gains={}
    for k in keys:
        amp,speed,lag,kick,freq,control=recipe[k]
        a=g.op('SINE',g.mad(tick,speed,lag))
        b=g.op('SINE',g.mad(tick,speed*2.17,lag*1.47+.89))
        wave=g.prod(g.mad(b,.34,a),idle,amp)
        pulse=g.prod(impact,g.op('SINE',g.mul(phase,freq)),kick)
        cached=value_node(g,'动作采样 · '+k,'useCache*sampled',{
            'useCache':prop(ctrl,'use_bake'),'sampled':prop(ctrl['cache'],k)})
        val=g.mul(g.add(g.add(wave,pulse),cached),amount)
        if control:
            if control not in gains:gains[control]=scalar(PROPS[control][0],control)
            val=g.mul(val,gains[control])
        result[k]=val
    return result


def limit(g,value,maximum):
    return g.op('MINIMUM',g.op('MAXIMUM',value,-maximum),maximum,label='限幅')


def pupil_motion(ctrl,scene):
    g=Graph('果冻眼分层',[],[(n,'Float') for n in MOTION_OUTPUTS],
            '瞳心、虹膜与反光的独立振幅与相位。使用原生时钟和动画曲线，倒放与跳帧可复现。')
    m=components(g,ctrl,scene,CHANNELS[:6])
    return g.output(limit(g,m['px'],.18),limit(g,m['py'],.18),limit(g,m['gx'],.21),limit(g,m['gy'],.23),
                    limit(g,m['squash'],.22),g.add(1,limit(g,m['shine'],.54)))


def geometry_motion(ctrl,scene):
    face=ctrl['face']
    keys=face.data.shape_keys
    geo=('几何','Geometry')
    g=Graph('果冻眼位移',[geo],[geo],'在骨骼变形前移动虹膜和眼神光，保留眼睑、表情和原始拓扑。','GeometryNodeTree')
    g.t.is_modifier=True
    m=components(g,ctrl,scene,('ix','iy','gx','gy','squash'))
    p=g.node('GeometryNodeInputPosition','形态键后坐标').outputs[0]
    x,_,z=g.node('ShaderNodeSeparateXYZ','角色局部坐标').outputs[:3]
    connect(g.t,p,x.node.inputs[0])
    sign=g.op('SIGN',x)
    def selection(name):
        node=g.node('GeometryNodeMaterialSelection',name)
        node.inputs['Material'].default_value=face.material_slots[name].material
        return node.outputs[0]
    iris=selection('eyes')
    hl=selection('HL')
    sel=g.op('MAXIMUM',iris,hl,label='仅虹膜和高光')
    def shape(*names):
        variables={'k'+str(i):(keys,keys.key_blocks[name].path_from_id('value')) for i,name in enumerate(names)}
        return value_node(g,'表情 · '+names[0],'min(1,'+'+'.join(variables)+')',variables)
    both=shape('まばたき','笑い','笑い２','瞳小','恐ろしい子！')
    left=shape('ウィンク','ウィンク２')
    right=shape('ウィンク右','ｳｨﾝｸ２右')
    wink=g.mad(g.op('GREATER_THAN',x,0),g.sub(left,right),right)
    gate=g.map(g.add(both,wink),.06,.87,1,0,'闭眼与缩瞳保护')
    look=[]
    for channel in ('lookx','looky'):
        look.append(value_node(g,PROPS[channel][0],'on*val',{'on':prop(ctrl,'enabled'),'val':prop(ctrl,channel)}))
    dx=g.mad(look[0],.163,m['ix'])
    dz=g.mad(look[1],.137,m['iy'])
    # The two default catchlight meshes sit close to the left iris boundary.
    # Keep their extra travel inward, except when the artist moves them to the right.
    flipped=shape('HL移')
    inward=g.mad(flipped,-2,1)
    active=value_node(g,'眼神光开关','on',{'on':prop(ctrl,'enabled')})
    glint_x=g.mad(g.mul(inward,active),.053,g.mul(m['gx'],.62))
    shift_x=g.mad(hl,glint_x,dx)
    shift_z=g.mad(hl,g.mul(m['gy'],.82),dz)
    scale=limit(g,m['squash'],.16)
    stretch_x=g.prod(g.sub(x,g.mul(sign,.03954)),scale,.27)
    stretch_z=g.prod(g.sub(z,1.48215),scale,-.49)
    horizontal=g.mul(g.add(g.mul(limit(g,shift_x,.235),.015),stretch_x),gate)
    vertical=g.mul(g.add(g.mul(limit(g,shift_z,.20),.015),stretch_z),gate)
    lift=g.prod(hl,gate,g.op('MINIMUM',1,g.mul(g.add(g.abs(glint_x),g.abs(m['gy'])),12)),.00153)
    depth=g.sub(g.prod(horizontal,sign,.29),lift)
    offset=xyz(g,horizontal,depth,vertical,'眼球切平面偏移')
    move=g.node('GeometryNodeSetPosition','虹膜弹性形变')
    for name,val in [('Geometry',g['几何']),('Selection',sel),('Offset',offset)]:connect(g.t,val,move.inputs[name])
    g.output(move.outputs[0])
    mod=face.modifiers.new(MODIFIER,'NODES')
    mod.node_group=g.t
    face.modifiers.move(len(face.modifiers)-1,0)
    return mod

