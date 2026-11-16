"""Install DeepSeek's official offline tokenizer data; no remote Python is executed."""
import hashlib
import io
import json
from pathlib import Path
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
URL = "https://cdn.deepseek.com/api-docs/deepseek_v4_tokenizer.zip"
ARCHIVE_SHA256 = "e7310d1dafe0a86d8a5629fe78a7c763760f651db9b8682718a1781dcd6fe495"
TOKENIZER_SHA256 = "89085f12ef79460ac5f66d1119325ddfc694b4ab209d80bbd81d35f081dc9614"


def main():
    with urllib.request.urlopen(URL, timeout=60) as response:
        archive = response.read(10 * 1024 * 1024 + 1)
    if hashlib.sha256(archive).hexdigest() != ARCHIVE_SHA256:
        raise RuntimeError("Official archive changed; verify the source before updating its hash")
    with zipfile.ZipFile(io.BytesIO(archive)) as package:
        data = package.read("deepseek_v4_tokenizer/tokenizer.json")
    if hashlib.sha256(data).hexdigest() != TOKENIZER_SHA256:
        raise RuntimeError("Tokenizer hash mismatch")
    from tokenizers import Tokenizer
    Tokenizer.from_str(data.decode("utf-8"))
    target = ROOT / ".model-cache/deepseek-tokenizer"
    target.mkdir(parents=True, exist_ok=True)
    temporary = target / "tokenizer.json.tmp"
    temporary.write_bytes(data)
    temporary.replace(target / "tokenizer.json")
    (target / "provenance.json").write_text(json.dumps({
        "documentation": "https://api-docs.deepseek.com/quick_start/token_usage/",
        "url": URL, "archive_sha256": ARCHIVE_SHA256, "tokenizer_sha256": TOKENIZER_SHA256,
    }, indent=2), encoding="utf-8")
    print("Installed official offline tokenizer:", target / "tokenizer.json")


if __name__ == "__main__":
    main()
