"""Small stateful console. Programs do batching, progress and totals; the caller supplies marks."""
import time,sys
from common4 import Meter,event,require,canonical
from packets import next_text,mark,get_meta,packet_images,inspect,find_text
from session4 import report,now,describe
def loop(out,options,source=None,emit=None):
    source=source if source is not None else sys.stdin
    if emit is None:emit=lambda s:print(s,flush=True)
    meter=Meter()
    seen=set();buffer=[];active=None;skipped=set()
    def push(part=1):
        nonlocal active
        r=next_text(out,meter,part=part,once=True,seen_headers=seen,skip=skipped,**options)
        active=r.split()[0][1:] if r.startswith('@') else None
        emit(r)
    def show(text):
        t=time.perf_counter()
        event(out,'show',t,size=meter.size(text),unit=meter.unit)
        emit(text)
    push()
    for line in source:
        line=line.lstrip('\ufeff').strip()
        if not line:continue
        try:
            if line.startswith(':'):
                parts=line[1:].split()
                op=parts[0]
                if op=='end':
                    require(not buffer,'先用单独一行 . 保存，或 :clear 丢弃本包尚未保存的行')
                    emit(canonical(report(out)));return
                if op=='clear':buffer.clear();emit('已清空本次输入');continue
                if op=='result':emit(canonical(report(out)));continue
                if op=='status':
                    state,_,grades=now(out);emit(canonical(describe(state,grades)));continue
                if op=='page':push(int(parts[1]));continue
                if op=='skip':
                    require(active and not buffer,'先保存本次输入')
                    meta=get_meta(out,active)['meta']
                    skipped.update((x['code'],qid) for x in meta['items'] for qid in meta['ids'])
                    push();continue
                if op=='find':
                    show(find_text(out,parts[1],' '.join(parts[2:])));continue
                if op=='reset':
                    require(not buffer,'先保存本次输入')
                    seen.clear();push();continue
                if op in ('images','figures'):
                    require(active,'目前没有活动批次')
                    show(canonical(packet_images(out,active,part=int(parts[1]) if len(parts)>1 else 1,all_figures=op=='figures')))
                    continue
                if op in ('full','view','exact','metrics','summary'):
                    show(inspect(out,parts[1],parts[2] if len(parts)>2 else None,op,lines=parts[3] if len(parts)>3 else None))
                    continue
                raise ValueError('支持 :page :images :figures :summary :full :find :view :exact :metrics :status :result :skip :reset :clear :end')
            require(active,'当前队列已评完，用 :end 汇总')
            if line.startswith('@'):
                require(line.split()[0]=='@'+active,'请使用当前包')
            elif line!='.':buffer.append(line)
            else:
                require(buffer,'缺少评分行')
                info=get_meta(out,active)['meta']
                r=mark(out,'@'+active+'\n'+'\n'.join(buffer),unit_meter=meter)
                for answer in buffer:
                    code,qid,pts=answer.split('|',3)[:3]
                    if pts.strip()=='?':skipped.add((code.strip(),qid.strip()))
                buffer.clear()
                seen.add((info['k'],tuple(info['ids'])))
                emit('saved '+str(r['saved'])+' / left '+str(r['questions_left'])+' / held '+str(r['questions_held']))
                push()
        except (ValueError,KeyError,TypeError,IndexError,OSError) as ex:
            emit('未继续。'+str(ex))
    if buffer:raise ValueError('输入结束前未保存本包，上轮已保存成绩保留')
