# Blender to Unity model pipeline

Describe a 3D model in a short Python recipe and run one command. The pipeline builds the model in Blender, renders previews, imports it into an isolated copy of your Unity HDRP project, checks it in Play Mode, and only then publishes the prefab and a study scene to your project.

```powershell
python <pipeline>/run.py ArtSource/Studies/GoldRing
```

- **Your open editor is not involved.** Unity runs in a separate project in `Library/ModelStudio`.
- **References survive a rebuild.** Existing GUIDs are kept. A GUID conflict stops the build before any file is written.
- **Project specifics stay outside.** Paths, materials, shaders and extra checks live in one folder of your project. The core knows nothing about them.

## Requirements

- Python 3.10 or later. No pip packages.
- Blender 4.5 LTS.
- An activated Unity Editor of the version in `ProjectSettings/ProjectVersion.txt`, an HDRP project, and a GPU.

The pipeline is tested on Windows. It looks for Blender in `%LOCALAPPDATA%/Programs/BlenderPortable`, `PATH` and `C:/Program Files`, and for Unity in the default Unity Hub folder. For other locations, and on other systems, set `BLENDER_EXE` and `UNITY_EXE` to the full paths of the executables.

## Quick start

1. Clone this repository anywhere, for example to `Tools/ModelPipeline` in your Unity project.
2. Copy `example/ArtSource` to the root of the Unity project.
3. Build the example without publishing it:

```powershell
python Tools/ModelPipeline/run.py ArtSource/Studies/GoldRing --preview-only
```

4. Look at `UnityOblique.png` in the folder that the command prints. Run the command without `--preview-only` to publish the model.

The first run imports all packages and takes much longer than later ones.

## Recipes

A recipe is a `build.py` in its own folder. It contains geometry, materials and optional motion. The pipeline adds light, cameras, export and saving.

```python
import bpy
from studio import material

gold = material("Gold", (.84, .46, .115), metal=.9, rough=.2)
bpy.ops.mesh.primitive_torus_add(major_radius=2, minor_radius=.32)
bpy.context.object.data.materials.append(gold)
```

Rules:

- The folder name becomes the name of the prefab and the scene. Names start with a Latin letter and then use Latin letters, digits, `-` and `_`.
- +Z is up in Blender and becomes +Y in Unity. The size is free: cameras and lights adapt to the bounds of the model.
- Every visible mesh needs a material from `studio.material`. Arbitrary Blender node graphs do not transfer to HDRP.
- Join parts that never move against each other. Keep a separate object for each part that moves or that the game must address. Empties are allowed and arrive as transforms.
- A model is static or has one looping clip: frames 1 to 145 at 24 frames per second, with equal first and last poses.
- A mesh with `hide_render = True` is exported but is not checked or measured. Your extension must take care of it.

Optional globals in `build.py`:

| Name | Meaning |
| --- | --- |
| `ASSET` | Name of the FBX and the asset folder, if it differs from the recipe folder |
| `SCENE_GROUP` | Subfolder for the study scene |

### The `studio` module

| Name | Purpose |
| --- | --- |
| `material(name, color, metal, rough, emit, texture, mask, normal, emission)` | A material for Blender and HDRP/Lit. The last four are names of PNG images in `root/"Maps"`, without the extension |
| `materials[mat].update(...)` | Set maps that the recipe made later, for example `texture="Hull", mask="HullMask", normal="HullNormal"`. The images must exist in Blender as `<name>.png` |
| `obj(name, data, parent)` | Add an object, or an empty without `data` |
| `spin(ob, turns)` | Rotate around local Z for a whole number of turns per loop |
| `Shell` | Collect many rigid parts in one mesh: `face`, `sweep`, `ring`, `finish` |
| `repeats`, `xyz` | Place ring segments in a circle, polar coordinates |
| `root` | Working folder of the build |

Colors are linear. A mask holds metallic, occlusion, detail mask and smoothness in RGBA. Normal maps are in tangent space.

## Configure it for your project

The pipeline looks for `ModelPipeline/settings.json` in the folders above the recipe. The folder that holds `ModelPipeline` is the recipe root.

```text
ArtSource/
  ModelPipeline/
    settings.json     required, may be {}
    library.py        optional, runs in Blender before each recipe
    maps.py           optional, runs in Blender first, for example to bake textures
    *.cs              optional, editor code for the isolated Unity project
  Studies/GoldRing/build.py
```

### settings.json

| Key | Default | Meaning |
| --- | --- | --- |
| `project` | `""` | Unity project, relative to the recipe root. Empty means the project around it |
| `assets` | `Assets/Models` | Each model gets a folder here |
| `scenes` | `Assets/Models/Studies` | Study scenes |
| `copy` | `["Assets/Settings"]` | Files and folders that the isolated project needs: render pipeline assets, and the scripts and shaders that your extension uses. Include the `.asmdef` of copied scripts |
| `layer` | `Default` | Layer of the model |
| `clip`, `controller` | `Loop`, `Model` | Names of the animation clip and the controller |
| `normalScale` | `1.0` | Normal map strength in HDRP/Lit |
| `blender` | `4.5` | Blender release to look for |

`Packages` and `ProjectSettings` are always copied. An unknown key is an error.

### library.py

Recipes can import each public name of this module from `studio`, next to the built-in names. Use it for a shared material library and for helpers. Two functions are hooks:

- `describe(recipe)` gets the globals of the recipe and returns a dictionary. It is added to `model.json`, where the Unity extension can read it.
- `before_export(materials)` runs after the renders and before the export to Unity.

### Unity extension

A subclass of `ModelExtension` in a `.cs` file next to the settings is found automatically.

| Method | When |
| --- | --- |
| `OnImport(ModelImporter)` | Before the last FBX import, to remap extra materials |
| `OnPrefab(GameObject)` | Before the prefab is saved, to add components, effects or colliders |
| `OnScene(GameObject, Camera)` | Before the study scene is saved, to add camera controls or lights |
| `IsExtra(Renderer)` | Return true for a renderer that is not part of the body |
| `OnPlay(Camera)`, `OnVerify(Camera)` | In Play Mode. Throw an exception to reject the model |

`ModelStudio.Data<T>()` reads `model.json` as your own type. `ModelStudio.Asset<T>(file, create)` loads or creates an asset that is published with the model. `ModelStudio.LightAt(...)` adds a light. The published prefab can only refer to scripts and shaders that exist in your project, so keep them there and list them in `copy`.

[example/ArtSource/ModelPipeline](example/ArtSource/ModelPipeline) uses these parts together: a recipe marks objects with `solid()`, and Unity adds mesh colliders to them.

## Results

| Place | Content |
| --- | --- |
| Next to `build.py` | `.blend` with packed maps |
| `Library/ModelStudio/Output/<path of the recipe>/` | GLB, maps, two Blender renders, three Unity captures, optional MP4 |
| `<assets>/<ASSET>/` | FBX, maps, HDRP materials, prefab, lighting profile, controller |
| `<scenes>/[SCENE_GROUP/]<recipe>.unity` | Study scene |

| Option | Effect |
| --- | --- |
| `--preview-only` | Build and check, but publish nothing. Files stay in `Library/ModelStudio/Job` until the next run |
| `--video` | Also render a six-second video. An optional `movie_motion.py` next to `build.py` can move parts in it: `meshes` holds the imported objects |

The build checks the import, materials, layer, looping motion and three rendered frames. The summary counts mesh sections, not measured draw calls.

Published files are generated. Do not edit them by hand, because the next build replaces them. Use the prefab in your own scenes. Files that a model no longer needs are not deleted.

## Errors

Read the message first, then the log that it names in `Library/ModelStudio`: `blender.log`, `movie.log` or `unity.log`. Run one build at a time. If a build was killed, make sure that its Blender and Unity have stopped, then delete `Library/ModelStudio/running.lock`.

## Agents

The instructions for coding agents are in [.claude/skills/blender-to-unity/SKILL.md](.claude/skills/blender-to-unity/SKILL.md). Claude Code finds the skill when it works with files of this repository. To offer it in a whole project, copy the `blender-to-unity` folder to `.claude/skills` of the project, or to the skill folder that your agent uses. `AGENTS.md` leads other agents to the same file.

## Tests

```powershell
python -B -m unittest test_run
```
