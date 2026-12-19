/* Offline Original editor fixture. Every browser request is intercepted in an isolated context. */
'use strict'
const path=require('node:path'),cp=require('node:child_process'),assert=require('node:assert/strict')
const {chromium}=require('playwright-core')
const {adapter,executable}=require('./runner'),{classroom}=require('./ui_test')
const bb=require('./original'),demo=require('../assets/replay.example.json')
function ticket(s){
  const rows=s.rows.map((r,i)=>({ref:r.ref,score:demo.scores[i],feedback_mode:'随分提交',feedback:'题 '+(i+1)+' 的推导请补充单位。'}))
  const x=cp.execFileSync(process.env.PYTHON||'python',['-B','-X','utf8','-c',
    'import pack,sys,json;print(json.dumps(pack.pack(*json.load(sys.stdin))))'],{
    cwd:__dirname,input:JSON.stringify([bb.manifest(s),rows,'a'.repeat(24)]),encoding:'utf8'})
  return JSON.parse(x)
}
async function check(b,editor){
  const ctx=await b.newContext({serviceWorkers:'block'})
  const fake=classroom({...demo,scope:{...demo.scope,slot:'teacher-demo'},editor})
  const t=ticket(fake.snapshot)
  const forged={...t,feedback:t.feedback.slice().reverse()}
  assert.throws(()=>bb.stage(fake.snapshot,forged))
  const job=bb.stage(fake.snapshot,t)
  const errors=[]
  try {
    await ctx.route('**/*',async route=>{
      if(new URL(route.request().url()).host!=='example.invalid')return route.abort()
      try{await fake.dispatch(route,'')}catch(e){errors.push(e.message);await route.abort().catch(()=>{})}
    })
    const page=await ctx.newPage()
    await page.goto(fake.href('grade'))
    await assert.rejects(bb.submit(adapter(page),job),/未授权/)
    assert.equal(fake.posted.size,0)
    const result=await bb.submit(adapter(page),job,{withFeedback:true})
    if(['normal','plain'].includes(editor)){
      assert.equal(result.sent,4)
      assert.equal(result.withFeedbackReceipt,4)
      for(const [i,r] of job.rows.entries()){
        assert.equal(fake.feedback.get(r.ref).text,t.feedback[i])
        assert.equal(fake.posted.get(r.ref),t.scores[i])
      }
      assert.equal((await bb.submit(adapter(page),job,{withFeedback:true})).sent,0)
    }else{
      assert.equal(fake.posted.size,0)
      assert.equal(result.withFeedbackReceipt,0)
      assert.equal(result.feedbackIssues.length,4)
      assert(result.feedbackIssues.every(x=>x.issue===(editor==='notes'?'feedback_unavailable':'feedback_occupied')))
      assert.equal(await page.locator('#currentAttempt_grade').inputValue(),'')
      assert.equal(await page.locator('#notes').inputValue(),'内部保留')
      if(editor==='occupied')assert.equal(await page.frameLocator('#feedbacktext_ifr').locator('body').innerText(),'已有教师反馈')
    }
    assert.deepEqual(errors,[])
    return {editor,posted:result.sent,skipped:result.feedbackIssues.length}
  }finally{await ctx.close()}
}
async function main(){
  const b=await chromium.launch({executablePath:executable(),headless:true})
  try{
    const report=[]
    for(const mode of ['normal','plain','occupied','image','notes'])report.push(await check(b,mode))
    console.log(JSON.stringify({exampleOnly:true,report}))
  }finally{await b.close()}
}
if(require.main===module)main().catch(e=>{console.error(e);process.exitCode=1})
