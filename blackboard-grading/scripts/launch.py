"""Find a usable Node on PATH without changing the user's installation."""
import sys,os,subprocess,json,shutil,platform
from pathlib import Path
from grade import doctor
HERE=Path(__file__).resolve().parent

def select():
    candidates=[]
    fn='node.exe' if os.name=='nt' else 'node'
    for folder in os.environ.get('PATH','').split(os.pathsep):
        if not folder:continue
        base=Path(folder.strip('"'))
        if not base.is_absolute():continue
        f=base/fn
        if f.is_file() and f not in candidates:candidates.append(f)
    bundled=Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin'/fn
    if bundled.is_file() and bundled not in candidates:candidates.append(bundled)
    for f in candidates:
        env={**os.environ,'PYTHON':sys.executable,'PYTHONUTF8':'1'}
        roots=[str(x) for x in (f.parent/'node_modules',f.parent.parent/'node_modules',f.parent.parent/'lib'/'node_modules') if x.is_dir()]
        if roots:env['NODE_PATH']=os.pathsep.join(roots+([env['NODE_PATH']] if env.get('NODE_PATH') else []))
        try:
            p=subprocess.run([str(f),str(HERE/'runner.js'),'--doctor'],env=env,timeout=15,capture_output=True,encoding='utf8')
            info=json.loads(p.stdout)
            if info['playwrightCore'] and int(info['node'].split('.')[0])>=18:
                return f,env,{k:v for k,v in info.items() if k!='python'}
        except (OSError,ValueError,subprocess.SubprocessError):continue
    return None,None,{'playwrightCore':False}

def main():
    from argparse import ArgumentParser
    p=ArgumentParser(description='检查环境、运行本地夹具或启动独立交互窗口')
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument('--doctor',action='store_true');g.add_argument('--web-test',type=Path)
    g.add_argument('--bench',type=Path,help='本地模拟 10 个项目、182 次提交，需指定新目录')
    g.add_argument('--open',type=Path,help='独立浏览器模式的配置文件')
    p.add_argument('--allow-grader',action='store_true')
    a=p.parse_args()
    node,env,info=select()
    if a.doctor:
        print(json.dumps({'local':doctor(),'standalone':info},ensure_ascii=False));return 0
    if not node:sys.exit('独立窗口需要安装含 playwright-core 的 Node.js 18+ 环境。侧栏流程不受影响。')
    if a.web_test or a.bench:
        dest=a.web_test or a.bench
        if dest.exists():sys.exit('指定尚不存在的测试目录')
        return subprocess.call([str(node),str(HERE/('ui_test.js' if a.web_test else 'bench4.js')),str(dest.resolve())],env=env)
    return subprocess.call([str(node),str(HERE/'runner.js'),str(a.open.resolve())]+(['--allow-grader'] if a.allow_grader else []),env=env)
if __name__=='__main__':raise SystemExit(main())
