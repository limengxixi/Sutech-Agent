"""Template filtering, reversible source locations and conservative question routing."""
import re, unicodedata, math, itertools
from pathlib import Path
from collections import defaultdict
from materials import IMAGES, CODE, parse, ext, load, io_path
from evidence import mask,tidy
from common4 import require,sha
from control import table,dense_xlsx,applies,channels,convey
from series import summarize

EDITION='route-4.6'
def template_text(p):
    require(ext(p.name) in ('docx','pdf','txt','md'),'模板建议用 Word、PDF 或纯文本')
    return [x.strip() for u in parse(io_path(p).read_bytes(),ext(p.name)) for x in u['t'].splitlines() if x.strip()]

PUNC=str.maketrans('（）．：，；','().:,;')
def flat(text):
    return re.sub(r'[\s\ufeff\u200b]+','',text.translate(PUNC))
def real(t):
    return bool(re.search(r'[\w一-龥]',t))
def fragments(template):
    # Short, generic phrases might be student prose. Only match boilerplate,
    # never discover an answer template by majority voting among students.
    phrases=set()
    for line in template:
        s=flat(line)
        if len(s)>=11 or len(s)>=5 and re.search(r'\(\d+分?\)|姓名|指导教师|评语|考勤|实验名称',s):
            phrases.add(s)
    return sorted(phrases,key=lambda x:(-len(x),x))

def strip_known(text,phrases,kind):
    if not text or not phrases:return text,0
    val=text.translate(PUNC)
    idx=[m.start() for m in re.finditer(r'[^\s\ufeff\u200b]',val)]
    s=''.join(val[j] for j in idx)
    spans=[]
    for phrase in phrases:
        start=0
        while True:
            pos=s.find(phrase,start)
            if pos<0:break
            start=pos+len(phrase)
            a,b=idx[pos],idx[start-1]+1
            if any(a<z and b>y for y,z in spans):continue
            # Never remove text embedded in a student's sentence.
            begin=text.rfind('\n',0,a)+1
            lead=flat(text[begin:a])
            tail=flat(text[b:].split('\n',1)[0])
            if (lead and not re.fullmatch(r'[\d一二三四五六七八九]+[.、)]?',lead)):continue
            if tail and not (kind=='report' and tail[0] in ':：' and len(phrase)<12):continue
            spans.append((begin,b))
    if not spans:return text,0
    for a,b in sorted(spans,reverse=True):
        text=text[:a]+'\n'+text[b:]
    return re.sub(r'\n{2,}','\n',text).strip(),len(spans)

def head_rules(qs):
    result={}
    for q in qs:
        for anchor in q['anchors']:
            key=flat(anchor)
            require(key not in result or result[key]==q['id'],'题号标记不能同时映射到两题')
            result[key]=q['id']
    return sorted(result.items(),key=lambda x:-len(x[0]))

def heading(line,rules):
    v=re.sub('[\ufeff\u200b]','',line).strip().translate(PUNC)
    v=re.sub(r'^(?:#{1,5}\s+|\*{1,2}\s*)','',v)
    v=re.sub(r'^(?:[一二三四五六七八九十]+、|\d+[.)])\s*(?=习题|Exercise|Problem|Question)','',v,flags=re.I)
    if len(v)>98 or not v:return None
    for anchor,qid in rules:
        prefix=r'(?:(?:习题|例题|作业题|题目|问题|题|第|Exercise|Problem|Question|Q)\s*)?'
        m=re.match(r'^('+prefix+r')'+re.escape(anchor)+r'(.*)$',v,flags=re.I)
        if not m:continue
        rest=m[2].replace('**','')
        if re.match(r'^\s*(?:&|和|与|、|,|及|and)\s*(?:习题|Exercise)?\s*\d+[.]\d+',rest,re.I):continue
        if re.match(r'^\s*(?:[.]\d|[=<>+*/×^−]|[-+]\d|±)',rest):continue
        if rest and not re.match(r'^(?:\s|[.、:）)【(]|题|问)',rest):continue
        if re.fullmatch(r'\d+',anchor) and not m[1] and not re.match(r'^[.、:）)]|题|问',rest):continue
        if not m[1] and re.fullmatch(r'\d+[.]\d+',anchor):
            if re.match(r'^[\s.\d%,eE+\-()]*\d[\s.\d%,eE+\-()]*$',rest):continue
            if not rest.strip():continue
        if re.match(r'^\s*(?:中那样|中提|所示|相同|中的|的结果|相较)',rest):continue
        return qid
    return None

def split_heads(units,qs):
    rules=head_rules(qs)
    hits=[];chunks=[];last=None
    for u in units:
        if not u.get('prose'):
            chunks.append((last,u));continue
        buf=[]
        lines=u['text'].split('\n')
        for i,line in enumerate(lines):
            q=heading(line,rules)
            if q is None and re.fullmatch(r'\d+[.]\d+',line.strip()):
                # A decimal in a matrix is not a heading. Require an exact question
                # label on its own and a natural-language start to the next section.
                after=''.join(lines[i+1:i+6]).strip()
                if re.search(r'[\u3400-\u9fff]{3}|[A-Za-z]{4}',after[:60]):
                    q=next((n for token,n in rules if token==line.strip()),None)
            if q and q!=last:
                if buf and any(x.strip() for x in buf):chunks.append((last,{**u,'text':'\n'.join(buf)}))
                buf=[];last=q;hits.append(q)
            buf.append(line)
        if buf:chunks.append((last,{**u,'text':'\n'.join(buf)}))
    return hits,chunks

def file_route(units,qs):
    """Each file must have its own unambiguous section marker, not just a filename."""
    files=defaultdict(list);ids=[q['id'] for q in qs]
    for u in units:files[u['loc'].split(':')[0]].append(u)
    table=defaultdict(list);rules=head_rules(qs)
    for arr in files.values():
        if not arr[0].get('prose') and not arr[0].get('code'):return None
        if arr[0].get('code'):
            starts=[]
            for i,u in enumerate(arr):
                for j,line in enumerate(u['text'].splitlines()):
                    if not re.match(r'^\s*(?:%+|#+|//+)',line):continue
                    q=heading(re.sub(r'^\s*(?:%+|#+|//+)\s*','',line),rules)
                    if q:starts.append((i,j,q))
            if not starts or starts[0][0]!=0 or starts[0][1]>8 or len(set(z for _,_,z in starts))!=1:return None
            table[starts[0][2]].extend(arr)
            continue
        order,chunks=split_heads(arr,qs)
        if order==ids:
            for q,u in chunks:
                if q is None and (u['loc']!=arr[0]['loc'] or len(flat(u['text']))>120):return None
                table[q or ids[0]].append(u)
        else:
            # A complete paper dedicated to just one explicitly numbered exercise.
            tags=[heading(v,rules) for u in arr for v in u['text'].splitlines()
                  if re.match(r'^\s*(?:Exercise|Problem|习题|问题)\s*\d',v,re.I)]
            tags=[q for q in tags if q]
            if len(set(tags))!=1 or not any(heading(line,rules)==tags[0] for line in arr[0]['text'].splitlines()[:9]):return None
            table[tags[0]].extend(arr)
    return {(qid,):table[qid] for qid in ids} if set(ids)==set(table) else None

def route(units,qs,override=None):
    ids=[q['id'] for q in qs]
    whole={tuple(ids):units}
    if len(ids)==1:return whole,'one'
    if override is not None:
        require(isinstance(override,dict) and set(override)==set(ids),'分题映射须覆盖该份所有题号')
        listed={loc for group in override.values() for loc in group}
        require(listed=={u['loc'] for u in units},'分题映射存在无效或遗漏的来源')
        require(all(override.values()),'空分题映射需先检查是否真的缺答')
        return {(q,):[u for u in units if u['loc'] in override[q]] for q in ids},'override'
    # Unlabelled files can support several answers. Send them only once by grouping.
    doc={x['loc'].split(':')[0] for x in units if x['loc']!='C'}
    if any(u.get('image') and ':M' in u['loc'] for u in units):
        return whole,'shared_files'
    if len(doc)>1:
        by_file=file_route(units,qs)
        return (by_file,'file_headings') if by_file else (whole,'shared_files')
    order,chunks=split_heads(units,qs)
    if order!=ids:return whole,'ambiguous'
    by=defaultdict(list)
    for q,u in chunks:
        if q is None:
            if u['loc']!=units[0]['loc'] or len(flat(u['text']))>120:return whole,'preface'
            q=ids[0]
        if u['loc']=='C':return whole,'comment'
        by[(q,)].append(u)
    if set(x for x, in by)!=set(ids):return whole,'partial'
    return dict(by),'headings'

# Optional report preview. Always retain traceable sources and all warnings.
RISK=re.compile(r'未完成|未能|未得到|没有获得|无法|错误|失败|异常|缺少|不正确|不一致|偏差较大|不稳定|发散|局限|未进行|不足之处|没能|未实现|有待|不收敛|失效|未达到|未记录|未保存|not achieved|failed|unstable|mismatch|error occurred',re.I)
RESULT=re.compile(r'实测|对比|实验结果|误差|结论|分析|实验发现|认为|可见|表明|由图|可以看出|实际|辨识|拟合|收敛|稳态|超调|变化|改进|原因|思考|[0-9.]+%|RMSE|MAE|数据记录',re.I)
VALUE=re.compile(r'(?<![\d.])[+−-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[Ee][+-]?\d+)?(?![\d.])')
def focus_units(units,budget):
    eligible=[i for i,u in enumerate(units) if u.get('prose') and u['loc'] not in ('T','C')]
    total=sum(len(units[i]['text']) for i in eligible)
    if not budget or total<=budget:return units,0
    result=[dict(x) for x in units];count=0
    root=sum(math.sqrt(len(units[i]['text'])) for i in eligible)
    for i in eligible:
        text=units[i]['text'];size=len(text)
        limit=max(72,int(budget*math.sqrt(size)/max(1,root)))
        if size<=limit:continue
        # Keep sentences intact. Short labels and captions compete on equal terms;
        # at least one complete sentence per page is always present.
        bits=[b.strip() for b in re.split(r'(?<=[。！？；])|(?<=[.!?])\s+(?=[A-Za-z])|\n+',text) if b.strip()]
        if len(bits)<2:continue
        selected={j for j,b in enumerate(bits) if RISK.search(b)}
        used=sum(len(bits[j]) for j in selected)
        def score(j):
            b=bits[j]
            return (bool(RESULT.search(b))*5+bool(re.search(r'\d\.\d|[0-9] *%|\d+ *[sS]\b|rpm',b))*3+
                    int(len(b)>12)*2+(j==len(bits)-1)+(j==0)-int(len(b)>limit),-j)
        for j in sorted(range(len(bits)),key=score,reverse=True):
            if j in selected:continue
            if used+len(bits[j])>limit and selected:continue
            used+=len(bits[j]);selected.add(j)
        if len(selected)==len(bits):continue
        before=-1;out=''
        for j in sorted(selected):
            out+=(' … ' if j>before+1 else '\n' if before>=0 else '')+bits[j]
            before=j
        if before+1<len(bits):out+=' …'
        # Keep a locator for distinct omitted values, per page. They have no context
        # on their own and are never used as proof of an answer.
        present=set(VALUE.findall(out))
        extra=list(dict.fromkeys(v for v in VALUE.findall(text) if v not in present))
        if extra:out+='\n〔原页查值 '+' '.join(extra)+'〕'
        if len(out)>=len(text):continue
        result[i].update(text=out,partial=True)
        count+=len(text)-len(out)
    return result,count

def clean_final(units):
    result=[]
    # Only remove duplicate blocks from the same submission. Preserve each source address.
    prev={}
    for u in units:
        value=u['text']
        if u.get('prose'):value=tidy(value)
        value=value.strip('\n')
        if not value.strip() and not u.get('image') and u.get('folds'):
            value='仅模板'
        if len(value)>140 and value in prev:
            value='同本份 '+prev[value]+' 文本'
        else:prev[value]=u['loc']
        result.append({**u,'text':value})
    return result

def build_units(out,card,a,rule,phrases):
    clean=mask(a);units=[];stats=[];problems=[]
    def push(loc,text,view='',prose=False,folds=0,**kw):
        units.append(dict(loc=loc,text=text,image=view,prose=prose,folds=folds,**kw))
    if card['text']:push('T',card['text'],prose=True)
    if card['comment']:push('C',card['comment'])
    for f,token in zip(card['files'],a['files']):
        kind=f['kind'];fid=f['id']
        meta=load(out/'private'/'parsed'/(token+'.json'))
        raw=meta['units']
        if meta['error']:problems.append(fid+' '+meta['error'])
        if not raw:
            push(fid,'需核对原件')
            continue
        if kind in ('log','txt','dat','csv','tsv','xlsx'):
            tables=list(table(raw,kind))
            values=[]
            for t in tables:
                for cfg in rule['signals']:
                    if not applies(cfg,card['ref'],fid,t):continue
                    info=dict(file=fid,sheet=t['label'],label=cfg.get('label','测量'),columns=cfg)
                    try:
                        info['results']=channels(t,cfg)
                        values.append(info['label']+' '+t['label']+' '+convey(info['results']))
                    except (ValueError,TypeError,KeyError,OverflowError) as exc:
                        info['issue']=str(exc);values.append('指标待查 '+str(exc))
                    stats.append(info)
            if kind=='xlsx':
                parts=[dense_xlsx(t) for t in tables]
                if parts and all(parts) and {t['label'] for t in tables}=={u['p'].split('.')[0] for u in raw}:
                    push(fid,clean('\n'.join(parts+values)),table=True)
                    continue
            elif f.get('summary'):
                push(fid,clean('\n'.join([f['summary']]+values)),table=True)
                continue
            if values:push(fid,clean('\n'.join(values)),table=True)
        prose=kind in ('pdf','docx','md','txt')
        for um,rawu in zip(f['units'],raw):
            loc=fid+':'+um['p']
            if prose:
                value,n=strip_known(rawu['t'],phrases,rule['kind'])
                push(loc,clean(value),um['v'],True,n)
            else:
                push(loc,um['t'],um['v'],code=kind in CODE)
    return units,stats,problems

def prepare(out,card,a,rule,phrases):
    units,metrics,issues=build_units(out,card,a,rule,phrases)
    ref=card['ref']; groups,mode=route(units,rule['questions'],rule['routes'].get(ref))
    blocks=[];trim=0
    for qs,part in groups.items():
        full=clean_final(part);preview,saved=focus_units(full,rule['focus'])
        trim+=saved
        blocks.append(dict(ids=list(qs),units=preview,full=full if saved else None))
    all_held=list(dict.fromkeys(card['flags']+issues))
    if not any(real(x['text']) or x['image'] for x in units):all_held.append('empty_or_template')
    return {'ref':ref,'groups':blocks,'mode':mode,'metrics':metrics,'flags':all_held,
            'folds':sum(u.get('folds',0) for u in units),'trim':trim,
            'units':len(units),'visual':sum(bool(x['image']) for x in units),
            'visual_only':not any(real(x['text']) for x in units) and any(x['image'] for x in units)}
