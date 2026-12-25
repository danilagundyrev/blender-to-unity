"""Blender entry point. The recipe supplies geometry, the studio owns output."""
import bpy
import json
import os
import re
import runpy
import sys
from pathlib import Path
from mathutils import Vector

tools = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
extension = Path(os.environ["MODEL_EXTENSION"])
sys.path[:0] = [str(tools), str(extension)]
import studio

# Recipes import the names of the project library from studio too.
library = None
if (extension/"library.py").is_file():
    import library
    for name, value in vars(library).items():
        if name.startswith("_") or name in ("describe", "before_export"):
            continue
        if getattr(studio, name, value) is not value:
            raise ValueError(f"library.py redefines studio.{name}")
        setattr(studio, name, value)

root = studio.root
source = Path(os.environ["MODEL_SOURCE"])
recipe = runpy.run_path(str(source/"build.py"), run_name="__main__")
asset = recipe.get("ASSET", source.name)
if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", asset):
    raise ValueError("Invalid ASSET name")
sc = bpy.context.scene
sc.frame_set(1)
bpy.context.view_layer.update()
# A mesh hidden from renders belongs to the project extension, not to the body.
meshes = [ob for ob in sc.objects if ob.type == "MESH" and not ob.hide_render]
if not meshes or any(not ob.data.polygons or not ob.data.materials for ob in meshes):
    raise ValueError("Every model needs geometry with materials")
used = {slot.material for ob in meshes for slot in ob.material_slots}
if not used.issubset(studio.materials):
    raise ValueError("Use studio.material for every mesh material")
materials = [item for m,item in studio.materials.items() if m in used]
if any(not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", item["name"]) for item in materials):
    raise ValueError("Material identifiers must use letters, digits, underscores or hyphens")
if len({item['name'] for item in materials}) != len(materials):
    raise ValueError("Material names must be unique before the | separator")
points = [ob.matrix_world @ Vector(p) for ob in meshes for p in ob.bound_box]
lo = Vector([min(axis) for axis in zip(*points)])
hi = Vector([max(axis) for axis in zip(*points)])
center = (lo+hi)*.5
scale = max(hi-lo)/6.76
animated = any(ob.animation_data and ob.animation_data.action for ob in sc.objects)
job = dict(asset=asset, scene=source.name, group=recipe.get("SCENE_GROUP", ""),
           materials=materials, animated=animated, center=list(center), scale=scale)
if hasattr(library, "describe"):
    extra = library.describe(recipe)
    if set(extra) & set(job):
        raise ValueError(f"describe() must not replace {set(extra) & set(job)}")
    job.update(extra)
(root/"model.json").write_text(json.dumps(job))
bpy.ops.export_scene.gltf(filepath=str(root/(asset+'.glb')),export_format='GLB',export_tangents=True,use_renderable=True,
                         export_animation_mode='SCENE', export_anim_scene_split_object=False,export_frame_range=True,export_force_sampling=True)

# Render rig, excluded from the game asset.
def aim(ob,at):
    ob.rotation_euler=(Vector(at)-ob.location).to_track_quat('-Z','Y').to_euler()
def light(name,position,color,power,size):
    data=bpy.data.lights.new(name,'AREA')
    data.energy=power*scale**2
    data.color=color
    data.shape='DISK'
    data.size=size*scale
    ob=studio.obj(name,data)
    ob.location=center+Vector(position)*scale
    aim(ob,center)
light('Key',(-4,-4,7),(1,.89,.73),820,4.2)
light('Rim',(1,5,3),(.48,.73,1),760,3.8)
light('Reflection',(6,-1,.3),(1,.56,.24),390,3)
light('Under',(-1,-3,-3),(.43,.58,1),140,3.5)
camera=studio.obj('Study',bpy.data.cameras.new('Study'))
sc.camera=camera
camera.data.type='ORTHO'
camera.data.ortho_scale=7.6*scale
camera.location=center+Vector((4,-8,6.25))*scale
camera.data.clip_start=.01*scale
camera.data.clip_end=100*scale
aim(camera,center)
sc.world=bpy.data.worlds.new("Void")
sc.world.color=(.008,.013,.028)
sc.render.engine='CYCLES'
sc.cycles.samples=24
sc.cycles.use_denoising=True
sc.render.resolution_x=sc.render.resolution_y=1100
sc.render.resolution_percentage=100
sc.view_settings.exposure=-.55
sc.view_settings.view_transform='AgX'
sc.view_settings.look='AgX - Medium High Contrast'
sc.use_nodes=True
tree=sc.node_tree
tree.nodes.clear()
rl=tree.nodes.new('CompositorNodeRLayers')
rl.location=(-340,0)
glow=tree.nodes.new('CompositorNodeGlare')
glow.glare_type='FOG_GLOW'
glow.quality='HIGH'
comp=tree.nodes.new('CompositorNodeComposite')
comp.location=(320,0)
tree.links.new(rl.outputs[0],glow.inputs[0])
tree.links.new(glow.outputs[0],comp.inputs[0])
bpy.ops.object.select_all(action='DESELECT')
for area in bpy.context.screen.areas:
    if area.type=='VIEW_3D':
        area.spaces.active.region_3d.view_distance=9*scale
        area.spaces.active.region_3d.view_location=center
        area.spaces.active.overlay.show_overlays=False
        area.spaces.active.shading.color_type='MATERIAL'
bpy.ops.file.pack_all()
bpy.ops.wm.save_as_mainfile(filepath=str(root/(asset+'.blend')))
prefs=bpy.context.preferences.addons['cycles'].preferences
if 'OPTIX' in {device[0] for device in prefs.get_device_types(bpy.context)}:
    prefs.compute_device_type='OPTIX'
prefs.refresh_devices()
for gpu in prefs.devices:
    gpu.use=gpu.type=='OPTIX'
if any(gpu.use for gpu in prefs.devices):
    sc.cycles.device='GPU'
    sc.cycles.denoiser='OPTIX'
def render(name):
    sc.render.filepath=str(root/(name+'.png'))
    bpy.ops.render.render(write_still=True)
render('Oblique')
camera.location=center+Vector((0,0,10))*scale
camera.rotation_euler=(0,0,0)
render('Top')

if hasattr(library, "before_export"):
    library.before_export(materials)
runpy.run_path(str(tools/"export_unity.py"))
