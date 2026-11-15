"""Create the LAN credential used by the ESP32-S3 phone link."""
import argparse
import json
import secrets
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
CONFIG_PATH = PROJECT / "hardware" / "phone.local.json"


def main() -> int:
    parser = argparse.ArgumentParser(description="配置智识库手机控制链路")
    parser.add_argument("--user-id", type=int, help="绑定的智识库账号 userid")
    parser.add_argument("--port", type=int, default=8891, help="S3 连接端口，默认 8891")
    parser.add_argument("--force", action="store_true", help="覆盖已有配置")
    args = parser.parse_args()

    if CONFIG_PATH.exists() and not args.force:
        print(f"已存在 {CONFIG_PATH}，如需重建请加 --force")
        return 1
    if not args.user_id or args.user_id <= 0:
        print("请用 --user-id 指定要绑定到哪台设备/账号")
        return 1

    config = {"token": secrets.token_urlsafe(32), "user_id": args.user_id, "port": args.port}
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"已写入 {CONFIG_PATH}")
    print(f"token: {config['token']}")
    print("\n下一步：")
    print("1. 把 token 填进 hardware/esp32s3_phone/include/config.h 的 LINK_TOKEN")
    print("2. 确认 .env 中 PHONE_LINK_PORT 与上面端口一致")
    print("3. 以管理员身份运行 scripts/allow-phone-link.ps1 放行私有网络 8891")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
