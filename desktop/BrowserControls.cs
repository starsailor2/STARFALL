// Private stdin/stdout bridge to the foreground Chrome or Edge accessibility tree,
// to any window's own controls: tabs, their close buttons, New tab, Minimize / Maximize / Close,
// to any window's named controls and readable texts (op "window"), and to the words on it (op "ocr").
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Automation;

internal static class BrowserControls
{
    [DllImport("user32.dll")] private static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr window, out uint pid);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetWindowText(IntPtr window, StringBuilder text, int length);
    [DllImport("user32.dll")] private static extern IntPtr WindowFromPoint(Point32 point);
    [DllImport("user32.dll")] private static extern IntPtr GetAncestor(IntPtr window, uint flags);
    [DllImport("shcore.dll")] private static extern int SetProcessDpiAwareness(int mode);
    [DllImport("user32.dll")] private static extern bool IsWindow(IntPtr window);
    [DllImport("user32.dll")] private static extern bool IsIconic(IntPtr window);
    [DllImport("user32.dll")] private static extern bool GetWindowRect(IntPtr window, out Rect32 rect);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetClassName(IntPtr window, StringBuilder text, int length);
    [DllImport("dwmapi.dll")] private static extern int DwmGetWindowAttribute(IntPtr window, int attribute, out Rect32 rect, int size);
    [DllImport("user32.dll")] private static extern bool EnumWindows(EnumProc proc, IntPtr data);
    [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr window);
    [DllImport("user32.dll")] private static extern IntPtr GetWindow(IntPtr window, uint command);
    [DllImport("user32.dll")] private static extern int GetSystemMetrics(int index);
    private delegate bool EnumProc(IntPtr window, IntPtr data);
    [StructLayout(LayoutKind.Sequential)] private struct Point32 { public int X, Y; }
    [StructLayout(LayoutKind.Sequential)] private struct Rect32 { public int Left, Top, Right, Bottom; }

    private sealed class Page
    {
        public IntPtr Window;
        public uint Pid;
        public string Identity;
        public AutomationElement Document;
    }

    private sealed class Target
    {
        public AutomationElement Element;
        public string Identity, Name, Role;
        public Rect Bounds;
    }

    private static readonly JavaScriptSerializer Json = new JavaScriptSerializer { MaxJsonLength = 150000 };
    private static Page FocusedPage;
    private static string Table;
    private static readonly Dictionary<int, Target> Targets = new Dictionary<int, Target>();
    private static readonly TreeWalker Walker = TreeWalker.ControlViewWalker;

    private static string StringArg(Dictionary<string, object> request, string key)
    {
        object value;
        return request.TryGetValue(key, out value) ? value as string ?? "" : "";
    }

    private static string Clean(string raw)
    {
        if (String.IsNullOrWhiteSpace(raw)) return "";
        return new string(raw.Trim().Where(c => !Char.IsControl(c) &&
            Char.GetUnicodeCategory(c) != UnicodeCategory.Format).Take(160).ToArray());
    }

    private static string Identity(AutomationElement element)
    {
        return String.Join(".", element.GetRuntimeId().Select(i => i.ToString()).ToArray());
    }

    private static string Title(IntPtr window)
    {
        var title = new StringBuilder(1024);
        GetWindowText(window,title,title.Capacity);
        return title.ToString();
    }

    private static ValuePattern ValueOf(AutomationElement element)
    {
        object pattern;
        return element.TryGetCurrentPattern(ValuePattern.Pattern,out pattern) ? (ValuePattern)pattern : null;
    }

    private static Page ReadPage(IntPtr window)
    {
        if (window == IntPtr.Zero || window != GetForegroundWindow()) return null;
        uint pid;
        GetWindowThreadProcessId(window,out pid);
        if (pid == 0) return null;
        using (var process = Process.GetProcessById((int)pid))
            if (process.ProcessName != "chrome" && process.ProcessName != "msedge") return null;
        var root = AutomationElement.FromHandle(window);
        var documents = root.FindAll(TreeScope.Descendants,new AndCondition(
            new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Document),
            new PropertyCondition(AutomationElement.IsOffscreenProperty,false)));
        AutomationElement best = null;
        double area = 0;
        foreach (AutomationElement document in documents)
        {
            var bounds = document.Current.BoundingRectangle;
            double size = bounds.IsEmpty ? 0 : bounds.Width * bounds.Height;
            if (size > area && size > 300)
            {
                best = document;
                area = size;
            }
        }
        if (best == null || window != GetForegroundWindow()) return null;
        var value = ValueOf(best);
        return new Page { Window = window, Pid = pid, Document = best,
            Identity = Identity(best) + "|" + Title(window) + "|" + (value == null ? "" : value.Current.Value) };
    }

    private static string Role(ControlType control)
    {
        if (control == ControlType.Button) return "AXButton";
        if (control == ControlType.Hyperlink) return "AXLink";
        if (control == ControlType.Edit) return "AXTextField";
        if (control == ControlType.CheckBox) return "AXCheckBox";
        if (control == ControlType.RadioButton) return "AXRadioButton";
        if (control == ControlType.ComboBox) return "AXComboBox";
        return "";
    }

    private static bool OnTop(Page page, AutomationElement control, Rect bounds)
    {
        var center = new Point(bounds.X + bounds.Width/2,bounds.Y + bounds.Height/2);
        var hit = WindowFromPoint(new Point32 { X = (int)center.X, Y = (int)center.Y });
        if (GetAncestor(hit,2) != page.Window) return false;
        var element = AutomationElement.FromPoint(center);
        var expected = Identity(control);
        for (int depth = 0; element != null && depth < 12; depth++)
        {
            if (Identity(element) == expected) return true;
            element = Walker.GetParent(element);
        }
        return false;
    }

    private static object Snapshot(IntPtr window)
    {
        Targets.Clear();
        Table = null;
        FocusedPage = ReadPage(window);
        if (FocusedPage == null) return new { available = false };
        var page = FocusedPage;
        var rootBounds = page.Document.Current.BoundingRectangle;
        var controls = page.Document.FindAll(TreeScope.Descendants,new AndCondition(
            new PropertyCondition(AutomationElement.IsOffscreenProperty,false),
            new OrCondition(new [] { ControlType.Button, ControlType.Hyperlink, ControlType.Edit,
                ControlType.CheckBox, ControlType.RadioButton, ControlType.ComboBox }.Select(t =>
                    (Condition)new PropertyCondition(AutomationElement.ControlTypeProperty,t)).ToArray())));
        var result = new List<object>();
        int examined = 0;
        foreach (AutomationElement el in controls)
        {
            if (++examined > 180 || Targets.Count >= 75) break;
            try
            {
                var current = el.Current;
                var bounds = current.BoundingRectangle;
                var role = Role(current.ControlType);
                var name = Clean(current.Name);
                if (role == "" || name == "" || current.IsPassword || bounds.IsEmpty ||
                    bounds.Width <= 1 || bounds.Height <= 1 ||
                    !rootBounds.Contains(new Point(bounds.X+bounds.Width/2,bounds.Y+bounds.Height/2)))
                    continue;
                var index = Targets.Count + 1;
                Targets[index] = new Target { Element = el, Identity = Identity(el), Name = name,
                    Role = role, Bounds = bounds };
                result.Add(new { n = index, role = role, title = name, enabled = current.IsEnabled,
                    x = bounds.X, y = bounds.Y, w = bounds.Width, h = bounds.Height });
            }
            catch (ElementNotAvailableException) { }
        }
        var again = ReadPage(window);
        if (!SamePage(again,page))
        {
            Targets.Clear();
            return new { available = false };
        }
        Table = Guid.NewGuid().ToString("N");
        return new { available = true, table = Table, elements = result, truncated = examined < controls.Count };
    }

    private static bool SamePage(Page a, Page b)
    {
        return a != null && b != null && a.Window == b.Window && a.Pid == b.Pid && a.Identity == b.Identity;
    }

    private static bool Focus(Page page,Target target)
    {
        target.Element.SetFocus();
        var watch=Stopwatch.StartNew();
        while (watch.ElapsedMilliseconds<500 && GetForegroundWindow()==page.Window)
        {
            var focused=AutomationElement.FocusedElement;
            if (focused!=null && Identity(focused)==target.Identity)
                return SamePage(ReadPage(page.Window),page);
            Thread.Sleep(25);
        }
        return false;
    }

    private static object Failure(string text)
    {
        return new { ok = false, error = text };
    }

    private static object Act(Dictionary<string,object> request, IntPtr window, string op)
    {
        Target target;
        if (FocusedPage == null || Table == null || StringArg(request,"table") != Table ||
            !Targets.TryGetValue(Convert.ToInt32(request["n"]),out target))
            return Failure("The browser target expired. Read the active page again.");
        var page = ReadPage(window);
        if (!SamePage(page,FocusedPage))
            return Failure("The browser window or tab changed. Nothing was sent.");
        var el = target.Element;
        var current = el.Current;
        var bounds = current.BoundingRectangle;
        if (Identity(el) != target.Identity || Role(current.ControlType) != target.Role ||
            Clean(current.Name) != target.Name || !current.IsEnabled || current.IsPassword || current.IsOffscreen ||
            bounds.IsEmpty || !OnTop(page,el,bounds))
            return Failure("The browser control changed or is covered. Nothing was sent.");

        // Recheck the foreground and document at the dispatch boundary. A
        // failed attempt is never silently retried against a different element.
        if (!SamePage(ReadPage(window),page)) return Failure("The browser tab changed. Nothing was sent.");
        if (op == "focus")
        {
            return Focus(page,target) ? new { ok = true, verified = true } :
                Failure("The browser field did not receive focus.");
        }
        if (op == "fill")
        {
            var value = ValueOf(el);
            var text = StringArg(request,"text");
            if ((target.Role != "AXTextField" && target.Role != "AXComboBox") || value == null ||
                value.Current.IsReadOnly || text.Length > 4000 || text.Any(Char.IsControl))
                return Failure("This browser field cannot be filled by name.");
            if (!Focus(page,target))
                return Failure("The browser field could not be focused. Nothing was typed.");
            value.SetValue(text);
            var check = Stopwatch.StartNew();
            while (check.ElapsedMilliseconds < 520 && GetForegroundWindow()==window)
            {
                if (String.Equals(value.Current.Value,text,StringComparison.Ordinal))
                    return new { ok = true, verified = true };
                Thread.Sleep(30);
            }
            return Failure("The page did not retain the requested value.");
        }
        object pattern;
        if (el.TryGetCurrentPattern(TogglePattern.Pattern,out pattern))
        {
            var toggle = (TogglePattern)pattern;
            var before = toggle.Current.ToggleState;
            toggle.Toggle();
            var check = Stopwatch.StartNew();
            while (check.ElapsedMilliseconds < 460 && GetForegroundWindow()==window)
            {
                if (before != toggle.Current.ToggleState)return new { ok = true, verified = true };
                Thread.Sleep(35);
            }
            return new { ok = true, verified = false };
        }
        if (el.TryGetCurrentPattern(SelectionItemPattern.Pattern,out pattern))
        {
            var select = (SelectionItemPattern)pattern;
            select.Select();
            return new { ok = true, verified = select.Current.IsSelected };
        }
        if (!el.TryGetCurrentPattern(InvokePattern.Pattern,out pattern))
            return Failure("The browser does not expose an action for that control.");
        ((InvokePattern)pattern).Invoke();
        var watch = Stopwatch.StartNew();
        while (watch.ElapsedMilliseconds < 480 && GetForegroundWindow() == window)
        {
            if (!SamePage(ReadPage(window),page)) return new { ok = true, verified = true };
            try
            {
                if (el.Current.IsOffscreen || !el.Current.IsEnabled || Clean(el.Current.Name) != target.Name)
                    return new { ok = true, verified = true };
            }
            catch (ElementNotAvailableException) { return new { ok = true, verified = true }; }
            Thread.Sleep(45);
        }
        return new { ok = true, verified = false };
    }

    private static int[] RectOf(AutomationElement element)
    {
        var r = element.Current.BoundingRectangle;
        if (r.IsEmpty || r.Width < 2 || r.Height < 2) return null;
        return new [] { (int)r.Left, (int)r.Top, (int)r.Right, (int)r.Bottom };
    }

    // The window's frame controls, never the web page inside it: tabs (name, selected, close
    // button), the New tab button and the caption buttons. Screen pixels, like Snapshot.
    private static object Frame(IntPtr window)
    {
        var root = AutomationElement.FromHandle(window);
        var top = root.Current.BoundingRectangle.Top;
        var tabs = new List<object>();
        int[] newTab = null;
        var buttons = new Dictionary<string, int[]>();
        var watch = Stopwatch.StartNew();
        var stack = new Stack<KeyValuePair<AutomationElement,int>>();
        stack.Push(new KeyValuePair<AutomationElement,int>(root, 0));
        int seen = 0;
        while (stack.Count > 0 && seen < 5000 && watch.ElapsedMilliseconds < 900)
        {
            var item = stack.Pop();
            var element = item.Key;
            seen++;
            ControlType type;
            string name;
            try { type = element.Current.ControlType; name = Clean(element.Current.Name); }
            catch (ElementNotAvailableException) { continue; }
            if (type == ControlType.Document) continue;  // the page itself is not part of the frame
            if (type == ControlType.TabItem)
            {
                int[] close = null;
                try
                {
                    var button = element.FindFirst(TreeScope.Descendants, new PropertyCondition(
                        AutomationElement.ControlTypeProperty, ControlType.Button));
                    if (button != null && Clean(button.Current.Name).StartsWith("Close", StringComparison.OrdinalIgnoreCase))
                        close = RectOf(button);
                }
                catch (ElementNotAvailableException) { }
                bool selected = false;
                object pattern;
                if (element.TryGetCurrentPattern(SelectionItemPattern.Pattern, out pattern))
                    selected = ((SelectionItemPattern)pattern).Current.IsSelected;
                var rect = RectOf(element);
                // The tab's own UI Automation id: it stays the same while the tab lives, whatever page it shows,
                // so Starfall can tell the tabs a plan opened from the user's own.
                string id = "";
                try { id = Identity(element); } catch (ElementNotAvailableException) { }
                if (rect != null) tabs.Add(new { name, selected, rect, close, id });
                continue;
            }
            if (type == ControlType.Button)
            {
                var lower = name.ToLowerInvariant();
                int[] rect = null;
                try { rect = RectOf(element); } catch (ElementNotAvailableException) { }
                if (rect != null)
                {
                    if (newTab == null && (lower.StartsWith("new tab") || lower.StartsWith("add new tab") || lower == "add tab"))
                        newTab = rect;
                    else if ((lower == "minimize" || lower == "maximize" || lower == "restore" || lower == "close")
                             && rect[1] < top + 80 && !buttons.ContainsKey(lower))
                        buttons[lower] = rect;
                }
            }
            if (item.Value >= 16) continue;
            var children = new List<AutomationElement>();
            try
            {
                for (var child = Walker.GetFirstChild(element); child != null; child = Walker.GetNextSibling(child))
                    children.Add(child);
            }
            catch (ElementNotAvailableException) { }
            for (int i = children.Count - 1; i >= 0; i--)
                stack.Push(new KeyValuePair<AutomationElement,int>(children[i], item.Value + 1));
        }
        return new { ok = true, tabs, new_tab = newTab, buttons };
    }

    // What has keyboard focus right now (any app): so Enter in a search box can go ahead without asking.
    private static object Focused()
    {
        var element = AutomationElement.FocusedElement;
        if (element == null) return new { ok = false };
        var current = element.Current;
        return new { ok = true, name = Clean(current.Name), role = Role(current.ControlType),
                     control = current.ControlType.ProgrammaticName, id = Clean(current.AutomationId),
                     cls = Clean(current.ClassName), password = current.IsPassword };
    }

    // ---- Any window, read in one cached UI Automation call ------------------------------------------
    // Walking a tree element by element costs one cross-process round trip per property; asking for
    // the whole on-screen subtree with its properties in a single request is many times faster.

    private static readonly AutomationProperty[] WindowProperties = {
        AutomationElement.NameProperty, AutomationElement.ControlTypeProperty,
        AutomationElement.BoundingRectangleProperty, AutomationElement.IsOffscreenProperty,
        AutomationElement.IsPasswordProperty, AutomationElement.IsEnabledProperty,
        AutomationElement.LocalizedControlTypeProperty, TogglePattern.ToggleStateProperty,
        SelectionItemPattern.IsSelectedProperty, ValuePattern.ValueProperty, ValuePattern.IsReadOnlyProperty,
        ExpandCollapsePattern.ExpandCollapseStateProperty };

    // Names that are a developer's identifier, not a label a person sees ("BreadcrumbBarItemButton").
    private static readonly Regex CodeName = new Regex("^[A-Z][a-z]+(?:[A-Z][a-z0-9]+){2,}$");

    private static int IntArg(Dictionary<string, object> request, string key, int fallback, int low, int high)
    {
        object value;
        if (!request.TryGetValue(key, out value) || value == null) return fallback;
        try { return Math.Max(low, Math.Min(high, Convert.ToInt32(value))); }
        catch (Exception) { return fallback; }
    }

    private static string ClassOf(IntPtr window)
    {
        var name = new StringBuilder(256);
        GetClassName(window, name, name.Capacity);
        return name.ToString();
    }

    private static Rect32 WindowBox(IntPtr window)
    {
        Rect32 box;
        // The visible frame, without the invisible resize borders GetWindowRect includes.
        if (DwmGetWindowAttribute(window, 9, out box, Marshal.SizeOf(typeof(Rect32))) == 0 && box.Right > box.Left)
            return box;
        GetWindowRect(window, out box);
        return box;
    }

    // Starfall's own windows (the native star, the Tk HUD and notes) are never read for the brain.
    private static bool OwnWindow(uint pid, string cls)
    {
        try
        {
            using (var process = Process.GetProcessById((int)pid))
            {
                var name = process.ProcessName.ToLowerInvariant();
                return name == "starfall-face" || name.StartsWith("starfall.") ||
                       (name.StartsWith("python") && cls.StartsWith("Tk"));
            }
        }
        catch (ArgumentException) { return false; }
        catch (InvalidOperationException) { return false; }
    }

    private static string Kind(ControlType type)
    {
        if (type == ControlType.Button || type == ControlType.SplitButton) return "button";
        if (type == ControlType.Hyperlink) return "link";
        if (type == ControlType.MenuItem) return "menu item";
        if (type == ControlType.TabItem) return "tab";
        if (type == ControlType.ListItem || type == ControlType.DataItem) return "item";
        if (type == ControlType.TreeItem) return "tree item";
        if (type == ControlType.CheckBox) return "checkbox";
        if (type == ControlType.RadioButton) return "radio";
        if (type == ControlType.Edit) return "field";
        if (type == ControlType.ComboBox) return "combo box";
        if (type == ControlType.Slider) return "slider";
        if (type == ControlType.Spinner) return "spinner";
        if (type == ControlType.Document) return "document";
        return "";
    }

    private static object Cached(AutomationElement element, AutomationProperty property)
    {
        try
        {
            var value = element.GetCachedPropertyValue(property, true);
            return value == AutomationElement.NotSupported ? null : value;
        }
        catch (InvalidOperationException) { return null; }
    }

    // Menus, drop-downs and flyouts an app opens are often their own top-level windows above it.
    private static List<IntPtr> PopupsAbove(IntPtr window, uint pid)
    {
        var found = new List<IntPtr>();
        bool reached = false;
        EnumWindows((w, data) =>
        {
            if (w == window) { reached = true; return false; }
            if (found.Count >= 3 || !IsWindowVisible(w) || IsIconic(w)) return true;
            uint owner;
            GetWindowThreadProcessId(w, out owner);
            var cls = ClassOf(w);
            if (cls.StartsWith("tooltips", StringComparison.OrdinalIgnoreCase)) return true;
            if (GetWindow(w, 4) == window || (owner == pid && (cls == "#32768" || cls == "ComboLBox" ||
                cls.IndexOf("Popup", StringComparison.OrdinalIgnoreCase) >= 0 ||
                cls.IndexOf("DropDown", StringComparison.OrdinalIgnoreCase) >= 0)))
            {
                var box = WindowBox(w);
                if (box.Right - box.Left > 4 && box.Bottom - box.Top > 4) found.Add(w);
            }
            return true;
        }, IntPtr.Zero);
        return reached ? found : new List<IntPtr>();
    }

    private sealed class Reading
    {
        public readonly List<object> Controls = new List<object>();
        public readonly List<KeyValuePair<string, int[]>> Texts = new List<KeyValuePair<string, int[]>>();
        public readonly List<int[]> Unnamed = new List<int[]>();
        public readonly HashSet<string> Names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        public bool Password, More;
        public int Seen;
    }

    private static void ReadTree(IntPtr window, string layer, Reading reading, int limit)
    {
        var title = Clean(Title(window));
        var cache = new CacheRequest();
        foreach (var property in WindowProperties) cache.Add(property);
        cache.TreeScope = TreeScope.Subtree;
        cache.AutomationElementMode = AutomationElementMode.None;
        cache.TreeFilter = new AndCondition(Automation.RawViewCondition,
            new PropertyCondition(AutomationElement.IsOffscreenProperty, false));
        var root = AutomationElement.FromHandle(window).GetUpdatedCache(cache);
        if (root == null) return;
        var box = WindowBox(window);
        var stack = new Stack<AutomationElement>();
        stack.Push(root);
        string lastKey = null, lastName = null;
        int[] lastRect = null;
        while (stack.Count > 0 && reading.Seen < 6000)
        {
            var element = stack.Pop();
            reading.Seen++;
            try
            {
                var info = element.Cached;
                var bounds = info.BoundingRectangle;
                var visible = !bounds.IsEmpty && bounds.Width > 1 && bounds.Height > 1;
                if (visible)
                {
                    double cx = bounds.X + bounds.Width / 2, cy = bounds.Y + bounds.Height / 2;
                    visible = cx >= box.Left && cx <= box.Right && cy >= box.Top && cy <= box.Bottom;
                }
                var rect = visible ? new [] { (int)bounds.Left, (int)bounds.Top, (int)bounds.Right, (int)bounds.Bottom } : null;
                var type = info.ControlType;
                if (type == ControlType.ScrollBar) continue;  // its arrows and pages are noise; scroll instead
                var name = Clean(info.Name);
                if (name.Length > 120) name = name.Substring(0, 120);
                if (CodeName.IsMatch(name)) name = "";
                var kind = Kind(type);
                if (kind == "document" && (name == title || (rect != null && rect[0] <= box.Left + 12 &&
                    rect[1] <= box.Top + 12 && rect[2] >= box.Right - 12 && rect[3] >= box.Bottom - 12)))
                    kind = "";  // the whole window again
                if (kind == "field" && visible && Cached(element, ValuePattern.IsReadOnlyProperty) is bool &&
                    (bool)Cached(element, ValuePattern.IsReadOnlyProperty))
                {
                    // A read-only field is a label (a file's name under its icon, a group heading): text.
                    var shown = Clean(Cached(element, ValuePattern.ValueProperty) as string);
                    if (shown.Any(Char.IsLetterOrDigit))
                        reading.Texts.Add(new KeyValuePair<string, int[]>(shown.Length > 120 ? shown.Substring(0, 120) : shown, rect));
                    kind = "";
                }
                if (info.IsPassword) reading.Password = true;
                if (type == ControlType.Text || (type == ControlType.Group && name == "" && visible &&
                    Regex.IsMatch(info.LocalizedControlType ?? "", "video|audio", RegexOptions.IgnoreCase)))
                {
                    if (type == ControlType.Text && visible && name.Any(Char.IsLetterOrDigit))
                        reading.Texts.Add(new KeyValuePair<string, int[]>(
                            (info.LocalizedControlType == "heading" ? "# " : "") + name, rect));
                    else if (type == ControlType.Group)
                    {
                        kind = "video";  // a player has no name; clicking it plays or pauses
                        name = Clean(info.LocalizedControlType);
                    }
                }
                if (kind != "" && visible && (kind != "document" || name != ""))
                {
                    if (name == "")
                    {
                        if (kind != "document" && reading.Unnamed.Count < 60) reading.Unnamed.Add(rect);
                    }
                    else
                    {
                        var key = kind + "|" + name;
                        // A split button and its inner button, a list item and its own link: one entry.
                        bool same = key == lastKey && lastRect != null && Math.Abs(lastRect[0] - rect[0]) < 8 &&
                                    Math.Abs(lastRect[1] - rect[1]) < 8;
                        var value = info.IsPassword || kind == "document" ? null : Cached(element, ValuePattern.ValueProperty) as string;
                        value = Clean(value);
                        if (value.Length > 80) value = value.Substring(0, 79) + "\u2026";
                        // A file's name box under its icon repeats the item it belongs to.
                        if (kind == "field" && value != "" && lastName != null &&
                            String.Equals(value, lastName, StringComparison.OrdinalIgnoreCase)) same = true;
                        if (!same && reading.Controls.Count < limit)
                        {
                            var control = new Dictionary<string, object> { { "name", name }, { "kind", kind }, { "rect", rect } };
                            if (layer != null) control["layer"] = layer;
                            if (!info.IsEnabled) control["disabled"] = true;
                            if (info.IsPassword) control["password"] = true;
                            var toggle = Cached(element, TogglePattern.ToggleStateProperty);
                            if (toggle is ToggleState)
                                control["state"] = (ToggleState)toggle == ToggleState.On ? "on" :
                                                   (ToggleState)toggle == ToggleState.Off ? "off" : "mixed";
                            var selected = Cached(element, SelectionItemPattern.IsSelectedProperty);
                            if (selected is bool && (bool)selected) control["selected"] = true;
                            var expand = Cached(element, ExpandCollapsePattern.ExpandCollapseStateProperty);
                            if (expand is ExpandCollapseState && (ExpandCollapseState)expand != ExpandCollapseState.LeafNode)
                                control["expanded"] = (ExpandCollapseState)expand == ExpandCollapseState.Expanded;
                            if (value != "" && value != name) control["value"] = value;
                            reading.Controls.Add(control);
                            reading.Names.Add(name);
                            lastName = name;
                        }
                        else if (!same) reading.More = true;
                        lastKey = key;
                        lastRect = rect;
                    }
                }
                var children = element.CachedChildren;
                for (int i = children.Count - 1; i >= 0; i--) stack.Push(children[i]);
            }
            catch (ElementNotAvailableException) { }
            catch (InvalidOperationException) { }
        }
    }

    // A window's named controls and short readable texts, in reading order, in screen pixels.
    private static object ReadWindow(IntPtr window, Dictionary<string, object> request)
    {
        var watch = Stopwatch.StartNew();
        if (window == IntPtr.Zero) window = GetForegroundWindow();
        if (window == IntPtr.Zero || !IsWindow(window)) return Failure("There is no window to read.");
        window = GetAncestor(window, 2);
        uint pid;
        GetWindowThreadProcessId(window, out pid);
        var cls = ClassOf(window);
        if (pid == 0 || OwnWindow(pid, cls)) return new { ok = true, available = false, why = "starfall" };
        if (IsIconic(window)) return new { ok = true, available = false, why = "minimized" };
        int limit = IntArg(request, "limit", 120, 1, 300), textLimit = IntArg(request, "texts", 15, 0, 60);
        var reading = new Reading();
        int popups = 0;
        foreach (var popup in PopupsAbove(window, pid))
        {
            try { ReadTree(popup, "menu", reading, limit); popups++; }
            catch (ElementNotAvailableException) { }
        }
        var popupMs = watch.ElapsedMilliseconds;
        ReadTree(window, null, reading, limit);
        var texts = new List<object>();
        var shown = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var text in reading.Texts)
        {
            var bare = text.Key.StartsWith("# ") ? text.Key.Substring(2) : text.Key;
            if (texts.Count >= textLimit) { reading.More = true; break; }
            if (reading.Names.Contains(bare) || !shown.Add(bare)) continue;
            texts.Add(new { text = text.Key, rect = text.Value });
        }
        var box = WindowBox(window);
        string process = "";
        try { using (var p = Process.GetProcessById((int)pid)) process = p.ProcessName; } catch (Exception) { }
        return new { ok = true, available = true, hwnd = window.ToInt64(), title = Clean(Title(window)), cls, process,
                     box = new [] { box.Left, box.Top, box.Right, box.Bottom }, controls = reading.Controls, texts,
                     unnamed = reading.Unnamed, password = reading.Password, truncated = reading.More,
                     popups, seen = reading.Seen, ms = watch.ElapsedMilliseconds, popup_ms = popupMs };
    }

    // ---- Words on screen, read by Windows' own OCR (Windows.Media.Ocr; nothing leaves the PC) ---------

    private static global::Windows.Media.Ocr.OcrEngine OcrReader;

    private static object ReadText(IntPtr window, Dictionary<string, object> request)
    {
        var watch = Stopwatch.StartNew();
        if (window == IntPtr.Zero) window = GetForegroundWindow();
        if (window == IntPtr.Zero || !IsWindow(window)) return Failure("There is no window to read.");
        window = GetAncestor(window, 2);
        uint pid;
        GetWindowThreadProcessId(window, out pid);
        if (pid == 0 || OwnWindow(pid, ClassOf(window)) || IsIconic(window))
            return new { ok = true, available = false };
        if (OcrReader == null)
            OcrReader = global::Windows.Media.Ocr.OcrEngine.TryCreateFromUserProfileLanguages();
        if (OcrReader == null) return Failure("Windows has no OCR language installed.");
        var box = WindowBox(window);
        // Only the part of the window that is on a screen.
        int vx = GetSystemMetrics(76), vy = GetSystemMetrics(77);
        int left = Math.Max(box.Left, vx), top = Math.Max(box.Top, vy);
        int right = Math.Min(box.Right, vx + GetSystemMetrics(78)), bottom = Math.Min(box.Bottom, vy + GetSystemMetrics(79));
        int width = right - left, height = bottom - top;
        if (width < 8 || height < 8) return new { ok = true, available = false };
        int scale = IntArg(request, "scale", 1, 1, 3);
        int most = (int)global::Windows.Media.Ocr.OcrEngine.MaxImageDimension;
        while (scale > 1 && Math.Max(width, height) * scale > most) scale--;
        if (Math.Max(width, height) > most) return Failure("The window is too large for OCR.");
        int w = width * scale, h = height * scale;
        byte[] pixels;
        using (var shot = new System.Drawing.Bitmap(width, height, System.Drawing.Imaging.PixelFormat.Format32bppArgb))
        {
            using (var g = System.Drawing.Graphics.FromImage(shot))
                g.CopyFromScreen(left, top, 0, 0, new System.Drawing.Size(width, height),
                                 System.Drawing.CopyPixelOperation.SourceCopy);
            var image = shot;
            System.Drawing.Bitmap larger = null;
            if (scale > 1)
            {
                // Small interface text reads better enlarged.
                larger = new System.Drawing.Bitmap(w, h, System.Drawing.Imaging.PixelFormat.Format32bppArgb);
                using (var g = System.Drawing.Graphics.FromImage(larger))
                {
                    g.InterpolationMode = System.Drawing.Drawing2D.InterpolationMode.Bilinear;
                    g.DrawImage(shot, 0, 0, w, h);
                }
                image = larger;
            }
            var bits = image.LockBits(new System.Drawing.Rectangle(0, 0, w, h),
                System.Drawing.Imaging.ImageLockMode.ReadOnly, System.Drawing.Imaging.PixelFormat.Format32bppArgb);
            try
            {
                pixels = new byte[w * h * 4];
                for (int row = 0; row < h; row++)
                    Marshal.Copy(bits.Scan0 + row * bits.Stride, pixels, row * w * 4, w * 4);
            }
            finally
            {
                image.UnlockBits(bits);
                if (larger != null) larger.Dispose();
            }
        }
        var captureMs = watch.ElapsedMilliseconds;
        // Plain WinRT calls only: the .NET helpers for WinRT tasks and buffers need the SDK's metadata.
        var writer = new global::Windows.Storage.Streams.DataWriter();
        writer.WriteBytes(pixels);
        var bitmap = global::Windows.Graphics.Imaging.SoftwareBitmap.CreateCopyFromBuffer(writer.DetachBuffer(),
            global::Windows.Graphics.Imaging.BitmapPixelFormat.Bgra8, w, h);
        global::Windows.Media.Ocr.OcrResult result;
        using (bitmap)
        {
            var pending = OcrReader.RecognizeAsync(bitmap);
            while (pending.Status == global::Windows.Foundation.AsyncStatus.Started && watch.ElapsedMilliseconds < 4000)
                Thread.Sleep(3);
            if (pending.Status != global::Windows.Foundation.AsyncStatus.Completed)
            {
                pending.Cancel();
                return Failure("Windows OCR did not finish.");
            }
            result = pending.GetResults();
        }
        var lines = new List<object>();
        foreach (var line in result.Lines)
        {
            var words = new List<object>();
            foreach (var word in line.Words)
            {
                var r = word.BoundingRect;
                words.Add(new object[] { word.Text, (int)(left + r.X / scale), (int)(top + r.Y / scale),
                    (int)Math.Ceiling(left + (r.X + r.Width) / scale), (int)Math.Ceiling(top + (r.Y + r.Height) / scale) });
            }
            if (words.Count > 0) lines.Add(new { text = Clean(line.Text), words });
        }
        return new { ok = true, available = true, lines, scale, box = new [] { left, top, right, bottom },
                     ms = watch.ElapsedMilliseconds, capture_ms = captureMs, language = OcrReader.RecognizerLanguage.LanguageTag };
    }

    [MTAThread]
    private static void Main()
    {
        try { SetProcessDpiAwareness(2); } catch (EntryPointNotFoundException) { }
        Console.InputEncoding = new UTF8Encoding(false);
        Console.OutputEncoding = new UTF8Encoding(false);
        string line;
        while ((line = Console.ReadLine()) != null)
        {
            object response;
            try
            {
                var request = Json.Deserialize<Dictionary<string,object>>(line);
                var window = new IntPtr(Convert.ToInt64(request["hwnd"]));
                var op = StringArg(request,"op");
                if (op == "snapshot") response = Snapshot(window);
                else if (op == "frame") response = Frame(window);
                else if (op == "focused") response = Focused();
                else if (op == "window") response = ReadWindow(window, request);
                else if (op == "ocr") response = ReadText(window, request);
                else if (op == "click" || op == "focus" || op == "fill") response = Act(request,window,op);
                else response = Failure("Unsupported browser operation.");
            }
            catch (ElementNotAvailableException) { response = Failure("The browser page changed."); }
            catch (Exception) { response = Failure("The browser accessibility control could not respond."); }
            Console.WriteLine(Json.Serialize(response));
        }
    }
}
