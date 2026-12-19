"""Isolated teacher-configuration and grading tests. No LMS or local school data."""
import json,unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from common4 import scale
from policy7 import parse_profile,per_item,scaled,feedback_line,explain,apply_edits,select_items,choose_pilot,recap,grading_key,hint
from pack import pack

DEFAULT="""【批改设置】
课程｜示例课程
范围｜本人全部待评
题型｜按项目判断
换算｜按平台满分
小数位｜2
迟交｜单列复核
重交｜按平台最新计分尝试
流程｜直接生成复核稿
学生反馈｜关闭
【设置结束】"""
ON='学生反馈｜随分提交\n反馈对象｜有扣分的作业\n反馈内容｜原因与建议\n反馈字数｜300'
RULE="线性换算\n区间｜80~100\n零分｜保留零分"
def setup(text=DEFAULT,title='甲'):
    return per_item(parse_profile(text),title)
def rule(teacher):
    return dict(teacher=teacher,kind='exercise',maximum=10,questions=[dict(id='1',source={'max':10},
                 answer={'criteria':[dict(label='推导',max=8,condition='内部给分条件'),dict(label='代入',max=2,condition='教师答案')]})])
def record(score=9):
    return dict(code='1',k='A',ref='12345678',score=score,raw=score,flags=[],penalty=0,details={'1':dict(points=[min(score,8),max(0,score-8)],
                reason='教师内部说明',student='请补充代入步骤。',loc=['F1:L1'])})
def manifest():
    return dict(scope=dict(site='example.invalid',term='示例',course='示例课程',course_id='demo',items={'A':['甲',10]}),
                rows=[dict(k='A',ref='12345678',attempt=2,time='20261217120000',late=False)])
def enabled():
    return setup(DEFAULT.replace('学生反馈｜关闭',ON))
class Settings(unittest.TestCase):
    def test_default(self):
        opt=setup()
        self.assertEqual(opt['feedback'],'关闭')
        self.assertNotIn('学生反馈',hint(opt))
        self.assertEqual(explain(rule(opt),record(),10),('',None))
        for raw in [0,10,21.5,33.333,51,86.5,99.7,100]:
            for top in [5,10,15.5,30,100]:
                self.assertEqual(scaled(raw,100,top,rule(opt),False)[0],scale(raw,100,top,{}))
    def test_invalid(self):
        for z in [DEFAULT.replace('题型','未知'),DEFAULT.replace('关闭','随分提交'),DEFAULT+DEFAULT,DEFAULT.replace('示例课程',''),
                  DEFAULT.replace('按平台满分',RULE.replace('80~100','99~50')),DEFAULT.replace('按平台满分',RULE.replace('80~100','80~108')),
                  DEFAULT.replace('关闭','关闭\n网址｜https://example.invalid/?secret=x'),DEFAULT.replace('小数位｜2','小数位｜3'),
                  DEFAULT.replace('关闭','关闭\n账号别名｜1234567'),DEFAULT.replace('单列复核','按满分扣分')]:
            with self.subTest(z=z),self.assertRaises(ValueError):parse_profile(z)
    def test_selection(self):
        p=parse_profile(DEFAULT.replace('本人全部待评','只改指定作业\n作业｜习题甲'))
        x=dict(key='X',title='习题 甲',state='candidate',count=1)
        self.assertEqual(select_items(p,{'items':[x,dict(x,key='Y',title='习题甲二')]}),['X'])
        for r in [[],[x,x],[dict(x,state='hidden')]]:
            with self.assertRaises(ValueError):select_items(p,{'items':r})
    def test_project(self):
        spec=DEFAULT.replace('学生反馈｜关闭',ON+'\n项目例外｜甲｜实验报告｜日期误设｜关闭｜仅评数据')
        self.assertEqual(setup(spec,'乙')['feedback'],'随分提交')
        self.assertEqual(setup(spec)['feedback'],'关闭')
        self.assertEqual(setup(spec)['late'],'日期误设')
        self.assertEqual(setup(spec)['kind'],'实验报告')
        self.assertIn('仅评数据',setup(spec)['rule'])
        self.assertNotIn('仅评数据',setup(spec,'乙')['rule'])
    def test_late(self):
        opt=setup(DEFAULT.replace('单列复核','按满分扣分\n扣分比例｜5').replace('按平台满分',RULE))
        self.assertEqual(scaled(60,100,10,rule(opt),True),(8.7,.5,'deducted'))
        self.assertEqual(scaled(0,100,10,rule(opt),True),(0,0,'deducted'))
        self.assertEqual(scaled(100,100,10,rule(opt),False),(10,0,'clear'))
        self.assertEqual(scaled(8,10,10,rule(setup()),True),(8,0,'review'))
        self.assertEqual(scaled(8,10,10,rule(dict(opt,late='日期误设')),True),(9.6,0,'ignored'))
    def test_local_range(self):
        spec=DEFAULT.replace('学生反馈｜关闭','学生反馈｜关闭\n项目例外｜甲｜沿用｜沿用｜沿用｜—\n项目换算｜甲｜线性换算｜80~100｜保留零分')
        self.assertEqual(scaled(60,100,100,rule(setup(spec)),False)[0],92)
        self.assertEqual(scaled(60,100,100,rule(setup(spec,'乙')),False)[0],60)
        with self.assertRaises(ValueError):setup(spec.replace('80~100','100~80'))
    def test_modes(self):
        o=setup(DEFAULT.replace('按平台满分',RULE))
        for raw,want in [(0,0),(1,80.2),(60,92),(98,99.6),(100,100)]:self.assertEqual(scaled(raw,100,100,rule(o),False)[0],want)
        o.update(scale='限制上下限',limits=[80,94],zero='参与换算')
        for raw,want in [(0,80),(60,80),(82,82),(100,94)]:self.assertEqual(scaled(raw,100,100,rule(o),False)[0],want)
    def test_changes(self):
        a=enabled()
        self.assertEqual(grading_key(a),grading_key(dict(a,feedback='关闭',low=70)))
        self.assertNotEqual(grading_key(a),grading_key(dict(a,rule='新口径')))
    def test_pilot(self):
        state={'records':[dict(k=k,code=str(i),flags=flags,keys={'q':i}) for i,(k,flags) in enumerate([
               ('A',['already_graded']),('A',[]),('A',[]),('A',[]),('B',[]),('C',['missing'])])]}
        self.assertEqual(choose_pilot(state,{1:{}},3),['2','4','3'])
    def test_audience(self):
        a=enabled()
        self.assertEqual(explain(rule(a),record(10),10),('',None))
        self.assertIn('满分',explain(rule(dict(a,audience='所有完整作业')),record(10),10)[0])
        only_late=dict(record(10),score=9,penalty=1)
        self.assertIn('迟交扣 1 分',explain(rule(a),only_late,10)[0])
        capped=rule(dict(a,scale='限制上下限',limits=[60,95]))
        self.assertIn('95%',explain(capped,dict(record(10),score=9.5),10)[0])
    def test_comment(self):
        a=enabled()
        text,err=explain(rule(a),record(),10)
        self.assertIsNone(err)
        self.assertIn('原始扣1分',text)
        self.assertIn('请补充代入步骤',text)
        for s in ['教师答案','教师内部说明','F1:']:self.assertNotIn(s,text)
        text,err=explain(rule(dict(a,style='扣分项与分值')),record(),10)
        self.assertIn('代入扣1分',text)
        self.assertNotIn('请补充',text)
    def test_guard(self):
        for text in ['','\t','https://example.invalid/','12345678','F1:L1','a@b.com','<script>','教师备注','超'*301]:
            with self.subTest(text=text),self.assertRaises(ValueError):feedback_line(text,300)
    def test_no_private(self):
        q=record();del q['details']['1']['student']
        self.assertTrue(explain(rule(enabled()),q,10)[1])
    def test_class(self):
        rows=[record(),record(),record(10),dict(record(),score=None)]
        r=recap(rule(dict(enabled(),recap='按评分点')),rows)
        self.assertEqual(r,{'n':3,'points':[{'q':'1','point':'代入','lost':2}]})
        self.assertIsNone(recap(rule(setup()),rows))
    def test_bind(self):
        m=manifest()
        row=dict(record(),feedback_mode='随分提交',feedback='请补充代入。',blocked=[])
        a=pack(m,[row],'a'*24)
        self.assertEqual(a['feedback'],[row['feedback']])
        self.assertNotEqual(a['check'],pack(m,[dict(row,feedback='请补齐单位。')],'a'*24)['check'])
        self.assertNotEqual(a['check'],pack(m,[row],'b'*24)['check'])
        for mode in ['关闭','仅本地预览']:
            b=pack(m,[dict(row,feedback_mode=mode)],'a'*24)
            self.assertEqual(b['feedback'],[None])
        c=pack(m,[dict(row,blocked=['暂缓'])],'a'*24)
        self.assertEqual([c['scores'],c['feedback']],[[None],[None]])
    def test_hold(self):
        with TemporaryDirectory() as tmp:
            out=Path(tmp);(out/'private').mkdir()
            (out/'private/current.json').write_text(json.dumps({'a':{'name':'虚构甲','uid':'demo123'}}),encoding='utf8')
            for phrase,mode,expected in [('请虚构甲修改','随分提交',True),('请虚构甲修改','仅本地预览',False),('请复核代入。','随分提交',False)]:
                r=record();r['details']['1']['student']=phrase
                x=apply_edits(out,{'run':'demo'},{'items':{'A':rule(dict(enabled(),feedback=mode))}},manifest(),[r])
                self.assertEqual(bool(x['held_codes']),expected)
            r=record();a=dict(enabled(),low=95,attempt='多次尝试先单列')
            apply_edits(out,{'run':'demo'},{'items':{'A':rule(a)}},manifest(),[r])
            self.assertEqual(r['blocked'],['低于复核线','多次尝试'])
if __name__=='__main__':unittest.main()
