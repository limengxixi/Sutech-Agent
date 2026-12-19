"""Local static readers. All source files are inert blobs with opaque names."""
from pathlib import Path
import csv, io, json, os, re, hashlib, zipfile, shutil, subprocess, warnings
from xml.etree import ElementTree as ET

VERSION = '4a'
MB = 1024 * 1024
LIMIT = 160 * MB
IMAGES = {'jpeg','jpg','png','heic','heif','webp','bmp','tif','tiff','gif'}
CODE = {'m','py','cpp','c','h','r','java','js','ipynb','jl','v','sql','ino'}
TEXT = CODE | {'txt','md','csv','tex','log','dat','tsv','json','yaml','yml'}
def digest(b): return hashlib.sha256(b).hexdigest()
def ext(n):
    x=Path(n).suffix.lower().lstrip('.')
    return x if re.fullmatch('[a-z0-9]{1,10}',x) else 'bin'
def io_path(path):
    """Use the Win32 extended form only for long I/O. Keep public paths and cache keys unchanged."""
    p=Path(path)
    if os.name!='nt':return p
    s=os.path.abspath(p)
    # Count UTF-16 units, including supplementary characters. Leave room for .part and mkdir.
    if s.startswith(('\\\\?\\','\\\\.\\')):return p
    # A plan may reference a teacher file through ../.. . Its literal path can
    # exceed MAX_PATH even if the normalized path is short.
    if len(s.encode('utf-16-le','surrogatepass'))<2*240:return Path(s)
    if s.startswith('\\\\'):return Path('\\\\?\\UNC\\'+s[2:])
    return Path('\\\\?\\'+s)
def write(path,data):
    path=io_path(path); path.parent.mkdir(exist_ok=True,parents=True)
    tmp=path.with_suffix(path.suffix+'.part')
    if isinstance(data,bytes): tmp.write_bytes(data)
    else: tmp.write_text(data if isinstance(data,str) else json.dumps(data,ensure_ascii=False,separators=(',',':')),encoding='utf8')
    os.replace(tmp,path)
def load(path): return json.loads(io_path(path).read_text(encoding='utf-8-sig'))
def decode(b):
    for enc in (['utf-16'] if b.startswith((b'\xff\xfe',b'\xfe\xff')) else ['utf-8-sig','gb18030']):
        try: return b.decode(enc).replace('\r\n','\n').replace('\r','\n')
        except UnicodeError:pass
    raise ValueError('encoding')
def xml(b):
    if b'<!DOCTYPE' in b.upper() or b'<!ENTITY' in b.upper():raise ValueError('xml')
    return ET.fromstring(b)
def zread(z,n,limit=LIMIT):
    info=n if isinstance(n,zipfile.ZipInfo) else z.getinfo(n)
    if info.file_size>limit: raise ValueError('size')
    with z.open(info) as f:data=f.read(limit+1)
    if len(data)>limit:raise ValueError('size')
    return data
def tag(e):return e.tag.rsplit('}',1)[-1]
def unit(p,t='',visual='',**extra):
    return dict(p=str(p),t=t if str(p).startswith('L') else t.strip('\n'),v=visual,**extra)
def pdf(src):
    import fitz
    fitz.TOOLS.mupdf_display_errors(False)
    doc=fitz.open(stream=src,filetype='pdf')
    with doc:
        if doc.needs_pass or len(doc)>1000:raise ValueError('locked_or_large')
        for p in doc:
            s=p.get_text('text')
            textlen=len(re.sub(r'\s','',s))
            imgs=p.get_image_info()
            # Scans can contain a small, selectable label above a page-sized bitmap.
            area=max((abs(fitz.Rect(im['bbox'])) for im in imgs),default=0)
            full=area>0.58*abs(p.rect)
            few=textlen<55 or s.count('\ufffd')>max(3,textlen//10)
            visual='scan' if few or full else 'figure' if imgs else ''
            if not visual:
                if sum(a[0] in ('stroke-path','fill-path') for a in p.get_bboxlog())>20:visual='plot'
            yield unit(p.number+1,s,visual,images=len(imgs))
def docx(src):
    with zipfile.ZipFile(io.BytesIO(src)) as z:
        root=xml(zread(z,'word/document.xml',32*MB))
        blocks=[];start=1;size=0;idx=0;math=False
        for para in root.iter():
            if tag(para)!='p': continue
            s=''.join((e.text or '') if tag(e)=='t' else ' ' if tag(e) in ('tab','br') else '' for e in para.iter()).strip()
            if not s:continue
            if size>1300:
                yield unit('P%d-%d'%(start,idx),'\n'.join(blocks),'math' if math else '')
                start=idx+1;size=0;blocks=[];math=False
            math|=any(tag(e)=='oMath' for e in para.iter())
            idx+=1;size+=len(s);blocks.append(s)
        if blocks:yield unit('P%d-%d'%(start,idx),'\n'.join(blocks),'math' if math else '')
        media=[n for n in z.namelist() if n.startswith('word/media/') and not n.endswith('/')]
        for i,n in enumerate(media,1):yield unit('M'+str(i),'','media' if ext(n) in IMAGES else 'unsupported_media')
def excel(src):
    with zipfile.ZipFile(io.BytesIO(src)) as z:
        strings=[]
        if 'xl/sharedStrings.xml' in z.namelist():
            strings=[''.join(e.itertext()) for e in xml(zread(z,'xl/sharedStrings.xml',32*MB))]
        for i,n in enumerate(sorted(n for n in z.namelist() if re.fullmatch(r'xl/worksheets/sheet\d+\.xml',n)),1):
            rows=[]; grid=[]
            for r in xml(zread(z,n,48*MB)).iter():
                if tag(r)!='row':continue
                cells=[];values={}
                for c in r:
                    if tag(c)!='c':continue
                    v=next((e.text for e in c if tag(e)=='v'),'') or ''
                    if c.get('t')=='s' and v.isdigit():v=strings[int(v)]
                    if c.get('t')=='inlineStr':v=''.join(c.itertext())
                    form=next((e.text for e in c if tag(e)=='f'),None)
                    ref=c.get('r','')
                    if v or form:values[re.sub(r'\d+$','',ref)]=[v,form]
                    if form:v='='+form+' → '+v
                    if v:cells.append(c.get('r','')+':'+v)
                if cells:
                    rows.append(' '.join(cells))
                    grid.append([int(r.get('r',len(rows))),values])
            for p in range(0,len(rows),50):yield unit('S%d.%d'%(i,p//50+1),'\n'.join(rows[p:p+50]),rows=grid[p:p+50])
def pillow():
    try:
        from pillow_heif import register_heif_opener
        register_heif_opener()
    except ImportError:pass
    from PIL import Image
    return Image
def parse(src,suffix):
    if suffix=='pdf':yield from pdf(src)
    elif suffix=='docx':yield from docx(src)
    elif suffix=='xlsx':yield from excel(src)
    elif suffix in IMAGES:
        Image=pillow()
        with Image.open(io.BytesIO(src)) as im:
            size=im.size
            if size[0]*size[1]>60000000:raise ValueError('image_too_large')
            yield unit(1,'','image',size=size)
    elif suffix in TEXT:
        s=decode(src)
        if '\x00' in s:raise ValueError('binary')
        if suffix=='ipynb':
            s='\n'.join(''.join(c.get('source',[])) for c in json.loads(s)['cells'] if c.get('cell_type') in ('markdown','code'))
        if len(s)>8*MB:raise ValueError('text_too_large')
        lines=s.splitlines()
        for i in range(0,len(lines),60):
            yield unit('L%d-%d'%(i+1,min(i+60,len(lines))),'\n'.join(lines[i:i+60]))
    elif suffix=='ncslab':
        w=json.loads(src)['widgetsList']
        yield unit('config','控件数 '+str(len(w))+'，各控件参数个数 '+str([len(x.get('params') or []) for x in w]),'static')
    elif suffix=='npz':
        import numpy as np
        with zipfile.ZipFile(io.BytesIO(src)) as z:
            if len(z.infolist())>128:raise ValueError('npz')
            for i,f in enumerate(z.infolist(),1):
                a=np.load(io.BytesIO(zread(z,f,16*MB)),allow_pickle=False)
                yield unit('array'+str(i),str(a.shape)+' '+str(a.dtype)+' '+np.array2string(a,threshold=12,edgeitems=2))
    else:raise ValueError('unsupported')
def nested(src,suffix,path):
    if suffix=='zip':
        with zipfile.ZipFile(io.BytesIO(src)) as z:
            entries=[e for e in z.infolist() if not e.is_dir() and not e.filename.startswith('__MACOSX/') and Path(e.filename).name not in ('.DS_Store','Thumbs.db')]
            if len(entries)>256 or sum(e.file_size for e in entries)>320*MB:raise ValueError('archive_size')
            for e in entries:
                b=zread(z,e)
                kind=ext(e.filename)
                if kind=='xml' and '/resources/project/' in '/'+e.filename.replace('\\','/') and b'<Info' in b[:512]:
                    kind='project_config'
                if kind=='prj' and b'<MATLABProject' in b[:512]:kind='project_config'
                yield kind,b
    else:
        # Never extract paths from an archive. Read individual members from stdout.
        tar=shutil.which('bsdtar') or (shutil.which('tar.exe') if os.name=='nt' else None)
        if not tar:raise ValueError('bsdtar_unavailable')
        def read(*args,limit):
            with subprocess.Popen([tar,*args],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL) as p:
                import threading
                timer=threading.Timer(30,p.kill);timer.start()
                try:
                    data=p.stdout.read(limit+1)
                    if len(data)>limit:p.kill();raise ValueError('size')
                    if p.wait():raise ValueError('archive')
                    return data
                finally:timer.cancel()
        names=decode(read('-tf',str(path),limit=512*1024)).splitlines()
        if len(names)>256:raise ValueError('archive_size')
        # RAR5 directory entries may have no trailing slash (e.g. 0.01).
        # Extracting such an entry by name selects its entire subtree again.
        listing=decode(read('-tvf',str(path),limit=1024*1024)).splitlines()
        if len(listing)!=len(names) or len(set(names))!=len(names):raise ValueError('archive_listing')
        total=0
        for n,line in zip(names,listing):
            if not line or not n or not line.endswith(n):raise ValueError('archive_listing')
            if line[0]=='d':continue
            if line[0]!='-' or n.endswith('/'):raise ValueError('archive_member')
            if not n or re.search(r'[\[\]*?]',n):raise ValueError('ambiguous')
            buf=read('-xOf',str(path),'--',n,limit=LIMIT)
            total+=len(buf)
            if total>320*MB:raise ValueError('archive_size')
            yield ext(n),buf
def parse_object(args):
    folder,token=args
    sha,suffix=token.split('.')
    path=io_path(Path(folder)/'objects'/sha)
    out=Path(folder)/'parsed'/(token+'.json')
    try:
        units=list(parse(path.read_bytes(),suffix))
        why='' if units else 'empty'
        if any(u['v']=='unsupported_media' for u in units):why='unsupported_media'
    except Exception as exc:
        units=[];why='dependency' if isinstance(exc,ImportError) else 'unsupported_or_unreadable'
    write(out,dict(units=units,error=why,version=VERSION))
    return [token,why]
