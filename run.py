"""Generate a model and verify its Unity presentation before publishing."""
import argparse
import filecmp
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

CORE = Path(__file__).resolve().parent/"core"
# The folder with everything specific to one game. Its parent holds the recipes.
EXTENSION = "ModelPipeline"
DEFAULTS = {
    "project": "",                       # Unity project, relative to the recipe root. Empty: the project around it.
    "assets": "Assets/Models",           # each model gets a folder here
    "scenes": "Assets/Models/Studies",   # study scenes
    "copy": ["Assets/Settings"],         # files and folders that the isolated Unity project needs
    "layer": "Default",
    "clip": "Loop",
    "controller": "Model",
    "normalScale": 1.0,
    "blender": "4.5",
}


def check_name(name):
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", name):
        raise ValueError(f"Invalid model name: {name!r}")


def find_settings(source):
    """Return the recipe root, the Unity project and the settings that apply to a recipe."""
    root = next((p for p in source.parents if (p/EXTENSION/"settings.json").is_file()), None)
    if not root:
        raise ValueError(f"No {EXTENSION}/settings.json in the folders above {source}. Copy the one from example/ArtSource.")
    custom = json.loads((root/EXTENSION/"settings.json").read_text(encoding="utf-8"))
    unknown = set(custom) - set(DEFAULTS)
    if unknown:
        raise ValueError(f"Unknown settings: {', '.join(sorted(unknown))}")
    settings = {**DEFAULTS, **custom}
    for path in (settings["assets"], settings["scenes"], *settings["copy"]):
        if not path.startswith("Assets/") or ".." in Path(path).parts:
            raise ValueError(f"Expected a path inside Assets: {path}")
    marker = "ProjectSettings/ProjectVersion.txt"
    folders = [(root/settings["project"]).resolve()] if settings["project"] else [root, *root.parents]
    project = next((p for p in folders if (p/marker).is_file()), None)
    if not project:
        raise ValueError("No Unity project found. Set \"project\" in settings.json.")
    return root, project, settings


def guid(meta):
    return re.search(r"^guid: (.+)$", meta.read_text(), re.M)[1]


def publish(pairs, assets):
    # Preflight the entire set, including existing Unity references, before writing.
    changed = []
    incoming = {}
    for src, dst in pairs:
        if not src.is_file() or src.stat().st_size == 0:
            raise ValueError(f"Missing output: {src}")
        if dst.suffix == ".meta":
            key = guid(src)
            if incoming.setdefault(key, dst) != dst:
                raise ValueError(f"GUID conflict: {incoming[key]} and {dst}")
        if dst.exists():
            if dst.suffix == ".meta" and guid(src) != guid(dst):
                raise ValueError(f"GUID conflict: {dst}")
            if filecmp.cmp(src, dst, shallow=False):
                continue
        changed.append((src, dst))
    if incoming:
        for existing in assets.rglob("*.meta"):
            owner = incoming.get(guid(existing))
            if owner and owner != existing:
                raise ValueError(f"GUID conflict: {existing} and {owner}")
    for src, dst in changed:
        dst.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=dst.parent, delete=False, suffix="~") as tmp:
            with src.open("rb") as source:
                shutil.copyfileobj(source, tmp)
        os.replace(tmp.name, dst)


def executable(key, candidates):
    if os.getenv(key):
        candidates = [Path(os.environ[key])]
    for path in candidates:
        if path and Path(path).is_file():
            return str(path)
    raise ValueError(f"Set {key} to the full executable path.")


def launch(name, args, log, env):
    console = log if name != "Unity" else log.with_name("console.log")
    with console.open("wb") as stream:
        process = subprocess.run(args, cwd=log.parent, env=env, stdout=stream, stderr=subprocess.STDOUT,
                                 timeout=900, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if process.returncode:
        lines = (log if log.exists() else console).read_text(errors="replace").splitlines()
        errors = [line for line in lines if re.search(r"error CS|Exception:|Error:|AssertionError|MODEL FAIL", line)]
        detail = "\n".join(line[:300] for line in (errors or lines)[-3:])
        raise RuntimeError(f"{name} exited with {process.returncode}. Log: {log}\n{detail}")


def clear(folder, work):
    if not folder.resolve().is_relative_to(work.resolve()):
        raise ValueError(f"Unexpected workspace link: {folder}")
    if folder.is_dir():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)


def workspace(project, work, extension, copy):
    # Keep Unity's imported packages and shader cache between jobs. Copies keep their
    # timestamps, so Unity imports again only what changed.
    for folder in ("Packages", "ProjectSettings"):
        shutil.copytree(project/folder, work/folder, dirs_exist_ok=True)
    clear(work/"Assets", work)
    for path in copy:
        if not (project/path).exists():
            raise ValueError(f"The path from \"copy\" does not exist: {path}")
        (work/path).parent.mkdir(parents=True, exist_ok=True)
        if (project/path).is_dir():
            shutil.copytree(project/path, work/path, dirs_exist_ok=True)
        else:
            shutil.copy2(project/path, work/path)
        # Prefabs refer to scripts and shaders by the GUID in the .meta file.
        if (project/(path+".meta")).is_file():
            shutil.copy2(project/(path+".meta"), work/(path+".meta"))
    editor = work/"Assets/Editor"
    editor.mkdir(exist_ok=True)
    for script in (CORE/"ModelStudio.cs", *extension.glob("*.cs")):
        shutil.copy2(script, editor/script.name)


def model_outputs(job, source, cache, asset):
    blend = asset + ".blend"
    pairs = [(job/blend, source/blend)]
    for folder in (job, job/"Maps"):
        for path in folder.glob("*"):
            if path.suffix in (".png", ".glb", ".mp4"):
                pairs.append((path, cache/path.relative_to(job)))
    return pairs


def build(source, root, project, settings, work, preview_only, video):
    check_name(source.name)
    if not (source/"build.py").is_file():
        raise ValueError(f"No build.py in {source}")
    version = (project/"ProjectSettings/ProjectVersion.txt").read_text().splitlines()[0].split()[-1]
    release = settings["blender"]
    programs = Path(os.environ.get("LOCALAPPDATA","."))/"Programs/BlenderPortable"
    blender = executable("BLENDER_EXE", [*sorted(programs.glob(f"blender-{release}.*/blender.exe"),
                        key=lambda p:p.stat().st_mtime, reverse=True), shutil.which("blender"),
                        Path(f"C:/Program Files/Blender Foundation/Blender {release}/blender.exe")])
    unity = executable("UNITY_EXE", [Path("C:/Program Files/Unity/Hub/Editor")/version/"Editor/Unity.exe"])
    extension = root/EXTENSION
    job = work/"Job"
    clear(job, work)
    env = dict(os.environ, MODEL_JOB=str(job), MODEL_SOURCE=str(source), MODEL_EXTENSION=str(extension), PYTHONUTF8="1")
    cmd = [blender,"-b","--factory-startup","-t","6","--python-exit-code","1"]
    maps = ["-P",str(extension/"maps.py")] if (extension/"maps.py").is_file() else []
    (job/"Maps").mkdir()
    launch("Blender",[*cmd,*maps,"-P",str(CORE/"generate.py")],work/"blender.log",env)
    manifest = json.loads((job/"model.json").read_text())
    manifest.update({key: settings[key] for key in ("layer", "clip", "controller", "normalScale")})
    (job/"model.json").write_text(json.dumps(manifest))
    asset = manifest["asset"]
    check_name(asset)
    env["MODEL_ASSET"] = asset
    dest = project/settings["assets"]/asset
    scenes = project/settings["scenes"]
    if manifest["group"]:
        check_name(manifest["group"])
        scenes /= manifest["group"]
    target = scenes/(source.name+".unity")
    prefab = dest/(source.name+".prefab")
    if (dest.exists() or target.exists()) and not (prefab.exists() and target.exists()
            and guid(Path(str(prefab)+".meta")) in target.read_text()):
        raise ValueError(f"Destination is not a matching model study: {dest}, {target}")
    if video:
        launch("Movie",[*cmd,"-P",str(CORE/"preview.py")],work/"movie.log",env)
    workspace(project, work, extension, settings["copy"])
    # Unity caches identities by path, even if a fresh import has no .meta.
    staging = work/"Assets/Generated"
    output = staging/asset
    scene = staging/(source.name+".unity")
    staging.mkdir()
    # The staging root itself must never inherit a published model's GUID.
    staging.with_suffix(".meta").write_text(
        f"fileFormatVersion: 2\nguid: {uuid.uuid4().hex}\nfolderAsset: yes\n")
    if dest.exists():
        # Reuse GUIDs. Unity rewrites all importer settings in the isolated project.
        shutil.copytree(dest,output,dirs_exist_ok=True)
        shutil.copyfile(target,scene)
        shutil.copyfile(Path(str(dest)+".meta"),output.with_suffix(".meta"))
        shutil.copyfile(Path(str(target)+".meta"),scene.with_suffix(".unity.meta"))
    shutil.copytree(job/"Unity", output, dirs_exist_ok=True)
    log = work/"unity.log"
    launch("Unity",[unity,"-batchmode","-projectPath",str(work),"-logFile",str(log),
                    "-executeMethod","ModelStudio.Build"],log,env)
    if not (job/"verified.txt").exists():
        raise ValueError(f"Unity did not confirm the scene. See {log}")
    for name in ("UnityOblique","UnityTop","UnitySide"):
        if not (job/(name+".png")).is_file():
            raise ValueError(f"Missing capture {name}")
    cache = work/"Output"/source.relative_to(root)
    if not preview_only:
        pairs = model_outputs(job, source, cache, asset)
        pairs += [(output.with_suffix(".meta"), Path(str(dest)+".meta"))]
        names = {f.name for f in (job/"Unity").iterdir()}
        names.update((job/"outputs.txt").read_text().splitlines())
        for name in sorted(names):
            for suffix in (".meta", ""):
                pairs.append((output/(name+suffix), dest/(name+suffix)))
        pairs += [(scene.with_suffix(".unity.meta"),Path(str(target)+".meta")),(scene,target)]
        publish(pairs, project/"Assets")
    print((job/"verified.txt").read_text().strip())
    print("Previews:", job if preview_only else cache)
    if not preview_only:
        print("Scene:",target.relative_to(project))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path,help="folder with build.py")
    parser.add_argument("--preview-only",action="store_true",help="build and verify, but publish nothing")
    parser.add_argument("--video",action="store_true",help="also render a six-second video")
    args = parser.parse_args()
    source = args.source.resolve()
    root, project, settings = find_settings(source)
    work = project/"Library/ModelStudio"
    work.mkdir(parents=True,exist_ok=True)
    start = time.monotonic()
    lock = work/"running.lock"
    lock.touch(exist_ok=False)
    try:
        build(source,root,project,settings,work,args.preview_only,args.video)
    finally:
        lock.unlink(missing_ok=True)
    print(f"Finished in {time.monotonic()-start:.1f}s")


if __name__ == "__main__":
    try:
        main()
    except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired) as exc:
        sys.exit(f"Model build failed: {exc}")
