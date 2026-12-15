using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Text.Json;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Shell;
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
    /// <summary>展开态窗口圆角（DIP）。</summary>
    private const double ExpandedRadius = 18;
    /// <summary>折叠球圆角：76 的一半 = 正圆。</summary>
    private const double FoldedRadius = FoldedSize / 2;
    /// <summary>折叠 / 展开动画时长（毫秒）。</summary>
    private const int FoldAnimMs = 280;
    /// <summary>拖拽时轮询光标位置的间隔（毫秒）。</summary>
    private const int DragPollMs = 15;
    private const int VkLButton = 0x01;

    private static readonly string StateFile = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "PhoneRemoteDesktop", "mini-window.json");

    private readonly WebView2 browser = new();
    private readonly Uri page;
    private readonly string origin;
    private Point? savedPosition;
    private bool folded;
    private bool started;
    private double cornerRadius = ExpandedRadius;

    // 拖拽：页面发来 mini-drag 时记下光标起点，定时轮询光标 + 左键状态来移动窗口。
    // 不能再依赖 DragMove()：postMessage 是异步到达的，那时鼠标捕获状态已经不对，
    // DragMove 会抛 InvalidOperationException 被吞掉，表现为「拖不动」。
    private DispatcherTimer? dragTimer;
    private POINT dragCursorStart;
    private double dragLeftStart;
    private double dragTopStart;
    private double dragScaleX = 1;
    private double dragScaleY = 1;

    // 折叠 / 展开动画：右下角锚定，宽高 + 圆角一起插值，每帧重算窗口区域。
    private DispatcherTimer? foldTimer;
    private DateTime foldStartedAt;
    private double foldFromW, foldFromH, foldFromL, foldFromT, foldFromR;
    private double foldToW, foldToH, foldToL, foldToT, foldToR;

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
        Background = new SolidColorBrush(Color.FromRgb(0x0E, 0x08, 0x14));
        // 无边框：WindowChrome 四项全部归零，WebView2 铺满整窗。
        // 不用 AllowsTransparency —— 透明窗口 + WebView2 合成层会出渲染问题。
        WindowChrome.SetWindowChrome(this, new WindowChrome
        {
            CaptionHeight = 0,
            ResizeBorderThickness = new Thickness(0),
            GlassFrameThickness = new Thickness(0),
            CornerRadius = new CornerRadius(0)
        });

        // 必须在 EnsureCoreWebView2Async 之前设，否则页面出第一帧前会闪白。
        browser.DefaultBackgroundColor = System.Drawing.Color.FromArgb(0x0E, 0x08, 0x14);
        Content = browser;

        LoadState();
        cornerRadius = folded ? FoldedRadius : ExpandedRadius;
        Width = folded ? FoldedSize : NormalWidth;
        Height = folded ? FoldedSize : NormalHeight;
        var start = savedPosition ??
            (double.IsFinite(initialPosition.X) && double.IsFinite(initialPosition.Y) ? initialPosition : DefaultPosition());
        Left = start.X;
        Top = start.Y;
        ClampToWorkArea();

        // 窗口 Hide 之后再 Show 会重新触发 Loaded：WebView2 只初始化一次，重复 Ensure 会出问题。
        Loaded += (_, _) =>
        {
            if (started) return;
            started = true;
            _ = InitializeAsync(environment, dev);
        };
        SourceInitialized += (_, _) => ApplyRegion();
        SizeChanged += (_, _) => ApplyRegion();
        // 圆球被拖到另一块缩放比不同的屏幕时，区域要按新 DPI 重算，否则圆会被切掉一圈。
        DpiChanged += (_, _) => ApplyRegion();
        IsVisibleChanged += (_, _) =>
        {
            if (!IsVisible)
            {
                dragTimer?.Stop();
                return;
            }
            ClampToWorkArea();
            ApplyRegion();
        };
        // 自己的 Closing 不拦（不设 e.Cancel）：只被主窗口关闭时一起关掉。
        Closed += (_, _) =>
        {
            dragTimer?.Stop();
            foldTimer?.Stop();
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

    private void ToggleFold()
    {
        if (!Dispatcher.CheckAccess())
        {
            Dispatcher.BeginInvoke(new Action(ToggleFold));
            return;
        }
        EndDrag(false);
        // 折叠 / 展开都钉住右下角，圆球才不会在两个状态之间乱跳。
        var right = double.IsFinite(Left) && double.IsFinite(Width) ? Left + Width : double.NaN;
        var bottom = double.IsFinite(Top) && double.IsFinite(Height) ? Top + Height : double.NaN;
        if (!double.IsFinite(right) || !double.IsFinite(bottom))
        {
            var fallback = DefaultPosition();
            right = fallback.X + NormalWidth;
            bottom = fallback.Y + NormalHeight;
        }
        var toFolded = !folded;
        folded = toFolded;
        var toW = toFolded ? FoldedSize : NormalWidth;
        var toH = toFolded ? FoldedSize : NormalHeight;
        var toL = right - toW;
        var toT = bottom - toH;
        var work = SystemParameters.WorkArea;
        toL = Math.Min(Math.Max(toL, work.Left), Math.Max(work.Left, work.Right - toW));
        toT = Math.Min(Math.Max(toT, work.Top), Math.Max(work.Top, work.Bottom - toH));
        var fromW = double.IsFinite(Width) ? Width : toW;
        var fromH = double.IsFinite(Height) ? Height : toH;
        var fromL = double.IsFinite(Left) ? Left : toL;
        var fromT = double.IsFinite(Top) ? Top : toT;
        var fromR = cornerRadius;
        var toR = toFolded ? FoldedRadius : ExpandedRadius;

        if (!SystemParameters.ClientAreaAnimation)
        {
            // 系统关了「窗口动画」就直接跳到终态。
            ApplyFrame(toW, toH, toL, toT, toR);
            SaveState();
            return;
        }

        foldFromW = fromW; foldFromH = fromH; foldFromL = fromL; foldFromT = fromT; foldFromR = fromR;
        foldToW = toW; foldToH = toH; foldToL = toL; foldToT = toT; foldToR = toR;
        foldStartedAt = DateTime.UtcNow;
        if (foldTimer is null)
        {
            foldTimer = new DispatcherTimer(DispatcherPriority.Render) { Interval = TimeSpan.FromMilliseconds(12) };
            foldTimer.Tick += OnFoldTick;
        }
        foldTimer.Start();
    }

    private void OnFoldTick(object? sender, EventArgs e)
    {
        var t = (DateTime.UtcNow - foldStartedAt).TotalMilliseconds / FoldAnimMs;
        if (t >= 1) t = 1;
        // ease-out cubic：起步快、收尾稳，和页面里 --fold 的过渡观感一致。
        var k = 1 - Math.Pow(1 - t, 3);
        ApplyFrame(
            foldFromW + (foldToW - foldFromW) * k,
            foldFromH + (foldToH - foldFromH) * k,
            foldFromL + (foldToL - foldFromL) * k,
            foldFromT + (foldToT - foldFromT) * k,
            foldFromR + (foldToR - foldFromR) * k);
        if (t >= 1)
        {
            foldTimer?.Stop();
            SaveState();
        }
    }

    private void ApplyFrame(double width, double height, double left, double top, double radius)
    {
        Width = width;
        Height = height;
        Left = left;
        Top = top;
        cornerRadius = radius;
        ApplyRegion();
    }

    private void ClampToWorkArea()
    {
        var work = SystemParameters.WorkArea;
        if (!double.IsFinite(Left) || !double.IsFinite(Top))
        {
            var fallback = DefaultPosition();
            Left = fallback.X;
            Top = fallback.Y;
        }
        var width = double.IsFinite(Width) ? Width : NormalWidth;
        var height = double.IsFinite(Height) ? Height : NormalHeight;
        // 工作区可能比窗口还小（超窄屏），上限先钉在工作区左上角。
        var maxLeft = Math.Max(work.Left, work.Right - width);
        var maxTop = Math.Max(work.Top, work.Bottom - height);
        Left = Math.Min(Math.Max(Left, work.Left), maxLeft);
        Top = Math.Min(Math.Max(Top, work.Top), maxTop);
    }

    private void ApplyRegion()
    {
        var hwnd = new WindowInteropHelper(this).Handle;
        if (hwnd == IntPtr.Zero) return;
        // 区域按物理像素算：WPF 的 Width/Height 是 DIP，必须乘当前窗口的 DPI 缩放。
        var dpi = VisualTreeHelper.GetDpi(this);
        var logicalWidth = double.IsFinite(Width) ? Width : FoldedSize;
        var logicalHeight = double.IsFinite(Height) ? Height : FoldedSize;
        var width = (int)Math.Round(logicalWidth * dpi.DpiScaleX);
        var height = (int)Math.Round(logicalHeight * dpi.DpiScaleY);
        if (width <= 0 || height <= 0) return;
        // 展开态是 18 DIP 圆角；折叠态 cornerRadius = 38，椭圆直径 76 = 满宽，裁成正圆。
        // CreateRoundRectRgn 的椭圆参数是「直径」而不是半径。
        var ellipse = (int)Math.Round(Math.Max(0, cornerRadius) * 2 * dpi.DpiScaleX);
        var region = CreateRoundRectRgn(0, 0, width, height, ellipse, ellipse);
        if (region == IntPtr.Zero) return;
        if (SetWindowRgn(hwnd, region, true) == 0)
        {
            // 失败时系统不接管区域的所有权，自己释放，否则泄漏 GDI 句柄。
            DeleteObject(region);
        }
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
            File.WriteAllText(StateFile, JsonSerializer.Serialize(new { x = Left, y = Top, folded }));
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

    [DllImport("gdi32.dll", SetLastError = true)]
    private static extern IntPtr CreateRoundRectRgn(int left, int top, int right, int bottom, int widthEllipse, int heightEllipse);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern int SetWindowRgn(IntPtr hWnd, IntPtr hRgn, bool redraw);

    [DllImport("gdi32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool DeleteObject(IntPtr handle);
}