"""Rebuild the clean application from its release allow-list. Never walk a teaching workspace."""
from pathlib import Path,PurePosixPath
import hashlib,json,os,zipfile
def archive(base,target):
    base=Path(base).resolve()
    listing=base/'tools/release.files.json'
    manifest=json.loads(listing.read_text(encoding='utf8'))
    blobs={}
    for f,expected in manifest['files'].items():
        safe=PurePosixPath(f)
        if safe.is_absolute() or '..' in safe.parts or any(x.startswith('.bb-') or x in ('kit','courses','.git','__pycache__') for x in safe.parts):
            raise ValueError('清单含私有目录。')
        path=(base/safe).resolve()
        if not path.is_relative_to(base):raise ValueError('清单含外部文件。')
        data=path.read_bytes()
        if hashlib.sha256(data).hexdigest()!=expected:raise ValueError('程序文件已改动，保留原始安装包。'+f)
        blobs[f]=data
    blobs['tools/release.files.json']=listing.read_bytes()
    target=Path(target)
    target.parent.mkdir(exist_ok=True,parents=True)
    if target.exists():raise ValueError('目标文件已存在。')
    with zipfile.ZipFile(target,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for k in sorted(blobs):
            entry=zipfile.ZipInfo(k,(2026,12,17,9,0,0))
            entry.create_system=3
            entry.external_attr=(0o100755 if k=='bb.sh' else 0o100644)<<16
            z.writestr(entry,blobs[k],compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
    return dict(file=str(target),files=len(blobs),sha256=hashlib.sha256(target.read_bytes()).hexdigest(),private_data=False)
