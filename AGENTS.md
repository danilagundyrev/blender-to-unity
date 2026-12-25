# Blender to Unity model pipeline

- To build or change a model, or to adapt the pipeline to a project, follow [the blender-to-unity skill](.claude/skills/blender-to-unity/SKILL.md).
- `run.py` and `core/` must stay free of any one game: no game names, asset paths, shaders or material libraries. Those belong in the `ModelPipeline` folder of the project that uses the pipeline.
- After a change here, run `python -B -m unittest test_run`, then build `example/ArtSource/Studies/GoldRing` with `--preview-only`. The example needs a Unity project around it, see README.md.
