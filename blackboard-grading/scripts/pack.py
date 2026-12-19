"""Join a local manifest to provisional scores once. Prints no names or credentials."""
import json
import re
import sys
from decimal import Decimal
from check_queue import load, require


def number(value):
    require(type(value) in (float, int) and 0 <= value < 10**12, '分值无效')
    s = format(Decimal(str(value)).normalize(), 'f')
    require(len(s.partition('.')[2]) <= 5, '请按平台精度确定分数')
    return s if value else '0'


def checksum(data):
    # Same Unicode code points as the JS runner. This is not an authorization token.
    h = 2166136261
    for c in json.dumps(data, ensure_ascii=False, separators=(',', ':')):
        h = ((h ^ ord(c)) * 16777619) & 0xffffffff
    return format(h, '08x')


def pack(manifest, records,version=None):
    s, rows = manifest['scope'], manifest['rows']
    scores = {};messages={}
    for rec in records:
        ref = rec['ref']
        require(ref not in scores, '同一次提交出现两次')
        scores[ref] = None if rec.get('blocked') else rec['score']
        if version and scores[ref] is not None and rec.get('feedback_mode')=='随分提交' and rec.get('feedback'):
            require(not rec.get('feedback_issue'),'反馈未就绪')
            messages[ref]=rec['feedback']
    data, values = [], []
    for row in rows:
        ref, k = row['ref'], row['k']
        title, maximum = s['items'][k]
        require(re.fullmatch('[0-9a-f]{8}',ref) and ref in scores, '清单缺分或重复。待复核项用 null 占位')
        value = scores.pop(ref)
        text = None if value is None else number(value)
        require(maximum > 0 and (value is None or value <= maximum), '分数超过项目满分')
        data.append([ref,k,title,number(maximum),row['time'],row['attempt'],row['late'],text])
        values.append(value)
    require(not scores, '分数表含清单外的记录，请按批次分开')
    actor=[s['slot'],s['actor']] if s.get('actor') else []
    payload=[s['site'],s['course_id'],s['term'],s['course'],*actor,data]
    packet={'scores':values}
    if version:
        comments=[messages.get(row['ref']) for row in rows]
        packet.update(version=version,feedback=comments)
        payload.extend([version,comments])
    return {**packet,'check':checksum(payload)}


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit('Usage: python -X utf8 scripts/pack.py manifest.json scores.json')
    try:
        print(json.dumps(pack(load(sys.argv[1]),load(sys.argv[2])),separators=(',', ':')))
    except (KeyError, IndexError, ValueError, TypeError, OSError) as e:
        sys.exit('未生成分数清单。' + str(e))
