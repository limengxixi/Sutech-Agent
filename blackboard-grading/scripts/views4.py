"""Local render cache for still-ungraded sources only. No OCR and no model calls."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from collections import defaultdict
import time
from evidence import data,view,preview_path
from materials import load
from common4 import event,require
from session4 import now
from packets import groups

def render(job):
    out,a,fid,pages,width,code=job
    created=0;issues=[]
    for page in pages:
        try:
            view(out,a,fid,{'p':page},width)
            created+=1
        except Exception:issues.append([code,fid+':'+page])
    return created,issues

def warm(out,k=None,jobs=6,width=1100,figures=False,review=False):
    start=time.perf_counter()
    require(1<=jobs<=12 and 400<=width<=2500,'检查并行数和图宽')
    state,plan,marks=now(out)
    pool=groups(state,marks,k=k,review=review)
    relevant=defaultdict(set);labels={}
    from session4 import reading
    for group in pool.values():
        for row,i in group:
            ref=row['ref'];labels[ref]=row['code']
            for u in reading(out,row)['groups'][i]['units']:
                if u['image'] and (figures or u['image'] in ('scan','media','image')):
                    relevant[ref].add(u['loc'])
    raw=load(out/'private/current.json')
    todo=[];hit=0;created=0;errors=[]
    for ref,locs in relevant.items():
        a={'files':raw[ref]['files'],'row':{'ref':ref}}
        for f in data(out,ref)['files']:
            fid=f['id'];missing=[]
            for u in f['units']:
                if fid+':'+u['p'] not in locs:continue
                if preview_path(out,a,fid,u,width).is_file():hit+=1
                else:missing.append(u['p'])
            for i in range(0,len(missing),3):
                todo.append((out,a,fid,missing[i:i+3],width,labels[ref]))
    if todo:
        if jobs==1 or len(todo)<3:results=list(map(render,todo))
        else:
            with ProcessPoolExecutor(max_workers=min(jobs,len(todo))) as workers:
                results=list(workers.map(render,todo))
        for n,failed in results:created+=n;errors+=failed
    result=event(out,'warm',start,created=created,cached=hit,failed=len(errors))
    return {**result,'issues':errors}
