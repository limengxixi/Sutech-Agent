// End-to-end acceptance check. This is a virtual classroom confined to example.invalid.
'use strict'
const {Session,executable,bundle,adapter}=require('./runner')
const bb=require('./original'),desk=require('./desk')
const assert=require('assert').strict
const fs=require('fs'),path=require('path'),cp=require('child_process'),os=require('os')
const {chromium}=require('playwright-core')
const invoke=(...args)=>cp.execFileSync(process.env.PYTHON||'python',['-B','-X','utf8',path.join(__dirname,'trial4.py'),...args],{encoding:'utf8'})
function classroom(demo){
  assert.equal(demo.scope.site,'example.invalid')
  const c=demo.scope.course,projects=demo.scope.items,ks=Object.keys(projects)
  const name='模拟评分者',home='https://example.invalid/'
  let account=name
  const snapshot=bb.roster({...demo.scope,actor:bb.identity(demo.scope.site,demo.scope.slot,name)},demo.raw)
  const attempts=snapshot.rows.slice().reverse(),posted=new Map(),feedback=new Map(),zips=[]
  const href=(part,extra='')=>home+part+'?course_id=demo-course'+extra
  const made=(title,body)=>'<!doctype html><html lang="zh"><head><meta charset="utf-8"><title>'+title+' – '+c+
     '</title></head><body><div id="global-nav-link">'+account+'</div>'+body+'</body></html>'
  const rows=(a,b)=>a.map(b).join('')
  const button=(id,title,click,text)=>'<a id="'+id+'" href="javascript:void(0)" title="'+title+'" onclick="'+click+'">'+text+'</a>'
  const gen=(i,k)=>'<th'+(k==='A'?' data-points-possible="'+projects[k][1]+'"':'')+'>'+projects[k][0]+button('cmlink_h'+i,'单击获得更多选项',"let m=document.getElementById('menu"+i+"');m.hidden=!m.hidden",'')+'</th>'
  const menu=(i,k)=>'<div id="menu'+i+'" hidden><a title="作业文件下载" id="dl_h'+i+'" href="'+href('list','&k='+k)+'">作业文件下载</a> '+
    '<a title="核对成绩" id="audit_h'+i+'" href="'+href('audit','&k='+k)+'">核对成绩</a>'+
    '<a title="查看成绩历史记录" id="history_h'+i+'" href="'+href('history','&k='+k)+'">查看成绩历史记录</a></div>'
  const center=()=>made('成绩中心','<style>th a{display:inline-block;width:35px;height:25px;background:#247}</style><table id="table1_header"><tr>'+
    rows(ks,(k,i)=>gen(i,k))+'</tr></table>'+rows(ks,(k,i)=>menu(i,k)))
  const catalog=()=>made('我的作业','<ul>'+rows(ks,k=>'<li><img alt="作业"><h3>'+projects[k][0]+'</h3>'+
     (k==='A'?'<div class="details">求过两点 (1,3)、(3,7) 的直线，再计算 x=5 时的值并写出代入步骤。每问各 5 分。</div><a title="下载题面" href="'+href('question')+'">题面(1).txt</a>':k==='B'?'<div class="details">分析阶跃响应。根据数据记录与分析得 80 分，图表标注与一致性得 20 分。</div><a href="/inline">说明.pdf</a>':'')+'</li>')+'</ul>')
  function queue(done=false){
    return made('需要评分',(done?'成功: 已提交成绩。<br>':'')+'共 '+(done?0:demo.raw.length)+' 个项目需要评分<table>'+
      (done?'':rows(demo.raw,r=>'<tr><td>作业</td><td>'+r.item+'</td><td><a href="'+href('grade')+'">'+r.txt+'</a></td><td>'+r.stamp+'</td><td>可评</td></tr>'))+'</table>')
  }
  function time(t){
    let hr=+t.slice(8,10)
    return t.slice(0,4)+'年'+t.slice(4,6)+'月'+t.slice(6,8)+'日 星期三 '+(hr<12?'上午':'下午')+(hr%12||12)+'时'+t.slice(10,12)+'分'+t.slice(12)+'秒'
  }
  function list(k){
    const g=attempts.filter(r=>r.k===k)
    if(k==='B')g.push({...g[0],who:'其他学生',other:true})
    return made('下载作业： '+projects[k][0],'<p>下载作业： '+projects[k][0]+'</p><form action="/pack"><input type="hidden" name="course_id" value="demo-course"><input name="k" type="hidden" value="'+k+'">'+
      '<input type="radio" name="which" value="last" id="lastAttemptFile"><table id="listContainer_datatable"><thead><tr><th><input type="checkbox" id="pickAll" onclick="document.querySelectorAll(\'.pick\').forEach(b=>b.checked=this.checked)"></th></tr></thead><tbody>'+
      rows(g,(r,i)=>'<tr><td><input type="checkbox" name="rows" value="'+(r.other?'outside':r.ref)+'" class="pick" id="listContainer_students_to_export_'+i+'"></td><td>'+r.who+'</td><td>'+time(r.time)+'</td><td>需要评分</td></tr>')+'</tbody></table>'+
      '<input type="submit" id="bottom_Submit" value="提交"></form>')
  }
  function pack(k,params){
    assert.equal(params.get('which'),'last')
    assert.deepEqual(params.getAll('rows').sort(),attempts.filter(a=>a.k===k).map(r=>r.ref).sort())
    return made('成绩中心','<div>下载作业： '+projects[k][0]+'</div>作业已打包 <a href="'+href('zip','&k='+k)+'">立刻下载作业</a>')
  }
  function grade(pos,ok){
    if(pos===attempts.length)return queue(true)
    const r=attempts[pos],k=r.k,t=r.time,hr=+t.slice(8,10),max=projects[k][1]
    const tm=t.slice(2,4)+'-'+Number(t.slice(4,6))+'-'+Number(t.slice(6,8))+' '+(hr<12?'上午':'下午')+(hr%12||12)+':'+t.slice(10,12)
    const title='为作业 '+projects[k][0]+' 评分'
    const data=[ok?'成功: 已提交成绩。':'','正在查看 '+(pos+1)+' 个可评分项目，共 '+attempts.length+' 个可评分项目',
      r.who,'(尝试 '+r.attempt+'，共 '+r.attempt+' 个)','给前一个项目评分','给下一个项目评分','最后评分的尝试','/'+max,'尝试',r.attempt>1?r.attempt:'',
      r.late?'(逾期)':'',tm,'/'+max,'单击以显示/隐藏评分']
    const mode=demo.editor||'normal'
    const body=mode==='occupied'?'已有教师反馈':mode==='image'?'&lt;img alt=diagram&gt;':'&lt;p&gt;&lt;br&gt;&lt;/p&gt;'
    const widget='<button type="button" id="currentAttempt_gradeDataPanelLink" aria-expanded="false" onclick="this.setAttribute(\'aria-expanded\',true);document.getElementById(\'currentAttempt_feedback\').hidden=false;this.form.elements.expanded.value=1">单击以显示/隐藏评分面板</button>'+
      '<div id="currentAttempt_feedback" hidden><label for="feedbacktext">'+(mode==='notes'?'评分备注':'给学习者的反馈')+'</label>'+
      '<textarea id="feedbacktext" name="feedback" '+(mode==='plain'?'':'hidden')+'></textarea>'+
      (mode==='plain'?'':'<iframe title="Rich Text Area" id="feedbacktext_ifr" srcdoc="&lt;body id=tinymce contenteditable=true&gt;'+body+'&lt;/body&gt;"></iframe>')+
      '<label for="notes">评分备注</label><textarea name="notes" id="notes">内部保留</textarea></div>'
    return made(title,data.join('<div></div>')+'<a title="给下一个项目评分" href="'+href('next','&amp;row='+(pos+1))+'">下一份</a>'+
      '<form id="currentAttempt_form" action="/sent" onsubmit="const f=document.getElementById(\'feedbacktext_ifr\');if(f)this.elements.feedback.value=f.contentDocument.body.innerText.trim()"><input type="hidden" name="course_id" value="demo-course"><input type="hidden" name="row" value="'+pos+'">'+
      '<input type="hidden" name="expanded" value="0">'+widget+
      '<input title="尝试成绩" id="currentAttempt_grade" name="score" oninput="document.getElementById(\'currentAttempt_submitButton\').hidden=false">'+
      '<input value="-" id="aggregateGrade" readonly><button hidden id="currentAttempt_submitButton" type="submit">提交</button></form>')
  }
  function audit(k){
    return made(projects[k][0]+': 核对成绩',rows(attempts.filter(r=>r.k===k),r=>
      '<div class="row notReconciled"><div class="student">'+r.who+'<span class="attemptNo">尝试 '+r.attempt+'，共 '+r.attempt+' 个</span></div>'+
      '<div class="graderScores">'+name+'<br>'+(posted.has(r.ref)?posted.get(r.ref):'-')+'</div><div class="reconciledGrade"></div></div>'))
  }
  function history(k){
    const label=t=>t.slice(0,4)+'-'+Number(t.slice(4,6))+'-'+Number(t.slice(6,8))+' '+Number(t.slice(8,10))+':'+t.slice(10,12)+':'+t.slice(12)
    return made('成绩历史记录: '+projects[k][0],'<table id="listContainer_datatable"><tbody>'+
      rows(attempts.filter(r=>r.k===k&&posted.has(r.ref)),r=>
        '<tr><td>日期</td><td>'+name+'</td><td>'+r.who+'</td><td>临时尝试成绩 '+posted.get(r.ref).toFixed(2)+'</td><td>'+label(r.time)+'</td></tr>')+
      '</tbody></table>')
  }
  const dispatch=async(route,root)=>{
    const u=new URL(route.request().url()),x=u.searchParams,k=x.get('k')
    if(u.host!=='example.invalid')return route.abort()
    let body
    switch(u.pathname){
      case '/home':body=made('课程主页','<nav><a href="'+href('queue')+'">需要评分</a><a href="'+href('catalog')+'">我的作业</a><a href="'+href('center')+'">完整成绩中心</a>'+
        '<a href="https://outside.invalid/?course_id=demo-course">我的作业</a><a href="/other?course_id=wrong">需要评分</a><a href="'+href('hidden')+'" hidden>我的作业</a></nav>'+
        '<article><a href="'+href('post')+'">我的作业</a></article>');break
      case '/queue':body=queue();break
      case '/catalog':body=catalog();break
      case '/question':return route.fulfill({headers:{'Content-Disposition':'attachment; filename="task.txt"'},body:'fictional source',contentType:'text/plain'})
      case '/center':body=center();break
      case '/list':body=list(k);break
      case '/pack':body=pack(k,x);break
      case '/zip':
        assert(ks.includes(k));zips.push(k)
        return route.fulfill({headers:{'Content-Disposition':'attachment; filename="item.zip"'},contentType:'application/zip',body:fs.readFileSync(path.join(root,k+'.zip'))})
      case '/grade':body=grade(0,false);break
      case '/next':body=grade(Number(x.get('row')),false);break
      case '/sent':{
        const i=Number(x.get('row')),r=attempts[i]
        assert.equal(x.get('notes'),'内部保留')
        feedback.set(r.ref,{title:projects[r.k][0],late:r.late,expanded:x.get('expanded')==='1',text:x.get('feedback')})
        assert(!posted.has(r.ref));posted.set(r.ref,Number(x.get('score')))
        body=grade(i+1,true);break
      }
      case '/history':body=history(k);break
      case '/audit':throw Error('Unexpected visit to reconciliation page')
      default:return route.fulfill({status:404,body:'virtual classroom'})
    }
    await route.fulfill({body,contentType:'text/html; charset=utf-8'})
  }
  return {href,dispatch,posted,feedback,zips,snapshot,setAccount:v=>{account=v}}
}

async function test(root){
  invoke('create',root)
  const demo=JSON.parse(fs.readFileSync(path.join(root,'ui-demo.json'),'utf8'))
  const fake=classroom(demo)
  const browser=await chromium.launch({headless:true,executablePath:executable()})
  const profile=JSON.parse(fs.readFileSync(path.join(__dirname,'../assets/runner.example.json'),'utf8'))
  profile.site='example.invalid'
  const s=new Session(profile,path.join(root,'db'),true)
  let again
  try{
    const ctx=await browser.newContext({serviceWorkers:'block',acceptDownloads:true})
    const errors=[]
    await ctx.route('**/*',async route=>{try{await fake.dispatch(route,root)}catch(e){errors.push(e.message);await route.abort()}})
    async function open(part){const p=await ctx.newPage();await p.goto(fake.href(part));return p}
    const home=await open('home')
    const auto=await s.openCourse(home)
    assert.deepEqual(auto.opened,['queue','catalog','center'])
    assert.deepEqual((await s.openCourse(home)).present,auto.opened)
    assert.equal(ctx.pages().length,4)
    const [queue,catalog,center]=['queue','catalog','center'].map(x=>ctx.pages().find(t=>t.url()===fake.href(x)))
    const grade=await open('grade')
    const inventory=await s.inventory(queue,catalog)
    assert.equal(Object.keys(inventory.items).length,2)
    const info=await s.scan(queue,catalog)
    assert.equal(info.selected,4)
    const src=await s.sources(catalog)
    assert.equal(src.fetched,1)
    assert.deepEqual(src.ready,['A'])
    assert.deepEqual(src.manual,[['B',1,'inline_or_unsupported']])
    const questions=JSON.parse(fs.readFileSync(src.catalog,'utf8'))
    assert.equal(fs.readFileSync(questions.items.A.assets[0],'utf8'),'fictional source')
    assert.equal((await s.sources(catalog)).fetched,0)
    const r=await s.collect(center);assert.equal(r.attempts,4,JSON.stringify({r,errors}));assert.equal(r.preloaded,2)
    assert.deepEqual(fake.zips.sort(),['A','B']);assert.equal(r.picked,3)
    // Use only hard-coded grades for a fictitious course.
    invoke('score-demo',root,s.out)
    const review=await ctx.newPage()
    await review.setContent(fs.readFileSync(path.join(s.out,'v4-review.html'),'utf8'))
    assert.equal(await review.locator('details').count(),4)
    await review.locator('#state').selectOption('late')
    assert.equal(await review.locator('details').count(),1)
    await review.locator('#expand').click()
    assert.equal(await review.locator('details[open]').count(),1)
    await review.close()
    const plan=await s.eligible(center);assert.equal(plan.eligible.length,2)
    await s.stage()
    fake.setAccount('其他评分者');await grade.reload()
    const refused=await s.submit(grade);assert.equal(refused.stop,'unmatched');assert.equal(fake.posted.size,0)
    fake.setAccount('模拟评分者');await grade.reload()
    const end=await s.submit(grade)
    assert.equal(end.stop,'end',JSON.stringify({end,errors}))
    assert.equal(fake.posted.size,4)
    fake.snapshot.rows.forEach((r,i)=>assert.equal(fake.posted.get(r.ref),demo.scores[i]))
    const check=await s.audit(center)
    assert(check.length===2&&check.every(v=>v.source==='grade_history'&&v.issues.length===0))
    assert.equal(check.reduce((a,x)=>a+(x.verified||0),0),4,JSON.stringify(check))
    const j=s.w.job,first=j.rows[0],k=first.k,tm=first.time
    const stamp=tm.slice(0,4)+'-'+(+tm.slice(4,6))+'-'+(+tm.slice(6,8))+' '+(+tm.slice(8,10))+':'+tm.slice(10,12)+':'+tm.slice(12)
    const one=['模拟评分者',first.who,'临时尝试成绩 '+first.score,stamp]
    const view={me:'模拟评分者',title:'成绩历史记录: '+j.scope.items[k][0]+' – '+j.scope.course}
    const why=rows=>desk.matchHistory(j,k,{...view,rows},false).issues.find(z=>z[0]===first.ref)?.[1]
    assert.equal(why([one]),undefined)
    assert.equal(why([one,one]),'ambiguous')
    assert.equal(why([['其他评分者',...one.slice(1)]]),'missing')
    assert.equal(why([[one[0],one[1],'最终成绩 '+first.score,stamp]]),'not_provisional')
    assert.equal(why([[one[0],one[1],'临时尝试成绩 '+(first.score+1),stamp]]),'score')
    assert.equal(why([[one[0],one[1],one[2],'2024-5-1 8:30:02']]),'missing')
    assert.throws(()=>desk.matchHistory(j,k,{...view,me:'其他评分者',rows:[one]}),/wrong_history/)
    const minute={...j,rows:[{...first,time:tm.slice(0,12)}],marks:['?'],precise:{}}
    const checkMinute=(rows,more=false)=>desk.matchHistory(minute,k,{...view,rows,more})
    assert.equal(checkMinute([one],true).verified,0)
    assert.equal(checkMinute([one,[...one.slice(0,3),stamp.slice(0,-2)+(tm.endsWith('01')?'02':'01')]]).issues[0][1],'ambiguous')
    assert.equal(bb.save(minute).precise,undefined)
    assert.equal(checkMinute([one]).verified,1)
    assert.deepEqual(bb.save(minute).precise,{[first.ref]:tm})
    const repeated={...minute,rows:[...minute.rows,{...first,attempt:first.attempt+1}],marks:['?','-']}
    assert.equal(desk.matchHistory(repeated,k,{...view,rows:[one]},false).issues[0][1],'ambiguous')
    await s.close()
    again=new Session(profile,path.join(root,'db'),false)
    await again.scan(queue,catalog)
    const repeat=await again.collect(center)
    assert.equal(repeat.parsed,0);assert.equal(repeat.picked,0);assert.equal(fake.zips.length,2)
    await assert.rejects(again.submit(grade),/not_authorized/)
    assert.equal(fake.posted.size,4)
    await again.close()
    const repeatReadOnly=repeat.done
    again=new Session(profile,path.join(root,'db'),true)
    await again.scan(queue,catalog)
    await again.collect(center)
    await again.eligible(center)
    const afterRestart=await again.stage()
    assert.equal(repeat.skipped_graded,4)
    assert.equal(afterRestart.skipped,4)
    assert.equal(afterRestart.ready,0)
    assert.equal(afterRestart.reason,'already_graded')
    assert.equal((await again.submit(grade)).stop,'no_pending')
    assert.equal(fake.posted.size,4)
    assert.deepEqual(errors,[])
    return {version:browser.version(),tabs:auto.opened.length,teacherFiles:src.fetched,zips:fake.zips.length,selections:r.picked,preloaded:r.preloaded,attempts:r.attempts,
       simulated:fake.posted.size,verified:4,repeatDownloads:repeatReadOnly,repeatParses:repeat.parsed,repeatWrites:0,statistics:s.w.stats}
  }finally{await s.close();if(again)await again.close();await browser.close()}
}
if(require.main===module){
  const target=process.argv[2]
  if(!target||fs.existsSync(target))throw Error('请指定一个新的演示目录')
  test(path.resolve(target)).then(x=>console.log(JSON.stringify(x))).catch(e=>{console.error(e.stack);process.exitCode=1})
}
module.exports={test,classroom}
