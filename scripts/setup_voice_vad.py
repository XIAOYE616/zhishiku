"""Install the pinned MIT-licensed Silero VAD model; no runtime downloads."""
import hashlib
import os
from pathlib import Path
import urllib.request

URL = 'https://raw.githubusercontent.com/snakers4/silero-vad/v6.2/'
SHA256 = '1a153a22f4509e292a94e67d6f9b85e8deb25b4988682b7e174c65279d8788e3'


def main():
    target = Path(os.environ.get('DEVICE_VAD_MODEL',
        'D:/AI/models/zhishiku-terminal/SileroVAD/silero_vad.onnx'))
    target.parent.mkdir(parents=True, exist_ok=True)
    model = urllib.request.urlopen(URL+'src/silero_vad/data/silero_vad.onnx', timeout=60).read()
    if hashlib.sha256(model).hexdigest() != SHA256:
        raise RuntimeError('VAD model checksum mismatch')
    license_text = urllib.request.urlopen(URL+'LICENSE', timeout=30).read()
    temp = target.with_suffix('.download')
    temp.write_bytes(model)
    temp.replace(target)
    target.with_name('LICENSE').write_bytes(license_text)
    print(f'Installed Silero VAD v6.2: {target}; SHA256={SHA256}')


if __name__ == '__main__':
    main()
