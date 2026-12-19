"""Reproduce the v0.7 release from this checkout, without reading any classroom data.

Run 'python -B dev/package.py --check' to verify without producing local files.
With no arguments, it writes a new share/v0.7 directory and never overwrites one.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import zipfile

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / 'dev' / 'guide'
sys.path.insert(0, str(ROOT / 'tools'))
from export6 import archive
from make_example import generate

VERSION = '0.7'
SKILL = '.codebuddy/skills/blackboard-trial/SKILL.md'


def skill_zip(source: bytes) -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w') as z:
        entry = zipfile.ZipInfo('SKILL.md', (2026, 12, 18, 9, 0, 0))
        entry.create_system = 3
        entry.external_attr = 0o100644 << 16
        z.writestr(entry, source, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return output.getvalue()


def teacher_page(trial: bytes, sample: bytes, package: bytes | None = None) -> bytes:
    def embed(name, data):
        b64 = base64.b64encode(data).decode('ascii')
        return f'<script type="application/octet-stream" id="{name}">{b64}</script>'

    main = (GUIDE / 'index.html').read_text(encoding='utf-8')
    for key, file in [('FORM', 'form.html'), ('JS', 'guide.js'), ('CSS', 'style.css'),
                      ('CONFIG', 'config.js'), ('ART', 'art.svg')]:
        main = main.replace(f'@@{key}@@', (GUIDE / file).read_text(encoding='utf-8'))
    if package is None:
        action = '<span class="downloaded">✓　已在安装包内</span>'
        note = '请确认已经完整解压，再打开整个项目。'
        data = ''
    else:
        action = '<button class="primary" id="download" type="button">↓　下载通用 ZIP</button>'
        note = f'本页内含通用包，约 {round(len(package) / 1024)} KB。首次准备环境需联网。'
        data = embed('archive', package)
    data += embed('trialArchive', trial) + embed('exampleData', sample)
    main = main.replace('@@ZIP@@', action).replace('@@NOTE@@', note).replace('@@DATA@@', data)
    if '@@' in main:
        raise ValueError('教程有未替换的占位符。')
    return main.encode('utf-8')


def build() -> dict[str, bytes]:
    manifest = json.loads((ROOT / 'tools/release.files.json').read_bytes())
    if manifest['release'] != VERSION:
        raise ValueError('发布脚本与文件清单的版本不一致。')
    with TemporaryDirectory() as temp:
        path = Path(temp) / 'portable.zip'
        archive(ROOT, path)
        with zipfile.ZipFile(path) as z:
            if z.testzip() is not None or len(z.namelist()) != len(manifest['files']) + 1:
                raise ValueError('ZIP 内容不完整。')
            trial = skill_zip(z.read(SKILL))
            sample = generate()
            if sample != z.read('批注复核示例.html'):
                raise ValueError('虚构示例的源码与成品不一致。')
            if teacher_page(trial, sample) != z.read('开始使用.html'):
                raise ValueError('教程源码与包内页面不一致。')
        package = path.read_bytes()
    files = {
        f'blackboard-grading-v{VERSION}.zip': package,
        f'Blackboard-v{VERSION}-teacher.html': teacher_page(trial, sample, package),
        f'Blackboard-v{VERSION}-review.html': sample,
        f'blackboard-trial-v{VERSION}.zip': trial,
    }
    sums = ''.join(f'{hashlib.sha256(contents).hexdigest()}  {name}\n'
                   for name, contents in files.items())
    files['SHA256SUMS.txt'] = sums.encode('ascii')
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Verify without saving any files.')
    args = parser.parse_args()
    files = build()
    print(files['SHA256SUMS.txt'].decode('ascii'), end='')
    if not args.check:
        destination = ROOT / 'share' / f'v{VERSION}'
        destination.mkdir(parents=True, exist_ok=False)
        for name, data in files.items():
            (destination / name).write_bytes(data)
        print('Saved:', destination)


if __name__ == '__main__':
    main()
