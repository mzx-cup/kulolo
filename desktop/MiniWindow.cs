using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Text.Json;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Threading;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.Wpf;

namespace PhoneRemote.Desktop;

/// <summary>
/// 悬浮小窗：第二个 WebView2 窗口（/mini.html，与主窗口同源，复用同一个 CoreWebView2Environment）。
/// 正常 360×520，折叠成 76×76 的圆球；位置和折叠状态存 %LOCALAPPDATA%\PhoneRemoteDesktop\mini-window.json。
/// 页面用 window.chrome.webview.postMessage("字符串") 驱动：拖动 / 折叠 / 隐藏。
/// </summary>
internal sealed class MiniWindow : Window
{
    /// <summary>页面在标题栏 mousedown 时发来：宿主在 UI 线程 DragMove()。</summary>
    public const string DragMessage = "phone-remote:mini-drag";
    /// <summary>在折叠（76×76 圆球）和展开（360×520）之间切换。</summary>
    public const string FoldMessage = "phone-remote:mini-fold";
    /// <summary>隐藏小窗（Hide，不结束进程）。</summary>
    public const string CloseMessage = "phone-remote:mini-close";
    /// <summary>主窗口页面发的开关消息：主窗口收到后显示 / 隐藏本窗口。</summary>
    public const string ToggleMessage = "phone-remote:toggle-mini";

    private const double NormalWidth = 360;
    private const double NormalHeight = 520;
    private const double FoldedSize = 76;
    private const double Edge = 24;
    /// <summary>拖拽时轮询光标位置的间隔（毫秒）。</summary>
    private const int DragPollMs = 15;
    private const int VkLButton = 0x01;

    private static readonly string StateFile = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "PhoneRemoteDesktop", "mini-window.json");

    private readonly WebView2CompositionControl browser = new();
    private readonly Uri page;
    private readonly string origin;
    private Point? savedPosition;
    private bool folded;
    private bool started;


    // 拖拽：页面发来 mini-drag 时记下光标起点，定时轮询光标 + 左键状态来移动窗口。
    // 不能再依赖 DragMove()：postMessage 是异步到达的，那时鼠标捕获状态已经不对，
    // DragMove 会抛 InvalidOperationException 被吞掉，表现为「拖不动」。
    private DispatcherTimer? dragTimer;
    private POINT dragCursorStart;
    private double dragLeftStart;
    private double dragTopStart;
    private double dragScaleX = 1;
    private double dragScaleY = 1;

    public MiniWindow(CoreWebView2Environment environment, Uri page, bool dev, Point initialPosition)
    {
        this.page = page;
        origin = page.GetLeftPart(UriPartial.Authority);

        Title = "手机遥控台 · 小窗";
        WindowStyle = WindowStyle.None;
        ResizeMode = ResizeMode.NoResize;
        WindowStartupLocation = WindowStartupLocation.Manual;
        Topmost = true;
        ShowInTaskbar = false;
        // 不设 Owner：主窗口最小化时小窗必须仍然可见。
        // 保持合成表面尺寸不变，透明像素可穿透，圆角和收放由页面绘制。
        AllowsTransparency = true;
        Background = Brushes.Transparent;
        browser.DefaultBackgroundColor = System.Drawing.Color.Transparent;
        Content = browser;
        LoadState();
        Width = NormalWidth;
        Height = NormalHeight;
        var start = savedPosition ??
            (double.IsFinite(initialPosition.X) && double.IsFinite(initialPosition.Y) ? initialPosition : DefaultPosition());
        Left = start.X - (folded && savedPosition.HasValue ? Width - FoldedSize : 0);
        Top = start.Y - (folded && savedPosition.HasValue ? Height - FoldedSize : 0);
        ClampToWorkArea();

        // 窗口 Hide 之后再 Show 会重新触发 Loaded：WebView2 只初始化一次，重复 Ensure 会出问题。
        Loaded += (_, _) =>
        {
            if (started) return;
            started = true;
            _ = InitializeAsync(environment, dev);
        };
        IsVisibleChanged += (_, _) =>
        {
            if (!IsVisible)
            {
                dragTimer?.Stop();
                return;
            }
            ClampToWorkArea();
        };
        // 自己的 Closing 不拦（不设 e.Cancel）：只被主窗口关闭时一起关掉。
        Closed += (_, _) =>
        {
            dragTimer?.Stop();
            IsClosed = true;
            SaveState();
            try { browser.Dispose(); }
            catch (Exception) { }
        };
    }

    /// <summary>窗口已经关掉（Alt+F4 也关得掉）：主窗口据此决定要不要重新建一个。</summary>
    public bool IsClosed { get; private set; }

    /// <summary>用户在小窗里点了隐藏（页面发 mini-close）：主窗口据此把最小化的主窗还原。</summary>
    public event Action? Hidden;

    /// <summary>后端被看门狗重启后，主窗口让小窗也重载一次（事件 id 重新计数，旧游标会漏事件）。</summary>
    public void Reload()
    {
        if (IsClosed || browser.CoreWebView2 is null) return;
        browser.Reload();
    }

    /// <summary>没有持久化记录时的默认左上角：贴工作区右下角，留 24px 边距。</summary>
    public static Point DefaultPosition()
    {
        var work = SystemParameters.WorkArea;
        return new Point(work.Right - NormalWidth - Edge, work.Bottom - NormalHeight - Edge);
    }

    private async Task InitializeAsync(CoreWebView2Environment environment, bool dev)
    {
        try
        {
            await browser.EnsureCoreWebView2Async(environment);
            var core = browser.CoreWebView2;
            core.Settings.AreDevToolsEnabled = dev;
            core.NewWindowRequested += (_, e) => e.Handled = true;
            // 只放行同源导航，做法和主窗口一致。
            core.NavigationStarting += (_, e) =>
            {
                if (!Uri.TryCreate(e.Uri, UriKind.Absolute, out var target) ||
                    target.GetLeftPart(UriPartial.Authority) != origin)
                    e.Cancel = true;
            };
            core.WebMessageReceived += (_, e) => OnWebMessage(e);
            core.Settings.IsZoomControlEnabled = false;
            browser.Source = page;
        }
        catch (Exception)
        {
            // 小窗起不来不该拖垮主窗口：关掉自己，下次 toggle-mini 重新建一个。
            if (IsClosed) return;
            try { Close(); }
            catch (InvalidOperationException) { }
        }
    }

    private void OnWebMessage(CoreWebView2WebMessageReceivedEventArgs e)
    {
        // postMessage("字符串") 在宿主侧是 JSON 形式（带引号），TryGetWebMessageAsString 会抛异常；
        // 两种形态都要认，和主窗口的做法一致。
        string? text = null;
        try { text = e.TryGetWebMessageAsString(); }
        catch (InvalidOperationException) { }
        if (text is null)
        {
            var json = e.WebMessageAsJson;
            if (json.Length >= 2 && json[0] == '"' && json[^1] == '"')
                text = json.Substring(1, json.Length - 2);
        }
        switch (text)
        {
            case "phone-remote:mini-ready": SyncFold(); break;
            case "phone-remote:mini-settled":
                // 合成表面在部分驱动上会保留上一帧的命中区域。动画结束后排除球外的空白。
                if (folded)
                    browser.Clip = new RectangleGeometry(new Rect(Width - FoldedSize, Height - FoldedSize, FoldedSize, FoldedSize));
                break;
            case DragMessage: BeginDrag(); break;
            case FoldMessage: ToggleFold(); break;
            case CloseMessage:
                EndDrag(false);
                Hide();
                Hidden?.Invoke();
                break;
        }
    }

    private void BeginDrag()
    {
        if (!Dispatcher.CheckAccess())
        {
            Dispatcher.BeginInvoke(new Action(BeginDrag));
            return;
        }
        if (!IsVisible) return;
        if (!GetCursorPos(out dragCursorStart)) return;
        dragLeftStart = Left;
        dragTopStart = Top;
        var dpi = VisualTreeHelper.GetDpi(this);
        dragScaleX = dpi.DpiScaleX > 0.01 ? dpi.DpiScaleX : 1;
        dragScaleY = dpi.DpiScaleY > 0.01 ? dpi.DpiScaleY : 1;
        if (dragTimer is null)
        {
            dragTimer = new DispatcherTimer(DispatcherPriority.Render) { Interval = TimeSpan.FromMilliseconds(DragPollMs) };
            dragTimer.Tick += OnDragTick;
        }
        dragTimer.Start();
    }

    private void OnDragTick(object? sender, EventArgs e)
    {
        if ((GetAsyncKeyState(VkLButton) & 0x8000) == 0)
        {
            EndDrag(true);
            return;
        }
        if (!GetCursorPos(out var cursor)) return;
        // GetCursorPos 是物理像素，WPF 的 Left/Top 是 DIP，要除以当前 DPI 缩放。
        Left = dragLeftStart + (cursor.X - dragCursorStart.X) / dragScaleX;
        Top = dragTopStart + (cursor.Y - dragCursorStart.Y) / dragScaleY;
        ClampToWorkArea();
    }

    private void EndDrag(bool save)
    {
        if (dragTimer is not { IsEnabled: true }) return;
        dragTimer.Stop();
        if (!save) return;
        ClampToWorkArea();
        SaveState();
    }

    private void SyncFold()
    {
        browser.CoreWebView2?.PostWebMessageAsString(folded ? "ball" : "panel");
    }

    private void ToggleFold()
    {
        EndDrag(false);
        browser.Clip = null;
        folded = !folded;
        ClampToWorkArea();
        SyncFold();
        SaveState();
    }

    private void ClampToWorkArea()
    {
        var work = SystemParameters.WorkArea;
        // 球位于透明画布右下角，拖动时仅限制可见部分。
        var minX = work.Left - (folded ? Width - FoldedSize : 0);
        var minY = work.Top - (folded ? Height - FoldedSize : 0);
        Left = Math.Clamp(Left, minX, Math.Max(minX, work.Right - Width));
        Top = Math.Clamp(Top, minY, Math.Max(minY, work.Bottom - Height));
    }

    private void LoadState()
    {
        try
        {
            if (!File.Exists(StateFile)) return;
            using var data = JsonDocument.Parse(File.ReadAllText(StateFile));
            var root = data.RootElement;
            if (root.ValueKind != JsonValueKind.Object) return;
            if (root.TryGetProperty("x", out var x) && x.ValueKind == JsonValueKind.Number &&
                x.TryGetDouble(out var xValue) && double.IsFinite(xValue) &&
                root.TryGetProperty("y", out var y) && y.ValueKind == JsonValueKind.Number &&
                y.TryGetDouble(out var yValue) && double.IsFinite(yValue))
                savedPosition = new Point(xValue, yValue);
            if (root.TryGetProperty("folded", out var state) &&
                (state.ValueKind == JsonValueKind.True || state.ValueKind == JsonValueKind.False))
                folded = state.GetBoolean();
        }
        catch (Exception)
        {
            // 读不到就按默认位置、展开状态起，静默降级。
        }
    }

    private void SaveState()
    {
        try
        {
            if (!double.IsFinite(Left) || !double.IsFinite(Top)) return;
            var folder = Path.GetDirectoryName(StateFile);
            if (!string.IsNullOrEmpty(folder)) Directory.CreateDirectory(folder);
            File.WriteAllText(StateFile, JsonSerializer.Serialize(new { x = Left + (folded ? Width - FoldedSize : 0), y = Top + (folded ? Height - FoldedSize : 0), folded }));
        }
        catch (Exception)
        {
            // 写不进去不影响小窗本身，静默降级。
        }
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct POINT
    {
        public int X;
        public int Y;
    }

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool GetCursorPos(out POINT point);

    [DllImport("user32.dll")]
    private static extern short GetAsyncKeyState(int vKey);
}
