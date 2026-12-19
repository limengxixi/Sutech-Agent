"""Single agent entry point. No credentials, global installations or agent-specific APIs."""
import json,os,sys,time,subprocess
from pathlib import Path
import runtime6 as rt

def main(argv):
    started=time.perf_counter()
    op=argv[0] if argv else 'ready'
    rest=argv[1:]
    if op=='share':
        from export6 import archive
        return archive(rt.APP,rt.APP/'share'/('blackboard-grading-v0.7-'+time.strftime('%Y%m%d-%H%M%S')+'.zip'))
    if op=='kit':return rt.kit()
    v,install=rt.install(force=op=='repair',verify=op in ('ready','ready-web','check','open','practice','repair'))
    br=rt.configure(browser_required=op in ('open','ready-web','web-test','bench','simulate','feedback-test'))
    if op in ('ready','ready-web','check','repair'):
        if op=='ready-web' and br:rt.write(rt.RUN/'browser.ready',{'browser':br.name})
        return dict(version='0.7',ok=True,components=v,setup=install or 'cached',browser=br.name if br else 'on-demand',
                    mode='current-client',elapsed=round(time.perf_counter()-started,3))
    if op in ('demo','self-test','bench','web-test'):
        arg='--'+op if op in ('bench','web-test') else op
        raise SystemExit(subprocess.call([sys.executable,'-B','-X','utf8',str(rt.APP/'启动.py'),arg,*rest]))
    if op=='feedback-test':
        raise SystemExit(subprocess.call([str(rt.NODE),str(rt.SCRIPTS/'feedback7_test.js')]))
    from bridge6 import command
    return command(op,rest)

if __name__=='__main__':
    try:
        value=main(sys.argv[1:])
        if value is not None:print(json.dumps(value,ensure_ascii=False,separators=(',',':'),allow_nan=False))
    except (OSError,ValueError,RuntimeError,KeyError,rt.SetupError,subprocess.SubprocessError) as e:
        print(json.dumps(dict(ok=False,error=str(e)[:600]),ensure_ascii=False))
        sys.exit(2)
