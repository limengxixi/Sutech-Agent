"""One model turn in, one compact packet and its source images out. No API or background worker."""
import time,json
from common4 import Meter,event,require,sha
from materials import load,write
from packets import next_text,mark,get_meta,packet_images,read_lines
from session4 import now

def exchange(out,text=None,page=None,mode='scan',image_limit=8,width=1100,
             budget=11000,limit=14,**options):
    meter=Meter()
    require(mode in ('scan','figures','none') and 1<=image_limit<=100,'图页批次参数不合法')
    if page:
        require(text is None,'续页不能同时交分')
        t=time.perf_counter()
        token=page[0].lstrip('@');num=int(page[1])
        active=get_meta(out,token);state,_,_=now(out)
        require(state['run']==active['meta']['run'] and 'texts' in active and 1<=num<=active['pages'],'本包没有该页或材料已变')
        require(sha(''.join(active['texts']))==active['meta']['body'],'分页内容不一致')
        shown='@'+token+' '+str(num)+'/'+str(active['pages'])+'\n'+active['texts'][num-1]
        active['seen']=sorted(set(active['seen'])|{num})
        write(out/'private/packets'/(token+'.json'),active)
        event(out,'next',t,size=meter.size(shown),unit=meter.unit)
        return {'text':shown}
    info={};seen=set();skip=set()
    if text is not None:
        text=text.lstrip('\ufeff')
        msg=json.loads(text) if text.lstrip().startswith('{') else read_lines(text)
        prev=get_meta(out,msg['packet'])
        result=mark(out,text,unit_meter=meter)
        info.update(saved=result['saved'],left=result['questions_left'],held=result['questions_held'])
        seen.add((prev['meta']['k'],tuple(prev['meta']['ids'])))
        if options.get('review'):
            skip.update(tuple(x) for x in prev.get('deferred',[]))
            skip.update((str(n),q) for n,q,points,loc,why in msg['marks'] if points is None)
    shown=next_text(out,meter,once=True,seen_headers=seen,skip=skip,budget=budget,limit=limit,
                    image_limit=image_limit if mode!='none' else None,figures=mode=='figures',**options)
    if not shown.startswith('@'):
        info['status']=json.loads(shown)
        return info
    token=shown.split()[0][1:]
    if skip:
        active=get_meta(out,token);active['deferred']=sorted(skip)
        write(out/'private/packets'/(token+'.json'),active)
    info['text']=shown
    if mode!='none':
        t=time.perf_counter()
        images=packet_images(out,token,width,1,image_limit,mode=='figures')
        if images['total']:
            info['images']=images
            event(out,'images',t,files=len(images['files']),failed=len(images['unrendered']))
    return info
