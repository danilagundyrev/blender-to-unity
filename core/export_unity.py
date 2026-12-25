"""Export rigid animation and HDRP input maps from the packed Blender study."""
from pathlib import Path
import bpy

import json
import os

root = Path(os.environ["MODEL_JOB"])
job = json.loads((root/"model.json").read_text())
destination = root/"Unity"
destination.mkdir(exist_ok=True)
bpy.context.scene.frame_set(1)
textures = {m[key] for m in job["materials"] for key in ("texture", "mask", "normal", "emission") if m[key]}
for key in textures:
    image = bpy.data.images[key + ".png"]
    (destination / image.name).write_bytes(image.packed_file.data)

for mat in bpy.data.materials:
    mat.name = mat.name.split(" | ")[0]
bpy.ops.export_scene.fbx(filepath=str(destination / (job["asset"]+".fbx")),
    object_types={'EMPTY','MESH'}, axis_forward='-Z', axis_up='Y',
    apply_scale_options='FBX_SCALE_UNITS', path_mode='STRIP',
    bake_anim=job["animated"], bake_anim_use_all_actions=False, bake_anim_use_nla_strips=False,
    bake_anim_simplify_factor=0, use_triangles=True, use_tspace=True)
