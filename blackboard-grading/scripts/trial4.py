"""Entirely local synthetic course used by the CLI and browser acceptance checks."""
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess,sys,json,shutil,os
from materials import load,write
from replay_materials import archive,packrow
from session4 import ingest,now,report,build,reading
from packets import next_text,mark
from common4 import Meter,require
from bank import resolve,bank_export,bank_import
HERE=Path(__file__).resolve().parent

def emit(root):
    root.mkdir(parents=True,exist_ok=True)
    demo=load(HERE.parent/'assets/replay.example.json')
    a,b=demo['scope']['items']['A'][0],demo['scope']['items']['B'][0]
    demo['scope']['slot']='teacher-demo'
    code="""const bb=require('./original'),dl=require('./download'),d=JSON.parse(require('fs').readFileSync(0,'utf8'));
    d.scope.actor=bb.identity(d.scope.site,d.scope.slot,'模拟评分者')
    const s=bb.roster(d.scope,d.raw),job=dl.plan(s)
    for(const t of job.tasks){t.state='saved';t.group.path=t.group.k+'.zip'}
    console.log(JSON.stringify({receipt:dl.receipt(job),ref:s.rows.map(r=>r.ref)}))"""
    raw=subprocess.run(['node','-e',code],cwd=HERE,input=json.dumps(demo).encode(),capture_output=True,check=True)
    bundle=json.loads(raw.stdout)
    write(root/'receipt.json',bundle['receipt']);write(root/'refs.json',bundle['ref'])
    blank=(HERE.parent/'assets/blank.txt').read_text(encoding='utf8')
    shutil.copyfile(HERE.parent/'assets/blank.txt',root/'blank.txt')
    shutil.copyfile(HERE.parent/'assets/lesson.example.json',root/'lesson.json')
    t='s,r,y,u\n'+'\n'.join(f"{i},{int(i>=5)},{([0]*5+[0,.5,1.2,1.05]+[1]*151)[i]},0.5" for i in range(160))
    A=packrow(a,'示例甲','p1',9,{'answer.md':'第一题\n(7−3)/(3−1)=2，y=2x+1。\n第二题\n11，写了简短代入。'})
    def retime(m,old,new,stamp,date):
        result={}
        for n,v in m.items():
            if isinstance(v,str):v=v.replace(old,new).replace(stamp,date)
            result[n.replace(old,new)]=v
        return result
    A.update(retime(packrow(a,'示例丙','p3',0,{'answer.md':'第一题\n直线 x=0。\n第二题\n答案为 4。'}),
                    '2026-05-06-00-03-04','2026-05-09-00-09-36','6日 星期三 上午12时03分04秒','9日 星期六 上午12时09分36秒'))
    B=retime(packrow(b,'示例乙','p2',14,{'report.txt':blank+'\n5 秒时给出 0 至 1 的阶跃，峰值 1.2，对应超调为 20%，末段接近参考值。','log.csv':t}),
             '2026-05-06-14-03-04','2026-05-08-14-00-01','6日 星期三 下午02时03分04秒','8日 星期五 下午02时00分01秒')
    B.update(retime(packrow(b,'示例丁','p4',12,{'report.txt':blank+'\n5 秒时触发阶跃。未记录调节时间，末段观测接近 1。','log.csv':t}),
             '2026-05-06-12-03-04','2026-05-09-12-15-00','6日 星期三 下午12时03分04秒','9日 星期六 下午12时15分00秒'))
    write(root/'A.zip',archive(A));write(root/'B.zip',archive(B))
    write(root/'ui-demo.json',demo)
    return demo

def apply_examples(root,out):
    # Synthetic labels for transport tests only. Do not run on other courses.
    d=load(root/'ui-demo.json');refs=load(root/'refs.json')
    require(d['scope']['site']=='example.invalid' and load(out/'manifest.json')['scope']['site']=='example.invalid','demo_only')
    demo_marks=[
       {'1':[3,2],'2':[1,3]}, {'R':[76,18]}, {'1':[0,0],'2':[0,0]}, {'R':[71.5,15]}]
    notes=[{'1':'由两点算得斜率 2，所写直线通过给定两点。','2':'结果 11 正确，未写出完整的代入式。'},
           {'R':'记录的峰值 1.2 与原表相符，超调 20% 正确。缺少对调节过程的说明。'},
           {'1':'直线 x=0 未通过给定两点，也没有正确求出斜率。','2':'给出的值 4 不正确，未展示可核验的代入步骤。'},
           {'R':'阶跃时刻与末段记录相符，缺少峰值、误差带和调节时间的分析。'}]
    state=build(out,root/'lesson.json',remember=True)
    require(not state['material_issues'],'demo_ingest')
    from flow5 import Flow
    from driver5 import translate
    flow=Flow(out);batches=0
    while batches<8:
        pkt=flow.take()
        if not pkt:break
        answer={}
        for x in pkt['meta']['items']:
            n=refs.index(flow.rows[x['code']]['ref'])
            for q in x['ids']:
                loc=','.join(x['shown']) if q=='R' else x['shown'][0]
                answer[x['code']+'|'+q]='|'.join([' '.join(map(str,demo_marks[n][q])),loc,notes[n][q]])
        flow.accept(pkt,translate(pkt,answer))
        batches+=1
    info=report(out)
    require(info['complete']==4,'demo_grades')
    byref={r['ref']:r['score'] for r in load(out/'v4-scores.json')}
    require([byref[r] for r in refs]==d['scores'],'demo_scores')
    return dict(packets=batches,totals=info)

def demo():
    with TemporaryDirectory(dir=Path.cwd()) as tmp:
        root=Path(tmp);d=emit(root)
        ingest_result=ingest(root/'record',root/'receipt.json',1)
        out=Path(ingest_result['out'])
        info=apply_examples(root,out)
        state,plan,marks=now(out)
        lab=next(reading(out,r) for r in state['records'] if r['k']=='B')
        v=lab['metrics'][0]['results']
        require(abs(v['steps'][0]['overshoot_pct']-20)<1e-7,'overshoot')
        ref=load(root/'lesson.json')
        for it in ref['items'].values():
            for q in it['questions']:
                del q['criteria'],q['solution']
        write(root/'lookup.json',ref)
        stat=build(out,root/'lookup.json')
        assert stat['complete']==4 and stat['cached']==4 and len(stat['bank']['matched'])==3
        return {'synthetic':True,'web':False,'distinct_files':ingest_result['distinct'],
          'bank_hits':len(stat['bank']['matched']),'remaining':stat['questions_left'],
          'overshoot_pct':round(v['steps'][0]['overshoot_pct'],5),'template_hits':stat['template_hits'],**info}

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='create':
        dest=Path(sys.argv[2])
        require(not dest.exists() or not any(dest.iterdir()),'示例需要空目录')
        emit(dest)
    elif len(sys.argv)==4 and sys.argv[1]=='score-demo':
        print(json.dumps(apply_examples(Path(sys.argv[2]),Path(sys.argv[3]))))
    else:print(demo())
