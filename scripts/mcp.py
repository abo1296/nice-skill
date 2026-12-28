"""极简 MCP stdio-less 调用助手：POST JSON-RPC 到 ArcReel 的 /mcp 端点，打印工具返回文本。"""

import base64
import json
import mimetypes
import os
import re
import sys
import tempfile
import time
import urllib.request

URL = "http://localhost:1241/mcp"


def _load_key() -> str:
    """token 只从环境变量或用户目录的 .arcreel_token 读，不写死在源码里。"""
    key = (os.environ.get("ARCREEL_TOKEN") or "").strip()
    if key:
        return key
    path = os.path.join(os.path.expanduser("~"), ".arcreel_token")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


KEY = _load_key()


def call(tool: str, args: dict) -> dict:
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": tool, "arguments": args},
    }
    req = urllib.request.Request(
        URL,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json, text/event-stream",
            "Authorization": f"Bearer {KEY}",
        },
    )
    with urllib.request.urlopen(req, timeout=600) as r:
        raw = r.read().decode("utf-8", "replace")

    m = re.search(r"^data: (.*)$", raw, re.M)
    payload = json.loads(m.group(1)) if m else json.loads(raw)

    if "error" in payload:
        return {"_rpc_error": payload["error"]}

    result = payload.get("result", {})
    out = {}
    if result.get("structuredContent"):
        out = result["structuredContent"]
    images = []
    for c in result.get("content", []):
        if c.get("type") == "text":
            out["_text"] = c["text"]
        elif c.get("type") == "image" and c.get("data"):
            # MCP 图片块默认不可见；落盘后才能用 Read 直接看图（联系表/分镜预览）。
            raw = base64.b64decode(c["data"])
            ext = mimetypes.guess_extension(c.get("mimeType") or "image/png") or ".png"
            directory = (os.environ.get("ARCREEL_MCP_IMAGE_DIR")
                         or os.path.join(tempfile.gettempdir(), "arcreel_mcp_images"))
            os.makedirs(directory, exist_ok=True)
            path = os.path.join(directory, "mcp_%s_%d_%d%s" % (
                time.strftime("%Y%m%d_%H%M%S"), time.time_ns() % 1000000,
                len(images) + 1, ext))
            with open(path, "wb") as fh:
                fh.write(raw)
            images.append(path)
    if images:
        out["_images"] = images
    if result.get("isError"):
        out["_isError"] = True
    return out


def main():
    tool = sys.argv[1]
    args = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
    res = call(tool, args)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
