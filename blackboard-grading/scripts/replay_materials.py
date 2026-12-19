"""Offline, synthetic cross-runtime test. Never opens a real browser or student file."""
import json,sys,subprocess,io,zipfile,re
from pathlib import Path
from tempfile import TemporaryDirectory
from intake import intake, public_cache
from materials import load,write
from evidence import data, blocks, resume_sheet
from pack import pack
from series import summarize
HERE=Path(__file__).resolve().parent
def js(payload):
    body="""const bb=require('./original'),dl=require('./download'),x=JSON.parse(require('fs').readFileSync(0,'utf8')),
 s=bb.roster(x.scope,x.raw),j=dl.plan(s,x.cache),q=dl.summary(j)
 for(const t of j.tasks)if(t.want.length){t.group.path=t.group.k+'.zip';t.state='saved'}
 if(x.ticket)bb.stage(dl.selected(j),x.ticket)
 console.log(JSON.stringify([dl.receipt(j),bb.manifest(dl.selected(j)),q]))"""
    return json.loads(subprocess.run(['node','-e',body],cwd=HERE,input=json.dumps(payload).encode(),check=True,capture_output=True).stdout)
def archive(members):
    f=io.BytesIO()
    with zipfile.ZipFile(f,'w',zipfile.ZIP_DEFLATED) as z:
        for n,d in members.items():z.writestr(n,d)
    return f.getvalue()
def packrow(title,name,uid,hour,files,comment='此作业没有学生注释。',missing=False):
    tm='2026-05-06-%02d-03-04'%hour
    root=title+'_'+uid+'_'+tm
    paths={root+'_'+n:v for n,v in files.items()}
    meta=['名称: '+name+' ('+uid+')','作业: '+title,'提交日期: 2026年5月6日 星期三 '+('上午' if hour<12 else '下午')+('%02d时03分04秒 CST'%(hour%12 or 12)),
          '当前成绩: 需要评分','','提交字段:','此作业没有学生提交文本数据。','','评论:',comment,'','文件:']
    for n in paths:meta.extend(['\t原始文件名: demo','\t文件名: '+n])
    if missing:paths={}
    return {root+'.txt':'\n'.join(meta),**paths}
def run(root):
    dest=root/'demo';source=root/'receipt.json'
    s=load(HERE.parent/'assets/replay.example.json')['scope']
    first,second=s['items']['A'][0],s['items']['B'][0]
    def row(title,who,hour=9,late=False):
        return dict(item=title,txt=who,stamp='2026年5月6日 %02d:03:04'%hour+('逾期' if late else ''))
    rows=[row(second,'样例乙 (尝试 2，共 2 个)',14,True),row(first,'样例甲'),row(first,'样例丙')]
    rawlog='时间\t测量\n'+'\n'.join(str(x)+'\t'+str(x*2) for x in range(150))
    payload={'scope':s,'raw':rows,'cache':{}}
    a,manifest,plans=js(payload)
    write(source,a)
    doc=archive({'word/document.xml':'<document><p><r><t>实践分析</t></r></p></document>'})
    afiles=packrow(first,'样例甲','u100',9,{'log.txt':rawlog,'two.zip':archive({'../unsafe.py':'\nalpha=1\nraise Exception("do not run")'})},'本次为最新版')
    afiles.update(packrow(first,'样例丙','u101',9,{'a.txt':'样例丙 u101 结论成立'}))
    write(root/'A.zip',archive(afiles))
    write(root/'B.zip',archive(packrow(second,'样例乙','u102',14,{'a.docx':doc})))
    result=intake(source,dest,1)
    assert not result['issues'] and result['attempts']==3 and result['parsed']==4 and not (root/'unsafe.py').exists()
    assert load(dest/'manifest.json')==manifest
    cards=[data(dest,x['ref']) for x in manifest['rows']]
    assert '样例丙' not in str(cards) and 'u101' not in str(cards) and '实践分析' in str(cards)
    assert any(c['comment']=='本次为最新版' for c in cards)
    source_card=next(c for c in cards if c['comment'])
    original=load(dest/'private/current.json')[source_card['ref']]
    assert list(blocks(dest,source_card,original,True,'F2',False,'2-2'))[-1]=='[F2:L2] alpha=1'
    assert any(c['attempt']==2 and c['late'] for c in cards)
    summary=next(f['summary'] for c in cards for f in c['files'] if f['summary'])
    assert '150 行' in summary and '298@L151' in summary and '均值 149' in summary
    assert not summarize([{'t':'ab = 2\nprint(ab)'}])
    assert not summarize([{'t':rawlog+'\n'+'推导过程\n'*80}])
    assert intake(source,dest,1)['parsed']==0
    payload['cache']=public_cache(dest/'private')
    rec,unused,tasks=js(payload)
    assert all(t[1]=='reuse' for t in tasks)
    write(source,rec)
    assert intake(source,dest,1)['cards_changed']==0
    payload['cache']=public_cache(dest/'private',True)
    retimed=json.loads(json.dumps(payload))
    retimed['raw'][0]['stamp']=retimed['raw'][0]['stamp'].replace('逾期','')
    assert sum(t[2] for t in js(retimed)[2])==1
    changed=json.loads(json.dumps(payload))
    changed['scope']['items']['A'][0]='另一项习题'
    for row_item in changed['raw']:
        if row_item['item']==first:row_item['item']='另一项习题'
    assert js(changed)[2][0][2]==2
    rows.append(row(first,'样例丁',0))
    inc,manifest,tasks=js(payload)
    assert sum(t[2] for t in tasks)==1
    write(source,inc);write(root/'A.zip',archive(packrow(first,'样例丁','u103',0,{'answer.md':'解答见正文'})))
    result=intake(source,dest,1)
    assert result['parsed']==result['cards_changed']==1 and result['attempts']==4
    assert manifest==load(dest/'manifest.json')
    # A rerun can have zero new files but still contain unfinished reviews.
    grades=load(dest/'unscored.json');saved=dest/'scores.json'
    grades[0].update(score=5,reason='步骤可核')
    grades[1]['score']=0
    grades[3].update(score=1,stamp='obsolete')
    write(saved,grades)
    result=intake(source,dest,1,resume=saved)
    assert result['cards_changed']==0 and result['scores_kept']==result['pending']==2
    combined=load(dest/'continued.json')
    assert [r['score'] for r in combined]==[5,0,None,None] and combined[0]['reason']=='步骤可核'
    status=subprocess.run([sys.executable,'-B','-X','utf8','evidence.py','study','--out',str(dest),'--pending',str(saved)],cwd=HERE,capture_output=True,check=True).stdout.decode('utf8')
    assert '2 records' in status and grades[2]['ref'] in status and grades[1]['ref'] not in status
    assert load(saved)==grades
    payload['ticket']=pack(manifest,[{'ref':r['ref'],'score':5} for r in manifest['rows']])
    js(payload)
    write(root/'A.zip',archive(packrow(first,'样例丁','u103',0,{'answer.md':'内容已更新'})))
    result=intake(source,dest,1)
    assert result['cards_changed']==1 and result['parsed']==1
    assert [r['score'] for r in resume_sheet(dest,saved)]==[None,0,None,None]
    write(root/'A.zip',archive(packrow(first,'样例丁','u103',0,{'answer.md':'missing'},missing=True)))
    assert intake(source,dest,1)['hold']==1
    write(root/'A.zip',archive(packrow(first,'姓名不符','u103',0,{'answer.md':'invalid'})))
    wrong=intake(source,dest,1)
    assert wrong['issues'].get('A')=='browser_zip_mismatch' and wrong['attempts']==1
    print('离线解析通过：同秒、重交、逾期、行号、缓存、增量、续批、内容替换、缺件、身份冲突、评分交接')
if __name__=='__main__':
    with TemporaryDirectory() as d:run(Path(d))
