"""Host-neutral classroom bridge. One folder, one outstanding task, no network listener."""
from __future__ import annotations
import argparse, json, os, re, secrets, shutil, subprocess, sys, time
from pathlib import Path
from urllib.parse import urlsplit
import runtime6 as rt
from runtime6 import PRIVATE, APP, SCRIPTS, read, write
from common4 import require, read_exact

ACTIVE=PRIVATE/'active.json'
def relative(f):
    p=Path(f).resolve()
    require(p.is_relative_to(APP),'本地工作目录需要在项目内。')
    return p.relative_to(APP).as_posix()

def current(optional=False):
    if optional and not ACTIVE.is_file():return None
    require(ACTIVE.is_file(),'尚未选择课程。用 open 开始，或用 practice 演练。')
    task=read(ACTIVE)['id']
    require(re.fullmatch('[a-f0-9]{16}',task),'会话编号无效。')
    return PRIVATE/'sessions'/task

def pulse(home):
    state=home/'state.json'
    if not state.is_file():return {}
    return read(state)

def live(home):
    state=pulse(home)
    return bool(state) and not state.get('closed') and time.time()-state.get('at',0)/1000<35

def new_session(req):
    last=current(True)
    if last and live(last):
        old=read(last/'request.json')
        if req==old:return last,True
        raise ValueError('已有独立窗口。请先用 close 结束该窗口，再切换账号或课程。')
    home=PRIVATE/'sessions'/secrets.token_hex(8)
    home.mkdir(parents=True)
    for child in ('inbox','replies'):(home/child).mkdir()
    write(home/'request.json',req)
    write(ACTIVE,{'id':home.name})
    return home,False

def start_window(home,fake=False):
    flags=getattr(subprocess,'CREATE_NEW_PROCESS_GROUP',0)|getattr(subprocess,'DETACHED_PROCESS',0)
    file=SCRIPTS/('sim6.js' if fake else 'room6.js')
    with (home/'window.log').open('ab') as log:
        child=subprocess.Popen([str(rt.NODE),str(file),str(home)],cwd=APP,stdin=subprocess.DEVNULL,stdout=log,stderr=log,
            creationflags=flags,close_fds=True,start_new_session=not rt.WIN)
    deadline=time.monotonic()+55
    while time.monotonic()<deadline:
        state=pulse(home)
        if state and not state.get('closed'):return
        if child.poll() is not None or state.get('closed'):
            reason=state.get('error','独立窗口未能启动，请确认当前客户端允许本地程序。')
            raise ValueError(reason)
        time.sleep(.15)
    raise ValueError('窗口启动超时。先检查 web-status，请不要重复启动。')

def remote(home,op,timeout=240,**opts):
    if not live(home):
        if op=='close':return {'closed':True}
        raise ValueError('独立窗口未就绪或已结束。重新 open 并登录同一门课可复用本地结果。')
    if pulse(home).get('busy') and op!='web-status':
        raise ValueError('窗口仍在执行上一条操作，先查 web-status。')
    if pulse(home).get('busy') and op=='web-status':
        return {'busy':pulse(home)['busy'],'in_window':True}
    mid=secrets.token_hex(10)+'.json'
    dst=home/'replies'/mid
    write(home/'inbox'/mid,{'op':op,'expires':int((time.time()+20)*1000),**opts})
    start=time.monotonic()
    while time.monotonic()-start<timeout:
        if dst.is_file():
            answer=read(dst)
            if not answer.get('ok'):
                msg=answer['error']
                raise ValueError({'show_all_counting_only':'请在独立窗口将“需要评分”筛选为本人负责的作业和最新计分尝试，并显示全部。',
                    'course_title':'“需要评分”和“我的作业”显示的课程不一致。',
                    'account':'“需要评分”和“我的作业”显示的教师账号不一致。'}.get(msg,msg))
            if op=='close':
                limit=time.monotonic()+10
                while live(home) and time.monotonic()<limit:time.sleep(.1)
            return answer['result']
        if not live(home):raise ValueError('浏览器会话结束，若有未确认的提交请先查平台状态。')
        time.sleep(.13 if time.monotonic()-start<2 else .4)
    raise ValueError('操作尚未回执，请先查看 web-status 或汇总。不要重复发送成绩。')

def begin(args,sim=False):
    ap=argparse.ArgumentParser(prog='bb.cmd open')
    ap.add_argument('course',nargs='?')
    ap.add_argument('--settings')
    ap.add_argument('--site');ap.add_argument('--term');ap.add_argument('--slot')
    ap.add_argument('--wait',type=int,default=0)
    a=ap.parse_args(args)
    require(0<=a.wait<=160,'等待时间需在 0 到 160 秒内。')
    block=None
    if a.settings:
        from policy7 import parse_profile
        require(not (a.course or a.term or a.slot or a.site),'使用教师设置时，课程和入口只从设置中读取。')
        src=Path(a.settings).resolve()
        require(src.is_relative_to(PRIVATE.resolve()) and src.is_file() and src.stat().st_size<132000,
                '请把批改设置保存为项目内 .bb-private 目录下的 UTF-8 文本。')
        text=src.read_text(encoding='utf-8-sig')
        profile=parse_profile(text)
        block=text[text.index('【批改设置】'):text.index('【设置结束】')+len('【设置结束】')]
        a.course=profile['course'];a.term=profile['term'] or None
        a.slot=profile['slot'] or None;a.site=profile['site'] or None
        if sim:require(a.course=='示例课程' and not a.site,'模拟环境仅允许示例课程，不填学校网址。')
    course=(a.course or ('示例课程' if sim else '')).strip().strip('《》').strip()
    require(course and len(course)<=180 and not any(ord(x)<32 for x in course),'课程名称无效。')
    site=a.site
    if site:
        u=urlsplit(site)
        require(u.scheme=='https' and u.hostname and not (u.username or u.password or u.query or u.fragment)
            and '\\' not in site and not any(ord(x)<33 for x in site),'请用学校公开的 HTTPS 入口，去掉登录参数。')
    if sim:course='示例课程';site='https://example.invalid/'
    data={'kind':'simulation' if sim else 'live','course':course,'site':site,'term':a.term,'slot':a.slot}
    if block:data['teacher_text']=block
    home,exists=new_session(data)
    if not exists:start_window(home,sim)
    result={'window':'reused' if exists else 'opened','course':course,'temporary':True,
            'next':'inventory','synthetic':sim,'web_write':False}
    if sim or a.wait:result.update(remote(home,'inventory',wait=a.wait))
    return result

def batchout(home):
    batch=home/'batch.json'
    require(batch.is_file(),'当前窗口尚未完成采集。')
    value=read(batch)
    p=Path(value['out']).resolve()
    require(p.is_relative_to(PRIVATE.resolve()) and (p/'manifest.json').is_file(),'课程目录不匹配。')
    return p

def command(op,argv):
    if op in ('open','simulate'):return begin(argv,op=='simulate')
    if op=='practice':
        from host6 import practice
        return practice()
    home=current()
    request=read(home/'request.json')
    kind=request['kind']
    if op=='close':
        result=remote(home,'close')
        if live(home):return {'closing':True}
        if current(True)==home:ACTIVE.unlink(missing_ok=True)
        return result
    if op=='inventory':
        p=argparse.ArgumentParser(prog='bb.cmd inventory')
        p.add_argument('--wait',type=int,default=0)
        a=p.parse_args(argv)
        require(0<=a.wait<=160,'等待时间需在 0 到 160 秒内。')
        return remote(home,'inventory',timeout=500,wait=a.wait)
    if op=='take':
        require(argv,'请传入选定的项目编号，或在老师指定整门课程时用 all。')
        if 'teacher_text' in request:
            from policy7 import select_items,parse_profile
            require(argv[0]=='selected','已设置教师范围，只能用 take selected。')
            require((home/'inventory.json').is_file(),'请先盘点课程。')
            keys=select_items(parse_profile(request['teacher_text']),read(home/'inventory.json'))
            overrides={}
            for x in argv[1:]:
                key,sep,number=x.partition('=')
                require(sep and key in keys and key not in overrides and re.fullmatch(r'\d+(?:\.\d+)?',number),'满分补充必须对应已选项目。')
                overrides[key]=x
            argv=[overrides.get(key,key) for key in keys]
        result=remote(home,'take',timeout=1800,items=argv)
        if 'out' in result:
            result.pop('out')
            if result['attempts'] and result['skipped_graded']<result['attempts']:
                from host6 import prepare
                result.update(prepare(home,batchout(home)))
        return result
    if op in ('history','web-status'):return remote(home,op)
    if op=='submit':
        require(kind in ('live','simulation'),'演练不进入平台。')
        p=argparse.ArgumentParser(prog='bb.cmd submit')
        p.add_argument('--grader-only',action='store_true',required=True)
        late=p.add_mutually_exclusive_group()
        late.add_argument('--include-late',action='store_true')
        late.add_argument('--skip-late',action='store_true')
        p.add_argument('--with-feedback',action='store_true')
        p.add_argument('check')
        a=p.parse_args(argv)
        require(re.fullmatch('[0-9a-f]{8}',a.check),'需要 finish 返回的本批校验码。')
        return remote(home,op,graderOnly=a.grader_only,check=a.check,late=a.include_late,
                      skipLate=a.skip_late,withFeedback=a.with_feedback)
    if op=='status' and not (home/'batch.json').exists():
        return {'course':read(home/'request.json')['course'],'window':live(home),'busy':pulse(home).get('busy'),
                'next':'take' if (home/'inventory.json').exists() else 'inventory'}
    from host6 import local
    return local(home,batchout(home),op,argv)
