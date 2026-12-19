"""Teacher-authored, plain-text settings. Only the explicit per-task configuration is consumed."""
from __future__ import annotations
import re, unicodedata
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from common4 import require,normal,ndig,scale,sha,read_exact
from materials import write,load

TYPES=('按项目判断','计算与推导','实验报告','问答与论文','代码作业')
LATE=('单列复核','保留原分','按满分扣分')
FEED=('关闭','仅本地预览','随分提交')
SCALE=('按平台满分','线性换算','限制上下限')
STYLES=('扣分项与分值','原因与建议')
AUDIENCE=('有扣分的作业','所有完整作业')
RULES={'题型':TYPES,'迟交':LATE,'学生反馈':FEED,'换算':SCALE,'反馈对象':AUDIENCE,'反馈内容':STYLES,
       '零分':('保留零分','参与换算'),'流程':('直接生成复核稿','先确认评分方案','先试评一批'),
       '重交':('按平台最新计分尝试','多次尝试先单列'),'讲评汇总':('按评分点','关闭')}
REPEAT={'作业','评分要求','补充说明','项目例外','项目换算'}
FIELDS=set(RULES)|REPEAT|{'课程','学期','账号别名','网址','范围','区间','小数位','扣分比例','低分复核','反馈字数','反馈要求','试评份数','迟交建议'}
def canon(v):return re.sub(r'\s+','',unicodedata.normalize('NFKC',v)).casefold()
def checknum(v,lo,hi,decimal=True):
    require(isinstance(v,str) and re.fullmatch(r'\d{1,4}(?:\.\d{1,2})?' if decimal else r'\d{1,4}',v),'请输入有效数字')
    x=Decimal(v)
    require(lo<=x<=hi,'选项数值不在允许范围')
    return normal(x)
def parse_profile(text):
    require(isinstance(text,str) and len(text)<=32000,'批改设置过长')
    text=text.strip().lstrip('\ufeff')
    require(text.count('【批改设置】')==text.count('【设置结束】')==1,'请完整保留一组批改设置')
    lines=text.split('【批改设置】',1)[1].partition('【设置结束】')
    require('【设置结束】'==lines[1],'批改设置不完整')
    d={k:[] for k in REPEAT}
    for line in lines[0].strip().splitlines():
        if not line.strip():continue
        k,sep,v=line.strip().partition('｜');k=k.strip();v=v.strip()
        require(sep and k in FIELDS and v and len(v)<=4000,'批改设置行缺失或损坏，请从教师页重新复制')
        require(not re.search(r'[\x00-\x08\x0b-\x1f]|(?:口令|账号密码|密码|cookie|token|验证码)\s*[:=：]',v,re.I),'批改设置不要包含账号凭据')
        if k in REPEAT:d[k].append(v)
        else:
            require(k not in d,'重复选项 '+k)
            d[k]=v
    for k,opts in RULES.items():
        if k in d:require(d[k] in opts,'无法识别的选项 '+k)
    name=d.get('课程','').strip('《》').strip()
    require(name and name not in ['课程全名','请填写课程名'] and len(name)<=180,'请先填写准确的课程名')
    require(d.get('范围') in ('本人全部待评','只改指定作业') and bool(d['作业'])==(d['范围']=='只改指定作业'),'指定范围与作业清单不一致')
    require(len({canon(k) for k in d['作业']})==len(d['作业']),'作业标题重复')
    require(set(['换算','小数位','迟交','学生反馈','题型','流程','重交']).issubset(d),'缺少核心评分选项')
    alias=d.get('账号别名','')
    require(not alias or (re.fullmatch(r'[\w.-]{1,48}',alias) and not alias.isdigit()),'账号别名请使用简短代号，不要填写账号')
    require(len(d.get('学期',''))<=100,'学期或班级名称过长')
    if d.get('网址'):
        from urllib.parse import urlsplit
        u=urlsplit(d['网址'])
        require(u.scheme=='https' and u.hostname and not (u.username or u.password or u.query or u.fragment)
                and not re.search(r'[\s\\]',d['网址']),'学校入口仅接受不含登录参数的公开 HTTPS 网址')
    if d['换算']!='按平台满分':
        xs=[checknum(x,0,100) for x in d.get('区间','').split('~')]
        require(len(xs)==2 and xs[0]<xs[1] and '零分' in d,'请填写正确的给分区间和零分规则')
    else:
        require('区间' not in d and '零分' not in d,'按平台满分时不设置区间')
        xs=[0,100]
    p=dict(course=name,term=d.get('学期',''),slot=alias,site=d.get('网址',''),items=d['作业'],mode=d['流程'],attempt=d['重交'],
           kind=d['题型'],rule='\n'.join(d['评分要求']+d['补充说明']),scale=d['换算'],limits=xs,zero=d.get('零分','保留零分'),
           digits=checknum(d['小数位'],0,2,False),late=d['迟交'],deduct=0,low=checknum(d.get('低分复核','0'),0,100),
           feedback=d['学生反馈'],audience=d.get('反馈对象',AUDIENCE[0]),style=d.get('反馈内容',STYLES[1]),
           length=checknum(d.get('反馈字数','300'),80,1000,False),feedback_rule=d.get('反馈要求',''),exceptions=[],
           samples=checknum(d.get('试评份数','2'),1,10,False),late_note=d.get('迟交建议',''),recap=d.get('讲评汇总','关闭'))
    require(p['mode']=='先试评一批' or '试评份数' not in d,'试评份数只能用于先试评一批')
    require(('扣分比例' in d)==(p['late']==LATE[2]),'迟交扣分比例不匹配')
    if '扣分比例' in d:p['deduct']=checknum(d['扣分比例'],Decimal('0.01'),100)
    for spec in d['项目例外']:
        parts=[a.strip() for a in spec.split('｜',4)]
        require(len(parts)==5 and parts[0] and parts[1] in ('沿用',*TYPES) and parts[2] in ('沿用','单列复核','保留原分','日期误设') and parts[3] in ('沿用',*FEED),'单项例外格式不符')
        name,typ,late,feedback,rule=parts
        require(canon(name) not in {canon(v['title']) for v in p['exceptions']},'同一项目只能设置一条例外')
        require(not p['items'] or canon(name) in {canon(v) for v in p['items']},'例外不在指定作业中')
        p['exceptions'].append(dict(title=name,kind=typ,late=late,feedback=feedback,rule='' if rule=='—' else rule))
    for spec in d['项目换算']:
        parts=[a.strip() for a in spec.split('｜')]
        opts=[x for x in p['exceptions'] if canon(x['title'])==canon(parts[0])]
        require(len(opts)==1 and 'scale' not in opts[0] and len(parts) in (2,4) and parts[1] in SCALE,'项目换算必须逐一对应项目例外')
        entry=opts[0]
        if parts[1]==SCALE[0]:
            require(len(parts)==2,'按平台满分的项目无需填写区间')
            entry.update(scale=SCALE[0],limits=[0,100],zero='保留零分')
        else:
            require(len(parts)==4 and parts[3] in RULES['零分'],'请填项目区间及零分处理')
            limits=[checknum(v,0,100) for v in parts[2].split('~')]
            require(len(limits)==2 and limits[0]<limits[1],'单项换算区间无效')
            entry.update(scale=parts[1],limits=limits,zero=parts[3])
    if any(v!=FEED[0] and v!='沿用' for v in [p['feedback']]+[x['feedback'] for x in p['exceptions']]):
        require({'反馈对象','反馈内容','反馈字数'}<=d.keys(),'缺少反馈选项')
    return p

def select_items(p,inventory):
    """Select exact, unambiguous titles before any student archive is fetched."""
    rows=inventory['items']
    if not p['items']:
        chosen=[x for x in rows if x['state']=='candidate' and x['count']]
    else:
        chosen=[]
        for title in p['items']:
            hits=[r for r in rows if canon(r['title'])==canon(title)]
            require(len(hits)==1 and hits[0]['state']=='candidate','未唯一匹配指定作业，请核实平台全名或是否仍有待评记录。')
            chosen+=hits
    for e in p['exceptions']:
        require(sum(canon(x['title'])==canon(e['title']) for x in chosen)==1,'单项例外未唯一匹配，请核实作业全名。')
    require(chosen,'未找到匹配的待评项目')
    return [x['key'] for x in chosen]

def per_item(p,title):
    item={k:p[k] for k in ('kind','rule','scale','limits','zero','digits','late','deduct','low','feedback','audience','style','length','feedback_rule','attempt')}
    for e in p['exceptions']:
        if canon(e['title'])!=canon(title):continue
        for k in ('kind','late','feedback'):
            if e[k]!='沿用':item[k]=e[k]
        if 'scale' in e:item.update({k:e[k] for k in ('scale','limits','zero')})
        if e['rule']:item['rule']+='\n本项目优先规则　'+e['rule']
    item['recap']=p['recap']
    if item['late']=='单列复核' and p['late_note']:item['late_note']=p['late_note']
    return item

def choose_pilot(state,marks,limit):
    """Select entire, ungraded attempts across projects, not an arbitrary packet of questions."""
    queues={}
    for r in state['records']:
        if not r['flags'] and any(key not in marks for key in r['keys'].values()):
            queues.setdefault(r['k'],[]).append(r['code'])
    return [q[i] for i in range(limit) for q in queues.values() if len(q)>i][:limit]

def grading_key(rule):
    return sha([rule['kind'],rule['rule']]) if rule else None

def teacher_policy(plan,title):
    if 'teacher_text' not in plan:return None
    p=parse_profile(plan['teacher_text'])
    require(not p['items'] or canon(title) in {canon(k) for k in p['items']},'本项目未被教师选中')
    return per_item(p,title)

def scaled(raw,maximum,platform,rule,late):
    opt=rule.get('teacher')
    if not opt:
        return scale(raw,maximum,platform,rule['scale']),0,('ignored' if rule.get('ignore_late') else 'review') if late else 'clear'
    upper=ndig(platform)
    x=ndig(raw)*100/ndig(maximum)
    require(upper>0 and 0<=x<=100,'原分超出范围')
    lo,hi=map(ndig,opt['limits'])
    if x!=0 or opt['zero']=='参与换算':
        if opt['scale']==SCALE[1]:x=lo+x*(hi-lo)/100
        elif opt['scale']==SCALE[2]:x=max(lo,min(hi,x))
    def rnd(q):return min(upper,max(Decimal(0),q.quantize(Decimal(1).scaleb(-opt['digits']),rounding=ROUND_HALF_UP)))
    base=rnd(upper*x/100)
    flag={'单列复核':'review','保留原分':'kept','按满分扣分':'deducted','日期误设':'ignored'}[opt['late']] if late else 'clear'
    final=rnd(base-upper*ndig(opt['deduct'])/100) if flag=='deducted' else base
    return normal(final),normal(base-final),flag

def feedback_line(text,limit=1000):
    require(type(text) is str,'学生反馈须为纯文本')
    s=' '.join(text.split())
    require(0<len(s)<=limit,'学生反馈为空或超过设置字数')
    require(not re.search(r'[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]|(?:\bF\d+:[A-Za-z0-9]|https?://|www\.|[\w.-]+@[\w.-]+|[A-Za-z]:\\|\.bb-private|\d{7,}|<\s*\/?\s*[a-zA-Z][^<>]*>|学号|私有备注|给教师|教师备注|内部记录|疑似.{0,3}AI|同学排名)',s,re.I),'反馈中有个人信息、内部标记或富文本，请改为面向该生的简短文字')
    return s

def hint(rule):
    if not rule:return ''
    lines=['教师要求　'+rule['kind']+'。'+rule['rule']]
    if rule['feedback']!=FEED[0]:
        instruction='仅对实际扣分题在本包 feedback 数组按 编号|题号|给该生的具体说明 写明原因和建议，分值由程序列出。' if rule['style']==STYLES[1] else '从公开评分点自动生成，无需填写 feedback。'
        lines.append('学生反馈　'+rule['audience']+'，'+rule['style']+'，每份合计至多 '+str(rule['length'])+' 字。'+instruction+rule['feedback_rule'])
    return '\n'.join(lines).strip()

def explain(rule,record,platform):
    """Generate student text from explicit public text or numbered point labels. No teacher notes."""
    opt=rule.get('teacher')
    if not opt or opt['feedback']==FEED[0] or record['score'] is None:return '',None
    parts=[];lost=False
    for q in rule['questions']:
        grade=record['details'][q['id']]
        loss=ndig(q['source']['max'])-sum(ndig(v) for v in grade['points'])
        if loss==0:continue
        lost=True
        short=[]
        for i,(c,v) in enumerate(zip(q['answer']['criteria'],grade['points']),1):
            delta=ndig(c['max'])-ndig(v)
            if delta>0:
                label=c.get('label') or ('评分点'+str(i))
                short.append(label+'扣'+str(normal(delta))+'分')
        why=grade.get('student','') if opt['style']==STYLES[1] else ''
        if not why and not all(c.get('label') for c,v in zip(q['answer']['criteria'],grade['points']) if ndig(c['max'])>ndig(v)):
            return '', '请补充面向学生的扣分原因或评分点名称'
        if opt['style']==STYLES[1] and not why:
            return '', '请补充本题原因与建议'
        prefix=('第'+q['id']+'题' if q['id'].isdigit() else '报告' if rule['kind']=='report' and len(rule['questions'])==1 else '题目 '+q['id'])
        parts.append(prefix+'（原始扣'+str(normal(loss))+'分）'+(why.rstrip('。') if why else '、'.join(short))+'。')
    deducted=record.get('penalty',0)
    capped=opt['scale']!=SCALE[0] and ndig(opt['limits'][1])<100 and ndig(record['score'])+ndig(deducted)<ndig(platform)
    if not lost and not deducted and not capped and opt['audience']==AUDIENCE[0]:return '',None
    if not lost:parts.append('本次作答符合各项要求，内容得分为满分。')
    if opt['scale']!=SCALE[0] or ndig(rule['maximum'])!=ndig(platform) or deducted or record['raw']!=record['score']:
        base=normal(ndig(record['score'])+ndig(deducted))
        note=''
        if opt['scale']!=SCALE[0]:
            note='按 '+str(opt['limits'][0])+'%–'+str(opt['limits'][1])+'% '+('线性' if opt['scale']==SCALE[1] else '上下限')
            if record['raw']==0 and opt['zero']=='保留零分':note='保留零分，'
        parts.append('内容原分 '+str(record['raw'])+'/'+str(rule['maximum'])+'，'+note+'换算后 '+str(base)+'/'+str(platform)+'。')
    if deducted:parts.append('迟交扣 '+str(deducted)+' 分，计 '+str(record['score'])+'/'+str(platform)+'。')
    text=' '.join(parts)
    try:return feedback_line(text,opt['length']),None
    except ValueError as e:return text,str(e)

def _base(state,records):
    return sha([state['run'],[(r['ref'],r['score'],r['details'],r['flags']) for r in records]])[:24]

def _store(out,base):
    return out/'private/review7'/(base+'.json')

def _entry(state,records,out):
    base=_base(state,records)
    path=_store(out,base)
    edits=read_exact(path) if path.is_file() else {}
    return base,edits,sha([base,edits])[:24]

def safe_identity(text,identities):
    # Only block identifiers already known locally, plus emails and long ID sequences.
    normalized=canon(text)
    require(not any(s in normalized for s in identities),'评语可能包含姓名或学号，请核对后修改')

def private_terms(out):
    terms=set()
    for a in load(out/'private/current.json').values():
        name=str(a.get('name') or '').strip()
        for part in re.split(r'[\s（）(),，]+',name):
            if re.search(r'[\u4e00-\u9fff]',part) and len(part)>=2:terms.add(canon(part))
        uid=str(a.get('uid') or '').strip()
        if len(uid)>=5:terms.add(canon(uid))
        if name and len(name)>=3:terms.add(canon(name))
    return terms

def apply_edits(out,state,plan,manifest,records):
    if not any(i.get('teacher') for i in plan['items'].values()):return {}
    base,edits,version=_entry(state,records,out)
    active=any(i.get('teacher',{}).get('feedback') not in (None,FEED[0]) for i in plan['items'].values())
    names=private_terms(out) if active else set()
    held=[];send=local=0
    for rec,m in zip(records,manifest['rows']):
        rule=plan['items'][rec['k']];opt=rule.get('teacher')
        if not opt or rec['score'] is None:continue
        top=manifest['scope']['items'][rec['k']][1]
        review=edits.get(rec['code'],{})
        reason=[]
        if ndig(rec['score'])*100<ndig(top)*ndig(opt['low']):reason.append('低于复核线')
        if m['attempt']>1 and opt['attempt']==RULES['重交'][1]:reason.append('多次尝试')
        required=bool(reason)
        if review.get('confirmed'):reason=[]
        if review.get('hold'):reason.append('教师暂缓')
        value,issue=explain(rule,rec,top)
        if 'feedback' in review:
            value=review['feedback'];issue=None
        if value:
            try:
                value=feedback_line(value,opt['length'])
                safe_identity(value,names)
            except ValueError as exc:issue=str(exc)
        allow_omit=opt['feedback']==FEED[2] and bool(value or issue)
        omit=allow_omit and review.get('omit',False)
        mode=FEED[1] if omit else opt['feedback']
        if issue and mode==FEED[2]:reason.append('反馈待改')
        if reason:held.append(rec['code'])
        if value and not issue:
            if mode==FEED[2] and not reason:send+=1
            else:local+=1
        rec.update(feedback=value,feedback_issue=issue,feedback_mode=mode,limit=opt['length'],omit=omit,allow_omit=allow_omit,
                   hold=review.get('hold',False),confirmed=review.get('confirmed',False),
                   requires_review=required,blocked=reason)
    return dict(version=version,held_codes=held,feedback_ready=send,feedback_local=local)

def revise(out,filename):
    """Import a versioned local edit set. It cannot change scores, scope or feedback permissions."""
    from session4 import now,graded_rows
    data=read_exact(filename)
    require(type(data) is dict and set(data)=={'review','rows'} and type(data['rows']) is list and data['rows'],'没有可应用的复核修改')
    state,plan,marks=now(out);manifest=load(out/'manifest.json')
    records,_,_,summary=graded_rows(out,state,plan,marks,manifest)
    base,edits,version=_entry(state,records,out)
    require(data['review']==summary.get('version')==version,'复核修改不属于当前版本，请重新打开本批复核稿。')
    names=private_terms(out)
    by_code={r['code']:r for r in records}
    seen=set()
    for row in data['rows']:
        require(type(row) is dict and 'code' in row and set(row)<= {'code','hold','confirmed','feedback','omit'} and len(row)>1,'只可修改反馈及复核状态')
        code=row['code']
        require(type(code) is str and code not in seen and code in by_code,'复核编号无效或重复')
        seen.add(code)
        rec=by_code[code]
        require(rec.get('score') is not None and 'blocked' in rec,'不得处理已批或缺件记录')
        changes=dict(edits.get(code,{}))
        for flag in ('hold','confirmed','omit'):
            if flag in row:
                require(type(row[flag]) is bool,'复核状态必须为布尔值')
                require(flag!='omit' or rec['allow_omit'],'此份没有可改为本地的反馈')
                require(flag!='confirmed' or not row[flag] or rec['requires_review'],'没有待人工确认的异常')
                changes[flag]=row[flag]
        if 'feedback' in row:
            require(rec['feedback_mode']!=FEED[0] and (rec['feedback'] or rec['feedback_issue']),'本份未开启反馈或没有扣分')
            value=feedback_line(row['feedback'],rec['limit'])
            safe_identity(value,names)
            changes['feedback']=value
        edits[code]=changes
    write(_store(out,base),edits)
    return len(seen)

def recap(rule,records):
    """Teacher-only, criterion-level counts. No extra model reads or student identifiers."""
    if rule.get('teacher',{}).get('recap')!='按评分点':return None
    rows=[r for r in records if r['score'] is not None]
    counts=[]
    for q in rule['questions']:
        for idx,c in enumerate(q['answer']['criteria']):
            n=sum(ndig(r['details'][q['id']]['points'][idx])<ndig(c['max']) for r in rows)
            if n:counts.append({'q':q['id'],'point':c.get('label') or c['condition'][:100],'lost':n})
    counts.sort(key=lambda x:-x['lost'])
    return {'n':len(rows),'points':counts[:5]}

def local_only(out,version):
    """Withdraw all still-pending feedback without rerunning the grader or suppressing scores."""
    from session4 import now,graded_rows
    state,plan,marks=now(out)
    records,_,_,summary=graded_rows(out,state,plan,marks,load(out/'manifest.json'))
    base,edits,actual=_entry(state,records,out)
    require(actual==summary.get('version')==version,'本地稿已更新，先查看最新复核版本。')
    changed=[r['code'] for r in records if r.get('allow_omit') and not r['omit']]
    require(changed,'当前稿已经没有拟提交的反馈。')
    for code in changed:edits[code]={**edits.get(code,{}),'omit':True}
    write(_store(out,base),edits)
    return len(changed)
