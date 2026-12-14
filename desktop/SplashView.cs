using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace PhoneRemote.Desktop;

/// <summary>
/// 启动幕布：Codi 二次元角色逐帧动画、星光与分阶段进度条。
/// 图集来源与许可见 assets/README.md。
/// </summary>
internal sealed class SplashView : FrameworkElement
{
    private const string Title = "手机遥控台";
    private const string Tagline = "场景工坊";

    private static readonly Typeface Regular = new(new FontFamily("Microsoft YaHei UI, Segoe UI"),
        FontStyles.Normal, FontWeights.Normal, FontStretches.Normal);
    private static readonly Typeface Strong = new(new FontFamily("Microsoft YaHei UI, Segoe UI"),
        FontStyles.Normal, FontWeights.SemiBold, FontStretches.Normal);

    private static readonly Brush Backdrop = Frozen(new LinearGradientBrush
    {
        StartPoint = new Point(0.1, 0),
        EndPoint = new Point(0.85, 1),
        GradientStops =
        {
            new GradientStop(Color.FromRgb(0x17, 0x0D, 0x22), 0),
            new GradientStop(Color.FromRgb(0x0E, 0x08, 0x14), 0.52),
            new GradientStop(Color.FromRgb(0x1A, 0x0E, 0x24), 1)
        }
    });

    private static readonly Brush FlatBackdrop = Frozen(new SolidColorBrush(Color.FromRgb(0x0E, 0x08, 0x14)));

    private static readonly Brush Glow = Frozen(new RadialGradientBrush
    {
        GradientStops =
        {
            new GradientStop(Color.FromArgb(0x3A, 0xFF, 0xB3, 0xD9), 0),
            new GradientStop(Color.FromArgb(0x18, 0xC9, 0xA7, 0xFF), 0.55),
            new GradientStop(Color.FromArgb(0x00, 0xC9, 0xA7, 0xFF), 1)
        }
    });

    private static readonly Brush Shadow = Frozen(new RadialGradientBrush
    {
        GradientStops =
        {
            new GradientStop(Color.FromArgb(0x55, 0x00, 0x00, 0x00), 0),
            new GradientStop(Color.FromArgb(0x00, 0x00, 0x00, 0x00), 1)
        }
    });

    // ── 角色配色：粉紫系，压在深紫幕布上很跳 ─────────────────────────
    private static readonly Brush HairBack = Frozen(new LinearGradientBrush(
        Color.FromRgb(0xE7, 0xB4, 0xDE), Color.FromRgb(0xB4, 0x8C, 0xE8),
        new Point(0.15, 0), new Point(0.85, 1)));

    private static readonly Brush HairFront = Frozen(new LinearGradientBrush(
        Color.FromRgb(0xFF, 0xDB, 0xEF), Color.FromRgb(0xE6, 0xB8, 0xF2),
        new Point(0.2, 0), new Point(0.9, 1)));

    private static readonly Brush EarInner = Frozen(new SolidColorBrush(Color.FromArgb(0xF0, 0xFF, 0xB6, 0xD5)));

    private static readonly Brush SkinFill = Frozen(new LinearGradientBrush(
        Color.FromRgb(0xFF, 0xF3, 0xEC), Color.FromRgb(0xF9, 0xDD, 0xD6),
        new Point(0.4, 0), new Point(0.6, 1)));

    private static readonly Brush BlushBrush = Frozen(new RadialGradientBrush
    {
        GradientStops =
        {
            new GradientStop(Color.FromArgb(0x86, 0xFF, 0x8F, 0xBE), 0),
            new GradientStop(Color.FromArgb(0x00, 0xFF, 0x8F, 0xBE), 1)
        }
    });

    private static readonly Brush EyeWhite = Frozen(new SolidColorBrush(Color.FromRgb(0xFF, 0xFC, 0xFE)));
    private static readonly Brush IrisFill = Frozen(new LinearGradientBrush(
        Color.FromRgb(0x9B, 0x6B, 0xFF), Color.FromRgb(0x3C, 0x1D, 0x66),
        new Point(0.5, 0), new Point(0.5, 1)));
    private static readonly Brush PupilFill = Frozen(new SolidColorBrush(Color.FromRgb(0x2A, 0x12, 0x3E)));
    private static readonly Brush HighlightFill = Frozen(new SolidColorBrush(Color.FromRgb(0xFF, 0xFF, 0xFF)));
    private static readonly Brush LashBrush = Frozen(new SolidColorBrush(Color.FromRgb(0x3A, 0x1B, 0x50)));

    private static readonly Brush DressFill = Frozen(new LinearGradientBrush(
        Color.FromRgb(0xFF, 0xF2, 0xFF), Color.FromRgb(0xE2, 0xC2, 0xFF),
        new Point(0.3, 0), new Point(0.7, 1)));
    private static readonly Brush DressEdge = Frozen(new SolidColorBrush(Color.FromArgb(0xFF, 0xC4, 0x9C, 0xE8)));
    private static readonly Brush HeartBrush = Frozen(new SolidColorBrush(Color.FromArgb(0xE0, 0xFF, 0x9E, 0xC4)));
    private static readonly Brush SparkBrush = Frozen(new SolidColorBrush(Color.FromArgb(0xF0, 0xFF, 0xE7, 0xB0)));

    private static readonly Brush TitleBrush = Frozen(new LinearGradientBrush
    {
        StartPoint = new Point(0, 0),
        EndPoint = new Point(1, 0),
        GradientStops =
        {
            new GradientStop(Color.FromRgb(0xFF, 0xFF, 0xFF), 0),
            new GradientStop(Color.FromRgb(0xFF, 0xF4, 0xFA), 0.42),
            new GradientStop(Color.FromRgb(0xFF, 0xC8, 0xE4), 1)
        }
    });

    private static readonly Brush Subtle = Frozen(new SolidColorBrush(Color.FromArgb(0xB2, 0xE9, 0xCF, 0xE0)));
    private static readonly Brush Dim = Frozen(new SolidColorBrush(Color.FromArgb(0x92, 0xD3, 0xB6, 0xC9)));

    private static readonly Brush BallBrush = Frozen(new SolidColorBrush(Color.FromRgb(0xFF, 0xD6, 0xEA)));
    private static readonly Brush BallGlow = Frozen(new RadialGradientBrush
    {
        GradientStops =
        {
            new GradientStop(Color.FromArgb(0x70, 0xFF, 0xB3, 0xD9), 0),
            new GradientStop(Color.FromArgb(0x00, 0xFF, 0xB3, 0xD9), 1)
        }
    });

    private static readonly Brush Track = Frozen(new SolidColorBrush(Color.FromArgb(0x1F, 0xFF, 0xFF, 0xFF)));
    private static readonly Brush Bar = Frozen(new LinearGradientBrush
    {
        StartPoint = new Point(0, 0.5),
        EndPoint = new Point(1, 0.5),
        GradientStops =
        {
            new GradientStop(Color.FromRgb(0xFF, 0xD6, 0xEA), 0),
            new GradientStop(Color.FromRgb(0xFF, 0xB3, 0xD9), 0.52),
            new GradientStop(Color.FromRgb(0xC9, 0xA7, 0xFF), 1)
        }
    });

    private static readonly Brush Shine = Frozen(new LinearGradientBrush
    {
        StartPoint = new Point(0, 0),
        EndPoint = new Point(1, 0),
        GradientStops =
        {
            new GradientStop(Color.FromArgb(0x00, 0xFF, 0xFF, 0xFF), 0),
            new GradientStop(Color.FromArgb(0x55, 0xFF, 0xFF, 0xFF), 0.5),
            new GradientStop(Color.FromArgb(0x00, 0xFF, 0xFF, 0xFF), 1)
        }
    });

    private static readonly Brush MoteSoft = Frozen(new SolidColorBrush(Color.FromRgb(0xFF, 0xD6, 0xEA)));
    private static readonly Brush MoteCool = Frozen(new SolidColorBrush(Color.FromRgb(0xC9, 0xA7, 0xFF)));

    private static readonly Pen FacePen = Frozen(new Pen(new SolidColorBrush(Color.FromArgb(0xFF, 0xE7, 0xB6, 0xD0)), 1.4));
    private static readonly Pen DressPen = Frozen(new Pen(DressEdge, 1.6)
    {
        StartLineCap = PenLineCap.Round,
        EndLineCap = PenLineCap.Round
    });
    private static readonly Pen LashPen = Frozen(new Pen(LashBrush, 2.3)
    {
        StartLineCap = PenLineCap.Round,
        EndLineCap = PenLineCap.Round
    });
    private static readonly Pen MouthPen = Frozen(new Pen(LashBrush, 2.0)
    {
        StartLineCap = PenLineCap.Round,
        EndLineCap = PenLineCap.Round
    });
    private static readonly Pen TailPen = Frozen(new Pen(HairBack, 9.0)
    {
        StartLineCap = PenLineCap.Round,
        EndLineCap = PenLineCap.Round
    });

    private readonly Stopwatch clock = Stopwatch.StartNew();
    private readonly List<Mote> motes = new();
    private readonly BitmapSource[][]? mascotFrames;
    // 开屏小人每次启动随机挑一个动作，整段只放它 —— 以前是「先挥手 1.15 秒再换成等待」，
    // 中途换动作看着很跳。
    private readonly int mascotRow;
    private readonly double mascotFps;
    private double progress;
    private double target = 0.03;
    private double exitStart = -1;
    private double lastFrame;
    private string message = "正在准备运行环境";
    private bool hooked;

    public SplashView()
    {
        IsHitTestVisible = false;
        ClipToBounds = true;
        mascotFrames = LoadMascotFrames();
        var pose = new Random();
        mascotRow = pose.Next(0, 3);
        mascotFps = 4.5 + pose.NextDouble() * 1.5;
        var random = new Random(20261210);
        for (var i = 0; i < 18; i++)
            motes.Add(new Mote
            {
                X = 0.05 + random.NextDouble() * 0.90,
                Y = 0.06 + random.NextDouble() * 0.88,
                Phase = random.NextDouble() * Math.PI * 2,
                Speed = 0.20 + random.NextDouble() * 0.46,
                Radius = 2.0 + random.NextDouble() * 4.6,
                Star = random.NextDouble() < 0.42,
                Cool = random.NextDouble() < 0.4
            });
        for (var i = 0; i < 30; i++)
            motes.Add(new Mote
            {
                X = random.NextDouble(),
                Y = random.NextDouble(),
                Phase = random.NextDouble() * Math.PI * 2,
                Speed = 0.5 + random.NextDouble() * 1.8,
                Radius = 0.7 + random.NextDouble() * 1.2,
                Star = false,
                Cool = random.NextDouble() < 0.5
            });
    }

    private double Now => clock.Elapsed.TotalSeconds;

    /// <summary>更新进度与文案，可从任意线程调用。</summary>
    public void Report(double value, string text)
    {
        if (!Dispatcher.CheckAccess())
        {
            Dispatcher.BeginInvoke(new Action(() => Report(value, text)));
            return;
        }
        target = Math.Max(target, Math.Clamp(value, 0, 1));
        message = text;
    }

    /// <summary>开始退场：小精灵开心一下，整幕放大淡出。</summary>
    public void BeginExit()
    {
        if (exitStart < 0) exitStart = Now;
    }

    protected override void OnRender(DrawingContext dc)
    {
        var w = ActualWidth;
        var h = ActualHeight;
        if (w < 2 || h < 2) return;

        var t = Now;
        var dpi = VisualTreeHelper.GetDpi(this).PixelsPerDip;
        var s = Math.Clamp(Math.Min(w / 1360.0, h / 900.0), 0.46, 1.0);
        var exitK = exitStart < 0 ? 0 : Math.Clamp((t - exitStart) / 0.42, 0, 1);
        var exitEase = exitK * exitK * (3 - 2 * exitK);

        dc.DrawRectangle(Backdrop, null, new Rect(0, 0, w, h));
        DrawMotes(dc, w, h, t);

        var cx = w / 2;
        var top = h / 2 - 200 * s;

        dc.PushTransform(new ScaleTransform(1 + 0.05 * exitEase, 1 + 0.05 * exitEase, cx, h / 2));
        dc.PushOpacity(1 - 0.9 * exitEase);

        var mascot = new Point(cx, top + 120 * s);
        var head = new Point(mascot.X, mascot.Y - 30 * s);
        var glowRadius = (168 + 12 * Math.Sin(t * 1.25)) * s;
        dc.DrawEllipse(Glow, null, head, glowRadius, glowRadius * 0.94);

        var pop = EaseOutBack(Math.Clamp((t - 0.03) / 0.70, 0, 1));
        DrawMascot(dc, mascot, s, t, pop, exitK);

        DrawTitle(dc, cx, top + 250 * s, 36 * s, dpi, t);
        DrawCentered(dc, Tagline, cx, top + 300 * s, 14.5 * s, Subtle, dpi, Fade(t, 0.44, 0.5));
        DrawBar(dc, cx, top + 336 * s, s, t, Fade(t, 0.56, 0.5));
        DrawCentered(dc, Marquee(t), cx, top + 360 * s, 13 * s, Dim, dpi, Fade(t, 0.62, 0.5));

        if (exitK > 0)
        {
            // 退场时从精灵身上荡开一圈光波，作入场的起手式。
            var radius = (96 + 470 * EaseOutCubic(exitK)) * s;
            var pen = new Pen(new SolidColorBrush(Color.FromArgb((byte)(140 * (1 - exitK)), 0xFF, 0xD6, 0xEA)),
                Math.Max(0.5, 3.4 * (1 - exitK)));
            dc.DrawEllipse(null, pen, head, radius, radius * 0.96);
        }

        dc.Pop();
        dc.Pop();

        // 最后一层压到 App 的底色，交接时看不出接缝。
        if (exitEase > 0.001)
        {
            dc.PushOpacity(exitEase * 0.92);
            dc.DrawRectangle(FlatBackdrop, null, new Rect(0, 0, w, h));
            dc.Pop();
        }
    }

    private void DrawMascot(DrawingContext dc, Point center, double s, double t, double pop, double exitK)
    {
        var bob = Math.Sin(t * 2.0) * 6;
        var breathe = 1 + Math.Sin(t * 2.0 + 1.2) * 0.014;

        // 影子留在原地，身体浮起来时缩小一圈。
        var shadowScale = (1 - 0.16 * (0.5 + 0.5 * Math.Sin(t * 2.0))) * Math.Max(0.001, pop);
        dc.PushTransform(new TranslateTransform(center.X, center.Y + 118 * s));
        dc.PushTransform(new ScaleTransform(shadowScale * s, shadowScale * s * 0.6));
        dc.DrawEllipse(Shadow, null, new Point(0, 0), 62, 13);
        dc.Pop();
        dc.Pop();

        var scale = Math.Max(0.001, s * pop * breathe * (1 + 0.06 * exitK));
        dc.PushTransform(new TranslateTransform(center.X, center.Y + (bob - 12 * exitK) * s));
        dc.PushTransform(new ScaleTransform(scale, scale));
        dc.PushTransform(new RotateTransform(-4 * (1 - pop), 0, 70));

        DrawOrbit(dc, t);
        if (mascotFrames is not null)
        {
            // 退场不换动作，只把当前动作加速播到最后一帧收尾。
            var frames = mascotFrames[mascotRow];
            var frame = exitK > 0
                ? Math.Min(frames.Length - 1, (int)(exitK * frames.Length * 1.6))
                : (int)(t * mascotFps) % frames.Length;
            dc.DrawImage(frames[frame], new Rect(-100, -130, 200, 217));
            dc.Pop();
            dc.Pop();
            dc.Pop();
            return;
        }
        DrawTail(dc, t);
        DrawHairBack(dc, t);
        DrawBody(dc, t, exitK);
        DrawHead(dc, t, exitK);

        dc.Pop();
        dc.Pop();
        dc.Pop();
    }

    private static BitmapSource[][]? LoadMascotFrames()
    {
        try
        {
            var path = Path.Combine(AppContext.BaseDirectory, "miyu-loader.png");
            if (!File.Exists(path)) return null;
            var sheet = new BitmapImage();
            sheet.BeginInit();
            sheet.CacheOption = BitmapCacheOption.OnLoad;
            sheet.UriSource = new Uri(path);
            sheet.EndInit();
            sheet.Freeze();
            if (sheet.PixelWidth != 1536 || sheet.PixelHeight != 624) return null;
            var counts = new[] { 6, 4, 5 }; // waiting, waving, jumping；原图后面的格子是透明占位
            var frames = new BitmapSource[counts.Length][];
            for (var r = 0; r < frames.Length; r++)
            {
                frames[r] = new BitmapSource[counts[r]];
                for (var c = 0; c < counts[r]; c++)
                {
                    var frame = new CroppedBitmap(sheet, new Int32Rect(c * 192, r * 208, 192, 208));
                    frame.Freeze();
                    frames[r][c] = frame;
                }
            }
            return frames;
        }
        catch (Exception error) when (error is IOException or NotSupportedException or InvalidOperationException)
        {
            return null;
        }
    }

    /// <summary>绕着脑袋飞的小心心与星星。</summary>
    private static void DrawOrbit(DrawingContext dc, double t)
    {
        for (var i = 0; i < 3; i++)
        {
            var phase = t * 0.42 + i * (Math.PI * 2 / 3);
            var angle = phase % (Math.PI * 2);
            var x = Math.Cos(angle) * 96;
            var y = -34 + Math.Sin(angle) * 32;
            var depth = 0.5 + 0.5 * Math.Sin(angle + 0.6);
            if (Math.Sin(angle) > 0.2) continue;
            dc.PushOpacity(0.35 + 0.5 * depth);
            dc.PushTransform(new TranslateTransform(x, y));
            dc.PushTransform(new ScaleTransform(0.62 + 0.5 * depth, 0.62 + 0.5 * depth));
            dc.PushTransform(new RotateTransform(Math.Sin(phase) * 12));
            dc.DrawGeometry(HeartBrush, null, HeartGeometry(new Point(0, 0), 9.2));
            dc.Pop();
            dc.Pop();
            dc.Pop();
            dc.Pop();
        }

        for (var i = 0; i < 4; i++)
        {
            var phase = -t * 0.55 + i * (Math.PI * 2 / 4);
            var angle = phase % (Math.PI * 2);
            if (Math.Sin(angle) > 0.1) continue;
            var x = Math.Cos(angle) * 88;
            var y = -40 + Math.Sin(angle) * 40;
            var tw = 0.45 + 0.55 * (0.5 + 0.5 * Math.Sin(t * 2.6 + i * 1.7));
            dc.PushOpacity(tw * 0.85);
            dc.DrawGeometry(SparkBrush, null, Star(new Point(x, y), 5.4 * (0.6 + 0.4 * tw)));
            dc.Pop();
        }
    }

    private static void DrawTail(DrawingContext dc, double t)
    {
        var sway = Math.Sin(t * 2.2) * 8;
        var geometry = new StreamGeometry();
        using (var ctx = geometry.Open())
        {
            ctx.BeginFigure(new Point(30, 62), false, false);
            ctx.BezierTo(new Point(66, 46), new Point(78, 12 + sway * 0.4), new Point(66, -6 + sway), true, false);
        }
        geometry.Freeze();
        dc.DrawGeometry(null, TailPen, geometry);
        dc.DrawEllipse(HairFront, null, new Point(66, -6 + sway), 7.5, 7.5);
    }

    private static void DrawHairBack(DrawingContext dc, double t)
    {
        dc.DrawEllipse(HairBack, null, new Point(0, -40), 63, 60);
        // 两侧发尾，跟着呼吸轻轻摆。
        var sway = Math.Sin(t * 1.5) * 1.8;
        dc.PushTransform(new RotateTransform(sway, -46, -30));
        dc.DrawEllipse(HairBack, null, new Point(-52, -26), 15, 34);
        dc.Pop();
        dc.PushTransform(new RotateTransform(-sway, 46, -30));
        dc.DrawEllipse(HairBack, null, new Point(52, -26), 15, 34);
        dc.Pop();
    }

    private static void DrawBody(DrawingContext dc, double t, double exitK)
    {
        // 小裙子
        var dress = new StreamGeometry();
        using (var ctx = dress.Open())
        {
            ctx.BeginFigure(new Point(-24, 8), true, true);
            ctx.QuadraticBezierTo(new Point(0, 2), new Point(24, 8), true, false);
            ctx.QuadraticBezierTo(new Point(40, 46), new Point(34, 62), true, false);
            ctx.QuadraticBezierTo(new Point(0, 72), new Point(-34, 62), true, false);
            ctx.QuadraticBezierTo(new Point(-40, 46), new Point(-24, 8), true, false);
        }
        dress.Freeze();
        dc.DrawGeometry(DressFill, DressPen, dress);

        // 领口的小蝴蝶结
        dc.DrawGeometry(HeartBrush, null, HeartGeometry(new Point(0, 16), 6.4));

        // 左手垂着，右手一直朝你挥
        var wave = Math.Sin(t * 3.4) * (0.5 + 0.5 * Math.Sin(t * 0.7));
        dc.PushTransform(new RotateTransform(14, -28, 18));
        dc.DrawRoundedRectangle(SkinFill, null, new Rect(-34, 18, 13, 26), 6.5, 6.5);
        dc.Pop();

        dc.PushTransform(new RotateTransform(-18 - wave * 26, 28, 18));
        dc.DrawRoundedRectangle(SkinFill, null, new Rect(21, 16, 13, 26), 6.5, 6.5);
        dc.Pop();

        // 两只小脚
        dc.DrawEllipse(SkinFill, null, new Point(-14, 70), 9, 6);
        dc.DrawEllipse(SkinFill, null, new Point(14, 70), 9, 6);

        if (exitK > 0.02)
        {
            // 开心地蹦一下，脚边散出小星星。
            var k = exitK;
            for (var i = 0; i < 3; i++)
            {
                var a = -0.35 + i * 0.35;
                var x = Math.Sin(a) * (26 + 34 * k);
                dc.PushOpacity(0.85 * (1 - k));
                dc.DrawGeometry(SparkBrush, null, Star(new Point(x, 74 - 10 * k), 4.4));
                dc.Pop();
            }
        }
    }

    private static void DrawHead(DrawingContext dc, double t, double exitK)
    {
        // 猫耳
        dc.PushTransform(new RotateTransform(-20, -34, -76));
        dc.DrawEllipse(HairFront, null, new Point(-34, -84), 16, 23);
        dc.DrawEllipse(EarInner, null, new Point(-34, -84), 8.5, 13);
        dc.Pop();

        dc.PushTransform(new RotateTransform(20, 34, -76));
        dc.DrawEllipse(HairFront, null, new Point(34, -84), 16, 23);
        dc.DrawEllipse(EarInner, null, new Point(34, -84), 8.5, 13);
        dc.Pop();

        // 脸
        dc.DrawEllipse(SkinFill, FacePen, new Point(0, -40), 45, 42);

        // 刘海：一撮撮盖在额头上，中间一撮会轻轻晃
        dc.DrawEllipse(HairFront, null, new Point(-32, -62), 17, 22);
        dc.DrawEllipse(HairFront, null, new Point(32, -62), 17, 22);
        dc.PushTransform(new RotateTransform(Math.Sin(t * 1.9) * 3.5, 4, -78));
        dc.DrawEllipse(HairFront, null, new Point(4, -70), 20, 24);
        dc.Pop();
        dc.DrawEllipse(HairFront, null, new Point(-14, -78), 18, 16);
        dc.DrawEllipse(HairFront, null, new Point(16, -78), 18, 16);

        // 呆毛
        var ahoge = new StreamGeometry();
        using (var ctx = ahoge.Open())
        {
            ctx.BeginFigure(new Point(2, -96), false, false);
            ctx.QuadraticBezierTo(new Point(12 + Math.Sin(t * 2.4) * 4, -116), new Point(20 + Math.Sin(t * 2.4) * 6, -110), true, false);
        }
        ahoge.Freeze();
        dc.DrawGeometry(null, new Pen(HairFront, 4.2) { StartLineCap = PenLineCap.Round, EndLineCap = PenLineCap.Round }, ahoge);

        DrawEyes(dc, t);
        DrawMouth(dc, t, exitK);
    }

    private static void DrawEyes(DrawingContext dc, double t)
    {
        // 每 3.2 秒眨一次眼
        var blinkPhase = (t % 3.2) / 3.2;
        var blink = Math.Clamp(1 - Math.Abs(blinkPhase - 0.955) / 0.045, 0, 1);
        // 眨眼之后眼睛还会亮一下
        var shine = 0.7 + 0.3 * (0.5 + 0.5 * Math.Sin(t * 1.6));

        foreach (var sign in new[] { -1.0, 1.0 })
        {
            var ex = sign * 18;
            var ey = -38;
            dc.DrawEllipse(BlushBrush, null, new Point(ex, ey + 22), 13, 8);

            if (blink > 0.55)
            {
                // 闭眼：一条带小翘角的弧线
                var g = new StreamGeometry();
                using (var ctx = g.Open())
                {
                    ctx.BeginFigure(new Point(ex - 9, ey + 1), false, false);
                    ctx.QuadraticBezierTo(new Point(ex, ey + 6), new Point(ex + 9, ey - 1), true, false);
                }
                g.Freeze();
                dc.DrawGeometry(null, LashPen, g);
                continue;
            }

            var ry = 13.5 * (1 - 0.9 * blink);
            dc.DrawEllipse(EyeWhite, null, new Point(ex, ey), 10.5, ry);
            dc.DrawEllipse(IrisFill, null, new Point(ex, ey + 0.5), 8.4, Math.Max(0.8, ry * 0.92));
            dc.DrawEllipse(PupilFill, null, new Point(ex, ey + 1), 4.4, Math.Max(0.6, ry * 0.52));
            // 高光：左上大亮点 + 右下小亮点，二次元眼睛的关键
            dc.PushOpacity(shine);
            dc.DrawEllipse(HighlightFill, null, new Point(ex - 3.2, ey - 4.6), Math.Min(3.9, 2.0 + ry * 0.16),
                Math.Min(4.6, 2.2 + ry * 0.18));
            dc.Pop();
            dc.DrawEllipse(HighlightFill, null, new Point(ex + 3.4, ey + 5.2), 1.7, 1.7);

            // 上眼睫毛
            var lash = new StreamGeometry();
            using (var ctx = lash.Open())
            {
                ctx.BeginFigure(new Point(ex - 10.5, ey - 6), false, false);
                ctx.QuadraticBezierTo(new Point(ex, ey - 15.5), new Point(ex + 10.5, ey - 7), true, false);
            }
            lash.Freeze();
            dc.DrawGeometry(null, LashPen, lash);
        }
    }

    private static void DrawMouth(DrawingContext dc, double t, double exitK)
    {
        if (exitK > 0.02)
        {
            // 退场时张嘴笑
            var open = new StreamGeometry();
            using (var ctx = open.Open())
            {
                var w = 5.5 + 3.0 * exitK;
                ctx.BeginFigure(new Point(-w, -14), true, true);
                ctx.QuadraticBezierTo(new Point(0, -14 + 9 * exitK + 2), new Point(w, -14), true, false);
                ctx.QuadraticBezierTo(new Point(0, -14 - 1), new Point(-w, -14), true, false);
            }
            open.Freeze();
            dc.DrawGeometry(HeartBrush, null, open);
            return;
        }

        // 猫嘴 ω
        var smile = Math.Sin(t * 2.0) * 0.8;
        var mouth = new StreamGeometry();
        using (var ctx = mouth.Open())
        {
            ctx.BeginFigure(new Point(-5.2, -15 + smile), false, false);
            ctx.QuadraticBezierTo(new Point(-2.6, -10.5 + smile), new Point(0, -15 + smile), true, false);
            ctx.QuadraticBezierTo(new Point(2.6, -10.5 + smile), new Point(5.2, -15 + smile), true, false);
        }
        mouth.Freeze();
        dc.DrawGeometry(null, MouthPen, mouth);
    }

    private static StreamGeometry HeartGeometry(Point c, double r)
    {
        var g = new StreamGeometry();
        using (var ctx = g.Open())
        {
            ctx.BeginFigure(new Point(c.X, c.Y + r * 0.82), true, true);
            ctx.BezierTo(new Point(c.X - r * 1.42, c.Y - r * 0.12),
                new Point(c.X - r * 0.60, c.Y - r * 1.08),
                new Point(c.X, c.Y - r * 0.32), true, false);
            ctx.BezierTo(new Point(c.X + r * 0.60, c.Y - r * 1.08),
                new Point(c.X + r * 1.42, c.Y - r * 0.12),
                new Point(c.X, c.Y + r * 0.82), true, false);
        }
        g.Freeze();
        return g;
    }

    private void DrawTitle(DrawingContext dc, double cx, double top, double size, double dpi, double t)
    {
        var tracking = size * 0.09;
        var widths = new double[Title.Length];
        var total = 0.0;
        for (var i = 0; i < Title.Length; i++)
        {
            widths[i] = Piece(Title[i], size, dpi).WidthIncludingTrailingWhitespace;
            total += widths[i] + tracking;
        }
        total -= tracking;

        var x = cx - total / 2;
        for (var i = 0; i < Title.Length; i++)
        {
            var k = Math.Clamp((t - 0.26 - i * 0.055) / 0.5, 0, 1);
            if (k > 0.001)
            {
                var eased = EaseOutCubic(k);
                dc.PushOpacity(eased);
                dc.DrawText(Piece(Title[i], size, dpi), new Point(x, top + (1 - eased) * 26));
                dc.Pop();
            }
            x += widths[i] + tracking;
        }
    }

    private void DrawBar(DrawingContext dc, double cx, double top, double s, double t, double alpha)
    {
        if (alpha <= 0.001) return;
        var width = 300 * s;
        var height = 8 * s;
        var rect = new Rect(cx - width / 2, top, width, height);
        var eased = Math.Clamp(progress, 0.02, 1.0);
        var filled = Math.Max(height, width * eased);
        var fill = new Rect(rect.X, top, filled, height);

        dc.PushOpacity(alpha);
        dc.DrawRoundedRectangle(Track, null, rect, height / 2, height / 2);
        dc.PushClip(new RectangleGeometry(fill, height / 2, height / 2));
        dc.DrawRoundedRectangle(Bar, null, fill, height / 2, height / 2);
        var phase = (t * 0.55) % 1.0;
        dc.DrawRectangle(Shine, null,
            new Rect(fill.X + (filled + 40 * s) * phase - 40 * s, top - 3 * s, 36 * s, height + 6 * s));
        dc.Pop();
        dc.DrawEllipse(BallGlow, null, new Point(fill.Right - height / 2, top + height / 2), height * 2.4, height * 2.4);
        dc.Pop();
    }

    private static void DrawCentered(DrawingContext dc, string text, double cx, double y, double size, Brush brush,
        double dpi, double alpha)
    {
        if (alpha <= 0.001 || string.IsNullOrEmpty(text)) return;
        var formatted = new FormattedText(text, CultureInfo.CurrentUICulture, FlowDirection.LeftToRight,
            Regular, size, brush, dpi);
        dc.PushOpacity(alpha);
        dc.DrawText(formatted, new Point(cx - formatted.WidthIncludingTrailingWhitespace / 2, y));
        dc.Pop();
    }

    private void DrawMotes(DrawingContext dc, double w, double h, double t)
    {
        foreach (var mote in motes)
        {
            var alpha = mote.Star
                ? 0.10 + 0.26 * (0.5 + 0.5 * Math.Sin(t * mote.Speed * 1.6 + mote.Phase))
                : 0.05 + 0.11 * (0.5 + 0.5 * Math.Sin(t * mote.Speed + mote.Phase));
            var x = mote.X * w;
            var y = mote.Y * h + Math.Sin(t * mote.Speed + mote.Phase) * 9;
            dc.PushOpacity(alpha);
            if (mote.Star)
                dc.DrawGeometry(mote.Cool ? MoteCool : MoteSoft, null, Star(new Point(x, y), mote.Radius));
            else
                dc.DrawEllipse(mote.Cool ? MoteCool : MoteSoft, null, new Point(x, y),
                    mote.Radius * 0.62, mote.Radius * 0.62);
            dc.Pop();
        }
    }

    private string Marquee(double t)
    {
        var core = message.TrimEnd('…', '.', ' ', '·');
        if (core.Length == 0) core = message;
        return core + new string('.', 1 + (int)(t * 2.6) % 3);
    }

    private static FormattedText Piece(char value, double size, double dpi) =>
        new(value.ToString(), CultureInfo.CurrentUICulture, FlowDirection.LeftToRight,
            Strong, size, TitleBrush, dpi);

    private static StreamGeometry Star(Point center, double radius)
    {
        var inner = radius * 0.34;
        var geometry = new StreamGeometry();
        using (var ctx = geometry.Open())
        {
            ctx.BeginFigure(new Point(center.X, center.Y - radius), true, true);
            ctx.LineTo(new Point(center.X + inner, center.Y - inner), true, false);
            ctx.LineTo(new Point(center.X + radius, center.Y), true, false);
            ctx.LineTo(new Point(center.X + inner, center.Y + inner), true, false);
            ctx.LineTo(new Point(center.X, center.Y + radius), true, false);
            ctx.LineTo(new Point(center.X - inner, center.Y + inner), true, false);
            ctx.LineTo(new Point(center.X - radius, center.Y), true, false);
            ctx.LineTo(new Point(center.X - inner, center.Y - inner), true, false);
        }
        geometry.Freeze();
        return geometry;
    }

    private static double EaseOutCubic(double x) => 1 - Math.Pow(1 - x, 3);

    private static double EaseOutBack(double x)
    {
        const double c1 = 1.70158;
        const double c3 = c1 + 1;
        return 1 + c3 * Math.Pow(x - 1, 3) + c1 * Math.Pow(x - 1, 2);
    }

    private static double Fade(double t, double start, double duration) =>
        EaseOutCubic(Math.Clamp((t - start) / duration, 0, 1));

    private static T Frozen<T>(T value) where T : Freezable
    {
        value.Freeze();
        return value;
    }

    protected override void OnInitialized(EventArgs e)
    {
        base.OnInitialized(e);
        Loaded += (_, _) => Hook();
        Unloaded += (_, _) => Unhook();
    }

    private void Hook()
    {
        if (hooked) return;
        hooked = true;
        lastFrame = Now;
        CompositionTarget.Rendering += OnFrame;
    }

    private void Unhook()
    {
        if (!hooked) return;
        hooked = false;
        CompositionTarget.Rendering -= OnFrame;
    }

    private void OnFrame(object? sender, EventArgs e)
    {
        var now = Now;
        if (now - lastFrame < 1.0 / 30) return;
        var dt = Math.Min(0.08, Math.Max(0.0, now - lastFrame));
        lastFrame = now;
        progress += (target - progress) * (1 - Math.Exp(-dt * 4.2));
        InvalidateVisual();
    }

    private sealed class Mote
    {
        public double X;
        public double Y;
        public double Phase;
        public double Speed;
        public double Radius;
        public bool Star;
        public bool Cool;
    }
}
