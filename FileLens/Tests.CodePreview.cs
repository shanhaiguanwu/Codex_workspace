using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using FileLens;

class CodePreviewTests {
    const int ByteLimit = 5 * 1024 * 1024;
    const int GetFirstVisibleLine = 0x00CE;
    const int LineScroll = 0x00B6;
    const int HorizontalScroll = 0x0114, ScrollRight = 1, ScrollToLeft = 6;
    const BindingFlags Fields = BindingFlags.Instance | BindingFlags.NonPublic;
    static readonly Color KeywordColor = Color.FromArgb(52, 75, 133), StringColor = Color.FromArgb(36, 90, 67),
        CommentColor = Color.FromArgb(89, 97, 107), NumberColor = Color.FromArgb(129, 76, 45),
        AttributeColor = Color.FromArgb(101, 70, 120);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern IntPtr SendMessage(IntPtr window, int message, IntPtr wparam, IntPtr lparam);
    [DllImport("user32.dll")]
    static extern bool PrintWindow(IntPtr window, IntPtr graphics, uint flags);

    sealed class TestWindow : MainWindow {
        internal TestWindow(string path, PreviewCache cache) : base(path, cache) {}
        internal bool Key(Keys key) {
            Message message = new Message();
            return base.ProcessCmdKey(ref message, key);
        }
    }
    static T Get<T>(MainWindow window, string name) {
        return (T)typeof(MainWindow).GetField(name, Fields).GetValue(window);
    }
    static object Call(MainWindow window, string name, params object[] args) {
        return typeof(MainWindow).GetMethod(name, Fields).Invoke(window, args);
    }
    static void Check(bool condition, string message) {
        if (!condition) throw new Exception(message);
    }
    static void CheckText(string actual, string expected, string message) {
        if (actual == expected) return;
        int first = 0;
        while (first < actual.Length && first < expected.Length && actual[first] == expected[first]) first++;
        int found = first < actual.Length ? actual[first] : -1;
        int wanted = first < expected.Length ? expected[first] : -1;
        throw new Exception(message + ": mismatch at " + first + " (" + found + " vs " + wanted +
            "), lengths " + actual.Length + " vs " + expected.Length);
    }
    static void CheckColor(RichTextBox preview, string fragment, Color expected, int from = 0) {
        int start = preview.Text.IndexOf(fragment, from, StringComparison.Ordinal);
        Check(start >= 0, "Fixture contains " + fragment);
        preview.Select(start, fragment.Length);
        Check(preview.SelectionColor.ToArgb() == expected.ToArgb(), "Unexpected color for " + fragment + ": " + preview.SelectionColor);
    }
    static void Wait(Func<bool> predicate, string message) {
        var timer = Stopwatch.StartNew();
        while (!predicate() && timer.ElapsedMilliseconds < 45000) {
            Application.DoEvents();
            Thread.Sleep(20);
        }
        Check(predicate(), message);
    }
    static void CheckGutter(Control gutter, RichTextBox source, int expectedFirstLine) {
        Application.DoEvents();
        int first = SendMessage(source.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32();
        Check(first == expectedFirstLine, "Rich Edit first visible line: " + first + ", expected " + expectedFirstLine);
        CheckNumberAt(gutter, source, first, first + 1);
    }
    static void CheckNumberAt(Control gutter, RichTextBox source, int displayLine, int sourceLine, bool marked = false) {
        int y = source.GetPositionFromCharIndex(source.GetFirstCharIndexFromLine(displayLine)).Y;
        int next = source.GetFirstCharIndexFromLine(displayLine + 1);
        int height = next < 0 ? gutter.Font.Height : Math.Max(gutter.Font.Height, source.GetPositionFromCharIndex(next).Y - y);
        using (var actual = new Bitmap(gutter.Width, gutter.Height))
        using (var expected = new Bitmap(gutter.Width, gutter.Height)) {
            gutter.DrawToBitmap(actual, gutter.ClientRectangle);
            using (var graphics = Graphics.FromImage(expected)) {
                graphics.Clear(Color.White);
                TextRenderer.DrawText(graphics, sourceLine.ToString(), gutter.Font,
                    new Rectangle(0, y, gutter.Width - gutter.Font.Height / 2, height), Color.Black,
                    TextFormatFlags.NoPadding | TextFormatFlags.SingleLine | TextFormatFlags.Right | TextFormatFlags.VerticalCenter);
            }
            // Screen and bitmap renderers may apply different antialiasing to the same glyph.
            int expectedInk = 0, sharedInk = 0;
            for (int row = Math.Max(0, y); row < Math.Min(gutter.Height, y + height); row++)
                for (int x = 0; x < gutter.Width - 1; x++) {
                    if (expected.GetPixel(x, row).R >= 128) continue;
                    expectedInk++;
                    int actualInk = actual.GetPixel(x, row).R;
                    if (marked ? actualInk > 63 : actualInk < 192) sharedInk++;
                }
            Check(expectedInk > 0 && sharedInk * 2 >= expectedInk, "Visible line number is aligned with source line " + sourceLine);
            if (marked) Check(actual.GetPixel(2, Math.Max(0, y)).ToArgb() == Color.Black.ToArgb(), "Marked gutter has an inverse background");
        }
    }
    static void Run(string folder, string capture) {
        string cs = Path.Combine(folder, "示例.CS"), py = Path.Combine(folder, "sample.py");
        string plain = Path.Combine(folder, "plain.txt"), empty = Path.Combine(folder, "empty.py");
        string legacyEncoding = Path.Combine(folder, "UTF16.py"), binary = Path.Combine(folder, "binary.cs");
        string pdf = Path.Combine(folder, "content.cs"), png = Path.Combine(folder, "content.py");
        string longLine = "\t// " + new string('X', 1400);
        string code = "class 示例 {\r\n\tint Alpha = 1;\n\n\tint alpha = 2;\r" + longLine + "\n}";
        for (int line = 7; line <= 180; line++) code += "\n// Source line " + line;
        File.WriteAllText(cs, code, new UTF8Encoding(true));
        File.WriteAllText(py, "def 示例():\n\treturn '文本'\n");
        File.WriteAllText(plain, "ordinary text");
        File.WriteAllBytes(empty, new byte[0]);
        File.WriteAllText(legacyEncoding, "print('旧编码')", Encoding.Unicode);
        File.WriteAllBytes(binary, new byte[]{255, 0, 1, 2, 3});
        File.Copy("Assets/test-fixtures/two-pages.pdf", pdf);
        File.Copy("Assets/test-fixtures/sample.png", png);

        string python = Environment.GetEnvironmentVariable("FILELENS_PYTHON");
        Environment.SetEnvironmentVariable("FILELENS_PYTHON", Path.Combine(folder, "missing-python.exe"));
        var cache = new PreviewCache(Path.Combine(folder, "cache"));
        using (var window = new TestWindow(cs, cache)) {
            window.StartPosition = FormStartPosition.Manual;
            window.Location = new Point(-3000, -3000);
            window.Show();
            Application.DoEvents();
            var preview = Get<RichTextBox>(window, "preview");
            var gutter = Get<Control>(window, "codeLineNumbers");
            var metadata = Get<Label>(window, "documentMeta");
            var copy = Get<Button>(window, "copyContent");
            var query = Get<TextBox>(window, "findInput");
            var hex = Get<Button>(window, "hexToggle");
            Check(preview.ReadOnly && !preview.WordWrap && preview.Font.Name == "Consolas", "Read-only fixed-width code");
            Check(preview.ScrollBars == RichTextBoxScrollBars.Both && gutter.Visible && gutter.Right == preview.Left,
                "The line-number column is docked outside the scrolling text");
            Check(metadata.Text.Contains("C#") && metadata.Text.Contains("UTF-8 BOM"), "C# and BOM in metadata");
            string displayed = code.Replace("\r\n", "\n").Replace('\r', '\n');
            Check(preview.Text == displayed && (string)Call(window, "ContentToCopy") == displayed && copy.Text == "复制内容",
                "Whole preview copy contains only source, including tabs and blank lines");
            CheckGutter(gutter, preview, 0);
            int startX = preview.GetPositionFromCharIndex(0).X, gutterX = gutter.Left;
            SendMessage(preview.Handle, HorizontalScroll, new IntPtr(ScrollRight), IntPtr.Zero);
            Check(preview.GetPositionFromCharIndex(0).X != startX && gutter.Left == gutterX,
                "Horizontal scrolling moves source text while keeping the gutter fixed");
            CheckGutter(gutter, preview, 0);
            SendMessage(preview.Handle, HorizontalScroll, new IntPtr(ScrollToLeft), IntPtr.Zero);
            Check(window.Key(Keys.Control | Keys.F) && window.ActiveControl == query, "Ctrl+F opens source search");
            query.Text = "ALPHA";
            Check(window.Key(Keys.F3) && preview.SelectedText == "Alpha", "F3 finds the first match");
            Check(window.Key(Keys.F3) && preview.SelectedText == "alpha", "F3 finds the next match across blank lines");
            Check(window.Key(Keys.Shift | Keys.F3) && preview.SelectedText == "Alpha", "Shift+F3 returns to previous match");
            Check((string)Call(window, "ContentToCopy") == "Alpha" && copy.Text == "复制选中", "Copies the selection without line numbers");
            query.Text = "Source line 120";
            Check(window.Key(Keys.F3) && preview.SelectedText == "Source line 120", "Search selects the source on a distant line");
            int firstVisible = SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32();
            Check(firstVisible > 0, "Find scrolls the distant match into view");
            CheckGutter(gutter, preview, firstVisible);
            window.Key(Keys.Escape);
            SendMessage(preview.Handle, LineScroll, IntPtr.Zero, new IntPtr(8));
            CheckGutter(gutter, preview, firstVisible + 8);
            window.Size = new Size(760, 560);
            Application.DoEvents();
            firstVisible = SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32();
            CheckGutter(gutter, preview, firstVisible);
            Call(window, "LoadFile", py);
            Check(metadata.Text.Contains("Python") && gutter.Visible && preview.SelectionLength == 0 &&
                preview.Text == "def 示例():\n\treturn '文本'\n", "Python switches language and clears selection without a worker");
            Check(!(bool)Call(window, "FindMatch", 1), "Old-file search results are cleared");
            using (var locked = new FileStream(py, FileMode.Open, FileAccess.Read, FileShare.None)) {
                Call(window, "LoadFile", py);
                Check(Get<bool>(window, "showingCached") && gutter.Visible && metadata.Text.Contains("Python"),
                    "Locked source restores the code view and its metadata from the cache");
                Check(Get<Label>(window, "cacheBanner").Visible, "Cached file is marked stale");
            }
            Call(window, "LoadFile", plain);
            Check(preview.Text == "ordinary text" && preview.WordWrap && !gutter.Visible, "Ordinary text keeps the reading layout");
            Call(window, "LoadFile", empty);
            Check(!gutter.Visible && metadata.Text.Contains("文件为空") && !copy.Enabled, "Empty code has no fake line or copyable text");
            foreach (string invalid in new[]{legacyEncoding, binary}) {
                Call(window, "LoadFile", invalid);
                Check(!gutter.Visible && preview.Text.Contains("UTF-8") && hex.Visible, "Invalid source gives encoding help and optional hex");
            }

            CheckLineJump(window, folder);
            CheckScriptPreviews(window, folder);
            CheckJsxPreviews(window, folder);
            CheckDataPreviews(window, folder);
            CheckWebPreviews(window, folder);
            CheckMarkdownPreviews(window, folder);
            CheckXmlPreview(window, folder);
            CheckSqlPreview(window, folder);
            CheckShellPreviews(window, folder);
            CheckCPreviews(window, folder);
            CheckJvmPreviews(window, folder);
            CheckGoRustPreviews(window, folder);
            CheckPhpLuaPreviews(window, folder);
            CheckHighlight(window, folder, capture);
            CheckLimits(window, folder);
            Environment.SetEnvironmentVariable("FILELENS_PYTHON", python);
            foreach (string disguised in new[]{pdf, png}) {
                Call(window, "LoadFile", disguised);
                Wait(() => !Get<bool>(window, "loadingPage"), "Disguised document preview timed out");
                Check(!gutter.Visible && !preview.Visible && Get<PictureBox>(window, "picture").Image != null,
                    "PDF and image magic bytes take precedence over a source extension");
            }
            Check(File.ReadAllText(cs) == code, "Opening, searching and copying leave the source file intact");
            window.Close();
        }
    }
    static void CheckPhpLuaSyntax() {
        string php = "<main title=\"pre <?= strtoupper($name) ?> post\" data-id='3'>\n" +
            "<?PHP\n#[Tagged]\nFuNcTiOn demo($x) {\n" +
            "    $literal = '?> <?php literal';\n" +
            "    $message = \"closing ?> {$items[\"x\"]} still text\";\n" +
            "    /* ?> block comment */ # hash comment\n" +
            "    $raw = [<<<'TEXT'\n  ?> raw nowdoc\n  TEXT_MORE\n  TEXT, 99];\n" +
            "    $body = <<<NOTE\nheredoc ?> body\nNOTE;\n" +
            "    return 0xFF + .5e+2;\n}\n" +
            "// closing line comment ?> <b id=\"after\">HTML after PHP</b></main>\n";
        string lua = "#!/usr/bin/env lua\n" +
            "local data = [==[only ]=] so far\n-- still a long string\n]==]\n" +
            "--[=[block comment\n]] stays in the longer comment\n]=]\n" +
            "--[= invalid delimiter is a line comment\n" +
            "local s = 'space\\z \n  continued string'\n" +
            "local basic = [[simple long string]]\n" +
            "function restored()\n  return 0x1.fp+2, .5e-1, 5 .. \"last\"\nend\n";
        using (var view = new RichTextBox()) {
            view.Rtf = CodeSyntax.BuildRtf(php, CodeLanguage.PHP, 110, CancellationToken.None);
            CheckText(view.Text, php, "PHP and surrounding HTML preserve every source character");
            CheckColor(view, "main", KeywordColor);
            CheckColor(view, "title", AttributeColor);
            CheckColor(view, "pre ", StringColor);
            CheckColor(view, "<?=", KeywordColor);
            CheckColor(view, "strtoupper", Color.Black);
            CheckColor(view, "$name", AttributeColor);
            CheckColor(view, " post", StringColor);
            CheckColor(view, "data-id", AttributeColor);
            CheckColor(view, "<?PHP", KeywordColor);
            CheckColor(view, "#[Tagged]", Color.Black);
            CheckColor(view, "FuNcTiOn", KeywordColor);
            CheckColor(view, "$x", AttributeColor);
            CheckColor(view, "'?> <?php literal'", StringColor);
            CheckColor(view, "\"closing ?> {$items[\"x\"]} still text\"", StringColor);
            CheckColor(view, "/* ?> block comment */", CommentColor);
            CheckColor(view, "# hash comment", CommentColor);
            CheckColor(view, "?> raw nowdoc", StringColor);
            CheckColor(view, "TEXT_MORE", StringColor);
            CheckColor(view, "99", NumberColor);
            CheckColor(view, "heredoc ?> body", StringColor);
            CheckColor(view, "return", KeywordColor);
            CheckColor(view, "0xFF", NumberColor);
            CheckColor(view, ".5e+2", NumberColor);
            int htmlAfter = php.IndexOf("// closing", StringComparison.Ordinal);
            CheckColor(view, "// closing line comment ", CommentColor, htmlAfter);
            CheckColor(view, "?>", KeywordColor, htmlAfter);
            CheckColor(view, "id", AttributeColor, htmlAfter);
            CheckColor(view, "HTML after PHP", Color.Black);

            view.Rtf = CodeSyntax.BuildRtf(lua, CodeLanguage.Lua, 110, CancellationToken.None);
            CheckText(view.Text, lua, "Lua highlighting preserves every source character");
            CheckColor(view, "#!/usr/bin/env lua", CommentColor);
            CheckColor(view, "local", KeywordColor);
            CheckColor(view, "[==[only ]=] so far", StringColor);
            CheckColor(view, "-- still a long string", StringColor);
            CheckColor(view, "]==]", StringColor);
            CheckColor(view, "--[=[block comment", CommentColor);
            CheckColor(view, "]] stays in the longer comment", CommentColor);
            CheckColor(view, "--[= invalid delimiter is a line comment", CommentColor);
            CheckColor(view, "'space\\z \n  continued string'", StringColor);
            CheckColor(view, "[[simple long string]]", StringColor);
            CheckColor(view, "function", KeywordColor);
            CheckColor(view, "return", KeywordColor);
            CheckColor(view, "0x1.fp+2", NumberColor);
            CheckColor(view, ".5e-1", NumberColor);
            CheckColor(view, "..", Color.Black, lua.IndexOf("5 ..", StringComparison.Ordinal));
            CheckColor(view, "\"last\"", StringColor);
            CheckColor(view, "end", KeywordColor, lua.LastIndexOf("\nend", StringComparison.Ordinal));

            string fence = new string('\x60', 3);
            foreach (string alias in new[] { "php", "PHP", "lua" }) {
                bool isPhp = alias != "lua";
                string block = isPhp ? "$name = '<?php literal';\necho $name;" :
                    "local txt = [=[raw\n-- not a comment]=]\nreturn txt";
                string source = "> " + fence + alias + "\n> " + block.Replace("\n", "\n> ") +
                    "\n> " + fence + "\n\n# Markdown restored\n";
                view.Rtf = CodeSyntax.BuildRtf(source, CodeLanguage.Markdown, 110, CancellationToken.None);
                CheckText(view.Text, source, "Markdown " + alias + " fence preserves source");
                CheckColor(view, isPhp ? "'<?php literal'" : "-- not a comment", StringColor);
                CheckColor(view, isPhp ? "echo" : "return", KeywordColor);
                CheckColor(view, "# Markdown restored", KeywordColor);
            }
            string template = fence + "php\n<section><?= $entry ?></section>\n" + fence + "\n# Restored after template\n";
            view.Rtf = CodeSyntax.BuildRtf(template, CodeLanguage.Markdown, 110, CancellationToken.None);
            CheckText(view.Text, template, "PHP template fences preserve source");
            CheckColor(view, "section", KeywordColor);
            CheckColor(view, "$entry", AttributeColor);
            CheckColor(view, "# Restored after template", KeywordColor);

            string incomplete = fence + "lua\n--[==[unfinished\n" + fence + "\n# Still Markdown\n";
            view.Rtf = CodeSyntax.BuildRtf(incomplete, CodeLanguage.Markdown, 110, CancellationToken.None);
            CheckText(view.Text, incomplete, "Unfinished Lua comments stay within their Markdown fence");
            CheckColor(view, "--[==[unfinished", CommentColor);
            CheckColor(view, "# Still Markdown", KeywordColor);
        }
    }
    static void CheckPhpLuaPreviews(TestWindow window, string folder) {
        var preview = Get<RichTextBox>(window, "preview");
        var metadata = Get<Label>(window, "documentMeta");
        var gutter = Get<CodeLineNumbers>(window, "codeLineNumbers");
        var query = Get<TextBox>(window, "findInput");
        foreach (string extension in new[] { ".PHP", ".lua" }) {
            bool php = extension == ".PHP";
            string lines = php ? "<?php\n\n" + new StringBuilder().Insert(0, "// 注释\n", 73).ToString()
                : "-- Source\n\n" + new StringBuilder().Insert(0, "-- 注释\n", 73).ToString();
            string prefix = lines + (php ? "$sample = <<<'TEXT'\n" : "local sample = [=[\n");
            string body = "  配置🙂 -- literal\n" + (php ? "TEXT;\n" : "]=]\n");
            string tail = php ? "echo $sample;\n" : "return sample\n";
            string source = prefix + body + tail;
            string path = Path.Combine(folder, "示例" + extension);
            File.WriteAllText(path, source.Replace("\n", "\r\n"), new UTF8Encoding(true));
            Call(window, "LoadFile", path);
            Check(metadata.Text.StartsWith((php ? "PHP" : "Lua") + " · UTF-8 BOM", StringComparison.Ordinal) &&
                preview.ReadOnly && !preview.WordWrap && gutter.Visible && gutter.LineCount == 79, "PHP and Lua use shared preview " + extension);
            Check(Get<CancellationTokenSource>(window, "codeHighlightRequest") != null, "Code is ready before coloring " + extension);
            Jump(window, "77");
            int top = SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32();
            Check(preview.SelectionStart == prefix.Length && (string)Call(window, "ContentToCopy") == source,
                "Jump into multiline source and whole copy before coloring " + extension);
            Wait(() => Get<CancellationTokenSource>(window, "codeHighlightRequest") == null, "PHP and Lua coloring timed out " + extension);
            Check(preview.SelectionStart == prefix.Length &&
                SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32() == top,
                "PHP and Lua coloring preserves the jump and viewport " + extension);
            CheckColor(preview, "配置🙂 -- literal", StringColor);
            CheckColor(preview, php ? "echo" : "return", KeywordColor, source.Length - tail.Length);
            Jump(window, "1");
            Check(preview.SelectionStart == 0, "First line after coloring " + extension);
            Jump(window, "2");
            Check(preview.Text[preview.SelectionStart] == '\n', "Blank line after coloring " + extension);
            Jump(window, "79");
            Check(preview.SelectionStart == prefix.Length + body.Length && (string)Call(window, "ContentToCopy") == source,
                "Last line and whole copy after coloring " + extension);
            window.Key(Keys.Control | Keys.F);
            query.Text = "配置";
            Check(window.Key(Keys.F3) && preview.SelectedText == "配置" && (string)Call(window, "ContentToCopy") == "配置",
                "Find and copy in colored PHP and Lua source " + extension);
            window.Key(Keys.Escape);
        }
    }
    static void CheckGoRustSyntax() {
        const string goQuote = "\u0060";
        string go = "package sample\nvar text = " + goQuote + "first \" quotation\n// raw line\n/* raw block */\n\\" +
            goQuote + "; var restored = \"escaped \\\"quote\\\"\"\n" +
            "const hex = 0x1.fp-2; const imaginary = .5e+2i; const octal = 0o7_51\n" +
            "var runes = [...]rune{'中', '\\u4e2d', '\\''}\n" +
            "/* first /* nested-looking */ func after() { return } // line comment\n";
        string rust = "/// Preview example\nfn sample<'a>(value: &'a str, existing: &'static str, tail: &'_ str) {\n" +
            "    'outer: loop { break 'outer; }\n" +
            "    let chars = ('x', '\\'', '\\u{1F980}', '🦀', b'z', b'\\x41');\n" +
            "    let raw = r##\"start \"# still raw\n// raw line /* raw block */\nend\"##;\n" +
            "    let bytes = br#\"byte contents /* literal */\"#; let text = r\"no hashes\";\n" +
            "    let cstr = cr#\"c string\"#; let multiline = \"string line\n// string content\";\n" +
            "    /* outer /* inner */ still outer */ let r#type = (0xff_ff, 0b10_01usize, 42u32, 1.25e-1f64);\n" +
            "    let range = 1..=3; let method = 5.max(6);\n}\n";
        using (var view = new RichTextBox()) {
            view.Rtf = CodeSyntax.BuildRtf(go, CodeLanguage.Go, 110, CancellationToken.None);
            CheckText(view.Text, go, "Go highlighting preserves the source");
            CheckColor(view, "package", KeywordColor);
            CheckColor(view, goQuote + "first \" quotation", StringColor);
            CheckColor(view, "// raw line", StringColor);
            CheckColor(view, "/* raw block */", StringColor);
            CheckColor(view, "\\" + goQuote, StringColor);
            CheckColor(view, "var", KeywordColor, go.IndexOf("var restored", StringComparison.Ordinal));
            CheckColor(view, "\"escaped \\\"quote\\\"\"", StringColor);
            CheckColor(view, "0x1.fp-2", NumberColor);
            CheckColor(view, ".5e+2i", NumberColor);
            CheckColor(view, "0o7_51", NumberColor);
            CheckColor(view, "'中'", StringColor);
            CheckColor(view, "'\\u4e2d'", StringColor);
            CheckColor(view, "'\\''", StringColor);
            CheckColor(view, "/* first /* nested-looking */", CommentColor);
            CheckColor(view, "func", KeywordColor);
            CheckColor(view, "// line comment", CommentColor);

            view.Rtf = CodeSyntax.BuildRtf(rust, CodeLanguage.Rust, 110, CancellationToken.None);
            CheckText(view.Text, rust, "Rust highlighting preserves the source");
            CheckColor(view, "/// Preview example", CommentColor);
            CheckColor(view, "fn", KeywordColor);
            CheckColor(view, "'a", Color.Black);
            CheckColor(view, "&'a str", Color.Black);
            CheckColor(view, "'static", Color.Black);
            CheckColor(view, "'_", Color.Black);
            CheckColor(view, "'outer:", Color.Black);
            CheckColor(view, "break", KeywordColor);
            CheckColor(view, "'outer", Color.Black, rust.IndexOf("break", StringComparison.Ordinal));
            CheckColor(view, "'x'", StringColor);
            CheckColor(view, "'\\''", StringColor);
            CheckColor(view, "'\\u{1F980}'", StringColor);
            CheckColor(view, "'🦀'", StringColor);
            CheckColor(view, "b'z'", StringColor);
            CheckColor(view, "b'\\x41'", StringColor);
            CheckColor(view, "r##\"start \"# still raw", StringColor);
            CheckColor(view, "// raw line /* raw block */", StringColor);
            CheckColor(view, "end\"##", StringColor);
            CheckColor(view, "let", KeywordColor, rust.IndexOf("let bytes", StringComparison.Ordinal));
            CheckColor(view, "br#\"byte contents /* literal */\"#", StringColor);
            CheckColor(view, "r\"no hashes\"", StringColor);
            CheckColor(view, "cr#\"c string\"#", StringColor);
            CheckColor(view, "// string content", StringColor);
            CheckColor(view, "/* outer /* inner */ still outer */", CommentColor);
            CheckColor(view, "r#type", Color.Black);
            CheckColor(view, "0xff_ff", NumberColor);
            CheckColor(view, "0b10_01usize", NumberColor);
            CheckColor(view, "42u32", NumberColor);
            CheckColor(view, "1.25e-1f64", NumberColor);
            CheckColor(view, "..=", Color.Black);
            CheckColor(view, "3", NumberColor, rust.IndexOf("..=", StringComparison.Ordinal));
            CheckColor(view, ".max", Color.Black);

            string fence = new string('\x60', 3);
            foreach (string alias in new[] { "go", "golang", "rust", "rs", "Rust" }) {
                bool isGo = alias == "go" || alias == "golang";
                string block = isGo ? "var s = " + goQuote + "raw\n// literal inside" + goQuote + "\nfunc resumed() {}"
                    : "let s = r#\"raw\n// literal inside\"#;\nfn resumed() {}";
                string source = "> " + fence + alias + "\n> " + block.Replace("\n", "\n> ") +
                    "\n> " + fence + "\n\n# Markdown restored\n";
                view.Rtf = CodeSyntax.BuildRtf(source, CodeLanguage.Markdown, 110, CancellationToken.None);
                CheckText(view.Text, source, "Markdown " + alias + " fence preserves source");
                CheckColor(view, ">", AttributeColor, source.IndexOf("> // literal", StringComparison.Ordinal));
                CheckColor(view, "// literal inside", StringColor);
                CheckColor(view, isGo ? "func" : "fn", KeywordColor);
                CheckColor(view, "# Markdown restored", KeywordColor);
            }
            string incomplete = fence + "rust\nlet raw = r##\"open\n// still raw\n" + fence + "\n# Still Markdown\n";
            view.Rtf = CodeSyntax.BuildRtf(incomplete, CodeLanguage.Markdown, 110, CancellationToken.None);
            CheckText(view.Text, incomplete, "Unfinished Rust raw string stays within its Markdown fence");
            CheckColor(view, "// still raw", StringColor);
            CheckColor(view, "# Still Markdown", KeywordColor);
        }
    }
    static void CheckGoRustPreviews(TestWindow window, string folder) {
        var preview = Get<RichTextBox>(window, "preview");
        var metadata = Get<Label>(window, "documentMeta");
        var gutter = Get<CodeLineNumbers>(window, "codeLineNumbers");
        var query = Get<TextBox>(window, "findInput");
        string lines = "// Source\n\n" + new StringBuilder().Insert(0, "// 注释\n", 73).ToString();
        foreach (string extension in new[] { ".GO", ".rs" }) {
            bool go = extension == ".GO";
            string prefix = lines + (go ? "var sample = \u0060\n" : "let sample = r#\"\n");
            string body = "  配置🙂 // literal\n" + (go ? "\u0060\n" : "\"#;\n");
            string tail = go ? "var last = 4\n" : "let last = 4;\n";
            string source = prefix + body + tail;
            string path = Path.Combine(folder, "示例" + extension);
            File.WriteAllText(path, source.Replace("\n", "\r\n"), new UTF8Encoding(true));
            Call(window, "LoadFile", path);
            Check(metadata.Text.StartsWith((go ? "Go" : "Rust") + " · UTF-8 BOM", StringComparison.Ordinal) &&
                preview.ReadOnly && !preview.WordWrap && gutter.Visible && gutter.LineCount == 79, "Go and Rust use shared preview " + extension);
            Check(Get<CancellationTokenSource>(window, "codeHighlightRequest") != null, "Code is ready before coloring " + extension);
            Jump(window, "77");
            int top = SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32();
            Check(preview.SelectionStart == prefix.Length && (string)Call(window, "ContentToCopy") == source,
                "Jump into raw string and whole copy before coloring " + extension);
            Wait(() => Get<CancellationTokenSource>(window, "codeHighlightRequest") == null, "Go and Rust coloring timed out " + extension);
            Check(preview.SelectionStart == prefix.Length &&
                SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32() == top,
                "Go and Rust coloring preserves the jump and viewport " + extension);
            CheckColor(preview, "配置🙂 // literal", StringColor);
            CheckColor(preview, go ? "var" : "let", KeywordColor, source.Length - tail.Length);
            Jump(window, "1");
            Check(preview.SelectionStart == 0, "First line after coloring " + extension);
            Jump(window, "2");
            Check(preview.Text[preview.SelectionStart] == '\n', "Blank line after coloring " + extension);
            Jump(window, "79");
            Check(preview.SelectionStart == prefix.Length + body.Length && (string)Call(window, "ContentToCopy") == source,
                "Last line and whole copy after coloring " + extension);
            window.Key(Keys.Control | Keys.F);
            query.Text = "配置";
            Check(window.Key(Keys.F3) && preview.SelectedText == "配置" && (string)Call(window, "ContentToCopy") == "配置",
                "Find and copy in colored Go and Rust source " + extension);
            window.Key(Keys.Escape);
        }
    }
    static void CheckJvmSyntax() {
        string triple = new string('"', 3);
        string java = "@pkg.Tag(text=\"@literal //\", value=14)\npublic @interface Example {}\n" +
            "@Override // @InComment\npublic class Demo {\n" +
            "  int price$code = 0b10_01; long elapsed = 1_000L;\n" +
            "  double amount = 0x1.fp2D; char quote = '\\'';\n" +
            "  String escaped = \"say \\\"@inside\\\"\";\n" +
            "  String text = " + triple + "   \n    @RawMarker 123 /* raw */\n    \\" + triple +
            " still a text block\n    " + triple + ";\n" +
            "  /* opening /* first close */ @Restored int field = 2;\n}\n";
        string kotlin = "#!/usr/bin/env kotlin\n@file:JvmName(\"Example\")\n" +
            "@get:pkg.Inject(42uL)\n@set:[pkg.One pkg.Two(77)] var value = 0xAB_CDu\n" +
            "loop@ for (n in 1..10) { if (n == 2) break@loop }\n" +
            "items.forEach { return@forEach }; val halfOpen = 1..<11\n" +
            "val quoted = \"literal \\$escaped @JustText $who \u0024{if (ok) { \"prefix $inner \u0024{2 + 3}\" } else \"other\"} tail\"\n" +
            "val raw = " + triple + "\n// inside @RawAnnotation \\$stillExpanded\n" +
            "\u0024{listOf(\"entry\").joinToString()} raw content\n" + triple + "\n" +
            "val dollars = $$" + triple + "$literal / $$expanded" + triple + "\n" +
            "/* outer /* nested */ still comment */ val resumed = 1_000.5e-2f\n" +
            "val literal = '\\n'; val escapedName = \u0060when\u0060\n";
        using (var view = new RichTextBox()) {
            view.Rtf = CodeSyntax.BuildRtf(java, CodeLanguage.Java, 110, CancellationToken.None);
            CheckText(view.Text, java, "Java highlighting preserves every source character");
            CheckColor(view, "@pkg.Tag", AttributeColor);
            CheckColor(view, "\"@literal //\"", StringColor);
            CheckColor(view, "14", NumberColor);
            CheckColor(view, "@interface", KeywordColor);
            CheckColor(view, "@Override", AttributeColor);
            CheckColor(view, "@InComment", CommentColor);
            CheckColor(view, "class", KeywordColor);
            CheckColor(view, "price$code", Color.Black);
            CheckColor(view, "0b10_01", NumberColor);
            CheckColor(view, "1_000L", NumberColor);
            CheckColor(view, "0x1.fp2D", NumberColor);
            CheckColor(view, "'\\''", StringColor);
            CheckColor(view, "\\\"@inside\\\"", StringColor);
            CheckColor(view, "@RawMarker 123 /* raw */", StringColor);
            CheckColor(view, "still a text block", StringColor);
            CheckColor(view, "/* opening /* first close */", CommentColor);
            CheckColor(view, "@Restored", AttributeColor);
            CheckColor(view, "int", KeywordColor, java.IndexOf("@Restored", StringComparison.Ordinal));

            view.Rtf = CodeSyntax.BuildRtf(kotlin, CodeLanguage.Kotlin, 110, CancellationToken.None);
            CheckText(view.Text, kotlin, "Kotlin highlighting preserves every source character");
            CheckColor(view, "#!/usr/bin/env kotlin", CommentColor);
            CheckColor(view, "@file:JvmName", AttributeColor);
            CheckColor(view, "@get:pkg.Inject", AttributeColor);
            CheckColor(view, "42uL", NumberColor);
            CheckColor(view, "@set:[pkg.One", AttributeColor);
            CheckColor(view, "pkg.Two", AttributeColor);
            CheckColor(view, "77", NumberColor);
            CheckColor(view, "0xAB_CDu", NumberColor);
            CheckColor(view, "loop@", Color.Black);
            CheckColor(view, "@loop", Color.Black);
            CheckColor(view, "@forEach", Color.Black);
            int range = kotlin.IndexOf("1..10", StringComparison.Ordinal);
            CheckColor(view, "1", NumberColor, range);
            CheckColor(view, "..", Color.Black, range);
            CheckColor(view, "10", NumberColor, range);
            int halfOpen = kotlin.IndexOf("1..<11", StringComparison.Ordinal);
            CheckColor(view, "..<", Color.Black, halfOpen);
            CheckColor(view, "11", NumberColor, halfOpen);
            CheckColor(view, "\\$escaped @JustText", StringColor);
            CheckColor(view, "$who", AttributeColor);
            CheckColor(view, "if", KeywordColor, kotlin.IndexOf("if (ok)", StringComparison.Ordinal));
            CheckColor(view, "$inner", AttributeColor);
            CheckColor(view, "2", NumberColor, kotlin.IndexOf("2 + 3", StringComparison.Ordinal));
            CheckColor(view, " tail\"", StringColor);
            CheckColor(view, "// inside @RawAnnotation \\", StringColor);
            CheckColor(view, "$stillExpanded", AttributeColor);
            CheckColor(view, "\"entry\"", StringColor);
            CheckColor(view, " raw content", StringColor);
            CheckColor(view, "$literal / ", StringColor);
            CheckColor(view, "$$expanded", AttributeColor);
            CheckColor(view, "still comment */", CommentColor);
            CheckColor(view, "val", KeywordColor, kotlin.IndexOf("val resumed", StringComparison.Ordinal));
            CheckColor(view, "1_000.5e-2f", NumberColor);
            CheckColor(view, "'\\n'", StringColor);
            CheckColor(view, "\u0060when\u0060", Color.Black);

            string fence = new string('\x60', 3);
            foreach (string alias in new[] { "java", "Java", "kotlin", "kt", "kts" }) {
                bool isJava = alias.Equals("java", StringComparison.OrdinalIgnoreCase);
                string block = (isJava ? "String contents = " : "val contents = ") + triple +
                    "\n@InBlock\n" + (isJava ? "" : "$interpolated\n") + triple +
                    (isJava ? ";\n@Override int size() { return 6; }" : "\n@get:Ready val size = 6");
                string source = "> " + fence + alias + "\n> " + block.Replace("\n", "\n> ") +
                    "\n> " + fence + "\n\n# Markdown restored\n";
                view.Rtf = CodeSyntax.BuildRtf(source, CodeLanguage.Markdown, 110, CancellationToken.None);
                CheckText(view.Text, source, "Markdown " + alias + " fence preserves source");
                CheckColor(view, ">", AttributeColor, source.IndexOf("> @InBlock", StringComparison.Ordinal));
                CheckColor(view, "@InBlock", StringColor);
                CheckColor(view, isJava ? "@Override" : "@get:Ready", AttributeColor);
                if (!isJava) CheckColor(view, "$interpolated", AttributeColor);
                CheckColor(view, "6", NumberColor);
                CheckColor(view, "# Markdown restored", KeywordColor);
            }
            string incomplete = fence + "kts\nval raw = " + triple + "\n@StoredLiterally\n" + fence + "\n# Still Markdown\n";
            view.Rtf = CodeSyntax.BuildRtf(incomplete, CodeLanguage.Markdown, 110, CancellationToken.None);
            CheckText(view.Text, incomplete, "Unfinished Kotlin raw string stays within its Markdown fence");
            CheckColor(view, "@StoredLiterally", StringColor);
            CheckColor(view, "# Still Markdown", KeywordColor);
        }
    }
    static void CheckJvmPreviews(TestWindow window, string folder) {
        var preview = Get<RichTextBox>(window, "preview");
        var metadata = Get<Label>(window, "documentMeta");
        var gutter = Get<CodeLineNumbers>(window, "codeLineNumbers");
        var query = Get<TextBox>(window, "findInput");
        string triple = new string('"', 3);
        string lines = "// Source\n\n" + new StringBuilder().Insert(0, "// 注释\n", 73).ToString();
        foreach (string extension in new[] { ".java", ".KT", ".kts" }) {
            bool java = extension == ".java";
            string prefix = lines + (java ? "String message = " : "val message = ") + triple + "\n";
            string body = "  配置🙂 @ignored $name\n" + triple + ";\n";
            string tail = java ? "int last = 4;\n" : "val last = 4\n";
            string source = prefix + body + tail;
            string path = Path.Combine(folder, "示例" + extension);
            File.WriteAllText(path, source.Replace("\n", "\r\n"), new UTF8Encoding(true));
            Call(window, "LoadFile", path);
            Check(metadata.Text.StartsWith((java ? "Java" : "Kotlin") + " · UTF-8 BOM", StringComparison.Ordinal) &&
                preview.ReadOnly && !preview.WordWrap && gutter.Visible && gutter.LineCount == 79, "JVM source uses the shared preview " + extension);
            Check(Get<CancellationTokenSource>(window, "codeHighlightRequest") != null, "JVM text is ready before coloring " + extension);
            Jump(window, "77");
            int top = SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32();
            Check(preview.SelectionStart == prefix.Length && (string)Call(window, "ContentToCopy") == source,
                "Jump into a multiline string and whole copy before coloring " + extension);
            Wait(() => Get<CancellationTokenSource>(window, "codeHighlightRequest") == null, "JVM coloring timed out " + extension);
            Check(preview.SelectionStart == prefix.Length &&
                SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32() == top,
                "JVM coloring preserves the jump and viewport " + extension);
            CheckColor(preview, "@ignored", StringColor);
            CheckColor(preview, "$name", java ? StringColor : AttributeColor);
            CheckColor(preview, java ? "int" : "val", KeywordColor, source.Length - tail.Length);
            Jump(window, "1");
            Check(preview.SelectionStart == 0, "First line after coloring " + extension);
            Jump(window, "2");
            Check(preview.Text[preview.SelectionStart] == '\n', "Blank line after coloring " + extension);
            Jump(window, "79");
            Check(preview.SelectionStart == prefix.Length + body.Length && (string)Call(window, "ContentToCopy") == source,
                "Last line and whole copy after coloring " + extension);
            window.Key(Keys.Control | Keys.F);
            query.Text = "配置";
            Check(window.Key(Keys.F3) && preview.SelectedText == "配置" && (string)Call(window, "ContentToCopy") == "配置",
                "Find and copy in colored JVM source " + extension);
            window.Key(Keys.Escape);
        }
    }
    static void CheckCSyntax() {
        const string splice = "\\\n";
        string c = "/* header note\n #include <hidden.h> */ # include <sys/types.h>\n" +
            "#inc" + splice + "lude \"local/path.h\"\n" +
            "#define TEXT(x) " + splice + "    #x \"# inside string\" /* # inside block */ " + splice + "    L'#'\n" +
            "#def" + splice + "ine MESSAGE u8\"first " + splice + "second\"\n" +
            "// continued comment " + splice + "#define COMMENTED 88\n" +
            "int class = _Generic(0, int: 1, default: 2);\n" +
            "int f(void) { ret" + splice + "urn class; }\n";
        string cpp = "template<class T> constexpr auto raw = u8R\"tag(begin \"literal\" /* raw text */\n" +
            "#define INSIDE_RAW 91\n)other\" // still raw\n)" + splice + "tag\" physically split terminator\n" +
            ")tag\"_sample; // raw has closed\n" +
            "namespace restored {\n" +
            "auto whole = 1'000ULL, hex = 0xA'F, binary = 0b10'01, octal = 0755;\n" +
            "auto scientific = 0x1.fp+3, fraction = .625f, exponent = 1e-3;\n" +
            "auto ch = 'a', escaped = '\\'', prefixed = U'\\n';\n" +
            "int n2 = 7; int _Generic = 8; }\n";
        using (var view = new RichTextBox()) {
            view.Rtf = CodeSyntax.BuildRtf(c, CodeLanguage.C, 110, CancellationToken.None);
            CheckText(view.Text, c, "C highlighting preserves all physical lines");
            CheckColor(view, "#include <hidden.h>", CommentColor);
            CheckColor(view, "include", KeywordColor, c.IndexOf("# include", StringComparison.Ordinal));
            CheckColor(view, "<sys/types.h>", StringColor);
            CheckColor(view, "#inc" + splice + "lude", KeywordColor);
            CheckColor(view, "\"local/path.h\"", StringColor);
            CheckColor(view, "#define", KeywordColor);
            CheckColor(view, "#x", Color.Black);
            CheckColor(view, "\"# inside string\"", StringColor);
            CheckColor(view, "/* # inside block */", CommentColor);
            CheckColor(view, "L'#'", StringColor);
            CheckColor(view, "#def" + splice + "ine", KeywordColor);
            CheckColor(view, "u8\"first " + splice + "second\"", StringColor);
            CheckColor(view, "#define COMMENTED 88", CommentColor);
            CheckColor(view, "int", KeywordColor, c.IndexOf("int class", StringComparison.Ordinal));
            CheckColor(view, "class", Color.Black);
            CheckColor(view, "_Generic", KeywordColor);
            CheckColor(view, "ret" + splice + "urn", KeywordColor);

            view.Rtf = CodeSyntax.BuildRtf(cpp, CodeLanguage.Cpp, 110, CancellationToken.None);
            CheckText(view.Text, cpp, "C++ highlighting preserves source and raw string lines");
            CheckColor(view, "template", KeywordColor);
            CheckColor(view, "class", KeywordColor);
            CheckColor(view, "constexpr", KeywordColor);
            CheckColor(view, "u8R\"tag(begin \"literal\" /* raw text */", StringColor);
            CheckColor(view, "#define INSIDE_RAW 91", StringColor);
            CheckColor(view, ")other\" // still raw", StringColor);
            CheckColor(view, "tag\" physically split terminator", StringColor);
            CheckColor(view, ")tag\"_sample", StringColor);
            CheckColor(view, "// raw has closed", CommentColor);
            CheckColor(view, "namespace", KeywordColor);
            CheckColor(view, "1'000ULL", NumberColor);
            CheckColor(view, "0xA'F", NumberColor);
            CheckColor(view, "0b10'01", NumberColor);
            CheckColor(view, "0755", NumberColor);
            CheckColor(view, "0x1.fp+3", NumberColor);
            CheckColor(view, ".625f", NumberColor);
            CheckColor(view, "1e-3", NumberColor);
            CheckColor(view, "'a'", StringColor);
            CheckColor(view, "'\\''", StringColor);
            CheckColor(view, "U'\\n'", StringColor);
            CheckColor(view, "n2", Color.Black);
            CheckColor(view, "_Generic", Color.Black);

            const string header = "#pragma once\n_Generic(v, int: 1);\nclass Box { const char* s = R\"(text)\"; };\n";
            view.Rtf = CodeSyntax.BuildRtf(header, CodeLanguage.CHeader, 110, CancellationToken.None);
            CheckText(view.Text, header, "Shared header highlighting preserves source");
            CheckColor(view, "#pragma", KeywordColor);
            CheckColor(view, "_Generic", KeywordColor);
            CheckColor(view, "class", KeywordColor);
            CheckColor(view, "R\"(text)\"", StringColor);

            string fence = new string('\x60', 3);
            foreach (string alias in new[] { "c", "cpp", "c++", "cc", "cxx", "C++" }) {
                string block = alias == "c" ? "_Generic(n, int: 200);\nint n = 'x';" :
                    "auto inside = R\"x(# document\n// raw line)x\";\nclass AfterRaw {};";
                string source = "> " + fence + alias + "\n> " + block.Replace("\n", "\n> ") +
                    "\n> " + fence + "\n\n# Markdown restored\n";
                view.Rtf = CodeSyntax.BuildRtf(source, CodeLanguage.Markdown, 110, CancellationToken.None);
                CheckText(view.Text, source, "Markdown " + alias + " fence preserves source");
                if (alias == "c") {
                    CheckColor(view, "_Generic", KeywordColor);
                    CheckColor(view, "200", NumberColor);
                } else {
                    CheckColor(view, ">", AttributeColor, source.IndexOf("> // raw line", StringComparison.Ordinal));
                    CheckColor(view, "// raw line", StringColor);
                    CheckColor(view, "class", KeywordColor);
                }
                CheckColor(view, "# Markdown restored", KeywordColor);
            }
            string incomplete = fence + "c++\nauto s = R\"open(# raw to fence\n" + fence + "\n# Still Markdown\n";
            view.Rtf = CodeSyntax.BuildRtf(incomplete, CodeLanguage.Markdown, 110, CancellationToken.None);
            CheckText(view.Text, incomplete, "An unclosed raw string preserves the Markdown source");
            CheckColor(view, "# raw to fence", StringColor);
            CheckColor(view, "# Still Markdown", KeywordColor);
        }
    }
    static void CheckCPreviews(TestWindow window, string folder) {
        var preview = Get<RichTextBox>(window, "preview");
        var metadata = Get<Label>(window, "documentMeta");
        var gutter = Get<CodeLineNumbers>(window, "codeLineNumbers");
        var query = Get<TextBox>(window, "findInput");
        string prefix = "#include <stddef.h>\n\n" + new StringBuilder().Insert(0, "// 注释\n", 72).ToString() +
            "#define MESSAGE \\\n";
        string macroBody = "  \"配置🙂 # 预处理\"\n";
        foreach (string extension in new[] { ".c", ".CC", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".HXX" }) {
            string language = extension == ".c" ? "C" : (extension == ".h" ? "C/C++" : "C++");
            string source = prefix + macroBody + "const char* message = MESSAGE;\n";
            string path = Path.Combine(folder, "源码" + extension);
            File.WriteAllText(path, source.Replace("\n", "\r\n"), new UTF8Encoding(true));
            Call(window, "LoadFile", path);
            Check(metadata.Text.StartsWith(language + " · UTF-8 BOM", StringComparison.Ordinal) && preview.ReadOnly &&
                !preview.WordWrap && gutter.Visible && gutter.LineCount == 77, "C family uses shared preview " + extension);
            Check(Get<CancellationTokenSource>(window, "codeHighlightRequest") != null, "Source is ready before coloring " + extension);
            Jump(window, "76");
            int top = SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32();
            Check(preview.SelectionStart == prefix.Length && (string)Call(window, "ContentToCopy") == source,
                "Jump to macro continuation and whole copy before coloring " + extension);
            Wait(() => Get<CancellationTokenSource>(window, "codeHighlightRequest") == null, "C family coloring timed out " + extension);
            Check(preview.SelectionStart == prefix.Length &&
                SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32() == top,
                "Coloring preserves the physical macro line and viewport " + extension);
            CheckColor(preview, "#include", KeywordColor);
            CheckColor(preview, "<stddef.h>", StringColor);
            CheckColor(preview, "#define", KeywordColor);
            CheckColor(preview, "\"配置🙂 # 预处理\"", StringColor);
            CheckColor(preview, "const", KeywordColor);
            Jump(window, "1");
            Check(preview.SelectionStart == 0, "First physical line after coloring " + extension);
            Jump(window, "2");
            Check(preview.Text[preview.SelectionStart] == '\n', "Blank physical line after coloring " + extension);
            Jump(window, "77");
            Check(preview.SelectionStart == prefix.Length + macroBody.Length && (string)Call(window, "ContentToCopy") == source,
                "Last physical line and whole copy after coloring " + extension);
            window.Key(Keys.Control | Keys.F);
            query.Text = "配置";
            Check(window.Key(Keys.F3) && preview.SelectedText == "配置" && (string)Call(window, "ContentToCopy") == "配置",
                "Find and copy in colored C family source " + extension);
            window.Key(Keys.Escape);
        }
    }
    static void CheckShellSyntax() {
        string bash = "#!/usr/bin/env bash\n" +
            "if test -n \"$HOME\"; then\n" +
            "  value='literal $ignored # text'\n" +
            "  printf '%s' \"\u0024{name#prefix} $1 $? $# \\$escaped \\\"quote\\\" # double text\"\n" +
            "  printf '%s' $'a\\'b $ansi'\n" +
            "  echo foo#bar \\#literal # outer comment\n" +
            "  result=\"prefix $(printf '%s' \"\u0024{inside}\") suffix\"\n" +
            "  ((mask = value << 1))\n" +
            "  cat <<'RAW'\n$raw # literal document\nRAW\n" +
            "  cat <<-TEXT <<'SECOND'\n\t$expanded # expanding document\n\tTEXT\n$second # queued document\nSECOND\n" +
            "fi\nIF ordinary\n";
        string ps = "# script comment\nPaRaM($name)\n" +
            "$single = 'don''t expand $ignored # literal'\n" +
            "$double = \"\u0024{script:long name} $env:PATH $? \u0060$escaped \u0060\"quote\u0060\" \"\"pair\"\" # double text\"\n" +
            "Write-Host @args foo#bar \u0060#literal # trailing comment\n" +
            "<# block # marker\n   <# nested-looking #> FoReAcH ($_ in $items) { $script:item }\n" +
            "$result = \"prefix $(if ($ok) { \"inner $inside\" }) suffix\"\n" +
            "$literal = @'\n$hereLiteral # here-string\n  '@ still body\n'@\n" +
            "$expand = @\"\n$env:USERPROFILE # expanded \"here-string\"\n\u0060$escapedHere\n\"@\n" +
            "ReTuRn $expand\n";
        using (var view = new RichTextBox()) {
            view.Rtf = CodeSyntax.BuildRtf(bash, CodeLanguage.Bash, 110, CancellationToken.None);
            CheckText(view.Text, bash, "Bash highlighting preserves source");
            CheckColor(view, "#!/usr/bin/env bash", CommentColor);
            CheckColor(view, "if", KeywordColor, bash.IndexOf("\nif ", StringComparison.Ordinal));
            CheckColor(view, "then", KeywordColor);
            CheckColor(view, "$HOME", AttributeColor);
            CheckColor(view, "'literal $ignored # text'", StringColor);
            CheckColor(view, "\u0024{name#prefix}", AttributeColor);
            CheckColor(view, "$1", AttributeColor);
            CheckColor(view, "$?", AttributeColor);
            CheckColor(view, "$#", AttributeColor);
            CheckColor(view, "\\$escaped \\\"quote\\\" # double text", StringColor);
            CheckColor(view, "$'a\\'b $ansi'", StringColor);
            CheckColor(view, "foo#bar \\#literal", Color.Black);
            CheckColor(view, "# outer comment", CommentColor);
            CheckColor(view, "\u0024{inside}", AttributeColor);
            CheckColor(view, " suffix\"", StringColor);
            CheckColor(view, "value << 1", Color.Black);
            CheckColor(view, "$raw # literal document", StringColor);
            CheckColor(view, "$expanded", AttributeColor);
            CheckColor(view, "# expanding document", StringColor);
            CheckColor(view, "$second # queued document", StringColor);
            CheckColor(view, "fi", KeywordColor, bash.IndexOf("\nfi", StringComparison.Ordinal));
            CheckColor(view, "IF ordinary", Color.Black);

            view.Rtf = CodeSyntax.BuildRtf(ps, CodeLanguage.PowerShell, 110, CancellationToken.None);
            CheckText(view.Text, ps, "PowerShell highlighting preserves source");
            CheckColor(view, "# script comment", CommentColor);
            CheckColor(view, "PaRaM", KeywordColor);
            CheckColor(view, "$name", AttributeColor);
            CheckColor(view, "'don''t expand $ignored # literal'", StringColor);
            CheckColor(view, "\u0024{script:long name}", AttributeColor);
            CheckColor(view, "$env:PATH", AttributeColor);
            CheckColor(view, "$?", AttributeColor);
            CheckColor(view, "\u0060$escaped \u0060\"quote\u0060\" \"\"pair\"\" # double text", StringColor);
            CheckColor(view, "@args", AttributeColor);
            CheckColor(view, "foo#bar \u0060#literal", Color.Black);
            CheckColor(view, "# trailing comment", CommentColor);
            CheckColor(view, "<# nested-looking #>", CommentColor);
            CheckColor(view, "FoReAcH", KeywordColor);
            CheckColor(view, "$_", AttributeColor);
            CheckColor(view, "$script:item", AttributeColor);
            CheckColor(view, "$inside", AttributeColor);
            CheckColor(view, " suffix\"", StringColor);
            CheckColor(view, "$hereLiteral # here-string", StringColor);
            CheckColor(view, "'@ still body", StringColor);
            CheckColor(view, "$env:USERPROFILE", AttributeColor);
            CheckColor(view, "# expanded \"here-string\"", StringColor);
            CheckColor(view, "\u0060$escapedHere", StringColor);
            CheckColor(view, "ReTuRn", KeywordColor);

            string fence = new string('\x60', 3);
            foreach (string alias in new[] { "bash", "sh", "shell", "powershell", "pwsh", "ps1" }) {
                bool powerShell = alias == "powershell" || alias == "pwsh" || alias == "ps1";
                string block = powerShell ? "$message = @\"\n$inside # here-string\n\"@\nreturn $message"
                    : "cat <<DOC\n$inside # here-document\nDOC\nif true; then :; fi";
                string source = "> " + fence + alias + "\n> " + block.Replace("\n", "\n> ") +
                    "\n> " + fence + "\n\n# Restored Markdown\n";
                view.Rtf = CodeSyntax.BuildRtf(source, CodeLanguage.Markdown, 110, CancellationToken.None);
                CheckText(view.Text, source, "Markdown " + alias + " fence preserves source");
                CheckColor(view, ">", AttributeColor, source.IndexOf("> $inside", StringComparison.Ordinal));
                CheckColor(view, "$inside", AttributeColor);
                CheckColor(view, powerShell ? "# here-string" : "# here-document", StringColor);
                CheckColor(view, powerShell ? "return" : "then", KeywordColor);
                CheckColor(view, "# Restored Markdown", KeywordColor);
            }
            string incomplete = fence + "bash\ncat <<'NEVER'\n$literal_until_fence\n" + fence + "\n# Still Markdown\n";
            view.Rtf = CodeSyntax.BuildRtf(incomplete, CodeLanguage.Markdown, 110, CancellationToken.None);
            CheckText(view.Text, incomplete, "An unfinished Bash here-document preserves the Markdown source");
            CheckColor(view, "$literal_until_fence", StringColor);
            CheckColor(view, "# Still Markdown", KeywordColor);
        }
    }
    static void CheckShellPreviews(TestWindow window, string folder) {
        var preview = Get<RichTextBox>(window, "preview");
        var metadata = Get<Label>(window, "documentMeta");
        var gutter = Get<CodeLineNumbers>(window, "codeLineNumbers");
        var query = Get<TextBox>(window, "findInput");
        foreach (string extension in new[] { ".sh", ".BASH", ".ps1", ".PSM1" }) {
            bool bash = extension == ".sh" || extension == ".BASH";
            string variable = bash ? "$HOME" : "$env:PATH";
            string prefix = "# Source\n\n" + new StringBuilder().Insert(0, "# 注释\n", 73).ToString();
            string line = bash ? "if test -n \"$HOME\"; then echo '配置🙂'; fi" : "if ($env:PATH) { '配置🙂' }";
            string source = prefix + line + "\n";
            string path = Path.Combine(folder, "脚本" + extension);
            File.WriteAllText(path, source.Replace("\n", "\r\n"), new UTF8Encoding(true));
            Call(window, "LoadFile", path);
            Check(metadata.Text.Contains(bash ? "Bash" : "PowerShell") && metadata.Text.Contains("UTF-8 BOM") &&
                preview.ReadOnly && !preview.WordWrap && gutter.Visible && gutter.LineCount == 76, "Shell uses shared preview " + extension);
            Check(Get<CancellationTokenSource>(window, "codeHighlightRequest") != null, "Script is ready before coloring " + extension);
            Jump(window, "76");
            int top = SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32();
            Check(preview.SelectionStart == prefix.Length && (string)Call(window, "ContentToCopy") == source,
                "Jump and whole copy before coloring " + extension);
            Wait(() => Get<CancellationTokenSource>(window, "codeHighlightRequest") == null, "Shell coloring timed out " + extension);
            Check(preview.SelectionStart == prefix.Length &&
                SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32() == top,
                "Shell coloring preserves the jump and viewport " + extension);
            CheckColor(preview, "if", KeywordColor);
            CheckColor(preview, variable, AttributeColor);
            CheckColor(preview, "配置🙂", StringColor);
            Jump(window, "1");
            Check(preview.SelectionStart == 0, "First line after coloring " + extension);
            Jump(window, "2");
            Check(preview.Text[preview.SelectionStart] == '\n', "Blank line after coloring " + extension);
            Jump(window, "76");
            Check(preview.SelectionStart == prefix.Length && (string)Call(window, "ContentToCopy") == source,
                "Last line and whole copy after coloring " + extension);
            window.Key(Keys.Control | Keys.F);
            query.Text = "配置";
            Check(window.Key(Keys.F3) && preview.SelectedText == "配置" && (string)Call(window, "ContentToCopy") == "配置",
                "Find and copy in a colored script " + extension);
            window.Key(Keys.Escape);
        }
    }
    static void CheckSqlSyntax() {
        string sql = "SeLeCt 'it''s -- still /* text */', \"quoted\"\"SELECT -- 9\", \"SELECT\", table1.col2, " +
            "select_count, 名称35, calc$select, $11, 42, .5, 73., 6E+02, 1e-3, -7, 9e+, 12abc,\n" +
            "  'line one\n  -- line two', 'C:\\' aS literal_path -- 'open /* SELECT 96\n" +
            "fRoM entries;\n" +
            "/* outer comment with ' --\n  /* nested SELECT 999 */\n  UPDATE remains a comment */" +
            "iNsErT INTO entries VALUES ('', 'a''b', 2026);\n";
        Check(CodeSyntax.LanguageForPath("sample.SQL") == CodeLanguage.SQL, "SQL extension is case-insensitive");
        using (var view = new RichTextBox()) {
            view.Rtf = CodeSyntax.BuildRtf(sql, CodeLanguage.SQL, 110, CancellationToken.None);
            CheckText(view.Text, sql, "SQL coloring preserves the source");
            CheckColor(view, "SeLeCt", KeywordColor);
            CheckColor(view, "'it''s -- still /* text */'", StringColor);
            CheckColor(view, "\"quoted\"\"SELECT -- 9\"", Color.Black);
            CheckColor(view, "\"SELECT\"", Color.Black);
            CheckColor(view, "table1.col2", Color.Black);
            CheckColor(view, "select_count", Color.Black);
            CheckColor(view, "名称35", Color.Black);
            CheckColor(view, "calc$select", Color.Black);
            CheckColor(view, "$11", Color.Black);
            CheckColor(view, "42", NumberColor);
            CheckColor(view, ".5", NumberColor);
            CheckColor(view, "73.", NumberColor);
            CheckColor(view, "6E+02", NumberColor);
            CheckColor(view, "1e-3", NumberColor);
            int negative = sql.IndexOf("-7", StringComparison.Ordinal);
            CheckColor(view, "-", Color.Black, negative);
            CheckColor(view, "7", NumberColor, negative);
            CheckColor(view, "9e+", Color.Black);
            CheckColor(view, "12abc", Color.Black);
            CheckColor(view, "'line one\n  -- line two'", StringColor);
            CheckColor(view, "'C:\\'", StringColor);
            CheckColor(view, "aS", KeywordColor);
            CheckColor(view, "-- 'open /* SELECT 96", CommentColor);
            CheckColor(view, "fRoM", KeywordColor);
            CheckColor(view, "/* outer comment with ' --", CommentColor);
            CheckColor(view, "/* nested SELECT 999 */", CommentColor);
            CheckColor(view, "UPDATE remains a comment */", CommentColor);
            CheckColor(view, "iNsErT", KeywordColor);
            CheckColor(view, "''", StringColor, sql.IndexOf("VALUES", StringComparison.Ordinal));
            CheckColor(view, "'a''b'", StringColor);
            CheckColor(view, "2026", NumberColor);

            foreach (var open in new[] {
                new { Text = "'", Color = StringColor },
                new { Text = "\"", Color = Color.Black },
                new { Text = "/* /* closed */ ", Color = CommentColor },
                new { Text = "-- ", Color = CommentColor }
            }) {
                string source = "SELECT " + open.Text + "unfinished SELECT 51";
                view.Rtf = CodeSyntax.BuildRtf(source, CodeLanguage.SQL, 110, CancellationToken.None);
                CheckText(view.Text, source, "Unclosed SQL tokens keep all source text");
                CheckColor(view, "unfinished SELECT 51", open.Color);
            }
        }
    }
    static void CheckSqlPreview(TestWindow window, string folder) {
        var preview = Get<RichTextBox>(window, "preview");
        var metadata = Get<Label>(window, "documentMeta");
        var gutter = Get<CodeLineNumbers>(window, "codeLineNumbers");
        var query = Get<TextBox>(window, "findInput");
        string prefix = "SELECT 1;\n\n" + new StringBuilder().Insert(0, "-- 注释\n", 74).ToString();
        string source = prefix + "SELECT '配置🙂', value2\nFROM fields;\n";
        string path = Path.Combine(folder, "配置.SQL");
        File.WriteAllText(path, source.Replace("\n", "\r\n"), new UTF8Encoding(true));
        Call(window, "LoadFile", path);
        Check(metadata.Text.Contains("SQL") && metadata.Text.Contains("UTF-8 BOM") && preview.ReadOnly &&
            !preview.WordWrap && gutter.Visible && gutter.LineCount == 78, "SQL uses the shared preview");
        Check(Get<CancellationTokenSource>(window, "codeHighlightRequest") != null, "SQL source is ready before coloring");
        Jump(window, "77");
        int top = SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32();
        Check(preview.SelectionStart == prefix.Length && (string)Call(window, "ContentToCopy") == source,
            "SQL jump and whole copy before coloring");
        Wait(() => Get<CancellationTokenSource>(window, "codeHighlightRequest") == null, "SQL coloring timed out");
        Check(preview.SelectionStart == prefix.Length &&
            SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32() == top,
            "SQL coloring preserves the jump and viewport");
        CheckColor(preview, "配置🙂", StringColor);
        CheckColor(preview, "value2", Color.Black);
        Jump(window, "1");
        Check(preview.SelectionStart == 0, "SQL first line is reachable after coloring");
        Jump(window, "2");
        Check(preview.Text[preview.SelectionStart] == '\n', "SQL blank line is reachable after coloring");
        Jump(window, "78");
        Check(preview.SelectionStart == source.LastIndexOf("FROM", StringComparison.Ordinal) &&
            (string)Call(window, "ContentToCopy") == source, "SQL last line and whole copy after coloring");
        window.Key(Keys.Control | Keys.F);
        query.Text = "配置";
        Check(window.Key(Keys.F3) && preview.SelectedText == "配置" && (string)Call(window, "ContentToCopy") == "配置",
            "Find and copy in colored SQL");
        window.Key(Keys.Escape);

        string fence = new string('\x60', 3);
        string markdown = "> " + fence + "SQL\n> /* outer\n> /* inner */\n> still comment */" +
            "SELECT 'inside -- ''text''', .75;\n> " + fence + "\n\n# Markdown restored\n";
        string markdownPath = Path.Combine(folder, "SQL 示例.md");
        File.WriteAllText(markdownPath, markdown, new UTF8Encoding(false));
        Call(window, "LoadFile", path);
        var pending = Get<CancellationTokenSource>(window, "codeHighlightRequest");
        Call(window, "LoadFile", markdownPath);
        Wait(() => Get<CancellationTokenSource>(window, "codeHighlightRequest") == null, "Markdown SQL coloring timed out");
        Check(pending != null && pending.IsCancellationRequested && metadata.Text.Contains("Markdown"),
            "Switching to Markdown cancels the standalone SQL coloring");
        CheckText(preview.Text, markdown, "SQL fence highlighting preserves Markdown source");
        CheckColor(preview, ">", AttributeColor, markdown.IndexOf("> still comment", StringComparison.Ordinal));
        CheckColor(preview, "/* inner */", CommentColor);
        CheckColor(preview, "still comment */", CommentColor);
        CheckColor(preview, "SELECT", KeywordColor);
        CheckColor(preview, "'inside -- ''text'''", StringColor);
        CheckColor(preview, ".75", NumberColor);
        CheckColor(preview, "# Markdown restored", KeywordColor);
    }
    static void CheckXmlSyntax() {
        string xml = "<?xml version=\"1.0\" encoding='UTF-8'?>\n" +
            "<?instruction property='a > b' <opaque>?>\n" +
            "<!DOCTYPE ns:根 SYSTEM 'file:///missing.dtd' [\n" +
            "  <!ENTITY local \"<entityContent>not expanded</entityContent>\">\n" +
            "  <!-- ]> internal comment -->\n]>\n" +
            "<ns:根 xmlns:ns=\"urn:sample\" data-one=\"甲 > 乙 &gt;\" data-two='left > right' style=\"color: blue\">\n" +
            "  <!-- 注释 >\n  <masked key='hidden'/> -->" +
            "<afterComment 内容='可见' />\n" +
            "  <![CDATA[<raw> & <!-- literal -->\n  <stillRaw/>]]><afterData next=\"visible\" />\n" +
            "  <![CDATA[]]><\U00010400e\u0301 id='unicode' />\n" +
            "  &local; ordinary text\n</ns:根>\n";
        Check(CodeSyntax.LanguageForPath("sample.XML") == CodeLanguage.XML, "XML extension is case-insensitive");
        using (var view = new RichTextBox()) {
            view.Rtf = CodeSyntax.BuildRtf(xml, CodeLanguage.XML, 110, CancellationToken.None);
            CheckText(view.Text, xml, "XML highlighting preserves the exact source");
            CheckColor(view, "xml", KeywordColor);
            CheckColor(view, "version", AttributeColor);
            CheckColor(view, "'UTF-8'", StringColor);
            CheckColor(view, "instruction", KeywordColor);
            CheckColor(view, "<opaque>", Color.Black);
            CheckColor(view, "DOCTYPE", KeywordColor);
            CheckColor(view, "entityContent", Color.Black);
            CheckColor(view, "<!-- ]> internal comment -->", CommentColor);
            int root = xml.IndexOf("<ns:根", StringComparison.Ordinal);
            CheckColor(view, "ns:根", KeywordColor, root);
            CheckColor(view, "xmlns:ns", AttributeColor);
            CheckColor(view, "data-one", AttributeColor);
            CheckColor(view, "\"甲 > 乙 &gt;\"", StringColor);
            CheckColor(view, "data-two", AttributeColor);
            CheckColor(view, "'left > right'", StringColor);
            CheckColor(view, "style", AttributeColor);
            CheckColor(view, "color: blue", StringColor);
            CheckColor(view, "<!-- 注释 >", CommentColor);
            CheckColor(view, "<masked key='hidden'/> -->", CommentColor);
            CheckColor(view, "afterComment", KeywordColor);
            CheckColor(view, "内容", AttributeColor);
            CheckColor(view, "<![CDATA[", AttributeColor);
            CheckColor(view, "<raw> & <!-- literal -->", StringColor);
            CheckColor(view, "<stillRaw/>", StringColor);
            CheckColor(view, "]]>", AttributeColor);
            CheckColor(view, "afterData", KeywordColor);
            CheckColor(view, "next", AttributeColor);
            CheckColor(view, "\U00010400e\u0301", KeywordColor);
            CheckColor(view, "&local; ordinary text", Color.Black);
            CheckColor(view, "ns:根", KeywordColor, xml.LastIndexOf("</", StringComparison.Ordinal));

            foreach (var incomplete in new[] {
                new { Start = "<root><!-- ", Color = CommentColor },
                new { Start = "<root><![CDATA[", Color = StringColor },
                new { Start = "<root attribute=\"", Color = StringColor }
            }) {
                const string tail = "unclosed >\n<inside/>";
                string source = incomplete.Start + tail;
                view.Rtf = CodeSyntax.BuildRtf(source, CodeLanguage.XML, 110, CancellationToken.None);
                CheckText(view.Text, source, "Unclosed XML regions keep their full source");
                CheckColor(view, "<inside/>", incomplete.Color);
            }
        }
    }
    static void CheckXmlPreview(TestWindow window, string folder) {
        var preview = Get<RichTextBox>(window, "preview");
        var metadata = Get<Label>(window, "documentMeta");
        var gutter = Get<CodeLineNumbers>(window, "codeLineNumbers");
        var query = Get<TextBox>(window, "findInput");
        string prefix = "<?xml version=\"1.0\"?>\n<root>\n\n" +
            new StringBuilder().Insert(0, "  <!-- 比较 -->\n", 72).ToString();
        string source = prefix + "  <item title=\"配置🙂 > 预览\"><![CDATA[<raw>]]></item>\n</root>\n";
        string path = Path.Combine(folder, "配置.xml");
        File.WriteAllText(path, source.Replace("\n", "\r\n"), new UTF8Encoding(true));
        Call(window, "LoadFile", path);
        Check(metadata.Text.Contains("XML") && metadata.Text.Contains("UTF-8 BOM") && preview.ReadOnly &&
            !preview.WordWrap && gutter.Visible && gutter.LineCount == 77, "XML uses the shared preview");
        Check(Get<CancellationTokenSource>(window, "codeHighlightRequest") != null, "XML source is ready before coloring");
        Jump(window, "76");
        int top = SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32();
        Check(preview.SelectionStart == prefix.Length && (string)Call(window, "ContentToCopy") == source,
            "XML jump and whole copy before coloring");
        Wait(() => Get<CancellationTokenSource>(window, "codeHighlightRequest") == null, "XML coloring timed out");
        Check(preview.SelectionStart == prefix.Length &&
            SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32() == top,
            "XML coloring preserves the jump and viewport");
        CheckColor(preview, "配置🙂 > 预览", StringColor);
        CheckColor(preview, "<raw>", StringColor);
        Jump(window, "1");
        Check(preview.SelectionStart == 0, "XML first line is reachable after coloring");
        Jump(window, "3");
        Check(preview.Text[preview.SelectionStart] == '\n', "XML blank line is reachable after coloring");
        Jump(window, "77");
        Check(preview.SelectionStart == source.LastIndexOf("</root>", StringComparison.Ordinal) &&
            (string)Call(window, "ContentToCopy") == source, "XML last line and whole copy after coloring");
        window.Key(Keys.Control | Keys.F);
        query.Text = "配置";
        Check(window.Key(Keys.F3) && preview.SelectedText == "配置" && (string)Call(window, "ContentToCopy") == "配置",
            "Find and copy in colored XML");
        window.Key(Keys.Escape);

        string fence = new string('\x60', 3);
        string markdown = "> " + fence + "xml\n> <fenced comparison='3 > 1'>\n> <!-- note\n> ends here -->" +
            "<![CDATA[<literal/>]]><resumed/>\n> </fenced>\n> " + fence + "\n\n# Markdown restored\n";
        string markdownPath = Path.Combine(folder, "XML 示例.md");
        File.WriteAllText(markdownPath, markdown, new UTF8Encoding(false));
        Call(window, "LoadFile", path);
        var pending = Get<CancellationTokenSource>(window, "codeHighlightRequest");
        Call(window, "LoadFile", markdownPath);
        Wait(() => Get<CancellationTokenSource>(window, "codeHighlightRequest") == null, "Markdown XML coloring timed out");
        Check(pending != null && pending.IsCancellationRequested && metadata.Text.Contains("Markdown"),
            "Switching to Markdown cancels the standalone XML coloring");
        CheckText(preview.Text, markdown, "XML fence highlighting preserves Markdown source");
        CheckColor(preview, "fenced", KeywordColor);
        CheckColor(preview, "comparison", AttributeColor);
        CheckColor(preview, "'3 > 1'", StringColor);
        CheckColor(preview, ">", AttributeColor, markdown.IndexOf("> ends here", StringComparison.Ordinal));
        CheckColor(preview, "ends here -->", CommentColor);
        CheckColor(preview, "<![CDATA[", AttributeColor);
        CheckColor(preview, "<literal/>", StringColor);
        CheckColor(preview, "resumed", KeywordColor);
        CheckColor(preview, "# Markdown restored", KeywordColor);
    }
    static void CheckMarkdownSyntax() {
        string fence = new string('\x60', 3), longFence = fence + '\x60';
        string source = "# Main heading\n\nSetext heading\n====\n\n---\n\n" +
            "- bullet item\n1. ordered item\n\n" +
            @"[a \[b\]](https://example.test/a_(b)\(c\) ""a title"") then text" + "\n" +
            @"\[escaped](not-a-link) [unclosed](broken(target)" + "\n" +
            "[ref text][Spec] [Spec][] <https://example.test/auto>\n\n" +
            "[spec]: <https://example.test/guide>\n\n" +
            "\x60[inside](verbatim)\x60 after inline\n\n    # indented literal\n\n" +
            longFence + "text\n" + fence + "\n# still raw\n" + longFence + " invalid close\n" +
            "~~~~\n# also raw\n" + longFence + "\n# restored heading\n\n" +
            "> - " + fence + "PYTHON\n>   def nested():\n>       return 42 # quote comment\n>   " + fence +
            "\n>   ## restored quote heading\n\n" +
            "- > ~~~css\n  > /* child starts\n  > child ends */\n  > .child { color: #fff; }\n  > ~~~~\n" +
            "## restored outer heading\n\n" +
            "> " + fence + "js\n> const quotedOnly = 7;\n# restored on dedent\n\n" +
            fence + "\n# no language\n" + fence + "\n\n" +
            fence + "markdown\n# literal markdown\n";
        using (var view = new RichTextBox()) {
            view.Rtf = CodeSyntax.BuildRtf(source, CodeLanguage.Markdown, 110, CancellationToken.None);
            CheckText(view.Text, source, "Markdown highlighting preserves every source character and line break");
            CheckColor(view, "# Main heading", KeywordColor);
            CheckColor(view, "Setext heading", KeywordColor);
            CheckColor(view, "====", KeywordColor);
            CheckColor(view, "---", Color.Black);
            CheckColor(view, "-", AttributeColor, source.IndexOf("- bullet", StringComparison.Ordinal));
            CheckColor(view, "1.", AttributeColor);
            CheckColor(view, "bullet item", Color.Black);
            CheckColor(view, @"[a \[b\]]", AttributeColor);
            CheckColor(view, @"https://example.test/a_(b)\(c\)", StringColor);
            CheckColor(view, "then text", Color.Black);
            CheckColor(view, @"\[escaped](not-a-link)", Color.Black);
            CheckColor(view, "[unclosed](broken(target)", Color.Black);
            CheckColor(view, "[ref text][Spec]", AttributeColor);
            CheckColor(view, "[Spec][]", AttributeColor);
            CheckColor(view, "<https://example.test/auto>", StringColor);
            CheckColor(view, "<https://example.test/guide>", StringColor);
            CheckColor(view, "[inside](verbatim)", StringColor);
            CheckColor(view, "after inline", Color.Black);
            CheckColor(view, "# indented literal", StringColor);
            CheckColor(view, longFence + "text", AttributeColor);
            CheckColor(view, "# still raw", StringColor);
            CheckColor(view, "# also raw", StringColor);
            CheckColor(view, "# restored heading", KeywordColor);
            CheckColor(view, ">", AttributeColor, source.IndexOf("> - ", StringComparison.Ordinal));
            CheckColor(view, "def", KeywordColor);
            CheckColor(view, "42", NumberColor);
            CheckColor(view, "# quote comment", CommentColor);
            CheckColor(view, "## restored quote heading", KeywordColor);
            CheckColor(view, "/* child starts", CommentColor);
            CheckColor(view, ">", AttributeColor, source.IndexOf("> child ends", StringComparison.Ordinal));
            CheckColor(view, "child ends */", CommentColor);
            CheckColor(view, ".child", KeywordColor);
            CheckColor(view, "color", AttributeColor);
            CheckColor(view, "#fff", StringColor);
            CheckColor(view, "## restored outer heading", KeywordColor);
            CheckColor(view, "const", KeywordColor);
            CheckColor(view, "# restored on dedent", KeywordColor);
            CheckColor(view, "# no language", StringColor);
            CheckColor(view, "# literal markdown", StringColor);
        }
    }
    static void CheckMarkdownPreviews(TestWindow window, string folder) {
        var preview = Get<RichTextBox>(window, "preview");
        var metadata = Get<Label>(window, "documentMeta");
        var gutter = Get<CodeLineNumbers>(window, "codeLineNumbers");
        var query = Get<TextBox>(window, "findInput");
        string fence = new string('\x60', 3);
        string prefix = "# Preview\n\n" + fence + "ts\n" +
            new StringBuilder().Insert(0, "// 示例\n", 73).ToString() + "let quantity = 2;\n" + fence + "\n";
        string source = prefix + "## 配置🙂\n";
        foreach (string extension in new[] { ".md", ".MARKDOWN" }) {
            string path = Path.Combine(folder, "指南" + extension);
            File.WriteAllText(path, source.Replace("\n", "\r\n"), new UTF8Encoding(true));
            Call(window, "LoadFile", path);
            Check(metadata.Text.Contains("Markdown") && metadata.Text.Contains("UTF-8 BOM") && preview.ReadOnly &&
                !preview.WordWrap && gutter.Visible && gutter.LineCount == 79, "Markdown uses the shared preview " + extension);
            Check(Get<CancellationTokenSource>(window, "codeHighlightRequest") != null, "Markdown is ready before coloring " + extension);
            Jump(window, "79");
            int top = SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32();
            Check(preview.SelectionStart == prefix.Length && (string)Call(window, "ContentToCopy") == source,
                "Markdown jump and whole copy before coloring " + extension);
            Wait(() => Get<CancellationTokenSource>(window, "codeHighlightRequest") == null, "Markdown coloring timed out " + extension);
            Check(preview.SelectionStart == prefix.Length && SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32() == top,
                "Markdown coloring preserves the jump and viewport " + extension);
            CheckColor(preview, "# Preview", KeywordColor);
            CheckColor(preview, "let", KeywordColor);
            CheckColor(preview, "## 配置", KeywordColor);
            Jump(window, "2");
            Check(preview.Text[preview.SelectionStart] == '\n', "Markdown blank line remains reachable after coloring " + extension);
            Jump(window, "79");
            Check(preview.SelectionStart == prefix.Length && (string)Call(window, "ContentToCopy") == source,
                "Markdown jump and whole copy after coloring " + extension);
            window.Key(Keys.Control | Keys.F);
            query.Text = "配置";
            Check(window.Key(Keys.F3) && preview.SelectedText == "配置" && (string)Call(window, "ContentToCopy") == "配置",
                "Find and copy in colored Markdown " + extension);
            window.Key(Keys.Escape);
        }
    }
    static void CheckWebSyntax() {
        string css = "/* stylesheet\n#no-selector */\n#app, .item:hover, [data-label=\"a > b\"] {\n" +
            "  --accent: #fff;\n  width: calc(100% - 2px);\n  content: \"literal /* not comment */ ; }\";\n" +
            "  background: url(https://example.test/a/*x*/;b.svg);\n  outline /* property comment */ : 1.25em solid #123;\n" +
            "  & > .child { color: #abc; }\n  --bag: { inner: 2px; };\n  margin: -2.5e-2rem /* after block */;\n}\n" +
            "@media (min-width: 32rem) { .next { color: var(--accent); } }\n" +
            "@font-face { font-family: 'Example'; src: url(example.woff2); }\n";
        string html = "<!DOCTYPE html>\n<!-- multi-line\n<Hidden attribute=\"tag\" /> -->\n<HTML lang=en>\n" +
            "<style type=\"text/css\" media=screen>\n#app { color: #fff; }\n" +
            ".note::after { content: \"x </stylesheet> y\"; }\n</STYLE >\n" +
            "<script>const x = \"<Ignore/>\";</script>\n" +
            "<textarea><AlsoIgnored></textarea><title><TitleText></title>\n" +
            "<style type=\"text/scss\">$raw: green;</style>\n" +
            "<div title=\"a > b &amp;\" data-id=entry disabled\n" +
            " style=\"content: &quot;a; b&quot;; color: #abc; width: calc(100% - 2px);\">\n" +
            "<span style='background: url(https://x/one;two); color:#def'>text &amp;</span>\n</div></HTML>\n";
        using (var view = new RichTextBox()) {
            view.Rtf = CodeSyntax.BuildRtf(css, CodeLanguage.CSS, 110, CancellationToken.None);
            CheckText(view.Text, css, "CSS coloring preserves all source text");
            CheckColor(view, "#no-selector", CommentColor);
            CheckColor(view, "#app", KeywordColor);
            CheckColor(view, ".item:hover", KeywordColor);
            CheckColor(view, "data-label", KeywordColor);
            CheckColor(view, "\"a > b\"", StringColor);
            CheckColor(view, "--accent", AttributeColor);
            CheckColor(view, "#fff", StringColor);
            CheckColor(view, "width", AttributeColor);
            CheckColor(view, "100%", NumberColor);
            CheckColor(view, "2px", NumberColor);
            CheckColor(view, "/* not comment */", StringColor);
            CheckColor(view, "https://example.test/a/*x*/;b.svg", StringColor);
            CheckColor(view, "outline", AttributeColor);
            CheckColor(view, "/* property comment */", CommentColor);
            CheckColor(view, "1.25em", NumberColor);
            CheckColor(view, "#123", StringColor);
            CheckColor(view, ".child", KeywordColor);
            CheckColor(view, "--bag", AttributeColor);
            CheckColor(view, "inner", StringColor);
            CheckColor(view, "margin", AttributeColor);
            CheckColor(view, "-2.5e-2rem", NumberColor);
            CheckColor(view, "/* after block */", CommentColor);
            CheckColor(view, "@media", KeywordColor);
            CheckColor(view, ".next", KeywordColor);
            CheckColor(view, "font-family", AttributeColor);

            view.Rtf = CodeSyntax.BuildRtf(html, CodeLanguage.HTML, 110, CancellationToken.None);
            CheckText(view.Text, html, "HTML colors preserve quotes, raw text, and entities");
            CheckColor(view, "DOCTYPE", KeywordColor);
            CheckColor(view, "Hidden", CommentColor);
            CheckColor(view, "HTML", KeywordColor);
            CheckColor(view, "lang", AttributeColor);
            CheckColor(view, "en", StringColor, html.IndexOf("lang=", StringComparison.Ordinal));
            CheckColor(view, "type", AttributeColor);
            CheckColor(view, "#app", KeywordColor);
            CheckColor(view, "#fff", StringColor);
            CheckColor(view, "x </stylesheet> y", StringColor);
            CheckColor(view, "STYLE", KeywordColor);
            CheckColor(view, "Ignore", Color.Black);
            CheckColor(view, "AlsoIgnored", Color.Black);
            CheckColor(view, "TitleText", Color.Black);
            CheckColor(view, "$raw: green;", Color.Black);
            CheckColor(view, "div", KeywordColor);
            CheckColor(view, "title", AttributeColor, html.IndexOf("<div title", StringComparison.Ordinal));
            CheckColor(view, "a > b &amp;", StringColor);
            CheckColor(view, "data-id", AttributeColor);
            CheckColor(view, "entry", StringColor);
            CheckColor(view, "disabled", AttributeColor);
            CheckColor(view, "content", AttributeColor, html.IndexOf("style=\"content", StringComparison.Ordinal));
            CheckColor(view, "&quot;a; b&quot;", StringColor);
            CheckColor(view, "color", AttributeColor, html.IndexOf("&quot;a;", StringComparison.Ordinal));
            CheckColor(view, "2px", NumberColor);
            CheckColor(view, "span", KeywordColor);
            CheckColor(view, "background", AttributeColor);
            CheckColor(view, "https://x/one;two", StringColor);
            CheckColor(view, "text &amp;", Color.Black);
            CheckColor(view, "HTML", KeywordColor, html.IndexOf("</HTML", StringComparison.Ordinal));
        }
    }
    static void CheckWebPreviews(TestWindow window, string folder) {
        var preview = Get<RichTextBox>(window, "preview");
        var metadata = Get<Label>(window, "documentMeta");
        var gutter = Get<CodeLineNumbers>(window, "codeLineNumbers");
        var query = Get<TextBox>(window, "findInput");
        foreach (string extension in new[] { ".html", ".HTM", ".css" }) {
            bool css = extension == ".css";
            string first = css ? "#app {" : "<main>";
            string gap = new StringBuilder().Insert(0, css ? "  /* 注释 */\n" : "  <!-- 注释 -->\n", 75).ToString();
            string prefix = first + "\n\n" + gap;
            string last = css ? "  content: \"配置🙂\";\n}\n" : "  <div title=\"配置🙂 > intro\" style=\"color: #fff;\">示例</div>\n</main>\n";
            string source = prefix + last;
            string path = Path.Combine(folder, "页面" + extension);
            File.WriteAllText(path, source.Replace("\n", "\r\n"), new UTF8Encoding(true));
            Call(window, "LoadFile", path);
            Check(metadata.Text.Contains(css ? "CSS" : "HTML") && metadata.Text.Contains("UTF-8 BOM") && preview.ReadOnly &&
                !preview.WordWrap && gutter.LineCount == 79, "Web source uses the shared preview " + extension);
            Check(Get<CancellationTokenSource>(window, "codeHighlightRequest") != null, "Web source is ready before coloring " + extension);
            Jump(window, "78");
            int top = SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32();
            Check(preview.SelectionStart == prefix.Length && (string)Call(window, "ContentToCopy") == source,
                "Jump and whole copy before coloring " + extension);
            Wait(() => Get<CancellationTokenSource>(window, "codeHighlightRequest") == null, "Web source coloring timed out " + extension);
            Check(preview.SelectionStart == prefix.Length && SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32() == top,
                "Coloring preserves the jump and viewport " + extension);
            CheckColor(preview, css ? "#app" : "main", KeywordColor);
            CheckColor(preview, css ? "content" : "title", AttributeColor);
            Jump(window, "2");
            Check(preview.Text[preview.SelectionStart] == '\n', "Blank line after coloring " + extension);
            Jump(window, "78");
            Check(preview.SelectionStart == prefix.Length && (string)Call(window, "ContentToCopy") == source,
                "Jump and whole copy after coloring " + extension);
            window.Key(Keys.Control | Keys.F);
            query.Text = "配置";
            Check(window.Key(Keys.F3) && preview.SelectedText == "配置" && (string)Call(window, "ContentToCopy") == "配置",
                "Find and copy in a colored web source " + extension);
            window.Key(Keys.Escape);
        }
        Call(window, "LoadFile", Path.Combine(folder, "页面.html"));
        var previous = Get<CancellationTokenSource>(window, "codeHighlightRequest");
        Call(window, "LoadFile", Path.Combine(folder, "页面.css"));
        Wait(() => Get<CancellationTokenSource>(window, "codeHighlightRequest") == null, "HTML-to-CSS coloring timed out");
        Check(previous.IsCancellationRequested && preview.Text.StartsWith("#app", StringComparison.Ordinal), "Switching to CSS cancels older HTML colors");
        CheckColor(preview, "#app", KeywordColor);
    }
    static void CheckDataSyntax() {
        string json = "{\n  // line comment\n  \"key\\\"name\" /* split\n  key and colon */ : \"https://example.test/a/*literal*/\",\n" +
            "  \"type\": [\"false\", null, -1.2e+3],\n  \"nested\": {\"first\": true, \"first\": false},\n" +
            "  \"text\": \"escaped \\\" // still string\"\n}\n";
        string yaml = "---\nroot:\n" +
            "  \"quoted: #\": \"https://example.test/a#frag\"\n" +
            "  plain key: https://example.test/plain#frag # outside URL\n" +
            "  author: 'it''s # text'\n  list: [true, {\"enabled\":false, count: 0x3A}, a:b, +12e03, ~, .NaN]\n" +
            "  legacy: on\n  literal: |2- # literal header\n" +
            "    # content hash\n    looks: false\n\n" +
            "  # after literal\n  folded: >+ # folded header\n" +
            "     text # folded content\n     line: another\n" +
            "  resumed: false\n" +
            "items:\n  - description: |\n      nested # content\n    ready: TRUE\n  - |\n    # sequence content\n" +
            "still: true\nseparate:\n  |2- # split header\n  # split body\n" +
            "afterSeparate: TRUE\n...\n---\nlast: 'true'\n";
        using (var view = new RichTextBox()) {
            foreach (CodeLanguage language in new[] { CodeLanguage.JSON, CodeLanguage.JSONC }) {
                view.Rtf = CodeSyntax.BuildRtf(json, language, 110, CancellationToken.None);
                CheckText(view.Text, json, "JSON and JSONC highlighting preserve source, including duplicate keys");
                CheckColor(view, "// line comment", CommentColor);
                CheckColor(view, "key\\\"name", AttributeColor);
                CheckColor(view, "key and colon */", CommentColor);
                CheckColor(view, "https://example.test/a/*literal*/", StringColor);
                CheckColor(view, "\"type\"", AttributeColor);
                CheckColor(view, "\"false\"", StringColor);
                CheckColor(view, "null", KeywordColor);
                CheckColor(view, "-1.2e+3", NumberColor);
                CheckColor(view, "\"first\"", AttributeColor);
                CheckColor(view, "true", KeywordColor);
                CheckColor(view, "// still string", StringColor);
            }
            view.Rtf = CodeSyntax.BuildRtf(yaml, CodeLanguage.YAML, 110, CancellationToken.None);
            CheckText(view.Text, yaml, "YAML highlighting preserves all indentation and line endings");
            CheckColor(view, "\"quoted: #\"", AttributeColor);
            CheckColor(view, "plain key", AttributeColor);
            CheckColor(view, "https://example.test/a#frag", StringColor);
            CheckColor(view, "https://example.test/plain#frag", StringColor);
            CheckColor(view, "# outside URL", CommentColor);
            CheckColor(view, "'it''s # text'", StringColor);
            CheckColor(view, "\"enabled\"", AttributeColor);
            CheckColor(view, "count", AttributeColor);
            CheckColor(view, "0x3A", NumberColor);
            CheckColor(view, "a:b", StringColor);
            CheckColor(view, "+12e03", NumberColor);
            CheckColor(view, "~", KeywordColor);
            CheckColor(view, ".NaN", NumberColor);
            CheckColor(view, "on", StringColor, yaml.IndexOf("legacy:", StringComparison.Ordinal));
            CheckColor(view, "# literal header", CommentColor);
            CheckColor(view, "# content hash", StringColor);
            CheckColor(view, "looks: false", StringColor);
            CheckColor(view, "# after literal", CommentColor);
            CheckColor(view, "# folded header", CommentColor);
            CheckColor(view, "# folded content", StringColor);
            CheckColor(view, "line: another", StringColor);
            CheckColor(view, "resumed", AttributeColor);
            CheckColor(view, "false", KeywordColor, yaml.IndexOf("resumed:", StringComparison.Ordinal));
            CheckColor(view, "nested # content", StringColor);
            CheckColor(view, "ready", AttributeColor);
            CheckColor(view, "TRUE", KeywordColor);
            CheckColor(view, "# sequence content", StringColor);
            CheckColor(view, "still", AttributeColor);
            CheckColor(view, "# split header", CommentColor);
            CheckColor(view, "# split body", StringColor);
            CheckColor(view, "afterSeparate", AttributeColor);
            CheckColor(view, "last", AttributeColor);
            CheckColor(view, "'true'", StringColor);
        }
        const string unfinishedTag = "unclosed: !<tag";
        Check(CodeSyntax.BuildRtf(unfinishedTag, CodeLanguage.YAML, 110, CancellationToken.None) != null,
            "An unfinished verbatim tag at EOF remains previewable");
    }
    static void CheckDataPreviews(TestWindow window, string folder) {
        var preview = Get<RichTextBox>(window, "preview");
        var metadata = Get<Label>(window, "documentMeta");
        var gutter = Get<CodeLineNumbers>(window, "codeLineNumbers");
        var query = Get<TextBox>(window, "findInput");
        foreach (string extension in new[] { ".json", ".JSONC", ".yaml", ".yml" }) {
            bool yaml = extension == ".yaml" || extension == ".yml";
            string title = yaml ? "title: \"配置🙂\"\n\n" : "{\n  \"title\": \"配置🙂\",\n\n";
            string beforeTarget = yaml ? "literal: |\n  this # is text\n" : "";
            string target = yaml ? "last: true" : "  \"last\": true";
            string middle = new StringBuilder().Insert(0, yaml ? "# row\n" : "  // row\n", 80).ToString();
            string prefix = title + middle + beforeTarget;
            string source = prefix + target + "\n" + (yaml ? "" : "}\n");
            string path = Path.Combine(folder, "配置" + extension);
            File.WriteAllText(path, source.Replace("\n", "\r\n"), new UTF8Encoding(true));
            Call(window, "LoadFile", path);
            Check(metadata.Text.Contains(yaml ? "YAML" : extension == ".json" ? "JSON ·" : "JSONC") &&
                metadata.Text.Contains("UTF-8 BOM") && preview.ReadOnly && !preview.WordWrap &&
                gutter.LineCount == 85, "Configuration preview uses shared code controls " + extension);
            Check(Get<CancellationTokenSource>(window, "codeHighlightRequest") != null, "Source is available before coloring " + extension);
            string line = yaml ? "85" : "84";
            Jump(window, line);
            Check(preview.SelectionStart == prefix.Length && (string)Call(window, "ContentToCopy") == source,
                "Jump and copy before coloring " + extension);
            int top = SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32();
            Wait(() => Get<CancellationTokenSource>(window, "codeHighlightRequest") == null, "Configuration coloring timed out " + extension);
            Check(preview.SelectionStart == prefix.Length && SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32() == top,
                "Applying colors preserves the line and viewport " + extension);
            CheckColor(preview, "last", AttributeColor);
            CheckColor(preview, yaml ? "# row" : "// row", CommentColor);
            Jump(window, yaml ? "2" : "3");
            Check(preview.Text[preview.SelectionStart] == '\n', "Blank line is still jumpable " + extension);
            Jump(window, line);
            Check(preview.SelectionStart == prefix.Length && (string)Call(window, "ContentToCopy") == source,
                "Jump and whole copy after coloring " + extension);
            window.Key(Keys.Control | Keys.F);
            query.Text = "配置";
            Check(window.Key(Keys.F3) && preview.SelectedText == "配置" && (string)Call(window, "ContentToCopy") == "配置",
                "Find and copy work in a colored configuration value " + extension);
            window.Key(Keys.Escape);
        }
        Call(window, "LoadFile", Path.Combine(folder, "配置.json"));
        var previous = Get<CancellationTokenSource>(window, "codeHighlightRequest");
        Call(window, "LoadFile", Path.Combine(folder, "配置.yml"));
        Wait(() => Get<CancellationTokenSource>(window, "codeHighlightRequest") == null, "Configuration switch completed coloring");
        Check(previous.IsCancellationRequested && preview.Text.StartsWith("title:", StringComparison.Ordinal),
            "Switching to YAML cancels old JSON colors");
        CheckColor(preview, "last", AttributeColor);
    }
    static void Jump(TestWindow window, string line) {
        var input = Get<TextBox>(window, "lineNumber");
        Check(window.Key(Keys.Control | Keys.G) && input.Focused, "Ctrl+G opens and focuses the line input");
        input.Text = line;
        Check(window.Key(Keys.Enter) && !Get<Control>(window, "lineJumpBar").Visible, "Enter jumps and closes the bar");
    }
    static void CheckLineJump(TestWindow window, string folder) {
        string cs = Path.Combine(folder, "jump.cs"), py = Path.Combine(folder, "jump.py");
        var preview = Get<RichTextBox>(window, "preview");
        var bar = Get<Control>(window, "lineJumpBar");
        var input = Get<TextBox>(window, "lineNumber");
        var status = Get<Label>(window, "lineJumpStatus");
        var button = Get<Button>(window, "jumpLineButton");
        var gutter = Get<CodeLineNumbers>(window, "codeLineNumbers");
        foreach (string path in new[] { cs, py }) {
            bool python = path == py;
            string first = python ? "def 示例():" : "class 示例 {";
            string last = python ? "\treturn '末行'" : "}";
            string middle = new StringBuilder().Insert(0, python ? "\t# 中文 🙂\n" : "\t// 中文 🙂\n", 140).ToString();
            string source = first + "\n\n" + middle + last + "\n";
            File.WriteAllText(path, source);
            Call(window, "LoadFile", path);
            Check(button.Visible && button.Enabled && gutter.LineCount == 143, "The toolbar exposes the actual source-line range");
            Check(Get<CancellationTokenSource>(window, "codeHighlightRequest") != null, "Plain source is ready before coloring");

            int lastStart = source.LastIndexOf(last, StringComparison.Ordinal);
            Jump(window, "143");
            Check(preview.SelectionStart == lastStart, "The last real line is correct before coloring");
            Jump(window, "1");
            Check(preview.SelectionStart == 0, "The first line is correct before coloring");
            Jump(window, "2");
            int blank = first.Length + 1;
            Check(preview.SelectionStart == blank && preview.SelectionLength == 0 && preview.Text[blank] == '\n',
                "The target can be an empty source line");
            Wait(() => Get<CancellationTokenSource>(window, "codeHighlightRequest") == null, "Jump fixture highlighting timed out");
            Check(preview.SelectionStart == blank && preview.Focused, "Coloring preserves a jump that already succeeded");
            CheckColor(preview, python ? "def" : "class", KeywordColor);
            Jump(window, "2");
            Check(preview.SelectionStart == blank, "The same blank line is found after coloring");
            int top = preview.GetPositionFromCharIndex(blank).Y;
            using (var image = new Bitmap(gutter.Width, gutter.Height)) {
                gutter.DrawToBitmap(image, gutter.ClientRectangle);
                Check(image.GetPixel(2, top + gutter.Font.Height / 2).ToArgb() == Color.Black.ToArgb(),
                    "The target line has a black gutter marker");
            }

            Jump(window, " 143 ");
            Check(preview.SelectionStart == lastStart &&
                SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32() > 0,
                "The last real line is visible with the caret at its start");
            preview.Select(lastStart, last.Length);
            int before = SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32();
            button.PerformClick();
            Check(bar.Visible && input.Focused && status.Text.Contains("143"), "The toolbar opens the same input and shows the valid range");
            foreach (string invalid in new[] { "", "0", "-1", "144", "1.5", "abc", "2147483648" }) {
                input.Text = invalid;
                Check(window.Key(Keys.Enter) && bar.Visible && input.Focused && input.Text == invalid && status.Text.Contains("整数"),
                    "Invalid input stays editable with feedback: " + invalid);
                Check(preview.SelectionStart == lastStart && preview.SelectionLength == last.Length, "Invalid input leaves the source selection intact");
            }
            Check(window.Key(Keys.Escape) && !bar.Visible, "Escape closes line jump");
            int after = SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32();
            Check(preview.Focused && preview.SelectedText == last && after == before,
                "Escape restores the previous scroll and selection (" + before + " vs " + after + ", focus " + preview.Focused +
                ", selection " + preview.SelectedText + ")");
            Jump(window, "1");
            Check(preview.SelectionStart == 0 && preview.SelectionLength == 0 &&
                SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32() == 0,
                "The first line is visible with the caret at the beginning");
        }

        var find = Get<Control>(window, "findBar");
        var query = Get<TextBox>(window, "findInput");
        window.Key(Keys.Control | Keys.F);
        query.Text = "末行";
        window.Key(Keys.Control | Keys.G);
        Check(bar.Visible && !find.Visible && query.Text == "末行", "Line jump replaces find and keeps the query");
        window.Key(Keys.Control | Keys.F);
        Check(!bar.Visible && find.Visible && query.Focused && query.Text == "末行", "Find can replace line jump");
        window.Key(Keys.Control | Keys.G);
        Check(window.Key(Keys.F3) && !bar.Visible && find.Visible && preview.SelectedText == "末行",
            "F3 replaces the jump bar and resumes the previous find");
        window.Key(Keys.Control | Keys.G);
        Call(window, "LoadFile", cs);
        Check(!bar.Visible && preview.SelectionStart == 0, "Switching sources closes the line input");
        string empty = Path.Combine(folder, "jump-empty.py"), plain = Path.Combine(folder, "jump-plain.txt");
        File.WriteAllBytes(empty, new byte[0]);
        File.WriteAllText(plain, "plain text");
        Call(window, "LoadFile", empty);
        window.Key(Keys.Control | Keys.G);
        Check(!bar.Visible && !button.Enabled, "An empty source has no jumpable line");
        Call(window, "LoadFile", plain);
        window.Key(Keys.Control | Keys.G);
        Check(!bar.Visible && !button.Visible, "Ordinary text does not expose source line jump");
    }
    static void CheckSyntax() {
        string csharp = "#region Header\nclass 中文 {\n"
            + "  /* if \"quoted\"\n     still a comment */ int count = 0xA_Fu;\n"
            + "  string verbatim = @\"here \"\"quoted\"\" // still a string\";\n"
            + "  string ordinary = \"\\\" /* plain text */\"; char apostrophe = '\\'';\n"
            + "  string interpolated = $\"{{text}} {new[] { \"quoted\" }[0]:000} still a string\"; return;\n"
            + "  string raw = $$\"\"\"\"\n  \"\"\" raw // still a string\n  {{{new[] { \"quoted\" }[0]}}}\n  \"\"\"\";\n"
            + "  int @class = 1_000.5e-2F;\n  string broken = \"not closed\n  bool recovered = true;\n}\n";
        string python = "# if 123 \"quoted\"\ndef 中文():\n"
            + "\tmsg = R'it\\'s raw # still a string'\n"
            + "\tbytes_data = rb\"# still bytes\"\n"
            + "\ttriple = '''line one\ncontinue # still triple'''\n"
            + "\tmessage = f\"{data[\"key\"]:{width}.{precision}f} {{text}} still a string\"\n"
            + "\treturn 0o755, 1_000.50e+2j, .4\n"
            + "\tmatch = \"unclosed\n\treturn False\n";
        using (var view = new RichTextBox()) {
            view.Rtf = CodeSyntax.BuildRtf(csharp, CodeLanguage.CSharp, 110, CancellationToken.None);
            CheckText(view.Text, csharp, "C# RTF round-trips braces, backslashes, quotes, Unicode and line endings");
            CheckColor(view, "#region", KeywordColor);
            CheckColor(view, "still a comment", CommentColor);
            CheckColor(view, "int", KeywordColor, csharp.IndexOf("still a comment", StringComparison.Ordinal));
            CheckColor(view, "0xA_Fu", NumberColor);
            CheckColor(view, "// still a string", StringColor);
            CheckColor(view, "/* plain text */", StringColor);
            CheckColor(view, "'\\''", StringColor);
            CheckColor(view, "new[] { \"quoted\" }[0]:000", StringColor);
            CheckColor(view, "return", KeywordColor);
            CheckColor(view, "\"\"\" raw // still a string", StringColor);
            CheckColor(view, "{{{new[] { \"quoted\" }[0]}}}", StringColor);
            CheckColor(view, "@class", Color.Black);
            CheckColor(view, "1_000.5e-2F", NumberColor);
            CheckColor(view, "bool", KeywordColor);

            view.Rtf = CodeSyntax.BuildRtf(python, CodeLanguage.Python, 110, CancellationToken.None);
            CheckText(view.Text, python, "Python RTF round-trips tabs, quotes, Unicode and line endings");
            CheckColor(view, "# if 123", CommentColor);
            CheckColor(view, "def", KeywordColor);
            CheckColor(view, "R'it\\'s raw # still a string'", StringColor);
            CheckColor(view, "# still bytes", StringColor);
            CheckColor(view, "continue # still triple", StringColor);
            CheckColor(view, "{data[\"key\"]:{width}.{precision}f}", StringColor);
            CheckColor(view, "return", KeywordColor);
            CheckColor(view, "0o755", NumberColor);
            CheckColor(view, "1_000.50e+2j", NumberColor);
            CheckColor(view, ".4", NumberColor);
            CheckColor(view, "match", Color.Black);
            CheckColor(view, "False", KeywordColor);
        }
        string manyColors = new StringBuilder().Insert(0, "return ", 20001).ToString();
        Check(CodeSyntax.BuildRtf(manyColors, CodeLanguage.Python, 110, CancellationToken.None) == null, "Dense syntax exceeds the span budget");
        string manyBytes = new string('中', CodeSyntax.ByteLimit / 3 + 1);
        Check(CodeSyntax.BuildRtf(manyBytes, CodeLanguage.Python, 110, CancellationToken.None) == null, "Byte budget counts UTF-8 instead of UTF-16");
        Check(CodeSyntax.BuildRtf(new string('$', 100000), CodeLanguage.CSharp, 110, CancellationToken.None) == "",
            "An incomplete raw-string prefix remains plain text");
    }
    static void CheckScriptSyntax() {
        const string tick = "\u0060", slot = "$" + "{";
        string nested = tick + "outer " + slot + " {label: " + tick + "inner " + slot +
            " /[{}]/.test(\"}\") ? " + tick + slot + "8 / 2}" + tick + " : '\"' }" + tick +
            "}.label }\n\tescaped \\" + slot + "placeholder} and \\" + tick + tick;
        string javascript = "#!/usr/bin/env node\n/* multi-line\n   /not a regexp/ */\nconst pattern = /a\\/[b/\"]/gi;\n" +
            "const quotient = total / count / factor;\nresult /= count;\n" +
            "const property = obj.return / count / factor;\nconst post = value++ / count / factor;\n" +
            "if (ready) /verify/.test(quote);\nfunction check() { return /[{}]/u; }\n" +
            "const eq = /=/.test('=');\nconst value = " + nested + ";\nconst after = 42n + 0o7_5n;\n";
        string typescript = "interface Person { readonly name: string; }\n" +
            "type Keys<T> = keyof T;\ndeclare const person: Person;\n" +
            "const checked = person satisfies Person;\nconst generic = create<Person> / divisor / scale;\n" +
            "const fields = { type: 1 }; const regular = fields.type / divisor / scale;\n" +
            "const run = () => /[{}]/u;\n";
        using (var view = new RichTextBox()) {
            view.Rtf = CodeSyntax.BuildRtf(javascript, CodeLanguage.JavaScript, 110, CancellationToken.None);
            CheckText(view.Text, javascript, "JavaScript highlighting preserves the source");
            CheckColor(view, "#!/usr/bin/env node", CommentColor);
            CheckColor(view, "/not a regexp/", CommentColor);
            CheckColor(view, "/a\\/[b/\"]/gi", StringColor);
            CheckColor(view, "total / count / factor", Color.Black);
            CheckColor(view, "result /= count", Color.Black);
            CheckColor(view, "obj.return / count / factor", Color.Black);
            CheckColor(view, "value++ / count / factor", Color.Black);
            CheckColor(view, "/verify/", StringColor);
            CheckColor(view, "/[{}]/u", StringColor);
            CheckColor(view, "/=/", StringColor);
            CheckColor(view, nested, StringColor);
            CheckColor(view, "const", KeywordColor, javascript.IndexOf("const after", StringComparison.Ordinal));
            CheckColor(view, "42n", NumberColor);
            CheckColor(view, "0o7_5n", NumberColor);

            view.Rtf = CodeSyntax.BuildRtf(typescript, CodeLanguage.TypeScript, 110, CancellationToken.None);
            CheckText(view.Text, typescript, "TypeScript highlighting preserves the source");
            CheckColor(view, "interface", KeywordColor);
            CheckColor(view, "readonly", KeywordColor);
            CheckColor(view, "keyof", KeywordColor);
            CheckColor(view, "declare", KeywordColor);
            CheckColor(view, "satisfies", KeywordColor);
            CheckColor(view, "Person", Color.Black);
            CheckColor(view, "create<Person> / divisor / scale", Color.Black);
            CheckColor(view, "fields.type / divisor / scale", Color.Black);
            CheckColor(view, "type:", Color.Black, typescript.IndexOf("const fields", StringComparison.Ordinal));
            CheckColor(view, "/[{}]/u", StringColor);
        }
    }
    static void CheckScriptPreviews(TestWindow window, string folder) {
        var preview = Get<RichTextBox>(window, "preview");
        var metadata = Get<Label>(window, "documentMeta");
        var gutter = Get<CodeLineNumbers>(window, "codeLineNumbers");
        var query = Get<TextBox>(window, "findInput");
        string[] extensions = { ".js", ".MJS", ".cjs", ".ts", ".mts", ".cts", ".d.ts", ".d.mts", ".d.cts" };
        foreach (string extension in extensions) {
            bool typescript = extension.EndsWith("ts", StringComparison.Ordinal);
            string first = typescript ? "interface 示例 { readonly text: string }" : "const 示例 = /[{}]/u;";
            string last = typescript ? "declare const next: bigint; // 末行" : "const next = 42n; // 末行";
            string middle = new StringBuilder().Insert(0, "\t// 中文 🙂\n", 60).ToString();
            string source = first + "\n\n" + middle + last + "\n";
            string path = Path.Combine(folder, "脚本" + extension);
            File.WriteAllText(path, source.Replace("\n", "\r\n"), new UTF8Encoding(true));
            Call(window, "LoadFile", path);
            Check(metadata.Text.Contains(typescript ? "TypeScript" : "JavaScript") && metadata.Text.Contains("UTF-8 BOM") &&
                preview.ReadOnly && !preview.WordWrap && gutter.LineCount == 63, "Source mode for " + extension);
            Check(Get<CancellationTokenSource>(window, "codeHighlightRequest") != null, "Source is available before coloring " + extension);
            Jump(window, "63");
            int end = source.LastIndexOf(last, StringComparison.Ordinal);
            Check(preview.SelectionStart == end && (string)Call(window, "ContentToCopy") == source, "Last line and full copy before coloring " + extension);
            int top = SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32();
            Wait(() => Get<CancellationTokenSource>(window, "codeHighlightRequest") == null, "Highlight timed out for " + extension);
            Check(preview.SelectionStart == end && SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32() == top,
                "Coloring preserves line and viewport for " + extension);
            CheckColor(preview, typescript ? "interface" : "const", KeywordColor);
            Jump(window, "2");
            Check(preview.SelectionStart == first.Length + 1, "Blank logical line after coloring " + extension);
            Jump(window, "63");
            Check(preview.SelectionStart == end, "Last line after coloring " + extension);
            window.Key(Keys.Control | Keys.F);
            query.Text = "末行";
            Check(window.Key(Keys.F3) && preview.SelectedText == "末行" && (string)Call(window, "ContentToCopy") == "末行",
                "Find and copy across colored source for " + extension);
            window.Key(Keys.Escape);
        }

        Call(window, "LoadFile", Path.Combine(folder, "脚本.js"));
        var javascript = Get<CancellationTokenSource>(window, "codeHighlightRequest");
        Call(window, "LoadFile", Path.Combine(folder, "脚本.ts"));
        Wait(() => Get<CancellationTokenSource>(window, "codeHighlightRequest") == null, "TypeScript highlight after switch timed out");
        Check(javascript.IsCancellationRequested && preview.Text.StartsWith("interface", StringComparison.Ordinal),
            "An older JavaScript job cannot color the current TypeScript source");
        CheckColor(preview, "interface", KeywordColor);

        Call(window, "LoadFile", Path.Combine(folder, "脚本.ts"));
        var previous = Get<CancellationTokenSource>(window, "codeHighlightRequest");
        string vue = Path.Combine(folder, "component.vue");
        File.WriteAllText(vue, "const component = <div />;");
        Call(window, "LoadFile", vue);
        Check(!gutter.Visible && preview.WordWrap && preview.Text == "const component = <div />;",
            ".vue stays available as ordinary text");
        Check(previous.IsCancellationRequested && Get<CancellationTokenSource>(window, "codeHighlightRequest") == null,
            "Switching away cancels the previous source's highlight");
    }
    static void CheckJsxSyntax() {
        string template = "\u0060label $" + "{pick(\"}\")}\u0060";
        string jsx = "const layout = <>\n" +
            "  <UI.Button disabled data-id=\"a > b &amp; c\" title='same' {...props}\n" +
            "     format={items.map(item => <Icon size={2} />)}>\n" +
            "    return 123 // child text &amp;\n    {/* inside JSX */}\n" +
            "    {flag ? <my-item value={{ nested: /[{}<>]/u }} /> : <span>{" + template + "}</span>}\n" +
            "  </UI.Button>\n</>;\n" +
            "const quoted = '<Fake fakeAttr=\"x\" />';\n" +
            "const templateTag = \u0060nested $" + "{<Hidden title=\"}\" />}\u0060;\n" +
            "const outside = 42;\n" +
            "const broken = <Wrong brokenAttr=\"str\">text</Other>;\nconst recovered = 9;\n" +
            "const unclosed = <Missing missingAttr=\"x\">unfinished\nconst stillScript = 1;\n";
        string tsx = "const compare = count < 10 && limit > 2;\n" +
            "const chain = low < middle && high > low;\n" +
            "const arrow = <T,>(item: T) => item;\n" +
            "const typed = <T extends Item>(item: T) => <List<T> active row={item} />;\n" +
            "const generic = <List<Record<string, Item>> items={items} field={left < right ? 8 : 4} />;\n" +
            "const call = build<List<Item>>(value);\nconst masked = <Widget value={ /[{}]/.test(\"}\") } />;\n" +
            "const booleanProps = <T extends Item>(child text)</T>;\n" +
            "const callback = <Factory<Wrapper<<T>(value: T) => T>> render={fn} />;\n";
        using (var view = new RichTextBox()) {
            view.Rtf = CodeSyntax.BuildRtf(jsx, CodeLanguage.JSX, 110, CancellationToken.None);
            CheckText(view.Text, jsx, "JSX colors preserve literal source text and entities");
            CheckColor(view, "UI.Button", KeywordColor);
            CheckColor(view, "UI.Button", KeywordColor, jsx.IndexOf("</UI.Button", StringComparison.Ordinal));
            CheckColor(view, "disabled", AttributeColor);
            CheckColor(view, "data-id", AttributeColor);
            CheckColor(view, "\"a > b &amp; c\"", StringColor);
            CheckColor(view, "'same'", StringColor);
            CheckColor(view, "...props", Color.Black);
            CheckColor(view, "Icon", KeywordColor);
            CheckColor(view, "size", AttributeColor);
            CheckColor(view, "2", NumberColor, jsx.IndexOf("size=", StringComparison.Ordinal));
            CheckColor(view, "return 123 // child text &amp;", Color.Black);
            CheckColor(view, "/* inside JSX */", CommentColor);
            CheckColor(view, "my-item", KeywordColor);
            CheckColor(view, "value", AttributeColor);
            CheckColor(view, "/[{}<>]/u", StringColor);
            CheckColor(view, template, StringColor);
            CheckColor(view, "Fake", StringColor);
            CheckColor(view, "Hidden", StringColor);
            CheckColor(view, "42", NumberColor);
            CheckColor(view, "Wrong", Color.Black);
            CheckColor(view, "brokenAttr", Color.Black);
            CheckColor(view, "Missing", Color.Black);
            CheckColor(view, "missingAttr", Color.Black);
            CheckColor(view, "const", KeywordColor, jsx.IndexOf("const stillScript", StringComparison.Ordinal));

            view.Rtf = CodeSyntax.BuildRtf(tsx, CodeLanguage.TSX, 110, CancellationToken.None);
            CheckText(view.Text, tsx, "TSX colors preserve source text");
            CheckColor(view, "count < ", Color.Black);
            CheckColor(view, "limit > ", Color.Black);
            CheckColor(view, "low < middle && high > low", Color.Black);
            CheckColor(view, "<T,>", Color.Black);
            CheckColor(view, "T", Color.Black, tsx.IndexOf("<T extends", StringComparison.Ordinal));
            CheckColor(view, "List", KeywordColor);
            CheckColor(view, "active", AttributeColor);
            CheckColor(view, "row", AttributeColor, tsx.IndexOf(" active row=", StringComparison.Ordinal));
            CheckColor(view, "string", KeywordColor);
            CheckColor(view, "field", AttributeColor);
            CheckColor(view, "left < right", Color.Black);
            CheckColor(view, "8", NumberColor);
            CheckColor(view, "build<List<Item>>(value)", Color.Black);
            CheckColor(view, "/[{}]/", StringColor);
            CheckColor(view, "extends", AttributeColor, tsx.IndexOf("const booleanProps", StringComparison.Ordinal));
            CheckColor(view, "(child text)", Color.Black);
            CheckColor(view, "Factory", KeywordColor);
            CheckColor(view, "render", AttributeColor);
        }
    }
    static void CheckJsxPreviews(TestWindow window, string folder) {
        var preview = Get<RichTextBox>(window, "preview");
        var metadata = Get<Label>(window, "documentMeta");
        var gutter = Get<CodeLineNumbers>(window, "codeLineNumbers");
        var query = Get<TextBox>(window, "findInput");
        string jsx = Path.Combine(folder, "组件.jsx"), tsx = Path.Combine(folder, "组件.TSX");
        foreach (string path in new[] { jsx, tsx }) {
            bool typed = path == tsx;
            string first = "const block = <Panel" + (typed ? "<Item>" : "") + " data-id=\"卡片\">";
            string children = new StringBuilder().Insert(0, "\t<span>{\"中文\"}</span>\n", 110).ToString();
            string source = first + "\n\n" + children + "\t<Last enabled={true} />\n</Panel>;\n";
            File.WriteAllText(path, source.Replace("\n", "\r\n"), new UTF8Encoding(true));
            Call(window, "LoadFile", path);
            Check(metadata.Text.Contains(typed ? "TSX" : "JSX") && preview.ReadOnly && !preview.WordWrap &&
                gutter.LineCount == 114, "JSX/TSX enters the same code preview");
            Check(Get<CancellationTokenSource>(window, "codeHighlightRequest") != null, "JSX/TSX can be navigated before coloring");
            Jump(window, "113");
            int target = source.IndexOf("\t<Last", StringComparison.Ordinal);
            int top = SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32();
            Check(preview.SelectionStart == target && (string)Call(window, "ContentToCopy") == source, "Jump and copy before coloring");
            Wait(() => Get<CancellationTokenSource>(window, "codeHighlightRequest") == null, "JSX/TSX coloring timed out");
            Check(preview.SelectionStart == target && SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32() == top,
                "Coloring preserves the jump and viewport");
            CheckColor(preview, "Last", KeywordColor);
            CheckColor(preview, "enabled", AttributeColor);
            CheckColor(preview, "true", KeywordColor);
            Jump(window, "2");
            Check(preview.SelectionStart == first.Length + 1, "Blank logical line after coloring");
            Jump(window, "113");
            Check(preview.SelectionStart == target && (string)Call(window, "ContentToCopy") == source, "Same jump and copy after coloring");
            window.Key(Keys.Control | Keys.F);
            query.Text = "卡片";
            Check(window.Key(Keys.F3) && preview.SelectedText == "卡片" && (string)Call(window, "ContentToCopy") == "卡片",
                "Find and copy work in a colored JSX attribute");
            window.Key(Keys.Escape);
        }
        Call(window, "LoadFile", jsx);
        var previous = Get<CancellationTokenSource>(window, "codeHighlightRequest");
        Call(window, "LoadFile", tsx);
        Wait(() => Get<CancellationTokenSource>(window, "codeHighlightRequest") == null, "JSX to TSX switch completed");
        Check(previous.IsCancellationRequested && preview.Text.Contains("<Panel<Item>"), "Switching files cancels the old JSX colors");
        CheckColor(preview, "data-id", AttributeColor);
    }
    static void CheckHighlight(TestWindow window, string folder, string capture) {
        string cs = Path.Combine(folder, "colors.cs"), py = Path.Combine(folder, "colors.py");
        string plain = Path.Combine(folder, "colors.txt"), shortCs = Path.Combine(folder, "short.cs");
        var source = new StringBuilder("class 示例 {\n\tint count = 42; // number of items\n\tstring veryLong = \"" + new string('x', 1000) + "\";\n");
        for (int i = 0; i < 5600; i++) source.Append("\t// row ").Append(i).Append('\n');
        source.Append("\treturn 42; // found 🙂 中文\n}\n");
        string code = source.ToString(), program = "def show():\n\treturn f\"{data[\"key\"]} 中文\" # note\n";
        File.WriteAllText(cs, code);
        File.WriteAllText(py, program);
        File.WriteAllText(plain, "class return \"uncoloured\"");
        File.WriteAllText(shortCs, "class Value { string Long = \"" + new string('x', 1000) + "\"; }");
        Call(window, "LoadFile", cs);
        var watch = Stopwatch.StartNew();
        var preview = Get<PreviewTextBox>(window, "preview");
        var query = Get<TextBox>(window, "findInput");
        Check(Get<CancellationTokenSource>(window, "codeHighlightRequest") != null, "Highlighting is scheduled off the file-open path");
        Check(preview.Text == code && (string)Call(window, "ContentToCopy") == code, "Whole source is copyable before highlighting");
        Check(window.Key(Keys.Control | Keys.F), "Find opens before highlighting");
        query.Text = "return 42; // found 🙂 中文";
        Check(window.Key(Keys.F3) && preview.SelectedText == query.Text, "Find can select a distant match before highlighting");
        int first = SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32();
        int selection = preview.SelectionStart;
        Point position = preview.GetPositionFromCharIndex(selection);
        Check(first > 5000, "Fixture scrolls beyond the 16-bit vertical pixel range");
        Wait(() => Get<CancellationTokenSource>(window, "codeHighlightRequest") == null, "C# highlight timed out");
        Check(preview.SelectionStart == selection && preview.SelectedText == query.Text && window.ActiveControl == query,
            "Applying color preserves the active find result and focus");
        int after = SendMessage(preview.Handle, GetFirstVisibleLine, IntPtr.Zero, IntPtr.Zero).ToInt32();
        Check(after == first && preview.GetPositionFromCharIndex(selection) == position,
            "Applying color preserves the viewport in a tall document (" + first + " vs " + after +
            ", caret " + position + " vs " + preview.GetPositionFromCharIndex(selection) + ")");
        Check((string)Call(window, "ContentToCopy") == query.Text, "Copy across syntax colors is still plain source");
        Check(window.Key(Keys.Shift | Keys.F3) && preview.SelectedText == query.Text, "Backward search remains available after highlighting");
        CheckColor(preview, "return", KeywordColor);
        CheckColor(preview, "42", NumberColor, code.LastIndexOf("return", StringComparison.Ordinal));
        preview.Select(0, 0);
        Check((string)Call(window, "ContentToCopy") == code, "Whole highlighted source retains whitespace and Unicode");
        Console.WriteLine("C# highlighting on 5,600 lines: " + watch.ElapsedMilliseconds + " ms");
        if (capture != null) {
            window.Key(Keys.Escape);
            preview.ScrollToCaret();
            window.Key(Keys.Control | Keys.G);
            Get<TextBox>(window, "lineNumber").Text = "42";
            window.Refresh();
            using (var bitmap = new Bitmap(window.Width, window.Height))
            using (var graphics = Graphics.FromImage(bitmap)) {
                IntPtr target = graphics.GetHdc();
                try { Check(PrintWindow(window.Handle, target, 2), "Capture the native reader"); }
                finally { graphics.ReleaseHdc(target); }
                bitmap.Save(capture, System.Drawing.Imaging.ImageFormat.Png);
            }
            window.Key(Keys.Escape);
        }

        Call(window, "LoadFile", shortCs);
        int xBeforeScroll = preview.GetPositionFromCharIndex(0).X;
        SendMessage(preview.Handle, HorizontalScroll, new IntPtr(ScrollRight), IntPtr.Zero);
        int x = preview.GetPositionFromCharIndex(0).X;
        Check(x < xBeforeScroll, "The long-line fixture scrolls horizontally before highlighting");
        Wait(() => Get<CancellationTokenSource>(window, "codeHighlightRequest") == null, "Long-line highlight timed out");
        Check(preview.GetPositionFromCharIndex(0).X == x, "Applying color preserves horizontal scroll (" + x +
            " vs " + preview.GetPositionFromCharIndex(0).X + ")");

        watch.Restart();
        Call(window, "LoadFile", cs);
        var old = Get<CancellationTokenSource>(window, "codeHighlightRequest");
        Call(window, "LoadFile", py);
        Check(old.IsCancellationRequested && preview.Text == program, "Switching to Python cancels queued C# highlighting");
        for (int i = 0; i < 3; i++) {
            Call(window, "LoadFile", shortCs);
            Call(window, "LoadFile", plain);
            Call(window, "LoadFile", py);
        }
        Wait(() => Get<CancellationTokenSource>(window, "codeHighlightRequest") == null, "Python highlight timed out");
        Check(preview.Text == program && preview.SelectionLength == 0, "Fast C#/plain/Python switches keep the active source and reset selection");
        CheckColor(preview, "def", KeywordColor);
        CheckColor(preview, "{data[\"key\"]}", StringColor);
        CheckColor(preview, "# note", CommentColor);
        preview.Select(0, 0);
        Check((string)Call(window, "ContentToCopy") == program, "Highlighted Python copy is the original source");
        Check(!(bool)Call(window, "FindMatch", 1), "C# matches cannot leak into Python");
        Check(window.Key(Keys.Control | Keys.F), "Python find is available after the last switch");
        query.Text = "中文";
        Check(window.Key(Keys.F3) && preview.SelectedText == "中文" && (string)Call(window, "ContentToCopy") == "中文",
            "Find and copy work inside a highlighted Python string");

        Call(window, "LoadFile", shortCs);
        Call(window, "LoadFile", plain);
        Application.DoEvents();
        Check(preview.Text == "class return \"uncoloured\"" && Get<CancellationTokenSource>(window, "codeHighlightRequest") == null,
            "Plain text is not replaced by queued C#");
        CheckColor(preview, "class", Color.Black);
        Console.WriteLine("Rapid file switches and Python search/copy: " + watch.ElapsedMilliseconds + " ms");
    }
    static void CheckLimits(TestWindow window, string folder) {
        var preview = Get<RichTextBox>(window, "preview");
        var metadata = Get<Label>(window, "documentMeta");
        var stopwatch = Stopwatch.StartNew();
        string longLine = Path.Combine(folder, "long-line.cs");
        string longSource = "// " + new string('X', 128000) + "\n// next line";
        File.WriteAllText(longLine, longSource);
        Call(window, "LoadFile", longLine);
        Check(preview.Text == longSource, "A very long line retains all source text, actual length " + preview.TextLength);
        int nextLine = longSource.IndexOf('\n') + 1;
        Jump(window, "2");
        Check(preview.SelectionStart == nextLine, "The line after a visually split long line keeps its source number");
        Application.DoEvents();
        CheckNumberAt(Get<Control>(window, "codeLineNumbers"), preview, preview.GetLineFromCharIndex(nextLine), 2, marked: true);
        Check((string)Call(window, "ContentToCopy") == longSource, "Native line breaks must not enter copied source");
        Console.WriteLine("128,000-character line: " + stopwatch.ElapsedMilliseconds + " ms");

        stopwatch.Restart();
        string manyLines = Path.Combine(folder, "lines.py");
        var source = new StringBuilder();
        for (int i = 0; i < 100000; i++) source.Append("pass\n");
        File.WriteAllText(manyLines, source.ToString());
        Call(window, "LoadFile", manyLines);
        Check(!metadata.Text.Contains("仅预览"), "Exactly 100,000 newline-terminated lines fit");
        Check(Get<Label>(window, "codeHighlightNotice").Text.Contains("超出高亮上限"), "Excess lines fall back to plain code");
        File.AppendAllText(manyLines, "extra");
        Call(window, "LoadFile", manyLines);
        Check(metadata.Text.Contains("100,000 行") && preview.Text == source.ToString(), "Line limit has no copyable notice or extra line");
        window.Key(Keys.Control | Keys.G);
        Get<TextBox>(window, "lineNumber").Text = "100001";
        Check(window.Key(Keys.Enter) && Get<Control>(window, "lineJumpBar").Visible &&
            Get<Label>(window, "lineJumpStatus").Text.Contains(100000.ToString("N0")), "Lines beyond the loaded prefix cannot be selected");
        Jump(window, "100000");
        Check(preview.SelectionStart == (100000 - 1) * "pass\n".Length, "The last loaded line is still jumpable in truncated source");
        Console.WriteLine("100,000-line preview (two loads): " + stopwatch.ElapsedMilliseconds + " ms");

        string manyBytes = Path.Combine(folder, "bytes.cs");
        var chunk = Encoding.ASCII.GetBytes(new string('a', 127) + "\n");
        using (var stream = File.Create(manyBytes)) {
            for (int i = 0; i < ByteLimit / chunk.Length - 1; i++) stream.Write(chunk, 0, chunk.Length);
            stream.Write(chunk, 0, chunk.Length - 1);
            byte[] tail = Encoding.UTF8.GetBytes("中end");
            stream.Write(tail, 0, tail.Length);
        }
        stopwatch.Restart();
        Call(window, "LoadFile", manyBytes);
        Check(metadata.Text.Contains("5 MiB") && preview.TextLength == ByteLimit - 1 && !preview.Text.Contains("�"),
            "Byte limit stops before a split UTF-8 character and keeps the preceding code");
        Console.WriteLine("5 MiB preview: " + stopwatch.ElapsedMilliseconds + " ms");
    }
    [STAThread]
    static int Main(string[] args) {
        string folder = Path.Combine(Path.GetTempPath(), "FileLensCodePreview-" + Guid.NewGuid().ToString("N"));
        string python = Environment.GetEnvironmentVariable("FILELENS_PYTHON");
        try {
            Control.CheckForIllegalCrossThreadCalls = true;
            Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);
            Application.EnableVisualStyles();
            Directory.CreateDirectory(folder);
            CheckSyntax();
            CheckScriptSyntax();
            CheckJsxSyntax();
            CheckDataSyntax();
            CheckWebSyntax();
            CheckMarkdownSyntax();
            CheckXmlSyntax();
            CheckSqlSyntax();
            CheckShellSyntax();
            CheckCSyntax();
            CheckJvmSyntax();
            CheckGoRustSyntax();
            CheckPhpLuaSyntax();
            Run(folder, args.Length > 0 ? args[0] : null);
            Console.WriteLine("PASS: all code previews, PHP and Lua tokens and Markdown fences, search, copy and stable line jumps.");
            return 0;
        } catch (Exception error) {
            Console.Error.WriteLine(error);
            return 1;
        } finally {
            Environment.SetEnvironmentVariable("FILELENS_PYTHON", python);
            if (Directory.Exists(folder)) Directory.Delete(folder, true);
        }
    }
}
