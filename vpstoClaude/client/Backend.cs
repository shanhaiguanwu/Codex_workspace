using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.IO.Pipes;
using System.Linq;
using System.Net;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Threading;

namespace VpsClient
{
    // The service owns both the transport and the WFP exception worker. Starting suspended
    // keeps either child from changing network state before joining the kill-on-close job.
    sealed class RuntimeJob : IDisposable
    {
        [StructLayout(LayoutKind.Sequential)]
        struct Limits
        {
            public long PerProcess, PerJob;
            public uint Flags;
            public UIntPtr MinWorkingSet, MaxWorkingSet;
            public uint ProcessLimit;
            public UIntPtr Affinity;
            public uint Priority, Scheduling;
            public ulong ReadOps, WriteOps, OtherOps, ReadBytes, WriteBytes, OtherBytes;
            public UIntPtr ProcessMemory, JobMemory, PeakProcess, PeakJob;
        }
        [StructLayout(LayoutKind.Sequential)]
        struct Startup
        {
            public uint Size;
            public IntPtr Reserved, Desktop, Title;
            public uint X, Y, Width, Height, CountX, CountY, Fill, Flags;
            public ushort Show, ReservedSize;
            public IntPtr Reserved2, Input, Output, Error;
        }
        [StructLayout(LayoutKind.Sequential)]
        struct Child
        {
            public IntPtr Process, Thread;
            public int Pid, Tid;
        }
        [DllImport("kernel32.dll", SetLastError = true)]
        static extern IntPtr CreateJobObject(IntPtr attributes, IntPtr name);
        [DllImport("kernel32.dll", SetLastError = true)]
        static extern bool SetInformationJobObject(IntPtr job, int kind, ref Limits info, int length);
        [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
        static extern bool CreateProcess(string path, StringBuilder command, IntPtr processAttributes, IntPtr threadAttributes,
            bool inherit, uint flags, IntPtr environment, string directory, ref Startup startup, out Child child);
        [DllImport("kernel32.dll", SetLastError = true)]
        static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
        [DllImport("kernel32.dll", SetLastError = true)]
        static extern uint ResumeThread(IntPtr thread);
        [DllImport("kernel32.dll")] static extern bool TerminateProcess(IntPtr process, uint code);
        [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr handle);

        IntPtr job;
        public RuntimeJob()
        {
            job = CreateJobObject(IntPtr.Zero, IntPtr.Zero);
            var limits = new Limits { Flags = 0x2000 };
            if (job == IntPtr.Zero || !SetInformationJobObject(job, 9, ref limits, Marshal.SizeOf(typeof(Limits))))
            {
                Dispose();
                throw new StageError("transport-job");
            }
        }
        public Process Start(string path, string arguments)
        {
            var startup = new Startup { Size = (uint)Marshal.SizeOf(typeof(Startup)) };
            Child child;
            if (!CreateProcess(path, new StringBuilder(WindowsBackend.Quote(path) + " " + arguments),
                    IntPtr.Zero, IntPtr.Zero, false, 0x08000004, IntPtr.Zero, Path.GetDirectoryName(path), ref startup, out child))
                throw new StageError("transport-start");
            try
            {
                if (!AssignProcessToJobObject(job, child.Process) || ResumeThread(child.Thread) == UInt32.MaxValue)
                {
                    TerminateProcess(child.Process, 1);
                    throw new StageError("transport-job");
                }
                return Process.GetProcessById(child.Pid);
            }
            finally { CloseHandle(child.Thread); CloseHandle(child.Process); }
        }
        public void Dispose()
        {
            if (job == IntPtr.Zero) return;
            CloseHandle(job);
            job = IntPtr.Zero;
        }
    }

    public sealed class WindowsBackend : IBackend
    {
        readonly string data, directory, helper, powershell;
        const string wgPipe = @"ProtectedPrefix\Administrators\WireGuard\vpstom0";
        RuntimeJob job;
        Process transport, exceptions;
        Profile loaded;
        long startedAt;

        public WindowsBackend(string data, string directory)
        {
            this.data = data;
            this.directory = directory;
            helper = Path.Combine(directory, "m0-lock.exe");
            powershell = Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe");
        }

        public static string Quote(string text) { return "\"" + text + "\""; }

        internal static string Run(string path, string arguments, string stage, CancellationToken stop, int seconds = 8)
        {
            var start = new ProcessStartInfo(path, arguments) {
                UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true
            };
            stop.ThrowIfCancellationRequested();
            using (var process = Process.Start(start))
            {
                var output = process.StandardOutput.ReadToEndAsync();
                var error = process.StandardError.ReadToEndAsync();
                var watch = Stopwatch.StartNew();
                try
                {
                    while (!process.WaitForExit(100))
                    {
                        stop.ThrowIfCancellationRequested();
                        if (watch.Elapsed.TotalSeconds >= seconds) throw new StageError(stage);
                    }
                    stop.ThrowIfCancellationRequested();
                    if (process.ExitCode != 0) throw new StageError(stage);
                    return output.GetAwaiter().GetResult().Trim();
                }
                finally
                {
                    if (!process.HasExited) { process.Kill(); process.WaitForExit(1000); }
                    if (error.IsFaulted) GC.KeepAlive(error.Exception);
                }
            }
        }

        string RuleState(CancellationToken stop)
        {
            return Run(helper, "client-state", "policy-readback", stop);
        }

        public string Policy()
        {
            try
            {
                switch (RuleState(CancellationToken.None).Split(' ')[0])
                {
                    case "1": return "absent";
                    case "2": return "present";
                    case "3": return "incomplete";
                    case "4": return "recovery-pending";
                    default: return "unknown";
                }
            }
            catch { return "unknown"; }
        }

        public void Lock() { Run(helper, "client-lock", "policy-lock", CancellationToken.None); }
        public void Recover() { Run(helper, "client-recover", "policy-recover", CancellationToken.None); }

        static string Hex(byte[] key) { return BitConverter.ToString(key).Replace("-", "").ToLowerInvariant(); }

        static Dictionary<string, string> WireGuard(string request, CancellationToken stop)
        {
            using (var pipe = new NamedPipeClientStream(".", wgPipe, PipeDirection.InOut, PipeOptions.Asynchronous,
                       TokenImpersonationLevel.Identification))
            {
                pipe.Connect(1200);
                using (var writer = new StreamWriter(pipe, Encoding.ASCII, 1024, true))
                using (var reader = new StreamReader(pipe, Encoding.ASCII, false, 1024, true))
                {
                    writer.Write(request);
                    writer.Flush();
                    var result = new Dictionary<string, string>();
                    for (var index = 0; index < 40; index++)
                    {
                        var pending = reader.ReadLineAsync();
                        if (!pending.Wait(1200, stop)) throw new StageError("wireguard-uapi");
                        string line = pending.Result;
                        if (line == "") break;
                        if (line == null || line.Length > 256) throw new StageError("wireguard-uapi");
                        var fields = line.Split(new[] { '=' }, 2);
                        if (fields.Length == 2 && (fields[0] == "errno" || fields[0] == "public_key" ||
                            fields[0] == "last_handshake_time_sec" || fields[0] == "endpoint"))
                            result[fields[0]] = fields[1];
                    }
                    if (!result.ContainsKey("errno") || result["errno"] != "0") throw new StageError("wireguard-uapi");
                    return result;
                }
            }
        }

        string Setup(string mode, Profile profile, CancellationToken stop)
        {
            return Run(powershell, "-NoProfile -NonInteractive -ExecutionPolicy RemoteSigned -File " +
                Quote(Path.Combine(directory, "adapter.ps1")) + " " + mode + " " + profile.Endpoint + " " +
                profile.Address4 + " " + profile.Dns + " " + (profile.Dual ? profile.Address6 : "-"), "adapter-" + mode, stop, 35);
        }

        public void Connect(CancellationToken stop)
        {
            if (Policy() != "present") throw new StageError("policy-readback");
            StoredProfile configuration;
            try
            {
                configuration = Files.Read<StoredProfile>(Path.Combine(data, "configuration.json"));
                loaded = configuration.Profile;
                loaded.Validate();
            }
            catch (Exception) { throw new StageError("profile"); }
            byte[] key;
            try { key = ProtectedData.Unprotect(configuration.ProtectedKey, null, DataProtectionScope.LocalMachine); }
            catch (Exception) { throw new StageError("key"); }
            try
            {
                if (key.Length != 32) throw new StageError("key");
                job = new RuntimeJob();
                transport = job.Start(Path.Combine(directory, "wireguard-go.exe"), "vpstom0");
                string adapter = Setup("configure", loaded, stop);
                Guid guid;
                if (!Guid.TryParseExact(adapter, "B", out guid)) throw new StageError("adapter-identity");
                exceptions = job.Start(helper, String.Format(CultureInfo.InvariantCulture,
                    "client-allow {0} {1} {2} {3} {4:B} {5}", transport.Id, loaded.Endpoint, loaded.RemotePort,
                    loaded.LocalPort, guid, loaded.Dual ? "dual" : "ipv4"));
                var clock = Stopwatch.StartNew();
                while (RuleState(stop) != "2 2")
                {
                    if (exceptions.HasExited || clock.Elapsed.TotalSeconds >= 5) throw new StageError("policy-exceptions");
                    if (stop.WaitHandle.WaitOne(100)) stop.ThrowIfCancellationRequested();
                }
                string peer = Hex(Profile.Key(loaded.PeerPublicKey));
                startedAt = DateTimeOffset.UtcNow.ToUnixTimeSeconds();
                WireGuard(String.Format(CultureInfo.InvariantCulture,
                    "set=1\nprivate_key={0}\nlisten_port={1}\nreplace_peers=true\npublic_key={2}\nendpoint={3}:{4}\npersistent_keepalive_interval=5\nallowed_ip=0.0.0.0/0\n{5}\n",
                    Hex(key), loaded.LocalPort, peer, loaded.Endpoint, loaded.RemotePort,
                    loaded.Dual ? "allowed_ip=::/0\n" : ""), stop);
            }
            finally { Array.Clear(key, 0, key.Length); }
        }

        void CheckExit(string url, string[] allowed, bool v6, CancellationToken stop)
        {
            string response = Run(Path.Combine(Environment.SystemDirectory, "curl.exe"),
                "--disable --noproxy * --proto =https --max-time 5 --max-filesize 128 --fail --silent " +
                (v6 ? "--ipv6 " : "--ipv4 ") + "-- " + Quote(new Uri(url).AbsoluteUri), "exit-probe", stop);
            IPAddress value;
            if (response.Length > 128 || !IPAddress.TryParse(response, out value) ||
                value.AddressFamily != (v6 ? AddressFamily.InterNetworkV6 : AddressFamily.InterNetwork) ||
                !allowed.Contains(value.ToString())) throw new StageError("exit-mismatch");
        }

        public void Verify(CancellationToken stop)
        {
            if (transport == null || transport.HasExited || exceptions.HasExited || RuleState(stop) != "2 2")
                throw new StageError("transport-down");
            Setup("verify", loaded, stop);
            CheckExit(loaded.Probe4, loaded.Exit4, false, stop);
            if (loaded.Dual) CheckExit(loaded.Probe6, loaded.Exit6, true, stop);
            var wire = WireGuard("get=1\n\n", stop);
            string handshake, peer, endpoint;
            long timestamp;
            if (!wire.TryGetValue("public_key", out peer) || peer != Hex(Profile.Key(loaded.PeerPublicKey)) ||
                !wire.TryGetValue("endpoint", out endpoint) || endpoint != loaded.Endpoint + ":" + loaded.RemotePort.ToString(CultureInfo.InvariantCulture) ||
                !wire.TryGetValue("last_handshake_time_sec", out handshake) || !Int64.TryParse(handshake, out timestamp) ||
                timestamp < startedAt || timestamp > DateTimeOffset.UtcNow.ToUnixTimeSeconds() ||
                timestamp < DateTimeOffset.UtcNow.ToUnixTimeSeconds() - 180)
                throw new StageError("handshake");
        }

        public void Disconnect()
        {
            if (job != null) job.Dispose();
            job = null;
            if (exceptions != null) { exceptions.WaitForExit(3500); exceptions.Dispose(); }
            if (transport != null) { transport.WaitForExit(3500); transport.Dispose(); }
            transport = exceptions = null;
            loaded = null;
        }
    }
}
