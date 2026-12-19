"""Local-only v0.5 tests. Everything is synthetic, including the server protocol."""
from __future__ import annotations
import unittest,json,copy,io,tempfile,sys,os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from common4 import Meter,sha,onefile
from materials import load,write
from session4 import build,report,ingest,reading,now
from flow5 import Flow,source_label,handoff,send_step,create_config,resolve_points
from reading5 import validate,plans,partition,select_text,delta,diagnostic_order
from driver5 import drive,translate,prompt,session_stats,Interrupted,lease,keys,schema_for,summarize,decode,command
from author5 import ready,make_plan,enrich
from app5 import App,run,token_record
from trial4 import emit
from vision5 import box,pixel_rect,raster,render,sheet
from privacy5 import cleaner,terms

def marking(batch,value='+'):
    return translate(batch,{e['code']+'|'+q:value+'|'+(e['shown'] or e['loc'])[0]+'|与参考依据一致'
       for e in batch['meta']['items'] for q in e['ids']})
def stamp(batch,text):
    return marking(batch),{'input_tokens':130,'cached_input_tokens':110,'output_tokens':21}

class Text(unittest.TestCase):
    def setUp(self):
        self.m=Meter()
        self.guide={'x':{'mode':'simulation','parameters':['T0'],'risk':['未完成的部分'],
            'param_ids':[0],'ratio':None,'evidence':{'parameter':['采样'],'result':['均方误差']}}}
        self.text=('首段列出参数。\n'+('这一段是没有实质信息的铺垫，继续陈述背景。\n'*66)+
            'T0=0.2；noise=0.011；采样时间与预定不同。\n'+('仍然是冗余内容。'*125)+
            '未完成的部分是精度测量。\n'+('更多解释内容。'*143)+'均方误差为 0.11，最后结论。')
        self.group={'ids':['x'],'units':[dict(loc='F1:1',image='',text=self.text)]}
    def test_partition_lossless(self):
        z=partition(self.group['units'],self.m)
        self.assertEqual(''.join(v for _,v,c in z),self.text)
        self.assertGreater(len(z),8)
    def test_selector(self):
        d=select_text(self.group,'1',self.guide,self.m,.25)
        self.assertTrue(d['partial'])
        for term in ('T0=0.2','0.011','未完成的部分','最后结论'):self.assertIn(term,d['text'])
        self.assertLess(d['size'],d['original'])
    def test_delta(self):
        d=select_text(self.group,'2',self.guide,self.m,.25)
        first=set(d['seen'])
        _,hit=delta(d,first,'*',mode='rest',limit=190,note='需核对铺垫')
        self.assertTrue(hit);self.assertFalse(first & set(hit))
        _,tail=delta(d,first|set(hit),'*')
        self.assertEqual(first|set(hit)|set(tail),set(range(d['count'])))
        self.assertEqual(delta(d,range(d['count']),'*',mode='find',term='精度'),([],[]))
        self.assertEqual(len(delta(d,first,'*',mode='full')[1]),d['count'])
    def test_short_and_full(self):
        self.assertFalse(select_text(self.group,'1',self.guide,self.m,keep_full=True)['partial'])
        self.group['units'][0]['text']='短答案。'
        self.assertFalse(select_text(self.group,'1',self.guide,self.m)['partial'])
    def test_validation(self):
        with self.assertRaises(ValueError):validate({'evidence':{'z':['...']}},[{'id':'x'}])
        with self.assertRaises(ValueError):validate({'ratio':.01},[])
        with self.assertRaises(ValueError):create_config(max_more=0)
        with self.assertRaises(ValueError):resolve_points('2 4',[3,3])
        with self.assertRaises(ValueError):resolve_points('-1 5',[3,5])
        self.assertIsNone(resolve_points('?',[2]))
    def test_item_markers_and_caps(self):
        self.assertEqual(resolve_points('+ 6.5/8 03',[3,8,3]),[3,6.5,3])
        self.assertIsNone(resolve_points('3 ？ 2',[3,4,5]))
        for bad in ['3 9/10','3 4/10','3 nan','3 +2','3 -1','3 1e3','3 4/','3 5 6','3 4分','3 4.000001']:
            with self.assertRaises(ValueError):resolve_points(bad,[3,8])
    def test_privacy_and_reference(self):
        s=cleaner({'name':'示例甲（Example Tester）','uid':'D100753'})
        a=s('学生姓名：示例甲\nStudent ID: D100753\nx@y.example\nExample Tester\n结果为 0.15')
        self.assertTrue(all(t not in a for t in ['示例甲','D100753','x@y.example','Example Tester']))
        self.assertIn('0.15',a)
        self.assertEqual(source_label('F1',['F1:L1-4']),'F1:L1-4')
        self.assertEqual(source_label('F1',['F1:L1-4','F1:L5-8']),'F1')
        self.assertEqual(source_label('F1:L2',['F1:L1-4']),'F1:L1-4')
        self.assertEqual(source_label('F2:L4-8',['F2']),'F2')
    def test_geometry(self):
        self.assertEqual(pixel_rect((200,120),'250,250,750,750'),(50,30,150,90))
        for x in ('bad','1,2,1,4','10,20,30,2000','1,2,-3,4'):
            with self.assertRaises(ValueError):box(x)
    def test_render(self):
        import fitz
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);doc=fitz.open();page=doc.new_page(width=200,height=120)
            page.insert_text((12,24),'Student ID: D100753')
            page.draw_rect(fitz.Rect(110,65,190,110),fill=(1,0,0))
            d=doc.tobytes();doc.close()
            import hashlib
            h=hashlib.sha256(d).hexdigest()
            src=root/'private/objects'/h;write(src,d)
            row={'files':[h+'.pdf'],'uid':'D100753'};loc={'F1:1':(0,'pdf','1','scan')}
            a=render(root,row,loc,'F1:1');b=render(root,row,loc,'F1:1','page',width=1100)
            c=render(root,row,loc,'F1:1','crop','500,500,1000,1000',width=880)
            self.assertEqual(len({a,b,c}),3);self.assertEqual(onefile(src),h)
            self.assertEqual(render(root,row,loc,'F1:1'),a)
            with Image.open(c) as crop:self.assertEqual(crop.getpixel((crop.width//2,crop.height//2)),(255,0,0))
            with Image.open(a) as thumb:
                self.assertEqual(thumb.width,500)
                self.assertIn((214,218,222),set(thumb.get_flattened_data() if hasattr(thumb,'get_flattened_data') else thumb.getdata()))
            with Image.open(sheet(root,[a,a,a,a])) as co:self.assertGreater(co.width,960)
            with self.assertRaises(ValueError):render(root,row,loc,'../other')
    def test_usage(self):
        p=summarize([{'usage':{'input_tokens':3,'cached_input_tokens':1,'output_tokens':1}},{}])
        self.assertEqual(p['without_usage'],1);self.assertEqual(p['usage']['uncached_input_tokens'],2)
        p=summarize([{'usage':{'input_tokens':3,'output_tokens':1}}])
        self.assertNotIn('uncached_input_tokens',p['usage'])
        self.assertEqual(token_record({'inputTokens':10,'cachedInputTokens':4,'outputTokens':2})['input_tokens'],10)
    def test_exec_readonly(self):
        cmd=command(['codex'],Path('test.json'),[])
        self.assertIn('read-only',cmd);self.assertIn('--ephemeral',cmd)
        raw=b'{"type":"item.completed","item":{"type":"agent_message","text":"{}"}}\n{"type":"turn.completed","usage":{"input_tokens":7,"output_tokens":1}}\n'
        self.assertEqual(decode(raw)[1]['input_tokens'],7)
        with self.assertRaises(Interrupted):decode(b'{"type":"item.completed","item":{"type":"command_execution"}}\n')
        with self.assertRaises(Interrupted):decode(b'{}')

class Stub(App):
    def __init__(self,limit=48000):
        super().__init__(limit);self.calls=[];self.child=True;self.folder=SimpleNamespace(name='virtual');self.starts=0
    def rpc(self,method,params,timeout=60,retain=None):
        self.calls.append((method,params))
        if method=='thread/start':
            self.starts+=1
            return {'thread':{'id':str(self.starts),'ephemeral':True},'modelProvider':'openai'}
        if method=='turn/start':
            tid='t'+str(len(self.calls));tag=dict(threadId=self.live,turnId=tid)
            retain.extend([{'method':'thread/tokenUsage/updated','params':{**tag,'tokenUsage':{'last':{'inputTokens':3050,'outputTokens':200}}}},
                {'method':'item/completed','params':{**tag,'item':{'type':'agentMessage','text':'{}'}}},
                {'method':'turn/completed','params':{**tag,'turn':{'id':tid,'status':'completed'}}}])
            return {'turn':{'id':tid}}
        return {}
class Protocol(unittest.TestCase):
    def test_autoswitch_and_budget(self):
        app=Stub(5000)
        for k,size in [('A',1000),('A',1000),('A',2000),('B',1000)]:app.ask(k,'text',[],{},size)
        self.assertEqual(app.trace,[('A',1),('A',1),('A',2),('B',3)])
        self.assertEqual(app.rolled,1);self.assertEqual(app.max_input,3050)
        self.assertEqual(sum(m=='thread/unsubscribe' for m,v in app.calls),2)
        self.assertTrue(all(v['ephemeral'] and v['sandbox']=='read-only' and v['approvalPolicy']=='never' for m,v in app.calls if m=='thread/start'))
    def test_reuse_only_current(self):
        app=Stub();app.start('A')
        text='A\n'+'量表说明'*100;b={'meta':{'k':'A'},'images':[],'headings':[text]}
        self.assertEqual(app.prepare(b,text)[0],text)
        app.rubrics.add(text);self.assertLess(len(app.prepare(b,text)[0]),len(text))
        app.start('B');self.assertFalse(app.rubrics);self.assertEqual(app.prepare(b,text)[0],text)
    def test_wrong_provider_and_persistent(self):
        for eps,pr in [(False,'openai'),(True,'external')]:
            a=Stub()
            with patch.object(a,'rpc',return_value={'thread':{'id':'a','ephemeral':eps},'modelProvider':pr}):
                with self.assertRaises(Interrupted):a.start('k')

class Workflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=tempfile.TemporaryDirectory();cls.source=Path(cls.data.name)
        emit(cls.source)
    @classmethod
    def tearDownClass(cls):cls.data.cleanup()
    def setUp(self):
        self.cache=tempfile.TemporaryDirectory(dir=Path.cwd());self.addCleanup(self.cache.cleanup)
        self.root=Path(self.cache.name);self.lesson=self.source/'lesson.json'
        self.out=Path(ingest(self.root,self.source/'receipt.json',1)['out'])
        build(self.out,self.lesson)
    def modified_zip(self,states,omit=()):
        import zipfile
        from replay_materials import archive
        doc=load(self.source/'receipt.json')
        for g in doc['groups']:
            f=self.source/g['path']
            g['path']=str(f.resolve())
            if g['k']!='A':continue
            with zipfile.ZipFile(f) as z:items={n:z.read(n) for n in z.namelist()}
            for i,(n,value) in enumerate(zip([k for k in items if k.endswith('.txt')],states)):
                items[n]=items[n].replace('当前成绩: 需要评分'.encode(),('当前成绩: '+value).encode())
                if i in omit:items[n]=b'\n'.join(items[n].splitlines()[:4])
            g['path']='updated.zip'
            write(self.root/'updated.zip',archive(items))
        write(self.root/'update.json',doc)
        return ingest(self.root,self.root/'update.json',1)
    def test_previously_graded(self):
        x=self.modified_zip(['需要核对','89.5'])
        self.assertEqual((x['attempts'],x['hold'],x['skipped_graded'],x['attachments']),(4,0,2,4))
        a=build(self.out,self.lesson)
        self.assertEqual((a['skipped_graded'],a['questions_left'],a['questions_held']),(2,2,0))
        self.assertIsNone(Flow(self.out,k='A',review=True).take())
        drive(self.out,stamp)
        self.assertEqual(handoff(self.out,True)['scores'][:2],[None,None])
        self.assertEqual(report(self.out)['unresolved'],[])
        self.assertEqual(handoff(self.out)['hold'],0)
    def test_keep_ungraded_in_mixed_batch(self):
        self.modified_zip(['需要核对','需要评分'])
        build(self.out,self.lesson)
        d=drive(self.out,stamp)
        self.assertEqual(d['status']['complete'],3)
        self.assertEqual(handoff(self.out,True)['scores'].count(None),1)
    def test_skip_body_before_sections(self):
        x=self.modified_zip(['0 / 100','需要评分'],omit=[0])
        self.assertEqual((x['skipped_graded'],x['issues']),(1,{}))
        x=self.modified_zip(['需要评分','需要评分'],omit=[0])
        self.assertEqual(x['issues'],{'A':'sections'})
    def test_isolated_earlier_attempt(self):
        from intake import record,save_receipts,graded_tags,attempt_tag
        from grade import args_parser,perform
        s=load(self.out/'manifest.json')['scope']
        main=load(self.out/'private/current.json')
        parent=next(a for a in main.values() if a['row']['k']=='A')
        item=parent['row']
        self.assertGreater(item['attempt'],0)
        direct=record(s,'A',parent['name'],'202605010830',1,False)
        single=dict(direct,source_ref=item['ref'],files=[],text='第一题 直线 y=2x+1，第二题 11')
        path=self.root/'extra.json'
        def extra(d):
            write(path,dict(scope=s,groups=[],direct=[d]))
            return perform(args_parser().parse_args(['ingest',str(path),'--root',str(self.root),'--supplement']))
        with self.assertRaisesRegex(ValueError,'supplement_binding'):extra(dict(single,source_ref='deadbeef'))
        with self.assertRaisesRegex(ValueError,'supplement_binding'):extra(dict(single,time='202605010831'))
        x=extra(single)
        isolated=Path(x['out'])
        self.assertNotEqual(isolated,self.out)
        self.assertEqual((x['attempts'],x['skipped_graded']),(1,0))
        build(isolated,self.lesson);drive(isolated,stamp)
        saved=dict(check=handoff(isolated,True)['check'],marks='v')
        self.assertEqual(save_receipts(isolated,saved)['added'],0)
        full='20260501083034'
        for time in ('20260501083134','20260501083076'):
            with self.assertRaisesRegex(ValueError,'回执时间'):save_receipts(isolated,dict(saved,precise={direct['ref']:time}))
        exact=dict(saved,precise={direct['ref']:full})
        self.assertEqual(save_receipts(isolated,exact)['added'],1)
        self.assertEqual(graded_tags(self.out,s),{attempt_tag(s,dict(parent,row=dict(direct,time=full)))})
        self.assertEqual(extra(dict(single,files=['missing.pdf']))['skipped_graded'],1)
        self.assertEqual(extra(dict(single,**record(s,'A',parent['name'],full,1,False)))['skipped_graded'],1)
        self.assertEqual(extra(dict(single,**record(s,'A',parent['name'],full,2,False)))['skipped_graded'],0)
        self.assertEqual(load(self.out/'private/current.json'),main)
    def test_confirmed_skip_missing_accompanying_text(self):
        from intake import save_receipts
        drive(self.out,stamp)
        self.assertEqual(save_receipts(self.out,dict(check=handoff(self.out,True)['check'],marks='vv..'))['added'],2)
        x=self.modified_zip(['需要评分','需要评分'],omit=[0,1])
        self.assertEqual((x['skipped_graded'],x['issues']),(2,{}))
    def test_unknown_grade_state(self):
        x=self.modified_zip(['评分进行中'])
        self.assertEqual(x['issues'],{'A':'date_or_state'})
        self.assertEqual(x['skipped_graded'],0)
    def test_confirmed_only(self):
        from intake import save_receipts,seen_store,attempt_tag
        drive(self.out,stamp)
        stamp0={'check':handoff(self.out,True)['check'],'marks':'+?v!'}
        with self.assertRaises(ValueError):save_receipts(self.out,dict(stamp0,check='bad'))
        self.assertEqual(save_receipts(self.out,stamp0)['added'],2)
        self.assertEqual(save_receipts(self.out,stamp0)['added'],0)
        s=load(self.out/'manifest.json')['scope']
        other=dict(s,slot='teacher-two',actor='1234cafe')
        from common4 import workspace
        self.assertEqual(seen_store(self.out,s),seen_store(workspace(self.root,other),other))
        a=next(iter(load(self.out/'private/current.json').values()))
        self.assertEqual(attempt_tag(s,a),attempt_tag(other,a))
        self.assertNotEqual(attempt_tag(s,a),attempt_tag(other,dict(a,row=dict(a['row'],attempt=3))))
        self.assertNotEqual(attempt_tag(s,a),attempt_tag(other,dict(a,row=dict(a['row'],time='20261201080000'))))
        self.assertNotEqual(attempt_tag(s,a),attempt_tag(other,dict(a,uid='another')))
        self.assertNotEqual(attempt_tag(s,a),attempt_tag(dict(s,term='t2'),a))
        x=ingest(self.root,self.source/'receipt.json',1)
        self.assertEqual(x['skipped_graded'],2)
        self.assertEqual(build(self.out,self.lesson)['complete'],2)
        self.assertEqual(handoff(self.out,True)['scores'][::2],[None,None])
    def test_rar_directory_no_slash(self):
        from materials import nested
        b=SimpleNamespace(stdout=None,wait=lambda:0,kill=lambda:None)
        def opener(cmd,**kw):
            data={'-tf':b'0.01/result.pdf\n0.01\n','-tvf':b'-rw-r--r-- s 0.01/result.pdf\ndrwxr-xr-x s 0.01\n','-xOf':b'%PDF'}
            if cmd[1]=='-xOf':self.assertEqual(cmd[-1],'0.01/result.pdf')
            b.stdout=io.BytesIO(data[cmd[1]])
            return __import__('contextlib').nullcontext(b)
        with patch('materials.shutil.which',return_value='test-tar'),patch('materials.subprocess.Popen',side_effect=opener):
            self.assertEqual(list(nested(b'','rar',Path('demo'))),[('pdf',b'%PDF')])
    def test_combined_sections(self):
        f=Flow(self.out);p=f.take()
        self.assertEqual(len(keys(p)),4)
        self.assertEqual(set(schema_for(p)['required']),set(keys(p)))
        self.assertNotIn('实践乙',p['text'])
        self.assertEqual(f.rules['A']['2']['mode'],'linked')
        self.assertEqual(f.rules['B']['R']['mode'],'report')
        r=marking(p);self.assertEqual(f.accept(p,r)['saved'],4)
        self.assertTrue(f.accept(p,r)['duplicate'])
        self.assertEqual(f.take()['meta']['k'],'B')
    def test_atomic_partial_and_stale(self):
        f=Flow(self.out);p=f.take();r=marking(p);r['marks'].pop()
        with self.assertRaises(ValueError):f.accept(p,r)
        self.assertEqual(now(self.out)[2],{})
        r=marking(p);r['marks'][0]=r['marks'][0].replace('F1:L1-4','F5:9')
        with self.assertRaises(ValueError):f.accept(p,r)
        self.assertEqual(now(self.out)[2],{})
        base=load(self.out/'index.json');base['changed']=True;write(self.out/'index.json',base)
        with self.assertRaises(ValueError):f.accept(p,marking(p))
    def test_resume_and_lite(self):
        d=drive(self.out,stamp,max_calls=1)
        self.assertEqual(d['stop'],'call_budget');self.assertEqual(d['status']['complete'],2)
        r=drive(self.out,stamp)
        self.assertTrue(r['complete_run']);self.assertEqual(r['calls_this_run']['calls'],1)
        self.assertEqual(session_stats(self.out)['usage']['uncached_input_tokens'],40)
        with patch.object(App,'open',side_effect=AssertionError):
            self.assertEqual(run(self.out)['runtime']['turns'],0)
        packet=handoff(self.out,True)
        self.assertEqual(set(packet),{'scores','check'});self.assertEqual(packet,report(self.out,True))
        self.assertEqual(packet['scores'],[10,10,100,100])
        self.assertTrue((self.out/'v5-review.html').exists())
    def test_continuation_and_partial(self):
        f=Flow(self.out);p=f.take();r=marking(p)
        r['marks'][0]='1|1|?||暂时看不清'
        f.accept(p,r)
        self.assertIsNone(handoff(self.out,True)['scores'][0])
        self.assertEqual(handoff(self.out)['ready'],1)
        p=send_step(self.out,review=True,k='A')
        p=send_step(self.out,dict(packet=p['packet'],marks=['1|1|?||仍然看不清'],need=[]),review=True,k='A')
        self.assertIsNone(p['status']['next'])
        a=drive(self.out,stamp,review=True);self.assertEqual(a['status']['complete'],4)
    def test_exact_file_and_cached_citation(self):
        f=Flow(self.out,k='A',code='1')
        p=f.take();msg=translate(p,{'1|1':'+|F1:L1-4|正确','1|2':'~exact|F1|L1-4|需核实代入过程'})
        f.accept(p,msg)
        f=Flow(self.out,k='A',code='1');p=f.take()
        self.assertIn('[F1:L1-4]原始行',p['text'])
        f.accept(p,translate(p,{'1|2':'1 3|F1|结果正确，仅简述代入'}))
        self.assertEqual(now(self.out)[2][f.rows['1']['keys']['2']]['loc'],['F1:L1-4'])
    def test_csv_only_requested_lines(self):
        f=Flow(self.out,k='B',code='3');p=f.take()
        f.accept(p,translate(p,{'3|R':'~exact|F2|L6-12|需核实峰值'}))
        p=f.take();self.assertIn('1.2',p['text']);self.assertNotIn('159,1',p['text'])
        self.assertTrue(f.accept(p,translate(p,{'3|R':'76 19|F2:L9|峰值有记录'}))['saved'])
    def test_no_loop(self):
        f=Flow(self.out,k='A',code='1');p=f.take()
        msg=lambda b:translate(b,{v:'~find|*|图像|仍需核对' for v in keys(b)})
        f.accept(p,msg(p));p=f.take()
        self.assertEqual(f.accept(p,msg(p))['held'],2)
        self.assertIsNone(f.take());self.assertEqual(f.status()['questions_held'],2)
    def test_supplement_limit(self):
        f=Flow(self.out,k='A',code='1',max_more=1);p=f.take()
        f.accept(p,translate(p,{k:'~rest|*||需核实' for k in keys(p)}))
        p=f.take();self.assertIn('最后一次补读',p['text'])
        self.assertNotIn('必要时可取余文',p['text'])
    def test_held_when_scan_only(self):
        f=Flow(self.out,k='A',code='1');f.rows['1']['visual_only']=True
        p=f.take();info=f.accept(p,marking(p))
        self.assertEqual(info['auto_more'],2)
        self.assertFalse(now(self.out)[2])
    def test_read_same_submission_appendix(self):
        state,_,_=now(self.out);row=state['records'][0];p=self.out/'private/extracts'/(row['bundle']+'.json')
        doc=load(p);u=doc['groups'][1]['units'][0]
        u['text']='附录给出所用方程。';u['loc']='F2:L8-10';write(p,doc)
        f=Flow(self.out,k='A',code='1');b=f.take()
        self.assertIn('同份附录位置',b['text'])
        x=translate(b,{'1|1':'+|F2:L8-10|由附录可见','1|2':'+|F2:L8-10|列式合理'})
        self.assertEqual(f.accept(b,x)['need'],1)
        b=f.take();self.assertIn('附录给出所用方程',b['text'])
        f.accept(b,translate(b,{'1|1':'+|F2:L8-10|附录有列式'}))
        self.assertEqual(f.status()['complete'],1)
    def test_driver_interruption(self):
        def fail(p,_):raise Interrupted('network')
        d=drive(self.out,fail);self.assertFalse(d['complete_run'])
        self.assertEqual(session_stats(self.out)['without_usage'],1)
        self.assertEqual(d['status']['questions_left'],6)
        self.assertEqual(drive(self.out,stamp)['status']['complete'],4)
    def test_single_targeted_pass(self):
        state,_,_=now(self.out);row=state['records'][0];p=self.out/'private/extracts'/(row['bundle']+'.json')
        a=load(p);u=a['groups'][0]['units'][0]
        u['text']='\n'.join('这是独立记录的第%d步及其具体过程。'%i for i in range(130))
        write(p,a)
        seq=[]
        def check(b,t):
            seq.append(keys(b))
            if len(seq)==1:
                return translate(b,{'1|1':'?||现有文字不足','1|2':'+|'+b['meta']['items'][1]['shown'][0]+'|可核对'}),{}
            self.assertEqual(seq[-1],['1|1'])
            return marking(b),{}
        v=drive(self.out,check,focus=True,k='A',code='1')
        self.assertEqual(len(seq),2)
        self.assertEqual(v['status']['questions_held'],0)
        self.assertEqual(v['saved_this_run']['focus_resolved'],1)
        self.assertEqual(v['saved_this_run']['saved'],2)
        self.assertEqual(v['saved_this_run']['held'],0)
        self.assertEqual(drive(self.out,check,focus=True,k='A',code='1')['calls_this_run']['calls'],0)
    def test_target_chart(self):
        from flow5 import target_chart
        a={'units':[{'image':'plot','text':'曲线','loc':'F2:18'},
                    {'image':'media','text':'','loc':'F2:1'}]}
        self.assertIsNone(target_chart(a,['上轮已见曲线，需核对表格第二列'],set()))
        self.assertEqual(target_chart(a,['需核对F2:18图中横轴'],set()),'F2:18')
        self.assertEqual(target_chart(a,['待核曲线的方向'],set()),'F2:18')
        self.assertIsNone(target_chart(a,['需核对曲线'],{'F2:18'}))
        self.assertEqual(target_chart(a,['需核对F2:1图中数据'],set()),'F2:1')
    def test_single_format_repair(self):
        class Bad:
            sessions=1
            def __call__(self,b,text):return dict(packet=b['packet'],marks=[],need=[]),{}
            def correct(self,b,key):return marking(b),{}
        r=drive(self.out,Bad(),k='A')
        self.assertEqual(r['calls_this_run']['calls'],2);self.assertEqual(r['status']['complete'],2)
        self.assertEqual(session_stats(self.out)['attempts_failed'],1)
    def test_course_lease(self):
        with lease(self.out):
            with self.assertRaises(ValueError):
                with lease(self.out):self.fail()
    def test_bad_packet_will_not_block_next_project(self):
        class Bad:
            def __call__(self,b,text):
                if b['meta']['k']=='A':return dict(packet=b['packet'],marks=[],need=[]),{}
                return marking(b),{}
            def correct(self,b,key):
                assert b['caps']
                raise Interrupted('reply_format')
        d=drive(self.out,Bad())
        self.assertEqual(d['saved_this_run']['format_holds'],4)
        self.assertEqual(d['status']['complete'],2)
        self.assertEqual(d['status']['questions_held'],4)
        self.assertEqual(d['handoff']['ready'],2)
        self.assertEqual(drive(self.out,stamp,review=True)['status']['complete'],4)
    def test_teacher_bank_resume(self):
        raw=load(self.lesson);file=self.source/'lesson.json'
        for q in raw['items']['A']['questions']:
            del q['solution'],q['criteria']
        f=self.source/'test-solve.json';write(f,raw)
        log=[]
        def author(p,s):
            log.append(p)
            self.assertNotIn('模拟学生',p)
            if len(log)==2:raise Interrupted('timeout')
            return dict(mode='calculation',solution='参考甲',parameters=['x'],risk=['误差'],criteria=[
                dict(id='a',max=5,condition='结果和条件成立',locate=['直线','代入'])]),{'input_tokens':2,'output_tokens':1}
        with self.assertRaises(Interrupted):make_plan(self.out,f,author)
        stat=ready(self.out,f,author)
        self.assertEqual(stat['solved'],1);self.assertIn('参考甲',log[-1])
        self.assertEqual(ready(self.out,f,author)['solved'],0)
        self.assertEqual(load(self.out/'private/guides5.json')['A']['1']['evidence']['a'],['直线','代入'])
    def test_plan_changed(self):
        f=Flow(self.out);p=f.take();data=load(self.lesson)
        data['items']['A']['questions'][0]['reading']={'mode':'derivation','evidence':{'line':['方程']}}
        file=self.source/'test-plan.json';write(file,data)
        build(self.out,file)
        with self.assertRaises(ValueError):f.accept(p,marking(p))

if __name__=='__main__':unittest.main()
