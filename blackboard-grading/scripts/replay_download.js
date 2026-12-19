// Synthetic browser controls only. No live session or downloads.
const bb=require('./original'),dl=require('./download'),assert=require('assert').strict
const demo=require('../assets/replay.example.json')
const snapshot=bb.roster(demo.scope,demo.raw)
function fake(s,skipOthers=false) {
  const calls={selection:0,all:0,archives:0,downloads:0,reads:0}
  let mode='center',k,group=[],expanded=false
  const btn={getBoundingClientRect:()=>({width:22})}
  const scope=s.scope
  const link='https://'+scope.site+'/gradebook?course_id='+scope.course_id
  const head=()=>mode==='list'?'下载作业： '+scope.items[k][0]+' – '+scope.course:'成绩中心 – '+scope.course
  function prepare(){
    const entries=s.rows.filter(x=>x.k===k)
    group=entries.map((r,i)=>{
      const t=r.time,h=Number(t.slice(8,10))
      const tm=t.slice(0,4)+'年'+t.slice(4,6)+'月'+t.slice(6,8)+'日 星期三 '+(h<12?'上午':'下午')+(h%12||12)+'时'+t.slice(10,12)+'分'+t.slice(12)+'秒'
      return {box:{id:'listContainer_students_to_export_'+i,checked:false,disabled:false},tm,name:r.who}
    }).reverse()
    if(!skipOthers)group.push({box:{id:'listContainer_students_to_export_999',checked:false,disabled:false},tm:group[0].tm,name:'范围外'})
    expanded=false
  }
  function body(){
    const tr=group.map(r=>({cells:[{querySelector:()=>r.box},{innerText:r.name},{innerText:r.tm},{innerText:'需要评分'}]}))
    const list={querySelectorAll:q=>q==='tr'?tr:[{...btn,id:'selectAll'}]}
    return {innerText:'下载作业： '+scope.items[k][0]+'\n'+(mode==='package'?'作业已打包':''),
      querySelector:q=>q==='#global-nav-link'?{innerText:'模拟评分者'}:q==='#listContainer_datatable'?list:q==='#lastAttemptFile'?{checked:true}:q==='#listContainer_showAllButton'&&!expanded?btn:null,
      querySelectorAll:()=>mode==='package'?[{...btn,innerText:'立刻下载作业'}]:[]}
  }
  const cols=Object.keys(scope.items)
  function locator(sel) {
    const self={filter:()=>self,evaluate:async fn=>{
      calls.reads++;global.document={title:head(),querySelector:q=>q==='#global-nav-link'?{innerText:'模拟评分者'}:null}
      return fn(sel==='#table1_header'?{querySelectorAll:()=>cols.map((id,i)=>({innerText:scope.items[id][0],querySelector:()=>({id:'cmlink_h'+i})}))}:body())
    },click:async()=>{
      if(sel.startsWith('#cmlink_'))k=cols[Number(sel.split('_h')[1])]
      else if(sel.includes('作业文件下载')){mode='list';prepare()}
      else if(sel==='#listContainer_showAllButton')expanded=true
      else if(sel==='#bottom_Submit'){
        assert(group.every(r=>r.box.checked===(r.name!=='范围外')))
        mode='package';calls.archives++
      } else if(sel==='立刻下载作业')calls.downloads++
      else throw Error('unexpected control')
    },check:async()=>{
      if(sel==='#selectAll'){calls.all++;for(const r of group)r.box.checked=true}
      else{const r=group.find(x=>'#'+x.box.id===sel);assert(r&&!r.box.checked&&r.name!=='范围外');r.box.checked=true;calls.selection++}
    }}
    return self
  }
  const tab={url:async()=>link+(mode==='center'?'':'&action=files'),title:async()=>head(),
    goto:async url=>{assert.equal(url,link);mode='center'},
    playwright:{locator,getByText:locator,waitForEvent:async()=>({path:async()=>k+'.zip'})}}
  return {calls,tab}
}
async function test(s=snapshot){
  const a=dl.plan(s),ui=fake(s)
  let res=await dl.run(ui.tab,a,{limit:1})
  assert.equal(res.picked,1)
  res=await dl.run(ui.tab,a)
  assert(!res.check,JSON.stringify(res))
  const groups=dl.receipt(a).groups
  assert.equal(ui.calls.selection,s.rows.length)
  assert.equal(ui.calls.downloads,groups.length)
  const cached=Object.fromEntries(groups.map(g=>[g.k,{mark:g.mark}]))
  const used=dl.plan(s,cached)
  const again=await dl.run(ui.tab,used)
  assert.equal(again.picked,0);assert.equal(again.done,0)
  assert.equal(dl.selected(used).rows.length,s.rows.length)
  const b=dl.plan(s),all=fake(s,true)
  res=await dl.run(all.tab,b)
  assert(!res.check);assert.equal(all.calls.all,groups.length)
  const partial=dl.plan(s,{[s.rows[0].k]:{refs:[s.rows[0].ref]}})
  assert.equal(partial.tasks.reduce((n,t)=>n+t.want.length,0),s.rows.length-1)
  const desk=require('./desk'),q=desk.create({snap:s,report:{items:[]}})
  const tabs=Object.fromEntries(q.delivery.tasks.map(x=>[x.group.k,fake(s).tab]))
  const v=await desk.downloadMany(tabs,q,{parallel:2})
  assert.deepEqual(desk.snapshot(q).groups,groups)
  assert.equal(Object.values(v.results).reduce((n,x)=>n+x.done,0),groups.length)
  const b2=await desk.downloadMany(tabs,q)
  assert.equal(Object.values(b2.results).reduce((n,x)=>n+x.done,0),0)
  const [key1,key2]=Object.keys(tabs)
  if(key2)await assert.rejects(desk.downloadMany({[key1]:tabs[key1],[key2]:tabs[key1]},q),/one_tab_per_item/)
  return {mixed:ui.calls,full:all.calls,reuse:again.picked}
}
if(require.main===module)test().then(r=>console.log('虚构下载回放通过',r)).catch(e=>{console.error(e);process.exitCode=1})
module.exports={fake,test}
