"""Mesh, material and motion helpers for recipes. The project library adds its own names here."""
import bpy
import math
import os
import bmesh

from math import sin, cos, pi, tau


from pathlib import Path

root = Path(os.environ["MODEL_JOB"])
materials = {}
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.fps = 24
sc.frame_end = 145
bpy.context.preferences.filepaths.save_version = 0

def image_node(m, key, linear=False):
    """Load Maps/<key>.png into the node graph of a material. Returns the color output."""
    n = m.node_tree.nodes.new('ShaderNodeTexImage')
    n.image = bpy.data.images.load(str(root / 'Maps' / (key+'.png')), check_existing=True)
    if linear:
        n.image.colorspace_settings.name = 'Non-Color'
    return n.outputs[0]

def material(name, color, metal, rough, emit=0, texture='', mask='', normal='', emission=''):
    """Create a material that exists in Blender and in HDRP/Lit.

    The last four are names of images in Maps. A mask holds metallic, occlusion, detail
    mask and smoothness in RGBA. The part of the name after ' | ' is a note for Blender.
    """
    m = bpy.data.materials.new(name)
    m.diffuse_color = (*color, 1)
    m.use_nodes = True
    nodes = m.node_tree.nodes
    link = m.node_tree.links.new
    bs = nodes.get("Principled BSDF")
    bs.inputs['Base Color'].default_value = (*color, 1)
    bs.inputs['Metallic'].default_value = metal
    bs.inputs['Roughness'].default_value = rough
    if emit:
        bs.inputs['Emission Color'].default_value = (*color, 1)
        bs.inputs['Emission Strength'].default_value = emit
    if texture:
        link(image_node(m, texture), bs.inputs['Base Color'])
    if emission:
        link(image_node(m, emission), bs.inputs['Emission Color'])
    if mask:
        packed = image_node(m, mask, True)
        split = nodes.new('ShaderNodeSeparateColor')
        link(packed, split.inputs[0])
        link(split.outputs[0], bs.inputs['Metallic'])
        invert = nodes.new('ShaderNodeMath')
        invert.operation = 'SUBTRACT'
        invert.inputs[0].default_value = 1
        link(packed.node.outputs['Alpha'], invert.inputs[1])
        link(invert.outputs[0], bs.inputs['Roughness'])
    if normal:
        bump = nodes.new('ShaderNodeNormalMap')
        link(image_node(m, normal, True), bump.inputs['Color'])
        link(bump.outputs[0], bs.inputs['Normal'])
    materials[m] = dict(name=name.split(' | ')[0], color=list(color), metallic=metal, smoothness=1-rough,
                        glow=emit*2, texture=texture, mask=mask, normal=normal, emission=emission)
    return m

def xyz(r,a,z):
    return (r*cos(a), r*sin(a), z)

def obj(name, data=None, parent=None):
    ob = bpy.data.objects.new(name, data)
    sc.collection.objects.link(ob)
    ob.parent = parent
    return ob

def spin(ob, turns):
    for frame in [1,145]:
        if frame != 1:
            ob.rotation_euler.z += tau*turns
        ob.keyframe_insert(data_path="rotation_euler",index=2,frame=frame)
    for fc in ob.animation_data.action.fcurves:
        for key in fc.keyframe_points:
            key.interpolation = 'LINEAR'

# Batch every rigid part, retaining separate materials and a UV per face corner.
class Shell:
    def __init__(self):
        self.v, self.f, self.uv, self.mats, self.indices = [],[],[],[],[]
    def face(self,ids,m,uv=None):
        self.f.append(ids)
        if m not in self.mats:
            self.mats.append(m)
        self.indices.append(self.mats.index(m))
        self.uv.extend(uv or [(0,0)]*len(ids))
    def sweep(self,rows,m,edges=None,offset=0):
        base, w, h = len(self.v),len(rows[0]),len(rows)
        for row in rows:
            self.v.extend(row)
        for i in range(h-1):
            for j in range(w):
                a = base+i*w+j
                b = base+i*w+(j+1)%w
                u,v = (j/4+offset),i/(h-1)
                self.face([a,b,b+w,a+w],edges.get(j,m) if edges else m,
                          [(u,v),(u+.25,v),(u+.25,v+1/(h-1)),(u,v+1/(h-1))])
        self.face(list(reversed(range(base,base+w))), m)
        self.face(list(range(base+(h-1)*w,base+h*w)),m)
    def ring(self,r,z,width,height,m,start=0,length=tau,bevel=.22,steps=None):
        steps = steps or max(1,math.ceil(72*length/tau))
        x,y = width/2,height/2
        b = min(x,y)*bevel
        shape=[(-x,y-b),(-x+b,y),(x-b,y),(x,y-b),(x,-y+b),(x-b,-y),(-x+b,-y),(-x,-y+b)]
        if length < .15 or max(width,height) < .05:
            shape=[(-x,y),(x,y),(x,-y),(-x,-y)]
        rows=[[xyz(r+dr,start+length*i/steps,z+dz) for dr,dz in shape] for i in range(steps+1)]
        self.sweep(rows,m)
    def finish(self,name,parent=None,open_surface=False):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(self.v,[],self.f)
        mesh.update()
        for m in self.mats:
            mesh.materials.append(m)
        uv = mesh.uv_layers.new()
        for i,coords in enumerate(self.uv):
            uv.data[i].uv = coords
        for p,index in zip(mesh.polygons,self.indices):
            p.material_index = index
        bm = bmesh.new()
        bm.from_mesh(mesh)
        if not open_surface:
            bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts)>4])
        bm.to_mesh(mesh)
        bm.free()
        return obj(name,mesh,parent)

def repeats(batch,n,r,z,width,height,frac,m,phase=0):
    for i in range(n):
        batch.ring(r,z,width,height,m,(i+phase-frac/2)*tau/n,frac*tau/n)
