#!/usr/bin/env python3
"""Kurage 切り抜き（kkirinuki）— MCP サーバー（手元の PC に置くブリッジ・標準ライブラリだけ・読むだけ・2026-12-05）。

社内のサーバーで動いている kkirinuki（app/server.py）の AI の窓口（POST /mcp）を、Claude Code / Claude Desktop / Codex などの AI につなぐ。
  - kk_jobs        … 受け付けた動画の一覧（新しい順・進み具合・できた動画の長さ）
  - kk_job         … 動画1本の、AI が選んだ場所と見出し（その部分の文字起こし）・ショートのタイトル
  - kk_transcript  … 動画1本の文字起こし（時刻つき）
動画を受け付ける・作り直す・消す口は無い。送り手の IP は返さない。呼び出しはサーバーの outputs/jobs/mcp_log.jsonl に残る。

サーバー側の準備: .env に KKIRINUKI_MCP_TOKEN=（python3 -c "import secrets;print(secrets.token_hex(32))" で作った文字列）を入れて起動し直す。
手元の PC での登録（Claude Code）:
  claude mcp add kkirinuki -e KKIRINUKI_URL=http://<サーバー>:18391 -e KKIRINUKI_TOKEN=（合言葉） -- python3 /path/to/kkirinuki_mcp.py
社外から使うときは KKIRINUKI_URL を https にする（合言葉が平文で流れないように）。AI の名前を記録に残すとき: -e KKIRINUKI_AGENT=Claude
プロトコル: MCP stdio transport（JSON-RPC 2.0・1行1メッセージ）。
"""
import json
import os
import sys
import urllib.error
import urllib.request

URL = os.environ.get("KKIRINUKI_URL", "").rstrip("/")
TOKEN = os.environ.get("KKIRINUKI_TOKEN", "")
AGENT = os.environ.get("KKIRINUKI_AGENT", "AI")[:60]
if not URL or not TOKEN:
    sys.exit("KKIRINUKI_URL と KKIRINUKI_TOKEN を環境変数で渡してください")
if not (URL.startswith("https://") or URL.startswith("http://127.0.0.1") or URL.startswith("http://localhost")
        or URL.startswith("http://192.168.") or URL.startswith("http://10.")):
    sys.exit("KKIRINUKI_URL は https:// か社内の LAN の http:// で指定してください（合言葉が平文で流れるため）")

ID = {"type": "string", "description": "動画の id（kk_jobs の id）"}
TOOLS = [
    {"name": "kk_jobs", "description": "受け付けた動画の一覧（新しい順）。進み具合（queued/running/done/failed）・元の動画・できたダイジェストとショートの長さ（秒）。",
     "inputSchema": {"type": "object", "properties": {"limit": {"type": "integer", "description": "件数（既定20・最大100）"}}}},
    {"name": "kk_job", "description": "動画1本の結果。AI がダイジェストに選んだ場所ごとの見出しと時刻とその部分の文字起こし、ショートのタイトルと使った場所。",
     "inputSchema": {"type": "object", "properties": {"id": ID}, "required": ["id"]}},
    {"name": "kk_transcript", "description": "動画1本の文字起こし（行ごとの開始・終了の秒と文）。", "inputSchema": {"type": "object", "properties": {"id": ID}, "required": ["id"]}},
]
MAP = {"kk_jobs": "jobs", "kk_job": "job", "kk_transcript": "transcript"}


def api(cmd, args):
    rq = urllib.request.Request(URL + "/mcp", data=json.dumps({"cmd": cmd, "args": args, "agent": AGENT}, ensure_ascii=False).encode(),
                                headers={"Content-Type": "application/json", "X-KKIRINUKI-MCP-TOKEN": TOKEN})
    try:
        body = urllib.request.urlopen(rq, timeout=30).read()
    except urllib.error.HTTPError as e:
        body = e.read()
    except OSError as e:
        return False, f"サーバーにつながりません: {e}"
    try:
        j = json.loads(body)
    except ValueError:
        return False, "API の応答が JSON ではありません。KKIRINUKI_URL と、サーバーの KKIRINUKI_MCP_TOKEN を確かめてください"
    if not j.get("ok"):
        return False, str(j.get("error", "エラー"))
    return True, json.dumps(j["result"], ensure_ascii=False, indent=1)


def send(o):
    sys.stdout.write(json.dumps(o, ensure_ascii=False) + "\n"); sys.stdout.flush()


for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    try:
        m = json.loads(line)
    except ValueError:
        send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}); continue
    mid, method = m.get("id"), m.get("method", "")
    if mid is None:
        continue
    if method == "initialize":
        send({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": (m.get("params") or {}).get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
              "serverInfo": {"name": "kkirinuki", "version": "1.0.0"},
              "instructions": "Kurage 切り抜き（動画のダイジェストとショートを自動で作る）を読むだけの窓口です。AI が選んだ場所・見出し・文字起こしを読んで、SNS の投稿文や概要欄の文を考える、見出しの直し方を考える、といった使い方をします。動画を受け付ける・作り直す・消すことはできません。呼び出しはサーバーに記録されます。"}})
    elif method == "ping":
        send({"jsonrpc": "2.0", "id": mid, "result": {}})
    elif method == "tools/list":
        send({"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}})
    elif method == "tools/call":
        p = m.get("params") or {}
        name = p.get("name", "")
        if name not in MAP:
            send({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": f"この道具は使えません: {name}"}], "isError": True}}); continue
        ok, text = api(MAP[name], p.get("arguments") or {})
        send({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": text}], "isError": not ok}})
    else:
        send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Method not found: {method}"}})
