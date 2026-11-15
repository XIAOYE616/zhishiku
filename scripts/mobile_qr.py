"""Generate a local QR page; no access token or account information is encoded."""
import html
import io
import sys
from pathlib import Path

import qrcode
import qrcode.image.svg


def main():
    url, output = sys.argv[1:3]
    certificate = sys.argv[3] if len(sys.argv)>3 else ''
    help_html = f'<p>首次使用语音，请先<a href="{html.escape(certificate,quote=True)}">下载本项目公开根证书</a>并在手机信任。</p><p>iPhone：设置 → 通用 → VPN与设备管理 → 安装描述文件；再到“关于本机 → 证书信任设置”启用。<br>Android：设置 → 安全/加密与凭据 → 安装 CA 证书（不同手机名称略有不同）。</p>' if certificate else ''
    image = qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage, box_size=8, border=4)
    buffer = io.BytesIO()
    image.save(buffer)
    svg = buffer.getvalue().decode().split('?>')[-1]
    page = f'''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>连接智识库手机端</title>
    <style>body{{font:16px "Microsoft YaHei",sans-serif;background:#faf9f6;text-align:center;color:#455c48;padding:50px 15px}}svg{{width:260px;max-width:90%;height:auto}}a{{color:inherit;overflow-wrap:anywhere}}p{{line-height:1.8}}</style>
    <h1>智识库 · 随身工作台</h1><p>手机与电脑连接同一 Wi-Fi，使用相机扫码。</p>{svg}<p><a href="{html.escape(url,quote=True)}">{html.escape(url)}</a></p>{help_html}<p>电脑服务需要保持开启。<br>IP 改变后，重新运行启动脚本生成二维码。</p>'''
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(page, encoding='utf-8')
    print(f'QR page: {target}')


if __name__ == '__main__':
    main()
