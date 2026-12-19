"""Measure exactly the textual inputs built on this machine, never model billing."""
from collections import Counter,defaultdict
from pathlib import Path
import time,json
from common4 import Meter,require
from session4 import now,reading
from packets import group_text,packet_stream,pages
from materials import write,load
from evidence import blocks,data

def stats(out,all_runs=False):
    path=out/'private'/'perf.jsonl';stages=defaultdict(Counter)
    logs=[]
    if path.exists():
        for line in path.read_text(encoding='utf8').splitlines():
            if not line.strip():continue
            d=json.loads(line)
            if not all_runs and d['stage']=='ingest':logs.clear()
            logs.append(d)
    for d in logs:
        c=stages[d['stage']];c['runs']+=1
        c['seconds']+=d['seconds']
        if 'size' in d:c[d['unit']]+=d['size']
        for field in ('parsed','hit','cached','extracted','answers','parts','files','failed','created'):
            if field in d:c[field]+=d[field]
    for stage in stages.values():stage['seconds']=round(stage['seconds'],3)
    root=out/'private'/'browser-stats.json'
    browser=load(root) if root.exists() else None
    if browser and logs and 'at' in logs[0] and browser.get('at',0)<logs[0]['at']:browser=None
    if browser:
        browser={k:v for k,v in browser.items() if k!='at'}
    return {'period':'all' if all_runs else 'since_ingest','local':dict(stages),'browser_last':browser,
            'includes_model_usage':False}

def compute(out,budget=11000,limit=14,meter=None,mode='scan',image_limit=8):
    t=time.perf_counter()
    meter=meter or Meter()
    size=meter.size
    state,plan,marks=now(out)
    by=defaultdict(Counter)
    raw=load(out/'private/current.json')
    for row in state['records']:
        item=row['k'];ref=row['ref'];c=by[item]
        c['attempts']+=1;c['questions']+=len(row['keys'])
        c['held_material']+=bool(row['flags'])
        prepared=reading(out,row)
        c['visual_only']+=row['visual_only']
        c['linked_images']+=row['visual']
        c['split']+=len(prepared['groups'])>1
        c['joint']+=len(row['keys'])>1 and len(prepared['groups'])==1
        c['folded']+=prepared['folds']
        c['excerpted']+=bool(prepared['trim'])
        card=data(out,ref);source=raw[ref]
        c['v03_layout']+=size('\n'.join(blocks(out,card,source)))
        c['full']+=sum(size(group_text(row['code'],g,True)) for g in prepared['groups'])
        c['selected']+=sum(size(group_text(row['code'],g)) for g in prepared['groups'])
    def projected(active):
        require(1<=image_limit<=100,'图页批次参数不合法')
        for tag,x,body in packet_stream(out,state,plan,active,meter,budget,limit,once=True,
                 image_limit=image_limit if mode!='none' else None,figures=mode=='figures'):
            pp=list(pages(body,meter,budget));c=by[x['k']]
            c['pending_packets']+=1;c['pending_reads']+=len(pp)
            c['pending_questions']+=len(x['ids'])*len(x['items'])
            c['pending_text']+=sum(size('@'+tag+' '+str(i+1)+'/'+str(len(pp))+'\n'+s) for i,s in enumerate(pp))
    projected(marks)
    for c in by.values():
        for f in ['pending_packets','pending_reads','pending_questions','pending_text']:c.setdefault(f,0)
    def combine(items):
        data=Counter()
        for key in items:data.update(by[key])
        return dict(data)
    totals=combine(by)
    groups={cat:combine(k for k in by if plan['items'][k]['kind']==cat) for cat in ('exercise','report')}
    short={'run':state['run'][:12],'unit':meter.unit,'limit':limit,'budget':budget,'image_mode':mode,'image_limit':image_limit,
       'totals':totals,'by_kind':groups,'account_usage':False,'seconds':round(time.perf_counter()-t,3)}
    write(out/'private'/'profile.json',{**short,'by_item':dict(by)})
    return short
