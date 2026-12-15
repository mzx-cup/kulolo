using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Net.Sockets;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.Wpf;

namespace PhoneRemote.Desktop;

internal static class Program
{
    [STAThread]
    private static void Main(string[] args)
    {
        if (args.Length > 2 || args.Length == 2 && args[1] != "--dev")
        {
            MessageBox.Show("请从项目目录运行 desktop/run.ps1。", "手机遥控台");
            return;
        }
        var installed = args.Length == 0;
        var scope = installed ? "PhoneRemoteDesktop" : "PhoneRemoteDesktopPreview";
        using var singleton = new Mutex(true, @"Local\" + scope, out var first);
        using var activate = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\" + scope + "Activate");
        if (!first)
        {
            // 重复双击不该只弹一句「已打开」就没了：唤起已经开着的那扇窗，然后自己退出。
            activate.Set();
            return;
        }
        var root = installed ? AppContext.BaseDirectory : Path.GetFullPath(args[0]);
        var window = new PreviewWindow(root, args.Length == 2, installed);
        window.RegisterActivation(activate);
        new Application().Run(window);
    }
}

internal sealed class PreviewWindow : Window
{
    private const string ReadyPrefix = "PHONE_REMOTE_READY ";
    private const string ReusePrefix = "PHONE_REMOTE_REUSE ";
    // 页面自己报「第一帧已经画出来了」用的消息；见 web-src/index.html 里的内联脚本。
    private const string PaintMessage = "phone-remote:first-paint";
    private static readonly Uri Vite = new("http://127.0.0.1:5273");
    private static readonly HttpClient Http = new(new HttpClientHandler { UseProxy = false })
    {
        Timeout = TimeSpan.FromSeconds(2)
    };
    private readonly CancellationTokenSource lifetime = new();
    private readonly TextBlock status = new()
    {
        Text = "正在启动手机遥控台…",
        TextWrapping = TextWrapping.Wrap,
        TextAlignment = TextAlignment.Center,
        HorizontalAlignment = HorizontalAlignment.Center,
        VerticalAlignment = VerticalAlignment.Center,
        MaxWidth = 780,
        Margin = new Thickness(24),
        Visibility = Visibility.Collapsed,
        Foreground = new SolidColorBrush(Color.FromRgb(0xEF, 0xDA, 0xE7))
    };
    private readonly WebView2 browser = new() { Visibility = Visibility.Collapsed };
    private readonly SplashView splash = new();
    private bool revealed;
    private readonly TaskCompletionSource<bool> firstPaint = new(TaskCreationOptions.RunContinuationsAsynchronously);
    private Process? backend;
    private Process? vite;
    private Uri? backendUrl;
    private string? userDataFolder;
    // WebView2 环境提升成字段：小窗复用同一个 environment（同一个用户数据目录、同一套运行时）。
    private CoreWebView2Environment? environment;
    private MiniWindow? mini;
    private bool checkingClose;
    private bool readyToClose;
    private EventWaitHandle? activation;
    private readonly DispatcherTimer updateTimer = new() { Interval = TimeSpan.FromSeconds(1) };
    // 后端看门狗：只在后端是宿主自己拉起来的（StartBackendAsync 的 READY 分支）时启用；
    // 复用别人后端（REUSE 分支）时 backend 是 null，不启用。
    private const int MaxBackendRestarts = 3;
    private static readonly TimeSpan BackendRestartWindow = TimeSpan.FromSeconds(60);
    private readonly List<DateTime> backendRestarts = new();
    private bool devMode;
    private Uri? pageUri;
    private string? pageOrigin;
    // 最近一次从 /api/update/status 读到的状态：更新重启时后端会先退出，宿主只能靠它判断「这不是崩溃」。
    private string? lastUpdateState;
    private DateTime lastUpdateStateAt;

    public PreviewWindow(string root, bool dev, bool installed)
    {
        devMode = dev;
        Title = installed ? "手机遥控台" : dev ? "手机遥控台 · 开发预览" : "手机遥控台 · 桌面预览";
        Icon = LoadIcon(Path.Combine(AppContext.BaseDirectory, "app.ico"));
        Width = 1440;
        Height = 900;
        MinWidth = 900;
        MinHeight = 620;
        WindowStartupLocation = WindowStartupLocation.CenterScreen;
        // 底色和启动幕布一致：WebView2 还没画第一帧时不会闪白。
        Background = new SolidColorBrush(Color.FromRgb(0x0E, 0x08, 0x14));
        // 窗口底色盖不住 WebView2 自己的合成层：它默认铺纯白，页面出第一帧前就是一片白。
        // 这个属性必须在 EnsureCoreWebView2Async 之前设才生效。
        browser.DefaultBackgroundColor = System.Drawing.Color.FromArgb(0x0E, 0x08, 0x14);
        var layout = new Grid();
        layout.Children.Add(browser);
        layout.Children.Add(splash);
        layout.Children.Add(status);
        Content = layout;
        Loaded += async (_, _) => await StartAsync(root, dev, installed);
        updateTimer.Tick += async (_, _) =>
        {
            updateTimer.Stop();
            if (await UpdateStateAsync() == "restarting")
            {
                readyToClose = true;
                Close();
            }
            else if (!lifetime.IsCancellationRequested)
                updateTimer.Start();
        };
        Closing += async (_, e) =>
        {
            if (readyToClose) return;
            e.Cancel = true;
            if (checkingClose) return;
            checkingClose = true;
            try
            {
                await Dispatcher.Yield();
                if (installed && (await UpdateStateAsync()) is "downloading" or "applying")
                {
                    MessageBox.Show(this, "正在准备更新，请稍候。", Title);
                    return;
                }
                if (backend is not null && !backend.HasExited && backendUrl is not null &&
                    await HasRunningScenarios(backendUrl))
                {
                    MessageBox.Show(this, "请先结束正在运行的手机场景，再关闭窗口。", Title);
                    return;
                }
                readyToClose = true;
                Close();
            }
            finally { checkingClose = false; }
        };
        Closed += (_, _) =>
        {
            lifetime.Cancel();
            updateTimer.Stop();
            browser.Dispose();
            // 小窗没有 Owner，主窗口关掉时必须自己带它走，否则进程会因为还剩一扇窗而退不出去。
            if (mini is { IsClosed: false }) mini.Close();
            mini = null;
            StopOwnedProcesses();
        };
    }

    private async Task StartAsync(string root, bool dev, bool installed)
    {
        try
        {
            LogWatchdog($"StartAsync 进入（root={root}, dev={dev}, installed={installed}）。");
            splash.Report(0.05, "正在唤醒服务");
            var browserReady = InitializeBrowserAsync(root, installed);
            backendUrl = (installed ? null : await ExistingSourceAsync(root)) ?? await StartBackendAsync(root, installed);
            LogWatchdog($"后端地址就绪：{backendUrl}，自托管={backend is not null}。");
            // backend 非 null 说明这个后端是宿主自己拉起来的，交给看门狗盯着。
            if (backend is not null) _ = WatchBackendAsync(root, dev, installed);
            splash.Report(0.3, "服务已就绪");
            var page = backendUrl;
            if (dev)
            {
                splash.Report(0.4, "正在启动 Vite 热更新");
                await StartViteAsync(root, backendUrl);
                splash.Report(0.6, "热更新已连接");
                page = Vite;
            }
            else
            {
                splash.Report(0.45, "正在等待页面响应");
                await WaitForPageAsync(page, backend);
                splash.Report(0.6, "页面已就绪");
            }
            splash.Report(0.68, "正在初始化 WebView2");
            await browserReady;
            splash.Report(0.82, "正在渲染界面");
            lifetime.Token.ThrowIfCancellationRequested();
            var origin = page.GetLeftPart(UriPartial.Authority);
            pageOrigin = origin;
            browser.CoreWebView2.Settings.AreDevToolsEnabled = dev;
            browser.CoreWebView2.NewWindowRequested += (_, e) => e.Handled = true;
            // 页面真正画出第一帧时会发一条字符串消息；幕布要等它，不能只等 NavigationCompleted。
            browser.CoreWebView2.WebMessageReceived += (_, e) =>
            {
                // postMessage("字符串") 在宿主侧是 JSON 形式（带引号），TryGetWebMessageAsString 会抛异常；
                // 两种形态都要认，否则页面明明报了首帧，这边永远等不到。
                string? text = null;
                try { text = e.TryGetWebMessageAsString(); }
                catch (InvalidOperationException) { }
                if (text is null)
                {
                    var json = e.WebMessageAsJson;
                    if (json.Length >= 2 && json[0] == '"' && json[^1] == '"')
                        text = json.Substring(1, json.Length - 2);
                }
                if (text == PaintMessage) firstPaint.TrySetResult(true);
                else if (text == MiniWindow.ToggleMessage && pageUri is not null) ToggleMini(pageUri, devMode);
            };
            browser.CoreWebView2.NavigationStarting += (_, e) =>
            {
                if (!Uri.TryCreate(e.Uri, UriKind.Absolute, out var target) ||
                    target.GetLeftPart(UriPartial.Authority) != pageOrigin)
                    e.Cancel = true;
            };
            browser.CoreWebView2.NavigationCompleted += async (_, result) =>
            {
                if (result.IsSuccess)
                {
                    // 导航完成不等于画出来了：DOM 刚到、样式和字体还没落地时，WebView2 那边就是一片空白。
                    // 等页面自己报「第一帧已绘制」再揭幕；页面万一没报（改造过），按模式兜底放行。
                    // dev 下 Vite 现编译 600+ 模块，首帧要 4~5 秒，兜底必须给够，否则幕布先退、页面还在编译。
                    await Task.WhenAny(firstPaint.Task, Task.Delay(dev ? 20000 : 6000));
                    await RevealAsync();
                }
                else
                {
                    splash.Visibility = Visibility.Collapsed;
                    status.Visibility = Visibility.Visible;
                    status.Text = $"无法加载遥控台页面（{result.WebErrorStatus}）。";
                }
            };
            pageUri = page;
            browser.Source = page;
            if (installed) updateTimer.Start();
        }
        catch (OperationCanceledException) when (lifetime.IsCancellationRequested) { }
        catch (Exception error)
        {
            splash.Visibility = Visibility.Collapsed;
            status.Visibility = Visibility.Visible;
            status.Text = $"无法启动手机遥控台\n\n{Describe(error)}\n\n{WriteCrashLog(error, dev, installed, root)}";
            StopOwnedProcesses();
        }
    }

    private async Task InitializeBrowserAsync(string root, bool installed)
    {
        environment = await CreateEnvironmentAsync(root, installed);
        lifetime.Token.ThrowIfCancellationRequested();
        await browser.EnsureCoreWebView2Async(environment);
    }

    /// <summary>
    /// 主窗口页面发来 phone-remote:toggle-mini：小窗懒创建（首次点按钮才建，不拖慢启动），已显示就隐藏。
    /// </summary>
    private void ToggleMini(Uri page, bool dev)
    {
        if (mini is { IsClosed: true }) mini = null;
        if (mini is null)
        {
            if (environment is null) return;
            mini = new MiniWindow(environment, new Uri(page, "/mini.html"), dev, MiniWindow.DefaultPosition());
            // 用户在小窗里点隐藏（×）：把最小化的主窗口还原回来。
            mini.Hidden += RestoreMain;
        }
        if (mini.IsVisible)
        {
            mini.Hide();
            RestoreMain();
            return;
        }
        mini.Show();
        mini.Activate();
        // 小窗是遥控台的精简视图：启用时把主窗口收回任务栏，避免两扇窗抢焦点、遮住手机画面。
        WindowState = WindowState.Minimized;
    }

    /// <summary>小窗隐藏后还原并唤醒主窗口。</summary>
    private void RestoreMain()
    {
        if (lifetime.IsCancellationRequested) return;
        if (WindowState == WindowState.Minimized) WindowState = WindowState.Normal;
        Show();
        Activate();
    }

    /// <summary>
    /// 页面已渲染完成后立即交给页面，短暂的退场和入场动画同时播放。
    /// </summary>
    private async Task RevealAsync()
    {
        if (revealed) return;
        revealed = true;
        splash.Report(1, "准备完成");
        if (lifetime.IsCancellationRequested) return;

        browser.Visibility = Visibility.Visible;
        status.Visibility = Visibility.Collapsed;
        await PlayEntranceAsync();
        splash.BeginExit();
        await Task.Delay(35);
        var fade = new DoubleAnimation(0, TimeSpan.FromMilliseconds(300))
        {
            EasingFunction = new CubicEase { EasingMode = EasingMode.EaseOut },
            FillBehavior = FillBehavior.Stop
        };
        fade.Completed += (_, _) =>
        {
            splash.Visibility = Visibility.Collapsed;
            splash.Opacity = 1;
        };
        splash.BeginAnimation(OpacityProperty, fade);
    }

    private async Task PlayEntranceAsync()
    {
        // 页面的入场交给 CSS 做：只碰 #app 的 opacity/transform，不动布局和其它样式。
        const string script = @"(function () {
  var el = document.getElementById('app');
  if (!el) return;
  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (reduce) return;
  el.style.transition = 'none';
  el.style.opacity = '0';
  el.style.transform = 'scale(0.984)';
  el.style.transformOrigin = '50% 42%';
  // 强制读一次布局把上面三条样式落地，再改回过渡——不能用 requestAnimationFrame：
  // 窗口被别的窗口挡住时 WebView2 会把 rAF 停掉，入场动画永远不开始，
  // #app 就一直是 opacity:0，肉眼看到的是「幕布退场后页面空白两秒」。
  void el.offsetWidth;
  el.style.transition = 'opacity .32s cubic-bezier(.22,.8,.28,1), transform .40s cubic-bezier(.22,.8,.28,1)';
  el.style.opacity = '1';
  el.style.transform = 'scale(1)';
  setTimeout(function () {
    el.style.transition = '';
    el.style.opacity = '';
    el.style.transform = '';
    el.style.transformOrigin = '';
  }, 700);
})();";
        try { await browser.CoreWebView2.ExecuteScriptAsync(script); }
        catch (Exception error) when (error is InvalidOperationException or System.Runtime.InteropServices.COMException) { }
    }

    public void RegisterActivation(EventWaitHandle handle)
    {
        // 后台线程等另一个实例的信号；唤起动作必须回到 UI 线程做。
        activation = handle;
        _ = Task.Run(() =>
        {
            while (true)
            {
                handle.WaitOne();
                if (lifetime.IsCancellationRequested) return;
                Dispatcher.BeginInvoke(BringToFront);
            }
        });
    }

    private void BringToFront()
    {
        if (WindowState == WindowState.Minimized) WindowState = WindowState.Normal;
        Show();
        Activate();
        // 前台锁：Windows 不允许后台进程硬抢焦点，Topmost 翻转一下是唯一稳妥的绕法。
        Topmost = true;
        Topmost = false;
        Focus();
    }

    private static ImageSource? LoadIcon(string path)
    {
        // BitmapImage 读 .ico 只解第一帧（16×16），直接当窗口/任务栏图标会糊成一团。
        // 这里用 IconBitmapDecoder 把全部尺寸解出来，挑最大的那张。
        if (!File.Exists(path)) return null;
        try
        {
            using var stream = File.OpenRead(path);
            var decoder = new IconBitmapDecoder(stream, BitmapCreateOptions.PreservePixelFormat,
                BitmapCacheOption.OnLoad);
            return decoder.Frames.OrderByDescending(f => f.PixelWidth * f.PixelHeight).First();
        }
        catch (Exception error) when (error is IOException or NotSupportedException or ArgumentException)
        {
            return null;
        }
    }

    private async Task<CoreWebView2Environment> CreateEnvironmentAsync(string root, bool installed)
    {
        // WebView2 对用户数据目录非常挑剔：目录不可写、被另一个版本占用或历史缓存损坏，
        // CreateAsync 只会抛一个 0x8000FFFF(E_UNEXPECTED)，完全看不出是路径问题。
        // 因此按优先级逐个候选目录试，并把每个候选的真实失败原因累积下来。
        var folder = installed ? "WebView2" : "WebView2-development";
        var candidates = new List<string>
        {
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "PhoneRemoteDesktop", folder)
        };
        var local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        if (!string.IsNullOrWhiteSpace(local)) candidates.Add(Path.Combine(local, "PhoneRemoteDesktop", folder + "-fallback"));
        var temp = Path.GetTempPath();
        if (!string.IsNullOrWhiteSpace(temp)) candidates.Add(Path.Combine(temp, "PhoneRemoteDesktop", folder));
        // 最后一道：装到用户目录时 exe 旁边一定可写；受限账号 / 重定向的 AppData
        // 下前三个全废时，这里还能让窗口开起来。
        candidates.Add(Path.Combine(root, ".webview2", folder));

        var failures = new List<string>();
        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var candidate in candidates)
        {
            if (!seen.Add(candidate)) continue;
            try
            {
                // 必须先自己验一次可写：CreateAsync 的报错既不指明目录也不说明原因。
                Directory.CreateDirectory(candidate);
                var probe = Path.Combine(candidate, ".write-probe");
                File.WriteAllText(probe, "ok");
                File.Delete(probe);
                var environment = await CoreWebView2Environment.CreateAsync(userDataFolder: candidate);
                userDataFolder = candidate;
                return environment;
            }
            catch (Exception error) { failures.Add($"{candidate} → {error.GetType().Name}: {error.Message}"); }
        }
        throw new InvalidOperationException(
            "WebView2 初始化失败：所有用户数据目录都不可用。" + Environment.NewLine + string.Join(Environment.NewLine, failures));
    }

    private static string Describe(Exception error)
    {
        var text = new System.Text.StringBuilder();
        for (var current = error; current is not null; current = current.InnerException)
        {
            text.Append(current.GetType().FullName).Append(": ").AppendLine(current.Message);
            if (current is System.Runtime.InteropServices.COMException com)
                text.AppendLine($"HRESULT=0x{com.HResult:X8}");
        }
        return text.ToString();
    }

    private static string WriteCrashLog(Exception error, bool dev, bool installed, string root)
    {
        // WebView2 的 HRESULT 文本（如 0x8000FFFF E_UNEXPECTED）本身不含定位信息，
        // 完整堆栈 + 环境快照才能判断是运行时缺失、用户数据目录被占用还是页面超时。
        var runtime = "unknown";
        try
        {
            var version = CoreWebView2Environment.GetAvailableBrowserVersionString();
            if (!string.IsNullOrWhiteSpace(version)) runtime = version;
        }
        catch (Exception probe) { runtime = $"不可用（{probe.Message}）"; }
        var report = string.Join(Environment.NewLine,
            $"[{DateTimeOffset.Now:O}] 启动失败",
            $"dev={dev} installed={installed}",
            $"root={root}",
            $"base={AppContext.BaseDirectory}",
            $"WebView2 运行时={runtime}",
            $"64 位进程={Environment.Is64BitProcess}",
            $"OS={Environment.OSVersion}",
            new string('-', 60),
            error.ToString(),
            "");
        var failures = new List<string>();
        var local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        foreach (var folder in new[]
                 {
                     Path.Combine(local, "PhoneRemoteDesktop"),
                     Path.GetTempPath(),
                     // 前两个都可能被策略挡掉（受限账号、安全软件），程序目录是最后的退路。
                     root
                 })
        {
            if (string.IsNullOrWhiteSpace(folder)) continue;
            try
            {
                Directory.CreateDirectory(folder);
                var log = Path.Combine(folder, "last-startup-error.log");
                File.WriteAllText(log, report);
                return $"诊断信息已写入：\n{log}";
            }
            catch (Exception write) { failures.Add($"{folder} → {write.GetType().Name}: {write.Message}"); }
        }
        return "诊断信息写入失败：\n" + string.Join("\n", failures);
    }

    private async Task<Uri?> ExistingSourceAsync(string root)
    {
        var versionFile = Path.Combine(root, "app_version.py");
        var expected = System.Text.RegularExpressions.Regex.Match(
            File.ReadAllText(versionFile), "(?m)^VERSION\\s*=\\s*\"([^\"]+)\"").Groups[1].Value;
        // 与源码版共用已有服务，避免两个进程同时调度同一台手机。
        foreach (var port in new[] { 8765, 18765 })
        {
            var url = new Uri($"http://127.0.0.1:{port}");
            try
            {
                using var response = await Http.GetAsync(new Uri(url, "/api/version"), lifetime.Token);
                if (!response.IsSuccessStatusCode) continue;
                using var body = JsonDocument.Parse(await response.Content.ReadAsStringAsync(lifetime.Token));
                var data = body.RootElement;
                if (data.ValueKind == JsonValueKind.Object &&
                    (data.TryGetProperty("runtime_version", out var version) || data.TryGetProperty("version", out version)) && version.GetString() == expected &&
                    data.TryGetProperty("frozen", out var frozen) && frozen.ValueKind == JsonValueKind.False &&
                    data.TryGetProperty("install_root", out var install) &&
                    install.ValueKind == JsonValueKind.String &&
                    string.Equals(install.GetString(), root, StringComparison.OrdinalIgnoreCase))
                    return url;
            }
            catch (HttpRequestException) { }
            catch (JsonException) { }
            catch (TaskCanceledException) when (!lifetime.IsCancellationRequested) { }
        }
        return null;
    }

    private async Task<Uri> StartBackendAsync(string root, bool installed, int? restartPort = null, bool restart = false)
    {
        ProcessStartInfo start;
        if (installed)
        {
            var service = Path.Combine(root, "backend", "手机遥控台.exe");
            if (!File.Exists(service)) throw new FileNotFoundException("找不到安装版后端。", service);
            var port = restartPort ?? 0;
            if (restartPort is null)
            {
                var probe = new TcpListener(IPAddress.Loopback, 18766);
                var available = true;
                try { probe.Start(); }
                catch (SocketException) { available = false; }
                finally { probe.Stop(); }
                port = available ? 18766 : 0;
            }
            start = Child(service, root, true, "--desktop-child", "--no-open", "--port", port.ToString());
            start.Environment["PHONE_REMOTE_DESKTOP_PID"] = Environment.ProcessId.ToString();
        }
        else
        {
            var python = Path.Combine(root, ".venv", "Scripts", "python.exe");
            if (!File.Exists(python)) throw new FileNotFoundException("找不到项目的 .venv Python 环境。", python);
            var arguments = new List<string> { "-u", Path.Combine(root, "main.py"), "--desktop-child", "--no-open" };
            // 看门狗重启时钉死原来的端口：页面、Vite 的 /api 代理、小窗记的都是旧地址，换端口要连它们一起动。
            if (restartPort is int previous) { arguments.Add("--port"); arguments.Add(previous.ToString()); }
            start = Child(python, root, true, arguments.ToArray());
        }
        start.Environment["PYTHONUTF8"] = "1";
        // 看门狗重启时旧进程刚退出，端口可能还在释放（Windows 上后端用 SO_EXCLUSIVEADDRUSE，
        // 旧套接字没走完 TIME_WAIT 就绑不上）。让后端按「更新重启」的同一套逻辑最多等 20 秒再绑，
        // 否则钉死原端口会直接 OSError，重启就白做了。
        if (restart) start.Environment["PHONE_REMOTE_RESTARTING"] = "1";
        if (!installed)
        {
            // 开发版启动器（手机遥控台-独立APP开发模式.cmd）为了隔离 NuGet 用户配置，把 APPDATA / LOCALAPPDATA
            // 指到了 .dsh-tmp\dotnet-home，子进程会原样继承。Python 的用户级 site-packages 和后端自己的可写
            // 状态目录（run_history、卡片库）都按 APPDATA 算：adbutils 等依赖只装在真实用户目录里，
            // 一旦被改写，后端就会在就绪前 ModuleNotFoundError 退出（"Python 后端在就绪前退出"）。
            // GetFolderPath 走的是 Windows 已知文件夹，不受环境变量改写影响，用它把子进程还原回真实路径。
            foreach (var (name, folder) in new (string, Environment.SpecialFolder)[]
                     {
                         ("APPDATA", Environment.SpecialFolder.ApplicationData),
                         ("LOCALAPPDATA", Environment.SpecialFolder.LocalApplicationData)
                     })
            {
                var real = Environment.GetFolderPath(folder);
                if (!string.IsNullOrWhiteSpace(real)) start.Environment[name] = real;
            }
        }
        backend = Process.Start(start) ?? throw new InvalidOperationException("无法启动 Python。");
        var stderr = backend.StandardError.ReadToEndAsync();
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(lifetime.Token);
        timeout.CancelAfter(TimeSpan.FromSeconds(20));
        while (await backend.StandardOutput.ReadLineAsync(timeout.Token) is { } line)
        {
            var prefix = line.StartsWith(ReadyPrefix, StringComparison.Ordinal) ? ReadyPrefix
                : line.StartsWith(ReusePrefix, StringComparison.Ordinal) ? ReusePrefix : null;
            if (prefix is not null &&
                Uri.TryCreate(line[prefix.Length..], UriKind.Absolute, out var url) &&
                url.Scheme == "http" && url.Host == "127.0.0.1")
            {
                if (prefix == ReusePrefix)
                {
                    await backend.WaitForExitAsync(timeout.Token);
                    backend.Dispose();
                    backend = null;
                }
                else
                {
                    _ = backend.StandardOutput.BaseStream.CopyToAsync(Stream.Null);
                }
                return url;
            }
        }
        throw new InvalidOperationException($"Python 后端在就绪前退出。\n{await stderr.WaitAsync(timeout.Token)}");
    }

    private async Task StartViteAsync(string root, Uri backend)
    {
        var webRoot = Path.Combine(root, "web-src");
        if (vite is not null)
        {
            if (!vite.HasExited) vite.Kill(entireProcessTree: true);
            vite.Dispose();
            vite = null;
        }
        var portCheck = new TcpListener(IPAddress.Loopback, Vite.Port);
        try { portCheck.Start(); }
        catch (SocketException error)
        {
            throw new InvalidOperationException("Vite 端口 5273 不可用，请先关闭已有的 Vite 服务。", error);
        }
        finally { portCheck.Stop(); }
        var start = Child("node.exe", webRoot, false,
            Path.Combine(webRoot, "node_modules", "vite", "bin", "vite.js"),
            "--host", "127.0.0.1", "--strictPort");
        start.Environment["PHONE_REMOTE_DEV_API"] = backend.GetLeftPart(UriPartial.Authority);
        vite = Process.Start(start) ?? throw new InvalidOperationException("无法启动 Vite。");
        await WaitForPageAsync(Vite, vite);
    }

    /// <summary>
    /// 后端看门狗：宿主自己拉起来的后端意外退出时自动重启（限次），页面和小窗跟着重载。
    /// 更新流程里的「后端先退出」不算崩溃 —— 那时候 install.ps1 正等着两个进程都退，乱拉起会打断安装。
    /// </summary>
    private async Task WatchBackendAsync(string root, bool dev, bool installed)
    {
        // 看门狗是 fire-and-forget 起的，异常不能让它变成没人看的 unobserved task。
        try { await WatchBackendLoopAsync(root, dev, installed); }
        catch (OperationCanceledException) { }
        catch (Exception error) { LogWatchdog("看门狗自身异常：" + Describe(error)); }
    }

    private async Task WatchBackendLoopAsync(string root, bool dev, bool installed)
    {
        LogWatchdog($"看门狗已启动（后端 pid {backend?.Id}, 端口 {backendUrl?.Port}）。");
        while (!lifetime.IsCancellationRequested)
        {
            var child = backend;
            if (child is null) return;
            try { await child.WaitForExitAsync(lifetime.Token); }
            catch (OperationCanceledException) { return; }
            if (lifetime.IsCancellationRequested || readyToClose) return;
            if (!ReferenceEquals(backend, child)) return;
            var code = SafeExitCode(child);
            if (IsUpdateRestart(root))
            {
                LogWatchdog($"后端退出（退出码 {code}），判定为更新重启，不自动拉起。");
                return;
            }
            var now = DateTime.UtcNow;
            backendRestarts.RemoveAll(t => now - t > BackendRestartWindow);
            if (backendRestarts.Count >= MaxBackendRestarts)
            {
                LogWatchdog($"后端在 {BackendRestartWindow.TotalSeconds:0} 秒内已自动重启 {MaxBackendRestarts} 次，停止看门狗（最后退出码 {code}）。");
                await Dispatcher.InvokeAsync(() => MessageBox.Show(this,
                    $"后端连续异常退出，已停止自动重启。\n\n最后一次退出码：{code}\n诊断日志：{WatchdogLogPath()}", Title));
                return;
            }
            backendRestarts.Add(now);
            LogWatchdog($"后端意外退出（退出码 {code}），第 {backendRestarts.Count} 次自动重启。");
            var previous = backendUrl;
            try
            {
                backend = null;
                child.Dispose();
                var restarted = await RestartBackendAsync(root, installed, previous);
                backendUrl = restarted;
                if (backend is null)
                {
                    LogWatchdog($"重启时发现已有同版本后端在跑，复用 {restarted}，看门狗交还。");
                }
                await ReloadAfterRestartAsync(root, dev, previous, restarted);
            }
            catch (Exception error) when (!lifetime.IsCancellationRequested)
            {
                LogWatchdog("自动重启失败：" + Describe(error));
                await Dispatcher.InvokeAsync(() => MessageBox.Show(this,
                    $"后端意外退出，自动重启失败。\n\n{Describe(error)}", Title));
                return;
            }
        }
    }

    /// <summary>
    /// 先按原来的端口把后端拉起来（页面、Vite 的 /api 代理、小窗记的都是旧地址）；
    /// 原端口实在起不来（被别的进程占了）就退回让后端自己挑端口，地址变化交给 ReloadAfterRestartAsync 处理。
    /// </summary>
    private async Task<Uri> RestartBackendAsync(string root, bool installed, Uri? previous)
    {
        if (previous is null) return await StartBackendAsync(root, installed, null, restart: true);
        try
        {
            return await StartBackendAsync(root, installed, previous.Port, restart: true);
        }
        catch (Exception error) when (!lifetime.IsCancellationRequested)
        {
            LogWatchdog($"按原端口 {previous.Port} 重启失败（{Describe(error)}），改为让后端自己挑端口。");
            if (backend is not null)
            {
                // 上一次尝试可能留下一个还在等端口的半成品，别让两个后端同时跑。
                try { if (!backend.HasExited) backend.Kill(entireProcessTree: true); }
                catch (Exception killError) when (killError is InvalidOperationException or NotSupportedException) { }
                backend.Dispose();
                backend = null;
            }
            return await StartBackendAsync(root, installed, null, restart: true);
        }
    }

    private async Task ReloadAfterRestartAsync(string root, bool dev, Uri? previous, Uri current)
    {
        if (dev && (previous is null || previous.Port != current.Port))
        {
            LogWatchdog($"后端端口从 {previous?.Port.ToString() ?? "?"} 变成 {current.Port}，重启 Vite 让 /api 代理跟上。");
            await StartViteAsync(root, current);
        }
        if (!dev)
        {
            // 页面直连后端：重载之前先确认新进程真的在应答，否则会闪一屏「服务无响应」。
            await WaitForPageAsync(current, backend);
        }
        // 后端进程内的事件 id 从 1 重新数，页面手里的游标会漏事件；直接重载最省事也最稳。
        await Dispatcher.InvokeAsync(() =>
        {
            try { if (browser.CoreWebView2 is not null) browser.Reload(); }
            catch (Exception error) { LogWatchdog("主窗口重载失败：" + Describe(error)); }
            try { if (mini is { IsClosed: false }) mini.Reload(); }
            catch (Exception error) { LogWatchdog("小窗重载失败：" + Describe(error)); }
        });
    }

    private static int SafeExitCode(Process process)
    {
        try { return process.ExitCode; }
        catch (InvalidOperationException) { return -1; }
    }

    /// <summary>
    /// 判断这次退出是不是更新流程造成的：宿主刚读到更新状态、或安装脚本/更新计划还在。
    /// </summary>
    private bool IsUpdateRestart(string root)
    {
        // 只有 applying / restarting 会让后端自己退出（install.ps1 / applier 在等进程退）。
        // downloading / downloaded / ready_to_restart 只是停在原地等用户点，下载完没装的时候后端崩了
        // 仍然要拉起来，不能因为「状态不是 idle」就当更新处理。
        if (lastUpdateState is "applying" or "restarting" &&
            DateTime.UtcNow - lastUpdateStateAt < TimeSpan.FromMinutes(2))
            return true;
        try
        {
            var state = Environment.GetEnvironmentVariable("PHONE_REMOTE_STATE");
            if (string.IsNullOrWhiteSpace(state))
                state = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "phone-remote");
            // install.json 写完就不会被 Python 删掉，所以必须看修改时间，久了的不算更新。
            var plan = Path.Combine(state, "github-update", "install.json");
            if (File.Exists(plan) && DateTime.UtcNow - File.GetLastWriteTimeUtc(plan) < TimeSpan.FromMinutes(15))
                return true;
            return File.Exists(Path.Combine(root, ".update-plan.json")) ||
                   File.Exists(Path.Combine(root, ".update-done.json"));
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or ArgumentException)
        {
            return false;
        }
    }

    private static string WatchdogLogPath()
    {
        try
        {
            var folder = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "PhoneRemoteDesktop");
            Directory.CreateDirectory(folder);
            return Path.Combine(folder, "backend-watchdog.log");
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or ArgumentException)
        {
            return Path.Combine(Path.GetTempPath(), "backend-watchdog.log");
        }
    }

    private static void LogWatchdog(string message)
    {
        try
        {
            var path = WatchdogLogPath();
            var info = new FileInfo(path);
            if (info.Exists && info.Length > 512 * 1024) info.Delete();
            File.AppendAllText(path,
                $"{DateTime.Now:yyyy-MM-dd HH:mm:ss} [pid {Environment.ProcessId}] {message}{Environment.NewLine}");
        }
        catch (Exception error)
        {
            // 看门狗日志是排障的唯一线索：任何写失败都不能静默，退到临时目录硬写一条。
            try
            {
                var fallback = Path.Combine(Path.GetTempPath(), "backend-watchdog-error.txt");
                File.AppendAllText(fallback,
                    $"{DateTime.Now:yyyy-MM-dd HH:mm:ss} [pid {Environment.ProcessId}] 写看门狗日志失败：{Describe(error)}{Environment.NewLine}");
            }
            catch { }
        }
    }

    private async Task WaitForPageAsync(Uri page, Process? child)
    {
        for (var attempt = 0; attempt < 40; attempt++)
        {
            lifetime.Token.ThrowIfCancellationRequested();
            if (child is not null && child.HasExited)
                throw new InvalidOperationException($"服务提前退出（退出码 {child.ExitCode}）。请确认前端依赖已安装且端口 5273 空闲。");
            try
            {
                using var response = await Http.GetAsync(page, lifetime.Token);
                if (response.IsSuccessStatusCode && (child is null || !child.HasExited)) return;
            }
            catch (HttpRequestException) { }
            catch (TaskCanceledException) when (!lifetime.IsCancellationRequested) { }
            await Task.Delay(250, lifetime.Token);
        }
        throw new TimeoutException($"等待 {page} 启动超时。");
    }

    private static async Task<bool> HasRunningScenarios(Uri url)
    {
        try
        {
            using var reply = await Http.GetAsync(new Uri(url, "/api/health"));
            using var data = JsonDocument.Parse(await reply.Content.ReadAsStringAsync());
            return data.RootElement.TryGetProperty("running", out var running) && running.GetArrayLength() > 0;
        }
        catch (Exception error) when (error is HttpRequestException or JsonException or TaskCanceledException)
        {
            return false;
        }
    }

    private async Task<string?> UpdateStateAsync()
    {
        if (backendUrl is null) return null;
        try
        {
            using var reply = await Http.GetAsync(new Uri(backendUrl, "/api/update/status"), lifetime.Token);
            if (!reply.IsSuccessStatusCode) return null;
            using var data = JsonDocument.Parse(await reply.Content.ReadAsStringAsync(lifetime.Token));
            var value = data.RootElement.TryGetProperty("state", out var state) ? state.GetString() : null;
            if (value is not null)
            {
                lastUpdateState = value;
                lastUpdateStateAt = DateTime.UtcNow;
            }
            return value;
        }
        catch (Exception error) when (error is HttpRequestException or JsonException or TaskCanceledException)
        {
            return null;
        }
    }

    private void StopOwnedProcesses()
    {
        if (vite is not null)
        {
            if (!vite.HasExited) vite.Kill(entireProcessTree: true);
            vite.Dispose();
            vite = null;
        }
        if (backend is not null)
        {
            backend.StandardInput.Close();
            backend.Dispose();
            backend = null;
        }
    }

    private static ProcessStartInfo Child(string file, string root, bool capture, params string[] arguments)
    {
        var start = new ProcessStartInfo(file)
        {
            WorkingDirectory = root,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardInput = capture,
            RedirectStandardOutput = capture,
            RedirectStandardError = capture
        };
        foreach (var argument in arguments) start.ArgumentList.Add(argument);
        return start;
    }
}