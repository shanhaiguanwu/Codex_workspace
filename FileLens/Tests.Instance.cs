using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Security.Principal;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using FileLens;

class InstanceTests {
    [STAThread] static int Main(string[] args) {
        try {
            using (var user = WindowsIdentity.GetCurrent()) {
                if (args.Length > 0) {
                    InstanceLaunch.Forward(args[0], user.User, args.Length == 2 ? args[1] : null);
                    return 0;
                }
                string name = "FileLens-test-" + Guid.NewGuid().ToString("N");
                string directory = Path.Combine(Path.GetTempPath(), name);
                Directory.CreateDirectory(directory);
                try {
                    string file = Path.Combine(directory, "中文 路径.txt");
                    File.WriteAllText(file, "FileLens launch handoff");
                    Application.EnableVisualStyles();
                    using (var listener = InstanceLaunch.TryListen(name, user.User))
                    using (var window = new MainWindow(null, new PreviewCache(Path.Combine(directory, "cache")))) {
                        Check(listener != null, "First instance listens");
                        using (var duplicate = InstanceLaunch.TryListen(name, user.User))
                            Check(duplicate == null, "Second instance cannot create another listener");
                        window.StartPosition = FormStartPosition.Manual;
                        window.Location = new System.Drawing.Point(-3000, -3000);
                        window.Show();
                        Task listenerTask = InstanceLaunch.Listen(listener, window.OpenFromLaunch);
                        window.Close();
                        Check(!window.Visible && !window.IsDisposed, "Close puts the main window in the tray");
                        var preview = (RichTextBox)typeof(MainWindow).GetField("preview", BindingFlags.Instance | BindingFlags.NonPublic).GetValue(window);
                        var loading = typeof(MainWindow).GetField("loadingPage", BindingFlags.Instance | BindingFlags.NonPublic);
                        Send(name + " \"" + file + "\"", listenerTask,
                            () => window.Visible && preview.Text == "FileLens launch handoff" && !(bool)loading.GetValue(window));
                        window.Close();
                        Send(name, listenerTask, () => window.Visible && preview.Text == "FileLens launch handoff");
                    }
                    using (var next = InstanceLaunch.TryListen(name, user.User))
                        Check(next != null, "Exiting releases the single-instance listener");
                } finally { Directory.Delete(directory, true); }
            }
            Console.WriteLine("PASS: exclusive listener, Unicode file handoff, restore from tray, and restart after exit.");
            return 0;
        } catch (Exception error) { Console.Error.WriteLine(error); return 1; }
    }

    static void Send(string arguments, Task listener, Func<bool> received) {
        using (var child = Process.Start(new ProcessStartInfo(Application.ExecutablePath, arguments) { UseShellExecute = false, CreateNoWindow = true })) {
            var timeout = Stopwatch.StartNew();
            while (timeout.ElapsedMilliseconds < 8000) {
                Application.DoEvents();
                if (listener.IsFaulted) throw listener.Exception;
                if (child.HasExited) {
                    Check(child.ExitCode == 0, "The secondary process delivered its request");
                    if (received()) return;
                }
                Thread.Sleep(10);
            }
            if (!child.HasExited) child.Kill();
            throw new TimeoutException("The original window did not handle the launch request");
        }
    }

    static void Check(bool result, string message) { if (!result) throw new Exception(message); }
}
