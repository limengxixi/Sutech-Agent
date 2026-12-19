"""Local orchestration. No Blackboard credentials. Optional per-packet CLI fallback."""
from __future__ import annotations
import json,os,time,sys,subprocess,shutil,re,tempfile
from pathlib import Path
from collections import Counter
from contextlib import contextmanager
from common4 import canonical,word,require,read_exact,sha,event,onefile
from materials import load,write
from flow5 import Flow,GUIDANCE,RESPONSE,SCHEMA,report,handoff

def locate():
    candidates=[os.environ.get('BB_CODEX'),shutil.which('codex.exe' if os.name=='nt' else 'codex')]
    # Windows npm installs can provide an executable JS launcher alongside codex.cmd.
    if os.name=='nt':
        c=shutil.which('codex.cmd')
        if c and shutil.which('node'):
            js=Path(c).parent/'node_modules/@openai/codex/bin/codex.js'
            if js.is_file() and not any(candidates):return [shutil.which('node'),str(js)]
    for f in candidates:
        if f and Path(f).is_absolute() and Path(f).is_file() and (os.name!='nt' or Path(f).suffix.lower()=='.exe'):
            return [str(Path(f).resolve())]
    return []

def process_options():
    return dict(capture_output=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
def available():
    exe=locate()
    if not exe:return dict(ready=False,reason='codex_missing')
    try:
        h=subprocess.run(exe+['exec','--help'],timeout=20,**process_options())
        if h.returncode or not all(x in h.stdout for x in (b'--ephemeral',b'--output-schema',b'--ignore-user-config',b'--json')):
            return dict(ready=False,reason='update_cli')
        st=subprocess.run(exe+['login','status'],timeout=20,**process_options())
        # Never silently switch to a metered API account.
        ready=st.returncode==0 and b'chatgpt' in (st.stdout+st.stderr).lower()
        return {'ready':ready,'reason':'chatgpt' if ready else 'login_with_chatgpt'}
    except (OSError,subprocess.SubprocessError):
        return dict(ready=False,reason='cli_unavailable')

class Interrupted(ValueError):
    pass
def error_kind(t):
    s=t.lower()
    if 'rate_limit' in s or 'usage_limit' in s or 'usage limit' in s or '429' in s:return 'limit'
    if 'unauthorized' in s or 'not logged' in s or '401' in s:return 'login'
    if re.search('connection|dns|network|time[od] ?out|connect|stream disconnected|proxy',s):return 'network'
    if 'unexpected argument' in s or 'unknown feature' in s or 'invalid value' in s:return 'cli_version'
    if 'context_length' in s or 'too many images' in s:return 'budget'
    return 'model_failed'

def decode(raw,err=b'',code=0):
    last=None;usage={};reason='';complete=False
    for line in raw.decode('utf-8','replace').splitlines():
        try:event=json.loads(line)
        except ValueError:continue
        typ=event.get('type')
        if typ=='item.completed':
            item=event.get('item') or {}
            if item.get('type')=='agent_message':last=item.get('text')
            if item.get('type') in ('command_execution','mcp_tool_call','web_search','file_change','collab_tool_call'):
                raise Interrupted('unexpected_tool')
        if typ=='turn.completed':
            complete=True
            use=event.get('usage') or {}
            for k in ('input_tokens','cached_input_tokens','output_tokens','reasoning_output_tokens'):
                if type(use.get(k)) is int:usage[k]=use[k]
        if typ in ('error','turn.failed'):reason+=str(event.get('error',event.get('message','')))
    if code or not last or not complete:
        raise Interrupted(error_kind(reason+' '+err.decode('utf-8','replace')[-1800:]))
    try:res=json.loads(last)
    except ValueError:raise Interrupted('bad_json')
    if not isinstance(res,dict):raise Interrupted('bad_output')
    return res,usage
def command(exe,schema,images):
    cmd=exe+['exec','--ephemeral','--skip-git-repo-check','--ignore-user-config','--sandbox','read-only',
        '--disable','shell_tool','--disable','apps','--disable','memories','--disable','multi_agent',
        '-c','web_search="disabled"','--color','never','--json','--output-schema',str(schema)]
    for img in images:cmd.extend(['--image',str(Path(img).resolve())])
    return cmd+['-']
def call(prompt,images,schema,timeout=450):
    exe=locate()
    if not exe:raise Interrupted('codex_missing')
    with tempfile.TemporaryDirectory(prefix='bb-read-') as tmp:
        path=Path(tmp)/'format.json';write(path,schema)
        env={k:v for k,v in os.environ.items() if k.upper() not in {
             'OPENAI_API_KEY','CODEX_API_KEY','OPENAI_BASE_URL','CODEX_THREAD_ID','CODEX_TURN_ID','CODEX_SESSION_ID'}}
        try:
            result=subprocess.run(command(exe,path,images),cwd=tmp,input=prompt.encode('utf-8'),
                                  timeout=timeout,env=env,**process_options())
        except subprocess.TimeoutExpired:raise Interrupted('timeout')
        except OSError:raise Interrupted('launch_failed')
        return decode(result.stdout,result.stderr,result.returncode)

def keys(batch):
    return [e['code']+'|'+q for e in batch['meta']['items'] for q in e['ids']]

def schema_for(batch):
    ids=keys(batch)
    return dict(type='object',properties={key:{'type':'string'} for key in ids},required=ids,additionalProperties=False)

def prompt(batch):
    return (GUIDANCE+'\n返回指定 JSON，每个键是编号|题号，无须重复。每项的值是单个字符串，有以下两种格式。'
      '\n评分用 各项原分|位置|具体依据。例 "3 2|F1:L1-4|斜率和方程均正确"。按顺序只写各项数字，空格隔开，不写编号或总分。整题满分可写 +，整题暂留写 "?||具体原因"。'
      '位置严格抄外层方括号中的来源地址，去掉斜线后的图像说明和方括号，多个位置用英文逗号。'
      '\n需要补读就只写 ~操作|位置|参数|摘记（写明已见证据位置和待核问题，不猜分）。例 "~rest|*||已见结果，缺依据"。'
      'rest 取未读段，find 查短语，crop 取高清区域，page 取整页，full 取全文，exact 取原始行如 ~exact|F2|L6-12|复核记录。* 指本答卷本题全部。'
      '参数可为空、短语或左上右下 0–1000 四个坐标，例 "~crop|F1:2|0,450,1000,950|核对末式"。'
      '纯图题先要高清区域或 page，已取得清晰图就评分。补读只返回相关增量，摘记末尾说明“需核对”什么。'
      '证据充分直接判分，避免例行回读。每个“项目…题…”段只评其下编号，不跨学生。'
      '只按题干和量表评分。主要步骤正确时保留对应过程分，不为未要求的扩展、格式或额外验证扣分。同一问题只扣一次。'
      '推导、程序或图表与文字存在冲突时，指出具体矛盾并只影响相关分项。依据写一条可核对的事实，保留关键数值，通常不超过70字，不输出身份。\n'+batch['text'].split('\n',1)[1])

def clean_loc(loc):
    locations=[]
    for chunk in re.split('[，,、]',loc):
        val=chunk.strip().strip('[]【】').split('/')[0].split('][')[0]
        if val and val not in locations:locations.append(val)
    return ','.join(locations)

def translate(batch,value):
    require(type(value) is dict and set(value)==set(keys(batch)),'回复不完整')
    msg={'packet':batch['packet'],'marks':[],'need':[]}
    for key,raw in value.items():
        s=word(raw).replace('｜','|')
        if s.startswith('~'):
            mode,loc,arg,note=s[1:].split('|',3)
            msg['need'].append('|'.join((key,mode,clean_loc(loc),arg.replace('，',','),note)))
        else:
            grades,loc,why=s.split('|',2)
            grades=re.sub(r'[,，、]+',' ',grades.strip().strip('[]'))
            msg['marks'].append('|'.join((key,grades,clean_loc(loc),why)))
    return msg

def summarize(usage):
    a=Counter();unmeasured=0;all_cache=True
    for row in usage:
        v=row.get('usage',{});a.update(v)
        if 'input_tokens' not in v or 'output_tokens' not in v:unmeasured+=1
        if 'input_tokens' in v and 'cached_input_tokens' not in v:all_cache=False
    if 'input_tokens' in a and all_cache and 'cached_input_tokens' in a:a['uncached_input_tokens']=a['input_tokens']-a['cached_input_tokens']
    return {'calls':len(usage),'without_usage':unmeasured,'usage':dict(a)}

def record(out,log):
    root=out/'private/calls5.jsonl'
    with root.open('a',encoding='utf-8') as f:f.write(canonical(log)+'\n')

def session_stats(out,all_runs=False):
    from session4 import now
    run=now(out)[0]['run'];root=out/'private/calls5.jsonl'
    entries=[]
    if root.exists():
        for line in root.read_text(encoding='utf-8').splitlines():
            if not line:continue
            try:d=json.loads(line)
            except ValueError:continue
            if all_runs or d.get('run')==run:entries.append(d)
    return {**summarize(entries),'supplements':sum(int(bool(e.get('depth'))) for e in entries),
            'attempts_failed':sum(int(bool(e.get('error'))) for e in entries),
            'max_prompt':max([e['size'] for e in entries]+[0]),'unit':sorted({e['unit'] for e in entries}),
            'model_seconds':round(sum(e['seconds'] for e in entries),3)}

@contextmanager
def lease(out):
    """OS lock only. Closing the process automatically releases it after interruption."""
    path=out/'private/auto5.lock'
    f=path.open('a+b')
    try:
        if path.stat().st_size==0:f.write(b'0');f.flush()
        f.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:raise ValueError('该课程已有自动批改正在运行')
        yield
    finally:f.close()

def focused_review(flow,checked):
    """Select only newly held answers for which this run hasn't shown all useful material."""
    targets=set()
    for n,q in checked:
        r=flow.rows[n]
        key=r['keys'][q]
        if key not in flow.marks or flow.marks[key]['points'] is not None:continue
        if '回复格式仍不完整' in flow.marks[key]['reason']:continue
        i=next(i for i,ids in enumerate(r['groups']) if q in ids)
        d=flow.doc(r,i)
        count=sum(u['image'] in ('scan','image','media','plot','figure') for u in d['units'])
        if d['original']>flow.cfg['budget']-1400 or count>flow.cfg['image_limit']:continue
        if d['partial'] or (count and not (flow.cfg['figures'] and flow.cfg['page_first'])):
            targets.add((n,q))
    if not targets:return None
    # Reuse the exact version of the teacher's rubric. Evidence is expanded locally for these questions only.
    opts={**flow.cfg,'review':True,'full':True,'figures':True,'page_first':True,'max_more':1}
    revisit=Flow(flow.out,meter=flow.meter,**opts)
    if flow.run!=revisit.run:raise Interrupted('state_changed')
    revisit.done={(n,q) for n,r in revisit.rows.items() for q in r['keys'] if (n,q) not in targets}
    return revisit

def drive(out,driver=None,timeout=450,max_calls=0,progress=None,jobs=1,focus=False,**cfg):
    out=Path(out)
    with lease(out):
        t=time.perf_counter();flow=Flow(out,**cfg);stats=Counter();batch_log=[];issue=None
        chapter=None;closed=[];rendered={};repair=None;checked=set()
        try_review=focus and not max_calls and not flow.cfg['review'] and not flow.cfg['full']
        if driver is None:
            if not next(flow.next_groups(),None):return {'complete_run':True,'status':report(out),'calls':0,'web_write':False}
            gate=available()
            if not gate['ready']:return dict(complete_run=False,reason=gate['reason'],next='step',status=flow.status(),web_write=False)
        if jobs>1 and next(flow.next_groups(),None):
            from vision5 import warm
            rendered=warm(flow,jobs)
        while not max_calls or len(batch_log)<max_calls:
            batch=flow.take()
            if not batch and try_review and stats['held']:
                try_review=False
                extra=focused_review(flow,checked)
                if extra:
                    if chapter and chapter not in closed:closed.append(chapter)
                    chapter=None
                    if hasattr(driver,'release'):driver.release()
                    if progress:progress({'review':'held_only','held':stats['held']})
                    flow=extra;stats['focus_passes']+=1
                    continue
            if not batch:break
            mid=batch['meta']['k'];depth=batch['meta']['depth']
            if chapter!=mid:
                if chapter and chapter not in closed:closed.append(chapter)
                chapter=mid
                if progress:progress({'project':mid,'completed_projects':len(closed),'remaining':flow.status()['questions_left']})
            request=prompt(batch)
            entry={'run':flow.run,'packet':batch['packet'],'k':mid,'depth':depth,
                   'unit':flow.meter.unit,'size':flow.meter.size(request),'images':len(batch['images']),
                   'pixels':sum(x['pixels'] for x in batch['images']),'at':int(time.time())}
            ts=time.perf_counter()
            try:
                if driver is None:
                    data,usage=call(request,[v['path'] for v in batch['images']],schema_for(batch),timeout)
                elif repair:
                    entry['repair']=True
                    batch['caps']={q['id']:[v['max'] for v in q['answer']['criteria']]
                           for q in flow.plan['items'][mid]['questions'] if q['id'] in batch['meta']['ids']}
                    reply,usage=driver.correct(batch,repair)
                    if hasattr(driver,'sessions'):entry['context']=driver.sessions
                else:
                    reply,usage=driver(batch,request)
                    if hasattr(driver,'sessions'):entry['context']=driver.sessions
                entry['usage']=usage
                entry['seconds']=round(time.perf_counter()-ts,4)
                try:
                    if driver is None:reply=translate(batch,data)
                    info=flow.accept(batch,reply)
                except (ValueError,TypeError,KeyError,IndexError,AttributeError) as e:
                    # No broken reply is partially saved. Retrying this one packet is safe.
                    entry['error']='reply_format'
                    entry['category']=type(e).__name__
                    issue='reply_format'
                    if '已变' in str(e) or '已推进' in str(e) or '已有分数' in str(e):issue='state_changed'
                else:
                    entry.update(info);stats.update({k:v for k,v in info.items() if type(v) is int})
                    if not stats['focus_passes']:
                        checked.update((e['code'],q) for e in batch['meta']['items'] for q in e['ids'])
                    else:
                        entry['focused']=True
                        stats['focus_resolved']+=info['saved']-info['held']
            except Interrupted as exc:
                if hasattr(exc,'usage'):entry['usage']=exc.usage
                issue=str(exc);entry.update(error=issue,seconds=round(time.perf_counter()-ts,4))
            if getattr(driver,'last_size',None) is not None:entry['size']=driver.last_size
            if entry.get('repair'):entry.update(images=0,pixels=0)
            record(out,entry);batch_log.append(entry)
            if issue=='reply_format' and repair:
                # Keep unrelated projects moving after an invalid response and its one correction.
                # No model-supplied mark from either invalid packet becomes a score.
                parked={'packet':batch['packet'],'marks':[key+'|?||回复格式仍不完整，暂留待复核' for key in keys(batch)],'need':[]}
                info=flow.accept(batch,parked)
                stats.update({k:v for k,v in info.items() if type(v) is int})
                stats['format_holds']+=info['held']
                repair=None;issue=None
                if progress:progress({'project':mid,'format_holds':info['held']})
                continue
            if issue=='reply_format' and not repair and hasattr(driver,'correct'):
                repair=batch['packet'];issue=None;continue
            repair=None
            if issue:break
            if progress and (depth or len(batch_log)%4==0):
                progress({'project':mid,'round':depth,'packets':len(batch_log),'completed':stats['saved'],'waiting':len(flow.request)})
        state=flow.status()
        if not state['next'] and chapter and chapter not in closed:closed.append(chapter)
        if stats['focus_passes']:
            stats['initial_held']=stats['held']-sum(x.get('held',0) for x in batch_log if x.get('focused'))
            stats['held']=stats['initial_held']-stats['focus_resolved']
            stats['saved']-=sum(x.get('saved',0) for x in batch_log if x.get('focused'))
        if issue is None and state['next']:issue='call_budget'
        summary=report(out)
        result={'complete_run':not bool(issue),'stop':issue,'closed_projects':closed,'calls_this_run':summarize(batch_log),
                'saved_this_run':dict(stats),'supplements':sum(int(e['depth']>0) for e in batch_log),
                'seconds':round(time.perf_counter()-t,3),'status':state,'handoff':handoff(out),'web_write':False,
                'render':rendered}
        if issue:result['next']='auto' if issue=='call_budget' else ('build' if issue=='state_changed' else 'step')
        event(out,'auto5',t,calls=len(batch_log),held=state['questions_held'],complete=summary['complete'])
        return result

def check_cli(engine='app'):
    """Only synthetic material, including an image; verifies real independent inference."""
    test={'type':'object','properties':{'answer':{'type':'integer'}},'additionalProperties':False,'required':['answer']}
    gate=available()
    if not gate['ready']:return gate
    with tempfile.TemporaryDirectory(prefix='bb-test-') as tmp:
        from PIL import Image,ImageDraw
        path=Path(tmp)/'dots.png'
        im=Image.new('RGB',(400,170),'white');pen=ImageDraw.Draw(im)
        for i in range(4):pen.ellipse((30+90*i,50,90+90*i,110),fill='#006a58')
        im.save(path)
        prompt='请直接数出这张虚构练习图上有几个实心圆，按指定字段返回整数。无需工具。'
        if engine=='app':
            from app5 import App
            with App(timeout=120,effort='low') as client:
                value,usage=client.ask('demo',prompt,[path],test,2000)
        else:value,usage=call(prompt,[path],test,180)
        return {'ok':value=={'answer':4},'usage':usage,'synthetic':True,'engine':engine}
