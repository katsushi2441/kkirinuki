#!/usr/bin/env bash
# Kurage 切り抜き（kkirinuki）のデモの公開。https://proto.exbridge.jp/kkirinuki/
# 画面（PHP・JS・CSS）を heteml に置く。処理は 0.3 の kkirinuki.service（:18391）。
# API トークンはこのスクリプトが kkirinuki_config.php に書き込む（リポジトリに置かない）。
set -euo pipefail
cd "$(dirname "$0")/.."
for f in public/*.php; do /usr/bin/php -l "$f" >/dev/null; done
TOKEN=$(grep -m1 '^KKIRINUKI_API_TOKEN=' .env | cut -d= -f2)
[ -n "$TOKEN" ] || { echo "KKIRINUKI_API_TOKEN が .env にない" >&2; exit 1; }
curl -s -m 8 http://127.0.0.1:18391/api/health | grep -q '"ok":true' || { echo "kkirinuki.service が動いていない" >&2; exit 1; }
set -a; . /home/kojima/work/aixec/.env; set +a
remote="/web/proto_exbridge_jp/kkirinuki"
up() { curl --fail --silent --show-error --ftp-create-dirs -T "$1" "ftp://${FTP_USER}:${FTP_PASS}@${FTP_HOST}${remote}/${2}"; echo "up: $2"; }
tmp=$(mktemp)
printf "<?php\nreturn ['api' => 'http://exbridge.ddns.net:18391', 'token' => '%s'];\n" "$TOKEN" > "$tmp"
up "$tmp" kkirinuki_config.php; rm -f "$tmp"
printf 'AddHandler php-script .php\nDirectoryIndex index.php\n<Files "kkirinuki_config.php">\n  Require all denied\n</Files>\n' > public/.htaccess
up public/.htaccess .htaccess
up public/api.php api.php
up public/index.php index.php
up web/app.js app.js
up web/kk.css kk.css
up public/kkirinuki-ogp.png kkirinuki-ogp.png
echo "published: https://proto.exbridge.jp/kkirinuki/"
