"""Question-major batching. Build a small prompt only for unresolved work."""
import re,json,time
from pathlib import Path
from collections import defaultdict,Counter
from materials import load,write
from common4 import (require,canonical,sha,ndig,word,read_exact,normal,Meter,event)
from session4 import now,describe,reading,write_marks

LABEL={'scan':'扫','image':'图','media':'图','figure':'图文','plot':'曲线','math':'核原式','static':'配置'}
def header(plan,k,ids,known=False):
    out=['项目 '+k+' 题 '+' '.join(ids)]
    if not known:
        for q in plan['items'][k]['questions']:
            if q['id'] not in ids:continue
            src=q['source'];ans=q['answer']
            for pid,revision in src.get('prerequisites',[]):
                if pid not in ids:
                    pre=next(z for z in plan['items'][k]['questions'] if z['id']==pid)
                    out.append('前题 '+pid+' 参考 '+pre['answer']['solution'].rstrip('。')+'。判断前错后对时查看该生前题。')
            args=(' '+canonical(src['params'])) if src['params'] else ''
            args+=(' '+src['method']) if src['method'] else ''
            out.append(q['id']+' '+src['prompt']+args+'\n参考 '+ans['solution']+'\n'+' / '.join(
                c['id']+'('+str(c['max'])+') '+c['condition'] for c in ans['criteria']))
    return '\n'.join(out)

def group_text(code,group,full=False):
    units=(group.get('full') if full else None) or group['units']
    result=['#'+code+(' 报告选段，省略处可调原文' if group.get('full') and not full else '')]
    for u in units:
        flag=LABEL.get(u['image'],u['image'])
        tag=u['loc']+(('/'+flag) if flag else '')
        result.append('['+tag+']'+u['text'])
    return '\n'.join(result)

def groups(state,marks,k=None,q=None,review=False,skip=(),code=None):
    pool=defaultdict(list)
    ordering={}
    for r in state['records']:
        if r['k'] not in ordering:ordering[r['k']]=(len(ordering),list(r['keys']))
        if (k and k!=r['k']) or r['flags'] or (code and r['code']!=str(code)):continue
        for i,g in enumerate(r['groups']):
            ids=tuple(v for v in g if r['keys'][v] not in marks or
                 (review and marks[r['keys'][v]]['points'] is None))
            if not ids or q and q not in ids:continue
            ids=tuple(v for v in ids if (r['code'],v) not in skip)
            if not ids or q and q not in ids:continue
            if q:ids=(q,)
            pool[(r['k'],ids)].append((r,i))
    def rank(group):
        title,ids=group
        index,questions=ordering[title]
        return (index,len(ids),tuple(questions.index(v) for v in ids))
    return {group:pool[group] for group in sorted(pool,key=rank)}

def packet_stream(out,state,plan,marks,meter,budget=10000,limit=10,k=None,q=None,
                  review=False,full=False,known=False,once=False,seen_headers=None,skip=(),code=None,
                  image_limit=None,figures=False):
    require(budget>=400 and limit>0,'每包预算至少 400，份数需为正')
    seen=set(seen_headers or ())
    for (key,ids),assign in groups(state,marks,k,q,review,skip,code).items():
        start=0
        while start<len(assign):
            head=header(plan,key,ids,known or (once and (key,ids) in seen))
            items=[];body=head;used=meter.size(head);images=0
            while start<len(assign) and len(items)<limit:
                r,i=assign[start];meta=reading(out,r);group=meta['groups'][i]
                text=group_text(r['code'],group,full)
                cost=meter.size('\n'+text)
                vis=[u for u in group['units'] if u['image']]
                count=len({u['loc'] for u in vis if figures or u['image'] in ('scan','image','media')})
                if items and (used+cost>budget-40 or image_limit and images+count>image_limit):break
                images+=count
                items.append({'code':r['code'],'ref':r['ref'],'loc':[u['loc'] for u in group['units']],
                              'visual':[u['loc'] for u in vis]})
                body+='\n'+text;used+=cost;start+=1
            seen.add((key,ids))
            meta={'run':state['run'],'k':key,'ids':list(ids),'items':items,'body':sha(body),
                  'budget':budget,'unit':meter.unit}
            token=sha(meta)[:20]
            yield token,meta,body

def get_meta(out,token):
    require(re.fullmatch('[0-9a-f]{20}',token),'批次编号无效')
    active=load(out/'private'/'packets'/(token+'.json'))
    require(sha(active['meta'])[:20]==token,'批次指纹异常')
    return active

def pages(body,meter,budget):
    max_size=budget-40
    while meter.size(body)>max_size:
        low=1;high=len(body)
        while low<high:
            mid=(low+high+1)//2
            if meter.size(body[:mid])>max_size:high=mid-1
            else:low=mid
        cut=body.rfind('\n',low//2,low)
        if cut<0:cut=low
        yield body[:cut]
        body=body[cut:]
    yield body

def next_text(out,meter,part=1,**options):
    t=time.perf_counter()
    state,plan,marks=now(out)
    packet=next(packet_stream(out,state,plan,marks,meter,**options),None)
    if not packet:return canonical(describe(state,marks))
    token,meta,body=packet
    parts=list(pages(body,meter,options['budget']))
    require(1<=part<=len(parts),'超出当前包页数范围')
    loc=out/'private'/'packets'/(token+'.json')
    seen=set(load(loc)['seen']) if loc.exists() else set()
    seen.add(part)
    doc={'meta':meta,'pages':len(parts),'seen':sorted(seen)}
    if len(parts)>1:doc['texts']=parts
    write(loc,doc)
    shown='@'+token+' '+str(part)+'/'+str(len(parts))+'\n'+parts[part-1]
    event(out,'next',t,unit=meter.unit,size=meter.size(shown),parts=len(parts),items=len(meta['items']),item=meta['k'])
    return shown

def read_lines(text):
    text=text.lstrip('\ufeff')
    lines=[line.strip() for line in text.splitlines() if line.strip()]
    require(lines and lines[0].startswith('@'),'第一行为 @批次代号')
    marks=[]
    for line in lines[1:]:
        row=line.split('|',4)
        require(len(row)==5,'每项应为 本地编号|题号|分项分|证据位置|理由')
        n,q,v,loc,why=[x.strip() for x in row]
        if v=='?':pts=None
        elif v=='+':pts='+'
        else:pts=[json.loads(x) for x in v.split()]
        marks.append([n,q,pts,loc,why])
    return {'packet':lines[0].split()[0][1:],'marks':marks}

def mark(out,text,revise=False,unit_meter=None):
    t=time.perf_counter()
    text=text.lstrip('\ufeff')
    msg=json.loads(text) if text.lstrip().startswith('{') else read_lines(text)
    token=msg['packet']
    active=get_meta(out,token);meta=active['meta']
    state,plan,old=now(out)
    require(state['run']==meta['run'] and token==sha(meta)[:20],'批次或证据已发生变化，重新 next')
    require(set(active['seen'])==set(range(1,active['pages']+1)),'先读取当前包其余页，再保存本包题分')
    entries={x['code']:x for x in meta['items']}
    records={r['code']:r for r in state['records']}
    questions={q['id']:q for q in plan['items'][meta['k']]['questions']}
    updates={};held=0
    for n,qid,points,where,why in msg['marks']:
        n=str(n)
        require(n in entries and qid in meta['ids'],'批次外的作业或题号')
        r=records[n];en=entries[n]
        require(r['ref']==en['ref'] and not r['flags'],'提交不匹配或材料不全')
        key=r['keys'][qid]
        require(key not in updates,'同一份的同一题只写一次')
        reason=word(why)
        locations=[v.strip() for v in str(where).split(',') if v.strip()]
        if points is not None:
            require(locations and all(s in en['loc'] for s in locations),'使用本包方括号内的证据位置，去掉斜线后图像提示')
            maxima=[c['max'] for c in questions[qid]['answer']['criteria']]
            if points=='+':points=maxima
            require(type(points) is list and len(points)==len(maxima),'分项数量不匹配')
            require(all(ndig(x)<=ndig(y) for x,y in zip(points,maxima)),'分项越界')
        else:held+=1
        updates[key]={'points':points,'loc':locations,'reason':reason}
    require(updates,'没有评分行')
    write_marks(out,updates,revise)
    old.update(updates)
    size=(unit_meter or Meter()).size(text)
    event(out,'mark',t,answers=len(updates),held=held,size=size,unit=unit_meter.unit if unit_meter else 'chars')
    return {'saved':len(updates),'held':held,**describe(state,old)}

def inspect(out,code,loc=None,mode='full',width=1200,lines=None):
    from evidence import data,blocks,view
    state,plan,marks=now(out)
    row=next((r for r in state['records'] if r['code']==str(code)),None)
    require(row,'无此本地编号')
    raw=reading(out,row);ref=row['ref']
    if mode=='summary':
        return canonical({'code':row['code'],'ref':ref,'mode':raw['mode'],'flags':row['flags'],'groups':[
            [x['ids'],[u['loc'] for u in x['units']]] for x in raw['groups']]})
    if mode=='metrics':return canonical(raw['metrics'])
    if mode=='full':
        return '\n'.join(group_text(str(code),group,True) for group in raw['groups'])
    c=data(out,ref)
    a=load(out/'private'/'current.json')[ref]
    if mode=='exact':
        if loc in ('T','C'):return c['text' if loc=='T' else 'comment']
        return '\n'.join(blocks(out,c,a,True,loc,False,lines))
    require(mode=='view','未知查阅模式')
    paths={};issues=[]
    for f in c['files']:
        for u in f['units']:
            op=f['id']+':'+u['p']
            if loc and op not in loc.split(',') or not loc and not u['v']:continue
            try:paths[op]=str(view(out,a,f['id'],u,max(380,min(width,2600))).resolve())
            except Exception:issues.append(op)
    return canonical({'images':paths,'original_needed':issues})

def find_text(out,code,text,radius=85,limit=8,loc=None):
    from evidence import mask
    state,_,_=now(out)
    row=next((r for r in state['records'] if r['code']==str(code)),None)
    require(row and text and 10<=radius<=600 and 1<=limit<=80,'检查作业编号、搜索文本或范围')
    a=load(out/'private/current.json')[row['ref']]
    clean=mask(a)
    found=[];n=0
    def scan(key,original):
        nonlocal n
        if loc and key!=loc and key.split(':')[0]!=loc:return
        s=clean(original);last=-1
        for m in re.finditer(re.escape(text),s,re.I):
            n+=1
            if last>=m.end() or len(found)>=limit:continue
            last=m.end()+radius
            found.append([key,s[max(0,m.start()-radius):last]])
    scan('T',a['text']);scan('C',a['comment'])
    for i,x in enumerate(a['files'],1):
        for u in load(out/'private/parsed'/(x+'.json'))['units']:
            scan('F'+str(i)+':'+u['p'],u['t'])
    return canonical(dict(matches=n,excerpts=found))

def packet_images(out,token,width=1100,part=1,limit=8,all_figures=False):
    from evidence import data,view
    active=get_meta(out,token.lstrip('@'))['meta']
    state,_,_=now(out)
    require(active['run']==state['run'],'查阅清单已变')
    require(1<=part and 1<=limit<=100,'图页批次参数不合法')
    raw=load(out/'private/current.json')
    by_source={};failed=[]
    for entry in active['items']:
        ref=entry['ref'];a=raw[ref]
        if not entry['visual']:continue
        for f,file in zip(data(out,ref)['files'],a['files']):
            for u in f['units']:
                label=f['id']+':'+u['p']
                if label not in entry['visual']:continue
                if not all_figures and u['v'] not in ['scan','media','image']:continue
                key=(file,u['p'])
                if key not in by_source:by_source[key]=[a,f['id'],u,[]]
                by_source[key][-1].append([entry['code'],label])
    outlist=[]
    for a,fid,u,refs in list(by_source.values())[(part-1)*limit:part*limit]:
        try:
            file=view(out,a,fid,u,min(max(width,400),2500))
            outlist.append([file.name,refs])
        except Exception:failed.append(refs)
    return dict(folder=str((out/'private/views').resolve()),files=outlist,unrendered=failed,
                total=len(by_source),page=part,pages=(len(by_source)+limit-1)//limit)
