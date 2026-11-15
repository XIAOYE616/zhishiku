"""GPU 热度保持器：显卡驱动异常导致空闲约1分钟后推理速度骤降，
但连续请求时速度正常。本脚本定期发送极小推理请求保持显卡热度。
驱动修复后可删除本脚本。
用法: python gpu_warm_keeper.py [端口] [间隔秒] [模型名]
"""
import sys
import time
import urllib.request
import json

PORT = sys.argv[1] if len(sys.argv) > 1 else "11434"
INTERVAL = int(sys.argv[2]) if len(sys.argv) > 2 else 25
MODEL = sys.argv[3] if len(sys.argv) > 3 else "qwen2.5:7b"

def ping():
    body = json.dumps({
        "model": MODEL,
        "prompt": "hi",
        "stream": False,
        "keep_alive": "2h",
        "options": {"num_predict": 1},
    }).encode()
    req = urllib.request.Request(
        f"http://127.0.0.1:{PORT}/api/generate",
        data=body, headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        r.read()

def main():
    print(f"热度保持器已启动: 端口{PORT} 每{INTERVAL}秒一次心跳", flush=True)
    while True:
        t0 = time.perf_counter()
        try:
            ping()
            dt = time.perf_counter() - t0
            print(f"心跳 OK ({dt:.1f}s)", flush=True)
        except Exception as e:
            print(f"心跳失败: {e}", flush=True)
        time.sleep(max(1, INTERVAL - (time.perf_counter() - t0)))

if __name__ == "__main__":
    main()
