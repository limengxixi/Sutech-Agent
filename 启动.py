"""Shareable launcher. Uses the user's interpreter, never reads credentials."""
from pathlib import Path
import sys,subprocess,os
ROOT=Path(__file__).resolve().parent
def main():
    flags=sys.argv[1:] or ['--doctor']
    name='grade.py'
    if flags[0] in ('--open','--web-test','--bench','--doctor'):name='launch.py'
    if flags[0]=='self-test':name='self_test.py';flags=flags[1:]
    script=ROOT/'blackboard-grading/scripts'/name
    return subprocess.call([sys.executable,'-B','-X','utf8',str(script),*flags],
                          env={**os.environ,'PYTHONUTF8':'1','PYTHONDONTWRITEBYTECODE':'1'})
if __name__=='__main__':raise SystemExit(main())
