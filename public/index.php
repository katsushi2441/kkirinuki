<?php
/**
 * Kurage 切り抜き（kkirinuki）— 動画から面白い部分を AI が選び、テロップ付きのダイジェスト（横）とショート（縦）を作るデモ。
 * 公開先: https://proto.exbridge.jp/kkirinuki/
 * 画面は app.js（製品と同じもの）。処理は api.php → 0.3 の kkirinuki API。
 */
declare(strict_types=1);
header('Content-Type: text/html; charset=utf-8');
$SELF = 'https://proto.exbridge.jp/kkirinuki/';
$TITLE = '切り抜き動画をAIで自動作成｜テロップ付きのダイジェストとショート動画（Kurage 切り抜き）';
$DESC = '動画から面白い部分をAIが選び、テロップ付きのダイジェスト（横）とショート動画（縦）を自動で作ります。文字起こし、切り抜く場所選び、見出し、強調する言葉の色、顔に合わせた縦の切り取りまで。選んだ場所とテロップは画面で直して作り直せます。社内のサーバーに置けるオンプレミス版もあります。';
$OG = 'https://proto.exbridge.jp/kkirinuki/kkirinuki-ogp.png';
$SHARE = '【Kurage 切り抜き】動画から面白い部分をAIが選んで、テロップ付きのダイジェストとショート動画を自動で作るシステムのデモです。';
$KAPP = 'https://kappstore.exbridge.jp/app.php?id=9d437d749cb493a9#ref=kkirinuki';
$BLOG = 'https://exbridge.jp/vibeblog/2026-11-21-kirinuki-douga-tsukurikata-ai-unichemy.html#ref=kkirinuki';
$faq = [
    ['どんな動画に向いていますか？', '人が話している動画です。社員インタビュー・採用動画・セミナーや説明会の録画・社長のメッセージ・商品の説明など。文字起こしをもとに選ぶので、話している内容から「面白い・役に立つ」部分を見つけます。音楽だけの動画や、話の無い映像には向きません。'],
    ['他の人の動画を切り抜いてもよいですか？', 'このシステムは、自社の動画、または権利を持つ人の許可を得た動画に使ってください。公開デモでは、許可をいただいた見本の動画と、お持ちの動画ファイルだけを使えます。'],
    ['AI が選んだ場所やテロップは直せますか？', '直せます。できあがりの下で、使う場所（どこからどこまで）・見出し・ショートのタイトル・テロップの文・黄色にする言葉を直して「作り直す」を押すと、文字起こしと AI の選び直しはせずに、動画だけを作り直します。'],
    ['社内のサーバーで動かせますか？', '動かせます。オンプレミス版（税別100,000円・買い切り）を Kurage App Store で販売しています。文字起こしと AI（gemma4 などのローカル LLM）は社内のサーバーで動くので、動画を社外に出さずに使えます。GPU があれば速く、無くても CPU で動きます。PHP のレンタルサーバーでは動きません（Python が動くサーバーが必要です）。'],
    ['作る作業ごと頼めますか？', '頼めます。動画をお預かりして、当社が切り抜き動画を作って納めます（AI-IT 顧問の仕事としてお受けしています）。YouTube ショート・Instagram リール・TikTok 向けの縦の動画にもします。'],
];
$ld = [
    ['@context' => 'https://schema.org', '@type' => 'SoftwareApplication', 'name' => 'Kurage 切り抜き', 'applicationCategory' => 'MultimediaApplication',
     'operatingSystem' => 'Web ブラウザ（社内サーバーにも設置可）', 'description' => $DESC, 'url' => $SELF, 'image' => $OG, 'inLanguage' => 'ja',
     'offers' => ['@type' => 'Offer', 'price' => '110000', 'priceCurrency' => 'JPY', 'url' => $KAPP],
     'publisher' => ['@type' => 'Organization', 'name' => '株式会社エクスブリッジ', 'url' => 'https://exbridge.jp/']],
    ['@context' => 'https://schema.org', '@type' => 'FAQPage', 'mainEntity' => array_map(fn($x) => ['@type' => 'Question', 'name' => $x[0],
     'acceptedAnswer' => ['@type' => 'Answer', 'text' => $x[1]]], $faq)],
    ['@context' => 'https://schema.org', '@type' => 'BreadcrumbList', 'itemListElement' => [
     ['@type' => 'ListItem', 'position' => 1, 'name' => 'デモ一覧', 'item' => 'https://proto.exbridge.jp/'],
     ['@type' => 'ListItem', 'position' => 2, 'name' => 'Kurage 切り抜き', 'item' => $SELF]]],
];
function e(string $s): string { return htmlspecialchars($s, ENT_QUOTES, 'UTF-8'); }
?><!doctype html>
<html lang="ja"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title><?= e($TITLE) ?></title>
<meta name="description" content="<?= e($DESC) ?>">
<link rel="canonical" href="<?= e($SELF) ?>">
<meta name="robots" content="index,follow,max-image-preview:large">
<meta property="og:type" content="website"><meta property="og:site_name" content="Kurage 切り抜き">
<meta property="og:title" content="<?= e($TITLE) ?>"><meta property="og:description" content="<?= e($DESC) ?>">
<meta property="og:url" content="<?= e($SELF) ?>"><meta property="og:image" content="<?= e($OG) ?>"><meta property="og:locale" content="ja_JP">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="https://kurage.exbridge.jp/images/kurage_mascot_simple_v2.png">
<?php foreach ($ld as $x): ?><script type="application/ld+json"><?= json_encode($x, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES | JSON_HEX_TAG) ?></script>
<?php endforeach; ?>
<script>(function(){var s=document.createElement("script");s.src="https://kurage.exbridge.jp/simpletrack.php?url="+encodeURIComponent(location.href)+"&ref="+encodeURIComponent(document.referrer);s.async=true;document.head.appendChild(s)})();</script>
<link rel="stylesheet" href="kk.css?v=2">
<style>
:root{color-scheme:light;--ink:#12202f;--sub:#4a5a6a;--line:#dfe6ee;--teal:#0a9a8f;--teal2:#077a71;--bg:#f5f8fb}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,"Segoe UI","Hiragino Sans","Noto Sans JP",sans-serif;line-height:1.75}
a{color:var(--teal2)}
.wrap{max-width:1180px;margin:0 auto;padding:0 16px}
.top{background:#fff;border-bottom:1px solid var(--line)}
.top .wrap{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:10px 16px;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:10px;text-decoration:none;color:var(--ink)}
.brand img{height:auto;object-fit:contain}.brand b{display:block;font-size:17px;line-height:1.3}.brand small{display:block;font-size:12px;color:var(--sub)}
.top nav{display:flex;gap:14px;flex-wrap:wrap;font-size:13.5px}.top nav a{text-decoration:none}.top nav .cta{background:var(--teal);color:#fff;padding:6px 12px;border-radius:8px;font-weight:700}
.hero{background:linear-gradient(135deg,#e9f7f5 0%,#f4f8ff 60%,#fff7e6 100%);border-bottom:1px solid var(--line)}
.hero .wrap{display:grid;grid-template-columns:minmax(0,1fr) 170px;gap:24px;align-items:center;padding:30px 16px 26px}
.hero .kicker{display:inline-block;background:#fff;border:1px solid #bfe6e1;color:var(--teal2);font-weight:700;font-size:12.5px;border-radius:999px;padding:2px 12px}
.hero h1{font-size:30px;line-height:1.35;margin:10px 0 8px}.hero p{margin:0;color:var(--sub);font-size:15px}
.hero .mascot{width:170px;height:auto;object-fit:contain}
.share{display:flex;gap:8px;flex-wrap:wrap;padding:12px 0 0}
.share button,.share a{font:inherit;font-size:13px;border:1px solid var(--line);background:#fff;border-radius:8px;padding:5px 12px;cursor:pointer;color:var(--ink);text-decoration:none}
#kk{margin:16px 0}
section.s h2{font-size:21px;margin:26px 0 10px}
.card{background:#fff;border:1px solid var(--line);border-radius:14px;padding:16px}
.steps{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}
.steps .card b{display:block;color:var(--teal2);font-size:13px}.steps .card h3{font-size:15.5px;margin:2px 0 6px}.steps .card p{margin:0;font-size:13.5px;color:var(--sub)}
.two{display:grid;grid-template-columns:1fr 1fr;gap:12px}.two .card h3{font-size:17px;margin:0 0 6px}.two .card p{margin:0 0 8px;font-size:14px}
.two .card ul{margin:0 0 10px;padding-left:1.2em;font-size:14px}.price{font-size:22px;font-weight:800;color:var(--teal2)}.price small{font-size:13px;color:var(--sub);font-weight:400}
a.b{display:inline-block;background:var(--teal);color:#fff;font-weight:800;border-radius:10px;padding:9px 16px;text-decoration:none}
a.b2{display:inline-block;border:2px solid var(--teal);color:var(--teal2);font-weight:800;border-radius:10px;padding:7px 14px;text-decoration:none;margin-left:6px}
.faq .card{margin-bottom:10px}.faq h3{font-size:15px;margin:0 0 4px}.faq p{margin:0;font-size:14px;color:var(--sub)}
footer{margin-top:28px;background:#12202f;color:#c9d6e2;font-size:13px}footer .wrap{padding:18px 16px}footer a{color:#7fe0d4}
@media(max-width:900px){.steps{grid-template-columns:repeat(2,minmax(0,1fr))}.two{grid-template-columns:minmax(0,1fr)}}
@media(max-width:620px){.hero .wrap{grid-template-columns:minmax(0,1fr) 84px;gap:10px;padding:20px 16px}.hero .mascot{width:84px}.hero h1{font-size:22px}.hero p{font-size:14px}
 .steps{grid-template-columns:minmax(0,1fr)}.top nav{font-size:12.5px;gap:10px}a.b2{margin:8px 0 0}}
</style>
</head><body>
<header class="top"><div class="wrap">
  <a class="brand" href="./">
    <img src="https://exbridge.jp/images/logo-mark-128.png" width="34" height="34" alt="株式会社エクスブリッジ">
    <img src="https://kurage.exbridge.jp/images/kurage_mascot_simple_v2.png" width="34" height="34" alt="">
    <span><b>Kurage 切り抜き</b><small>AIで切り抜き動画を自動作成</small></span></a>
  <nav><a href="https://proto.exbridge.jp/#ref=kkirinuki">デモ一覧</a><a href="<?= e($KAPP) ?>">オンプレミス版</a><a class="cta" href="https://exbridge.jp/contact.php#ref=kkirinuki">相談する</a></nav>
</div></header>
<div class="hero"><div class="wrap">
  <div>
    <span class="kicker">動画の「面白いところ」だけを、AI がテロップ付きの短い動画に</span>
    <h1>Kurage 切り抜き</h1>
    <p>動画から面白い部分を AI が選び、テロップ付きのダイジェスト（横）とショート動画（縦）を自動で作ります。見出し、強調する言葉の色、話している人の顔に合わせた縦の切り取りまで。選んだ場所とテロップは、画面で直して作り直せます。</p>
  </div>
  <img class="mascot" src="https://kurage.exbridge.jp/images/kurage_mascot_simple_v2.png" width="170" height="170" alt="Kurage のマスコット">
</div></div>
<div class="wrap">
  <div class="share">
    <button type="button" id="copy" data-copy="<?= e($SHARE . "\n" . $SELF) ?>">紹介文とURLをコピー</button>
    <a target="_blank" rel="noopener" href="https://twitter.com/intent/tweet?text=<?= rawurlencode($SHARE) ?>&url=<?= rawurlencode($SELF) ?>">Xで共有</a>
  </div>
  <div id="kk"></div>
  <p class="kk-note">見本の動画は、名古屋の株式会社ユニケミーさんの採用動画です（掲載の許可をいただいています）。作り方と、できあがった動画は<a href="<?= e($BLOG) ?>">ブログの記事</a>でも紹介しています。お持ちの動画を使うときは、自社の動画か、許可を得た動画にしてください。AI は当社のサーバーで動く gemma4 と、合言葉が必要な Codex から選べます。</p>
</div>
<section class="s wrap">
  <h2>何をしているか</h2>
  <div class="steps">
    <div class="card"><b>1</b><h3>文字起こし</h3><p>音声を、言葉ごとの時刻つきで文字にします（faster-whisper）。テロップを話すタイミングに合わせるためです。GPU が無ければ CPU で動きます。</p></div>
    <div class="card"><b>2</b><h3>AI が選ぶ</h3><p>面白い・人柄が伝わる・本音が出ている部分、見出しとタイトル、聞き間違いを直したテロップの文、強調する言葉を、AI が1回でまとめて出します。</p></div>
    <div class="card"><b>3</b><h3>切ってつなぐ</h3><p>選んだ場所の長さをプログラムが確かめ、切り出してつなぎます。ショートは顔を探して、話す人が真ん中に来るよう縦に切り取ります。</p></div>
    <div class="card"><b>4</b><h3>テロップを入れる</h3><p>見出し・テロップ・強調する言葉の色を入れて、ダイジェスト（横）とショート（縦）の MP4 にします。元の動画の字幕は帯で隠します。</p></div>
  </div>
  <h2>社内で使う・作業ごと頼む</h2>
  <div class="two">
    <div class="card"><h3>オンプレミス版（買い切り）</h3>
      <p class="price">100,000円<small>（税別）</small></p>
      <p>このデモと同じシステムを、社内のサーバーに置いて使えます。文字起こしと AI は社内で動くので、動画を社外に出さずに使えます。</p>
      <ul><li>Python が動くサーバー（社内サーバー・VPS・パソコン）。GPU があれば速く、無くても動きます</li><li>AI は、自社サーバーの LLM（gemma4 など）・OpenAI 互換の API・Codex・Claude Code から選べます</li><li>設置の手順書つき。Claude Code などの AI に渡せば、設置から1本目まで進められます</li></ul>
      <a class="b" href="<?= e($KAPP) ?>">Kurage App Store で見る</a></div>
    <div class="card"><h3>切り抜き動画づくりを頼む</h3>
      <p>動画をお預かりして、当社が切り抜き動画を作って納めます。採用動画・社員インタビュー・セミナーの録画・社長のメッセージなど、撮ったまま1本で置いてある動画を、何本もの短い動画にして使い回せるようにします。</p>
      <ul><li>横のダイジェストと、YouTube ショート・リール・TikTok 向けの縦の動画</li><li>見出し・テロップ・強調する言葉の色の手直しまで</li><li>AI-IT 顧問の仕事としてお受けしています</li></ul>
      <a class="b" href="https://exbridge.jp/contact.php#ref=kkirinuki-service">作業を相談する</a><a class="b2" href="<?= e($BLOG) ?>">作った例を見る</a></div>
  </div>
  <h2>よくある質問</h2>
  <div class="faq"><?php foreach ($faq as $x): ?><div class="card"><h3><?= e($x[0]) ?></h3><p><?= e($x[1]) ?></p></div><?php endforeach; ?></div>
</section>
<footer><div class="wrap">運営：<a href="https://exbridge.jp/#ref=kkirinuki">株式会社エクスブリッジ</a>（名古屋市瑞穂区）　AI を使った業務システムの開発　｜　<a href="https://proto.exbridge.jp/#ref=kkirinuki">デモ一覧</a>　｜　文字起こしは faster-whisper（MIT License）を使っています</div></footer>
<script>
window.KK_API = 'api.php?p=';
window.KK_SAMPLE_LABEL = {unichemy: 'ユニケミーさんの採用動画・6分38秒・掲載許可済み'};
document.getElementById('copy').addEventListener('click', async (ev) => { try { await navigator.clipboard.writeText(ev.target.dataset.copy); ev.target.textContent = 'コピーしました'; } catch (e) { prompt('コピーしてください', ev.target.dataset.copy); } });
</script>
<script src="app.js?v=2"></script>
</body></html>
