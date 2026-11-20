using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Security;
using System.Security.Cryptography;
using System.Security.Principal;
using System.ServiceProcess;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using Microsoft.Win32;

namespace VpsClient
{
    sealed class ConfigurationWindow : Window
    {
        const string ServiceName = "vpstoClaudeClient";
        static readonly string InstallRoot = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "vpstoClaude");
        static readonly string Data = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData), "vpstoClaude");
        readonly Dictionary<string, TextBox> fields = new Dictionary<string, TextBox>();
        readonly PasswordBox key = new PasswordBox { MaxLength = 64, MinHeight = 26, VerticalContentAlignment = VerticalAlignment.Center };
        readonly TextBlock result = new TextBlock { TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 8, 0, 8) };
        readonly Expander ipv6 = new Expander { Header = "IPv6 双栈（可选）", Margin = new Thickness(0, 16, 0, 0) };
        readonly Action<Profile, SecureString> save;

        internal ConfigurationWindow(Profile profile, bool hasKey, Action<Profile, SecureString> save)
        {
            this.save = save;
            profile = profile ?? new Profile { RemotePort = 51820, LocalPort = 51821 };
            Title = "VPS 连接配置";
            Width = 610;
            Height = Math.Min(770, SystemParameters.WorkArea.Height * .9);
            MinWidth = 430;
            MinHeight = 390;
            UseLayoutRounding = true;
            WindowStartupLocation = WindowStartupLocation.CenterOwner;
            SetResourceReference(BackgroundProperty, SystemColors.WindowBrushKey);
            SetResourceReference(ForegroundProperty, SystemColors.WindowTextBrushKey);

            var layout = new DockPanel { Margin = new Thickness(24) };
            var footer = new StackPanel();
            AutomationProperties.SetLiveSetting(result, AutomationLiveSetting.Polite);
            footer.Children.Add(result);
            var buttons = new WrapPanel { HorizontalAlignment = HorizontalAlignment.Right };
            var validate = new Button { Content = "校验参数", IsDefault = true };
            var saveButton = new Button { Content = "保存配置", IsEnabled = save != null };
            var close = new Button { Content = "关闭", IsCancel = true };
            foreach (var button in new[] { validate, saveButton, close })
            {
                button.Padding = new Thickness(12, 6, 12, 6);
                button.Margin = new Thickness(8, 0, 0, 0);
                buttons.Children.Add(button);
            }
            footer.Children.Add(buttons);
            DockPanel.SetDock(footer, Dock.Bottom);
            layout.Children.Add(footer);

            var form = new StackPanel { Margin = new Thickness(0, 0, 12, 8) };
            layout.Children.Add(new ScrollViewer { Content = form, VerticalScrollBarVisibility = ScrollBarVisibility.Auto });
            form.Children.Add(new TextBlock { Text = Title, FontSize = 24, FontWeight = FontWeights.SemiBold });
            form.Children.Add(Note(save == null ? "可填写并校验连接参数。保存需要在专用测试机打开已安装的客户端。" :
                "保存前请停止控制服务并确认保护已解除。保存配置不会启动连接。"));

            AddSection(form, "WireGuard 对端");
            AddField(form, "Endpoint", "VPS 公网 IPv4", profile.Endpoint, "点分十进制 IPv4");
            AddField(form, "RemotePort", "VPS UDP 端口", PortText(profile.RemotePort), "1–65535");
            AddField(form, "PeerPublicKey", "VPS 公钥", profile.PeerPublicKey, "WireGuard Base64 公钥");
            AddSection(form, "本机隧道");
            AddField(form, "LocalPort", "本机 UDP 端口", PortText(profile.LocalPort), "1–65535");
            AddField(form, "Address4", "隧道 IPv4", profile.Address4, "填写地址，无需 CIDR 前缀");
            AddField(form, "Dns", "隧道 DNS", profile.Dns, "隧道内 DNS 服务器的 IPv4");
            AddSection(form, "出口校验");
            form.Children.Add(Note("探针使用独立 HTTPS 地址，返回单个纯文本公网 IP。多个预期出口用逗号分隔。"));
            AddField(form, "Probe4", "IPv4 探针 URL", profile.Probe4, "HTTPS 地址，不含查询参数或账号凭据");
            AddField(form, "Exit4", "预期 IPv4 出口", Join(profile.Exit4), "1–16 个 IPv4 地址");
            var optional = new StackPanel { Margin = new Thickness(0, 5, 0, 0) };
            optional.Children.Add(Note("启用双栈时填写下面三项。仅使用 IPv4 时可全部留空。"));
            AddField(optional, "Address6", "隧道 IPv6", profile.Address6, "填写地址，无需 CIDR 前缀");
            AddField(optional, "Probe6", "IPv6 探针 URL", profile.Probe6, "独立 HTTPS 地址");
            AddField(optional, "Exit6", "预期 IPv6 出口", Join(profile.Exit6), "1–16 个 IPv6 地址");
            ipv6.Content = optional;
            ipv6.IsExpanded = !String.IsNullOrEmpty(profile.Address6) || !String.IsNullOrEmpty(profile.Probe6) || Join(profile.Exit6) != "";
            form.Children.Add(ipv6);

            AddSection(form, "Windows 客户端私钥");
            form.Children.Add(Note(save == null ? "在专用测试机的管理员配置窗口录入私钥。" :
                hasKey ? "留空保留已保存的私钥。输入新私钥可替换。" : "首次保存需录入本机的 WireGuard Base64 私钥。"));
            key.IsEnabled = save != null;
            AddRow(form, "客户端私钥", key, "输入本机私钥，内容掩码显示");
            Content = layout;
            Loaded += (_, args) => fields["Endpoint"].Focus();
            Closed += (_, args) => key.Clear();
            validate.Click += (_, args) => Submit(false);
            saveButton.Click += (_, args) => Submit(true);
        }

        static TextBlock Note(string text)
        {
            return new TextBlock { Text = text, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 5, 0, 5) };
        }

        static void AddSection(Panel panel, string text)
        {
            panel.Children.Add(new TextBlock { Text = text, FontWeight = FontWeights.SemiBold,
                FontSize = 16, Margin = new Thickness(0, 16, 0, 5) });
        }

        void AddField(Panel panel, string name, string label, string value, string help)
        {
            var input = new TextBox { Text = value ?? "", MaxLength = 1024, MinHeight = 26, VerticalContentAlignment = VerticalAlignment.Center };
            fields.Add(name, input);
            AddRow(panel, label, input, help);
        }

        static void AddRow(Panel panel, string label, Control input, string help)
        {
            var row = new Grid { Margin = new Thickness(0, 3, 0, 3) };
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(124) });
            row.ColumnDefinitions.Add(new ColumnDefinition());
            var caption = new Label { Content = label, Target = input, Padding = new Thickness(0, 3, 5, 3),
                VerticalAlignment = VerticalAlignment.Center };
            AutomationProperties.SetLabeledBy(input, caption);
            AutomationProperties.SetHelpText(input, help);
            row.Children.Add(caption);
            Grid.SetColumn(input, 1);
            row.Children.Add(input);
            panel.Children.Add(row);
        }

        static string Join(string[] addresses) { return addresses == null ? "" : String.Join(", ", addresses); }
        static string PortText(int port) { return port.ToString(CultureInfo.InvariantCulture); }
        string TextOf(string field) { return fields[field].Text.Trim(); }
        int Port(string field)
        {
            int number;
            return Int32.TryParse(TextOf(field), NumberStyles.None, CultureInfo.InvariantCulture, out number) ? number : 0;
        }
        string[] Exits(string field)
        {
            return TextOf(field).Split(new[] { ',', '，', ' ', '\t', '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries);
        }

        Profile ReadForm()
        {
            var profile = new Profile { Version = 1, Endpoint = TextOf("Endpoint"), RemotePort = Port("RemotePort"),
                LocalPort = Port("LocalPort"), PeerPublicKey = TextOf("PeerPublicKey"), Address4 = TextOf("Address4"),
                Address6 = TextOf("Address6"), Dns = TextOf("Dns"), Probe4 = TextOf("Probe4"), Probe6 = TextOf("Probe6"),
                Exit4 = Exits("Exit4"), Exit6 = Exits("Exit6") };
            profile.Validate();
            return profile;
        }

        void Submit(bool persist)
        {
            Profile profile;
            try { profile = ReadForm(); }
            catch (Exception error)
            {
                if (!(error is InvalidDataException) && !(error is FormatException)) throw;
                var field = error.Data["Field"] as string;
                result.Text = FieldError(field, error.Message);
                if (field != null && fields.ContainsKey(field))
                {
                    if (field.EndsWith("6", StringComparison.Ordinal)) ipv6.IsExpanded = true;
                    fields[field].BringIntoView();
                    fields[field].Focus();
                }
                return;
            }
            if (!persist)
            {
                result.Text = "参数格式校验通过。连接后才会验证握手和公网出口。";
                return;
            }
            if (save == null) return;
            try
            {
                using (var secret = key.SecurePassword) save(profile, secret);
                result.Text = "配置已保存。";
            }
            catch (FormatException) { result.Text = "请输入有效的 32 字节 WireGuard Base64 私钥。"; key.Focus(); }
            catch (CryptographicException) { result.Text = "无法读取或加密私钥。请重新录入客户端私钥。"; key.Focus(); }
            catch (InvalidOperationException error) { result.Text = error.Message; }
            catch (Exception) { result.Text = "无法保存配置。请检查管理员权限和配置目录。"; }
            finally { key.Clear(); }
        }

        static string FieldError(string field, string code)
        {
            switch (field)
            {
                case "Endpoint": return "请输入有效的 VPS 公网 IPv4。";
                case "RemotePort": return "VPS UDP 端口应为 1–65535 的整数。";
                case "LocalPort": return "本机 UDP 端口应为 1–65535 的整数。";
                case "PeerPublicKey": return "请输入有效的 32 字节 WireGuard Base64 公钥。";
                case "Address4": return "请输入有效的隧道 IPv4，并确保它与 VPS 入口地址不同。";
                case "Dns": return "请输入有效的隧道 DNS IPv4，并确保它与 VPS 入口及客户端隧道地址不同。";
                case "Probe4": return "请输入有效的 IPv4 HTTPS 探针 URL，去掉查询参数、片段和账号凭据。";
                case "Exit4": return "请输入 1–16 个有效的预期 IPv4 出口。";
                case "Address6": return code == "unexpected-ipv6-configuration" ?
                    "已填写 IPv6 探针或出口。请补上隧道 IPv6，或清空全部 IPv6 参数。" : "请输入有效的隧道 IPv6。";
                case "Probe6": return "请输入有效的 IPv6 HTTPS 探针 URL，去掉查询参数、片段和账号凭据。";
                case "Exit6": return "请输入 1–16 个有效的预期 IPv6 出口。";
                default: return "请检查连接参数。";
            }
        }

        internal static bool IsInstalledLocation(string directory)
        {
            var item = new DirectoryInfo(directory);
            return item.Parent != null && String.Equals(item.Parent.FullName, InstallRoot, StringComparison.OrdinalIgnoreCase) &&
                Regex.IsMatch(item.Name, @"\A[0-9]+\.[0-9]+\.[0-9]+\z");
        }

        internal static bool IsAdministrator()
        {
            using (var identity = WindowsIdentity.GetCurrent())
                return new WindowsPrincipal(identity).IsInRole(WindowsBuiltInRole.Administrator);
        }

        static void ConfirmInstalled(string directory)
        {
            if (!IsInstalledLocation(directory) || !IsAdministrator() ||
                IsReparsePoint(InstallRoot) || IsReparsePoint(directory) || IsReparsePoint(Data))
                throw new InvalidOperationException("请从专用测试机上已安装的版本打开管理员配置窗口。");
            using (var entry = Registry.LocalMachine.OpenSubKey(@"SYSTEM\CurrentControlSet\Services\" + ServiceName))
            {
                var binary = entry == null ? null : entry.GetValue("ImagePath") as string;
                if (!String.Equals(binary, WindowsBackend.Quote(Path.Combine(directory, "vps-service.exe")), StringComparison.OrdinalIgnoreCase))
                    throw new InvalidOperationException("请从当前登记给控制服务的客户端版本打开配置。");
            }
        }

        static bool IsReparsePoint(string path)
        {
            return (File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0;
        }

        static void VerifySafeToSave(string directory)
        {
            ConfirmInstalled(directory);
            using (var service = new ServiceController(ServiceName))
            {
                if (service.Status != ServiceControllerStatus.Stopped)
                    throw new InvalidOperationException("请先停止控制服务，再保存配置。");
                string policy;
                try { policy = WindowsBackend.Run(Path.Combine(directory, "m0-lock.exe"), "status", "policy-readback", CancellationToken.None); }
                catch (StageError) { policy = ""; }
                if (!policy.EndsWith(" M0-policy-absent", StringComparison.Ordinal))
                    throw new InvalidOperationException("无法确认保护已解除。请在专用测试机确认状态后重试。");
                service.Refresh();
                if (service.Status != ServiceControllerStatus.Stopped)
                    throw new InvalidOperationException("控制服务已启动。请停止后再保存。");
            }
        }

        internal static ConfigurationWindow OpenInstalled(string directory)
        {
            ConfirmInstalled(directory);
            var configuration = new Configuration(Path.Combine(Data, "configuration.json"));
            return new ConfigurationWindow(configuration.Profile, configuration.HasKey,
                (profile, secret) => configuration.Save(profile, secret, () => VerifySafeToSave(directory)));
        }
    }
}
