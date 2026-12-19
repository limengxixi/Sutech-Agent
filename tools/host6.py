"""Current-agent grading protocol. No external model call and no access to browser credentials."""
from pathlib import Path
import argparse, json, os, re, time
from runtime6 import APP, read, write
from bridge6 import relative,new_session,batchout
from common4 import require,read_exact
from flow5 import send_step
from pack import pack
from session4 import ingest,build,report,now
from bank import match_assets,resolve
from materials import parse
from policy7 import parse_profile,teacher_policy,revise,choose_pilot

def practice():
    from trial4 import emit
    home,_=new_session(dict(kind='practice',course='模拟课堂'))
    emit(home)
    result=ingest(home/'db',home/'receipt.json',2)
    write(home/'batch.json',result)
    out=Path(result['out'])
    build(out,home/'lesson.json')
    return {'synthetic':True,'web_write':False,'submissions':4,**packet(home,out)}

def prepare(home,out):
    from grade import perform,args_parser
    plan=home/'plan.json'
    draft=home/'matched.json'
    if not plan.exists():
        perform(args_parser().parse_args(['outline',str(plan),'--out',str(out)]))
        text=read(home/'request.json').get('teacher_text')
        if text:
            obj=read(plan)
            obj['teacher_text']=text
            write(plan,obj)
    src=read(home/'teacher.json')
    if not draft.exists():
        matched=match_assets(out,src['catalog'],draft)
        write(home/'lookup.json',matched)
    found=read(draft)['items']
    return {'plan':relative(plan),'matched':relative(draft) if found else None,
            'candidates':list(found),'next':'lesson'}

def lesson(home,out,keys):
    sources=read(home/'teacher.json')
    catalog=read(sources['catalog'])
    output={}
    m=read(out/'manifest.json')
    settings=read(home/'request.json')
    for key in {x['k']:True for x in m['rows']}:
        if keys and key not in keys:continue
        it=catalog['items'].get(key) or dict(catalog.get('incomplete',[])).get(key) or {}
        title,maxval=m['scope']['items'][key]
        note=sources.get('descriptions',{}).get(key,'')
        desc={'title':title,'max':maxval,'text':note[:2600],'files':[]}
        if 'teacher_text' in settings:
            desc['teacher']=teacher_policy(settings,title)
        if len(note)>2600:desc['more']=relative(home/'teacher.json')
        for i,src in enumerate(it.get('assets',[])):
            f=Path(src).resolve()
            require(f.is_relative_to((out/'private/teacher').resolve()),'课程题面位置异常。')
            asset={'file':relative(f),'in_plan':os.path.relpath(f,home).replace('\\','/')}
            try:
                if f.stat().st_size>100*1024*1024:raise ValueError('large')
                data=list(parse(f.read_bytes(),f.suffix.lower().lstrip('.')))
                text='\n'.join(r['t'] for r in data)
                asset['text']=text[:4200]
                if len(text)>4200:
                    full=home/(key+'-teacher-'+str(i+1)+'.txt')
                    full.write_text(text,encoding='utf8')
                    asset['more']=relative(full)
                flagged=[r['p'] for r in data if r.get('v')]
                if flagged:asset['visual_pages']=flagged[:80]
            except Exception:asset['inspect']=True
            desc['files'].append(asset)
        if not note and not desc['files']:desc['missing']='请核实完整教师题面与评分要求。'
        output[key]=desc
    require(output,'项目不在当前批次。')
    return {'teacher_data':output,'plan':relative(home/'plan.json')}

def finish(home,out,fresh=True):
    if fresh or not (out/'v5-summary.json').is_file():report(out)
    info=read(out/'v5-summary.json')
    review=out/'v5-review.html'
    rows=read(out/'v5-scores.json')
    # Reuse the report just generated. The actual web stage binds a fresh ticket once.
    ticket=pack(read(out/'manifest.json'),rows,info.get('version'))
    count=sum(x is not None for x in ticket['scores'])
    late=[r['ref'] for r in rows if r['late']=='review' and r['score'] is not None and not r.get('blocked')]
    ready={'check':ticket['check'],'ready':count,'late_ready':len(late),'hold':len(rows)-count-info['skipped_graded'],
           'feedback_ready':info.get('feedback_ready',0),'feedback_local':info.get('feedback_local',0),
           'version':info.get('version'),'incomplete':bool(info['questions_left'])}
    if ready['incomplete']:ready['check']=None
    write(home/'draft.json',{**ready,'late_refs':late})
    return {'done':not ready['incomplete'],'summary':info,'review':relative(review),'web_write':False,**ready}

def packet(home,out,save=None,review=False):
    options={'limit':12,'budget':10600,'image_limit':8,'review':review}
    trialfile=home/'trial.json'
    trial=read(trialfile) if trialfile.exists() else {}
    if trial and not trial.get('released'):
        require(not trial.get('paused'),'试评已暂停，确认后用 next --continue-trial。')
        options['pilot']=trial['codes']
    reply=None
    if save:
        p=home/'reply.json' if save=='default' else Path(save)
        require(p.is_file(),'请先保存本包答复。')
        reply=read_exact(p)
        active=read(home/'packet.json')
        require(isinstance(reply,dict) and reply.get('packet')==active['id'],'本包编号已变，用 next 读取当前进度。')
        options=active['options']
    t=time.perf_counter()
    data=send_step(out,reply,**options)
    stats=home/'steps.json'
    log=read(stats) if stats.exists() else {}
    if 'packet' not in data:
        if save:log[reply['packet']]['saved']=True
        write(stats,log)
        write(home/'packet.json',{'id':None,'options':options})
        if 'pilot' in options and data['status']['questions_left']:
            write(trialfile,{**trial,'paused':True})
            return {**finish(home,out,False),'sample_codes':options['pilot'],'paused':'样本已评完，等教师确认后用 next --continue-trial。'}
        return finish(home,out,False)
    packet=data['packet']
    if save:log[reply['packet']]['saved']=True
    record=log.setdefault(packet,dict(sent=0,chars=len(data['text']),images=len(data['images']),saved=False))
    record['sent']+=1
    record['last_seconds']=round(time.perf_counter()-t,4)
    write(stats,log)
    write(home/'packet.json',{'id':packet,'options':options})
    data['reply_file']=relative(home/'reply.json')
    for im in data.get('images',[]):
        for k in ('file','path'):
            if k in im and isinstance(im[k],str) and Path(im[k]).is_absolute():
                im[k]=relative(im[k])
    return data

def local(home,out,op,argv):
    from grade import listing
    request=read(home/'request.json')
    kind=request['kind']
    text=request.get('teacher_text')
    if op in ('build','reply','revise','next','scores-only'):
        require(not (home/'staged.json').exists(),'本批已进入网页提交阶段。请按本次校验码查回执，不可更换成绩或评语。')
    plan=home/('lesson.json' if kind=='practice' else 'plan.json')
    if op=='lesson':return {'plan':relative(plan)} if kind=='practice' else lesson(home,out,argv)
    if op in ('probe','build'):
        require(read(plan).get('teacher_text')==text,'本批课程设置已变化，请恢复 plan.json 的原始 teacher_text。')
    if op=='probe':return resolve(out,plan,probe=True)
    if op=='build':
        if text and parse_profile(text)['mode']=='先确认评分方案':
            require(argv==['--plan-reviewed'],'请展示题目解答、评分点和样例，教师确认后用 build --plan-reviewed。')
        else:require(not argv,'请把本批规则写入已生成的 plan.json。')
        (home/'draft.json').unlink(missing_ok=True)
        status=build(out,plan,remember=True)
        if text and parse_profile(text)['mode']=='先试评一批':
            state,_,marks=now(out)
            t=home/'trial.json'
            if not t.exists() or read(t).get('run')!=state['run']:
                codes=choose_pilot(state,marks,parse_profile(text)['samples'])
                write(t,{'paused':False,'released':False,'codes':codes,'run':state['run']})
        summary={k:status[k] for k in ['material_issues','questions_left','skipped_graded','cached'] if k in status}
        return {'built':summary,**packet(home,out)}
    if op in ('next','reply'):
        ap=argparse.ArgumentParser(prog='bb.cmd '+op)
        ap.add_argument('--review',action='store_true')
        ap.add_argument('--save')
        ap.add_argument('--continue-trial',action='store_true')
        a=ap.parse_args(argv)
        if (home/'trial.json').exists() and read(home/'trial.json').get('paused'):
            require(op=='next' and a.continue_trial and not a.save,'试评已暂停，等老师确认后用 next --continue-trial。')
            write(home/'trial.json',{**read(home/'trial.json'),'paused':False,'released':True})
        return packet(home,out,a.save or ('default' if op=='reply' else None),a.review)
    if op=='finish':return finish(home,out)
    if op=='scores-only':
        from policy7 import local_only
        require(text and not argv and (home/'draft.json').is_file(),'请先生成本次完整复核稿。')
        draft=read(home/'draft.json')
        require(draft.get('version') and not draft['incomplete'],'请先完成评阅。')
        return {'feedback_withdrawn':local_only(out,draft['version']),**finish(home,out)}
    if op=='revise':
        require(text and len(argv)==1,'请提供本批导出的复核修改文件。')
        f=Path(argv[0]).resolve()
        require(f.is_file() and f.stat().st_size<=10_000_000,'复核修改文件不存在或过大。')
        require((home/'draft.json').exists() and not read(home/'draft.json')['incomplete'],'请完成全部评阅后再应用修改。')
        count=revise(out,f)
        return {'revised':count,**finish(home,out)}
    if op=='status':
        return {'course':read(home/'request.json')['course'],'synthetic':kind!='live','workspace':relative(out),
                'plan':relative(plan) if plan.is_file() else None,'progress':listing(out)}
    if op=='stats':
        from profile4 import stats
        d=read(home/'steps.json') if (home/'steps.json').exists() else {}
        return {'packets':len(d),'saved':sum(x['saved'] for x in d.values()),'sent_chars':sum(x['chars']*x['sent'] for x in d.values()),
                'images':sum(x['images']*x['sent'] for x in d.values()),'model_tokens':None,'timing':stats(out)}
    if op in ('show','find','tables','guide','profile5'):
        from grade import perform,args_parser
        require(not any(x.startswith('--out') for x in argv),'课程目录由程序管理。')
        return perform(args_parser().parse_args([op,*argv,'--out',str(out)]))
    raise ValueError('当前入口支持 open、inventory、take、lesson、probe、build、next、reply、finish、revise、scores-only、status、stats、close。')
