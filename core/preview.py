"""Render a looping six-second camera study from the exported GLB."""
from pathlib import Path
import math
import json
import runpy
import struct
import bpy
from mathutils import Vector

import os
root=Path(os.environ["MODEL_JOB"])
job=json.loads((root/"model.json").read_text())
center=Vector(job['center'])
asset=job['asset']
glb=root/(asset+'.glb')
with glb.open('rb') as f:
    f.seek(12)
    length,kind=struct.unpack('<I4s',f.read(8))
    doc=json.loads(f.read(length))
if job['animated']:
    assert len(doc['animations'])==1
assert all('bufferView' in img for img in doc.get('images',[]))
print('Verified clip and embedded textures:',len(doc.get('images',[])))
bpy.ops.wm.open_mainfile(filepath=str(root/(asset+'.blend')))
sc=bpy.context.scene
for ob in list(sc.objects):
    if ob.type in ('MESH','EMPTY'):
        bpy.data.objects.remove(ob,do_unlink=True)
bpy.ops.import_scene.gltf(filepath=str(glb))
meshes=[ob for ob in sc.objects if ob.type=='MESH']
print("Imported",len(meshes),"meshes,",sum(len(ob.data.loop_triangles) for ob in meshes),"triangles")
def matrices(frame):
    sc.frame_set(frame)
    return [ob.matrix_world.copy() for ob in meshes]
start=matrices(1)
end=matrices(145)
def distance(a,b):
    return sum((a[i]-b[i]).length for i in range(4))
assert all(distance(a,b)<.001 for a,b in zip(start,end))
if job['animated']:
    assert any(distance(a,b)>.001 for frame in (37, 14) for a,b in zip(start,matrices(frame)))
prefs=bpy.context.preferences.addons['cycles'].preferences
if 'OPTIX' in {device[0] for device in prefs.get_device_types(bpy.context)}:
    prefs.compute_device_type='OPTIX'
prefs.refresh_devices()
for gpu in prefs.devices:
    gpu.use=gpu.type=='OPTIX'
if any(gpu.use for gpu in prefs.devices):
    sc.cycles.device='GPU'
    sc.cycles.denoiser='OPTIX'
motion=Path(os.environ["MODEL_SOURCE"])/"movie_motion.py"
if motion.is_file():
    sc.frame_set(1)
    runpy.run_path(str(motion), init_globals={"meshes": meshes})
cam=sc.camera
for frame in range(1,146):
    t=(frame-1)*math.tau/144
    a=.45+.55*math.sin(t)
    tilt=.55+.52*math.cos(t)
    cam.location=center+Vector((math.sin(tilt)*math.sin(a),-math.sin(tilt)*math.cos(a),math.cos(tilt)))*10*job["scale"]
    cam.rotation_euler=(center-cam.location).to_track_quat('-Z','Y').to_euler()
    cam.keyframe_insert(data_path="location",frame=frame)
    cam.keyframe_insert(data_path="rotation_euler",frame=frame)
sc.frame_end=144
sc.cycles.samples=16
sc.render.use_persistent_data=True
sc.render.resolution_x=960
sc.render.resolution_y=960
sc.render.image_settings.file_format='FFMPEG'
sc.render.ffmpeg.format='MPEG4'
sc.render.ffmpeg.codec='H264'
sc.render.ffmpeg.constant_rate_factor='HIGH'
sc.render.filepath=str(root/(asset+'.mp4'))
bpy.ops.render.render(animation=True)
