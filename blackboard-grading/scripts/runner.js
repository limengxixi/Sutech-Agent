// Optional separate, interactive desktop runner. Uses a fresh, nonpersistent browser context.
// It never attaches to an existing login, reads cookies or calls an LMS endpoint directly.
'use strict'
const fs=require('fs'),path=require('path'),readline=require('readline'),cp=require('child_process')
const crypto=require('crypto'),bb=require('./original'),desk=require('./desk'),files=require('./download')
const uid=()=>crypto.randomBytes(10).toString('hex')
function check(ok,err){if(!ok)throw Error(err)}
const read=file=>JSON.parse(fs.readFileSync(file,'utf8').replace(/^\uFEFF/,''))
function write(file,obj){
  fs.mkdirSync(path.dirname(file),{recursive:true})
  const part=file+'.part'
  fs.writeFileSync(part,JSON.stringify(obj))
  // Windows search and virus scanners may briefly keep the previous checkpoint open.
  // Retry the local rename only. Never repeat a web submission after an I/O error.
  for(let i=0;;i++){
    try{fs.renameSync(part,file);break}
    catch(e){
      if(!['EACCES','EPERM','EBUSY'].includes(e.code)||i>=7)throw e
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)),0,0,10*2**i)
    }
  }
}
function executable(){
  const found=[process.env.BB_CHROME,
    process.env.PROGRAMFILES&&path.join(process.env.PROGRAMFILES,'Google','Chrome','Application','chrome.exe'),
    process.env['PROGRAMFILES(X86)']&&path.join(process.env['PROGRAMFILES(X86)'],'Microsoft','Edge','Application','msedge.exe'),
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome','/usr/bin/chromium','/usr/bin/google-chrome']
  return found.find(x=>x&&fs.existsSync(x))
}
function dependencies(){
  let engine=false
  try{engine=!!require('playwright-core').chromium}catch(e){}
  return {node:process.versions.node,playwrightCore:engine,browser:!!executable(),python:process.env.PYTHON||'python'}
}
// Local, controlled browser or synthetic in-memory pages. The IAB uses desk.js directly.
function adapter(page,dir,teacherFiles=false){
  return {url:async()=>page.url(),title:()=>page.title(),goto:url=>page.goto(url,{waitUntil:'domcontentloaded'}),
    playwright:{locator:(...args)=>page.locator(...args),evaluate:fn=>page.evaluate(fn),
      getByText:(...args)=>page.getByText(...args),
      waitForEvent:async(ev,opts)=>{
        check(ev==='download','non_download')
        const d=await page.waitForEvent(ev,opts)
        return {path:async()=>{
          let suffix='.zip'
          if(teacherFiles){
            suffix=path.extname(d.suggestedFilename()).toLowerCase()
            if(!/^\.(pdf|docx|png|jpe?g|md|txt|xlsx)$/.test(suffix))suffix='.bin'
          }
          const file=path.join(dir,uid()+suffix)
          fs.mkdirSync(dir,{recursive:true})
          await d.saveAs(file)
          return file
        }}
      }
    }}
}
function args(name,...rest){return ['-B','-X','utf8',path.join(__dirname,name),...rest]}
function sync(...a){
  const pr=cp.spawnSync(process.env.PYTHON||'python',args('grade.py',...a),{encoding:'utf8',maxBuffer:8*1024*1024})
  if(pr.error)throw pr.error
  if(pr.status!==0&&pr.status!==2)throw Error('local_'+a[0]+' '+pr.stderr.slice(-280))
  return JSON.parse(pr.stdout)
}
function prepare(scope,root,jobs){
  const child=cp.spawn(process.env.PYTHON||'python',args('preload.py',root,String(jobs)),{windowsHide:true,stdio:['pipe','pipe','pipe']})
  let ok,fail
  const ready=new Promise((yes,no)=>{ok=yes;fail=no})
  const saved=new Map(),stats=[]
  const pipe=readline.createInterface({input:child.stdout,crlfDelay:Infinity})
  let err='',finished=false
  child.stderr.on('data',b=>{err=(err+b).slice(-400)})
  child.stdin.on('error',e=>{err=e.code})
  pipe.on('line',line=>{
    try{
      const x=JSON.parse(line)
      if(x.out)ok(x)
      else{stats.push(x);if(x.saved)saved.set(x.saved,x)}
    }catch(e){fail(Error('preload_output'))}
  })
  child.on('error',e=>fail(e))
  const exit=new Promise(done=>child.on('close',code=>{finished=true;fail(Error('preload_setup '+err));done(code)}))
  child.stdin.write(JSON.stringify(scope)+'\n')
  return {ready,saved,stats,enqueue:g=>{if(!finished)child.stdin.write(JSON.stringify(g)+'\n')},
    close:async()=>{if(!finished)child.stdin.end();return await exit}}
}
function protect(out){
  const active=path.join(out,'private','runner.lock')
  fs.mkdirSync(path.dirname(active),{recursive:true})
  try{fs.writeFileSync(active,String(process.pid),{flag:'wx'})}
  catch(e){
    const pid=Number(fs.readFileSync(active,'utf8'))
    if(pid>0)try{process.kill(pid,0);throw Error('busy')}catch(err){if(err.code!=='ESRCH')throw Error('workspace_in_use')}
    fs.writeFileSync(active,String(process.pid))
  }
  return ()=>{if(fs.existsSync(active)&&fs.readFileSync(active,'utf8')===String(process.pid))fs.unlinkSync(active)}
}

class Session{
  constructor(config,root,permission=false) {
    this.c=config;this.root=path.resolve(root);this.permit=permission
    this.jobs=config.jobs||Math.min(8,Math.max(1,Math.floor(require('os').cpus().length/2)))
    this.slot=uid();this.steps=[];this.counts={}
  }
  async openCourse(page){
    check(!this.w,'already_scanned')
    const url=new URL(page.url()),id=url.searchParams.get('course_id')
    check(url.protocol==='https:'&&url.host===this.c.site&&id&&(!this.c.course_id||this.c.course_id===id),'open_course_home_first')
    const nav=await page.evaluate(()=>{
      const items=[...document.querySelectorAll('nav a[href], [role="navigation"] a[href], #courseMenuPalette a[href], #courseMenu a[href], #navigationPane a[href], #controlPanelPalette a[href], #controlPanel a[href], .navigationPane a[href]')].filter(a=>a.getBoundingClientRect().width>0&&
        a.getBoundingClientRect().height>0&&!a.hasAttribute('download')&&getComputedStyle(a).visibility==='visible')
      return {account:!!document.querySelector('#global-nav-link')?.innerText.trim(),
        links:items.map(a=>[a.innerText.trim(),a.href])}
    })
    check(nav.account,'login_in_this_window')
    const context=page.context(),roles={queue:['需要评分'],catalog:['我的作业','Assignments'],center:['完整成绩中心','完整评分中心','Full Grade Center']}
    const result={opened:[],present:[],manual:[]}
    const ready=[]
    for(const [key,names] of Object.entries(roles)){
      const hits=new Set()
      for(const [name,href] of nav.links){
        if(!names.some(n=>bb.clean(n)===bb.clean(name)))continue
        let v
        try{v=new URL(href)}catch(e){continue}
        if(v.origin!==url.origin||v.username||v.password||v.searchParams.get('course_id')!==id)continue
        v.hash=''
        hits.add(v.href)
      }
      if(hits.size!==1){result.manual.push(key);continue}
      const target=[...hits][0]
      if(context.pages().some(p=>p.url().split('#')[0]===target))result.present.push(key)
      else ready.push([key,target])
    }
    const outcomes=await Promise.all(ready.map(async ([key,target])=>{
      const child=await context.newPage()
      try {
        await child.goto(target,{waitUntil:'domcontentloaded',timeout:22000})
        const arrived=new URL(child.url())
        if(arrived.origin===url.origin&&arrived.searchParams.get('course_id')===id)return [key,'opened']
      }catch(e){}
      return [key,'manual']
    }))
    for(const [key,outcome] of outcomes)result[outcome].push(key)
    return result
  }
  async scan(queue,cat) {
    check(!this.w,'new_session_required')
    const before=Date.now()
    const d=await desk.discover(adapter(queue),adapter(cat),this.c)
    if(!d.snap.rows.length)return d.report
    this.home=prepare(d.snap.scope,this.root,this.jobs)
    const {out,cache}=await this.home.ready
    this.out=out;this.unlock=protect(out)
    this.dir=path.join(out,'private','zips')
    this.receipt=path.join(out,'private','receipts',this.slot+'.json')
    this.w=desk.create(d,this.c.refresh?{}:cache)
    this.steps.push(['scan',Date.now()-before]);this.store()
    return {...d.report,out}
  }
  async inventory(queue,cat){
    const d=await desk.discover(adapter(queue),adapter(cat),{...this.c,items:{}})
    const items={}
    d.report.items.forEach((x,i)=>{if(x.state==='outside')items['K'+(i+1)]=[x.title,null]})
    return {counts:d.report.items,course:d.snap.scope.course,course_id:d.snap.scope.course_id,items}
  }
  store(){
    if(!this.w)return
    const info={
      at:Date.now(),stageMilliseconds:this.w.stats,elapsedMilliseconds:this.steps,counts:this.counts,
      preloaded:this.home.stats.filter(x=>x.saved).length,
      submitted:this.w.job?bb.status(this.w.job):undefined}
    write(path.join(this.out,'private','browser-stats.json'),info)
    write(path.join(this.out,'private','timings',this.slot+'.json'),info)
  }
  async sources(catalog,keys){
    check(this.w,'scan_before_sources')
    await catalog.bringToFront()
    const dir=path.join(this.out,'private','teacher',this.slot)
    const t=adapter(catalog,dir,true)
    const result=await desk.sources(t,this.w,{library:this.c.library,keys})
    const target=path.join(dir,keys?('catalog-'+uid()+'.json'):'catalog.json')
    write(target,{...result.catalog,incomplete:result.partial,manual:result.manual})
    this.store()
    return {catalog:target,fetched:result.fetched,ready:Object.keys(result.catalog.items),manual:result.manual}
  }
  async collect(center,options={}){
    check(this.w&&!this.completed,'scan_before_collect')
    const started=Date.now(),t=adapter(center,this.dir)
    await center.bringToFront()
    const r=await desk.download(t,this.w,{ms:Infinity,...options,onSaved:g=>{
      write(this.receipt,desk.snapshot(this.w));this.home.enqueue(g)
    }})
    this.counts.selections=(this.counts.selections||0)+r.picked
    this.counts.zips=(this.counts.zips||0)+r.done
    this.store()
    if(r.check||r.need||this.w.delivery.tasks.some(x=>!['manual','reuse','saved'].includes(x.state)))return r
    const err=await this.home.close()
    const receipt=desk.snapshot(this.w)
    if(!receipt.groups.length)return {...r,need:'manual'}
    write(this.receipt,receipt)
    // Only replace a path with reuse after the pipe acknowledged that exact group.
    const combined=path.join(this.out,'private','receipts',this.slot+'-merged.json')
    const groups=receipt.groups.map(g=>!err&&this.home.saved.has(g.k)?{k:g.k,n:g.n,mark:g.mark,reuse:'all'}:g)
    write(combined,{...receipt,groups})
    const args=['ingest',combined,'--root',this.root,'--jobs',String(this.jobs)]
    const m=sync(...args)
    this.completed=true;this.steps.push(['collect_and_parse',Date.now()-started])
    this.manifest=path.join(this.out,'manifest.json')
    if(Object.keys(m.issues).length)desk.omit(this.w,Object.keys(m.issues))
    check(JSON.stringify(read(this.manifest).rows)===JSON.stringify(bb.manifest(desk.ticketScope(this.w)).rows),'manifest_or_archive_mismatch')
    this.valid=true
    this.allSkipped=m.attempts>0&&m.skipped_graded===m.attempts&&m.not_imported===0?m.attempts:0
    this.counts.parsed=this.home.stats.reduce((s,g)=>s+(g.parsed||0),m.parsed)
    this.store()
    return {...r,attempts:m.attempts,expected:m.expected,missing:m.unavailable,parsed:this.counts.parsed,held:m.hold,skipped_graded:m.skipped_graded,visual:m.visual_only,preloaded:this.home.saved.size,out:this.out}
  }
  async eligible(center){
    check(this.w&&this.valid,'collect_first')
    await center.bringToFront()
    const v=await desk.preflight(adapter(center),this.w);this.store();return v
  }
  async stage(expectedCheck){
    check(this.valid&&this.permit&&this.w&&!this.w.job,'need_delegated_permission')
    if(this.allSkipped)return {total:this.allSkipped,ready:0,skipped:this.allSkipped,reason:'already_graded'}
    const ticket=sync('handoff','--out',this.out,'--ticket')
    check(!expectedCheck||ticket.check===expectedCheck,'review_changed')
    desk.bind(this.w,ticket,'grader-only')
    this.boundCheck=ticket.check
    const job=this.w.job
    this.journal=path.join(this.out,'private','sent.json')
    this.saved=fs.existsSync(this.journal)?read(this.journal):{}
    // A server response may be lost. A fresh scan cannot re-issue such a pending write.
    for(const [i,row] of job.rows.entries()){
      const old=this.saved[row.ref]
      if(row.score==null||!old)continue
      job.marks[i]=old.value===row.score?old.status:'!'
    }
    this.store()
    return bb.status(job)
  }
  remember(){
    const job=this.w.job
    for(const [i,row] of job.rows.entries()){
      const status=job.marks[i]
      if(row.deferred)continue
      if('v?+!'.includes(status))this.saved[row.ref]={status,value:row.score}
    }
    write(this.journal,this.saved)
  }
  saveConfirmed(){
    const stamp=bb.save(this.w.job)
    if(!/[+v]/.test(stamp.marks))return
    const file=path.join(this.out,'private','confirmed-grader.json')
    write(file,stamp)
    sync('remember-submitted','--out',this.out,file)
  }
  async submit(grade,opts={}){
    check(this.permit,'not_authorized')
    if(this.valid&&this.allSkipped)return {stop:'no_pending',skipped:this.allSkipped,sent:0}
    if(!this.w.job)await this.stage()
    await grade.bringToFront()
    const r=await desk.submit(adapter(grade),this.w,{ms:Infinity,...opts,checkpoint:()=>this.remember()})
    this.remember();this.store();this.saveConfirmed()
    const {saved,...compact}=r
    return compact
  }
  async audit(center){
    if(this.valid&&this.allSkipped)return []
    await center.bringToFront()
    const r=await desk.audit(adapter(center),this.w)
    this.remember();this.store();this.saveConfirmed();return r
  }
  async close(){try{if(this.home)await this.home.close()}finally{if(this.unlock)this.unlock()}}
}
function bundle(){
  return ['original.js','download.js','desk.js'].map(n=>fs.readFileSync(path.join(__dirname,n),'utf8').split(/\r?\n/)
    .filter(line=>!/^if\(typeof module|^\s*\/\//.test(line)).join('\n').trim()).join(';\n')
}
async function main(){
  const [config,...flags]=process.argv.slice(2)
  if(config==='--source'){console.log(bundle());return}
  if(config==='--doctor'){console.log(JSON.stringify(dependencies()));return}
  check(config,'node scripts/runner.js config.json [--allow-grader]')
  const c=read(config),url=new URL(c.url)
  check(url.protocol==='https:'&&!url.password&&!url.username&&!!c.slot&&!!c.term,'config')
  c.site=url.host
  const chromium=require('playwright-core').chromium
  const browser=await chromium.launch({headless:false,executablePath:executable()})
  const session=new Session(c,path.resolve(path.dirname(config),c.root||'courses'),flags.includes('--allow-grader'))
  const reader=readline.createInterface({input:process.stdin,crlfDelay:Infinity})
  try{
    const ctx=await browser.newContext({acceptDownloads:true})
    const tab=await ctx.newPage()
    await tab.goto(c.url,{waitUntil:'domcontentloaded'})
    console.log('请自行登录并进入课程，展开左侧评分中心。tabs 显示标签编号，enter 加课程页编号打开可识别的三个入口。')
    console.log('如有未识别入口，在同一窗口补齐“需要评分”“我的作业”“完整成绩中心”。筛出本人负责的最新计分尝试并显示全部。')
    console.log('inventory 盘点，scan 建队，sources 下载教师题面，collect 下载学生材料，eligible 检查列，status，exit。多门课时用 tabs 查看编号，例如 scan 1 2。')
    if(session.permit)console.log('本轮启用了委派录分。submit 评分页编号 只写评分者分数。audit 成绩中心编号 只读核验。')
    for await(const command of reader){
      try{
        const [op,x,y]=command.trim().split(/\s+/)
        if(op==='exit')break
        const pages=ctx.pages()
        async function get(n,kind){
          if(n!==undefined){check(/^\d+$/.test(n)&&pages[n],'tab_index');return pages[n]}
          const pattern={queue:/^需要评分\s*[–—-]/,catalog:/^(?:我的作业|Assignments)\s*[–—-]/,
            center:/^成绩中心\s*[–—-]/,grade:/^为作业 .+ 评分\s*[–—-]/}[kind]
          const eligible=[]
          for(const p of pages){
            const address=new URL(p.url())
            if(address.host!==c.site||c.course_id&&address.searchParams.has('course_id')&&address.searchParams.get('course_id')!==c.course_id)continue
            if(pattern.test(await p.title()))eligible.push(p)
          }
          check(eligible.length===1,'请用 tabs 查看 '+kind+' 的标签编号')
          return eligible[0]
        }
        let r
        if(op==='tabs')r=await Promise.all(pages.map(async(p,i)=>[i,new URL(p.url()).host===c.site?(await p.title()).split(' – ')[0]:'其他页面']))
        else if(op==='enter'){
          check(x!==undefined||pages.length===1,'请用 tabs 选择课程页编号')
          r=await session.openCourse(await get(x===undefined?'0':x,'course'))
        }
        else if(op==='inventory')r=await session.inventory(await get(x,'queue'),await get(y,'catalog'))
        else if(op==='scan'){
          const changed=read(config)
          check(changed.slot===c.slot&&changed.term===c.term&&changed.url===c.url,'fresh_login_required')
          for(const field of ['items','confirmed','allowHidden','course','course_id','refresh','library'])c[field]=changed[field]
          r=await session.scan(await get(x,'queue'),await get(y,'catalog'))
        }
        else if(op==='sources')r=await session.sources(await get(x,'catalog'),y?y.split(','):undefined)
        else if(op==='collect')r=await session.collect(await get(x,'center'))
        else if(op==='restore'){files.resume(session.w.delivery,x,y);r=desk.digest(session.w)}
        else if(op==='eligible')r=await session.eligible(await get(x,'center'))
        else if(op==='status')r=desk.digest(session.w)
        else if(op==='submit'&&session.permit)r=await session.submit(await get(x,'grade'))
        else if(op==='audit')r=await session.audit(await get(x,'center'))
        else r='未知命令或未授权'
        console.log(JSON.stringify(r))
      }catch(e){console.log('未继续。'+String(e.message).split('\n')[0].slice(0,240))}
    }
  }finally{reader.close();await session.close();await browser.close()}
}
if(require.main===module)main().catch(e=>{console.error(e.message);process.exitCode=1})
module.exports={adapter,Session,executable,dependencies,bundle}
