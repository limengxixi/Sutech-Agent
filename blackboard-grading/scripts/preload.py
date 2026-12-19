"""Optional long-lived pipe. One writer; only immutable files and a per-project ledger change."""
import sys,json,time,os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from common4 import require,workspace,canonical,event
from intake import identity,archive,parse,public_cache,graded_tags
from materials import load,write

def run(root,jobs):
    s=json.loads(sys.stdin.readline())
    out=workspace(root,s).resolve()
    base=out/'private'
    dbpath=base/'ledger.json'
    progress=load(dbpath) if dbpath.exists() else {'scope':identity(s),'groups':{}}
    require(progress['scope']==identity(s),'course')
    cache=public_cache(base,True) if dbpath.exists() else {}
    previous=graded_tags(out,s)
    print(canonical({'out':str(out),'cache':cache}),flush=True)
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for line in sys.stdin:
            record=json.loads(line);k=record['k'];start=time.perf_counter()
            try:
                require(k in s['items'],'unknown item')
                a=archive(base,s,record,progress['groups'],out,previous)
                ids={f for record in a['records'].values() for f in record['files']}
                count,errors=parse(base,ids,jobs,pool=pool)
                progress['groups'][k]=a
                write(dbpath,progress)
                stat=event(out,'preload',start,item=k,parsed=count,hit=len(ids)-count,errors=len(errors))
                print(canonical(dict(saved=k,**stat)),flush=True)
            except Exception as ex:
                print(canonical({'deferred':k,'type':type(ex).__name__}),flush=True)
if __name__=='__main__':
    run(Path(sys.argv[1]),max(1,min(12,int(sys.argv[2]))))
