using System;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Runtime.Serialization.Json;
using System.Security;
using System.Security.Cryptography;

namespace VpsClient
{
    internal sealed class Configuration
    {
        readonly string path;
        byte[] original;
        StoredProfile stored;

        internal Configuration(string path)
        {
            this.path = path;
            original = Read();
            stored = Decode(original);
        }

        internal Profile Profile { get { return stored == null ? null : stored.Profile; } }
        internal bool HasKey { get { return stored != null && stored.ProtectedKey != null && stored.ProtectedKey.Length != 0; } }

        byte[] Read()
        {
            try
            {
                if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
                    throw new IOException("unexpected-configuration-link");
                return File.ReadAllBytes(path);
            }
            catch (FileNotFoundException) { return new byte[0]; }
        }

        static StoredProfile Decode(byte[] document)
        {
            if (document.Length == 0) return null;
            using (var stream = new MemoryStream(document))
                return (StoredProfile)new DataContractJsonSerializer(typeof(StoredProfile)).ReadObject(stream);
        }

        internal void Save(Profile profile, SecureString secret, Action verifySafeToSave)
        {
            profile.Validate();
            using (File.Open(path + ".lock", FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None))
            {
                if (!Read().SequenceEqual(original)) throw new InvalidOperationException("配置已被其他操作更新。请关闭此窗口后重新打开。");
                var previous = secret.Length == 0 && HasKey;
                byte[] key = previous
                    ? ProtectedData.Unprotect(stored.ProtectedKey, null, DataProtectionScope.LocalMachine)
                    : DecodeKey(secret);
                try
                {
                    if (key.Length != 32 || key.All(value => value == 0)) throw new FormatException();
                    var next = new StoredProfile {
                        Profile = profile,
                        ProtectedKey = previous ? stored.ProtectedKey : ProtectedData.Protect(key, null, DataProtectionScope.LocalMachine)
                    };
                    verifySafeToSave();
                    Files.Write(path, next);
                    original = Read();
                    stored = next;
                }
                finally { Array.Clear(key, 0, key.Length); }
            }
        }

        static byte[] DecodeKey(SecureString secret)
        {
            if (secret.Length == 0 || secret.Length > 64) throw new FormatException();
            var characters = new char[secret.Length];
            var buffer = Marshal.SecureStringToGlobalAllocUnicode(secret);
            try
            {
                Marshal.Copy(buffer, characters, 0, characters.Length);
                return Convert.FromBase64CharArray(characters, 0, characters.Length);
            }
            finally
            {
                Array.Clear(characters, 0, characters.Length);
                Marshal.ZeroFreeGlobalAllocUnicode(buffer);
            }
        }
    }
}
