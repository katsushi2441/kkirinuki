# Kurage 切り抜き（kkirinuki）

動画から面白い部分を AI が選び、**テロップ付きのダイジェスト（横）とショート動画（縦）**を自動で作るシステムです。
社内のサーバーで動くので、動画を社外に出さずに使えます。

- デモ: https://proto.exbridge.jp/kkirinuki/

## できること

1. **文字起こし**（faster-whisper・言葉ごとの時刻つき）。GPU があれば GPU、無ければ CPU で動きます。
2. **AI が選ぶ**：面白い・人柄が伝わる・本音が出ている部分、見出し、ショートのタイトル、聞き間違いを直したテロップの文、強調する言葉を、1回でまとめて出します。
3. **切ってつなぐ**：選んだ場所の長さをプログラムが確かめ、切り出してつなぎます。ショートは顔を探して（OpenCV）、話す人が真ん中に来るよう縦に切り取ります。
4. **テロップを入れる**：見出し・テロップ・強調する言葉の色を入れて、ダイジェスト（1920×1080）とショート（1080×1920）の MP4 にします。元の動画の字幕は帯で隠します。
5. **画面で直して作り直す**：使う場所・見出し・タイトル・テロップの文・強調する言葉を直すと、文字起こしと AI はやり直さずに動画だけを作り直します。

AI は次から選べます（`.env` の `KKIRINUKI_ENGINES`）。

| AI | 内容 |
|---|---|
| `ollama` | 自社サーバーの LLM（gemma4 など）。動画の中身を外に出さない |
| `openai` | OpenAI 互換の API |
| `codex` | Codex CLI（契約している場合） |
| `claude` | Claude Code（`claude -p`・契約している場合） |

**自社の動画、または権利を持つ人の許可を得た動画だけに使ってください。**

## 動かすのに必要なもの

- Linux（Ubuntu 22.04 で動作確認）または macOS。**PHP のレンタルサーバーでは動きません。**
- Python 3.10 以上、ffmpeg（libass は不要）、日本語フォント（`fonts-noto-cjk`）
- 文字起こしを速くするなら NVIDIA の GPU（無くても CPU で動きます）
- AI：Ollama（gemma4 など）か、OpenAI 互換の API、Codex、Claude Code のどれか

## 設置

```bash
sudo apt install -y ffmpeg fonts-noto-cjk
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env        # 使う AI などを書く
.venv/bin/uvicorn app.server:app --host 0.0.0.0 --port 18391
```

ブラウザで `http://<サーバー>:18391/` を開きます。常に動かすときは `deploy/kkirinuki.service` を参考に systemd に登録します。
GPU で文字起こしするときは、CUDA 12 の cuBLAS と cuDNN 9 が要ります（`pip install nvidia-cublas-cu12 nvidia-cudnn-cu12` で入れ、`LD_LIBRARY_PATH` に通す）。

AI エージェント（Claude Code など）に設置を任せるときは、[INSTALL_FOR_AI.md](INSTALL_FOR_AI.md) を渡してください。

## AI に読ませる窓口（MCP）

Claude Code・Claude Desktop・Codex などの AI から、受け付けた動画の一覧、AI が選んだ場所と見出し（その部分の文字起こし）、ショートのタイトル、文字起こしを**読むだけ**で使えます。SNS の投稿文や概要欄の文を AI に考えさせるときに便利です。動画を受け付ける・作り直す・消す口はありません。送り手の IP は返しません。

1. サーバーの `.env` に `KKIRINUKI_MCP_TOKEN=`（`python3 -c "import secrets;print(secrets.token_hex(32))"` で作った32字以上の文字列）を書き、起動し直します。空なら窓口は閉じています（404）。
2. 手元の PC に `kkirinuki_mcp.py`（標準ライブラリだけ）を置き、AI に登録します。

```bash
claude mcp add kkirinuki -e KKIRINUKI_URL=http://<サーバー>:18391 -e KKIRINUKI_TOKEN=（合言葉） -- python3 /path/to/kkirinuki_mcp.py
```

道具は `kk_jobs`（一覧）・`kk_job`（選んだ場所と見出し）・`kk_transcript`（文字起こし）の3つです。呼び出しはサーバーの `outputs/jobs/mcp_log.jsonl` に残ります。社外から使うときは https の前段（nginx など）を置いてください。

## 合言葉で守る

`.env` の `KKIRINUKI_API_TOKEN` に合言葉（20字以上の、ほかで使っていないもの）を書いて起動し直すと、画面を開いたときに合言葉を聞き、入れた人だけが動画の受け付け・確認・直し・ダウンロードをできます。空のままなら、これまでどおり何も聞きません。

- ブラウザには合言葉そのものではなく、30日で切れるしるし（Cookie）を持たせます。合言葉を変えて起動し直すと、全員が入れ直しになります。
- 合言葉は全員で1つです。人ごとのログインや、人ごとに見える動画を分ける機能はありません。
- 間違いが同じ所から15分に10回続くと、しばらく受け付けません。
- 別のプログラムから API を呼ぶときは、これまでどおりヘッダ `X-KKIRINUKI-TOKEN` に合言葉を入れます（間違いは15分に30回まで）。
- AI の窓口（MCP）の合言葉は `KKIRINUKI_MCP_TOKEN` で、これとは別です。
- 社外から使うときは、必ず https の前段（nginx など）を置いてください。http のままでは、合言葉も動画もそのまま流れます。
- 前段が nginx なら、`proxy_set_header X-Forwarded-For $remote_addr;` を必ず書いてください。書かないと、間違いの回数を使う人ごとに正しく数えられません。

## 見本の動画

`samples/<名前>.mp4` と `samples/<名前>.json`（`title`・`glossary`（固有名詞）・`summary`・`credit`・`face`）を置くと、画面で「見本の動画」として選べます。

## 構成

- `kkirinuki/engine.py` … 文字起こし・AI の選定・切り出し・テロップ
- `app/server.py` … API と画面（FastAPI）。動画は1本ずつ順番に処理
- `kkirinuki_mcp.py` … AI の窓口（MCP）。手元の PC に置くブリッジ
- `web/` … 画面（`index.html`・`app.js`・`kk.css`）
- `public/` … 当社の公開デモ用（PHP の中継）。社内で使うときは不要

## 変更の記録

- 1.1.1（2026-12-30）… 黄色にする言葉がテロップの文に無いときに、直しの画面で知らせる。ショートのタイトルが3行以上になるときは、文字を小さくして2行に収める
- 1.1.0（2026-12-25）… 合言葉（`KKIRINUKI_API_TOKEN`）を設定したときに、付属の画面で合言葉を聞くようにした。設定していないときの動きは変わりません
- 1.0.3（2026-12-25）… 失敗の理由を日本語で出す・直しの画面で使えない場所を知らせる・ショートの重なりを捨てる

株式会社エクスブリッジ — https://exbridge.jp/
