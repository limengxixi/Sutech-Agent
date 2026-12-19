"""Static time-series readers. No code or workbook formula is evaluated."""
import csv, math, statistics as st, re
from collections import Counter
from common4 import require
from series import fmt, stats

def vector(values):
    try:nums=[float(s) for s in values]
    except (ValueError,TypeError):return None
    return nums if len(nums)>=2 and all(math.isfinite(x) and abs(x)<1e70 for x in nums) else None

def table(units,kind):
    """Return row locations as well as columns. Never drop a malformed data row."""
    if kind=='xlsx':
        groups={}
        for u in units:
            if 'rows' not in u:return
            groups.setdefault(u['p'].split('.')[0],[]).extend(u['rows'])
        for sheet,grid in groups.items():
            if len(grid)<3:continue
            header=grid[0][1]
            keys=list(header)
            if len(keys)<2:continue
            rawheader=[header[k][0] for k in keys]
            numeric=vector(rawheader) is not None
            data=grid if numeric else grid[1:]
            names=keys if numeric else rawheader
            vals=[];lines=[];extra=[];formula_samples={};bad=[]
            for rid,cols in data:
                v=vector([cols.get(k,('',))[0] for k in keys])
                if not v:bad.append(rid);continue
                vals.append(v);lines.append(rid)
                for k,(val,form) in cols.items():
                    if k not in header:extra.append([k+str(rid),val,form])
                    if form:formula_samples.setdefault(k,[]).append([rid,form])
            if vals or bad:yield dict(label=sheet,header=names,lines=lines,values=vals,error=bad,
                additional=extra,formulas=formula_samples,aux=[],keys=keys)
        return
    if kind not in ('txt','log','csv','tsv','dat'):return
    lines='\n'.join(x['t'] for x in units).split('\n')
    start=next((i for i,s in enumerate(lines) if s.strip()),None)
    if start is None:return
    sample=next((s.strip(' \t') for s in lines[start:] if vector(re.split(r'[,;\t ]+',s.strip()))),lines[start])
    delim=next((d for d in ('\t',',',';') if d in sample),None)
    def split(text):
        text=text.strip(' \r\n')
        if delim=='\t':text=text.rstrip('\t')
        return [s.strip() for s in next(csv.reader([text],delimiter=delim))] if delim else text.split()
    rows=[(i+1,split(s)) for i,s in enumerate(lines) if s.strip()]
    vals=[];ids=[];err=[];first=None;head=[];aux=[]
    def looks_like_data(row):
        if len(row)<2:return False
        if all(not x.strip() for x in row):return True
        for x in row:
            try:float(x)
            except (ValueError,TypeError):continue
            return True
        return False
    for i,row in rows:
        v=vector(row)
        if v is not None and first is None:first=len(v)
        if v and len(v)==first:
            vals.append(v);ids.append(i)
        elif first is None and not looks_like_data(row):
            head=row;aux.append((i,lines[i-1]))
        else:
            err.append(i)
    if len(vals)>=2 or err and (first or len(head)>=2):
        if first and len(head)!=first:
            if len(head)>=2:err=sorted(set(err+ids))
            else:head=['#'+str(i+1) for i in range(first)]
        yield dict(label='L',header=head,lines=ids,values=vals,error=err,aux=aux)

def dense_xlsx(t):
    """Use only when a whole rectangular sheet is numeric with no missing rows."""
    a=t['values'];ln=t['lines']
    if len(a)<100 or t['error'] or ln[-1]-ln[0]+1!=len(a) or len(a[0])>24:return None
    additional=t['additional']
    if len(additional)>8:
        # A common time offset column is often repeated to the bottom of the sheet.
        constant=additional[0][1]
        col=re.sub(r'\d+$','',additional[0][0])
        if len(additional)!=len(ln) or any(
            cell!=col+str(rid) or val!=constant or form for (cell,val,form),rid in zip(additional,ln)):return None
        additional=[(additional[0][0]+'…'+additional[-1][0],constant,None)]
    out=[t['label']+' 数值表 '+', '.join(k+'='+h for k,h in zip(t['keys'],t['header'])),stats(ln[0],a).replace('@L','@行').replace('[L','[行')]
    for col,items in t['formulas'].items():
        example=[];templates=set()
        for r,f in items:
            text=re.sub(r'(?<![A-Z\d])([A-Z]{1,3})'+str(r)+r'(?!\d)',r'\1#',f)
            if text not in templates:
                example.append(col+str(r)+'='+f);templates.add(text)
            if len(example)>5:return None
        out.append('公式缓存 '+str(len(items))+' 个，未计算。示例 '+' / '.join(example))
    for cell,v,form in additional:out.append(cell+' '+v+(' 公式 '+form if form else ''))
    return '\n'.join(out)

def choose(h,k):
    if type(k) is int and 1<=k<=len(h):return k-1
    require(isinstance(k,str) and h.count(k)==1,'列名缺失或重名，改用从 1 开始的列号')
    return h.index(k)

def channels(t,cfg):
    """The mapping is explicit. Repeated generic headers are never interpreted as signals."""
    require(not t['error'],'缺测或非数值行 '+','.join(map(str,t['error'][:8]))+(' 等' if len(t['error'])>8 else ''))
    require(len(t['values'])>=2,'时序过短')
    header=t['header'];data=t['values'];loc=t['lines']
    need=['time','output']
    require(('reference' in cfg) != ('constant' in cfg),'请指定参考列或常值设定')
    if 'reference' in cfg:need.append('reference')
    if 'input' in cfg:need.append('input')
    idx={k:choose(header,cfg[k]) for k in need}
    require(len(set(idx.values()))==len(idx),'同一列不能承担多个物理量')
    t0=cfg.get('start');t1=cfg.get('end')
    rows=[(n,a) for n,a in zip(loc,data) if (t0 is None or a[idx['time']]>=t0) and (t1 is None or a[idx['time']]<=t1)]
    require(len(rows)>=2,'分析区间样本不足')
    nn=[r[0] for r in rows]
    get=lambda k:[a[idx[k]] for _,a in rows]
    tt=get('time');y=get('output')
    r=get('reference') if 'reference' in idx else [float(cfg['constant'])]*len(y)
    require(all(math.isfinite(x) and abs(x)<1e70 for x in r),'参考值无效')
    dt=[b-a for a,b in zip(tt,tt[1:])]
    require(min(dt)>0,'时间戳未严格递增')
    n=len(tt);median=st.median(dt)
    gaps=[nn[i+1] for i,h in enumerate(dt) if h>cfg.get('gap_factor',3)*median]
    e=[a-b for a,b in zip(y,r)]
    peak=max(range(n),key=lambda i:abs(e[i]))
    tail=cfg.get('tail',max(1,math.ceil(n*.1)))
    require(type(tail) is int and 1<=tail<=n,'尾窗长度应在所选区间内')
    def integrate(z):return math.fsum(d*(a+b)*.5 for d,a,b in zip(dt,z,z[1:]))
    res={'n':n,'lines':[nn[0],nn[-1]],'time':[tt[0],tt[-1]],'dt':median,
        'gaps':gaps[:8],'gap_count':len(gaps),
        'rmse':math.sqrt(st.fmean(v*v for v in e)),'mae':st.fmean(map(abs,e)),
        'peak_abs':abs(e[peak]),'peak_line':nn[peak],'tail_n':tail,'tail_bias':st.fmean(e[-tail:]),
        'tail_mae':st.fmean(map(abs,e[-tail:])),'time_unit':str(cfg.get('time_unit','原表时间单位'))}
    if not gaps:
        res['iae']=integrate([abs(v) for v in e]);res['ise']=integrate([v*v for v in e])
    if 'input' in idx:
        u=get('input')
        res.update(input_min=min(u),input_max=max(u),input_rms=math.sqrt(st.fmean(x*x for x in u)))
        if not gaps:res['input_squared_integral']=integrate([x*x for x in u])
    # For a staircase consider each actual interval separately. Never report a
    # transient for a ramp, a constant series without its prior value, or a step
    # whose record ends too soon to support the chosen dwell.
    eps=float(cfg.get('level_tolerance',0))
    require(math.isfinite(eps) and eps>=0,'平台容差非法')
    edges=[0]
    for i in range(1,n):
        if abs(r[i]-r[edges[-1]])>eps:edges.append(i)
    dwell=cfg.get('min_samples',5)
    rate=float(cfg.get('band',.02))
    require(type(dwell) is int and dwell>0 and 0<rate<1,'窗口或误差带无效')
    if cfg.get('mode')=='fit':res['step_note']='拟合残差，不作阶跃解释'
    elif gaps:res['step_note']='记录有采样间断'
    elif len(edges)>1 and 'prior' in cfg:res['step_note']='外加初值仅用于常值设定'
    elif len(edges)==1 and 'prior' not in cfg:res['step_note']='常值，缺少阶跃前的设定'
    elif len(edges)>40 or (len(edges)>1 and any(b-a<dwell for a,b in zip(edges,edges[1:]))):
        res['step_note']='参考非分段常值或平台过短'
    else:
        parts=[]
        for j,i in enumerate(edges):
            if j==0 and 'prior' not in cfg:continue
            old=float(cfg['prior']) if j==0 else r[edges[j-1]]
            end=edges[j+1] if j+1<len(edges) else n
            amp=r[i]-old
            require(math.isfinite(amp) and abs(amp)<1e70,'阶跃设置非法')
            if abs(amp)<=eps:continue
            if end-i<dwell:
                parts.append({'line':nn[i],'note':'样本不足'});continue
            sign=1 if amp>0 else -1
            mx=max(range(i,end),key=lambda k:sign*(y[k]-r[i]))
            tol=rate*abs(amp)
            # Compare the measured value with the closed band. Subtracting a
            # nonzero target first can turn a boundary hit (1.02) into a miss.
            lo,hi=r[i]-tol,r[i]+tol
            after=max([k+1 for k in range(i,end) if not lo<=y[k]<=hi]+[i])
            part={'line':nn[i],'end_line':nn[end-1],'old':old,'new':r[i],
                  'overshoot_pct':max(0.,sign*(y[mx]-r[i])/abs(amp)*100),'peak_line':nn[mx],
                  'settling':tt[after]-tt[i] if end-after>=dwell else None,'band':tol}
            parts.append(part)
        res['steps']=parts
    return res

def convey(r):
    text='y−r 样本 RMSE %s，MAE %s，最大绝对误差 %s@行%d，末%d点均差 %s，时间 %s 至 %s（%s）'%(
         fmt(r['rmse']),fmt(r['mae']),fmt(r['peak_abs']),r['peak_line'],r['tail_n'],fmt(r['tail_bias']),
         fmt(r['time'][0]),fmt(r['time'][-1]),r['time_unit'])
    if r['gap_count']:text+='，间断 %d 处'%r['gap_count']
    if 'iae' in r:text+='，IAE '+fmt(r['iae'])+'，ISE '+fmt(r['ise'])
    if 'input_rms' in r:text+='，输入 RMS '+fmt(r['input_rms'])
    steps=r.get('steps',[])
    for stp in steps[:4]:
        text+='\n行'+str(stp['line'])+' '
        if 'note' in stp:text+=stp['note'];continue
        text+='%s→%s，方向超调 %s%%，进入并保持在 ±%s 内的观测时间 %s'%(
            fmt(stp['old']),fmt(stp['new']),fmt(stp['overshoot_pct']),fmt(stp['band']),
            fmt(stp['settling']) if stp['settling'] is not None else '未观察到')
    if len(steps)>4:text+='\n其余 %d 段详见指标文件'%(len(steps)-4)
    return text

def applies(cfg,ref,fid,t):
    if cfg.get('ref') and cfg['ref']!=ref:return False
    if cfg.get('file') and cfg['file']!=fid:return False
    if cfg.get('sheet') and cfg['sheet']!=t['label']:return False
    if 'headers' in cfg:return t['header']==cfg['headers']
    return cfg.get('ref')==ref and cfg.get('file')==fid

def inventory(out,k=None):
    """Collect unique observed table shapes before reviewing. Suggest explicit headings only."""
    from materials import load
    from evidence import mask
    from common4 import sha
    active=load(out/'private/current.json')
    profiles={}
    labels={'time':{'t','time','s','time(s)','时间','时间(s)','时间/秒','时间（秒）'},
            'output':{'y','output','输出','实际输出','实测值'},
            'reference':{'r','ref','reference','setpoint','设定值','参考值','参考信号','期望输出'},
            'input':{'u','input','输入','控制输入','实际输入'}}
    for idx,row in enumerate(load(out/'manifest.json')['rows'],1):
        if k and row['k']!=k:continue
        ref=row['ref'];rec=active[ref]
        for n,x in enumerate(rec['files'],1):
            kind=x.split('.')[-1]
            if kind not in ('log','txt','dat','csv','tsv','xlsx'):continue
            units=load(out/'private/parsed'/(x+'.json'))['units']
            for t in table(units,kind):
                labels_visible=[mask(rec)(s) for s in t['header']]
                key=sha([row['k'],labels_visible,t['label']])
                if key not in profiles:
                    cfg={'headers':labels_visible}
                    for target,allowed in labels.items():
                        ids=[i+1 for i,h in enumerate(labels_visible) if h.lower() in allowed]
                        if len(ids)==1:cfg[target]=ids[0]
                    if kind=='xlsx':cfg['sheet']=t['label']
                    profiles[key]={'item':row['k'],'suggestion':cfg,'ready_for_review':
                        {'time','reference','output'}<=set(cfg) and labels_visible==t['header'],'files':[]}
                profiles[key]['files'].append([idx,'F'+str(n),len(t['values']),len(t['error'])])
    return list(profiles.values())
