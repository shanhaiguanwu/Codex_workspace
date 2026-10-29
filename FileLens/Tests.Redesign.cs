using System;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using FileLens;

class RedesignTests {
    [StructLayout(LayoutKind.Sequential)] struct Rect { public int Left, Top, Right, Bottom; }
    [StructLayout(LayoutKind.Sequential)] struct Range { public int Min, Max; }
    [StructLayout(LayoutKind.Sequential)] struct Format { public IntPtr Hdc, Target; public Rect Area, Page; public Range Text; }
    [DllImport("user32.dll", CharSet = CharSet.Auto)] static extern IntPtr SendMessage(IntPtr window, int message, IntPtr wParam, IntPtr lParam);
    static readonly BindingFlags Flags = BindingFlags.Instance | BindingFlags.NonPublic;
    static object Get(MainWindow window, string name) { return typeof(MainWindow).GetField(name, Flags).GetValue(window); }
    static void Check(bool ok, string message) { if (!ok) throw new Exception(message); }
    static void Capture(MainWindow window, RichTextBox preview, string name) {
        using (var image = new Bitmap(window.Width, window.Height)) {
            window.DrawToBitmap(image, new Rectangle(Point.Empty, window.Size));
            // RichTextBox does not paint its contents through DrawToBitmap.
            foreach (var text in new RichTextBox[] { preview, (RichTextBox)Get(window, "details") }) {
                if (!text.Visible) continue;
                using (var content = new Bitmap(text.Width, text.Height)) {
                    using (var graphics = Graphics.FromImage(content)) {
                        graphics.Clear(Color.White);
                        int width = (int)(text.Width * 1440 / graphics.DpiX), height = (int)(text.Height * 1440 / graphics.DpiY);
                        IntPtr hdc = graphics.GetHdc(), memory = Marshal.AllocHGlobal(Marshal.SizeOf(typeof(Format)));
                        try {
                            var format = new Format { Hdc = hdc, Target = hdc, Area = new Rect { Right = width, Bottom = height }, Page = new Rect { Right = width, Bottom = height }, Text = new Range { Min = 0, Max = -1 } };
                            Marshal.StructureToPtr(format, memory, false);
                            SendMessage(text.Handle, 0x0439, new IntPtr(1), memory);
                            SendMessage(text.Handle, 0x0439, IntPtr.Zero, IntPtr.Zero);
                        } finally { Marshal.FreeHGlobal(memory); graphics.ReleaseHdc(hdc); }
                    }
                    Point screen = text.PointToScreen(Point.Empty);
                    using (var graphics = Graphics.FromImage(image)) graphics.DrawImageUnscaled(content, screen.X - window.Left, screen.Y - window.Top);
                }
            }
            image.Save(".impeccable/review/" + name + ".png");
        }
    }
    [STAThread] static void Main() {
        Application.EnableVisualStyles();
        Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);
        Directory.CreateDirectory(".impeccable/review");
        using (var window = new MainWindow(null)) {
            window.StartPosition = FormStartPosition.Manual;
            window.Location = new Point(-3000, -3000);
            window.Show(); Application.DoEvents();
            var preview = (RichTextBox)Get(window, "preview");
            var inspector = (Panel)Get(window, "inspector");
            var info = (Button)window.Controls.Find("infoToggle", true)[0];
            var find = (Button)window.Controls.Find("findButton", true)[0];
            Check(!inspector.Visible, "Information starts collapsed");
            Check(preview.Width >= 880 && preview.Height >= 570, "Reading area grows at the default window size");
            Capture(window, preview, "empty");
            typeof(MainWindow).GetMethod("LoadFile", Flags).Invoke(window, new object[] { Path.GetFullPath("项目设计文档.md") });
            Check(preview.TextLength > 0 && preview.Visible, "Existing local text preview still works");
            Capture(window, preview, "desktop");
            int fullWidth = preview.Width;
            info.PerformClick(); Application.DoEvents();
            Check(inspector.Visible && preview.Width < fullWidth && info.Text == "收起信息", "Information opens on request");
            Check(((Button)Get(window, "copyDiagnostics")).Visible, "Diagnostics remains accessible inside information");
            Capture(window, preview, "information");
            info.PerformClick(); Application.DoEvents();
            Check(!inspector.Visible && preview.Width == fullWidth, "Closing information restores the full reading width");
            window.Size = new Size(760, 560); Application.DoEvents();
            Check(!inspector.Visible && preview.Width > 480, "Compact layout keeps the information collapsed");
            find.PerformClick(); Application.DoEvents();
            Check(((Panel)Get(window, "findBar")).Visible && ((TextBox)Get(window, "findInput")).Focused, "Visible find action opens and focuses search");
            ((TextBox)Get(window, "findInput")).Text = "文件";
            foreach (Control child in find.Parent.Controls) Check(child.Right <= find.Parent.ClientSize.Width, "Reading toolbar wraps without clipping");
            Capture(window, preview, "compact-find");
            info.PerformClick(); Application.DoEvents();
            Check(inspector.Visible && inspector.AutoScroll && preview.Width > 230, "Information remains accessible at minimum size");
            Capture(window, preview, "compact-information");
            info.PerformClick();
            window.Size = new Size(1180, 800); Application.DoEvents();
            Check(!inspector.Visible, "Resizing never reopens the information panel");
            var copy = typeof(MainWindow).GetMethod("ContentToCopy", Flags);
            preview.Select(0, Math.Min(6, preview.TextLength));
            Check((string)copy.Invoke(window, null) == preview.SelectedText, "Copy selection is preserved");
            typeof(MainWindow).GetMethod("LoadFile", Flags).Invoke(window, new object[] { Path.GetFullPath("Assets/test-fixtures/ocr/扫描文件.pdf") });
            var timer = System.Diagnostics.Stopwatch.StartNew();
            while ((bool)Get(window, "loadingPage") && timer.ElapsedMilliseconds < 45000) { Application.DoEvents(); System.Threading.Thread.Sleep(20); }
            Check(!(bool)Get(window, "loadingPage") && ((PictureBox)Get(window, "picture")).Image != null, "Original PDF still renders");
            Check(((Panel)Get(window, "pageViewport")).BackColor == Color.White, "Continuous-page surface uses pure white");
            Capture(window, preview, "original-pdf");
            window.Size = new Size(760, 560); Application.DoEvents();
            Capture(window, preview, "compact-pdf");
            window.Close();
        }
        Console.WriteLine("PASS: enlarged reading area, information toggles, compact layout, visible find and copy selection.");
    }
}
