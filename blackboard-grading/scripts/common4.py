"""Shared v4 data boundary. Only aggregate summaries go to the terminal."""
import os, time, json, re, hashlib
from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP
from materials import write, load, io_path

def require(allowed, reason):
    if not allowed:
        raise ValueError(reason)

def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)

def sha(x):
    return hashlib.sha256(canonical(x).encode('utf-8')).hexdigest()

def ndig(v):
    require(type(v) in (int,float), '分值必须为数')
    x=Decimal(str(v))
    require(x.is_finite() and 0<=x<10**9 and x.as_tuple().exponent>=-5,'分值或精度不合法')
    return x

def normal(x):
    return int(x) if x==int(x) else float(x)

def word(v):
    require(isinstance(v,str) and v.strip(), '缺少非空文本')
    return v.strip()

def ident(v):
    require(isinstance(v,str) and re.fullmatch(r'[\w][\w.\-]{0,60}',v), '代号使用字母、数字、中文、下划线、点或连字符')
    return v

def account(s):
    require(s.get('slot') and re.fullmatch('[0-9a-f]{8}',s.get('actor','')), '请用本包的账号队列采集器')
    return sha([s['site'],s['slot'],s['actor']])[:20]

def scope_id(s):
    return sha([account(s),s['site'],s['course_id'],s['course'],s['term']])[:20]

def workspace(root,s):
    return Path(root)/('a-'+account(s))/('c-'+scope_id(s))

def event(out,stage,started,**stats):
    path=out/'private'/'perf.jsonl'
    path.parent.mkdir(parents=True,exist_ok=True)
    rec={'stage':stage,'at':int(time.time()*1000),'seconds':round(time.perf_counter()-started,4),**stats}
    with path.open('a',encoding='utf8') as f:
        f.write(canonical(rec)+'\n')
    return rec

def onefile(path):
    h=hashlib.sha256()
    with io_path(path).open('rb') as f:
        for b in iter(lambda:f.read(2**20),b''): h.update(b)
    return h.hexdigest()

def read_exact(path):
    def unique(pairs):
        r={}
        for k,v in pairs:
            require(k not in r,'JSON 存在重复字段')
            r[k]=v
        return r
    return json.loads(io_path(path).read_text(encoding='utf-8-sig'),object_pairs_hook=unique)

def scale(total,maximum,platform,policy):
    x=ndig(total); upper=ndig(maximum); platform=ndig(platform)
    require(0<=x<=upper and upper>0 and platform>0,'原分或平台满分不匹配')
    knots=policy.get('curve',[[0,0],[100,100]])
    pts=[(ndig(a),ndig(b)) for a,b in knots]
    require(len(pts)>=2 and pts[0][0]==0 and pts[-1][0]==100 and
            all(a<c and b<=d<=100 for (a,b),(c,d) in zip(pts,pts[1:])), '换算需为从 0 到 100 的非降折线')
    x=100*x/upper
    for (a,b),(c,d) in zip(pts,pts[1:]):
        if x<=c:
            z=(b+(x-a)*(d-b)/(c-a))*platform/100
            digits=policy.get('digits',2)
            require(type(digits) is int and 0<=digits<=5,'精度范围 0 至 5')
            return normal(min(platform,z.quantize(Decimal(1).scaleb(-digits),rounding=ROUND_HALF_UP)))

from functools import lru_cache
@lru_cache(maxsize=2)
def load_meter(df):
    """Only the public vocabulary table supplied locally is accepted. No remote fetch."""
    import tiktoken,tempfile,shutil
    cache=Path(df)
    if cache.is_dir():
        cache=cache/'o200k_base.tiktoken'
    require(onefile(cache)=='446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d','词表与本地测量口径不一致')
    from tiktoken_ext.openai_public import o200k_base
    key=hashlib.sha1(b'https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken').hexdigest()
    prior=os.environ.get('TIKTOKEN_CACHE_DIR')
    try:
        with tempfile.TemporaryDirectory() as tmp:
            folder=cache.parent.resolve()
            if not (folder/key).is_file() or onefile(folder/key)!=onefile(cache):
                folder=Path(tmp)
                shutil.copyfile(cache,folder/key)
            os.environ['TIKTOKEN_CACHE_DIR']=str(folder)
            return tiktoken.Encoding(**o200k_base())
    finally:
        if prior is None:os.environ.pop('TIKTOKEN_CACHE_DIR',None)
        else:os.environ['TIKTOKEN_CACHE_DIR']=prior

class Meter:
    def __init__(self,explicit=None):
        self.enc=None
        vocab=explicit or os.getenv('BB_VOCAB')
        if vocab:self.enc=load_meter(vocab)
        self.unit='o200k_base' if self.enc else 'chars'
    def size(self,s):
        return len(self.enc.encode_ordinary(s)) if self.enc else len(s)
