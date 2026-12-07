// What makes the taskbar treat DLC Labeler as one app: an AppUserModelID,
// stamped on the shortcut that starts it and on the browser window it
// opens.
//
// Windows groups taskbar buttons by that ID, not by which program made the
// window. The app's window belongs to Edge (or Chrome), so left to itself
// it groups with the browser and wears the page's favicon, blown up from
// 32 pixels; the pinned shortcut is a different thing again. Giving both
// the same ID makes them one button, drawn with the shortcut's icon, and
// the relaunch properties make pinning the window pin the launcher rather
// than the browser.
//
// Loaded with Add-Type by scripts\launch.ps1 and scripts\make_shortcut.ps1.
// C# 5, which is what Windows PowerShell 5.1 compiles.

using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;

namespace DlcLabeler
{
    [StructLayout(LayoutKind.Sequential, Pack = 4)]
    public struct PropertyKey
    {
        public Guid FormatId;
        public int PropertyId;
        public PropertyKey(Guid formatId, int propertyId)
        {
            FormatId = formatId;
            PropertyId = propertyId;
        }
    }

    // A PROPVARIANT holding a string, which is all these properties are.
    // 24 bytes on 64-bit Windows; the padding is there so the shell can
    // read the whole structure.
    [StructLayout(LayoutKind.Explicit, Size = 24)]
    public struct PropVariant
    {
        [FieldOffset(0)] public ushort ValueType;
        [FieldOffset(8)] public IntPtr Pointer;

        public static PropVariant FromString(string value)
        {
            PropVariant v = new PropVariant();
            v.ValueType = 31; // VT_LPWSTR
            v.Pointer = Marshal.StringToCoTaskMemUni(value);
            return v;
        }
    }

    [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    public interface IPropertyStore
    {
        void GetCount(out uint count);
        void GetAt(uint index, out PropertyKey key);
        void GetValue(ref PropertyKey key, out PropVariant value);
        void SetValue(ref PropertyKey key, ref PropVariant value);
        void Commit();
    }

    [ComImport, Guid("0000010b-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    public interface IPersistFile
    {
        void GetClassID(out Guid classId);
        [PreserveSig] int IsDirty();
        void Load([MarshalAs(UnmanagedType.LPWStr)] string fileName, uint mode);
        void Save([MarshalAs(UnmanagedType.LPWStr)] string fileName, [MarshalAs(UnmanagedType.Bool)] bool remember);
        void SaveCompleted([MarshalAs(UnmanagedType.LPWStr)] string fileName);
        void GetCurFile([MarshalAs(UnmanagedType.LPWStr)] out string fileName);
    }

    [ComImport, Guid("00021401-0000-0000-C000-000000000046")]
    public class ShellLink { }

    public static class AppIdentity
    {
        static readonly Guid AppUserModel = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3");
        public static readonly PropertyKey Id = new PropertyKey(AppUserModel, 5);
        public static readonly PropertyKey RelaunchCommand = new PropertyKey(AppUserModel, 2);
        public static readonly PropertyKey RelaunchIcon = new PropertyKey(AppUserModel, 3);
        public static readonly PropertyKey RelaunchName = new PropertyKey(AppUserModel, 4);

        [DllImport("shell32.dll")]
        static extern int SHGetPropertyStoreForWindow(IntPtr hwnd, ref Guid iid, out IPropertyStore store);

        [DllImport("ole32.dll")]
        static extern int PropVariantClear(ref PropVariant value);

        delegate bool EnumWindowsProc(IntPtr hwnd, IntPtr param);

        [DllImport("user32.dll")]
        static extern bool EnumWindows(EnumWindowsProc callback, IntPtr param);

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        static extern int GetWindowText(IntPtr hwnd, StringBuilder text, int max);

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        static extern int GetClassName(IntPtr hwnd, StringBuilder name, int max);

        [DllImport("user32.dll")]
        static extern bool IsWindowVisible(IntPtr hwnd);

        [DllImport("user32.dll")]
        static extern uint GetWindowThreadProcessId(IntPtr hwnd, out uint processId);

        static void Set(IPropertyStore store, PropertyKey key, string value)
        {
            PropVariant v = PropVariant.FromString(value);
            try { store.SetValue(ref key, ref v); }
            finally { PropVariantClear(ref v); }
        }

        static string Get(IPropertyStore store, PropertyKey key)
        {
            PropVariant v;
            store.GetValue(ref key, out v);
            try { return v.ValueType == 31 ? Marshal.PtrToStringUni(v.Pointer) : null; }
            finally { PropVariantClear(ref v); }
        }

        /// <summary>
        /// The top-level browser windows whose title starts with this,
        /// belonging to one of these processes -- the app's own, since a
        /// browser window in app mode is titled by its page alone and the
        /// launcher's browser has a profile of its own, so its processes
        /// are only ever the app's.
        ///
        /// Starts with, not equals: the Settings page is titled
        /// "DLC Labeler - Settings", and an exact match would lose the
        /// window the moment somebody opened it -- which the launcher
        /// reads as the app having been closed, and stops the server.
        /// </summary>
        public static IntPtr[] FindWindows(string title, int[] processes)
        {
            HashSet<uint> owners = new HashSet<uint>();
            foreach (int id in processes) owners.Add((uint)id);
            List<IntPtr> found = new List<IntPtr>();
            EnumWindows(delegate (IntPtr hwnd, IntPtr param)
            {
                if (!IsWindowVisible(hwnd)) return true;
                uint owner;
                GetWindowThreadProcessId(hwnd, out owner);
                if (!owners.Contains(owner)) return true;
                StringBuilder name = new StringBuilder(256);
                GetClassName(hwnd, name, name.Capacity);
                if (name.ToString() != "Chrome_WidgetWin_1") return true;
                StringBuilder text = new StringBuilder(512);
                GetWindowText(hwnd, text, text.Capacity);
                if (text.ToString().StartsWith(title, StringComparison.Ordinal)) found.Add(hwnd);
                return true;
            }, IntPtr.Zero);
            return found.ToArray();
        }

        /// <summary>The app ID a window carries, or null for none of its own.</summary>
        public static string WindowId(IntPtr hwnd)
        {
            Guid iid = typeof(IPropertyStore).GUID;
            IPropertyStore store;
            if (SHGetPropertyStoreForWindow(hwnd, ref iid, out store) != 0) return null;
            try { return Get(store, Id); }
            finally { Marshal.ReleaseComObject(store); }
        }

        /// <summary>
        /// Give a window the app's ID, and say how to start the app again
        /// from it: what to run, what to call it and what to draw.
        /// </summary>
        public static void TagWindow(IntPtr hwnd, string id, string relaunch, string name, string icon)
        {
            Guid iid = typeof(IPropertyStore).GUID;
            IPropertyStore store;
            int hr = SHGetPropertyStoreForWindow(hwnd, ref iid, out store);
            if (hr != 0) Marshal.ThrowExceptionForHR(hr);
            try
            {
                // The relaunch properties first: the shell reads them when
                // the ID is set, and they have to be there by then.
                Set(store, RelaunchCommand, relaunch);
                Set(store, RelaunchName, name);
                Set(store, RelaunchIcon, icon);
                Set(store, Id, id);
            }
            finally { Marshal.ReleaseComObject(store); }
        }

        /// <summary>Stamp the app's ID on a shortcut that already exists.</summary>
        public static void TagShortcut(string path, string id)
        {
            object link = new ShellLink();
            try
            {
                IPersistFile file = (IPersistFile)link;
                file.Load(path, 2); // STGM_READWRITE
                IPropertyStore store = (IPropertyStore)link;
                Set(store, Id, id);
                store.Commit();
                file.Save(path, true);
            }
            finally { Marshal.ReleaseComObject(link); }
        }

        /// <summary>The app ID a shortcut carries, or null for none.</summary>
        public static string ShortcutId(string path)
        {
            object link = new ShellLink();
            try
            {
                ((IPersistFile)link).Load(path, 0);
                return Get((IPropertyStore)link, Id);
            }
            finally { Marshal.ReleaseComObject(link); }
        }
    }
}
