import bpy
from .graph import Graph, connect, f, rgb


# 1.0「澄光」旧工程的节点组沿用原名，升级时才能与原工程里的节点组对上。
LEGACY = '澄光 · '

HEAD='人物头向量'
KEY='灯光方向/颜色/强度'
CAMERA='摄影机向量'
BASIS='澄光 · 眼口光场'
MOTION='澄光 · 果冻眼分层'
FACE_LIGHT='澄光 · 眼口共用光照'


def source(socket):
    return socket.links[0].from_socket


def drive_color(tree,channel,light):
    n=tree.node('ShaderNodeValue','日光 · '+('绿' if channel==1 else '蓝'))
    driver=n.outputs[0].driver_add('default_value').driver
    for name,path in [('intensity','energy'),('channel',f'color[{channel}]')]:
        var=driver.variables.new()
        var.name=name
        target=var.targets[0]
        target.id_type='LIGHT'
        target.id=light
        target.data_path=path
    driver.expression='intensity * channel'
    return n.outputs[0]


def xyz(g,x,y,z,label):
    n=g.node('ShaderNodeCombineXYZ',label)
    for value,dest in zip((x,y,z),n.inputs):connect(g.t,value,dest)
    return n.outputs[0]


def vector_basis():
    g=Graph('眼口光场',[],[(k,'Float') for k in ('光横','光高','光前','视横','视高','视前','半角横','半角高','半角前','直射','能量')]+[('灯色','Color')],
            '世界向量进入角色面部坐标系。横轴指向角色左侧，纵轴朝上。镜面反射取视线与主光的半角。',prefix=LEGACY)
    head=g.external(HEAD)
    lamp=g.external(KEY)
    camera=g.external(CAMERA)
    front=g.vec('NORMALIZE',head['前'],label='面部前方')
    right=g.vec('NORMALIZE',g.vec('ADD',head['右'],g.vec('CROSS_PRODUCT',front,head['上'])),label='正交横轴')
    up=g.vec('NORMALIZE',g.vec('CROSS_PRODUCT',right,front),label='正交竖轴')
    axis=g.vec('SCALE',right,-1,'屏幕向右 · 正视')
    l=g.vec('NORMALIZE',lamp['Vector'],label='L · 指向主光')
    v=g.vec('NORMALIZE',camera[0],label='V · 指向镜头')
    h=g.vec('NORMALIZE',g.vec('ADD',l,v),label='H · 高光半角')
    def project(direction,prefix):
        return tuple(g.vec('DOT_PRODUCT',direction,basis,prefix+name) for basis,name in zip((axis,up,front),(' 横',' 高',' 前')))
    lx,ly,lz=project(l,'光')
    vx,vy,vz=project(v,'视')
    hx,hy,hz=project(h,'半角')
    # This project's key group feeds color.r to all three channels. Repair only this local branch.
    r,_=g.xy(lamp['Result'])
    light=bpy.data.objects['灯光控制'].data
    energy=xyz(g,r,drive_color(g,1,light),drive_color(g,2,light),'线性 RGB × 强度')
    value=g.vec('DOT_PRODUCT',energy,(.2126,.7152,.0722),'日光亮度')
    power=g.op('DIVIDE',value,g.add(value,.525),label='强光压缩')
    front_lit=g.map(lz,-.42,.93,0,1,'前后分区')
    direct=g.mul(power,front_lit,'主光可见度')
    normalized=g.vec('SCALE',g.vec('NORMALIZE',energy),1.73205,'去除曝光')
    color=g.mix(g.map(value,0,.38,0,.74),1,normalized,label='保留环境白')
    return g.output(lx,ly,lz,vx,vy,vz,hx,hy,hz,direct,power,color)


def finish_edit(g):
    out=next(n for n in g.t.nodes if n.type=='GROUP_OUTPUT' and n.is_active_output)
    g.arrange(out)


def modulate(g,dest,amount,label=''):
    connect(g.t,g.mul(source(dest),amount,label),dest)


def replace_consumers(g,consumers,new):
    for dest in consumers:connect(g.t,new,dest)


def add_port(g,item):
    key,kind,default,lo,hi=item[:5]
    socket=g.t.interface.new_socket(name=key,in_out='INPUT',socket_type='NodeSocket'+kind)
    socket.default_value=default
    socket.min_value=lo
    socket.max_value=hi
    if len(item)>5:socket.description=item[5]
    for n in g.t.nodes:
        if n.type=='GROUP_INPUT':n.outputs[key].hide=True
    return g[key]


def light_model(tree):
    g=Graph.existing(tree)
    g.t.description='环境漫射保底与主光分层。正侧面照度按头部方向和视向压缩，颜色来自灯光控制。'
    field=g.external(BASIS)
    emit=g.named('受控输出')
    ambient=source(emit.inputs['Strength'])
    floor=g['暗部保底']
    high=g['亮部倍率']
    angle=g.map(field['视前'],.12,.84,.78,1,'侧视衰减')
    key=g.mul(field['直射'],angle,'受光范围')
    # Keep a little ambient color on the shadow side. Avoid applying the main light twice.
    ambient_term=g.mad(field['能量'],-.28,1)
    boost=g.prod(key,.54,g.sub(high,floor))
    result=g.add(g.mad(g.sub(ambient,floor),ambient_term,floor),boost,'环境 + 受光')
    gain=g.op('MINIMUM',g.mul(high,1.12),result,label='高亮保护')
    connect(g.t,gain,emit.inputs['Strength'])
    tint=g.tint(source(emit.inputs[0]),field['灯色'],g.mul(key,.75),'主光色渗入')
    connect(g.t,tint,emit.inputs[0])
    finish_edit(g)


def eye_side(g):
    coord=g.node('ShaderNodeTexCoord','左右眼 · 绑定坐标')
    side,_=g.xy(coord.outputs['Generated'])
    return g.map(side,.44,.56,1,-1,'镜像 UV 横轴')


def warp():
    g=Graph('虹膜弹性折射',[(k,'Float') for k in ('横向','纵向','外径','传递','视差')],
            [(k,'Float') for k in ('横向','纵向','半径','角度','弧光横','弧光纵','光侧','暗边')],
            '固定虹膜外轮廓，瞳心和纤维按深度缓动。视线控制角膜折射，半角控制镜面弧光。',prefix=LEGACY)
    light=g.external(BASIS)
    motion=g.external(MOTION)
    side=eye_side(g)
    x,y,r=g['横向'],g['纵向'],g['外径']
    softness=g.map(r,.205,.948,1,0,'外圈固定')
    vx=g.mul(light['视横'],side)
    hx=g.mul(light['半角横'],side)
    light_side=g.mul(light['光横'],side)
    dx=g.mad(vx,g.mul(g['视差'],-.13),g.mul(motion['瞳心横'],side),'眼内视差 X')
    dy=g.mad(light['视高'],g.mul(g['视差'],-.119),motion['瞳心纵'],'眼内视差 Y')
    sx=g.sub(x,g.mul(dx,softness),'瞳孔位移')
    sy=g.sub(y,g.mul(dy,softness))
    scale=g.prod(softness,motion['形变'])
    sx=g.mul(sx,g.mad(scale,-.63,1),'横向弹性')
    sy=g.mul(sy,g.add(scale,1),'纵向弹性')
    radius=g.op('SQRT',g.add(g.square(sx),g.square(sy)),label='径向纤维')
    radius=g.mad(g.sub(radius,r),softness,r,'外环锁定')
    angle=g.op('ARCTAN2',sy,sx,label='折射方位')
    arc_x=g.sub(x,g.mad(hx,g.mul(g['传递'],.41),g.mul(motion['反光横'],side)),'半角跟随 X')
    arc_y=g.sub(y,g.mad(light['半角高'],g.mul(g['传递'],.29),motion['反光纵']),'半角跟随 Y')
    contrast=g.map(g.mul(light_side,x),-.64,.64,.63,1.19,'虹膜侧向受光')
    shade=g.map(g.mad(light['光高'],.17,y),-.07,.48,1,.58,'睑下遮光')
    return g.output(sx,sy,radius,angle,arc_x,arc_y,contrast,shade)


def highlight():
    g=Graph('角膜半角反射',[(k,'Float') for k in ('横向','纵向','外径','弧横','弧纵','曲率')],
            [('镜面','Color'),('下缘','Float'),('天光','Float'),('亮弧','Float'),('碎光','Float')],
            '构造凸角膜法线，与灯光和视线的半角相交。虹膜底部使用反向焦散，亮度受入射角与灯光强度共同控制。',prefix=LEGACY)
    field=g.external(BASIS)
    motion=g.external(MOTION)
    side=eye_side(g)
    x,y,r=g['横向'],g['纵向'],g['外径']
    hx,hy,hz=field['半角横'],field['半角高'],field['半角前']
    px=g.mul(g.sub(g.mul(x,side),motion['反光横']),g['曲率'])
    py=g.mul(g.sub(y,motion['反光纵']),g['曲率'])
    normal=g.vec('NORMALIZE',xyz(g,px,py,1,'凸角膜 · 局部法线'),label='N')
    h=xyz(g,hx,hy,hz,'H · 局部半角')
    ndh=g.vec('DOT_PRODUCT',normal,h,'N · H')
    edge=g.map(r,.94,.74,0,1)
    reflected=g.prod(field['直射'],g.map(hz,.24,.76),edge)
    lobe=g.map(ndh,.989,.999,0,.15,'反射光晕')
    sharp=g.map(ndh,.9989,.9997,0,2.48,'主光倒影')
    white=g.tint(rgb('E9FBFF'),field['灯色'],.86,'角膜光色')
    spec=g.tint(white,g.prod(reflected,g.add(lobe,sharp),motion['闪烁']),label='镜面包络')
    trans=g.mad(field['直射'],1.26,.078,'主光强度响应')
    bottom=g.map(g.mul(field['光横'],g.mul(x,side)),-.53,.56,1.01,.16,'反向焦散')
    low=g.map(field['光高'],-.86,.71,.36,1)
    caustic=g.prod(trans,bottom,low,motion['闪烁'])
    fresnel=g.map(field['视前'],.98,.38,.36,1.05,'掠射增亮')
    sky=g.mad(field['能量'],.63,fresnel)
    ax,ay=g['弧横'],g['弧纵']
    bow=g.mad(g.square(ax),.35,ay,'角膜弧面')
    glass=g.prod(g.map(bow,.225,.256),g.map(bow,.66,.305),g.map(r,.936,.46),sky)
    window=g.band(g.mul(ax,side),.33,.19,.154,'天窗')
    arc=g.prod(g.band(bow,.342,.027,.011),window,g.map(r,.90,.70),g.mad(field['直射'],1.04,.22))
    def shard(cx,cy,rx,ry):
        a=g.mul(g.abs(g.sub(ax,cx)),1/rx)
        b=g.mul(g.abs(g.sub(ay,cy)),1/ry)
        return g.map(g.add(a,b),.60,1.15,1,0,'晶点')
    star=g.add(shard(.476,-.396,.038,.071),shard(.564,-.335,.019,.031))
    star=g.add(star,shard(-.49,-.536,.024,.043))
    stars=g.prod(star,g.map(r,.90,.69),g.mad(field['直射'],1.4,.19),motion['闪烁'])
    return g.output(spec,caustic,glass,arc,stars)


def iris_pipeline(g):
    x,y,r,angle=g.named('澄光 · 虹膜轮廓校正').outputs
    lens=g.named('澄光 · 角膜弧光')
    parallax=source(lens.inputs['视差'])
    response=add_port(g,f('弧光跟随',.78,0,1.5,'镜面窗光随半角移动的范围'))
    curve=add_port(g,f('角膜曲率',.93,.45,1.65,'影响直射高光的位置和面积'))
    gain=add_port(g,f('日光倒影',1,0,2,'跟随灯光控制的半角高光'))
    warp()
    highlight()
    warped=g.external('澄光 · 虹膜弹性折射')
    deform=warped[0].node
    for i,value in enumerate((x,y,r,response,parallax)):
        connect(g.t,value,deform.inputs[i])
    wx,wy,wr,wa,ax,ay,side,shade=warped
    ground=g.named('澄光 · 虹膜三段色与外缘')
    fibers=g.named('澄光 · 虹膜纹理与碎光')
    core=g.named('澄光 · 瞳心与内圈')
    connect(g.t,wy,ground.inputs['纵向'])
    for i,value in enumerate((wa,wr,wy)):connect(g.t,value,fibers.inputs[i])
    connect(g.t,wx,core.inputs['横向'])
    connect(g.t,wy,core.inputs['纵向'])
    field=g.external(BASIS)
    tilted=g.tint(ground.outputs[0],g.mul(side,shade),g.mad(field['直射'],.90,.18),'上睑遮光与左右受光差')
    connect(g.t,tilted,g.named('虹膜放射纹').inputs[6])
    lens.node_tree=bpy.data.node_groups['澄光 · 角膜半角反射']
    lens.label=lens.node_tree.name
    for i,value in enumerate((x,y,r,ax,ay,curve)):connect(g.t,value,lens.inputs[i])
    spec,lower,sky,arc,dots=lens.outputs
    for name,output in [('蓝紫天光',sky),('弧面窄光',arc),('虹膜晶点',dots)]:
        mix=g.named(name)
        factor=source(mix.inputs[0]).node
        connect(g.t,output,factor.inputs[0])
    lower_mix=g.named('下弦反射')
    modulate(g,lower_mix.inputs[0],lower,'下弦响应')
    # Keep the small flecks dimmer than the lower crescent.
    strength=source(g.named('虹膜晶点').inputs[0]).node
    connect(g.t,g.mul(g['下弦亮度'],.44),strength.inputs[1])
    gate=g.named('眼神光显隐')
    reflected=g.plus(source(gate.inputs[7]),g.tint(spec,gain),1,'日光倒影')
    connect(g.t,reflected,gate.inputs[7])
    g.t.description='上睑漫射、独立角膜反射、逆向下缘焦散与弹性瞳心。下弦亮度为受光上限。'
    finish_edit(g)


def decorate(g,slot):
    field=g.external(BASIS)
    direct=field['直射']
    if slot=='eyeball':
        arc=g.named('上眼睑弧线').outputs[0]
        dests=[l.to_socket for l in arc.links]
        u,_=g.xy(g['UV'])
        pos=g.prod(g.sub(u,.843),eye_side(g),field['光横'])
        offset=g.mad(pos,-.116,g.mul(field['光高'],.005),'光源偏转与高度')
        value=g.mad(offset,field['能量'],arc,'上睑投影位移')
        replace_consumers(g,dests,value)
        band=g.named('上睑色阶')
        connect(g.t,g.mad(direct,.49,.47,'投影浓度'),band.inputs[4])
    elif slot=='HL':
        motion=g.external(MOTION)
        sheen=g.named('沿用原画光边')
        dest=next(n for n in g.t.nodes if n.type=='GROUP' and n.node_tree.name==FACE_LIGHT).inputs[0]
        dot=g.map(field['半角前'],.1,.96,.44,1,'反射朝向')
        power=g.prod(dot,g.mad(direct,.92,.335),motion['闪烁'])
        tint=g.vec('MULTIPLY',sheen.outputs[2],field['灯色'],'环境亮斑染色')
        connect(g.t,g.vec('SCALE',tint,power,'闪烁强度'),dest)
        slant=g.named('微斜窗光')
        side=g.mad(field['半角横'],.31,-.12,'窗光斜率')
        connect(g.t,side,slant.inputs[1])
        shift=g.mul(field['半角高'],.17,'光斑高低')
        connect(g.t,g.sub(source(slant.inputs[0]),shift),slant.inputs[0])
    elif slot=='face02':
        side=g.mul(eye_side(g),field['半角横'])
        strength=g.prod(g.mad(direct,1.12,.16),g.mad(side,.77,.94))
        for label in ('绸面断光','下睑水光'):
            modulate(g,g.named(label).inputs[0],strength,'分侧亮度')
    elif slot=='tongue':
        angle=g.map(field['半角高'],-.44,.58,.23,1.46,'舌面反射角')
        modulate(g,g.named('舌尖反光').inputs[0],g.prod(angle,g.mad(direct,1.65,.08)),'舌尖受光')
    elif slot=='tooth':
        shadow=g.named('唇下遮光')
        modulate(g,shadow.inputs[4],g.map(field['光高'],-.55,.7,.58,1.28),'上唇阴影')
    elif slot=='oral cavity':
        modulate(g,g.named('上颚遮挡').inputs[4],g.mad(direct,-.48,1.25),'口腔入光')
    finish_edit(g)


def apply_materials(obj):
    vector_basis()
    lighting=bpy.data.node_groups[FACE_LIGHT].copy()
    lighting.name='澄光 · 向量光照'
    light_model(lighting)
    upgrades=[]
    for slot in obj.material_slots:
        material=slot.material
        group=next(n for n in material.node_tree.nodes if n.type=='GROUP' and n.node_tree.name.startswith('澄光 · '))
        branch=group.node_tree.copy()
        branch.name=group.node_tree.name+' · 光场'
        g=Graph.existing(branch)
        if slot.name=='eyes':iris_pipeline(g)
        else:decorate(g,slot.name)
        g.named(FACE_LIGHT).node_tree=lighting
        g.named(FACE_LIGHT).label=lighting.name
        upgrades.append((group,branch,material))
    for group,branch,material in upgrades:
        group.node_tree=branch
        group.label=branch.name
        group.width=310
        material.node_tree.nodes.active=group


