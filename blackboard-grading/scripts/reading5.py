"""Evidence selection. The source stays local and intact. This module never awards points."""
from __future__ import annotations
from collections import defaultdict, Counter
from functools import lru_cache
from itertools import chain
import math,re
from common4 import require,word,sha
from packets import LABEL,group_text
from extract4 import RISK,RESULT

VERSION='5.0.8'
MODES=('calculation','derivation','linked','simulation','discussion','report','full')
HINTS={
 'calculation':'核对所用条件、运算和带单位的结果。',
 'derivation':'找起点、关键变换、成立条件和结论。',
 'linked':'比对前题结果与本题起点，保留独立步骤分。',
 'simulation':'核对实际输入和噪声、关键更新式的符号及维数。结合运行证据判断输出是否支持结论，区分预期与实测。',
 'discussion':'按对象和目标、原因、后果查证。',
 'report':'先核对题目要求的对象，扩展对象不额外设为必做。按工况核对图表与文字中的方向、单位、参数和结果，区分计划与实测，重复内容不加分。',
 'full':'逐项核对原文。'}
EXTRA={
 'calculation':['单位|代入|计算|解得|答案|结果|value|result|answer'],
 'derivation':['条件|前提|若|假设|assume|provided','等价|因此|代入|推得|可得|收敛|定理|implies|hence'],
 'linked':['前一|上题|代入|接上|沿用|根据|previous|substitut','所以|结果|得到|因此|hence|thus'],
 'simulation':['工况|条件|参数|输入|对象|model|plant|setup','结构|方法|迭代|算法|递推|method|algorithm|update','仿真|响应|跟踪|误差|对比|result|error|simulation|rmse'],
 'discussion':['目标|对象|输入|输出|objective|system|purpose','工况|变化|原因|固定|影响|fixed|variation|because','难点|后果|影响|导致|限制|风险|difficult|challenge|limit|effect'],
 'report':['操作|记录|设置|步骤|测试|采样|setting|experiment|test','结果|数据|图|表|误差|峰值|result|error|table','分析|讨论|原因|发现|异常|结果表明|comparison|conclusion|discussion',
           r'接线|连接|步骤|如图|图\s*[0-9]+|wiring|connection|procedure',r'单位|图例|横轴|纵轴|[0-9]\s*(?:ms|s|v|rpm|hz|rad/s|%|秒|伏|转/分)\b']}
PARAMS=[
 (r'噪声|方差|noise|variance|sigma|σ',r'noise|sigma|randn|var[_a-z0-9]*\s*=|σ|方差|标准差|白噪声|噪声强度'),
 (r'遗忘|权重|加权|forget|lambda|β|λ',r'遗忘|lambda|forget|beta|weight|β|λ'),
 (r'方波|幅值|周期|square|period',r'方波|幅值|周期|period|amplitude|square'),
 (r'延迟|时延|预测|delay|horizon',r'延迟|时延|时域|步长|delay|horizon'),
 (r'采样|sampling|sample',r'采样|sampling|ts\s*=|sample'),
 (r'参考|reference|极点',r'参考|ref|极点|pole|\b[ABG]_?m\s*='),
 (r'序列|PRBS|sequence',r'序列|PRBS|idinput|mseq|阶数')]
ALERT=re.compile(r'忽略|不适用|不成立|条件是|不满足|不保证|局限|假设|不能|只在|仅在|不准确|错误|修正|但是|矛盾|简化|不足|however|unless|assum|fail|mismatch|limitation|unstable',re.I)
END=re.compile(r'结果|误差|因此|结论|解得|所以|最终|因此|RMSE|MAE|[0-9]%|result|conclusion|hence|answer|[+-]?\d+\.\d{2,}',re.I)
HEADER=re.compile(r'^\s*(?:(?:习题|问题|第|题目|题|exercise|problem|question|Q)\s*)?[(（]?(?:\d{1,2}(?:\.\d{1,2})?|[一二三四五六七八九十])[.、):：）\s题问]',re.I)
def strings(v,cap=24):
    require(type(v) is list and len(v)<=cap and all(isinstance(s,str) and 1<=len(s.strip())<=60 for s in v),'阅读词组使用不超过 60 字的短语列表')
    return list(dict.fromkeys(s.strip() for s in v))
def validate(v,criteria):
    require(type(v) is dict and set(v)<={'mode','evidence','parameters','risk','ratio'},'reading 字段不正确')
    out={}
    if 'mode' in v:
        require(v['mode'] in MODES,'阅读类型未识别')
        out['mode']=v['mode']
    if 'ratio' in v:
        require(type(v['ratio']) in (int,float) and .2<=v['ratio']<=1,'阅读比例范围 0.2~1')
        out['ratio']=v['ratio']
    for key in ('parameters','risk'):
        if key in v:out[key]=strings(v[key])
    if 'evidence' in v:
        hits=v['evidence']
        require(type(hits) is dict and set(hits)<={c['id'] for c in criteria},'阅读词须对应本题得分点')
        out['evidence']={k:strings(s) for k,s in hits.items()}
    return out

def infer(q,kind):
    source=q['source'];ans=q['answer']
    guide=validate(ans.get('reading',{}),ans['criteria'])
    p=source['prompt']+' '+source.get('method','')
    if kind=='report':mode='report'
    elif source.get('prerequisites'):mode='linked'
    elif re.search('仿真|实验|模拟|程序|代码|MATLAB|python|simulate|implement|simulation|递推|RLS|牛顿法|估计参数',p,re.I):mode='simulation'
    elif re.search('证明|推导|推证|证得|导出|derive|prove',p,re.I):mode='derivation'
    elif re.search('解释|讨论|举例|分析原因|讨论|discuss|explain|essay',p,re.I):mode='discussion'
    else:mode='calculation'
    mode=guide.get('mode',mode)
    data={}
    for c in ans['criteria']:
        words=guide.get('evidence',{}).get(c['id'])
        if not words:
            seq=re.findall(r'[a-zA-Z][a-zA-Z_]{2,}|[\u3400-\u9fff]{2,}',c['condition'])
            words=[]
            for v in seq:
                if len(v)<=6 or v.isascii():words.append(v)
                else:words.extend(v[i:i+2] for i in range(len(v)-1) if v[i:i+2] in p+ans['solution'])
            words=list(dict.fromkeys(w for w in words if len(w)<=60 and w.lower() not in ('the','and','with','方法','正确','给出','说明','进行','不同','the','问题')))[:14]
        data[c['id']]=words
    return dict(mode=mode,evidence=data,parameters=list(dict.fromkeys(guide.get('parameters',[])+
                [k for k in source.get('params',{}) if 1<=len(k)<=32]))[:32],
                risk=guide.get('risk',[]),ratio=guide.get('ratio'),hint=HINTS[mode],
                param_ids=[j for j,(s,_) in enumerate(PARAMS) if re.search(s,p,re.I)])
def plans(plan):
    return {k:{q['id']:infer(q,a['kind']) for q in a['questions']} for k,a in plan['items'].items()}

@lru_cache(maxsize=2048)
def regex(pattern):return re.compile(pattern,re.I)
def literal(seq):
    return regex('|'.join(re.escape(x) for x in seq if x)) if any(seq) else None

def patterns(specs):
    groups=[];params=[];risks=[]
    for v in specs:
        groups.extend(regex(e) for e in EXTRA.get(v['mode'],[]))
        groups.extend(literal(s) for s in v['evidence'].values() if s)
        if v['parameters']:params.append(literal(v['parameters']))
        params.extend(regex(PARAMS[i][1]) for i in v['param_ids'])
        risks+=v['risk']
    return list(dict.fromkeys(groups)),list(dict.fromkeys(params)),literal(risks)

def partition(units,meter,target=108):
    """Lossless chunks with a source-unit index. No repeated encoding of a long suffix."""
    parts=[]
    for j,u in enumerate(units):
        value=u['text']
        if not value:continue
        # Limit the amount fed to a tokenizer at once for very long source lines.
        pieces=re.split(r'(?<=\n)|(?<=[。！？；])|(?<=[.!?])(?=\s+[A-Z])',value)
        buf=[];cost=0
        for chunk in pieces:
            if not chunk:continue
            pos=0
            while pos<len(chunk):
                piece=chunk[pos:pos+target*5];size=meter.size(piece)
                if size>target*1.32:
                    end=max(1,int(len(piece)*target/size))
                    for sep in (' ','，',','):
                        n=piece.rfind(sep,end//2,end)
                        if n>=0:end=n+1;break
                    piece=piece[:end];size=meter.size(piece)
                pos+=len(piece)
                if buf and size+cost>target*1.32:
                    parts.append((j,''.join(buf),cost));buf=[];cost=0
                buf.append(piece);cost+=size
        if buf:parts.append((j,''.join(buf),cost))
    return parts

def parameter_spans(units,params,kept,cap,meter):
    if not params or cap<=0:return []
    candidates=[];seen=set()
    for j,u in enumerate(units):
        for line in u['text'].splitlines():
            s=' '.join(line.split())
            if not s or s in seen or not re.search(r'\d',s):continue
            seen.add(s)
            if s in kept.get(j,''):continue
            for i,p in enumerate(params):
                m=p.search(s)
                if not m:continue
                a=max(0,m.start()-32);b=min(len(s),m.end()+68)
                fragment=s[a:b]
                if not re.search(r'\d',fragment) or fragment in kept.get(j,''):continue
                w=3*bool(re.search('(?<![=<>])=(?!=)',fragment))+int(bool(re.search(r'\d\.\d',fragment)))
                candidates.append((i,-w,len(candidates),j,('…' if a else '')+fragment+('…' if b<len(s) else '')))
                break
    grouped=defaultdict(list)
    for i,w,idx,j,s in sorted(candidates):grouped[i].append((j,s))
    rows=[];t=0
    for i in range(2):
        for pool in grouped.values():
            if len(pool)<=i:continue
            j,s=pool[i]
            n=meter.size(s)+3
            if t+n<=cap:rows.append((j,s));t+=n
    return rows
def select(parts,units,specs,allowance,is_lab=False):
    n=len(parts);groups,params,risk=patterns(specs)
    simulation=any(s['mode']=='simulation' for s in specs)
    chosen=set();covered=set();tags=[];gain=[];small=defaultdict(list)
    for i,(j,s,cost) in enumerate(parts):
        u=units[j];hits={k for k,g in enumerate(groups) if g.search(s)}
        tags.append(hits)
        warning=bool(RISK.search(s) or ALERT.search(s) or (risk and risk.search(s)))
        result=bool(RESULT.search(s) or END.search(s))
        weight=1.65*warning+1.45*result+.6*min(5,len(hits))+int(HEADER.search(s) is not None)
        if re.search(r'(?:固定|fixed|工况|因而|使得|导致|therefore|overshoot|because|影响|约束|限制|非线性)',s,re.I):weight+=.75
        if re.search(r'参考文献|references|doi\.org|bibliography',s,re.I):weight-=2
        if is_lab:
            # Direct observations and caption-to-result links matter more than copied setup.
            weight+=1.4*bool(re.search(r'\d+\.\d+|\d+\s*(?:ms|s|v|rpm|hz|rad/s|秒|伏|转/分)\b',s,re.I))
            weight+=.8*bool(re.search(r'不同|相比|(?:图|表)\s*\d+.*(?:增大|减小|升高|下降|可见|导致|曲线)|误差来源|改进',s))
            weight+=1.0*bool(re.search(r'(?:升|降)速|同方向|相同初值|未同步|不具可比性|仅记录|控制变量|对照组|基准组',s))
        elif simulation:
            # Preserve array operations and excitation setup even in an otherwise repetitive listing.
            weight+=1.7*bool(re.search(r"(?i)transpose\b|reshape\b|\.T\b|(?:\)|\])\s*\.?'|[\\@]\s*[\w(]|np\.linalg|pinv\s*\(",s))
            weight+=1.5*bool(re.search(r'(?i)zeros\s*\([^)]*,\s*1\)|feedback_bit|randint\b|M[_-]?seq|[+\-]\s*1\s*;\s*%|序列幅值',s))
        gain.append(weight)
        small[j].append(i)
        if u.get('table') or u['loc']=='C' or '数值表 ' in s or (risk and risk.search(s)):chosen.add(i)
    # Cover start and conclusion, visible question boundaries, unresolved warnings and tables.
    actual=[i for i,(j,s,_) in enumerate(parts) if re.search(r'[\w一-龥]',s) and not re.fullmatch(r'\s*<.*>\s*',s)]
    if actual:
        chosen.add(actual[0])
        chosen.add(next((i for i in reversed(actual) if not re.search(r'参考文献|references|bibliography|doi\.org',parts[i][1],re.I)),actual[-1]))
    if len(specs)>1:
        for j,seq in small.items():
            chosen.add(max(seq,key=lambda i:gain[i]))
        chosen.update(i for i,(_,s,_) in enumerate(parts) if HEADER.search(s))
    if is_lab:
        for j,seq in small.items():
            for i in seq:
                if RISK.search(parts[i][1]):chosen.add(i)
    used=sum(parts[i][2] for i in chosen)
    covered.update(chain.from_iterable(tags[i] for i in chosen))
    seen={parts[i][0] for i in chosen}
    remaining=set(range(n))-chosen
    # Greedy extra coverage first, then a single ranking pass for long files.
    def score(i):
        j,s,cost=parts[i]
        near=1.0 if i-1 in chosen or i+1 in chosen else 0.0
        return ((5*len(tags[i]-covered)+gain[i]+(1.2 if j not in seen else 0)-near)/
                max(50,cost)**.30,-i)
    for _ in range(min(len(groups),32)):
        if used>=allowance:break
        pool=[i for i in remaining if tags[i]-covered and parts[i][2]+used<=allowance]
        if not pool:break
        best=max(pool,key=score)
        remaining.remove(best);chosen.add(best);covered.update(tags[best])
        seen.add(parts[best][0]);used+=parts[best][2]
    for i in sorted(remaining,key=score,reverse=True):
        if used+parts[i][2]<=allowance:
            chosen.add(i);used+=parts[i][2]
    return chosen,params

def display(units,parts,selected,extras=(),show_images=True):
    content=defaultdict(list);last=-2
    for i,(j,s,cost) in enumerate(parts):
        if i not in selected:continue
        if i>0 and i!=last+1 and parts[i-1][0]==j and not content[j]:content[j].append(' … ')
        content[j].append(s)
        if i+1<len(parts) and parts[i+1][0]==j and i+1 not in selected:content[j].append(' … ')
        last=i
    for j,s in extras:content[j].append('\n↳ '+s)
    rows=[]
    for i,u in enumerate(units):
        v=''.join(content[i]).strip()
        if v or (u['image'] and show_images):rows.append(dict(loc=u['loc'],text=v,image=u['image'] if show_images else ''))
    return rows

def select_text(g,code,guide,meter,ratio=.45,keep_full=False,report=False,threshold=650):
    specs=[guide[q] for q in g['ids']]
    units=g.get('full') or g['units']
    full=group_text(code,g,True);original=meter.size(full)
    pct=max(v['ratio'] or ratio for v in specs)
    if report and g.get('full') and not any(v['ratio'] for v in specs):
        # A teacher's report preview is a budget. Rank the complete source once.
        pct=min(pct,.91*meter.size(group_text(code,g))/max(1,original))
    elif report and not g.get('full') and not any(v['ratio'] for v in specs):
        pct=max(pct,.60)
    if len(specs)>1:pct=max(.60,pct)
    exact=keep_full or any(s['mode']=='full' for s in specs) or pct>=1 or original<=threshold
    # Preserve short answers. On large files split at natural text boundaries.
    parts=partition(units,meter) if not exact else [(i,u['text'],0) for i,u in enumerate(units) if u['text']]
    extras=[];selected=set(range(len(parts)))
    if not exact and len(parts)>=3:
        selected,params=select(parts,units,specs,round(original*pct),report)
        kept=defaultdict(str)
        for i in sorted(selected):kept[parts[i][0]]+=parts[i][1]
        extras=parameter_spans(units,params,kept,150 if len(specs)==1 else 230,meter)
    visible=display(units,parts,selected,extras)
    if len(selected)==len(parts):text=full
    else:text=group_text(code,{'units':visible}).replace('#'+code+'\n','#'+code+' 选段\n',1)
    if meter.size(text)>=original or not selected:
        text=full;selected=set(range(len(parts)));visible=units;extras=[]
    return dict(text=text,seen=sorted(selected),count=len(parts),parts=parts,units=units,
           size=meter.size(text),original=original,extra=len(extras),partial=len(selected)<len(parts),
           loc=list(dict.fromkeys(u['loc'] for u in units)),
           shown=list(dict.fromkeys(u['loc'] for u in visible if u['text'].strip())))
def diagnostic_order(parts,wanted,note):
    """Score only unseen fragments; query terms come from the actual evidence gap."""
    note=re.split(r'需(?:核查|核对|读|看|补|确认|查)|待核|核实|missing|verify|check',note,flags=re.I)[-1]
    def words(text):
        terms=re.findall(r'[a-zA-Z_][\w.-]{1,24}|[+\-−]?\d+\.\d+|[\u3400-\u9fff]+',text.lower())
        return set(t for w in terms for t in
             ([w[j:j+2] for j in range(len(w)-1)] if '\u3400'<=w[0]<='\u9fff' else [w]))
    targets=words(note)
    tags={i:targets & words(parts[i][1]) for i in wanted}
    df=Counter(t for v in tags.values() for t in v)
    out=[];pool=set(wanted);covered=set();seen=set()
    while pool and len(out)<14:
        def value(i):
            j,s,n=parts[i]
            found=sum((2.7 if t not in covered else .6)/math.sqrt(df[t]) for t in tags[i])
            bonus=bool(END.search(s))*.7+bool(RISK.search(s))*.95+.5*(j not in seen)+.4*bool(re.search(r'=|\d\.\d',s))
            return (found+bonus)/max(n,50)**.22,-i
        item=max(pool,key=value);out.append(item);pool.remove(item)
        covered.update(tags[item]);seen.add(parts[item][0])
    return out+sorted(pool)

def delta(doc,previous,loc=None,term='',mode='rest',limit=None,note=''):
    # "rest" and "find" never resend a previously transmitted text chunk.
    parts=doc['parts'];units=doc['units']
    unshown=set(range(len(parts)))-set(previous)
    if mode=='full':wanted=set(range(len(parts)))
    elif mode=='find':
        needle=word(term).casefold();hits={i for i,(j,s,_) in enumerate(parts) if needle in s.casefold()}
        wanted=unshown & {n for i in hits for n in (i-1,i,i+1)}
    else:wanted=unshown
    if loc and loc!='*':wanted={i for i in wanted if units[parts[i][0]]['loc']==loc}
    if limit is not None:
        size=0;pick=set()
        order=diagnostic_order(parts,wanted,note) if note and mode=='rest' and loc=='*' else sorted(wanted)
        for i in order:
            if pick and size+parts[i][2]>limit:continue
            pick.add(i);size+=parts[i][2]
        wanted=pick
    return display(units,parts,wanted,show_images=False),sorted(wanted)
