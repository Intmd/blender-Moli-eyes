bl_info = {
    'name': 'Moli · 果冻眼 | Jelly Eyes',
    'author': 'Codex',
    'version': (2, 0, 0),
    'blender': (5, 3, 0),
    'location': '3D 视图 > N > 果冻眼',
    'description': '按活动材质绑定双眼、瞳心和高光的分层弹性动效，兼容 1.0 旧版工程',
    'category': 'Animation',
}

import bpy
from . import motion, vectors, spring, universal, regions

# 'yyb_jelly_version' 等自定义属性键会写入 .blend 工程数据，为兼容早期绑定过的工程保留原名。


def legacy_controller(scene):
    obj=scene.objects.get(motion.CONTROL)
    if obj and obj.get('yyb_jelly_version')==2 and obj.get('face') and obj.get('cache'):
        return obj
    return None


def current(context):
    obj=context.object
    if obj and obj.type=='MESH':
        ctrl=universal.bound(obj,obj.active_material)
        if ctrl:return ctrl
    legacy=legacy_controller(context.scene)
    if legacy and (not obj or legacy['face']==obj or obj==legacy['face'].find_armature()):
        return legacy
    return None


def control(scene):
    if scene==bpy.context.scene:return current(bpy.context)
    return legacy_controller(scene)


def legacy_source(obj):
    return (obj and obj.type=='MESH' and obj.name=='016_HL' and len(obj.data.vertices)==2928
            and tuple(obj.material_slots.keys())==('HL','eyeball','eyes','face02','tongue','oral cavity','tooth')
            and vectors.FACE_LIGHT in bpy.data.node_groups and motion.MODIFIER not in obj.modifiers
            and not any(universal.bindings(obj)))


def bind(context,material=None,auto_glints=True):
    legacy=legacy_controller(context.scene)
    if legacy and legacy['face']==context.object:return legacy
    return universal.bind(context,material,auto_glints)


def bind_legacy(context):
    scene=context.scene
    face=scene.objects.get('016_HL')
    if not legacy_source(face):raise ValueError('当前工程不包含 1.0 旧版向量材质')
    for group in (vectors.KEY,vectors.HEAD,vectors.CAMERA,vectors.FACE_LIGHT):
        if group not in bpy.data.node_groups:raise ValueError('缺少节点组 '+group)
    if '灯光控制' not in scene.objects:raise ValueError('场景缺少灯光控制')
    if not face.data.shape_keys or not face.find_armature():raise ValueError('缺少表情或骨架')
    if motion.MODIFIER in face.modifiers or any(n in bpy.data.node_groups for n in (vectors.MOTION,vectors.BASIS,'澄光 · 角膜半角反射','澄光 · 虹膜弹性折射')):
        raise ValueError('工程已有部分果冻眼节点，请检查控制对象')
    if any(n in bpy.data.objects for n in (motion.CONTROL,motion.CACHE)):
        raise ValueError('场景已存在同名控制对象')
    previous=[]
    for slot in face.material_slots:
        material=slot.material
        nodes=material.node_tree.nodes
        group=next((n for n in nodes if n.type=='GROUP' and n.node_tree and n.node_tree.name.startswith('澄光 · ')),None)
        if not group or material.library:raise ValueError('请使用 1.0 旧版的 '+slot.name+' 材质')
        previous.append((group,group.node_tree,group.label,group.width,nodes.active))
    prior_groups=set(bpy.data.node_groups)
    try:
        ctrl=motion.create_controls(scene,face)
        motion.pupil_motion(ctrl,scene)
        motion.geometry_motion(ctrl,scene)
        vectors.apply_materials(face)
        face.active_material_index=2
        context.view_layer.update()
        return ctrl
    except Exception:
        for group,original,label,width,active in previous:
            if group.node_tree!=original:group.node_tree=original
            group.label=label
            group.width=width
            group.id_data.nodes.active=active
        if motion.MODIFIER in face.modifiers:face.modifiers.remove(face.modifiers[motion.MODIFIER])
        for group in set(bpy.data.node_groups)-prior_groups:bpy.data.node_groups.remove(group,do_unlink=True)
        for name in (motion.CONTROL,motion.CACHE):
            if name in bpy.data.objects:bpy.data.objects.remove(bpy.data.objects[name],do_unlink=True)
        raise


class MOLIEYES_OT_bind(bpy.types.Operator):
    bl_idname='moli_eyes.bind'
    bl_label='绑定当前眼睛材质'
    bl_description='自动测量选中材质的眼睛范围，添加独立的果冻眼修改器'
    bl_options={'REGISTER','UNDO'}

    suggested: bpy.props.BoolProperty(default=False,options={'HIDDEN','SKIP_SAVE'})
    legacy: bpy.props.BoolProperty(default=False,options={'HIDDEN','SKIP_SAVE'})
    auto_glints: bpy.props.BoolProperty(name='联动同物体高光材质',default=True)

    def execute(self,context):
        try:
            if self.legacy:
                bind_legacy(context)
            else:
                mat=regions.iris_candidate(context.object) if self.suggested else None
                bind(context,mat,self.auto_glints)
        except Exception as error:
            self.report({'ERROR'},str(error) or '请检查眼睛材质和网格')
            return {'CANCELLED'}
        self.report({'INFO'},'已绑定。播放时间轴查看眼部动态')
        return {'FINISHED'}


class MOLIEYES_OT_unbind(bpy.types.Operator):
    bl_idname='moli_eyes.unbind'
    bl_label='解除当前绑定'
    bl_description='移除当前虹膜的果冻眼修改器及专用缓存，恢复原有网格和 UV'
    bl_options={'REGISTER','UNDO'}

    def execute(self,context):
        ctrl=current(context)
        if not ctrl or ctrl.get('yyb_jelly_version')!=3:return {'CANCELLED'}
        universal.unbind(context.object,ctrl)
        return {'FINISHED'}


class MOLIEYES_OT_kick(bpy.types.Operator):
    bl_idname='moli_eyes.kick'
    bl_label='从当前帧回弹'
    bl_description='以当前帧为新的单次回弹起点。播放时间轴或向后拖动查看'
    bl_options={'REGISTER','UNDO'}

    def execute(self,context):
        ctrl=control(context.scene)
        if not ctrl:return {'CANCELLED'}
        ctrl['hit']=float(context.scene.frame_current+context.scene.frame_subframe)
        ctrl.update_tag()
        return {'FINISHED'}


class MOLIEYES_OT_bake(bpy.types.Operator):
    bl_idname='moli_eyes.bake'
    bl_label='烘焙动作回弹'
    bl_description='按预览范围或场景范围采样头、眼骨骼、手动注视与眨眼，在独立动作中保存弹性偏移。修改动作后可重新烘焙'
    bl_options={'REGISTER','UNDO'}

    def execute(self,context):
        ctrl=control(context.scene)
        if not ctrl:return {'CANCELLED'}
        try:
            count=spring.bake(context,ctrl)
        except Exception as error:
            self.report({'ERROR'},str(error))
            return {'CANCELLED'}
        self.report({'INFO'},f'已采样 {count} 帧，回弹已叠加')
        return {'FINISHED'}


class MOLIEYES_OT_clear(bpy.types.Operator):
    bl_idname='moli_eyes.clear'
    bl_label='清除回弹缓存'
    bl_description='清除本插件烘焙的附加动作'
    bl_options={'REGISTER','UNDO'}

    def execute(self,context):
        ctrl=control(context.scene)
        if not ctrl:return {'CANCELLED'}
        try:spring.clear(ctrl)
        except ValueError as err:
            self.report({'ERROR'},str(err))
            return {'CANCELLED'}
        return {'FINISHED'}


class MOLIEYES_OT_reset(bpy.types.Operator):
    bl_idname='moli_eyes.reset'
    bl_label='恢复默认参数'
    bl_description='还原待机、手动注视、弹性和采样参数，暂停叠加缓存'
    bl_options={'REGISTER','UNDO'}

    def execute(self,context):
        ctrl=control(context.scene)
        if not ctrl:return {'CANCELLED'}
        for key,(_,value,_,_) in motion.PROPS.items():ctrl[key]=value
        ctrl.update_tag()
        return {'FINISHED'}


def fields(layout,obj,keys):
    for key in keys:
        layout.prop(obj,'["'+key+'"]',text=motion.PROPS[key][0],slider=True)


def material_picker(layout,context):
    obj=context.object
    if not obj or obj.type!='MESH':
        layout.label(text='请选择眼睛所在的网格物体',icon='MESH_DATA')
        return
    if obj.mode!='OBJECT':
        layout.label(text='切换到物体模式进行绑定',icon='INFO')
        return
    if not obj.material_slots:
        layout.label(text='请先给虹膜分配材质',icon='MATERIAL')
        return
    layout.template_list('MATERIAL_UL_matslots','jelly_slots',obj,'material_slots',
                         obj,'active_material_index',rows=min(5,len(obj.material_slots)),maxrows=6)
    active=obj.active_material
    if not active:
        layout.label(text='当前材质槽为空',icon='INFO')
        return
    if current(context):return
    suggested=regions.iris_candidate(obj)
    auto=context.window_manager.jelly_auto_glints
    layout.prop(context.window_manager,'jelly_auto_glints')
    if suggested and suggested!=active:
        if universal.bound(obj,suggested):
            layout.label(text='已绑定 '+suggested.name+'，选中后调节',icon='CHECKMARK')
        else:
            op=layout.operator('moli_eyes.bind',text='绑定推荐虹膜  '+suggested.name,icon='HIDE_OFF')
            op.suggested=True
            op.auto_glints=auto
    row=layout.row()
    row.scale_y=1.18
    op=row.operator('moli_eyes.bind',text='绑定当前材质  '+active.name,icon='LINKED')
    op.auto_glints=auto
    if legacy_source(obj):
        layout.operator('moli_eyes.bind',text='同时升级 1.0 旧版向量材质',icon='NODETREE').legacy=True


class MOLIEYES_PT_controls(bpy.types.Panel):
    bl_label='Moli · 果冻眼'
    bl_idname='MOLIEYES_PT_controls'
    bl_space_type='VIEW_3D'
    bl_region_type='UI'
    bl_category='果冻眼'

    def draw(self,context):
        layout=self.layout
        ctrl=control(context.scene)
        if not ctrl or ctrl.get('yyb_jelly_version')==3:
            material_picker(layout,context)
        if not ctrl:return
        generic=ctrl.get('yyb_jelly_version')==3
        if generic:
            box=layout.box()
            box.label(text='已绑定  '+ctrl['iris'].name,icon='CHECKMARK')
            count=ctrl['glint_count']
            box.label(text=('双眼' if ctrl['eye_count']==2 else '单区')+('  ·  UV 折射' if ctrl['uv_mode'] else '  ·  网格形变'))
            for i in range(count):
                glint=ctrl.get('glint'+str(i))
                if glint:box.label(text='联动  '+glint.name,icon='MATERIAL')
        layout.use_property_decorate=False
        fields(layout,ctrl,['enabled'])
        col=layout.column()
        col.active=ctrl['enabled']
        fields(col,ctrl,['amount','idle','speed','focus','stretch'])
        if not generic or ctrl['glint_count']:fields(col,ctrl,['gloss'])
        box=col.box()
        box.label(text='手动注视',icon='HIDE_OFF')
        fields(box,ctrl,['lookx','looky'])
        box=col.box()
        box.label(text='弹簧',icon='FORCE_HARMONIC')
        fields(box,ctrl,['frequency','damping','impulse'])
        box.operator('moli_eyes.kick',icon='PLAY')
        if ctrl['hit']>-10000:box.label(text=f"回弹起点  {ctrl['hit']:.1f} 帧")
        layout.operator('moli_eyes.reset',icon='LOOP_BACK')
        if generic:layout.operator('moli_eyes.unbind',icon='UNLINKED')


class MOLIEYES_PT_spring(bpy.types.Panel):
    bl_label='动作跟随'
    bl_idname='MOLIEYES_PT_spring'
    bl_space_type='VIEW_3D'
    bl_region_type='UI'
    bl_category='果冻眼'
    bl_parent_id='MOLIEYES_PT_controls'

    @classmethod
    def poll(cls,context):return control(context.scene) is not None

    def draw(self,context):
        scene=context.scene
        ctrl=control(scene)
        layout=self.layout
        fields(layout,ctrl,['head','gaze','blink'])
        if scene.use_preview_range:
            layout.label(text=f'预览范围  {scene.frame_preview_start} – {scene.frame_preview_end}')
        else:layout.label(text=f'场景范围  {scene.frame_start} – {scene.frame_end}')
        layout.operator('moli_eyes.bake',icon='ACTION')
        if ctrl.get('range'):
            fields(layout,ctrl,['use_bake'])
            layout.label(text=ctrl['range'])
            layout.operator('moli_eyes.clear',icon='X')


class MOLIEYES_PT_lighting(bpy.types.Panel):
    bl_label='角膜与主光'
    bl_idname='MOLIEYES_PT_lighting'
    bl_space_type='VIEW_3D'
    bl_region_type='UI'
    bl_category='果冻眼'
    bl_parent_id='MOLIEYES_PT_controls'
    bl_options={'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls,context):
        ctrl=current(context)
        return bool(ctrl and ctrl.get('yyb_jelly_version')==2)

    def draw(self,context):
        ctrl=control(context.scene)
        mat=ctrl['face'].material_slots[2].material
        n=next((n for n in mat.node_tree.nodes if n.type=='GROUP' and '日光倒影' in n.inputs),None)
        if n:
            for name in ('日光倒影','角膜曲率','弧光跟随','角膜反射','视差','下弦亮度','暗部保底'):
                self.layout.prop(n.inputs[name],'default_value',text=name,slider=True)


class MOLIEYES_PT_material(bpy.types.Panel):
    bl_label='Moli · 果冻眼'
    bl_idname='MOLIEYES_PT_material'
    bl_space_type='PROPERTIES'
    bl_region_type='WINDOW'
    bl_context='material'

    @classmethod
    def poll(cls,context):
        obj=context.object
        return bool(obj and obj.type=='MESH' and obj.active_material and obj.active_material==context.material)

    def draw(self,context):
        layout=self.layout
        ctrl=current(context)
        if ctrl:
            fields(layout,ctrl,['enabled','amount','idle'])
            if ctrl.get('yyb_jelly_version')==3:layout.operator('moli_eyes.unbind')
        else:
            layout.prop(context.window_manager,'jelly_auto_glints')
            op=layout.operator('moli_eyes.bind',text='绑定当前材质  '+context.material.name,icon='HIDE_OFF')
            op.auto_glints=context.window_manager.jelly_auto_glints
        layout.label(text='完整设置在 3D 视图 → N → 果冻眼')


CLASSES=(MOLIEYES_OT_bind,MOLIEYES_OT_unbind,MOLIEYES_OT_kick,MOLIEYES_OT_bake,MOLIEYES_OT_clear,
         MOLIEYES_OT_reset,MOLIEYES_PT_controls,MOLIEYES_PT_spring,MOLIEYES_PT_lighting,MOLIEYES_PT_material)


def register():
    bpy.types.WindowManager.jelly_auto_glints=bpy.props.BoolProperty(name='自动联动高光',default=True,
        description='按名称和相对位置识别同物体上的眼神光材质')
    for cls in CLASSES:bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):bpy.utils.unregister_class(cls)
    del bpy.types.WindowManager.jelly_auto_glints

