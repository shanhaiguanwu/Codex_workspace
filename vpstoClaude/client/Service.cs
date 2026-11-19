using System;
using System.Diagnostics;
using System.IO;
using System.IO.Pipes;
using System.Net.NetworkInformation;
using System.Linq;
using System.Runtime.InteropServices;
using System.Runtime.Serialization.Json;
using System.Security.Principal;
using System.ServiceProcess;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.Win32.SafeHandles;

namespace VpsClient
{
    public static class Protocol
    {
        public const string Name = @"ProtectedPrefix\Administrators\vpstoClaude.Client.v1";
        public const PipeAccessRights Access = PipeAccessRights.ReadData | PipeAccessRights.WriteData |
                                               PipeAccessRights.ReadAttributes | PipeAccessRights.Synchronize;
        public static Snapshot Dispatch(Controller control, string raw, bool admin)
        {
            var fields = raw.Split(' ');
            if (fields.Length == 2 && fields[0] == "1" && fields[1] == "status") return control.Query();
            if (fields.Length != 4 || fields[0] != "1") return control.Query("invalid");
            return control.Execute(fields[1], fields[2], fields[3], admin);
        }

        public static Snapshot Send(string command, string id = null, string revision = null)
        {
            return SendTo(Name, command, id, revision);
        }

        internal static Snapshot SendTo(string name, string command, string id = null, string revision = null)
        {
            try
            {
                using (var pipe = new NamedPipeClientStream(".", name, Access, PipeOptions.Asynchronous,
                           TokenImpersonationLevel.Identification, HandleInheritability.None))
                {
                    pipe.Connect(300);
                    var message = Encoding.ASCII.GetBytes("1 " + command + (id == null ? "" : " " + id + " " + revision) + "\n");
                    var send = pipe.WriteAsync(message, 0, message.Length);
                    if (!send.Wait(500)) return null;
                    var receive = ReadBounded(pipe, 2048);
                    if (!receive.Wait(1800)) return null;
                    var ack = pipe.WriteAsync(new byte[] { 1 }, 0, 1);
                    if (!ack.Wait(500)) return null;
                    using (var json = new MemoryStream(Encoding.ASCII.GetBytes(receive.Result)))
                        return (Snapshot)new DataContractJsonSerializer(typeof(Snapshot)).ReadObject(json);
                }
            }
            catch (Exception) { return null; }
        }

        internal static async Task<string> ReadBounded(Stream stream, int max)
        {
            var buffer = new byte[max];
            for (int index = 0; index < buffer.Length; ++index)
            {
                if (await stream.ReadAsync(buffer, index, 1).ConfigureAwait(false) == 0) throw new EndOfStreamException();
                if (buffer[index] == '\n') return Encoding.ASCII.GetString(buffer, 0, index);
                if (buffer[index] < 32 || buffer[index] > 126) throw new InvalidDataException();
            }
            throw new InvalidDataException();
        }
    }

    sealed class ControlService : ServiceBase
    {
        const string ServiceIdentity = "vpstoClaudeClient";
        [StructLayout(LayoutKind.Sequential)]
        struct SecurityAttributes
        {
            public int Length;
            public IntPtr Descriptor;
            public int Inherit;
        }
        [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        static extern bool ConvertStringSecurityDescriptorToSecurityDescriptor(string sddl, int revision, out IntPtr descriptor, IntPtr size);
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        static extern SafePipeHandle CreateNamedPipe(string name, uint open, uint mode, uint instances, uint output,
            uint input, uint timeout, ref SecurityAttributes attributes);
        [DllImport("kernel32.dll")] static extern IntPtr LocalFree(IntPtr handle);
        [DllImport("kernel32.dll")] static extern uint WTSGetActiveConsoleSessionId();
        [DllImport("kernel32.dll")] static extern bool GetNamedPipeClientSessionId(SafePipeHandle handle, out uint session);

        readonly object gate = new object();
        readonly string data = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData), "vpstoClaude");
        Controller control;
        NamedPipeServerStream server;
        Task worker;
        Timer monitor;
        string network;
        volatile bool stopping;

        public ControlService() { ServiceName = ServiceIdentity; CanStop = CanShutdown = CanHandlePowerEvent = true; }
        internal static NamedPipeServerStream Open(string name, bool production)
        {
            IntPtr descriptor;
            if (!ConvertStringSecurityDescriptorToSecurityDescriptor(
                    production ? "D:P(A;;GA;;;SY)(A;;GA;;;BA)(A;;0x00100083;;;IU)" :
                    "D:P(A;;GA;;;SY)(A;;GA;;;BA)(A;;GA;;;OW)", 1, out descriptor, IntPtr.Zero))
                throw new IOException("pipe-acl");
            try
            {
                var security = new SecurityAttributes { Length = Marshal.SizeOf(typeof(SecurityAttributes)), Descriptor = descriptor };
                var handle = CreateNamedPipe(@"\\.\pipe\" + name, 0x40080003, 8, 1, 4096, 512, 0, ref security);
                if (handle.IsInvalid)
                {
                    handle.Dispose();
                    throw new IOException("pipe-open");
                }
                return new NamedPipeServerStream(PipeDirection.InOut, true, false, handle);
            }
            finally { LocalFree(descriptor); }
        }

        protected override void OnStart(string[] args)
        {
            if (!Directory.Exists(data)) throw new InvalidOperationException("missing provisioned data directory");
            control = new Controller(new WindowsBackend(data, AppDomain.CurrentDomain.BaseDirectory), Path.Combine(data, "intent.json"));
            server = Open(Protocol.Name, true);
            network = NetworkIdentity();
            control.Start();
            worker = Task.Run(() => Receive());
            monitor = new Timer(_ => Monitor(), null, 2500, 2500);
        }

        static string NetworkIdentity()
        {
            return String.Join("|", NetworkInterface.GetAllNetworkInterfaces()
                .Where(item => item.Name != "vpstom0" && item.NetworkInterfaceType != NetworkInterfaceType.Loopback)
                .Select(item => item.Id + item.OperationalStatus + String.Join(",", item.GetIPProperties().UnicastAddresses
                    .Select(address => address.Address.ToString()).OrderBy(address => address)) + String.Join(",",
                        item.GetIPProperties().GatewayAddresses.Select(address => address.Address.ToString()).OrderBy(address => address)))
                .OrderBy(item => item));
        }

        static bool HasOtherVirtualNetwork()
        {
            return NetworkInterface.GetAllNetworkInterfaces().Any(item => {
                if (item.Name == "vpstom0" || item.OperationalStatus != OperationalStatus.Up) return false;
                string label = (item.Name + " " + item.Description).ToLowerInvariant();
                return item.NetworkInterfaceType == NetworkInterfaceType.Tunnel ||
                    new[] { "vethernet", "hyper-v", "wsl", "docker", "vmware", "virtualbox", "tap-windows",
                            "wireguard", "wintun", "tailscale" }.Any(label.Contains);
            });
        }

        void Monitor()
        {
            if (stopping || !System.Threading.Monitor.TryEnter(gate)) return;
            try
            {
                if (stopping) return;
                var next = NetworkIdentity();
                control.SetCompatibilityWarning(HasOtherVirtualNetwork());
                if (next != network) { network = next; control.NetworkChanged(); }
                control.Poll();
            }
            catch (Exception) { control.NetworkChanged(); }
            finally { System.Threading.Monitor.Exit(gate); }
        }

        protected override bool OnPowerEvent(PowerBroadcastStatus powerStatus)
        {
            if (powerStatus == PowerBroadcastStatus.ResumeAutomatic || powerStatus == PowerBroadcastStatus.ResumeSuspend)
                control.NetworkChanged();
            return true;
        }

        static bool Admin(NamedPipeServerStream pipe)
        {
            uint session;
            if (!GetNamedPipeClientSessionId(pipe.SafePipeHandle, out session) || session == UInt32.MaxValue ||
                session != WTSGetActiveConsoleSessionId()) return false;
            bool authorized = false;
            pipe.RunAsClient(() => {
                using (var token = WindowsIdentity.GetCurrent(true))
                    if (token != null) authorized = new WindowsPrincipal(token).IsInRole(WindowsBuiltInRole.Administrator);
            });
            return authorized;
        }

        async Task Receive()
        {
            while (!stopping)
            {
                try
                {
                    await ServeOne(server, control, () => Admin(server)).ConfigureAwait(false);
                }
                catch (Exception) { if (stopping) return; }
                finally { try { if (server.IsConnected) server.Disconnect(); } catch (ObjectDisposedException) { } catch (IOException) { } }
            }
        }

        internal static async Task ServeOne(NamedPipeServerStream pipe, Controller control, Func<bool> authorized)
        {
            await pipe.WaitForConnectionAsync().ConfigureAwait(false);
            var read = Protocol.ReadBounded(pipe, 90);
            if (await Task.WhenAny(read, Task.Delay(500)).ConfigureAwait(false) != read) return;
            var raw = await read.ConfigureAwait(false);
            var response = Protocol.Dispatch(control, raw, raw != "1 status" && authorized());
            using (var json = new MemoryStream())
            {
                new DataContractJsonSerializer(typeof(Snapshot)).WriteObject(json, response);
                json.WriteByte((byte)'\n');
                var payload = json.ToArray();
                var write = pipe.WriteAsync(payload, 0, payload.Length);
                if (await Task.WhenAny(write, Task.Delay(500)).ConfigureAwait(false) != write) return;
                await write.ConfigureAwait(false);
                var ack = pipe.ReadAsync(new byte[1], 0, 1);
                await Task.WhenAny(ack, Task.Delay(300)).ConfigureAwait(false);
            }
        }

        protected override void OnStop()
        {
            stopping = true;
            if (monitor != null) monitor.Dispose();
            server.Dispose();
            RequestAdditionalTime(15000);
            worker.GetAwaiter().GetResult();
            lock (gate) { control.Dispose(); }
        }
        protected override void OnShutdown() { OnStop(); }

        public static void Main() { Run(new ControlService()); }
    }
}
