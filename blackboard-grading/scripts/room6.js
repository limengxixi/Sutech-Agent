/* A private interactive window. Pages, account labels and login state stay in this process.
 * The owner uses visible controls. The agent sends only the limited commands below. */
'use strict'
const fs=require('fs'),path=require('path'),crypto=require('crypto')
const {Session,executable}=require('./runner')
const bb=require('./original'),desk=require('./desk')
const pause=t=>new Promise(done=>setTimeout(done,t))
const read=file=>JSON.parse(fs.readFileSync(file,'utf8').replace(/^\uFEFF/,''))
const tag=text=>crypto.createHash('sha256').update(text).digest('hex').slice(0,12)
const equal=(a,b)=>bb.clean(a)===bb.clean(b)
const requireThat=(x,m)=>{if(!x)throw Error(m)}
function store(dest,obj) {
  const tmp=dest+'.'+crypto.randomBytes(5).toString('hex')
  fs.writeFileSync(tmp,JSON.stringify(obj),'utf8')
  for(let k=0;;k++){
    try{fs.renameSync(tmp,dest);return}
    catch(e){if(k>=7||!['EACCES','EPERM','EBUSY'].includes(e.code))throw e
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)),0,0,8*2**k)}
  }
}
function courseMatches(label,asked) {
  if(equal(label,asked))return true
  const clean=x=>bb.clean(x).toLowerCase()
  const a=clean(label),b=clean(asked),at=a.indexOf(b)
  if(at<0||!b)return false
  const sep=/[()[\]【】_\-–—《》:：/·]/
  return (at===0||sep.test(a[at-1])) && (at+b.length===a.length||sep.test(a[at+b.length]))
}
const patterns={queue:/^需要评分\s*[–—-]/,catalog:/^(?:我的作业|Assignments)\s*[–—-]/,
  center:/^成绩中心\s*[–—-]/,grade:/^为作业 .+ 评分\s*[–—-]/}
function parsed(p) {try{return new URL(p.url())}catch{return null}}
function allowed(u,site,id) {
  return u&&u.protocol==='https:'&&!u.username&&!u.password&&(!site||u.host===site)&&
       (!id||u.searchParams.get('course_id')===id)
}
async function label(p) {try{return (await p.title()).trim()}catch{return ''}}
async function grader(p){
  try{return await p.evaluate(()=>document.querySelector('#global-nav-link')?.innerText.split('\n')[0].trim()||'')}
  catch{return ''}
}
const openLink=async(ctx,href)=>{
  const p=await ctx.newPage()
  try{await p.goto(href,{waitUntil:'domcontentloaded',timeout:25000});return p}
  catch(e){await p.close();throw Error('course_navigation')}
}
async function fromHome(ctx,c){
  const candidates=[]
  for(const p of ctx.pages()){
    const u=parsed(p)
    if(!allowed(u,c.site)||!u.searchParams.get('course_id'))continue
    const t=await label(p)
    if(courseMatches(t,c.asked)&&(await grader(p)))candidates.push(p)
  }
  const courses=new Set(candidates.map(p=>parsed(p).origin+'/'+parsed(p).searchParams.get('course_id')))
  requireThat(courses.size<2,'课程同名。请只保留本次授课班级的页面。')
  if(candidates.length)return candidates[0]
  // A unique, visible course link on the logged-in portal is enough.
  const choices=new Map()
  for(const p of ctx.pages()){
    const from=parsed(p)
    if(!allowed(from,c.site)||!(await grader(p)))continue
    let links=[]
    try{links=await p.evaluate(()=>[...document.querySelectorAll('a[href]')].filter(a=>
      a.getBoundingClientRect().width&&a.getBoundingClientRect().height&&getComputedStyle(a).visibility!=='hidden'&&
      !a.hasAttribute('download')&&a.protocol==='https:'&&a.origin===location.origin&&a.href.includes('course_id='))
      .map(a=>[a.innerText.trim(),a.href]))}catch{continue}
    for(const [t,href] of links){
      const u=new URL(href)
      if(!allowed(u,c.site)||!u.searchParams.get('course_id')||!courseMatches(t,c.asked))continue
      if(!/course(Main|Launcher)?\/|courseMain|courseLauncher|courseHome|courseEntry/i.test(u.pathname))continue
      if(/delete|remove|action=|submit|reconcile|grade|attempt/i.test(href))continue
      choices.set(href,t)
    }
  }
  if(choices.size===1)return openLink(ctx,[...choices.keys()][0])
  if(choices.size>1)throw Error('找到多门同名课程，请在独立窗口选择正确的学期和班级。')
  return null
}
async function expandMenu(p){
  const options=p.locator('#controlPanelPalette [aria-expanded="false"],#controlPanel [aria-expanded="false"],nav [aria-expanded="false"]')
  for(const text of ['课程管理','评分中心','成绩中心']){
    const hit=options.filter({hasText:new RegExp('^\\s*'+text+'\\s*$'),visible:true})
    if(await hit.count()===1)await hit.click({timeout:3000}).catch(()=>{})
  }
}
async function queueAll(q){
  const more=q.locator('#listContainer_showAllButton').filter({visible:true})
  if(await more.count()===1&&/显示全部|全部显示|显示所有|show all/i.test(await more.evaluate(e=>e.innerText||e.value||e.title||''))){
    await more.click({timeout:6000})
    await q.waitForLoadState('domcontentloaded',{timeout:12000})
  }
}
async function metadata(catalog,center) {
  const details=await catalog.evaluate(()=>[...document.querySelectorAll('h3,.item h2,.item .title')]
    .filter(h=>h.getBoundingClientRect().width>0).map(h=>{
      const el=h.closest('li')||h.closest('.item')||h.parentElement
      return {name:(h.querySelector('a')?.innerText||h.innerText).trim(),
       description:(el.querySelector('.details,.vtbegenerated,.description,.itemDetails')?.innerText||'').trim().slice(0,30000),
       labels:[el.getAttribute('data-points-possible')||'',...(el.innerText.match(/(?:可能的分数|满分|总分值|points possible)\s*[:：]?\s*\d+(?:\.\d+)?/ig)||[])]}
    }))
  const cols=center?await center.evaluate(()=>[...document.querySelectorAll('#table1_header th,#table1_header td')].map(e=>({
    name:e.innerText.trim(),labels:[e.getAttribute('data-points-possible')||'',e.title||'',e.getAttribute('aria-label')||'']
  }))):[]
  return name=>{
    const d=details.filter(x=>equal(x.name,name)),v=cols.filter(x=>equal(x.name,name))
    const pts=new Set()
    for(const row of [...d,...v]){
      row.labels.forEach((s,i)=>{
        const m=i===0?s.trim().match(/^(\d+(?:\.\d+)?)$/):s.match(/(?:可能的分数|满分|总分值|points possible)\s*[:：]?\s*(\d+(?:\.\d+)?)/i)
        if(m&&Number(m[1])>0)pts.add(Number(m[1]))
      })
    }
    return {description:d.length===1?d[0].description:'',max:pts.size===1?[...pts][0]:null,conflict:pts.size>1}
  }
}
async function firstLink(queue,name,c) {
  const href=await queue.evaluate(wanted=>{
    const norm=x=>x.normalize('NFC').replace(/\s/g,'').replace(/（/g,'(').replace(/）/g,')')
    const row=[...document.querySelectorAll('tr')].find(r=>r.cells.length>=5&&r.getBoundingClientRect().height>0&&
      r.cells[0].innerText.trim()==='作业'&&norm(r.cells[1].innerText)===norm(wanted))
    const a=row?.cells[2].querySelector('a[href]')
    return a&&a.getBoundingClientRect().width>0&&!a.hasAttribute('download')&&a.protocol==='https:'&&a.origin===location.origin?a.href:null
  },name)
  if(!href)return null
  const u=new URL(href)
  if(!allowed(u,c.site,c.course_id)||/delete|remove|reconcile|submit/i.test(href))return null
  return href
}
async function visibleMax(ctx,queue,c,title,who) {
  const href=await firstLink(queue,title,c)
  if(!href)return null
  let p
  try{
    p=await openLink(ctx,href)
    if(!allowed(parsed(p),c.site,c.course_id)||!equal((await label(p)).replace(/\s[—-]\s/,' – '),'为作业 '+title+' 评分 – '+c.course)||!equal(await grader(p),who))return null
    return await p.evaluate(()=>{
      const g=document.querySelector('#currentAttempt_grade')
      if(!g)return null
      const t=document.body.innerText.split('给下一个项目评分').pop().split('单击以显示/隐藏评分')[0].slice(0,600)
      const pts=[...t.matchAll(/\/\s*(\d+(?:\.\d+)?)/g)].map(m=>+m[1])
      return pts.length>=2&&pts[0]>0&&pts.every(n=>n===pts[0])?pts[0]:null
    })
  }catch{return null}finally{if(p)await p.close().catch(()=>{})}
}

class Room {
  constructor(ctx,request,home,root) {
    this.ctx=ctx;this.home=home;this.root=root
    const {site,term,slot,course,client}=request
    this.c={site:site?new URL(site).host:undefined,asked:course,term,slot,client}
    this.session=new Session(this.c,root,false)
  }
  async page(kind,optional=false) {
    const hits=[]
    for(const p of this.ctx.pages()){
      if(allowed(parsed(p),this.c.site,this.c.course_id)&&patterns[kind].test(await label(p)))hits.push(p)
    }
    if(!hits.length&&optional)return null
    requireThat(hits.length===1,'请在本窗口只保留本课程的一个'+({queue:'“需要评分”',catalog:'“我的作业”',center:'“完整成绩中心”',grade:'“为作业评分”'})[kind]+'页面。')
    requireThat(equal(this.me,await grader(hits[0])),'登录账号变化，请结束本次窗口再开始。')
    return hits[0]
  }
  async inventory(seconds=0){
    requireThat(!this.session.w,'已建立批次，可直接继续。')
    const c=this.c,until=Date.now()+Math.max(0,Math.min(160,Number(seconds)||0))*1000
    let p
    do{
      p=await fromHome(this.ctx,c)
      if(p||Date.now()>=until)break
      await pause(1200)
    }while(this.ctx.pages().length)
    if(!p)return {waiting:'请本人在新窗口登录后打开目标课程，并确认课程名称一致。',course:c.asked}
    const u=parsed(p)
    requireThat(allowed(u,c.site,c.course_id)&&u.searchParams.get('course_id'),'当前课程与本批不符。')
    const name=await grader(p)
    requireThat(name&&(!this.me||equal(name,this.me)),'请重新打开正确的教师账号。')
    this.me=name;c.site=u.host;c.course_id=u.searchParams.get('course_id')
    c.slot=c.slot||'teacher-'+tag(c.site+'|'+bb.clean(name))
    c.term=c.term||'course-'+tag(c.site+'|'+c.course_id)
    await expandMenu(p)
    await this.session.openCourse(p)
    const q=await this.page('queue'),cat=await this.page('catalog'),center=await this.page('center',true)
    await queueAll(q)
    const d=await this.session.inventory(q,cat)
    requireThat(courseMatches(d.course,c.asked),'课程名不一致，请回到正确课程。')
    c.course=d.course
    const lookup=await metadata(cat,center)
    const items=[],seen=new Set()
    this.notes={}
    for(const row of d.counts){
      const key='K'+tag(bb.clean(row.title)).slice(0,7)
      requireThat(!seen.has(key),'重复项目标题，需先拆分。');seen.add(key)
      const {description,max,conflict}=lookup(row.title)
      const state=row.state==='outside'?'candidate':row.state
      let top=max,source=max?'label':null
      if(!max&&state==='candidate'&&!conflict){
        top=await visibleMax(this.ctx,q,c,row.title,this.me)
        if(top)source='visible_grade_header'
      }
      items.push({key,title:row.title,count:row.count,late:row.late,state,max:top,source,conflict,teacher_files:row.files.length})
      if(description)this.notes[key]=description
    }
    this.items=items
    this.info={school:c.site,course:c.course,items,center:!!center}
    store(path.join(this.home,'inventory.json'),this.info)
    return this.info
  }
  async take(wanted){
    requireThat(this.items,'请先盘点课程。')
    const c=this.c,s=this.session
    const all=wanted.length===1&&wanted[0]==='all'
    const selected=all?this.items.filter(x=>x.state==='candidate'&&x.max&&!x.conflict).map(x=>x.key):wanted
    const items={}
    for(const choice of selected) {
      const m=/^(K[0-9a-f]{7})(?:=(\d+(?:\.\d+)?))?$/.exec(choice)
      requireThat(m,'只选择盘点返回的项目编号。')
      const row=this.items.find(r=>r.key===m[1])
      requireThat(row&&row.state==='candidate'&&!items[row.key],'项目不唯一、课程内未匹配或项目不可见。')
      const value=m[2]?Number(m[2]):row.max
      requireThat(value>0&&value<1e9&&(!row.max||row.max===value)&&!row.conflict,'请核实平台满分。')
      items[row.key]=[row.title,value]
    }
    const excluded=this.items.filter(x=>!(x.key in items)).map(x=>x.key)
    if(!selected.length)return {selected:0,excluded,reason:'未选项目或尚未查到满分。'}
    const center=this.center&&!this.center.isClosed()?this.center:await this.page('center')
    this.center=center
    if(!s.w){
      c.items=items
      const result=await s.scan(await this.page('queue'),await this.page('catalog'))
      this.scanInfo={selected:result.selected,issues:result.issues,excluded}
      if(!s.w)return this.scanInfo
    }else requireThat(JSON.stringify(c.items)===JSON.stringify(items),'已有批次，不能在进行中换项目。')
    if(!s.valid)this.collect=await s.collect(center)
    const r=this.collect
    if(!s.valid)return {...this.scanInfo,progress:r.progress,check:r.check,need:r.need||'请查看队列和下载状态。'}
    if(!this.teacher&&r.attempts>r.skipped_graded){
      this.teacher=await s.sources(await this.page('catalog'))
      this.teacher.descriptions=Object.fromEntries(Object.keys(this.notes).filter(k=>s.w.delivery.snap.scope.items[k]).map(k=>[k,this.notes[k]]))
      store(path.join(this.home,'teacher.json'),this.teacher)
    }
    const valid={...this.scanInfo,out:s.out,download:r.done,parsed:r.parsed,attempts:r.attempts,missing:r.missing,held:r.held,
      skipped_graded:r.skipped_graded,visual:r.visual,teacher_files:this.teacher?.fetched||0,source_issues:this.teacher?.manual||[]}
    store(path.join(this.home,'batch.json'),valid)
    return valid
  }
  async submit(cmd){
    const s=this.session
    requireThat(cmd.graderOnly===true&&s.valid,'只可在本批得到委派录入授权后继续。')
    if(s.allSkipped)return {sent:0,skipped:s.allSkipped}
    const ready=read(path.join(this.home,'draft.json'))
    requireThat(cmd.check&&ready.check===cmd.check&&ready.ready>0,'请先核实本批有效复核稿。')
    requireThat(!ready.incomplete,'请先完成余下评阅。')
    requireThat(cmd.late===true||cmd.skipLate===true||!ready.late_ready,'迟交成绩需明确暂缓或按本次复核稿提交。')
    requireThat(cmd.withFeedback===true||!ready.feedback_ready,'本稿含学生反馈，需要教师明确授权随分提交。')
    requireThat(!cmd.withFeedback||ready.feedback_ready>0,'没有授权范围内的学生反馈可提交。')
    const options=JSON.stringify([!!cmd.late,!!cmd.skipLate,!!cmd.withFeedback])
    if(!s.w.job){
      const a=await s.eligible(this.center)
      if(a.unverified.length)return {sent:0,unverified:a.unverified,reason:'无法确认委派列，保留本地结果。'}
      s.permit=true
      await s.stage(cmd.check)
      s.options=options
      if(cmd.skipLate){
        const skip=new Set(ready.late_refs)
        for(const [idx,r] of s.w.job.rows.entries())if(skip.has(r.ref)&&s.w.job.marks[idx]==='.'){
          r.deferred=true;s.w.job.marks[idx]='!'
        }
      }
      store(path.join(this.home,'staged.json'),{check:cmd.check,options})
    }
    requireThat(s.boundCheck===cmd.check,'本批评分版本已发生变化。')
    requireThat(s.options===options,'续传必须保持本批反馈和迟交选项。')
    const job=s.w.job
    const i=job.marks.indexOf('.')
    const deferred=job.rows.filter(r=>r.deferred).length
    if(i<0)return {sent:0,stop:'no_pending',deferred,...bb.status(job)}
    let g=await this.page('grade',true)
    if(!g){
      const q=await this.page('queue')
      const href=await firstLink(q,job.rows[i].title,this.c)
      if(!href)return {sent:0,need:'请本人在本窗口从“需要评分”打开所选作业的首个评分页。'}
      g=await openLink(this.ctx,href)
      this.originalQueue=q;this.openedViewer=g
    }
    requireThat(allowed(parsed(g),this.c.site,this.c.course_id)&&patterns.grade.test(await label(g))&&equal(await grader(g),this.me),'当前评分页面未能核实。')
    const otherTitles=this.items.filter(x=>!job.scope.items[x.key]).map(x=>x.title)
    const result=await s.submit(g,{ms:45000,withFeedback:cmd.withFeedback===true,otherTitles})
    if(result.stop==='end'&&result.ready&&result.sent&&!result.uncertain&&patterns.queue.test(await label(g))){
      // Per-assignment queues can end before the next selected column starts.
      if(this.openedViewer===g&&this.originalQueue!==g&&!this.originalQueue.isClosed()){
        await g.close()
        result.stop='yield'
      }
    }
    return {deferred,...result}
  }
  async act(v){
    if(v.op==='inventory')return this.inventory(v.wait)
    if(v.op==='take')return this.take(v.items)
    if(v.op==='submit')return this.submit(v)
    if(v.op==='web-status')return this.session.w?desk.digest(this.session.w):{inventory:!!this.items,open:true}
    if(v.op==='history'&&this.session.w?.job)return this.session.audit(this.center)
    if(v.op==='close')return {closed:true}
    throw Error('当前状态不支持此操作。')
  }
  async close(){await this.session.close()}
}

async function serve(home,fixture) {
  const args=read(path.join(home,'request.json'))
  const root=path.join(path.dirname(path.dirname(home)),fixture?'simulation':'courses')
  const state=path.join(home,'state.json')
  let heartbeat,browser,ctx,room,running=true,last=Date.now(),busy=null,finished=false
  const publish=(extra={})=>store(state,{pid:process.pid,at:Date.now(),busy,...extra})
  try{
    const {chromium}=require('playwright-core')
    browser=await chromium.launch({headless:!!fixture,executablePath:executable()})
    ctx=await browser.newContext({acceptDownloads:true,serviceWorkers:'block'})
    room=new Room(ctx,args,home,root)
    browser.on('disconnected',()=>{running=false})
    if(fixture){await fixture(ctx,args,home)}
    else{
      const p=await ctx.newPage()
      if(args.site){
        const u=new URL(args.site)
        requireThat(allowed(u)&&!u.search&&!u.hash,'请使用学校公开的 HTTPS 入口。')
        await p.goto(u.href,{waitUntil:'domcontentloaded',timeout:30000}).catch(()=>{})
      }else{
        await p.setContent(fs.readFileSync(path.join(__dirname,'../../tools/welcome.html'),'utf8'))
        await p.locator('#course').evaluate((e,x)=>{e.textContent=x},args.course)
      }
    }
    publish()
    heartbeat=setInterval(()=>publish(),4000)
    const inbox=path.join(home,'inbox'),replies=path.join(home,'replies')
    while(running&&ctx.pages().length&&Date.now()-last<90*60*1000){
      const todo=fs.readdirSync(inbox).filter(f=>/^[a-f0-9]{20}\.json$/.test(f)).sort()
      if(!todo.length){await pause(180);continue}
      const id=todo[0],dest=path.join(replies,id),src=path.join(inbox,id)
      const cmd=read(src)
      fs.unlinkSync(src);busy=cmd.op;publish()
      try{
        requireThat(cmd.expires>=Date.now(),'请求已超时，未执行。')
        const result=await room.act(cmd)
        if(cmd.op==='close'){running=false;finished=true}
        store(dest,{ok:true,result})
      }catch(e){
        const message=String(e.message).split('\n')[0].replace(/https?:\/\/\S+/g,'[school]').slice(0,240)
        store(dest,{ok:false,error:message})
      }
      busy=null;last=Date.now();publish()
    }
  }finally{
    if(heartbeat)clearInterval(heartbeat)
    try{if(room)await room.close()}finally{
      if(browser)await browser.close().catch(()=>{})
      publish({closed:true,requested:finished})
    }
  }
}
if(require.main===module){
  const home=path.resolve(process.argv[2])
  serve(home).catch(e=>{
    store(path.join(home,'state.json'),{closed:true,error:String(e.message).split('\n')[0].replace(/https?:\/\/\S+/g,'[school]').slice(0,190)})
    process.exitCode=1
  })
}
module.exports={Room,serve,courseMatches,store}
