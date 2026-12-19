"""Blackboard Original local ingestion. The only external input is a browser download receipt."""
import argparse, json, re, os, sys, zipfile, unicodedata, time
from pathlib import Path
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from materials import VERSION, digest, decode, ext, write, load, zread, nested, parse_object, LIMIT, MB, io_path
from pack import checksum, number

def clean(s):
    return re.sub(r'\s','',unicodedata.normalize('NFC',s)).replace('（','(').replace('）',')')
def need(ok,msg):
    if not ok: raise ValueError(msg)
def mark(s,k,rs):
    return checksum([s['site'],s['course_id'],s['term'],k,*s['items'][k],
        [[r['ref'],r['time'],r['attempt'],r['late']] for r in rs]])
def ordered(rs):
    return sorted(rs,key=lambda x:(x['k'],x['time'],x['ref']))
def identity(s):
    actor=[s['slot'],s['actor']] if s.get('actor') else []
    return [s[f] for f in ['site','course_id','term','course']]+actor
def record(s,k,who,stamp,n,late):
    ref=checksum([*identity(s),k,s['items'][k][0],number(s['items'][k][1]),clean(who),stamp,n])
    return dict(ref=ref,k=k,time=stamp,attempt=n,late=late)
def header(z,m,title):
    body=decode(zread(z,m,8*MB))
    ls=body.split('\n',4)
    def field(idx,name):
        x=re.fullmatch(name+r'\s*[:：]\s*(.+)',ls[idx].strip())
        need(x,'metadata');return x[1].strip()
    actor=re.fullmatch(r'(.+)\s+\(([^()]+)\)',field(0,'名称'))
    need(actor and clean(field(1,'作业'))==clean(title),'identity_or_title')
    date=re.search(r'(\d{4})年(\d+)月(\d+)日.*?(上午|下午)(\d+)时(\d+)分(\d+)秒',field(2,'提交日期'))
    status=field(3,'当前成绩')
    # The ZIP reports the aggregate state. Another grader's provisional
    # mark may coexist with a matching row in *this* grader's queue.
    graded=status in ('需要核对','已核对','已评分') or bool(re.fullmatch(r'\d+(?:\.\d+)?(?:\s*/\s*\d+(?:\.\d+)?)?',status))
    need(date and (status=='需要评分' or graded),'date_or_state')
    clock=[int(date[i]) for i in (1,2,3)]+[int(date[5])%12+12*(date[4]=='下午'),int(date[6]),int(date[7])]
    stamp=''.join('%02d'%x for x in clock)
    need(stamp==re.search(r'_(20\d\d(?:-\d\d){5})\.txt$',m.filename)[1].replace('-',''),'time')
    return dict(time=stamp,name=actor[1].strip(),uid=actor[2],graded=graded,
                body=ls[4] if len(ls)>4 and not graded else '',prefix=m.filename[:-4]+'_')
def sections(m,names_in_zip):
    note,sep,names=m['body'].rpartition('\n文件:')
    need(sep and '\n评论:' in note,'sections')
    submission,comment=note.rsplit('\n评论:',1)
    submission=submission.strip().removeprefix('提交字段:').strip();comment=comment.strip()
    if submission=='此作业没有学生提交文本数据。':submission=''
    if comment=='此作业没有学生注释。':comment=''
    files=[x.strip().split(': ',1)[1] for x in names.splitlines() if x.strip().startswith('文件名: ')]
    need(len(files)==len(set(files)),'duplicate_attachment')
    actual={x for x in names_in_zip if x.startswith(m['prefix'])}
    return submission,comment,[f for f in files if f in actual],set(files)!=actual
def safe_read(path):
    need(path.is_file() and path.stat().st_size<=LIMIT,'size')
    return path.read_bytes()
def save_blob(base,buf):
    h=digest(buf);path=io_path(base/'objects'/h)
    if not path.exists():write(path,buf)
    return h,path
def add(base,a,suffix,buf,depth=0):
    h,path=save_blob(base,buf)
    if suffix in {'zip','rar','7z'} and depth<1:
        try:
            entries=list(nested(buf,suffix,path))
            need(entries,'empty_nested')
            for kind,b in entries:
                if kind=='project_config':
                    a['configs']=a.get('configs',0)+1
                    a['source_bundle']=h
                else:add(base,a,kind,b,depth+1)
            return
        except Exception:a['flags'].append('archive')
    a['files'].append(h+'.'+suffix)
def fresh_group(base,s,g,z):
    k=g['k']; title=s['items'][k][0]
    names=z.namelist()
    need(len(names)==len(set(names)) and len(names)<=20000,'duplicate_zip_entry')
    entries=[e for e in z.infolist() if re.search(r'_20\d\d(?:-\d\d){5}\.txt$',e.filename)]
    meta=[header(z,e,title) for e in entries]
    need(len(meta)==g['n']-len(g.get('reuse',[])),'count')
    meta.sort(key=lambda x:x['time'])
    retries=dict(g.get('retry',[])); late=set(g.get('late',[]))
    # Where two timestamps coincide use the browser's per-row reference, never the ZIP order.
    by_time=Counter(m['time'] for m in meta)
    aliases=g.get('ties',{})
    pairs=[]
    for i,m in enumerate(meta):
        ix=i
        if by_time[m['time']]>1:
            candidates=[int(j) for j,v in aliases.items() if v==record(s,k,m['name'],m['time'],retries.get(int(j),1),False)['ref']]
            need(len(candidates)==1,'same_second');ix=candidates[0]
        r=record(s,k,m['name'],m['time'],retries.get(ix,1),ix in late)
        pairs.append((r,m))
    return pairs
def main_course(out,s):
    from common4 import workspace
    root=Path(out).resolve().parent.parent
    return workspace(root.parent,s) if root.name=='private-supplements' else None

def seen_store(out,s):
    from common4 import sha,workspace
    if not s.get('actor') or not s.get('slot'):return None
    out=Path(out).resolve()
    if len(out.parents)<2 or workspace(out.parent.parent,s)!=out:return None
    out=main_course(out,s) or out
    course=sha(['seen-1',s['site'],s['course_id'],s['term'],s['course']])[:32]
    return out.parent.parent/'private-graded'/course

def graded_tags(out,s):
    registry=seen_store(out,s)
    if not registry or not registry.is_dir():return set()
    return {p.name for p in registry.iterdir() if p.is_file() and re.fullmatch('[0-9a-f]{64}',p.name)}

def attempt_tag(s,a,exact=None):
    # Account-neutral exact match. Never key by bare name, score, or attachment alone.
    from common4 import sha
    r=a['row']
    t=exact or r['time']
    if not a.get('uid') or not re.fullmatch(r'\d{14}',t) or not t.startswith(r['time']):return None
    return sha([s['site'],s['course_id'],s['term'],s['course'],clean(s['items'][r['k']][0]),
                a['uid'],t,r['attempt']])

def was_submitted(s,a,known):
    if not known or not a.get('uid'):return False
    t=a['row']['time']
    if re.fullmatch(r'\d{12}',t):
        # A minute-only display can suppress a duplicate with the same UID and
        # attempt ordinal. It never creates a receipt or selects a grade target.
        return any(attempt_tag(s,a,t+format(i,'02d')) in known for i in range(60))
    return attempt_tag(s,a) in known

def save_receipts(out,saved):
    from flow5 import handoff
    ticket=handoff(out,True);doc=load(out/'manifest.json');s=doc['scope']
    marks=saved.get('marks');root=seen_store(out,s)
    need(root and saved.get('check')==ticket['check'] and isinstance(marks,str)
         and len(marks)==len(doc['rows']) and all(mark in ('-' if value is None else '.?+!v')
            for mark,value in zip(marks,ticket['scores'])),'提交回执与当前批次不符')
    raw=load(out/'private/current.json')
    precise=saved.get('precise',{})
    need(isinstance(precise,dict),'回执时间无效')
    confirmed=[]
    for r,mark in zip(doc['rows'],marks):
        exact=precise.get(r['ref'])
        if exact is not None:
            need(mark=='v' and len(r['time'])==12 and isinstance(exact,str) and exact.startswith(r['time'])
                 and re.fullmatch(r'\d{12}[0-5]\d',exact),'回执时间与尝试不符')
        if mark in '+v':confirmed.append(attempt_tag(s,raw[r['ref']],exact))
    tags={tag for tag in confirmed if tag}
    if tags:root.mkdir(parents=True,exist_ok=True)
    added=0
    for tag in sorted(tags):
        try:(root/tag).touch(exist_ok=False);added+=1
        except FileExistsError:pass
    return dict(confirmed=len(confirmed),remembered=len(tags),added=added,web_write=False)

def archive(base,s,g,prior,root,seen=frozenset()):
    k=g['k']
    reuse=g.get('reuse',[])
    if reuse:
        need(prior.get(k,{}).get('item')==s['items'][k] and prior[k].get('version')==VERSION,'stale_cache')
    if reuse=='all':
        need(k in prior and prior[k]['mark']==g['mark'],'stale_cache')
        if not seen and not g.get('path') and g['n']==len(prior[k]['records']):
            need(all(io_path(base/'objects'/f.split('.')[0]).is_file() for a in prior[k]['records'].values() for f in a['files']),'cache_missing')
            return prior[k]
        reuse=list(prior[k]['records'])
    old={r:prior[k]['records'][r] for r in reuse} if reuse else {}
    src=None
    if g.get('path'):
        src=root/g['path']
        with src.open('rb') as f:
            import hashlib
            hh=hashlib.sha256()
            for chunk in iter(lambda:f.read(4*MB),b''):hh.update(chunk)
            fingerprint=hh.hexdigest()
        if (prior.get(k,{}).get('archive')==fingerprint and prior[k]['mark']==g['mark']
                and prior[k].get('version')==VERSION and not any('archive' in x['flags'] for x in prior[k]['records'].values())):
            old=prior[k]['records'];src=None
    else:fingerprint=prior.get(k,{}).get('archive')
    active=dict(old)
    if src:
        with zipfile.ZipFile(src) as z:
            pairs=fresh_group(base,s,g,z)
            check=ordered([a['row'] for a in old.values()]+[r for r,_ in pairs])
            need(mark(s,k,check)==g['mark'],'browser_zip_mismatch')
            names=z.namelist()
            for r,m in pairs:
                need(r['ref'] not in active,'ref_collision')
                a=dict(row=r,name=m['name'],uid=m['uid'],text='',comment='',files=[],flags=[])
                if m['graded'] or was_submitted(s,a,seen):
                    a['flags']=['already_graded']
                    active[r['ref']]=a
                    continue
                a['text'],a['comment'],files,incomplete=sections(m,names)
                if incomplete:a['flags'].append('attachment_list')
                for name in files:
                    try:add(base,a,ext(name),zread(z,name))
                    except Exception:a['flags'].append('attachment_read')
                active[r['ref']]=a
    rs=ordered(a['row'] for a in active.values())
    for ref,a in list(active.items()):
        if 'already_graded' not in a['flags'] and (a.get('aggregate_pending') or (ref in old and was_submitted(s,a,seen))):
            active[ref]=dict(row=a['row'],uid=a['uid'],name=a['name'],text='',comment='',files=[],flags=['already_graded'])
    need(len(active)==g['n'] and mark(s,k,rs)==g['mark'],'scope_or_count')
    need(all(io_path(base/'objects'/f.split('.')[0]).is_file() for a in active.values() for f in a['files']),'cache_missing')
    return dict(mark=g['mark'],archive=fingerprint,records=active,version=VERSION,item=s['items'][k])
def pending_files(base,ids,retry):
    todo=[]
    for f in sorted(ids):
        path=io_path(base/'parsed'/(f+'.json'))
        if path.exists() and not retry:
            try:
                info=load(path)
                if info.get('version')==VERSION and not info['error']:continue
            except Exception:pass
        todo.append((str(base),f))
    return todo
def parse(base,ids,jobs,retry=False,pool=None):
    todo=pending_files(base,ids,retry);errors={}
    if todo:
        if pool is not None:results=list(pool.map(parse_object,todo,chunksize=2))
        elif jobs>1 and len(todo)>max(6,jobs):
            with ProcessPoolExecutor(max_workers=min(jobs,len(todo))) as worker:
                results=list(worker.map(parse_object,todo,chunksize=2))
        else:results=list(map(parse_object,todo))
        errors={t:e for t,e in results if e}
    return len(todo),errors
def public_cache(base,refs=False):
    db=load(base/'ledger.json')
    result={}
    for k,g in db['groups'].items():
        if g.get('version')!=VERSION:continue
        usable=[ref for ref,a in g['records'].items() if 'already_graded' in a['flags'] or
                not a['flags'] and (a['files'] or a['text']) and all(io_path(base/'objects'/f.split('.')[0]).exists() for f in a['files'])]
        result[k]={'mark':g['mark']} if len(usable)==len(g['records']) else {}
        if refs:
            result[k]['refs']=usable
            result[k]['late']=[r for r in usable if g['records'][r]['row']['late']]
    return result
def intake(receipt,out,jobs=3,retry=False,resume=None):
    start=time.perf_counter()
    if resume and resume.resolve() in {(out/n).resolve() for n in ['continued.json','unscored.json']}:
        raise ValueError('请使用另存的已批分数表，例如 scores.json')
    base=out/'private';dbpath=base/'ledger.json'
    doc=load(receipt);s=doc['scope'];scope=identity(s)
    previous=graded_tags(out,s)
    db=load(dbpath) if dbpath.exists() else {'scope':scope,'groups':{}}
    need(db['scope']==scope,'different_course')
    old=db['groups'];active={};issues={}
    seen=set();early={};parsed=set();count=0;errors={}
    # Start parsing each validated archive while the next one is being unpacked.
    # Content hashes are scheduled once even when teachers export overlapping groups.
    from contextlib import ExitStack
    overlap=jobs>1 and len(doc['groups'])>1 and sum(g['n'] for g in doc['groups'])>=24
    with ExitStack() as stack:
        worker=None
        for g in doc['groups']:
            k=g['k']
            need(k in s['items'] and k not in seen,'duplicate_or_unknown_project')
            seen.add(k)
            try:active[k]=archive(base,s,g,old,receipt.parent,previous)
            except Exception as e:
                issues[k]=str(e) if isinstance(e,ValueError) and re.fullmatch('[a-z_]{1,40}',str(e)) else type(e).__name__
                continue
            if overlap:
                fresh={name for row in active[k]['records'].values() for name in row['files']}-parsed
                parsed.update(fresh)
                todo=pending_files(base,fresh,retry)
                if todo and worker is None:worker=stack.enter_context(ProcessPoolExecutor(max_workers=min(12,jobs)))
                for task in todo:early[task[1]]=worker.submit(parse_object,task)
        for future in early.values():
            name,error=future.result();count+=1
            if error:errors[name]=error
    records={ref:a for g in active.values() for ref,a in g['records'].items()}
    # Single-attempt addenda: only for already bound grade-page attachments.
    primary=main_course(out,s) if doc.get('direct') else None
    if primary:
        need(not doc['groups'] and load(primary/'manifest.json')['scope']==s,'supplement_scope')
        originals=load(primary/'private/current.json')
    for single in doc.get('direct',[]):
        r={x:single[x] for x in ['ref','k','time','attempt','late']}
        need(r['k'] in s['items'] and re.fullmatch(r'[0-9a-f]{8}',r['ref']) and r['ref'] not in records,'direct')
        a=dict(row=r,name='',uid='',files=[],flags=[],text=single.get('text',''),comment=single.get('comment',''))
        if primary:
            ref=single.get('source_ref')
            parent=originals.get(ref)
            need(parent and parent['uid'] and parent['row']['k']==r['k'] and re.fullmatch(r'\d{12}(?:[0-5]\d)?',r['time'])
                 and type(r['attempt']) is int and r['attempt']>0
                 and record(s,r['k'],parent['name'],r['time'],r['attempt'],r['late'])==r,'supplement_binding')
            a.update(uid=parent['uid'],name=parent['name'])
            if ('already_graded' in parent['flags'] and parent['row']['attempt']==r['attempt']
                    and parent['row']['time'].startswith(r['time'])) or was_submitted(s,a,previous):
                a.update(text='',comment='',flags=['already_graded'])
                records[r['ref']]=a
                continue
        else:need('source_ref' not in single,'use_supplement_mode')
        for name in single['files']:
            try:add(base,a,ext(name),safe_read(receipt.parent/name))
            except Exception:a['flags'].append('attachment_read')
        records[r['ref']]=a
    need(len(records)==sum(len(g['records']) for g in active.values())+len(doc.get('direct',[])),'ref_collision')
    db['groups'].update(active)
    write(dbpath,db)
    files=Counter(f for a in records.values() for f in a['files'])
    more,failed=parse(base,set(files)-parsed,jobs,retry)
    count+=more;errors.update(failed)
    rows=ordered(a['row'] for a in records.values())
    write(base/'current.json',records)
    write(out/'manifest.json',dict(scope=s,rows=rows))
    unavailable={q['k']:{'n':q['n'],'reason':issues[q['k']]} for q in doc['groups'] if q['k'] in issues}
    for q in doc.get('excluded',[]):
        need(q['k'] not in active and type(q['n']) is int and q['n']>=0,'excluded_overlap')
        unavailable[q['k']]={'n':q['n'],'reason':q.get('reason','manual')}
    missing=sum(x['n'] for x in unavailable.values())
    totals={'unavailable':unavailable,'not_imported':missing,'expected':len(rows)+missing}
    from evidence import build,resume_sheet
    stats=build(base,out,rows,records,retry)
    if resume:
        sheet=resume_sheet(out,resume)
        write(out/'continued.json',sheet)
        stats['scores_kept']=sum(r['score'] is not None for r in sheet)
        stats['pending']=len(sheet)-stats['scores_kept']
    summary={'attempts':len(rows),'projects':len(set(r['k'] for r in rows)),'attachments':sum(files.values()),'distinct':len(files),
             'skipped_graded':sum('already_graded' in a['flags'] for a in records.values()),
             'project_configs':sum(a.get('configs',0) for a in records.values()),
             'parsed':count,'cache_hits':len(files)-count,'unreadable':len(errors),'issues':issues,**totals,**stats,
             'seconds':round(time.perf_counter()-start,3)}
    write(out/'summary.json',summary)
    write(base/'receipt-stats.json',totals)
    return summary
if __name__=='__main__':
    p=argparse.ArgumentParser(description='本地读取任务、增量重用材料、生成分组证据和待评清单')
    p.add_argument('receipt',nargs='?',type=Path)
    p.add_argument('--out',required=True,type=Path);p.add_argument('--jobs',type=int,default=3)
    p.add_argument('--cache',action='store_true');p.add_argument('--refs',action='store_true');p.add_argument('--rebuild',action='store_true')
    p.add_argument('--resume',type=Path,help='从相同评分规则的已批表继续，在 continued.json 中合并有效结果')
    a=p.parse_args()
    if a.cache:result=public_cache(a.out/'private',a.refs)
    elif a.receipt:result=intake(a.receipt,a.out,max(1,min(a.jobs,8)),a.rebuild,a.resume)
    else:p.error('需要 receipt.json 或 --cache')
    print(json.dumps(result,ensure_ascii=False,separators=(',',':')))
    if not a.cache and (result['issues'] or result.get('hold')):sys.exit(2)
