"""One command to check the local installation and run the three offline fixtures."""
from pathlib import Path
import importlib.util,subprocess,sys,os,shutil
if __name__=='__main__':
    here=Path(__file__).resolve().parent
    print('Python',sys.version.split()[0])
    if sys.version_info<(3,9):sys.exit('需要 Python 3.9 或更新版本')
    node=shutil.which('node')
    if not node:sys.exit('未找到 Node.js，需运行 JavaScript 回放')
    for label,module in [('PDF','fitz'),('图片','PIL'),('HEIC','pillow_heif'),('NPZ','numpy')]:
        print(label,'可用' if importlib.util.find_spec(module) else '未检测到 '+module)
    print('RAR',bool(shutil.which('bsdtar') or os.name=='nt' and shutil.which('tar.exe')))
    for task in [[node,'replay_download.js'],[sys.executable,'-B','-X','utf8','replay_materials.py'],[node,'replay.js']]:
        subprocess.run(task,check=True,cwd=here,env={**os.environ,'PYTHONUTF8':'1','PYTHON':sys.executable})
    for fn in ('tests4.py','tests5.py','tests7.py','trial4.py'):
        subprocess.run([sys.executable,'-B','-X','utf8',str(here/fn)],check=True,env={**os.environ,'PYTHONUTF8':'1','PYTHON':sys.executable})
    print('离线回放、历史兼容测试、课程设置、反馈规则与模拟课堂均已通过。使用虚构数据，未登录教学平台。')
