import json
import tempfile
import unittest
from pathlib import Path
import run


class ModelBuildTests(unittest.TestCase):
    def test_only_packed_blend_is_published_beside_recipe(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            job, source, cache = root/"Job", root/"GardenLamp", root/"Output"
            files = ("Lamp.blend", "Lamp.glb", "Lamp.mp4", "Maps/Gold.png", "UnityTop.png")
            for name in (*files, "Unity/Gold.png", "model.json"):
                path = job/name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(name)
            run.publish(run.model_outputs(job, source, cache, "Lamp"), root/"Assets")
            self.assertEqual(list(source.iterdir()), [source/"Lamp.blend"])
            self.assertEqual({p.read_text() for p in cache.rglob("*") if p.is_file()}, set(files[1:]))

    def test_new_controller_cannot_reuse_another_models_guid(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            assets = root/"Assets"
            original = assets/"Lamp/Field.controller.meta"
            original.parent.mkdir(parents=True)
            original.write_text("guid: shared")
            staged = root/"Field.controller.meta"
            staged.write_text("guid: shared")
            destination = assets/"Bench/Field.controller.meta"
            with self.assertRaisesRegex(ValueError, "GUID conflict"):
                run.publish([(staged, destination)], assets)
            self.assertFalse(destination.exists())
            staged.write_text("guid: unique")
            run.publish([(staged, destination)], assets)
            self.assertEqual(run.guid(destination), "unique")

    def test_asset_names_are_single_portable_segments(self):
        for name in ("", "A/B", "..", "C:\\bad", "/tmp", "a.b"):
            with self.assertRaises(ValueError):
                run.check_name(name)
        run.check_name("Scout_02")

    def test_existing_asset_identity_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp)/"source", Path(tmp)/"destination"
            src.mkdir()
            dst.mkdir()
            (src/"Plate.mat").write_text("new")
            (src/"Plate.mat.meta").write_text("guid: source")
            (dst/"Plate.mat").write_text("old")
            (dst/"Plate.mat.meta").write_text("guid: destination")
            with self.assertRaises(ValueError):
                run.publish([(src/"Plate.mat",dst/"Plate.mat"),
                             (src/"Plate.mat.meta",dst/"Plate.mat.meta")], dst)
            self.assertEqual((dst/"Plate.mat").read_text(), "old")

    def test_unchanged_files_keep_their_timestamp(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp)/"source", Path(tmp)/"destination"
            src.write_bytes(b"same")
            dst.write_bytes(b"same")
            mark = dst.stat().st_mtime_ns
            run.publish([(src,dst)], Path(tmp)/"Assets")
            self.assertEqual(dst.stat().st_mtime_ns, mark)


class SettingsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name).resolve()
        self.game = self.top/"Game"
        self.root = self.game/"ArtSource"
        self.recipe = self.root/"Props/Lamp"
        self.recipe.mkdir(parents=True)
        self.add(self.game/"ProjectSettings/ProjectVersion.txt", "m_EditorVersion: 6000.0.0f1")

    def add(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def configure(self, **settings):
        self.add(self.root/"ModelPipeline/settings.json", json.dumps(settings))

    def test_project_values_override_the_defaults(self):
        self.configure(layer="Props")
        root, project, settings = run.find_settings(self.recipe)
        self.assertEqual((root, project), (self.root, self.game))
        self.assertEqual(settings, {**run.DEFAULTS, "layer": "Props"})

    def test_art_can_live_outside_the_unity_project(self):
        art = self.top/"Art"
        self.add(art/"ModelPipeline/settings.json", json.dumps({"project": "../Game"}))
        self.assertEqual(run.find_settings(art/"Lamp")[:2], (art, self.game))

    def test_missing_settings_and_mistakes_are_reported(self):
        with self.assertRaisesRegex(ValueError, "settings.json"):
            run.find_settings(self.recipe)
        for settings, message in (({"laier": "Props"}, "laier"), ({"assets": "Assets/../../out"}, "inside Assets"),
                                  ({"copy": ["C:/secrets"]}, "inside Assets")):
            self.configure(**settings)
            with self.assertRaisesRegex(ValueError, message):
                run.find_settings(self.recipe)

    def test_workspace_replaces_old_copies_and_keeps_identities(self):
        for name in ("Packages/manifest.json", "Assets/Props/Glow.shader", "Assets/Props/Glow.shader.meta"):
            self.add(self.game/name, name)
        extension = self.root/"ModelPipeline"
        self.add(extension/"Lamps.cs", "")
        work = self.game/"Library/ModelStudio"
        self.add(work/"Assets/Old.cs", "")
        self.add(work/"Library/cache", "")
        run.workspace(self.game, work, extension, ["Assets/Props/Glow.shader"])
        files = {p.relative_to(work).as_posix() for p in (work/"Assets").rglob("*") if p.is_file()}
        self.assertEqual(files, {"Assets/Props/Glow.shader", "Assets/Props/Glow.shader.meta",
                                 "Assets/Editor/ModelStudio.cs", "Assets/Editor/Lamps.cs"})
        self.assertTrue((work/"Library/cache").is_file())


if __name__ == "__main__":
    unittest.main()
