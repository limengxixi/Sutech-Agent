// Local isolated UI timing. Synthetic documents and preassigned values only.
'use strict'
const path=require('path'),fs=require('fs'),cp=require('child_process')
const assert=require('assert').strict,{chromium}=require('playwright-core')
const {Session,executable}=require('./runner')
const {classroom}=require('./ui_test')
const d=path.resolve(process.argv[2])
if(fs.existsSync(d))throw Error('new_demo_directory_required')
const invoke=(...args)=>cp.execFileSync(process.env.PYTHON||'python',['-B','-X','utf8',path.join(__dirname,'bench4.py'),d,...args],{encoding:'utf8'})
;(async()=>{
 invoke()
 const demo=JSON.parse(fs.readFileSync(path.join(d,'test.json'),'utf8')),fake=classroom(demo)
 const browser=await chromium.launch({headless:true,executablePath:executable()})
 const s=new Session(demo.scope,path.join(d,'db'),true)
 try{
  const ctx=await browser.newContext({serviceWorkers:'block',acceptDownloads:true})
  const errors=[]
  await ctx.route('**/*',async route=>{try{await fake.dispatch(route,d)}catch(e){errors.push(e.message);await route.abort()}})
  async function open(part){const p=await ctx.newPage();await p.goto(fake.href(part));return p}
  const [q,c,g,grade]=await Promise.all(['queue','catalog','center','grade'].map(open))
  const now=Date.now(),z=await s.scan(q,c);assert.equal(z.selected,182)
  const r=await s.collect(g)
  console.log('zips',r.done,'selections',r.picked,'parsed',r.parsed)
  assert.equal(r.attempts,182,JSON.stringify({r,errors}))
  assert.equal(r.picked,29);assert.equal(r.done,10)
  const grading=Date.now()
  invoke(s.out)
  const ready=await s.eligible(g)
  assert.equal(ready.eligible.length,10)
  const started=Date.now()
  const res=await s.submit(grade)
  assert.equal(res.sent,182,JSON.stringify({res,errors}))
  const end=Date.now()
  console.log('submissions',res.stop,res.sent,res.receipt)
  assert.equal(fake.posted.size,182)
  fake.snapshot.rows.forEach((r,i)=>assert.equal(fake.posted.get(r.ref),demo.scores[i]))
  const verified=await s.audit(g)
  assert.equal(verified.reduce((a,x)=>a+(x.verified||0),0),182,JSON.stringify(verified))
  assert.deepEqual(errors,[])
  const fin=Date.now()
  const stats={synthetic:true,unit:"milliseconds",browser:browser.version(),files:r.attempts,projects:r.done,selections:r.picked,preloaded:r.preloaded,
    duration:{prepare:grading-now,artificial:started-grading,submit:end-started,audit:fin-end,total:fin-now},
    writeCount:fake.posted.size,checked:verified.reduce((a,x)=>a+x.verified,0),ops:s.w.stats}
  console.log(JSON.stringify(stats));fs.writeFileSync(path.join(d,'stats.json'),JSON.stringify(stats))
 }finally{await s.close();await browser.close()}
})().catch(e=>{console.error(e.stack);process.exitCode=1})
