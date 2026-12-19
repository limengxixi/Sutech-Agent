"""Compile a frozen reading list, track results per question and reuse work across batches."""
from collections import Counter
from contextlib import closing
from pathlib import Path
import sqlite3,json,time
from common4 import require,sha,account,scope_id,workspace,event,normal,canonical,scale,ndig,word,read_exact
from materials import load,write
from intake import intake
from evidence import data
from extract4 import EDITION,fragments,prepare
from bank import resolve
from pack import pack

def retire(out):
    # Archive only generated reports. Keep the answer history for valid re-use.
    target=out/'private'/'history'/str(time.time_ns())
    for name in ('v4-review.html','v4-scores.json','v4-summary.json','v5-review.html','v5-scores.json','v5-summary.json'):
        p=out/name
        if p.is_file():
            target.mkdir(parents=True,exist_ok=True)
            p.replace(target/name)

def ingest(root,receipt,jobs=4,rebuild=False):
    doc=read_exact(receipt)
    s=doc['scope'];out=workspace(root,s)
    t=time.perf_counter()
    r=intake(receipt,out,jobs,rebuild)
    prior=out/'private/prepared.json'
    if prior.exists() and load(prior)['source']!=source_key(out):retire(out)
    r.update(out=str(out),scope=scope_id(s))
    event(out,'ingest',t,parsed=r['parsed'],hit=r['cache_hits'],attempts=r['attempts'])
    return r

def database(out):
    db=sqlite3.connect(out/'private'/'decisions.sqlite',timeout=10)
    db.execute('CREATE TABLE IF NOT EXISTS marks (key TEXT PRIMARY KEY, record TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS revisions (changed TEXT, key TEXT, prior TEXT)')
    return db

def current_marks(out,records):
    targets={v for r in records for v in r['keys'].values()}
    with closing(database(out)) as db:
        marks={}
        keys=sorted(targets)
        for i in range(0,len(keys),400):
            chunk=keys[i:i+400]
            for key,rec in db.execute('SELECT key,record FROM marks WHERE key IN ('+','.join('?'*len(chunk))+')',chunk):
                marks[key]=json.loads(rec)
        return marks

def write_marks(out,changes,revise):
    with closing(database(out)) as db,db:
        db.execute('BEGIN IMMEDIATE')
        for key,rec in changes.items():
            row=db.execute('SELECT record FROM marks WHERE key=?',(key,)).fetchone()
            if row and json.loads(row[0])==rec:continue
            if row:
                require(revise or json.loads(row[0])['points'] is None,'该题已有有效结果，修订时加入 --revise')
                db.execute("INSERT INTO revisions VALUES(datetime('now'),?,?)",(key,row[0]))
            db.execute('INSERT OR REPLACE INTO marks VALUES(?,?)',(key,canonical(rec)))
    retire(out)

def reading(out,item):
    return load(out/'private'/'extracts'/(item['bundle']+'.json'))

def source_key(out):
    # Exactly these inputs determine whether a packet/answer still belongs to a batch.
    from common4 import onefile
    stat=out/'private/receipt-stats.json'
    return sha([onefile(out/'manifest.json'),onefile(out/'unscored.json'),onefile(out/'index.json'),onefile(stat) if stat.exists() else None])

def now(out):
    state=load(out/'private'/'prepared.json')
    plan=load(out/'private'/'plan4.json')
    require(source_key(out)==state['source'] and state['plan']==sha(plan) and
            state['edition']==EDITION,'材料或规则发生变化，重新 build 即可保留有效题分')
    return state,plan,current_marks(out,state['records'])

def build(out,filename,remember=False,refresh=False):
    t=time.perf_counter()
    plan,lookup=resolve(out,filename,remember)
    manifest=load(out/'manifest.json');raw=load(out/'private'/'current.json')
    fp={r['ref']:r['stamp'] for r in load(out/'unscored.json')}
    require(set(fp)==set(raw)=={r['ref'] for r in manifest['rows']},'本地导入中断，请恢复后重建')
    records=[];modes=Counter();ms=Counter();fig=0;holds=0;templ=0;focus=0;metrics=0
    ruledata={}
    for k,r in plan['items'].items():
        phrases=fragments(r['templates'])
        route_spec=sha([EDITION,r['kind'],[(q['id'],q['anchors']) for q in r['questions']],
                        phrases,r['signals']])
        ruledata[k]=(phrases,route_spec)
    for i,row in enumerate(manifest['rows'],1):
        ref=row['ref'];k=row['k']
        spec=plan['items'][k]
        phrases,route_spec=ruledata[k]
        basis=sha([plan['scope'],k,ref,fp[ref],route_spec,spec['routes'].get(ref)])
        bundle=sha([basis,spec['focus']])[:32]
        path=out/'private'/'extracts'/(bundle+'.json')
        if 'already_graded' in raw[ref]['flags'] or raw[ref].get('aggregate_pending'):
            record=dict(ref=ref,mode='skipped',flags=['already_graded'],groups=[],metrics=[],folds=0,trim=0,units=0,visual_only=False,visual=0)
            if not path.exists():write(path,record)
            ms['skipped']+=1
        elif not refresh and path.exists():
            record=load(path);ms['cached']+=1
        else:
            c=data(out,ref)
            require(c['stamp']==fp[ref],'意外的材料版本')
            record=prepare(out,c,raw[ref],spec,phrases)
            write(path,record);ms['extracted']+=1
        modes[record['mode']]+=1
        fig+=record['visual_only'];templ+=record['folds'];focus+=record['trim']
        holds+=bool(record['flags']) and record['mode']!='skipped';metrics+=len(record['metrics'])
        keys={q['id']:sha([basis,q['id'],q['revision']]) for q in spec['questions']}
        records.append(dict(code=str(i),ref=ref,k=k,keys=keys,bundle=bundle,stamp=fp[ref],late=row['late'],
                            flags=record['flags'],groups=[g['ids'] for g in record['groups']],
                            visual_only=record['visual_only'],visual=record['visual']))
    rc=out/'private/receipt-stats.json'
    info=load(rc) if rc.exists() else {'expected':len(records),'not_imported':0,'unavailable':{}}
    state={'source':source_key(out),'plan':sha(plan),'records':records,'edition':EDITION,'ingest':info}
    state['run']=sha(state)
    if (out/'private/prepared.json').exists() and load(out/'private/prepared.json')['run']!=state['run']:retire(out)
    write(out/'private'/'plan4.json',plan)
    write(out/'private'/'prepared.json',state)
    from reading5 import plans
    write(out/'private/guides5.json',plans(plan))
    marks=current_marks(out,records)
    summary=describe(state,marks)
    info=event(out,'build',t,extracted=ms['extracted'],cached=ms['cached'],template_hits=templ,
               preview_chars_saved=focus,metrics=metrics,**summary)
    return {**info,'routing':dict(modes),'visual_only':fig,'material_issues':holds,'bank':lookup}

def describe(state,marks):
    todo=Counter();done=issues=completed=skipped=0
    for r in state['records']:
        if 'already_graded' in r['flags']:
            skipped+=1
            continue
        count=0
        for q,key in r['keys'].items():
            if r['flags']:issues+=1
            elif key not in marks:todo[r['k']]+=1
            elif marks[key]['points'] is None:issues+=1
            else:done+=1;count+=1
        completed+=count==len(r['keys'])
    return dict(**state['ingest'],attempts=len(state['records']),complete=completed,questions_done=done,questions_held=issues,
                questions_left=sum(todo.values()),pending_by_item=dict(todo),skipped_graded=skipped)

def graded_rows(out,state,plan,marks,manifest):
    from policy7 import scaled,apply_edits
    late=[];records=[];maximums=manifest['scope']['items'];unresolved=[]
    for r in state['records']:
        rule=plan['items'][r['k']];flags=r['flags'][:];s=0;details={}
        if 'already_graded' in flags:
            records.append(dict(ref=r['ref'],k=r['k'],code=r['code'],stamp=r['stamp'],score=None,raw=None,
                         flags=flags,late='skipped' if r['late'] else 'clear',
                         maximum=rule['maximum'],details={}))
            continue
        for q in rule['questions']:
            qid=q['id'];grade=marks.get(r['keys'][qid])
            if not grade or grade['points'] is None:flags.append('待评 '+qid)
            else:s+=sum(ndig(x) for x in grade['points'])
            details[qid]=grade
        raw=None if flags else normal(s)
        score,penalty,expiry=scaled(raw or 0,rule['maximum'],maximums[r['k']][1],rule,r['late'])
        if flags:score=None;penalty=0
        if expiry=='review':late.append(r['code'])
        if flags:unresolved.append(r['code'])
        records.append(dict(ref=r['ref'],k=r['k'],code=r['code'],stamp=r['stamp'],score=score,raw=raw,
                         flags=flags,late=expiry,maximum=rule['maximum'],details=details,penalty=penalty))
    review=apply_edits(out,state,plan,manifest,records)
    return records,late,unresolved,review

def report(out,ticket=False):
    t=time.perf_counter()
    state,plan,marks=now(out);manifest=load(out/'manifest.json')
    records,late,unresolved,review=graded_rows(out,state,plan,marks,manifest)
    # The public file name always says draft. No browser automation occurs here.
    write(out/'v4-scores.json',records)
    summary=describe(state,marks)
    summary.update(late_review=late,unresolved=unresolved,run=state['run'][:12],**review)
    write(out/'v4-summary.json',summary)
    if not ticket:
        from review4 import render
        render(out,manifest,plan,records,summary)
        write(out/'v5-review.html',(out/'v4-review.html').read_bytes())
        write(out/'v5-scores.json',records)
        write(out/'v5-summary.json',summary)
    event(out,'report',t,complete=summary['complete'],unresolved=len(unresolved))
    if ticket:
        require(summary['complete']>0,'没有可录入的完整结果')
        return pack(manifest,records,review.get('version'))
    return summary
