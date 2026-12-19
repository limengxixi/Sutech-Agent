// Offline test only. No browser, account, network, or gradebook.
const assert=require('assert').strict
const bb=require('./original')
const demo=require('../assets/replay.example.json')
const {execFileSync}=require('child_process')
function packed(snapshot,marks) {
  const code="import json,sys,pack;print(json.dumps(pack.pack(*json.load(sys.stdin))))"
  return JSON.parse(execFileSync(process.env.PYTHON||'python',['-B','-X','utf8','-c',code],{
    cwd:__dirname,input:JSON.stringify([bb.manifest(snapshot),marks]),encoding:'utf8'
  }))
}

// The same code reads these synthetic controls and the live Original controls.
function simulated(s,options={}) {
  const {scope,rows}=s, posted=new Map()
  let pos=0, input='',receipt=!!options.oldBanner,opened=false
  const calls={read:0,fill:0,click:0,skip:0,audit:0}
  function display(){
    const r=rows[pos],banner=receipt?'成功: 已提交成绩。\n':''
    if(!r) return {title:'需要评分 – '+scope.course,innerText:banner+'共 0 个项目需要评分。',querySelector:()=>null}
    const [title,max]=scope.items[r.k], t=r.time,hr=+t.slice(8,10)
    const time=t.slice(2,4)+'-'+Number(t.slice(4,6))+'-'+Number(t.slice(6,8))+' '+(hr<12?'上午':'下午')+(hr%12||12)+':'+t.slice(10,12)
    const field={title:'尝试成绩',value:input||options.existing?.[r.ref]||''}
    const controls={'#global-nav-link':{innerText:options.account||'模拟评分者'},'#aggregateGrade':{value:'-'},'#currentAttempt_grade':field,
      '#currentAttempt_submitButton':{getBoundingClientRect:()=>({width:opened?60:0})}}
    const lines=[banner,'正在查看 '+(pos+1)+' 个可评分项目，共 '+rows.length+' 个可评分项目',options.substitute||r.who,
      '(尝试 '+r.attempt+'，共 '+r.attempt+' 个)','给前一个项目评分','给下一个项目评分','最后评分的尝试','/'+max,'尝试',
      r.attempt>1?r.attempt:'',r.late?'(逾期)':'',time,'/'+max,'单击以显示/隐藏评分']
    return {title:'为作业 '+title+' 评分 – '+scope.course,innerText:lines.join('\n'),querySelector:x=>controls[x]}
  }
  function locator(sel,filters=[]) {
    const ready=()=>{
      const b=display()
      for(const f of filters){
        const text=f.parent==='body'?b.innerText:'提交'
        if(f.hasText&&!f.hasText.test(text)||f.hasNotText&&f.hasNotText.test(text))throw Error('not ready')
      }
      return b
    }
    return {filter:f=>locator(sel,filters.concat({...f,parent:sel})),locator:x=>locator(x,filters),
      evaluate:async fn=>{calls.read++;const b=ready();global.document=b;return fn(b)},
      fill:async v=>{ready();assert(sel.startsWith('#currentAttempt_grade['));calls.fill++;input=v;opened=!options.noButton},
      click:async()=>{
        ready()
        if(sel==='a[title="给下一个项目评分"]'){calls.skip++;pos++;receipt=false;return}
        assert.equal(sel,'#currentAttempt_submitButton')
        if(!opened)throw Error('button not active')
        calls.click++
        if(options.stuck)return
        assert(!posted.has(rows[pos].ref),'duplicate write')
        posted.set(rows[pos].ref,Number(input));input='';opened=false;pos++;receipt=!options.noBanner
        if(options.afterSend)throw Error('lost reply')
      }}
  }
  const url=async()=>'https://'+scope.site+'/demo?course_id='+scope.course_id
  function column(k) {
    const table=rows.filter(r=>r.k===k).map(r=>{
      const grade=posted.get(r.ref)
      const text={'.student':r.who+'\n尝试 '+r.attempt+'，共 '+r.attempt+' 个',
        '.graderScores':'模拟评分者\n'+(grade==null?'-':grade.toFixed(2)),'.reconciledGrade':options.final||''}
      return {querySelector:q=>({innerText:text[q]}),classList:{contains:x=>x==='notReconciled'},getBoundingClientRect:()=>({height:30})}
    })
    const loc={filter:()=>loc,evaluate:async fn=>{
      calls.audit++;global.document={title:scope.items[k][0]+': 核对成绩 – '+scope.course}
      return fn({querySelector:()=>({innerText:'模拟评分者'}),querySelectorAll:()=>table})
    }}
    return {url,playwright:{locator:()=>loc}}
  }
  return {tab:{url,playwright:{locator}},calls,posted,column}
}

async function replay(data=demo) {
  const s=bb.roster(data.scope,data.raw)
  const marks=s.rows.map((row,i)=>({ref:row.ref,score:data.scores[i]}))
  const ticket=packed(s,marks.slice().reverse())
  const j=bb.stage(s,ticket),ui=simulated({...s,rows:s.rows.slice().reverse()})
  const end=await bb.submit(ui.tab,j)
  assert.equal(end.stop,'end');assert.equal(end.left,0)
  for(const m of marks)assert.equal(ui.posted.get(m.ref),m.score)
  for(const k of new Set(s.rows.map(r=>r.k)))assert.deepEqual((await bb.audit(ui.column(k),j,k)).issues,[])
  assert.equal(bb.status(j).verified,marks.length)
  assert.equal(ui.calls.read,marks.length+1)
  return ui.calls
}
if(require.main===module)replay().then(x=>console.log('离线回放通过',x)).catch(e=>{console.error(e);process.exitCode=1})
module.exports={simulated,packed,replay}
