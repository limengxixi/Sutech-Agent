// Blackboard Original, Chinese UI. Paste this declaration into the supported browser REPL.
// It only uses the supplied Tab. No code is injected into the site to perform writes.
var bb = (() => {
  const clean = x => String(x ?? '').normalize('NFC').replace(/\s/g,'').replace(/（/g,'(').replace(/）/g,')')
  function need(ok,msg) { if (!ok) throw Error(msg) }
  // Transport checksum only. On screen we match the full name, attempt, item and time.
  function sum(fields) {
    let h=2166136261
    for(const c of JSON.stringify(fields)) h=Math.imul(h^c.codePointAt(0),16777619)>>>0
    return h.toString(16).padStart(8,'0')
  }
  const key = (title,who,n) => JSON.stringify([clean(title),clean(who),n])
  // slot is a local account label. The page provides its visible grader label only.
  const identity=(site,slot,name)=>sum(['account-v4',site,slot,clean(name)])
  const owner=s=>s.actor?[s.slot,s.actor]:[]
  function matches(s,name) {
    return s.actor?!!name&&s.actor===identity(s.site,s.slot,name):s.site==='example.invalid'
  }
  function roster(scope,raw) {
    const {site,course_id,course,term,items}=scope
    need([site,course_id,course,term].every(x=>typeof x==='string'&&x.trim()),'课程范围缺失')
    need(scope.site==='example.invalid'||(scope.slot&&/^[0-9a-f]{8}$/.test(scope.actor)),'请建立账号工作区')
    const titles=new Map()
    for (const [k,[title,max]] of Object.entries(items)) {
      need(k && clean(title) && !titles.has(clean(title)) && Number.isFinite(max) && max>0,'检查同名项目与满分')
      titles.set(clean(title),k)
    }
    const rows=[], seen=new Set(), people=new Set()
    for(const q of raw) {
      const k=titles.get(clean(q.item))
      if(!k) continue
      const txt=clean(q.txt), a=txt.match(/\(尝试(\d+)(?:[，,]共(\d+)个)?\)$/)
      const who=a?txt.slice(0,a.index):txt, attempt=a?+a[1]:1
      need(who && !who.includes('尝试') && attempt>0 && (!a?.[2]||attempt===+a[2]),'先在队列中筛出最新计分尝试')
      const d=clean(q.stamp).match(/^(\d{4})年(\d{1,2})月(\d{1,2})日(\d{1,2}):(\d{2}):(\d{2})(?:\(?(逾期)\)?)?$/)
      need(d,'核实提交日期显示格式')
      const time=d.slice(1,7).map(x=>x.padStart(2,'0')).join('')
      const ref=sum([site,course_id,term,course,...owner(scope),k,items[k][0],String(items[k][1]),who,time,attempt])
      const person=key(q.item,who,attempt)
      need(!seen.has(ref)&&!people.has(person),'同名同次或重复记录，先拆分该项目')
      seen.add(ref); people.add(person)
      rows.push({ref,k,who,time,attempt,late:!!d[7]})
    }
    return {scope,rows}
  }
  function manifest(s) {
    return {scope:s.scope,rows:s.rows.map(({ref,k,time,attempt,late})=>({ref,k,time,attempt,late}))}
  }
  async function atSite(tab,scope,requireId=false) {
    const u=new URL(await tab.url())
    const id=u.searchParams.get('course_id')
    need(u.host===scope.site && (!requireId&&!id || id===scope.course_id),'当前标签页与目标课程不符')
  }
  async function scan(tab,scope) {
    await atSite(tab,scope,true)
    const q=await tab.playwright.evaluate(()=>({
      title:document.title,me:document.querySelector('#global-nav-link')?.innerText.split('\n')[0].trim(),
      count:document.body.innerText.match(/共\s*([\d,]+)\s*个项目需要评分/)?.[1]?.replace(/,/g,''),
      raw:[...document.querySelectorAll('tr')].filter(r=>r.children.length>=5&&r.children[0].innerText.trim()==='作业')
        .map(r=>({item:r.children[1].innerText.trim(),stamp:r.children[3].innerText.trim(),txt:r.children[2].querySelector('a')?.innerText.trim()}))
    }))
    need(matches(scope,q.me),'请在当前评分账号内重建队列')
    need(clean(q.title)===clean('需要评分 – '+scope.course)&&q.raw.length===Number(q.count),'核对课程，筛选作业并显示全部待评行')
    return roster(scope,q.raw)
  }
  // Bind the compact score vector once. The hot path never searches the entire class.
  function stage(s,ticket,saved) {
    const {site,course_id,term,course,items}=s.scope
    const comments=ticket.feedback
    need(ticket.version===undefined?comments===undefined:
      typeof ticket.version==='string'&&/^[a-f0-9]{24}$/.test(ticket.version)&&Array.isArray(comments)&&comments.length===s.rows.length,
      '复核稿版本或反馈清单无效')
    const byTitle=new Map(), byAttempt=new Map()
    const rows=s.rows.map((x,i)=>{
      const [title,max]=items[x.k],score=ticket.scores[i]
      need(score===null||(Number.isFinite(score)&&score>=0&&score<=max),'分数缺失或越界')
      byTitle.set(clean('为作业 '+title+' 评分 – '+course),x.k)
      byAttempt.set(key(title,x.who,x.attempt),i)
      const feedback=comments?comments[i]:null
      need(feedback===null||(score!==null&&typeof feedback==='string'&&feedback.trim()&&Array.from(feedback).length<=1000&&!/[\x00-\x1f\x7f]/.test(feedback)),'反馈与分数未配对')
      return {...x,title,max,score,...(feedback?{feedback}:{})}
    })
    const payload=[site,course_id,term,course,...owner(s.scope),rows.map(r=>[r.ref,r.k,r.title,String(r.max),r.time,r.attempt,r.late,r.score===null?null:String(r.score)])]
    if(comments)payload.push(ticket.version,comments)
    const check=sum(payload)
    need(ticket.check===check && rows.length===ticket.scores.length && rows.length===byAttempt.size,'清单与分数不匹配，按原记录标识重新配对')
    const marks=saved ? Array.from(saved.marks) : rows.map(r=>r.score===null?'-':'.')
    need(!saved||saved.check===check&&marks.length===rows.length&&marks.every((m,i)=>rows[i].score===null?m==='-':'.?+!v'.includes(m)),'断点不属于这份清单')
    return {scope:s.scope,rows,check,byTitle,byAttempt,marks,precise:{...saved?.precise}}
  }
  function save(j){
    const saved={check:j.check,marks:j.marks.join('')}
    if(j.precise&&Object.keys(j.precise).length){
      const entries=j.rows.flatMap((r,i)=>j.marks[i]==='v'&&j.precise[r.ref]?[[r.ref,j.precise[r.ref]]]:[])
      if(entries.length)saved.precise=Object.fromEntries(entries)
    }
    return saved
  }
  function status(j) {
    const n=m=>j.marks.filter(x=>x===m).length
    return {total:j.rows.length,ready:n('.'),receipt:n('+'),uncertain:n('?'),review:n('!'),skipped:n('-'),verified:n('v')}
  }
  // This callback runs in the read-only DOM scope. Only the short grade header is returned.
  function page(b) {
    const t=b.innerText, g=b.querySelector('#currentAttempt_grade')
    const m=t.match(/正在查看\s*(\d+)\s*个可评分项目，共\s*(\d+)\s*个可评分项目/)
    const start=m?m.index+m[0].length:0
    const sub=b.querySelector('#currentAttempt_submitButton')
    return {title:document.title,me:b.querySelector('#global-nav-link')?.innerText.split('\n')[0].trim(),i:m?Number(m[1]):0,total:m?Number(m[2]):0,
      header:m?t.slice(start,start+1100).split('单击以显示/隐藏评分')[0]:'',
      receipt:/成功\s*[：:]\s*已提交成绩/.test(t.slice(0,m?m.index:undefined)),
      left:!m?t.match(/共\s*(\d+)\s*个项目需要评分/)?.[1]:undefined,
      grade:g?.value,agg:b.querySelector('#aggregateGrade')?.value,
      input:g?.title==='尝试成绩'&&!g.disabled&&!g.readOnly,editing:!!sub&&sub.getBoundingClientRect().width>0}
  }
  function identify(j,z) {
    if(!matches(j.scope,z.me))return -1
    const k=j.byTitle.get(clean(z.title)),h=clean(z.header)
    const m=h.match(/^(.+?)\(尝试(\d+)[，,]共(\d+)个\)给前一个项目评分/)
    if (!k||!m||m[2]!==m[3]) return -1
    const i=j.byAttempt.get(key(j.scope.items[k][0],m[1],+m[2]))
    if(i===undefined)return -1
    const r=j.rows[i],t=r.time
    const mon=+t.slice(4,6),d=+t.slice(6,8),hr=+t.slice(8,10)
    const date=t.slice(2,4)+'-'+mon+'-'+d+(hr<12?'上午':'下午')+(hr%12||12)+':'+t.slice(10,12)
    const expected='/'+r.max+'尝试'+(r.attempt>1?r.attempt:'')+(r.late?'(逾期)':'')+date+'/'+r.max
    return h.includes(expected)?i:-1
  }
  const indexRx=i=>new RegExp('正在查看\\s*'+i+'\\s*个可评分项目')
  function whoRx(r) {
    const seq=Array.from(r.who,c=>c==='('? '[（(]' : c===')'? '[）)]' : c.replace(/[.*+?^${}|[\]\\]/g,'\\$&'))
    return new RegExp('个可评分项目\\s*'+seq.join('\\s*')+'\\s*[（(]\\s*尝试\\s*'+r.attempt+'\\s*[，,]')
  }
  function observe(p,after) {
    let body=p.locator('body')
    if(after) body=after.i<after.total
      ? body.filter({hasText:indexRx(after.i+1),has:p.locator('#currentAttempt_grade')})
      : body.filter({hasText:/共\s*\d+\s*个项目需要评分/,hasNotText:/正在查看\s*\d+\s*个可评分项目/})
    return body.evaluate(page,undefined,{timeout:22000})
  }
  function moved(j,z,v,outside) {
    if(z.i<z.total) return v.i===z.i+1 && v.total===z.total && (j.byTitle.has(clean(v.title))||outside.has(clean(v.title)))
    return !v.i && v.left!==undefined && clean(v.title)===clean('需要评分 – '+j.scope.course)
  }
  // Never guess an editor, use Grading Notes, or overwrite a draft left by a teacher.
  async function learnerEditor(row) {
    const form=row.locator('#currentAttempt_form')
    const link=row.locator('#currentAttempt_gradeDataPanelLink')
    const panel=form.locator('#currentAttempt_feedback')
    const opts={timeout:4500}
    if(await form.count()!==1)return {issue:'feedback_unavailable'}
    if(!await panel.isVisible()){
      if(await link.count()!==1||await link.getAttribute('aria-expanded')==='true')return {issue:'feedback_unavailable'}
      await link.click(opts)
    }
    await panel.waitFor({state:'visible',...opts})
    const label=form.locator('label[for="feedbacktext"]')
    if(await label.count()!==1||!/^给学习者的反馈[:：]?$/.test((await label.innerText(opts)).replace(/\s/g,'')))return {issue:'feedback_unavailable'}
    const frame=panel.locator('iframe#feedbacktext_ifr')
    const source=panel.locator('textarea#feedbacktext')
    await panel.locator('iframe#feedbacktext_ifr:visible,textarea#feedbacktext:visible').first().waitFor({state:'visible',...opts})
    if(await source.count()>1||await panel.locator('input[type=file],a[download],.attachments a').filter({visible:true}).count())return {issue:'feedback_occupied'}
    const emptySource=s=>!s.replace(/<br\s*\/?>|<\/?(?:p|div)>|&nbsp;|\s/gi,'')
    if(await source.count()===1&&!emptySource(await source.inputValue(opts)))return {issue:'feedback_occupied'}
    let field,rich=false
    if(await frame.count()===1){
      rich=true
      field=panel.frameLocator('iframe#feedbacktext_ifr').locator('body#tinymce[contenteditable="true"]')
    }else if(await frame.count()===0&&await source.count()===1&&await source.isVisible())field=source
    else return {issue:'feedback_unavailable'}
    await field.waitFor({state:'visible',...opts})
    if(!await field.isEditable(opts))return {issue:'feedback_unavailable'}
    const read=async()=>rich?field.innerText(opts):field.inputValue(opts)
    const vacant=async()=>!(await read()).trim()&&(!rich||await field.locator('*:not(p,br,div,span),[style*="url("],[contenteditable="false"]').count()===0)
    if(!await vacant())return {issue:'feedback_occupied'}
    return {form,read,write:async value=>{
      need(await vacant(),'已有反馈，停止写入')
      await field.fill(value,opts)
      need((await read()).trim()===value,'学生反馈文字不符')
    }}
  }
  const waiting=new WeakMap()
  async function submit(tab,j,{limit=Infinity,ms=75000,fresh=false,checkpoint,withFeedback=false,otherTitles=[]}={}) {
    const start=Date.now(),p=tab.playwright
    need(withFeedback===true||!j.rows.some((r,i)=>r.feedback&&j.marks[i]==='.'),'未授权提交本批学生反馈')
    let sent=0,passed=0,started=0,withFeedbackReceipt=0
    const feedbackIssues=[]
    const outside=new Set(otherTitles.map(t=>clean('为作业 '+t+' 评分 – '+j.scope.course)).filter(t=>!j.byTitle.has(t)))
    const out=(stop,r)=>({stop,ref:r?.ref,sent,passed,withFeedbackReceipt,feedbackIssues,...status(j),saved:save(j)})
    if(!j.marks.includes('.'))return out('no_pending')
    const held=waiting.get(j)
    waiting.delete(j)
    let z
    if(!fresh && held?.tab===tab) z=held.page
    else {
      await atSite(tab,j.scope)
      z=await observe(p)
    }
    while(z.i && z.i<=z.total) {
      // Queues may interleave other inventoried projects. Only advance, never edit one.
      if(outside.has(clean(z.title))){
        if(!matches(j.scope,z.me)||z.editing)return out('outside_changed')
        if(!j.marks.includes('.')||z.i===z.total)return out('end_skipped')
        if(started+passed>0&&Date.now()-start>=ms)return out('yield')
        try{
          await atSite(tab,j.scope,true)
          await p.locator('body').filter({hasText:indexRx(z.i)}).locator('a[title="给下一个项目评分"]').click({timeout:8000})
          const v=await observe(p,z)
          if(!moved(j,z,v,outside))return out('no_transition')
          z=v;passed++;continue
        }catch{return out('skip_blocked')}
      }
      const i=identify(j,z)
      if(i<0) return out('unmatched')
      const r=j.rows[i], write=j.marks[i]==='.'
      if(!z.input||z.editing) return out('editing_or_layout',r)
      if(z.grade!==''||z.agg!=='-') {
        if(write)j.marks[i]='!'
      }
      let send=j.marks[i]==='.'
      if(!send && z.i===z.total)return out('end_skipped',r)
      if(started>=limit||(started+passed>0&&Date.now()-start>=ms)) {
        waiting.set(j,{tab,page:z})
        return out('yield')
      }
      const row=p.locator('body').filter({hasText:indexRx(z.i)}).filter({hasText:whoRx(r)})
      let v,editor
      if(send&&r.feedback){
        try {editor=await learnerEditor(row)}
        catch {editor={issue:'feedback_unavailable'}}
        if(editor.issue) {
          r.deferred=true;j.marks[i]='!';send=false
          feedbackIssues.push({ref:r.ref,issue:editor.issue})
          if(z.i===z.total)return out('end_skipped',r)
        }
      }
      if(send) {
        started++
        j.marks[i]='?' // interruption before the receipt must never trigger another automatic click
        if(checkpoint)await checkpoint(save(j))
        try {
          const target=editor?editor.form:row.filter({hasNot:p.locator('#currentAttempt_submitButton').filter({visible:true})})
          const field=target.locator('#currentAttempt_grade[title="尝试成绩"]')
          if(editor){
            need(await field.inputValue({timeout:4000})==='','成绩栏已有内容')
            await editor.write(r.feedback)
          }
          await field.fill(String(r.score),{timeout:10000})
          if(editor)need((await editor.read()).trim()===r.feedback&&await field.inputValue({timeout:4000})===String(r.score),'待提交内容与复核稿不符')
          await (editor?editor.form:row).locator('#currentAttempt_submitButton').filter({visible:true,hasText:/^\s*提交\s*$/}).click({timeout:14000})
        } catch(e) {return out('inspect_current',r)}
      } else {
        try {await row.locator('a[title="给下一个项目评分"]').click({timeout:10000})}
        catch(e) {return out('skip_blocked',r)}
        passed++
      }
      try {v=await observe(p,z)}
      catch(e) {
        try {v=await observe(p)} catch(e2) {return out('read_interrupted',r)}
      }
      if(!moved(j,z,v,outside))return out('no_transition',r)
      if(send && v.receipt && (matches(j.scope,v.me)||!v.i&&!v.me)) {j.marks[i]='+';sent++;if(editor)withFeedbackReceipt++;if(checkpoint)await checkpoint(save(j))}
      if(v.me&&!matches(j.scope,v.me))return out('account_changed',r)
      if(!v.i) return {...out('end'),left:Number(v.left)}
      z=v
    }
    return out('not_grading')
  }
  // Compare complete grader labels. A suffix of somebody else's name is not a match.
  function ownScore(text,me) {
    const fields=String(text??'').split(/[\r\n\t]+/).map(x=>x.trim()).filter(Boolean)
    const values=[]
    fields.forEach((field,i)=>{
      const pair=field.match(/^(.+?)\s+(-|\d+(?:\.\d+)?)$/)
      if(clean(field)===clean(me))values.push(fields[i+1])
      else if(pair&&clean(pair[1])===clean(me))values.push(pair[2])
    })
    return values.length===1&&/^\d+(?:\.\d+)?$/.test(values[0]) ? values[0] : undefined
  }
  // Open the item from its column menu first. There are no reconciliation clicks here.
  async function audit(tab,batches,k) {
    const jobs=Array.isArray(batches)?batches:[batches], s=jobs[0].scope
    for(const j of jobs)waiting.delete(j)
    need(jobs.every(j=>['site','course_id','course','term','slot','actor'].every(f=>s[f]===j.scope[f])&&j.scope.items[k]?.[0]===s.items[k][0]),'仅能合并同一账号、课程及项目')
    await atSite(tab,s)
    const d=await tab.playwright.locator('body').filter({has:tab.playwright.locator('div.row .attemptNo').filter({visible:true})}).evaluate(b=>({
      title:document.title,me:b.querySelector('[id="global-nav-link"]')?.innerText.split('\n')[0].trim(),
      rows:[...b.querySelectorAll('div.row')].filter(r=>r.querySelector('.attemptNo')&&r.getBoundingClientRect().height>0)
        .map(r=>({who:r.querySelector('.student')?.innerText,open:r.classList.contains('notReconciled'),
          scores:r.querySelector('.graderScores')?.innerText,final:r.querySelector('.reconciledGrade')?.innerText}))
    }),undefined,{timeout:20000})
    need(clean(d.title)===clean(s.items[k][0]+': 核对成绩 – '+s.course) && matches(s,d.me)&&d.me,'核对页的课程、项目或评分者不符')
    const index=new Map()
    for(const a of d.rows){
      const who=clean(a.who).replace(/,/g,'，')
      index.set(who,index.has(who)?null:a)
    }
    const issues=[]
    let verified=0
    for(const j of jobs) j.rows.forEach((r,i)=>{
      if(r.k!==k||j.marks[i]==='-')return
      const a=index.get(r.who.replace(/,/g,'，')+'尝试'+r.attempt+'，共'+r.attempt+'个')
      const own=ownScore(a?.scores,d.me)
      const why=!a?'row':!a.open||a.final==null||clean(a.final)!==''?'final':!own?'missing':Number(own)!==r.score?'score':''
      if(why){issues.push([r.ref,why]);if(j.marks[i]!=='.')j.marks[i]='!'}
      else{j.marks[i]='v';verified++}
    })
    return {k,verified,issues}
  }
  return {roster,manifest,scan,stage,save,status,submit,audit,identity,matches,owner,sum,clean}
})()
// Node only, for offline replay.
if(typeof module!=='undefined') module.exports=bb
