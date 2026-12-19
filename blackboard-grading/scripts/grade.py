"""Blackboard v0.7. All commands are local grading or drafting, never LMS writes."""
import sys, os, json, argparse, time, shutil, collections
from pathlib import Path
from common4 import require,canonical,load,word,read_exact,Meter,workspace,event,scope_id
from intake import public_cache
from bank import resolve, bank_export, bank_import, match_assets
from session4 import ingest,build,now,describe,report
from profile4 import stats,compute
from packets import next_text,mark,inspect,packet_images,find_text

def doctor():
    import importlib.util
    deps={x:bool(importlib.util.find_spec(x)) for x in ['fitz','PIL','numpy','pillow_heif','tiktoken']}
    from driver5 import locate
    return {'v':'0.7','python':sys.version.split()[0],'node':bool(shutil.which('node')),
        'isolated_cli':bool(locate()),
        'documents':deps,'rar':bool(shutil.which('bsdtar') or os.name=='nt' and shutil.which('tar.exe')),
        'ocr_engine':bool(shutil.which('powershell.exe') or shutil.which('tesseract')),
        'input_meter':Meter().unit,'web_write':False}

def listing(out):
    if not (out/'private'/'prepared.json').exists():
        rollup=load(out/'summary.json')
        return {**{k:rollup[k] for k in ('expected','not_imported','unavailable','attempts','hold')},
                'next':'build' if rollup['attempts'] else 'ingest'}
    state,plan,marks=now(out)
    rows=[]
    for r in state['records']:
        if 'already_graded' in r['flags']:continue
        held=[q for q,key in r['keys'].items() if key in marks and marks[key]['points'] is None]
        if r['flags'] or held or r['visual_only']:
            rows.append([r['code'],r['k'],r['flags'],held,r['visual_only']])
    return {**describe(state,marks),'code_item_issues_held_visual':rows}

def args_parser():
    p=argparse.ArgumentParser(description='Blackboard 本地按题批改。所有命令都不会提交网页成绩。')
    sub=p.add_subparsers(dest='cmd',required=True)
    def tool(name,help_,outfile=True):
        a=sub.add_parser(name,help=help_)
        if outfile:a.add_argument('--out',type=Path,required=True,help='ingest 返回的账号及课程工作目录')
        return a
    tool('doctor','查看本地依赖',False)
    tool('demo','一次运行合成样例',False)
    tool('model-check','用虚构图做一次模型端验证，消耗一次用量',False).add_argument('--engine',choices=['app','exec'],default='app')
    tool('guide','显示每个得分点匹配的阅读策略')
    a=tool('handoff','仅交给录分程序的最小结果，默认输出汇总')
    a.add_argument('--ticket',action='store_true')
    a=tool('remember-submitted','根据本批网页成功回执记住已评尝试，跨评分者去重')
    a.add_argument('saved',type=Path)
    a=tool('solve','只对未命中题库的完整题面解题，同时生成阅读策略')
    a.add_argument('plan',type=Path)
    a.add_argument('--engine',choices=['app','exec'],default='app')
    for cmd,title in [('auto','启动独立上下文连续评阅'),('step','同一聊天的批量评阅和补读'),('profile5','离线统计实际选段和图页')]:
        a=tool(cmd,title)
        a.add_argument('--k');a.add_argument('--code');a.add_argument('--review',action='store_true')
        a.add_argument('--limit',type=int,default=18);a.add_argument('--budget',type=int,default=17000)
        a.add_argument('--image-limit',type=int,default=16);a.add_argument('--thumb',type=int,default=500)
        a.add_argument('--detail',type=int,default=1450);a.add_argument('--ratio',type=float,default=.45)
        a.add_argument('--gap',type=int,default=560)
        a.add_argument('--max-more',type=int,default=2);a.add_argument('--full',action='store_true')
        a.add_argument('--page-first',action='store_true');a.add_argument('--figures',action='store_true')
        a.add_argument('--preview-scans',action='store_true',help='纯图片也先看缩略图，再取高清页')
        if cmd=='step':a.add_argument('--save',help='上一包回复的 JSON 文件，- 表示标准输入')
        if cmd=='auto':
            a.add_argument('--engine',choices=['app','exec'],default='app')
            a.add_argument('--context',type=int,default=48000,help='自动换临时上下文的目标大小')
            a.add_argument('--effort',choices=['low','medium','high'],default='medium')
            a.add_argument('--jobs',type=int,default=min(8,max(1,(os.cpu_count() or 2)//2)))
            a.add_argument('--plan',type=Path,help='从完整题面或已解题库建立任务')
            a.add_argument('--max-calls',type=int,default=0,help='本轮限制评阅请求次数，默认不限制')
            a.add_argument('--timeout',type=int,default=450)
            a.add_argument('--progress',action='store_true')
    a=tool('cache','读取同一账号、课程的下载缓存',False)
    a.add_argument('scope',type=Path);a.add_argument('--root',type=Path,required=True);a.add_argument('--refs',action='store_true')
    a=tool('ingest','自动分配工作区，解析回执中的材料',False)
    a.add_argument('receipt',type=Path);a.add_argument('--root',type=Path,required=True)
    a.add_argument('--supplement',action='store_true',help='将绑定主批次的补件分开处理，共用已批记录')
    a.add_argument('--jobs',type=int,default=min(8,max(1,(os.cpu_count() or 2)//2)));a.add_argument('--rebuild',action='store_true')
    a.add_argument('--plan',type=Path);a.add_argument('--remember',action='store_true')
    a=tool('outline','按本批项目生成待填题面清单')
    a.add_argument('target',type=Path);a.add_argument('--library')
    for cmd in ('probe','build'):
        a=tool(cmd,'查题库，列出需解的题' if cmd=='probe' else '建立按题任务和材料索引')
        a.add_argument('plan',type=Path)
        if cmd=='build':
            a.add_argument('--remember',action='store_true');a.add_argument('--refresh',action='store_true')
    for cmd in ('bank-export','bank-import'):
        a=tool(cmd,'导出当前题库' if cmd=='bank-export' else '导入单独提供的题库')
        a.add_argument('file',type=Path)
    a=tool('match','按教师附件哈希找题库中的参考解，生成候选方案')
    a.add_argument('catalog',type=Path);a.add_argument('target',type=Path)
    a.add_argument('--reports',type=Path,help='仅在当前教师确认沿用对应报告细则后合入')
    tool('status','进度、待处理异常和只有图片的提交')
    a=tool('warm','并行准备待评扫描页和图片，只在本地缓存')
    a.add_argument('--k');a.add_argument('--width',type=int,default=1100)
    a.add_argument('--jobs',type=int,default=min(8,max(1,(os.cpu_count() or 2)//2)))
    a.add_argument('--figures',action='store_true');a.add_argument('--review',action='store_true')
    a=tool('tables','按表头分组，列出供核实的信号对应建议')
    a.add_argument('--k')
    def batching(a):
        a.add_argument('--code')
        a.add_argument('--k');a.add_argument('--q');a.add_argument('--review',action='store_true')
        a.add_argument('--limit',type=int,default=10);a.add_argument('--budget',type=int,default=12000)
        a.add_argument('--part',type=int,default=1)
        a.add_argument('--full',action='store_true');a.add_argument('--known',action='store_true')
    batching(tool('next','只读下一组未评题目'))
    a=tool('turn','一次完成上一包保存、下一包读取和必要图页准备')
    a.add_argument('--save',metavar='FILE',help='上一包的 @包号及评分行，- 代表标准输入')
    a.add_argument('--page',nargs=2,metavar=('TOKEN','N'),help='继续上次长文本，不提交任何分数')
    a.add_argument('--images',choices=['scan','figures','none'],default='scan')
    a.add_argument('--image-limit',type=int,default=8)
    a.add_argument('--width',type=int,default=1100)
    a.add_argument('--k');a.add_argument('--q');a.add_argument('--code')
    a.add_argument('--review',action='store_true');a.add_argument('--full',action='store_true')
    a.add_argument('--limit',type=int,default=14);a.add_argument('--budget',type=int,default=11000)
    a=tool('stream','启动连续批改，一次保存并直接读取下一组')
    a.add_argument('--code')
    a.add_argument('--k');a.add_argument('--q');a.add_argument('--review',action='store_true')
    a.add_argument('--limit',type=int,default=14);a.add_argument('--budget',type=int,default=11000)
    a.add_argument('--full',action='store_true')
    a=tool('save','一次性保存同包题分和依据')
    a.add_argument('file',type=str,help='按题结果文件或 - 代表标准输入')
    a.add_argument('--revise',action='store_true');a.add_argument('--more',action='store_true')
    batching(a)
    a=tool('show','按本地编号查正文、原始行、图片或指标')
    a.add_argument('code');a.add_argument('--mode',choices=['full','summary','view','exact','metrics'],default='full')
    a.add_argument('--loc');a.add_argument('--lines');a.add_argument('--width',type=int,default=1200)
    a=tool('images','按评阅包批量提取扫描件及图像，按文件内容和页码去重')
    a.add_argument('token');a.add_argument('--part',type=int,default=1);a.add_argument('--width',type=int,default=1100)
    a.add_argument('--limit',type=int,default=8);a.add_argument('--figures',action='store_true')
    a=tool('find','按数值或短语返回原文附近的上下文')
    a.add_argument('code');a.add_argument('text');a.add_argument('--loc')
    a.add_argument('--radius',type=int,default=85);a.add_argument('--limit',type=int,default=8)
    a=tool('result','汇总成个人成绩，默认只输出统计')
    a.add_argument('--ticket',action='store_true',help='输出与本轮清单绑定的评分者分数向量')
    a=tool('stats','查看最近一次导入以来的本地步骤、评阅文本量和独立执行器计时')
    a.add_argument('--all',action='store_true',help='合计所有本地批次')
    a=tool('profile','在本地对比文本量并估计剩余评阅包，不输出答卷')
    a.add_argument('--limit',type=int,default=14);a.add_argument('--budget',type=int,default=11000)
    a.add_argument('--images',choices=['scan','figures','none'],default='scan')
    a.add_argument('--image-limit',type=int,default=8)
    return p

def perform(a):
    cmd=a.cmd
    if cmd=='doctor':return doctor()
    if cmd=='model-check':
        from driver5 import check_cli
        return check_cli(a.engine)
    if cmd=='demo':
        from trial4 import demo
        return demo()
    if cmd=='cache':
        src=read_exact(a.scope);s=src.get('scope',src)
        base=workspace(a.root,s)/'private'
        return public_cache(base,a.refs) if (base/'ledger.json').exists() else {}
    if cmd=='ingest':
        if a.supplement:
            d=read_exact(a.receipt)
            require(d.get('direct') and d.get('groups')==[],'补件回执仅可含单独绑定的 direct 尝试')
        r=ingest(a.root/'private-supplements' if a.supplement else a.root,a.receipt,max(1,min(a.jobs,12)),a.rebuild)
        if a.plan and r['attempts']:
            r['reading']=build(Path(r['out']),a.plan,a.remember)
        return r
    out=a.out
    if cmd=='guide':
        from reading5 import plans
        return plans(now(out)[1])
    if cmd=='solve':
        from app5 import run
        return run(out,plan=a.plan,engine=a.engine,solve_only=True)
    if cmd=='handoff':
        from flow5 import handoff
        return handoff(out,a.ticket)
    if cmd=='remember-submitted':
        from intake import save_receipts
        return save_receipts(out,read_exact(a.saved))
    if cmd in ('step','auto','profile5'):
        from flow5 import create_config,send_step,profile
        cfg={key:getattr(a,key) for key in create_config()}
        if cmd=='profile5':return profile(out,**cfg)
        if cmd=='step':
            msg=(json.load(sys.stdin) if a.save=='-' else read_exact(a.save)) if a.save else None
            return send_step(out,msg,**cfg)
        from app5 import run
        def notify(d):print(canonical(d),file=sys.stderr,flush=True)
        return run(out,plan=a.plan,engine=a.engine,context=a.context,effort=a.effort,timeout=a.timeout,
                   max_calls=a.max_calls,progress=notify if a.progress else None,jobs=a.jobs,**cfg)
    if cmd=='outline':
        m=load(out/'manifest.json');s=m['scope'];active={r['k'] for r in m['rows']}
        payload={'schema':'bb-plan/4','library':a.library or s['course_id'],
                 'items':{k:{'title':title,'kind':'exercise','questions':[{'id':'1','prompt':'','max':top,'assets':[]}]} for k,(title,top) in s['items'].items() if k in active}}
        with a.target.open('x',encoding='utf8') as target:json.dump(payload,target,ensure_ascii=False,indent=2)
        return {'items':len(payload['items']),'scope':scope_id(s)}
    if cmd=='probe':return resolve(out,a.plan,probe=True)
    if cmd=='build':return build(out,a.plan,a.remember,a.refresh)
    if cmd=='bank-export':return bank_export(out,a.file)
    if cmd=='bank-import':return bank_import(out,a.file)
    if cmd=='match':return match_assets(out,a.catalog,a.target,a.reports)
    if cmd=='status':return listing(out)
    if cmd=='tables':
        from control import inventory
        return inventory(out,a.k)
    if cmd=='stats':
        result=stats(out,a.all)
        if (out/'private/prepared.json').is_file():
            from driver5 import session_stats
            result['isolated_model_current_run']=session_stats(out)
            if a.all:result['isolated_model_all_runs']=session_stats(out,True)
            result['includes_model_usage']=bool(result['isolated_model_current_run']['usage'])
        return result
    if cmd=='profile':return compute(out,a.budget,a.limit,mode=a.images,image_limit=a.image_limit)
    if cmd=='warm':
        from views4 import warm
        return warm(out,a.k,a.jobs,a.width,a.figures,a.review)
    if cmd=='turn':
        from turn4 import exchange
        text=(sys.stdin.read() if a.save=='-' else Path(a.save).read_text(encoding='utf-8-sig')) if a.save else None
        return exchange(out,text,page=a.page,k=a.k,q=a.q,code=a.code,review=a.review,full=a.full,
            mode=a.images,image_limit=a.image_limit,width=a.width,budget=a.budget,limit=a.limit)
    if cmd=='result':return report(out,a.ticket)
    if cmd=='stream':
        from stream4 import loop
        loop(out,dict(k=a.k,q=a.q,review=a.review,limit=a.limit,budget=a.budget,full=a.full,code=a.code))
        return None
    if cmd=='images':return packet_images(out,a.token,a.width,a.part,a.limit,a.figures)
    if cmd in ('show','find'):
        t=time.perf_counter()
        s=find_text(out,a.code,a.text,a.radius,a.limit,a.loc) if cmd=='find' else inspect(out,a.code,a.loc,a.mode,a.width,a.lines)
        meter=Meter()
        event(out,'show',t,size=meter.size(s),unit=meter.unit)
        return s
    meter=Meter();prefix=''
    if cmd=='save':
        text=sys.stdin.read() if a.file=='-' else Path(a.file).read_text(encoding='utf-8-sig')
        r=mark(out,text,a.revise,meter)
        if not a.more:return r
        prefix=canonical(r)+'\n'
    return prefix+next_text(out,meter,part=a.part,budget=a.budget,limit=a.limit,k=a.k,code=a.code,
                            q=a.q,review=a.review,full=a.full,known=a.known)

def main():
    a=args_parser().parse_args()
    try:r=perform(a)
    except (TypeError,KeyError,ValueError,FileNotFoundError,IndexError,PermissionError) as e:
        print('未完成。'+str(e),file=sys.stderr);return 1
    if r is not None:print(r if type(r) is str else canonical(r))
    if a.cmd in ('auto','solve') and r.get('complete_run') is False:return 3
    return 2 if a.cmd=='ingest' and (r['unavailable'] or r['hold']) else 0
if __name__=='__main__':raise SystemExit(main())
