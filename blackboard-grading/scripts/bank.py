"""Content-addressed question bank, with explicit per-owner portability."""
from pathlib import Path
import sqlite3, json
from contextlib import closing
from common4 import (require,word,ident,ndig,normal,sha,scope_id,account,read_exact,scale,onefile)
from materials import load,write

def library(out,s):
    return out.parent/('bank-'+account(s)+'.sqlite')

def check_answer(source,answer):
    total=ndig(source['max'])
    require(total>0,'题目满分需为正')
    solution=word(answer['solution'])
    criteria=[];seen=set()
    for c in answer['criteria']:
        i=ident(c['id'])
        require(i not in seen and ndig(c['max'])>0,'评分点代号重复或非正')
        seen.add(i)
        group=ident(c.get('group','regular'))
        criteria.append(dict(id=i,max=normal(ndig(c['max'])),condition=word(c['condition']),group=group))
        if 'label' in c:
            from policy7 import feedback_line
            criteria[-1]['label']=feedback_line(c['label'],36)
    require(sum(ndig(c['max']) for c in criteria)==total,'评分点之和与题目满分不符')
    complete=dict(solution=solution,criteria=criteria)
    if 'reading' in answer:
        from reading5 import validate
        complete['reading']=validate(answer['reading'],criteria)
    return complete

def clean_source(src):
    params=src.get('params',{})
    require(type(params) is dict,'参数应为对象')
    import re
    attachments=src.get('attachments',[])
    require(type(attachments) is list and all(isinstance(x,str) and re.fullmatch('[0-9a-f]{64}',x) for x in attachments),'题干附件摘要非法')
    p=word(src['prompt']).replace('\r\n','\n')
    needs=[]
    for r in src.get('prerequisites',[]):
        require(isinstance(r,list) and len(r)==2 and re.fullmatch('[0-9a-f]{64}',r[1]),'前置题版本非法')
        needs.append([ident(r[0]),r[1]])
    return dict(library=word(src['library']),number=ident(src['number']),prompt=p,params=params,attachments=attachments,prerequisites=needs,
                method=str(src.get('method','')).strip(),max=normal(ndig(src['max'])),
                rubric=word(src.get('rubric','default')))

def entry(src,answer):
    src=clean_source(src); ans=check_answer(src,answer)
    return dict(key=sha(src),revision=sha([src,ans]),source=src,answer=ans)

def store(base,rec):
    with closing(sqlite3.connect(base)) as db,db:
        db.execute('CREATE TABLE IF NOT EXISTS questions (source TEXT, revision TEXT, content TEXT, PRIMARY KEY(source,revision))')
        db.execute('INSERT OR IGNORE INTO questions VALUES(?,?,?)',
                   (rec['key'],rec['revision'],json.dumps(rec,ensure_ascii=False,allow_nan=False)))

def find(base,key=None,prefix=''):
    if not base.exists():return []
    with closing(sqlite3.connect(base)) as db:
        records=db.execute('SELECT source,revision,content FROM questions WHERE source=?',(key,)) if key else db.execute('SELECT source,revision,content FROM questions')
        found=[]
        for src,rev,doc in records:
            if not rev.startswith(prefix):continue
            value=json.loads(doc)
            require(value['key']==src and value['revision']==rev,'题库索引异常')
            found.append(value)
        return found

def bank_import(out,source):
    s=load(out/'manifest.json')['scope'];data=read_exact(source)
    require(data['schema']=='bb-bank/4','题库格式不匹配')
    batch=[entry(v['source'],v['answer']) for v in data['entries']]
    require(data['entries']==batch,'导入的条目被改动或含多余字段')
    for rec in batch:store(library(out,s),rec)
    return {'imported':len(batch)}

def bank_export(out,target):
    import json
    active=load(out/'private'/'plan4.json')
    entries={q['revision']:entry(q['source'],q['answer']) for it in active['items'].values() for q in it['questions']}
    with Path(target).open('x',encoding='utf8') as w:
        json.dump({'schema':'bb-bank/4','entries':list(entries.values())},w,ensure_ascii=False,indent=2)
    return {'exported':len(entries)}

def resolve(out,filename,remember=False,probe=False,resolved=None):
    """Question lookup may precede solving. Read bank only for this exact source."""
    m=load(out/'manifest.json');s=m['scope'];dest=library(out,s)
    path=Path(filename);plan=read_exact(path)
    require(plan['schema']=='bb-plan/4','请使用 bb-plan/4')
    family=word(plan['library']);hits=[];missing=[];final={};store_later=[]
    keys={r['k'] for r in m['rows']}
    incomplete=load(out/'private/receipt-stats.json')['unavailable'] if (out/'private/receipt-stats.json').exists() else {}
    require(set(plan['items'])<=set(s['items'])|set(incomplete),'规则含未匹配的项目')
    for k,item in plan['items'].items():
        if k not in keys and k in incomplete:continue
        ident(k)
        require(item['title']==s['items'][k][0], '项目名称已改变 '+k)
        from policy7 import teacher_policy,grading_key
        teacher=teacher_policy(plan,item['title'])
        if teacher:
            require(not item.get('ignore_late') and not item.get('scale'),'换算与迟交已由教师设置控制，不要在项目中重复填写')
        qids=[];qs=[];kind=item.get('kind','exercise')
        require(kind in ('exercise','report'),'项目类型不受支持')
        for q in item['questions']:
            qid=ident(q['id'])
            require(qid not in qids,'题号重复')
            import re
            default=[qids[-1]] if qids and re.search(r'上题|上一题|前一题|上小题|上一小题|上述|前题|previous (?:question|part)|preceding (?:question|part)',q['prompt'],re.I) else []
            dependencies=q.get('depends_on',default)
            require(type(dependencies) is list and len(set(dependencies))==len(dependencies) and
                    all(i in qids for i in dependencies),'依赖项须引用前面已列出的题号')
            qids.append(qid)
            solved={v['id']:v['revision'] for v in qs}
            if any(i not in solved for i in dependencies):
                missing.append({'k':k,'q':qid,'reason':'solve_prerequisite','needs':dependencies});continue
            deps=[[p,solved[p]] for p in dependencies]
            assets=[onefile(path.parent/p) for p in q.get('assets',[])]
            src=clean_source({**q,'number':qid,'library':family,'attachments':assets,'prerequisites':deps})
            # A source proposed from the bank may already carry a policy tag.
            # Restore the teacher's rubric id before binding the current rule.
            base=re.sub(r'^bb-rule-7/[0-9a-f]{64}/','',src['rubric'])
            src['rubric']='bb-rule-7/'+grading_key(teacher)+'/'+base if teacher else base
            key=sha(src)
            has_answer='solution' in q or 'criteria' in q
            if has_answer:
                rec=entry(src,q)
                if remember:store_later.append(rec)
                via='provided'
            else:
                prefix=q.get('use','')
                options=find(dest,key,prefix)
                if len(options)!=1:
                    missing.append({'k':k,'q':qid,'reason':'choose_version' if options else 'solve',
                                    'choices':sorted(p['revision'][:16] for p in options)})
                    continue
                cached=options[0]
                rec=entry(src,cached['answer'])
                require(rec==cached,'题库指纹不符')
                via='bank'
            anchors=q.get('anchors',[qid])
            require(type(anchors) is list and all(isinstance(v,str) and v.strip() for v in anchors),'题号标记格式不正确')
            hits.append([k,qid,via,rec['revision'][:16]])
            if resolved is not None:resolved[k,qid]=rec
            qs.append({'id':qid,'anchors':anchors,**rec})
        require(qids,'缺少评分问题 '+k)
        if len(qs)!=len(qids):continue
        maxraw=sum(ndig(q['source']['max']) for q in qs)
        if item.get('scheme')=='report_80_20':
            limits={'work':0,'care':0}
            for q in qs:
                for c in q['answer']['criteria']:
                    require(c['group'] in limits,'实验须分为 work 和 care')
                    limits[c['group']]+=ndig(c['max'])
            require(limits=={'work':80,'care':20} and kind=='report','实验报告须为有效工作量 80、细致程度 20')
        else:require(item.get('scheme','points')=='points','评分方式不受支持')
        policy=item.get('scale',{})
        scale(0,normal(maxraw),s['items'][k][1],policy)
        exception=item.get('ignore_late')
        if exception is not None:
            require(exception.get('scope')==scope_id(s) and word(exception['reason']),'逾期例外不属于当前课程或账号')
        from extract4 import template_text
        template=[]
        for file in item.get('templates',[]):template+=template_text(path.parent/file)
        focus=item.get('focus',0)
        require(type(focus) is int and (focus==0 or 500<=focus<=50000 and kind=='report'),'只给报告配置证据预览，最少 500 字')
        final[k]=dict(title=item['title'],kind=kind,questions=qs,maximum=normal(maxraw),
                      templates=template,focus=focus,signals=item.get('signals',[]),
                      routes=item.get('routes',{}),scale=policy,ignore_late=exception)
        if teacher:final[k]['teacher']=teacher
    for k in sorted(keys-set(plan['items'])):missing.append({'k':k,'reason':'no_rules'})
    report={'matched':hits,'missing':missing,'scope':scope_id(s)}
    if probe:return report
    require(not missing,'缺少确定的题解或题目版本，请先运行 probe')
    require(final and keys,'未匹配到可批项目')
    for rec in store_later:store(dest,rec)
    return dict(schema='bb-run/4',scope=scope_id(s),items=final),report

def match_assets(out,roster,target,reports=None):
    """Find approved answers from matching teacher attachments. Never use a title alone."""
    from pathlib import Path
    import os,json
    plan=read_exact(roster);s=load(out/'manifest.json')['scope']
    family=word(plan['library'])
    bank=find(library(out,s))
    save={'schema':'bb-plan/4','library':family,'items':{}};matched=[];issues=[];mapped=[]
    active={r['k'] for r in load(out/'manifest.json')['rows']}
    def pick(old,title):
        hits=[k for k,v in s['items'].items() if k in active and v[0]==title]
        if len(hits)!=1:
            issues.append([old,'no_unique_active_title']);return
        k=hits[0]
        require(k not in save['items'],'同一项目不能重复导入')
        if old!=k:mapped.append([old,k])
        return k
    def relative(p):
        try:return os.path.relpath(p,Path(target).resolve().parent)
        except ValueError:return str(p)
    for old,item in plan['items'].items():
        title=word(item['title'])
        k=pick(old,title)
        if not k:continue
        files=[(Path(roster).parent/p).resolve() for p in item['assets']]
        if not files or not all(p.is_file() for p in files):
            issues.append([k,'missing_attachment']);continue
        start=len(issues)
        index={onefile(p):p for p in files}
        proposals={}
        for e in bank:
            src=e['source']
            if src['library']!=family or not src['attachments'] or not set(src['attachments'])<=set(index):continue
            if item.get('numbers') and src['number'] not in item['numbers']:continue
            if 'prerequisites' not in src:continue
            require(e==entry(src,e['answer']),'题库条目损坏')
            proposals.setdefault(src['number'],[]).append(e)
        unused=set(index)
        qs=[]
        for qid,variants in sorted(proposals.items()):
            if len(variants)!=1:
                issues.append([k,qid,'choose_version',[v['revision'][:16] for v in variants]])
                continue
            e=variants[0];src=e['source'];unused.difference_update(src['attachments'])
            paths=[relative(index[h]) for h in src['attachments']]
            qs.append({x:src[x] for x in ('prompt','params','method','max','rubric')})
            qs[-1].update(id=qid,use=e['revision'][:16],assets=paths,depends_on=[a[0] for a in src['prerequisites']])
            matched.append([k,qid])
        if unused or not qs:issues.append([k,'solve',len(unused)])
        if any(any(n not in [j['id'] for j in qs] for n in q['depends_on']) for q in qs):
            issues.append([k,'missing_prerequisite'])
        for n in item.get('numbers',[]):
            if n not in proposals:issues.append([k,n,'missing'])
        if len(issues)==start:
            ordered=[];done=set()
            while qs:
                ready=next((q for q in qs if set(q['depends_on'])<=done),None)
                if not ready:
                    issues.append([k,'prerequisite_cycle']);break
                ordered.append(ready);done.add(ready['id']);qs.remove(ready)
            else:save['items'][k]=dict(title=title,kind=item.get('kind','exercise'),questions=ordered)
    if reports:
        preset=read_exact(reports)
        require(preset['schema']=='bb-plan/4' and preset['library']==family,'报告规则和题库系列不同')
        for old,item in preset['items'].items():
            k=pick(old,word(item['title']))
            if not k:continue
            require(item.get('kind')=='report' and not set(item)-{'kind','title','scheme','templates','questions','signals','focus'},
                    '报告参考只含评阅细则，不能继承原班项目例外')
            require(all('headers' in cfg and 'ref' not in cfg and 'file' not in cfg for cfg in item.get('signals',[])),
                    '只允许按相同表头匹配信号')
            require(all(not set(q)-{'id','prompt','params','method','max','rubric','depends_on','use','anchors'}
                        for q in item['questions']),'报告只引用指定题号和版本，不携带原班模型输出')
            paths=[(Path(reports).resolve().parent/x).resolve() for x in item.get('templates',[])]
            if not all(x.is_file() for x in paths):
                issues.append([k,'missing_template']);continue
            save['items'][k]={**item,'templates':[relative(x) for x in paths]}
    with Path(target).open('x',encoding='utf8') as f:json.dump(save,f,ensure_ascii=False,indent=2)
    return {'candidates':matched,'needs_review':issues,'ready_items':list(save['items']),'remapped':mapped,
            'uncovered':sorted(active-set(save['items']))}
