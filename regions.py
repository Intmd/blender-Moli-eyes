"""Measure the active material in object space. No UV template or rig is assumed."""
from dataclasses import dataclass
import re
import unicodedata

import numpy as np
from mathutils import Vector


def normalized(name):
    name = unicodedata.normalize('NFKC', name).casefold()
    return re.sub(r'[ ._-]+', '', re.sub(r'\.\d{3}$', '', name))


def is_glint(name):
    key = normalized(name)
    return (key in {'hl', 'hl1', 'hl2', 'glint', 'highlight', 'catchlight'} or
            any(tag in key for tag in ('eyehi', 'eyeglint', 'catchlight', 'eyeshine', '瞳光',
                 '眼光', '眼高光', '眼睛高光', '眼神光', '瞳高光', '瞳ハイライト', 'ハイライト')))


def iris_candidate(obj):
    if not obj or obj.type != 'MESH':
        return None
    for slot in obj.material_slots:
        key = normalized(slot.name)
        if key in ('iris', 'irises', 'eyes', 'eye', '瞳', '虹膜', '瞳孔', '眼珠', '瞳仁', '黒目'):
            return slot.material
    return None


def unit(v, fallback):
    return v.normalized() if v.length > 1e-8 else Vector(fallback)


@dataclass
class Eye:
    center: Vector
    x: Vector
    y: Vector
    normal: Vector
    rx: float
    ry: float
    uv_x: Vector
    uv_y: Vector
    shared: bool
    curved: bool


def split_patches(polygons):
    neighbors = {}
    for p in polygons:
        for i in p.vertices:
            neighbors.setdefault(i, set()).update(p.vertices)
    islands = []
    while neighbors:
        work = {next(iter(neighbors))}
        patch = set()
        while work:
            i = work.pop()
            if i not in patch:
                patch.add(i)
                work.update(neighbors.pop(i) - patch)
        islands.append(patch)
    # Choose by surface area so a small dense decal cannot become the eye origin.
    area = {i: 0.0 for i in range(len(islands))}
    owners = {v: i for i, patch in enumerate(islands) for v in patch}
    for p in polygons:
        area[owners[p.vertices[0]]] += p.area
    order = sorted(area, key=area.get, reverse=True)
    patches = [islands[order[0]]]
    if len(order)>1 and area[order[1]] >= .19 * area[order[0]]:
        patches.append(islands[order[1]])
    return patches


def measure(obj, material):
    mesh = obj.data
    slots = {i for i, slot in enumerate(obj.material_slots) if slot.material == material}
    polygons = [p for p in mesh.polygons if p.material_index in slots]
    if not polygons:
        raise ValueError('当前材质没有分配给网格面，请选择虹膜材质')
    shared = {v for p in mesh.polygons if p.material_index not in slots for v in p.vertices}
    positions = np.empty(len(mesh.vertices)*3, dtype=np.float32)
    mesh.vertices.foreach_get('co', positions)
    positions = positions.reshape((-1, 3)).astype(float)
    patches = split_patches(polygons)
    uv = next((layer for layer in mesh.uv_layers if layer.active_render), mesh.uv_layers.active)
    inverse = obj.matrix_world.to_3x3().inverted_safe()
    up = unit(inverse @ Vector((0, 0, 1)), (0, 0, 1))
    horizontal = unit(inverse @ Vector((1, 0, 0)), (1, 0, 0))
    front = unit(inverse @ Vector((0, -1, 0)), (0, -1, 0))
    if len(patches) == 2:
        separation = Vector(positions[list(patches[1])].mean(0) - positions[list(patches[0])].mean(0))
        if separation.dot(horizontal) < 0:
            separation.negate()
        horizontal = unit(separation, horizontal)
    eyes = []
    for patch in patches:
        faces = [p for p in polygons if p.vertices[0] in patch]
        co = positions[list(patch)]
        if len(co)<3:
            raise ValueError('虹膜面缺少有效顶点')
        origin = co.mean(0)
        _, values, axes = np.linalg.svd(co-origin, full_matrices=False)
        if values[1] < 1e-10:
            raise ValueError('材质区域的面积过小')
        curved = bool(values[2] > .48 * values[1])
        normal = Vector(axes[-1])
        face_normal = sum((p.normal*p.area for p in faces), Vector())
        if curved:
            normal = front.copy()
        elif normal.dot(face_normal if face_normal.length > 1e-12 else front) < 0:
            normal.negate()
        x = horizontal - normal * normal.dot(horizontal)
        if x.length < .2:
            x = up.cross(normal)
        x = unit(x, axes[1])
        y = unit(normal.cross(x), axes[0])
        if y.dot(up)<0:
            y.negate()
        projection = np.column_stack((x, y))
        xy = (co-origin) @ projection
        low, high = xy.min(0), xy.max(0)
        rx, ry = (high-low) * .5
        center = Vector(origin + projection @ ((low+high)*.5))
        if min(rx,ry) < 1e-9:
            raise ValueError('无法确定该材质的眼睛尺寸')
        # Fit local U and V slopes separately, so mirrored atlases move in the same direction.
        uv_x, uv_y = Vector(), Vector()
        if uv and not curved:
            loops = [k for p in faces for k in p.loop_indices]
            coords = positions[[mesh.loops[k].vertex_index for k in loops]]
            tex = np.array([uv.data[k].uv[:] for k in loops])
            domain = ((coords-np.array(center)) @ projection) / (rx,ry)
            offset = tex-tex.mean(0)
            slope = np.linalg.lstsq(domain-domain.mean(0), offset, rcond=None)[0]
            residual = offset - (domain-domain.mean(0)) @ slope
            if np.linalg.norm(residual) < .42 * np.linalg.norm(offset):
                uv_x, uv_y = (Vector((u,v,0)) for u,v in slope)
        eyes.append(Eye(center,x,y,normal,float(rx),float(ry),uv_x,uv_y,bool(patch & shared),curved))
    if not any(not e.shared or e.uv_x.length+e.uv_y.length>1e-7 for e in eyes):
        if all(patch.issubset(shared) for patch in patches):
            raise ValueError('虹膜区域仅含共享边界且缺少可用 UV，请单独分离虹膜网格')
    return eyes, uv.name if uv else ''


def glints(obj, iris, eyes):
    found = []
    for i, slot in enumerate(obj.material_slots):
        if not slot.material or slot.material == iris or not is_glint(slot.name):
            continue
        # Require actual overlap with the measured eyes, not just a suggestive name.
        vertices = {v for p in obj.data.polygons if p.material_index==i for v in p.vertices}
        def in_eye(v):
            pos = obj.data.vertices[v].co
            return any((pos-e.center).length < max(e.rx,e.ry)*1.72 for e in eyes)
        if vertices and all(in_eye(v) for v in vertices):
            if slot.material not in found:
                found.append(slot.material)
    return found

