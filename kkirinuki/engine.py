"""Kurage 切り抜き（kkirinuki）の本体。動画から面白い部分を選び、テロップ付きのダイジェスト（横）とショート（縦）を作る。

  transcribe(job)  文字起こし（faster-whisper・単語ごとの時刻）。GPU が無ければ CPU で動く
  pick(job)        AI が切り抜く場所・見出し・タイトル・テロップの文・強調する言葉を選ぶ
  render(job)      ffmpeg で切ってつなぎ、テロップを重ねる。縦は顔を探して 9:16 に切り取る

作業フォルダ（job）に src.mp4 と options.json を置いて順に呼ぶ。出力は digest.mp4 / short.mp4。
テロップは Pillow で透明な PNG にして overlay で時間指定で重ねる（libass の無い ffmpeg でも動くように）。
"""
import difflib
import json
import os
import re
import shutil
import subprocess
import urllib.request
from pathlib import Path

FFMPEG = os.environ.get("KKIRINUKI_FFMPEG", "ffmpeg")
FONT_FILE = os.environ.get("KKIRINUKI_FONT", "/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc")


def opts(job: Path) -> dict:
    o = {"digest": True, "short": True, "digest_min": 60, "digest_max": 90, "short_max": 40,
         "face": "auto", "engine": "ollama", "credit": "", "title": "", "glossary": "", "summary": ""}
    if (job / "options.json").exists():
        o.update(json.loads((job / "options.json").read_text(encoding="utf-8")))
    return o


def log(job: Path, msg: str):
    with open(job / "log.txt", "a", encoding="utf-8") as f:
        f.write(msg + "\n")


# ---------- 1) 文字起こし ----------
HALLUCINATION = re.compile(r"(ご視聴ありがとうございました|ご清聴ありがとうございました|チャンネル登録(よろしくお願いします|お願いします)?|最後までご視聴いただきありがとうございました|おやすみなさい)+")
def transcribe(job: Path):
    from faster_whisper import WhisperModel
    probe = subprocess.run([re.sub(r"ffmpeg$", "ffprobe", FFMPEG), "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", str(job / "src.mp4")],
                           capture_output=True, text=True)
    if probe.returncode == 0 and not probe.stdout.strip():
        raise RuntimeError("この動画には音声が入っていません。人が話している動画を選んでください")
    wav = job / "audio.wav"
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", str(job / "src.mp4"), "-ac", "1", "-ar", "16000", str(wav)], check=True)
    name = os.environ.get("KKIRINUKI_WHISPER", "large-v3-turbo")
    try:
        model = WhisperModel(name, device="cuda", compute_type="float16")
        segs, info = model.transcribe(str(wav), language="ja", vad_filter=True, word_timestamps=True, beam_size=5)
        segs = list(segs)
        dev = "GPU"
    except Exception as e:   # GPU が無い・使えないときは CPU で
        log(job, f"GPU が使えないので CPU で文字起こしします（{str(e)[:80]}）")
        model = WhisperModel(name, device="cpu", compute_type="int8")
        segs, info = model.transcribe(str(wav), language="ja", vad_filter=True, word_timestamps=True, beam_size=5)
        segs = list(segs)
        dev = "CPU"
    out = [{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()} for s in segs if s.text.strip()]
    # Whisper は無音や終わりで、話していない決まり文句を作る（「ご視聴ありがとうございました」等・実測）。その行だけなら捨てる
    for x in out:   # 日本語の中の英字の略語は大文字に（mcp→MCP・ai→AI・3 d→3D）
        x["text"] = re.sub(r"(\d) ([a-zA-Z])(?![a-zA-Z])", r"\1\2", x["text"])
        x["text"] = re.sub(r"(?<![A-Za-z])[a-z0-9]{0,2}[a-z]{1,3}(?![A-Za-z])", lambda m: m.group(0).upper() if len(m.group(0)) <= 4 and m.group(0).isascii() else m.group(0), x["text"])
        x["text"] = re.sub(r"(\d)D\b", r"\1D", x["text"])
    out = [x for x in out if not HALLUCINATION.fullmatch(re.sub(r"[\s。、！!．.]", "", x["text"]))]
    (job / "transcript.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    wav.unlink(missing_ok=True)
    if not out:
        raise RuntimeError("話している声を見つけられませんでした。人が話している動画を選んでください")
    return {"lines": len(out), "duration": round(info.duration), "device": dev}


# ---------- 2) AI が選ぶ ----------
def prompt(t, o) -> str:
    lines = "\n".join(f"[{i}] {s['start']:.1f}-{s['end']:.1f} {s['text']}" for i, s in enumerate(t))
    return f"""あなたは YouTube の切り抜き動画の編集者です。次は動画「{o.get('title', '')}」の文字起こし（[番号] 開始秒-終了秒 発言）です。音声認識なので聞き間違いがあります。{o.get('glossary', '')}
内容の要約：{o.get('summary', '')}

見た人が「面白い・人柄が伝わる・本音が出ている・役に立つ」と感じる部分を選んでください。ファイルの読み書きやコマンドの実行はせず、答えは JSON だけを書いてください。

決まり：
- digest：横長のダイジェスト用に4〜6か所。1か所は8〜20秒（終了秒−開始秒）、合計{o['digest_min']}〜{o['digest_max']}秒。文の始まりから終わりまで。時間の順。各か所に左上に出す見出し（12文字以内）。
- short：縦のショート用に、いちばん面白い2〜3か所（1か所10〜18秒、合計{o['short_max'] - 15}〜{o['short_max']}秒）と、上に大きく出すタイトル（2行・各9文字以内・\\nで改行）。
- fix：digest と short で使う行すべてについて、テロップの文（聞き間違いを直し、意味は変えず、言いよどみ「なんか」「あの」は減らしてよい・1行24文字以内）と、強調して色を変える言葉（その文の中の言葉そのまま・0〜2個）。
- 行番号は文字起こしの番号。from と to はその区間の最初と最後の行。

JSON の形：
{{"digest":[{{"from":0,"to":0,"title":""}}],"short":{{"title":"1行目\\n2行目","clips":[{{"from":0,"to":0}}]}},"fix":{{"行番号":{{"text":"","em":[""]}}}}}}

文字起こし：
{lines}"""


def ask(q: str, o: dict, job: Path) -> str:
    eng = o.get("engine", "ollama")
    if eng == "ollama":   # 自社サーバーの LLM（gemma4 など）。動画の中身を外に出さない
        body = {"model": os.environ.get("KKIRINUKI_OLLAMA_MODEL", "gemma4:12b-it-qat"), "stream": False, "think": False, "format": "json",
                "options": {"temperature": 0.3, "num_predict": 5000, "num_ctx": 16384}, "messages": [{"role": "user", "content": q}]}
        req = urllib.request.Request(os.environ.get("KKIRINUKI_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/") + "/api/chat",
                                     data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=900) as r:
            return json.loads(r.read())["message"]["content"]
    if eng == "openai":   # OpenAI 互換の API
        body = {"model": os.environ.get("KKIRINUKI_OPENAI_MODEL", "gpt-4.1-mini"), "messages": [{"role": "user", "content": q}],
                "response_format": {"type": "json_object"}, "temperature": 0.3}
        req = urllib.request.Request(os.environ.get("KKIRINUKI_OPENAI_BASE", "https://api.openai.com/v1").rstrip("/") + "/chat/completions",
                                     data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "Authorization": "Bearer " + os.environ.get("KKIRINUKI_OPENAI_KEY", "")})
        with urllib.request.urlopen(req, timeout=900) as r:
            return json.loads(r.read())["choices"][0]["message"]["content"]
    if eng in ("codex", "claude"):   # お客様が契約している CLI（Codex / Claude Code）
        if eng == "codex":
            binp = os.environ.get("KKIRINUKI_CODEX_BIN") or shutil.which("codex") or "codex"
            out = (job / "ai-answer.txt").resolve()
            cmd = [binp, "exec", "--skip-git-repo-check", "--ephemeral", "-s", "read-only", "-m",
                   os.environ.get("KKIRINUKI_CODEX_MODEL", "gpt-6-sol"), "-o", str(out), "-"]
        else:
            binp = os.environ.get("KKIRINUKI_CLAUDE_BIN") or shutil.which("claude") or "claude"
            out = None
            cmd = [binp, "-p", "--output-format", "text"]
        env = dict(os.environ, PATH=os.path.dirname(binp) + ":" + os.environ.get("PATH", ""))
        r = subprocess.run(cmd, input=q, capture_output=True, text=True, timeout=900, cwd=str(job.resolve()), env=env)
        if out and out.exists():
            return out.read_text(encoding="utf-8")
        if r.returncode != 0 and not r.stdout:
            raise RuntimeError(f"{eng} が失敗しました: {(r.stderr or '')[-300:]}")
        return r.stdout
    raise ValueError("engine は ollama / openai / codex / claude のどれか")


def fit(c, t, lo, hi):
    """AI が決まりの長さを外したら、コードで長さに収める。逆さなら入れ替え、短ければ後ろへ伸ばし、長ければ頭から hi 秒まで。"""
    try:
        a, b = int(c["from"]), int(c["to"])
    except (KeyError, TypeError, ValueError):
        return None
    a, b = sorted((max(0, min(a, len(t) - 1)), max(0, min(b, len(t) - 1))))
    while b + 1 < len(t) and t[b]["end"] - t[a]["start"] < lo:
        b += 1
    e = a
    while e + 1 <= b and t[e + 1]["end"] - t[a]["start"] <= hi:
        e += 1
    if t[e]["end"] - t[a]["start"] < lo - 2:
        return None
    return {**c, "from": a, "to": e}


def _pick_once(job: Path):
    t = json.loads((job / "transcript.json").read_text(encoding="utf-8"))
    o = opts(job)
    # 短い動画では、ダイジェストが元とほぼ同じ長さにならないよう、元の長さの半分ほどに縮める
    total = t[-1]["end"] if t else 0
    if total and total < o["digest_max"] * 2:
        o["digest_max"] = max(30, int(total * 0.5))
        o["digest_min"] = max(24, min(o["digest_min"], int(total * 0.35)))
        o["short_max"] = min(o["short_max"], max(30, int(total * 0.35)))
    r, err = None, ""
    for attempt in range(3):   # 崩れた JSON を返す AI がある（gemma4 で実測）。読めなければ聞き直す
        txt = ask(prompt(t, o), o, job)
        (job / f"ai-answer-{attempt + 1}.txt").write_text(txt, encoding="utf-8")
        m = re.search(r"\{.*\}", txt, re.S)
        try:
            r = json.loads(m.group(0)) if m else None
        except json.JSONDecodeError as e:
            err = str(e); r = None
        if isinstance(r, dict) and r.get("digest") is not None:
            break
        log(job, f"AI の答えが読めなかったので聞き直します（{attempt + 1}回目・{err[:60]}）")
    if not isinstance(r, dict):
        raise RuntimeError("AI の答えを読めませんでした。もう一度お試しください")
    # 行番号の代わりに秒で答える AI がある（gemma4 で実測）。小数や行数を超える値は秒とみなして行番号に直す
    n = len(t)
    def as_secs(vals):
        return any((isinstance(v, float) and v != int(v)) or (isinstance(v, (int, float)) and v >= n) for v in vals)
    def line_at(sec, end=False):
        idx = [i for i, s in enumerate(t) if (s["start"] < sec if end else s["end"] > sec)]
        return (idx[-1] if end else idx[0]) if idx else (n - 1 if end else 0)
    clips = r.get("digest", []) + (r.get("short") or {}).get("clips", [])
    if as_secs([c.get(k) for c in clips for k in ("from", "to") if c.get(k) is not None]):
        for c in clips:
            c["from"], c["to"] = line_at(float(c["from"])), line_at(float(c["to"]), end=True)
        fx = {}
        for k, v in (r.get("fix") or {}).items():
            try:
                sec = float(k)
            except ValueError:
                continue
            fx[str(min(range(n), key=lambda i: abs(t[i]["start"] - sec)))] = v
        r["fix"] = fx
    r["digest"] = sorted([x for x in (fit(c, t, 8, 22) for c in r.get("digest", [])) if x], key=lambda c: c["from"])
    # 重なる場所は同じ部分が2回流れるので、後ろのほうを捨てる（gemma4 で実測）
    keep = []
    for c in r["digest"]:
        if not keep or c["from"] > keep[-1]["to"]:
            keep.append(c)
    r["digest"] = keep
    sh = r.get("short") or {}
    keep = []   # ショートも、重なる場所は同じ部分が2回流れるので、あとのほうを捨てる（27分の動画で実測）
    for c in (x for x in (fit(c, t, 8, 20) for c in sh.get("clips", [])) if x):
        if all(c["to"] < k["from"] or c["from"] > k["to"] for k in keep):
            keep.append(c)
    sh["clips"] = keep
    r["short"] = sh
    r["fix"] = {str(k): (v if isinstance(v, dict) else {"text": v, "em": []}) for k, v in (r.get("fix") or {}).items()}
    # 行番号を取り違えて、別の行の文を書いてくる AI がある（gemma4 で実測）。元の行と似ていない直しは使わない
    def similar(a, b):
        a, b = re.sub(r"\s", "", a), re.sub(r"\s", "", b)
        return bool(a and b) and difflib.SequenceMatcher(None, a, b).ratio() >= 0.35
    r["fix"] = {k: v for k, v in r["fix"].items() if k.isdigit() and int(k) < n and similar(str(v.get("text", "")), t[int(k)]["text"])}
    r["engine"] = o.get("engine")
    return r


def pick(job: Path):
    """AI に選ばせる。ダイジェストが3か所未満のとき（gemma4 で1か所だけの答えを実測）は聞き直し、多いほうを使う。"""
    best = None
    for attempt in range(3):
        r = _pick_once(job)
        if best is None or len(r["digest"]) > len(best["digest"]):
            best = r
        if len(best["digest"]) >= 3 or not opts(job).get("digest"):
            break
        log(job, f"ダイジェストの場所が{len(r['digest'])}か所だけだったので、AI に聞き直します")
    (job / "pick.json").write_text(json.dumps(best, ensure_ascii=False, indent=1), encoding="utf-8")
    return best


# ---------- 3) 切ってテロップを重ねる ----------
def wrap(text, font, maxw, draw):
    lines, cur = [], ""
    for ch in text:
        if draw.textlength(cur + ch, font=font) > maxw and cur:
            lines.append(cur); cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    if len(lines) == 2:   # 真ん中に近い読点・助詞・語尾のあとで割る（言葉の途中で切らない）
        mid = len(text) // 2; best = None
        for k in range(1, len(text)):
            if (text[k - 1] in "、。！？」 はがをにでともへやねよるたてく" and text[k] not in "ゃゅょっーんぁぃぅぇぉ、。"
                    and abs(k - mid) <= 5 and draw.textlength(text[:k], font=font) <= maxw and draw.textlength(text[k:], font=font) <= maxw):
                if best is None or abs(k - mid) < abs(best - mid):
                    best = k
        if best:
            lines = [text[:best], text[best:]]
        else:
            per = -(-len(text) // 2); lines = [text[:per], text[per:]]
    return lines


TITLE_MIN = 60   # ショートのタイトルを小さくする下限（これより小さいと、スマートフォンで読めない）


def title_lines(title):
    """ショートのタイトルを2行までにする。改行が2つ以上あれば、3行目から先を2行目につなぐ（AI が3行で答えることがある）。"""
    parts = [x.strip() for x in str(title or "").replace("\\n", "\n").split("\n") if x.strip()]
    return parts[:1] + (["".join(parts[1:])] if parts[1:] else [])


def title_size(parts, size, maxw):
    """長いタイトルが3行以上に折り返さないよう、2行に収まる文字の大きさを返す。"""
    from PIL import Image, ImageDraw, ImageFont
    dr = ImageDraw.Draw(Image.new("L", (8, 8)))
    while size > TITLE_MIN:
        f = ImageFont.truetype(FONT_FILE, size)
        if sum(len(wrap(p, f, maxw, dr)) for p in parts) <= 2:
            break
        size -= 4
    return size


def caption_png(path, W, H, kind, text, cfg, em=()):
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); dr = ImageDraw.Draw(im)
    c = cfg[kind]; f = ImageFont.truetype(FONT_FILE, c["size"])
    lines = []
    for part in text.split("\n"):
        lines += wrap(part, f, c.get("maxw", W - 120), dr)
    lh = int(c["size"] * 1.25)
    if kind == "Label":
        x, y = c["x"], c["y"]
        tw = max(dr.textlength(l, font=f) for l in lines)
        dr.rounded_rectangle([x - 18, y - 10, x + tw + 18, y + lh * len(lines) + 6], radius=10, fill=(255, 215, 0, 240))
        for k, l in enumerate(lines):
            dr.text((x, y + k * lh), l, font=f, fill=(20, 20, 20, 255))
    else:
        y0 = c["y"] if kind in ("Top", "Credit") else c["y"] - lh * len(lines)
        full = "".join(lines); hot = [False] * len(full)
        for w in em or ():
            if w:
                for m in re.finditer(re.escape(w), full):
                    for q in range(m.start(), m.end()):
                        hot[q] = True
        pos = 0
        for k, l in enumerate(lines):
            x = (W - dr.textlength(l, font=f)) / 2
            for ch in l:
                col = (255, 214, 0, 255) if hot[pos] else c["fill"]
                dr.text((x, y0 + k * lh), ch, font=f, fill=col, stroke_width=c["stroke"], stroke_fill=(0, 0, 0, 255))
                x += dr.textlength(ch, font=f); pos += 1
    im.save(path)


def face_x(job, a, b, side):
    """区間の数枚から顔を探し、9:16（幅 = 高さ×9/16）の切り取りの左端を返す。side: auto / left / right。"""
    import cv2
    cap = cv2.VideoCapture(str(job / "src.mp4"))
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)); H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)); cw = int(H * 9 / 16) // 2 * 2
    det = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    xs = []
    for k in range(6):
        cap.set(cv2.CAP_PROP_POS_MSEC, (a + (b - a) * (k + 0.5) / 6) * 1000)
        ok, fr = cap.read()
        if not ok:
            continue
        g = cv2.cvtColor(cv2.resize(fr, None, fx=0.5, fy=0.5), cv2.COLOR_BGR2GRAY)
        fs = [(x * 2, w * 2) for (x, y, w, h) in det.detectMultiScale(g, 1.1, 6, minSize=(40, 40))]
        if side == "right":
            fs = [f for f in fs if f[0] + f[1] / 2 > W / 2]
        elif side == "left":
            fs = [f for f in fs if f[0] + f[1] / 2 < W / 2]
        if fs:
            x, w = max(fs, key=lambda f: f[1]); xs.append(x + w / 2)
    cap.release()
    cx = sorted(xs)[len(xs) // 2] if xs else {"right": W * 0.75, "left": W * 0.25}.get(side, W / 2)
    return int(min(max(cx - cw / 2, 0), W - cw)), cw, H


def cut_join(job, segs, name, vf_for=None):
    parts = []
    for k, (a, b, _) in enumerate(segs):
        o = job / f"_{name}_{k}.mp4"
        vf = (vf_for(a, b) + "," if vf_for else "") + f"fade=t=in:d=0.2,fade=t=out:st={max(0, b - a - 0.25):.2f}:d=0.25"
        subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-ss", f"{a:.2f}", "-to", f"{b:.2f}", "-i", str(job / "src.mp4"),
                        "-af", f"afade=t=in:d=0.2,afade=t=out:st={max(0, b - a - 0.25):.2f}:d=0.25", "-vf", vf,
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-b:a", "160k", str(o)], check=True)
        parts.append(o)
    lst = job / f"_{name}_list.txt"
    lst.write_text("".join(f"file '{p.name}'\n" for p in parts))
    joined = job / f"_{name}_joined.mp4"
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(joined)], check=True)
    return joined


def chunks(text, limit):
    """長い1行を、画面で2行に収まる長さ（limit 文字）ごとに分ける。句読点・空白・助詞のあとで切る。"""
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return [text]
    pieces = [x for x in re.split(r"(?<=[。、！？!?・])|(?<=[^\x00-\x7f] )(?=[^\x00-\x7f])", text) if x.strip()]
    out, cur = [], ""
    for pc in pieces:
        while len(pc) > limit:   # 1つの塊が長すぎるときは、limit に近い助詞のあとで切る
            target = len(pc) / -(-len(pc) // limit)   # 均等に割ったときの長さに近い助詞のあとで切る
            cands = [k + 1 for k in range(3, limit) if pc[k] in "はがをにでともへやの"]
            cut = min(cands, key=lambda c: abs(c - target)) if cands else limit
            if cur:
                out.append(cur.strip()); cur = ""
            out.append(pc[:cut].strip()); pc = pc[cut:]
        if len(cur) + len(pc) > limit and cur:
            out.append(cur.strip()); cur = ""
        cur += pc
    if cur.strip():
        out.append(cur.strip())
    return out


def events(segs, t, fix, labels=True, limit=46):
    ev, off = [], 0.0
    for (a, b, ttl) in segs:
        if labels and ttl:
            ev.append(("Label", off + 0.1, off + (b - a) - 0.2, ttl, []))
        for i, s in enumerate(t):
            if s["end"] <= a or s["start"] >= b:
                continue
            fx = fix.get(str(i)) or {}
            txt = (fx.get("text") or s["text"]).replace("\n", " ")
            st = max(s["start"], a) - a + off; en = min(s["end"], b) - a + off
            if en - st >= 0.3:
                parts = chunks(txt, limit)
                total = sum(len(x) for x in parts) or 1; cur = st
                for k, x in enumerate(parts):   # 時間は文字数で割り振る
                    nx = en if k == len(parts) - 1 else cur + (en - st) * len(x) / total
                    ev.append(("Cap", cur, nx, x, fx.get("em") or [])); cur = nx
        off += b - a
    return ev, off


def burn(job, joined, ev, W, H, cfg, pre, out, name):
    pngs = []
    for k, (kind, a, b, text, em) in enumerate(ev):
        p = job / f"_{name}_cap{k:03d}.png"; caption_png(p, W, H, kind, text, cfg, em); pngs.append((p, a, b))
    args = [FFMPEG, "-y", "-loglevel", "error", "-i", str(joined)]
    for p, _, _ in pngs:
        args += ["-i", str(p)]
    chain = [f"[0:v]{pre}[v0]"] + [f"[v{k}][{k + 1}:v]overlay=0:0:enable='between(t,{a:.2f},{b:.2f})'[v{k + 1}]" for k, (_, a, b) in enumerate(pngs)]
    args += ["-filter_complex", ";".join(chain), "-map", f"[v{len(pngs)}]", "-map", "0:a", "-c:v", "libx264", "-preset", "medium",
             "-crf", "21", "-c:a", "copy", "-movflags", "+faststart", str(out)]
    subprocess.run(args, check=True)


def render(job: Path):
    t = json.loads((job / "transcript.json").read_text(encoding="utf-8"))
    r = json.loads((job / "pick.json").read_text(encoding="utf-8"))
    o = opts(job)
    fix = {str(k): v for k, v in (r.get("fix") or {}).items()}
    pad = 0.15
    done = {}
    for f in job.glob("_*"):
        f.unlink()
    if o.get("digest") and r.get("digest"):
        segs = [(max(0, t[c["from"]]["start"] - pad), t[c["to"]]["end"] + pad, c.get("title", "")) for c in r["digest"]]
        joined = cut_join(job, segs, "digest", lambda a, b: "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1")
        ev, total = events(segs, t, fix)
        cfg = {"Cap": {"size": 66, "y": 1080 - 50, "stroke": 5, "fill": (255, 255, 255, 255), "maxw": 1760}, "Label": {"size": 52, "x": 60, "y": 52}}
        burn(job, joined, ev, 1920, 1080, cfg, "drawbox=x=0:y=ih-215:w=iw:h=215:color=black@1.0:t=fill", job / "digest.mp4", "digest")
        done["digest"] = round(total, 1)
    sh = r.get("short") or {}
    if o.get("short") and sh.get("clips"):
        segs = [(max(0, t[c["from"]]["start"] - pad), t[c["to"]]["end"] + pad, "") for c in sh["clips"]]
        joined = cut_join(job, segs, "short", lambda a, b: "crop={1}:{2}:{0}:0,scale=1080:1920,setsar=1".format(*face_x(job, a, b, o.get("face", "auto"))))
        ev, total = events(segs, t, fix, labels=False, limit=26)
        top = title_lines(sh.get("title"))
        ev.append(("Top", 0.0, total, "\n".join(top), []))
        if o.get("credit"):
            ev.append(("Credit", 0.0, total, o["credit"], []))
        cfg = {"Cap": {"size": 70, "y": 1740, "stroke": 6, "fill": (255, 255, 255, 255), "maxw": 980},
               "Top": {"size": title_size(top, 104, 1000), "y": 150, "stroke": 10, "fill": (255, 225, 0, 255), "maxw": 1000},
               "Credit": {"size": 36, "y": 1858, "stroke": 4, "fill": (240, 240, 240, 255), "maxw": 1040}}
        burn(job, joined, ev, 1080, 1920, cfg, "drawbox=x=0:y=1540:w=iw:h=290:color=black@1.0:t=fill", job / "short.mp4", "short")
        done["short"] = round(total, 1)
    for f in job.glob("_*"):
        f.unlink()
    for n in ("digest.jpg", "short.jpg"):   # 一覧や再生前に出す画像
        v = job / n.replace(".jpg", ".mp4")
        if v.exists():
            subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-ss", "3", "-i", str(v), "-frames:v", "1", "-vf", "scale=640:-2", str(job / n)])
    return done
