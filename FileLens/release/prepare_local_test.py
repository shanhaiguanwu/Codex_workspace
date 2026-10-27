"""Create signed, isolated local-test MSIX packages. Never use this certificate for distribution."""
import argparse
import datetime
import hashlib
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import uuid
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

ROOT = Path(__file__).resolve().parent.parent

def run(args, **kwargs):
    result = subprocess.run([str(a) for a in args], **kwargs)
    if result.returncode:
        raise RuntimeError(f"Tool failed with exit code {result.returncode}: {Path(args[0]).name}")

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--build', type=Path, required=True)
    p.add_argument('--vc', type=Path, required=True)
    p.add_argument('--sdk', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    out = args.output.resolve()
    if out.exists():
        raise RuntimeError('Choose a new output directory')
    out.mkdir(parents=True)
    stage = out / 'payload'
    shutil.copytree(args.build/'payload', stage, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    # A separate package identity, CLSID, and menu title avoid replacing the existing FileLens menu.
    test_guid = uuid.UUID('E6F6211B-B48C-4AFE-9ED1-D5AD0D543892')
    source = (ROOT/'modern-menu'/'FileLensShell.cpp').read_text(encoding='utf-8')
    source = source.replace('{0x950bf11a,0x8710,0x4830,{0x87,0xc6,0xcf,0x81,0x71,0xe6,0x30,0x71}}', '{0xe6f6211b,0xb48c,0x4afe,{0x9e,0xd1,0xd5,0xad,0x0d,0x54,0x38,0x92}}')
    source = source.replace('使用 FileLens 预览', 'FileLens 本地测试预览')
    if '0x950bf11a' in source:
        raise RuntimeError('Test CLSID replacement failed')
    cpp = out/'FileLensShell.test.cpp'
    cpp.write_text(source, encoding='utf-8')
    sdkver = '10.0.26100.0'
    env = os.environ.copy()
    env['INCLUDE'] = ';'.join(str(p) for p in [args.vc/'include', args.sdk/'Include'/sdkver/'ucrt', args.sdk/'Include'/sdkver/'shared', args.sdk/'Include'/sdkver/'um', args.sdk/'Include'/sdkver/'winrt'])
    env['LIB'] = ';'.join(str(p) for p in [args.vc/'lib'/'x64', args.sdk/'Lib'/sdkver/'ucrt'/'x64', args.sdk/'Lib'/sdkver/'um'/'x64'])
    env['PATH'] = str(args.vc/'bin'/'Hostx64'/'x64') + os.pathsep + env.get('PATH', '')
    run([args.vc/'bin'/'Hostx64'/'x64'/'cl.exe', '/nologo','/utf-8','/std:c++17','/EHsc','/MT','/LD','/DFILELENS_PACKAGED',cpp,'/Fo'+str(out/'test.obj'),'/Fe'+str(stage/'FileLensShell.dll'),'/link','/IMPLIB:'+str(out/'test.lib'),'/DEF:'+str(ROOT/'modern-menu'/'FileLensShell.def'),'ole32.lib','shell32.lib','shlwapi.lib','advapi32.lib','uuid.lib'], env=env)
    manifest = (stage/'AppxManifest.xml').read_text(encoding='utf-8')
    manifest = manifest.replace('Name="FileLens.Preview"', 'Name="FileLens.LocalTest"')
    manifest = manifest.replace('950BF11A-8710-4830-87C6-CF8171E63071', str(test_guid).upper())
    manifest = manifest.replace('DisplayName="FileLens"', 'DisplayName="FileLens Local Test"')
    makeappx = args.sdk/'bin'/sdkver/'x64'/'makeappx.exe'
    sparse_stage = out/'sparse-payload'
    sparse_stage.mkdir()
    shutil.copytree(stage/'Assets', sparse_stage/'Assets')
    shutil.copy2(stage/'FileLensShell.dll', sparse_stage/'FileLensShell.dll')
    sparse_manifest = manifest.replace('Version="1.0.2.0"', 'Version="1.0.1.0"')
    sparse_manifest = sparse_manifest.replace('</Properties>', '<uap10:AllowExternalContent>true</uap10:AllowExternalContent></Properties>')
    sparse_manifest = sparse_manifest.replace('uap10:RuntimeBehavior="packagedClassicApp"', 'uap10:RuntimeBehavior="win32App"')
    (sparse_stage/'AppxManifest.xml').write_text(sparse_manifest, encoding='utf-8')
    sparse = out/'FileLens.LocalTest.Sparse.1.0.1.0.msix'
    with (out/'makeappx-sparse.log').open('wb') as log:
        run([makeappx,'pack','/d',sparse_stage,'/nv','/p',sparse], stdout=log, stderr=subprocess.STDOUT)
    packages = [sparse]
    for ver in ('1.0.2.0','1.0.3.0','1.0.4.0','1.0.5.0'):
        (stage/'AppxManifest.xml').write_text(manifest.replace('Version="1.0.2.0"', f'Version="{ver}"'), encoding='utf-8')
        target = out / ('FileLens.LocalTest.1.0.5.unsigned.msix' if ver == '1.0.5.0' else f'FileLens.LocalTest.{ver}.msix')
        with (out/f'makeappx-{ver}.log').open('wb') as log:
            run([makeappx,'pack','/d',stage,'/p',target],stdout=log,stderr=subprocess.STDOUT)
        if ver == '1.0.5.0':
            unsigned = target
        else:
            packages.append(target)
    shutil.copy2(args.build/'FileLens.unsigned.msix', out/'FileLens.1.0.2.signed.msix')
    packages.append(out/'FileLens.1.0.2.signed.msix')
    key = rsa.generate_private_key(public_exponent=65537,key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'FileLens Development')])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now-datetime.timedelta(minutes=5))
            .not_valid_after(now+datetime.timedelta(days=30))
            .add_extension(x509.BasicConstraints(ca=False,path_length=None),critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True,content_commitment=False,key_encipherment=False,data_encipherment=False,key_agreement=False,key_cert_sign=False,crl_sign=False,encipher_only=None,decipher_only=None),critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CODE_SIGNING]),critical=False)
            .sign(key,hashes.SHA256()))
    cert_path = out/'FileLensLocalTest.cer'
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.DER))
    pwd = secrets.token_urlsafe(32)
    pfx = out/'temporary-signing-key.pfx'
    try:
        pfx.write_bytes(pkcs12.serialize_key_and_certificates(b'FileLens Local Test',key,cert,None,serialization.PrivateFormat.PKCS12.encryption_builder().kdf_rounds(50000).key_cert_algorithm(pkcs12.PBES.PBESv1SHA1And3KeyTripleDESCBC).hmac_hash(hashes.SHA1()).build(pwd.encode())))
        for package in packages:
            run([args.sdk/'bin'/sdkver/'x64'/'signtool.exe','sign','/fd','SHA256','/f',pfx,'/p',pwd,package])
    finally:
        pfx.unlink(missing_ok=True)
    print('SHA256 CERTIFICATE',hashlib.sha256(cert_path.read_bytes()).hexdigest().upper())
    print('Certificate expires',cert.not_valid_after_utc.isoformat())
    for package in [*packages,unsigned]:
        print(package.name,hashlib.sha256(package.read_bytes()).hexdigest().upper())
    print('Private key deleted; these are local test packages only.')

if __name__ == '__main__':
    main()
