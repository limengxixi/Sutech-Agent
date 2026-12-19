// Paste the declaration into the supported browser REPL after loading bb.
// Inputs are the bound grade-centre tab and a bb.scan snapshot, not credentials.
var bbFiles=(()=>{
  const norm=x=>String(x??'').normalize('NFC').replace(/\s/g,'').replace(/（/g,'(').replace(/）/g,')')
  function hash(fields) {
    let h=2166136261
    for(const c of JSON.stringify(fields)) h=Math.imul(h^c.codePointAt(0),16777619)>>>0
    return h.toString(16).padStart(8,'0')
  }
  const sort=(a,b)=>a.k===b.k?(a.time===b.time?(a.ref<b.ref?-1:a.ref>b.ref?1:0):Number(a.time)-Number(b.time)):a.k<b.k?-1:1
  function plan(snap,cache={}) {
    const {scope}=snap, rows=snap.rows.slice().sort(sort), tasks=[]
    for(const k of [...new Set(rows.map(r=>r.k))]) {
      const all=rows.filter(r=>r.k===k)
      const mark=hash([scope.site,scope.course_id,scope.term,k,...scope.items[k],all.map(r=>[r.ref,r.time,r.attempt,r.late])])
      const same=cache[k]?.mark===mark
      const hits=new Set(cache[k]?.refs||[]),late=new Set(cache[k]?.late||[])
      const reusable=r=>hits.has(r.ref)&&(!cache[k]?.late||late.has(r.ref)===r.late)
      const want=same?[]:all.filter(r=>!reusable(r))
      const group={k,mark,n:all.length}
      if(same)group.reuse='all'
      else {
        if(want.length<all.length)group.reuse=all.filter(reusable).map(r=>r.ref)
        group.late=[];group.retry=[]
        want.forEach((r,i)=>{
          if(r.late)group.late.push(i)
          if(r.attempt!==1)group.retry.push([i,r.attempt])
          if(want[i-1]?.time===r.time||want[i+1]?.time===r.time){group.ties=group.ties||{};group.ties[i]=r.ref}
        })
      }
      tasks.push({group,want,state:want.length?'waiting':'reuse'})
    }
    return {snap:{scope,rows},tasks}
  }
  // Export only successful groups. The caller still has the exact row order in snap.
  function receipt(j) {
    const ok=j.tasks.filter(t=>['reuse','saved'].includes(t.state))
    return {scope:j.snap.scope,groups:ok.map(t=>t.group)}
  }
  function selected(j) {
    const ks=new Set(receipt(j).groups.map(g=>g.k))
    return {scope:j.snap.scope,rows:j.snap.rows.filter(r=>ks.has(r.k))}
  }
  function time(s) {
    const m=norm(s).match(/^(\d{4})年(\d{1,2})月(\d{1,2})日.*?(上午|下午)(\d{1,2})时(\d{1,2})分(\d{1,2})秒/)
    if(!m)return ''
    return [m[1],m[2],m[3],Number(m[5])%12+(m[4]==='下午'?12:0),m[6],m[7]].map(x=>String(x).padStart(2,'0')).join('')
  }
  function match(want,table) {
    const ids=new Set(),refs=new Set()
    for(const r of want){
      const hits=table.rows.filter(x=>x.status==='需要评分'&&!x.disabled&&time(x.tm)===r.time&&
        (norm(x.name)===r.who||norm(x.name).startsWith(r.who+'(')||norm(x.name).endsWith(')'+r.who)))
      if(hits.length!==1||ids.has(hits[0].id)||!/^listContainer_students_to_export_[\w-]+$/.test(hits[0].id)) continue
      ids.add(hits[0].id);refs.add(r.ref)
    }
    const other=table.rows.some(x=>x.checked&&!ids.has(x.id))
    const picks=table.rows.filter(x=>ids.has(x.id)&&!x.checked)
    const all=!!table.all && !other && picks.length>1 && table.rows.filter(x=>!x.disabled).length===ids.size
    return {other,picks,all,miss:want.filter(r=>!refs.has(r.ref)).map(r=>r.ref)}
  }
  function read(b) {
    const on=e=>e&&e.getBoundingClientRect().width>0
    const list=b.querySelector('#listContainer_datatable')
    const buttons=[...b.querySelectorAll('a')].filter(e=>on(e)&&e.innerText.includes('立刻下载作业'))
    const all=list?[...list.querySelectorAll('thead input[type=checkbox],th input[type=checkbox]')].filter(e=>on(e)&&!e.disabled&&!e.checked):[]
    return {title:document.title,me:b.querySelector('#global-nav-link')?.innerText.split('\n')[0].trim(),heading:b.innerText.match(/下载作业[：:][^\n]+/)?.[0],last:b.querySelector('#lastAttemptFile')?.checked,
      expand:on(b.querySelector('#listContainer_showAllButton')),all:all.length===1&&all[0].id||'',
      packed:b.innerText.includes('作业已打包')&&buttons.length===1?buttons[0].innerText.trim():'',
      rows:list?[...list.querySelectorAll('tr')].filter(r=>r.cells.length===4&&r.cells[0].querySelector('input[type=checkbox]')).map(r=>{
        const e=r.cells[0].querySelector('input[type=checkbox]')
        return {id:e.id,checked:e.checked,disabled:e.disabled,name:r.cells[1].innerText.trim(),tm:r.cells[2].innerText.trim(),status:r.cells[3].innerText.trim()}
      }):[]}
  }
  async function open(tab,scope,k) {
    const p=tab.playwright, title=scope.items[k][0]
    const h=await p.locator('#table1_header').filter({hasText:title}).evaluate(e=>({title:document.title,me:document.querySelector?.('#global-nav-link')?.innerText.split('\n')[0].trim(),cols:[...e.querySelectorAll('th,td')].map(a=>[a.innerText.trim(),a.querySelector('a[title="单击获得更多选项"]')?.id])}),undefined,{timeout:10000})
    const col=h.cols.filter(x=>norm(x[0])===norm(title))
    if(!bb.matches(scope,h.me)||norm(h.title)!==norm('成绩中心 – '+scope.course)||col.length!==1||!/^cmlink_h\d+$/.test(col[0][1]))throw Error('column')
    const id=col[0][1]
    await p.locator('#'+id).click({timeout:9000})
    const eligible=p.locator('a[title="核对成绩"][id$="_'+id.split('_').pop()+'"]').filter({visible:true})
    const delegated=!!eligible.count&&await eligible.count()===1
    await p.locator('a[title="作业文件下载"][id$="_'+id.split('_').pop()+'"]').filter({visible:true}).click({timeout:9000})
    return delegated
  }
  const valid=(t,scope,k)=>norm(t).replace('：',':')===norm('下载作业: '+scope.items[k][0]+' – '+scope.course)
  const bound=(d,s,k)=>valid(d.title,s,k)||d.packed&&norm(d.title)===norm('成绩中心 – '+s.course)&&norm(d.heading).replace('：',':')===norm('下载作业: '+s.items[k][0])
  function summary(j) {return j.tasks.map(t=>[t.group.k,t.state,t.want.length,t.miss||[]])}
  function resume(j,k,state='waiting') {
    const t=j.tasks.find(t=>t.group.k===k)
    if(!t||['saved','reuse'].includes(t.state)||!['manual','waiting','column','list','package'].includes(state))throw Error('state')
    t.state=state;delete t.miss;delete t.issue
  }
  async function run(tab,j,{ms=75000,limit=Infinity,onSaved}={}) {
    const start=Date.now(),p=tab.playwright,s=j.snap.scope
    let picked=0,done=0
    const result=()=>({picked,done,progress:summary(j)})
    if(j.tasks.every(t=>['reuse','saved','manual'].includes(t.state)))return result()
    const u=new URL(await tab.url())
    if(u.host!==s.site||u.searchParams.has('course_id')&&u.searchParams.get('course_id')!==s.course_id)throw Error('course')
    if(!j.center&&u.searchParams.get('course_id')===s.course_id&&norm(await tab.title())===norm('成绩中心 – '+s.course))j.center=u.href
    for(const t of j.tasks) {
      if(['saved','reuse','manual'].includes(t.state))continue
      const k=t.group.k
      if(t.state==='transfer')return {...result(),check:[k,'transfer']}
      if(done&&Date.now()-start>=ms)break
      try {
        if(t.state==='waiting'){
          if(!j.center)return {...result(),need:'grade_center'}
          if((await tab.url())!==j.center)await tab.goto(j.center)
          t.state='column'
        }
        if(t.state==='column'){
          t.delegated=await open(tab,s,k)
          if(t.delegated && s.actor && s.slot)t.group.delegated=true
          else delete t.group.delegated
          t.state='list'
        }
        // On resume read actual checked rows once. Never toggle a previously selected row.
        let d=await p.locator('body').filter({hasText:/下载作业/}).evaluate(read,undefined,{timeout:16000})
        if(!bound(d,s,k)||!bb.matches(s,d.me))throw Error('title')
        if(!d.packed&&t.state!=='package'){
          if(d.expand){
            await p.locator('#listContainer_showAllButton').click({timeout:9000})
            d=await p.locator('body').filter({hasNot:p.locator('#listContainer_showAllButton').filter({visible:true})}).evaluate(read,undefined,{timeout:12000})
          }
          if(!valid(d.title,s,k)||d.last==null||!bb.matches(s,d.me))throw Error('last_attempt')
          const changeAttempt=!d.last
          if(changeAttempt)await p.locator('#lastAttemptFile').check({timeout:9000})
          let targets=match(t.want,d)
          if(targets.other||targets.miss.length){
            t.miss=targets.miss;t.issue='selection';t.state='manual'
            if(j.center)continue
            return {...result(),check:[k,t.issue]}
          }
          t.state='select'
          const boxes=targets.all&&/^[a-zA-Z_][\w-]*$/.test(d.all)?[{id:d.all}]:targets.picks
          for(const box of boxes) {
            if(picked>=limit||(picked&&Date.now()-start>=ms))return result()
            await p.locator('#'+box.id).check({timeout:9500});picked++
          }
          if(boxes.length||changeAttempt) {
            d=await p.locator('body').evaluate(read)
            targets=match(t.want,d)
            if(!valid(d.title,s,k)||!bb.matches(s,d.me)||!d.last||targets.other||targets.miss.length||targets.picks.length)throw Error('selection')
          }
          t.state='package'
          await p.locator('#bottom_Submit').click({timeout:15000})
        }
        if(!d.packed)d=await p.locator('body').filter({hasText:/作业已打包/}).evaluate(read,undefined,{timeout:45000})
        if(!bound(d,s,k)||!bb.matches(s,d.me)||!d.packed)throw Error('receipt')
        t.state='transfer'
        const [dl]=await Promise.all([p.waitForEvent('download',{timeout:65000}),p.getByText(d.packed,{exact:true}).click({timeout:10000})])
        const path=await dl.path({timeout:65000})
        if(!path)throw Error('download')
        t.group.path=path
        t.state='saved';done++
        if(onSaved)await onSaved(t.group)
      } catch(e) {
        t.issue=String(e.message).match(/^(?:column|title|last_attempt|selection|receipt|download)$/)?.[0]||t.state
        return {...result(),check:[k,t.issue]}
      }
    }
    return result()
  }
  return {plan,run,summary,receipt,selected,match,resume}
})()
if(typeof module!=='undefined'){var bb=require('./original');module.exports=bbFiles}
