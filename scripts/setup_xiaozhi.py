"""Pair one observed XiaoZhi client; credentials stay in ignored local config."""
import argparse
import json
import secrets
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('--client-id', required=True)
parser.add_argument('--server', required=True, help='LAN HTTP base, e.g. http://10.227.86.106:8005')
args = parser.parse_args()
client_id = str(UUID(args.client_id))
server = args.server.rstrip('/')
url = urlsplit(server)
if url.scheme not in ('http', 'https') or not url.hostname or url.path or url.query or url.fragment or url.username:
    raise SystemExit('Invalid server base URL')
path = root / 'hardware/xiaozhi.local.json'
settings = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {
    'token': secrets.token_hex(32), 'pairing_key': secrets.token_hex(24),
}
owner = json.loads((root/'hardware/device.local.json').read_text(encoding='utf-8'))['user_id']
if settings.get('client_id', client_id) != client_id:
    raise SystemExit('A different device is paired; inspect existing configuration first')
settings.update(client_id=client_id, user_id=owner, server_url=server)
path.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding='utf-8')
ota_url = f"{server}/api/xiaozhi/ota/?key={settings['pairing_key']}"
guide = root / 'hardware/小智连接说明.txt'
guide.write_text('账号绑定：'+str(owner)+'\n自定义 OTA 地址：\n'+ota_url+
                 '\n仅修改配网页面的自定义OTA地址，保留Wi-Fi。服务需要电脑在线。\n'
                 '恢复原云端：将自定义OTA地址恢复为 https://api.tenclass.net/xiaozhi/ota/\n', encoding='utf-8')
print('Pairing configured; private OTA URL saved to hardware/小智连接说明.txt')
