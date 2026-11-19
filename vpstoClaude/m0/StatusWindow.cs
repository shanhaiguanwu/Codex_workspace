using System;
using System.IO;
using System.IO.Pipes;
using System.Security.Principal;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Threading;

public static class StatusClient
{
    public const string ServicePipe = @"ProtectedPrefix\Administrators\vpstoClaude.M0.Status";

    public static async Task<byte[]> QueryAsync(string name)
    {
        try
        {
            const PipeAccessRights access = PipeAccessRights.ReadData | PipeAccessRights.WriteData |
                                            PipeAccessRights.ReadAttributes | PipeAccessRights.Synchronize;
            using (var pipe = new NamedPipeClientStream(".", name, access, PipeOptions.Asynchronous,
                       TokenImpersonationLevel.Identification, HandleInheritability.None))
            {
                await Task.Run(() => pipe.Connect(250)).ConfigureAwait(false);
                var read = ReadSnapshotAsync(pipe);
                if (await Task.WhenAny(read, Task.Delay(1000)).ConfigureAwait(false) != read)
                    return null;
                return await read.ConfigureAwait(false);
            }
        }
        catch (IOException) { return null; }
        catch (UnauthorizedAccessException) { return null; }
        catch (TimeoutException) { return null; }
    }

    private static async Task<byte[]> ReadSnapshotAsync(NamedPipeClientStream pipe)
    {
        try
        {
            var request = new byte[] { 1 };
            await pipe.WriteAsync(request, 0, request.Length).ConfigureAwait(false);
            var reply = new byte[5];
            int offset = 0;
            while (offset < reply.Length)
            {
                var count = await pipe.ReadAsync(reply, offset, reply.Length - offset).ConfigureAwait(false);
                if (count == 0) return null;
                offset += count;
            }
            if (reply[0] != 'M' || reply[1] != '0' || reply[2] != 1 || reply[3] > 4 || reply[4] > 2 ||
                (reply[3] == 0) != (reply[4] == 0)) return null;
            await pipe.WriteAsync(request, 0, request.Length).ConfigureAwait(false);
            return reply;
        }
        catch (IOException) { return null; }
        catch (ObjectDisposedException) { return null; }
    }
}

public sealed class StatusWindow : Window
{
    private readonly TextBlock heading = Text(24, true);
    private readonly TextBlock detail = Text(14);
    private readonly TextBlock transport = Text(14);
    private readonly TextBlock checkedAt = Text(13);
    private readonly DispatcherTimer timer = new DispatcherTimer();
    private readonly string pipe;
    private bool checking;
    private bool closed;

    public StatusWindow(string pipe)
    {
        this.pipe = pipe;
        Title = "vpstoClaude M0 网络状态";
        Width = 424;
        MinWidth = 340;
        SizeToContent = SizeToContent.Height;
        ResizeMode = ResizeMode.CanMinimize;
        WindowStartupLocation = WindowStartupLocation.CenterScreen;
        UseLayoutRounding = true;
        SetResourceReference(BackgroundProperty, SystemColors.WindowBrushKey);
        SetResourceReference(ForegroundProperty, SystemColors.WindowTextBrushKey);
        var body = new StackPanel { Margin = new Thickness(24) };
        detail.Margin = new Thickness(0, 8, 0, 0);
        transport.Margin = new Thickness(0, 18, 0, 0);
        checkedAt.Margin = new Thickness(0, 12, 0, 0);
        body.Children.Add(heading);
        body.Children.Add(detail);
        body.Children.Add(transport);
        body.Children.Add(checkedAt);
        Content = body;
        AutomationProperties.SetLiveSetting(heading, AutomationLiveSetting.Polite);
        heading.Text = "正在查询保护状态";

        timer.Interval = TimeSpan.FromSeconds(1);
        timer.Tick += Refresh;
        Loaded += (sender, args) => { timer.Start(); Refresh(sender, args); };
        Closed += (sender, args) => { closed = true; timer.Stop(); };
    }

    private static TextBlock Text(double size, bool emphasis = false)
    {
        return new TextBlock
        {
            FontSize = size,
            FontWeight = emphasis ? FontWeights.SemiBold : FontWeights.Normal,
            TextWrapping = TextWrapping.Wrap
        };
    }

    private async void Refresh(object sender, EventArgs args)
    {
        if (checking) return;
        checking = true;
        try
        {
            var snapshot = await StatusClient.QueryAsync(pipe);
            if (!closed) ShowSnapshot(snapshot);
        }
        finally { checking = false; }
    }

    private void ShowSnapshot(byte[] snapshot)
    {
        string title;
        switch (snapshot == null ? 0 : snapshot[3])
        {
            case 1:
                title = "M0 保护未启用";
                detail.Text = "未发现 M0 基础过滤策略。";
                break;
            case 2:
                title = "已读到锁定规则";
                detail.Text = "实际阻断和 VPS 出口仍待验证。";
                break;
            case 3:
                title = "M0 规则不完整";
                detail.Text = "当前保护状态无法确认。";
                break;
            case 4:
                title = "等待本地恢复";
                detail.Text = "请在本机由管理员完成离线恢复。";
                break;
            default:
                title = "保护状态未知";
                detail.Text = snapshot == null ? "无法获取控制服务状态。" : "控制服务在线，暂时无法读取过滤策略。";
                break;
        }
        if (heading.Text != title)
        {
            heading.Text = title;
            var peer = System.Windows.Automation.Peers.UIElementAutomationPeer.FromElement(heading);
            if (peer != null) peer.RaiseAutomationEvent(System.Windows.Automation.Peers.AutomationEvents.LiveRegionChanged);
        }
        switch (snapshot == null ? 0 : snapshot[4])
        {
            case 1: transport.Text = "隧道会话例外未加载"; break;
            case 2: transport.Text = "隧道会话例外已加载，握手待验证"; break;
            default: transport.Text = "隧道会话状态未知"; break;
        }
        checkedAt.Text = "最近查询  " + DateTime.Now.ToString("HH:mm:ss");
    }

    [STAThread]
    public static void Main()
    {
        new Application().Run(new StatusWindow(StatusClient.ServicePipe));
    }
}
