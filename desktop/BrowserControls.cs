// Private stdin/stdout bridge to the foreground Chrome or Edge accessibility tree,
// and to any window's own controls: tabs, their close buttons, New tab, Minimize / Maximize / Close.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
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
    [StructLayout(LayoutKind.Sequential)] private struct Point32 { public int X, Y; }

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
                if (rect != null) tabs.Add(new { name, selected, rect, close });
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
                     cls = Clean(current.ClassName) };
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
                else if (op == "click" || op == "focus" || op == "fill") response = Act(request,window,op);
                else response = Failure("Unsupported browser operation.");
            }
            catch (ElementNotAvailableException) { response = Failure("The browser page changed."); }
            catch (Exception) { response = Failure("The browser accessibility control could not respond."); }
            Console.WriteLine(Json.Serialize(response));
        }
    }
}
