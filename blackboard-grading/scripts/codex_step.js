// In the host functions.exec REPL only. No browser or network API.
store('bb5Next','('+(async function bb5Next(lines='',opts){
  const cfg=load('bb5Paths')
  if(!cfg?.skill||!cfg?.course)throw Error('set bb5Paths')
  const key='bb5State:'+cfg.course
  const prev=load(key)||{}
  async function show(state){
    let pixels=0,count=0
    while(state.images.length){
      const pic=state.images[0]
      if(count&&(count>=4||pixels+pic.pixels>4900000))break
      pixels+=pic.pixels;count++
      text([pic.mode,pic.labels])
      try{image(await tools.view_image({path:pic.path}))}
      catch(e){text('此图未能展示，需按位置补读或暂留')}
      state.images.shift()
    }
    store(key,state)
    if(state.images.length)text({remaining:state.images.length,next:'more'})
  }
  if(lines==='more')return await show(prev)
  if(lines&&prev.images?.length)throw Error('请用 more 展示本包余图')
  const answer={marks:[],need:[],packet:''}
  if(lines){
    const items=lines.trim().split(/\r?\n/).map(s=>s.trim()).filter(Boolean)
    answer.packet=items.shift().split(/\s+/)[0].replace(/^@/,'')
    if(prev.packet&&prev.packet!==answer.packet)throw Error('包号已变化，请先取当前包')
    for(const row of items){
      if(row.startsWith('~'))answer.need.push(row.slice(1))
      else answer.marks.push(row)
    }
  }
  const q=x=>"'"+String(x).replace(/'/g,"''")+"'"
  const options=opts??prev.options??{}
  const flags=Object.entries(options).map(([k,v])=>{
    if(!['k','code','review','limit','budget','image-limit','ratio','thumb','detail','gap','max-more','full','figures','page-first','preview-scans'].includes(k))throw Error('option')
    return v===false?'':' --'+k+(v===true?'':' '+q(v))
  }).join('')
  const meter=cfg.lib?'$env:PYTHONPATH='+q(cfg.lib)+';$env:BB_VOCAB='+q(cfg.lib)+';':''
  const cmd='$OutputEncoding=[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false);'+meter+
    (lines?q(JSON.stringify(answer))+' | ':'')+'python -B -X utf8 scripts/grade.py step --out '+
    q(cfg.course)+(lines?' --save -':'')+flags
  let r=await tools.exec_command({cmd,workdir:cfg.skill,max_output_tokens:35000,yield_time_ms:20000}),s=r.output
  while(r.session_id){r=await tools.write_stdin({session_id:r.session_id,chars:'',max_output_tokens:35000});s+=r.output}
  if(r.exit_code){text(s.slice(-350));return}
  let v
  try{v=JSON.parse(s.trim())}catch(e){text('先查 status。若已保存，减小 budget 无答案续取，勿重复保存。');return}
  if(v.status){store(key,{});text(v.status);return}
  if(v.saved||v.need)text({saved:v.saved,waiting:v.need,held:v.held})
  text(v.text)
  await show({packet:v.packet,images:v.images||[],options})
}).toString()+')')
