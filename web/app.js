// Kurage 切り抜き — 画面（社内のサーバーでも、公開デモでも同じものを使う）
// window.KK_API が無ければ /api を直接呼ぶ。公開デモでは 'api.php?p=' を置き、PHP が中継する。
(function () {
  const BASE = window.KK_API || '/api';
  const api = (p) => (BASE === '/api' ? '/api' + p : BASE + encodeURIComponent(p));
  const $ = (s, r = document) => r.querySelector(s);
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const root = document.getElementById('kk');
  const ENGINE_LABEL = { ollama: '自社サーバーの AI（gemma4）', openai: 'OpenAI 互換の API', codex: 'Codex', claude: 'Claude Code' };
  let H = {};

  root.innerHTML = `
  <div class="kk-grid">
    <section class="kk-card">
      <h2>1. 動画を選ぶ</h2>
      <div id="kk-src" class="kk-seg"></div>
      <div id="kk-src-file" class="kk-sub" hidden><input type="file" id="kk-file" accept="video/*"><small id="kk-filenote"></small></div>
      <div id="kk-src-url" class="kk-sub" hidden><input type="url" id="kk-url" placeholder="https://www.youtube.com/watch?v=…"><small>自社の動画、または許可を得た動画だけを使ってください。</small></div>
      <h2>2. 作るもの</h2>
      <div class="kk-seg">
        <label><input type="radio" name="kk-want" value="both" checked>ダイジェストとショート</label>
        <label><input type="radio" name="kk-want" value="digest">横のダイジェストだけ</label>
        <label><input type="radio" name="kk-want" value="short">縦のショートだけ</label>
      </div>
      <details class="kk-more"><summary>くわしい設定（固有名詞・主役・出典）</summary>
        <label class="kk-l">動画の題名（AI が内容をつかむため）<input id="kk-title" maxlength="200"></label>
        <label class="kk-l">固有名詞・言い間違えやすい言葉（例：社名は「エクスブリッジ」）<textarea id="kk-gloss" maxlength="600" rows="2"></textarea></label>
        <label class="kk-l">ショートで大きく映す人<select id="kk-face"><option value="auto">自動（いちばん大きい顔）</option><option value="right">右側の人</option><option value="left">左側の人</option></select></label>
        <label class="kk-l">ショートの下に出す出典（例：元の動画：○○チャンネル）<input id="kk-credit" maxlength="80"></label>
      </details>
      <h2>3. 選ぶ AI</h2>
      <div id="kk-eng" class="kk-seg"></div>
      <div id="kk-passbox" class="kk-sub" hidden><input id="kk-pass" placeholder="合言葉"></div>
      <button id="kk-go" class="kk-go">切り抜き動画を作る</button>
      <p class="kk-note" id="kk-note"></p>
      <ol id="kk-log" class="kk-log"></ol>
      <div id="kk-err" class="kk-err" hidden></div>
    </section>
    <section class="kk-card" id="kk-out" hidden>
      <h2>できあがり</h2>
      <div class="kk-videos">
        <figure id="kk-fd"><figcaption>ダイジェスト（横）<span id="kk-dlen"></span></figcaption><video id="kk-vd" controls playsinline preload="metadata"></video><a id="kk-ad" class="kk-btn" download>ダウンロード</a></figure>
        <figure id="kk-fs" class="kk-short"><figcaption>ショート（縦）<span id="kk-slen"></span></figcaption><video id="kk-vs" controls playsinline preload="metadata"></video><a id="kk-as" class="kk-btn" download>ダウンロード</a></figure>
      </div>
      <h2>選んだ場所とテロップを直す</h2>
      <p class="kk-note">AI が選んだ場所・見出し・テロップの文・黄色にする言葉を直して「作り直す」を押すと、文字起こしと AI の選び直しはせずに、動画だけを作り直します。</p>
      <div id="kk-edit"></div>
      <button id="kk-redo" class="kk-go">直した内容で作り直す</button>
    </section>
  </div>`;

  const showErr = (m) => { const e = $('#kk-err'); e.hidden = !m; e.textContent = m || ''; };
  const call = async (p, opt) => {
    if (BASE === '/api' && opt && opt.method === 'POST') opt = { ...opt, headers: { ...opt.headers, 'X-KKIRINUKI-UI': '1' } };
    const r = await fetch(api(p), opt); const d = await r.json().catch(() => ({}));
    if (BASE === '/api' && r.status === 403 && d.detail === 'forbidden') askToken();   // 合言葉の期限が切れた・サーバーの合言葉が変わった
    if (!r.ok) throw new Error(d.detail || ('エラー ' + r.status)); return d;
  };
  function askToken() {   // KKIRINUKI_API_TOKEN を設定したサーバーだけ：先に合言葉を聞く（動画の再生と保存にも効くよう Cookie で持つ）
    if ($('#kk-login')) return;
    $('.kk-grid').style.display = 'none';
    root.insertAdjacentHTML('beforeend', `<section class="kk-card" id="kk-login" style="max-width:480px"><h2>合言葉を入れてください</h2>
      <form method="post"><div class="kk-sub"><input type="password" id="kk-token" aria-label="合言葉" autocomplete="current-password" required></div><button class="kk-go">開く</button></form><div class="kk-err" role="alert" hidden></div></section>`);
    const box = $('#kk-login'), e = $('.kk-err', box);
    $('form', box).addEventListener('submit', async (ev) => {
      ev.preventDefault(); e.hidden = true;
      const fd = new FormData(); fd.append('token', $('#kk-token').value);
      try { await call('/login', { method: 'POST', body: fd }); location.reload(); } catch (x) { e.textContent = x.message; e.hidden = false; }
    });
    $('#kk-token').focus();
  }

  fetch(api('/health')).then((r) => r.json()).then((h) => {
    if (h.need_token) { askToken(); return; }
    H = h; if (h.upload_mb) window.KK_MAX_MB = h.upload_mb;
    const src = [];
    (h.samples || []).forEach((s, i) => src.push(`<label><input type="radio" name="kk-srcsel" value="sample:${esc(s)}" ${i === 0 ? 'checked' : ''}>見本の動画（${esc((window.KK_SAMPLE_LABEL || {})[s] || s)}）</label>`));
    src.push(`<label><input type="radio" name="kk-srcsel" value="file" ${src.length ? '' : 'checked'}>動画ファイルを選ぶ</label>`);
    if (h.allow_url) src.push('<label><input type="radio" name="kk-srcsel" value="url">動画の URL</label>');
    $('#kk-src').innerHTML = src.join('');
    $('#kk-filenote').textContent = `${Math.round(h.max_seconds / 60)}分までの動画${window.KK_MAX_MB ? '・' + window.KK_MAX_MB + 'MB まで' : ''}`;
    $('#kk-eng').innerHTML = h.engines.map((e, i) => `<label><input type="radio" name="kk-engsel" value="${esc(e)}" ${i === 0 ? 'checked' : ''}>${esc(ENGINE_LABEL[e] || e)}${(h.pass_engines || []).includes(e) ? '（合言葉が必要）' : ''}</label>`).join('');
    const sync = () => {
      const s = document.querySelector('input[name=kk-srcsel]:checked')?.value || '';
      $('#kk-src-file').hidden = s !== 'file'; $('#kk-src-url').hidden = s !== 'url';
      const e = document.querySelector('input[name=kk-engsel]:checked')?.value;
      $('#kk-passbox').hidden = !(h.pass_engines || []).includes(e);
    };
    root.addEventListener('change', sync); sync();
  }).catch(() => showErr('サーバーにつながりませんでした'));

  let cur = null;
  const fmt = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
  function lineOpts(t, sel) { return t.map((x, i) => `<option value="${i}" ${i === sel ? 'selected' : ''}>${fmt(x.start)} ${esc(x.text.slice(0, 26))}</option>`).join(''); }
  function clipRow(t, c, withTitle, k, kind) {
    return `<div class="kk-clip" data-kind="${kind}" data-k="${k}">
      ${withTitle ? `<input class="kk-ct" value="${esc(c.title || '')}" maxlength="20" placeholder="見出し">` : ''}
      <label>から<select class="kk-cf">${lineOpts(t, c.from)}</select></label><label>まで<select class="kk-cto">${lineOpts(t, c.to)}</select></label>
      <button class="kk-del" title="この場所を外す">外す</button></div>`;
  }
  function renderEdit(d) {
    const t = d.transcript, p = d.pick; cur = d;
    const used = new Set();
    (p.digest || []).concat((p.short || {}).clips || []).forEach((c) => { for (let i = c.from; i <= c.to; i++) used.add(i); });
    const caps = [...used].sort((a, b) => a - b).map((i) => { const f = (p.fix || {})[i] || {}; return `<div class="kk-cap" data-i="${i}"><span>${fmt(t[i].start)}</span><input class="kk-cx" value="${esc(f.text || t[i].text)}" maxlength="80"><input class="kk-ce" value="${esc((f.em || []).join('、'))}" placeholder="黄色にする言葉（、で区切る）"><small class="kk-miss" role="status" hidden></small></div>`; }).join('');
    $('#kk-edit').innerHTML = `
      <h3>ダイジェストの場所と見出し</h3><div id="kk-dg">${(p.digest || []).map((c, k) => clipRow(t, c, true, k, 'd')).join('')}</div>
      <h3>ショートのタイトル（改行は \\n）と場所</h3><input id="kk-stitle" value="${esc(((p.short || {}).title || '').replace(/\n/g, '\\n'))}" maxlength="30">
      <div id="kk-sc">${((p.short || {}).clips || []).map((c, k) => clipRow(t, c, false, k, 's')).join('')}</div>
      <details><summary>テロップの文と黄色にする言葉（${used.size}行<span id="kk-missn"></span>）</summary><div class="kk-caps">${caps}</div></details>`;
    // 黄色にする言葉は、テロップの文の中の字と同じでないと色が付かない。違う字のときは、その場で知らせる
    const flat = (s) => s.replace(/\s+/g, ' ');
    const words = (c) => c.querySelector('.kk-ce').value.split(/[、,]/).map((x) => x.trim()).filter(Boolean);
    const check = () => {
      let n = 0;
      document.querySelectorAll('.kk-cap').forEach((c) => {
        const miss = words(c).filter((w) => !flat(c.querySelector('.kk-cx').value).includes(flat(w)));
        const s = c.querySelector('.kk-miss'); s.hidden = !miss.length; n += miss.length;
        s.textContent = miss.length ? `${miss.map((w) => `「${w}」`).join('')}はテロップの文に無いので、黄色になりません` : '';
      });
      $('#kk-missn').textContent = n ? `・黄色にならない言葉 ${n}つ` : '';
    };
    $('.kk-caps').addEventListener('input', check); check();
    $('#kk-edit').querySelectorAll('.kk-del').forEach((b) => b.addEventListener('click', (e) => { e.preventDefault(); b.parentElement.remove(); }));
  }
  function showResult(id, d) {
    $('#kk-out').hidden = false;
    const r = d.result || {}; const ts = '&t=' + Date.now();
    const f = (n) => api(`/jobs/${id}/file/${n}`) + (BASE === '/api' ? '?' : '') + ts;
    $('#kk-fd').hidden = !r.digest; $('#kk-fs').hidden = !r.short;
    if (r.digest) { $('#kk-vd').src = f('digest.mp4'); $('#kk-vd').poster = f('digest.jpg'); $('#kk-ad').href = f('digest.mp4'); $('#kk-dlen').textContent = `・${r.digest}秒`; }
    if (r.short) { $('#kk-vs').src = f('short.mp4'); $('#kk-vs').poster = f('short.jpg'); $('#kk-as').href = f('short.mp4'); $('#kk-slen').textContent = `・${r.short}秒`; }
    if (d.pick) renderEdit(d);
  }
  async function poll(id) {
    for (;;) {
      await new Promise((s) => setTimeout(s, 3000));
      let d; try { d = await call(`/jobs/${id}`); } catch (e) { if ($('#kk-login')) return; continue; }
      $('#kk-log').innerHTML = (d.log || []).map(([s, m]) => `<li><b>${Math.round(s)}秒</b>${esc(m)}</li>`).join('') + (d.status === 'queued' ? `<li>順番待ちです（前に ${d.ahead || 0} 本）</li>` : '');
      if (d.status === 'done') { showResult(id, d); return; }
      if (d.status === 'failed') { showErr(d.error || '作れませんでした'); return; }
    }
  }
  $('#kk-go').addEventListener('click', async () => {
    showErr(''); $('#kk-out').hidden = true; $('#kk-log').innerHTML = '<li>送っています…</li>';
    const fd = new FormData(); const s = document.querySelector('input[name=kk-srcsel]:checked')?.value || '';
    if (s.startsWith('sample:')) fd.append('sample', s.slice(7));
    else if (s === 'file') { const f = $('#kk-file').files[0]; if (!f) { showErr('動画ファイルを選んでください'); return; } if (window.KK_MAX_MB && f.size > window.KK_MAX_MB * 1048576) { showErr(`動画は ${window.KK_MAX_MB}MB までです（${Math.round(f.size / 1048576)}MB）`); return; } fd.append('file', f); }
    else if (s === 'url') fd.append('url', $('#kk-url').value.trim());
    fd.append('engine', document.querySelector('input[name=kk-engsel]:checked')?.value || 'ollama');
    fd.append('passcode', $('#kk-pass').value); fd.append('want', document.querySelector('input[name=kk-want]:checked').value);
    ['title', 'gloss', 'credit', 'face'].forEach((k) => fd.append({ gloss: 'glossary' }[k] || k, $('#kk-' + k).value));
    const b = $('#kk-go'); b.disabled = true; b.textContent = '作っています…';
    try { const d = await call('/jobs', { method: 'POST', body: fd }); history.replaceState(null, '', '#job=' + d.id); await poll(d.id); }
    catch (e) { showErr(e.message); $('#kk-log').innerHTML = ''; }
    finally { b.disabled = false; b.textContent = '切り抜き動画を作る'; }
  });
  $('#kk-redo').addEventListener('click', async () => {
    if (!cur) return;
    const rows = (sel) => [...document.querySelectorAll(sel + ' .kk-clip')].map((r) => ({ from: +r.querySelector('.kk-cf').value, to: +r.querySelector('.kk-cto').value, title: r.querySelector('.kk-ct')?.value || '' }));
    const fix = {}; document.querySelectorAll('.kk-cap').forEach((c) => { fix[c.dataset.i] = { text: c.querySelector('.kk-cx').value, em: c.querySelector('.kk-ce').value.split(/[、,]/).map((x) => x.trim()).filter(Boolean) }; });
    const body = { digest: rows('#kk-dg'), short: { title: $('#kk-stitle').value.replace(/\\n/g, '\n'), clips: rows('#kk-sc') }, fix };
    const b = $('#kk-redo'); b.disabled = true; b.textContent = '作り直しています…'; showErr('');
    try { await call(`/jobs/${cur.id}/edit`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }); await poll(cur.id); }
    catch (e) { showErr(e.message); } finally { b.disabled = false; b.textContent = '直した内容で作り直す'; }
  });
  const m = location.hash.match(/job=([0-9]{8}-[0-9]{6}-[a-f0-9]{6})/);
  if (m) call(`/jobs/${m[1]}`).then((d) => { if (d.status === 'done') showResult(m[1], d); else if (d.status === 'queued' || d.status === 'running') poll(m[1]); }).catch(() => {});
})();
