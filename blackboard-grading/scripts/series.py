"""Loss-aware summaries for long runs of purely numerical telemetry."""
import re, math, statistics as st

def fmt(n):return format(n,'.8g')
def number_row(line):
    pieces=re.split(r'[\t ,;]+',line.strip())
    if len(pieces)<2 or len(pieces)>32:return None
    if any(x in line for x in ('\t\t',',,',';;')):return None
    try:v=[float(x) for x in pieces]
    except ValueError:return None
    return v if all(math.isfinite(x) and abs(x)<1e140 for x in v) else None

def stats(start,values):
    n=len(values)
    result=['[L%d-%d] 数值表 %d 行 × %d 列，按列统计，原始行可用 exact 查询'%(start,start+n-1,n,len(values[0]))]
    for i,col in enumerate(zip(*values),1):
        lo,hi=min(col),max(col)
        row='列%d 首末 %s → %s，最小 %s@L%d，最大 %s@L%d，均值 %s，RMS %s'%(
            i,fmt(col[0]),fmt(col[-1]),fmt(lo),start+col.index(lo),fmt(hi),start+col.index(hi),
            fmt(st.fmean(col)),fmt(math.sqrt(st.fmean(x*x for x in col))))
        result.append(row)
    x=[r[0] for r in values];dt=[b-a for a,b in zip(x,x[1:])]
    typical=st.median(dt)
    if typical>0 and sum(d>0 for d in dt)>.9*len(dt):
        off=[str(start+i+1) for i,d in enumerate(dt) if not math.isclose(d,typical,rel_tol=1e-4,abs_tol=1e-12)]
        result.append('第1列相邻差中位数 %s，偏离项 %d%s'%(fmt(typical),len(off),('，首批行号 '+','.join(off[:6])) if off else ''))
    return '\n'.join(result)
def summarize(units):
    # A short matrix or prose is not a telemetry file. Keep every non-numerical line.
    lines='\n'.join(u['t'] for u in units).splitlines()
    if len(lines)<120:return None
    nums=[number_row(line) for line in lines]
    if sum(x is not None for x in nums)<.97*len(lines):return None
    out=[];i=0;kept=0
    while i<len(lines):
        j=i+1
        if nums[i]:
            while j<len(nums) and nums[j] and len(nums[j])==len(nums[i]):j+=1
        if j-i>=100:out.append(stats(i+1,nums[i:j]))
        else:
            kept+=j-i
            out.extend('[L%d] '%(k+1)+lines[k] for k in range(i,j) if lines[k].strip())
        i=j
    if kept>.05*len(lines):return None
    return '\n'.join(out)
