#!/usr/bin/env python3
"""Replay the ShortDrama episode API and pick the first episode with EN captions.

Writes meta.json: episode_id, desc, duration, play_addr, caption_url, caption_lang.
Exits 3 when no episode with caption tracks is found (fail loudly, like the worker)."""
import argparse
import json
import sys
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse

import requests


def rebuild(url: str, overrides: dict) -> str:
    p = urlparse(url)
    q = {k: v[0] for k, v in parse_qs(p.query, keep_blank_values=True).items()}
    q.update(overrides)
    return urlunparse(p._replace(query=urlencode(q)))


ap = argparse.ArgumentParser()
ap.add_argument('--url', required=True)
ap.add_argument('--cookie', required=True)
ap.add_argument('--ua', required=True)
ap.add_argument('--drama', required=True)
ap.add_argument('--max-check', type=int, default=24)
a = ap.parse_args()

url = rebuild(a.url, {'dramaID': a.drama, 'cursor': '0', 'count': '24'})
r = requests.get(url, headers={
    'user-agent': a.ua,
    'cookie': a.cookie,
    'referer': f'https://www.tiktok.com/shortdrama/episode/{a.drama}/1',
    'accept': 'application/json, text/plain, */*',
}, timeout=45)
r.raise_for_status()
data = r.json()
items = data.get('itemList') or []
print(f'itemList: {len(items)} episodes', flush=True)
if not items:
    print('keys:', list(data.keys())[:12])
    sys.exit(2)

chosen = None
for raw in items[: a.max_check]:
    video = raw.get('video') or {}
    tracks = (video.get('claInfo') or {}).get('captionInfos') or []
    eng = next((t for t in tracks if (t.get('languageCode') or '').lower().startswith('en')), None)
    if eng and (eng.get('url') or next(iter(eng.get('urlList') or []), '')):
        chosen = (raw, video, eng)
        break
if chosen is None:
    for raw in items[: a.max_check]:
        video = raw.get('video') or {}
        tracks = (video.get('claInfo') or {}).get('captionInfos') or []
        if tracks:
            chosen = (raw, video, tracks[0])
            break
if chosen is None:
    print('ERROR: no episode with caption tracks in first', a.max_check)
    sys.exit(3)

raw, video, track = chosen
play = video.get('playAddr') or video.get('downloadAddr') or ''
curl = track.get('url') or next(iter(track.get('urlList') or []), '')
meta = {
    'episode_id': str(raw.get('id')),
    'desc': raw.get('desc') or '',
    'duration': video.get('duration') or 0,
    'play_addr': play,
    'caption_url': curl,
    'caption_lang': track.get('languageCode') or '?',
    'caption_is_auto': bool(track.get('isAutoGen')),
}
with open('meta.json', 'w', encoding='utf-8') as f:
    json.dump(meta, f, ensure_ascii=False, indent=1)
print('chosen episode_id:', meta['episode_id'])
print('desc:', meta['desc'][:70])
print('duration:', meta['duration'], 's | caption_lang:', meta['caption_lang'])
print('play_addr host:', urlparse(play).hostname if play else 'NONE')
print('caption host:', urlparse(curl).hostname if curl else 'NONE')
