using System;
using System.IO;
using System.Linq;
using System.Security;
using System.Security.Cryptography;
using System.Threading;

namespace VpsClient
{
    static class Tests
    {
        sealed class Fake : IBackend
        {
            public volatile bool Locked, Mismatch, Pause;
            public int Locks, Recoveries, Connections, Disconnects;
            public readonly ManualResetEventSlim Verifying = new ManualResetEventSlim();
            public readonly ManualResetEventSlim ReleaseVerification = new ManualResetEventSlim();
            public string Policy() { return Locked ? "present" : "absent"; }
            public void Lock() { ++Locks; Locked = true; }
            public void Recover() { ++Recoveries; Locked = false; }
            public void Connect(CancellationToken stop) { stop.ThrowIfCancellationRequested(); ++Connections; }
            public void Verify(CancellationToken stop)
            {
                Verifying.Set();
                if (Pause) ReleaseVerification.Wait(stop);
                if (Mismatch) throw new StageError("exit-mismatch");
            }
            public void Disconnect() { ++Disconnects; }
        }

        static void Require(bool condition, string reason)
        {
            if (!condition) throw new Exception(reason);
        }

        static void Wait(Func<bool> condition, string reason)
        {
            Require(SpinWait.SpinUntil(condition, 6000), reason);
        }

        static string Id() { return Guid.NewGuid().ToString("N"); }

        static string Request(Controller control, string command, string id, string version, bool authorized = true)
        {
            return Protocol.Dispatch(control, "1 " + command + " " + id + " " + version, authorized).Result;
        }

        static string Complete(Controller control, string command, string id, string version)
        {
            string result = null;
            Wait(() => (result = Request(control, command, id, version)) != "accepted", command + " did not finish");
            return result;
        }

        static void Lifecycle(string file)
        {
            var hardware = new Fake();
            using (var controller = new Controller(hardware, file))
            {
                controller.Start();
                Wait(() => controller.Query().Policy == "absent", "initial readback");
                string revision = controller.Query().Revision, enable = Id();
                Require(Request(controller, "lock", enable, revision, false) == "denied", "unauthorized lock");
                Require(Protocol.Dispatch(controller, "2 status", true).Result == "invalid", "wrong version accepted");
                Require(Protocol.Dispatch(controller, "1 status extra", true).Result == "invalid", "extra fields accepted");
                Wait(() => Request(controller, "lock", enable, revision) == "accepted" || hardware.Locks == 1, "lock not accepted");
                Require(Complete(controller, "lock", enable, revision) == "ok", "lock not completed");
                Require(Request(controller, "lock", enable, revision) == "ok" && hardware.Locks == 1, "duplicate applied twice");
                Require(Request(controller, "recover", enable, revision) == "operation-conflict", "ID reused with different command");
                Require(Request(controller, "recover", Id(), revision) == "stale", "stale recover accepted");

                hardware.Mismatch = true;
                revision = controller.Query().Revision;
                string unsuccessful = Id();
                string result = Request(controller, "connect", unsuccessful, revision);
                Require(result == "accepted", "connect returned " + result);
                Require(Complete(controller, "connect", unsuccessful, revision) == "exit-mismatch", "mismatch not reported");
                Require(controller.Query().VerifiedAt == null && hardware.Locked, "mismatch allowed or marked verified");

                hardware.Mismatch = false;
                hardware.Pause = true;
                hardware.Verifying.Reset();
                revision = controller.Query().Revision;
                string cancelled = Id();
                Require(Request(controller, "connect", cancelled, revision) == "accepted", "second connect rejected");
                Require(hardware.Verifying.Wait(5000), "did not start verification");
                string disconnectRevision = controller.Query().Revision;
                Require(Request(controller, "lock", Id(), disconnectRevision) == "busy", "accepted another operation during verification");
                string disconnect = Id();
                Require(Request(controller, "disconnect", disconnect, disconnectRevision) == "accepted", "disconnect did not cancel verification");
                Require(Complete(controller, "disconnect", disconnect, disconnectRevision) == "ok", "disconnect did not finish");
                Require(Request(controller, "connect", cancelled, revision) == "cancelled" && hardware.Locked, "cancelled operation restored direct access");
                Require(controller.Query().VerifiedAt == null, "stale verification survived cancellation");

                hardware.Pause = false;
                revision = controller.Query().Revision;
                string connected = Id();
                Require(Request(controller, "connect", connected, revision) == "accepted", "third connect rejected");
                Require(Complete(controller, "connect", connected, revision) == "ok", "connect did not verify");
                Require(controller.Query().VerifiedAt != null, "approved exit not published");
                hardware.Pause = true;
                hardware.Verifying.Reset();
                controller.NetworkChanged();
                Require(controller.Query().VerifiedAt == null, "old network verification survived change");
                Require(hardware.Verifying.Wait(5000), "network change did not trigger new verification");
                hardware.ReleaseVerification.Set();
                Wait(() => controller.Query().VerifiedAt != null, "changed network was not reverified");
            }
            Require(hardware.Locked && hardware.Recoveries == 0, "service stop removed base lock");
            File.WriteAllText(file + ".offline-recovery", "");
            using (var controller = new Controller(hardware, file))
            {
                controller.Start();
                Wait(() => controller.Query().Error == "recovery-pending", "interrupted recovery was not held");
                Require(hardware.Recoveries == 0 && hardware.Locked, "startup bypassed explicit recovery");
                string id = Id(), version = controller.Query().Revision;
                Wait(() => Request(controller, "recover", id, version) == "accepted" || hardware.Recoveries == 1, "recover not accepted");
                Require(Complete(controller, "recover", id, version) == "ok", "recover did not finish");
                Require(!hardware.Locked && !controller.Query().Protect, "confirmed recovery was not applied");
            }
            Require(!File.Exists(file + ".offline-recovery"), "recovery marker was not consumed");
            File.WriteAllText(file, "{ damaged journal");
            using (var controller = new Controller(hardware, file))
            {
                controller.Start();
                Require(controller.Query().Error == "journal" && controller.Query().Revision == null, "damaged journal accepted");
            }
            Console.WriteLine("Lifecycle: authorization, replay, stale revisions, mismatch, cancellation, revalidation, service stop, interrupted recovery, corrupt journal OK.");
        }

        static void ValidateProfile()
        {
            var profile = new Profile {
                Version = 1, Endpoint = "203.0.113.5", PeerPublicKey = Convert.ToBase64String(Enumerable.Repeat((byte)1, 32).ToArray()),
                RemotePort = 51820, LocalPort = 51821, Address4 = "10.66.0.2", Dns = "10.66.0.1",
                Probe4 = "https://receiver.example/ip", Exit4 = new[] {"203.0.113.6"}
            };
            profile.Validate();
            profile.Probe4 = "https://user:token@receiver.example/ip";
            try { profile.Validate(); }
            catch (InvalidDataException) { Console.WriteLine("Profile: valid input accepted, credentials in probe URI rejected."); return; }
            throw new Exception("invalid profile accepted");
        }

        static void PipeAndJob(string file)
        {
            string name = "vpstoClaude.Client.Test." + Id();
            using (var control = new Controller(new Fake(), file))
            {
                Require(Protocol.SendTo(name, "status") == null, "missing service appeared reachable");
                using (var server = ControlService.Open(name, false))
                {
                    var serving = ControlService.ServeOne(server, control, () => false);
                    var snapshot = Protocol.SendTo(name, "status");
                    Require(snapshot != null && snapshot.Policy == "unknown", "pipe status failed");
                    Require(serving.Wait(2000), "status exchange did not finish");
                    server.Disconnect();
                    serving = ControlService.ServeOne(server, control, () => false);
                    snapshot = Protocol.SendTo(name, "recover", Id(), snapshot.Revision);
                    Require(snapshot != null && snapshot.Result == "denied", "pipe recovery not rejected");
                    Require(serving.Wait(2000), "denied exchange did not finish");
                }
            }
            Console.WriteLine("Local named pipe: unavailable service, snapshot and denied command OK.");

            using (var job = new RuntimeJob())
            using (var child = job.Start(Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe"),
                       "-NoProfile -NonInteractive -Command Start-Sleep -Seconds 30"))
            {
                Require(!child.WaitForExit(500), "test child exited before job closure");
                job.Dispose();
                Require(child.WaitForExit(5000), "job did not release process");
            }
            Console.WriteLine("Owned child process stops when its job closes.");
        }

        static void ConfigurationSave(string file)
        {
            var profile = new Profile {
                Version = 1, Endpoint = "203.0.113.5", PeerPublicKey = Convert.ToBase64String(Enumerable.Repeat((byte)1, 32).ToArray()),
                RemotePort = 65536, LocalPort = 51821, Address4 = "10.66.0.2", Dns = "10.66.0.1",
                Probe4 = "https://receiver.example/ip", Exit4 = new[] {"203.0.113.6"}, Probe6 = "https://ipv6.receiver.example/ip"
            };
            try { profile.Validate(); throw new Exception("invalid port accepted"); }
            catch (InvalidDataException error) { Require((string)error.Data["Field"] == "RemotePort", "invalid port field"); }
            profile.RemotePort = 51820;
            try { profile.Validate(); throw new Exception("partial IPv6 accepted"); }
            catch (InvalidDataException error) { Require((string)error.Data["Field"] == "Address6", "incomplete IPv6 field"); }
            profile.Address6 = "2001:db8::2";
            profile.Exit6 = new[] {"2001:db8::6"};
            profile.Validate();

            var editor = new Configuration(file);
            var stale = new Configuration(file);
            var testKey = Enumerable.Repeat((byte)2, 32).ToArray();
            using (var empty = new SecureString())
            using (var secret = new SecureString())
            {
                try { editor.Save(profile, empty, () => {}); throw new Exception("missing initial key accepted"); }
                catch (FormatException) { Require(!File.Exists(file), "missing key wrote configuration"); }
                foreach (char value in Convert.ToBase64String(testKey)) secret.AppendChar(value);
                try { editor.Save(profile, secret, () => { throw new InvalidOperationException("unsafe state"); }); throw new Exception("safety gate bypassed"); }
                catch (InvalidOperationException error) { Require(error.Message == "unsafe state" && !File.Exists(file), "blocked save wrote configuration"); }
                editor.Save(profile, secret, () => {});
                var first = Files.Read<StoredProfile>(file);
                Require(first.Profile.Dual && editor.HasKey, "saved profile missing fields or key");
                Require(!first.ProtectedKey.SequenceEqual(testKey) && ProtectedData.Unprotect(first.ProtectedKey, null,
                    DataProtectionScope.LocalMachine).SequenceEqual(testKey), "test key was not stored as DPAPI ciphertext");
                profile.RemotePort = 51822;
                editor.Save(profile, empty, () => {});
                var second = Files.Read<StoredProfile>(file);
                Require(second.Profile.RemotePort == 51822 && second.ProtectedKey.SequenceEqual(first.ProtectedKey), "existing key was not retained");
                try { stale.Save(profile, secret, () => {}); throw new Exception("stale editor overwrote configuration"); }
                catch (InvalidOperationException) {}
            }
            Console.WriteLine("Configuration: port and IPv6 validation, save guard, DPAPI, retained key and concurrent edit check OK.");
        }

        public static int Main()
        {
            string directory = Path.Combine(Path.GetTempPath(), "vps-test-" + Id());
            Directory.CreateDirectory(directory);
            try
            {
                ValidateProfile();
                ConfigurationSave(Path.Combine(directory, "configuration.json"));
                Lifecycle(Path.Combine(directory, "intent.json"));
                PipeAndJob(Path.Combine(directory, "pipe.json"));
                return 0;
            }
            finally
            {
                foreach (string file in Directory.EnumerateFiles(directory)) File.Delete(file);
                Directory.Delete(directory);
            }
        }
    }
}
