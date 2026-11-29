#!/usr/bin/env python3
"""Translate an SRT to colloquial Persian via Deepgram Think-Fast."""
import argparse
import json
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument('--key', required=True)
ap.add_argument('--system', required=True)
ap.add_argument('--input', required=True)
ap.add_argument('--output', required=True)
a = ap.parse_args()

srt = open(a.input, encoding='utf-8').read()
payload = json.dumps({
    'model': 'think-fast',
    'messages': [
        {'role': 'system', 'content': a.system},
        {'role': 'user', 'content': srt},
    ],
}).encode()
req = urllib.request.Request(
    'https://agent.deepgram.com/v1/think',
    data=payload,
    headers={'Authorization': 'Token ' + a.key, 'Content-Type': 'application/json'},
)
with urllib.request.urlopen(req, timeout=120) as r:
    content = json.loads(r.read())['choices'][0]['message']['content']
if not content or not content.strip():
    raise SystemExit('empty translation')
open(a.output, 'w', encoding='utf-8').write(content.strip())
import re
fa = 'YES' if re.search(r'[\u0600-\u06FF]', content) else 'NO'
timings = content.count('-->')
print(f'translated: {fa}-persian | timing-lines: {timings} | chars: {len(content)}')
if fa == 'NO' or timings < 1:
    raise SystemExit('translation output does not look like a Persian SRT')
