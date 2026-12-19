// Copy this declaration once into the local Codex functions.exec environment.
// Input comes from the grader. Student text is never executed as JavaScript.
store('bb4Turn','('+(async function gradeNext(answer='',selection={}){
  const cfg=load('bb4Paths')
  const quote=x=>"'"+String(x).replace(/'/g,"''")+"'"
  const flags=Object.entries(selection).map(([key,value])=>{
    if(!['k','code','q','budget','limit','images','image-limit','width','full','review'].includes(key))throw Error('option')
    return value===true?' --'+key:' --'+key+' '+quote(value)
  }).join('')
  const data=answer?quote(answer)+' | ':''
  const meter=cfg.lib?'$env:PYTHONPATH='+quote(cfg.lib)+';$env:BB_VOCAB='+quote(cfg.lib)+';':''
  const cmd='$OutputEncoding=[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false);'+meter+data+
    'python -B -X utf8 scripts/grade.py turn --out '+quote(cfg.course)+(answer?' --save -':'')+flags
  let r=await tools.exec_command({cmd,workdir:cfg.skill,max_output_tokens:24000,yield_time_ms:20000}),str=r.output
  while(r.session_id){r=await tools.write_stdin({session_id:r.session_id,chars:'',max_output_tokens:24000});str+=r.output}
  if(r.exit_code){text(str.slice(-500));return}
  let z
  try{z=JSON.parse(str.trim())}catch(e){text('返回内容被截断。先查 status，再用较小 budget 取未批包。');return}
  if(z.saved)text([z.saved,z.left,z.held])
  if(z.status)text(z.status)
  if(z.text)text(z.text)
  const p=z.images
  if(!p)return
  if(p.pages>1||p.unrendered.length)text({pages:p.pages,unrendered:p.unrendered})
  for(const [file,labels] of p.files){
    text(labels)
    try{image(await tools.view_image({path:p.folder+'/'+file}))}
    catch(e){text('查看失败，需单查这张图')}
  }
}).toString()+')')
