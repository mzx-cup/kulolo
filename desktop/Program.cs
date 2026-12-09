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
    private static readonly Uri Vite = new("http://127.0.0.1:5273");
    private static readonly HttpClient Http = new(new HttpClientHandler { UseProxy = false })
    {
        Timeout = TimeSpan.FromSeconds(2)
    };
    private readonly CancellationTokenSource lifetime = new();
    private readonly TextBlock status = new() { Text = "正在启动手机遥控台…", TextWrapping = TextWrapping.Wrap, Margin = new Thickness(24) };
    private readonly WebView2 browser = new() { Visibility = Visibility.Collapsed };
    private Process? backend;
    private Process? vite;
    private Uri? backendUrl;
    private string? userDataFolder;
    private bool checkingClose;
    private bool readyToClose;
    private EventWaitHandle? activation;
    private readonly DispatcherTimer updateTimer = new() { Interval = TimeSpan.FromSeconds(1) };

    public PreviewWindow(string root, bool dev, bool installed)
    {
        Title = installed ? "手机遥控台" : dev ? "手机遥控台 · 开发预览" : "手机遥控台 · 桌面预览";
        Icon = LoadIcon(Path.Combine(AppContext.BaseDirectory, "app.ico"));
        Width = 1440;
        Height = 900;
        MinWidth = 900;
        MinHeight = 620;
        WindowStartupLocation = WindowStartupLocation.CenterScreen;
        var layout = new Grid();
        layout.Children.Add(browser);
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
            StopOwnedProcesses();
        };
    }

    private async Task StartAsync(string root, bool dev, bool installed)
    {
        try
        {
            backendUrl = (installed ? null : await ExistingSourceAsync(root)) ?? await StartBackendAsync(root, installed);
            var page = backendUrl;
            if (dev)
            {
                var webRoot = Path.Combine(root, "web-src");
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
                start.Environment["PHONE_REMOTE_DEV_API"] = backendUrl.GetLeftPart(UriPartial.Authority);
                vite = Process.Start(start) ?? throw new InvalidOperationException("无法启动 Vite。");
                await WaitForPageAsync(Vite, vite);
                page = Vite;
            }
            else
            {
                await WaitForPageAsync(page, backend);
            }
            var environment = await CreateEnvironmentAsync(root, installed);
            lifetime.Token.ThrowIfCancellationRequested();
            await browser.EnsureCoreWebView2Async(environment);
            lifetime.Token.ThrowIfCancellationRequested();
            var origin = page.GetLeftPart(UriPartial.Authority);
            browser.CoreWebView2.Settings.AreDevToolsEnabled = dev;
            browser.CoreWebView2.NewWindowRequested += (_, e) => e.Handled = true;
            browser.CoreWebView2.NavigationStarting += (_, e) =>
            {
                if (!Uri.TryCreate(e.Uri, UriKind.Absolute, out var target) ||
                    target.GetLeftPart(UriPartial.Authority) != origin)
                    e.Cancel = true;
            };
            browser.CoreWebView2.NavigationCompleted += (_, result) =>
            {
                if (result.IsSuccess)
                {
                    browser.Visibility = Visibility.Visible;
                    status.Visibility = Visibility.Collapsed;
                }
                else
                {
                    status.Text = $"无法加载遥控台页面（{result.WebErrorStatus}）。";
                }
            };
            browser.Source = page;
            if (installed) updateTimer.Start();
        }
        catch (OperationCanceledException) when (lifetime.IsCancellationRequested) { }
        catch (Exception error)
        {
            status.Text = $"无法启动手机遥控台\n\n{Describe(error)}\n\n{WriteCrashLog(error, dev, installed, root)}";
            StopOwnedProcesses();
        }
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

    private async Task<Uri> StartBackendAsync(string root, bool installed)
    {
        ProcessStartInfo start;
        if (installed)
        {
            var service = Path.Combine(root, "backend", "手机遥控台.exe");
            if (!File.Exists(service)) throw new FileNotFoundException("找不到安装版后端。", service);
            var port = new TcpListener(IPAddress.Loopback, 18766);
            var available = true;
            try { port.Start(); }
            catch (SocketException) { available = false; }
            finally { port.Stop(); }
            start = Child(service, root, true, "--desktop-child", "--no-open", "--port", available ? "18766" : "0");
            start.Environment["PHONE_REMOTE_DESKTOP_PID"] = Environment.ProcessId.ToString();
        }
        else
        {
            var python = Path.Combine(root, ".venv", "Scripts", "python.exe");
            if (!File.Exists(python)) throw new FileNotFoundException("找不到项目的 .venv Python 环境。", python);
            start = Child(python, root, true, "-u", Path.Combine(root, "main.py"), "--desktop-child", "--no-open");
        }
        start.Environment["PYTHONUTF8"] = "1";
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
            return data.RootElement.TryGetProperty("state", out var state) ? state.GetString() : null;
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
