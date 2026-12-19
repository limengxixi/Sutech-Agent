"""Optional resumable installer for Linux classroom desktops without an existing browser."""
import concurrent.futures,os,shutil,time,uuid,zipfile,re,subprocess
from pathlib import Path,PurePosixPath
from urllib import request
from runtime6 import APP,ENV,CACHE,TOOLS,OFFLINE,good,read,SetupError

BLOCK=5*1024*1024
def fetch(lock):
    kit=APP/'kit'/lock['file']
    if good(kit,lock):return kit
    CACHE.mkdir(exist_ok=True,parents=True)
    archive=CACHE/lock['file']
    if good(archive,lock):return archive
    if OFFLINE:raise SetupError('需要已安装的 Chrome，或在 kit 放入校验匹配的 Linux 浏览器包。')
    url=lock['url']
    if not url.startswith('https://storage.googleapis.com/chrome-for-testing-public/') or not url.endswith('/'+lock['file']):
        raise SetupError('浏览器地址不在发行清单内。')
    parts=CACHE/('chunks-'+lock['sha256'][:12])
    parts.mkdir(exist_ok=True)
    def chunk(start):
        hi=min(lock['size'],start+BLOCK)-1
        f=parts/str(start)
        if f.is_file() and f.stat().st_size==hi-start+1:return f
        req=request.Request(url,headers={'Range':f'bytes={start}-{hi}'})
        for attempt in range(4):
            try:
                with request.urlopen(req,timeout=90) as r:
                    if r.status!=206 or r.url!=url or r.headers.get('Content-Range')!=f"bytes {start}-{hi}/{lock['size']}":
                        raise SetupError('浏览器分段响应不符。')
                    b=r.read(BLOCK+1)
                    if len(b)!=hi-start+1:raise OSError('incomplete segment')
                tmp=f.with_suffix('.part')
                tmp.write_bytes(b);os.replace(tmp,f)
                return f
            except (OSError,EOFError) as err:
                if attempt==3:raise SetupError('浏览器下载被中断，运行原命令可从已完成分段继续。'+type(err).__name__) from err
                time.sleep(attempt+1)
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        blocks=list(pool.map(chunk,range(0,lock['size'],BLOCK)))
    tmp=archive.with_suffix('.assembling')
    try:
        with tmp.open('wb') as target:
            for block in blocks:
                with block.open('rb') as source:shutil.copyfileobj(source,target)
        if not good(tmp,lock):
            for block in blocks:block.unlink(missing_ok=True)
            raise SetupError('浏览器文件未通过 SHA-256 校验，已停止安装。')
        os.replace(tmp,archive)
        shutil.rmtree(parts,ignore_errors=True)
    finally:tmp.unlink(missing_ok=True)
    return archive

def ensure(key):
    lock=read(TOOLS/('chrome.'+key+'.json'))
    archive=fetch(lock)
    name='chrome-'+key
    root=ENV/'browsers'/('chromium-'+lock['version'])
    stage=root.with_name('tmp-'+uuid.uuid4().hex[:9])
    stage.mkdir(parents=True)
    try:
        with zipfile.ZipFile(archive) as z:
            for item in z.infolist():
                if item.is_dir():continue
                loc=PurePosixPath(item.filename)
                if loc.parts[0]!=name or '..' in loc.parts or loc.is_absolute() or (item.external_attr>>16)&0o170000==0o120000:
                    raise SetupError('浏览器文件路径异常。')
                dest=stage/loc
                dest.parent.mkdir(exist_ok=True,parents=True)
                with z.open(item) as src,dest.open('xb') as dst:shutil.copyfileobj(src,dst)
                if item.external_attr>>16 & 0o100 or dest.name in ('chrome','chrome_crashpad_handler','chrome_sandbox'):
                    dest.chmod(0o700)
        if not (stage/name/'chrome').is_file():raise SetupError('浏览器解压不完整。')
        if root.exists():root.rename(root.with_name('previous-'+uuid.uuid4().hex[:9]))
        stage.rename(root)
    finally:
        if stage.is_dir():shutil.rmtree(stage,ignore_errors=True)
    return root/name/'chrome'

def library_paths():
    base=ENV/'browser-libs'
    result=sorted({str(p.resolve().parent) for p in base.glob('*/usr/lib/x86_64-linux-gnu/lib*.so*') if p.is_file()})
    if result:
        existing=os.environ.get('LD_LIBRARY_PATH','').split(':')
        os.environ['LD_LIBRARY_PATH']=':'.join(dict.fromkeys(result+[s for s in existing if s]))

def missing_files(browser):
    cmd=shutil.which('ldd')
    if not cmd:return set()
    p=subprocess.run([cmd,str(browser)],capture_output=True,env={**os.environ,'LC_ALL':'C'},timeout=25)
    return set(re.findall(r'^\s*([\w.+-]+)\s+=>\s+not found',p.stdout.decode(errors='replace'),re.M))

def library(browser):
    """Only inspect the verified private binary, never an arbitrary file from the course."""
    if not browser.is_relative_to(ENV/'browsers') or browser.name!='chrome':return
    library_paths()
    missing=missing_files(browser)
    if not missing:return
    package_by_so={'libnspr4.so':'libnspr4','libplc4.so':'libnspr4','libplds4.so':'libnspr4',
                   'libnss3.so':'libnss3','libnssutil3.so':'libnss3','libsmime3.so':'libnss3','libssl3.so':'libnss3'}
    packages=sorted({package_by_so[x] for x in missing if x in package_by_so})
    apt,dpkg=shutil.which('apt-cache'),shutil.which('dpkg-deb')
    osinfo=Path('/etc/os-release')
    dist=osinfo.read_text(encoding='utf8') if osinfo.is_file() else ''
    sites=['https://archive.ubuntu.com/ubuntu/','https://security.ubuntu.com/ubuntu/'] if re.search('^ID=ubuntu$',dist,re.M) else (
            ['https://deb.debian.org/debian/','https://security.debian.org/debian-security/'] if re.search('^ID=debian$',dist,re.M) else [])
    if packages and sites and apt and dpkg:
        for pkg in packages:
            query=subprocess.run([apt,'--no-all-versions','show',pkg],env={**os.environ,'LC_ALL':'C'},
                                 capture_output=True,text=True,errors='replace',timeout=30)
            fields=dict(re.findall(r'^([A-Za-z0-9-]+): (.+)$',query.stdout.split('\n\n')[0],re.M))
            rel=fields.get('Filename','');digest=fields.get('SHA256','')
            if fields.get('Package')!=pkg or fields.get('Architecture')!='amd64' or not re.fullmatch(r'pool/main/[\w+./~-]+/'+pkg+r'_[\w+.~-]+_amd64\.deb',rel) or '..' in rel or not re.fullmatch('[a-f0-9]{64}',digest):
                continue
            item={'sha256':digest,'size':int(fields['Size'])}
            if not 0<item['size']<16*1024*1024:continue
            deb=CACHE/Path(rel).name
            local=APP/'kit'/deb.name
            if good(local,item):deb=local
            if not good(deb,item) and not OFFLINE:
                for site in sites:
                    tmp=deb.with_suffix('.part')
                    try:
                        with request.urlopen(site+rel,timeout=50) as res:
                            if not res.url.startswith(site):continue
                            tmp.write_bytes(res.read(item['size']+1))
                        if good(tmp,item):
                            os.replace(tmp,deb);break
                    except OSError:pass
                    finally:tmp.unlink(missing_ok=True)
            if not good(deb,item):continue
            target=ENV/'browser-libs'/(pkg+'-'+digest[:10])
            if not target.exists():
                target.parent.mkdir(exist_ok=True)
                subprocess.run([dpkg,'--extract',str(deb),str(target)],check=True,capture_output=True,timeout=50)
        library_paths()
        missing=missing_files(browser)
    if missing:raise SetupError('当前 Linux 桌面还缺少浏览器库 '+', '.join(sorted(missing))+'。可改用已配置 Chrome 的获准桌面。')
