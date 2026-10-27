using System;
using System.IO;
using System.Text;
using System.Drawing;
using System.Windows.Forms;
using System.Diagnostics;
using System.Threading.Tasks;
using System.Collections.Generic;
using System.Web.Script.Serialization;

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
            if (Starts(b, 0x25,0x50,0x44,0x46,0x2d)) return new Detection("PDF", "application/pdf", false);
            if (Starts(b, 0x89,0x50,0x4e,0x47,0x0d,0x0a,0x1a,0x0a)) return new Detection("PNG", "image/png", false);
            if (Starts(b, 0xff,0xd8,0xff)) return new Detection("JPEG", "image/jpeg", false);
            if (Starts(b, 0x47,0x49,0x46,0x38) && b.Length >= 6 && (b[4] == 0x37 || b[4] == 0x39) && b[5] == 0x61) return new Detection("GIF", "image/gif", false);
            if (b.Length >= 12 && Starts(b,0x52,0x49,0x46,0x46) && b[8]==0x57 && b[9]==0x45 && b[10]==0x42 && b[11]==0x50) return new Detection("WebP", "image/webp", false);
            if (Starts(b,0x50,0x4b,0x03,0x04) || Starts(b,0x50,0x4b,0x05,0x06) || Starts(b,0x50,0x4b,0x07,0x08)) return new Detection("ZIP 容器", "application/zip", false);
            try {
                if (Array.IndexOf(b,(byte)0) >= 0) throw new DecoderFallbackException();
                // shortcut: a truncated sample may end mid-character; defer text identification until streaming validation is added.
                string s = new UTF8Encoding(false,true).GetString(b);
                foreach (char c in s) if (char.IsControl(c) && c != '\r' && c != '\n' && c != '\t' && c != '\f') throw new DecoderFallbackException();
                if (complete) return new Detection("UTF-8 文本", "text/plain", true);
            } catch (DecoderFallbackException) {}
            return new Detection("未知二进制", "application/octet-stream", false);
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
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new MainWindow(args.Length == 1 ? args[0] : null));
        }
    }
    public class MainWindow : Form {
        const int Limit = 5 * 1024 * 1024;
        Label details = new Label();
        TextBox preview = new TextBox();
        PictureBox picture = new PictureBox();
        Panel navigation = new Panel();
        Button previous = new Button(), next = new Button();
        Label pageLabel = new Label();
        string currentPath;
        int currentPage, pageCount, generation;
        public MainWindow(string file) {
            Text = "FileLens — 文件预览"; Width = 900; Height = 650; MinimumSize = new Size(480, 360);
            Button open = new Button { Text = "选择文件", Dock = DockStyle.Top, Height = 38 };
            details.Dock = DockStyle.Top; details.Height = 105; details.Padding = new Padding(8);
            preview.Dock = DockStyle.Fill; preview.Multiline = true; preview.ReadOnly = true;
            preview.ScrollBars = ScrollBars.Both; preview.WordWrap = false; preview.Font = new Font("Consolas", 10);
            picture.Dock = DockStyle.Fill; picture.SizeMode = PictureBoxSizeMode.Zoom; picture.Visible = false;
            navigation.Dock = DockStyle.Bottom; navigation.Height = 36; navigation.Visible = false;
            previous.Text = "上一页"; previous.SetBounds(5, 3, 80, 28);
            next.Text = "下一页"; next.SetBounds(90, 3, 80, 28);
            pageLabel.SetBounds(180, 8, 180, 22);
            navigation.Controls.Add(previous); navigation.Controls.Add(next); navigation.Controls.Add(pageLabel);
            previous.Click += delegate { if (currentPage > 0) StartWorker(currentPage - 1); };
            next.Click += delegate { if (currentPage + 1 < pageCount) StartWorker(currentPage + 1); };
            Controls.Add(picture); Controls.Add(preview); Controls.Add(navigation); Controls.Add(details); Controls.Add(open);
            FormClosed += delegate { generation++; if (picture.Image != null) picture.Image.Dispose(); };
            open.Click += delegate { using (OpenFileDialog dialog = new OpenFileDialog()) if (dialog.ShowDialog(this) == DialogResult.OK) LoadFile(dialog.FileName); };
            details.Text = "请选择文件。识别结果仅供参考，不代表文件安全。";
            if (!String.IsNullOrEmpty(file)) Shown += delegate { LoadFile(file); };
        }
        void LoadFile(string path) {
            generation++; currentPath = path; currentPage = 0; pageCount = 0; navigation.Visible = false;
            picture.Visible = false; if (picture.Image != null) { picture.Image.Dispose(); picture.Image = null; }
            preview.Visible = true; preview.Text = ""; details.Text = "正在读取…"; Refresh();
            try {
                FileAttributes attrs = File.GetAttributes(path);
                if ((attrs & (FileAttributes.Directory | FileAttributes.Device | FileAttributes.ReparsePoint)) != 0) throw new IOException("仅支持普通文件，不支持目录或链接。");
                byte[] data; long length;
                using (FileStream stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read)) {
                    length = stream.Length;
                    int count = (int)Math.Min(length, Limit + 1L);
                    data = new byte[count]; int n = 0, read;
                    while (n < count && (read = stream.Read(data, n, count - n)) > 0) n += read;
                    if (n != count) throw new IOException("文件读取期间发生变化。");
                    if (stream.Length != length) throw new IOException("文件读取期间发生变化。");
                }
                bool complete = length <= Limit;
                Detection result = Detector.Identify(data, complete);
                details.Text = "文件：" + Path.GetFileName(path) + "    大小：" + length + " 字节\r\n扩展名：" + (Path.GetExtension(path) == "" ? "（无）" : Path.GetExtension(path)) +
                    "    内容识别：" + result.Name + "    MIME：" + result.Mime + "\r\n比较：" + Detector.Match(result, Path.GetExtension(path)) + "    识别结果不代表文件安全。";
                if (result.Text) {
                    string s = new UTF8Encoding(false,true).GetString(data);
                    if (s.Length > 0 && s[0] == '\ufeff') s = s.Substring(1);
                    string[] lines = s.Split('\n');
                    if (lines.Length > 100000) { s = String.Join("\n", lines, 0, 100000) + "\r\n[已截断：最多 100,000 行]"; }
                    preview.Text = s.Replace("\r\n","\n").Replace("\n","\r\n");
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
                    preview.Text = hex.ToString();
                }
                StartWorker(0);
            } catch (Exception e) { whenAllowed(e); }
        }
        void StartWorker(int page) {
            int ticket = ++generation;
            string file = currentPath;
            string baseDir = AppDomain.CurrentDomain.BaseDirectory;
            string python = Environment.GetEnvironmentVariable("FILELENS_PYTHON");
            if (String.IsNullOrEmpty(python)) {
                string bundled = Path.Combine(baseDir, @"runtime\python.exe");
                python = File.Exists(bundled) ? bundled : Path.Combine(baseDir, @".venv\Scripts\python.exe");
            }
            string script = Path.Combine(baseDir, "worker.py");
            if (!File.Exists(python) || !File.Exists(script)) {
                details.Text += "\r\nMagika 和可视化预览不可用：请先运行 setup.ps1。";
                return;
            }
            previous.Enabled = false; next.Enabled = false;
            Task.Factory.StartNew(delegate { return RunWorker(python, script, file, page); }).ContinueWith(task => {
                if (ticket != generation || IsDisposed) return;
                previous.Enabled = true; next.Enabled = true;
                if (task.IsFaulted) { details.Text += "\r\n本地识别进程失败或超时。"; return; }
                var r = task.Result;
                if (r.ContainsKey("error")) { details.Text += "\r\n" + r["error"]; return; }
                if (r.ContainsKey("label")) {
                    var ext = Path.GetExtension(file).TrimStart('.').ToLowerInvariant();
                    string compare = "无法比较";
                    if (ext.Length > 0 && r.ContainsKey("extensions")) {
                        compare = Detector.MatchExtensions(r["extensions"], ext);
                    }
                    details.Text = "文件：" + Path.GetFileName(file) + "\r\nMagika 识别：" + r["description"] + " (" + r["label"] + ")    MIME：" + r["mime"] +
                        "\r\n扩展名：" + (ext.Length == 0 ? "（无）" : "." + ext) + "    比较：" + compare + "    识别结果不代表文件安全。";
                }
                if (r.ContainsKey("message")) details.Text += "\r\n" + r["message"];
                if (r.ContainsKey("preview") && Convert.ToString(r["preview"]).Length > 0) {
                    byte[] bytes = Convert.FromBase64String(Convert.ToString(r["preview"]));
                    using (var stream = new MemoryStream(bytes)) using (var img = Image.FromStream(stream)) {
                        var old = picture.Image; picture.Image = new Bitmap(img); if (old != null) old.Dispose();
                    }
                    preview.Visible = false; picture.Visible = true;
                    currentPage = Convert.ToInt32(r["page"]); pageCount = Convert.ToInt32(r["pages"]);
                    navigation.Visible = pageCount > 0;
                    pageLabel.Text = "第 " + (currentPage + 1) + " / " + pageCount + " 页";
                    previous.Enabled = currentPage > 0; next.Enabled = currentPage + 1 < pageCount;
                }
            }, TaskScheduler.FromCurrentSynchronizationContext());
        }
        static Dictionary<string, object> RunWorker(string python, string script, string file, int page) {
            var serializer = new JavaScriptSerializer(); serializer.MaxJsonLength = 20 * 1024 * 1024;
            var start = new ProcessStartInfo(python, "\"" + script + "\"") {
                UseShellExecute = false, CreateNoWindow = true, RedirectStandardInput = true,
                RedirectStandardOutput = true, RedirectStandardError = true,
                StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
            };
            using (var process = Process.Start(start)) {
                var output = process.StandardOutput.ReadToEndAsync();
                var errors = process.StandardError.ReadToEndAsync();
                process.StandardInput.Write(serializer.Serialize(new Dictionary<string, object> { { "path", file }, { "page", page } }));
                process.StandardInput.Close();
                if (!process.WaitForExit(30000)) { process.Kill(); throw new TimeoutException(); }
                string json = output.Result; string ignored = errors.Result;
                if (process.ExitCode != 0 || json.Length > 20 * 1024 * 1024) throw new IOException("Worker failed");
                return serializer.Deserialize<Dictionary<string, object>>(json);
            }
        }
        void whenAllowed(Exception e) {
            if (!(e is IOException || e is UnauthorizedAccessException || e is ArgumentException || e is NotSupportedException || e is System.Security.SecurityException)) throw e;
            details.Text = "无法读取文件：" + e.Message; preview.Text = "";
        }
    }
}
