using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Sockets;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Threading;
using System.Threading.Tasks;

namespace VpsClient
{
    [DataContract]
    public sealed class Profile
    {
        [DataMember] public int Version;
        [DataMember] public string Endpoint, PeerPublicKey, Address4, Address6, Dns, Probe4, Probe6;
        [DataMember] public int RemotePort, LocalPort;
        [DataMember] public string[] Exit4, Exit6;
        public bool Dual { get { return !String.IsNullOrEmpty(Address6); } }

        public static IPAddress Address(string raw, AddressFamily family)
        {
            IPAddress address;
            if (!IPAddress.TryParse(raw, out address) || address.AddressFamily != family ||
                address.ToString() != raw || IPAddress.IsLoopback(address) ||
                address.Equals(IPAddress.Any) || address.Equals(IPAddress.IPv6Any) ||
                address.GetAddressBytes()[0] >= 224 && family == AddressFamily.InterNetwork ||
                family == AddressFamily.InterNetworkV6 && (address.IsIPv6Multicast || address.IsIPv6LinkLocal || address.IsIPv4MappedToIPv6))
                throw new InvalidDataException("invalid-address");
            return address;
        }

        public static byte[] Key(string raw)
        {
            var key = Convert.FromBase64String(raw);
            if (key.Length != 32 || key.All(value => value == 0)) throw new InvalidDataException("invalid-key");
            return key;
        }

        static void ValidateProbe(string raw)
        {
            Uri uri;
            if (String.IsNullOrWhiteSpace(raw) || raw.Length > 512 || !Uri.TryCreate(raw, UriKind.Absolute, out uri) ||
                uri.Scheme != "https" || uri.UserInfo != "" || uri.Fragment != "" || uri.Query != "" ||
                uri.AbsoluteUri.Any(value => value <= ' ' || value == '"' || value == '\\'))
                throw new InvalidDataException("invalid-probe");
        }

        public void Validate()
        {
            if (Version != 1) throw new InvalidDataException("invalid-profile");
            CheckField("RemotePort", () => ValidatePort(RemotePort));
            CheckField("LocalPort", () => ValidatePort(LocalPort));
            CheckField("Endpoint", () => Address(Endpoint, AddressFamily.InterNetwork));
            CheckField("Address4", () => {
                Address(Address4, AddressFamily.InterNetwork);
                if (Address4 == Endpoint) throw new InvalidDataException("invalid-tunnel-address");
            });
            CheckField("Dns", () => {
                Address(Dns, AddressFamily.InterNetwork);
                if (Dns == Endpoint || Dns == Address4) throw new InvalidDataException("invalid-tunnel-address");
            });
            CheckField("PeerPublicKey", () => Key(PeerPublicKey ?? ""));
            CheckField("Probe4", () => ValidateProbe(Probe4));
            CheckField("Exit4", () => ValidateExits(Exit4, AddressFamily.InterNetwork));
            if (Dual)
            {
                CheckField("Address6", () => Address(Address6, AddressFamily.InterNetworkV6));
                CheckField("Probe6", () => ValidateProbe(Probe6));
                CheckField("Exit6", () => ValidateExits(Exit6, AddressFamily.InterNetworkV6));
            }
            else if (!String.IsNullOrEmpty(Probe6) || Exit6 != null && Exit6.Length != 0)
                CheckField("Address6", () => { throw new InvalidDataException("unexpected-ipv6-configuration"); });
        }

        static void CheckField(string name, Action check)
        {
            try { check(); }
            catch (InvalidDataException error) { error.Data["Field"] = name; throw; }
            catch (FormatException error) { error.Data["Field"] = name; throw; }
        }

        static void ValidatePort(int port)
        {
            if (port < 1 || port > 65535) throw new InvalidDataException("invalid-profile");
        }

        static void ValidateExits(string[] exits, AddressFamily family)
        {
            if (exits == null || exits.Length == 0 || exits.Length > 16) throw new InvalidDataException("invalid-exits");
            foreach (string ip in exits) Address(ip, family);
        }
    }

    [DataContract]
    public sealed class StoredProfile
    {
        [DataMember] public Profile Profile;
        [DataMember] public byte[] ProtectedKey;
    }

    [DataContract]
    public sealed class Journal
    {
        [DataMember] public int Format = 1;
        [DataMember] public bool Protect, Connect;
        [DataMember] public bool RecoveryPending;
        [DataMember] public string Revision = Guid.NewGuid().ToString("N");
        [DataMember] public Dictionary<string, Operation> Operations = new Dictionary<string, Operation>();
    }

    [DataContract]
    public sealed class Operation
    {
        [DataMember] public string Command, Revision, Result;
    }

    [DataContract]
    public sealed class Snapshot
    {
        [DataMember] public string Revision, Policy, Tunnel, Error, VerifiedAt, Result;
        [DataMember] public bool Protect, ConnectRequested;
        [DataMember] public bool CompatibilityWarning;
    }

    public static class Files
    {
        public static T Read<T>(string path)
        {
            using (var file = File.OpenRead(path))
                return (T)new DataContractJsonSerializer(typeof(T)).ReadObject(file);
        }

        public static void Write<T>(string path, T value)
        {
            string temporary = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
            try
            {
                using (var file = new FileStream(temporary, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                {
                    new DataContractJsonSerializer(typeof(T)).WriteObject(file, value);
                    file.Flush(true);
                }
                if (File.Exists(path)) File.Replace(temporary, path, null);
                else File.Move(temporary, path);
            }
            finally { File.Delete(temporary); }
        }
    }

    public interface IBackend
    {
        string Policy();
        void Lock();
        void Recover();
        void Connect(CancellationToken stop);
        void Verify(CancellationToken stop);
        void Disconnect();
    }

    public sealed class StageError : Exception
    {
        public StageError(string stage) : base(stage) {}
    }

    public sealed class Controller : IDisposable
    {
        readonly object gate = new object();
        readonly IBackend backend;
        readonly string file;
        readonly Journal journal;
        readonly bool journalValid;
        CancellationTokenSource cancellation = new CancellationTokenSource();
        Task work = Task.FromResult(0);
        Operation workOperation;
        string policy = "unknown", tunnel = "down", stage = "", verifiedAt;
        bool disposed, reconciling, compatibilityWarning;
        long generation;
        DateTime nextVerification;

        public Controller(IBackend backend, string file)
        {
            this.backend = backend;
            this.file = file;
            try
            {
                journal = File.Exists(file) ? Files.Read<Journal>(file) : new Journal();
                if (journal == null || journal.Format != 1 || journal.Operations == null ||
                    !GuidText(journal.Revision)) throw new InvalidDataException();
                foreach (var operation in journal.Operations.Values)
                    if (operation.Result == "accepted") operation.Result = "interrupted";
                journalValid = true;
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
            catch (SerializationException) { }
        }

        static bool GuidText(string value)
        {
            Guid parsed;
            return Guid.TryParseExact(value, "N", out parsed) && parsed.ToString("N") == value;
        }

        void Save() { Files.Write(file, journal); }

        bool WorkInProgress
        {
            // A command publishes its final result under gate before its task returns.
            get { return !work.IsCompleted && (workOperation == null || workOperation.Result == "accepted"); }
        }

        public void Start()
        {
            lock (gate)
            {
                if (!journalValid) { stage = "journal"; return; }
                journal.Revision = Guid.NewGuid().ToString("N");
                Save();
                reconciling = true;
                workOperation = null;
                work = Task.Run(() => {
                    try
                    {
                        RefreshPolicy();
                        var offline = file + ".offline-recovery";
                        if (File.Exists(offline))
                        {
                            lock (gate)
                            {
                                journal.Connect = false;
                                journal.Protect = policy != "absent";
                                journal.RecoveryPending = journal.Protect;
                                Save();
                                if (!journal.RecoveryPending) File.Delete(offline);
                            }
                        }
                        if (journal.RecoveryPending) { SetState("down", "recovery-pending", null); return; }
                        if (journal.Protect && (policy == "absent" || policy == "incomplete")) backend.Lock();
                        RefreshPolicy();
                        if (journal.Connect && policy == "present") ConnectWithRetry(cancellation.Token);
                    }
                    catch (Exception error) { SetState("down", FailureStage(error, "reconcile"), null); }
                    finally { lock (gate) reconciling = false; }
                });
            }
        }

        public Snapshot Query(string result = null)
        {
            lock (gate) return new Snapshot {
                Revision = journalValid ? journal.Revision : null, Protect = journalValid && journal.Protect,
                ConnectRequested = journalValid && journal.Connect,
                CompatibilityWarning = compatibilityWarning,
                Policy = policy, Tunnel = tunnel, Error = stage,
                VerifiedAt = DateTime.UtcNow <= nextVerification.AddSeconds(10) ? verifiedAt : null, Result = result
            };
        }

        public Snapshot Execute(string command, string id, string expected, bool authorized)
        {
            lock (gate)
            {
                if (!authorized) return Query("denied");
                if (!GuidText(id) || !GuidText(expected) ||
                    command != "lock" && command != "connect" && command != "disconnect" && command != "recover")
                    return Query("invalid");
                if (disposed || !journalValid) return Query("unavailable");
                Operation old;
                if (journal.Operations.TryGetValue(id, out old))
                    return Query(old.Command == command && old.Revision == expected ? old.Result : "operation-conflict");
                if (expected != journal.Revision) return Query("stale");
                if (reconciling) return Query("busy");
                if (journal.RecoveryPending && command != "recover") return Query("recovery-pending");
                if (WorkInProgress && command != "recover" && !(command == "disconnect" && journal.Connect))
                    return Query("busy");
                if (command == "connect" && (!journal.Protect || policy != "present")) return Query("lock-first");
                var operation = new Operation { Command = command, Revision = expected, Result = "accepted" };
                bool protect = journal.Protect, connect = journal.Connect, recovery = journal.RecoveryPending;
                journal.Operations.Add(id, operation);
                journal.Revision = Guid.NewGuid().ToString("N");
                if (command == "lock") journal.Protect = true;
                if (command != "lock") journal.Connect = command == "connect";
                if (command == "recover") journal.RecoveryPending = true;
                try { Save(); }
                catch (Exception error) {
                    if (!(error is IOException) && !(error is UnauthorizedAccessException)) throw;
                    journal.Operations.Remove(id);
                    journal.Revision = expected;
                    journal.Protect = protect;
                    journal.Connect = connect;
                    journal.RecoveryPending = recovery;
                    return Query("journal");
                }
                if (command == "disconnect" || command == "recover") cancellation.Cancel();
                var previous = work;
                var ownCancellation = new CancellationTokenSource();
                var oldCancellation = cancellation;
                cancellation = ownCancellation;
                ++generation;
                verifiedAt = null;
                nextVerification = DateTime.MinValue;
                workOperation = operation;
                work = Task.Run(async () => {
                    await previous.ConfigureAwait(false);
                    oldCancellation.Dispose();
                    Run(operation, ownCancellation.Token);
                });
                return Query(operation.Result);
            }
        }

        void Run(Operation operation, CancellationToken stop)
        {
            string result = "ok";
            try
            {
                stop.ThrowIfCancellationRequested();
                switch (operation.Command)
                {
                    case "lock": backend.Lock(); SetState("down", "", null); break;
                    case "connect": ConnectWithRetry(stop); break;
                    case "disconnect": backend.Disconnect(); SetState("down", "", null); break;
                    case "recover":
                        backend.Disconnect();
                        backend.Recover();
                        lock (gate) { journal.RecoveryPending = false; journal.Protect = false; }
                        File.Delete(file + ".offline-recovery");
                        SetState("down", "", null);
                        break;
                }
            }
            catch (OperationCanceledException) { result = "cancelled"; }
            catch (Exception error)
            {
                result = FailureStage(error, operation.Command);
                SetState("down", result, null);
            }
            finally
            {
                RefreshPolicy();
                lock (gate)
                {
                    operation.Result = result;
                    try { Save(); }
                    catch (IOException) { stage = "journal"; }
                    catch (UnauthorizedAccessException) { stage = "journal"; }
                }
            }
        }

        void RefreshPolicy()
        {
            string current;
            try { current = backend.Policy(); }
            catch { current = "unknown"; }
            lock (gate)
            {
                if (current != policy && journalValid) journal.Revision = Guid.NewGuid().ToString("N");
                policy = current;
                if (current != "present") verifiedAt = null;
            }
        }

        void ConnectWithRetry(CancellationToken stop)
        {
            for (int attempt = 0; ; ++attempt)
            {
                stop.ThrowIfCancellationRequested();
                long revision;
                lock (gate) { revision = generation; SetState("connecting", "", null); }
                try
                {
                    backend.Connect(stop);
                    backend.Verify(stop);
                    stop.ThrowIfCancellationRequested();
                    RefreshPolicy();
                    lock (gate) MarkVerified(revision, stop);
                    return;
                }
                catch (Exception error)
                {
                    backend.Disconnect();
                    SetState("down", FailureStage(error, "connect"), null);
                    if (stop.IsCancellationRequested || attempt == 2 || error is StageError && error.Message == "exit-mismatch")
                        throw;
                    if (stop.WaitHandle.WaitOne(TimeSpan.FromSeconds(1 << attempt))) stop.ThrowIfCancellationRequested();
                }
            }
        }

        static string FailureStage(Exception error, string fallback)
        {
            return error is StageError ? error.Message : fallback;
        }

        void SetState(string network, string error, string verified)
        {
            lock (gate)
            {
                if (journalValid && (tunnel != network || stage != error || (verifiedAt == null) != (verified == null)))
                    journal.Revision = Guid.NewGuid().ToString("N");
                tunnel = network;
                stage = error;
                verifiedAt = verified;
            }
        }

        void MarkVerified(long revision, CancellationToken stop)
        {
            stop.ThrowIfCancellationRequested();
            if (policy != "present") throw new StageError("policy-unknown");
            if (revision != generation) throw new StageError("network-changed");
            nextVerification = DateTime.UtcNow.AddSeconds(20);
            SetState("up", "", DateTime.UtcNow.ToString("o"));
        }

        public void Poll()
        {
            lock (gate)
            {
                if (disposed || !journalValid || WorkInProgress) return;
                var token = cancellation.Token;
                long revision = generation;
                var verify = tunnel == "up" && DateTime.UtcNow >= nextVerification;
                workOperation = null;
                work = Task.Run(() => {
                    RefreshPolicy();
                    bool repair;
                    lock (gate) repair = journal.Protect && !journal.RecoveryPending &&
                        (policy == "absent" || policy == "incomplete");
                    if (repair && !token.IsCancellationRequested)
                    {
                        try { backend.Lock(); RefreshPolicy(); }
                        catch (Exception error) { SetState("down", FailureStage(error, "policy-repair"), null); }
                    }
                    if (!verify) return;
                    try
                    {
                        backend.Verify(token);
                        lock (gate) MarkVerified(revision, token);
                    }
                    catch (Exception error)
                    {
                        backend.Disconnect();
                        SetState("down", FailureStage(error, "verification"), null);
                        if (token.IsCancellationRequested || error.Message == "exit-mismatch") return;
                        try { ConnectWithRetry(token); }
                        catch (Exception retry) { SetState("down", FailureStage(retry, "reconnect"), null); }
                    }
                });
            }
        }

        public void NetworkChanged()
        {
            lock (gate)
            {
                ++generation;
                if (verifiedAt != null && journalValid) journal.Revision = Guid.NewGuid().ToString("N");
                verifiedAt = null;
                if (disposed || !journalValid || !journal.Connect || journal.RecoveryPending || WorkInProgress) return;
                var token = cancellation.Token;
                workOperation = null;
                work = Task.Run(() => {
                    try { backend.Disconnect(); ConnectWithRetry(token); }
                    catch (Exception error) { SetState("down", FailureStage(error, "reconnect"), null); }
                });
            }
        }

        public void SetCompatibilityWarning(bool active)
        {
            lock (gate) compatibilityWarning = active;
        }

        public void Dispose()
        {
            lock (gate) { disposed = true; cancellation.Cancel(); }
            try { work.GetAwaiter().GetResult(); }
            finally { backend.Disconnect(); cancellation.Dispose(); }
        }
    }
}
