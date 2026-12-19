"""Portable runtime in the project folder. Never runs pip or npm."""
from __future__ import annotations
import concurrent.futures as futures
import hashlib, json, os, platform, shutil, subprocess, sys, time, uuid, zipfile
from contextlib import contextmanager
from pathlib import Path, PurePosixPath

TOOLS = Path(__file__).resolve().parent
APP = TOOLS.parent
SCRIPTS = APP / 'blackboard-grading' / 'scripts'
WIN=os.name=='nt'
MAC=sys.platform=='darwin'
UNIX_TARGET=('mac' if MAC else 'linux')+'-'+('aarch64' if platform.machine().lower() in ('arm64','aarch64') else 'x86_64')
ENV = APP / ('.bb-env' if WIN else '.bb-env-'+UNIX_TARGET)
CACHE = ENV / 'cache'
RUN = ENV / 'packages'
PRIVATE = APP / '.bb-private'
LOCK = (TOOLS / ('runtime.lock.json' if WIN else 'runtime.'+UNIX_TARGET+'.json')).read_bytes()
PACKAGES = json.loads(LOCK)['packages']
ID = hashlib.sha256(LOCK+b'/install-6.1').hexdigest()
OFFLINE = os.environ.get('BB_OFFLINE') == '1'
HIDE = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
NODE = RUN / ('node.exe' if WIN else 'node')
class SetupError(Exception): pass

def read(path):
    with Path(path).open(encoding='utf-8-sig') as f:
        return json.load(f)

def write(path, x):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name+'.'+uuid.uuid4().hex[:10])
    temp.write_text(json.dumps(x, ensure_ascii=False, separators=(',',':'),allow_nan=False),encoding='utf-8')
    for i in range(8):
        try:
            os.replace(temp, path)
            break
        except PermissionError:
            if i == 7: raise
            time.sleep(.01*2**i)

def good(f,p):
    if not f.is_file() or f.stat().st_size!=p['size']:return False
    with f.open('rb') as fp:
        return hashlib.file_digest(fp,'sha256').hexdigest()==p['sha256']

def obtain(p):
    """Resolve a single pinned file. Allow only the project's optional kit and verified cache."""
    file=p['file']
    if not file.isascii() or Path(file).name != file:raise SetupError('依赖文件名无效')
    target=CACHE/file
    if good(target,p):return target,'cache'
    kit=APP/'kit'/file
    if good(kit,p):return kit,'kit'
    if OFFLINE:raise SetupError('缺少或损坏的离线组件 '+file)
    from urllib import request, parse
    host=('www.python.org' if WIN else 'github.com') if p['name']=='python' else 'files.pythonhosted.org'
    url=p['url']
    if not url.startswith('https://'+host+'/') or not parse.unquote(url).endswith('/'+file):
        raise SetupError('依赖清单来源不符')
    tmp=CACHE/(file+'.'+uuid.uuid4().hex[:8]+'.part')
    reason=None
    for attempt in range(3):
        try:
            req=request.Request(url,headers={'User-Agent':'BBGrader/0.7 (private runtime)'})
            with request.urlopen(req, timeout=90) as response, tmp.open('xb') as fp:
                u=parse.urlsplit(response.url)
                if u.scheme!='https' or (u.netloc!=host and not (host=='github.com' and u.netloc=='release-assets.githubusercontent.com')):raise SetupError('依赖下载地址发生跨站变化')
                total=0
                while True:
                    chunk=response.read(256*1024)
                    if not chunk:break
                    total+=len(chunk)
                    if total>p['size']:raise SetupError(file+' 文件大小异常')
                    fp.write(chunk)
            if not good(tmp,p):raise SetupError(file+' 的 SHA-256 校验失败')
            os.replace(tmp,target)
            return target,'download'
        except (OSError,SetupError,EOFError) as e:
            reason=type(e).__name__+' '+str(e)[:105]
            if attempt<2:time.sleep(1+attempt)
        finally:
            tmp.unlink(missing_ok=True)
    raise SetupError(f'未能取得 {file}。允许访问 {host} 后重试，或放入已校验的 kit。{reason}')

def expand(pair, dest):
    pack,source=pair
    node=pack['name']=='playwright'
    with zipfile.ZipFile(source) as archive:
        for item in archive.infolist():
            if item.is_dir():continue
            name=item.filename
            posix=PurePosixPath(name)
            if posix.is_absolute() or '..' in posix.parts or ':' in name or '\\' in name or ((item.external_attr>>16)&0o170000)==0o120000:
                raise SetupError('安装包路径异常')
            if not node:
                if len(posix.parts)>2 and posix.parts[0].endswith('.data') and posix.parts[1] in ('platlib','purelib'):
                    posix=PurePosixPath(*posix.parts[2:])
                target=dest/'site'/posix
            elif name.startswith('playwright/driver/package/'):
                target=dest/'node_modules/playwright-core'/posix.relative_to('playwright/driver/package')
            elif name.startswith('playwright/driver/') and len(posix.parts)==3:
                target=dest/posix.name
            elif '.dist-info/' in name:
                target=dest/'notices'/posix
            else:
                continue
            target.parent.mkdir(exist_ok=True,parents=True)
            with archive.open(item) as src,target.open('xb') as dst:
                shutil.copyfileobj(src,dst,1024*256)
            if not WIN and (target.name=='node' or (item.external_attr>>16)&0o100):
                target.chmod(0o700)

def smoke(folder):
    # Isolated child tests native libraries without keeping their DLLs locked during a repair.
    def run(cmd):
        p=subprocess.run([str(c) for c in cmd], cwd=folder, capture_output=True,
                         encoding='utf-8',errors='replace',timeout=55,creationflags=HIDE)
        if p.returncode:
            raise SetupError('私有运行环境未通过检查 '+(p.stderr or str(p.returncode)).strip()[-380:])
        return json.loads(p.stdout)
    py=run([sys.executable,'-B','-X','utf8','-c',"""
import sys,json,io
sys.path.insert(0,sys.argv[1])
import fitz,numpy,PIL,pillow_heif
from PIL import Image
pillow_heif.register_heif_opener()
im=Image.new('RGB',(16,16),(29,80,104))
b=io.BytesIO()
im.save(b,'PNG')
assert Image.open(io.BytesIO(b.getvalue())).size==(16,16)
assert 'HEIF' in Image.OPEN and numpy.sum(numpy.array([3,6]))==9
data=io.BytesIO()
im.save(data,format='HEIF',quality=75)
assert Image.open(io.BytesIO(data.getvalue())).getpixel((0,0))[1] in range(60,100)
doc=fitz.open()
doc.new_page().insert_text((30,50),'classroom')
assert 'classroom' in doc[0].get_text()
doc.close()
print(json.dumps(dict(python=sys.version.split()[0],numpy=numpy.__version__,pillow=PIL.__version__,pymupdf=fitz.VersionBind,heif=pillow_heif.__version__)))
""",folder/'site'])
    js=run([folder/NODE.name,'-e',"""const api=require('./node_modules/playwright-core')
if(!api.chromium)process.exit(1)
console.log(JSON.stringify({node:process.versions.node,playwright:require('./node_modules/playwright-core/package.json').version}))"""])
    return {**py,**js}

@contextmanager
def gate():
    ENV.mkdir(exist_ok=True)
    with (ENV/'install.lock').open('a+b') as f:
        if not WIN:
            import fcntl
            fcntl.flock(f.fileno(),fcntl.LOCK_EX)
            try:yield
            finally:fcntl.flock(f.fileno(),fcntl.LOCK_UN)
            return
        import msvcrt
        f.seek(0)
        start=time.monotonic()
        while True:
            try:
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1);break
            except OSError:
                if time.monotonic()-start>600:raise SetupError('另一项安装尚未完成')
                time.sleep(.4)
        try:yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

def installed():
    try:
        data=read(RUN/'ready.json')
        if data.get('id')!=ID:return None
        for key in (NODE.name,'node_modules/playwright-core/package.json','node_modules/playwright-core/index.js',
                    'site/fitz/__init__.py','site/PIL/Image.py','site/numpy/__init__.py','site/pillow_heif/__init__.py'):
            if not (RUN/key).is_file():return None
        return data['versions']
    except (ValueError,OSError,KeyError,TypeError):return None

def replace_runtime_folder(src,dst):
    # A just-exited native smoke check can briefly leave files open on Windows.
    # Retry only a blocked rename, not the downloads, extraction or grading task.
    for delay in (0.10,0.20,0.40,0.65,1.0,1.5,2.0,None):
        try:return src.rename(dst)
        except OSError as exc:
            if not WIN or getattr(exc,'winerror',None) not in (5,32,33) or dst.exists():raise
            if delay is None:
                raise SetupError('项目内运行组件仍被占用，请先结束本项目正在运行的任务再继续。已下载的文件会复用。') from exc
            time.sleep(delay)

def install(force=False,verify=False):
    current=installed()
    if current and not force:
        if not verify:return current,{}
        try:return smoke(RUN),{}
        except (SetupError,OSError,subprocess.SubprocessError,ValueError):force=True
    with gate():
        if not force and (current:=installed()):return current,{}
        CACHE.mkdir(parents=True,exist_ok=True)
        start=time.perf_counter()
        packs=PACKAGES[1:]
        if not OFFLINE:print('[2/2] 正在准备文档、图像和浏览器组件。已有的文件会直接复用。',file=sys.stderr,flush=True)
        with futures.ThreadPoolExecutor(5) as pool:
            pairs=list(pool.map(obtain,packs))
        stage=ENV/('new-'+uuid.uuid4().hex[:9])
        old=ENV/('prev-'+uuid.uuid4().hex[:9])
        stage.mkdir()
        try:
            with futures.ThreadPoolExecutor(4) as pool:
                list(pool.map(lambda src:expand(src,stage),zip(packs,(f for f,_ in pairs))))
            v=smoke(stage)
            write(stage/'ready.json',dict(id=ID,versions=v))
            if RUN.exists():replace_runtime_folder(RUN,old)
            try:replace_runtime_folder(stage,RUN)
            except BaseException:
                if old.exists() and not RUN.exists():replace_runtime_folder(old,RUN)
                raise
            if old.is_dir():shutil.rmtree(old,ignore_errors=True)
        finally:
            if stage.is_dir():shutil.rmtree(stage,ignore_errors=True)
        return v,{'from':[kind for _,kind in pairs],
                  'bytes':sum(p['size'] for p,(_,kind) in zip(packs,pairs) if kind=='download'),
                  'seconds':round(time.perf_counter()-start,2)}

def choose_browser():
    opts=[]
    if os.environ.get('BB_CHROME'):
        f=Path(os.environ['BB_CHROME'])
        if f.is_absolute() and f.is_file() and f.name.lower() in ('chrome.exe','msedge.exe','chromium.exe','google chrome','google-chrome','microsoft edge','chromium','chrome','google chrome for testing'):return f
    if WIN:
        for rel in ('Google/Chrome/Application/chrome.exe','Microsoft/Edge/Application/msedge.exe'):
            opts.extend(Path(os.environ[k])/rel for k in ('ProgramFiles','ProgramFiles(x86)','LOCALAPPDATA') if os.environ.get(k))
        pattern='chromium-*/chrome-win*/chrome.exe'
    elif MAC:
        for prefix in (Path('/Applications'),Path.home()/'Applications'):
            opts.extend(prefix/(b+'.app')/'Contents/MacOS'/b for b in ('Google Chrome','Microsoft Edge','Chromium'))
        pattern='chromium-*/chrome-mac*/*.app/Contents/MacOS/*'
    else:
        opts.extend(Path('/usr/bin')/f for f in ('google-chrome','google-chrome-stable','microsoft-edge','chromium','chromium-browser'))
        pattern='chromium-*/chrome-linux*/chrome'
    opts+=sorted((ENV/'browsers').glob(pattern),reverse=True)
    return next((f for f in opts if f.is_file() and os.access(f,os.X_OK)),None)

def configure(browser_required=False):
    os.environ['PYTHON']=sys.executable
    os.environ['NODE_PATH']=str(RUN/'node_modules')
    os.environ.pop('BB_VOCAB',None)
    os.environ['PLAYWRIGHT_BROWSERS_PATH']=str(ENV/'browsers')
    path=[str(RUN),str(Path(sys.executable).parent)]
    if WIN:path.append(str(Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0'))
    os.environ['PATH']=os.pathsep.join([*path,os.environ.get('PATH','')])
    sys.path[0:0]=[str(SCRIPTS),str(RUN/'site')]
    browser=choose_browser()
    if not browser and browser_required and not WIN and not MAC and UNIX_TARGET=='linux-x86_64' and (TOOLS/'chrome.linux64.json').is_file():
        with gate():
            browser=choose_browser()
            if not browser:
                from browser6 import ensure
                print('当前桌面没有可用浏览器，正在分段准备项目专用 Chrome。',file=sys.stderr,flush=True)
                browser=ensure('linux64')
    if not browser and browser_required and not OFFLINE:
        with gate():
            browser=choose_browser()
            if not browser:
                print('未找到 Chrome 或 Edge，正在安装项目专用 Chromium。',file=sys.stderr,flush=True)
                p=subprocess.run([str(NODE),str(RUN/'node_modules/playwright-core/cli.js'),'install','chromium','--no-shell'],
                    cwd=RUN,capture_output=True,timeout=2700,creationflags=HIDE)
                if not p.returncode:browser=choose_browser()
    if browser and browser_required and not WIN and not MAC and UNIX_TARGET=='linux-x86_64':
        from browser6 import library
        with gate():library(browser)
    if browser:os.environ['BB_CHROME']=str(browser)
    elif browser_required:raise SetupError('无法使用浏览器。可在学校允许的 Chrome 或 Edge 环境中重试。')
    return browser

def kit():
    CACHE.mkdir(parents=True,exist_ok=True)
    dst=APP/'kit'
    dst.mkdir(exist_ok=True)
    with futures.ThreadPoolExecutor(5) as pool:
        for pack,(p,_) in zip(PACKAGES,pool.map(obtain,PACKAGES)):
            target=dst/pack['file']
            if not good(target,pack):
                shutil.copyfile(p,target)
                if not good(target,pack):raise SetupError('离线缓存校验失败')
    return {'kit':'kit','files':len(PACKAGES),'bytes':sum(i['size'] for i in PACKAGES)}
