using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.Animations;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.HighDefinition;

/// <summary>
/// Project-specific steps. Put a subclass in a .cs file of the ModelPipeline folder.
/// The studio finds it by type and calls it. It compiles only inside the isolated project.
/// </summary>
public abstract class ModelExtension
{
    /// <summary>Before the last import of the FBX. Remap the materials of hidden meshes here.</summary>
    public virtual void OnImport(ModelImporter importer) { }
    /// <summary>Before the prefab is saved. Add components and children here.</summary>
    public virtual void OnPrefab(GameObject model) { }
    /// <summary>Before the study scene is saved. Add camera controls, lights or controllers here.</summary>
    public virtual void OnScene(GameObject model, Camera camera) { }
    /// <summary>True for a renderer that is not part of the body, so the size and material checks skip it.</summary>
    public virtual bool IsExtra(Renderer renderer) => false;
    /// <summary>On the first frame in Play Mode.</summary>
    public virtual void OnPlay(Camera camera) { }
    /// <summary>In Play Mode after the model has moved. Throw an exception to reject the model.</summary>
    public virtual void OnVerify(Camera camera) { }
}

// Compiled only inside the disposable HDRP project.
public static class ModelStudio
{
    static readonly string Dir = "Assets/Generated/" + Environment.GetEnvironmentVariable("MODEL_ASSET") + "/";
    static string Job => Environment.GetEnvironmentVariable("MODEL_JOB");
    static readonly List<string> outputs = new();
    static ModelExtension[] extensions;
    static ModelExtension[] Extensions => extensions ??= TypeCache.GetTypesDerivedFrom<ModelExtension>()
        .Where(t => !t.IsAbstract).OrderBy(t => t.Name).Select(t => (ModelExtension)Activator.CreateInstance(t)).ToArray();

    [Serializable] class Surface
    {
        public string name, texture, mask, normal, emission;
        public float[] color;
        public float metallic, smoothness, glow;
    }

    [Serializable] class Recipe
    {
        public string asset, scene, layer, clip, controller;
        public float normalScale;
        public bool animated;
        public Surface[] materials;
    }

    /// <summary>Read model.json as your own serializable type, for example the data from describe() in library.py.</summary>
    public static T Data<T>() => JsonUtility.FromJson<T>(File.ReadAllText(Path.Combine(Job, "model.json")));

    /// <summary>Load an asset from the model folder or create it. The asset is published with the model.</summary>
    public static T Asset<T>(string file, Func<string, T> create) where T : UnityEngine.Object
    {
        string path = Dir + file;
        var asset = AssetDatabase.LoadAssetAtPath<T>(path);
        if (!asset)
        {
            asset = create(path);
            if (!AssetDatabase.Contains(asset)) AssetDatabase.CreateAsset(asset, path);
        }
        if (!outputs.Contains(file)) outputs.Add(file);
        return asset;
    }

    static Recipe Read() => Data<Recipe>();
    static bool IsBody(MeshRenderer r) => !Extensions.Any(e => e.IsExtra(r));
    static Texture2D OptionalTex(string name) => string.IsNullOrEmpty(name) ? null : Tex(name);
    static Texture2D Tex(string name) =>
        AssetDatabase.LoadAssetAtPath<Texture2D>(Dir + name + ".png") ?? throw new InvalidDataException(name);

    static Material MakeMaterial(Surface surface, float normalScale)
    {
        var m = Asset(surface.name + ".mat", _ => new Material(Shader.Find("HDRP/Lit")));
        var c = new Color(surface.color[0], surface.color[1], surface.color[2]);
        bool mapped = !string.IsNullOrEmpty(surface.texture);
        bool lit = !string.IsNullOrEmpty(surface.emission);
        m.SetColor("_BaseColor", mapped ? Color.white : c.gamma);
        m.SetFloat("_Metallic", surface.metallic);
        m.SetFloat("_Smoothness", surface.smoothness);
        m.SetTexture("_BaseColorMap", OptionalTex(surface.texture));
        m.SetTexture("_MaskMap", OptionalTex(surface.mask));
        m.SetTexture("_NormalMap", OptionalTex(surface.normal));
        m.SetFloat("_NormalScale", normalScale);
        var tint = lit ? Color.white : c;
        m.SetColor("_EmissiveColor", tint * surface.glow);
        m.SetColor("_EmissiveColorLDR", tint.gamma);
        m.SetFloat("_EmissiveIntensity", surface.glow);
        m.SetTexture("_EmissiveColorMap", OptionalTex(surface.emission));
        m.globalIlluminationFlags = surface.glow > 0 ? MaterialGlobalIlluminationFlags.RealtimeEmissive
            : MaterialGlobalIlluminationFlags.EmissiveIsBlack;
        HDMaterial.ValidateMaterial(m);
        EditorUtility.SetDirty(m);
        return m;
    }

    static GameObject Import(Recipe recipe)
    {
        foreach (var path in Directory.GetFiles(Dir, "*.png"))
        {
            var key = Path.GetFileNameWithoutExtension(path);
            var ti = (TextureImporter)AssetImporter.GetAtPath(Dir + key + ".png");
            bool normal = recipe.materials.Any(m => m.normal == key);
            bool mask = recipe.materials.Any(m => m.mask == key);
            ti.textureType = normal ? TextureImporterType.NormalMap : TextureImporterType.Default;
            ti.sRGBTexture = !mask && !normal;
            ti.textureCompression = TextureImporterCompression.CompressedHQ;
            ti.alphaIsTransparency = false;
            ti.SaveAndReimport();
        }
        var mats = recipe.materials.Select(m => MakeMaterial(m, recipe.normalScale)).ToArray();
        string model = Dir + recipe.asset + ".fbx";
        var imp = (ModelImporter)AssetImporter.GetAtPath(model);
        imp.animationType = recipe.animated ? ModelImporterAnimationType.Generic : ModelImporterAnimationType.None;
        imp.animationCompression = ModelImporterAnimationCompression.Off;
        imp.importAnimation = recipe.animated;
        imp.importCameras = imp.importLights = false;
        imp.importTangents = ModelImporterTangents.CalculateMikk;
        imp.materialImportMode = ModelImporterMaterialImportMode.ImportStandard;
        foreach (var m in mats)
            imp.AddRemap(new AssetImporter.SourceAssetIdentifier(typeof(Material), m.name), m);
        foreach (var extension in Extensions) extension.OnImport(imp);
        imp.SaveAndReimport();
        if (recipe.animated)
        {
            var clips = imp.defaultClipAnimations;
            if (clips.Length != 1) throw new InvalidDataException("Expected a single FBX take.");
            clips[0].name = recipe.clip;
            clips[0].loopTime = true;
            imp.clipAnimations = clips;
            imp.SaveAndReimport();
        }

        int layer = LayerMask.NameToLayer(recipe.layer);
        if (layer < 0) throw new InvalidDataException($"The project has no layer {recipe.layer}.");
        var instance = (GameObject)PrefabUtility.InstantiatePrefab(AssetDatabase.LoadAssetAtPath<GameObject>(model));
        foreach (var t in instance.GetComponentsInChildren<Transform>(true))
        {
            t.gameObject.layer = layer;
            PrefabUtility.RecordPrefabInstancePropertyModifications(t.gameObject);
        }
        if (recipe.animated)
        {
            var clip = AssetDatabase.LoadAllAssetsAtPath(model).OfType<AnimationClip>().Single(c => c.name == recipe.clip);
            var ctrl = Asset(recipe.controller + ".controller",
                path => AnimatorController.CreateAnimatorControllerAtPathWithClip(path, clip));
            var anim = instance.GetComponent<Animator>();
            if (!anim) anim = instance.AddComponent<Animator>();
            anim.runtimeAnimatorController = ctrl;
            anim.applyRootMotion = false;
            anim.cullingMode = AnimatorCullingMode.CullCompletely;
            PrefabUtility.RecordPrefabInstancePropertyModifications(anim);
        }
        foreach (var extension in Extensions) extension.OnPrefab(instance);
        var prefab = PrefabUtility.SaveAsPrefabAsset(instance, Dir + recipe.scene + ".prefab");
        outputs.Add(recipe.scene + ".prefab");
        UnityEngine.Object.DestroyImmediate(instance);
        return (GameObject)PrefabUtility.InstantiatePrefab(prefab);
    }

    /// <summary>Add a study light that looks at the origin. A radius makes it a point light.</summary>
    public static void LightAt(string name, Vector3 pos, Color c, float power, float radius = 0)
    {
        var light = new GameObject(name).AddComponent<Light>();
        light.type = radius > 0 ? LightType.Point : LightType.Directional;
        light.transform.position = pos;
        light.transform.LookAt(Vector3.zero);
        light.color = c;
        light.intensity = power;
        light.range = radius > 0 ? radius : 10;
        light.shadows = name == "Key" ? LightShadows.Soft : LightShadows.None;
        var hd = light.gameObject.AddComponent<HDAdditionalLightData>();
        if (radius > 0) hd.shapeRadius = radius * .12f;
    }

    public static void Build()
    {
        var recipe = Read();
        var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
        var rig = Import(recipe);
        var bounds = rig.GetComponentsInChildren<MeshRenderer>().Where(IsBody).Select(r => r.bounds).Aggregate((a,b) => { a.Encapsulate(b); return a; });
        var focus = bounds.center;
        float scale = Mathf.Max(bounds.size.x, bounds.size.y, bounds.size.z) / 6.76f;
        if (!(scale > 0)) throw new InvalidDataException("Empty mesh bounds.");
        var camera = new GameObject("Study Camera").AddComponent<Camera>();
        camera.tag = "MainCamera";
        camera.orthographic = true;
        camera.orthographicSize = 3.92f * scale;
        camera.nearClipPlane =  .1f * scale;
        camera.farClipPlane = 50 * scale;
        camera.transform.position = focus + new Vector3(4, 6.25f, -8) * scale;
        camera.transform.LookAt(focus);
        var hd = camera.gameObject.AddComponent<HDAdditionalCameraData>();
        hd.clearColorMode = HDAdditionalCameraData.ClearColorMode.Color;
        hd.backgroundColorHDR = new Color(.013f, .024f, .046f, 1);
        hd.antialiasing = HDAdditionalCameraData.AntialiasingMode.SubpixelMorphologicalAntiAliasing;
        camera.gameObject.AddComponent<AudioListener>();
        LightAt("Key", new Vector3(-4, 7, -4), new Color(1, .93f, .83f), 8.5f);
        LightAt("Rim", new Vector3(1, 3, 5), new Color(.57f, .76f, 1), 6);
        LightAt("Bounce", new Vector3(6, 1, -1), new Color(1, .79f, .58f), 3.7f);
        LightAt("Under", new Vector3(-1, -3, -3), new Color(.51f, .65f, 1), 3);
        var volume = new GameObject("Gallery lighting").AddComponent<Volume>();
        volume.isGlobal = true;
        volume.priority = 50;
        var profile = Asset("Gallery.asset", _ => ScriptableObject.CreateInstance<VolumeProfile>());
        T Override<T>() where T:VolumeComponent
        {
            if(!profile.TryGet<T>(out var v)){v = profile.Add<T>();AssetDatabase.AddObjectToAsset(v, profile);}
            EditorUtility.SetDirty(v);
            return v;
        }
        volume.sharedProfile = profile;
        Override<VisualEnvironment>().skyType.Override((int)SkyType.Gradient);
        var sky = Override<GradientSky>();
        sky.top.Override(new Color(.32f, .42f, .61f));
        sky.middle.Override(new Color(.11f, .115f, .135f));
        sky.bottom.Override(new Color(.024f, .028f, .05f));
        sky.exposure.Override(-.7f);
        var exposure = Override<Exposure>();
        exposure.mode.Override(ExposureMode.Fixed);
        exposure.fixedExposure.Override(0.65f);
        var bloom = Override<Bloom>();
        bloom.intensity.Override(.54f);
        bloom.threshold.Override(.81f);
        bloom.scatter.Override(.63f);
        Override<Tonemapping>().mode.Override(TonemappingMode.ACES);
        EditorUtility.SetDirty(profile);
        foreach (var extension in Extensions) extension.OnScene(rig, camera);
        if (!EditorSceneManager.SaveScene(scene, "Assets/Generated/" + recipe.scene + ".unity"))
            throw new IOException("Cannot save gallery");
        AssetDatabase.SaveAssets();
        File.WriteAllLines(Path.Combine(Job, "outputs.txt"), outputs);
        EditorApplication.EnterPlaymode();
    }

    [InitializeOnLoadMethod]
    static void Listen()
    {
        if (string.IsNullOrEmpty(Job)) return;
        EditorApplication.playModeStateChanged += state =>
        {
            if (state == PlayModeStateChange.EnteredPlayMode)
                EditorApplication.update += Capture;
        };
    }

    static Camera camera;
    static RenderTexture target;
    static int frame, shot;
    static Quaternion[] rotations;
    static Transform[] parts;
    static readonly string[] Views = { "Oblique", "Top", "Side" };

    static void Capture()
    {
        try
        {
            if (!camera)
            {
                camera = Camera.main;
                if (!camera) throw new InvalidDataException("Missing gallery camera");
                target = new RenderTexture(1200, 1200, 24, RenderTextureFormat.ARGB32);
                camera.targetTexture = target;
                parts = UnityEngine.Object.FindObjectsByType<MeshRenderer>(FindObjectsSortMode.None)
                    .Where(IsBody).Select(r => r.transform).ToArray();
                rotations = parts.Select(t => t.rotation).ToArray();
                foreach (var extension in Extensions) extension.OnPlay(camera);
                frame = Time.frameCount;
                return;
            }
            if (Time.frameCount - frame < 10) return;
            var recipe = Read();
            var animator = UnityEngine.Object.FindAnyObjectByType<Animator>();
            if (recipe.animated && shot == 0)
            {
                if (!animator || !animator.GetCurrentAnimatorStateInfo(0).loop)
                    throw new InvalidDataException("No looping Animator.");
                if (!parts.Where((part,i) => Quaternion.Angle(rotations[i], part.rotation) > .01f).Any())
                {
                    if (Time.frameCount - frame < 120) return;
                    throw new InvalidDataException("No moving meshes.");
                }
            }
            if (shot == 0)
            {
                foreach (var extension in Extensions) extension.OnVerify(camera);
                if (animator) animator.speed = 0;
            }
            var prev = RenderTexture.active;
            RenderTexture.active = target;
            var image = new Texture2D(target.width, target.height, TextureFormat.RGB24, false);
            image.ReadPixels(new Rect(0, 0, target.width, target.height), 0, 0);
            image.Apply();
            RenderTexture.active = prev;
            if (image.GetPixels32().Where((_, i) => i % 4093 == 0).Distinct().Take(5).Count() < 5)
                throw new InvalidDataException("Empty camera render.");
            File.WriteAllBytes(Path.Combine(Job, "Unity" + Views[shot] + ".png"), image.EncodeToPNG());
            UnityEngine.Object.Destroy(image);
            frame = Time.frameCount;
            if (++shot < Views.Length)
            {
                var bounds = parts.Select(t => t.GetComponent<Renderer>().bounds).Aggregate((a,b) => { a.Encapsulate(b); return a; });
                var offset = shot == 1 ? Vector3.up * 10.9f : new Vector3(3, 2.65f, -10);
                camera.transform.position = bounds.center + offset * (camera.orthographicSize / 3.92f);
                camera.transform.LookAt(bounds.center, shot == 1 ? Vector3.forward : Vector3.up);
            }
            else
            {
                var renderers = parts.Select(t => t.GetComponent<MeshRenderer>()).ToArray();
                var materials = renderers.SelectMany(r => r.sharedMaterials).Distinct().ToArray();
                if (!(GraphicsSettings.currentRenderPipeline is HDRenderPipelineAsset) ||
                    renderers.Any(r => r.gameObject.layer != LayerMask.NameToLayer(recipe.layer)) ||
                    materials.Any(m => !m || m.shader.name != "HDRP/Lit" || !m.shader.isSupported) ||
                    !materials.Select(m => m.name).OrderBy(n => n).SequenceEqual(recipe.materials.Select(m => m.name).OrderBy(n => n)))
                    throw new InvalidDataException("Layer or material mismatch");
                var meshes = parts.Select(t => t.GetComponent<MeshFilter>().sharedMesh).ToArray();
                long tris = meshes.Sum(m => Enumerable.Range(0,m.subMeshCount).Sum(i => (long)m.GetIndexCount(i)/3));
                File.WriteAllText(Path.Combine(Job,"verified.txt"),
                    $"HDRP OK | {tris} triangles | {meshes.Length} meshes | {materials.Length} materials | {meshes.Sum(m=>m.subMeshCount)} sections");
                EditorApplication.Exit(0);
            }
        }
        catch (Exception error)
        {
            Debug.LogError("MODEL FAIL " + error);
            EditorApplication.Exit(1);
        }
    }
}
