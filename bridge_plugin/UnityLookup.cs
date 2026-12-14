using System;
using System.Collections.Generic;
using System.Reflection;
using Il2CppInterop.Runtime;
using UnityEngine;

namespace LimbudBridge;

internal static class UnityLookup
{
    public static bool IsUnityAlive(UnityEngine.Object? obj)
    {
        return !ReferenceEquals(obj, null) && obj.Pointer != IntPtr.Zero && (bool)obj;
    }

    public static List<T> FindAll<T>() where T : UnityEngine.Object
    {
        var results = new List<T>();
        var rawObjects = UnityEngine.Object.FindObjectsByType(
            Il2CppType.Of<T>(),
            FindObjectsInactive.Include,
            FindObjectsSortMode.None);

        if (rawObjects == null)
        {
            return results;
        }

        for (var i = 0; i < rawObjects.Length; i++)
        {
            var raw = rawObjects[i];
            if (!IsUnityAlive(raw))
            {
                continue;
            }

            var casted = raw.TryCast<T>();
            if (IsUnityAlive(casted))
            {
                results.Add(casted!);
            }
        }

        return results;
    }

    public static List<T> FindActive<T>() where T : Component
    {
        var results = new List<T>();
        var rawObjects = UnityEngine.Object.FindObjectsByType(
            Il2CppType.Of<T>(),
            FindObjectsInactive.Exclude,
            FindObjectsSortMode.None);

        if (rawObjects == null)
        {
            return results;
        }

        for (var i = 0; i < rawObjects.Length; i++)
        {
            var raw = rawObjects[i];
            if (!IsUnityAlive(raw))
            {
                continue;
            }

            var casted = raw.TryCast<T>();
            if (IsUnityAlive(casted) && IsUnityAlive(casted!.gameObject) && casted.gameObject.activeInHierarchy)
            {
                results.Add(casted);
            }
        }

        return results;
    }

    public static T? FindAny<T>() where T : UnityEngine.Object
    {
        var raw = UnityEngine.Object.FindAnyObjectByType(
            Il2CppType.Of<T>(),
            FindObjectsInactive.Include);

        if (!IsUnityAlive(raw))
        {
            return null;
        }

        var casted = raw.TryCast<T>();
        return IsUnityAlive(casted) ? casted : null;
    }

    public static string GetHierarchyPath(Transform? transform)
    {
        if (!IsUnityAlive(transform))
        {
            return string.Empty;
        }

        var parts = new Stack<string>();
        var current = transform;
        var guard = 0;
        while (IsUnityAlive(current) && guard++ < 64)
        {
            parts.Push(current!.name ?? string.Empty);
            current = current.parent;
        }

        return "/" + string.Join("/", parts);
    }

    public static bool IsVisibleInCanvasGroups(Transform? transform)
    {
        if (!IsUnityAlive(transform))
        {
            return false;
        }

        var current = transform;
        var guard = 0;
        while (IsUnityAlive(current) && guard++ < 64)
        {
            var cg = current!.GetComponent<CanvasGroup>();
            if (IsUnityAlive(cg))
            {
                if (cg.alpha <= 0.01f || !cg.interactable)
                {
                    return false;
                }
            }

            current = current.parent;
        }

        return true;
    }

    public static object? TryGetMember(object? target, string name)
    {
        if (target == null)
        {
            return null;
        }

        try
        {
            var type = target.GetType();
            const BindingFlags flags = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance | BindingFlags.FlattenHierarchy;
            var prop = type.GetProperty(name, flags);
            if (prop != null && prop.GetIndexParameters().Length == 0)
            {
                return prop.GetValue(target);
            }

            var field = type.GetField(name, flags);
            if (field != null)
            {
                return field.GetValue(target);
            }
        }
        catch
        {
            // Ignore reflection errors across IL2CPP versions.
        }

        return null;
    }

    public static object? TryInvoke(object? target, string methodName, params object?[] args)
    {
        if (target == null)
        {
            return null;
        }

        try
        {
            var type = target.GetType();
            const BindingFlags flags = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance | BindingFlags.FlattenHierarchy;
            foreach (var method in type.GetMethods(flags))
            {
                if (!string.Equals(method.Name, methodName, StringComparison.Ordinal))
                {
                    continue;
                }

                var parameters = method.GetParameters();
                if (parameters.Length != args.Length)
                {
                    continue;
                }

                return method.Invoke(target, args);
            }
        }
        catch
        {
            // Ignore reflection invocation failures.
        }

        return null;
    }
}
