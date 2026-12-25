using System;
using System.IO;
using System.Linq;
using UnityEngine;

/// <summary>An example of a project-specific step: colliders on the objects that library.solid() marked.</summary>
public sealed class StudyExtension : ModelExtension
{
    // The part of model.json that describe() in library.py returned.
    [Serializable] class Marks { public string[] solid; }

    readonly Marks marks = ModelStudio.Data<Marks>();

    public override void OnPrefab(GameObject model)
    {
        foreach (var name in marks.solid)
            model.GetComponentsInChildren<MeshFilter>().Single(m => m.name == name).gameObject.AddComponent<MeshCollider>();
    }

    public override void OnVerify(Camera camera)
    {
        if (UnityEngine.Object.FindObjectsByType<MeshCollider>(FindObjectsSortMode.None).Length != marks.solid.Length)
            throw new InvalidDataException("A collider is missing.");
    }
}
