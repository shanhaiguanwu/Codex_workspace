"""Build an unsigned, self-contained Windows x64 MSIX candidate from installed dependencies."""
import argparse
import importlib.metadata as metadata
import os
from pathlib import Path
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = {'magika': '0.6.3', 'pypdfium2': '5.14.0', 'pillow': '12.3.0', 'rapidocr-onnxruntime': '1.4.4'}

def run(args, env=None):
    subprocess.run([str(x) for x in args], check=True, env=env)

def dependencies():
    pending = list(EXPECTED)
    found = {}
    while pending:
        dist = metadata.distribution(pending.pop())
        name = dist.metadata['Name'].lower().replace('_', '-')
        if name in found:
            continue
        if name in EXPECTED and dist.version != EXPECTED[name]:
            raise RuntimeError(f'{name}: expected {EXPECTED[name]}, got {dist.version}')
        found[name] = dist
        for value in dist.requires or []:
            req = Requirement(value)
            if not req.marker or req.marker.evaluate({'extra': ''}):
                pending.append(req.name)
    return found

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--vc', required=True, type=Path, help='MSVC toolset directory')
    parser.add_argument('--sdk', required=True, type=Path, help='Windows Kits/10 directory')
    parser.add_argument('--sdk-version', default='10.0.26100.0')
    parser.add_argument('--publisher', default='CN=FileLens Development')
    parser.add_argument('--version', default='1.0.2.0')
    parser.add_argument('--output', required=True, type=Path, help='new empty output directory')
    parser.add_argument('--payload-only', action='store_true', help='stage self-contained app for the EXE installer without compiling an MSIX')
    args = parser.parse_args()
    if sys.platform != 'win32' or sys.version_info[:2] != (3, 12) or sys.maxsize < 2**32:
        raise RuntimeError('Requires 64-bit Windows Python 3.12 with the release dependencies installed')
    out = args.output.resolve()
    if out.exists():
        raise RuntimeError('Output already exists; choose a new directory')
    distros = dependencies()
    stage = out / 'payload'
    runtime = stage / 'runtime'
    runtime.mkdir(parents=True)
    base = Path(sys.base_prefix)
    for name in ['python.exe', 'python3.dll', 'python312.dll', 'vcruntime140.dll', 'vcruntime140_1.dll', 'LICENSE.txt']:
        shutil.copy2(base / name, runtime / name)
    shutil.copytree(base / 'DLLs', runtime / 'DLLs')
    shutil.copytree(base / 'Lib', runtime / 'Lib', ignore=shutil.ignore_patterns('site-packages', '__pycache__', 'test', 'tests'))
    (runtime / 'python312._pth').write_text('..\n.\nLib\nDLLs\nLib/site-packages\nimport site\n', encoding='ascii')
    site = runtime / 'Lib' / 'site-packages'
    site.mkdir()
    for dist in distros.values():
        root = Path(dist.locate_file('')).resolve()
        if dist.files is None:
            raise RuntimeError(f'No file manifest for {dist.metadata["Name"]}')
        for entry in dist.files:
            src = Path(dist.locate_file(entry)).resolve()
            try:
                relative = src.relative_to(root)
            except ValueError:
                continue
            if not src.is_file() or '__pycache__' in relative.parts or src.suffix == '.pyc':
                continue
            dest = site / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
    (out / 'dependencies.txt').write_text('\n'.join(f'{n}=={d.version}' for n, d in sorted(distros.items())) + '\n', encoding='utf-8')
    shutil.copy2(ROOT / 'worker.py', stage / 'worker.py')
    shutil.copy2(ROOT / 'office_preview.py', stage / 'office_preview.py')
    shutil.copy2(ROOT / 'ocr_preview.py', stage / 'ocr_preview.py')
    shutil.copy2(ROOT / 'reflow_preview.py', stage / 'reflow_preview.py')
    shutil.copy2(ROOT / 'markdown_preview.py', stage / 'markdown_preview.py')
    office = ROOT / 'runtime' / 'office'
    if not (office / 'converter' / 'x2t.exe').is_file():
        raise RuntimeError('Office runtime missing; run tools/setup_office.py first')
    shutil.copytree(office, runtime / 'office', ignore=shutil.ignore_patterns('*.msi', '__pycache__'))
    for name in ['cleanup_legacy.py', 'legacy-office-manifest.json.gz']:
        shutil.copy2(ROOT / 'release' / name, stage / name)
    shutil.copytree(ROOT / 'modern-menu' / 'Assets', stage / 'Assets')
    text = (ROOT / 'modern-menu' / 'AppxManifest.xml').read_text(encoding='utf-8')
    ns = {'f': 'http://schemas.microsoft.com/appx/manifest/foundation/windows10'}
    # Preserve namespace prefixes required by IgnorableNamespaces.
    import re
    text = re.sub(r'Publisher="CN=FileLens Development" Version="1.0.0.0"',
                  'Publisher="' + args.publisher.replace('&', '&amp;').replace('"', '&quot;').replace('<', '&lt;') + '" Version="' + args.version + '"', text, count=1)
    text = text.replace('<uap10:AllowExternalContent>true</uap10:AllowExternalContent>', '')
    text = text.replace('uap10:RuntimeBehavior="win32App"', 'uap10:RuntimeBehavior="packagedClassicApp"')
    ET.fromstring(text)
    (stage / 'AppxManifest.xml').write_text(text, encoding='utf-8')
    if args.payload_only:
        (stage / 'AppxManifest.xml').unlink()
        shutil.copy2(ROOT / 'release' / 'installer-notes.txt', stage / '使用说明.txt')
        notices = ('FileLens bundled components\n\nPython license: runtime/LICENSE.txt\nPython package licenses: runtime/Lib/site-packages/*dist-info/\nONLYOFFICE Community licenses and corresponding source: runtime/office/SOURCES.txt, LICENSE.txt, 3DPARTYLICENSE.txt\nCompatibility font licenses: runtime/office/compat-fonts/LICENSE.html, license.txt, NOTICE\n\n' + (out / 'dependencies.txt').read_text(encoding='utf-8'))
        (stage / 'THIRD-PARTY-NOTICES.txt').write_text(notices, encoding='utf-8')
        csc = Path(os.environ['WINDIR'])/'Microsoft.NET'/'Framework64'/'v4.0.30319'/'csc.exe'
        run([csc, '/nologo', '/target:winexe', '/win32icon:'+str(ROOT/'Assets'/'FileLens.ico'), '/codepage:65001', '/reference:System.Windows.Forms.dll', '/reference:System.Drawing.dll', '/reference:System.Web.Extensions.dll', '/out:'+str(stage/'FileLens.exe'), ROOT/'FileLens.cs'])
        print('Self-contained installer payload:', stage)
        return
    sdkver = args.sdk_version
    env = os.environ.copy()
    env['INCLUDE'] = ';'.join(str(p) for p in [args.vc/'include', args.sdk/'Include'/sdkver/'ucrt', args.sdk/'Include'/sdkver/'shared', args.sdk/'Include'/sdkver/'um', args.sdk/'Include'/sdkver/'winrt'])
    env['LIB'] = ';'.join(str(p) for p in [args.vc/'lib'/'x64', args.sdk/'Lib'/sdkver/'ucrt'/'x64', args.sdk/'Lib'/sdkver/'um'/'x64'])
    env['PATH'] = str(args.vc/'bin'/'Hostx64'/'x64') + os.pathsep + env.get('PATH', '')
    compiler = args.vc/'bin'/'Hostx64'/'x64'/'cl.exe'
    csc = Path(os.environ['WINDIR'])/'Microsoft.NET'/'Framework64'/'v4.0.30319'/'csc.exe'
    resource = out / 'FileLensShell.rc'
    resource.write_text('101 ICON \"' + str(ROOT / 'Assets' / 'FileLens.ico').replace('\\', '\\\\') + '\"\n', encoding='utf-8')
    run([args.sdk/'bin'/sdkver/'x64'/'rc.exe', '/nologo', '/fo'+str(out/'FileLensShell.res'), resource], env)
    run([compiler, '/nologo', '/utf-8', '/std:c++17', '/EHsc', '/MT', '/LD', '/DFILELENS_PACKAGED', str(ROOT/'modern-menu'/'FileLensShell.cpp'), '/Fo'+str(out/'FileLensShell.obj'), '/Fe'+str(stage/'FileLensShell.dll'), '/link', str(out/'FileLensShell.res'), '/IMPLIB:'+str(out/'FileLensShell.lib'), '/DEF:'+str(ROOT/'modern-menu'/'FileLensShell.def'), 'ole32.lib', 'shell32.lib', 'shlwapi.lib', 'advapi32.lib', 'uuid.lib'], env)
    run([csc, '/nologo', '/target:winexe', '/win32icon:'+str(ROOT/'Assets'/'FileLens.ico'), '/codepage:65001', '/reference:System.Windows.Forms.dll', '/reference:System.Drawing.dll', '/reference:System.Web.Extensions.dll', '/out:'+str(stage/'FileLens.exe'), ROOT/'FileLens.cs'])
    run([args.sdk/'bin'/sdkver/'x64'/'makeappx.exe', 'pack', '/o', '/d', stage, '/p', out/'FileLens.unsigned.msix'])
    print('Unsigned candidate:', out/'FileLens.unsigned.msix')
    print('Sign with a trusted code-signing certificate matching the manifest publisher before distribution.')

if __name__ == '__main__':
    main()
