#!/usr/bin/env python3
"""Batch pipeline for TikTok shortdrama episodes — runs fully on a GitHub runner.

For each episode N in [ep_start, ep_end]:
  D1 upsert row → discover (episode API) → download video from CDN →
  Persian SRT (repo file if exists, else captions→translate) → burn (libass) →
  Zernio R2 upload → bot sendVideo (seed file_id) → D1 update.

All HTTP via urllib; ffmpeg / vtt2srt.py / zernio_upload.mjs via subprocess."""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

FA = str.maketrans('0123456789', '۰۱۲۳۴۵۶۷۸۹')


def to_fa(n):
    return str(n).translate(FA)


def http_json(url, method='GET', headers=None, data=None, timeout=120):
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    if body:
        req.add_header('Content-Type', 'application/json')
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def http_get(url, headers=None, timeout=120):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def d1(acc, token, dbid, sql, params=None):
    res = http_json(
        f'https://api.cloudflare.com/client/v4/accounts/{acc}/d1/database/{dbid}/query',
        'POST',
        {'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'},
        {'sql': sql, 'params': params or []},
    )
    if not res.get('success'):
        raise RuntimeError(f'D1 query failed: {json.dumps(res)[:300]}')
    return res


def download(url, dest, headers, timeout=300):
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r, open(dest, 'wb') as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
    return os.path.getsize(dest)


ap = argparse.ArgumentParser()
ap.add_argument('--drama', required=True)
ap.add_argument('--ep-start', type=int, required=True)
ap.add_argument('--ep-end', type=int, required=True)
ap.add_argument('--series-title', required=True)
ap.add_argument('--price', type=int, default=59000)
ap.add_argument('--free-range', type=int, default=10)
ap.add_argument('--channel', default='@seryal_hoshmasnoyi')
ap.add_argument('--api-url', required=True)
ap.add_argument('--api-cookie', required=True)
ap.add_argument('--cdn-ua', required=True)
ap.add_argument('--cdn-cookie', required=True)
ap.add_argument('--dg-key', required=True)
ap.add_argument('--translate-system', required=True)
ap.add_argument('--zernio-key', required=True)
ap.add_argument('--bot-token', required=True)
ap.add_argument('--cf-token', required=True)
ap.add_argument('--cf-account', required=True)
ap.add_argument('--db-id', required=True)
a = ap.parse_args()

E = a
results = []

# --- 0) ensure series row ---
row = d1(E.cf_token, E.cf_account, E.db_id,
         'SELECT id, price_toman, free_range FROM series WHERE title = ?', [E.series_title])['results']
if row:
    series_id = row[0]['id']
    d1(E.cf_token, E.cf_account, E.db_id,
       'UPDATE series SET price_toman = ?, free_range = ?, is_active = 1, updated_at = datetime(\'now\') WHERE id = ?',
       [E.price, E.free_range, series_id])
else:
    d1(E.cf_token, E.cf_account, E.db_id,
       'INSERT INTO series (title, description, price_toman, free_range, is_active) VALUES (?, ?, ?, ?, 1)',
       [E.series_title, '', E.price, E.free_range])
    series_id = d1(E.cf_token, E.cf_account, E.db_id,
                   'SELECT id FROM series WHERE title = ?', [E.series_title])['results'][0]['id']
print(f'series_id={series_id}', flush=True)

# --- per-episode loop ---
ok, failed = [], []
for n in range(E.ep_start, E.ep_end + 1):
    t0 = time.time()
    tag = f'ep{n:02d}'
    try:
        # 1) discover
        idx = n - 1
        url = E.api_url
        p = urllib.parse.urlparse(url)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(p.query, keep_blank_values=True).items()}
        q.update({'dramaID': E.drama, 'cursor': '0', 'count': '24'})
        list_url = urllib.parse.urlunparse(p._replace(query=urllib.parse.urlencode(q)))
        data = http_json(list_url, headers={
            'user-agent': E.cdn_ua, 'cookie': E.api_cookie,
            'referer': f'https://www.tiktok.com/shortdrama/episode/{E.drama}/1',
            'accept': 'application/json, text/plain, */*'})
        items = data.get('itemList') or []
        raw = items[idx] if idx < len(items) else None
        if raw is None:
            raise RuntimeError(f'itemList has {len(items)} items, need index {idx}')
        video = raw.get('video') or {}
        play = video.get('playAddr') or video.get('downloadAddr') or ''
        duration = video.get('duration') or 0
        cla = video.get('claInfo') or {}
        tracks = cla.get('captionInfos') or []
        eng = next((t for t in tracks if (t.get('languageCode') or '').lower().startswith('en')), None)
        cap_url = (eng or (tracks[0] if tracks else {})).get('url') or ''

        # 2) D1 upsert episode row
        d1(E.cf_token, E.cf_account, E.db_id,
           'INSERT INTO episodes (series_id, ep_number, title, duration) VALUES (?, ?, ?, ?) '
           'ON CONFLICT(series_id, ep_number) DO UPDATE SET duration = excluded.duration',
           [series_id, n, f'قسمت {to_fa(n)}', duration])

        # 3) download video
        size = download(play, 'episode.mp4', {
            'user-agent': E.cdn_ua, 'cookie': E.cdn_cookie,
            'referer': 'https://www.tiktok.com/', 'origin': 'https://www.tiktok.com'})
        if size < 1_000_000:
            raise RuntimeError(f'video too small: {size}')
        magic = open('episode.mp4', 'rb').read(8)[4:8]
        if magic != b'ftyp':
            raise RuntimeError('not an MP4')

        # 4) Persian SRT: repo file if exists, else translate EN captions
        repo_srt = Path(f'srts/ep{n:02d}.fa.srt')
        if repo_srt.exists():
            fa_srt = repo_srt.read_text(encoding='utf-8')
            srt_src = 'repo'
        else:
            if not cap_url:
                raise RuntimeError('no captions and no repo SRT')
            vtt = http_get(cap_url, headers={'user-agent': E.cdn_ua}, timeout=60).decode('utf-8', 'replace')
            srt_en = subprocess.run([sys.executable, 'scripts/vtt2srt.py'], input=vtt,
                                    capture_output=True, text=True, check=True).stdout
            open('en.srt', 'w', encoding='utf-8').write(srt_en)
            payload = json.dumps({
                'model': 'think-fast',
                'messages': [
                    {'role': 'system', 'content': E.translate_system},
                    {'role': 'user', 'content': srt_en},
                ],
            }).encode()
            req = urllib.request.Request('https://agent.deepgram.com/v1/think', data=payload, headers={
                'Authorization': 'Token ' + E.dg_key, 'Content-Type': 'application/json'})
            with urllib.request.urlopen(req, timeout=120) as r:
                fa_srt = json.loads(r.read())['choices'][0]['message']['content'].strip()
            srt_src = 'translated'
        open('fa.srt', 'w', encoding='utf-8').write(fa_srt)

        # 5) burn
        style = ("FontName=Vazirmatn,Bold=-1,FontSize=20,PrimaryColour=&H00FFFFFF,"
                 "OutlineColour=&HC8000000,BackColour=&H80000000,BorderStyle=1,Outline=1.3,"
                 "Shadow=0.8,Alignment=2,MarginV=28,WrapStyle=0")
        out = f'out-{tag}.mp4'
        subprocess.run(['ffmpeg', '-y', '-i', 'episode.mp4',
                        '-vf', f'subtitles=fa.srt:fontsdir=fonts:force_style={style!r}',
                        '-c:v', 'libx264', '-crf', '23', '-preset', 'veryfast', '-c:a', 'copy',
                        out], check=True, capture_output=True, timeout=600)
        out_size = os.path.getsize(out)

        # 6) Zernio R2 upload (node helper)
        rz = subprocess.run(['node', 'scripts/zernio_upload.mjs', E.zernio_key, out, f'{tag}.mp4'],
                            capture_output=True, text=True, check=True, timeout=300)
        public_url = next(l.split(' ', 1)[1] for l in rz.stdout.splitlines() if l.startswith('PUBLICURL '))

        # 7) seed file_id: bot sends by URL (protect_content)
        q = urllib.parse.urlencode({'chat_id': E.channel, 'video': public_url,
                                    'supports_streaming': 'true', 'protect_content': 'true'})
        sent = http_json(f'https://api.telegram.org/bot{E.bot_token}/sendVideo?{q}', timeout=180)
        if not sent.get('ok'):
            raise RuntimeError(f'sendVideo failed: {json.dumps(sent)[:200]}')
        file_id = sent['result']['video']['file_id']

        # 8) D1: store file_id + r2_url
        d1(E.cf_token, E.cf_account, E.db_id,
           'UPDATE episodes SET file_id = ?, r2_url = ? WHERE series_id = ? AND ep_number = ?',
           [file_id, public_url, series_id, n])

        dt = round(time.time() - t0)
        line = f'{tag}: OK | dl={size}B out={out_size}B | srt={srt_src} | file_id=yes | {dt}s'
        results.append((n, 'OK', line))
        print(line, flush=True)
        ok.append(n)
        for f in ('episode.mp4', 'fa.srt', 'en.srt', out):
            if os.path.exists(f):
                os.remove(f)
    except Exception as exc:
        line = f'{tag}: FAILED | {type(exc).__name__}: {exc}'
        print(line, flush=True)
        results.append((n, 'FAIL', line))
        failed.append(n)

print(flush=True)
print(f'=== SUMMARY: ok={len(ok)} failed={len(failed)} | ok_eps={ok} | failed_eps={failed} ===', flush=True)
if failed:
    sys.exit(1)
