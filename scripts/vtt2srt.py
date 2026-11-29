#!/usr/bin/env python3
"""Convert TikTok WebVTT captions to SRT on stdin -> stdout."""
import re
import sys

txt = sys.stdin.read()
txt = re.sub(r'^WEBVTT[^\n]*\n', '', txt)
txt = re.sub(r'^NOTE.*?(?:\n\n|\Z)', '', txt, flags=re.S | re.M)

out = []
n = 1
for block in re.split(r'\n\s*\n', txt.strip()):
    if not block.strip() or block.lstrip().startswith('NOTE'):
        continue
    lines = block.splitlines()
    ti = next((i for i, l in enumerate(lines) if '-->' in l), None)
    if ti is None:
        continue
    ts = lines[ti]
    m = re.match(
        r'(?:(\d+):)?(\d{2}):(\d{2})\.(\d{3})\s*-->\s*(?:(\d+):)?(\d{2}):(\d{2})\.(\d{3})',
        ts,
    )
    if not m:
        continue
    g = m.groups()
    h1 = g[0] or '00'
    start = f'{h1}:{g[1]}:{g[2]},{g[3]}'
    h2 = g[4] or '00'
    end = f'{h2}:{g[5]}:{g[6]},{g[7]}'
    text = re.sub(r'<[^>]+>', '', '\n'.join(lines[ti + 1:])).strip()
    if not text:
        continue
    out.append(f'{n}\n{start} --> {end}\n{text}')
    n += 1

sys.stdout.write('\n\n'.join(out) + '\n')
