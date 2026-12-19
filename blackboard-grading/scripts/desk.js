// This module uses only the supplied visible UI tabs. No network or credential API.
if(typeof module!=='undefined'){var bb=require('./original'),bbFiles=require('./download')}
var bbDesk=(()=>{
  function requireUI(ok,msg){if(!ok)throw Error(msg)}
  const norm=bb.clean
  const identity=(u,root)=>u.protocol==='https:'&&u.host===root.site&&u.searchParams.get('course_id')===root.course_id
  function queryQueue(){
    const body=document.body, text=body.innerText
    return {title:document.title,me:body.querySelector('#global-nav-link')?.innerText.split('\n')[0].trim(),
      count:text.match(/共\s*([\d,]+)\s*个项目需要评分/)?.[1]?.replace(/,/g,''),
      rows:[...body.querySelectorAll('tr')].filter(r=>r.cells.length>=5&&r.cells[0].innerText.trim()==='作业'&&r.getBoundingClientRect().height>0)
      .map(r=>({item:r.cells[1].innerText.trim(),txt:r.cells[2].querySelector('a')?.innerText.trim(),stamp:r.cells[3].innerText.trim()}))}
  }
  function queryCatalog(){
    const b=document.body,visible=e=>e?.getBoundingClientRect().width>0
    return {title:document.title,me:b.querySelector('#global-nav-link')?.innerText.split('\n')[0].trim(),
      entries:[...b.querySelectorAll('h3, .item h2, .item .title')].filter(visible).map(h=>{
        const box=h.closest('li')||h.closest('.item')||h.parentElement
        const name=h.querySelector('a')?.innerText||h.innerText
        const proof=box?.querySelector('img[alt="作业"],img[title="作业"]')
        return {title:name.trim(),hidden:/已隐藏|不可用|学生不可见/.test(box?.innerText||''),
          assignment:!!proof,files:[...box.querySelectorAll('a')].filter(a=>visible(a)&&/\.(pdf|docx?|png|jpg|jpeg|md|zip|xlsx|txt)\s*$/i.test(a.innerText))
            .map(a=>({label:a.innerText.trim(),download:(a.hasAttribute('download')||/^(?:下载|download\b)/i.test(a.title||a.innerText.trim()))&&a.protocol==='https:'&&a.origin===document.location.origin&&!!a.getAttribute('href')}))}
      })}
  }
  // Only counts, titles, matching results, and opaque keys are returned to the model.
  async function discover(queue,catalog,{slot,term,items={},site,course_id,course,confirmed=[],allowHidden=[]}) {
    const u=new URL(await queue.url()),v=new URL(await catalog.url())
    requireUI(slot&&String(slot).trim()&&term&&String(term).trim(),'slot_term')
    requireUI(u.protocol==='https:'&&u.host===v.host&&(!site||site===u.host),'site')
    const root={site:u.host,course_id:u.searchParams.get('course_id')}
    requireUI(root.course_id&&identity(v,root)&&(!course_id||root.course_id===course_id),'course')
    const [q,d]=await Promise.all([queue.playwright.evaluate(queryQueue),catalog.playwright.evaluate(queryCatalog)])
    const label=q.title.match(/^需要评分\s*[–—-]\s*(.+)$/)?.[1]
    requireUI(label&&(!course||norm(label)===norm(course))&&norm(d.title).endsWith(norm(label)),'course_title')
    requireUI(q.me&&d.me&&norm(q.me)===norm(d.me),'account')
    requireUI(q.count!==undefined&&q.rows.length===Number(q.count),'show_all_counting_only')
    const scope={...root,course:label,term,slot,actor:bb.identity(root.site,slot,q.me),items:{}}
    const stats=new Map()
    for(const r of q.rows) {
      const x=stats.get(r.item)||{count:0,late:0}
      x.count++;if(r.stamp.includes('逾期'))x.late++
      stats.set(r.item,x)
    }
    const catalogRows=[],issues=[]
    for(const [title,x] of stats) {
      const hits=d.entries.filter(a=>norm(a.title)===norm(title))
      const keys=Object.keys(items).filter(k=>norm(items[k][0])===norm(title))
      const k=keys[0],target=hits[0]
      let state=hits.length!==1?'catalog':target.hidden&&!allowHidden.includes(k)?'hidden':
                !keys.length?'outside':keys.length!==1?'duplicate':
                !target.assignment&&!confirmed.includes(k)?'check_type':'matched'
      if(state==='matched'){
        try{
          const def=items[k]
          const one={...scope,items:{[k]:def}}
          bb.roster(one,q.rows.filter(r=>r.item===title))
          scope.items[k]=def
        }catch(e){state='ambiguous_identity_or_attempt'}
      }
      if(state!=='matched'&&keys.length)issues.push([k,state])
      catalogRows.push({k,title,...x,state,files:(target?.files||[]).map(a=>a.label)})
    }
    for(const k of Object.keys(items))
      if(!catalogRows.some(x=>x.k===k))issues.push([k,'no_pending'])
    const snap=bb.roster(scope,q.rows)
    const report={scope,total:q.rows.length,selected:snap.rows.length,items:catalogRows,issues}
    return {snap,report}
  }
  function create(discovery,cache={}) {
    return {delivery:bbFiles.plan(discovery.snap,cache),delegated:new Set(),report:discovery.report,stats:[],issued:false}
  }
  const ticketScope=w=>bbFiles.selected(w.delivery)
  function snapshot(w){
    const result=bbFiles.receipt(w.delivery)
    const ok=new Set(result.groups.map(x=>x.k))
    const pending=w.delivery.tasks.filter(x=>!ok.has(x.group.k)).map(x=>({k:x.group.k,n:x.group.n,reason:x.issue||x.state}))
    for(const x of w.report.items)
      if(x.k&&x.state!=='matched'&&!ok.has(x.k))pending.push({k:x.k,n:x.count,reason:x.state})
    if(pending.length)result.excluded=pending
    return result
  }
  function omit(w,keys){
    requireUI(!w.issued,'already_staged')
    for(const t of w.delivery.tasks)if(keys.includes(t.group.k)){t.state='manual';t.issue='import'}
  }
  const digest=w=>({download:bbFiles.summary(w.delivery),delegated:[...w.delegated],scores:w.job?bb.status(w.job):undefined,stats:w.stats})
  async function timed(w,stage,fn) {
    const t=Date.now()
    try{return await fn()}finally{
      const prev=w.stats.find(x=>x[0]===stage)
      if(prev){prev[1]++;prev[2]+=Date.now()-t}
      else w.stats.push([stage,1,Date.now()-t])
    }
  }
  async function download(tab,w,options={}){
    requireUI(!w.runningDownloads&&!w.issued,'batch_busy_or_staged')
    const report=await timed(w,'download',()=>bbFiles.run(tab,w.delivery,options))
    for(const t of w.delivery.tasks)if(t.delegated)w.delegated.add(t.group.k)
    return report
  }
  // Separate grade-center tabs can load independent projects together. Never parallelize grades.
  async function downloadMany(tabs,w,{parallel=3,ms=75000,onSaved}={}){
    requireUI(!w.runningDownloads&&!w.issued,'batch_busy_or_staged')
    requireUI(Number.isInteger(parallel)&&parallel>=1&&parallel<=10,'parallel')
    const entries=Object.entries(tabs),tasks=w.delivery.tasks
    requireUI(entries.length>0&&entries.every(([k,t])=>t&&tasks.some(x=>x.group.k===k)),'project')
    requireUI(new Set(entries.map(([,t])=>t.id??t)).size===entries.length,'one_tab_per_item')
    const pending=entries.slice(),results={},start=Date.now()
    const run=async()=>{
      while(pending.length&&Date.now()-start<ms){
        const [k,t]=pending.shift()
        const entry=tasks.find(x=>x.group.k===k)
        const work={snap:w.delivery.snap,tasks:[entry],center:entry.center}
        try{
          const r=await bbFiles.run(t,work,{ms:Math.max(1,ms-Date.now()+start),onSaved})
          results[k]={done:r.done,picked:r.picked,check:r.check,need:r.need}
          if(entry.delegated)w.delegated.add(k)
        }catch(e){results[k]={check:[k,entry.state]}}
        finally{if(work.center)entry.center=work.center}
      }
    }
    w.runningDownloads=true
    try{await timed(w,'download',()=>Promise.all(Array.from({length:Math.min(entries.length,parallel)},run)))}
    finally{w.runningDownloads=false}
    return {results,progress:bbFiles.summary(w.delivery)}
  }
  // Only explicit, same-origin teacher downloads in the selected assignment boxes.
  async function sources(tab,w,{library,keys}={}){
    const s=w.delivery.snap.scope,p=tab.playwright
    requireUI(identity(new URL(await tab.url()),s),'course')
    const d=await p.evaluate(queryCatalog)
    requireUI(bb.matches(s,d.me)&&norm(d.title).endsWith(norm(s.course)),'catalog_account')
    w.teaching=w.teaching||new Map()
    const catalog={library:library||s.course_id,items:{}},manual=[],partial=[]
    let fetched=0
    await timed(w,'teacher_files',async()=>{
      for(const row of w.report.items){
        const k=row.k
        if(!k||row.state!=='matched'||keys&&!keys.includes(k))continue
        const box=d.entries.filter(e=>norm(e.title)===norm(row.title))
        if(box.length!==1||box[0].hidden||!box[0].files.length||
           JSON.stringify(row.files)!==JSON.stringify(box[0].files.map(f=>f.label))){
          manual.push([k,'read_assignment']);continue
        }
        const assets=[]
        for(const [i,f] of box[0].files.entries()){
          const key=JSON.stringify([k,i,f.label])
          if(w.teaching.has(key)){assets.push(w.teaching.get(key));continue}
          const suffix=f.label.split('.').pop().toLowerCase()
          if(!f.download||!['pdf','docx','png','jpg','jpeg','md','txt','xlsx'].includes(suffix)){
            manual.push([k,i+1,'inline_or_unsupported']);continue
          }
          const label=new RegExp('^\\s*'+f.label.replace(/[.*+?^{}$()|[\]\\]/g,'\\$&')+'\\s*$')
          const link=p.locator('a').filter({hasText:label,visible:true})
          if(await link.count()!==1){manual.push([k,i+1,'same_label']);continue}
          try{
            const [file]=await Promise.all([p.waitForEvent('download',{timeout:25000}),link.click({timeout:7000})])
            const saved=await file.path({timeout:40000})
            requireUI(saved,'teacher_file')
            assets.push(saved);w.teaching.set(key,saved);fetched++
          }catch(e){manual.push([k,i+1,'review_download']);break}
        }
        const item={title:s.items[k][0],assets}
        if(assets.length===box[0].files.length)catalog.items[k]=item
        else if(assets.length)partial.push([k,item])
      }
    })
    return {catalog,manual,partial,fetched}
  }
  // Check delegated status by the menu label only. Read back the temporary
  // attempt grades from history without navigating to the reconciliation page.
  async function column(tab,w,k,go=false){
    const scope=w.delivery.snap.scope,title=scope.items[k][0],p=tab.playwright
    const url=new URL(await tab.url())
    requireUI(identity(url,scope),'course')
    const h=await p.locator('#table1_header').filter({hasText:title}).evaluate(e=>({
      name:document.title,me:document.querySelector('#global-nav-link')?.innerText.split('\n')[0].trim(),
      cells:[...e.querySelectorAll('th,td')].map(t=>[t.innerText.trim(),t.querySelector('a[title="单击获得更多选项"]')?.id])}),undefined,{timeout:10000})
    requireUI(norm(h.name)===norm('成绩中心 – '+scope.course)&&bb.matches(scope,h.me),'wrong_center')
    const hits=h.cells.filter(z=>norm(z[0])===norm(title))
    requireUI(hits.length===1&&/^cmlink_h\d+$/.test(hits[0][1]),'column')
    const id=hits[0][1]
    await p.locator('#'+id).click({timeout:9000})
    const target=p.locator('a[title="核对成绩"][id$="_'+id.split('_').pop()+'"]').filter({visible:true})
    const ok=await target.count()
    if(ok===1&&go){
      const history=p.locator('a[title="查看成绩历史记录"][id$="_'+id.split('_').pop()+'"]').filter({visible:true})
      if(await history.count()!==1){await p.locator('#'+id).click({timeout:9000});throw Error('history_menu')}
      await history.click({timeout:9000})
    }else {
      await p.locator('#'+id).click({timeout:9000})
      if(go)throw Error('delegated_menu')
    }
    if(ok===1)w.delegated.add(k)
    return ok===1
  }
  async function preflight(center,w) {
    return timed(w,'eligibility',async()=>{
      const eligible=[],unverified=[]
      const address=w.delivery.center
      for(const k of [...new Set(ticketScope(w).rows.map(r=>r.k))]) {
        if(w.delegated.has(k)){eligible.push(k);continue}
        if(address&&await center.url()!==address)await center.goto(address)
        try{if(await column(center,w,k,false))eligible.push(k);else unverified.push(k)}
        catch(e){unverified.push(k)}
      }
      return {eligible,unverified}
    })
  }
  function bind(w,ticket,permission,checkpoint){
    requireUI(permission==='grader-only','explicit_grader_authorization')
    const s=ticketScope(w)
    requireUI(s.rows.length&&s.rows.every((r,i)=>ticket.scores[i]===null||w.delegated.has(r.k)),'delegated_columns_only')
    requireUI(!w.issued,'already_staged')
    w.job=bb.stage(s,ticket,checkpoint);w.issued=true
    return bb.status(w.job)
  }
  async function submit(tab,w,options={}){
    requireUI(w.issued&&w.job,'not_staged')
    return timed(w,'submit',()=>bb.submit(tab,w.job,options))
  }
  function readHistory(el){
    const b=document.body
    return {title:document.title,me:b.querySelector('#global-nav-link')?.innerText.split('\n')[0].trim(),
      more:!!b.querySelector('#listContainer_showAllButton')?.getBoundingClientRect().width,
      rows:[...el.querySelectorAll('tbody tr')].filter(r=>r.cells.length>=5&&r.getBoundingClientRect().height>0)
        .map(r=>[1,2,3,4].map(i=>r.cells[i].innerText.trim()))}
  }
  function historyTime(v){
    const m=String(v).trim().match(/^(\d{4})-(\d{1,2})-(\d{1,2})\s+(\d{1,2}):(\d{1,2}):(\d{1,2})$/)
    return m?m.slice(1).map(z=>z.padStart(2,'0')).join(''):''
  }
  function matchHistory(job,k,view,commit=true){
    const s=job.scope,label='成绩历史记录: '+s.items[k][0]+' – '+s.course
    requireUI(view.me&&bb.matches(s,view.me)&&norm(view.title).replace('：',':')===norm(label),'wrong_history')
    const index=new Map(),key=(who,time)=>JSON.stringify([norm(who).replace(/,/g,'，'),time])
    const minuteOnly=job.rows.some(r=>r.k===k&&r.score!==null&&r.time.length===12)
    const multiple=new Set(),seenMinutes=new Set()
    if(minuteOnly)for(const row of job.rows){
      if(row.k!==k)continue
      const token=key(row.who,row.time.slice(0,12))
      if(seenMinutes.has(token))multiple.add(token)
      seenMinutes.add(token)
    }
    for(const [editor,who,value,stamp] of view.rows){
      if(norm(editor)!==norm(view.me))continue
      const time=historyTime(stamp)
      if(!time)continue
      const v=norm(value).match(/^临时尝试成绩[：:]?(\d+(?:\.\d+)?)$/)
      // Only a single exact provisional value for this attempt is sufficient.
      for(const stamp of minuteOnly?[time,time.slice(0,12)]:[time]){
        const id=key(who,stamp)
        index.set(id,index.has(id)?null:{time,score:v?Number(v[1]):null})
      }
    }
    const issues=[];let verified=0
    job.rows.forEach((r,i)=>{
      if(r.k!==k||r.score===null||job.marks[i]==='-'||job.marks[i]==='.')return
      const partial=r.time.length===12
      const id=key(r.who,r.time)
      const val=partial&&multiple.has(id)?null:partial&&view.more?undefined:index.get(id)
      const why=val===undefined?'missing':val===null?'ambiguous':val.score===null?'not_provisional':val.score!==r.score?'score':''
      if(why){
        issues.push([r.ref,why])
        if(commit&&why!=='missing')job.marks[i]='!'
      }else{
        verified++
        if(commit){
          job.marks[i]='v'
          if(partial){
            if(!job.precise)job.precise={}
            job.precise[r.ref]=val.time
          }
        }
      }
    })
    return {k,verified,issues,source:'grade_history'}
  }
  async function auditHistory(tab,w,k){
    const p=tab.playwright
    const table=p.locator('#listContainer_datatable')
    let view=await table.evaluate(readHistory,undefined,{timeout:15500})
    const scan=matchHistory(w.job,k,view,false)
    if(view.more&&scan.issues.some(pair=>pair[1]==='missing')){
      await p.locator('#listContainer_showAllButton').click({timeout:10000})
      view=await p.locator('body').filter({hasNot:p.locator('#listContainer_showAllButton').filter({visible:true})})
        .locator('#listContainer_datatable').evaluate(readHistory,undefined,{timeout:18000})
    }
    return matchHistory(w.job,k,view)
  }
  async function audit(center,w,only){
    requireUI(w.job,'not_staged')
    const first=w.delivery.center||await center.url()
    return timed(w,'audit',async()=>{
      const report=[]
      const keys=[...new Set(w.job.rows.filter(r=>r.score!=null).map(r=>r.k))]
      for(const k of keys){
        if(only&&!only.includes(k))continue
        try{
          if((await center.url())!==first)await center.goto(first)
          await column(center,w,k,true)
          report.push(await auditHistory(center,w,k))
        }catch(e){report.push({k,issue:'read_history'})}
      }
      if((await center.url())!==first)await center.goto(first)
      return report
    })
  }
  return {discover,create,snapshot,ticketScope,digest,download,downloadMany,sources,preflight,bind,submit,audit,omit,matchHistory}
})()
if(typeof module!=='undefined')module.exports=bbDesk
