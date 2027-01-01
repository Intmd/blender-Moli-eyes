import math
from mathutils import Vector
import bpy
from .motion import CHANNELS


class Spring:
    """Exact damped step response for a target held over one sample interval."""
    def __init__(self,frequency,damping,dt):
        w=math.tau*frequency
        self.a=w*damping
        b=w*math.sqrt(1-damping*damping)
        decay=math.exp(-self.a*dt)
        self.c=decay*math.cos(b*dt)
        self.s=decay*math.sin(b*dt)/b
        self.w2=w*w
        self.pos=Vector((0,0))
        self.velocity=Vector((0,0))

    def step(self,target):
        error=self.pos-target
        delta=error*self.c+(self.velocity+error*self.a)*self.s
        self.velocity=self.velocity*self.c-(self.velocity*self.a+error*self.w2)*self.s
        self.pos=target+delta
        return delta


def sample(context,ctrl):
    from .regions import normalized
    dg = context.evaluated_depsgraph_get()
    face = ctrl['face']
    evaluated = face.evaluated_get(dg)
    rig = face.find_armature()
    bones = rig.evaluated_get(dg).pose.bones if rig else ()
    head = next((b for b in bones if normalized(b.name) in
                 {'頭','head','defhead','mixamorig:head','頭部','头','头部','jbnchead','jbncheadc','jbipchead'}),None)
    world = rig.evaluated_get(dg).matrix_world if rig else evaluated.matrix_world
    transform = world @ head.matrix if head else evaluated.matrix_world
    direction = transform.to_quaternion()
    if head:
        direction = direction @ head.bone.matrix_local.to_quaternion().inverted()
    eye_names = {'目l','目r','左目','右目','eyel','eyer','lefteye','righteye','eyeleft','eyeright',
                 'leye','reye','defeyel','defeyer','左眼','右眼','jbipleye','jbipreye'}
    gaze = Vector()
    for bone in bones:
        if normalized(bone.name) in eye_names:
            axis = (bone.tail-bone.head).normalized()
            gaze += direction.inverted() @ (world.to_quaternion() @ axis)
    gaze.normalize()
    blink = 0.0
    keys = face.data.shape_keys
    if keys:
        for k in keys.evaluated_get(dg).key_blocks:
            name = normalized(k.name)
            if name in {'まばたき','笑い','笑い2','blink','眨眼','闭眼','eyeblink','両目閉じ'}:
                blink += k.value
            elif 'ウィンク' in name or 'blink' in name or 'wink' in name:
                blink += k.value*.5
    manual = Vector((ctrl['lookx']*.163,ctrl['looky']*.137))
    pos = transform.translation.copy()
    if ctrl.get('radius'):
        pos *= .015/max(1e-7,ctrl['radius']*evaluated.matrix_world.to_scale().length/1.73205)
    return pos,direction,Vector((gaze.x,gaze.z)),min(1,blink),manual


def clamp(x,limit):
    return min(limit,max(-limit,x))


def simulate(samples,dt,parameters):
    rate=parameters['frequency']
    damping=parameters['damping']
    outer=Spring(rate*1.27,damping,dt)
    core=Spring(rate,damping,dt)
    gloss=Spring(rate*.79,damping,dt)
    target=Vector((0,0))
    prev=samples[0]
    records=[]
    for position,rotation,eyes,blink,manual in samples:
        old_position,old_rotation,old_eyes,old_blink,old_manual=prev
        relative=old_rotation.inverted()@rotation
        forward=relative@Vector((0,-1,0))
        movement=old_rotation.inverted()@(position-old_position)
        delta=Vector((forward.x,forward.z))*.41+Vector((movement.x,movement.z))*.96
        delta*=parameters['head']
        delta+=((eyes-old_eyes)*1.55+manual-old_manual)*parameters['gaze']
        delta.y+=(old_blink-blink)*parameters['blink']*.175
        # Bound cuts and fast jumps before integration.
        if delta.length>.31:delta*=.31/delta.length
        target+=delta
        a=outer.step(target)
        b=core.step(target)
        c=gloss.step(target)
        squash=(a.y*.88-b.y*1.43)+(c.x-b.x)*.83
        flash=(c.y-b.y)*1.09+c.x*.53+abs(squash)*1.75
        row=(b.x*.84,b.y*.91,c.x*.84,c.y*.92,squash,flash,a.x*.71,a.y*.77)
        records.append(tuple(clamp(v,bound) for v,bound in zip(row,(.125,.13,.14,.16,.16,.39,.09,.097))))
        prev=position,rotation,eyes,blink,manual
    return records


def create_action(cache,times,rows,step):
    action=bpy.data.actions.new('Moli · 果冻眼回弹')
    try:
        action['yyb_jelly_cache']=True
        slot=action.slots.new(id_type='OBJECT',name=cache.name)
        layer=action.layers.new('眼神惯性')
        strip=layer.strips.new(type='KEYFRAME')
        bag=strip.channelbag(slot,ensure=True)
        for name,values in zip(CHANNELS,zip(*rows)):
            curve=bag.fcurves.new(data_path='["'+name+'"]',index=0)
            knots=curve.keyframe_points
            knots.add(len(values)+2)
            points=[(times[0]-step,0),*zip(times,values),(times[-1]+step,0)]
            knots.foreach_set('co',[v for pair in points for v in pair])
            for p in knots:p.interpolation='LINEAR'
            curve.update()
        return action,slot
    except Exception:
        bpy.data.actions.remove(action)
        raise


def bake(context,ctrl):
    scene=context.scene
    cache=ctrl['cache']
    start=scene.frame_preview_start if scene.use_preview_range else scene.frame_start
    end=scene.frame_preview_end if scene.use_preview_range else scene.frame_end
    saved=scene.frame_current,scene.frame_subframe
    fps=scene.render.fps/scene.render.fps_base
    settings={key:ctrl[key] for key in ('head','gaze','blink','frequency','damping')}
    anim=cache.animation_data_create()
    old=anim.action
    if old and not old.get('yyb_jelly_cache'):
        raise ValueError('缓存对象已有外部动作，请检查绑定')
    samples=[]
    times=[]
    wm=context.window_manager
    wm.progress_begin(0,end-start+1)
    try:
        for frame in range(start,end+1):
            scene.frame_set(frame)
            # F-curves are evaluated at action time. Spring integration uses playback time.
            times.append(scene.frame_current_final)
            samples.append(sample(context,ctrl))
            wm.progress_update(frame-start+1)
    finally:
        wm.progress_end()
        scene.frame_set(saved[0],subframe=saved[1])
    rows=simulate(samples,1/fps,settings)
    step=scene.render.frame_map_old/scene.render.frame_map_new
    new,slot=create_action(cache,times,rows,step)
    try:
        anim.action=new
        anim.action_slot=slot
    except Exception:
        anim.action=old
        bpy.data.actions.remove(new)
        raise
    ctrl['use_bake']=True
    ctrl['range']=f'{start} – {end}  /  {fps:.2f} fps'
    ctrl.update_tag()
    if old and old.users==0:bpy.data.actions.remove(old)
    scene.frame_set(saved[0],subframe=saved[1])
    return len(rows)


def clear(ctrl):
    cache=ctrl['cache']
    anim=cache.animation_data
    if anim and anim.action:
        old=anim.action
        if not old.get('yyb_jelly_cache'):raise ValueError('该动作不属于果冻眼缓存')
        anim.action=None
        if not old.users:bpy.data.actions.remove(old)
    for name in CHANNELS:cache[name]=0.
    ctrl['use_bake']=False
    ctrl['range']=''
    ctrl.update_tag()
    cache.update_tag()

