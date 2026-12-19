"""Independent regression fixtures with no network, identity data or live tasks."""
import json,sys,copy,unittest,math,shutil,zipfile,io,os
from pathlib import Path
from tempfile import TemporaryDirectory
from common4 import Meter,scale,workspace,sha
from session4 import ingest,build,now,report,describe,reading
from packets import next_text,mark,groups,get_meta,inspect,find_text
from bank import resolve,bank_export,bank_import,match_assets
from materials import write,load
from trial4 import emit,apply_examples
from extract4 import route,strip_known,fragments,focus_units
from control import table,channels,dense_xlsx
from stream4 import loop

class Evidence(unittest.TestCase):
    def test_flat_curve(self):
        p={'digits':0,'curve':[[0,80],[60,80],[90,90],[100,100]]}
        self.assertEqual([scale(x,100,100,p) for x in [0,60,62,80,90,98,100]],[80,80,81,87,90,98,100])
        self.assertEqual(scale(25,100,10,{}),2.5)
        self.assertEqual(scale(6.5,10,10,{'digits':0}),7)
        with self.assertRaises(ValueError):scale(5,10,10,{'curve':[[0,60],[100,50]]})
    def test_only_known_template(self):
        p=fragments(['统一填写说明。请按题号作答并提供证据。','实验操作（20）'])
        text='实验操作(20)\n统一填写说明。 请按题号作答并提供证据。\n本次实验操作（20）失败，原因未知。'
        self.assertEqual(strip_known(text,p,'report'),('本次实验操作（20）失败，原因未知。',2))
        self.assertEqual(strip_known('实验操作(20) 得分 18',p,'report')[1],0)
        self.assertEqual(strip_known('个人结论在这里。',p,'report')[1],0)
    def test_extract_exception(self):
        prior='记录了结果。'*100+'未能完成末尾的试验。'+'结论假设。'*100+'第一读数 78.125。'+'数据校验。'*100
        a,cut=focus_units([{'prose':True,'loc':'F1:3','text':prior}],500)
        self.assertIn('未能完成',a[0]['text']);self.assertGreater(cut,0)
        self.assertIn('78.125',a[0]['text'])
    def test_decimal_table_not_question(self):
        def unit(t):return {'loc':'F1:1','text':t,'prose':True,'image':''}
        qs=[{'id':'5.1','anchors':['5.1']},{'id':'5.2','anchors':['5.2']}]
        for t in ['5.1 0.1\n5.2 −0.2','5.1\n5.2\n0.3\n0.4','5.1+5.2=10.3','5.2 题目二\n5.1 题目一','Exercise 5.1 & 5.2\n一并求解']:
            g,m=route([unit(t)],qs);self.assertEqual(len(g),1,t)
        g,m=route([unit('一、Exercise 5.1\n第一条证明\n二、Exercise 5.2\n第二条证明')],qs)
        self.assertEqual(len(g),2)
        self.assertNotIn('第一条证明',g[('5.2',)][0]['text'])
        with self.assertRaises(ValueError):route([unit('图')],qs,{'5.1':['F1:1'],'5.2':['F1:3']})
    def test_explicit_shared_page(self):
        units=[{'loc':'F1:1','text':'手写页 1'},{'loc':'F1:2','text':'手写页 2'}]
        qs=[{'id':'A'},{'id':'B'}]
        g,m=route(units,qs,{'A':['F1:1'],'B':['F1:1','F1:2']})
        self.assertEqual(m,'override');self.assertEqual(len(g[('B',)]),2)
    def test_table_boundary(self):
        t={'header':['a','b'],'lines':list(range(1,101)),'values':[[x,x+1] for x in range(100)],'error':[],
           'keys':['A','B'],'additional':[],'formulas':{},'label':'S1'}
        self.assertIn('100 行',dense_xlsx(t));t['error']=[90]
        self.assertIsNone(dense_xlsx(t))

class Signals(unittest.TestCase):
    config={'time':'s','output':'out','reference':'ref','input':'in'}
    def get(self,vals):
        body='s,out,ref,in\n'+'\n'.join(','.join(map(str,x)) for x in vals)
        return next(table([{'t':body}],'csv'))
    def test_integral(self):
        d=self.get([[0,1,1,-2],[1,3,1,2],[3,1,1,-2]])
        r=channels(d,self.config)
        self.assertAlmostEqual(r['rmse'],math.sqrt(4/3));self.assertEqual(r['iae'],3)
        self.assertEqual(r['ise'],6);self.assertEqual(r['input_squared_integral'],12)
        self.assertEqual(r['peak_line'],3);self.assertNotIn('steps',r)
    def test_negative(self):
        d=self.get([(i,y,4 if i<5 else 2,1) for i,y in enumerate([4]*5+[4,2.3,1.8,2.05]+[2]*8)])
        s=channels(d,self.config)['steps'][0]
        self.assertAlmostEqual(s['overshoot_pct'],10);self.assertAlmostEqual(s['settling'],4)
    def test_no_false_settling(self):
        d=self.get([(i,y,0 if i<5 else 1,1) for i,y in enumerate([0]*5+[1]*7+[0])])
        self.assertIsNone(channels(d,self.config)['steps'][0]['settling'])
    def test_closed_band(self):
        for last,expected in [(1.02,2),(.98,2),(1.020000001,None),(.979999999,None)]:
            d=self.get([(i,y,0 if i<5 else 1,1) for i,y in enumerate([0]*6+[1.2]+[last]*7)])
            self.assertEqual(channels(d,self.config)['steps'][0]['settling'],expected)
    def test_ramp(self):
        d=self.get([(i,i,i,0) for i in range(12)])
        self.assertNotIn('steps',channels(d,self.config))
    def test_gap(self):
        d=self.get([(i,1,1,0) for i in [0,1,2,3,25,26]])
        r=channels(d,self.config);self.assertNotIn('iae',r);self.assertEqual(r['gap_count'],1)
    def test_missing(self):
        d=self.get([(0,1,1,0),(1,'',2,0),(2,1,1,0)])
        with self.assertRaises(ValueError):channels(d,self.config)
    def test_first_row_missing(self):
        d=self.get([(0,'',0,1),(1,1,1,1),(2,1,1,1)])
        self.assertEqual(d['header'],['s','out','ref','in'])
        self.assertEqual(d['error'],[2])
        with self.assertRaises(ValueError):channels(d,self.config)
    def test_broken_table_no_silent_zeros(self):
        d=self.get([(0,'',0,1),(1,'',1,1),(2,'',1,1)])
        self.assertEqual(d['header'],['s','out','ref','in'])
        with self.assertRaisesRegex(ValueError,'2,3,4'):channels(d,self.config)
    def test_duplicate_time(self):
        d=self.get([(0,1,1,0),(0,2,1,0),(1,1,1,0)])
        with self.assertRaises(ValueError):channels(d,self.config)
    def test_unknown_channel(self):
        d=self.get([(i,1,1,0) for i in range(10)])
        d['header']=['s','x','x','in']
        with self.assertRaises(ValueError):channels(d,{**self.config,'reference':'x','output':2})
        self.assertEqual(channels(d,{**self.config,'reference':3,'output':2})['mae'],0)
    def test_fit(self):
        d=self.get([(i,1.5,0 if i<5 else 1,1) for i in range(20)])
        self.assertNotIn('steps',channels(d,{**self.config,'mode':'fit'}))

class Local(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=TemporaryDirectory(dir=Path.cwd());cls.home=Path(cls.tmp.name)
        emit(cls.home)
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def setUp(self):
        self.d=self.home
        self.db=TemporaryDirectory(dir=Path.cwd())
        self.root=Path(self.db.name)
        self.scope=load(self.d/'receipt.json')['scope']
        self.out=Path(ingest(self.root,self.d/'receipt.json',1)['out'])
        self.template=load(self.d/'lesson.json')
        self.plan=self.root/'lesson.json'
        shutil.copyfile(self.d/'blank.txt',self.root/'blank.txt')
        write(self.plan,self.template);self.meter=Meter()
    def tearDown(self):self.db.cleanup()
    def first(self):return next_text(self.out,self.meter,budget=9000,k='A').split()[0]
    def test_same_attached_file(self):
        q=self.template['items']['A']['questions']
        write(self.root/'q.txt','虚构原题')
        for item in q:item['assets']=['q.txt']
        write(self.plan,self.template);build(self.out,self.plan,True)
        for item in q:del item['solution'],item['criteria']
        write(self.plan,self.template)
        self.assertEqual(sum(r[2]=='bank' for r in resolve(self.out,self.plan,probe=True)['matched']),2)
        write(self.root/'q.txt','虚构原题，参数变了')
        self.assertEqual(len(resolve(self.out,self.plan,probe=True)['missing']),2)
        write(self.root/'q.txt','虚构原题')
        cat=self.root/'catalog.json'
        write(cat,{'library':'virtual-math','items':{'A':{'title':'习题甲','assets':['q.txt']}}})
        matched=match_assets(self.out,cat,self.root/'proposal.json')
        self.assertEqual(matched['ready_items'],['A']);self.assertEqual(len(matched['candidates']),2)
    def test_resume_across_plans(self):
        apply_examples(self.d,self.out)
        self.template['items']['A']['scale']={'digits':0}
        write(self.plan,self.template)
        self.assertEqual(build(self.out,self.plan)['complete'],4)
        self.template['items']['A']['questions'][1]['solution']+=' 另一种解法。'
        write(self.plan,self.template);result=build(self.out,self.plan)
        self.assertEqual(result['questions_left'],2);self.assertEqual(result['complete'],2)
        self.assertEqual(report(self.out,True)['scores'][:2],[None,None])
    def test_report_remap(self):
        apply_examples(self.d,self.out)
        cat=self.root/'empty.json'
        write(cat,{'library':'virtual-math','items':{}})
        item=self.template['items']['B']
        for q in item['questions']:del q['solution'],q['criteria']
        ref=self.root/'report.json'
        preset={**self.template,'items':{'other':item}}
        write(ref,preset)
        proposed=self.root/'candidate.json'
        info=match_assets(self.out,cat,proposed,ref)
        self.assertEqual((info['ready_items'],info['remapped'],info['uncovered']),(['B'],[['other','B']],['A']))
        self.assertEqual(resolve(self.out,proposed,probe=True)['matched'][0][2],'bank')
        item['ignore_late']={'reason':'上学期'}
        write(ref,preset)
        with self.assertRaises(ValueError):match_assets(self.out,cat,self.root/'p2.json',ref)
    def test_isolation(self):
        a=self.scope
        self.assertNotEqual(workspace(self.root,a),workspace(self.root,{**a,'term':'下一学期'}))
        self.assertNotEqual(workspace(self.root,a),workspace(self.root,{**a,'slot':'other'}))
        self.assertNotEqual(workspace(self.root,a),workspace(self.root,{**a,'actor':'aaaaaaaa'}))
        apply_examples(self.d,self.out)
        export=self.root/'bank.json';bank_export(self.out,export)
        text=export.read_text(encoding='utf8')
        for secret in ['示例甲','示例丙','score','record','slot','actor','files','raw','scope','late','curve','teacher-demo','演示阶跃']:
            self.assertNotIn(secret,text)
        b={**a,'slot':'other'}
        other=workspace(self.root,b);other.mkdir(parents=True)
        write(other/'manifest.json',{'scope':b,'rows':[]})
        for spec in self.template['items'].values():
            for q in spec['questions']:del q['criteria'],q['solution']
        write(self.plan,self.template)
        self.assertEqual(len(resolve(other,self.plan,probe=True)['missing']),3)
        bank_import(other,export)
        self.assertEqual(len(resolve(other,self.plan,probe=True)['matched']),3)
        tamper=load(export);tamper['entries'][0]['source']['params']['x']=2;write(export,tamper)
        with self.assertRaises(ValueError):bank_import(other,export)
    def test_multiple_versions(self):
        self.template['items']['A']['questions'][1]['depends_on']=[]
        write(self.plan,self.template)
        build(self.out,self.plan,True)
        for q in self.template['items']['A']['questions']:q['solution']+=' 另一版参考。'
        write(self.plan,self.template);build(self.out,self.plan,True)
        for q in self.template['items']['A']['questions']:del q['criteria'],q['solution']
        write(self.plan,self.template)
        info=resolve(self.out,self.plan,probe=True)
        self.assertEqual(len(info['missing']),2)
        for q,issue in zip(self.template['items']['A']['questions'],info['missing']):q['use']=issue['choices'][0]
        write(self.plan,self.template)
        self.assertEqual(len(resolve(self.out,self.plan,probe=True)['matched']),3)
    def test_dependency(self):
        apply_examples(self.d,self.out)
        q1,q2=self.template['items']['A']['questions']
        q1['solution']+=' 写出截距。'
        del q2['solution'],q2['criteria']
        write(self.plan,self.template)
        r=resolve(self.out,self.plan,probe=True)
        self.assertEqual([(a['k'],a['q'],a['reason']) for a in r['missing']],[('A','2','solve')])
        del q1['criteria'],q1['solution']
        q1['prompt']+=' 题面改动。'
        del q2['depends_on']
        write(self.plan,self.template)
        self.assertEqual(resolve(self.out,self.plan,probe=True)['missing'][1]['reason'],'solve_prerequisite')
    def test_incomplete_archive(self):
        apply_examples(self.d,self.out)
        receipt=load(self.d/'receipt.json')
        for g in receipt['groups']:g['path']=str(self.d/('bad.zip' if g['k']=='B' else 'A.zip'))
        write(self.root/'partial.json',receipt)
        r=ingest(self.root,self.root/'partial.json',1)
        self.assertEqual(r['not_imported'],2)
        self.assertFalse((self.out/'v4-scores.json').exists())
        self.assertTrue(list((self.out/'private/history').glob('*/v4-review.html')))
        with self.assertRaises(ValueError):now(self.out)
        b=build(self.out,self.plan)
        self.assertEqual((b['complete'],b['expected'],b['not_imported']),(2,4,2))
        self.assertEqual(len(report(self.out,True)['scores']),2)
        ingest(self.root,self.d/'receipt.json',1)
        self.assertEqual(build(self.out,self.plan)['complete'],4)
    def test_no_auto_approval(self):
        self.template['items']['B']['ignore_late']={'reason':'旧课','scope':'old'}
        write(self.plan,self.template)
        with self.assertRaises(ValueError):build(self.out,self.plan)
    def test_zero_and_uncertain(self):
        build(self.out,self.plan)
        f=self.first()
        r=mark(self.out,f+'\n1|1|0 0|F1:L1-4|错误\n2|1|?|待看|未能定位')
        self.assertEqual(r['questions_done'],1);self.assertEqual(r['questions_held'],1)
        self.assertEqual(r['questions_left'],4)
        with self.assertRaises(ValueError):mark(self.out,f+'\n1|1|+|F1:L1-4|二次覆盖')
        mark(self.out,f+'\n1|1|+|F1:L1-4|确实修正',revise=True)
        self.assertEqual(mark(self.out,f+'\n2|1|+|F1:L1-4|核实完成')['held'],0)
    def test_bad_packets_atomic(self):
        build(self.out,self.plan);f=self.first()
        for tail in ['2|1|3 3|F1:L1-4|越界','2|1|1 1|F5:145|位置','2|2|+|F1:L1-4|错题',
                     '1|1|+|F1:L1-4|重复','2|1|3|F1:L1-4|缺项']:
            with self.assertRaises(ValueError):mark(self.out,f+'\n1|1|+|F1:L1-4|正确\n'+tail)
        self.assertFalse(now(self.out)[2])
    def test_changed_packet(self):
        build(self.out,self.plan);old=self.first()
        self.template['items']['A']['questions'][0]['prompt']+=' 参数变更'
        write(self.plan,self.template);build(self.out,self.plan)
        with self.assertRaises(ValueError):mark(self.out,old+'\n1|1|+|F1:L1-4|匹配')
    def test_paging(self):
        self.template['items']['A']['questions'][0]['solution']='数学推导'*300
        write(self.plan,self.template);build(self.out,self.plan)
        s=next_text(self.out,self.meter,budget=450)
        p=s.split()[0];meta=get_meta(self.out,p[1:])
        self.assertGreater(meta['pages'],1)
        with self.assertRaises(ValueError):mark(self.out,p+'\n1|1|+|F1:L1-4|答对')
        for i in range(2,meta['pages']+1):
            self.assertEqual(next_text(self.out,self.meter,budget=450,part=i).split()[0],p)
        self.assertEqual(mark(self.out,p+'\n1|1|+|F1:L1-4|答对')['saved'],1)
    def test_listing_and_metrics(self):
        build(self.out,self.plan)
        self.assertIn('斜率',next_text(self.out,self.meter,budget=8000))
        self.assertIn('2x+1',find_text(self.out,'1','2x+1'))
        self.assertIn('overshoot_pct',inspect(self.out,'3',mode='metrics'))
        self.assertEqual(len(json.loads(inspect(self.out,'1',mode='summary'))['groups']),2)
    def test_profile(self):
        from profile4 import compute,stats
        build(self.out,self.plan)
        s=compute(self.out)['totals']
        self.assertEqual((s['attempts'],s['pending_questions'],s['pending_packets']),(4,6,3))
        self.assertFalse((self.out/'private/packets').exists())
        apply_examples(self.d,self.out)
        s=compute(self.out)['totals']
        self.assertEqual((s['pending_text'],s['pending_reads']),(0,0))
        self.assertGreater(stats(self.out)['local']['next']['runs'],0)
        ingest(self.root,self.d/'receipt.json',1)
        self.assertNotIn('next',stats(self.out)['local'])
        self.assertIn('next',stats(self.out,True)['local'])
    def test_loop(self):
        build(self.out,self.plan)
        msg=[]
        loop(self.out,dict(budget=12000,limit=1,k='A'),
          [':status','1|1|+|F1:L1-4|正确','.','2|1|0 0|F1:L1-4|错误','.','1|2|1 3|F1:L1-4|略写','.',
           '2|2|0 0|F1:L1-4|错误','.',':end'],msg.append)
        self.assertEqual(sum('1 求经过' in s for s in msg),1)
        self.assertEqual(sum('未继续' in s for s in msg),0)
        self.assertEqual(report(self.out)['complete'],2)
        self.assertEqual([x['score'] for x in load(self.out/'v4-scores.json')],[9,0,None,None])
    def test_stream_review(self):
        build(self.out,self.plan)
        f=self.first()
        mark(self.out,f+'\n1|1|?|待看|原件模糊\n2|1|?|待看|需要核实')
        msg=[]
        opt=dict(budget=9000,limit=1,k='A',q='1',review=True)
        loop(self.out,opt,['1|1|?|待看|仍模糊','.','2|1|0 0|F1:L1-4|已读取','.',':end'],msg.append)
        self.assertFalse(any('未继续' in s for s in msg))
        self.assertEqual(len([s for s in msg if s.startswith('@')]),2)
        self.assertEqual(report(self.out)['questions_held'],1)
        msg=[]
        loop(self.out,opt,[':skip',':end'],msg.append)
        self.assertEqual(len([s for s in msg if s.startswith('@')]),1)
    def test_turn(self):
        from turn4 import exchange
        build(self.out,self.plan)
        p=exchange(self.out,k='A',limit=1)
        q=exchange(self.out,'\ufeff'+p['text'].split()[0]+'\n1|1|+|F1:L1-4|正确',k='A',limit=1)
        self.assertIn('#2',q['text']);self.assertNotIn('求经过',q['text'])
        self.assertNotIn('images',q)
        x=exchange(self.out,q['text'].split()[0]+'\n2|1|0 0|F1:L1-4|缺式',k='A')
        self.assertIn('计算上述直线',x['text']);self.assertIn('前题 1',x['text'])
        self.assertEqual(x['left'],4)
    def test_turn_paging(self):
        from turn4 import exchange
        self.template['items']['A']['questions'][0]['solution']='数学推导'*300
        write(self.plan,self.template);build(self.out,self.plan)
        p=exchange(self.out,k='A',budget=450)['text']
        tok=p.split()[0]
        count=get_meta(self.out,tok[1:])['pages']
        self.assertGreater(count,1)
        for i in range(2,count+1):self.assertTrue(exchange(self.out,page=[tok,i])['text'].startswith(tok))
        self.assertEqual(mark(self.out,tok+'\n1|1|+|F1:L1-4|式子无误')['saved'],1)
    def test_photo_packet(self):
        try:from PIL import Image
        except ImportError:self.skipTest('图页测试需要 Pillow')
        from views4 import warm
        from turn4 import exchange
        buf=io.BytesIO();Image.new('RGB',(20,20),'#256055').save(buf,'PNG')
        with zipfile.ZipFile(self.d/'A.zip') as z:
            parts={n:z.read(n) for n in z.namelist()}
        with zipfile.ZipFile(self.root/'photo.zip','w') as target:
            for name,payload in parts.items():
                if name.endswith('.md'):target.writestr(name[:-2]+'png',buf.getvalue())
                else:target.writestr(name,payload.replace(b'answer.md',b'answer.png'))
        receipt=load(self.d/'receipt.json')
        for g in receipt['groups']:g['path']=str(self.d/'B.zip') if g['k']=='B' else 'photo.zip'
        write(self.root/'photo.json',receipt)
        self.assertEqual(ingest(self.root,self.root/'photo.json',1)['visual_only'],2)
        build(self.out,self.plan)
        self.assertEqual(warm(self.out,jobs=1)['created'],2)
        self.assertEqual(warm(self.out,jobs=1)['cached'],2)
        pk=exchange(self.out,k='A',image_limit=8)
        self.assertEqual(pk['images']['total'],1)
        self.assertEqual(len(pk['images']['files'][0][1]),2)
        self.assertEqual(len(exchange(self.out,k='A',image_limit=1)['images']['files'][0][1]),1)
if __name__=='__main__':unittest.main()
