---
name: blender-to-unity
description: Build, change or publish a 3D model for a Unity HDRP project from a Python recipe with the Blender to Unity model pipeline, or adapt that pipeline to a project. Use for tasks about a build.py model recipe, run.py, a ModelPipeline folder, settings.json, library.py, or a ModelExtension, and when the user wants a new procedural model, prop or ship in Unity.
---

# Blender to Unity models

`<pipeline>` is the folder that contains `run.py`. If this skill was copied out of the repository, search the project for a `run.py` next to `core/ModelStudio.cs`. `<pipeline>/README.md` is the full reference.

## First, find the project settings

Search for `ModelPipeline/settings.json`. The folder above `ModelPipeline` is the recipe root.

- **Found:** read `library.py` and any `README.md` in that folder. They define the materials, helpers and rules of this project. Read one existing recipe of the same kind before you write a new one.
- **Not found:** the project is not set up yet. Copy `<pipeline>/example/ArtSource` to the Unity project root, then set `assets`, `scenes`, `copy` and `layer` in `settings.json`. Do this only if the user wants the pipeline in this project.

## Build a model

1. Write `<recipe root>/<group>/<Name>/build.py`. It contains only geometry, materials and motion. Do not add lights, cameras, export or saving.
2. Check it without publishing:

   ```
   python -B <pipeline>/run.py <recipe root>/<group>/<Name> --preview-only
   ```

3. Read the summary line that starts with `HDRP OK`. Then look at the images in the printed folder: `UnityOblique.png` for the overall look, `UnityTop.png` for the silhouette, `UnitySide.png` for joints and heights. A build that passes can still look wrong.
4. Correct the recipe and repeat from step 2.
5. Publish with the same command without `--preview-only`. This writes to the user's Unity project, so do it when the user asked for the model there and not only for a preview.

Tell the user the triangle count, what you saw in the images, and the path of the scene.

## Rules that are easy to miss

- Run one build at a time. All builds of a project share `Library/ModelStudio`.
- A build takes from half a minute to several minutes, and the first one much longer. Run it in the background if your tool has a time limit. Do not start it again while it runs.
- Do not run Blender, the import or the captures by hand. Open the logs only after an error.
- Import project materials and helpers from `studio`, not from `library`.
- Never edit published files. Change the recipe and build again.
- If the user has the published study scene open in Unity, the editor asks to reload it. Unsaved changes in that scene would be lost, so tell the user first.
- Delete `running.lock` only after you made sure that no build is running.
- `Destination is not a matching model study` means that something else uses the name. Choose another recipe name or `ASSET`. Do not delete the existing files.

## Adapt the pipeline

Decide where a change belongs before you make it:

| Need | Place |
| --- | --- |
| Other folders, layer, or files that Unity needs | `settings.json` |
| Shared materials, mesh helpers, extra data for Unity | `library.py` |
| Textures baked once per build | `maps.py` |
| Components, effects, shaders, scene controls, extra checks in Unity | a `ModelExtension` subclass in a `.cs` file |
| Something that every project needs | `run.py` or `core/` |

Do not put names, paths, shaders or materials of one project into `run.py` or `core/`. To pass data from a recipe to Unity, return it from `describe()` in `library.py` and read it with `ModelStudio.Data<T>()`. The example profile shows the whole path.

After a change of the core, run `python -B -m unittest test_run` in `<pipeline>`, then build one real recipe with `--preview-only`.
