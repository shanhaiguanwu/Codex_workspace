using System;
using System.Diagnostics;
using System.IO;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;
using Microsoft.Win32;

namespace VpsClient
{
    sealed class Desktop : Window
    {
        readonly TextBlock heading = new TextBlock { FontSize = 25, FontWeight = FontWeights.SemiBold };
        readonly TextBlock details = new TextBlock { FontSize = 14, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 10, 0, 20) };
        readonly Button enable = new Button { Content = "启用保护" }, connect = new Button { Content = "连接" },
                        disconnect = new Button { Content = "断开" }, recover = new Button { Content = "解除保护" },
                        export = new Button { Content = "导出 MyIP 诊断" },
                        configuration = new Button { Content = "VPS 连接配置" };
        readonly DispatcherTimer timer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(1) };
        Snapshot state;
        bool polling, exporting, closed;

        public Desktop()
        {
            Title = "vpstoClaude";
            Width = 550;
            SizeToContent = SizeToContent.Height;
            ResizeMode = ResizeMode.CanMinimize;
            WindowStartupLocation = WindowStartupLocation.CenterScreen;
            UseLayoutRounding = true;
            SetResourceReference(BackgroundProperty, SystemColors.WindowBrushKey);
            SetResourceReference(ForegroundProperty, SystemColors.WindowTextBrushKey);
            var panel = new StackPanel { Margin = new Thickness(24) };
            panel.Children.Add(heading);
            panel.Children.Add(details);
            var actions = new WrapPanel();
            foreach (var button in new[] { configuration, enable, connect, disconnect, recover, export })
            {
                button.Padding = new Thickness(10, 6, 10, 6);
                button.Margin = new Thickness(0, 0, 8, 8);
                actions.Children.Add(button);
            }
            panel.Children.Add(actions);
            Content = panel;
            configuration.Click += (_, args) => OpenConfiguration();
            enable.Click += (_, args) => Act("lock", "启用后，普通网络直连会被阻断，远程管理可能中断。继续？");
            connect.Click += (_, args) => Act("connect", null);
            disconnect.Click += (_, args) => Act("disconnect", null);
            recover.Click += (_, args) => Act("recover", "解除后，应用可经本机网络直接访问互联网。继续？");
            export.Click += async (_, args) => await Export();
            timer.Tick += Tick;
            Loaded += (sender, args) => { timer.Start(); Tick(sender, args); };
            Closed += (_, args) => { closed = true; timer.Stop(); };
            Present(null);
        }

        async void Tick(object sender, EventArgs args)
        {
            if (polling) return;
            polling = true;
            try
            {
                var next = await Task.Run(() => Protocol.Send("status"));
                if (!closed) Present(next);
            }
            finally { polling = false; }
        }

        void Present(Snapshot snapshot)
        {
            state = snapshot;
            bool live = snapshot != null && snapshot.Revision != null;
            bool locked = live && snapshot.Policy == "present";
            bool pending = live && (snapshot.Policy == "recovery-pending" || snapshot.Error == "recovery-pending");
            if (!live)
            {
                heading.Text = "保护状态未知";
                details.Text = snapshot == null ? "无法获取控制服务状态。" : "状态记录无法读取。请使用本机离线恢复。";
            }
            else if (pending)
            {
                heading.Text = "等待本地恢复";
                details.Text = "确认后可再次执行解除保护。";
            }
            else if (!locked)
            {
                heading.Text = snapshot.Policy == "absent" && !snapshot.Protect ? "保护未启用" : "保护状态无法确认";
                details.Text = snapshot.Policy == "absent" ? "应用可能使用本机网络直连。" : "无法确认完整的过滤策略。";
            }
            else if (!String.IsNullOrEmpty(snapshot.VerifiedAt))
            {
                heading.Text = "VPS 出口已验证";
                DateTimeOffset time;
                details.Text = DateTimeOffset.TryParse(snapshot.VerifiedAt, out time)
                    ? "已读到锁定规则。最近验证 " + time.ToLocalTime().ToString("HH:mm:ss") + "。"
                    : "已读到锁定规则。";
            }
            else
            {
                heading.Text = "已读到锁定规则";
                details.Text = snapshot.Tunnel == "connecting" ? "正在连接并验证 VPS 出口。" : "VPS 出口未验证。";
            }
            if (live && !String.IsNullOrEmpty(snapshot.Error) && !pending)
                details.Text += "\n" + Explain(snapshot.Error);
            if (live && snapshot.CompatibilityWarning)
                details.Text += "\n检测到其他虚拟网卡或 VPN，保护覆盖范围待验证。";
            enable.IsEnabled = live && !pending && snapshot.Policy == "absent" && !snapshot.Protect;
            connect.IsEnabled = locked && !pending && snapshot.Protect && snapshot.Tunnel == "down";
            disconnect.IsEnabled = locked && !pending && snapshot.ConnectRequested;
            recover.IsEnabled = live && (pending || locked || snapshot.Protect || snapshot.Policy == "incomplete");
            export.IsEnabled = live && !exporting && (snapshot.Policy == "absent" && !snapshot.Protect ||
                locked && !String.IsNullOrEmpty(snapshot.VerifiedAt));
        }

        static string Explain(string result)
        {
            switch (result)
            {
                case "stale": return "状态已更新，请重新查看后操作。";
                case "denied": return "需要本机控制台上的提升管理员身份。";
                case "busy": return "控制服务仍在处理另一项操作。";
                case "profile": return "VPS 配置不可读或无效。";
                case "key": return "客户端测试私钥无法读取。";
                case "handshake": return "未观察到该对端的新握手。";
                case "exit-probe": return "独立出口探针无法完成。";
                case "exit-mismatch": return "观测到的出口与已登记的 VPS 出口不同。";
                case "transport-down": return "隧道进程或会话规则已失效。";
                case "adapter-configure": case "adapter-verify": return "隧道地址、路由或 DNS 配置无法确认。";
                case "lock-first": return "请先启用保护。";
                case "journal": return "状态记录无法写入。";
                default: return "操作或验证阶段：" + result;
            }
        }

        void Act(string command, string confirmation)
        {
            if (state == null || state.Revision == null) return;
            var revision = state.Revision;
            if (confirmation != null && MessageBox.Show(this, confirmation, Title, MessageBoxButton.YesNo,
                MessageBoxImage.Warning, MessageBoxResult.No) != MessageBoxResult.Yes) return;
            try
            {
                string self = Process.GetCurrentProcess().MainModule.FileName;
                using (Process.Start(new ProcessStartInfo(self, "--operation " + command + " " + Guid.NewGuid().ToString("N") + " " + revision)
                    { UseShellExecute = true, Verb = "runas" })) {}
            }
            catch (System.ComponentModel.Win32Exception error)
            {
                if (error.NativeErrorCode != 1223) MessageBox.Show(this, "无法启动管理员操作。", Title);
            }
        }

        void OpenConfiguration()
        {
            string directory = AppDomain.CurrentDomain.BaseDirectory;
            try
            {
                if (ConfigurationWindow.IsInstalledLocation(directory))
                {
                    if (ConfigurationWindow.IsAdministrator())
                    {
                        var editor = ConfigurationWindow.OpenInstalled(directory);
                        editor.Owner = this;
                        editor.ShowDialog();
                        return;
                    }
                    string self = Process.GetCurrentProcess().MainModule.FileName;
                    using (Process.Start(new ProcessStartInfo(self, "--configure") { UseShellExecute = true, Verb = "runas" })) {}
                    return;
                }
            }
            catch (System.ComponentModel.Win32Exception error)
            {
                if (error.NativeErrorCode != 1223) MessageBox.Show(this, "无法打开管理员配置窗口。", Title);
            }
            catch (Exception)
            {
                MessageBox.Show(this, "无法读取已安装的配置。请从当前安装版本打开。", Title);
            }
            new ConfigurationWindow(null, false, null) { Owner = this }.ShowDialog();
        }

        async Task Export()
        {
            if (!export.IsEnabled || state == null) return;
            var before = state;
            string source = before.Policy == "absent" ? "normal" : "proxied";
            var target = new SaveFileDialog { Filter = "MyIP JSON|*.json", FileName = "claude-" + source + ".json",
                AddExtension = true, OverwritePrompt = true };
            if (target.ShowDialog(this) != true) return;
            if (File.Exists(target.FileName)) { MessageBox.Show(this, "请选择一个新文件名。", Title); return; }
            string temporary = Path.Combine(Path.GetTempPath(), Guid.NewGuid().ToString("N") + ".json");
            string probe = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "claude-probe.mjs");
            exporting = true;
            Present(state);
            try
            {
                var current = await Task.Run(() => {
                    var initial = Protocol.Send("status");
                    if (!SamePath(initial, before)) return null;
                    var info = new ProcessStartInfo("node.exe", WindowsBackend.Quote(probe) + " " + source +
                        " --out " + WindowsBackend.Quote(temporary)) { UseShellExecute = false, CreateNoWindow = true };
                    using (var process = Process.Start(info))
                    {
                        if (!process.WaitForExit(90000)) { process.Kill(); throw new IOException(); }
                        if (process.ExitCode != 0) throw new IOException();
                    }
                    return Protocol.Send("status");
                });
                if (!SamePath(current, before)) throw new IOException();
                File.Move(temporary, target.FileName);
                MessageBox.Show(this, "已导出。可在 MyIP 的 Claude 专项页手动导入。", Title);
            }
            catch (Exception) { if (!closed) MessageBox.Show(this, "未能导出。请检查 Node.js、网络状态和目标文件。", Title); }
            finally
            {
                File.Delete(temporary);
                exporting = false;
                if (!closed) Present(state);
            }
        }

        static bool SamePath(Snapshot current, Snapshot before)
        {
            return current != null && current.Revision == before.Revision && current.Policy == before.Policy &&
                current.Protect == before.Protect && current.Tunnel == before.Tunnel &&
                (before.Policy == "absent" || !String.IsNullOrEmpty(current.VerifiedAt));
        }

        [STAThread]
        public static void Main(string[] args)
        {
            if (args.Length == 1 && args[0] == "--configure")
            {
                try
                {
                    var editor = ConfigurationWindow.OpenInstalled(AppDomain.CurrentDomain.BaseDirectory);
                    editor.WindowStartupLocation = WindowStartupLocation.CenterScreen;
                    new Application().Run(editor);
                }
                catch (Exception)
                {
                    MessageBox.Show("无法打开管理员配置。请从当前安装版本启动，并检查受保护的配置目录。", "vpstoClaude");
                }
                return;
            }
            if (args.Length == 4 && args[0] == "--operation")
            {
                var reply = Protocol.Send(args[1], args[2], args[3]);
                if (reply == null || reply.Result != "accepted" && reply.Result != "ok")
                    MessageBox.Show(reply == null ? "无法获取控制服务状态。" : Explain(reply.Result), "vpstoClaude");
                return;
            }
            new Application().Run(new Desktop());
        }
    }
}
