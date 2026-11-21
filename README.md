# Kurage 切り抜き（kkirinuki）

動画から面白い部分を AI が選び、**テロップ付きのダイジェスト（横）とショート動画（縦）**を自動で作るシステムです。
社内のサーバーで動くので、動画を社外に出さずに使えます。

- デモ: https://proto.exbridge.jp/kkirinuki/
- 作った例（名古屋・ユニケミーさんの採用動画）: https://exbridge.jp/vibeblog/2026-11-21-kirinuki-douga-tsukurikata-ai-unichemy.html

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

## 見本の動画

`samples/<名前>.mp4` と `samples/<名前>.json`（`title`・`glossary`（固有名詞）・`summary`・`credit`・`face`）を置くと、画面で「見本の動画」として選べます。

## 構成

- `kkirinuki/engine.py` … 文字起こし・AI の選定・切り出し・テロップ
- `app/server.py` … API と画面（FastAPI）。動画は1本ずつ順番に処理
- `web/` … 画面（`index.html`・`app.js`・`kk.css`）
- `public/` … 当社の公開デモ用（PHP の中継）。社内で使うときは不要

株式会社エクスブリッジ — https://exbridge.jp/
