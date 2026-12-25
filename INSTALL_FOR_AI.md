# AI エージェント向けの設置手順（Kurage 切り抜き）

この手順を上から順に実行し、最後の「確かめる」まで済ませてから、人に URL を伝えてください。

1. 前提を確かめる：`python3 --version`（3.10 以上）、`ffmpeg -version`、`fc-list | grep -i "Noto Sans CJK"`。
   足りなければ `sudo apt install -y python3-venv ffmpeg fonts-noto-cjk`（人に sudo の許可をもらう）。
2. `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`
3. `cp .env.example .env`。人に、使う AI を聞いて書く。
   - 社内に Ollama があれば `KKIRINUKI_ENGINES=ollama`、`KKIRINUKI_OLLAMA_URL` と `KKIRINUKI_OLLAMA_MODEL`（gemma4 など・`ollama list` で確かめる）。
   - OpenAI 互換の API なら `openai` と `KKIRINUKI_OPENAI_*`。Codex や Claude Code が使えるなら `codex` / `claude`。
   - 社外から使うなら `KKIRINUKI_API_TOKEN` に20字以上の合言葉を入れ（画面を開くと合言葉を聞く）、https の前段も置く（nginx なら `proxy_set_header X-Forwarded-For $remote_addr;` も書く）。社内 LAN だけなら空でもよい。合言葉は人に自分で書いてもらい、会話や記録に出さない。
   - AI から記録を読む窓口（MCP）を使うなら `KKIRINUKI_MCP_TOKEN` に32字以上の合言葉を入れる（README「AI に読ませる窓口」）。
4. GPU がある場合：`nvidia-smi` で確かめ、`.venv/bin/pip install nvidia-cublas-cu12 nvidia-cudnn-cu12`。
   `LD_LIBRARY_PATH` に `.venv/lib/python3*/site-packages/nvidia/cublas/lib` と `.../cudnn/lib` を通す（systemd なら Environment= に書く）。
5. 起動：`.venv/bin/uvicorn app.server:app --host 0.0.0.0 --port 18391`。常駐させるなら `deploy/kkirinuki.service` のパスを直して `systemctl --user enable --now`。
6. 確かめる：
   - `curl -s http://127.0.0.1:18391/api/health` が `"ok":true`。
   - 人に短い動画（自社の動画）を1本もらい、画面（`http://<サーバー>:18391/`）でダイジェストとショートを作る。
   - `outputs/jobs/<番号>/digest.mp4` と `short.mp4` ができ、再生できることを確かめる。失敗したら `outputs/jobs/<番号>/error.txt` を読む。
