"""Kurage 切り抜き（kkirinuki）の API と画面。

  GET  /                          画面（社内のサーバーで使うとき）
  POST /api/jobs                  動画を受け付ける（file＝動画ファイル／sample＝見本／url＝動画の URL※許可したときだけ）
  GET  /api/jobs/{id}             進み具合・選んだ場所・テロップ
  POST /api/jobs/{id}/edit        選んだ場所・見出し・テロップを直して作り直す
  GET  /api/jobs/{id}/file/{name} digest.mp4 / short.mp4 / *.jpg
  GET  /api/health

KKIRINUKI_API_TOKEN を設定したときは、API に X-KKIRINUKI-TOKEN が要る（公開デモでは PHP が付ける）。
付属の画面は、合言葉を POST /api/login に1回送り、Cookie（合言葉そのものではない・30日）で通る。
動画は1本ずつ順番に処理する（GPU と CPU を取り合わないように）。
"""
import asyncio
import hashlib
import hmac
import ipaddress
import json
import os
import queue
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import traceback
from collections import defaultdict, deque
from pathlib import Path

from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kkirinuki import engine  # noqa: E402


def load_env():
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


load_env()
JOBS = Path(os.environ.get("KKIRINUKI_JOBS", ROOT / "outputs" / "jobs")); JOBS.mkdir(parents=True, exist_ok=True)
SAMPLES = ROOT / "samples"
TOKEN = os.environ.get("KKIRINUKI_API_TOKEN", "").strip()
ENGINES = [e for e in os.environ.get("KKIRINUKI_ENGINES", "ollama").split(",") if e]   # 使える AI
PASS_ENGINES = {e for e in os.environ.get("KKIRINUKI_PASS_ENGINES", "").split(",") if e}   # 合言葉が要る AI
PASSCODE = os.environ.get("KKIRINUKI_PASSCODE", "")
PASS_DAILY = int(os.environ.get("KKIRINUKI_PASS_DAILY", "20"))
HOURLY_PER_IP = int(os.environ.get("KKIRINUKI_HOURLY_PER_IP", "0"))   # 0＝制限なし
MAX_SEC = int(os.environ.get("KKIRINUKI_MAX_SECONDS", "1800"))
MAX_MB = int(os.environ.get("KKIRINUKI_MAX_MB", "2000"))
ALLOW_URL = os.environ.get("KKIRINUKI_ALLOW_URL", "1") == "1"
MAX_QUEUE = int(os.environ.get("KKIRINUKI_MAX_QUEUE", "20"))
YTDLP = os.environ.get("KKIRINUKI_YTDLP") or str(Path(sys.executable).with_name("yt-dlp"))

app = FastAPI(title="Kurage 切り抜き")
q: "queue.Queue[tuple[str, str]]" = queue.Queue()
lock = threading.Lock()
recent = defaultdict(deque)
FILES = {"digest.mp4", "short.mp4", "digest.jpg", "short.jpg"}


# ---- 合言葉（KKIRINUKI_API_TOKEN）。空なら、ここは何もしない ----
COOKIE, COOKIE_DAYS = "kkirinuki_auth", 30
LOGIN_TRIES, HEADER_TRIES, TRY_SEC = 10, 30, 900   # 同じ所からの間違いは15分でこの回数まで（画面とヘッダは別に数える）
# Cookie の署名の鍵。合言葉から作るので、合言葉を変えて起動し直すと、前の Cookie は使えなくなる
COOKIE_KEY = hashlib.scrypt(TOKEN.encode(), salt=b"kkirinuki-ui", n=2 ** 14, r=8, p=1) if TOKEN else b""
wrong = {}
wrong_lock = threading.Lock()


def client(request):
    """間違いを数える単位。送り手が自由に書けるヘッダ（X-Client-IP など）は使わない。IPv6 は /64 でまとめる。"""
    h = request.client.host if request.client else ""
    try:
        a = ipaddress.ip_address(h)
        return h if a.version == 4 else str(ipaddress.ip_network(f"{h.split('%')[0]}/64", strict=False))
    except ValueError:
        return h


def check_token(request, kind, given, limit):
    """合言葉を比べる。数えるのと比べるのを同じ lock の中でするので、同時に送っても上限を超えて試せない。"""
    now, key = time.time(), (kind, client(request))
    with wrong_lock:
        if len(wrong) > 5000:
            for k in [k for k, v in wrong.items() if v[-1] < now - TRY_SEC]:
                del wrong[k]
        dq = [x for x in wrong.get(key, []) if x > now - TRY_SEC]
        if len(dq) >= limit:
            raise HTTPException(429, "合言葉の間違いが続いたため、止めています。15分ほど待ってからお試しください")
        if hmac.compare_digest(given, TOKEN.encode()):
            return True
        wrong[key] = dq + [now]
        return False


def cookie_sign(until):
    return hmac.new(COOKIE_KEY, f"kkirinuki-ui:{until}".encode(), "sha256").hexdigest()


def cookie_ok(request):
    m = re.fullmatch(r"([0-9]{10})\.([0-9a-f]{64})", request.cookies.get(COOKIE, ""))
    return bool(m) and int(m[1]) > time.time() and hmac.compare_digest(m[2], cookie_sign(m[1]))


def auth(tok, request):
    """ヘッダの合言葉か、画面で合言葉を入れたときの Cookie で通す。"""
    if not TOKEN:
        return
    if tok:
        if check_token(request, "header", tok.encode("latin-1", "replace"), HEADER_TRIES):
            return
    elif cookie_ok(request) and (request.method == "GET" or request.headers.get("x-kkirinuki-ui") == "1"):
        return   # 送信は、付属の画面が付けるヘッダも要る（よそのページや、同じサーバーの別のシステムの画面から送らせない）
    raise HTTPException(403, "forbidden")


def reason(e):
    """画面に出す失敗の理由。コマンドやサーバーの中の場所は出さない（くわしくは error.txt）。"""
    if isinstance(e, (RuntimeError, ValueError)) and str(e) and "/" not in str(e):
        return str(e)[:400]
    return "動画を処理できませんでした。くわしい理由は、サーバーの outputs/jobs/<番号>/error.txt にあります"


def jpath(jid):
    if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{6}", jid or ""):
        raise HTTPException(404, "not found")
    p = JOBS / jid
    if not (p / "job.json").exists():
        raise HTTPException(404, "not found")
    return p


def read(p):
    return json.loads((p / "job.json").read_text(encoding="utf-8"))


def write(p, d):
    tmp = p / "job.json.tmp"; tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8"); tmp.replace(p / "job.json")


def step(p, msg):
    with lock:
        d = read(p); d.setdefault("log", []).append([round(time.time() - d["created"], 1), msg]); write(p, d)


def pass_used_today():
    day = time.strftime("%Y%m%d"); n = 0
    for f in JOBS.glob(f"{day}-*/job.json"):
        try:
            n += json.loads(f.read_text(encoding="utf-8")).get("engine") in PASS_ENGINES
        except Exception:
            pass
    return n


def duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def worker():
    while True:
        jid, kind = q.get()
        p = JOBS / jid
        try:
            with lock:
                d = read(p); d["status"] = "running"; write(p, d)
            if kind == "full":
                d = read(p)
                if d.get("url") and not (p / "src.mp4").exists():
                    step(p, "動画を取り込んでいます")
                    r = subprocess.run([YTDLP, "-q", "--no-playlist", "-f", "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080]/b",
                                        "--merge-output-format", "mp4", "-o", str(p / "src.mp4"), d["url"]], capture_output=True, text=True, timeout=900)
                    if not (p / "src.mp4").exists():
                        raise RuntimeError("動画を取り込めませんでした: " + (r.stderr or "")[-200:])
                sec = duration(p / "src.mp4")
                if sec <= 0 or sec > MAX_SEC:
                    raise RuntimeError(f"動画の長さは {MAX_SEC // 60} 分までです（{int(sec)} 秒）")
                step(p, f"文字起こしをしています（{int(sec // 60)}分{int(sec % 60)}秒の動画）")
                info = engine.transcribe(p)
                step(p, f"文字起こしが終わりました（{info['lines']}行・{info['device']}）。AI が面白い部分を選んでいます")
                engine.pick(p)
            step(p, "切り抜いて、テロップを入れています")
            done = engine.render(p)
            with lock:
                d = read(p); d["status"] = "done"; d["result"] = done; d["finished"] = time.time(); write(p, d)
            step(p, "できあがりました")
        except Exception as e:
            (p / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
            with lock:
                d = read(p); d["status"] = "failed"; d["error"] = reason(e); write(p, d)
        finally:
            q.task_done()


threading.Thread(target=worker, daemon=True).start()
for f in JOBS.glob("*/job.json"):   # 再起動の前に途中だったものは失敗にする
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("status") in ("queued", "running"):
            d["status"] = "failed"; d["error"] = "サーバーの再起動で止まりました。もう一度お試しください"; f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


async def login(request: Request, token: str = Form("")):
    if request.headers.get("x-kkirinuki-ui") != "1":
        raise HTTPException(403, "forbidden")
    if not check_token(request, "login", token.strip().encode(), LOGIN_TRIES):
        await asyncio.sleep(0.5)
        raise HTTPException(403, "合言葉が違います")
    until = str(int(time.time()) + COOKIE_DAYS * 86400)
    https = request.url.scheme == "https" or request.headers.get("origin", "").startswith("https://")   # 前段（nginx など）で https にしているときも
    res = JSONResponse({"ok": True}, headers={"Cache-Control": "no-store"})
    res.set_cookie(COOKIE, f"{until}.{cookie_sign(until)}", max_age=COOKIE_DAYS * 86400, httponly=True, samesite="strict", secure=https)
    return res


if TOKEN:   # 合言葉を設定したときだけ口を開ける
    app.post("/api/login", include_in_schema=False)(login)


@app.get("/api/health")
def health(request: Request):
    return {**({"need_token": True} if TOKEN and not request.headers.get("x-kkirinuki-token") and not cookie_ok(request) else {}),
            "ok": True, "queue": q.qsize(), "engines": ENGINES, "pass_engines": sorted(PASS_ENGINES), "allow_url": ALLOW_URL,
            "max_seconds": MAX_SEC, "samples": sorted(x.stem for x in SAMPLES.glob("*.mp4"))}


@app.post("/api/jobs")
async def create(request: Request, file: UploadFile | None = File(None), sample: str = Form(""), url: str = Form(""),
                 engine_name: str = Form("ollama", alias="engine"), passcode: str = Form(""), title: str = Form(""),
                 glossary: str = Form(""), credit: str = Form(""), face: str = Form("auto"), want: str = Form("both"),
                 x_kkirinuki_token: str = Header(""), x_client_ip: str = Header("")):
    auth(x_kkirinuki_token, request)
    if engine_name not in ENGINES:
        raise HTTPException(400, "この AI は選べません")
    if engine_name in PASS_ENGINES:
        if not PASSCODE or not hmac.compare_digest(passcode, PASSCODE):
            raise HTTPException(403, "この AI は合言葉が必要です")
        if pass_used_today() >= PASS_DAILY:
            raise HTTPException(429, "今日の回数を使い切りました")
    ip = x_client_ip or (request.client.host if request.client else "")
    if HOURLY_PER_IP:
        dq = recent[ip]
        while dq and dq[0] < time.time() - 3600:
            dq.popleft()
        if len(dq) >= HOURLY_PER_IP:
            raise HTTPException(429, "1時間あたりの回数を超えました。しばらくしてからお試しください")
    if q.qsize() >= MAX_QUEUE:
        raise HTTPException(503, "順番待ちがいっぱいです。少し待ってからお試しください")
    if face not in ("auto", "left", "right"):
        face = "auto"
    jid = time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3)
    p = JOBS / jid; p.mkdir(parents=True)
    src = p / "src.mp4"; u = ""
    meta = {}
    if sample:
        sp = SAMPLES / f"{re.sub(r'[^a-z0-9_-]', '', sample)}.mp4"
        if not sp.exists():
            shutil.rmtree(p); raise HTTPException(400, "見本が見つかりません")
        shutil.copy(sp, src)
        mj = sp.with_suffix(".json")
        meta = json.loads(mj.read_text(encoding="utf-8")) if mj.exists() else {}
    elif file is not None and file.filename:
        n = 0
        with open(src, "wb") as f:
            while chunk := await file.read(1 << 20):
                n += len(chunk)
                if n > MAX_MB << 20:
                    f.close(); shutil.rmtree(p); raise HTTPException(413, f"動画は {MAX_MB}MB までです")
                f.write(chunk)
    elif url:
        if not ALLOW_URL:
            shutil.rmtree(p); raise HTTPException(400, "このサーバーでは URL からの取り込みを止めています")
        if not re.match(r"https?://", url):
            shutil.rmtree(p); raise HTTPException(400, "URL が正しくありません")
        u = url
    else:
        shutil.rmtree(p); raise HTTPException(400, "動画を選んでください")
    o = {"engine": engine_name, "title": (title or meta.get("title", ""))[:200], "glossary": (glossary or meta.get("glossary", ""))[:600],
         "summary": meta.get("summary", "")[:800], "credit": (credit or meta.get("credit", ""))[:80], "face": meta.get("face", face),
         "digest": want in ("both", "digest"), "short": want in ("both", "short")}
    (p / "options.json").write_text(json.dumps(o, ensure_ascii=False), encoding="utf-8")
    write(p, {"id": jid, "status": "queued", "created": time.time(), "engine": engine_name, "url": u, "sample": sample, "ip": ip, "log": []})
    if HOURLY_PER_IP:
        recent[ip].append(time.time())
    q.put((jid, "full"))
    return {"id": jid, "queue": q.qsize()}


@app.get("/api/jobs/{jid}")
def job(jid: str, request: Request, x_kkirinuki_token: str = Header("")):
    auth(x_kkirinuki_token, request)
    p = jpath(jid); d = read(p)
    out = {k: d.get(k) for k in ("id", "status", "log", "result", "error", "engine")}
    if (p / "pick.json").exists() and (p / "transcript.json").exists():
        t = json.loads((p / "transcript.json").read_text(encoding="utf-8"))
        out["pick"] = json.loads((p / "pick.json").read_text(encoding="utf-8"))
        out["transcript"] = t
    if d.get("status") == "queued":
        out["ahead"] = q.qsize()
    return out


@app.post("/api/jobs/{jid}/edit")
async def edit(jid: str, request: Request, x_kkirinuki_token: str = Header("")):
    """画面で直した選び方（digest / short / fix）を受け取り、作り直す（文字起こしと AI はやり直さない）。"""
    auth(x_kkirinuki_token, request)
    p = jpath(jid); d = read(p)
    if d.get("status") in ("queued", "running"):
        raise HTTPException(409, "作業中です")
    body = await request.json()
    t = json.loads((p / "transcript.json").read_text(encoding="utf-8")); n = len(t)
    def check(cs, name, most):   # 使えない場所は、黙って外さずに、どこを直せばよいかを返す
        if len(cs) > most:
            raise HTTPException(400, f"{name}の場所は{most}か所までです")
        for k, c in enumerate(cs, 1):
            if not isinstance(c, dict) or not (0 <= int(c.get("from", -1)) < n and 0 <= int(c.get("to", -1)) < n):
                raise HTTPException(400, f"{name}の{k}番目の場所を選び直してください")
            if int(c["from"]) > int(c["to"]):
                raise HTTPException(400, f"{name}の{k}番目は、「から」が「まで」より後ろになっています")
            sec = t[int(c["to"])]["end"] - t[int(c["from"])]["start"]
            if sec > 60:
                raise HTTPException(400, f"{name}の{k}番目が{sec:.0f}秒あります。1か所は60秒までです")
        return cs
    dg = check(body.get("digest", []), "ダイジェスト", 10)
    sh = body.get("short") or {}
    sc = check(sh.get("clips", []), "ショート", 5)
    if not dg and not sc:
        raise HTTPException(400, "使う場所が1つもありません")
    if len([x for x in str(sh.get("title", "")).split("\n") if x.strip()]) > 2:
        raise HTTPException(400, "ショートのタイトルは2行までです（改行は1つ）")
    fix = {str(k): {"text": str(v.get("text", ""))[:80], "em": [str(x)[:20] for x in (v.get("em") or [])][:3]}
           for k, v in (body.get("fix") or {}).items() if str(k).isdigit() and isinstance(v, dict)}
    pk = json.loads((p / "pick.json").read_text(encoding="utf-8"))
    pk.update({"digest": [{"from": int(c["from"]), "to": int(c["to"]), "title": str(c.get("title", ""))[:20]} for c in dg],
               "short": {"title": str(sh.get("title", ""))[:30], "clips": [{"from": int(c["from"]), "to": int(c["to"])} for c in sc]}})
    pk["fix"].update(fix)
    (p / "pick.json").write_text(json.dumps(pk, ensure_ascii=False, indent=1), encoding="utf-8")
    with lock:
        d["status"] = "queued"; d.pop("error", None); write(p, d)
    q.put((jid, "render"))
    return {"id": jid, "queue": q.qsize()}


@app.get("/api/jobs/{jid}/file/{name}")
def file(jid: str, name: str, request: Request, x_kkirinuki_token: str = Header("")):
    auth(x_kkirinuki_token, request)
    if name not in FILES:
        raise HTTPException(404, "not found")
    f = jpath(jid) / name
    if not f.exists():
        raise HTTPException(404, "not found")
    return FileResponse(f, media_type="video/mp4" if name.endswith(".mp4") else "image/jpeg")


@app.get("/", response_class=HTMLResponse)
def index():
    return (ROOT / "web" / "index.html").read_text(encoding="utf-8")


@app.get("/app.js")
def appjs():
    return FileResponse(ROOT / "web" / "app.js", media_type="text/javascript")


@app.get("/kk.css")
def css():
    return FileResponse(ROOT / "web" / "kk.css", media_type="text/css")


# ---- AI の窓口（MCP・読むだけ・2026-12-05） ----
# 手元の kkirinuki_mcp.py（stdio の MCP サーバー）から POST /mcp {cmd,args,agent}・ヘッダ X-KKIRINUKI-MCP-TOKEN で呼ぶ。
# KKIRINUKI_MCP_TOKEN（32字以上）が無ければ閉じている（404）。読めるのは動画ごとの進み具合・AI が選んだ場所と見出し・
# ショートのタイトル・文字起こしだけ。動画を受け付ける・作り直す・消す口は無い。送り手の IP は返さない。
# 呼び出しは outputs/jobs/mcp_log.jsonl に残す。
MCP_TOKEN = os.environ.get("KKIRINUKI_MCP_TOKEN", "")


def _mcp_job(p):
    d = read(p)
    out = {"id": d.get("id"), "status": d.get("status"), "created": time.strftime("%Y-%m-%d %H:%M", time.localtime(d.get("created", 0))),
           "engine": d.get("engine"), "source": d.get("sample") or ("URL" if d.get("url") else "アップロード"), "result_seconds": d.get("result"), "error": d.get("error")}
    if (p / "pick.json").exists() and (p / "transcript.json").exists():
        t = json.loads((p / "transcript.json").read_text(encoding="utf-8"))
        pk = json.loads((p / "pick.json").read_text(encoding="utf-8"))
        span = lambda a, b: {"start": t[a]["start"], "end": t[b]["end"], "text": " ".join(x["text"] for x in t[a:b + 1])} if 0 <= a <= b < len(t) else None
        out["digest"] = [dict(title=c.get("title"), **(span(c["from"], c["to"]) or {})) for c in pk.get("digest", [])]
        sh = pk.get("short") or {}
        out["short"] = {"title": sh.get("title"), "clips": [span(c["from"], c["to"]) for c in sh.get("clips", [])]}
    return out


@app.post("/mcp")
async def mcp(request: Request, x_kkirinuki_mcp_token: str = Header("")):
    if len(MCP_TOKEN) < 32:
        return JSONResponse({"ok": False, "error": "not found"}, status_code=404)
    if not x_kkirinuki_mcp_token or not hmac.compare_digest(x_kkirinuki_mcp_token, MCP_TOKEN):
        await asyncio.sleep(0.3)
        return JSONResponse({"ok": False, "error": "トークンが違います"}, status_code=401)
    try:
        body = await request.json()
    except Exception:
        body = None
    if not isinstance(body, dict) or body.get("cmd") not in ("jobs", "job", "transcript"):
        return JSONResponse({"ok": False, "error": "使えるのは jobs・job・transcript です"}, status_code=400)
    cmd, args = body["cmd"], body.get("args") if isinstance(body.get("args"), dict) else {}
    with (JOBS / "mcp_log.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "agent": str(body.get("agent", ""))[:60], "cmd": cmd, "id": str(args.get("id", ""))[:30]}, ensure_ascii=False) + "\n")
    if cmd == "jobs":
        limit = max(1, min(int(args.get("limit") or 20), 100))
        rows = []
        for f in sorted(JOBS.glob("*/job.json"), reverse=True)[:limit]:
            d = json.loads(f.read_text(encoding="utf-8"))
            rows.append({"id": d.get("id"), "status": d.get("status"), "created": time.strftime("%Y-%m-%d %H:%M", time.localtime(d.get("created", 0))),
                         "source": d.get("sample") or ("URL" if d.get("url") else "アップロード"), "result_seconds": d.get("result")})
        return {"ok": True, "result": rows}
    try:
        p = jpath(str(args.get("id", "")))
    except HTTPException:
        return JSONResponse({"ok": False, "error": "その id の動画はありません（kk_jobs の id）"}, status_code=404)
    if cmd == "job":
        return {"ok": True, "result": _mcp_job(p)}
    if not (p / "transcript.json").exists():
        return JSONResponse({"ok": False, "error": "まだ文字起こしができていません"}, status_code=404)
    t = json.loads((p / "transcript.json").read_text(encoding="utf-8"))
    return {"ok": True, "result": [{"start": x["start"], "end": x["end"], "text": x["text"]} for x in t]}
