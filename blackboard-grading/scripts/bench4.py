"""Independent virtual gradebook. No course files; only group counts and synthetic values."""
from pathlib import Path as P
import sys
HERE=P(__file__).resolve().parent
from replay_materials import archive,packrow
from materials import load,write
from session4 import build,report
from flow5 import Flow,handoff
from common4 import Meter,require
import json
def emit(d):
    d.mkdir(exist_ok=False)
    cfg=load(HERE.parent/'assets/runner.example.json')
    cfg['items']={};raw=[];scores=[]
    plan=dict(schema='bb-plan/4',library='dry',items={})
    i=0
    for k,n in zip('ABCDEFGHIJ',[18,20,18,18,18,18,18,18,18,18]):
        title='作业'+k;cfg['items'][k]=[title,100]
        plan['items'][k]=dict(title=title,questions=[{'id':'x','max':100,'prompt':'求 1+1。','solution':'结果为 2。','criteria':[{'id':'a','max':100,'condition':'围绕题目给出清楚的解释。'}]}])
        files={}
        for j in range(n):
            i+=1
            tm=f'2026年5月6日 {j:02}:03:04'
            name='模拟学生'+str(i).zfill(3)
            raw.append(dict(item=title,txt=name+(' (尝试 2，共 2 个)' if i%23==1 else ''),stamp=tm+('逾期' if i%17==1 else '')))
            scores.append((i*37)%101)
            files.update(packrow(title,name,'D'+str(i),j,{'test.txt':'模拟答案 '+str(i)+'，给出数值 2。'}))
        write(d/(k+'.zip'),archive(files))
    write(d/'test.json',dict(scope={**{k:cfg[k] for k in ['term','course','course_id','items','slot']},'site':'example.invalid'},raw=raw,scores=scores))
    write(d/'plan.json',plan)
def run(d,out):
    require(load(out/'manifest.json')['scope']['site']=='example.invalid','demo_only')
    build(out,d/'plan.json')
    flow=Flow(out,limit=25)
    while True:
        pkt=flow.take()
        if not pkt:break
        marks=['|'.join([r['code'],'x',str((int(r['code'])*37)%101),r['shown'][0],'模拟控件验收']) for r in pkt['meta']['items']]
        flow.accept(pkt,dict(packet=pkt['packet'],marks=marks,need=[]))
    assert handoff(out)['ready']==182
    assert report(out)['complete']==182
if __name__=='__main__':
    root=P(sys.argv[1])
    if len(sys.argv)>2:run(root,P(sys.argv[2]))
    else:emit(root)
