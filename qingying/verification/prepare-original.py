"""Prepare 4.5.1 build metadata and legacy parser material locally. No network."""
import sys, re, json, hashlib, zipfile, pathlib, base64

def decode(text):
    b=bytes.fromhex(text); a,state=b[:2]; rotate=a&7; out=bytearray()
    for c in b[2:]:
        state=(state*131+a)&255; x=c^state
        out.append(((((x>>rotate)|(x<<(8-rotate)))&255)-a)&255)
    return out.decode('utf8')

def main():
    if len(sys.argv)!=3: raise SystemExit('Usage: python verification/prepare-original.py path/to/base.apk path/to/dsx-4.5.1.apk')
    p=pathlib.Path(sys.argv[1]); raw=p.read_bytes()
    if hashlib.sha256(raw).hexdigest()!='f7b7a6868479e6ed851e23ad6c10f4acd3e6fb614974381baf1845fd2b48d7a6':
        raise SystemExit('The legacy parser-material APK must be the supplied 4.0.0 APK; fingerprint mismatch.')
    current=pathlib.Path(sys.argv[2]).read_bytes()
    if hashlib.sha256(current).hexdigest()!='93419e80de5621d74810c984c2fc1abb53c8981012caa54621ce129d71ede790':
        raise SystemExit('The current source must be the verified official 4.5.1 APK; fingerprint mismatch.')
    with zipfile.ZipFile(p) as z:
        blob=z.read('lib/arm64-v8a/libapp.so')
    with zipfile.ZipFile(sys.argv[2]) as z:
        cert=z.read('META-INF/CERT.RSA')
    pem=None
    for m in re.finditer(rb'[0-9a-f]{1000,}',blob):
        try:
            text=decode(m[0].decode())
            if not re.fullmatch(r'(?:[0-9]+,)+[0-9]+',text): continue
            nums=list(map(int,text.split(',')))
            key=bytes(v-(5 if i%2==0 else 11 if i%3==0 else 3 if i%7==0 else 9 if i%5==0 else 0) for i,v in enumerate(nums)).decode()
            if key.startswith(('-----BEGIN RSA PRIVATE KEY-----','-----BEGIN PRIVATE KEY-----')): pem=key; break
        except (ValueError,UnicodeError): continue
    if not pem: raise SystemExit('Embedded parser material was not found.')
    dest=pathlib.Path(__file__).resolve().parents[1]/'.local/original-defines.json'; dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps({'ORIGINAL_RSA_KEY_B64':base64.b64encode(pem.encode()).decode(),'ORIGINAL_SIGN_MD5':hashlib.md5(cert).hexdigest(),'ORIGINAL_APK_LENGTH':str(len(current))}),encoding='utf8')
    print('Prepared ignored local build parameters. Do not publish .local/.')
if __name__=='__main__': main()
