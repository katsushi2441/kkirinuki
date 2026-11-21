<?php
/**
 * Kurage 切り抜き — 0.3 の API への中継。ブラウザからは同じドメインの api.php?p=<パス> だけを呼ぶ。
 * 合言葉（API トークン）は kkirinuki_config.php（配置のときに書き込む。リポジトリには置かない）。
 * 動画は Range（再生位置の指定）をそのまま渡して返す（iPhone の再生とシークのため）。
 */
declare(strict_types=1);
$cfg = require __DIR__ . '/kkirinuki_config.php';
$p = (string)($_GET['p'] ?? '');
$method = $_SERVER['REQUEST_METHOD'] ?? 'GET';
function out(int $code, string $body): void { http_response_code($code); header('Content-Type: application/json; charset=utf-8'); header('Cache-Control: no-store'); header('X-Robots-Tag: noindex'); echo $body; exit; }
function base(array $cfg, string $path): CurlHandle {
    $ch = curl_init(rtrim($cfg['api'], '/') . '/api' . $path);
    curl_setopt_array($ch, [CURLOPT_CONNECTTIMEOUT => 8, CURLOPT_HTTPHEADER => ['X-KKIRINUKI-TOKEN: ' . $cfg['token'], 'X-Client-IP: ' . ($_SERVER['REMOTE_ADDR'] ?? '')]]);
    return $ch;
}
function mb(string $v): int { $n = (int)$v; $u = strtoupper(substr(trim($v), -1)); return $u === 'G' ? $n * 1024 : ($u === 'K' ? intdiv($n, 1024) : $n); }

if ($p === '/health') {
    $ch = base($cfg, '/health'); curl_setopt_array($ch, [CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => 15]);
    $r = curl_exec($ch); $d = is_string($r) ? json_decode($r, true) : null;
    if (!is_array($d)) { out(503, json_encode(['detail' => '切り抜きのサーバーにつながりませんでした'], JSON_UNESCAPED_UNICODE)); }
    $d['upload_mb'] = min(mb((string)ini_get('upload_max_filesize')), mb((string)ini_get('post_max_size')));
    out(200, json_encode($d, JSON_UNESCAPED_UNICODE));
}
if ($p === '/jobs' && $method === 'POST') {
    $f = [];
    foreach (['sample', 'engine', 'passcode', 'want', 'title', 'glossary', 'credit', 'face'] as $k) { if (isset($_POST[$k])) { $f[$k] = (string)$_POST[$k]; } }
    if (!empty($_FILES['file']['tmp_name']) && is_uploaded_file($_FILES['file']['tmp_name'])) {
        $f['file'] = new CURLFile($_FILES['file']['tmp_name'], 'video/mp4', 'upload.mp4');
    } elseif (isset($_FILES['file']) && ($_FILES['file']['error'] ?? 0) !== UPLOAD_ERR_NO_FILE && ($_FILES['file']['error'] ?? 0) !== UPLOAD_ERR_OK) {
        out(413, json_encode(['detail' => '動画が大きすぎます。このデモでは ' . ini_get('upload_max_filesize') . 'B までです'], JSON_UNESCAPED_UNICODE));
    }
    $ch = base($cfg, '/jobs'); curl_setopt_array($ch, [CURLOPT_POST => true, CURLOPT_POSTFIELDS => $f, CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => 300]);
    $r = curl_exec($ch); $c = (int)curl_getinfo($ch, CURLINFO_RESPONSE_CODE);
    if ($r === false) { out(503, json_encode(['detail' => '切り抜きのサーバーにつながりませんでした'], JSON_UNESCAPED_UNICODE)); }
    out($c, (string)$r);
}
if (preg_match('#^/jobs/([0-9]{8}-[0-9]{6}-[a-f0-9]{6})$#', $p) && $method === 'GET') {
    $ch = base($cfg, $p); curl_setopt_array($ch, [CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => 20]);
    $r = curl_exec($ch); $c = (int)curl_getinfo($ch, CURLINFO_RESPONSE_CODE);
    out($r === false ? 503 : $c, $r === false ? '{}' : (string)$r);
}
if (preg_match('#^/jobs/([0-9]{8}-[0-9]{6}-[a-f0-9]{6})/edit$#', $p) && $method === 'POST') {
    $body = (string)file_get_contents('php://input');
    if (strlen($body) > 200000) { out(413, '{}'); }
    $ch = base($cfg, $p); curl_setopt_array($ch, [CURLOPT_POST => true, CURLOPT_POSTFIELDS => $body, CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => 20]);
    curl_setopt($ch, CURLOPT_HTTPHEADER, ['X-KKIRINUKI-TOKEN: ' . $cfg['token'], 'Content-Type: application/json']);
    $r = curl_exec($ch); $c = (int)curl_getinfo($ch, CURLINFO_RESPONSE_CODE);
    out($r === false ? 503 : $c, $r === false ? '{}' : (string)$r);
}
if (preg_match('#^/jobs/([0-9]{8}-[0-9]{6}-[a-f0-9]{6})/file/(digest|short)\.(mp4|jpg)$#', $p)) {
    $ch = base($cfg, $p);
    $h = ['X-KKIRINUKI-TOKEN: ' . $cfg['token']];
    if (!empty($_SERVER['HTTP_RANGE'])) { $h[] = 'Range: ' . $_SERVER['HTTP_RANGE']; }
    curl_setopt($ch, CURLOPT_HTTPHEADER, $h);
    curl_setopt($ch, CURLOPT_TIMEOUT, 300);
    curl_setopt($ch, CURLOPT_HEADERFUNCTION, function ($c, $line) {
        if (preg_match('#^HTTP/\S+\s+(\d+)#', $line, $m)) { http_response_code((int)$m[1]); }
        elseif (preg_match('#^(Content-Type|Content-Length|Content-Range|Accept-Ranges|ETag|Last-Modified):#i', $line)) { header(trim($line)); }
        return strlen($line);
    });
    curl_setopt($ch, CURLOPT_WRITEFUNCTION, function ($c, $data) { echo $data; return strlen($data); });
    header('Cache-Control: private, max-age=600'); header('X-Robots-Tag: noindex');
    if (!empty($_GET['dl'])) { header('Content-Disposition: attachment; filename="kkirinuki-' . basename($p) . '"'); }
    curl_exec($ch);
    exit;
}
out(404, '{}');
