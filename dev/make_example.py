"""Generate a completely synthetic teacher preview without reading any course directory."""
from pathlib import Path
import sys,json
from tempfile import TemporaryDirectory
APP=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(APP/'blackboard-grading/scripts'))
from policy7 import parse_profile,per_item,scaled,apply_edits
from review4 import render
def generate():
    """Return the fixed example as bytes with the release's CRLF line endings."""
    config=parse_profile("""【批改设置】
课程｜虚构课堂
范围｜本人全部待评
题型｜计算与推导
评分要求｜核对建模、关键推导和结论。等价方法给同样分数。
换算｜线性换算
区间｜80~100
零分｜保留零分
小数位｜1
迟交｜单列复核
低分复核｜60
重交｜按平台最新计分尝试
流程｜直接生成复核稿
学生反馈｜随分提交
反馈对象｜有扣分的作业
反馈内容｜原因与建议
反馈字数｜300
讲评汇总｜按评分点
项目例外｜阶跃响应实验｜实验报告｜沿用｜仅本地预览｜报告只看有效记录与分析 80%、标注一致性 20%。
【设置结束】""")
    plan={'items':{}}
    manifest={'scope':{'course':'批注与扣分示例','term':'虚构课堂','items':{}},'rows':[]}
    src=json.loads((APP/'blackboard-grading/assets/lesson.example.json').read_bytes())
    labels={'1':['斜率','截距'],'2':['代入步骤','计算结果'],'R':['过程和分析','图表标注']}
    for k,s in src['items'].items():
        title,maximum={'A':('两点确定直线',10),'B':('阶跃响应实验',100)}[k]
        manifest['scope']['items'][k]=[title,maximum]
        spec={'teacher':per_item(config,title),'title':title,'maximum':maximum,'kind':s['kind'],'questions':[]}
        for q in s['questions']:
            criteria=[{**c,'label':x} for c,x in zip(q['criteria'],labels[q['id']])]
            spec['questions'].append({'id':q['id'],'source':{'max':q['max']},'answer':{'criteria':criteria}})
        plan['items'][k]=spec
    examples=[
       ('A',False,[([3,2],'用两点求出的斜率和截距都正确。',''),([1,3],'结果 11 正确，代入过程写得简略。','计算结果正确。请在结果前写出把横坐标代入直线方程的步骤，便于核对')]),
       ('A',False,[([3,2],'已验算两个给定点。',''),([2,3],'代入和计算结果正确。','')]),
       ('B',True,[([76,18],'记录了峰值，但没有说明调节过程。时间轴缺单位。','请在时间轴补上单位，并说明曲线在峰值之后如何回到稳态')]),
       ('A',False,[([0,0],'给出的直线不经过任一给定点。','请用纵坐标差和横坐标差计算斜率，再代入一个已知点求截距'),([0,0],'未代入题目给出的横坐标，结果不正确。','请检查题目指定的横坐标，并写出代入过程')])]
    records=[]
    for i,(k,late,detail) in enumerate(examples,1):
        spec=plan['items'][k]
        raw=sum(sum(x[0]) for x in detail)
        values={q['id']:dict(points=x[0],reason=x[1],student=x[2],loc=['示例作答 · 第 '+str(j+1)+' 处']) for j,(q,x) in enumerate(zip(spec['questions'],detail))}
        ref=f'{i:08x}'
        manifest['rows'].append(dict(ref=ref,k=k,late=late,time='20260916120'+str(i)+'00',attempt=1))
        score,penalty,flag=scaled(raw,spec['maximum'],spec['maximum'],spec,late)
        records.append(dict(ref=ref,k=k,code=str(i),score=score,raw=raw,maximum=spec['maximum'],late=flag,penalty=penalty,details=values,flags=[]))
    with TemporaryDirectory() as d:
        p=Path(d);(p/'private').mkdir();(p/'private/current.json').write_text('{}',encoding='utf8')
        report=apply_edits(p,{'run':'synthetic-demo-v0.7'},plan,manifest,records)
        summary=dict(run='虚构样例',expected=len(records),complete=len(records),questions_left=0,not_imported=0,unavailable={},demo=True,**report)
        render(p,manifest,plan,records,summary)
        return (p/'v4-review.html').read_text(encoding='utf-8').replace('\n','\r\n').encode('utf-8')
