"""Generate a local device key and a private firmware header (never print keys)."""
import argparse
import json
import ipaddress
import secrets
from pathlib import Path
from urllib.parse import urlsplit


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--user-id", required=True, type=int)
    parser.add_argument("--server-url", required=True)
    parser.add_argument("--firmware-dir", required=True, type=Path)
    args = parser.parse_args()
    parsed = urlsplit(args.server_url)
    if parsed.scheme != "http" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        parser.error("LAN demo URL must be http://host:port without credentials or query")
    if args.user_id <= 0:
        parser.error("user ID must be positive")
    try:
        if ipaddress.ip_address(parsed.hostname).version != 4:
            raise ValueError()
    except ValueError:
        parser.error("use the PC's LAN IPv4 address for this firmware")
    root = Path(__file__).resolve().parents[1]
    config_path = root / "hardware" / "device.local.json"
    config_path.parent.mkdir(exist_ok=True)
    if config_path.exists():
        config = json.loads(config_path.read_text(encoding="utf-8"))
        if config["user_id"] != args.user_id:
            parser.error("existing device belongs to another user; review before changing")
    else:
        config = {"user_id": args.user_id, "token": secrets.token_hex(32)}
    config["server_url"] = args.server_url.rstrip("/")
    config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    target = args.firmware_dir / "apps/LLM_pic/src/app_obj_recognition/zhishiku_local_config.h"
    if not target.parent.is_dir():
        parser.error("firmware directory does not contain LLM_pic")
    target.write_text(
        "/* Local LAN credentials. Do not commit or share this file. */\n#pragma once\n"
        + "#define ZHISHIKU_CAPTURE_URL " + json.dumps(config["server_url"] + "/api/device/capture") + "\n"
        + "#define ZHISHIKU_SERVER_IP " + json.dumps(parsed.hostname) + "\n"
        + "#define ZHISHIKU_SERVER_PORT " + str(parsed.port or 80) + "\n"
        + "#define ZHISHIKU_SERVER_PORT_STRING " + json.dumps(str(parsed.port or 80)) + "\n"
        + "#define ZHISHIKU_DEVICE_KEY " + json.dumps(config["token"]) + "\n",
        encoding="utf-8",
    )
    print("Device configured for user", args.user_id)
    print("Server:", config["server_url"])
    print("Private config:", config_path)
    print("Private firmware header:", target)
    terminal = args.firmware_dir / 'apps/Zhishiku_terminal/src/zhishiku_local_config.h'
    if terminal.parent.is_dir():
        terminal.write_bytes(target.read_bytes())
        print('Private terminal header:', terminal)


if __name__ == "__main__":
    main()
