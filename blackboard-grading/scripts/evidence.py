"""Produce a small index, readable page blocks and on-demand document views."""
import json,re,sys,os,io,zipfile,subprocess,shutil,argparse,hashlib
import math
from collections import Counter
from pathlib import Path
from materials import VERSION,load,write,digest,CODE,IMAGES,pillow,zread,io_path

from series import summarize
EDITION='4a'
def mask(a):
    name,uid=a.get('name',''),a.get('uid','')
    terms=[uid,name]
    # Only the name token, never every word of a department or course.
    if name:
        first=re.split('[（(]',name)[0].split()
        if first:terms.append(first[-1])
        terms.extend(re.findall(r'[（(]([^()（）]{3,})[)）]',name))
    def redact(t):
        for x in terms:
            if len(x)>=2:t=t.replace(x,'＊＊')
        t=re.sub(r'(?<![0-9.])1[012]\d{6,7}(?![\d.])|[\w.+-]+@[\w.-]+\.[a-zA-Z]+','＊＊',t)
        return re.sub(r'(?m)^\s*(?:学生姓名|姓名|学号)\s*[：:]\s*[^\n，,；;]{1,22}', '身份栏已略',t)
    return redact
def tidy(text,code=False):
    if code:return '\n'.join(x.rstrip() for x in text.splitlines())
    s=re.sub(r'[\u200b\ufeff]','',text)
    s=re.sub(r'[ \t]+',' ',s)
    s=re.sub(r'(?<=[\u3400-\u9fff，。；：！？])\s+(?=[\u3400-\u9fff，。；：！？])','',s)
    # Join short lines from PDF math layout without joining numbers or changing signs.
    s=re.sub(r'(?m)^(.{1,9})\n(?=[^\n])',r'\1 ',s)
    return re.sub(r'\n{2,}','\n',s).strip()
def ranges(seq):
    out=[]
    for p in seq:
        if out and p.isdigit() and out[-1].split('-')[-1].isdigit() and out[-1][0].isdigit() and int(p)==int(out[-1].split('-')[-1])+1:
            out[-1]=out[-1].split('-')[0]+'-'+p
        else:out.append(p)
    return ','.join(out)
def preview(text,maxlen):
    if len(text)<=maxlen:return text
    mid=re.findall(r'(?:[^\n。；]{0,12}(?:结论|偏差|误差|结果|比较|收敛|仿真|分析|原因|验证|RMSE|RMS|MSE|%|\d+\.\d+)[^\n。；]{0,38})',text[maxlen//5:-maxlen//3])
    center=' … '.join(dict.fromkeys(mid)) or text[len(text)//2:]
    return text[:maxlen//5]+' … '+center[:maxlen*2//5]+' … '+text[-maxlen//3:]
def brief(card):
    parts=[card['ref']+' '+card['k']+(' 逾期' if card['late'] else '')+(' 待查 '+','.join(card['flags']) if card['flags'] else '')]
    if not card['text'] and not any(u['t'] for f in card['files'] for u in f['units']):parts.append('无可用正文，须看附件或原图')
    if card['text']:parts.append('提交 '+preview(card['text'],160))
    if card['comment']:parts.append('备注 '+preview(card['comment'],130))
    if card.get('configs'):parts.append('原包保留 MATLAB 工程配置 '+str(card['configs'])+' 项')
    for f in card['files']:
        units=f['units']
        vis=ranges([u['p'] for u in units if u['v']])
        parts.append(f['id']+' '+f['kind']+' '+str(len(units))+'段'+(' 需看图或核原式 '+vis if vis else ''))
        if units:
            amount=max(80,780//len(card['files']))
            sample=preview(f.get('summary') or '\n'.join('['+u['p']+'] '+u['t'] for u in units if u['t']),amount)
            if sample.strip():parts.append(sample)
    return '\n'.join(parts)
def build(base,out,rows,records,force=False):
    root=base/'cards';index=[];changed=[];chars=0;views=0;pages=0;hold=0;visual=[];sheet=[]
    for r in rows:
        ref=r['ref'];a=records[ref];path=root/(ref+'.json')
        stamp=digest(json.dumps([VERSION,EDITION,a],ensure_ascii=False,sort_keys=True).encode())
        card=None
        if path.exists() and not force:
            try:
                cached=load(path)
                if cached['stamp']==stamp and not cached['flags']:card=cached
            except Exception:pass
        if card is None:
            clean=mask(a)
            card={**r,'stamp':stamp,'text':clean(a['text']),'comment':clean(a['comment']),'flags':a['flags'][:],'files':[],'configs':a.get('configs',0)}
            if not a['files'] and not a['text'] and 'already_graded' not in a['flags']:card['flags'].append('no_answer')
            for i,f in enumerate(a['files'],1):
                meta=load(base/'parsed'/(f+'.json'))
                kind=f.split('.')[-1]
                if meta['error']:card['flags'].append(str(i)+'_'+meta['error'])
                units=[]
                for u in meta['units']:
                    text=clean(u['t'])
                    units.append(dict(p=u['p'],t=tidy(text,kind in CODE),v=u['v']))
                summary=summarize(meta['units']) if kind in ('txt','csv','tsv','dat','log') else None
                card['files'].append({'id':'F'+str(i),'kind':kind,'units':units,'summary':clean(summary) if summary else None})
            write(path,card);changed.append(ref)
        units=[u for f in card['files'] for u in f['units']]
        if not card['text'] and not any(u['t'] for u in units) and any(u['v'] for u in units):visual.append(ref)
        chars+=sum(len(u['t']) for u in units)
        pages+=sum(len(f['units']) for f in card['files'] if f['kind']=='pdf')
        views+=sum(bool(u['v']) for u in units)
        hold+=bool(card['flags']) and 'already_graded' not in card['flags']
        sheet.append({'ref':ref,'score':None,'stamp':stamp})
        index.append([r['k'],ref,[f['kind'] for f in card['files']],sum(len(u['t']) for u in units),sum(bool(u['v']) for u in units),card['flags']])
    write(out/'index.json',{'columns':['project','ref','files','chars','inspect','flags'],'rows':index})
    write(out/'changed.json',changed)
    write(out/'visual.json',visual)
    write(out/'unscored.json',sheet)
    return {'cards_changed':len(changed),'pdf_pages':pages,'inspect_units':views,'visual_only':len(visual),'text_chars':chars,'hold':hold}
def data(out,ref):
    return load(out/'private'/'cards'/(ref+'.json'))
def resume_sheet(out,prior):
    """Carry only completed rows for this attempt and this exact material revision."""
    rows=load(out/'unscored.json')
    source=load(prior)
    old={x['ref']:x for x in source}
    if len(source)!=len(old):raise ValueError('分数表有重复代号')
    manifest=load(out/'manifest.json')
    maximum={r['ref']:manifest['scope']['items'][r['k']][1] for r in manifest['rows']}
    hold={i[1] for i in load(out/'index.json')['rows'] if i[-1]}
    for i,r in enumerate(rows):
        ref=r['ref'];x=old.get(ref,{})
        value=x.get('score')
        if ref in hold or x.get('stamp')!=r['stamp'] or value is None:continue
        if type(value) in (int,float) and 0<=value<=maximum[ref] and math.isfinite(value):
            rows[i]=x
    return rows
def key(ref,file_id,page):return ref+'_'+file_id+'_'+page
def preview_path(out,a,file_id,u,width):
    h=a['files'][int(file_id[1:])-1].split('.')[0]
    label=key(a['row']['ref'],file_id,u['p'])
    return out/'private'/'views'/(label+'_'+h[:12]+'_'+str(width)+'.png')
def view(out,a,file_id,u,width):
    from PIL import ImageOps
    Image=pillow()
    num=int(file_id[1:])-1
    h,kind=a['files'][num].split('.')
    src=io_path(out/'private'/'objects'/h)
    p=u['p']
    target=preview_path(out,a,file_id,u,width)
    if target.exists():return target
    target.parent.mkdir(parents=True,exist_ok=True)
    if kind=='pdf':
        import fitz
        with fitz.open(stream=src.read_bytes(),filetype='pdf') as d:
            page=d[int(p)-1]
            zoom=min(width/max(1,page.rect.width),2500/max(1,page.rect.height),4)
            pix=page.get_pixmap(matrix=fitz.Matrix(zoom,zoom),colorspace=fitz.csRGB,alpha=False)
            write(target,pix.tobytes('png'))
    else:
        if kind=='docx' and p.startswith('M'):
            with zipfile.ZipFile(src) as z:
                members=[n for n in z.namelist() if n.startswith('word/media/') and not n.endswith('/')]
                buf=zread(z,members[int(p[1:])-1])
        elif kind in IMAGES:buf=src.read_bytes()
        else:raise ValueError('use_original')
        with Image.open(io.BytesIO(buf)) as pic:
            if pic.width*pic.height>60000000:raise ValueError('image_too_large')
            im=ImageOps.exif_transpose(pic).convert('RGB')
            im.thumbnail((width,2500))
            b=io.BytesIO();im.save(b,format='PNG');write(target,b.getvalue())
    return target
def ocr_path(out,a,idx,p):
    sha=a['files'][int(idx[1:])-1].split('.')[0]
    return io_path(out/'private'/'ocr'/(sha+'_'+p+'.txt'))
def ocr_batch(out,pairs,prepare=False):
    if not pairs:return 0
    dest=list(pairs.values())
    folder=out/'private'/'ocr';folder.mkdir(exist_ok=True,parents=True)
    exe=shutil.which('powershell.exe') if os.name=='nt' else None
    if exe:
        job=folder/'requests.json'
        write(job,[{'image':str(src.resolve()),'out':str(outp.resolve())} for src,outp in dest])
        if prepare:return 0
        run=subprocess.run([exe,'-NoProfile','-NonInteractive','-File',str(Path(__file__).with_name('ocr.ps1')),str(job.resolve())],timeout=max(120,8*len(dest)))
        if run.returncode:sys.exit('本地 OCR 未启动。保留原图及 private/ocr/requests.json，可在允许的环境中运行 ocr.ps1。')
    elif shutil.which('tesseract'):
        for src,outp in dest:
            proc=subprocess.run(['tesseract',str(src),'stdout','-l',os.getenv('BB_OCR_LANG','chi_sim+eng')],capture_output=True,timeout=60)
            if not proc.returncode:write(outp,proc.stdout.decode('utf8'))
    else:raise SystemExit('未找到本地 OCR，请读取清单中的图页。')
    return sum(x.exists() for _,x in dest)
def blocks(out,card,a,raw=False,unit=None,with_ocr=False,lines=None):
    yield card['ref']+' '+card['k']+(' | 需查 '+','.join(card['flags']) if card['flags'] else '')
    if card['text']:yield '提交文本\n'+card['text']
    if card['comment']:yield '备注\n'+card['comment']
    for f,name in zip(card['files'],a['files']):
        if unit and unit.split(':')[0]!=f['id']:continue
        if lines and f['units'] and f['units'][0]['p'].startswith('L'):
            first,last=map(int,lines.split('-'))
            text='\n'.join(u['t'] for u in load(out/'private'/'parsed'/(name+'.json'))['units']).split('\n')
            yield '\n'.join('['+f['id']+':L'+str(i+1)+'] '+mask(a)(text[i]) for i in range(max(0,first-1),min(last,len(text))))
            continue
        if f.get('summary') and not raw and (not unit or unit==f['id']):
            yield f['id']+' '+f['kind']+' | '+f['summary']
            continue
        full=load(out/'private'/'parsed'/(name+'.json'))['units'] if raw else None
        for i,u in enumerate(f['units']):
            code=f['id']+':'+u['p']
            if unit and unit not in (f['id'],code):continue
            t=mask(a)(full[i]['t']) if raw else u['t']
            yield '['+code+(' / '+u['v'] if u['v'] else '')+'] '+t
            cached=ocr_path(out,a,f['id'],u['p'])
            if with_ocr and cached.exists():yield 'OCR 辅助，需核原图 '+mask(a)(cached.read_text(encoding='utf-8-sig'))
def main():
    p=argparse.ArgumentParser()
    p.add_argument('mode',choices=['index','brief','study','exact','view','ocr'])
    p.add_argument('--out',required=True,type=Path)
    p.add_argument('--k');p.add_argument('--refs',nargs='+');p.add_argument('--unit')
    p.add_argument('--changed',action='store_true');p.add_argument('--width',type=int,default=1300)
    p.add_argument('--pending',type=Path,help='只读取未完成或已变化的材料，参数为相同评分规则下的本地成绩表')
    p.add_argument('--budget',type=int,default=10000);p.add_argument('--part',type=int,default=1)
    p.add_argument('--limit',type=int,default=12)
    p.add_argument('--with-ocr',action='store_true')
    p.add_argument('--visual-only',action='store_true')
    p.add_argument('--lines',help='原始文本或程序的行号区间，例如 120-145')
    p.add_argument('--prepare',action='store_true',help='Windows 上只生成批量 OCR 请求清单')
    args=p.parse_args(); out=args.out
    active=load(out/'private'/'current.json')
    rows=load(out/'manifest.json')['rows']
    changed=set(load(out/'changed.json')) if args.changed else None
    refs=[r['ref'] for r in rows if (not args.k or args.k==r['k']) and (not args.refs or r['ref'] in args.refs) and (changed is None or r['ref'] in changed)]
    if args.pending:
        if args.changed:p.error('--pending 已包括有变化的材料，不能与 --changed 同用')
        pending={r['ref'] for r in resume_sheet(out,args.pending) if r['score'] is None}
        refs=[r for r in refs if r in pending]
    if args.visual_only:
        visual=set(load(out/'visual.json'));refs=[r for r in refs if r in visual]
    if args.refs and set(args.refs)-set(active):sys.exit('包含本批范围外的代号')
    if args.mode=='index':
        print(json.dumps([r for r in load(out/'index.json')['rows'] if r[1] in refs],ensure_ascii=False,separators=(',',':')));return
    if args.mode in ('view','ocr'):
        paths=[];tasks={};failed=[];hit=0;seen=0;empty=0
        for ref in refs:
            a=active[ref]
            for f in data(out,ref)['files']:
                for u in f['units']:
                    code=f['id']+':'+u['p']
                    if args.unit and args.unit not in (f['id'],code):continue
                    if not args.unit and (u['v'] not in ('scan','image','media') if args.mode=='ocr' else u['v'] not in ('scan','image','media','plot','figure')):continue
                    if args.mode=='ocr':
                        op=ocr_path(out,a,f['id'],u['p'])
                        if op.exists():
                            hit+=1;empty+=not op.read_text(encoding='utf-8-sig').strip();continue
                    seen+=1
                    if args.mode=='view' and (seen-1)//max(1,args.limit)+1!=args.part:continue
                    if len(paths)>=args.limit:continue
                    try:target=view(out,a,f['id'],u,max(300,min(2400,args.width)))
                    except Exception:failed.append([ref,code]);continue
                    paths.append(str(target.resolve()))
                    if args.mode=='ocr':tasks[op]=(target,op)
        if args.mode=='ocr':
            new=ocr_batch(out,tasks,args.prepare)
            empty+=sum(f.exists() and not f.read_text(encoding='utf-8-sig').strip() for f in tasks)
            print({'new':new,'cached':hit,'requested':len(tasks),'empty':empty,'failures':failed})
        else:print(json.dumps({'paths':paths,'failed':failed,'available':seen},ensure_ascii=False))
        return
    budget=max(500,args.budget);parts=[];buf=''
    for ref in refs:
        card=data(out,ref)
        itr=[brief(card)] if args.mode=='brief' else blocks(out,card,active[ref],args.mode=='exact',args.unit,args.with_ocr,args.lines)
        for item in itr:
            while item:
                if len(buf)+len(item)+1>budget and buf.strip() and len(buf)>len(ref)+8:
                    parts.append(buf);buf=ref+' 续\n'
                cut=budget-len(buf)-1
                buf+=item[:cut]+'\n';item=item[cut:]
    if buf:parts.append(buf)
    print('part %s/%s | %s records'%(args.part,len(parts),len(refs)))
    if 0<args.part<=len(parts):print(parts[args.part-1],end='')
if __name__=='__main__':main()
