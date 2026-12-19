"""Render only requested information. Thumbnails and precise crops are separate cache keys."""
from __future__ import annotations
import io,math,re
from pathlib import Path
from common4 import require,sha
from materials import IMAGES,load,write,zread,io_path
from evidence import data,pillow

ESSENTIAL={'scan','image','media'}
def target_map(row):
    return {f['id']+':'+u['p']:(n,f['kind'],u['p'],u.get('v',''))
            for n,f in enumerate(row['files']) for u in f['units']}
def source_map(out,ref):
    return target_map(data(out,ref))
def box(coords):
    if coords in (None,'',[]):return [0,0,1000,1000]
    if isinstance(coords,str):
        require(re.fullmatch(r'\d{1,4}(?:,\d{1,4}){3}',coords),'局部图坐标须为 x1,y1,x2,y2')
        coords=[int(x) for x in coords.split(',')]
    require(isinstance(coords,(list,tuple)) and len(coords)==4 and all(type(x) is int for x in coords),'坐标有误')
    x,y,r,b=coords
    require(0<=x<r<=1000 and 0<=y<b<=1000,'局部图坐标越界')
    return list(coords)
def pixel_rect(size,coords):
    w,h=size;x,y,r,b=box(coords)
    return (w*x//1000,h*y//1000,(w*r+999)//1000,(h*b+999)//1000)
def image_source(out,row,index,loc):
    require(loc in index,'原图位置不存在')
    n,kind,p,flag=index[loc]
    digest,ext=row['files'][n].split('.')
    require(re.fullmatch(r'[0-9a-f]{64}',digest) and ext==kind,'附件类型不一致')
    require(kind=='pdf' and p.isdigit() or kind in IMAGES or (kind=='docx' and p.startswith('M')),'位置不可渲染')
    return io_path(out/'private/objects'/digest),kind,p
def decode_image(path,kind,p):
    import zipfile
    from PIL import ImageOps
    Image=pillow()
    if kind=='docx':
        with zipfile.ZipFile(path) as z:
            members=[n for n in z.namelist() if n.startswith('word/media/') and not n.endswith('/')]
            src=io.BytesIO(zread(z,members[int(p[1:])-1]))
    else:src=path
    with Image.open(src) as pic:
        require(pic.width*pic.height<=60000000,'图片过大')
        im=ImageOps.exif_transpose(pic)
        if im.mode in ('RGBA','LA','P') and (im.mode!='P' or 'transparency' in im.info):
            rgba=im.convert('RGBA')
            im=Image.new('RGB',rgba.size,'white');im.paste(rgba,(0,0),rgba.getchannel('A'))
        return im.convert('RGB')

def raster(path,kind,p,width,height,crop,identity=()):
    bounds=box(crop)
    if kind=='pdf':
        import fitz
        with fitz.open(str(path),filetype='pdf') as doc:
            pg=doc[int(p)-1]
            r=pg.rect;x,y,a,b=bounds
            clip=fitz.Rect(r.x0+x*r.width/1000,r.y0+y*r.height/1000,r.x0+a*r.width/1000,r.y0+b*r.height/1000)
            z=min(width/clip.width,height/clip.height,8)
            pix=pg.get_pixmap(matrix=fitz.Matrix(z,z),clip=clip,colorspace=fitz.csRGB,alpha=False)
            require(pix.width and pix.height,'空图像')
            from privacy5 import cover_pdf
            return cover_pdf(pg,pillow().frombytes('RGB',(pix.width,pix.height),pix.samples),clip,z,identity)
    im=decode_image(path,kind,p)
    if bounds!=[0,0,1000,1000]:im=im.crop(pixel_rect(im.size,bounds))
    im.thumbnail((width,height),pillow().Resampling.LANCZOS)
    return im
def recipe(out,row,index,loc,level='thumb',coords=None,width=500):
    src,kind,p=image_source(out,row,index,loc)
    require(level in ('thumb','page','crop'),'图像层级不正确')
    require(bool(coords)==(level=='crop'),'局部图必须指定坐标')
    bounds=box(coords)
    x,y=(max(260,min(740,width)),max(380,min(960,int(width*1.36)))) if level=='thumb' else (max(720,min(width,2600)),2600)
    from privacy5 import terms
    identity=terms(row)
    target=out/'private/vision5'/(sha(['v5e',src.name,kind,p,level,bounds,x,y,identity])[:30]+'.png')
    return target,(src,kind,p,x,y,bounds,identity)
def render_recipe(job):
    target,params=job
    if not target.exists():
        im=raster(*params)
        f=io.BytesIO();im.save(f,format='PNG',compress_level=1)
        write(target,f.getvalue())
    return target
def render(out,row,index,loc,level='thumb',coords=None,width=500):
    return render_recipe(recipe(out,row,index,loc,level,coords,width))
def preflight(job):
    try:render_recipe(job);return 1
    except (ValueError,KeyError,OSError,RuntimeError,IndexError,TypeError,ImportError):return 0
def stack(job):
    try:sheet(*job);return 1
    except (ValueError,KeyError,OSError,RuntimeError,IndexError,TypeError,ImportError):return 0
def contact_sets(flow):
    # Generate evidence text on the main thread during independent raster jobs.
    work={}
    for packet in flow.packets(render=False):
        dests={}
        for _,ref,loc,mode,arg in packet['_tasks']:
            if mode!='thumb':continue
            try:path,_=flow.visual.recipe(ref,loc,mode,arg)
            except (ValueError,KeyError,OSError,IndexError):continue
            dests[path]=None
        files=list(dests)
        for j in range(0,len(files),4):
            block=tuple(files[j:j+4])
            if len(block)>1:work[block]=None
    return [(flow.out,block) for block in work]
def warm(flow,jobs=6):
    """Only first-pass visuals still needed. Deduplicate before starting any worker."""
    import time
    from concurrent.futures import ProcessPoolExecutor
    from session4 import reading
    t=time.perf_counter();require(1<=jobs<=12,'并行数范围 1–12')
    queue={};ready=0;fails=0
    for (_,ids,depth),items in flow.next_groups():
        if depth:continue
        for r,i,prior in items:
            if not r['visual']:continue
            g=reading(flow.out,r)['groups'][i]
            for u in g['units']:
                if u['image'] not in ESSENTIAL and not (flow.cfg['figures'] and u['image'] in ('math','plot','figure')):continue
                try:
                    dest,params=flow.visual.recipe(r['ref'],u['loc'],flow.mode(r))
                    if dest in queue:continue
                    if dest.is_file():ready+=1
                    else:queue[dest]=params
                except (ValueError,OSError,KeyError):fails+=1
    count=len(queue);new=0
    if count and (jobs==1 or count<16):
        new=sum(map(preflight,queue.items()))
    elif count:
        try:
            with ProcessPoolExecutor(max_workers=min(jobs,1+count//8)) as pool:
                tasks=pool.map(preflight,queue.items(),chunksize=3)
                sheets=contact_sets(flow)
                new=sum(tasks)
                if sheets:sum(pool.map(stack,sheets,chunksize=2))
        except (OSError,RuntimeError):
            new=sum(map(preflight,queue.items()))
    return dict(created=new,cached=ready,failed=fails+count-new,seconds=round(time.perf_counter()-t,3))

def sheet(out,members):
    """Rows of two. Cell numbers and the separate text legend stay in sync."""
    Image=pillow()
    require(1<=len(members)<=4,'最多四张缩略图')
    if len(members)==1:return members[0]
    path=out/'private/vision5'/('sheet-'+sha(['03',[p.name for p in members]])[:28]+'.png')
    if not path.exists():
        from PIL import ImageDraw,ImageFont
        ims=[]
        for source in members:
            with Image.open(source) as im:ims.append(im.convert('RGB'))
        col=2
        w=max(i.width for i in ims)+8;h=max(i.height for i in ims)+25
        page=Image.new('RGB',(col*w,math.ceil(len(ims)/col)*h),'#eef1f4')
        pen=ImageDraw.Draw(page)
        try:font=ImageFont.truetype('DejaVuSans.ttf',16)
        except OSError:
            try:font=ImageFont.load_default(size=16)
            except TypeError:font=ImageFont.load_default()
        for i,im in enumerate(ims):
            x=i%col*w;y=i//col*h
            pen.rectangle((x,y,x+w-2,y+19),fill='#344459')
            pen.text((x+6,y+1),str(i+1),fill='white',font=font)
            page.paste(im,(x+(w-im.width)//2,y+21))
        f=io.BytesIO();page.save(f,format='PNG',compress_level=1);write(path,f.getvalue())
    return path

class Visuals:
    def __init__(self,out,raw,width=500,detail=1450):
        self.out=out;self.raw=raw;self.width=width;self.detail=detail;self.maps={}
    def recipe(self,ref,loc,level,region=''):
        if ref not in self.maps:self.maps[ref]=source_map(self.out,ref)
        width=self.width if level=='thumb' else self.detail
        if level=='page' and self.detail==1450:width=1100
        return recipe(self.out,self.raw[ref],self.maps[ref],loc,level,region,width)
    def image(self,ref,loc,level,region=''):
        return render_recipe(self.recipe(ref,loc,level,region))
    def compose(self,tasks):
        # Each task is (code,ref,loc,mode,coords), never an arbitrary filesystem path.
        from collections import OrderedDict
        files=OrderedDict();failed=[]
        for code,ref,loc,level,region in tasks:
            try:file=self.image(ref,loc,level,region)
            except (ValueError,KeyError,OSError,RuntimeError,IndexError,TypeError,ImportError):
                failed.append([code,loc]);continue
            files.setdefault((file,level),[]).append([code,loc])
        thumbs=[k for k in files if k[1]=='thumb']
        rest=[k for k in files if k[1]!='thumb']
        groups=[thumbs[j:j+4] for j in range(0,len(thumbs),4)] + [[k] for k in rest]
        result=[]
        for group in groups:
            path=sheet(self.out,[q[0] for q in group])
            with pillow().open(path) as pic:area=pic.width*pic.height
            result.append({'path':str(path.resolve()),'mode':group[0][1],'labels':[files[k] for k in group],'pixels':area})
        return result,failed
def legend(images):
    if not images:return ''
    def cell(group):return '/'.join(n+'@'+loc for n,loc in group)
    return '\n图按附件顺序，格号从左至右、从上至下。'+''.join('\n'+str(j+1)+' '+img['mode']+' '+' '.join(cell(g) for g in img['labels']) for j,img in enumerate(images))
