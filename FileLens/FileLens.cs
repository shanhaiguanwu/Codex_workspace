using System;
using System.IO;
using System.IO.Pipes;
using System.Linq;
using System.Text;
using System.Drawing;
using System.Drawing.Imaging;
using System.Windows.Forms;
using System.Diagnostics;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Collections.Generic;
using System.Web.Script.Serialization;
using CancellationToken = System.Threading.CancellationToken;
using CancellationTokenSource = System.Threading.CancellationTokenSource;

namespace FileLens {
    public class Detection {
        public string Name, Mime;
        public bool Text;
        public Detection(string name, string mime, bool text) { Name = name; Mime = mime; Text = text; }
    }
    public static class Detector {
        static bool Starts(byte[] b, params byte[] prefix) {
            if (b.Length < prefix.Length) return false;
            for (int i = 0; i < prefix.Length; i++) if (b[i] != prefix[i]) return false;
            return true;
        }
        public static Detection Identify(byte[] b, bool complete) {
            if (b.Length == 0) return new Detection("空文件", "application/x-empty", false);
            var signature = IdentifySignature(b);
            if (signature != null) return signature;
            if (complete && DecodeUtf8(b, b.Length, true) != null) return new Detection("UTF-8 文本", "text/plain", true);
            return new Detection("未知二进制", "application/octet-stream", false);
        }
        internal static Detection IdentifySignature(byte[] b) {
            if (Starts(b, 0x25,0x50,0x44,0x46,0x2d)) return new Detection("PDF", "application/pdf", false);
            if (Starts(b, 0x89,0x50,0x4e,0x47,0x0d,0x0a,0x1a,0x0a)) return new Detection("PNG", "image/png", false);
            if (Starts(b, 0xff,0xd8,0xff)) return new Detection("JPEG", "image/jpeg", false);
            if (Starts(b, 0x47,0x49,0x46,0x38) && b.Length >= 6 && (b[4] == 0x37 || b[4] == 0x39) && b[5] == 0x61) return new Detection("GIF", "image/gif", false);
            if (b.Length >= 12 && Starts(b,0x52,0x49,0x46,0x46) && b[8]==0x57 && b[9]==0x45 && b[10]==0x42 && b[11]==0x50) return new Detection("WebP", "image/webp", false);
            if (Starts(b,0x50,0x4b,0x03,0x04) || Starts(b,0x50,0x4b,0x05,0x06) || Starts(b,0x50,0x4b,0x07,0x08)) return new Detection("ZIP 容器", "application/zip", false);
            return null;
        }
        internal static string DecodeUtf8(byte[] bytes, int count, bool complete) {
            if (Array.IndexOf(bytes, (byte)0, 0, count) >= 0) return null;
            try {
                var utf8 = new UTF8Encoding(false, true);
                string text;
                if (complete) text = utf8.GetString(bytes, 0, count);
                else {
                    // The sample boundary can bisect a valid UTF-8 character.
                    var chars = new char[count];
                    int written = utf8.GetDecoder().GetChars(bytes, 0, count, chars, 0, false);
                    text = new string(chars, 0, written);
                }
                foreach (char c in text) if (char.IsControl(c) && c != '\r' && c != '\n' && c != '\t' && c != '\f') return null;
                return text;
            } catch (DecoderFallbackException) { return null; }
        }
        public static string MatchExtensions(object value, string ext) {
            var extensions = value as System.Collections.IEnumerable;
            if (String.IsNullOrEmpty(ext) || extensions == null || value is string) return "无法比较";
            string compare = "无法比较";
            foreach (var item in extensions) {
                compare = "不一致";
                if (String.Equals(Convert.ToString(item).TrimStart('.'), ext.TrimStart('.'), StringComparison.OrdinalIgnoreCase)) return "一致";
            }
            return compare;
        }
        public static string Match(Detection d, string ext) {
            ext = ext.ToLowerInvariant();
            if (ext.Length == 0 || d.Name == "未知二进制" || d.Name == "空文件" || d.Name == "ZIP 容器" || d.Text) return "无法比较";
            bool yes = (d.Name == "PDF" && ext == ".pdf") || (d.Name == "PNG" && ext == ".png") ||
                (d.Name == "JPEG" && (ext == ".jpg" || ext == ".jpeg")) ||
                (d.Name == "GIF" && ext == ".gif") || (d.Name == "WebP" && ext == ".webp");
            return yes ? "一致" : "不一致";
        }
    }
    static class Program {
        [STAThread] static void Main(string[] args) {
            try {
                string file = args.Length == 1 && !String.IsNullOrEmpty(args[0]) ? Path.GetFullPath(args[0]) : null;
                using (var identity = WindowsIdentity.GetCurrent())
                using (var process = Process.GetCurrentProcess()) {
                    string name = "FileLens-" + identity.User.Value + "-" + process.SessionId;
                    using (var listener = InstanceLaunch.TryListen(name, identity.User)) {
                        if (listener == null) { InstanceLaunch.Forward(name, identity.User, file); return; }
                        Application.EnableVisualStyles();
                        Application.SetCompatibleTextRenderingDefault(false);
                        using (var window = new MainWindow(file) { StartPosition = FormStartPosition.CenterScreen, WindowState = FormWindowState.Maximized }) {
                            window.Shown += async delegate { await InstanceLaunch.Listen(listener, window.OpenFromLaunch); };
                            Application.Run(window);
                        }
                    }
                }
            } catch (Exception error) {
                if (!(error is IOException || error is TimeoutException || error is UnauthorizedAccessException || error is ArgumentException || error is NotSupportedException)) throw;
                MessageBox.Show("无法启动 FileLens 或将文件交给已运行的窗口。\r\n" + error.Message, "FileLens", MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
        }
    }
    static class InstanceLaunch {
        const int MaxRequestBytes = 65536;

        [DllImport("kernel32.dll")]
        static extern bool GetNamedPipeServerProcessId(Microsoft.Win32.SafeHandles.SafePipeHandle pipe, out uint processId);
        [DllImport("user32.dll")]
        static extern bool AllowSetForegroundWindow(uint processId);

        internal static NamedPipeServerStream TryListen(string name, SecurityIdentifier user) {
            var security = new PipeSecurity();
            security.SetOwner(user);
            security.AddAccessRule(new PipeAccessRule(user, PipeAccessRights.FullControl, AccessControlType.Allow));
            try {
                // Keeping this one server open also prevents a second process from becoming the listener.
                return new NamedPipeServerStream(name, PipeDirection.In, 1, PipeTransmissionMode.Message, PipeOptions.Asynchronous, MaxRequestBytes, 0, security);
            } catch (IOException) { return null; }
        }

        internal static void Forward(string name, SecurityIdentifier user, string file) {
            byte[] request = Encoding.Unicode.GetBytes((file ?? "") + "\0");
            if (request.Length > MaxRequestBytes) throw new PathTooLongException();
            using (var client = new NamedPipeClientStream(".", name, PipeDirection.Out, PipeOptions.None, TokenImpersonationLevel.Identification)) {
                client.Connect(3000);
                if (!user.Equals(client.GetAccessControl().GetOwner(typeof(SecurityIdentifier)))) throw new UnauthorizedAccessException();
                uint processId;
                if (GetNamedPipeServerProcessId(client.SafePipeHandle, out processId)) AllowSetForegroundWindow(processId);
                client.Write(request, 0, request.Length);
            }
        }

        internal static async Task Listen(NamedPipeServerStream listener, Action<string> open) {
            var buffer = new byte[MaxRequestBytes];
            while (true) {
                string file = null;
                try {
                    await listener.WaitForConnectionAsync();
                    int length = await listener.ReadAsync(buffer, 0, buffer.Length);
                    if (length >= 2 && length % 2 == 0 && listener.IsMessageComplete && buffer[length - 2] == 0 && buffer[length - 1] == 0)
                        file = Encoding.Unicode.GetString(buffer, 0, length - 2);
                    listener.Disconnect();
                } catch (ObjectDisposedException) { return; }
                catch (IOException) { if (listener.IsConnected) listener.Disconnect(); }
                if (file != null && file.IndexOf('\0') < 0) open(file);
            }
        }
    }
    public class ByteChart : Control {
        readonly int[] bins = new int[8];
        int sampleSize;
        public ByteChart() { DoubleBuffered = true; BackColor = Color.White; AccessibleName = "文件字节分布图"; }
        public void SetData(byte[] data) {
            Array.Clear(bins, 0, bins.Length); sampleSize = data.Length;
            foreach (byte b in data) bins[b / 32]++;
            AccessibleDescription = sampleSize == 0 ? "无采样数据" : "采样 " + sampleSize + " 字节，按字节值分为八组";
            Invalidate();
        }
        protected override void OnPaint(PaintEventArgs e) {
            base.OnPaint(e);
            var g = e.Graphics; g.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            using (var font = new Font("Microsoft YaHei UI", 9))
            using (var small = new Font("Microsoft YaHei UI", 7))
            using (var ink = new SolidBrush(Color.Black))
            using (var muted = new SolidBrush(Color.Black))
            using (var bar = new SolidBrush(Color.Black))
            using (var line = new Pen(Color.Black)) {
                g.DrawString("内容分布", font, ink, 0, 4);
                g.DrawString("按字节值分组 · 占采样比例", small, muted, 0, 30);
                float left = 30, top = 65, bottom = 153, step = Math.Max(10, (Width - 40) / 8f);
                for (int tick = 0; tick <= 2; tick++) {
                    float y = bottom - tick * (bottom - top) / 2;
                    g.DrawLine(line, left, y, Width - 5, y);
                    g.DrawString((tick * 50) + "%", small, muted, 0, y - 7);
                }
                for (int i = 0; i < bins.Length; i++) {
                    float h = sampleSize == 0 ? 0 : (bottom - top) * bins[i] / sampleSize;
                    g.FillRectangle(bar, left + i * step + 3, bottom - h, Math.Max(2, step - 7), h);
                }
                g.DrawString("00", small, muted, left, 161);
                g.DrawString("字节值", small, muted, Width / 2 - 15, 161);
                g.DrawString("FF", small, muted, Width - 22, 161);
                if (sampleSize == 0) g.DrawString("打开文件后生成", small, muted, left + 18, 104);
                g.DrawString("采样上限 5 MiB + 1 字节", small, muted, 0, 187);
            }
        }
    }
    public class MonochromeButton : Button {
        protected override void OnMouseEnter(EventArgs e) { base.OnMouseEnter(e); Invalidate(); }
        protected override void OnMouseLeave(EventArgs e) { base.OnMouseLeave(e); Invalidate(); }
        protected override void OnPaint(PaintEventArgs e) {
            bool hover = Enabled && ClientRectangle.Contains(PointToClient(Cursor.Position));
            bool dark = Enabled && (BackColor == Color.Black || hover);
            Color foreground = dark ? Color.White : Color.Black;
            e.Graphics.Clear(dark ? Color.Black : Color.White);
            if (FlatAppearance.BorderSize > 0 || !Enabled) {
                using (var pen = new Pen(foreground)) {
                    if (!Enabled) pen.DashStyle = System.Drawing.Drawing2D.DashStyle.Dot;
                    e.Graphics.DrawRectangle(pen, 0, 0, Width - 1, Height - 1);
                }
            }
            var flags = TextFormatFlags.VerticalCenter | TextFormatFlags.SingleLine | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPrefix;
            flags |= TextAlign == ContentAlignment.MiddleLeft ? TextFormatFlags.Left : TextFormatFlags.HorizontalCenter;
            TextRenderer.DrawText(e.Graphics, Text, Font, new Rectangle(8, 0, Math.Max(0, Width - 16), Height), foreground, flags);
            if (Focused && ShowFocusCues) ControlPaint.DrawFocusRectangle(e.Graphics, new Rectangle(4, 4, Width - 8, Height - 8), foreground, dark ? Color.Black : Color.White);
        }
    }
    public class ReadingSheet : Panel {
        public ReadingSheet() {
            // Repaint the old border area as well as newly exposed pixels on resize.
            SetStyle(ControlStyles.ResizeRedraw | ControlStyles.OptimizedDoubleBuffer | ControlStyles.AllPaintingInWmPaint, true);
        }
        protected override void OnPaint(PaintEventArgs e) {
            base.OnPaint(e);
            if (ClientSize.Width > 0 && ClientSize.Height > 0)
                e.Graphics.DrawLine(Pens.Black, 0, 0, ClientSize.Width - 1, 0);
        }
    }
    sealed class PreviewTextBox : RichTextBox {
        const int PaintMessage = 0x000F;
        const int SetRedraw = 0x000B, GetFirstVisibleLine = 0x00CE, ScrollLines = 0x00B6;
        const int GetScrollPosition = 0x04DD, SetScrollPosition = 0x04DE;
        internal event EventHandler ViewportPainted;

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        static extern IntPtr SendMessage(IntPtr window, int message, IntPtr wparam, IntPtr lparam);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        static extern IntPtr SendMessage(IntPtr window, int message, IntPtr wparam, ref Point point);

        internal void UpdateCodeView(Action update, bool focus = false) {
            int start = SelectionStart, length = SelectionLength;
            Point scroll = Point.Empty;
            SendMessage(Handle, GetScrollPosition, IntPtr.Zero, ref scroll);
            int firstLine = SendMessage(Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32();
            bool redraw = Visible;
            if (redraw) SendMessage(Handle, SetRedraw, IntPtr.Zero, IntPtr.Zero);
            try {
                update();
                Select(start, length);
            } finally {
                if (redraw) SendMessage(Handle, SetRedraw, new IntPtr(1), IntPtr.Zero);
                Invalidate();
            }
            if (focus) Focus();
            SendMessage(Handle, SetScrollPosition, IntPtr.Zero, ref scroll);
            // Rich Edit truncates tall pixel positions and can snap a partial top row on the first scroll.
            for (int attempt = 0; attempt < 2; attempt++) {
                int lineDelta = firstLine - SendMessage(Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32();
                if (lineDelta == 0) break;
                SendMessage(Handle, ScrollLines, IntPtr.Zero, new IntPtr(lineDelta));
            }
        }
        protected override void WndProc(ref Message message) {
            base.WndProc(ref message);
            // Native Rich Edit may scroll itself for keyboard selection and ScrollToCaret.
            if (message.Msg == PaintMessage && ViewportPainted != null) ViewportPainted(this, EventArgs.Empty);
        }
    }
    sealed class CodeLineNumbers : Control {
        const int GetFirstVisibleLine = 0x00CE;
        const TextFormatFlags NumberFlags = TextFormatFlags.NoPadding | TextFormatFlags.SingleLine;
        readonly PreviewTextBox source;
        readonly List<int> lineStarts = new List<int>();
        int inset, markedLine;
        internal int LineCount { get { return lineStarts.Count; } }

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        static extern IntPtr SendMessage(IntPtr window, int message, IntPtr wparam, IntPtr lparam);

        internal CodeLineNumbers(PreviewTextBox source) {
            this.source = source;
            Name = "codeLineNumbers";
            Dock = DockStyle.Left;
            BackColor = Color.White;
            Visible = false;
            SetStyle(ControlStyles.Selectable, false);
            SetStyle(ControlStyles.ResizeRedraw | ControlStyles.OptimizedDoubleBuffer | ControlStyles.AllPaintingInWmPaint, true);
            source.ViewportPainted += delegate { if (Visible) Invalidate(); };
        }
        internal void ShowLines(string text) {
            lineStarts.Clear();
            markedLine = 0;
            for (int start = 0; start < text.Length;) {
                lineStarts.Add(start);
                int newline = text.IndexOf('\n', start);
                if (newline < 0) break;
                start = newline + 1;
            }
            if (lineStarts.Count > 0) {
                Font = source.Font;
                using (var graphics = source.CreateGraphics()) {
                    inset = Font.Height / 2;
                    int digits = Math.Max(3, lineStarts.Count.ToString().Length);
                    Width = TextRenderer.MeasureText(graphics, new string('0', digits), Font, Size.Empty, NumberFlags).Width + inset * 2;
                }
            }
            Visible = lineStarts.Count > 0;
            Invalidate();
        }
        internal int GetLineStart(int line) { return lineStarts[line - 1]; }
        internal void MarkLine(int line) {
            if (markedLine == line) return;
            markedLine = line;
            Invalidate();
        }
        protected override void OnPaint(PaintEventArgs e) {
            base.OnPaint(e);
            e.Graphics.DrawLine(Pens.Black, Width - 1, 0, Width - 1, Height);
            if (!source.IsHandleCreated) return;
            int firstDisplayLine = SendMessage(source.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32();
            int firstIndex = source.GetFirstCharIndexFromLine(firstDisplayLine);
            if (firstIndex < 0) return;
            // Rich Edit can split exceptionally long lines even with WordWrap disabled.
            int firstLine = lineStarts.BinarySearch(firstIndex);
            if (firstLine < 0) firstLine = ~firstLine;
            int bottom = Math.Min(e.ClipRectangle.Bottom, source.ClientSize.Height);
            int rowHeight = Font.Height;
            for (int line = firstLine; line < lineStarts.Count; line++) {
                int index = lineStarts[line];
                int top = source.GetPositionFromCharIndex(index).Y;
                if (top >= bottom) break;
                int next = source.GetFirstCharIndexFromLine(source.GetLineFromCharIndex(index) + 1);
                if (next >= 0) rowHeight = Math.Max(Font.Height, source.GetPositionFromCharIndex(next).Y - top);
                bool marked = line + 1 == markedLine;
                if (marked) e.Graphics.FillRectangle(Brushes.Black, 0, top, Width - 1, Math.Min(rowHeight, bottom - top));
                TextRenderer.DrawText(e.Graphics, (line + 1).ToString(), Font,
                    new Rectangle(0, top, Width - inset, rowHeight), marked ? Color.White : Color.Black,
                    NumberFlags | TextFormatFlags.Right | TextFormatFlags.VerticalCenter);
            }
        }
    }
    enum CodeLanguage { None, CSharp, Python, JavaScript, TypeScript, JSX, TSX, JSON, JSONC, YAML, HTML, CSS, Markdown, XML, SQL, Bash, PowerShell, C, Cpp, CHeader, Java, Kotlin, Go, Rust, PHP, Lua }

    sealed class CodeSyntax {
        internal const int ByteLimit = 512 * 1024, LineLimit = 10000;
        const int SpanLimit = 20000, NestingLimit = 24;
        enum Style { Text = 1, Keyword, String, Comment, Number, Attribute, Key = Attribute }
        struct ColorSpan {
            internal int Start, End;
            internal Style Style;
        }
        static readonly HashSet<string> CSharpKeywords = new HashSet<string>((
            "abstract as base bool break byte case catch char checked class const continue decimal default delegate do double else enum event " +
            "explicit extern false finally fixed float for foreach goto if implicit in int interface internal is lock long namespace new null object " +
            "operator out override params private protected public readonly ref return sbyte sealed short sizeof stackalloc static string struct switch " +
            "this throw true try typeof uint ulong unchecked unsafe ushort using virtual void volatile while").Split(' '), StringComparer.Ordinal);
        static readonly HashSet<string> PythonKeywords = new HashSet<string>((
            "False None True and as assert async await break class continue def del elif else except finally for from global if import in is " +
            "lambda nonlocal not or pass raise return try while with yield").Split(' '), StringComparer.Ordinal);
        static readonly HashSet<string> JavaScriptKeywords = new HashSet<string>((
            "as async await break case catch class const continue debugger default delete do else export extends false finally for from " +
            "function if import in instanceof let new null of return super switch this throw true try typeof var void while with yield")
            .Split(' '), StringComparer.Ordinal);
        static readonly HashSet<string> TypeScriptKeywords = new HashSet<string>((
            "abstract accessor any asserts bigint boolean declare enum global implements infer interface is keyof module namespace " +
            "never number object out override private protected public readonly satisfies string symbol type unique unknown")
            .Split(' '), StringComparer.Ordinal);
        static readonly HashSet<string> SqlKeywords = new HashSet<string>((
            "add all alter and any as asc authorization begin between bigint binary boolean both by cascade case cast char character " +
            "check collate column commit constraint create cross current_date current_time current_timestamp current_user date decimal " +
            "default delete desc distinct double drop else end escape except exists false fetch first float for foreign from full grant " +
            "group having in inner insert int integer intersect interval into is join leading left like limit merge natural next not " +
            "null nulls numeric offset on only or order outer over partition primary procedure range real recursive references returning " +
            "revoke right rollback row rows savepoint schema select set smallint some table then time timestamp to trailing transaction " +
            "true truncate union unique update user using values varchar view when where window with")
            .Split(' '), StringComparer.OrdinalIgnoreCase);
        static readonly HashSet<string> BashKeywords = new HashSet<string>(
            "if then elif else fi time for in until while do done case esac coproc select function".Split(' '), StringComparer.Ordinal);
        static readonly HashSet<string> PowerShellKeywords = new HashSet<string>((
            "begin break catch class clean continue data define do dynamicparam else elseif end enum exit filter finally for foreach " +
            "from function if in param process return switch throw trap try until using var while workflow").Split(' '),
            StringComparer.OrdinalIgnoreCase);
        static readonly HashSet<string> CommonCKeywords = new HashSet<string>((
            "alignas alignof auto bool break case char const constexpr continue default do double else enum extern false float for " +
            "goto if inline int long nullptr register return short signed sizeof static static_assert struct switch thread_local true " +
            "typedef union unsigned void volatile while").Split(' '), StringComparer.Ordinal);
        static readonly HashSet<string> CKeywords = new HashSet<string>((
            "_Alignas _Alignof _Atomic _BitInt _Bool _Complex _Decimal32 _Decimal64 _Decimal128 _Generic _Imaginary " +
            "_Noreturn _Static_assert _Thread_local restrict typeof typeof_unqual").Split(' '), StringComparer.Ordinal);
        static readonly HashSet<string> CppKeywords = new HashSet<string>((
            "and and_eq asm bitand bitor catch char8_t char16_t char32_t class co_await co_return co_yield compl concept " +
            "const_cast consteval constinit decltype delete dynamic_cast explicit export final friend import module mutable namespace " +
            "new noexcept not not_eq operator or or_eq override private protected public reinterpret_cast requires static_cast " +
            "template this throw try typeid typename using virtual wchar_t xor xor_eq").Split(' '), StringComparer.Ordinal);
        static readonly HashSet<string> JavaKeywords = new HashSet<string>((
            "abstract assert boolean break byte case catch char class const continue default do double else enum extends false final " +
            "finally float for goto if implements import instanceof int interface long native new null package private protected public " +
            "record return sealed permits short static strictfp super switch synchronized this throw throws transient true try var void " +
            "volatile while yield _").Split(' '), StringComparer.Ordinal);
        static readonly HashSet<string> KotlinKeywords = new HashSet<string>((
            "abstract actual annotation as break by catch class companion const constructor continue crossinline data delegate do " +
            "dynamic else enum expect external false final finally for fun get if import in infix init inline inner interface " +
            "internal is lateinit noinline null object open operator out override package private protected public reified return " +
            "sealed set super suspend tailrec this throw true try typealias val value var vararg when where while")
            .Split(' '), StringComparer.Ordinal);
        static readonly HashSet<string> KotlinAnnotationTargets = new HashSet<string>(
            "all delegate field file get param property receiver set setparam".Split(' '), StringComparer.Ordinal);
        static readonly HashSet<string> GoKeywords = new HashSet<string>((
            "break case chan const continue default defer else fallthrough for func go goto if import interface map package range " +
            "return select struct switch type var").Split(' '), StringComparer.Ordinal);
        static readonly HashSet<string> RustKeywords = new HashSet<string>((
            "abstract as async await become box break const continue crate do dyn else enum extern false final fn for gen if impl in " +
            "let loop macro match mod move mut override priv pub ref return self Self static struct super trait true try type typeof " +
            "union unsafe unsized use virtual where while yield").Split(' '), StringComparer.Ordinal);
        static readonly HashSet<string> PhpKeywords = new HashSet<string>((
            "__halt_compiler abstract and array as bool break callable case catch class clone const continue declare default die do " +
            "echo else elseif empty enddeclare endfor endforeach endif endswitch endwhile enum eval exit extends false final finally " +
            "float fn for foreach function global goto if implements include include_once instanceof insteadof int interface " +
            "isset iterable list match mixed namespace never new null object or parent print private protected public readonly " +
            "require require_once return self static string switch throw trait true try unset use var void while xor yield")
            .Split(' '), StringComparer.OrdinalIgnoreCase);
        static readonly HashSet<string> LuaKeywords = new HashSet<string>(
            "and break do else elseif end false for function goto if in local nil not or repeat return then true until while"
            .Split(' '), StringComparer.Ordinal);

        struct ScriptContext {
            internal bool CanStartExpression, Member, Control, Binding;
            internal Stack<bool> Parentheses;
        }
        struct YamlContext {
            internal int LineStart, LineEnd, BlockIndent, PendingIndent, KeyColon, FlowDepth;
            internal bool NodeStart;
        }

        readonly string text;
        readonly bool python, script, typescript, jsx, json, yaml, html, css, markdown, xml, sql, bash, powerShell;
        readonly bool cLanguage, cppLanguage, java, kotlin, go, rust, php, lua, fenced;
        readonly CancellationToken cancellation;
        readonly List<ColorSpan> spans = new List<ColorSpan>();
        int scanBudget;

        CodeSyntax(string text, CodeLanguage language, CancellationToken cancellation, bool fenced = false) {
            this.text = text;
            python = language == CodeLanguage.Python;
            typescript = language == CodeLanguage.TypeScript || language == CodeLanguage.TSX;
            jsx = language == CodeLanguage.JSX || language == CodeLanguage.TSX;
            script = language == CodeLanguage.JavaScript || typescript || jsx;
            json = language == CodeLanguage.JSON || language == CodeLanguage.JSONC;
            yaml = language == CodeLanguage.YAML;
            html = language == CodeLanguage.HTML;
            css = language == CodeLanguage.CSS;
            markdown = language == CodeLanguage.Markdown;
            xml = language == CodeLanguage.XML;
            sql = language == CodeLanguage.SQL;
            bash = language == CodeLanguage.Bash;
            powerShell = language == CodeLanguage.PowerShell;
            cLanguage = language == CodeLanguage.C || language == CodeLanguage.CHeader;
            cppLanguage = language == CodeLanguage.Cpp || language == CodeLanguage.CHeader;
            java = language == CodeLanguage.Java;
            kotlin = language == CodeLanguage.Kotlin;
            go = language == CodeLanguage.Go;
            rust = language == CodeLanguage.Rust;
            php = language == CodeLanguage.PHP;
            lua = language == CodeLanguage.Lua;
            this.fenced = fenced;
            this.cancellation = cancellation;
            scanBudget = text.Length * 4 + 128;
        }
        internal static CodeLanguage LanguageForPath(string path) {
            switch ((Path.GetExtension(path) ?? "").ToLowerInvariant()) {
                case ".cs": return CodeLanguage.CSharp;
                case ".py": return CodeLanguage.Python;
                case ".js": case ".mjs": case ".cjs": return CodeLanguage.JavaScript;
                case ".ts": case ".mts": case ".cts": return CodeLanguage.TypeScript;
                case ".jsx": return CodeLanguage.JSX;
                case ".tsx": return CodeLanguage.TSX;
                case ".json": return CodeLanguage.JSON;
                case ".jsonc": return CodeLanguage.JSONC;
                case ".yaml": case ".yml": return CodeLanguage.YAML;
                case ".html": case ".htm": return CodeLanguage.HTML;
                case ".css": return CodeLanguage.CSS;
                case ".md": case ".markdown": return CodeLanguage.Markdown;
                case ".xml": return CodeLanguage.XML;
                case ".sql": return CodeLanguage.SQL;
                case ".sh": case ".bash": return CodeLanguage.Bash;
                case ".ps1": case ".psm1": return CodeLanguage.PowerShell;
                case ".c": return CodeLanguage.C;
                case ".cc": case ".cpp": case ".cxx":
                case ".hh": case ".hpp": case ".hxx": return CodeLanguage.Cpp;
                case ".h": return CodeLanguage.CHeader;
                case ".java": return CodeLanguage.Java;
                case ".kt": case ".kts": return CodeLanguage.Kotlin;
                case ".go": return CodeLanguage.Go;
                case ".rs": return CodeLanguage.Rust;
                case ".php": return CodeLanguage.PHP;
                case ".lua": return CodeLanguage.Lua;
                default: return CodeLanguage.None;
            }
        }
        internal static string BuildRtf(string text, CodeLanguage language, int indentTwips, CancellationToken cancellation) {
            if (text.Length > ByteLimit || Encoding.UTF8.GetByteCount(text) > ByteLimit) return null;
            return new CodeSyntax(text, language, cancellation).Render(indentTwips);
        }
        void ScanCode() {
            var context = new ScriptContext { CanStartExpression = true };
            var yamlContext = new YamlContext { LineEnd = -1, PendingIndent = -1, KeyColon = -1 };
            var jsonContainers = json ? new Stack<char>() : null;
            for (int start = 0; start < text.Length;) {
                cancellation.ThrowIfCancellationRequested();
                Style style;
                int end;
                if (json) end = ReadJsonToken(start, jsonContainers, out style);
                else if (yaml) end = ReadYamlToken(start, ref yamlContext, out style);
                else if (script) end = ReadScriptToken(start, ref context, 0, out style, colorJsx: true);
                else if (sql) end = ReadSqlToken(start, out style);
                else if (go || rust) end = ReadGoRustToken(start, out style);
                else if (lua) end = ReadLuaToken(start, out style);
                else end = ReadToken(start, out style);
                AddSpan(start, end, style);
                if (scanBudget < 0) return;
                start = end;
            }
        }
        void CollectSpans() {
            if (html) ScanHtml();
            else if (css) ScanCss(0, text.Length, false);
            else if (markdown) ScanMarkdown();
            else if (xml) ScanXml();
            else if (bash) ScanBash(0, text.Length, 0);
            else if (powerShell) ScanPowerShell(0, text.Length, 0);
            else if (cLanguage || cppLanguage) ScanCSource();
            else if (java || kotlin) ScanJvmSource(0, 0);
            else if (php) ScanPhp();
            else ScanCode();
        }
        string Render(int indentTwips) {
            CollectSpans();
            if (scanBudget < 0) return null;
            if (spans.Count == 0) return "";
            var rtf = new StringBuilder(@"{\rtf1\ansi\deff0\uc1{\fonttbl{\f0\fmodern Consolas;}}" +
                @"{\colortbl;\red0\green0\blue0;\red52\green75\blue133;\red36\green90\blue67;\red89\green97\blue107;\red129\green76\blue45;\red101\green70\blue120;}" +
                @"\pard\f0\fs22\li").Append(indentTwips).Append(@"\cf1 ");
            int written = 0;
            foreach (var span in spans) {
                AppendText(rtf, written, span.Start);
                rtf.Append(@"\cf").Append((int)span.Style).Append(' ');
                AppendText(rtf, span.Start, span.End);
                rtf.Append(@"\cf1 ");
                written = span.End;
            }
            AppendText(rtf, written, text.Length);
            // Rich Edit consumes the final RTF paragraph terminator, which also applies the last paragraph's format.
            return rtf.Append(@"\par}").ToString();
        }
        void AddSpan(int start, int end, Style style) {
            if (style == Style.Text || scanBudget < 0) return;
            if (spans.Count == SpanLimit) { scanBudget = -1; return; }
            spans.Add(new ColorSpan { Start = start, End = end, Style = style });
        }
        void AppendText(StringBuilder rtf, int start, int end) {
            for (int i = start; i < end; i++) {
                if ((i & 4095) == 0) cancellation.ThrowIfCancellationRequested();
                char c = text[i];
                if (c == '\\' || c == '{' || c == '}') rtf.Append('\\').Append(c);
                else if (c == '\n') rtf.Append(@"\par ");
                else if (c == '\t') rtf.Append(@"\tab ");
                else if (c < ' ' || c > '~')
                    rtf.Append(@"\u").Append(((short)c).ToString(System.Globalization.CultureInfo.InvariantCulture)).Append('?');
                else rtf.Append(c);
            }
        }
        enum MarkdownKind { Paragraph, Blank, Heading, Rule, Fence, Code, Definition }
        sealed class MarkdownRow {
            internal int End, Content, Container;
            internal MarkdownKind Kind;
            internal List<ColorSpan> Markers;
            internal MarkdownFence Fence;
            internal MarkdownLink Link;
        }
        struct MarkdownContainer {
            internal bool Quote;
            internal int Indent, Id;
        }
        sealed class MarkdownFence {
            internal char Marker;
            internal int Length, Indent;
            internal CodeLanguage Language;
        }
        struct MarkdownLink {
            internal int End, LabelEnd, Target, TargetEnd;
        }
        void ScanMarkdown() {
            var rows = new List<MarkdownRow>();
            var containers = new List<MarkdownContainer>();
            var references = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            MarkdownFence fence = null;
            int nextContainerId = 0;
            for (int start = 0; start < text.Length && scanBudget >= 0;) {
                cancellation.ThrowIfCancellationRequested();
                if (rows.Count == LineLimit) { scanBudget = -1; return; }
                var row = new MarkdownRow { End = LineEnd(start), Content = start };
                int matched = MatchMarkdownContainers(row, containers);
                if (matched < containers.Count) {
                    containers.RemoveRange(matched, containers.Count - matched);
                    fence = null;
                }
                if (fence != null) {
                    int indent, first = MarkdownIndentEnd(row.Content, row.End, 4, out indent);
                    int markerEnd = MarkdownRunEnd(first, row.End, fence.Marker);
                    if (indent < 4 && markerEnd - first >= fence.Length && MarkdownSpaceEnd(markerEnd, row.End) == row.End) {
                        row.Kind = MarkdownKind.Fence;
                        row.Content = first;
                        fence = null;
                    } else {
                        row.Kind = MarkdownKind.Code;
                        row.Fence = fence;
                        row.Content = MarkdownIndentEnd(row.Content, row.End, fence.Indent, out indent);
                    }
                } else {
                    OpenMarkdownContainers(row, containers, ref nextContainerId);
                    row.Container = containers.Count == 0 ? 0 : containers[containers.Count - 1].Id;
                    fence = ClassifyMarkdownRow(row, rows, references);
                }
                rows.Add(row);
                start = row.End + 1;
            }
            for (int i = 0; i < rows.Count && scanBudget >= 0; i++) {
                cancellation.ThrowIfCancellationRequested();
                var row = rows[i];
                if (row.Fence != null) {
                    int after = i + 1;
                    while (after < rows.Count && rows[after].Fence == row.Fence) after++;
                    PaintMarkdownFence(rows, i, after, row.Fence.Language);
                    i = after - 1;
                    continue;
                }
                PaintMarkdownMarkers(row);
                if (row.Content >= row.End) continue;
                switch (row.Kind) {
                    case MarkdownKind.Fence: AddSpan(row.Content, row.End, Style.Attribute); break;
                    case MarkdownKind.Code: AddSpan(row.Content, row.End, Style.String); break;
                    case MarkdownKind.Definition:
                        AddSpan(row.Content, row.Link.LabelEnd, Style.Attribute);
                        AddSpan(row.Link.Target, row.Link.TargetEnd, Style.String);
                        break;
                    case MarkdownKind.Heading:
                    case MarkdownKind.Paragraph:
                        Style baseline = row.Kind == MarkdownKind.Heading ? Style.Keyword : Style.Text;
                        int end = row.End;
                        // A continuation without a new marker can still contain part of an inline construct.
                        while (i + 1 < rows.Count && rows[i + 1].Kind == row.Kind && rows[i + 1].Container == row.Container &&
                            rows[i + 1].Markers == null && row.Kind == MarkdownKind.Paragraph)
                            end = rows[++i].End;
                        PaintMarkdownInlines(row.Content, end, baseline, references);
                        break;
                }
            }
        }
        int MatchMarkdownContainers(MarkdownRow row, List<MarkdownContainer> containers) {
            for (int level = 0; level < containers.Count; level++) {
                var container = containers[level];
                int width;
                if (container.Quote) {
                    int start = MarkdownIndentEnd(row.Content, row.End, 4, out width);
                    if (width >= 4 || start >= row.End || text[start] != '>') return level;
                    AddMarkdownMarker(row, start, start + 1);
                    row.Content = start + 1;
                    if (row.Content < row.End && IsMarkdownSpace(text[row.Content])) row.Content++;
                } else {
                    int start = MarkdownIndentEnd(row.Content, row.End, container.Indent, out width);
                    if (width < container.Indent && start < row.End) return level;
                    row.Content = start;
                }
            }
            return containers.Count;
        }
        void OpenMarkdownContainers(MarkdownRow row, List<MarkdownContainer> containers, ref int nextId) {
            while (containers.Count < NestingLimit) {
                int indent;
                int first = MarkdownIndentEnd(row.Content, row.End, 4, out indent);
                if (first >= row.End || indent >= 4) return;
                if (text[first] == '>') {
                    AddMarkdownMarker(row, first, first + 1);
                    row.Content = first + 1;
                    if (row.Content < row.End && IsMarkdownSpace(text[row.Content])) row.Content++;
                    containers.Add(new MarkdownContainer { Quote = true, Id = ++nextId });
                    continue;
                }
                int marker = MarkdownListEnd(first, row.End);
                if (marker == first || IsMarkdownRule(first, row.End)) return;
                int gap;
                int after = MarkdownIndentEnd(marker, row.End, 5, out gap);
                if (gap == 0 || gap > 4 || after == row.End) {
                    gap = 1;
                    after = Math.Min(marker + 1, row.End);
                }
                AddMarkdownMarker(row, first, marker);
                containers.Add(new MarkdownContainer { Indent = indent + marker - first + gap, Id = ++nextId });
                row.Content = after;
            }
        }
        MarkdownFence ClassifyMarkdownRow(MarkdownRow row, List<MarkdownRow> rows, HashSet<string> references) {
            int indent;
            int first = MarkdownIndentEnd(row.Content, row.End, 4, out indent);
            if (MarkdownSpaceEnd(first, row.End) == row.End) { row.Kind = MarkdownKind.Blank; return null; }
            var prior = rows.Count == 0 ? null : rows[rows.Count - 1];
            bool continuesParagraph = prior != null && prior.Kind == MarkdownKind.Paragraph && prior.Container == row.Container;
            if (indent >= 4) {
                if (!continuesParagraph) { row.Kind = MarkdownKind.Code; row.Content = first; }
                return null;
            }
            row.Content = first;
            char c = text[first];
            int markerEnd = MarkdownRunEnd(first, row.End, c);
            int count = markerEnd - first;
            if ((c == '\x60' || c == '~') && count >= 3 &&
                (c != '\x60' || text.IndexOf('\x60', markerEnd, row.End - markerEnd) < 0)) {
                row.Kind = MarkdownKind.Fence;
                return new MarkdownFence { Marker = c, Length = count, Indent = indent, Language = MarkdownFenceLanguage(markerEnd, row.End) };
            }
            if (c == '#' && count <= 6 && (markerEnd == row.End || IsMarkdownSpace(text[markerEnd]))) {
                row.Kind = MarkdownKind.Heading;
                return null;
            }
            if (continuesParagraph && (c == '=' || c == '-') && MarkdownSpaceEnd(markerEnd, row.End) == row.End) {
                row.Kind = MarkdownKind.Heading;
                for (int i = rows.Count - 1; i >= 0 && rows[i].Kind == MarkdownKind.Paragraph && rows[i].Container == row.Container; i--)
                    rows[i].Kind = MarkdownKind.Heading;
                return null;
            }
            if (IsMarkdownRule(first, row.End)) { row.Kind = MarkdownKind.Rule; return null; }
            MarkdownLink link;
            if (c == '[' && TryMarkdownDefinition(first, row.End, out link)) {
                row.Kind = MarkdownKind.Definition;
                row.Link = link;
                references.Add(MarkdownReference(first + 1, link.LabelEnd - 1));
            }
            return null;
        }
        static bool IsMarkdownSpace(char c) { return c == ' ' || c == '\t'; }
        int MarkdownSpaceEnd(int i, int end) {
            while (i < end && IsMarkdownSpace(text[i])) i++;
            return i;
        }
        int MarkdownIndentEnd(int i, int end, int max, out int width) {
            width = 0;
            while (i < end && width < max && IsMarkdownSpace(text[i])) {
                width += text[i] == '\t' ? 4 - width % 4 : 1;
                i++;
            }
            return i;
        }
        int MarkdownRunEnd(int i, int end, char c) {
            while (i < end && text[i] == c) i++;
            return i;
        }
        int MarkdownListEnd(int start, int end) {
            char c = text[start];
            int i = start;
            if (c == '-' || c == '+' || c == '*') i++;
            else {
                while (i < end && i - start < 9 && IsDigit(text[i], 10)) i++;
                if (i == start || i == end || (text[i] != '.' && text[i] != ')')) return start;
                i++;
            }
            return i == end || IsMarkdownSpace(text[i]) ? i : start;
        }
        bool IsMarkdownRule(int start, int end) {
            char marker = text[start];
            if (marker != '*' && marker != '-' && marker != '_') return false;
            int count = 0;
            for (int i = start; i < end; i++) {
                if (text[i] == marker) count++;
                else if (!IsMarkdownSpace(text[i])) return false;
            }
            return count >= 3;
        }
        static void AddMarkdownMarker(MarkdownRow row, int start, int end) {
            if (row.Markers == null) row.Markers = new List<ColorSpan>();
            row.Markers.Add(new ColorSpan { Start = start, End = end, Style = Style.Attribute });
        }
        void PaintMarkdownMarkers(MarkdownRow row) {
            if (row.Markers == null) return;
            foreach (var marker in row.Markers) AddSpan(marker.Start, marker.End, marker.Style);
        }
        CodeLanguage MarkdownFenceLanguage(int start, int end) {
            start = MarkdownSpaceEnd(start, end);
            int i = start;
            while (i < end && (IsAsciiLetter(text[i]) || IsDigit(text[i], 10) || text[i] == '#' || text[i] == '+')) i++;
            if (i == start || i - start > 20 || (i < end && !IsMarkdownSpace(text[i]))) return CodeLanguage.None;
            string name = text.Substring(start, i - start).ToLowerInvariant();
            switch (name) {
                case "c#": case "csharp": return CodeLanguage.CSharp;
                case "python": return CodeLanguage.Python;
                case "javascript": return CodeLanguage.JavaScript;
                case "typescript": return CodeLanguage.TypeScript;
                case "shell": return CodeLanguage.Bash;
                case "powershell": case "pwsh": return CodeLanguage.PowerShell;
                case "c++": return CodeLanguage.Cpp;
                case "kotlin": return CodeLanguage.Kotlin;
                case "golang": return CodeLanguage.Go;
                case "rust": return CodeLanguage.Rust;
            }
            CodeLanguage language = LanguageForPath("." + name);
            return language == CodeLanguage.Markdown ? CodeLanguage.None : language;
        }
        void PaintMarkdownFence(List<MarkdownRow> rows, int first, int after, CodeLanguage language) {
            CodeSyntax lexer = null;
            int[] offsets = null;
            if (language != CodeLanguage.None) {
                var code = new StringBuilder();
                offsets = new int[after - first];
                for (int i = first; i < after; i++) {
                    var row = rows[i];
                    offsets[i - first] = code.Length;
                    code.Append(text, row.Content, row.End - row.Content);
                    if (row.End < text.Length) code.Append('\n');
                }
                lexer = new CodeSyntax(code.ToString(), language, cancellation, fenced: true);
                lexer.CollectSpans();
                if (lexer.scanBudget < 0) lexer = null;
            }
            int token = 0;
            for (int i = first; i < after && scanBudget >= 0; i++) {
                var row = rows[i];
                PaintMarkdownMarkers(row);
                if (row.Content >= row.End) continue;
                if (lexer == null) { AddSpan(row.Content, row.End, Style.String); continue; }
                int offset = offsets[i - first], end = offset + row.End - row.Content;
                // Intersect each child span with each original line, skipping Markdown container prefixes.
                while (token < lexer.spans.Count && lexer.spans[token].End <= offset) token++;
                for (int j = token; j < lexer.spans.Count && lexer.spans[j].Start < end; j++) {
                    var span = lexer.spans[j];
                    AddSpan(row.Content + Math.Max(offset, span.Start) - offset,
                        row.Content + Math.Min(end, span.End) - offset, span.Style);
                }
            }
        }
        void PaintMarkdownInlines(int start, int end, Style baseline, HashSet<string> references) {
            int written = start;
            for (int i = start; i < end && scanBudget >= 0;) {
                if (IsMarkdownEscape(i, end)) { i += 2; continue; }
                Style style = Style.String;
                int next = i;
                MarkdownLink link = new MarkdownLink();
                if (text[i] == '\x60') {
                    next = MarkdownCodeSpanEnd(i, end);
                    if (next == i) { i = MarkdownRunEnd(i, end, '\x60'); continue; }
                } else if (text[i] == '<') next = MarkdownAutolinkEnd(i, end);
                else if (text[i] == '[' && TryMarkdownLink(i, end, references, out link)) {
                    next = link.End;
                    style = Style.Attribute;
                }
                if (next == i) { i++; continue; }
                if (written < i) AddSpan(written, i, baseline);
                if (link.TargetEnd > link.Target) {
                    AddSpan(i, link.LabelEnd, Style.Attribute);
                    if (link.LabelEnd < link.Target) AddSpan(link.LabelEnd, link.Target, baseline);
                    AddSpan(link.Target, link.TargetEnd, Style.String);
                    if (link.TargetEnd < next) AddSpan(link.TargetEnd, next, baseline);
                } else AddSpan(i, next, style);
                written = i = next;
            }
            if (written < end) AddSpan(written, end, baseline);
        }
        bool IsMarkdownEscape(int i, int end) {
            if (text[i] != '\\' || i + 1 >= end) return false;
            char c = text[i + 1];
            return (c >= '!' && c <= '/') || (c >= ':' && c <= '@') || (c >= '[' && c <= '\x60') || (c >= '{' && c <= '~');
        }
        int MarkdownCodeSpanEnd(int start, int end) {
            int i = MarkdownRunEnd(start, end, '\x60');
            int count = i - start;
            while (i < end && --scanBudget >= 0) {
                if (text[i] == '\x60') {
                    int close = MarkdownRunEnd(i, end, '\x60');
                    if (close - i == count) return close;
                    scanBudget -= close - i - 1;
                    i = close;
                } else i++;
            }
            return start;
        }
        int MarkdownBracketEnd(int start, int end) {
            int depth = 1;
            for (int i = start + 1; i < end && --scanBudget >= 0; i++) {
                if (IsMarkdownEscape(i, end)) { i++; continue; }
                if (text[i] == '\x60') {
                    int codeEnd = MarkdownCodeSpanEnd(i, end);
                    i = (codeEnd > i ? codeEnd : MarkdownRunEnd(i, end, '\x60')) - 1;
                    continue;
                }
                if (text[i] == '[') depth++;
                else if (text[i] == ']' && --depth == 0) return i + 1;
            }
            return start;
        }
        int MarkdownDestinationEnd(int start, int end) {
            bool angle = start < end && text[start] == '<';
            int depth = 0;
            for (int i = start + (angle ? 1 : 0); i < end && --scanBudget >= 0; i++) {
                if (IsMarkdownEscape(i, end)) { i++; continue; }
                char c = text[i];
                if (angle) {
                    if (c == '>') return i + 1;
                    if (c == '\n' || c == '<') return start;
                } else {
                    if (Char.IsWhiteSpace(c)) return depth == 0 ? i : start;
                    if (c == '(') depth++;
                    else if (c == ')') {
                        if (depth == 0) return i;
                        depth--;
                    }
                }
            }
            return !angle && depth == 0 && scanBudget >= 0 ? end : start;
        }
        int MarkdownTitleEnd(int start, int end) {
            if (start >= end) return start;
            char quote = text[start];
            if (quote == '(') quote = ')';
            else if (!IsQuote(quote)) return start;
            for (int i = start + 1; i < end && --scanBudget >= 0; i++) {
                if (IsMarkdownEscape(i, end)) { i++; continue; }
                if (text[i] == quote) return i + 1;
            }
            return start;
        }
        int MarkdownInlineSpaceEnd(int i, int end) {
            while (i < end && (IsMarkdownSpace(text[i]) || text[i] == '\n')) i++;
            return i;
        }
        string MarkdownReference(int start, int end) {
            if (end <= start || end - start > 999) return "";
            return String.Join(" ", text.Substring(start, end - start).Split((char[])null, StringSplitOptions.RemoveEmptyEntries));
        }
        bool TryMarkdownDefinition(int start, int end, out MarkdownLink link) {
            link = new MarkdownLink();
            int label = MarkdownBracketEnd(start, end);
            if (label < start + 3 || label >= end || text[label] != ':' ||
                MarkdownReference(start + 1, label - 1).Length == 0) return false;
            int target = MarkdownSpaceEnd(label + 1, end), targetEnd = MarkdownDestinationEnd(target, end);
            if (targetEnd <= target) return false;
            int after = MarkdownSpaceEnd(targetEnd, end);
            if (after < end) {
                if (after == targetEnd) return false;
                int title = MarkdownTitleEnd(after, end);
                if (title == after || MarkdownSpaceEnd(title, end) != end) return false;
            }
            link = new MarkdownLink { End = end, LabelEnd = label, Target = target, TargetEnd = targetEnd };
            return true;
        }
        bool TryMarkdownLink(int start, int end, HashSet<string> references, out MarkdownLink link) {
            link = new MarkdownLink();
            int label = MarkdownBracketEnd(start, end);
            if (label <= start) return false;
            if (label < end && text[label] == '(') {
                int target = MarkdownInlineSpaceEnd(label + 1, end), targetEnd = MarkdownDestinationEnd(target, end);
                int close = MarkdownInlineSpaceEnd(targetEnd, end);
                if (close > targetEnd && close < end && text[close] != ')') {
                    int title = MarkdownTitleEnd(close, end);
                    if (title > close) close = MarkdownInlineSpaceEnd(title, end);
                }
                if (close < end && text[close] == ')' && (targetEnd > target || target == close)) {
                    link = new MarkdownLink { End = close + 1, LabelEnd = label, Target = target, TargetEnd = targetEnd };
                    return true;
                }
            }
            int referenceStart = start + 1, referenceEnd = label - 1, after = label;
            if (label < end && text[label] == '[') {
                after = MarkdownBracketEnd(label, end);
                if (after == label) return false;
                if (after > label + 2) { referenceStart = label + 1; referenceEnd = after - 1; }
            }
            if (!references.Contains(MarkdownReference(referenceStart, referenceEnd))) return false;
            link = new MarkdownLink { End = after, LabelEnd = label };
            return true;
        }
        int MarkdownAutolinkEnd(int start, int end) {
            int colon = -1, sign = -1;
            for (int i = start + 1; i < end && --scanBudget >= 0; i++) {
                char c = text[i];
                if (Char.IsWhiteSpace(c) || c == '<' || c == '\\') break;
                if (c == '>') {
                    if (colon - start >= 3 && colon - start <= 33 && IsAsciiLetter(text[start + 1])) {
                        int p = start + 2;
                        while (p < colon && (IsAsciiLetter(text[p]) || IsDigit(text[p], 10) || "+.-".IndexOf(text[p]) >= 0)) p++;
                        if (p == colon) return i + 1;
                    }
                    if (sign > start + 1 && sign < i - 1 && colon < 0) {
                        int p = sign + 1;
                        while (p < i && (IsAsciiLetter(text[p]) || IsDigit(text[p], 10) || ".-".IndexOf(text[p]) >= 0)) p++;
                        if (p == i) return i + 1;
                    }
                    break;
                }
                if (c == ':' && colon < 0) colon = i;
                if (c == '@') {
                    if (sign >= 0) sign = int.MaxValue;
                    else sign = i;
                }
            }
            return start;
        }
        void ScanXml() {
            for (int i = 0; i < text.Length && scanBudget >= 0;) {
                cancellation.ThrowIfCancellationRequested();
                int open = text.IndexOf('<', i);
                if (open < 0) return;
                if (Matches(open, text.Length, "<!--", StringComparison.Ordinal)) {
                    i = XmlDelimitedEnd(open + 4, "-->");
                    AddSpan(open, i, Style.Comment);
                    continue;
                }
                if (Matches(open, text.Length, "<![CDATA[", StringComparison.Ordinal)) {
                    int body = open + 9, close = text.IndexOf("]]>", body, StringComparison.Ordinal);
                    int end = close < 0 ? text.Length : close;
                    AddSpan(open, body, Style.Attribute);
                    if (end > body) AddSpan(body, end, Style.String);
                    if (close >= 0) AddSpan(close, close + 3, Style.Attribute);
                    i = close < 0 ? end : close + 3;
                    continue;
                }
                if (Matches(open, text.Length, "<!DOCTYPE", StringComparison.Ordinal) && IsXmlSpace(At(open + 9))) {
                    AddSpan(open + 2, open + 9, Style.Keyword);
                    i = XmlDoctypeEnd(open + 9);
                    continue;
                }
                char marker = At(open + 1);
                if (marker == '?') {
                    int target = open + 2, end = XmlNameEnd(target);
                    if (end > target) AddSpan(target, end, Style.Keyword);
                    i = end - target == 3 && Matches(target, end, "xml", StringComparison.Ordinal)
                        ? XmlAttributesEnd(end, declaration: true) : XmlDelimitedEnd(end, "?>");
                    continue;
                }
                int name = open + (marker == '/' ? 2 : 1);
                int nameEnd = XmlNameEnd(name);
                if (nameEnd == name) { i = open + 1; continue; }
                AddSpan(name, nameEnd, Style.Keyword);
                i = marker == '/' ? nameEnd : XmlAttributesEnd(nameEnd, declaration: false);
            }
        }
        int XmlDelimitedEnd(int start, string delimiter) {
            int close = text.IndexOf(delimiter, start, StringComparison.Ordinal);
            return close < 0 ? text.Length : close + delimiter.Length;
        }
        static bool IsXmlSpace(char c) { return c == ' ' || c == '\t' || c == '\r' || c == '\n'; }
        int XmlNameStartLength(int i) {
            char c = At(i);
            if (c < '\x80') return IsAsciiLetter(c) || c == ':' || c == '_' ? 1 : 0;
            if (c >= '\uD800' && c <= '\uDB7F' && Char.IsLowSurrogate(At(i + 1))) return 2;
            // XML 1.0 NameStartChar ranges for non-ASCII characters in the basic multilingual plane.
            return (c >= '\u00C0' && c <= '\u00D6') || (c >= '\u00D8' && c <= '\u00F6') ||
                (c >= '\u00F8' && c <= '\u02FF') || (c >= '\u0370' && c <= '\u037D') ||
                (c >= '\u037F' && c <= '\u1FFF') || (c >= '\u200C' && c <= '\u200D') ||
                (c >= '\u2070' && c <= '\u218F') || (c >= '\u2C00' && c <= '\u2FEF') ||
                (c >= '\u3001' && c <= '\uD7FF') || (c >= '\uF900' && c <= '\uFDCF') ||
                (c >= '\uFDF0' && c <= '\uFFFD') ? 1 : 0;
        }
        int XmlNameEnd(int start) {
            int width = XmlNameStartLength(start);
            if (width == 0) return start;
            int i = start + width;
            while (i < text.Length) {
                width = XmlNameStartLength(i);
                if (width > 0) { i += width; continue; }
                char c = text[i];
                if (!IsDigit(c, 10) && c != '-' && c != '.' && c != '\u00B7' &&
                    !(c >= '\u0300' && c <= '\u036F') && !(c >= '\u203F' && c <= '\u2040')) break;
                i++;
            }
            return i;
        }
        int XmlAttributesEnd(int start, bool declaration) {
            char terminator = declaration ? '?' : '/';
            for (int i = start; i < text.Length && --scanBudget >= 0;) {
                char c = text[i];
                if (c == '<') return i;
                if (c == '>') return i + 1;
                if (c == terminator && At(i + 1) == '>') return i + 2;
                int end = XmlNameEnd(i);
                if (end == i) { i++; continue; }
                AddSpan(i, end, Style.Attribute);
                i = end;
                while (IsXmlSpace(At(i))) i++;
                if (At(i) != '=') continue;
                i++;
                while (IsXmlSpace(At(i))) i++;
                char quote = At(i);
                if (!IsQuote(quote)) {
                    while (i < text.Length && !IsXmlSpace(text[i]) && text[i] != '<' && text[i] != '>') i++;
                    continue;
                }
                int close = text.IndexOf(quote, i + 1);
                end = close < 0 ? text.Length : close + 1;
                AddSpan(i, end, Style.String);
                i = end;
            }
            return text.Length;
        }
        int XmlDoctypeEnd(int start) {
            int brackets = 0;
            for (int i = start; i < text.Length && --scanBudget >= 0;) {
                char c = text[i];
                if (c == '>' && brackets == 0) return i + 1;
                if (c == '[') brackets++;
                else if (c == ']' && brackets > 0) brackets--;
                else if (IsQuote(c)) {
                    int close = text.IndexOf(c, i + 1);
                    if (close < 0) return text.Length;
                    i = close + 1;
                    continue;
                } else if (c == '<') {
                    if (Matches(i, text.Length, "<!--", StringComparison.Ordinal)) {
                        int end = XmlDelimitedEnd(i + 4, "-->");
                        AddSpan(i, end, Style.Comment);
                        i = end;
                        continue;
                    }
                    if (At(i + 1) == '?') {
                        i = XmlDelimitedEnd(i + 2, "?>");
                        continue;
                    }
                }
                i++;
            }
            return text.Length;
        }
        void ScanHtml() {
            for (int i = 0; i < text.Length && scanBudget >= 0;) {
                cancellation.ThrowIfCancellationRequested();
                int open = text.IndexOf('<', i);
                if (open < 0) return;
                if (Matches(open, text.Length, "<!--", StringComparison.Ordinal)) {
                    i = HtmlCommentEnd(open + 4);
                    AddSpan(open, i, Style.Comment);
                    continue;
                }
                if (Matches(open, text.Length, "<![CDATA[", StringComparison.Ordinal)) {
                    int close = text.IndexOf("]]>", open + 9, StringComparison.Ordinal);
                    i = close < 0 ? text.Length : close + 3;
                    continue;
                }
                if (Matches(open, text.Length, "<!doctype", StringComparison.OrdinalIgnoreCase) &&
                    (IsHtmlSpace(At(open + 9)) || At(open + 9) == '>')) {
                    AddSpan(open + 2, open + 9, Style.Keyword);
                    i = HtmlDoctypeEnd(open + 9);
                    continue;
                }
                bool closing = At(open + 1) == '/';
                int name = open + (closing ? 2 : 1);
                if (!IsAsciiLetter(At(name))) { i = open + 1; continue; }
                int nameEnd = HtmlNameEnd(name);
                AddSpan(name, nameEnd, Style.Keyword);
                string tag = text.Substring(name, nameEnd - name).ToLowerInvariant();
                bool stylesheet;
                i = HtmlTagEnd(nameEnd, closing, tag == "style", out stylesheet);
                if (closing || i <= nameEnd || At(i - 1) != '>') continue;
                if (tag == "plaintext") return;
                if (tag == "style" || tag == "script" || tag == "textarea" || tag == "title" ||
                    tag == "xmp" || tag == "iframe" || tag == "noembed" || tag == "noframes") {
                    int close = HtmlRawTextEnd(i, tag);
                    if (tag == "style" && stylesheet) ScanCss(i, close, false);
                    i = close;
                }
            }
        }
        int HtmlCommentEnd(int start) {
            if (At(start) == '>') return start + 1;
            if (At(start) == '-' && At(start + 1) == '>') return start + 2;
            for (int i = start; i < text.Length; i++) {
                if (text[i] != '-' || At(i + 1) != '-') continue;
                if (At(i + 2) == '>') return i + 3;
                if (At(i + 2) == '!' && At(i + 3) == '>') return i + 4;
            }
            return text.Length;
        }
        static bool IsAsciiLetter(char c) { return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z'); }
        static bool IsHtmlSpace(char c) { return c == ' ' || c == '\t' || c == '\r' || c == '\n' || c == '\f'; }
        bool Matches(int start, int end, string value, StringComparison comparison) {
            return end - start >= value.Length && String.Compare(text, start, value, 0, value.Length, comparison) == 0;
        }
        int HtmlNameEnd(int start) {
            int i = start;
            while (i < text.Length) {
                char c = text[i];
                if (IsHtmlSpace(c) || c == '>' || c == '<' || c == '/' || c == '=' || IsQuote(c)) break;
                i++;
            }
            return i;
        }
        int HtmlTagEnd(int start, bool closing, bool styleTag, out bool stylesheet) {
            stylesheet = true;
            bool typeSeen = false;
            for (int i = start; i < text.Length && --scanBudget >= 0;) {
                char c = text[i];
                if (c == '>') return i + 1;
                if (c == '<') return i;
                if (IsHtmlSpace(c) || c == '/') { i++; continue; }

                int attribute = i, end = HtmlNameEnd(i);
                if (end == i) { i++; continue; }
                if (!closing) AddSpan(attribute, end, Style.Attribute);
                bool inlineStyle = !closing && end - attribute == 5 && Matches(attribute, end, "style", StringComparison.OrdinalIgnoreCase);
                bool contentType = !typeSeen && styleTag && end - attribute == 4 && Matches(attribute, end, "type", StringComparison.OrdinalIgnoreCase);
                if (contentType) typeSeen = true;
                i = end;
                while (IsHtmlSpace(At(i))) i++;
                if (At(i) != '=') continue;
                i++;
                while (IsHtmlSpace(At(i))) i++;
                char quote = At(i);
                bool quoted = IsQuote(quote);
                int value = quoted ? i + 1 : i;
                if (quoted) {
                    int close = text.IndexOf(quote, value);
                    end = close < 0 ? text.Length : close;
                    i = close < 0 ? text.Length : end + 1;
                } else {
                    while (i < text.Length && !IsHtmlSpace(text[i]) && text[i] != '>') i++;
                    end = i;
                }
                if (contentType) {
                    string type = text.Substring(value, end - value).Trim();
                    stylesheet = type.Length == 0 || String.Equals(type, "text/css", StringComparison.OrdinalIgnoreCase);
                }
                if (closing) continue;
                if (inlineStyle) {
                    if (quoted) AddSpan(value - 1, value, Style.String);
                    ScanCss(value, end, true);
                    if (quoted && i > end) AddSpan(end, i, Style.String);
                } else if (i > value || quoted) AddSpan(quoted ? value - 1 : value, i, Style.String);
            }
            return text.Length;
        }
        int HtmlDoctypeEnd(int start) {
            for (int i = start; i < text.Length; i++) {
                if (text[i] == '>') return i + 1;
                if (IsQuote(text[i])) {
                    int close = text.IndexOf(text[i], i + 1);
                    if (close < 0) return text.Length;
                    AddSpan(i, close + 1, Style.String);
                    i = close;
                }
            }
            return text.Length;
        }
        int HtmlRawTextEnd(int start, string tag) {
            string closing = "</" + tag;
            for (int i = start; i < text.Length;) {
                int found = text.IndexOf(closing, i, StringComparison.OrdinalIgnoreCase);
                if (found < 0) break;
                char next = At(found + closing.Length);
                if (next == '>' || next == '/' || IsHtmlSpace(next)) return found;
                i = found + closing.Length;
            }
            return text.Length;
        }
        void ScanCss(int start, int end, bool inline) {
            int depth = 0;
            for (int i = start; i < end && scanBudget >= 0;) {
                cancellation.ThrowIfCancellationRequested();
                if (IsHtmlSpace(text[i])) { i++; continue; }
                Style special;
                int comment = CssSpecialEnd(i, end, inline, out special);
                if (special == Style.Comment) {
                    AddSpan(i, comment, special);
                    i = comment;
                    continue;
                }

                int colon = -1, nameEnd = i;
                if ((inline || depth > 0) && IsCssNameStart(text[i])) {
                    nameEnd = CssNameEnd(i, end);
                    colon = SkipCssTrivia(nameEnd, end);
                    if (colon == end || text[colon] != ':') colon = -1;
                }
                // A brace normally introduces a (possibly nested) rule. Custom properties can contain blocks as values.
                bool allowValueBlock = inline || (colon >= 0 && Matches(i, nameEnd, "--", StringComparison.Ordinal));
                int boundary = CssBoundary(i, end, inline, allowValueBlock);
                if (scanBudget < 0) return;
                char delimiter = boundary < end ? text[boundary] : '\0';
                if (delimiter == '{') {
                    PaintCssPart(i, boundary, Style.Keyword, inline);
                    depth++;
                } else {
                    if (colon >= 0 && colon < boundary) {
                        AddSpan(i, nameEnd, Style.Attribute);
                        PaintCssPart(nameEnd, colon, Style.Text, inline);
                        PaintCssPart(colon + 1, boundary, Style.String, inline);
                    } else {
                        Style prelude = text[i] == '@' || (!inline && depth == 0 && delimiter == '\0') ? Style.Keyword : Style.Text;
                        PaintCssPart(i, boundary, prelude, inline);
                    }
                    if (delimiter == '}' && depth > 0) depth--;
                }
                i = boundary + 1;
            }
        }
        int CssBoundary(int start, int end, bool inline, bool allowValueBlock) {
            Stack<char> closing = null;
            for (int i = start; i < end && --scanBudget >= 0;) {
                Style style;
                int skipped = CssSpecialEnd(i, end, inline, out style);
                if (skipped > i) { i = skipped; continue; }
                char c = text[i];
                bool top = closing == null || closing.Count == 0;
                if (top && (c == ';' || c == '}' || (c == '{' && !allowValueBlock))) return i;
                if (c == '(' || c == '[' || c == '{') {
                    if (closing == null) closing = new Stack<char>();
                    closing.Push(c == '(' ? ')' : c == '[' ? ']' : '}');
                } else if (!top && c == closing.Peek()) closing.Pop();
                i++;
            }
            return end;
        }
        void PaintCssPart(int start, int end, Style baseStyle, bool inline) {
            int from = start;
            for (int i = start; i < end && scanBudget >= 0;) {
                Style style;
                int token = CssSpecialEnd(i, end, inline, out style);
                if (token == i && baseStyle == Style.String) {
                    token = CssNumberEnd(i, end);
                    if (token > i) style = Style.Number;
                }
                if (token > i) {
                    if (style != Style.Text && style != baseStyle) {
                        if (i > from) AddSpan(from, i, baseStyle);
                        AddSpan(i, token, style);
                        from = token;
                    }
                    i = token;
                } else if (text[i] == '#') i = CssNameEnd(i + 1, end);
                else if (IsCssNameStart(text[i])) i = CssNameEnd(i, end);
                else i++;
            }
            if (end > from) AddSpan(from, end, baseStyle);
        }
        int CssSpecialEnd(int i, int end, bool inline, out Style style) {
            style = Style.Text;
            char c = text[i];
            if (c == '/' && i + 1 < end && text[i + 1] == '*') {
                style = Style.Comment;
                int close = text.IndexOf("*/", i + 2, end - i - 2, StringComparison.Ordinal);
                return close < 0 ? end : close + 2;
            }
            char quote;
            int quoteLength = CssQuoteLength(i, end, inline, out quote);
            if (quoteLength > 0) {
                style = Style.String;
                for (int j = i + quoteLength; j < end;) {
                    char next;
                    int length = CssQuoteLength(j, end, inline, out next);
                    if (length > 0 && next == quote) return j + length;
                    if (text[j] == '\n' || text[j] == '\r' || text[j] == '\f') return j;
                    j = text[j] == '\\' ? CssEscapeEnd(j, end) : j + 1;
                }
                return end;
            }
            if ((c == 'u' || c == 'U') && (i == 0 || !IsCssNamePart(text[i - 1])) &&
                Matches(i, end, "url(", StringComparison.OrdinalIgnoreCase)) {
                int j = i + 4;
                while (j < end && IsHtmlSpace(text[j])) j++;
                if (CssQuoteLength(j, end, inline, out quote) == 0) {
                    // An unquoted CSS URL is a single token, even if it contains a slash or a semicolon.
                    while (j < end && text[j] != ')') j = text[j] == '\\' ? CssEscapeEnd(j, end) : j + 1;
                    style = Style.String;
                    return j < end ? j + 1 : j;
                }
            }
            if (c == '\\') return CssEscapeEnd(i, end);
            if (inline && c == '&') {
                int j = i + 1;
                if (j < end && text[j] == '#') j++;
                int first = j;
                while (j < end && j - first < 32 && (IsAsciiLetter(text[j]) || IsDigit(text[j], 10))) j++;
                if (j > first && j < end && text[j] == ';') return j + 1;
            }
            return i;
        }
        int CssQuoteLength(int i, int end, bool inline, out char quote) {
            quote = '\0';
            if (i >= end) return 0;
            if (IsQuote(text[i])) { quote = text[i]; return 1; }
            if (!inline || text[i] != '&') return 0;
            if (Matches(i, end, "&quot;", StringComparison.OrdinalIgnoreCase)) { quote = '"'; return 6; }
            if (Matches(i, end, "&apos;", StringComparison.Ordinal)) { quote = '\''; return 6; }
            if (Matches(i, end, "&#34;", StringComparison.Ordinal)) { quote = '"'; return 5; }
            if (Matches(i, end, "&#39;", StringComparison.Ordinal)) { quote = '\''; return 5; }
            if (Matches(i, end, "&#x22;", StringComparison.OrdinalIgnoreCase)) { quote = '"'; return 6; }
            if (Matches(i, end, "&#x27;", StringComparison.OrdinalIgnoreCase)) { quote = '\''; return 6; }
            return 0;
        }
        int SkipCssTrivia(int start, int end) {
            while (start < end) {
                if (IsHtmlSpace(text[start])) start++;
                else if (text[start] == '/' && start + 1 < end && text[start + 1] == '*') {
                    int close = text.IndexOf("*/", start + 2, end - start - 2, StringComparison.Ordinal);
                    start = close < 0 ? end : close + 2;
                } else break;
            }
            return start;
        }
        static bool IsCssNameStart(char c) { return IsAsciiLetter(c) || c == '-' || c == '_' || c == '\\' || c >= 128; }
        static bool IsCssNamePart(char c) { return IsCssNameStart(c) || IsDigit(c, 10); }
        int CssNameEnd(int start, int end) {
            while (start < end && IsCssNamePart(text[start]))
                start = text[start] == '\\' ? CssEscapeEnd(start, end) : start + 1;
            return start;
        }
        int CssEscapeEnd(int start, int end) {
            int i = start + 1;
            while (i < end && i - start <= 6 && IsDigit(text[i], 16)) i++;
            return i < end && (i == start + 1 || IsHtmlSpace(text[i])) ? i + 1 : i;
        }
        int CssNumberEnd(int start, int end) {
            int i = start;
            if (text[i] == '+' || text[i] == '-') i++;
            int integer = i;
            while (i < end && IsDigit(text[i], 10)) i++;
            bool digits = i > integer;
            if (i + 1 < end && text[i] == '.' && IsDigit(text[i + 1], 10)) {
                digits = true;
                i += 2;
                while (i < end && IsDigit(text[i], 10)) i++;
            }
            if (!digits) return start;
            if (i < end && (text[i] == 'e' || text[i] == 'E')) {
                int exponent = i + 1;
                if (exponent < end && (text[exponent] == '-' || text[exponent] == '+')) exponent++;
                if (exponent < end && IsDigit(text[exponent], 10)) {
                    i = exponent + 1;
                    while (i < end && IsDigit(text[i], 10)) i++;
                }
            }
            if (i < end && text[i] == '%') return i + 1;
            return CssNameEnd(i, end);
        }
        int ReadJsonToken(int start, Stack<char> containers, out Style style) {
            style = Style.Text;
            char c = text[start];
            if (Char.IsWhiteSpace(c)) return start + 1;
            int end = CommentEnd(start);
            if (end > start) { style = Style.Comment; return end; }
            switch (c) {
                case '{': case '[':
                    containers.Push(c);
                    return start + 1;
                case '}': case ']':
                    if (containers.Count > 0 && containers.Peek() == (c == '}' ? '{' : '[')) containers.Pop();
                    return start + 1;
                case ':': case ',': case '/':
                    return start + 1;
                case '"':
                    bool closed;
                    end = DataStringEnd(start, out closed);
                    style = Style.String;
                    if (closed && containers.Count > 0 && containers.Peek() == '{') {
                        int next = end;
                        while (next < text.Length) {
                            if (Char.IsWhiteSpace(text[next])) { next++; continue; }
                            int comment = CommentEnd(next);
                            if (comment == next) break;
                            next = comment;
                        }
                        if (At(next) == ':') style = Style.Key;
                    }
                    return end;
            }
            end = start + 1;
            while (end < text.Length && !Char.IsWhiteSpace(text[end]) && "{}[],:\"/".IndexOf(text[end]) < 0) end++;
            style = DataValueStyle(start, end);
            return end;
        }
        int ReadYamlToken(int start, ref YamlContext context, out Style style) {
            style = Style.Text;
            if (start > context.LineEnd) {
                context.LineStart = start == 0 ? 0 : text.LastIndexOf('\n', start - 1) + 1;
                context.LineEnd = LineEnd(start);
                int first = context.LineStart;
                while (At(first) == ' ') first++;
                context.BlockIndent = first - context.LineStart;
                if (At(first) != '#' && first < context.LineEnd && context.BlockIndent <= context.PendingIndent)
                    context.PendingIndent = -1;
                context.KeyColon = -1;
                context.NodeStart = true;
            }
            char c = text[start], next = At(start + 1);
            if (IsYamlSpace(c)) return start + 1;
            if (c == '#' && (start == 0 || IsYamlSpace(text[start - 1]))) {
                style = Style.Comment;
                return context.LineEnd;
            }
            bool flow = context.FlowDepth > 0;
            if (start == context.LineStart) {
                if (c == '%') {
                    int end = start + 1;
                    while (end < context.LineEnd && !(text[end] == '#' && IsYamlSpace(text[end - 1]))) end++;
                    return end;
                }
                if ((c == '-' || c == '.') && next == c && At(start + 2) == c && IsYamlSpace(At(start + 3))) {
                    context.FlowDepth = 0;
                    context.PendingIndent = -1;
                    return start + 3;
                }
            }
            if (c == ':' && (start == context.KeyColon || IsYamlColon(start, flow))) {
                context.KeyColon = -1;
                context.PendingIndent = flow ? -1 : context.BlockIndent;
                context.NodeStart = true;
                return start + 1;
            }
            if (context.NodeStart && !flow && (c == '-' || c == '?') && IsYamlSpace(next)) {
                context.BlockIndent = start - context.LineStart;
                context.PendingIndent = context.BlockIndent;
                return start + 1;
            }
            if (context.NodeStart && !flow && (c == '|' || c == '>')) {
                int parent = context.PendingIndent >= 0 ? context.PendingIndent : context.BlockIndent;
                int end = ReadYamlBlock(start, context.LineEnd, parent);
                if (end > start) { context.PendingIndent = -1; return end; }
            }
            if (context.NodeStart && (c == '&' || c == '!' || c == '*')) {
                int end = start + 1;
                if (c == '!' && next == '<') {
                    int close = text.IndexOf('>', end + 1, context.LineEnd - end - 1);
                    if (close >= 0) return close + 1;
                }
                while (end < context.LineEnd && !IsYamlSpace(text[end]) && !IsYamlColon(end, flow) &&
                    !(flow && IsYamlFlowPunctuation(text[end]))) end++;
                if (c == '*') { context.PendingIndent = -1; context.NodeStart = false; }
                return end;
            }
            if (context.NodeStart && (c == '{' || c == '[')) {
                context.FlowDepth++;
                context.PendingIndent = -1;
                return start + 1;
            }
            if (flow && IsYamlFlowPunctuation(c)) {
                if (c == '}' || c == ']') context.FlowDepth--;
                context.NodeStart = c == ',';
                return start + 1;
            }

            bool key = false;
            int scalarEnd;
            if (context.NodeStart && IsQuote(c)) {
                bool closed;
                scalarEnd = DataStringEnd(start, out closed);
                int after = scalarEnd;
                while (At(after) == ' ' || At(after) == '\t') after++;
                key = closed && after <= context.LineEnd && At(after) == ':' && (flow || IsYamlColon(after, false));
                if (key) context.KeyColon = after;
                style = Style.String;
            } else {
                int end = start;
                while (end < context.LineEnd) {
                    char current = text[end];
                    if (IsYamlColon(end, flow) || (flow && IsYamlFlowPunctuation(current)) ||
                        (current == '#' && end > start && IsYamlSpace(text[end - 1]))) break;
                    end++;
                }
                key = context.NodeStart && end > start && IsYamlColon(end, flow);
                scalarEnd = end;
                while (scalarEnd > start && IsYamlSpace(text[scalarEnd - 1])) scalarEnd--;
                if (scalarEnd == start) return start + 1;
                style = DataValueStyle(start, scalarEnd);
            }
            if (key) {
                style = Style.Key;
                if (!flow) context.BlockIndent = start - context.LineStart;
            }
            context.PendingIndent = -1;
            context.NodeStart = false;
            return scalarEnd;
        }
        static bool IsYamlSpace(char c) { return c == '\0' || c == ' ' || c == '\t' || c == '\n' || c == '\r'; }
        static bool IsYamlFlowPunctuation(char c) { return c == '[' || c == ']' || c == '{' || c == '}' || c == ','; }
        bool IsYamlColon(int start, bool flow) {
            return At(start) == ':' && (IsYamlSpace(At(start + 1)) || (flow && IsYamlFlowPunctuation(At(start + 1))));
        }
        int ReadYamlBlock(int start, int headerEnd, int parentIndent) {
            int cursor = start + 1, explicitIndent = 0;
            bool hasChomp = false;
            for (int count = 0; count < 2; count++) {
                char c = At(cursor);
                if (explicitIndent == 0 && c >= '1' && c <= '9') explicitIndent = c - '0';
                else if (!hasChomp && (c == '+' || c == '-')) hasChomp = true;
                else break;
                cursor++;
            }
            if (!IsYamlSpace(At(cursor))) return start;
            while (cursor < headerEnd && IsYamlSpace(text[cursor])) cursor++;
            if (cursor < headerEnd) {
                if (text[cursor] != '#') return start;
                AddSpan(cursor, headerEnd, Style.Comment);
            }
            if (headerEnd == text.Length) return headerEnd;

            int body = headerEnd + 1, end = body;
            int contentIndent = explicitIndent == 0 ? -1 : parentIndent + explicitIndent;
            while (end < text.Length) {
                cancellation.ThrowIfCancellationRequested();
                int lineEnd = LineEnd(end), first = end;
                while (first < lineEnd && text[first] == ' ') first++;
                int indentation = first - end;
                if (first < lineEnd) {
                    if (contentIndent < 0) {
                        if (indentation <= parentIndent) break;
                        contentIndent = indentation;
                    } else if (indentation < contentIndent) break;
                }
                end = lineEnd < text.Length ? lineEnd + 1 : lineEnd;
            }
            if (end > body) AddSpan(body, end, Style.String);
            return end;
        }
        int DataStringEnd(int start, out bool closed) {
            char quote = text[start];
            closed = false;
            for (int i = start + 1; i < text.Length && --scanBudget >= 0; i++) {
                char c = text[i];
                if (!yaml && c == '\n') return i;
                if (c == quote) {
                    if (quote == '\'' && At(i + 1) == '\'') { i++; continue; }
                    closed = true;
                    return i + 1;
                }
                if (quote == '"' && c == '\\' && i + 1 < text.Length && (yaml || At(i + 1) != '\n')) i++;
            }
            return yaml ? LineEnd(start) : text.Length;
        }
        Style DataValueStyle(int start, int end) {
            if (end - start <= 5) {
                switch (text.Substring(start, end - start)) {
                    case "true": case "false": case "null": return Style.Keyword;
                    case "True": case "TRUE": case "False": case "FALSE": case "Null": case "NULL": case "~":
                        if (yaml) return Style.Keyword;
                        break;
                    case ".nan": case ".NaN": case ".NAN":
                    case ".inf": case ".Inf": case ".INF":
                    case "+.inf": case "+.Inf": case "+.INF":
                    case "-.inf": case "-.Inf": case "-.INF":
                        if (yaml) return Style.Number;
                        break;
                }
            }
            if (IsDataNumber(start, end)) return Style.Number;
            return yaml ? Style.String : Style.Text;
        }
        bool IsDataNumber(int start, int end) {
            int i = start;
            if (At(i) == '-' || (yaml && At(i) == '+')) i++;
            if (yaml && i == start && i + 2 < end && At(i) == '0' && (At(i + 1) == 'x' || At(i + 1) == 'o')) {
                int radix = At(i + 1) == 'x' ? 16 : 8;
                i += 2;
                while (i < end && IsDigit(At(i), radix)) i++;
                return i == end;
            }
            int integer = i;
            while (i < end && IsDigit(At(i), 10)) i++;
            int digits = i - integer;
            if (!yaml && (digits == 0 || (digits > 1 && At(integer) == '0'))) return false;
            if (i < end && At(i) == '.') {
                int fraction = ++i;
                while (i < end && IsDigit(At(i), 10)) i++;
                if (!yaml && i == fraction) return false;
                digits += i - fraction;
            }
            if (digits == 0) return false;
            if (i < end && (At(i) == 'e' || At(i) == 'E')) {
                i++;
                if (At(i) == '+' || At(i) == '-') i++;
                int exponent = i;
                while (i < end && IsDigit(At(i), 10)) i++;
                if (i == exponent) return false;
            }
            return i == end;
        }
        int PaintShellString(int start, int content, int limit, char quote, bool expandable, char escape, int nesting) {
            int segment = start;
            int i = content;
            while (i < limit && --scanBudget >= 0) {
                char c = text[i];
                if (quote != '\0' && c == quote) {
                    if (powerShell && i + 1 < limit && text[i + 1] == quote) { i += 2; continue; }
                    i++;
                    break;
                }
                if (escape != '\0' && c == escape && i + 1 < limit) { i += 2; continue; }
                if (expandable && (c == '$' || (bash && c == '\x60'))) {
                    int after = PaintShellExpansion(i, limit, nesting, segment);
                    if (after > i) { segment = i = after; continue; }
                }
                i++;
            }
            if (segment < i) AddSpan(segment, i, Style.String);
            return i;
        }
        int PaintShellExpansion(int start, int limit, int nesting, int literalStart) {
            char close = text[start] == '\x60' ? '\x60' : ')';
            int width = close == '\x60' ? 1 : (start + 1 < limit && text[start + 1] == '(' ? 2 : 0);
            if (width == 0) {
                int end = ShellVariableEnd(start, limit);
                if (end == start) return start;
                if (literalStart < start) AddSpan(literalStart, start, Style.String);
                AddSpan(start, end, Style.Attribute);
                return end;
            }

            if (literalStart < start) AddSpan(literalStart, start, Style.String);
            int body = start + width;
            AddSpan(start, body, Style.Attribute);
            int endBody = powerShell ? ScanPowerShell(body, limit, nesting + 1, stopAtParen: true)
                : ScanBash(body, limit, nesting + 1, close, close == ')' && body < limit && text[body] == '(');
            if (endBody == limit || text[endBody] != close) return endBody;
            AddSpan(endBody, endBody + 1, Style.Attribute);
            return endBody + 1;
        }
        int ShellVariableEnd(int start, int limit) {
            int i = start + 1;
            if (i == limit) return start;
            char c = text[i];
            if (c == '{') return ShellBracedVariableEnd(i + 1, limit);
            if (bash && (IsDigit(c, 10) || "*@#?-$!".IndexOf(c) >= 0)) return i + 1;
            if (powerShell && "?$^".IndexOf(c) >= 0) return i + 1;
            if (bash && c != '_' && !IsAsciiLetter(c)) return start;
            while (i < limit && (bash ? IsBashNamePart(text[i]) : IsNamePart(text[i]))) i++;
            if (i == start + 1) return start;
            if (powerShell && i + 1 < limit && text[i] == ':' && IsNamePart(text[i + 1])) {
                i += 2;
                while (i < limit && IsNamePart(text[i])) i++;
            }
            return i;
        }
        int ShellBracedVariableEnd(int start, int limit) {
            int depth = 1;
            char quote = '\0';
            for (int i = start; i < limit && --scanBudget >= 0; i++) {
                char c = text[i];
                if (c == (bash ? '\\' : '\x60') && quote != '\'' && i + 1 < limit) { i++; continue; }
                if (quote != '\0') {
                    if (c == quote) quote = '\0';
                    continue;
                }
                if (bash && IsQuote(c)) { quote = c; continue; }
                if (bash && c == '$' && i + 1 < limit && text[i + 1] == '{') { depth++; i++; continue; }
                if (c == '}' && --depth == 0) return i + 1;
            }
            return limit;
        }
        static bool IsBashNamePart(char c) { return IsAsciiLetter(c) || IsDigit(c, 10) || c == '_'; }
        static bool IsBashWordBoundary(char c) { return " \t\n|&;()<>".IndexOf(c) >= 0; }
        static bool IsBashDoubleEscape(char c) { return "$\x60\"\\\n".IndexOf(c) >= 0; }

        struct BashHereDocument {
            internal string Delimiter;
            internal bool StripTabs, Expand;
        }
        int ScanBash(int start, int limit, int nesting, char close = '\0', bool arithmetic = false) {
            if (nesting > NestingLimit) { scanBudget = -1; return limit; }
            bool wordStart = true;
            int parentheses = 0;
            List<BashHereDocument> documents = null;
            for (int i = start; i < limit && --scanBudget >= 0;) {
                cancellation.ThrowIfCancellationRequested();
                char c = text[i], next = i + 1 < limit ? text[i + 1] : '\0';
                if (close != '\0' && c == close && parentheses == 0) return i;
                if (c == '\n' && documents != null) {
                    i = PaintBashHereDocuments(i + 1, limit, documents, nesting);
                    documents = null;
                    wordStart = true;
                    continue;
                }
                if (c == '\\' && i + 1 < limit) {
                    if (next != '\n') wordStart = false;
                    i += 2;
                    continue;
                }
                if (c == '#' && wordStart && !arithmetic) {
                    int end = Math.Min(LineEnd(i), limit);
                    AddSpan(i, end, Style.Comment);
                    i = end;
                    continue;
                }
                if (IsQuote(c) || (c == '$' && IsQuote(next))) {
                    int delimiter = c == '$' ? i + 1 : i;
                    char quote = text[delimiter];
                    char escape = quote == '"' || delimiter > i ? '\\' : '\0';
                    i = PaintShellString(i, delimiter + 1, limit, quote, quote == '"', escape, nesting);
                    wordStart = false;
                    continue;
                }
                if (c == '$' || c == '\x60') {
                    int after = PaintShellExpansion(i, limit, nesting, i);
                    if (after > i) { i = after; wordStart = false; continue; }
                }
                if (!arithmetic && c == '(' && next == '(') {
                    int end = ScanBash(i + 1, limit, nesting + 1, ')', arithmetic: true);
                    i = end < limit ? end + 1 : end;
                    wordStart = true;
                    continue;
                }
                if (!arithmetic && c == '<' && next == '<') {
                    if (i + 2 < limit && text[i + 2] == '<') { i += 3; wordStart = true; continue; }
                    BashHereDocument document;
                    int word = i + 2;
                    int after = BashHereDelimiter(ref word, limit, out document);
                    if (after > word) {
                        if (documents == null) documents = new List<BashHereDocument>();
                        documents.Add(document);
                        AddSpan(word, after, Style.String);
                        i = after;
                        wordStart = false;
                        continue;
                    }
                    i += 2;
                    wordStart = true;
                    continue;
                }
                if (c == '(') parentheses++;
                else if (c == ')' && parentheses > 0) parentheses--;
                if (!arithmetic && wordStart && IsBashNamePart(c)) {
                    int end = i + 1;
                    while (end < limit && IsBashNamePart(text[end])) end++;
                    if ((end == limit || text[end] == close || IsBashWordBoundary(text[end])) &&
                        BashKeywords.Contains(text.Substring(i, end - i))) AddSpan(i, end, Style.Keyword);
                    i = end;
                    wordStart = false;
                    continue;
                }
                wordStart = IsBashWordBoundary(c);
                i++;
            }
            return limit;
        }
        int BashHereDelimiter(ref int word, int limit, out BashHereDocument document) {
            document = new BashHereDocument { StripTabs = word < limit && text[word] == '-', Expand = true };
            if (document.StripTabs) word++;
            while (word < limit && IsMarkdownSpace(text[word])) word++;
            if (word == limit || text[word] == '#' || IsBashWordBoundary(text[word])) return word;
            var delimiter = new StringBuilder();
            char quote = '\0';
            int i = word;
            while (i < limit && --scanBudget >= 0) {
                char c = text[i];
                if (c == '\n' || (quote == '\0' && IsBashWordBoundary(c))) break;
                if (c == quote && quote != '\0') quote = '\0';
                else if (quote == '\0' && IsQuote(c)) { quote = c; document.Expand = false; }
                else if (c == '\\' && i + 1 < limit && text[i + 1] != '\n' &&
                    (quote == '\0' || (quote == '"' && IsBashDoubleEscape(text[i + 1])))) {
                    document.Expand = false;
                    delimiter.Append(text[++i]);
                } else delimiter.Append(c);
                i++;
            }
            if (quote != '\0') return word;
            document.Delimiter = delimiter.ToString();
            return i;
        }
        int PaintBashHereDocuments(int start, int limit, List<BashHereDocument> documents, int nesting) {
            int i = start;
            foreach (var document in documents) {
                int body = i;
                while (i < limit) {
                    cancellation.ThrowIfCancellationRequested();
                    int end = Math.Min(LineEnd(i), limit), first = i;
                    if (document.StripTabs) while (first < end && text[first] == '\t') first++;
                    if (end - first == document.Delimiter.Length && Matches(first, end, document.Delimiter, StringComparison.Ordinal)) break;
                    i = end < limit ? end + 1 : end;
                }
                if (document.Expand) PaintShellString(body, body, i, '\0', true, '\\', nesting);
                else if (body < i) AddSpan(body, i, Style.String);
                if (i == limit) break;
                int delimiterEnd = Math.Min(LineEnd(i), limit);
                if (i < delimiterEnd) AddSpan(i, delimiterEnd, Style.String);
                i = delimiterEnd < limit ? delimiterEnd + 1 : delimiterEnd;
            }
            return i;
        }
        int ScanPowerShell(int start, int limit, int nesting, bool stopAtParen = false) {
            if (nesting > NestingLimit) { scanBudget = -1; return limit; }
            int parentheses = 0;
            for (int i = start; i < limit && --scanBudget >= 0;) {
                cancellation.ThrowIfCancellationRequested();
                char c = text[i], next = i + 1 < limit ? text[i + 1] : '\0';
                if (c == '\x60' && i + 1 < limit) { i += 2; continue; }
                if (c == '#' || (c == '<' && next == '#')) {
                    int end = c == '#' ? Math.Min(LineEnd(i), limit) : PowerShellBlockCommentEnd(i + 2, limit);
                    AddSpan(i, end, Style.Comment);
                    i = end;
                    continue;
                }
                if (c == '@' && IsQuote(next)) {
                    int body = i + 2;
                    while (body < limit && IsMarkdownSpace(text[body])) body++;
                    if (body < limit && text[body] == '\n') {
                        i = PaintPowerShellHereString(i, body + 1, limit, next, nesting);
                        continue;
                    }
                }
                if (IsQuote(c)) {
                    i = PaintShellString(i, i + 1, limit, c, c == '"', c == '"' ? '\x60' : '\0', nesting);
                    continue;
                }
                if (c == '$') {
                    int after = PaintShellExpansion(i, limit, nesting, i);
                    if (after > i) { i = after; continue; }
                }
                if (c == '@' && IsNamePart(next)) {
                    int end = ShellVariableEnd(i, limit);
                    AddSpan(i, end, Style.Attribute);
                    i = end;
                    continue;
                }
                if (c == '(') parentheses++;
                if (c == ')') {
                    if (stopAtParen && parentheses == 0) return i;
                    if (parentheses > 0) parentheses--;
                }
                if (IsDigit(c, 10)) {
                    i++;
                    while (i < limit && (IsDigit(text[i], 10) || text[i] == '.')) i++;
                    continue;
                }
                if (IsPowerShellWordPart(c)) {
                    int end = i + 1;
                    while (end < limit) {
                        if (text[end] == '\x60' && end + 1 < limit) { end += 2; continue; }
                        if (!IsPowerShellWordPart(text[end])) break;
                        end++;
                    }
                    if (PowerShellKeywords.Contains(text.Substring(i, end - i))) AddSpan(i, end, Style.Keyword);
                    i = end;
                    continue;
                }
                i++;
            }
            return limit;
        }
        static bool IsPowerShellWordPart(char c) {
            return IsNamePart(c) || "-#.:/\\<>".IndexOf(c) >= 0;
        }
        int PowerShellBlockCommentEnd(int start, int limit) {
            int end = text.IndexOf("#>", start, limit - start, StringComparison.Ordinal);
            return end < 0 ? limit : end + 2;
        }
        int PaintPowerShellHereString(int start, int body, int limit, char quote, int nesting) {
            int close = body;
            while (close + 1 < limit && (text[close] != quote || text[close + 1] != '@')) {
                cancellation.ThrowIfCancellationRequested();
                int end = Math.Min(LineEnd(close), limit);
                close = end < limit ? end + 1 : limit;
            }
            if (close + 1 >= limit) close = limit;
            if (quote == '"') PaintShellString(start, body, close, '\0', true, '\x60', nesting);
            else AddSpan(start, close, Style.String);
            if (close == limit) return limit;
            AddSpan(close, close + 2, Style.String);
            return close + 2;
        }
        struct PhpBlock {
            internal int Start, End;
        }
        void ScanPhp() {
            int first = 0;
            while (Char.IsWhiteSpace(At(first))) first++;
            if (fenced && At(first) != '<') { ScanPhpBody(0, tagged: false); return; }

            int width, open = FindPhpTag(0, out width);
            if (open == text.Length) {
                if (At(first) == '<') ScanHtml();
                else ScanPhpBody(0, tagged: false);
                return;
            }
            var blocks = new List<PhpBlock>();
            while (open < text.Length && scanBudget >= 0) {
                AddSpan(open, open + width, Style.Keyword);
                int end = ScanPhpBody(open + width, tagged: true);
                if (end < text.Length) { AddSpan(end, end + 2, Style.Keyword); end += 2; }
                blocks.Add(new PhpBlock { Start = open, End = end });
                open = FindPhpTag(end, out width);
            }
            if (scanBudget < 0 || (blocks.Count == 1 && blocks[0].Start == 0 && blocks[0].End == text.Length)) return;
            PaintPhpTemplate(blocks);
        }
        int FindPhpTag(int start, out int width) {
            width = 0;
            for (int i = start; i < text.Length;) {
                cancellation.ThrowIfCancellationRequested();
                int open = text.IndexOf('<', i);
                if (open < 0) break;
                if (Matches(open, text.Length, "<?=", StringComparison.Ordinal)) { width = 3; return open; }
                if (Matches(open, text.Length, "<?php", StringComparison.OrdinalIgnoreCase) &&
                    (open + 5 == text.Length || IsHtmlSpace(text[open + 5]))) { width = 5; return open; }
                i = open + 1;
            }
            return text.Length;
        }
        int ScanPhpBody(int start, bool tagged) {
            for (int i = start; i < text.Length && --scanBudget >= 0;) {
                cancellation.ThrowIfCancellationRequested();
                if (tagged && text[i] == '?' && At(i + 1) == '>') return i;
                Style style;
                int end = ReadPhpToken(i, tagged, 0, out style);
                AddSpan(i, end, style);
                i = end;
            }
            return text.Length;
        }
        void PaintPhpTemplate(List<PhpBlock> blocks) {
            // Keep HTML quotes and comments continuous across PHP islands without exposing PHP tokens to the HTML scanner.
            var masked = text.ToCharArray();
            foreach (var block in blocks)
                for (int i = block.Start; i < block.End; i++)
                    if (masked[i] != '\n') masked[i] = ' ';
            var htmlLexer = new CodeSyntax(new string(masked), CodeLanguage.HTML, cancellation);
            htmlLexer.CollectSpans();
            if (htmlLexer.scanBudget < 0 || htmlLexer.spans.Count == 0) return;

            var phpSpans = spans.ToArray();
            spans.Clear();
            int phpToken = 0, htmlToken = 0, prior = 0;
            foreach (var block in blocks) {
                CopyPhpTemplateHtml(htmlLexer.spans, prior, block.Start, ref htmlToken);
                while (phpToken < phpSpans.Length && phpSpans[phpToken].Start < block.End) {
                    var span = phpSpans[phpToken++];
                    AddSpan(span.Start, span.End, span.Style);
                }
                prior = block.End;
            }
            CopyPhpTemplateHtml(htmlLexer.spans, prior, text.Length, ref htmlToken);
        }
        void CopyPhpTemplateHtml(List<ColorSpan> htmlSpans, int start, int end, ref int token) {
            if (start >= end) return;
            while (token < htmlSpans.Count && htmlSpans[token].Start < end) {
                var span = htmlSpans[token];
                if (span.End > start) AddSpan(Math.Max(start, span.Start), Math.Min(end, span.End), span.Style);
                if (span.End > end) break;
                token++;
            }
        }
        static bool IsPhpNamePart(char c) { return c >= '\x80' || IsAsciiLetter(c) || IsDigit(c, 10) || c == '_'; }
        int PhpNameEnd(int start) {
            if (!IsPhpNamePart(At(start)) || IsDigit(At(start), 10)) return start;
            int end = start + 1;
            while (IsPhpNamePart(At(end))) end++;
            return end;
        }
        int ReadPhpToken(int start, bool tagged, int nesting, out Style style) {
            char c = text[start], next = At(start + 1);
            if ((c == '/' && next == '/') || (c == '#' && next != '[')) {
                style = Style.Comment;
                int end = LineEnd(start);
                int close = tagged ? text.IndexOf("?>", start, end - start, StringComparison.Ordinal) : -1;
                return close < 0 ? end : close;
            }
            if (c == '/' && next == '*') { style = Style.Comment; return CommentEnd(start); }
            if (IsQuote(c) || c == '\x60' || ((c == 'b' || c == 'B') && IsQuote(next))) {
                style = Style.String;
                return PhpQuotedEnd(IsQuote(c) || c == '\x60' ? start : start + 1, nesting);
            }
            if (c == '<' && next == '<' && At(start + 2) == '<') {
                int end = PhpHeredocEnd(start);
                if (end > start) { style = Style.String; return end; }
            }
            if (c == '$') {
                int end = PhpNameEnd(start + 1);
                if (end > start + 1) { style = Style.Attribute; return end; }
            }
            style = Style.Text;
            if (c == '.' && next == '.') return start + (At(start + 2) == '.' ? 3 : 2);
            if (IsDigit(c, 10) || (c == '.' && IsDigit(next, 10))) {
                style = Style.Number;
                return PhpLuaNumberEnd(start);
            }
            int name = PhpNameEnd(start);
            if (name == start) return start + 1;
            if (PhpKeywords.Contains(text.Substring(start, name - start))) style = Style.Keyword;
            return name;
        }
        int PhpQuotedEnd(int start, int nesting) {
            char quote = text[start];
            for (int i = start + 1; i < text.Length && --scanBudget >= 0; i++) {
                char c = text[i], next = At(i + 1);
                if (c == quote) return i + 1;
                if (c == '\\' && i + 1 < text.Length) { i++; continue; }
                if (quote != '\'' && ((c == '{' && next == '$') || (c == '$' && next == '{')))
                    i = PhpInterpolationEnd(i + (c == '{' ? 1 : 2), nesting + 1) - 1;
            }
            return text.Length;
        }
        int PhpInterpolationEnd(int start, int nesting) {
            if (nesting > NestingLimit) { scanBudget = -1; return text.Length; }
            int depth = 1;
            for (int i = start; i < text.Length && --scanBudget >= 0;) {
                char c = text[i];
                if (c == '{') depth++;
                if (c == '}' && --depth == 0) return i + 1;
                Style ignored;
                i = ReadPhpToken(i, false, nesting, out ignored);
            }
            return text.Length;
        }
        int PhpHeredocEnd(int start) {
            int name = start + 3;
            while (At(name) == ' ' || At(name) == '\t') name++;
            char quote = At(name);
            bool quoted = IsQuote(quote);
            if (quoted) name++;
            int end = PhpNameEnd(name);
            if (end == name || (quoted && At(end) != quote)) return start;
            int body = end + (quoted ? 1 : 0);
            while (At(body) == ' ' || At(body) == '\t') body++;
            if (At(body) != '\n') return start;
            string delimiter = text.Substring(name, end - name);
            for (int i = body + 1; i < text.Length;) {
                cancellation.ThrowIfCancellationRequested();
                int marker = i;
                while (At(marker) == ' ' || At(marker) == '\t') marker++;
                if (Matches(marker, text.Length, delimiter, StringComparison.Ordinal) &&
                    !IsPhpNamePart(At(marker + delimiter.Length))) return marker + delimiter.Length;
                i = LineEnd(i) + 1;
            }
            return text.Length;
        }
        int ReadLuaToken(int start, out Style style) {
            char c = text[start], next = At(start + 1);
            if (c == '-' && next == '-') {
                int end = LuaLongBracketEnd(start + 2);
                style = Style.Comment;
                return end > start + 2 ? end : LineEnd(start);
            }
            if (start == 0 && c == '#' && next == '!') { style = Style.Comment; return LineEnd(start); }
            if (c == '[') {
                int end = LuaLongBracketEnd(start);
                if (end > start) { style = Style.String; return end; }
            }
            if (IsQuote(c)) {
                style = Style.String;
                for (int i = start + 1; i < text.Length; i++) {
                    if (text[i] == c) return i + 1;
                    if (text[i] == '\n') return i;
                    if (text[i] != '\\' || i + 1 == text.Length) continue;
                    if (text[++i] == 'z') while (Char.IsWhiteSpace(At(i + 1))) i++;
                }
                return text.Length;
            }
            style = Style.Text;
            if (c == '.' && next == '.') return start + (At(start + 2) == '.' ? 3 : 2);
            if (IsDigit(c, 10) || (c == '.' && IsDigit(next, 10))) {
                style = Style.Number;
                return PhpLuaNumberEnd(start);
            }
            if (!IsAsciiLetter(c) && c != '_') return start + 1;
            int name = start + 1;
            while (IsAsciiLetter(At(name)) || IsDigit(At(name), 10) || At(name) == '_') name++;
            if (LuaKeywords.Contains(text.Substring(start, name - start))) style = Style.Keyword;
            return name;
        }
        int LuaLongBracketEnd(int start) {
            if (At(start) != '[') return start;
            int equals = RunLength(start + 1, '=');
            int open = start + 1 + equals;
            if (At(open) != '[') return start;
            for (int i = open + 1; i < text.Length;) {
                cancellation.ThrowIfCancellationRequested();
                int close = text.IndexOf(']', i);
                if (close < 0) break;
                i = close + 1;
                while (i - close - 1 < equals && At(i) == '=') i++;
                if (i - close - 1 == equals && At(i) == ']') return i + 1;
            }
            return text.Length;
        }
        int PhpLuaDigitsEnd(int start, int radix) {
            if (php) return DigitsEnd(start, radix);
            while (IsDigit(At(start), radix)) start++;
            return start;
        }
        int PhpLuaNumberEnd(int start) {
            char prefix = At(start) == '0' ? Char.ToLowerInvariant(At(start + 1)) : '\0';
            int radix = prefix == 'x' ? 16 : (php && prefix == 'b' ? 2 : (php && prefix == 'o' ? 8 : 10));
            int end = PhpLuaDigitsEnd(radix == 10 ? start : start + 2, radix);
            bool canFloat = radix == 10 || (lua && radix == 16);
            if (canFloat && At(end) == '.' && At(end + 1) != '.') end = PhpLuaDigitsEnd(end + 1, radix);
            char exponent = radix == 16 ? 'p' : 'e';
            if (canFloat && Char.ToLowerInvariant(At(end)) == exponent) {
                int digits = end + 1;
                if (At(digits) == '+' || At(digits) == '-') digits++;
                if (IsDigit(At(digits), 10)) end = PhpLuaDigitsEnd(digits, 10);
            }
            return end;
        }
        int ReadGoRustToken(int start, out Style style) {
            char c = text[start], next = At(start + 1);
            if (c == '/' && (next == '/' || next == '*')) {
                style = Style.Comment;
                return rust && next == '*' ? NestedBlockCommentEnd(start + 2) : CommentEnd(start);
            }
            if (go && c == '\x60') {
                style = Style.String;
                int close = text.IndexOf('\x60', start + 1);
                return close < 0 ? text.Length : close + 1;
            }
            if (IsQuote(c)) {
                if (rust && c == '\'') {
                    int lifetime = RustLifetimeEnd(start);
                    if (lifetime > start) { style = Style.Text; return lifetime; }
                }
                style = Style.String;
                return GoRustQuotedEnd(start);
            }
            if (rust && (c == 'r' || c == 'b' || c == 'c')) {
                int literal = RustPrefixedLiteralEnd(start);
                if (literal > start) { style = Style.String; return literal; }
                if (c == 'r' && next == '#') {
                    int name = GoRustIdentifierEnd(start + 2);
                    if (name > start + 2) { style = Style.Text; return name; }
                }
            }
            if (c == '.' && next == '.') {
                style = Style.Text;
                return start + 2;
            }
            if (IsDigit(c, 10) || (go && c == '.' && IsDigit(next, 10))) {
                style = Style.Number;
                return GoRustNumberEnd(start);
            }
            int end = GoRustIdentifierEnd(start);
            style = end > start && (go ? GoKeywords : RustKeywords).Contains(text.Substring(start, end - start))
                ? Style.Keyword : Style.Text;
            return end > start ? end : start + 1;
        }
        static bool IsGoRustNameStart(char c) { return IsNamePart(c) && !Char.IsDigit(c); }
        int GoRustIdentifierEnd(int start) {
            if (!IsGoRustNameStart(At(start))) return start;
            int end = start + 1;
            while (IsNamePart(At(end))) end++;
            return end;
        }
        int RustLifetimeEnd(int start) {
            int name = start + 1;
            if (At(name) == 'r' && At(name + 1) == '#') name += 2;
            int end = GoRustIdentifierEnd(name);
            return end > name && At(end) != '\'' ? end : start;
        }
        int GoRustQuotedEnd(int start) {
            char quote = text[start];
            bool multiline = rust && quote == '"';
            for (int i = start + 1; i < text.Length; i++) {
                char c = text[i];
                if (!multiline && c == '\n') return i;
                if (c == quote) return i + 1;
                if (c == '\\' && i + 1 < text.Length && (multiline || At(i + 1) != '\n')) i++;
            }
            return text.Length;
        }
        int RustPrefixedLiteralEnd(int start) {
            char prefix = text[start];
            int marker = prefix == 'b' || prefix == 'c' ? start + 1 : start;
            char c = At(marker);
            if (marker > start && (c == '"' || (prefix == 'b' && c == '\''))) return GoRustQuotedEnd(marker);
            if (c != 'r') return start;
            int hashes = RunLength(marker + 1, '#');
            int open = marker + 1 + hashes;
            if (hashes > 255 || At(open) != '"') return start;
            for (int i = open + 1; i < text.Length;) {
                cancellation.ThrowIfCancellationRequested();
                int quote = text.IndexOf('"', i);
                if (quote < 0) break;
                i = quote + 1;
                while (i - quote - 1 < hashes && At(i) == '#') i++;
                if (i - quote - 1 == hashes) return i;
            }
            return text.Length;
        }
        int GoRustNumberEnd(int start) {
            char prefix = At(start) == '0' ? Char.ToLowerInvariant(At(start + 1)) : '\0';
            int radix = prefix == 'x' ? 16 : (prefix == 'o' ? 8 : (prefix == 'b' ? 2 : 10));
            int end = DigitsEnd(radix == 10 ? start : start + 2, radix);
            bool canFloat = radix == 10 || (go && radix == 16);
            if (canFloat && At(end) == '.' && At(end + 1) != '.' && (go || !IsGoRustNameStart(At(end + 1))))
                end = DigitsEnd(end + 1, radix);
            char exponent = radix == 16 ? 'p' : 'e';
            if (canFloat && Char.ToLowerInvariant(At(end)) == exponent) {
                int digits = end + 1;
                if (At(digits) == '+' || At(digits) == '-') digits++;
                if (IsDigit(At(digits), 10)) end = DigitsEnd(digits, 10);
            }
            if (rust) return GoRustIdentifierEnd(end);
            return At(end) == 'i' && !IsNamePart(At(end + 1)) ? end + 1 : end;
        }
        int ScanJvmSource(int start, int nesting, char terminator = '\0') {
            if (nesting > NestingLimit) { scanBudget = -1; return text.Length; }
            char opener = terminator == '}' ? '{' : (terminator == ')' ? '(' : '[');
            int depth = 0;
            for (int i = start; i < text.Length && --scanBudget >= 0;) {
                cancellation.ThrowIfCancellationRequested();
                char c = text[i], next = At(i + 1);
                if (terminator != '\0') {
                    if (c == terminator && depth == 0) return i;
                    if (c == opener) depth++;
                    else if (c == terminator) depth--;
                }
                if ((c == '/' && (next == '/' || next == '*')) || (kotlin && i == 0 && c == '#' && next == '!')) {
                    int end = next == '*' ? (kotlin ? NestedBlockCommentEnd(i + 2) : CommentEnd(i)) : LineEnd(i);
                    AddSpan(i, end, Style.Comment);
                    i = end;
                    continue;
                }
                if (IsQuote(c)) {
                    i = PaintJvmString(i, i, nesting, 1);
                    continue;
                }
                if (kotlin && c == '$') {
                    int count = RunLength(i, '$');
                    int quote = i + count;
                    i = count > 1 && At(quote) == '"' ? PaintJvmString(i, quote, nesting, count) : quote;
                    continue;
                }
                if (c == '@') {
                    int end = PaintJvmAnnotation(i, nesting);
                    if (end > i) { i = end; continue; }
                }
                if (terminator == ']' && c == '(') {
                    int end = ScanJvmSource(i + 1, nesting + 1, ')');
                    i = end < text.Length ? end + 1 : end;
                    continue;
                }
                if (kotlin && c == '.' && next == '.') { i += 2; continue; }
                if (IsDigit(c, 10) || (c == '.' && IsDigit(next, 10))) {
                    int end = JvmNumberEnd(i);
                    AddSpan(i, end, Style.Number);
                    i = end;
                    continue;
                }
                int nameEnd = JvmIdentifierEnd(i);
                if (nameEnd > i) {
                    if (terminator == ']') {
                        nameEnd = JvmQualifiedNameEnd(nameEnd);
                        AddSpan(i, nameEnd, Style.Attribute);
                    } else if ((kotlin ? KotlinKeywords : JavaKeywords).Contains(text.Substring(i, nameEnd - i)))
                        AddSpan(i, nameEnd, Style.Keyword);
                    i = nameEnd;
                    continue;
                }
                i++;
            }
            return text.Length;
        }
        bool IsJvmNamePart(char c) {
            return IsNamePart(c) || (java && (c == '$' ||
                Char.GetUnicodeCategory(c) == System.Globalization.UnicodeCategory.CurrencySymbol));
        }
        int JvmIdentifierEnd(int start) {
            char c = At(start);
            if (kotlin && c == '\x60') {
                for (int i = start + 1; i < text.Length && text[i] != '\n'; i++)
                    if (text[i] == '\x60') return i + 1;
                return start;
            }
            if (!IsJvmNamePart(c) || Char.IsDigit(c)) return start;
            int end = start + 1;
            while (IsJvmNamePart(At(end))) end++;
            return end;
        }
        int JvmSpaceEnd(int i) {
            while (Char.IsWhiteSpace(At(i))) i++;
            return i;
        }
        int JvmQualifiedNameEnd(int end) {
            for (int dot = JvmSpaceEnd(end); At(dot) == '.'; dot = JvmSpaceEnd(end)) {
                int name = JvmSpaceEnd(dot + 1), after = JvmIdentifierEnd(name);
                if (after == name) break;
                end = after;
            }
            return end;
        }
        int PaintJvmAnnotation(int start, int nesting) {
            // Kotlin label references attach the at-sign to the preceding identifier.
            if (kotlin && start > 0 && (IsJvmNamePart(text[start - 1]) || text[start - 1] == '\x60')) return start;
            int name = java ? JvmSpaceEnd(start + 1) : start + 1;
            int end = JvmIdentifierEnd(name);
            if (java && end - name == 9 && Matches(name, end, "interface", StringComparison.Ordinal)) {
                AddSpan(start, end, Style.Keyword);
                return end;
            }
            int targetEnd = start;
            if (kotlin && end > name && At(end) == ':' && KotlinAnnotationTargets.Contains(text.Substring(name, end - name))) {
                targetEnd = end + 1;
                name = JvmSpaceEnd(targetEnd);
                end = JvmIdentifierEnd(name);
            }
            if (kotlin && At(name) == '[') {
                AddSpan(start, name + 1, Style.Attribute);
                int close = ScanJvmSource(name + 1, nesting + 1, ']');
                if (close == text.Length) return close;
                AddSpan(close, close + 1, Style.Attribute);
                return close + 1;
            }
            end = end > name ? JvmQualifiedNameEnd(end) : targetEnd;
            if (end > start) AddSpan(start, end, Style.Attribute);
            return end;
        }
        bool IsJvmTripleQuote(int i) {
            return At(i) == '"' && At(i + 1) == '"' && At(i + 2) == '"';
        }
        int PaintJvmString(int start, int delimiter, int nesting, int dollars) {
            char quote = text[delimiter];
            bool multiline = IsJvmTripleQuote(delimiter);
            if (multiline && java) {
                int line = delimiter + 3;
                while (IsMarkdownSpace(At(line)) || At(line) == '\f') line++;
                multiline = At(line) == '\n';
            }
            bool template = kotlin && quote == '"';
            int segment = start;
            int i = delimiter + (multiline ? 3 : 1);
            while (i < text.Length && --scanBudget >= 0) {
                char c = text[i];
                if (!multiline && c == '\n') break;
                if (multiline ? IsJvmTripleQuote(i) : c == quote) {
                    i += !multiline ? 1 : (kotlin ? RunLength(i, '"') : 3);
                    break;
                }
                if (c == '\\' && !(kotlin && multiline) && i + 1 < text.Length && (multiline || At(i + 1) != '\n')) {
                    i += 2;
                    continue;
                }
                if (template && c == '$') {
                    int count = RunLength(i, '$'), name = i + count;
                    if (count >= dollars) {
                        int expansion = name - dollars;
                        if (At(name) == '{') {
                            if (segment < expansion) AddSpan(segment, expansion, Style.String);
                            AddSpan(expansion, name + 1, Style.Attribute);
                            int end = ScanJvmSource(name + 1, nesting + 1, '}');
                            if (end < text.Length) { AddSpan(end, end + 1, Style.Attribute); end++; }
                            segment = i = end;
                            continue;
                        }
                        int nameEnd = JvmIdentifierEnd(name);
                        if (nameEnd > name) {
                            if (segment < expansion) AddSpan(segment, expansion, Style.String);
                            AddSpan(expansion, nameEnd, Style.Attribute);
                            segment = i = nameEnd;
                            continue;
                        }
                    }
                    i = name;
                    continue;
                }
                i++;
            }
            if (segment < i) AddSpan(segment, i, Style.String);
            return i;
        }
        int JvmNumberEnd(int start) {
            char prefix = At(start) == '0' ? Char.ToLowerInvariant(At(start + 1)) : '\0';
            int radix = prefix == 'x' ? 16 : (prefix == 'b' ? 2 : 10);
            int end = DigitsEnd(radix == 10 ? start : start + 2, radix);
            bool canFloat = radix == 10 || (java && radix == 16), floating = false;
            if (canFloat && At(end) == '.' && (kotlin ? IsDigit(At(end + 1), 10) : At(end + 1) != '.')) {
                end = DigitsEnd(end + 1, radix);
                floating = true;
            }
            char exponent = radix == 16 ? 'p' : 'e';
            if (canFloat && Char.ToLowerInvariant(At(end)) == exponent) {
                int digits = end + 1;
                if (At(digits) == '+' || At(digits) == '-') digits++;
                if (IsDigit(At(digits), 10)) { end = DigitsEnd(digits, 10); floating = true; }
            }
            char suffix = At(end);
            int after = end;
            if (kotlin && !floating && (suffix == 'u' || suffix == 'U')) {
                after++;
                if (At(after) == 'L') after++;
            } else if (!floating && (suffix == 'L' || (java && suffix == 'l'))) after++;
            else if (canFloat && (radix == 10 || floating) &&
                (suffix == 'f' || suffix == 'F' || (java && (suffix == 'd' || suffix == 'D')))) after++;
            return IsJvmNamePart(At(after)) ? end : after;
        }
        void ScanCSource() {
            bool firstToken = true, directiveName = false, headerOperand = false;
            for (int i = 0; i < text.Length && --scanBudget >= 0;) {
                cancellation.ThrowIfCancellationRequested();
                int after = CSkipSplices(i);
                if (after != i) { i = after; continue; }
                char c = text[i];
                if (c == '\n') {
                    firstToken = true;
                    directiveName = headerOperand = false;
                    i++;
                    continue;
                }
                if (Char.IsWhiteSpace(c)) { i++; continue; }
                int next = CSkipSplices(i + 1);
                if (c == '/' && (At(next) == '/' || At(next) == '*')) {
                    int end = At(next) == '/' ? CLineCommentEnd(next + 1) : CBlockCommentEnd(next + 1);
                    AddSpan(i, end, Style.Comment);
                    i = end;
                    continue;
                }
                if (firstToken && c == '#' && At(next) != '#') {
                    AddSpan(i, i + 1, Style.Keyword);
                    firstToken = false;
                    directiveName = true;
                    i++;
                    continue;
                }
                firstToken = false;
                if (directiveName) {
                    directiveName = false;
                    if (IsNamePart(c) && !IsDigit(c, 10)) {
                        int end = CNameEnd(i);
                        string name = CLogicalName(i, end);
                        headerOperand = name == "include" || name == "include_next" || name == "import" || name == "embed";
                        AddSpan(i, end, Style.Keyword);
                        i = end;
                        continue;
                    }
                }
                if (headerOperand) {
                    headerOperand = false;
                    if (c == '<' || c == '"') {
                        int end = CQuotedEnd(i, c == '<' ? '>' : '"', escapes: false);
                        AddSpan(i, end, Style.String);
                        i = end;
                        continue;
                    }
                }
                int literal = CStringEnd(i);
                if (literal > i) {
                    AddSpan(i, literal, Style.String);
                    i = literal;
                    continue;
                }
                if (IsDigit(c, 10) || (c == '.' && IsDigit(At(next), 10))) {
                    int end = CNumberEnd(i);
                    AddSpan(i, end, Style.Number);
                    i = end;
                    continue;
                }
                if (IsNamePart(c)) {
                    int end = CNameEnd(i);
                    string name = CLogicalName(i, end);
                    if (CommonCKeywords.Contains(name) || (cLanguage && CKeywords.Contains(name)) ||
                        (cppLanguage && CppKeywords.Contains(name))) AddSpan(i, end, Style.Keyword);
                    i = end;
                    continue;
                }
                i++;
            }
        }
        int CSkipSplices(int i) {
            while (At(i) == '\\') {
                int end = i + 1;
                while (At(end) == ' ' || At(end) == '\t' || At(end) == '\v' || At(end) == '\f') end++;
                if (At(end) != '\n') break;
                i = end + 1;
            }
            return i;
        }
        int CNameEnd(int start) {
            int end = start + 1, next = CSkipSplices(end);
            while (IsNamePart(At(next))) {
                end = next + 1;
                next = CSkipSplices(end);
            }
            return end;
        }
        string CLogicalName(int start, int end) {
            if (text.IndexOf('\\', start, end - start) < 0) return text.Substring(start, end - start);
            var name = new StringBuilder();
            for (int i = start; i < end; i = CSkipSplices(i + 1)) name.Append(text[i]);
            return name.ToString();
        }
        int CLineCommentEnd(int start) {
            int i = CSkipSplices(start);
            while (i < text.Length && text[i] != '\n') i = CSkipSplices(i + 1);
            return i;
        }
        int CBlockCommentEnd(int start) {
            for (int i = start; i < text.Length;) {
                int star = text.IndexOf('*', i);
                if (star < 0) break;
                int next = CSkipSplices(star + 1);
                if (At(next) == '/') return next + 1;
                i = star + 1;
            }
            return text.Length;
        }
        int CStringEnd(int start) {
            int quote = start;
            char c = text[start];
            if (c == 'L' || c == 'u' || c == 'U') {
                quote = CSkipSplices(start + 1);
                if (c == 'u' && At(quote) == '8') quote = CSkipSplices(quote + 1);
            }
            int end;
            if (cppLanguage && At(quote) == 'R') {
                quote = CSkipSplices(quote + 1);
                if (At(quote) != '"') return start;
                end = CRawStringEnd(quote);
                if (end == quote) return start;
            } else {
                if (!IsQuote(At(quote))) return start;
                end = CQuotedEnd(quote, text[quote], escapes: true);
            }
            if (cppLanguage) {
                int suffix = CSkipSplices(end);
                if (IsNamePart(At(suffix)) && !IsDigit(At(suffix), 10)) return CNameEnd(suffix);
            }
            return end;
        }
        int CQuotedEnd(int open, char close, bool escapes) {
            for (int i = CSkipSplices(open + 1); i < text.Length; i = CSkipSplices(i + 1)) {
                char c = text[i];
                if (c == close) return i + 1;
                if (c == '\n') return i;
                if (escapes && c == '\\') {
                    int escaped = CSkipSplices(i + 1);
                    if (escaped == text.Length || text[escaped] == '\n') return escaped;
                    i = escaped;
                }
            }
            return text.Length;
        }
        int CRawStringEnd(int quote) {
            // In a raw string the delimiter and body keep their physical backslash-newline pairs.
            int first = quote + 1, open = first;
            while (open - first <= 16) {
                char c = At(open);
                if (c == '(') {
                    string delimiter = ")" + text.Substring(first, open - first) + "\"";
                    int close = text.IndexOf(delimiter, open + 1, StringComparison.Ordinal);
                    return close < 0 ? text.Length : close + delimiter.Length;
                }
                if (c < '!' || c > '~' || c == ')' || c == '\\') break;
                open++;
            }
            return quote;
        }
        int CNumberEnd(int start) {
            // Scan a preprocessing number as one token, including its exponent, digit separators and suffix.
            int end = start + 1;
            char previous = text[start];
            while (end < text.Length) {
                int i = CSkipSplices(end);
                char c = At(i);
                if (IsNamePart(c) || c == '.' || ((c == '+' || c == '-') && "eEpP".IndexOf(previous) >= 0)) {
                    previous = c;
                    end = i + 1;
                    continue;
                }
                if (c == '\'') {
                    int digit = CSkipSplices(i + 1);
                    if (IsDigit(At(digit), 16)) {
                        previous = text[digit];
                        end = digit + 1;
                        continue;
                    }
                }
                break;
            }
            return end;
        }
        int ReadSqlToken(int start, out Style style) {
            char c = text[start], next = At(start + 1);
            if (c == '-' && next == '-') {
                style = Style.Comment;
                return LineEnd(start + 2);
            }
            if (c == '/' && next == '*') {
                style = Style.Comment;
                return NestedBlockCommentEnd(start + 2);
            }
            if (IsQuote(c)) {
                style = c == '\'' ? Style.String : Style.Text;
                return SqlQuoteEnd(start, c);
            }
            style = Style.Text;
            if (c == '.' && next == '.') return start + 2;
            if (IsDigit(c, 10) || (c == '.' && IsDigit(next, 10))) {
                int end = SqlNumberEnd(start);
                if (IsSqlNamePart(At(end))) {
                    // Leave a malformed numeric token such as 12abc uncolored as a unit.
                    while (IsSqlNamePart(At(end))) end++;
                } else style = Style.Number;
                return end;
            }
            if (IsSqlNamePart(c)) {
                int end = start + 1;
                while (IsSqlNamePart(At(end))) end++;
                if (SqlKeywords.Contains(text.Substring(start, end - start))) style = Style.Keyword;
                return end;
            }
            return start + 1;
        }
        static bool IsSqlNamePart(char c) { return c == '$' || IsNamePart(c); }
        int SqlQuoteEnd(int start, char quote) {
            for (int i = start + 1; i < text.Length && --scanBudget >= 0; i++) {
                if (text[i] != quote) continue;
                if (At(i + 1) != quote) return i + 1;
                i++;
            }
            return text.Length;
        }
        int NestedBlockCommentEnd(int start) {
            int depth = 1;
            for (int i = start; i < text.Length && --scanBudget >= 0; i++) {
                if (text[i] == '/' && At(i + 1) == '*') {
                    depth++;
                    i++;
                } else if (text[i] == '*' && At(i + 1) == '/') {
                    if (--depth == 0) return i + 2;
                    i++;
                }
            }
            return text.Length;
        }
        int SqlNumberEnd(int start) {
            int end = start;
            while (IsDigit(At(end), 10)) end++;
            if (At(end) == '.' && At(end + 1) != '.') {
                end++;
                while (IsDigit(At(end), 10)) end++;
            }
            if (At(end) == 'e' || At(end) == 'E') {
                int exponent = end + 1;
                if (At(exponent) == '+' || At(exponent) == '-') exponent++;
                if (IsDigit(At(exponent), 10)) {
                    end = exponent + 1;
                    while (IsDigit(At(end), 10)) end++;
                }
            }
            return end;
        }
        int ReadToken(int start, out Style style) {
            int end = CommentEnd(start);
            if (end > start) { style = Style.Comment; return end; }
            end = StringEnd(start, 0);
            if (end > start) { style = Style.String; return end; }

            char c = text[start];
            style = Style.Text;
            if (!python && c == '$') return start + RunLength(start, '$');
            if (!python && c == '#' && StartsDirective(start)) {
                end = start + 1;
                while (At(end) == ' ' || At(end) == '\t') end++;
                while (IsNamePart(At(end))) end++;
                style = Style.Keyword;
                return end;
            }
            if (IsDigit(c, 10) || (c == '.' && IsDigit(At(start + 1), 10))) {
                style = Style.Number;
                return NumberEnd(start);
            }
            if (IsNamePart(c) || (!python && c == '@' && IsNamePart(At(start + 1)))) {
                end = start + 1;
                while (IsNamePart(At(end))) end++;
                var keywords = python ? PythonKeywords : CSharpKeywords;
                if (end - start <= 12 && keywords.Contains(text.Substring(start, end - start))) style = Style.Keyword;
                return end;
            }
            return start + 1;
        }
        int ReadScriptToken(int start, ref ScriptContext context, int nesting, out Style style, bool colorJsx = false, bool allowJsx = true) {
            char c = text[start], next = At(start + 1);
            style = Style.Text;
            if (Char.IsWhiteSpace(c) || c == '\ufeff') return start + 1;
            int end = start == 0 && c == '#' && next == '!' ? LineEnd(start) : CommentEnd(start);
            if (end > start) { style = Style.Comment; return end; }

            bool expressionStart = context.CanStartExpression, member = context.Member;
            bool control = context.Control, binding = context.Binding;
            context.Member = context.Control = context.Binding = context.CanStartExpression = false;
            if (IsQuote(c) || c == '\x60') {
                style = Style.String;
                return ScriptStringEnd(start, nesting);
            }
            if (c == '<' && jsx && allowJsx && expressionStart && (next == '>' || IsJsxNameStart(next))) {
                int checkpoint = spans.Count;
                end = ReadJsxElement(start, nesting + 1, colorJsx);
                if (end > start) return end;
                // An unclosed or ambiguous candidate must not leave colors in the surrounding script.
                if (spans.Count > checkpoint) spans.RemoveRange(checkpoint, spans.Count - checkpoint);
            }
            if (c == '/' && expressionStart) {
                end = RegexEnd(start);
                if (end > start) { style = Style.String; return end; }
            }
            if (IsDigit(c, 10) || (c == '.' && IsDigit(next, 10))) {
                style = Style.Number;
                return NumberEnd(start);
            }
            if (IsScriptNamePart(c) || (c == '#' && IsScriptNamePart(next))) {
                end = start + 1;
                while (IsScriptNamePart(At(end))) end++;
                if (member || binding || c == '#' || end - start > 12) return end;
                string word = text.Substring(start, end - start);
                if (!JavaScriptKeywords.Contains(word) && !(typescript && TypeScriptKeywords.Contains(word))) return end;
                int afterWord = end;
                while (Char.IsWhiteSpace(At(afterWord))) afterWord++;
                if (At(afterWord) == ':') return end;

                style = Style.Keyword;
                switch (word) {
                    case "if": case "for": case "while": case "with": case "switch": case "catch":
                        context.Control = true;
                        break;
                    case "const": case "let": case "var": case "class": case "function": case "interface": case "type":
                        context.Binding = true;
                        break;
                    case "await":
                        context.Control = control; // for await (...)
                        context.CanStartExpression = true;
                        break;
                    case "return": case "throw": case "case": case "yield": case "typeof": case "void": case "delete":
                    case "in": case "instanceof": case "new": case "else": case "do":
                        context.CanStartExpression = true;
                        break;
                }
                return end;
            }
            switch (c) {
                case '(':
                    if (context.Parentheses == null) context.Parentheses = new Stack<bool>();
                    context.Parentheses.Push(control);
                    context.CanStartExpression = true;
                    break;
                case ')':
                    context.CanStartExpression = context.Parentheses != null && context.Parentheses.Count > 0 && context.Parentheses.Pop();
                    break;
                case '.':
                    if (next == '.' && At(start + 2) == '.') { context.CanStartExpression = true; return start + 3; }
                    context.Member = true;
                    break;
                case '?':
                    if (next == '.' && !IsDigit(At(start + 2), 10)) { context.Member = true; return start + 2; }
                    context.CanStartExpression = true;
                    break;
                case '+': case '-':
                    if (next == c) { context.CanStartExpression = expressionStart; return start + 2; }
                    context.CanStartExpression = true;
                    break;
                case '=':
                    context.CanStartExpression = true;
                    if (next == '>') return start + 2;
                    break;
                case '!':
                    context.CanStartExpression = !typescript || expressionStart;
                    break;
                case '<':
                    if (jsx && next == '/') return start + 2;
                    context.CanStartExpression = true;
                    if (jsx && allowJsx && (next == '<' || next == '=')) return start + 2;
                    break;
                case '>':
                    // The end of a TypeScript type argument can also precede division.
                    context.CanStartExpression = !typescript;
                    break;
                case '[': case '{': case ',': case ':': case ';': case '~': case '*': case '%':
                case '&': case '|': case '^': case '/':
                    context.CanStartExpression = true;
                    break;
            }
            return start + 1;
        }
        static bool IsScriptNamePart(char c) { return c == '$' || IsNamePart(c); }
        static bool IsScriptLineBreak(char c) { return c == '\n' || c == '\r' || c == '\u2028' || c == '\u2029'; }
        static bool IsJsxNameStart(char c) { return c == '_' || c == '$' || Char.IsLetter(c) || Char.IsHighSurrogate(c); }
        int JsxNameEnd(int start, bool tag) {
            if (!IsJsxNameStart(At(start))) return start;
            int end = start + 1;
            while (true) {
                while (IsScriptNamePart(At(end)) || At(end) == '-') end++;
                if ((At(end) != ':' && !(tag && At(end) == '.')) || !IsJsxNameStart(At(end + 1))) return end;
                end += 2;
            }
        }
        int SkipJsxSpace(int start) {
            int end = start;
            while (Char.IsWhiteSpace(At(end))) end++;
            scanBudget -= end - start;
            return end;
        }
        int ReadJsxElement(int start, int nesting, bool color) {
            if (nesting > NestingLimit) { scanBudget = -1; return start; }
            int name = start + 1;
            bool fragment = At(name) == '>';
            int nameEnd = fragment ? name : JsxNameEnd(name, true);
            int i = nameEnd + 1;
            if (!fragment) {
                if (nameEnd == name) return start;
                i = ReadJsxOpening(start, name, nameEnd, nesting, color);
                if (i < 0) return start;
                if (At(i - 2) == '/') return i;
            }

            while (i < text.Length && --scanBudget >= 0) {
                if ((i & 4095) == 0) cancellation.ThrowIfCancellationRequested();
                char c = text[i];
                if (c == '<' && At(i + 1) == '/') {
                    int closingName = i + 2;
                    if (fragment) return At(closingName) == '>' ? closingName + 1 : start;
                    int end = JsxNameEnd(closingName, true);
                    int length = end - closingName;
                    if (length != nameEnd - name || String.CompareOrdinal(text, name, text, closingName, length) != 0) return start;
                    int close = SkipJsxSpace(end);
                    if (At(close) != '>') return start;
                    if (color) AddSpan(closingName, end, Style.Keyword);
                    return close + 1;
                }
                if (c == '<') {
                    int end = ReadJsxElement(i, nesting + 1, color);
                    if (end == i) return start;
                    i = end;
                } else if (c == '{') {
                    int end = ScriptInterpolationEnd(i + 1, nesting + 1, color);
                    if (end < 0) return start;
                    i = end + 1;
                } else i++;
            }
            return start;
        }
        int ReadJsxOpening(int opening, int name, int nameEnd, int nesting, bool color) {
            int i = SkipJsxSpace(nameEnd);
            if (typescript && IsGenericArrowHead(opening, i, nesting)) return -1;
            if (color) AddSpan(name, nameEnd, Style.Keyword);
            if (typescript && At(i) == '<') {
                i = JsxTypeArgumentsEnd(i, nesting, color);
                if (i < 0) return -1;
            }
            while (i < text.Length && --scanBudget >= 0) {
                i = SkipJsxSpace(i);
                char c = At(i);
                if (c == '>') return i + 1;
                if (c == '/' && At(i + 1) == '>') return i + 2;
                if (c == '{') {
                    int close = ScriptInterpolationEnd(i + 1, nesting + 1, color);
                    if (close < 0) return -1;
                    i = close + 1;
                    continue;
                }
                int end = JsxNameEnd(i, false);
                if (end == i) return -1;
                if (color) AddSpan(i, end, Style.Attribute);
                i = SkipJsxSpace(end);
                if (At(i) != '=') continue;
                i = SkipJsxSpace(i + 1);
                c = At(i);
                if (IsQuote(c)) {
                    int close = text.IndexOf(c, i + 1);
                    scanBudget -= (close < 0 ? text.Length : close) - i;
                    if (close < 0) return -1;
                    if (color) AddSpan(i, close + 1, Style.String);
                    i = close + 1;
                } else if (c == '{') {
                    int close = ScriptInterpolationEnd(i + 1, nesting + 1, color);
                    if (close < 0) return -1;
                    i = close + 1;
                } else if (c == '<') {
                    int close = ReadJsxElement(i, nesting + 1, color);
                    if (close == i) return -1;
                    i = close;
                } else return -1;
            }
            return -1;
        }
        bool IsGenericArrowHead(int opening, int afterName, int nesting) {
            // Commas and defaults cannot follow a JSX tag name. A constrained TSX arrow can otherwise look like boolean attributes.
            char next = At(afterName);
            if (next == ',' || next == '=') return true;
            const string constraint = "extends";
            if (afterName + constraint.Length >= text.Length ||
                String.CompareOrdinal(text, afterName, constraint, 0, constraint.Length) != 0 ||
                IsScriptNamePart(At(afterName + constraint.Length))) return false;
            int end = JsxTypeArgumentsEnd(opening, nesting, false);
            if (end < 0) return false;
            int parameters = SkipJsxSpace(end);
            if (At(parameters) != '(') return false;
            var context = new ScriptContext { CanStartExpression = true };
            int depth = 1;
            for (int i = parameters + 1; i < text.Length && scanBudget >= 0;) {
                if (At(i) == '(') depth++;
                if (At(i) == ')' && --depth == 0) {
                    int afterParameters = SkipJsxSpace(i + 1);
                    return At(afterParameters) == ':' || (At(afterParameters) == '=' && At(afterParameters + 1) == '>');
                }
                Style style;
                int nextToken = ReadScriptToken(i, ref context, nesting, out style, allowJsx: false);
                scanBudget -= nextToken - i;
                i = nextToken;
            }
            return false;
        }
        int JsxTypeArgumentsEnd(int start, int nesting, bool color) {
            var context = new ScriptContext { CanStartExpression = true };
            int angles = 1, round = 0, square = 0, curly = 0;
            for (int i = start + 1; i < text.Length && scanBudget >= 0;) {
                char c = text[i];
                if (round == 0 && square == 0 && curly == 0) {
                    if (c == '<') angles++;
                    if (c == '>' && --angles == 0) return i + 1;
                }
                switch (c) {
                    case '(': round++; break;
                    case ')': if (--round < 0) return -1; break;
                    case '[': square++; break;
                    case ']': if (--square < 0) return -1; break;
                    case '{': curly++; break;
                    case '}': if (--curly < 0) return -1; break;
                    case '/': if (At(i + 1) == '>') return -1; break;
                }
                Style style;
                int end = ReadScriptToken(i, ref context, nesting, out style, allowJsx: false);
                if (color) AddSpan(i, end, style);
                scanBudget -= end - i;
                i = end;
            }
            return -1;
        }
        int RegexEnd(int start) {
            bool inClass = false;
            for (int i = start + 1; i < text.Length && --scanBudget >= 0; i++) {
                char c = text[i];
                if (IsScriptLineBreak(c)) break;
                if (c == '\\') {
                    if (IsScriptLineBreak(At(i + 1))) break;
                    i++;
                } else if (c == '[') inClass = true;
                else if (c == ']') inClass = false;
                else if (c == '/' && !inClass) {
                    while (IsScriptNamePart(At(i + 1))) i++;
                    return i + 1;
                }
            }
            return start;
        }
        int ScriptStringEnd(int start, int nesting) {
            char quote = text[start];
            bool template = quote == '\x60';
            for (int i = start + 1; i < text.Length; i++) {
                char c = text[i];
                if (c == quote) return i + 1;
                if (!template && (c == '\n' || c == '\r')) return i;
                if (c == '\\' && i + 1 < text.Length) { i++; continue; }
                if (template && c == '$' && At(i + 1) == '{') {
                    int close = ScriptInterpolationEnd(i + 2, nesting + 1);
                    if (close < 0) return text.Length;
                    i = close;
                }
            }
            return text.Length;
        }
        int ScriptInterpolationEnd(int start, int nesting, bool color = false) {
            if (nesting > NestingLimit) { scanBudget = -1; return -1; }
            var context = new ScriptContext { CanStartExpression = true };
            int braces = 0;
            for (int i = start; i < text.Length && scanBudget >= 0;) {
                char c = text[i];
                if (c == '}' && braces == 0) return i;
                Style style;
                int end = ReadScriptToken(i, ref context, nesting, out style, colorJsx: color);
                if (color) AddSpan(i, end, style);
                if (c == '{') braces++;
                if (c == '}') braces--;
                scanBudget -= jsx && c == '<' && end > i + 2 ? 1 : end - i;
                i = end;
            }
            return -1;
        }
        char At(int i) { return i < text.Length ? text[i] : '\0'; }
        static bool IsNamePart(char c) {
            if (c < 128) return c == '_' || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || IsDigit(c, 10);
            var kind = Char.GetUnicodeCategory(c);
            return Char.IsLetterOrDigit(c) || Char.IsSurrogate(c) || kind == System.Globalization.UnicodeCategory.LetterNumber ||
                kind == System.Globalization.UnicodeCategory.NonSpacingMark || kind == System.Globalization.UnicodeCategory.SpacingCombiningMark ||
                kind == System.Globalization.UnicodeCategory.ConnectorPunctuation || kind == System.Globalization.UnicodeCategory.Format;
        }
        static bool IsDigit(char c, int radix) {
            return (c >= '0' && c <= '9' && c - '0' < radix) ||
                (radix == 16 && ((c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F')));
        }
        int DigitsEnd(int start, int radix) {
            while (IsDigit(At(start), radix) || At(start) == '_') start++;
            return start;
        }
        int NumberEnd(int start) {
            int end, radix = 10;
            bool integer = true;
            if (At(start) == '0') {
                char prefix = Char.ToLowerInvariant(At(start + 1));
                if (prefix == 'x') radix = 16;
                else if (prefix == 'b') radix = 2;
                else if ((python || script) && prefix == 'o') radix = 8;
            }
            if (radix != 10) end = DigitsEnd(start + 2, radix);
            else {
                end = DigitsEnd(start, 10);
                if (At(end) == '.' && (IsDigit(At(end + 1), 10) || script || (python && At(end + 1) != '.'))) {
                    end = DigitsEnd(end + 1, 10);
                    integer = false;
                }
                if (At(end) == 'e' || At(end) == 'E') {
                    int exponent = end + 1;
                    if (At(exponent) == '+' || At(exponent) == '-') exponent++;
                    if (IsDigit(At(exponent), 10)) { end = DigitsEnd(exponent, 10); integer = false; }
                }
            }
            char suffix = Char.ToLowerInvariant(At(end));
            if (python) return radix == 10 && suffix == 'j' ? end + 1 : end;
            if (script) return integer && At(end) == 'n' ? end + 1 : end;
            if (radix == 10 && (suffix == 'f' || suffix == 'd' || suffix == 'm')) return end + 1;
            if (suffix == 'u' || suffix == 'l') {
                end++;
                if (Char.ToLowerInvariant(At(end)) == (suffix == 'u' ? 'l' : 'u')) end++;
            }
            return end;
        }
        int LineEnd(int start) {
            if (script) {
                while (start < text.Length && !IsScriptLineBreak(text[start])) start++;
                return start;
            }
            int newline = text.IndexOf('\n', start);
            return newline < 0 ? text.Length : newline;
        }
        int CommentEnd(int start) {
            if (python) return At(start) == '#' ? LineEnd(start) : start;
            if (At(start) != '/') return start;
            if (At(start + 1) == '/') return LineEnd(start);
            if (At(start + 1) != '*') return start;
            int end = text.IndexOf("*/", start + 2, StringComparison.Ordinal);
            return end < 0 ? text.Length : end + 2;
        }
        bool StartsDirective(int start) {
            for (int i = start - 1; i >= 0 && text[i] != '\n'; i--)
                if (!Char.IsWhiteSpace(text[i])) return false;
            return true;
        }
        int RunLength(int start, char c) {
            int end = start;
            while (At(end) == c) end++;
            return end - start;
        }
        static bool IsQuote(char c) { return c == '\'' || c == '"'; }
        int StringEnd(int start, int nesting) {
            int open = start, braces = 0;
            bool verbatim = false;
            if (python) {
                if (!IsQuote(At(open))) {
                    char prefix = Char.ToLowerInvariant(At(open));
                    if (prefix != 'r' && prefix != 'b' && prefix != 'u' && prefix != 'f' && prefix != 't') return start;
                    char next = Char.ToLowerInvariant(At(++open));
                    if ((prefix == 'r' && (next == 'b' || next == 'f' || next == 't')) ||
                        (next == 'r' && (prefix == 'b' || prefix == 'f' || prefix == 't'))) open++;
                    if (prefix == 'f' || prefix == 't' || (open == start + 2 && (next == 'f' || next == 't'))) braces = 1;
                }
            } else {
                if (At(open) == '$') { braces = RunLength(open, '$'); open += braces; }
                if (At(open) == '@') {
                    verbatim = true;
                    open++;
                    if (braces == 0 && At(open) == '$') { braces = 1; open++; }
                }
            }
            char quote = At(open);
            if (!IsQuote(quote) || (!python && quote == '\'' && open != start)) return start;
            int quotes = python || (quote == '"' && !verbatim) ? RunLength(open, quote) : 1;
            bool rawCSharp = !python && quotes >= 3;
            if (!rawCSharp) quotes = python && quotes >= 3 ? 3 : 1;
            bool multiline = quotes > 1 || verbatim;
            if (!rawCSharp && braces > 1) return start;
            int i = open + quotes;
            while (i < text.Length) {
                char c = text[i];
                if (c == quote) {
                    if (verbatim && At(i + 1) == quote) { i += 2; continue; }
                    int count = quotes == 1 ? 1 : RunLength(i, quote);
                    if (count >= quotes) return i + (rawCSharp ? count : quotes);
                    i += count;
                    continue;
                }
                if (c == '\n' && !multiline) return i;
                if (c == '\\' && !verbatim && !rawCSharp && i + 1 < text.Length && (python || At(i + 1) != '\n')) {
                    i += 2;
                    continue;
                }
                if (c == '{' && braces > 0) {
                    if (!rawCSharp && At(i + 1) == '{') { i += 2; continue; }
                    int count = rawCSharp ? RunLength(i, '{') : 1;
                    i += count;
                    if (count < braces) continue;
                    int close = InterpolationEnd(i, braces, nesting + 1);
                    if (close < 0) return multiline ? text.Length : LineEnd(open);
                    i = close;
                    continue;
                }
                i++;
            }
            return i;
        }
        int InterpolationEnd(int i, int braces, int nesting) {
            if (nesting > NestingLimit) { scanBudget = -1; return -1; }
            int curly = 0, other = 0;
            while (i < text.Length && --scanBudget >= 0) {
                char c = text[i];
                if (c == '}' && curly == 0) {
                    int count = RunLength(i, '}');
                    if (count >= braces) return i + braces;
                    i += count;
                    continue;
                }
                int end = CommentEnd(i);
                if (end == i) end = StringEnd(i, nesting);
                if (end > i) {
                    scanBudget -= end - i - 1;
                    i = end;
                    continue;
                }
                if (!python && c == '$') {
                    int count = RunLength(i, '$');
                    scanBudget -= count - 1;
                    i += count;
                    continue;
                }
                if (c == '{') curly++;
                if (c == '}' && curly > 0) curly--;
                if (c == '(' || c == '[') other++;
                if ((c == ')' || c == ']') && other > 0) other--;
                if (c == ':' && curly == 0 && other == 0) {
                    if (!python && At(i + 1) == ':') { i += 2; continue; }
                    return FormatEnd(i + 1, braces, nesting);
                }
                if (IsNamePart(c) || (!python && c == '@')) {
                    while (IsNamePart(At(i + 1)) && --scanBudget >= 0) i++;
                }
                i++;
            }
            return -1;
        }
        int FormatEnd(int i, int braces, int nesting) {
            while (i < text.Length && --scanBudget >= 0) {
                if (At(i) == '}') {
                    int count = RunLength(i, '}');
                    if (count >= braces) return i + braces;
                    i += count;
                    continue;
                }
                if (python && At(i) == '{') {
                    i = InterpolationEnd(i + 1, 1, nesting + 1);
                    if (i < 0) return -1;
                } else i++;
            }
            return -1;
        }
    }
    public class PageViewport : Panel {
        class PageView {public Bitmap Image;public Dictionary<string,object> Result;}
        readonly Dictionary<int,PageView> pages=new Dictionary<int,PageView>();
        readonly Dictionary<int,Size> sizes=new Dictionary<int,Size>();
        readonly Dictionary<int,string> failures=new Dictionary<int,string>();
        int[] tops=new int[0],heights=new int[0];
        double zoom=1,anchorFraction;
        int anchorPage;
        bool updatingLayout;
        public int DocumentPages {get;private set;}
        public int ViewPage {get;private set;}
        public int ActivePage {get;set;}
        public Size ReferenceSize {get;private set;}
        public int MaxPageWidth {get {int width=ReferenceSize.Width;foreach(var size in sizes.Values)width=Math.Max(width,size.Width);return width;}}
        public bool Continuous {get{return DocumentPages>1;}}
        public event MouseEventHandler ReadingWheel;
        public event Action<int> PageInView;
        public PageViewport(){DoubleBuffered=true;}
        public void ClearPageData(){foreach(var page in pages.Values)page.Image.Dispose();pages.Clear();failures.Clear();Invalidate();}
        public void SetPageError(int page,string message){failures[page]=message;Invalidate();}
        public void ResetDocument(){ClearPageData();sizes.Clear();DocumentPages=0;anchorPage=0;anchorFraction=0;tops=heights=new int[0];BackColor=Color.White;Invalidate();}
        public bool Configure(int count,Size reference){if(DocumentPages==count&&Continuous)return false;ResetDocument();DocumentPages=count;ReferenceSize=reference;return true;}
        public void StorePage(int index,Dictionary<string,object> result,Image image){
            if(index<0||index>=DocumentPages)return;
            PageView old;if(pages.TryGetValue(index,out old)&&Object.ReferenceEquals(old.Result,result))return;
            int anchor=anchorPage;int offset=heights.Length>anchor?(int)Math.Round(anchorFraction*heights[anchor]):0;
            failures.Remove(index);if(old!=null)old.Image.Dispose();pages[index]=new PageView{Image=new Bitmap(image),Result=result};sizes[index]=image.Size;
            updatingLayout=true;Rebuild(zoom);if(tops.Length>anchor)AutoScrollPosition=new Point(-AutoScrollPosition.X,Math.Max(0,tops[anchor]+Math.Min(offset,heights[anchor]-1)));
            updatingLayout=false;CaptureAnchor();Invalidate();
        }
        void CaptureAnchor(){if(!Continuous||tops.Length==0)return;anchorPage=PageAt(-AutoScrollPosition.Y);anchorFraction=(double)(-AutoScrollPosition.Y-tops[anchorPage])/Math.Max(1,heights[anchorPage]);}
        public void TrimPages(){var remove=new List<int>();foreach(int index in pages.Keys)if(Math.Abs(index-ViewPage)>1&&index!=ActivePage)remove.Add(index);foreach(int index in remove){pages[index].Image.Dispose();pages.Remove(index);}}
        public int PageAt(int y){if(tops.Length==0)return 0;int low=0,high=DocumentPages-1;while(low<high){int mid=(low+high+1)/2;if(tops[mid]<=y)low=mid;else high=mid-1;}return low;}
        public Rectangle PageBounds(int page){if(page<0||page>=DocumentPages||tops.Length==0)return Rectangle.Empty;Size size;sizes.TryGetValue(page,out size);if(size.IsEmpty)size=ReferenceSize;int width=Math.Max(1,(int)Math.Round(size.Width*zoom));int content=Math.Max(ClientSize.Width,AutoScrollMinSize.Width);return new Rectangle((content-width)/2+AutoScrollPosition.X,tops[page]+AutoScrollPosition.Y,width,heights[page]);}
        void Rebuild(double scale){
            if(!Continuous)return;zoom=scale;tops=new int[DocumentPages];heights=new int[DocumentPages];long top=12;
            for(int index=0;index<DocumentPages;index++){Size size;if(!sizes.TryGetValue(index,out size))size=ReferenceSize;tops[index]=(int)Math.Min(Int32.MaxValue-10000,top);heights[index]=Math.Max(1,(int)Math.Round(size.Height*scale));top+=heights[index]+18;}
            top+=Math.Max(0,ClientSize.Height-heights[DocumentPages-1]-18)+64;
            AutoScrollMinSize=new Size(Math.Max(1,(int)Math.Round(MaxPageWidth*scale))+24,(int)Math.Min(Int32.MaxValue-10000,top));
        }
        public void LayoutPages(double scale,Control active){
            int anchor=anchorPage;double fraction=anchorFraction;
            updatingLayout=true;Rebuild(scale);AutoScrollPosition=new Point(-AutoScrollPosition.X,Math.Max(0,tops[anchor]+(int)(fraction*heights[anchor])));PositionActive(active);PerformLayout();updatingLayout=false;Invalidate();
        }
        public void PositionActive(Control active){if(Continuous)active.Bounds=PageBounds(ActivePage);}
        public void ScrollToPage(int page,Control active){if(!Continuous)return;AutoScrollPosition=new Point(-AutoScrollPosition.X,tops[page]);ViewPage=page;CaptureAnchor();PositionActive(active);Invalidate();}
        public void Moved(Control active){if(!Continuous)return;CaptureAnchor();PositionActive(active);int page=PageAt(-AutoScrollPosition.Y+1);if(page!=ViewPage||page!=ActivePage){ViewPage=page;if(PageInView!=null)PageInView(page);}TrimPages();Invalidate();}
        protected override Point ScrollToControl(Control activeControl){return Continuous?DisplayRectangle.Location:base.ScrollToControl(activeControl);}
        protected override void OnScroll(ScrollEventArgs e){base.OnScroll(e);if(Continuous&&!updatingLayout){CaptureAnchor();Invalidate();int page=PageAt(-AutoScrollPosition.Y+1);if(page!=ViewPage){ViewPage=page;if(PageInView!=null)PageInView(page);}}}
        protected override void OnMouseWheel(MouseEventArgs e){if(ReadingWheel==null){base.OnMouseWheel(e);return;}var handled=e as HandledMouseEventArgs;if(handled!=null)handled.Handled=true;ReadingWheel(this,e);}
        protected override void OnPaint(PaintEventArgs e){base.OnPaint(e);if(!Continuous)return;int first=Math.Max(0,PageAt(-AutoScrollPosition.Y)-1);for(int index=first;index<DocumentPages;index++){Rectangle rect=PageBounds(index);if(rect.Top>ClientSize.Height)break;if(rect.Bottom<0)continue;e.Graphics.FillRectangle(Brushes.White,rect);PageView page;if(index!=ActivePage&&pages.TryGetValue(index,out page))e.Graphics.DrawImage(page.Image,rect);else if(index!=ActivePage)TextRenderer.DrawText(e.Graphics,"第 "+(index+1)+" 页 · "+(failures.ContainsKey(index)?failures[index]:"正在加载…"),Font,rect,Color.Black,TextFormatFlags.HorizontalCenter|TextFormatFlags.VerticalCenter);e.Graphics.DrawRectangle(Pens.Black,rect.X-1,rect.Y-1,rect.Width+1,rect.Height+1);}}
        protected override void Dispose(bool disposing){if(disposing)ResetDocument();base.Dispose(disposing);}
    }
    public class PageTextSpan {
        public string Text, Before;
        public int Line;
        public RectangleF Box, Cell;
    }
    public class SelectablePictureBox : PictureBox {
        readonly List<PageTextSpan> spans = new List<PageTextSpan>();
        readonly List<List<int>> visualRows = new List<List<int>>();
        List<int> pointerSelection;
        int[] spanRows = new int[0];
        int anchor = -1, head = -1;
        bool dragging, panning, panKey;
        bool panMode;
        Point dragStart, panStart, panScroll;
        MouseButtons panButton;
        public bool PanMode { get { return panMode; } set { panMode=value; Cursor=value||panKey ? Cursors.SizeAll : Cursors.Default; } }
        public void SetPanKey(bool pressed) { panKey=pressed; if(!panning)Cursor=panMode||panKey ? Cursors.SizeAll : Cursors.Default; }
        public void CancelPan() { panning=false; dragging=false; panKey=false; Capture=false; Cursor=panMode ? Cursors.SizeAll : Cursors.Default; }
        public void BeginPointer(MouseEventArgs e){OnMouseDown(e);}
        public event EventHandler SelectionChanged;
        public event MouseEventHandler ZoomWheel;
        protected override void OnMouseWheel(MouseEventArgs e) {
            if ((ModifierKeys & Keys.Control) != 0) {
                var handled=e as HandledMouseEventArgs;if(handled!=null)handled.Handled=true;
                if (ZoomWheel != null) ZoomWheel(this, e);
                return;
            }
            base.OnMouseWheel(e);
        }
        public IList<PageTextSpan> TextLayer { get { return spans.AsReadOnly(); } }
        public bool HasSelection { get { return anchor >= 0 && head >= 0; } }
        public SelectablePictureBox() {
            SetStyle(ControlStyles.Selectable | ControlStyles.ResizeRedraw | ControlStyles.OptimizedDoubleBuffer, true);
            TabStop = true;
            AccessibleName = "原页面，可选文字；滚轮阅读及翻页，Ctrl 加滚轮缩放；中键或空格加左键拖动页面";
        }
        public RectangleF ImageBounds {
            get {
                if (Image == null || ClientSize.Width <= 0 || ClientSize.Height <= 0) return RectangleF.Empty;
                float ratio = Math.Min((float)ClientSize.Width / Image.Width, (float)ClientSize.Height / Image.Height);
                int width = (int)(Image.Width * ratio), height = (int)(Image.Height * ratio);
                return new RectangleF((ClientSize.Width-width)/2, (ClientSize.Height-height)/2, width, height);
            }
        }
        public RectangleF ScreenBox(PageTextSpan span) {
            return ScreenBox(span.Box, ImageBounds);
        }
        static RectangleF ScreenBox(RectangleF box, RectangleF image) {
            return new RectangleF(image.Left+box.X*image.Width, image.Top+box.Y*image.Height,
                                  box.Width*image.Width, box.Height*image.Height);
        }
        public string SearchableText {
            get { var text=new StringBuilder(); for(int i=0;i<spans.Count;i++){if(i>0)text.Append(spans[i].Line!=spans[i-1].Line ? "\r\n" : spans[i].Before);text.Append(spans[i].Text);}return text.ToString(); }
        }
        public RectangleF SelectionBounds {
            get { RectangleF result=RectangleF.Empty;foreach(int i in SelectedIndices())result=result.IsEmpty?ScreenBox(spans[i]):RectangleF.Union(result,ScreenBox(spans[i]));return result; }
        }
        IEnumerable<int> SelectedIndices() {
            if(!HasSelection)yield break;
            if(pointerSelection!=null) { foreach(int i in pointerSelection)yield return i; }
            else for(int i=Math.Min(anchor,head);i<=Math.Max(anchor,head);i++)yield return i;
        }
        public bool SelectTextRange(int start,int length) {
            if(start<0||length<=0)return false;
            int offset=0,first=-1,last=-1;
            for(int i=0;i<spans.Count;i++) {
                if(i>0)offset+=(spans[i].Line!=spans[i-1].Line ? "\r\n" : spans[i].Before ?? "").Length;
                if(offset<start+length && offset+spans[i].Text.Length>start){if(first<0)first=i;last=i;}
                offset+=spans[i].Text.Length;
            }
            if(first<0)return false;CancelPan();pointerSelection=null;anchor=first;head=last;Changed();return true;
        }
        public string SelectedText {
            get {
                if (!HasSelection) return "";
                var text = new StringBuilder();
                int previous=-1;
                foreach(int i in SelectedIndices()) {
                    if(previous>=0) {
                        if(pointerSelection==null)text.Append(spans[i].Line!=spans[previous].Line ? "\r\n" : spans[i].Before);
                        else text.Append(spanRows[i]!=spanRows[previous] ? "\r\n" : SeparateColumns(previous,i) ? "\t" : spans[i].Before);
                    }
                    text.Append(spans[i].Text);
                    previous=i;
                }
                return text.ToString();
            }
        }
        void Changed() { Invalidate(); if (SelectionChanged != null) SelectionChanged(this, EventArgs.Empty); }
        public void ClearSelection() { anchor = head = -1; pointerSelection=null; CancelPan(); Changed(); }
        public void SelectAllText() { if (spans.Count > 0) { pointerSelection=null; anchor=0; head=spans.Count-1; Changed(); } }
        public void SetTextLayer(object data) {
            ClearSelection(); spans.Clear();
            var rows = data as System.Collections.IEnumerable;
            if (rows != null) foreach (object row in rows) {
                if (spans.Count >= 20000) break;
                var item = row as Dictionary<string,object>;
                if (item == null || !item.ContainsKey("box") || !item.ContainsKey("text") || !item.ContainsKey("line")) continue;
                try {
                    RectangleF bounds=ReadTextBox(item["box"]);
                    string text=Convert.ToString(item["text"]);
                    if (bounds.Width<=0 || bounds.Height<=0 || String.IsNullOrEmpty(text)) continue;
                    int line=Convert.ToInt32(item["line"]);
                    if (line<0) continue;
                    object cell;
                    item.TryGetValue("cell",out cell);
                    spans.Add(new PageTextSpan { Text=text, Before=item.ContainsKey("before") ? Convert.ToString(item["before"]) : "",
                                                Line=line, Box=bounds, Cell=ReadTextBox(cell) });
                } catch (FormatException) {} catch (InvalidCastException) {} catch (OverflowException) {}
            }
            BuildVisualRows();
            Invalidate();
        }
        static RectangleF ReadTextBox(object data) {
            var box=data as System.Collections.IList;
            if(box==null || box.Count!=4)return RectangleF.Empty;
            try {
                float x=Convert.ToSingle(box[0]), y=Convert.ToSingle(box[1]), w=Convert.ToSingle(box[2]), h=Convert.ToSingle(box[3]);
                if(Single.IsNaN(x+y+w+h) || Single.IsInfinity(x+y+w+h) || w<=0 || h<=0)return RectangleF.Empty;
                return RectangleF.Intersect(new RectangleF(0,0,1,1),new RectangleF(x,y,w,h));
            } catch (FormatException) {} catch (InvalidCastException) {} catch (OverflowException) {}
            return RectangleF.Empty;
        }
        bool SeparateColumns(int left,int right) {
            return spans[left].Cell!=spans[right].Cell || WideGap(left,right);
        }
        bool WideGap(int left,int right) {
            return (spans[right].Box.Left-spans[left].Box.Right)*(Image==null?Width:Image.Width)>
                   Math.Max(spans[left].Box.Height,spans[right].Box.Height)*(Image==null?Height:Image.Height)*2;
        }
        void BuildVisualRows() {
            visualRows.Clear();spanRows=new int[spans.Count];
            var order=new List<int>();for(int i=0;i<spans.Count;i++)order.Add(i);
            order.Sort(delegate(int a,int b){return (spans[a].Box.Top+spans[a].Box.Height/2).CompareTo(spans[b].Box.Top+spans[b].Box.Height/2);});
            float center=0,height=0;
            foreach(int i in order) {
                RectangleF box=spans[i].Box;float y=box.Top+box.Height/2;
                if(visualRows.Count==0||Math.Abs(y-center)>Math.Min(height,box.Height)*.5f) {
                    visualRows.Add(new List<int>());center=y;height=box.Height;
                }
                spanRows[i]=visualRows.Count-1;visualRows[visualRows.Count-1].Add(i);
            }
            foreach(var row in visualRows)row.Sort(delegate(int a,int b){return spans[a].Box.Left.CompareTo(spans[b].Box.Left);});
        }
        void UpdatePointerSelection() {
            pointerSelection=new List<int>();if(!HasSelection)return;
            int first=anchor,last=head;
            if(spanRows[first]>spanRows[last]||(spanRows[first]==spanRows[last]&&spans[first].Box.Left>spans[last].Box.Left)){first=head;last=anchor;}
            float left=0,right=1;
            RectangleF cell=spans[first].Cell;
            bool insideCell=!cell.IsEmpty && cell==spans[last].Cell;
            // shortcut: infer columns from visible text gaps; use cell metadata when the renderer supplies it.
            if(!insideCell && spanRows[first]!=spanRows[last]) {
                float start=Math.Min(spans[first].Box.Left,spans[last].Box.Left),end=Math.Max(spans[first].Box.Right,spans[last].Box.Right);
                for(int r=spanRows[first];r<=spanRows[last];r++) {
                    var row=visualRows[r];
                    for(int j=1;j<row.Count;j++)if(WideGap(row[j-1],row[j])) {
                        RectangleF a=spans[row[j-1]].Box,b=spans[row[j]].Box;float boundary=(a.Right+b.Left)/2;
                        if(b.Left<=start)left=Math.Max(left,boundary);
                        if(a.Right>=end)right=Math.Min(right,boundary);
                    }
                }
            }
            for(int r=spanRows[first];r<=spanRows[last];r++)foreach(int i in visualRows[r]) {
                if(insideCell && spans[i].Cell!=cell)continue;
                RectangleF box=spans[i].Box;float x=box.Left+box.Width/2;
                if(x<left||x>right)continue;
                if(r==spanRows[first]&&box.Left<spans[first].Box.Left)continue;
                if(r==spanRows[last]&&box.Left>spans[last].Box.Left)continue;
                pointerSelection.Add(i);
            }
        }
        int Nearest(Point point) {
            RectangleF image=ImageBounds;
            if (image.IsEmpty || spans.Count==0) return -1;
            double best=Double.MaxValue; int found=-1;
            RectangleF start=dragging ? ScreenBox(spans[anchor].Box,image) : RectangleF.Empty;
            bool onStartRow=point.Y>=start.Top && point.Y<start.Bottom;
            int bestPriority=-1;
            for (int i=0; i<spans.Count; i++) {
                bool hitsCell=ScreenBox(spans[i].Cell,image).Contains(point);
                int priority=hitsCell ? 2 : onStartRow && spanRows[i]==spanRows[anchor] ? 1 : 0;
                if(priority<bestPriority)continue;
                RectangleF box=ScreenBox(spans[i].Box,image);
                double dx=Math.Max(Math.Max(box.Left-point.X,0),point.X-box.Right);
                double dy=Math.Max(Math.Max(box.Top-point.Y,0),point.Y-box.Bottom);
                double distance=dx*dx+dy*dy;
                if (priority>bestPriority || distance<best) { bestPriority=priority; best=distance; found=i; }
            }
            return found;
        }
        protected override void OnMouseDown(MouseEventArgs e) {
            base.OnMouseDown(e);
            Focus();
            var viewport = Parent as Panel;
            if (Image != null && viewport != null && viewport.AutoScroll && (e.Button==MouseButtons.Middle || (e.Button==MouseButtons.Left && (panMode || panKey || spans.Count==0)))) {
                dragging=false; panning=true; panButton=e.Button;
                // The picture moves while scrolling, so use stable screen coordinates for the drag delta.
                panStart=PointToScreen(e.Location);
                panScroll=new Point(-viewport.AutoScrollPosition.X,-viewport.AutoScrollPosition.Y);
                Capture=true; Cursor=Cursors.SizeAll; return;
            }
            if (e.Button != MouseButtons.Left) return;
            ClearSelection();
            if (!ImageBounds.Contains(e.Location)) return;
            anchor=head=Nearest(e.Location);
            if (anchor<0) return;
            UpdatePointerSelection();dragStart=e.Location; dragging=true; Capture=true; Changed();
        }
        protected override void OnMouseMove(MouseEventArgs e) {
            base.OnMouseMove(e);
            if (panning) {
                var viewport=Parent as Panel;
                if (viewport==null) { CancelPan(); return; }
                Point point=PointToScreen(e.Location);
                int x=Math.Max(0,Math.Min(Math.Max(0,viewport.DisplayRectangle.Width-viewport.ClientSize.Width),panScroll.X+panStart.X-point.X));
                int y=Math.Max(0,Math.Min(Math.Max(0,viewport.DisplayRectangle.Height-viewport.ClientSize.Height),panScroll.Y+panStart.Y-point.Y));
                viewport.AutoScrollPosition=new Point(x,y);var continuous=viewport as PageViewport;if(continuous!=null)continuous.Moved(this);return;
            }
            if (dragging) {
                int next=Nearest(e.Location);
                if (next>=0 && next!=head) { head=next; UpdatePointerSelection(); Changed(); }
            } else {
                int nearest=Nearest(e.Location);
                Cursor=panMode||panKey||spans.Count==0 ? Cursors.SizeAll : nearest>=0 && ScreenBox(spans[nearest]).Contains(e.Location) ? Cursors.IBeam : Cursors.Default;
            }
        }
        protected override void OnMouseUp(MouseEventArgs e) {
            base.OnMouseUp(e);
            if (panning && e.Button==panButton) { panning=false; Capture=false; Cursor=panMode||panKey ? Cursors.SizeAll : Cursors.Default;var continuous=Parent as PageViewport;if(continuous!=null)continuous.Moved(this);return; }
            if (e.Button!=MouseButtons.Left || !dragging) return;
            head=Nearest(e.Location); dragging=false; Capture=false;
            if (Math.Abs(e.X-dragStart.X)+Math.Abs(e.Y-dragStart.Y)<3) anchor=head=-1;
            UpdatePointerSelection();
            Changed();
        }
        protected override void OnMouseCaptureChanged(EventArgs e) { base.OnMouseCaptureChanged(e); if (!Capture) { dragging=false; panning=false; Cursor=panMode||panKey ? Cursors.SizeAll : Cursors.Default; } }
        protected override void OnLostFocus(EventArgs e) { CancelPan(); base.OnLostFocus(e); }
        protected override void OnPaint(PaintEventArgs e) {
            base.OnPaint(e);
            if (!HasSelection || Image==null) return;
            var rectangles=new List<RectangleF>();
            int previous=-1;
            foreach(int i in SelectedIndices()) {
                if (previous<0 || spanRows[i]!=spanRows[previous] || SeparateColumns(previous,i)) rectangles.Add(spans[i].Box);
                else rectangles[rectangles.Count-1]=RectangleF.Union(rectangles[rectangles.Count-1],spans[i].Box);
                previous=i;
            }
            using (var attributes=new System.Drawing.Imaging.ImageAttributes()) {
                // Invert the selected image area to keep the black/white selection legible.
                attributes.SetColorMatrix(new System.Drawing.Imaging.ColorMatrix(new float[][] {
                    new float[]{-1,0,0,0,0}, new float[]{0,-1,0,0,0}, new float[]{0,0,-1,0,0},
                    new float[]{0,0,0,1,0}, new float[]{1,1,1,0,1} }));
                RectangleF image=ImageBounds;
                foreach (RectangleF box in rectangles) {
                    var target=Rectangle.Round(new RectangleF(image.X+box.X*image.Width,image.Y+box.Y*image.Height,box.Width*image.Width,box.Height*image.Height));
                    if (target.Width<=0 || target.Height<=0) continue;
                    e.Graphics.DrawImage(Image,target,box.X*Image.Width,box.Y*Image.Height,box.Width*Image.Width,box.Height*Image.Height,GraphicsUnit.Pixel,attributes);
                    e.Graphics.DrawRectangle(Pens.Black,target.X,target.Y,Math.Max(0,target.Width-1),Math.Max(0,target.Height-1));
                }
            }
        }
    }
    public class ImagePreviewWindow : Form {
        readonly Panel viewport = new Panel { Dock = DockStyle.Fill, AutoScroll = true, BackColor = Color.White };
        readonly SelectablePictureBox imageView = new SelectablePictureBox { SizeMode = PictureBoxSizeMode.Zoom, BackColor = Color.White, PanMode = true, AccessibleName = "图片预览，可滚轮缩放、左键拖动，双击还原适应窗口" };
        readonly Label hint = new Label { Dock = DockStyle.Fill, TextAlign = ContentAlignment.MiddleCenter, BackColor = Color.White, ForeColor = Color.Black };
        readonly Button copyText = new MonochromeButton { Text = "复制全部文字", AccessibleName = "复制图片文字", Width = 124, Height = 32, FlatStyle = FlatStyle.Flat, BackColor = Color.White, ForeColor = Color.Black };
        readonly Button dragToggle = new MonochromeButton { Text = "拖动图片", AccessibleName = "切换拖动图片或选择文字", Width = 96, Height = 32, FlatStyle = FlatStyle.Flat, BackColor = Color.White, ForeColor = Color.Black };
        readonly Button toMarkdown = new MonochromeButton { Text = "转为 Markdown", AccessibleName = "把当前图片转为 Markdown 源文", Width = 118, Height = 32, FlatStyle = FlatStyle.Flat, BackColor = Color.White, ForeColor = Color.Black };
        // Set by the main window for PDF pages so the export name carries the page number.
        internal string markdownName = "图片.md";
        string fullText;
        double zoom = 1;
        bool fit = true, layingOut;
        public ImagePreviewWindow(Image image, string title, object textSpans = null, string text = "") {
            Text = title + " · 图片预览";
            BackColor = Color.White; ForeColor = Color.Black;
            Font = new Font("Microsoft YaHei UI", 9);
            AutoScaleMode = AutoScaleMode.Dpi;
            StartPosition = FormStartPosition.CenterParent;
            Rectangle area = Screen.FromPoint(Cursor.Position).WorkingArea;
            Size = new Size(Math.Min(1100, area.Width), Math.Min(820, area.Height));
            MinimumSize = new Size(360, 280);
            viewport.Controls.Add(imageView);
            var tools = new FlowLayoutPanel { Dock = DockStyle.Bottom, Height = 38, BackColor = Color.White };
            var footer = new Panel { Dock = DockStyle.Bottom, Height = 86 };
            copyText.FlatAppearance.BorderSize = dragToggle.FlatAppearance.BorderSize = toMarkdown.FlatAppearance.BorderSize = 0;
            toMarkdown.Click += delegate { ConvertToMarkdown(); };
            tools.Controls.AddRange(new Control[] { copyText, dragToggle, toMarkdown });
            footer.Controls.Add(hint); footer.Controls.Add(tools);
            Controls.Add(viewport); Controls.Add(footer);
            // Own the pixels so switching files or closing the source cannot invalidate this window.
            imageView.Image = new Bitmap(image);
            SetCopyableText(textSpans, text);
            imageView.AccessibleName = "图片预览，可拖选文字后 Ctrl+C；滚轮缩放；中键或空格加左键拖动";
            copyText.Click += delegate { CopyText(); };
            dragToggle.Click += delegate { SetDragMode(!imageView.PanMode); imageView.Focus(); };
            imageView.SelectionChanged += delegate { copyText.Text = imageView.HasSelection ? "复制选中" : "复制全部文字"; };
            imageView.KeyDown += delegate(object sender, KeyEventArgs e) { if (e.KeyCode == Keys.Space) { imageView.SetPanKey(true); e.SuppressKeyPress = true; } };
            imageView.KeyUp += delegate(object sender, KeyEventArgs e) { if (e.KeyCode == Keys.Space) { imageView.SetPanKey(false); e.SuppressKeyPress = true; } };
            viewport.Resize += delegate { LayoutImage(); };
            MouseEventHandler wheel = delegate(object sender, MouseEventArgs e) {
                var handled = e as HandledMouseEventArgs; if (handled != null) handled.Handled = true;
                if (e.Delta == 0) return;
                Point anchor = sender == imageView ? viewport.PointToClient(imageView.PointToScreen(e.Location)) : e.Location;
                ZoomImage(zoom * Math.Pow(1.25, e.Delta / 120.0), anchor);
            };
            imageView.MouseWheel += wheel; imageView.ZoomWheel += wheel; viewport.MouseWheel += wheel;
            imageView.MouseDoubleClick += delegate(object sender, MouseEventArgs e) { if (e.Button == MouseButtons.Left) FitImage(); };
            Deactivate += delegate { imageView.CancelPan(); };
            Shown += delegate { LayoutImage(); imageView.Focus(); };
        }
        void SetCopyableText(object textSpans, string text) {
            imageView.SetTextLayer(textSpans);
            fullText = String.IsNullOrEmpty(text) ? imageView.SearchableText : text;
            copyText.Enabled = !String.IsNullOrWhiteSpace(fullText);
            dragToggle.Enabled = imageView.TextLayer.Count > 0;
            SetDragMode(!dragToggle.Enabled);
        }
        internal void ConvertToMarkdown() {
            if (imageView.Image == null) return;
            Bitmap pixels;
            try { pixels = new Bitmap(imageView.Image); }
            catch (Exception) { hint.Text = "原图暂时无法读取，请重新打开预览后重试。"; return; }
            using (pixels)
            using (var window = new MarkdownWindow(pixels, Text.Replace(" · 图片预览", ""), markdownName,
                delegate(CancellationToken token) { return Task.Run(() => LocalPreviewWorker.ConvertScreenshot(pixels, token)); })) {
                window.ShowDialog(this);
            }
        }
        void SetDragMode(bool enabled) {
            imageView.CancelPan(); imageView.PanMode = enabled;
            dragToggle.BackColor = enabled ? Color.Black : Color.White;
            dragToggle.ForeColor = enabled ? Color.White : Color.Black;
        }
        string TextToCopy() { return imageView.HasSelection ? imageView.SelectedText : fullText; }
        void CopyText() {
            string text = TextToCopy();
            if (String.IsNullOrWhiteSpace(text)) return;
            try { Clipboard.SetText(text); copyText.Text = "已复制"; }
            catch (System.Runtime.InteropServices.ExternalException) { hint.Text = "剪贴板暂时无法访问，请重试。"; }
        }
        void FitImage() { imageView.CancelPan(); fit = true; LayoutImage(); }
        void LayoutImage() {
            if (layingOut || IsDisposed || imageView.Image == null) return;
            layingOut = true;
            try {
                if (fit) {
                    viewport.AutoScrollMinSize = Size.Empty;
                    viewport.AutoScroll = false;
                    viewport.AutoScrollPosition = Point.Empty;
                    int width = viewport.ClientSize.Width;
                    int height = viewport.ClientSize.Height;
                    zoom = Math.Min(16, Math.Min((double)Math.Max(1, width - 2) / imageView.Image.Width, (double)Math.Max(1, height - 2) / imageView.Image.Height));
                } else viewport.AutoScroll = true;
                Size size = new Size(Math.Max(1, (int)Math.Round(imageView.Image.Width * zoom)), Math.Max(1, (int)Math.Round(imageView.Image.Height * zoom)));
                if (!fit) viewport.AutoScrollMinSize = size;
                imageView.Size = size;
                Point scroll = viewport.AutoScrollPosition;
                imageView.Location = new Point(Math.Max(0, (viewport.ClientSize.Width - size.Width) / 2) + scroll.X, Math.Max(0, (viewport.ClientSize.Height - size.Height) / 2) + scroll.Y);
                UpdateHint();
            } finally { layingOut = false; }
        }
        void UpdateHint() {
            hint.Text = Math.Round(zoom * 100) + "% · " + (copyText.Enabled ? "拖选文字后 Ctrl+C 复制" : "暂无可复制文字") + "\r\n滚轮缩放 · 空格/中键拖动 · 0 还原 · Esc 关闭";
        }
        void ZoomImage(double scale, Point anchor) {
            imageView.CancelPan();
            double x = (double)(anchor.X - imageView.Left) / Math.Max(1, imageView.Width);
            double y = (double)(anchor.Y - imageView.Top) / Math.Max(1, imageView.Height);
            fit = false; zoom = Math.Max(.01, Math.Min(16, scale));
            viewport.AutoScrollPosition = Point.Empty;
            LayoutImage();
            viewport.AutoScrollPosition = new Point(Math.Max(0, (int)Math.Round(x * imageView.Width - anchor.X)), Math.Max(0, (int)Math.Round(y * imageView.Height - anchor.Y)));
        }
        protected override bool ProcessCmdKey(ref Message message, Keys keyData) {
            if (keyData == Keys.Escape) { Close(); return true; }
            if (keyData == (Keys.Control | Keys.C)) { CopyText(); return true; }
            if (keyData == (Keys.Control | Keys.A)) { SetDragMode(false); imageView.SelectAllText(); return true; }
            if (keyData == Keys.D0 || keyData == Keys.NumPad0) { FitImage(); return true; }
            return base.ProcessCmdKey(ref message, keyData);
        }
        protected override void Dispose(bool disposing) {
            if (disposing && imageView.Image != null) {
                Image image = imageView.Image; imageView.Image = null; image.Dispose();
            }
            base.Dispose(disposing);
        }
    }
    public class MarkdownWindow : Form {
        readonly SelectablePictureBox preview = new SelectablePictureBox { SizeMode = PictureBoxSizeMode.Zoom, BackColor = Color.White, AccessibleName = "转换原图" };
        readonly Panel imageHost = new Panel { Dock = DockStyle.Fill, BackColor = Color.White, AutoScroll = true };
        readonly TextBox editing = new TextBox { Multiline = true, Dock = DockStyle.Fill, ScrollBars = ScrollBars.Both, WordWrap = false, AcceptsReturn = true, AcceptsTab = true, BackColor = Color.White, ForeColor = Color.Black, BorderStyle = BorderStyle.None };
        readonly Label status = new Label { Dock = DockStyle.Bottom, Height = 46, TextAlign = ContentAlignment.MiddleLeft, BackColor = Color.White, ForeColor = Color.Black };
        readonly Button copySource = new MonochromeButton { Text = "复制 Markdown", Width = 120, Height = 32, FlatStyle = FlatStyle.Flat, FlatAppearance = { BorderSize = 0 } };
        readonly Button exportSource = new MonochromeButton { Text = "导出 .md", Width = 96, Height = 32, FlatStyle = FlatStyle.Flat, FlatAppearance = { BorderSize = 0 } };
        readonly Button retry = new MonochromeButton { Text = "重新转换", Width = 96, Height = 32, FlatStyle = FlatStyle.Flat, FlatAppearance = { BorderSize = 0 } };
        readonly string defaultName;
        readonly Func<CancellationToken, Task<Dictionary<string, object>>> converter;
        readonly IDisposable ownedSource;
        CancellationTokenSource running;
        bool busy, blocked, closingWindow;
        string lastProblem = "";
        string conversionStatus = "";
        int formulaError = -1;
        static readonly System.Text.RegularExpressions.Regex formulaTokens =
            new System.Text.RegularExpressions.Regex(@"\\[\\${}]|\$\$|[${}]");

        // The same window serves screenshots and file previews: only the converter differs.
        public MarkdownWindow(Image image, string title, string suggestedName, Func<CancellationToken, Task<Dictionary<string, object>>> convert, IDisposable owned = null) {
            defaultName = suggestedName; converter = convert; ownedSource = owned;
            Text = title + " · 转为 Markdown";
            BackColor = Color.White; ForeColor = Color.Black;
            Font = new Font("Microsoft YaHei UI", 9);
            AutoScaleMode = AutoScaleMode.Dpi;
            StartPosition = FormStartPosition.CenterParent;
            Rectangle area = Screen.FromPoint(Cursor.Position).WorkingArea;
            Size = new Size(Math.Min(1180, area.Width), Math.Min(860, area.Height));
            MinimumSize = new Size(420, 320);
            imageHost.Controls.Add(preview);
            var tools = new FlowLayoutPanel { Dock = DockStyle.Bottom, Height = 40, BackColor = Color.White, Padding = new Padding(4, 4, 4, 4) };
            tools.Controls.AddRange(new Control[] { copySource, exportSource, retry });
            var split = new SplitContainer { Dock = DockStyle.Fill, Orientation = Orientation.Vertical, SplitterDistance = Math.Max(160, Width / 2), BackColor = Color.White };
            editing.BackColor = Color.White; editing.ForeColor = Color.Black;
            try { editing.Font = new Font("Consolas", 10); } catch (ArgumentException) { }
            split.Panel1.Controls.Add(imageHost);
            split.Panel2.Controls.Add(editing);
            Controls.Add(split); Controls.Add(tools); Controls.Add(status);
            copySource.Click += delegate { CopySource(); };
            exportSource.Click += delegate { ExportSource(); };
            retry.Click += delegate { StartConversion(); };
            preview.Image = new Bitmap(image);
            editing.TextChanged += delegate { UpdateButtons(); };
            Shown += delegate { StartConversion(); };
        }

        internal void StartConversion() {
            if (busy) return;
            busy = true; blocked = false; lastProblem = ""; formulaError = -1;
            copySource.Enabled = exportSource.Enabled = retry.Enabled = false;
            status.Text = "正在转换 Markdown…";
            var cancellation = new CancellationTokenSource(); running = cancellation;
            Task<Dictionary<string, object>> work;
            try { work = converter(cancellation.Token); }
            catch (Exception error) { Finish(null, error); return; }
            work.ContinueWith(delegate(Task<Dictionary<string, object>> task) {
                if (closingWindow || IsDisposed) return;
                try {
                    BeginInvoke(new MethodInvoker(delegate {
                        if (closingWindow || IsDisposed) return;
                        Finish(task.IsFaulted || task.IsCanceled ? null : task.Result, task.IsFaulted ? task.Exception.GetBaseException() : null);
                    }));
                } catch (InvalidOperationException) { }
            }, TaskScheduler.Default);
        }

        void Finish(Dictionary<string, object> result, Exception error) {
            busy = false;
            if (running != null) { running.Dispose(); running = null; }
            if (error != null) {
                blocked = true;
                status.Text = (error is TimeoutException ? "转换超时，请缩小范围后重试。" : "转换失败，请检查本地组件后重试。") + " 可继续查看原图。";
            } else if (result == null || result.ContainsKey("error")) {
                blocked = true;
                status.Text = result != null && result.ContainsKey("error") ? Convert.ToString(result["error"]) : "转换没有返回结果，请重试。";
            } else {
                string source = result.ContainsKey("markdown") ? Convert.ToString(result["markdown"]) : "";
                blocked = result.ContainsKey("markdown_complete") && !Convert.ToBoolean(result["markdown_complete"]);
                if (!String.IsNullOrEmpty(source)) editing.Text = source.Replace("\r\n", "\n");
                status.Text = Describe(result, source);
            }
            conversionStatus = status.Text;
            UpdateButtons();
        }

        // Match the formula tokens understood by markdown_preview.py.
        static int InvalidFormulaOffset(string source) {
            string delimiter = "";
            int start = -1, depth = 0;
            foreach (System.Text.RegularExpressions.Match match in formulaTokens.Matches(source)) {
                string token = match.Value;
                if (token[0] == '\\') continue;
                if (token[0] == '$') {
                    if (start < 0) { start = match.Index; delimiter = token; }
                    else if (delimiter != token || depth != 0) return start;
                    else start = -1;
                } else if (start >= 0) {
                    depth += token[0] == '{' ? 1 : -1;
                    if (depth < 0) return start;
                }
            }
            return start;
        }

        // Copy and export follow the same text, so both unlock together.
        void UpdateButtons() {
            bool ready = !busy && !blocked && !String.IsNullOrWhiteSpace(editing.Text);
            int previousError = formulaError;
            formulaError = ready ? InvalidFormulaOffset(editing.Text) : -1;
            if (formulaError >= 0)
                status.Text = "未完成：第 " + (editing.GetLineFromCharIndex(formulaError) + 1) + " 行的公式定界符或花括号不匹配。";
            else if (previousError >= 0 && !busy && !blocked)
                status.Text = conversionStatus;
            copySource.Enabled = ready && formulaError < 0;
            exportSource.Enabled = copySource.Enabled;
            retry.Enabled = !busy;
        }

        string Describe(Dictionary<string, object> result, string source) {
            var problems = new List<string>();
            if (result.ContainsKey("markdown_blocking")) foreach (object item in (System.Collections.IEnumerable)result["markdown_blocking"]) problems.Add(Convert.ToString(item));
            if (result.ContainsKey("markdown_problems")) foreach (object item in (System.Collections.IEnumerable)result["markdown_problems"]) problems.Add(Convert.ToString(item));
            lastProblem = problems.Count == 0 ? "" : String.Join(" ", problems.ToArray());
            string shape = "";
            try {
                int figures = Convert.ToInt32(result["markdown_figures"]), tables = Convert.ToInt32(result["markdown_tables"]);
                if (figures > 0 || tables > 0) shape = "（" + tables + " 个表格，" + figures + " 处插图占位）";
            } catch (Exception) { }
            if (String.IsNullOrWhiteSpace(source)) return "没有可输出的内容。" + (lastProblem.Length > 0 ? " " + lastProblem : "");
            if (blocked) return "转换未完成，已保留可审阅的源文，补齐后才能复制和导出。" + (lastProblem.Length > 0 ? " " + lastProblem : "");
            return (lastProblem.Length > 0 ? lastProblem : "转换完成，可对照原图校正后复制或导出。") + shape;
        }

        bool Ready(string report) {
            if (busy) { status.Text = "正在转换，请稍候。"; return false; }
            if (String.IsNullOrWhiteSpace(editing.Text)) { status.Text = "还没有可用的 Markdown 源文。"; return false; }
            if (blocked) { status.Text = "转换未完成，请重新转换后再" + report + "。"; return false; }
            return formulaError < 0;
        }

        internal bool CopySource() {
            if (!Ready("复制")) return false;
            try { Clipboard.SetText(editing.Text); status.Text = "Markdown 已复制到剪贴板。"; return true; }
            catch (System.Runtime.InteropServices.ExternalException) { status.Text = "剪贴板暂时无法访问，请重试。"; return false; }
        }

        internal bool SaveSource(string path, out string error) {
            error = null;
            if (!Ready("导出")) { error = status.Text; return false; }
            if (String.IsNullOrEmpty(path)) { error = "没有选择文件"; return false; }
            try {
                // UTF-8 without a BOM and LF endings, so the copied and saved sources stay identical.
                string source = editing.Text.Replace("\r\n", "\n");
                File.WriteAllText(path, source, new UTF8Encoding(false));
                return true;
            } catch (Exception e) { error = e.Message; return false; }
        }

        void ExportSource() {
            if (!Ready("导出")) return;
            using (var dialog = new SaveFileDialog()) {
                dialog.Title = "导出 Markdown";
                dialog.Filter = "Markdown 源文 (*.md)|*.md|所有文件 (*.*)|*.*";
                dialog.DefaultExt = "md";
                dialog.AddExtension = true;
                dialog.OverwritePrompt = true;
                dialog.FileName = defaultName;
                if (dialog.ShowDialog(this) != DialogResult.OK) { status.Text = "已取消导出，源文和编辑内容仍然保留。"; return; }
                string error;
                if (SaveSource(dialog.FileName, out error)) status.Text = "已导出：" + Path.GetFileName(dialog.FileName);
                else status.Text = "导出失败：" + error + "，可以重新导出。";
            }
        }

        internal string SourceText { get { return editing.Text; } }
        internal bool Busy { get { return busy; } }
        internal string StatusText { get { return status.Text; } }

        protected override bool ProcessCmdKey(ref Message message, Keys keyData) {
            if (keyData == Keys.Escape) { Close(); return true; }
            if (keyData == (Keys.Control | Keys.S)) { ExportSource(); return true; }
            return base.ProcessCmdKey(ref message, keyData);
        }

        protected override void OnFormClosing(FormClosingEventArgs e) {
            closingWindow = true;
            if (running != null) { try { running.Cancel(); } catch (ObjectDisposedException) { } }
            base.OnFormClosing(e);
        }

        protected override void Dispose(bool disposing) {
            if (disposing) {
                if (preview.Image != null) { Image image = preview.Image; preview.Image = null; image.Dispose(); }
                // The conversion reads this copy, so it must outlive the window.
                if (ownedSource != null) ownedSource.Dispose();
            }
            base.Dispose(disposing);
        }
    }

    sealed class PinnedScreenshotWindow : Form {
        const int BorderWidth = 1, ActionHeight = 24, CloseWidth = 24, MinOcrWidth = 32, MaxOcrWidth = 84;
        readonly SelectablePictureBox picture = new PinPicture {
            Name = "pinnedPicture", Dock = DockStyle.Fill, SizeMode = PictureBoxSizeMode.Zoom, BackColor = Color.Black
        };
        readonly Button recognize = CreateAction("recognizePinnedText", "识别文字");
        readonly Button close = CreateAction("closePinnedCapture", "×");
        readonly ToolTip actionTip = new ToolTip();
        CancellationTokenSource pendingRecognition;
        string fullText, recognitionLabel, compactRecognitionLabel;
        internal Func<Image, CancellationToken, Dictionary<string, object>> ScreenshotOcr = LocalPreviewWorker.ReadScreenshot;

        PinnedScreenshotWindow(Bitmap image, Point location, Dictionary<string, object> recognition) {
            Text = "置顶截图";
            FormBorderStyle = FormBorderStyle.None;
            StartPosition = FormStartPosition.Manual;
            ShowInTaskbar = false;
            TopMost = true;
            BackColor = Color.FromArgb(222, 226, 232);
            Padding = new Padding(BorderWidth);
            MinimumSize = new Size(2 * BorderWidth + CloseWidth + MinOcrWidth + 1, 2 * BorderWidth + ActionHeight);
            picture.AccessibleName = "置顶截图，可选文字，中键拖动，滚轮缩放";
            Controls.Add(close);
            Controls.Add(recognize);
            Controls.Add(picture);
            Resize += delegate { LayoutActions(); };
            SetRecognitionAction("识别文字", "识别", "识别文字（Ctrl+R）");
            ResizeImage(image, location, 1);
            recognize.Click += RecognizeText;
            close.AccessibleName = "关闭置顶截图";
            close.Click += delegate { Close(); };
            actionTip.SetToolTip(close, "关闭置顶截图（Esc）");
            picture.MouseWheel += ResizeOnWheel;
            picture.ZoomWheel += ResizeOnWheel;
            picture.Image = image;
            if (recognition != null) SetRecognition(recognition);
        }

        static Button CreateAction(string name, string text) {
            var button = new Button {
                Name = name, Text = text, FlatStyle = FlatStyle.Flat, UseVisualStyleBackColor = false,
                ForeColor = Color.FromArgb(249, 250, 252), BackColor = Color.FromArgb(58, 63, 71),
                Cursor = Cursors.Hand
            };
            button.FlatAppearance.BorderSize = 0;
            button.FlatAppearance.MouseOverBackColor = Color.FromArgb(78, 86, 97);
            return button;
        }

        void LayoutActions() {
            close.SetBounds(ClientSize.Width - BorderWidth - CloseWidth, BorderWidth, CloseWidth, ActionHeight);
            int width = Math.Min(MaxOcrWidth, close.Left - BorderWidth - 1);
            recognize.SetBounds(close.Left - width - 1, BorderWidth, width, ActionHeight);
            recognize.Text = width >= TextRenderer.MeasureText(recognitionLabel, recognize.Font).Width + 6
                ? recognitionLabel : compactRecognitionLabel;
        }

        void SetRecognitionAction(string label, string compactLabel, string help) {
            recognitionLabel = label;
            compactRecognitionLabel = compactLabel;
            recognize.AccessibleName = label;
            actionTip.SetToolTip(recognize, help);
            LayoutActions();
        }

        internal static PinnedScreenshotWindow ShowCapture(Bitmap image, Point location, Dictionary<string, object> recognition = null) {
            PinnedScreenshotWindow window = null;
            try {
                using (new DpiAwarenessScope()) {
                    window = new PinnedScreenshotWindow(image, location, recognition);
                    window.Show();
                }
                return window;
            } catch {
                if (window == null) image.Dispose();
                else window.Dispose();
                throw;
            }
        }

        protected override bool ShowWithoutActivation { get { return true; } }

        void ResizeImage(Image image, Point location, double scale) {
            Rectangle area = Screen.FromPoint(location).WorkingArea;
            scale = Math.Min(scale, Math.Min((double)(area.Width - Padding.Horizontal) / image.Width,
                                             (double)(area.Height - Padding.Vertical) / image.Height));
            int width = Math.Max(1, (int)Math.Round(image.Width * scale)), height = Math.Max(1, (int)Math.Round(image.Height * scale));
            ClientSize = new Size(Math.Max(MinimumSize.Width, width + Padding.Horizontal),
                                  Math.Max(MinimumSize.Height, height + Padding.Vertical));
            Location = new Point(Math.Max(area.Left, Math.Min(location.X, area.Right - Width)),
                                 Math.Max(area.Top, Math.Min(location.Y, area.Bottom - Height)));
        }

        void ResizeOnWheel(object sender, MouseEventArgs e) {
            var image = picture.Image;
            double currentScale = Math.Min((double)picture.Width / image.Width, (double)picture.Height / image.Height);
            double scale = Math.Max(0.05, currentScale * Math.Pow(1.2, e.Delta / 120.0));
            ResizeImage(image, Location, scale);
        }

        async void RecognizeText(object sender, EventArgs e) {
            if (pendingRecognition != null || IsDisposed) return;
            using (var request = new CancellationTokenSource()) {
                pendingRecognition = request;
                SetRecognitionAction("识别中…", "…", "正在识别截图文字");
                recognize.Enabled = false;
                picture.UseWaitCursor = true;
                try {
                    Dictionary<string, object> result;
                    using (var pixels = new Bitmap(picture.Image))
                        result = await Task.Run(() => ScreenshotOcr(pixels, request.Token));
                    if (!request.IsCancellationRequested) SetRecognition(result);
                } catch (Exception error) {
                    if (!request.IsCancellationRequested) {
                        string message = error is TimeoutException ? "识别超时" : "识别失败";
                        SetRecognitionAction(message, "重试", message + "，点击重试");
                    }
                } finally {
                    pendingRecognition = null;
                    if (!request.IsCancellationRequested) {
                        recognize.Enabled = true;
                        picture.UseWaitCursor = false;
                    }
                }
            }
        }

        void SetRecognition(Dictionary<string, object> result) {
            picture.SetTextLayer(result["spans"]);
            fullText = Convert.ToString(result["text"]);
            if (String.IsNullOrWhiteSpace(fullText)) fullText = picture.SearchableText;
            if (String.IsNullOrWhiteSpace(fullText))
                SetRecognitionAction("未识别到文字", "重试", "未识别到文字，点击重试");
            else
                SetRecognitionAction("识别文字", "识别", "重新识别文字（Ctrl+R）");
        }

        internal string TextToCopy() { return picture.HasSelection ? picture.SelectedText : fullText; }
        void CopyText() {
            string text = TextToCopy();
            if (String.IsNullOrWhiteSpace(text)) return;
            try { Clipboard.SetText(text); }
            catch (System.Runtime.InteropServices.ExternalException) { actionTip.Show("剪贴板暂不可用，请重试", recognize, 2000); }
        }

        protected override bool ProcessCmdKey(ref Message message, Keys keyData) {
            if (keyData == Keys.Escape) { Close(); return true; }
            if (keyData == (Keys.Control | Keys.R)) { RecognizeText(this, EventArgs.Empty); return true; }
            if (keyData == (Keys.Control | Keys.A)) { picture.SelectAllText(); return true; }
            if (keyData == (Keys.Control | Keys.C)) { CopyText(); return true; }
            return base.ProcessCmdKey(ref message, keyData);
        }

        protected override void Dispose(bool disposing) {
            if (disposing && !IsDisposed) {
                if (pendingRecognition != null) pendingRecognition.Cancel();
                actionTip.Dispose();
                if (picture.Image != null) {
                    Image image = picture.Image;
                    picture.Image = null;
                    image.Dispose();
                }
            }
            base.Dispose(disposing);
        }

        sealed class PinPicture : SelectablePictureBox {
            Point moveStart, windowStart;
            MouseButtons moveButton;

            protected override void OnMouseDown(MouseEventArgs e) {
                if (e.Button != MouseButtons.Middle && (e.Button != MouseButtons.Left || TextLayer.Count != 0)) {
                    base.OnMouseDown(e);
                    return;
                }
                Focus();
                moveStart = PointToScreen(e.Location);
                windowStart = Parent.Location;
                moveButton = e.Button;
                Capture = true;
                Cursor = Cursors.SizeAll;
            }

            protected override void OnMouseMove(MouseEventArgs e) {
                if (moveButton == MouseButtons.None) { base.OnMouseMove(e); return; }
                Point pointer = PointToScreen(e.Location);
                Parent.Location = new Point(windowStart.X + pointer.X - moveStart.X, windowStart.Y + pointer.Y - moveStart.Y);
            }

            protected override void OnMouseUp(MouseEventArgs e) {
                if (moveButton != MouseButtons.None && e.Button == moveButton) Capture = false;
                else base.OnMouseUp(e);
            }

            protected override void OnMouseCaptureChanged(EventArgs e) {
                if (!Capture) moveButton = MouseButtons.None;
                base.OnMouseCaptureChanged(e);
            }
        }
    }
    public class ReflowDocument {
        class Block {
            public string Kind, Text, PictureHex;
            public int Size, Width, Height;
            public List<List<string>> Rows = new List<List<string>>();
        }
        readonly List<Block> blocks = new List<Block>();
        static string Escape(string text) {
            var escaped = new StringBuilder();
            foreach(char c in text ?? "") {
                if(c=='\\' || c=='{' || c=='}') escaped.Append('\\').Append(c);
                else if(c=='\n') escaped.Append(@"\line ");
                else if(c=='\r') {}
                else if(c=='\t') escaped.Append(@"\tab ");
                else if(c>127) escaped.Append(@"\u").Append((int)(short)c).Append('?');
                else escaped.Append(c);
            }
            return escaped.ToString();
        }
        public ReflowDocument(object data, Image page) {
            var rows=data as System.Collections.IEnumerable;
            if(rows==null)return;
            foreach(object row in rows) {
                var item=row as Dictionary<string,object>;
                if(item==null || !item.ContainsKey("kind"))continue;
                var block=new Block {Kind=Convert.ToString(item["kind"]),Text=item.ContainsKey("text")?Convert.ToString(item["text"]):"",Size=item.ContainsKey("size")?Math.Max(10,Math.Min(34,Convert.ToInt32(item["size"]))):11};
                if(block.Kind=="image" && page!=null && item.ContainsKey("box")) {
                    var box=item["box"] as System.Collections.IList;
                    if(box==null || box.Count!=4)continue;
                    float x=Convert.ToSingle(box[0]),y=Convert.ToSingle(box[1]),w=Convert.ToSingle(box[2]),h=Convert.ToSingle(box[3]);
                    if(Single.IsNaN(x+y+w+h) || Single.IsInfinity(x+y+w+h))continue;
                    Rectangle crop=Rectangle.Intersect(new Rectangle(Point.Empty,page.Size),Rectangle.Round(new RectangleF(x*page.Width,y*page.Height,w*page.Width,h*page.Height)));
                    if(crop.Width<=0 || crop.Height<=0)continue;
                    double ratio=Math.Min(1,1000.0/Math.Max(crop.Width,crop.Height));
                    block.Width=Math.Max(1,(int)(crop.Width*ratio));block.Height=Math.Max(1,(int)(crop.Height*ratio));
                    using(var image=new Bitmap(block.Width,block.Height,System.Drawing.Imaging.PixelFormat.Format24bppRgb)) {
                        using(var graphics=Graphics.FromImage(image)) {graphics.Clear(Color.White);graphics.DrawImage(page,new Rectangle(0,0,image.Width,image.Height),crop,GraphicsUnit.Pixel);}
                        using(var stream=new MemoryStream()){image.Save(stream,System.Drawing.Imaging.ImageFormat.Bmp);var bytes=stream.ToArray();block.PictureHex=BitConverter.ToString(bytes,14).Replace("-","");}
                    }
                }
                if(block.Kind=="table" && item.ContainsKey("rows")) {
                    var table=item["rows"] as System.Collections.IEnumerable;
                    if(table!=null)foreach(object record in table){
                        var cells=record as System.Collections.IEnumerable;var values=new List<string>();
                        if(cells!=null)foreach(object cell in cells)values.Add(Convert.ToString(cell));
                        if(values.Count>0)block.Rows.Add(values);
                    }
                }
                blocks.Add(block);
            }
        }
        public bool HasContent { get { return blocks.Count>0; } }
        public string Build(int widthTwips) {
            widthTwips=Math.Max(1800,widthTwips);
            var rtf=new StringBuilder(@"{\rtf1\ansi\deff0{\fonttbl{\f0 Microsoft YaHei UI;}}\viewkind4\uc1\f0\fs22 ");
            foreach(var block in blocks) {
                if(block.Kind=="image" && !String.IsNullOrEmpty(block.PictureHex)) {
                    int width=Math.Min(widthTwips,block.Width*15),height=Math.Max(1,(int)((double)width*block.Height/block.Width));
                    rtf.Append(@"\pard\qc\sa160 {\pict\dibitmap0\wbmbitspixel24\wbmplanes1\wbmwidthbytes"+(((block.Width*3+3)/4)*4)+@"\picw").Append(block.Width).Append(@"\pich").Append(block.Height).Append(@"\picwgoal").Append(width).Append(@"\pichgoal").Append(height).Append(' ').Append(block.PictureHex).Append(@"}\par ");
                } else if(block.Kind=="table") {
                    int columns=0;foreach(var row in block.Rows)columns=Math.Max(columns,row.Count);
                    columns=Math.Min(12,columns);if(columns==0)continue;
                    for(int row=0;row<block.Rows.Count;row++) {
                        rtf.Append(@"\trowd\trgaph90\trleft0 ");
                        for(int col=1;col<=columns;col++)rtf.Append(@"\clbrdrt\brdrs\brdrw10\clbrdrl\brdrs\brdrw10\clbrdrb\brdrs\brdrw10\clbrdrr\brdrs\brdrw10\cellx").Append(widthTwips*col/columns);
                        for(int col=0;col<columns;col++)rtf.Append(@"\pard\intbl\ql\fs20 ").Append(row==0?@"\b ":@"\b0 ").Append(Escape(col<block.Rows[row].Count?block.Rows[row][col]:"")).Append(@"\cell ");
                        rtf.Append(@"\row ");
                    }
                    rtf.Append(@"\pard\b0\fs22\sa120\par ");
                } else if(!String.IsNullOrWhiteSpace(block.Text)) {
                    rtf.Append(block.Kind=="heading"?@"\pard\ql\sb160\sa120\b ":@"\pard\qj\sa140\b0 ");
                    rtf.Append(@"\fs").Append(block.Size*2).Append(' ').Append(Escape(block.Text)).Append(@"\par ");
                }
            }
            return rtf.Append('}').ToString();
        }
    }
    public class CachedPreview {
        public int Version = 1, Page;
        public string Path, SavedUtc, Text, Details, Stats, CodeMetadata;
        public bool FixedColumns;
        public Dictionary<string,object> Result;
    }
    public class PreviewCache {
        public const int MaxEntries = 16;
        public const long MaxBytes = 64L * 1024 * 1024, MaxEntryBytes = 16L * 1024 * 1024;
        readonly string directory;
        public PreviewCache() : this(System.IO.Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"FileLens\PreviewCache")) {}
        public PreviewCache(string directory) { this.directory = directory; }
        string CachePath(string path, int page) {
            using (var hash = System.Security.Cryptography.SHA256.Create())
                return System.IO.Path.Combine(directory, BitConverter.ToString(hash.ComputeHash(Encoding.UTF8.GetBytes(System.IO.Path.GetFullPath(path).ToUpperInvariant()+"|"+page))).Replace("-", "")+".json");
        }
        static JavaScriptSerializer Serializer() { return new JavaScriptSerializer { MaxJsonLength = 20 * 1024 * 1024 }; }
        public CachedPreview Get(string path, int page) {
            try {
                string file = CachePath(path,page);
                var info = new FileInfo(file);
                if (!info.Exists || info.Length > MaxEntryBytes || (info.Attributes & FileAttributes.ReparsePoint) != 0) return null;
                var item = Serializer().Deserialize<CachedPreview>(File.ReadAllText(file,Encoding.UTF8));
                DateTime saved;
                if (item == null || item.Version != 1 || item.Page != page || !String.Equals(item.Path,System.IO.Path.GetFullPath(path),StringComparison.OrdinalIgnoreCase) ||
                    !DateTime.TryParse(item.SavedUtc,System.Globalization.CultureInfo.InvariantCulture,System.Globalization.DateTimeStyles.RoundtripKind,out saved) ||
                    saved.ToUniversalTime() > DateTime.UtcNow.AddMinutes(5) || item.Text == null) return null;
                if (saved.ToUniversalTime() < DateTime.UtcNow.AddHours(-24)) { File.Delete(file); return null; }
                return item;
            } catch (IOException) {} catch (UnauthorizedAccessException) {} catch (ArgumentException) {} catch (InvalidOperationException) {} catch (System.Security.SecurityException) {}
            return null;
        }
        public void Save(CachedPreview item) {
            string staging = null;
            try {
                Directory.CreateDirectory(directory);
                byte[] data = Encoding.UTF8.GetBytes(Serializer().Serialize(item));
                if (data.Length > MaxEntryBytes) return;
                string file = CachePath(item.Path,item.Page);
                staging = System.IO.Path.Combine(directory,Guid.NewGuid().ToString("N")+".pending");
                File.WriteAllBytes(staging,data);
                if (File.Exists(file)) File.Replace(staging,file,null); else File.Move(staging,file);
                staging = null;
                var files = new List<FileInfo>(new DirectoryInfo(directory).GetFiles("*.json"));
                files.Sort(delegate(FileInfo a,FileInfo b) {return b.LastWriteTimeUtc.CompareTo(a.LastWriteTimeUtc);});
                long total = 0;
                for(int i=0;i<files.Count;i++) {
                    total += files[i].Length;
                    if (i >= MaxEntries || total > MaxBytes || files[i].LastWriteTimeUtc < DateTime.UtcNow.AddHours(-24)) files[i].Delete();
                }
            } catch (IOException) {} catch (UnauthorizedAccessException) {} catch (ArgumentException) {} catch (InvalidOperationException) {} catch (System.Security.SecurityException) {}
            finally { if (staging != null) try { File.Delete(staging); } catch (IOException) {} catch (UnauthorizedAccessException) {} }
        }
    }
    public class MainWindow : Form {
        const int Limit = 5 * 1024 * 1024;
        const int CodeLineLimit = 100000;
        const int MaxRetries = 3;
        readonly PreviewCache previewCache;
        Timer retryTimer = new Timer { Interval = 1000 };
        int retryAttempts, retryPage;
        bool showingCached, sourceIsText;
        string fallbackText = "";
        bool fallbackFixed, hexAvailable, hexExpanded;
        string previewNotice="";
        string codeMetadata;
        bool codeDecodeFailed, codeHighContrast;
        CancellationTokenSource codeHighlightRequest;
        Label codeHighlightNotice;
        Button hexToggle,panToggle;
        Label cacheBanner = new Label { Dock = DockStyle.Top, Height = 48, Visible = false, AutoEllipsis = true };
        RichTextBox details = new RichTextBox { ReadOnly = true, BorderStyle = BorderStyle.None, DetectUrls = false, ScrollBars = RichTextBoxScrollBars.Vertical, BackColor = Color.White };
        Button copyDiagnostics;
        readonly PreviewTextBox preview = new PreviewTextBox();
        readonly CodeLineNumbers codeLineNumbers;
        readonly Font readingFont = new Font("Microsoft YaHei UI", 11), columnsFont = new Font("Consolas", 11);
        SelectablePictureBox picture = new SelectablePictureBox();
        readonly ToolTip imageTip = new ToolTip();
        PageViewport pageViewport = new PageViewport { Dock = DockStyle.Fill, AutoScroll = true, Visible = false };
        FlowLayoutPanel zoomTools = new FlowLayoutPanel { Dock = DockStyle.Top, AutoSize=true, AutoSizeMode=AutoSizeMode.GrowAndShrink, MinimumSize=new Size(0,38), WrapContents=true, Visible = false };
        Label zoomLabel = new Label { AutoSize = true, Margin = new Padding(8, 8, 8, 0) };
        class PreviewJob {
            public Task<Dictionary<string,object>> Work;
            public string RenderedUtc;
        }
        sealed class ClipItem {
            public Bitmap Image;
            public string Source, Name;
            public DateTime Time;
        }
        sealed class ImageTab {
            public string Path;
            public ClipItem Clip;
            public Button Button, Close;
            public string CachedVersion, CachedAt;
        }
        readonly List<ImageTab> openImages = new List<ImageTab>();
        readonly FlowLayoutPanel imageTabs = new FlowLayoutPanel {
            Name = "imageTabs", AccessibleName = "已打开的图片", Dock = DockStyle.Top,
            Height = 50, WrapContents = false, AutoScroll = true, Visible = false
        };
        ImageTab activeImageTab;
        readonly Dictionary<int,PreviewJob> pageJobs=new Dictionary<int,PreviewJob>();
        readonly List<int> pageJobOrder=new List<int>();
        string pageJobsVersion;
        Task pendingPrefetch;
        double pageZoom = 1;
        double wheelPixels;

        bool fitPage = true, fitWidth, layingOutPage, closing, loadingPage;
        NotifyIcon tray;
        bool exiting;
        readonly List<string> directoryFiles = new List<string>();
        Button previousFile, nextFile, openDefault, openWith, locateSource, jumpPage, jumpLineButton;
        Label filePosition = new Label { AutoEllipsis = true };
        TextBox pageNumber = new TextBox { Width=52, AccessibleName="跳转页码" };
        FlowLayoutPanel findBar = new FlowLayoutPanel { Dock=DockStyle.Top, AutoSize=true, WrapContents=true, Visible=false };
        readonly FlowLayoutPanel lineJumpBar = new FlowLayoutPanel { Dock = DockStyle.Top, AutoSize = true, WrapContents = true, Visible = false };
        readonly TextBox lineNumber = new TextBox { Width = 72, AccessibleName = "跳转行号" };
        readonly Label lineJumpStatus = new Label { AutoSize = true, Margin = new Padding(7, 7, 3, 0) };
        TextBox findInput = new TextBox { Width=128, AccessibleName="当前页查找关键词" };
        Label findStatus = new Label { AutoSize=true, Margin=new Padding(3,7,3,0) };
        readonly List<int> findMatches = new List<int>();
        string findSource="", findNeedle="";
        int findIndex=-1;
        bool findTruncated;
        FlowLayoutPanel navigation = new FlowLayoutPanel { AutoSize=true, AutoSizeMode=AutoSizeMode.GrowAndShrink, WrapContents=true };
        Button previous = new MonochromeButton(), next = new MonochromeButton();
        Label pageLabel = new Label();
        string currentPath;
        string pageText = "";
        bool showOriginalLayout=true;
        int requestedPage=-1, documentEpoch;
        Dictionary<string,object> currentPageResult;
        ReflowDocument currentFlow;
        int flowWidth = -1;
        Timer flowResize = new Timer { Interval = 150 };
        Button copyContent, selectText, copyImage, screenshot, toMarkdown;
        bool capturing;
        // Clipboard images are pinned in memory under the recent files list.
        Panel clipPanel;
        Label clipHeading, clipEmpty;
        Button clipPaste, clipClear;
        FlowLayoutPanel clipStrip;
        ContextMenuStrip clipMenu;
        ClipItem clipMenuTarget, activeClip;
        Panel clipSplitter;
        bool draggingClipSplitter;
        int clipSplitterStartY, clipSplitterStartHeight, clipPanelManual;
        readonly List<ClipItem> clipItems = new List<ClipItem>();
        const int MaxClipItems = 6;
        const int FirstScreenshotHotkeyId = 0x5343, SecondScreenshotHotkeyId = 0x5344;
        readonly string screenshotSettingsKey;
        Keys screenshotShortcut;
        int screenshotHotkeyId = FirstScreenshotHotkeyId;
        bool hotkeyRegistered, editingScreenshotShortcut;
        IntPtr hotkeyHandle;
        ToolStripMenuItem trayScreenshot;
        int currentPage, pageCount, generation;
        readonly Color ink = Color.Black, muted = Color.Black, paper = Color.White, accent = Color.Black;
        Label documentTitle = new Label(), documentMeta = new Label(), fileStats = new Label();
        FlowLayoutPanel recentFiles = new FlowLayoutPanel();
        ByteChart chart = new ByteChart();
        Panel inspector = new Panel();
        readonly List<string> recentPaths = new List<string>();
        Label Caption(string text, int size, Color color) {
            return new Label { Text = text, AutoSize = false, ForeColor = color, Font = new Font("Microsoft YaHei UI", size), BackColor = Color.Transparent };
        }
        Button ActionButton(string text) {
            var b = new MonochromeButton { Text = text, AccessibleName = text, FlatStyle = FlatStyle.Flat, Height = 36, BackColor = paper, ForeColor = ink, Cursor = Cursors.Hand };
            b.FlatAppearance.BorderSize = 0; b.FlatAppearance.BorderColor = Color.Black;
            b.FlatAppearance.MouseOverBackColor = Color.White;
            b.FlatAppearance.MouseDownBackColor = Color.White;
            return b;
        }
        public MainWindow(string file) : this(file, new PreviewCache()) {}
        public MainWindow(string file, PreviewCache cache) : this(file, cache, @"Software\FileLens") {}
        internal MainWindow(string file, PreviewCache cache, string settingsKey) {
            previewCache = cache;
            codeLineNumbers = new CodeLineNumbers(preview);
            screenshotSettingsKey = settingsKey;
            screenshotShortcut = GlobalHotkey.LoadScreenshotShortcut(settingsKey);
            retryTimer.Tick += delegate { retryTimer.Stop(); if (!closing && !IsDisposed && retryAttempts < MaxRetries) { retryAttempts++; LoadFileAttempt(currentPath,retryPage); } };
            Text = "FileLens · 文件阅读"; Size = new Size(1180, 800); MinimumSize = new Size(760, 560);
            Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            CreateTray();
            StartPosition = FormStartPosition.CenterScreen; BackColor = paper;
            Font = new Font("Microsoft YaHei UI", 9); ForeColor = ink; AutoScaleMode = AutoScaleMode.Dpi;
            var sidebar = new Panel { Dock = DockStyle.Left, Width = 188, BackColor = Color.White, Padding = new Padding(16) };
            sidebar.Paint += delegate(object sender, PaintEventArgs e) { e.Graphics.DrawLine(Pens.Black, sidebar.ClientSize.Width - 1, 0, sidebar.ClientSize.Width - 1, sidebar.ClientSize.Height); };
            var brand = Caption("FileLens", 19, accent); brand.SetBounds(16, 20, 156, 38); sidebar.Controls.Add(brand);
            var subtitle = Caption("文件阅读器", 9, muted); subtitle.SetBounds(18, 60, 150, 24); sidebar.Controls.Add(subtitle);
            var open = ActionButton("打开文件   Ctrl+O"); open.SetBounds(16, 104, 156, 40); open.BackColor = Color.Black; open.ForeColor = Color.White; sidebar.Controls.Add(open);
            screenshot = ActionButton("桌面截图"); screenshot.Name = "desktopScreenshot"; screenshot.SetBounds(12, 148, 164, 32); sidebar.Controls.Add(screenshot);
            screenshot.Click += delegate { StartScreenshot(); };
            screenshot.ContextMenuStrip = new ContextMenuStrip();
            screenshot.ContextMenuStrip.Items.Add("更改截图快捷键…", null, delegate { EditScreenshotShortcut(); });
            UpdateScreenshotShortcutText();
            var section = Caption("同目录浏览", 9, muted); section.SetBounds(18, 184, 150, 22); sidebar.Controls.Add(section);
            previousFile=ActionButton("上一文件");previousFile.SetBounds(12,208,80,32);previousFile.Enabled=false;sidebar.Controls.Add(previousFile);
            nextFile=ActionButton("下一文件");nextFile.SetBounds(96,208,80,32);nextFile.Enabled=false;sidebar.Controls.Add(nextFile);
            previousFile.Click+=delegate{NavigateFile(-1);};nextFile.Click+=delegate{NavigateFile(1);};
            filePosition.SetBounds(18,244,150,22);sidebar.Controls.Add(filePosition);
            openDefault=ActionButton("默认应用打开");openDefault.SetBounds(12,280,164,32);openDefault.Enabled=false;sidebar.Controls.Add(openDefault);
            openWith=ActionButton("打开方式…");openWith.SetBounds(12,314,164,32);openWith.Enabled=false;sidebar.Controls.Add(openWith);
            locateSource=ActionButton("定位源文件");locateSource.SetBounds(12,348,164,32);locateSource.Enabled=false;sidebar.Controls.Add(locateSource);
            openDefault.Click+=delegate{OpenSource(false);};openWith.Click+=delegate{OpenSource(false,true);};locateSource.Click+=delegate{OpenSource(true);};
            copyDiagnostics = ActionButton("复制诊断信息"); copyDiagnostics.Dock = DockStyle.Top; copyDiagnostics.Height = 36; copyDiagnostics.Enabled = false;
            copyDiagnostics.Click += delegate { CopyDiagnostics(); };
            details.TextChanged += delegate { copyDiagnostics.Enabled = !String.IsNullOrEmpty(currentPath) && !String.IsNullOrEmpty(details.Text); };
            var recent = Caption("最近打开", 9, muted); recent.SetBounds(18, 406, 150, 22); sidebar.Controls.Add(recent);
            recentFiles.SetBounds(12, 438, 164, 220);
            // Pinned clipboard images sit between the recent files list and the footer line.
            clipPanel = new Panel { BackColor = Color.White };
            clipHeading = Caption("剪贴板图片", 9, muted); clipHeading.SetBounds(0, 0, 92, 20);
            clipClear = ActionButton("清空"); clipClear.Name = "clipboardClear"; clipClear.Font = new Font("Microsoft YaHei UI", 8); clipClear.SetBounds(100, 0, 64, 20); clipClear.Visible = false;
            clipPaste = ActionButton("粘贴图片   Ctrl+V"); clipPaste.Name = "clipboardPaste"; clipPaste.SetBounds(0, 22, 164, 30);
            clipClear.Click += delegate { ClearClipImages(); };
            clipPaste.Click += delegate { PasteClipboardImage(); };
            clipStrip = new FlowLayoutPanel { FlowDirection = FlowDirection.LeftToRight, WrapContents = true, AutoScroll = true, BackColor = Color.White };
            clipEmpty = Caption("按 Ctrl+V 粘贴图片\r\n点击缩略图可再次查看", 8, muted); clipEmpty.SetBounds(0, 58, 164, 40); clipEmpty.Visible = false;
            clipPanel.Controls.Add(clipHeading); clipPanel.Controls.Add(clipClear); clipPanel.Controls.Add(clipPaste); clipPanel.Controls.Add(clipStrip); clipPanel.Controls.Add(clipEmpty);
            clipEmpty.BringToFront();
            sidebar.Controls.Add(clipPanel);
            // Drag the gap above the panel to trade height with the recent files list.
            clipSplitter = new Panel { BackColor = Color.White, Cursor = Cursors.SizeNS, Visible = false };
            clipSplitter.Name = "clipboardSplitter";
            clipSplitter.Paint += delegate(object sender, PaintEventArgs e) {
                int gripTop = Math.Max(2, clipSplitter.Height / 2);
                using (var line = new Pen(Color.FromArgb(45, 0, 0, 0))) e.Graphics.DrawLine(line, 0, 0, clipSplitter.Width, 0);
                using (var grip = new SolidBrush(Color.FromArgb(135, 0, 0, 0))) e.Graphics.FillRectangle(grip, (clipSplitter.Width - 28) / 2, gripTop, 28, 2);
            };
            clipSplitter.MouseDown += delegate(object sender, MouseEventArgs e) {
                if (e.Button != MouseButtons.Left) return;
                draggingClipSplitter = true;
                clipSplitterStartY = Cursor.Position.Y;
                clipSplitterStartHeight = clipPanel.Height;
                clipSplitter.Capture = true;
            };
            clipSplitter.MouseMove += delegate(object sender, MouseEventArgs e) {
                if (!draggingClipSplitter) return;
                int height = ClipTrayLayout.ClampPanel(clipSplitterStartHeight + clipSplitterStartY - Cursor.Position.Y, ClipAvailable(sidebar));
                if (height != clipPanel.Height || clipPanelManual == 0) {
                    clipPanelManual = height;
                    LayoutSidebar(sidebar);
                }
            };
            clipSplitter.MouseUp += delegate { draggingClipSplitter = false; clipSplitter.Capture = false; };
            clipSplitter.MouseCaptureChanged += delegate { draggingClipSplitter = false; };
            clipSplitter.DoubleClick += delegate { clipPanelManual = 0; LayoutSidebar(sidebar); };
            imageTip.SetToolTip(clipSplitter, "上下拖动调整剪贴板图片区域高度，双击恢复默认");
            sidebar.Controls.Add(clipSplitter);
            sidebar.Resize+=delegate{LayoutSidebar(sidebar);};
            recentFiles.FlowDirection = FlowDirection.TopDown; recentFiles.WrapContents = false; recentFiles.AutoScroll = true; sidebar.Controls.Add(recentFiles);
            var local = Caption("本地处理 · 只读预览", 8, muted); local.Dock=DockStyle.Bottom;local.Height=28; sidebar.Controls.Add(local);
            var workspace = new Panel { Dock = DockStyle.Fill, Padding = new Padding(20, 12, 20, 12) };
            var heading = new Panel { Dock = DockStyle.Top, Height = 78 };
            var infoToggle = ActionButton("文档信息"); infoToggle.Name = "infoToggle"; infoToggle.Dock = DockStyle.Right; infoToggle.Width = 90;
            var titleArea = new Panel { Dock = DockStyle.Fill };
            documentTitle = Caption("打开文件，开始阅读", 18, ink); documentTitle.Dock = DockStyle.Top; documentTitle.Height = 38; documentTitle.AutoEllipsis = true;
            documentMeta = Caption("文本、图片、PDF 与 Office 文件", 9, muted); documentMeta.Dock = DockStyle.Top; documentMeta.Height = 30; documentMeta.AutoEllipsis = true;
            titleArea.Controls.Add(documentMeta); titleArea.Controls.Add(documentTitle);
            heading.Controls.Add(titleArea); heading.Controls.Add(infoToggle);
            inspector.Dock = DockStyle.Right; inspector.Width = 252; inspector.Padding = new Padding(20, 0, 0, 0); inspector.Visible = false; inspector.AutoScroll = true;
            var infoContent = new Panel { Dock = DockStyle.Top, Height = 720 };
            infoToggle.Click += delegate { inspector.Visible = !inspector.Visible; infoToggle.Text = inspector.Visible ? "收起信息" : "文档信息"; };
            var infoTitle = Caption("文档信息", 11, ink); infoTitle.Dock = DockStyle.Top; infoTitle.Height = 39;
            details.Dock = DockStyle.Top; details.Height = 170; details.ForeColor = muted; details.Font = new Font("Microsoft YaHei UI", 9); details.Padding = new Padding(0, 6, 0, 4);
            fileStats = Caption("尚未选择文件", 9, accent); fileStats.Dock = DockStyle.Top; fileStats.Height = 42;
            chart.Dock = DockStyle.Top; chart.Height = 210;
            var hint = Caption("阅读提示\r\n\r\n默认保留原始版式，滚轮连续阅读相邻页面；可切换到「自适应预览」换行、对齐并直接复制文字。图片可直接复制；图片与扫描 PDF 自动识别文字，识别结果请核对。\r\n\r\n文件识别仅供参考，不代表文件安全。", 9, muted); hint.Dock = DockStyle.Fill;
            codeHighlightNotice = Caption("", 9, ink);
            codeHighlightNotice.Dock = DockStyle.Top; codeHighlightNotice.Height = 38; codeHighlightNotice.Visible = false;
            infoContent.Controls.Add(hint); infoContent.Controls.Add(chart); infoContent.Controls.Add(fileStats); infoContent.Controls.Add(codeHighlightNotice); infoContent.Controls.Add(details); infoContent.Controls.Add(copyDiagnostics); infoContent.Controls.Add(infoTitle); inspector.Controls.Add(infoContent);
            var sheet = new ReadingSheet { Dock = DockStyle.Fill, BackColor = Color.White, Padding = new Padding(8, 12, 8, 0), BorderStyle = BorderStyle.None };
            preview.Dock = DockStyle.Fill; preview.Multiline = true; preview.ReadOnly = true; preview.HideSelection=false; preview.BorderStyle = BorderStyle.None;
            preview.BackColor = Color.White; preview.ForeColor = ink; preview.DetectUrls = false;
            preview.ScrollBars = RichTextBoxScrollBars.Vertical; preview.WordWrap = true; preview.Font = readingFont;
            preview.RightMargin = 0;
            SetPreviewText("欢迎使用 FileLens\r\n\r\n点击左侧「打开文件」，或按 Ctrl+O。\r\n\r\n支持文本、图片、PDF 和 Office 文件预览。\r\n\r\nCtrl+F  查找当前页\r\nAlt+← / →  浏览同目录文件\r\n\r\n文件仅在本地读取，不修改源文件。", false);
            picture.Dock = DockStyle.None; picture.SizeMode = PictureBoxSizeMode.Zoom; picture.BackColor = Color.White; picture.Visible = false;
            imageTip.SetToolTip(picture, "双击图片或按 Enter，在独立窗口预览；Esc 关闭预览窗口。");
            picture.AccessibleDescription = "双击图片或按 Enter，在独立窗口预览。";
            picture.MouseDoubleClick += delegate(object sender, MouseEventArgs e) {
                if (e.Button == MouseButtons.Left && picture.ImageBounds.Contains(e.Location)) OpenImagePreview();
            };
            picture.KeyDown += delegate(object sender, KeyEventArgs e) {
                if (e.KeyCode == Keys.Enter) { OpenImagePreview(); e.SuppressKeyPress = true; }
            };
            pageViewport.Controls.Add(picture);
            pageViewport.Resize += delegate { LayoutPageImage(); };
            pageViewport.PageInView+=delegate(int page){if(!layingOutPage&&!closing&&!picture.Capture&&page!=currentPage&&!(loadingPage&&requestedPage==page))StartWorker(page);};
            pageViewport.MouseDown+=delegate(object sender,MouseEventArgs e){
                if(!pageViewport.Continuous)return;int page=pageViewport.PageAt(-pageViewport.AutoScrollPosition.Y+e.Y);PreviewJob job;
                if(page==currentPage||!pageViewport.PageBounds(page).Contains(e.Location)||!pageJobs.TryGetValue(page,out job)||!job.Work.IsCompleted||job.Work.IsFaulted||job.Work.IsCanceled||job.Work.Result.ContainsKey("error")||PreviewVersion(currentPath)!=pageJobsVersion)return;
                Point screen=pageViewport.PointToScreen(e.Location);generation++;loadingPage=false;showOriginalLayout=true;ApplyWorkerResult(job.Work.Result);UpdatePageNavigation();SavePreviewAt(job.Work.Result,page,job.RenderedUtc);Point point=picture.PointToClient(screen);picture.BeginPointer(new MouseEventArgs(e.Button,e.Clicks,point.X,point.Y,e.Delta));
            };
            pageViewport.ReadingWheel+=delegate(object sender,MouseEventArgs e){ReadPageWheel(e.Delta,ModifierKeys,e.Location);};
            picture.MouseWheel+=delegate(object sender,MouseEventArgs e){
                var handled=e as HandledMouseEventArgs;if(handled!=null)handled.Handled=true;
                ReadPageWheel(e.Delta,ModifierKeys,pageViewport.PointToClient(picture.PointToScreen(e.Location)));
            };
            var zoomOut = ActionButton("−"); zoomOut.Width = 36; zoomOut.Height = 30;
            var zoomIn = ActionButton("＋"); zoomIn.Width = 36; zoomIn.Height = 30;
            var actualSize = ActionButton("100%"); actualSize.Width = 60; actualSize.Height = 30;
            panToggle=ActionButton("拖动");var pan=panToggle; pan.Width=60; pan.Height=30;
            pan.AccessibleDescription="切换左键拖动页面；也可用中键或空格加左键拖动。";
            pan.Click += delegate { SetPanMode(!picture.PanMode); picture.Focus(); };
            var fit = ActionButton("适应窗口"); fit.Width = 86; fit.Height = 30;
            zoomOut.AccessibleName = "缩小原始页面"; zoomIn.AccessibleName = "放大原始页面";
            zoomOut.Click += delegate { ZoomPage(pageZoom / 1.25, new Point(pageViewport.ClientSize.Width/2, pageViewport.ClientSize.Height/2)); };
            zoomIn.Click += delegate { ZoomPage(pageZoom * 1.25, new Point(pageViewport.ClientSize.Width/2, pageViewport.ClientSize.Height/2)); };
            actualSize.Click += delegate { ZoomPage(1, new Point(pageViewport.ClientSize.Width/2, pageViewport.ClientSize.Height/2)); };
            fit.Click += delegate { fitWidth=false; fitPage = true; ResetViewPosition(); LayoutPageImage(); };
            picture.ZoomWheel += delegate(object sender, MouseEventArgs e) { ReadPageWheel(e.Delta,Keys.Control,pageViewport.PointToClient(picture.PointToScreen(e.Location))); };
            var widthFit=ActionButton("适应宽度");widthFit.Width=86;widthFit.Height=30;
            widthFit.Click+=delegate{fitWidth=true;fitPage=false;ResetViewPosition();LayoutPageImage();};
            zoomTools.Controls.AddRange(new Control[] { zoomOut, zoomIn, actualSize, fit, widthFit, pan, zoomLabel });
            navigation.Dock = DockStyle.Bottom; navigation.Height = 47; navigation.Visible = false;
            previous.Text = "← 上一页"; next.Text = "下一页 →";
            foreach (Button b in new Button[] { previous, next }) { b.FlatStyle = FlatStyle.Flat; b.FlatAppearance.BorderSize = 0; b.ForeColor = accent; b.Cursor = Cursors.Hand; }
            previous.Size=new Size(84,30);next.Size=new Size(84,30);pageLabel.AutoSize=true;pageLabel.Margin=new Padding(3,7,3,0);pageLabel.ForeColor=muted;
            pageNumber.Margin=new Padding(3,5,3,3);pageNumber.Enabled=false;
            jumpPage=ActionButton("跳转");jumpPage.Size=new Size(50,30);jumpPage.Enabled=false;jumpPage.Click+=delegate{JumpToPage();};
            pageNumber.KeyDown+=delegate(object sender,KeyEventArgs e){if(e.KeyCode==Keys.Enter){JumpToPage();e.SuppressKeyPress=true;}};
            navigation.Controls.AddRange(new Control[]{previous,next,pageNumber,pageLabel,jumpPage});
            previous.Click += delegate { if (currentPage > 0) RequestPage(currentPage - 1); };
            next.Click += delegate { if (currentPage + 1 < pageCount) RequestPage(currentPage + 1); };
            var findPrevious=ActionButton("上一处");findPrevious.Size=new Size(68,30);findPrevious.Click+=delegate{FindMatch(-1);};
            var findNext=ActionButton("下一处");findNext.Size=new Size(68,30);findNext.Click+=delegate{FindMatch(1);};
            var closeFind=ActionButton("关闭");closeFind.Size=new Size(56,30);closeFind.Click+=delegate{HideFind();};
            findInput.Margin=new Padding(3,5,3,3);findInput.TextChanged+=delegate{ResetFind();};
            findInput.KeyDown+=delegate(object sender,KeyEventArgs e){if(e.KeyCode==Keys.Enter){FindMatch(e.Shift?-1:1);e.SuppressKeyPress=true;}};
            findBar.Controls.AddRange(new Control[]{findInput,findPrevious,findNext,closeFind,findStatus});
            var confirmLine = ActionButton("跳转"); confirmLine.Size = new Size(56, 30);
            var closeLineJump = ActionButton("关闭"); closeLineJump.Size = new Size(56, 30);
            closeLineJump.AccessibleName = "关闭行号跳转";
            lineNumber.Margin = new Padding(3, 5, 3, 3);
            lineNumber.TextChanged += delegate { lineJumpStatus.Text = LineJumpRange(); };
            confirmLine.Click += delegate { JumpToLine(); };
            closeLineJump.Click += delegate { CloseLineJump(); };
            lineJumpBar.Controls.AddRange(new Control[] { lineNumber, confirmLine, closeLineJump, lineJumpStatus });
            var readingTools = new FlowLayoutPanel { Dock=DockStyle.Top, AutoSize=true, AutoSizeMode=AutoSizeMode.GrowAndShrink, MinimumSize=new Size(0,44), WrapContents=true };
            selectText = ActionButton("原始版式"); selectText.SetBounds(0, 0, 100, 32); selectText.Enabled = false;
            copyContent = ActionButton("复制内容"); copyContent.SetBounds(112, 0, 100, 32); copyContent.Enabled = false;
            selectText.Click += delegate { showOriginalLayout = !showOriginalLayout; ApplyPageView(); if (!showOriginalLayout) preview.Focus(); else picture.Focus(); };
            copyContent.Click += delegate { CopyContent(); };
            preview.SelectionChanged += delegate { UpdateCopyTools(); };
            preview.Resize += delegate { if(currentFlow!=null && !showOriginalLayout) {flowResize.Stop();flowResize.Start();} };
            flowResize.Tick += delegate {flowResize.Stop();if(currentFlow!=null && !showOriginalLayout) RenderFlow(false);};
            picture.SelectionChanged += delegate { UpdateCopyTools(); };
            copyImage = ActionButton("复制图片"); copyImage.SetBounds(224, 0, 100, 32); copyImage.Enabled = false;
            copyImage.Click += delegate { CopyImage(); };
            hexToggle=ActionButton("查看十六进制");hexToggle.Size=new Size(112,32);hexToggle.Visible=false;
            hexToggle.Click+=delegate{hexExpanded=!hexExpanded;SetPreviewText(hexExpanded?fallbackText:previewNotice,hexExpanded);UpdateCopyTools();};
            var findButton = ActionButton("查找 Ctrl+F"); findButton.Name = "findButton"; findButton.Size = new Size(106,32); findButton.Click += delegate { ShowFind(); };
            jumpLineButton = ActionButton("跳转行号 Ctrl+G"); jumpLineButton.Size = new Size(134, 32); jumpLineButton.Visible = false;
            jumpLineButton.Click += delegate { ShowLineJump(); };
            toMarkdown = ActionButton("转为 Markdown"); toMarkdown.Size = new Size(118,32); toMarkdown.Enabled = false;
            toMarkdown.AccessibleName = "把当前图片或 PDF 页面转为 Markdown 源文";
            toMarkdown.Click += delegate { OpenMarkdownConversion(); };
            readingTools.Controls.AddRange(new Control[]{selectText,copyContent,copyImage,toMarkdown,findButton,jumpLineButton,hexToggle});
            sheet.Controls.Add(pageViewport); sheet.Controls.Add(preview); sheet.Controls.Add(codeLineNumbers); sheet.Controls.Add(navigation); sheet.Controls.Add(zoomTools); sheet.Controls.Add(readingTools); sheet.Controls.Add(findBar); sheet.Controls.Add(lineJumpBar); sheet.Controls.Add(cacheBanner);
            workspace.Controls.Add(sheet); workspace.Controls.Add(inspector); workspace.Controls.Add(heading); workspace.Controls.Add(imageTabs);
            Controls.Add(workspace); Controls.Add(sidebar);
            LayoutSidebar(sidebar);
            KeyPreview=true;
            KeyDown += delegate(object sender,KeyEventArgs e) { if(e.KeyCode==Keys.Space && picture.Visible && !imageTabs.ContainsFocus && !details.ContainsFocus && !findInput.ContainsFocus && !pageNumber.ContainsFocus) { picture.SetPanKey(true); e.SuppressKeyPress=true; } };
            KeyUp += delegate(object sender,KeyEventArgs e) { if(e.KeyCode==Keys.Space) picture.SetPanKey(false); };
            Deactivate += delegate { picture.CancelPan(); };
            open.Click += delegate { ChooseFile(); };
            Shown += delegate { LayoutSidebar(sidebar); preview.Select(0, 0); open.Focus(); };
            details.Text = "格式、内容识别与扩展名比较将在打开文件后显示。";
            if (!String.IsNullOrEmpty(file)) Shown += delegate { LoadFile(file); };
        }
        protected override void Dispose(bool disposing) {
            if (disposing && !IsDisposed) {
                closing = true; generation++; retryTimer.Stop(); retryTimer.Dispose(); flowResize.Stop(); flowResize.Dispose(); imageTip.Dispose();
                CancelCodeHighlight();
                if (tray != null) { tray.Visible = false; tray.ContextMenuStrip.Dispose(); tray.Dispose(); tray = null; }
                if (screenshot != null && screenshot.ContextMenuStrip != null) screenshot.ContextMenuStrip.Dispose();
                pageJobs.Clear();pageJobOrder.Clear();
                foreach (ImageTab tab in openImages)
                    if (tab.Clip != null && !clipItems.Contains(tab.Clip)) tab.Clip.Image.Dispose();
                openImages.Clear();
                foreach (ClipItem item in clipItems) if (item.Image != null) item.Image.Dispose();
                clipItems.Clear();
                if (clipMenu != null) { clipMenu.Dispose(); clipMenu = null; }
                Image image = picture.Image;
                base.Dispose(true);
                if (image != null) image.Dispose();
                readingFont.Dispose(); columnsFont.Dispose();
            } else base.Dispose(disposing);
        }
        protected override void OnFormClosing(FormClosingEventArgs e) {
            // Closing the window only hides it, so an accidental close never loses the background shortcut.
            if (!exiting && e.CloseReason == CloseReason.UserClosing) {
                e.Cancel = true;
                Hide();
                return;
            }
            closing = true; generation++; retryTimer.Stop(); flowResize.Stop();
            base.OnFormClosing(e);
            if (e.Cancel) closing = false;
        }
        [System.Runtime.InteropServices.DllImport("shlwapi.dll", CharSet=System.Runtime.InteropServices.CharSet.Unicode)]
        static extern int StrCmpLogicalW(string a,string b);
        [System.Runtime.InteropServices.StructLayout(System.Runtime.InteropServices.LayoutKind.Sequential, CharSet=System.Runtime.InteropServices.CharSet.Unicode)]
        struct OpenAsInfo { public string File, Class; public uint Flags; }
        [System.Runtime.InteropServices.DllImport("shell32.dll", ExactSpelling=true, CharSet=System.Runtime.InteropServices.CharSet.Unicode)]
        static extern int SHOpenWithDialog(IntPtr owner, ref OpenAsInfo info);
        static int CompareFiles(string a,string b) {int order=StrCmpLogicalW(Path.GetFileName(a),Path.GetFileName(b));return order!=0?order:StringComparer.OrdinalIgnoreCase.Compare(a,b);}
        static bool IsSourceFile(string path) {
            try {var attrs=File.GetAttributes(path);return (attrs&(FileAttributes.Directory|FileAttributes.Device|FileAttributes.ReparsePoint))==0;}
            catch(IOException){return false;}catch(UnauthorizedAccessException){return false;}catch(ArgumentException){return false;}
        }
        void UpdateFileNavigation() {
            directoryFiles.Clear();previousFile.Enabled=nextFile.Enabled=false;filePosition.Text="";
            openDefault.Enabled=openWith.Enabled=locateSource.Enabled=!String.IsNullOrEmpty(currentPath)&&IsSourceFile(currentPath);
            if(String.IsNullOrEmpty(currentPath))return;
            try {
                foreach(string file in Directory.EnumerateFiles(Path.GetDirectoryName(currentPath)))if(IsSourceFile(file))directoryFiles.Add(file);
                directoryFiles.Sort(CompareFiles);
                int index=directoryFiles.FindIndex(delegate(string p){return String.Equals(p,currentPath,StringComparison.OrdinalIgnoreCase);});
                filePosition.Text=index>=0?(index+1)+" / "+directoryFiles.Count+" 个文件":"当前文件不在目录中";
                previousFile.Enabled=index>0;nextFile.Enabled=index>=0&&index+1<directoryFiles.Count;
            }catch(IOException){filePosition.Text="目录暂时无法读取";}catch(UnauthorizedAccessException){filePosition.Text="没有目录读取权限";}
        }
        void NavigateFile(int direction) {
            if(direction!=-1 && direction!=1)return;
            UpdateFileNavigation();int index=directoryFiles.FindIndex(delegate(string p){return String.Equals(p,currentPath,StringComparison.OrdinalIgnoreCase);});
            int target=index+direction;if(index<0||target<0||target>=directoryFiles.Count)return;
            LoadFile(directoryFiles[target]);
        }
        ProcessStartInfo SourceAction(bool locate) {
            if(String.IsNullOrEmpty(currentPath)||!IsSourceFile(currentPath))throw new IOException("源文件不存在或无法访问，请重新选择文件。");
            return locate ? new ProcessStartInfo(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows),"explorer.exe"),"/select,\""+currentPath+"\""){UseShellExecute=true} : new ProcessStartInfo(currentPath){UseShellExecute=true,WorkingDirectory=Path.GetDirectoryName(currentPath)};
        }
        // The conversion always asks the worker for the page it shows now, so switching pages
        // or files cannot attach a result to the wrong page.
        void OpenMarkdownConversion() {
            if (closing || picture.Image == null || loadingPage) return;
            string file = currentPath;
            int page = currentPage;
            bool memoryImage = String.IsNullOrEmpty(file);
            string baseDir = AppDomain.CurrentDomain.BaseDirectory;
            if (!File.Exists(LocalPreviewWorker.PythonPath(baseDir)) ||
                !File.Exists(Path.Combine(baseDir, memoryImage ? "markdown_preview.py" : "worker.py"))) {
                documentMeta.Text = "缺少本地预览组件，请先运行 setup.ps1。";
                return;
            }
            Bitmap pixels = new Bitmap(picture.Image);
            string title = memoryImage ? documentTitle.Text : pageCount > 1 ? "第 " + (page + 1) + " 页" : Path.GetFileName(file);
            using (var window = new MarkdownWindow(pixels, title, memoryImage ? "图片.md" : MarkdownFileName(file, page),
                token => Task.Run(() => memoryImage ? LocalPreviewWorker.ConvertScreenshot(pixels, token) :
                    LocalPreviewWorker.ConvertPage(file, page, token)), pixels)) {
                window.Icon = Icon;
                window.ShowDialog(this);
            }
        }
        static string MarkdownFileName(string file, int page) {
            string stem = Path.GetFileNameWithoutExtension(file);
            if (String.IsNullOrEmpty(stem)) stem = "预览";
            return page > 0 ? stem + "_第" + (page + 1) + "页.md" : stem + ".md";
        }
        void OpenImagePreview() {
            if (closing || !picture.Visible || picture.Image == null) return;
            picture.CancelPan();
            ImagePreviewWindow window = null;
            try {
                window = new ImagePreviewWindow(picture.Image, documentTitle.Text, currentPageResult != null && currentPageResult.ContainsKey("text_spans") ? currentPageResult["text_spans"] : null, pageText);
                window.Icon = Icon;
                window.markdownName = String.IsNullOrEmpty(currentPath) ? "图片.md" : MarkdownFileName(currentPath, currentPage);
                window.Show(this);
            } catch (OutOfMemoryException) {
                if (window != null) window.Dispose();
                documentMeta.Text = "内存不足，无法打开独立预览；请关闭其它预览窗口后重试。";
            } catch (System.Runtime.InteropServices.ExternalException) {
                if (window != null) window.Dispose();
                documentMeta.Text = "图片预览暂时无法打开，请重新打开文件后重试。";
            }
        }
        void OpenSource(bool locate, bool chooseApp=false) {
            try {
                var start=SourceAction(locate);
                if(chooseApp) {
                    var info=new OpenAsInfo {File=start.FileName,Flags=0x00000004}; // OAIF_EXEC opens with the selected application.
                    int result=SHOpenWithDialog(Handle,ref info);
                    if(result<0 && result!=unchecked((int)0x800704C7))System.Runtime.InteropServices.Marshal.ThrowExceptionForHR(result);
                } else using(var process=Process.Start(start)) {}
            }
            catch(System.ComponentModel.Win32Exception e){documentMeta.Text="系统打开失败："+e.Message;}
            catch(System.Runtime.InteropServices.ExternalException e){documentMeta.Text="打开方式失败："+e.Message;}
            catch(IOException e){documentMeta.Text=e.Message;UpdateFileNavigation();}
            catch(UnauthorizedAccessException e){documentMeta.Text="无法访问源文件："+e.Message;}
        }
        void UpdatePageNavigation() {
            pageNumber.Enabled=jumpPage.Enabled=pageCount>0&&!loadingPage;
            pageNumber.Text=pageCount>0?(currentPage+1).ToString():"";pageLabel.Text="/ "+pageCount+" 页";
        }
        bool JumpToPage() {
            int number;if(loadingPage)return false;
            if(!Int32.TryParse(pageNumber.Text,out number)||number<1||number>pageCount){documentMeta.Text="页码需为 1 至 "+pageCount+" 的整数。";return false;}
            documentMeta.Text=number-1==currentPage?"当前为第 "+number+" / "+pageCount+" 页。":"正在跳转到第 "+number+" 页…";
            if(number-1!=currentPage)RequestPage(number-1);return true;
        }
        bool ShowLineJump() {
            if (codeMetadata == null || codeLineNumbers.LineCount == 0) return false;
            if (!lineJumpBar.Visible) {
                lineNumber.Clear();
                lineJumpStatus.Text = LineJumpRange();
                preview.UpdateCodeView(delegate {
                    findBar.Visible = false;
                    lineJumpBar.Visible = true;
                    lineNumber.Focus();
                });
            } else {
                lineNumber.Focus();
                lineNumber.SelectAll();
            }
            return true;
        }
        string LineJumpRange() {
            return "已加载第 1–" + codeLineNumbers.LineCount.ToString("N0") + " 行";
        }
        void CloseLineJump() {
            preview.UpdateCodeView(() => lineJumpBar.Visible = false, focus: true);
        }
        bool JumpToLine() {
            if (!lineJumpBar.Visible) return false;
            int line;
            if (!Int32.TryParse(lineNumber.Text.Trim(), System.Globalization.NumberStyles.None,
                System.Globalization.CultureInfo.InvariantCulture, out line) || line < 1 || line > codeLineNumbers.LineCount) {
                lineJumpStatus.Text = "请输入 1–" + codeLineNumbers.LineCount.ToString("N0") + " 之间的整数";
                lineNumber.Focus();
                return false;
            }
            lineJumpBar.Visible = false;
            preview.Focus();
            preview.Select(codeLineNumbers.GetLineStart(line), 0);
            preview.ScrollToCaret();
            codeLineNumbers.MarkLine(line);
            return true;
        }
        void ShowFind() {lineJumpBar.Visible=false;findBar.Visible=true;ActiveControl=findInput;findInput.Focus();findInput.SelectAll();}
        void HideFind() {findBar.Visible=false;if(picture.Visible)picture.Focus();else preview.Focus();}
        void ResetFind() {findSource="";findNeedle="";findMatches.Clear();findIndex=-1;findStatus.Text=pageCount>0?"当前页":codeMetadata!=null?"已加载源码":"当前文本";}
        bool FindMatch(int direction) {
            if(loadingPage){findStatus.Text="页面加载中…";return false;}
            string text=picture.Visible?picture.SearchableText:preview.Text,needle=findInput.Text;
            if(String.IsNullOrWhiteSpace(needle)){picture.ClearSelection();preview.Select(preview.SelectionStart,0);findStatus.Text="请输入关键词";return false;}
            if(text!=findSource || needle!=findNeedle) {
                findSource=text;findNeedle=needle;findIndex=-1;findMatches.Clear();int offset=0,index;
                while(findMatches.Count<10000&&(index=text.IndexOf(needle,offset,StringComparison.OrdinalIgnoreCase))>=0){findMatches.Add(index);offset=index+needle.Length;}
                findTruncated=findMatches.Count==10000&&text.IndexOf(needle,offset,StringComparison.OrdinalIgnoreCase)>=0;
            }
            if(findMatches.Count==0){picture.ClearSelection();preview.Select(preview.SelectionStart,0);findStatus.Text=text.Length==0?"暂无可查找文字":pageCount>0?"当前页未找到":"当前文本未找到";return false;}
            findIndex=findIndex<0?(direction<0?findMatches.Count-1:0):(findIndex+(direction<0?-1:1)+findMatches.Count)%findMatches.Count;
            int start=findMatches[findIndex];
            if(picture.Visible) {
                picture.SelectTextRange(start,needle.Length);RectangleF box=picture.SelectionBounds;
                Point scroll=pageViewport.AutoScrollPosition;
                pageViewport.AutoScrollPosition=new Point(Math.Max(0,-scroll.X+(int)(picture.Left+box.Left+box.Width/2)-pageViewport.ClientSize.Width/2),Math.Max(0,-scroll.Y+(int)(picture.Top+box.Top+box.Height/2)-pageViewport.ClientSize.Height/2));
            }else{codeLineNumbers.MarkLine(0);preview.Select(start,needle.Length);preview.ScrollToCaret();}
            findStatus.Text=(pageCount>0?"当前页 ":"当前文本 ")+(findIndex+1)+" / "+findMatches.Count+(findTruncated?"+":"");return true;
        }
        void ChooseFile() {
            using (OpenFileDialog dialog = new OpenFileDialog()) if (dialog.ShowDialog(this) == DialogResult.OK) LoadFile(dialog.FileName);
        }
        string DiagnosticText() {
            return "文件：" + currentPath + "\r\n" + details.Text + "\r\n" + documentMeta.Text + (cacheBanner.Visible ? "\r\n" + cacheBanner.Text : "");
        }
        void CopyDiagnostics() {
            if (String.IsNullOrEmpty(currentPath)) return;
            try { Clipboard.SetText(DiagnosticText()); documentMeta.Text = "诊断信息已复制。"; }
            catch (System.Runtime.InteropServices.ExternalException) { documentMeta.Text = "剪贴板被占用，请稍后重试。"; }
        }
        protected override void OnMouseWheel(MouseEventArgs e) {
            Point point=pageViewport.PointToClient(PointToScreen(e.Location));
            if(pageViewport.Visible&&picture.Image!=null&&pageViewport.ClientRectangle.Contains(point)){
                var handled=e as HandledMouseEventArgs;if(handled!=null)handled.Handled=true;
                ReadPageWheel(e.Delta,ModifierKeys,point);return;
            }
            base.OnMouseWheel(e);
        }
        protected override bool ProcessCmdKey(ref Message msg, Keys keyData) {
            if (keyData == (Keys.Control | Keys.W) && activeImageTab != null) { CloseImageTab(activeImageTab); return true; }
            if (openImages.Count > 0 && (keyData == (Keys.Control | Keys.Tab) || keyData == (Keys.Control | Keys.Shift | Keys.Tab))) {
                int step = keyData == (Keys.Control | Keys.Tab) ? 1 : -1;
                int index = activeImageTab == null ? (step == 1 ? -1 : 0) : openImages.IndexOf(activeImageTab);
                ActivateImageTab(openImages[(index + step + openImages.Count) % openImages.Count]);
                return true;
            }
            if(keyData==(Keys.Alt|Keys.Left)){NavigateFile(-1);return true;}
            if(keyData==(Keys.Alt|Keys.Right)){NavigateFile(1);return true;}
            if (keyData == (Keys.Control | Keys.G) && ShowLineJump()) return true;
            if (keyData == Keys.Escape && lineJumpBar.Visible) { CloseLineJump(); return true; }
            if (keyData == Keys.Enter && lineNumber.ContainsFocus) { JumpToLine(); return true; }
            if(keyData==(Keys.Control|Keys.F)){ShowFind();return true;}
            if (keyData == Keys.F3 || keyData == (Keys.Shift | Keys.F3)) {
                if (String.IsNullOrWhiteSpace(findInput.Text)) ShowFind();
                else {
                    if (lineJumpBar.Visible) ShowFind();
                    else findBar.Visible = true;
                    FindMatch(keyData == Keys.F3 ? 1 : -1);
                }
                return true;
            }
            if(keyData==Keys.Escape && findBar.Visible){HideFind();return true;}
            if((findInput.ContainsFocus || pageNumber.ContainsFocus || lineNumber.ContainsFocus) && (keyData==(Keys.Control|Keys.C)||keyData==(Keys.Control|Keys.A)))return base.ProcessCmdKey(ref msg,keyData);
            if (keyData == screenshotShortcut) { StartScreenshot(); return true; }
            if (keyData == (Keys.Control | Keys.Shift | Keys.C)) { CopyDiagnostics(); return true; }
            if (details.ContainsFocus && (keyData == (Keys.Control | Keys.C) || keyData == (Keys.Control | Keys.A))) return base.ProcessCmdKey(ref msg,keyData);
            if (picture.Visible && picture.Image != null) {
                Point center = new Point(pageViewport.ClientSize.Width/2, pageViewport.ClientSize.Height/2);
                if (keyData == (Keys.Control | Keys.Add) || keyData == (Keys.Control | Keys.Oemplus) || keyData == (Keys.Control | Keys.Shift | Keys.Oemplus)) { ZoomPage(pageZoom*1.25, center); return true; }
                if (keyData == (Keys.Control | Keys.Subtract) || keyData == (Keys.Control | Keys.OemMinus)) { ZoomPage(pageZoom/1.25, center); return true; }
                if (keyData == (Keys.Control | Keys.D0)) { fitWidth=false; fitPage=true; ResetViewPosition(); LayoutPageImage(); return true; }
            }
            if (keyData == (Keys.Control | Keys.O)) { ChooseFile(); return true; }
            if (keyData == (Keys.Control | Keys.V) && !findInput.ContainsFocus && !pageNumber.ContainsFocus && !lineNumber.ContainsFocus) { PasteClipboardImage(); return true; }
            if (keyData == (Keys.Control | Keys.C) && codeMetadata != null && preview.Focused && preview.SelectionLength > 0) { CopyContent(); return true; }
            if (keyData == (Keys.Control | Keys.C) && picture.Visible) { if (copyContent.Enabled) CopyContent(); else CopyImage(); return true; }
            if (keyData == (Keys.Control | Keys.A) && picture.Visible) { picture.SelectAllText(); return true; }
            if (keyData == Keys.Escape && picture.Visible && picture.HasSelection) { picture.ClearSelection(); return true; }
            return base.ProcessCmdKey(ref msg, keyData);
        }
        void SetPreviewText(string text, bool fixedColumns) {
            bool tabular = text.IndexOf('\t') >= 0;
            preview.WordWrap = !fixedColumns;
            preview.ScrollBars = fixedColumns ? RichTextBoxScrollBars.Both : RichTextBoxScrollBars.Vertical;
            preview.Font = fixedColumns ? columnsFont : readingFont;
            preview.Text = text;
            preview.SelectAll();
            preview.SelectionFont = preview.Font;
            preview.SelectionColor = preview.ForeColor;
            preview.SelectionAlignment = HorizontalAlignment.Left;
            preview.SelectionIndent = codeMetadata == null ? 0 : preview.Font.Height / 2;
            preview.SelectionHangingIndent = preview.SelectionRightIndent = 0;
            if (tabular && !fixedColumns) {
                int[] widths = new int[12];
                using (var rows = new StringReader(text)) {
                    string row; int count = 0;
                    // Sample visible-size tables; avoid measuring an entire multi-megabyte file on the UI thread.
                    while (count++ < 200 && (row = rows.ReadLine()) != null) {
                        string[] cells = row.Split('\t');
                        if (cells.Length < 2) continue;
                        for (int i=0; i<Math.Min(widths.Length,cells.Length); i++)
                            widths[i] = Math.Max(widths[i],Math.Min(320,TextRenderer.MeasureText(cells[i].Length > 128 ? cells[i].Substring(0,128) : cells[i],preview.Font,new Size(Int32.MaxValue,Int32.MaxValue),TextFormatFlags.NoPadding | TextFormatFlags.SingleLine).Width+24));
                    }
                }
                int[] tabs = new int[widths.Length]; int position = 0;
                for (int i=0; i<tabs.Length; i++) { position += Math.Max(64,widths[i]); tabs[i]=position; }
                preview.SelectionTabs = tabs;
            } else preview.SelectionTabs = new int[0];
            preview.Select(0,0);
        }
        void ShowPreviewNotice(string message) {
            if(sourceIsText||picture.Image!=null)return;
            if (codeDecodeFailed) message += "\r\n\r\n代码预览支持 UTF-8 文本，请检查文件类型或编码。";
            previewNotice=message;hexExpanded=false;hexAvailable=fallbackFixed&&!String.IsNullOrEmpty(fallbackText);
            SetPreviewText(message,false);UpdateCopyTools();
        }
        string ContentToCopy() {
            if(picture.Image==null&&!sourceIsText&&fallbackFixed&&!hexExpanded)return "";
            if(preview.Visible && currentFlow!=null) return (preview.SelectionLength>0?preview.SelectedText:preview.Text).Replace("\ufffc", "");
            if (picture.Visible && picture.HasSelection) return picture.SelectedText;
            if (picture.Image != null) return preview.Visible && preview.SelectionLength > 0 ? preview.SelectedText : (String.IsNullOrWhiteSpace(pageText) ? "" : pageText);
            return preview.SelectionLength > 0 ? preview.SelectedText : preview.Text;
        }
        void UpdateCopyTools() {
            bool code = codeMetadata != null;
            if (jumpLineButton != null) {
                jumpLineButton.Visible = code;
                jumpLineButton.Enabled = code && codeLineNumbers.LineCount > 0;
            }
            if(hexToggle!=null){hexToggle.Visible=hexAvailable&&!loadingPage&&!sourceIsText&&picture.Image==null;hexToggle.Text=hexExpanded?"隐藏十六进制":"查看十六进制";}
            selectText.Visible = copyImage.Visible = !code;
            selectText.Enabled = picture.Image != null && !String.IsNullOrWhiteSpace(pageText);
            copyImage.Enabled = picture.Image != null;
            if (toMarkdown != null) {
                toMarkdown.Visible = !code;
                toMarkdown.Enabled = picture.Image != null && !loadingPage;
                // A multi-page PDF names the concrete page in the hint, not in the label.
                string hint = pageCount > 0 && currentPage >= 0
                    ? "转为 Markdown（第 " + (currentPage + 1) + " / " + pageCount + " 页）" : "转为 Markdown";
                toMarkdown.Text = "转为 Markdown";
                toMarkdown.AccessibleName = hint;
                imageTip.SetToolTip(toMarkdown, hint);
            }
            copyContent.Enabled = code ? preview.TextLength > 0 : !String.IsNullOrEmpty(ContentToCopy());
            copyContent.Text = (picture.Visible && picture.HasSelection) || (preview.Visible && preview.SelectionLength>0) ? "复制选中" : picture.Image != null ? (pageCount > 0 ? "复制本页" : "复制图片文字") : "复制内容";
        }
        void RenderFlow(bool force) {
            if(currentFlow==null || (!force && flowWidth==preview.Width))return;
            int start=preview.SelectionStart,length=preview.SelectionLength;
            preview.WordWrap=true;preview.ScrollBars=RichTextBoxScrollBars.Vertical;preview.Font=readingFont;preview.RightMargin=0;
            int width;using(var graphics=preview.CreateGraphics())width=(int)(Math.Max(120,preview.Width-SystemInformation.VerticalScrollBarWidth-14)*1440/graphics.DpiX);
            preview.Rtf=currentFlow.Build(width);
            flowWidth=preview.Width;
            start=Math.Min(start,preview.TextLength);preview.Select(start,Math.Min(length,preview.TextLength-start));
        }
        void LayoutPageImage() {
            if (closing || Disposing || IsDisposed || pageViewport.Disposing || pageViewport.IsDisposed || picture.Disposing || picture.IsDisposed || layingOutPage || picture.Image == null || !pageViewport.Visible) return;
            layingOutPage = true;
            try {
                if(pageViewport.Continuous){
                    Size reference=pageViewport.ReferenceSize;int width=pageViewport.ClientSize.Width+(pageViewport.VerticalScroll.Visible?SystemInformation.VerticalScrollBarWidth:0)-SystemInformation.VerticalScrollBarWidth-26;
                    if(fitPage)pageZoom=Math.Min((double)Math.Max(1,width)/reference.Width,(double)Math.Max(1,pageViewport.ClientSize.Height-2)/reference.Height);
                    if(fitWidth)pageZoom=(double)Math.Max(1,width)/pageViewport.MaxPageWidth;
                    pageViewport.LayoutPages(pageZoom,picture);zoomLabel.Text=Math.Round(pageZoom*100)+"%"+(fitPage?" · 适应":fitWidth?" · 宽度":"");return;
                }
                if (fitPage) {
                    pageViewport.AutoScrollPosition = Point.Empty;
                    pageViewport.AutoScrollMinSize = Size.Empty;
                    // Include space occupied by old scrollbars when returning to fit mode.
                    int width = pageViewport.ClientSize.Width + (pageViewport.VerticalScroll.Visible ? SystemInformation.VerticalScrollBarWidth : 0);
                    int height = pageViewport.ClientSize.Height + (pageViewport.HorizontalScroll.Visible ? SystemInformation.HorizontalScrollBarHeight : 0);
                    pageZoom = Math.Min((double)Math.Max(1,width-2)/picture.Image.Width, (double)Math.Max(1,height-2)/picture.Image.Height);
                }
                if(fitWidth) {
                    int available=pageViewport.ClientSize.Width+(pageViewport.VerticalScroll.Visible?SystemInformation.VerticalScrollBarWidth:0);
                    int height=pageViewport.ClientSize.Height+(pageViewport.HorizontalScroll.Visible?SystemInformation.HorizontalScrollBarHeight:0);
                    double zoom=(double)Math.Max(1,available-2)/picture.Image.Width;
                    if(picture.Image.Height*zoom>height)available-=SystemInformation.VerticalScrollBarWidth;
                    pageZoom=(double)Math.Max(1,available-2)/picture.Image.Width;
                }
                Size size = new Size(Math.Max(1,(int)Math.Round(picture.Image.Width*pageZoom)), Math.Max(1,(int)Math.Round(picture.Image.Height*pageZoom)));
                pageViewport.AutoScrollMinSize = size;
                picture.Size = size;
                Point scroll = pageViewport.AutoScrollPosition;
                picture.Location = new Point(Math.Max(0,(pageViewport.ClientSize.Width-size.Width)/2)+scroll.X,
                                             Math.Max(0,(pageViewport.ClientSize.Height-size.Height)/2)+scroll.Y);
                zoomLabel.Text = Math.Round(pageZoom*100) + "%" + (fitPage ? " · 适应" : fitWidth ? " · 宽度" : "");
            } finally { layingOutPage = false; }
        }
        void ZoomPage(double zoom, Point anchor) {
            if (picture.Image == null) return;
            picture.CancelPan();
            if(pageViewport.Continuous){int index=pageViewport.PageAt(-pageViewport.AutoScrollPosition.Y+anchor.Y);Rectangle old=pageViewport.PageBounds(index);double px=(double)(anchor.X-old.Left)/Math.Max(1,old.Width),py=(double)(anchor.Y-old.Top)/Math.Max(1,old.Height);fitWidth=fitPage=false;pageZoom=Math.Max(.1,Math.Min(4,zoom));LayoutPageImage();Rectangle updated=pageViewport.PageBounds(index);Point scroll=pageViewport.AutoScrollPosition;pageViewport.AutoScrollPosition=new Point(Math.Max(0,-scroll.X+updated.Left+(int)(px*updated.Width)-anchor.X),Math.Max(0,-scroll.Y+updated.Top+(int)(py*updated.Height)-anchor.Y));pageViewport.Moved(picture);return;}
            double x = (double)(anchor.X-picture.Left)/Math.Max(1,picture.Width);
            double y = (double)(anchor.Y-picture.Top)/Math.Max(1,picture.Height);
            fitWidth=false; fitPage = false; pageZoom = Math.Max(.1,Math.Min(4,zoom));
            pageViewport.AutoScrollPosition = Point.Empty;
            LayoutPageImage();
            pageViewport.AutoScrollPosition = new Point(Math.Max(0,(int)Math.Round(x*picture.Width-anchor.X)),Math.Max(0,(int)Math.Round(y*picture.Height-anchor.Y)));
        }
        void ResetPageWheel(){wheelPixels=0;}
        void ReadPageWheel(int delta,Keys modifiers,Point anchor){
            if(delta==0||closing||picture.Image==null||!pageViewport.Visible)return;
            if((modifiers&Keys.Control)!=0){wheelPixels=0;ZoomPage(pageZoom*(delta>0?1.25:.8),anchor);return;}
            if((loadingPage&&!pageViewport.Continuous)||picture.Capture)return;
            int lines=SystemInformation.MouseWheelScrollLines;if(lines==0)return;
            bool horizontal=(modifiers&Keys.Shift)!=0;int x=-pageViewport.AutoScrollPosition.X,y=-pageViewport.AutoScrollPosition.Y;
            double amount=-delta/120.0*(lines<0?Math.Max(1,(horizontal?pageViewport.ClientSize.Width:pageViewport.ClientSize.Height)-32):lines*Math.Max(16,Font.Height));if(wheelPixels*amount<0)wheelPixels=0;wheelPixels+=amount;int pixels=(int)wheelPixels;wheelPixels-=pixels;
            int maxX=Math.Max(0,pageViewport.DisplayRectangle.Width-pageViewport.ClientSize.Width),maxY=Math.Max(0,pageViewport.DisplayRectangle.Height-pageViewport.ClientSize.Height);
            pageViewport.AutoScrollPosition=new Point(Math.Max(0,Math.Min(maxX,x+(horizontal?pixels:0))),Math.Max(0,Math.Min(maxY,y+(horizontal?0:pixels))));pageViewport.Moved(picture);
        }
        void ResetViewPosition(){if(pageViewport.Continuous)pageViewport.ScrollToPage(currentPage,picture);else pageViewport.AutoScrollPosition=Point.Empty;}
        void ApplyPageView() {
            ResetFind();
            bool responsive=!showOriginalLayout && currentFlow!=null && currentFlow.HasContent && !String.IsNullOrWhiteSpace(pageText);
            if(responsive){pageViewport.ResetDocument();RenderFlow(true);}
            else if(pageCount>1&&picture.Image!=null){bool first=pageViewport.Configure(pageCount,picture.Image.Size);pageViewport.ActivePage=currentPage;if(currentPageResult!=null)pageViewport.StorePage(currentPage,currentPageResult,picture.Image);if(first)pageViewport.ScrollToPage(currentPage,picture);}
            preview.Visible=responsive;pageViewport.Visible=!responsive;picture.Visible=!responsive;zoomTools.Visible=!responsive;
            if(pageViewport.Continuous&&!showingCached&&PreviewVersion(currentPath)==pageJobsVersion){
                for(int index=Math.Max(0,currentPage-1);index<=Math.Min(pageCount-1,currentPage+1);index++){
                    PreviewJob job;if(index==currentPage||!pageJobs.TryGetValue(index,out job)||!job.Work.IsCompleted||job.Work.IsFaulted||job.Work.IsCanceled||job.Work.Result.ContainsKey("error"))continue;
                    var result=job.Work.Result;if(!result.ContainsKey("preview")||String.IsNullOrEmpty(Convert.ToString(result["preview"])))continue;
                    using(var stream=new MemoryStream(Convert.FromBase64String(Convert.ToString(result["preview"]))))using(var image=Image.FromStream(stream))pageViewport.StorePage(index,result,image);
                }
            }
            LayoutPageImage();
            if(pageViewport.Continuous)pageViewport.TrimPages();
            selectText.Text=showOriginalLayout ? "自适应预览" : "原始版式";
            UpdateCopyTools();
        }
        void CopyImage() {
            if (picture.Image == null) return;
            try { Clipboard.SetImage(picture.Image); documentMeta.Text = "已复制图片"; }
            catch (System.Runtime.InteropServices.ExternalException) { documentMeta.Text = "剪贴板被占用，请稍后重试。"; }
        }
        void CopyContent() {
            if (!copyContent.Enabled) return;
            try {
                string text = ContentToCopy();
                if (!String.IsNullOrEmpty(text)) { Clipboard.SetText(text); documentMeta.Text = codeMetadata != null ? codeMetadata + " · 已复制" : "已复制" + (pageCount > 0 ? "本页文字" : picture.Image!=null?"图片文字":"预览内容"); }
            } catch (System.Runtime.InteropServices.ExternalException) { documentMeta.Text = codeMetadata != null ? codeMetadata + " · 剪贴板被占用" : "剪贴板被占用，请稍后重试。"; }
        }
        // Copying a screenshot retries briefly: the clipboard is a shared, sometimes busy resource.
        static bool CopyImageToClipboard(Bitmap image) {
            for (int attempt = 0; attempt < 5; attempt++) {
                try { Clipboard.SetDataObject(new DataObject(DataFormats.Bitmap, image), true); return true; }
                catch (System.Runtime.InteropServices.ExternalException) { if (attempt == 4) return false; System.Threading.Thread.Sleep(60); }
            }
            return false;
        }
        void StartScreenshot() {
            if (capturing || closing || IsDisposed) return;
            capturing = true;
            // Remember who owned the foreground, so a screenshot started from another app hands focus back to it.
            IntPtr focusBefore = GlobalHotkey.ForegroundWindow();
            bool fromThisWindow = focusBefore == IntPtr.Zero || focusBefore == Handle;
            string status = null;
            try {
                var outcome = ScreenCaptureOverlay.Run(fromThisWindow ? (IWin32Window)this : null);
                if (outcome.LayoutChanged) status = "屏幕布局已变化，请重新截图";
                else if (outcome.Failed) status = "截图失败，请重试";
                else if (outcome.Image != null && outcome.PinLocation.HasValue) {
                    PinnedScreenshotWindow.ShowCapture(outcome.Image, outcome.PinLocation.Value, outcome.PinnedRecognition);
                    status = "已置顶截图";
                }
                else if (outcome.Image != null) {
                    using (outcome.Image) {
                        bool copied = CopyImageToClipboard(outcome.Image);
                        string saved = outcome.SavedPath;
                        if (saved != null)
                            status = copied ? "已保存到 " + Path.GetFileName(saved) + "，并已复制" : "已保存到 " + Path.GetFileName(saved) + "（剪贴板暂不可用）";
                        else
                            status = copied ? "已复制截图" : "剪贴板暂不可用，请重试";
                        AddClipImage(new Bitmap(outcome.Image), "截图");
                    }
                }
                // Cancelled: keep whatever is already on the clipboard and leave the status line alone.
            } catch (Exception) {
                status = "截图失败，请重试";
            } finally {
                capturing = false;
                if (status != null) { documentMeta.Text = status; ReportInBackground(status); }
                if (!closing && !IsDisposed) {
                    if (fromThisWindow && Visible) Activate();
                    else GlobalHotkey.Focus(focusBefore);
                }
            }
        }
        // ---------- pinned clipboard images ----------
        int ClipAvailable(Panel sidebar) {
            // The footer label is docked at the bottom, so the last usable row starts 44px above it.
            int bottom = sidebar.ClientSize.Height - 44 - 8;
            return Math.Max(0, bottom - recentFiles.Top);
        }
        void LayoutSidebar(Panel sidebar) {
            if (clipPanel == null) return;
            int available = ClipAvailable(sidebar);
            int panelHeight = clipPanelManual > 0 ? ClipTrayLayout.ClampPanel(clipPanelManual, available) : ClipTrayLayout.PanelHeight(available);
            int recentHeight = ClipTrayLayout.RecentHeight(available, panelHeight);
            if (recentFiles.Height != recentHeight) recentFiles.Height = recentHeight;
            int panelTop = recentFiles.Top + recentHeight + (recentHeight > 0 ? ClipTrayLayout.Gap : 0);
            clipPanel.SetBounds(12, panelTop, 164, panelHeight);
            LayoutClipPanel(panelHeight);
            if (clipSplitter != null) {
                bool showSplitter = recentHeight > 0 && panelHeight > 0;
                clipSplitter.Visible = showSplitter;
                if (showSplitter) clipSplitter.SetBounds(12, panelTop - ClipTrayLayout.Gap, 164, ClipTrayLayout.Gap);
            }
        }
        void LayoutClipPanel(int height) {
            if (clipPanel == null) return;
            bool heading = height >= 56;
            clipHeading.Visible = heading;
            clipClear.Visible = heading && clipItems.Count > 0;
            int top = heading ? 22 : 0;
            int buttonHeight = Math.Max(0, Math.Min(30, height - top));
            clipPaste.SetBounds(0, top, 164, buttonHeight);
            int stripTop = top + buttonHeight + 4;
            int stripHeight = Math.Max(0, height - stripTop);
            bool showStrip = stripHeight >= 28;
            clipStrip.Visible = showStrip;
            if (showStrip) clipStrip.SetBounds(0, stripTop, 164, stripHeight);
            bool showEmpty = showStrip && clipItems.Count == 0;
            clipEmpty.Visible = showEmpty;
            if (showEmpty) clipEmpty.SetBounds(4, stripTop + 4, 156, 36);
        }
        void PasteClipboardImage() {
            if (closing || IsDisposed) return;
            Bitmap image = ReadClipboardImage();
            if (image == null) { documentMeta.Text = "剪贴板里没有图片，可先截图或复制一张图片"; return; }
            AddClipImage(image, "粘贴");
        }
        static Bitmap ReadClipboardImage() {
            try {
                if (!Clipboard.ContainsImage()) return null;
                using (Image image = Clipboard.GetImage()) return image == null ? null : new Bitmap(image);
            } catch (System.Runtime.InteropServices.ExternalException) { return null; }
            catch (ArgumentException) { return null; }
        }
        void AddClipImage(Bitmap image, string source) {
            if (image == null) return;
            ClipItem item = new ClipItem { Image = image, Source = source, Time = DateTime.Now };
            if (source == "截图") item.Name = "截图 " + item.Time.ToString("HH:mm:ss.fff", System.Globalization.CultureInfo.InvariantCulture);
            clipItems.Insert(0, item);
            while (clipItems.Count > MaxClipItems) {
                ClipItem dropped = clipItems[clipItems.Count - 1];
                clipItems.RemoveAt(clipItems.Count - 1);
                if (dropped == activeClip) activeClip = null;
                ReleaseClipIfUnused(dropped);
            }
            ShowClipImage(item);
        }
        void RemoveClipImage(ClipItem item) {
            if (item == null || !clipItems.Contains(item)) return;
            clipItems.Remove(item);
            if (item == activeClip) activeClip = null;
            if (item == clipMenuTarget) clipMenuTarget = null;
            ReleaseClipIfUnused(item);
            RebuildClipStrip();
            LayoutClipPanel(clipPanel.Height);
            documentMeta.Text = "已从剪贴板图片中移除";
        }
        void ClearClipImages() {
            ClipItem[] removed = clipItems.ToArray();
            clipItems.Clear();
            foreach (ClipItem item in removed) ReleaseClipIfUnused(item);
            activeClip = null;
            clipMenuTarget = null;
            RebuildClipStrip();
            LayoutClipPanel(clipPanel.Height);
            documentMeta.Text = "已清空剪贴板图片";
        }
        void RebuildClipStrip() {
            while (clipStrip.Controls.Count > 0) clipStrip.Controls[0].Dispose();
            if (clipMenu == null) {
                clipMenu = new ContextMenuStrip();
                clipMenu.Items.Add("查看", null, delegate { ShowClipImage(clipMenuTarget); });
                clipMenu.Items.Add("移除", null, delegate { RemoveClipImage(clipMenuTarget); });
            }
            foreach (ClipItem item in clipItems) {
                ClipItem current = item;
                var box = new PictureBox { Width = 76, Height = 76, SizeMode = PictureBoxSizeMode.Zoom, BackColor = Color.White, Cursor = Cursors.Hand, Image = item.Image, Margin = new Padding(2) };
                box.AccessibleName = (item.Name ?? "剪贴板图片") + " · " + item.Image.Width + " × " + item.Image.Height;
                imageTip.SetToolTip(box, (item.Name ?? item.Source) + " · " + item.Time.ToString("HH:mm:ss") + " · " + item.Image.Width + " × " + item.Image.Height + " 像素\r\n点击查看，右键移除");
                box.Paint += delegate(object sender, PaintEventArgs e) {
                    using (Pen pen = new Pen(Color.Black, current == activeClip ? 2 : 1)) e.Graphics.DrawRectangle(pen, 0, 0, box.Width - 1, box.Height - 1);
                };
                box.MouseDown += delegate(object sender, MouseEventArgs e) { if (e.Button == MouseButtons.Right) clipMenuTarget = current; };
                box.Click += delegate { ShowClipImage(current); };
                box.ContextMenuStrip = clipMenu;
                clipStrip.Controls.Add(box);
            }
            clipEmpty.Visible = clipStrip.Visible && clipItems.Count == 0;
        }
        void ShowClipImage(ClipItem item) {
            if (closing || IsDisposed || item == null || item.Image == null) return;
            ImageTab tab = FindImageTab(null, item);
            if (tab == activeImageTab && tab != null) return;
            SelectImageTab(tab ?? AddImageTab(null, item));
            SetPanMode(false);
            ResetPageWheel();
            pageJobs.Clear(); pageJobOrder.Clear(); pageJobsVersion = null;
            retryTimer.Stop(); retryAttempts = 0; previewNotice = ""; showingCached = false;
            generation++; documentEpoch++;
            loadingPage = false;
            flowResize.Stop(); currentFlow = null; flowWidth = -1;
            currentPageResult = null; requestedPage = -1;
            currentPath = "";
            sourceIsText = false; fallbackText = ""; fallbackFixed = false; hexAvailable = hexExpanded = false;
            ResetCodePreview();
            hexToggle.Visible = false;
            pageText = ""; showOriginalLayout = true;
            Image old = picture.Image;
            picture.Image = new Bitmap(item.Image);
            if (old != null) old.Dispose();
            picture.SetTextLayer(null);
            pageCount = 1; currentPage = 0;
            pageViewport.ResetDocument();
            pageViewport.Configure(1, picture.Image.Size);
            pageViewport.AutoScrollPosition = Point.Empty;
            navigation.Visible = false; UpdatePageNavigation();
            preview.Visible = false; picture.Visible = true; pageViewport.Visible = true; zoomTools.Visible = true;
            fitPage = true; fitWidth = false; pageZoom = 1;
            selectText.Text = "自适应预览";
            selectText.Enabled = false;
            copyContent.Enabled = false; copyImage.Enabled = true;
            documentTitle.Text = item.Name ?? "剪贴板图片";
            documentMeta.Text = item.Time.ToString("HH:mm:ss") + " · " + item.Image.Width + " × " + item.Image.Height + " 像素 · Ctrl+C 复制整张";
            fileStats.Text = "剪贴板图片 · 仅保存在内存";
            chart.SetData(new byte[0]);
            details.Text = "来源：" + item.Source + "\r\n尺寸：" + item.Image.Width + " × " + item.Image.Height + " 像素\r\n时间：" + item.Time.ToString("yyyy-MM-dd HH:mm:ss") + "\r\n说明：仅保存在内存中，退出程序后清除。";
            cacheBanner.Visible = false;
            UpdateFileNavigation();
            activeClip = item;
            ApplyPageView();
            RebuildClipStrip();
            LayoutClipPanel(clipPanel.Height);
            if (picture.Visible) picture.Focus();
        }
        // The tray keeps the app — and its global shortcut — alive after the window is closed by accident.
        void CreateTray() {
            if (tray != null) return;
            ContextMenuStrip menu = new ContextMenuStrip();
            menu.Items.Add("打开 FileLens", null, delegate { ShowFromTray(); });
            // Let the tray menu close before freezing the desktop.
            trayScreenshot = (ToolStripMenuItem)menu.Items.Add("桌面截图", null, delegate { BeginInvoke(new Action(StartScreenshot)); });
            menu.Items.Add("更改截图快捷键…", null, delegate { ShowFromTray(); EditScreenshotShortcut(); });
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("退出", null, delegate { ExitFromTray(); });
            tray = new NotifyIcon();
            tray.Icon = Icon != null ? Icon : SystemIcons.Application;
            tray.Text = "FileLens 文件阅读";
            tray.ContextMenuStrip = menu;
            tray.DoubleClick += delegate { ShowFromTray(); };
            tray.MouseClick += delegate(object sender, MouseEventArgs e) { if (e.Button == MouseButtons.Left) ShowFromTray(); };
            tray.Visible = true;
        }
        void ShowFromTray() {
            if (IsDisposed) return;
            Show();
            if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
            if (activeImageTab != null) imageTabs.ScrollControlIntoView(activeImageTab.Button.Parent);
            LayoutPageImage();
            Activate();
            BringToFront();
        }
        internal void OpenFromLaunch(string file) {
            if (closing || IsDisposed) return;
            ShowFromTray();
            if (!String.IsNullOrEmpty(file)) LoadFile(file);
        }
        void ExitFromTray() {
            exiting = true;
            Close();
        }
        // Hidden windows have no status line, so the outcome is reported through the tray instead.
        void ReportInBackground(string message) {
            if (tray == null || Visible || String.IsNullOrEmpty(message)) return;
            tray.ShowBalloonTip(3000, "FileLens 截图", message, ToolTipIcon.None);
        }
        void UpdateScreenshotShortcutText() {
            string chord = GlobalHotkey.ShortcutText(screenshotShortcut);
            screenshot.Text = "桌面截图   " + chord;
            screenshot.AccessibleName = "桌面截图 " + chord;
            imageTip.SetToolTip(screenshot, chord + " · 右键更改截图快捷键");
            trayScreenshot.ShortcutKeyDisplayString = chord;
        }
        void EditScreenshotShortcut() {
            if (capturing || closing || editingScreenshotShortcut) return;
            editingScreenshotShortcut = true;
            try {
                using (var dialog = new ScreenshotShortcutDialog(screenshotShortcut, CheckScreenshotShortcut, ChangeScreenshotShortcut))
                    dialog.ShowDialog(this);
            } finally { editingScreenshotShortcut = false; }
        }
        internal string CheckScreenshotShortcut(Keys candidate) {
            return SetScreenshotShortcut(candidate, false);
        }
        internal string ChangeScreenshotShortcut(Keys candidate) {
            return SetScreenshotShortcut(candidate, true);
        }
        string SetScreenshotShortcut(Keys candidate, bool save) {
            if (!GlobalHotkey.IsScreenshotShortcut(candidate)) return "请选择可用的组合键，避开 FileLens 已有快捷键。";
            if (candidate == screenshotShortcut && hotkeyRegistered) return null;
            int newId = screenshotHotkeyId == FirstScreenshotHotkeyId ? SecondScreenshotHotkeyId : FirstScreenshotHotkeyId;
            IntPtr handle = Handle;
            if (!GlobalHotkey.TryRegisterScreenshot(handle, newId, candidate))
                return GlobalHotkey.ShortcutText(candidate) + " 已被占用或由系统保留，请换一个。";
            if (!save) {
                GlobalHotkey.Unregister(handle, newId);
                return null;
            }
            if (!GlobalHotkey.SaveScreenshotShortcut(screenshotSettingsKey, candidate)) {
                GlobalHotkey.Unregister(handle, newId);
                return "无法保存快捷键设置，请重试。";
            }
            UnregisterScreenshotHotkey();
            screenshotShortcut = candidate;
            screenshotHotkeyId = newId;
            hotkeyHandle = handle;
            hotkeyRegistered = true;
            UpdateScreenshotShortcutText();
            documentMeta.Text = "截图快捷键已设为 " + GlobalHotkey.ShortcutText(candidate);
            return null;
        }
        protected override void OnHandleCreated(EventArgs e) {
            base.OnHandleCreated(e);
            RegisterScreenshotHotkey();
        }
        void RegisterScreenshotHotkey() {
            if (hotkeyRegistered || !IsHandleCreated) return;
            hotkeyHandle = Handle;
            hotkeyRegistered = GlobalHotkey.TryRegisterScreenshot(hotkeyHandle, screenshotHotkeyId, screenshotShortcut);
            if (!hotkeyRegistered && documentMeta != null && documentMeta.Text.Length > 0)
                documentMeta.Text = "全局快捷键 " + GlobalHotkey.ShortcutText(screenshotShortcut) + " 不可用，可右键「桌面截图」更改";
        }
        void UnregisterScreenshotHotkey() {
            if (!hotkeyRegistered) return;
            hotkeyRegistered = false;
            GlobalHotkey.Unregister(hotkeyHandle, screenshotHotkeyId);
            hotkeyHandle = IntPtr.Zero;
        }
        protected override void OnHandleDestroyed(EventArgs e) {
            UnregisterScreenshotHotkey();
            base.OnHandleDestroyed(e);
        }
        protected override void WndProc(ref Message m) {
            if (hotkeyRegistered && GlobalHotkey.IsHotkeyMessage(m.Msg, m.WParam, screenshotHotkeyId)) {
                if (!editingScreenshotShortcut && Enabled) StartScreenshot();
                return;
            }
            base.WndProc(ref m);
        }
        void UpdateDocument(string path, long length, byte[] data) {
            documentTitle.Text = Path.GetFileName(path);
            documentMeta.Text = "文件阅读  ·  " + File.GetLastWriteTime(path).ToString("yyyy.MM.dd HH:mm") + "  ·  只读";
            fileStats.Text = length.ToString("N0") + " 字节  /  " + data.Length.ToString("N0") + " 字节采样";
            chart.SetData(data);
            recentPaths.RemoveAll(delegate(string p) { return String.Equals(p, path, StringComparison.OrdinalIgnoreCase); });
            recentPaths.Insert(0, path); if (recentPaths.Count > 8) recentPaths.RemoveAt(8);
            while (recentFiles.Controls.Count > 0) recentFiles.Controls[0].Dispose();
            foreach (string p in recentPaths) {
                string target = p; var item = ActionButton(Path.GetFileName(p)); item.Width = 140; item.Height = 36;
                item.AutoEllipsis = true; item.TextAlign = ContentAlignment.MiddleLeft;
                if (p == path) { item.BackColor = Color.Black; item.ForeColor = Color.White; item.FlatAppearance.MouseOverBackColor = Color.Black; item.FlatAppearance.MouseDownBackColor = Color.Black; }
                item.Click += delegate { LoadFile(target); }; recentFiles.Controls.Add(item);
            }
        }
        void SetPanMode(bool enabled){
            picture.PanMode=enabled;if(panToggle==null)return;
            panToggle.BackColor=enabled?Color.Black:Color.White;panToggle.ForeColor=enabled?Color.White:Color.Black;
            panToggle.FlatAppearance.MouseOverBackColor=panToggle.BackColor;panToggle.FlatAppearance.MouseDownBackColor=panToggle.BackColor;
        }
        ImageTab FindImageTab(string path, ClipItem clip) {
            return openImages.Find(delegate(ImageTab tab) {
                return clip != null ? tab.Clip == clip : tab.Clip == null && String.Equals(tab.Path, path, StringComparison.OrdinalIgnoreCase);
            });
        }
        ImageTab AddImageTab(string path, ClipItem clip) {
            string title = clip == null ? Path.GetFileName(path) : clip.Name ?? (clip.Source + " · " + clip.Time.ToString("HH:mm:ss"));
            var button = ActionButton(title);
            button.TextAlign = ContentAlignment.MiddleLeft;
            button.SetBounds(0, 0, 144, 29);
            var close = ActionButton("×");
            close.SetBounds(button.Right, 0, 40, button.Height);
            close.AccessibleName = "关闭图片标签 " + title;
            var header = new Panel { Size = new Size(close.Right, close.Height), Margin = new Padding(0, 2, 5, 2) };
            header.Controls.Add(button);
            header.Controls.Add(close);
            var tab = new ImageTab { Path = path, Clip = clip, Button = button, Close = close };
            button.Click += delegate { ActivateImageTab(tab); };
            close.Click += delegate { CloseImageTab(tab); };
            imageTip.SetToolTip(button, path ?? title);
            openImages.Add(tab);
            imageTabs.Controls.Add(header);
            imageTabs.Visible = true;
            return tab;
        }
        void SelectImageTab(ImageTab tab) {
            if (activeImageTab != null) {
                activeImageTab.Button.BackColor = activeImageTab.Close.BackColor = paper;
                activeImageTab.Button.AccessibleDescription = "切换到此图片";
            }
            activeImageTab = tab;
            if (tab == null) return;
            tab.Button.BackColor = tab.Close.BackColor = ink;
            tab.Button.AccessibleDescription = "当前图片";
            imageTabs.ScrollControlIntoView(tab.Button.Parent);
        }
        void ActivateImageTab(ImageTab tab) {
            bool keepTabFocus = imageTabs.ContainsFocus;
            if (tab != activeImageTab) {
                if (tab.Clip != null) ShowClipImage(tab.Clip);
                else LoadFile(tab.Path);
            }
            if (keepTabFocus) tab.Button.Focus();
        }
        void CloseImageTab(ImageTab tab) {
            bool wasActive = tab == activeImageTab;
            bool moveFocus = tab.Button.Parent.ContainsFocus;
            int index = openImages.IndexOf(tab);
            if (wasActive) SelectImageTab(null);
            openImages.RemoveAt(index);
            tab.Button.Parent.Dispose();
            ReleaseClipIfUnused(tab.Clip);
            imageTabs.Visible = openImages.Count > 0;
            if (wasActive && openImages.Count > 0) ActivateImageTab(openImages[Math.Min(index, openImages.Count - 1)]);
            else if (wasActive) {
                activeClip = null;
                clipStrip.Invalidate(true);
                ResetFileLoading();
                ResetFileView(null, 0);
                documentTitle.Text = "打开文件，开始阅读";
                documentMeta.Text = "文本、图片、PDF 与 Office 文件";
                details.Text = "格式、内容识别与扩展名比较将在打开文件后显示。";
                fileStats.Text = "尚未选择文件";
                chart.SetData(new byte[0]);
                SetPreviewText("", false);
                UpdateFileNavigation();
            }
            if (moveFocus && openImages.Count > 0) (activeImageTab ?? openImages[Math.Min(index, openImages.Count - 1)]).Button.Focus();
        }
        void ReleaseClipIfUnused(ClipItem clip) {
            if (clip != null && !clipItems.Contains(clip) && FindImageTab(null, clip) == null) clip.Image.Dispose();
        }
        void LoadFile(string path) {
            try { path = Path.GetFullPath(path); } catch (ArgumentException e) { whenAllowed(e); return; }
            activeClip = null;
            clipStrip.Invalidate(true);
            SelectImageTab(FindImageTab(path, null));
            ResetFileLoading();
            LoadFileAttempt(path,0);
            UpdateFileNavigation();
        }
        void ResetFileLoading() {
            SetPanMode(false);
            pageJobs.Clear();pageJobOrder.Clear();pageJobsVersion=null;
            retryTimer.Stop(); retryAttempts = 0;
        }
        void RequestPage(int page) {
            if(page<0 || page>=pageCount)return;
            if(pageViewport.Continuous)pageViewport.ScrollToPage(page,picture);
            ResetPageWheel();
            ResetFind();
            retryTimer.Stop(); retryAttempts = 0; showingCached = false; cacheBanner.Visible = false;
            StartWorker(page);
        }
        void ResetFileView(string path, int page) {
            ResetPageWheel();documentEpoch++;pageViewport.ResetDocument();currentPageResult=null;requestedPage=-1;
            retryTimer.Stop(); showingCached = false; cacheBanner.Visible = false;
            sourceIsText = false; fallbackText = "";fallbackFixed=false;hexAvailable=hexExpanded=false;hexToggle.Visible=false; loadingPage=false;
            ResetCodePreview();
            flowResize.Stop(); currentFlow=null; flowWidth=-1;
            fitWidth=false; fitPage=true; pageZoom=1; pageViewport.AutoScrollPosition=Point.Empty; pageViewport.Visible=false; zoomTools.Visible=false;
            picture.SetTextLayer(null);
            pageText = ""; showOriginalLayout = true; selectText.Text = "自适应预览"; selectText.Enabled = false; copyContent.Enabled = false; copyImage.Enabled = false;
            generation++; currentPath = path; currentPage = page; pageCount = 0; navigation.Visible = false;ResetFind();UpdatePageNavigation();
            picture.Visible = false; if (picture.Image != null) { picture.Image.Dispose(); picture.Image = null; }
            preview.Visible = true;
        }
        void LoadFileAttempt(string path, int page) {
            ResetFileView(path, page);
            documentTitle.Text = Path.GetFileName(path);
            SetPreviewText("正在读取文件，请稍候…",false); chart.SetData(new byte[0]); fileStats.Text = "正在读取…"; details.Text = "正在读取…"; documentMeta.Text = "正在生成预览并识别文字，首次转换可能需要一些时间…"; Refresh();
            try {
                FileAttributes attrs = File.GetAttributes(path);
                if ((attrs & (FileAttributes.Directory | FileAttributes.Device | FileAttributes.ReparsePoint)) != 0) throw new IOException("仅支持普通文件，不支持目录或链接。");
                byte[] data; long length;
                using (FileStream stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete)) {
                    length = stream.Length;
                    int count = (int)Math.Min(length, Limit + 1L);
                    data = new byte[count]; int n = 0, read;
                    while (n < count && (read = stream.Read(data, n, count - n)) > 0) n += read;
                    if (n != count) throw new IOException("文件读取期间发生变化。");
                    if (stream.Length != length) throw new IOException("文件读取期间发生变化。");
                }
                UpdateDocument(path, length, data);
                bool complete = length <= Limit;
                CodeLanguage language = CodeSyntax.LanguageForPath(path);
                if (language != CodeLanguage.None && Detector.IdentifySignature(data) == null) {
                    string code = Detector.DecodeUtf8(data, Math.Min(data.Length, Limit), complete);
                    if (code != null) {
                        if (activeImageTab != null) SelectImageTab(null);
                        OpenCodePreview(code, language, complete);
                        return;
                    }
                    codeDecodeFailed = true;
                }
                Detection result = Detector.Identify(data, complete);
                if (result.Mime.StartsWith("image/", StringComparison.Ordinal)) {
                    SelectImageTab(FindImageTab(path, null) ?? AddImageTab(path, null));
                    if (RestoreImageTabPreview(path, page)) return;
                } else if (activeImageTab != null) SelectImageTab(null);
                details.Text = "扩展名：" + (Path.GetExtension(path) == "" ? "（无）" : Path.GetExtension(path)) +
                    "\r\n内容识别：" + result.Name + "\r\nMIME：" + result.Mime + "\r\n比较：" + Detector.Match(result, Path.GetExtension(path)) + "";
                if (result.Text) {
                    string s = new UTF8Encoding(false,true).GetString(data);
                    if (s.Length > 0 && s[0] == '\ufeff') s = s.Substring(1);
                    string[] lines = s.Split('\n');
                    if (lines.Length > 100000) { s = String.Join("\n", lines, 0, 100000) + "\r\n[已截断：最多 100,000 行]"; }
                    SetPreviewText(s.Replace("\r\n","\n").Replace("\n","\r\n"), false);
                } else {
                    int n = Math.Min(data.Length, 65536); StringBuilder hex = new StringBuilder();
                    for (int i = 0; i < n; i += 16) {
                        hex.Append(i.ToString("X8")).Append("  ");
                        for (int j = 0; j < 16; j++) hex.Append(i+j < n ? data[i+j].ToString("X2") + " " : "   ");
                        hex.Append(" ");
                        for (int j = 0; j < 16 && i+j < n; j++) { byte c = data[i+j]; hex.Append(c >= 32 && c <= 126 ? (char)c : '.'); }
                        hex.AppendLine();
                    }
                    if (length > n) hex.AppendLine("[仅显示前 64 KiB]");
                    fallbackText=hex.ToString();fallbackFixed=true;
                    SetPreviewText("正在生成页面预览，请稍候…",false);
                }
                sourceIsText = result.Text;
                if(sourceIsText){fallbackText=preview.Text;fallbackFixed=!preview.WordWrap;}
                UpdateCopyTools();
                if (sourceIsText) SavePreview(null,0);
                StartWorker(page);
            } catch (Exception e) {
                int code = e.HResult & 0xffff;
                if (e is IOException && (code == 32 || code == 33)) HandleLocked(page);
                else whenAllowed(e);
            }
        }
        void ResetCodePreview() {
            CancelCodeHighlight();
            if (codeMetadata != null) {
                codeMetadata = null;
                lineJumpBar.Visible = false;
                preview.BackColor = paper;
                preview.ForeColor = ink;
                codeHighlightNotice.Visible = false;
                codeLineNumbers.ShowLines("");
                preview.AccessibleName = null;
                UpdateCopyTools();
            }
            codeDecodeFailed = false;
        }
        void OpenCodePreview(string source, CodeLanguage language, bool complete) {
            bool hasBom = source.Length > 0 && source[0] == '\ufeff';
            if (hasBom) source = source.Substring(1);
            source = source.Replace("\r\n", "\n").Replace('\r', '\n');
            string languageName;
            switch (language) {
                case CodeLanguage.CSharp: languageName = "C#"; break;
                case CodeLanguage.Cpp: languageName = "C++"; break;
                case CodeLanguage.CHeader: languageName = "C/C++"; break;
                default: languageName = language.ToString(); break;
            }
            string metadata = languageName + (hasBom ? " · UTF-8 BOM" : " · UTF-8") + " · 只读";
            int lastLineEnd = 0;
            for (int line = 0; line < CodeLineLimit && lastLineEnd < source.Length; line++) {
                int newline = source.IndexOf('\n', lastLineEnd);
                lastLineEnd = newline < 0 ? source.Length : newline + 1;
            }
            if (lastLineEnd < source.Length) {
                source = source.Substring(0, lastLineEnd);
                metadata += " · 仅预览前 100,000 行";
            } else if (!complete) metadata += " · 仅预览前 5 MiB";
            if (source.Length == 0) metadata += " · 文件为空";

            details.Text = "扩展名：" + Path.GetExtension(currentPath) + "\r\n" + metadata;
            ShowCodePreview(source, metadata);
            SavePreview(null, 0);
        }
        void ShowCodePreview(string source, string metadata) {
            codeMetadata = documentMeta.Text = metadata;
            sourceIsText = true;
            fallbackText = source;
            fallbackFixed = true;
            preview.AccessibleName = "源码预览";
            SetCodeContrast(SystemInformation.HighContrast);
            SetPreviewText(source, true);
            codeLineNumbers.ShowLines(source);
            ResetFind();
            UpdateCopyTools();
            StartCodeHighlight(source);
        }
        void SetCodeContrast(bool highContrast) {
            codeHighContrast = highContrast;
            preview.BackColor = highContrast ? SystemColors.Window : paper;
            preview.ForeColor = highContrast ? SystemColors.WindowText : ink;
        }
        protected override void OnSystemColorsChanged(EventArgs e) {
            base.OnSystemColorsChanged(e);
            if (codeMetadata == null || closing) return;
            bool highContrast = SystemInformation.HighContrast;
            if (!highContrast && !codeHighContrast) return;
            CancelCodeHighlight();
            SetCodeContrast(highContrast);
            preview.UpdateCodeView(() => SetPreviewText(fallbackText, true));
            StartCodeHighlight(fallbackText);
        }
        void CancelCodeHighlight() {
            var request = codeHighlightRequest;
            codeHighlightRequest = null;
            if (request != null) request.Cancel();
        }
        void ShowCodeHighlightNotice(string message) {
            codeHighlightNotice.Text = message;
            codeHighlightNotice.Visible = message.Length > 0;
        }
        async void StartCodeHighlight(string source) {
            ShowCodeHighlightNotice("");
            if (source.Length == 0 || codeHighContrast) return;
            if (source.Length > CodeSyntax.ByteLimit || codeLineNumbers.LineCount > CodeSyntax.LineLimit) {
                ShowCodeHighlightNotice("文件超出高亮上限，显示为纯文本。");
                return;
            }

            int ticket = generation, indent;
            using (var graphics = preview.CreateGraphics())
                indent = (int)Math.Round((columnsFont.Height / 2) * 1440 / graphics.DpiX);
            CodeLanguage language = CodeSyntax.LanguageForPath(currentPath);
            if (language == CodeLanguage.None) return;
            var request = new CancellationTokenSource();
            codeHighlightRequest = request;
            var token = request.Token;
            try {
                await Task.Yield();
                string rtf = await Task.Run(() => CodeSyntax.BuildRtf(source, language, indent, token), token);
                while (!token.IsCancellationRequested && !closing && preview.Capture) await Task.Delay(40, token);
                if (token.IsCancellationRequested || ticket != generation || closing || IsDisposed || Disposing ||
                    codeMetadata == null || SystemInformation.HighContrast) return;
                if (rtf == null) {
                    ShowCodeHighlightNotice("文件超出高亮上限，显示为纯文本。");
                } else if (rtf.Length > 0) {
                    preview.UpdateCodeView(delegate {
                        try {
                            preview.Rtf = rtf;
                            if (String.Equals(preview.Text, source, StringComparison.Ordinal)) return;
                        } catch (ArgumentException) {}
                        SetPreviewText(source, true);
                        ShowCodeHighlightNotice("当前内容无法应用高亮，显示为纯文本。");
                    });
                }
            } catch (OperationCanceledException) {
            } finally {
                if (codeHighlightRequest == request) codeHighlightRequest = null;
                request.Dispose();
            }
        }
        bool RestoreImageTabPreview(string path, int page) {
            if (activeImageTab.CachedVersion == null || activeImageTab.CachedVersion != PreviewVersion(path)) return false;
            CachedPreview cached = previewCache.Get(path, page);
            if (cached == null || cached.Result == null || cached.SavedUtc != activeImageTab.CachedAt) return false;
            ApplyWorkerResult(cached.Result);
            return true;
        }
        static string PreviewVersion(string file) {
            try {
                using(var stream=new FileStream(file,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete)){
                    var info=new FileInfo(file);
                    return Path.GetFullPath(file).ToUpperInvariant()+"|"+stream.Length+"|"+info.LastWriteTimeUtc.Ticks+"|"+info.CreationTimeUtc.Ticks;
                }
            }catch(IOException){return null;}catch(UnauthorizedAccessException){return null;}
        }
        PreviewJob GetPageJob(string python,string script,string file,int page) {
            string version=PreviewVersion(file);
            if(version!=pageJobsVersion){pageJobs.Clear();pageJobOrder.Clear();pageJobsVersion=version;pageViewport.ClearPageData();}
            PreviewJob job;
            if(version!=null&&pageJobs.TryGetValue(page,out job)){
                if(!job.Work.IsFaulted&&!job.Work.IsCanceled&&(!job.Work.IsCompleted||!job.Work.Result.ContainsKey("error"))){pageJobOrder.Remove(page);pageJobOrder.Add(page);return job;}
                if(job.Work.IsFaulted){var ignored=job.Work.Exception;}
                pageJobs.Remove(page);pageJobOrder.Remove(page);
            }
            job=new PreviewJob();
            job.Work=Task.Factory.StartNew(delegate{var result=LocalPreviewWorker.ReadPage(python,script,file,page);job.RenderedUtc=DateTime.UtcNow.ToString("o");return result;});
            if(version!=null){
                pageJobs[page]=job;pageJobOrder.Add(page);
                while(pageJobOrder.Count>4){pageJobs.Remove(pageJobOrder[0]);pageJobOrder.RemoveAt(0);}
            }
            return job;
        }
        void PrefetchPage(string python,string script,string file,int page,int direction) {
            if(closing||pageCount<2||(pendingPrefetch!=null&&!pendingPrefetch.IsCompleted))return;
            int target=page+direction;if(target<0||target>=pageCount)target=page-direction;
            if(target<0||target>=pageCount||PreviewVersion(file)==null)return;
            var job=GetPageJob(python,script,file,target);
            string version=pageJobsVersion;int epoch=documentEpoch;
            pendingPrefetch=job.Work.ContinueWith(t=>{
                if(t.IsFaulted){var ignored=t.Exception;return;}
                if(t.IsCanceled||t.Result.ContainsKey("error")||closing||IsDisposed)return;
                try{BeginInvoke(new MethodInvoker(delegate{
                    if(closing||IsDisposed||file!=currentPath||epoch!=documentEpoch||version!=pageJobsVersion||!pageViewport.Continuous||showingCached)return;
                    var result=t.Result;if(!result.ContainsKey("preview")||String.IsNullOrEmpty(Convert.ToString(result["preview"])))return;
                    using(var stream=new MemoryStream(Convert.FromBase64String(Convert.ToString(result["preview"]))))using(var image=Image.FromStream(stream))pageViewport.StorePage(target,result,image);
                    LayoutPageImage();pageViewport.Moved(picture);
                }));}catch(InvalidOperationException){if(!closing&&!IsDisposed)throw;}
            },TaskScheduler.Default);
        }
        void StartWorker(int page) {
            loadingPage=true;hexAvailable=hexExpanded=false;hexToggle.Visible=false;pageNumber.Enabled=false;jumpPage.Enabled=false;
            requestedPage=page;
            int ticket = ++generation;
            string file = currentPath;
            int direction=page<currentPage?-1:1;
            string baseDir = AppDomain.CurrentDomain.BaseDirectory;
            string python = LocalPreviewWorker.PythonPath(baseDir);
            string script = Path.Combine(baseDir, "worker.py");
            if (!File.Exists(python) || !File.Exists(script)) {
                loadingPage=false;
                details.Text += "\r\nMagika 和可视化预览不可用：请先运行 setup.ps1。";
                documentMeta.Text="缺少本地预览组件，请先运行 setup.ps1。";ShowPreviewNotice(documentMeta.Text);
                return;
            }
            picture.ClearSelection();
            previous.Enabled = false; next.Enabled = false; copyContent.Enabled = false; selectText.Enabled = false; copyImage.Enabled = false;
            var job=GetPageJob(python,script,file,page);
            string version = pageJobsVersion;
            job.Work.ContinueWith(task => {
                if (IsDisposed || Disposing || closing) return;
                try { BeginInvoke(new MethodInvoker(delegate {
                if (ticket != generation || closing || IsDisposed || Disposing) return;
                loadingPage=false;UpdatePageNavigation();
                previous.Enabled = currentPage > 0; next.Enabled = currentPage + 1 < pageCount;
                UpdateCopyTools();
                if (task.IsFaulted) { ResetPageWheel(); details.Text += "\r\n本地识别进程失败或超时。"; documentMeta.Text="本地识别进程失败或超时。";ShowPreviewNotice(documentMeta.Text);pageViewport.SetPageError(page,documentMeta.Text); return; }
                var r = task.Result;
                if (r.ContainsKey("error")) {
                    int code = r.ContainsKey("winerror") ? Convert.ToInt32(r["winerror"]) : 0;
                    bool retryable = code == 32 || code == 33;
                    if (!retryable && r.ContainsKey("detail") && Convert.ToString(r["detail"]) == "PermissionError") {
                        try { using(var probe = new FileStream(file,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete)) {} retryable = true; }
                        catch (IOException e) { int accessCode=e.HResult&0xffff; retryable=accessCode==32||accessCode==33; }
                        catch (UnauthorizedAccessException) {}
                    }
                    if (retryable) HandleLocked(page);
                    else {
                        ResetPageWheel();
                        string reason = r.ContainsKey("reason") ? Convert.ToString(r["reason"]) : "";
                        details.Text += "\r\n" + r["error"] + (reason.Length > 0 ? "\r\n原因：" + reason : "");
                        documentMeta.Text = Convert.ToString(r["error"]) + (reason.Length > 0 ? "\r\n" + reason : "");
                        ShowPreviewNotice(documentMeta.Text);pageViewport.SetPageError(page,documentMeta.Text);
                    }
                    return;
                }
                ApplyWorkerResult(r);
                if(picture.Image==null&&!sourceIsText)ShowPreviewNotice("此文件暂不支持正文预览。"+(r.ContainsKey("message")?"\r\n"+Convert.ToString(r["message"]):""));
                retryTimer.Stop(); showingCached = false; cacheBanner.Visible = false;
                bool visual = r.ContainsKey("preview") && !String.IsNullOrEmpty(Convert.ToString(r["preview"]));
                if (visual || r.ContainsKey("text_preview") || sourceIsText) SavePreviewAt(r,page,job.RenderedUtc);
                if (visual && activeImageTab != null && activeImageTab.Path == file && pageCount == 0) {
                    activeImageTab.CachedVersion = version;
                    activeImageTab.CachedAt = job.RenderedUtc;
                }
                if(visual)PrefetchPage(python,script,file,page,direction);
                })); } catch (InvalidOperationException) {
                    if (!IsDisposed && !Disposing && !closing) throw;
                }
            }, TaskScheduler.Default);
        }
        void ApplyWorkerResult(Dictionary<string,object> r) {
            ResetFind();
            string file = currentPath;
                if (r.ContainsKey("label")) {
                    var ext = Path.GetExtension(file).TrimStart('.').ToLowerInvariant();
                    string compare = "无法比较";
                    if (ext.Length > 0 && r.ContainsKey("extensions")) {
                        compare = Detector.MatchExtensions(r["extensions"], ext);
                    }
                    details.Text = Convert.ToString(r["engine"]) + " 识别：" + r["description"] + " (" + r["label"] + ")    MIME：" + r["mime"] +
                        "\r\n扩展名：" + (ext.Length == 0 ? "（无）" : "." + ext) + "\r\n比较：" + compare + "    识别结果不代表文件安全。";
                }
                if (r.ContainsKey("message")) { details.Text += "\r\n" + r["message"]; documentMeta.Text = Convert.ToString(r["message"]); }
                if (r.ContainsKey("text_preview")) {
                    sourceIsText=true;hexAvailable=hexExpanded=false;
                    if (picture.Image != null) { picture.Image.Dispose(); picture.Image = null; }
                    flowResize.Stop(); currentFlow=null; flowWidth=-1;
                    pageCount = 0; pageText = ""; showOriginalLayout = false;UpdatePageNavigation();ResetFind(); selectText.Text = "原始版式";
                    SetPreviewText(Convert.ToString(r["text_preview"]).Replace("\r\n", "\n").Replace("\n", "\r\n"), false);
                    preview.Select(0, 0); preview.Visible = true; picture.Visible = false; pageViewport.Visible = false; zoomTools.Visible = false; navigation.Visible = false;
                    UpdateCopyTools();
                }
                if (r.ContainsKey("preview") && Convert.ToString(r["preview"]).Length > 0) {
                    hexAvailable=hexExpanded=false;
                    byte[] bytes = Convert.FromBase64String(Convert.ToString(r["preview"]));
                    using (var stream = new MemoryStream(bytes)) using (var img = Image.FromStream(stream)) {
                        var old = picture.Image; picture.Image = new Bitmap(img); if (old != null) old.Dispose();
                    }
                    preview.Visible = false; picture.Visible = true;
                    picture.SetTextLayer(r.ContainsKey("text_spans") ? r["text_spans"] : null);
                    currentPageResult=r;
                    currentPage = Convert.ToInt32(r["page"]); pageCount = Convert.ToInt32(r["pages"]);
                    navigation.Visible = pageCount > 0;
                    UpdatePageNavigation();
                    previous.Enabled = currentPage > 0; next.Enabled = currentPage + 1 < pageCount;
                    pageText = r.ContainsKey("page_text") ? Convert.ToString(r["page_text"]).Replace("\r\n", "\n").Replace("\n", "\r\n") : "";
                    currentFlow=r.ContainsKey("reflow_blocks") ? new ReflowDocument(r["reflow_blocks"],picture.Image) : null;
                    flowWidth=-1;
                    ApplyPageView();
                    if(pageViewport.Continuous)documentMeta.Text="原始版式 · 连续阅读 · 第 "+(currentPage+1)+" / "+pageCount+" 页"+(r.ContainsKey("message")?" · "+Convert.ToString(r["message"]):"");
                    if (r.ContainsKey("text_message")) documentMeta.Text=Convert.ToString(r["text_message"])+(r.ContainsKey("reflow_message")?"\r\n"+Convert.ToString(r["reflow_message"]):"");
                    else if (r.ContainsKey("reflow_message")) documentMeta.Text=Convert.ToString(r["reflow_message"]);
                    else if (pageCount > 0 && String.IsNullOrWhiteSpace(pageText)) documentMeta.Text = "本页没有可提取文字，可复制图片。";
                }
        }
        void SavePreview(Dictionary<string,object> result, int page) {SavePreviewAt(result,page,DateTime.UtcNow.ToString("o"));}
        void SavePreviewAt(Dictionary<string,object> result,int page,string renderedUtc) {
            if (showingCached) return;
            previewCache.Save(new CachedPreview { Path=currentPath, Page=page, SavedUtc=renderedUtc,
                Text=fallbackText, FixedColumns=fallbackFixed, Details=details.Text, Stats=fileStats.Text, Result=result, CodeMetadata=codeMetadata });
        }
        void HandleLocked(int page) {
            pageViewport.ClearPageData();
            retryPage = page;
            bool loaded = false;
            var cached = previewCache.Get(currentPath,page);
            if (cached != null) {
                try {
                    fallbackText=cached.Text; fallbackFixed=cached.FixedColumns;
                    if (cached.CodeMetadata != null) ShowCodePreview(cached.Text, cached.CodeMetadata);
                    else SetPreviewText(cached.FixedColumns&&cached.Result!=null?"正在恢复缓存预览，请稍候…":cached.Text,cached.FixedColumns&&cached.Result==null);
                    details.Text=cached.Details; fileStats.Text=cached.Stats;
                    if (cached.Result != null) ApplyWorkerResult(cached.Result);
                    showingCached = true; loaded = true;
                    DateTime saved = DateTime.Parse(cached.SavedUtc,System.Globalization.CultureInfo.InvariantCulture,System.Globalization.DateTimeStyles.RoundtripKind);
                    cacheBanner.Text = "缓存预览 · " + saved.ToLocalTime().ToString("yyyy-MM-dd HH:mm:ss") + "（非当前内容）\r\n";
                } catch (ArgumentException) {} catch (InvalidOperationException) {} catch (FormatException) {} catch (KeyNotFoundException) {} catch (InvalidCastException) {} catch (OverflowException) {} catch (System.Runtime.InteropServices.ExternalException) {}
            }
            if (!loaded) {
                showingCached = false; currentFlow=null; flowWidth=-1; pageText="";pageCount=0;UpdatePageNavigation();
                var old=picture.Image; picture.Image=null; if(old!=null)old.Dispose();
                picture.SetTextLayer(null); picture.Visible=false; pageViewport.Visible=false; zoomTools.Visible=false; navigation.Visible=false; preview.Visible=true;
                SetPreviewText("文件被其它应用独占，此页没有可用缓存。",false);
                cacheBanner.Text = "文件被占用 · 无可用缓存\r\n";
            }
            documentTitle.Text=Path.GetFileName(currentPath);
            if (codeMetadata == null) documentMeta.Text = loaded ? "正在显示上次成功预览，内容可能不是最新。" : "文件被占用，暂时无法生成预览。";
            details.Text += "\r\n文件被其它应用独占。";
            if (retryAttempts < MaxRetries) {
                cacheBanner.Text += "1 秒后自动重试（" + (retryAttempts+1) + "/" + MaxRetries + "）";
                retryTimer.Start();
            } else cacheBanner.Text += "已重试 " + MaxRetries + " 次，自动重试已停止。保存或释放文件后重新打开。";
            cacheBanner.Visible = true;
            previous.Enabled = pageCount>0 && currentPage>0; next.Enabled=pageCount>0 && currentPage+1<pageCount;
            UpdateCopyTools();
        }
        void whenAllowed(Exception e) {
            if (!(e is IOException || e is UnauthorizedAccessException || e is ArgumentException || e is NotSupportedException || e is System.Security.SecurityException)) throw e;
            int code = e.HResult & 0xffff;
            details.Text = code == 32 || code == 33 ? "文件被其它应用独占，暂时无法读取。请在原应用中保存并关闭文件后重试。" : "无法读取文件：" + e.Message;
            ShowPreviewNotice(details.Text);
        }
    }

    static class LocalPreviewWorker {
        internal static string PythonPath(string baseDir) {
            string python = Environment.GetEnvironmentVariable("FILELENS_PYTHON");
            if (!String.IsNullOrEmpty(python)) return python;
            string bundled = Path.Combine(baseDir, @"runtime\python.exe");
            return File.Exists(bundled) ? bundled : Path.Combine(baseDir, @".venv\Scripts\python.exe");
        }
        internal static Dictionary<string, object> ReadPage(string python, string script, string file, int page) {
            return Run(python, script, "", delegate(Stream input) {
                var request = new Dictionary<string, object> { { "path", file }, { "page", page } };
                byte[] data = Encoding.UTF8.GetBytes(new JavaScriptSerializer().Serialize(request));
                input.Write(data, 0, data.Length);
            }, CancellationToken.None);
        }
        internal static Dictionary<string, object> ConvertScreenshot(Image image, CancellationToken cancellation) {
            string baseDir = AppDomain.CurrentDomain.BaseDirectory;
            using (var png = new MemoryStream()) {
                cancellation.ThrowIfCancellationRequested();
                image.Save(png, ImageFormat.Png);
                return Run(PythonPath(baseDir), Path.Combine(baseDir, "markdown_preview.py"), " --screenshot", png.WriteTo, cancellation);
            }
        }
        internal static Dictionary<string, object> ConvertPage(string file, int page, CancellationToken cancellation) {
            string baseDir = AppDomain.CurrentDomain.BaseDirectory;
            return Run(PythonPath(baseDir), Path.Combine(baseDir, "worker.py"), " --markdown", delegate(Stream input) {
                var request = new Dictionary<string, object> { { "path", file }, { "page", page }, { "markdown", true } };
                byte[] data = Encoding.UTF8.GetBytes(new JavaScriptSerializer().Serialize(request));
                input.Write(data, 0, data.Length);
            }, cancellation);
        }
        internal static Dictionary<string, object> ConvertBlocks(int width, int height, object spans, object figures, CancellationToken cancellation) {
            string baseDir = AppDomain.CurrentDomain.BaseDirectory;
            var request = new Dictionary<string, object> { { "width", width }, { "height", height } };
            if (spans != null) request["spans"] = spans;
            if (figures != null) request["figures"] = figures;
            return Run(PythonPath(baseDir), Path.Combine(baseDir, "markdown_preview.py"), "", delegate(Stream input) {
                byte[] data = Encoding.UTF8.GetBytes(new JavaScriptSerializer { MaxJsonLength = 20 * 1024 * 1024 }.Serialize(request));
                input.Write(data, 0, data.Length);
            }, cancellation);
        }
        internal static Dictionary<string, object> ReadScreenshot(Image image, CancellationToken cancellation) {
            string baseDir = AppDomain.CurrentDomain.BaseDirectory;
            using (var png = new MemoryStream()) {
                cancellation.ThrowIfCancellationRequested();
                image.Save(png, ImageFormat.Png);
                return Run(PythonPath(baseDir), Path.Combine(baseDir, "ocr_preview.py"), " --screenshot", png.WriteTo, cancellation);
            }
        }
        static Dictionary<string, object> Run(string python, string script, string arguments, Action<Stream> sendInput, CancellationToken cancellation) {
            cancellation.ThrowIfCancellationRequested();
            var serializer = new JavaScriptSerializer(); serializer.MaxJsonLength = 20 * 1024 * 1024;
            var start = new ProcessStartInfo(python, "\"" + script + "\"" + arguments) {
                UseShellExecute = false, CreateNoWindow = true, RedirectStandardInput = true,
                RedirectStandardOutput = true, RedirectStandardError = true,
                StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
            };
            // Explorer may inherit a legacy console code page; the JSON pipe is always UTF-8.
            start.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
            start.EnvironmentVariables["PYTHONUTF8"] = "1";
            using (var process = Process.Start(start))
            using (cancellation.Register(delegate {
                try { process.Kill(); } catch (InvalidOperationException) { } catch (System.ComponentModel.Win32Exception) { }
            })) {
                var output = process.StandardOutput.ReadToEndAsync();
                var errors = process.StandardError.ReadToEndAsync();
                try { sendInput(process.StandardInput.BaseStream); }
                finally { process.StandardInput.Close(); }
                if (!process.WaitForExit(105000)) { process.Kill(); throw new TimeoutException(); }
                cancellation.ThrowIfCancellationRequested();
                string json = output.Result; string ignored = errors.Result;
                if (process.ExitCode != 0 || json.Length > 20 * 1024 * 1024) throw new IOException("Worker failed");
                return serializer.Deserialize<Dictionary<string, object>>(json);
            }
        }
    }

    // Screenshot selection maths: screen pixels in, bitmap pixels out.
    // Deliberately free of window state so the geometry can be tested headless.
    sealed class ScreenshotShortcutDialog : Form {
        readonly ComboBox modifiers = new ComboBox { Name = "shortcutModifiers", AccessibleName = "修饰键", DropDownStyle = ComboBoxStyle.DropDownList, FormattingEnabled = true };
        readonly ComboBox key = new ComboBox { Name = "shortcutKey", AccessibleName = "主键", DropDownStyle = ComboBoxStyle.DropDownList, FormattingEnabled = true };
        readonly Label status = new Label { Name = "shortcutStatus", AutoSize = true, MaximumSize = new Size(360, 0), AccessibleRole = AccessibleRole.Alert };
        readonly Button save = new Button { Text = "保存", Enabled = false };
        readonly Func<Keys, string> check;

        public ScreenshotShortcutDialog(Keys current, Func<Keys, string> check, Func<Keys, string> apply) {
            this.check = check;
            Text = "更改截图快捷键";
            Font = new Font("Microsoft YaHei UI", 9);
            AutoScaleMode = AutoScaleMode.Dpi;
            FormBorderStyle = FormBorderStyle.FixedDialog;
            StartPosition = FormStartPosition.CenterParent;
            ShowInTaskbar = MaximizeBox = MinimizeBox = false;
            BackColor = Color.White;
            ClientSize = new Size(392, 172);
            var hint = new Label { Text = "选择快捷键，检查通过后点击保存。", AutoSize = true, Location = new Point(16, 12) };
            var modifierLabel = new Label { Text = "修饰键", AutoSize = true, Location = new Point(16, 39) };
            var keyLabel = new Label { Text = "主键", AutoSize = true, Location = new Point(220, 39) };
            modifiers.SetBounds(16, 60, 188, 24);
            key.SetBounds(220, 60, 156, 24);
            modifiers.Items.AddRange(new object[] { Keys.Control | Keys.Shift, Keys.Control | Keys.Alt, Keys.Alt | Keys.Shift,
                Keys.Control | Keys.Alt | Keys.Shift, Keys.Control, Keys.Alt, Keys.Shift });
            modifiers.Format += delegate(object sender, ListControlConvertEventArgs e) { e.Value = GlobalHotkey.ShortcutModifiers((Keys)e.ListItem).TrimEnd('+'); };
            key.Format += delegate(object sender, ListControlConvertEventArgs e) { e.Value = GlobalHotkey.ShortcutText((Keys)e.ListItem); };
            modifiers.SelectedIndexChanged += delegate { UpdateKeyChoices(key.SelectedItem is Keys ? (Keys)key.SelectedItem : Keys.None); };
            key.SelectedIndexChanged += delegate { CheckSelection(); };
            status.Location = new Point(16, 92);
            var reset = new Button { Text = "恢复默认" };
            var cancel = new Button { Text = "取消", DialogResult = DialogResult.Cancel };
            reset.SetBounds(16, 126, 88, 30);
            cancel.SetBounds(208, 126, 80, 30);
            save.SetBounds(296, 126, 80, 30);
            reset.Click += delegate { SetShortcut(GlobalHotkey.DefaultScreenshotShortcut); CheckSelection(); modifiers.Focus(); };
            save.Click += delegate {
                if (!(key.SelectedItem is Keys) || !(modifiers.SelectedItem is Keys)) return;
                string message = apply((Keys)modifiers.SelectedItem | (Keys)key.SelectedItem);
                if (message == null) DialogResult = DialogResult.OK;
                else { status.Text = message; key.Focus(); }
            };
            Controls.AddRange(new Control[] { hint, modifierLabel, modifiers, keyLabel, key, status, reset, cancel, save });
            AcceptButton = save;
            CancelButton = cancel;
            SetShortcut(current);
            ActiveControl = modifiers;
        }

        void SetShortcut(Keys value) {
            modifiers.SelectedItem = value & Keys.Modifiers;
            key.SelectedItem = value & Keys.KeyCode;
        }

        void UpdateKeyChoices(Keys preferred) {
            Keys mods = (Keys)modifiers.SelectedItem;
            key.Items.Clear();
            foreach (var range in new[] { Enumerable.Range((int)Keys.A, 26), Enumerable.Range((int)Keys.D0, 10), Enumerable.Range((int)Keys.F1, 11) })
                foreach (int value in range)
                    if (GlobalHotkey.IsScreenshotShortcut(mods | (Keys)value)) key.Items.Add((Keys)value);
            key.SelectedItem = preferred;
            if (key.SelectedIndex < 0) CheckSelection();
        }

        void CheckSelection() {
            string message = key.SelectedItem is Keys && modifiers.SelectedItem is Keys
                ? check((Keys)modifiers.SelectedItem | (Keys)key.SelectedItem) : "请选择主键。";
            save.Enabled = message == null;
            status.Text = message ?? "此快捷键可用。";
        }
    }

    // System-wide screenshot shortcut registration and foreground-window helpers.
    static class GlobalHotkey {
        public const int WmHotkey = 0x0312;
        public const Keys DefaultScreenshotShortcut = Keys.Control | Keys.Shift | Keys.S;
        const string ScreenshotShortcutValue = "ScreenshotShortcut";
        const int ModAlt = 0x0001, ModControl = 0x0002, ModShift = 0x0004, ModNoRepeat = 0x4000;
        [System.Runtime.InteropServices.DllImport("user32.dll", SetLastError = true)]
        static extern bool RegisterHotKey(IntPtr window, int id, int modifiers, int virtualKey);
        [System.Runtime.InteropServices.DllImport("user32.dll", SetLastError = true)]
        static extern bool UnregisterHotKey(IntPtr window, int id);
        [System.Runtime.InteropServices.DllImport("user32.dll")]
        static extern IntPtr GetForegroundWindow();
        [System.Runtime.InteropServices.DllImport("user32.dll")]
        static extern bool SetForegroundWindow(IntPtr window);
        public static bool IsScreenshotShortcut(Keys keys) {
            Keys mods = keys & Keys.Modifiers;
            if (mods == Keys.None || (mods & ~(Keys.Control | Keys.Alt | Keys.Shift)) != Keys.None) return false;
            Keys key = keys & Keys.KeyCode;
            if (key == Keys.F4 && (mods & Keys.Alt) != 0) return false;
            if (keys == (Keys.Control | Keys.Shift | Keys.C) || keys == (Keys.Shift | Keys.F3)) return false;
            if (key >= Keys.F1 && key <= Keys.F11) return true;
            return mods != Keys.Control && mods != Keys.Alt && mods != Keys.Shift &&
                ((key >= Keys.A && key <= Keys.Z) || (key >= Keys.D0 && key <= Keys.D9));
        }
        internal static string ShortcutModifiers(Keys keys) {
            return ((keys & Keys.Control) != 0 ? "Ctrl+" : "") + ((keys & Keys.Alt) != 0 ? "Alt+" : "") +
                ((keys & Keys.Shift) != 0 ? "Shift+" : "");
        }
        public static string ShortcutText(Keys keys) {
            Keys key = keys & Keys.KeyCode;
            return ShortcutModifiers(keys) + (key >= Keys.D0 && key <= Keys.D9 ? ((int)key - (int)Keys.D0).ToString() : key.ToString());
        }
        public static Keys LoadScreenshotShortcut(string settingsKey) {
            try {
                using (var key = Microsoft.Win32.Registry.CurrentUser.OpenSubKey(settingsKey)) {
                    object value = key == null ? null : key.GetValue(ScreenshotShortcutValue);
                    if (value is int && IsScreenshotShortcut((Keys)(int)value)) return (Keys)(int)value;
                }
            } catch (System.Security.SecurityException) {} catch (UnauthorizedAccessException) {} catch (IOException) {}
            return DefaultScreenshotShortcut;
        }
        public static bool SaveScreenshotShortcut(string settingsKey, Keys keys) {
            try {
                using (var key = Microsoft.Win32.Registry.CurrentUser.CreateSubKey(settingsKey))
                    key.SetValue(ScreenshotShortcutValue, (int)keys, Microsoft.Win32.RegistryValueKind.DWord);
                return true;
            } catch (System.Security.SecurityException) { return false; }
            catch (UnauthorizedAccessException) { return false; }
            catch (IOException) { return false; }
        }
        public static bool TryRegisterScreenshot(IntPtr window, int id, Keys keys) {
            int modifiers = ((keys & Keys.Alt) != 0 ? ModAlt : 0) | ((keys & Keys.Control) != 0 ? ModControl : 0) | ((keys & Keys.Shift) != 0 ? ModShift : 0);
            return TryRegister(window, id, modifiers | ModNoRepeat, (int)(keys & Keys.KeyCode));
        }
        public static bool TryRegister(IntPtr window, int id, int modifiers, int virtualKey) {
            if (window == IntPtr.Zero) return false;
            try { return RegisterHotKey(window, id, modifiers, virtualKey); }
            catch (EntryPointNotFoundException) { return false; }
            catch (DllNotFoundException) { return false; }
        }
        public static void Unregister(IntPtr window, int id) {
            if (window == IntPtr.Zero) return;
            try { UnregisterHotKey(window, id); }
            catch (EntryPointNotFoundException) { }
            catch (DllNotFoundException) { }
        }
        public static IntPtr ForegroundWindow() {
            try { return GetForegroundWindow(); }
            catch (EntryPointNotFoundException) { return IntPtr.Zero; }
            catch (DllNotFoundException) { return IntPtr.Zero; }
        }
        public static bool Focus(IntPtr window) {
            if (window == IntPtr.Zero) return false;
            try { return SetForegroundWindow(window); }
            catch (EntryPointNotFoundException) { return false; }
            catch (DllNotFoundException) { return false; }
        }
        public static bool IsHotkeyMessage(int message, IntPtr wParam, int id) {
            return message == WmHotkey && wParam.ToInt64() == id;
        }
        [System.Runtime.InteropServices.DllImport("user32.dll")]
        static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);
        [System.Runtime.InteropServices.DllImport("kernel32.dll")]
        static extern uint GetCurrentThreadId();
        [System.Runtime.InteropServices.DllImport("user32.dll")]
        static extern bool AttachThreadInput(uint attachThread, uint toThread, bool attach);
        // A screenshot started from another app has no foreground rights; sharing input state for the call makes the overlay take focus.
        public static bool ForceForeground(IntPtr window) {
            if (window == IntPtr.Zero) return false;
            uint processId;
            uint foregroundThread = GetWindowThreadProcessId(GetForegroundWindow(), out processId);
            uint currentThread = GetCurrentThreadId();
            bool attached = false;
            try {
                if (foregroundThread != 0 && foregroundThread != currentThread)
                    attached = AttachThreadInput(currentThread, foregroundThread, true);
                return SetForegroundWindow(window);
            } finally {
                if (attached) AttachThreadInput(currentThread, foregroundThread, false);
            }
        }
    }
    public static class CaptureGeometry {
        // Both endpoints are pixels: dragging inside one pixel selects exactly that pixel.
        public static Rectangle Normalize(Point first, Point last) {
            return new Rectangle(Math.Min(first.X, last.X), Math.Min(first.Y, last.Y),
                Math.Abs(first.X - last.X) + 1, Math.Abs(first.Y - last.Y) + 1);
        }
        // Selection clipped to the snapshot; Rectangle.Empty when nothing overlaps.
        public static Rectangle Clamp(Rectangle selection, Rectangle bounds) {
            Rectangle hit = Rectangle.Intersect(selection, bounds);
            return hit.Width <= 0 || hit.Height <= 0 ? Rectangle.Empty : hit;
        }
        // Screen coordinates to snapshot coordinates; bounds may start at a negative origin.
        public static Rectangle ToBitmap(Rectangle selection, Rectangle bounds) {
            return new Rectangle(selection.X - bounds.X, selection.Y - bounds.Y, selection.Width, selection.Height);
        }
        public static Rectangle Union(Rectangle[] monitors) {
            if (monitors == null || monitors.Length == 0) return Rectangle.Empty;
            Rectangle total = monitors[0];
            for (int i = 1; i < monitors.Length; i++) total = Rectangle.Union(total, monitors[i]);
            return total;
        }
        // Crops one frame; null when the selection misses the snapshot entirely.
        public static Bitmap Crop(Bitmap snapshot, Rectangle selection, Rectangle bounds) {
            if (snapshot == null) throw new ArgumentNullException("snapshot");
            // Clip to the desktop first, translate, then clip to the frame: bounds may start at a negative origin.
            Rectangle area = Rectangle.Intersect(ToBitmap(Clamp(selection, bounds), bounds), new Rectangle(Point.Empty, snapshot.Size));
            if (area.Width <= 0 || area.Height <= 0) return null;
            return snapshot.Clone(area, snapshot.PixelFormat);
        }
    }

    // Long capture stitches a page that scrolls inside one fixed region: the rows that moved up
    // are exactly the new rows at the bottom, so the offset between two frames is all that is needed.
    public static class LongCaptureStitcher {
        const int MinDistinctRows = 6;
        // One hash per row, sampled every few pixels: enough to tell rows apart, cheap enough per tick.
        public static uint[] RowSignature(Bitmap frame) {
            if (frame == null) return new uint[0];
            int width = frame.Width, height = frame.Height;
            if (width <= 0 || height <= 0) return new uint[0];
            if (frame.PixelFormat != PixelFormat.Format32bppArgb) {
                using (var converted = new Bitmap(width, height, PixelFormat.Format32bppArgb))
                using (var graphics = Graphics.FromImage(converted)) {
                    graphics.DrawImage(frame, new Rectangle(0, 0, width, height));
                    return RowSignature(converted);
                }
            }
            int step = Math.Max(1, width / 96);
            var signature = new uint[height];
            BitmapData data = frame.LockBits(new Rectangle(0, 0, width, height), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
            try {
                int stride = data.Stride;
                var buffer = new byte[stride * height];
                System.Runtime.InteropServices.Marshal.Copy(data.Scan0, buffer, 0, buffer.Length);
                for (int y = 0; y < height; y++) {
                    int row = y * stride;
                    uint hash = 2166136261;
                    for (int x = 0; x < width; x += step) {
                        int offset = row + x * 4;
                        hash = (hash ^ buffer[offset]) * 16777619;
                        hash = (hash ^ buffer[offset + 1]) * 16777619;
                        hash = (hash ^ buffer[offset + 2]) * 16777619;
                    }
                    signature[y] = hash;
                }
            } finally { frame.UnlockBits(data); }
            return signature;
        }
        // Where the current frame sits inside the stitched canvas: the shift, in rows, from where
        // the last frame sat.
        public static int Locate(uint[] canvas, int filled, uint[] frame, int top, int maxShift) {
            return Locate(canvas, filled, frame, top, maxShift, 0);
        }
        // A page repeats itself: list items, table bands and the white gaps between paragraphs make
        // a shifted frame fit in more than one place. Trying the shifts nearest to the motion of the
        // last tick first keeps a look alike block from being read as a jump, which would otherwise
        // stitch the same rows twice or in the wrong order.
        public static int Locate(uint[] canvas, int filled, uint[] frame, int top, int maxShift, int prior) {
            return FindPosition(canvas, filled, frame, top, maxShift, prior) ?? top;
        }
        internal static int? FindPosition(uint[] canvas, int filled, uint[] frame, int top, int maxShift, int prior) {
            if (canvas == null || frame == null || frame.Length < 12) return null;
            if (prior > maxShift) prior = maxShift;
            if (prior < -top) prior = -top;
            // The window has to reach the canvas top and the farthest shift the other way, not just
            // maxShift rows around the guess: a page that turns around is several ticks away from it.
            int limit = Math.Max(maxShift - prior, prior + top);
            // Rows the page was already moving are tried first. With no motion measured yet neither
            // direction is more likely, so the smaller shift wins, which keeps a still page still.
            bool upFirst = prior <= 0;
            for (int radius = 0; radius <= limit; radius++) {
                int down = prior + radius;
                int up = prior - radius;
                bool downOk = down <= maxShift;
                bool upOk = up >= -top;
                if (radius == 0) {
                    // The page moving exactly as far as it did on the last tick is the best guess.
                    if (downOk && Fits(canvas, filled, frame, top + down)) return top + down;
                    continue;
                }
                if (upFirst) {
                    if (upOk && Fits(canvas, filled, frame, top + up)) return top + up;
                    if (downOk && Fits(canvas, filled, frame, top + down)) return top + down;
                } else {
                    if (downOk && Fits(canvas, filled, frame, top + down)) return top + down;
                    if (upOk && Fits(canvas, filled, frame, top + up)) return top + up;
                }
            }
            // A wheel tick can skip past the starting crop. Match the visible suffix and keep the crop.
            for (int above = 1; above <= Math.Min(maxShift, frame.Length - Math.Max(24, frame.Length / 4)); above++)
                if (Fits(canvas, filled, frame, -above)) return 0;
            return null;
        }
        // A frame fits when every row it can be checked against matches; rows past the end of the
        // stitch are the ones that would be appended, so they are simply not verified yet.
        static bool Fits(uint[] canvas, int filled, uint[] frame, int top) {
            int height = frame.Length;
            int first = Math.Max(0, -top);
            int overlap = Math.Min(height, filled - top) - first;
            // A frame that flew past in one tick shows less of itself against the canvas, but a
            // quarter of the rows is still plenty to place it: losing the frame instead would drop
            // the page content it carried.
            if (overlap < Math.Max(24, height / 4)) return false;
            int allowed = AllowedMismatch(overlap), mismatched = 0;
            for (int y = first; y < first + overlap; y++) {
                if (frame[y] == canvas[top + y]) continue;
                if (++mismatched > allowed) return false;
            }
            return HasDistinctRows(canvas, top + first, overlap);
        }
        // Compressed images and antialiasing move a few pixels around; a stitch tolerates a handful.
        static int AllowedMismatch(int rows) { return Math.Max(1, rows / 200); }
        // A flat or repeating stretch of rows cannot prove a direction, so it is never stitched.
        static bool HasDistinctRows(uint[] signature, int start, int count) {
            int distinct = 1;
            for (int i = start + 1; i < start + count && distinct < MinDistinctRows; i++)
                if (signature[i] != signature[i - 1]) distinct++;
            return distinct >= MinDistinctRows;
        }
    }

    // Splits the sidebar's free space between the recent files list and the pinned image tray.
    public static class ClipTrayLayout {
        public const int MinPanel = 30, MaxPanel = 200, PreferredMinPanel = 96, RecentMinimum = 44, Gap = 8;
        public static int PanelHeight(int available) {
            if (available <= 0) return 0;
            int ideal = Math.Max(PreferredMinPanel, Math.Min(MaxPanel, (int)Math.Round(available * 0.42)));
            int keepRecent = available - RecentMinimum - Gap;
            int panel = keepRecent >= MinPanel ? Math.Min(ideal, keepRecent) : Math.Max(MinPanel, available - Gap);
            return Math.Min(available, Math.Max(MinPanel, panel));
        }
        public static int ClampPanel(int requested, int available) {
            if (available <= 0) return 0;
            int minimum = Math.Min(MinPanel, available);
            int maximum = Math.Max(minimum, available - RecentMinimum - Gap);
            return Math.Max(minimum, Math.Min(requested, maximum));
        }
        public static int RecentHeight(int available, int panel) {
            return Math.Max(0, available - panel - Gap);
        }
    }

    // Screenshot windows switch DPI awareness so capture coordinates,
    // mouse coordinates and the frozen frame must all be physical pixels.
    sealed class DpiAwarenessScope : IDisposable {
        [System.Runtime.InteropServices.DllImport("user32.dll")]
        static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context);
        [System.Runtime.InteropServices.DllImport("user32.dll")]
        static extern IntPtr GetThreadDpiAwarenessContext();
        const int PerMonitorAwareV2 = -4;
        IntPtr previous;
        bool switched;
        public DpiAwarenessScope() {
            try {
                previous = GetThreadDpiAwarenessContext();
                switched = SetThreadDpiAwarenessContext(new IntPtr(PerMonitorAwareV2)) != IntPtr.Zero;
            } catch (EntryPointNotFoundException) { switched = false; }
            catch (DllNotFoundException) { switched = false; }
        }
        public void Dispose() {
            if (!switched) return;
            switched = false;
            try { SetThreadDpiAwarenessContext(previous); } catch (EntryPointNotFoundException) {}
        }
    }

    static class ScreenGeometry {
        public static Rectangle VirtualDesktop() {
            return CaptureGeometry.Union(MonitorBounds());
        }
        public static Rectangle[] MonitorBounds() {
            return Array.ConvertAll(Screen.AllScreens, delegate(Screen screen) { return screen.Bounds; });
        }
    }

    // Freezes one desktop frame, then lets the user drag a rectangle on it.
    sealed class ScreenCaptureOverlay : Form {
        public sealed class Outcome {
            public Bitmap Image;
            public string SavedPath;
            public Point? PinLocation;
            public Dictionary<string, object> PinnedRecognition;
            public bool Long;
            public bool Failed;
            public bool LayoutChanged;
        }
        readonly Bitmap snapshot;
        readonly Rectangle desktop;
        readonly Rectangle[] monitors;
        readonly Font labelFont = new Font("Microsoft YaHei UI", 9);
        readonly Button captureOcrAction, pinAction, longSaveAction, longConfirmAction;
        readonly SelectablePictureBox captureTextView;
        readonly ToolTip captureTip = new ToolTip();
        CancellationTokenSource pendingCaptureOcr;
        string captureOcrText;
        Dictionary<string, object> captureRecognition;
        internal Func<Image, CancellationToken, Dictionary<string, object>> ScreenshotOcr = LocalPreviewWorker.ReadScreenshot;
        const int LongResultActionHeight = 40, LongResultActionGap = 12;
        Point? anchor;
        Point pointer;
        bool dragging;
        Bitmap capture;
        Rectangle captureRect, saveButton, longButton, doneButton;
        int hoverButton, pressedButton;
        static string lastSaveDirectory;
        // Long capture: the selection is keyed out so the page underneath keeps scrolling, and every
        // frame that moved by a known number of rows is stitched onto a taller canvas.
        // The user ends stretching explicitly; only the canvas limit stops it on its own.
        const int LongMaxTicks = 3000;
        static readonly Color LongKeyColor = Color.Fuchsia;
        [System.Runtime.InteropServices.DllImport("user32.dll")] static extern int GetWindowLong(IntPtr window, int index);
        [System.Runtime.InteropServices.DllImport("user32.dll")] static extern int SetWindowLong(IntPtr window, int index, int value);
        [System.Runtime.InteropServices.DllImport("user32.dll")] static extern bool SetLayeredWindowAttributes(IntPtr window, uint key, byte alpha, uint flags);
        [System.Runtime.InteropServices.DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr window, IntPtr after, int x, int y, int width, int height, int flags);
        [System.Runtime.InteropServices.DllImport("user32.dll")] static extern IntPtr WindowFromPoint(Point point);
        [System.Runtime.InteropServices.DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr window, int message, IntPtr wparam, IntPtr lparam);
        bool longMode, longMoved, longResult, longFrameUnavailable;
        int longMotion;   // rows the page moved on the last tick, the best guess for the next one.
        // The hint bar is also the finish button: the region passes the mouse through, the bar does not.
        Rectangle finishBar;
        int finishHover;
        bool finishPressed;
        // A live card beside the frame shows the stitched image so far, top-anchored.
        const int PreviewMinWidth = 150, PreviewMaxWidth = 720, PreviewMinHeight = 120, PreviewMaxHeight = 960;
        Rectangle previewBox;
        Bitmap longImage;
        internal System.Func<Bitmap> FrameSource = null;   // tests feed frames instead of the screen.
        Rectangle longRegion, captureDisplay;
        int longTicks, longFilled, longStored, longLimit;
        // One hash per stitched row, so a new frame can be placed against the whole stitch.
        uint[] longCanvas;
        uint[] longSignature;
        System.Windows.Forms.Timer longTimer;
        public Bitmap Result { get; private set; }
        public string SavedPath { get; private set; }
        public Point? PinLocation { get; private set; }
        public Dictionary<string, object> PinnedRecognition { get; private set; }
        public bool LayoutChanged { get; private set; }
        internal bool HasCapture { get { return capture != null; } }
        internal Rectangle SaveButtonBounds { get { return longResult ? longSaveAction.Bounds : saveButton; } }
        internal Rectangle DoneButtonBounds { get { return longResult ? longConfirmAction.Bounds : doneButton; } }
        internal Rectangle LongButtonBounds { get { return longResult ? Rectangle.Empty : longButton; } }
        internal bool IsLongMode { get { return longMode; } }
        internal Rectangle LongRegion { get { return longRegion; } }
        internal int LongHeight { get { return longFilled; } }
        internal bool LongResult { get { return longResult; } }
        internal Rectangle FinishBarBounds { get { return finishBar; } }
        internal Rectangle PreviewBounds { get { if (previewBox.IsEmpty && longMode) LayoutPreview(); return previewBox; } }
        internal Bitmap PreviewSource { get { return longImage; } }
        internal int CaptureHeight { get { return capture != null ? capture.Height : 0; } }
        internal Rectangle CaptureRect { get { return captureRect; } }
        internal Bitmap CaptureImage { get { return capture; } }

        public ScreenCaptureOverlay(Bitmap snapshot, Rectangle desktop) : this(snapshot, desktop, new[] { desktop }) { }

        internal ScreenCaptureOverlay(Bitmap snapshot, Rectangle desktop, Rectangle[] monitors) {
            this.snapshot = snapshot;
            this.desktop = desktop;
            this.monitors = Array.ConvertAll(monitors, delegate(Rectangle monitor) { return CaptureGeometry.ToBitmap(monitor, desktop); });
            AutoScaleMode = AutoScaleMode.None;
            FormBorderStyle = FormBorderStyle.None;
            ShowInTaskbar = false;
            StartPosition = FormStartPosition.Manual;
            Bounds = desktop;
            TopMost = true;
            KeyPreview = true;
            Cursor = Cursors.Cross;
            BackColor = Color.Black;
            Text = "FileLens 截图";
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.UserPaint | ControlStyles.OptimizedDoubleBuffer, true);
            captureOcrAction = CreateCaptureAction("recognizeCaptureText", "识别文字", "识别截图文字", Color.Black);
            pinAction = new CapturePinButton {
                Name = "pinCapture", AccessibleName = "置顶截图",
                FlatStyle = FlatStyle.Flat, BackColor = Color.Black, Cursor = Cursors.Hand, Visible = false
            };
            captureTip.SetToolTip(pinAction, "置顶截图");
            longSaveAction = CreateCaptureAction("saveLongCapture", "保存", "保存长图", Color.Black);
            longConfirmAction = CreateCaptureAction("confirmLongCapture", "确定并复制", "确定并复制长图", Color.White);
            captureTextView = new SelectablePictureBox {
                Name = "captureText", AccessibleName = "截图文字，拖选后按 Ctrl+C 复制",
                SizeMode = PictureBoxSizeMode.Zoom, Cursor = Cursors.IBeam, Visible = false
            };
            captureTextView.MouseDown += delegate(object sender, MouseEventArgs e) {
                if (e.Button == MouseButtons.Right) Cancel();
            };
            captureTextView.SelectionChanged += delegate {
                if (!String.IsNullOrWhiteSpace(captureOcrText)) ShowCopyCaptureText();
            };
            captureOcrAction.Click += RecognizeOrCopyCaptureText;
            captureOcrAction.ContextMenuStrip = new ContextMenuStrip();
            captureOcrAction.ContextMenuStrip.Items.Add("转为 Markdown", null, delegate { OpenCaptureMarkdown(); });
            pinAction.Click += delegate {
                if (capture == null || longMode) return;
                PinLocation = PointToScreen(captureRect.Location);
                PinnedRecognition = captureRecognition;
                FinishCapture();
            };
            longSaveAction.Click += delegate { SaveCapture(); };
            longConfirmAction.Click += delegate { FinishCapture(); };
            Controls.Add(captureOcrAction);
            Controls.Add(pinAction);
            Controls.Add(longSaveAction);
            Controls.Add(longConfirmAction);
            Controls.Add(captureTextView);
        }

        sealed class CapturePinButton : MonochromeButton {
            protected override void OnPaint(PaintEventArgs e) {
                base.OnPaint(e);
                e.Graphics.TranslateTransform((Width - 16) / 2f, (Height - 16) / 2f);
                e.Graphics.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
                e.Graphics.DrawPolygon(Pens.White, new Point[] {
                    new Point(9, 1), new Point(15, 7), new Point(12, 7), new Point(9, 10),
                    new Point(9, 13), new Point(3, 7), new Point(6, 7), new Point(9, 4)
                });
                e.Graphics.DrawLine(Pens.White, 6, 10, 1, 15);
            }
        }

        Button CreateCaptureAction(string name, string text, string accessibleName, Color background) {
            var action = new MonochromeButton {
                Name = name, Text = text, AccessibleName = accessibleName, Font = labelFont,
                FlatStyle = FlatStyle.Flat, BackColor = background, Cursor = Cursors.Hand, Visible = false
            };
            action.FlatAppearance.BorderSize = 1;
            return action;
        }

        // Grabs the desktop before the overlay exists, so the frame never contains the overlay itself.
        public static Outcome Run(IWin32Window owner) {
            Outcome outcome = new Outcome();
            using (new DpiAwarenessScope()) {
                Rectangle[] monitors = ScreenGeometry.MonitorBounds();
                Rectangle area = CaptureGeometry.Union(monitors);
                if (area.Width <= 0 || area.Height <= 0) { outcome.Failed = true; return outcome; }
                Bitmap frame;
                try { frame = Grab(area); }
                catch (Exception) { outcome.Failed = true; return outcome; }
                try {
                    using (var overlay = new ScreenCaptureOverlay(frame, area, monitors)) {
                        frame = null;
                        if (owner != null) overlay.ShowDialog(owner); else overlay.ShowDialog();
                        outcome.Image = overlay.Result;
                        outcome.SavedPath = overlay.SavedPath;
                        outcome.PinLocation = overlay.PinLocation;
                        outcome.PinnedRecognition = overlay.PinnedRecognition;
                        outcome.Long = overlay.LongResult;
                        outcome.LayoutChanged = overlay.LayoutChanged;
                    }
                } finally { if (frame != null) frame.Dispose(); }
            }
            return outcome;
        }

        internal static Bitmap Grab(Rectangle area) {
            var frame = new Bitmap(area.Width, area.Height, System.Drawing.Imaging.PixelFormat.Format32bppPArgb);
            try {
                using (var graphics = Graphics.FromImage(frame))
                    graphics.CopyFromScreen(area.Left, area.Top, 0, 0, area.Size, CopyPixelOperation.SourceCopy);
                return frame;
            } catch { frame.Dispose(); throw; }
        }

        Rectangle Selection() {
            if (!anchor.HasValue) return Rectangle.Empty;
            return CaptureGeometry.Clamp(CaptureGeometry.Normalize(anchor.Value, pointer), ClientRectangle);
        }

        // Started from another app, a plain Activate() is refused by the foreground rules, so the thread input is attached for the call.
        protected override void OnShown(EventArgs e) {
            base.OnShown(e);
            GlobalHotkey.ForceForeground(Handle);
            Activate();
        }

        protected override void OnPaint(PaintEventArgs e) {
            Graphics g = e.Graphics;
            if (longMode) { PaintLongCapture(g); return; }
            g.InterpolationMode = System.Drawing.Drawing2D.InterpolationMode.NearestNeighbor;
            g.PixelOffsetMode = System.Drawing.Drawing2D.PixelOffsetMode.Half;
            g.DrawImage(snapshot, new Rectangle(0, 0, snapshot.Width, snapshot.Height));
            Rectangle selection = capture != null ? captureRect : Selection();
            using (var dim = new SolidBrush(Color.FromArgb(112, 0, 0, 0))) {
                if (selection.Width <= 0 || selection.Height <= 0) {
                    g.FillRectangle(dim, ClientRectangle);
                    DrawHint(g, "拖动鼠标选择区域 · 单击后可重新选择 · Esc 或右键取消");
                } else {
                    g.FillRectangle(dim, new Rectangle(0, 0, ClientSize.Width, selection.Top));
                    g.FillRectangle(dim, new Rectangle(0, selection.Bottom, ClientSize.Width, Math.Max(0, ClientSize.Height - selection.Bottom)));
                    g.FillRectangle(dim, new Rectangle(0, selection.Top, selection.Left, selection.Height));
                    g.FillRectangle(dim, new Rectangle(selection.Right, selection.Top, Math.Max(0, ClientSize.Width - selection.Right), selection.Height));
                    if (capture != null) g.DrawImage(capture, selection);
                    else g.DrawImage(snapshot, selection, selection, GraphicsUnit.Pixel);
                    using (var edge = new Pen(Color.White)) g.DrawRectangle(edge, selection.X, selection.Y, selection.Width - 1, selection.Height - 1);
                    if (capture == null) DrawSize(g, selection);
                    else if (longResult) DrawCaption(g, selection, capture.Width.ToString("N0") + " × " + capture.Height.ToString("N0") + " 像素 · 长图");
                }
            }
            if (capture != null && !longResult) DrawToolbar(g);
        }

        void DrawHint(Graphics g, string text) {
            Size size = TextRenderer.MeasureText(text, labelFont);
            int width = Math.Min(size.Width + 24, ClientSize.Width);
            var box = new Rectangle(Math.Max(0, (ClientSize.Width - width) / 2), 24, width, size.Height + 12);
            using (var back = new SolidBrush(Color.FromArgb(200, 0, 0, 0))) g.FillRectangle(back, box);
            TextRenderer.DrawText(g, text, labelFont, box, Color.White, TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.SingleLine | TextFormatFlags.NoPrefix);
        }

        void DrawSize(Graphics g, Rectangle selection) {
            string text = selection.Width.ToString("N0") + " × " + selection.Height.ToString("N0");
            Size size = TextRenderer.MeasureText(text, labelFont);
            int left = Math.Max(0, Math.Min(selection.Left, ClientSize.Width - size.Width - 20));
            int top = selection.Top - size.Height - 16;
            if (top < 0) top = Math.Min(selection.Top + 8, Math.Max(0, ClientSize.Height - size.Height - 20));
            var box = new Rectangle(left, top, size.Width + 16, size.Height + 8);
            using (var back = new SolidBrush(Color.FromArgb(210, 0, 0, 0))) g.FillRectangle(back, box);
            TextRenderer.DrawText(g, text, labelFont, box, Color.White, TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.SingleLine | TextFormatFlags.NoPrefix);
        }

        void DrawCaption(Graphics g, Rectangle selection, string text) {
            Size size = TextRenderer.MeasureText(text, labelFont);
            int left = Math.Max(0, Math.Min(selection.Left, ClientSize.Width - size.Width - 20));
            int top = selection.Top - size.Height - 16;
            if (top < 0) top = Math.Min(selection.Top + 8, Math.Max(0, ClientSize.Height - size.Height - 20));
            var box = new Rectangle(left, top, size.Width + 16, size.Height + 8);
            using (var back = new SolidBrush(Color.FromArgb(210, 0, 0, 0))) g.FillRectangle(back, box);
            TextRenderer.DrawText(g, text, labelFont, box, Color.White, TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.SingleLine | TextFormatFlags.NoPrefix);
        }

        void LayoutToolbar(Rectangle selection, Point releasedAt) {
            const int buttonHeight = 24, padding = 4, gap = 6, margin = 6;
            // The virtual desktop can include gaps where the toolbar cannot be seen or clicked.
            Rectangle display = ClientRectangle;
            long mostCovered = 0;
            foreach (Rectangle monitor in monitors) {
                Rectangle visible = Rectangle.Intersect(monitor, ClientRectangle);
                if (visible.Contains(releasedAt)) { display = visible; break; }
                Rectangle overlap = Rectangle.Intersect(visible, selection);
                long covered = (long)overlap.Width * overlap.Height;
                if (covered > mostCovered) { mostCovered = covered; display = visible; }
            }
            captureDisplay = display;
            // A narrow monitor gets narrower buttons instead of a bar that runs off its edge.
            int alignedWidth = Math.Min(selection.Right, display.Right - padding) - display.Left - padding;
            int toolbarWidth = Math.Max(Math.Min(180, display.Width - padding * 2), alignedWidth);
            int available = Math.Max(6, toolbarWidth - padding * 2 - gap * 4);
            int pinWidth = Math.Min(28, available / 6);
            int textWidth = available - pinWidth;
            int buttonWidth = Math.Min(48, (textWidth - Math.Min(76, textWidth / 3)) / 3);
            int ocrWidth = Math.Min(76, textWidth - buttonWidth * 3);
            int width = padding * 2 + buttonWidth * 3 + ocrWidth + pinWidth + gap * 4;
            int height = padding * 2 + buttonHeight;
            int left = Math.Max(display.Left + padding, Math.Min(selection.Right - width, display.Right - width - padding));
            int top = Math.Min(selection.Bottom, display.Bottom) + margin;
            if (top + height > display.Bottom - padding) {
                top = selection.Top - margin - height;
                if (top < display.Top + padding) top = Math.Min(selection.Bottom - height - margin, display.Bottom - height - padding);
            }
            top = Math.Max(display.Top + padding, top);
            saveButton = new Rectangle(left + padding, top + padding, buttonWidth, buttonHeight);
            longButton = new Rectangle(saveButton.Right + gap, saveButton.Top, buttonWidth, buttonHeight);
            LayoutOcrAction(longButton.Right + gap, saveButton.Top, ocrWidth, buttonHeight);
            LayoutPinAction(captureOcrAction.Right + gap, saveButton.Top, pinWidth, buttonHeight);
            doneButton = new Rectangle(pinAction.Right + gap, saveButton.Top, buttonWidth, buttonHeight);
        }

        Rectangle CaptureToolbarBounds() {
            Rectangle bar = Rectangle.Union(saveButton, doneButton);
            bar.Inflate(4, 4);
            return bar;
        }

        void DrawToolbar(Graphics g) {
            Rectangle bar = CaptureToolbarBounds();
            using (var back = new SolidBrush(Color.FromArgb(235, 24, 24, 24))) g.FillRectangle(back, Rectangle.Intersect(bar, ClientRectangle));
            using (var edge = new Pen(Color.FromArgb(90, 255, 255, 255))) g.DrawRectangle(edge, bar.X, bar.Y, bar.Width - 1, bar.Height - 1);
            DrawToolButton(g, saveButton, "保存", hoverButton == 1);
            DrawToolButton(g, longButton, "长图", hoverButton == 2);
            DrawToolButton(g, doneButton, "完成", hoverButton == 3);
        }

        void DrawToolButton(Graphics g, Rectangle bounds, string text, bool hot) {
            if (!bounds.IntersectsWith(ClientRectangle)) return;
            if (hot) using (var back = new SolidBrush(Color.White)) g.FillRectangle(back, bounds);
            TextRenderer.DrawText(g, text, labelFont, bounds, hot ? Color.Black : Color.White, TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.SingleLine | TextFormatFlags.NoPrefix | TextFormatFlags.NoPadding);
        }

        // ---------- long capture ----------
        // While stitching, the window is keyed out so the page underneath stays live. The mouse is passed
        // through by WM_NCHITTEST, not by WS_EX_TRANSPARENT, because the hint bar must stay clickable.
        void ForwardLongWheel(Message m) {
            long value = m.LParam.ToInt64();
            Point screen = new Point((short)(value & 0xFFFF), (short)((value >> 16) & 0xFFFF));
            IntPtr target = WindowFromPoint(screen);
            if (target == IntPtr.Zero || target == Handle) {
                // The pointer sat on the frame, the hint bar or the preview card: scroll the page
                // in the middle of the captured region instead of dropping the wheel.
                screen = new Point(desktop.X + longRegion.Left + longRegion.Width / 2,
                    desktop.Y + longRegion.Top + longRegion.Height / 2);
                target = WindowFromPoint(screen);
                if (target == IntPtr.Zero || target == Handle) return;
            }
            if (m.Msg == 0x020A) {
                int delta = (short)(m.WParam.ToInt64() >> 16);
                if (delta != 0) longMotion = -Math.Sign(delta) * Math.Abs(longMotion);
            }
            SendMessage(target, m.Msg, m.WParam, m.LParam);
        }
        void EnableLongPassThrough() {
            if (!IsHandleCreated) return;
            int style = GetWindowLong(Handle, -20);
            SetWindowLong(Handle, -20, (style | 0x00080000) & ~0x00000020);   // WS_EX_LAYERED, not WS_EX_TRANSPARENT
            SetLayeredWindowAttributes(Handle, (uint)(LongKeyColor.ToArgb() & 0x00FFFFFF), 255, 0x00000001);   // LWA_COLORKEY
        }
        void DisableLongPassThrough() {
            if (!IsHandleCreated) return;
            int style = GetWindowLong(Handle, -20);
            SetWindowLong(Handle, -20, style & ~0x00000020);
            // LWA_ALPHA restores the window's own opacity, which tests lower to stay invisible.
            byte alpha = (byte)Math.Max(1, Math.Min(255, Math.Round(Opacity * 255)));
            SetLayeredWindowAttributes(Handle, 0, alpha, 0x00000002);
        }
        void StartLongCapture() {
            if (capture == null || longMode) return;
            longRegion = captureRect;
            // Rows are capped by count and by total pixels: 40M pixels is about 160 MB of canvas.
            int rows = Math.Min(32000, Math.Min(capture.Height * 60, Math.Max(capture.Height, 40000000 / Math.Max(1, capture.Width))));
            longLimit = Math.Max(capture.Height, rows);
            longImage = new Bitmap(capture.Width, longLimit, PixelFormat.Format32bppPArgb);
            using (var canvas = Graphics.FromImage(longImage)) canvas.DrawImage(capture, new Rectangle(0, 0, capture.Width, capture.Height));
            longCanvas = new uint[longLimit];
            longFilled = longStored = capture.Height;
            longMoved = false;
            longResult = false;
            longMotion = 0;
            longTicks = 0;
            // The canvas rows are the frozen crop, so the hashes come from that same crop. Seeding
            // from a live frame leaves the hashes a scroll behind the pixels: the page moves on
            // between the freeze and the first tick, and the seam then repeats or skips those rows.
            longSignature = LongCaptureStitcher.RowSignature(capture);
            Array.Copy(longSignature, 0, longCanvas, 0, Math.Min(longSignature.Length, longLimit));
            ClearCaptureRecognition();
            longMode = true;
            captureOcrAction.Visible = pinAction.Visible = false;
            hoverButton = 0;
            pressedButton = 0;
            finishHover = 0;
            finishPressed = false;
            Cursor = Cursors.Default;
            LayoutLongBar();
            previewBox = Rectangle.Empty;
            LayoutPreview();
            EnableLongPassThrough();
            if (longTimer == null) {
                longTimer = new System.Windows.Forms.Timer();
                longTimer.Interval = 60;   // sampled twice as often, so one flick is never a whole frame
                longTimer.Tick += delegate { TickLongCapture(); };
            }
            longTimer.Start();
            Invalidate();
        }
        Bitmap GrabRegion() {
            try { return Grab(new Rectangle(longRegion.X + desktop.X, longRegion.Y + desktop.Y, longRegion.Width, longRegion.Height)); }
            catch (Exception) { return null; }
        }
        internal void TickLongCapture() {
            if (!longMode) return;
            CaptureLongFrame();
            if (longFilled >= longLimit || longTicks >= LongMaxTicks) FinishLongCapture(false);
        }
        void CaptureLongFrame() {
            Bitmap frame = FrameSource != null ? FrameSource() : GrabRegion();
            if (frame == null) {
                if (!longFrameUnavailable) {
                    longFrameUnavailable = true;
                    LayoutLongBar();
                    Invalidate();
                }
                return;
            }
            longFrameUnavailable = false;
            longTicks++;
            uint[] signature = LongCaptureStitcher.RowSignature(frame);
            if (longCanvas != null && longImage != null && longSignature != null && !longSignature.SequenceEqual(signature)) {
                int height = longRegion.Height, top = longFilled - height;
                // Keep confirmed rows available for matching after the visible preview shrinks.
                int matchedRows = longStored;
                int? located = LongCaptureStitcher.FindPosition(longCanvas, matchedRows, signature, top, matchedRows - top - 12, longMotion);
                if (!located.HasValue && longFilled < longStored) {
                    // A page may repaint below the current position after a rollback.
                    matchedRows = longFilled;
                    located = LongCaptureStitcher.FindPosition(longCanvas, matchedRows, signature, top, height - 12, longMotion);
                }
                if (located.HasValue && located.Value != top) {
                    int bottom = Math.Min(located.Value + height, longLimit);
                    if (bottom > matchedRows) {
                        int source = matchedRows - located.Value, fresh = bottom - matchedRows;
                        using (var canvas = Graphics.FromImage(longImage))
                            canvas.DrawImage(frame, new Rectangle(0, matchedRows, longRegion.Width, fresh),
                                new Rectangle(0, source, longRegion.Width, fresh), GraphicsUnit.Pixel);
                        Array.Copy(signature, source, longCanvas, matchedRows, fresh);
                        longStored = bottom;
                    }
                    longMotion = located.Value - top;
                    longFilled = bottom;
                    longMoved = true;
                }
            }
            frame.Dispose();
            longSignature = signature;
            LayoutLongBar();
            Invalidate();
        }
        void PaintLongCapture(Graphics g) {
            // Everything but the frame is keyed out, so the page stays live and keeps scrolling.
            g.Clear(LongKeyColor);
            // The same one pixel rim an ordinary selection draws, moved a pixel outside the region so it
            // is never stitched into the long image. Nothing dims the page here, so the rim carries a dark
            // backing hairline: white on a dark page, black on a white one, a clean edge on either.
            // DrawRectangle spans width + 1 pixels, so + 1 puts the right and bottom edges one
            // pixel outside the region too: the rim hugs the region on all four sides.
            using (var edge = new Pen(Color.White)) g.DrawRectangle(edge, longRegion.X - 1, longRegion.Y - 1, longRegion.Width + 1, longRegion.Height + 1);
            using (var shade = new Pen(Color.Black)) g.DrawRectangle(shade, longRegion.X - 2, longRegion.Y - 2, longRegion.Width + 3, longRegion.Height + 3);
            LayoutLongBar();
            bool hot = finishHover != 0;
            if (!finishBar.IsEmpty) {
                using (var back = new SolidBrush(hot ? Color.White : Color.FromArgb(235, 24, 24, 24))) g.FillRectangle(back, finishBar);
                using (var edge = new Pen(Color.FromArgb(120, 255, 255, 255))) g.DrawRectangle(edge, finishBar.X, finishBar.Y, finishBar.Width - 1, finishBar.Height - 1);
                TextRenderer.DrawText(g, LongBarText(), labelFont, finishBar, hot ? Color.Black : Color.White, TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.SingleLine | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPrefix);
            }
            LayoutPreview();
            DrawPreview(g);
        }
        // The card keeps the region's aspect ratio so the stitch reads like the page it came from.
        void LayoutPreview() {
            previewBox = Rectangle.Empty;
            if (longImage == null) return;
            // The card takes the free band beside the frame, so the stitch is judged at the largest
            // size the display allows instead of a fixed thumbnail.
            const int margin = 12, side = 14;
            int rightRoom = captureDisplay.Right - margin - (longRegion.Right + side);
            int leftRoom = longRegion.Left - side - (captureDisplay.Left + margin);
            int room = Math.Max(rightRoom, leftRoom);
            if (room < PreviewMinWidth) return;   // the frame fills the width
            int maxHeight = Math.Min(PreviewMaxHeight, captureDisplay.Height - margin * 2);
            if (maxHeight < PreviewMinHeight) return;
            int width = Math.Min(PreviewMaxWidth, room);
            // The card is as tall as the stitch it shows, so it never leaves a large empty box
            // under the pixels; once the stitch outgrows the display the card stops and scales down.
            int rows = Math.Min(longFilled, longImage.Height);
            Size caption = TextRenderer.MeasureText("预览 · 0 像素", labelFont);
            int contentWidth = Math.Max(1, width - 6);
            int drawn = rows > 0 ? (int)Math.Ceiling(rows * (double)contentWidth / longImage.Width) : 0;
            int height = Math.Min(maxHeight, Math.Max(PreviewMinHeight, caption.Height + 2 + 3 + drawn));
            int left = rightRoom >= leftRoom ? longRegion.Right + side : longRegion.Left - side - width;
            int top = captureDisplay.Top + margin;
            previewBox = new Rectangle(left, top, width, height);
            if (!finishBar.IsEmpty && previewBox.IntersectsWith(finishBar)) {
                int above = finishBar.Top - 8 - top;
                int below = finishBar.Bottom + 8;
                int belowHeight = captureDisplay.Bottom - margin - below;
                if (above >= PreviewMinHeight) previewBox.Height = Math.Min(height, above);
                else if (belowHeight >= PreviewMinHeight) previewBox = new Rectangle(left, below, width, Math.Min(height, belowHeight));
                else previewBox = Rectangle.Empty;
            }
        }
        // The whole stitch so far, however tall it has grown, shrunk to fit and anchored at the top
        // so new rows always appear at the bottom edge of the card.
        void DrawPreview(Graphics g) {
            if (previewBox.IsEmpty || longImage == null) return;
            Rectangle area = previewBox;
            using (var back = new SolidBrush(Color.FromArgb(235, 24, 24, 24))) g.FillRectangle(back, area);
            using (var edge = new Pen(Color.FromArgb(140, 255, 255, 255))) g.DrawRectangle(edge, area.X, area.Y, area.Width - 1, area.Height - 1);
            int rows = Math.Min(longFilled, longImage.Height);
            if (rows <= 0) return;
            // The caption owns its own band, so it never sits on top of the pixels being judged.
            string caption = "预览 · " + rows.ToString("N0") + " 像素";
            Size size = TextRenderer.MeasureText(caption, labelFont);
            var head = new Rectangle(area.X + 3, area.Y + 3, area.Width - 6, size.Height + 2);
            TextRenderer.DrawText(g, caption, labelFont, head, Color.White, TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.SingleLine | TextFormatFlags.NoPrefix);
            Rectangle inner = new Rectangle(area.X + 3, head.Bottom, area.Width - 6, area.Bottom - 3 - head.Bottom);
            if (inner.Width < 8 || inner.Height < 8) return;
            double scale = Math.Min((double)inner.Width / longImage.Width, (double)inner.Height / rows);
            int width = Math.Max(1, (int)Math.Round(longImage.Width * scale));
            int target = Math.Max(1, (int)Math.Round(rows * scale));
            var smooth = g.InterpolationMode;
            var offset = g.PixelOffsetMode;
            g.InterpolationMode = System.Drawing.Drawing2D.InterpolationMode.HighQualityBilinear;
            g.PixelOffsetMode = System.Drawing.Drawing2D.PixelOffsetMode.Half;
            g.DrawImage(longImage, new Rectangle(inner.X + (inner.Width - width) / 2, inner.Y, width, target), new Rectangle(0, 0, longImage.Width, rows), GraphicsUnit.Pixel);
            g.InterpolationMode = smooth;
            g.PixelOffsetMode = offset;
        }
        string LongBarText() {
            if (longFrameUnavailable) return "长图 · 暂时无法抓屏，正在重试 · 空格结束";
            return longMoved
                ? "长图 · 已拼接 " + longFilled.ToString("N0") + " 像素 · 上下滚动，点这里或按空格结束"
                : "长图 · 现在滚动页面，点这里或按空格结束";
        }
        // Clear of the thin frame, so the bar and the outline never read as one shape.
        void LayoutLongBar() {
            Size size = TextRenderer.MeasureText(LongBarText(), labelFont);
            int width = Math.Min(size.Width + 24, longRegion.Width + 160), height = size.Height + 10;
            finishBar = LongBarOn(captureDisplay, width, height);
            if (!finishBar.IsEmpty) return;
            foreach (Rectangle monitor in monitors) {
                finishBar = LongBarOn(Rectangle.Intersect(monitor, ClientRectangle), width, height);
                if (!finishBar.IsEmpty) return;
            }
        }
        Rectangle LongBarOn(Rectangle display, int width, int height) {
            Rectangle room = Rectangle.Inflate(display, -4, -4);
            width = Math.Min(width, room.Width);
            if (width <= 0 || height > room.Height) return Rectangle.Empty;
            int left = Math.Max(room.Left, Math.Min(longRegion.Left, room.Right - width));
            int below = Math.Max(room.Top, longRegion.Bottom + 8);
            if (below + height <= room.Bottom) return new Rectangle(left, below, width, height);
            int above = Math.Min(room.Bottom, longRegion.Top - 8) - height;
            if (above >= room.Top) return new Rectangle(left, above, width, height);
            int top = Math.Max(room.Top, Math.Min(longRegion.Top, room.Bottom - height));
            int right = Math.Max(room.Left, longRegion.Right + 8);
            int rightWidth = room.Right - right, leftWidth = Math.Min(room.Right, longRegion.Left - 8) - room.Left;
            int minimum = Math.Min(width, 120);
            if (rightWidth >= minimum) return new Rectangle(right, top, Math.Min(width, rightWidth), height);
            if (leftWidth >= minimum) {
                width = Math.Min(width, leftWidth);
                return new Rectangle(room.Left + leftWidth - width, top, width, height);
            }
            return Rectangle.Empty;
        }
        internal void StopLongTimer() {
            if (longTimer != null) { longTimer.Stop(); longTimer.Dispose(); longTimer = null; }
        }
        void CleanupLongState() {
            StopLongTimer();
            if (longImage != null) { longImage.Dispose(); longImage = null; }
            longSignature = null;
            longMode = false;
            longMoved = false;
            longFrameUnavailable = false;
            longMotion = 0;
            finishBar = Rectangle.Empty;
            finishHover = 0;
            finishPressed = false;
            previewBox = Rectangle.Empty;
            longFilled = longStored = 0;
            longCanvas = null;
            longTicks = 0;
        }
        void FinishLongCapture(bool sampleLatest = true) {
            if (!longMode) return;
            StopLongTimer();
            if (sampleLatest) CaptureLongFrame();
            Bitmap tall = null;
            try {
                int height = Math.Min(longFilled, longImage.Height);
                if (height > 0) tall = longImage.Clone(new Rectangle(0, 0, longImage.Width, height), PixelFormat.Format32bppPArgb);
            } catch (Exception) { tall = null; }
            CleanupLongState();
            DisableLongPassThrough();
            Cursor = Cursors.Cross;
            Activate();
            if (tall == null) { if (capture != null) { capture.Dispose(); capture = null; } Invalidate(); return; }
            if (capture != null) { capture.Dispose(); capture = null; }
            capture = tall;
            longResult = true;
            hoverButton = 0;
            pressedButton = 0;
            captureRect = FitPreview(tall.Size);
            ShowLongResultActions();
            Invalidate();
        }
        // A tall image is shown scaled to the display, but saving and copying always use its real pixels.
        Rectangle FitPreview(Size size) {
            Rectangle display = captureDisplay;
            int previewArea = Math.Max(1, display.Height - LongResultActionHeight - LongResultActionGap);
            int captionRoom = Math.Min(32, previewArea / 3);
            int maxWidth = Math.Max(1, Math.Min(display.Width - 16, Math.Max(64, display.Width - 80)));
            int maxHeight = Math.Max(1, Math.Min(previewArea - captionRoom - 8, Math.Max(64, display.Height - 160)));
            double scale = Math.Min(1.0, Math.Min((double)maxWidth / Math.Max(1, size.Width), (double)maxHeight / Math.Max(1, size.Height)));
            int width = Math.Max(1, (int)Math.Round(size.Width * scale)), height = Math.Max(1, (int)Math.Round(size.Height * scale));
            return new Rectangle(display.Left + (display.Width - width) / 2, display.Top + (previewArea + captionRoom - height) / 2, width, height);
        }
        void ShowLongResultActions() {
            const string confirmText = "确定并复制";
            int width = Math.Min(360, Math.Max(5, captureDisplay.Width - 16));
            int gap = Math.Min(LongResultActionGap, width / 10), available = width - 3 * gap;
            int pinWidth = Math.Min(LongResultActionHeight, available / 5), textWidth = available - pinWidth;
            int saveWidth = Math.Min(76, textWidth / 3), ocrWidth = Math.Min(84, textWidth / 3);
            int left = captureDisplay.Left + (captureDisplay.Width - width) / 2;
            int top = captureRect.Bottom + LongResultActionGap;
            int confirmWidth = textWidth - saveWidth - ocrWidth;
            longSaveAction.SetBounds(left, top, saveWidth, LongResultActionHeight);
            LayoutOcrAction(longSaveAction.Right + gap, top, ocrWidth, LongResultActionHeight);
            LayoutPinAction(captureOcrAction.Right + gap, top, pinWidth, LongResultActionHeight);
            longConfirmAction.SetBounds(pinAction.Right + gap, top, confirmWidth, LongResultActionHeight);
            longConfirmAction.Text = confirmWidth >= TextRenderer.MeasureText(confirmText, labelFont).Width + 16 ? confirmText : "确定";
            longSaveAction.Visible = longConfirmAction.Visible = true;
            longConfirmAction.Select();
        }
        void LayoutPinAction(int x, int y, int width, int height) {
            pinAction.SetBounds(x, y, width, height);
            pinAction.Visible = true;
        }
        void LayoutOcrAction(int x, int y, int width, int height) {
            captureOcrAction.SetBounds(x, y, width, height);
            SetOcrAction("识别文字", "识字", "在截图框内识别文字");
            captureOcrAction.AccessibleName = "识别截图文字";
            captureOcrAction.Visible = true;
        }
        void SetOcrAction(string text, string compactText, string help) {
            captureOcrAction.Text = captureOcrAction.Width >= TextRenderer.MeasureText(text, labelFont).Width + 16 ? text : compactText;
            captureOcrAction.AccessibleName = text;
            captureTip.SetToolTip(captureOcrAction, help + "，右键可转为 Markdown");
        }
        async void RecognizeOrCopyCaptureText(object sender, EventArgs e) {
            if (capture == null || longMode || pendingCaptureOcr != null) return;
            if (!String.IsNullOrWhiteSpace(captureOcrText)) { CopyCaptureText(); return; }
            using (var request = new CancellationTokenSource()) {
                pendingCaptureOcr = request;
                SetOcrAction("正在识别", "识别中", "正在离线识别截图文字");
                captureOcrAction.Enabled = false;
                try {
                    Dictionary<string, object> result;
                    using (var pixels = new Bitmap(capture))
                        result = await Task.Run(() => ScreenshotOcr(pixels, request.Token));
                    if (pendingCaptureOcr != request) return;
                    // Publish the full result before the text view is shown: laying it out
                    // pumps messages, so a reader during that window must not see stale data.
                    captureRecognition = result;
                    ShowCaptureText(result["spans"], Convert.ToString(result["text"]));
                } catch (Exception error) {
                    if (pendingCaptureOcr == request)
                        SetOcrAction(error is TimeoutException ? "识别超时" : "识别失败", "重试", "点击重新识别文字");
                } finally {
                    if (pendingCaptureOcr == request) {
                        pendingCaptureOcr = null;
                        captureOcrAction.Enabled = true;
                    }
                }
            }
        }
        void OpenCaptureMarkdown() {
            if (capture == null || longMode) return;
            using (var pixels = new Bitmap(capture))
            using (var window = new MarkdownWindow(pixels, "截图", "截图_" + DateTime.Now.ToString("yyyyMMdd_HHmmss") + ".md",
                delegate(CancellationToken token) { return Task.Run(() => LocalPreviewWorker.ConvertScreenshot(pixels, token)); })) {
                window.ShowDialog(this);
            }
        }
        void ShowCaptureText(object spans, string text) {
            captureTextView.Bounds = captureRect;
            captureTextView.Image = capture;
            captureTextView.SetTextLayer(spans);
            captureOcrText = String.IsNullOrWhiteSpace(text) ? captureTextView.SearchableText : text;
            if (String.IsNullOrWhiteSpace(captureOcrText)) {
                SetOcrAction("未识别到文字", "无文字", "未识别到文字，点击重试");
                return;
            }
            // The painted toolbar must stay clickable when it falls inside the capture.
            Rectangle toolbar = CaptureToolbarBounds();
            if (!longResult && toolbar.IntersectsWith(captureRect)) {
                toolbar.Offset(-captureRect.X, -captureRect.Y);
                var region = new Region(captureTextView.ClientRectangle);
                region.Exclude(toolbar);
                captureTextView.Region = region;
            }
            captureTextView.Visible = captureTextView.TextLayer.Count > 0;
            if (captureTextView.Visible) captureTextView.Focus();
            ShowCopyCaptureText();
        }
        void ShowCopyCaptureText() {
            if (captureTextView.HasSelection)
                SetOcrAction("复制选中", "复制", "复制已选中的文字（Ctrl+C）");
            else
                SetOcrAction("复制文字", "复制", "复制全部识别文字，也可在截图框内拖选后按 Ctrl+C");
        }
        internal string CaptureTextToCopy() {
            return captureTextView.HasSelection ? captureTextView.SelectedText : captureOcrText;
        }
        void CopyCaptureText() {
            string text = CaptureTextToCopy();
            if (String.IsNullOrWhiteSpace(text)) return;
            try {
                Clipboard.SetText(text);
                SetOcrAction("已复制", "已复制", "已将文字复制到剪贴板");
            } catch (System.Runtime.InteropServices.ExternalException) {
                SetOcrAction("复制失败", "重试", "剪贴板暂不可用，点击重试");
            }
        }
        void ClearCaptureRecognition() {
            var request = pendingCaptureOcr;
            pendingCaptureOcr = null;
            if (request != null) request.Cancel();
            captureOcrText = null;
            captureRecognition = null;
            captureOcrAction.Enabled = true;
            captureTextView.Visible = false;
            captureTextView.CancelPan();
            captureTextView.Image = null;
            captureTextView.SetTextLayer(null);
            var region = captureTextView.Region;
            if (region != null) {
                captureTextView.Region = null;
                region.Dispose();
            }
        }

        // Saves by extension; the dialog is the only part that needs a desktop.
        internal static bool SaveImage(Bitmap image, string path, out string error) {
            error = null;
            if (image == null) { error = "没有可保存的图像"; return false; }
            if (String.IsNullOrEmpty(path)) { error = "没有选择文件"; return false; }
            try {
                System.Drawing.Imaging.ImageFormat format = System.Drawing.Imaging.ImageFormat.Png;
                string extension = Path.GetExtension(path).ToLowerInvariant();
                if (extension == ".jpg" || extension == ".jpeg") format = System.Drawing.Imaging.ImageFormat.Jpeg;
                else if (extension == ".bmp") format = System.Drawing.Imaging.ImageFormat.Bmp;
                image.Save(path, format);
                return true;
            } catch (Exception e) { error = e.Message; return false; }
        }

        void SaveCapture() {
            if (capture == null) return;
            string folder = String.IsNullOrEmpty(lastSaveDirectory) ? Environment.GetFolderPath(Environment.SpecialFolder.MyPictures) : lastSaveDirectory;
            using (var dialog = new SaveFileDialog()) {
                dialog.Title = "保存截图";
                dialog.Filter = "PNG 图片 (*.png)|*.png|JPEG 图片 (*.jpg)|*.jpg|BMP 图片 (*.bmp)|*.bmp";
                dialog.FilterIndex = 1;
                dialog.DefaultExt = "png";
                dialog.AddExtension = true;
                dialog.OverwritePrompt = true;
                dialog.FileName = "截图_" + DateTime.Now.ToString("yyyyMMdd_HHmmss") + ".png";
                if (!String.IsNullOrEmpty(folder)) dialog.InitialDirectory = folder;
                if (dialog.ShowDialog(this) != DialogResult.OK) return;
                string error;
                if (!SaveImage(capture, dialog.FileName, out error)) {
                    MessageBox.Show(this, "保存失败：" + error, "FileLens 截图", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                    return;
                }
                lastSaveDirectory = Path.GetDirectoryName(dialog.FileName);
                SavedPath = dialog.FileName;
            }
            FinishCapture();
        }

        void FinishCapture() {
            if (capture == null) return;
            ClearCaptureRecognition();
            Result = capture;
            capture = null;
            DialogResult = DialogResult.OK;
            Close();
        }

        void DiscardCapture() {
            if (capture == null) return;
            ClearCaptureRecognition();
            capture.Dispose();
            capture = null;
            longResult = false;
            captureOcrAction.Visible = pinAction.Visible = false;
            longSaveAction.Visible = longConfirmAction.Visible = false;
            captureRect = Rectangle.Empty;
            hoverButton = 0;
            pressedButton = 0;
            Cursor = Cursors.Cross;
            Invalidate();
        }

        protected override void OnMouseDown(MouseEventArgs e) {
            if (longMode) {
                if (e.Button == MouseButtons.Left && FinishBarBounds.Contains(e.Location)) { finishPressed = true; Invalidate(); }
                return;
            }
            if (e.Button == MouseButtons.Right) { Cancel(); return; }
            if (e.Button != MouseButtons.Left) { base.OnMouseDown(e); return; }
            if (capture != null && !longResult) {
                if (saveButton.Contains(e.Location)) { pressedButton = 1; Invalidate(); return; }
                if (longButton.Contains(e.Location)) { pressedButton = 2; Invalidate(); return; }
                if (doneButton.Contains(e.Location)) { pressedButton = 3; Invalidate(); return; }
            }
            // Anywhere else starts a fresh selection over the frozen frame.
            DiscardCapture();
            anchor = e.Location;
            pointer = e.Location;
            dragging = true;
            Capture = true;
            Invalidate();
            base.OnMouseDown(e);
        }

        protected override void OnMouseMove(MouseEventArgs e) {
            base.OnMouseMove(e);
            if (longMode) {
                int hot = FinishBarBounds.Contains(e.Location) ? 1 : 0;
                Cursor = hot != 0 ? Cursors.Hand : Cursors.Default;
                if (hot != finishHover) { finishHover = hot; Invalidate(); }
                return;
            }
            if (capture != null && !longResult) {
                int hot = saveButton.Contains(e.Location) ? 1 : longButton.Contains(e.Location) ? 2 : doneButton.Contains(e.Location) ? 3 : 0;
                Cursor = hot != 0 ? Cursors.Hand : Cursors.Cross;
                if (hot != hoverButton) { hoverButton = hot; Invalidate(); }
                return;
            }
            if (!dragging) return;
            pointer = e.Location;
            Invalidate();
        }

        protected override void OnMouseUp(MouseEventArgs e) {
            base.OnMouseUp(e);
            if (longMode) {
                bool pressed = finishPressed;
                finishPressed = false;
                if (pressed && e.Button == MouseButtons.Left && FinishBarBounds.Contains(e.Location)) FinishLongCapture();
                return;
            }
            if (capture != null) {
                int pressed = pressedButton;
                pressedButton = 0;
                if (pressed != 0 && e.Button == MouseButtons.Left) {
                    Rectangle bounds = pressed == 1 ? saveButton : pressed == 2 ? longButton : doneButton;
                    if (bounds.Contains(e.Location)) {
                        if (pressed == 1) SaveCapture();
                        else if (pressed == 2) StartLongCapture();
                        else FinishCapture();
                    } else Invalidate();
                }
                return;
            }
            if (!dragging || e.Button != MouseButtons.Left) return;
            dragging = false;
            if (Capture) Capture = false;
            if (!anchor.HasValue) return;
            Rectangle selection = CaptureGeometry.Clamp(CaptureGeometry.Normalize(anchor.Value, e.Location), ClientRectangle);
            anchor = null;
            if (selection.Width <= 0 || selection.Height <= 0) { Invalidate(); return; }
            if (selection.Width == 1 && selection.Height == 1) { Invalidate(); return; }   // a click keeps the frame open
            Bitmap crop = CaptureGeometry.Crop(snapshot, new Rectangle(selection.X + desktop.X, selection.Y + desktop.Y, selection.Width, selection.Height), desktop);
            if (crop == null) { Invalidate(); return; }
            // Freeze the pixels and offer save/done instead of closing right away.
            capture = crop;
            captureRect = selection;
            hoverButton = 0;
            LayoutToolbar(selection, e.Location);
            Invalidate();
        }

        protected override void OnMouseCaptureChanged(EventArgs e) {
            base.OnMouseCaptureChanged(e);
            if (dragging && !Capture) Cancel();
        }

        protected override void OnKeyDown(KeyEventArgs e) {
            if (longMode && (e.KeyCode == Keys.Escape || e.KeyCode == Keys.Space || e.KeyCode == Keys.Enter)) { e.Handled = true; e.SuppressKeyPress = true; FinishLongCapture(); return; }
            if (e.KeyCode == Keys.Escape) { e.Handled = true; e.SuppressKeyPress = true; Cancel(); return; }
            if (capture != null && e.KeyCode == Keys.Enter) { e.Handled = true; e.SuppressKeyPress = true; FinishCapture(); return; }
            base.OnKeyDown(e);
        }

        protected override bool ProcessCmdKey(ref Message msg, Keys keyData) {
            if (longMode && (keyData == Keys.Escape || keyData == Keys.Space || keyData == Keys.Enter)) { FinishLongCapture(); return true; }
            if (keyData == Keys.Escape) { Cancel(); return true; }
            if (capture != null) {
                if (keyData == Keys.Enter) { FinishCapture(); return true; }
                if (keyData == (Keys.Control | Keys.S)) { SaveCapture(); return true; }
                if (!String.IsNullOrWhiteSpace(captureOcrText)) {
                    if (keyData == (Keys.Control | Keys.C)) { CopyCaptureText(); return true; }
                    if (keyData == (Keys.Control | Keys.A) && captureTextView.Visible) { captureTextView.SelectAllText(); return true; }
                }
            }
            return base.ProcessCmdKey(ref msg, keyData);
        }

        protected override void WndProc(ref Message m) {
            // The wheel goes to the window with focus, and the frame keeps focus so Esc works:
            // hand the wheel to whatever sits under the pointer instead of swallowing it.
            if (longMode && (m.Msg == 0x020A || m.Msg == 0x020E)) {
                ForwardLongWheel(m);
                return;
            }
            if (m.Msg == 0x0084 && longMode) {   // WM_NCHITTEST: the region clicks through, the bar does not
                long value = m.LParam.ToInt64();
                Point screen = new Point((short)(value & 0xFFFF), (short)((value >> 16) & 0xFFFF));
                m.Result = FinishBarBounds.Contains(PointToClient(screen)) ? (IntPtr)1 : (IntPtr)(-1);   // HTCLIENT : HTTRANSPARENT
                return;
            }
            if (m.Msg == 0x007E) { LayoutChanged = true; Cancel(); return; }   // WM_DISPLAYCHANGE
            if (m.Msg == 0x02E0 || m.Msg == 0x02E3) { m.Result = IntPtr.Zero; return; }   // keep the frozen frame in physical pixels
            base.WndProc(ref m);
        }

        void Cancel() {
            dragging = false;
            if (Capture) Capture = false;
            anchor = null;
            DiscardCapture();
            if (longMode) { CleanupLongState(); DisableLongPassThrough(); }
            pressedButton = 0;
            if (IsDisposed) return;
            DialogResult = DialogResult.Cancel;
            Close();
        }

        protected override void Dispose(bool disposing) {
            if (disposing && !IsDisposed) {
                ClearCaptureRecognition();
                captureOcrAction.ContextMenuStrip.Dispose();
                captureTip.Dispose();
                labelFont.Dispose();
                if (snapshot != null) snapshot.Dispose();
                if (capture != null) { capture.Dispose(); capture = null; }
                CleanupLongState();
            }
            base.Dispose(disposing);
        }
    }
}
