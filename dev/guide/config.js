const presets={
 '按项目判断':'先按教师题面和已有量表逐项核对。计算题看关键步骤和结论，报告看有效记录与分析。等价做法按同一标准给分。',
 '计算与推导':'每题按方法与建模 30%、关键推导 40%、结论与单位 30% 计分。等价方法同样给分。前题错误带入后题时，同一处不重复扣分。',
 '实验报告':'只评报告。有效工作量占 80%，检查实验过程、有效数据和分析。完成细致程度占 20%，检查图表标注、单位、结论与数据是否一致。模板和重复文字不计工作量。',
 '问答与论文':'观点与准确性 40%，证据和论证 40%，结构与表达 20%。允许有依据的不同结论。指出具体薄弱处，不凭篇幅或文风推测作者。',
 '代码作业':'功能与思路 50%，边界条件和测试说明 30%，可读性与说明 20%。仅静态阅读和核对提交的测试记录。未运行的结果注明未验证。'
}
const templateKeys=['course','term','site','slot','scope','targets','kind','rubric','extra','scale','min','max','zero','digits','low','late','penalty','lateNote','attempt','plan','sampleCount','comments','audience','style','length','tone','recap']
const val=id=>get(id).value.trim()
const lines=s=>s.split(/\r\n|[\n\r\u2028\u2029\u0085]/).map(x=>x.trim()).filter(Boolean)
const canonical=t=>t.normalize('NFKC').replace(/\s/g,'').toLowerCase()
const initial=Object.fromEntries(templateKeys.map(id=>[id,get(id).value]))
const fields=['title','kind','late','feedback','rule','scale','min','max','zero']
const itemRange=x=>['线性换算','限制上下限'].includes(x)
const allRows=()=>[...get('exceptions').querySelectorAll('.exception')]
const rules=()=>allRows().map(r=>Object.fromEntries(fields.map(key=>[key,r.querySelector('[data-x="'+key+'"]').value.trim()])))
const courseName=()=>val('course').replace(/^《(.+)》$/,'$1').trim()
const targetNames=()=>val('scope')==='只改指定作业'?lines(val('targets')):[]
const scopeName=()=>val('scope')==='只改指定作业'?targetNames().map(x=>'《'+x+'》').join('、'):'本次分给我的全部待评作业'
const effective=(k,defaultKey)=>[val(defaultKey),...rules().map(x=>x[k]).filter(x=>x!=='沿用')]
const anyFeedback=()=>effective('feedback','comments').some(x=>x!=='关闭')
const hasSend=()=>effective('feedback','comments').includes('随分提交')
const reviewLate=()=>effective('late','late').includes('单列复核')
const validNum=(id,integer=false)=>get(id).validity.valid&&(integer?/^\d{1,4}$/:/^\d{1,6}(?:\.\d{1,2})?$/).test(val(id))
function clearApproval(keepId=false){
 get('approve').checked=false
 if(!keepId){get('reviewId').value='';get('lateAction').value='skip';get('authMode').value='asReviewed'}
 get('copySend').textContent='复制提交指令'
}
function configError(){
 if(mode.value==='demo')return ''
 const c=courseName()
 if(!c||['课程全名','请填写课程名','《》'].includes(c))return '请先填上平台显示的课程全名。'
 if(/[\u0000-\u001f\u0085\u2028\u2029]|【批改设置】|【设置结束】/u.test(c))return '请检查课程名，多余的控制字符或设置标记需要去掉。'
 const slot=val('slot')
 if(slot&&(!/^[\p{L}\p{N}_.-]{1,48}$/u.test(slot)||/^\d+$/.test(slot)))return '账号别名请用代号，不要填写工号或账号。'
 if(val('site')){
  let u
  try{u=new URL(val('site'))}catch{return '请填写学校公开的 HTTPS 网址，或留空。'}
  if(u.protocol!=='https:'||u.username||u.password||!/^https:\/\/[^/]/i.test(val('site'))||/[\\\s?#]/.test(val('site')))return '网址只接受没有登录参数的公开 HTTPS 入口。'
 }
 const rs=rules()
 const pool=mode.value==='grade'?templateKeys.map(val).concat(rs.flatMap(x=>Object.values(x))):[c,val('term'),slot,val('site')]
 if(pool.some(x=>/【批改设置】|【设置结束】|[\u0000-\u0008\u000b\u000c\u000e-\u001f\u0085\u2028\u2029]|(?:口令|账号密码|密码|cookie|token|验证码)\s*[:：=]/i.test(x)))return '请移除设置标记、控制字符或登录凭据。'
 if(mode.value!=='grade')return ''
 const names=targetNames().map(canonical)
 if(val('scope')==='只改指定作业'&&!names.length)return '已选择只改指定作业。请填写作业全名，每行一个。'
 if(new Set(names).size!==names.length)return '指定作业名称重复，请合并。'
 if(val('scale')!=='按平台满分'&&(!validNum('min')||!validNum('max')||+val('min')>=+val('max')))return '最低、最高百分比应在 0 到 100 之间，最低值要小于最高值。'
 if(val('late')==='按满分扣分'&&!validNum('penalty'))return '请在迟交设置中填写 0.01 到 100 之间的扣分比例。'
 if((val('low')||get('low').validity.badInput)&&!validNum('low'))return '低分复核线为 0 到 100 之间的百分比，可留空。'
 if(anyFeedback()&&!validNum('length',true))return '请把批注长度设置为 80 到 1000 之间的整数。'
 if(rs.length>36)return '单项例外最多 36 条，请分批设置。'
 const seen=new Set()
 for(const x of rs){
  const name=canonical(x.title)
  if(!name||x.title.includes('｜'))return '请补齐单项例外的作业全名，名称中不要有全角竖线。'
  if(seen.has(name))return '同一作业有多条例外，请合并为一条。'
  if(names.length&&!names.includes(name))return '单项例外的名称须与上方指定作业完全对应。'
  if([x.kind,x.late,x.feedback,x.scale].every(v=>v==='沿用')&&!x.rule)return '请填写单项例外规则，或移除空的例外。'
  if(itemRange(x.scale)&&(![x.min,x.max].every(v=>/^\d{1,3}(?:\.\d{1,2})?$/.test(v)&&+v<=100)||+x.min>=+x.max))return '请检查单项例外的区间，最低值要小于最高值，范围在 0 到 100 之间。'
  seen.add(name)
 }
 if(pool.join('').length>25500)return '说明较长，请精简或分批处理。'
 return ''
}
function compose(){
 const name='《'+courseName()+'》',lead='请先读当前文件夹的 START.md，自动准备环境。'
 if(mode.value==='demo')return lead+'用虚构课堂演示一次批改，说明批改和复核结果。不要访问学校网站。'
 if(mode.value==='inventory')return lead+'只盘点'+name+'里分给我的待评项目、项目全名、平台满分和逾期数量，不下载学生答卷，不提交成绩。'+
   [['学期或班级','term'],['本机别名','slot'],['学校入口','site']].filter(x=>val(x[1])).map(([k,id])=>'\n'+k+'｜'+val(id)).join('')
 const out=['【批改设置】']
 function field(key,value){if(value)out.push(key+'｜'+value)}
 field('课程',courseName());field('学期',val('term'));field('账号别名',val('slot'));field('网址',val('site'))
 field('范围',val('scope'));targetNames().forEach(x=>field('作业',x))
 field('题型',val('kind'));lines(val('rubric')).forEach(x=>field('评分要求',x));lines(val('extra')).forEach(x=>field('补充说明',x))
 field('换算',val('scale'))
 if(val('scale')!=='按平台满分'){field('区间',val('min')+'~'+val('max'));field('零分',val('zero'))}
 field('小数位',val('digits'));field('迟交',val('late'))
 if(val('late')==='按满分扣分')field('扣分比例',val('penalty'))
 if(reviewLate())field('迟交建议',val('lateNote'))
 field('低分复核',val('low'));field('重交',val('attempt'));field('流程',val('plan'));field('学生反馈',val('comments'))
 if(val('plan')==='先试评一批')field('试评份数',val('sampleCount'))
 field('讲评汇总',val('recap'))
 if(anyFeedback()){
  field('反馈对象',val('audience'));field('反馈内容',val('style'));field('反馈字数',val('length'));field('反馈要求',val('tone'))
 }
 for(const r of rules()){
   field('项目例外',[r.title,r.kind,r.late,r.feedback,r.rule||'—'].join('｜'))
   if(r.scale!=='沿用')field('项目换算',[r.title,r.scale,...(itemRange(r.scale)?[r.min+'~'+r.max,r.zero]:[])].join('｜'))
 }
 out.push('【设置结束】')
 return lead+'帮我批改'+name+'。按 tools/settings.md 载入下面的完整设置，核实本人课程、作业名称和平台满分。已评的同一次尝试跳过，材料或归属不明的单列。只生成本地复核稿，不提交成绩或反馈。\n\n'+out.join('\n')
}
function previewCalc(){
 const scaling=val('scale')!=='按平台满分',isLate=val('sampleLate')==='迟交'
 get('scaleHelp').textContent=val('scale')==='线性换算'?'把 0–100% 等比例映射到所选区间，再乘以平台满分。零分按上方选项处理。':'只调整低于下限或高于上限的值，区间内维持原比例。零分按上方选项处理。'
 if(!validNum('sampleRaw')||!validNum('sampleTop')||(scaling&&(!validNum('min')||!validNum('max')||+val('min')>=+val('max')))||(isLate&&val('late')==='按满分扣分'&&!validNum('penalty'))){
  get('calculation').textContent=get('quickScore').textContent='请检查试算数字或区间';return
 }
 // Basis points and integer half-up rounding, consistent with the Python Decimal scorer.
 const bp=id=>BigInt(Math.round(+val(id)*100)),unit=10n**BigInt(2-Number(val('digits'))),top=bp('sampleTop')
 const round=(a,b)=>{const x=((2n*a+b*unit)/(2n*b*unit))*unit;return a<0n?0n:x>top?top:x}
 let p=bp('sampleRaw')*10000n
 if(scaling&&(p||val('zero')==='参与换算')){
  const a=bp('min'),b=bp('max')
  p=val('scale')==='线性换算'?a*10000n+bp('sampleRaw')*(b-a):p<a*10000n?a*10000n:p>b*10000n?b*10000n:p
 }
 const score=round(top*p,100000000n)
 const final=isLate&&val('late')==='按满分扣分'?round(score*10000n-top*bp('penalty'),10000n):score
 const fmt=t=>String(Number(t)/100)
 const hint=val('low')&&validNum('low')&&final*10000n<top*bp('low')?'，低于复核线':''
 get('quickScore').textContent=val('sampleRaw')+'% → '+fmt(final)+' / '+fmt(top)
 get('calculation').textContent='平台换算后 '+fmt(score)+' 分'+(isLate?val('late')==='按满分扣分'?'，迟交扣 '+fmt(score-final)+' 分':val('late')==='单列复核'?'，逾期单列复核':'，迟交不扣分':'')+'，拟录 '+fmt(final)+' / '+fmt(top)+hint+'。'
}
function updateSend(err){
 const valid=!err&&mode.value==='grade',id=val('reviewId')
 get('lateAuth').hidden=!reviewLate()
 get('omitTip').hidden=!hasSend()
 get('authModeBox').hidden=!hasSend()
 get('authorization').hidden=mode.value!=='grade'
 const msg=valid&&id&&!/^[a-f0-9]{8}$/i.test(id)?'版本号是复核页显示的 8 位字母或数字，可留空。':''
 get('approve').disabled=!valid||!!msg
 get('copySend').disabled=!valid||!!msg||!get('approve').checked
 get('sendStatus').textContent=msg||(!valid?'先完成第 2 步的课程与评分设置。':'复核后将指令发到原对话。复制本身不会写入 Blackboard。')
 let line='我已复核《'+courseName()+'》'+(val('term')?'（'+val('term')+'）':'')+'本批'+(id?'版本 '+id.toLowerCase():'最新')+'复核稿。仅处理'+scopeName()+'。'
 line+='只将完整、已确认的成绩逐份提交到本人的委派评分者栏，保留未核对，不写最终成绩。'
 const exceptions=rules().filter(x=>x.feedback!=='沿用').map(x=>'《'+x.title+'》'+x.feedback)
 line+=hasSend()&&val('authMode')==='asReviewed'?'我授权将本稿中标为“随分提交”的学生反馈原样填入对应的“给学习者的反馈”。默认设置为'+val('comments')+(exceptions.length?'，例外为'+exceptions.join('、'):'')+'。已单独撤回的评语及其余反馈均不写入。':'只交分数，不写任何反馈或备注。'
 if(reviewLate())line+=val('lateAction')==='include'?'已确认单列的逾期，按稿中分数一并提交。':'单列复核的逾期先留空。'
 line+='已评、暂缓、异常和未完成的跳过。若范围或设置与本稿不一致，先停下核实。请汇报回执和未提交项。'
 get('pSend').textContent=valid&&!msg?line:'完成本次设置并复核后，这里会出现对应的提交指令。'
}
function update(){
 const grade=mode.value==='grade',demo=mode.value==='demo',err=configError()
 course.disabled=demo;get('setupFields').hidden=demo;get('grading').hidden=!grade
 get('picCourse').textContent=demo?'虚构课堂':courseName()||'本学期课程'
 get('targetBox').hidden=val('scope')!=='只改指定作业'
 for(const r of allRows())r.querySelector('.itemRange').hidden=!itemRange(r.querySelector('[data-x="scale"]').value)
 get('scaleBox').hidden=val('scale')==='按平台满分'
 get('penaltyRow').hidden=val('late')!=='按满分扣分'
 get('lateNoteBox').hidden=!reviewLate()
 get('sampleCountBox').hidden=val('plan')!=='先试评一批'
 get('lateSummary').textContent=val('late')+(val('late')==='按满分扣分'?' '+val('penalty')+'%':'')+' · '+['整数','1 位小数','2 位小数'][Number(val('digits'))]
 get('exceptSummary').textContent=rules().length?rules().length+' 项例外':val('extra')?'已填补充说明':'例如 实验一免除误标迟交'
 get('commentOptions').hidden=!anyFeedback()
 get('feedbackHelp').textContent=({'关闭':'默认不生成批注，也不打开反馈栏。','仅本地预览':'先看看扣分说明。提交时只填分数，评语留在复核稿里。','随分提交':'先出本地稿，复核并授权后才写入“给学习者的反馈”。'})[val('comments')]+(rules().some(v=>v.feedback!=='沿用')?' 个别作业按下方例外处理。':'')
 get('commentExample').textContent=val('style')==='原因与建议'?'第 2 题（原始扣 2 分）斜率正确，截距代入时漏了负号。建议把求得的直线代回两个已知点检查。':'第 2 题（原始扣 2 分）截距计算扣 1 分、代入检验扣 1 分。'
 get('preset').textContent=val('rubric')?'替换为规则范例':'填入规则范例'
 get('copy').disabled=!!err;get('saveTemplate').disabled=!!err||!grade
 get('copy').textContent=demo?'复制演练指令':grade?'复制批改指令':'复制盘点指令'
 const output=err?'':compose()
 msg.textContent=output||err
 get('previewText').hidden=!!err
 get('overview').replaceChildren()
 const tags=grade?[val('scope'),val('scale')+(val('scale')==='按平台满分'?'':' '+val('min')+'–'+val('max')+'%'),'反馈'+val('comments'),...(rules().length?[rules().length+' 项例外']:[])]:[demo?'只用虚构作业':'只盘点，不下载答卷']
 for(const word of tags){const node=document.createElement('span');node.textContent=word;get('overview').append(node)}
 statusBox.textContent=err||(demo?'演练不用登录学校，可以跳过下一步。':grade?'本轮只生成复核稿。确认后再使用下方的提交指令。':'在客户端查看清单后，可回到这里填写指定作业。')
 statusBox.classList.toggle('error',!!err&&!!courseName())
 previewCalc()
 updateSend(err)
}
function bindRow(x){
 const row=get('exceptionRow').content.firstElementChild.cloneNode(true)
 for(const f of fields){
  const target=row.querySelector('[data-x="'+f+'"]')
  if(x)fillControl(target,x[f])
 }
 row.querySelector('.remove').onclick=()=>{row.remove();clearApproval();update()}
 return row
}
get('addException').onclick=()=>{
 if(rules().length>=36){get('exceptSummary').textContent='本批最多 36 条，请分批设置。';return}
 const node=bindRow();get('exceptions').append(node)
 node.querySelector('input').focus()
 clearApproval();update()
}
get('preset').onclick=()=>{
 if(val('rubric')&&val('rubric')!==presets[val('kind')]&&!window.confirm('用所选题型的范例替换已填写的评分要求？'))return
 get('rubric').value=presets[val('kind')]
 get('rubric').focus();clearApproval();update()
}
function fillControl(el,v){
 if(typeof v!=='string'||v.length>4000||(el.maxLength>=0&&v.length>el.maxLength))throw Error('内容超出限制')
 el.value=v
 if(el.value!==v||(el.tagName==='SELECT'&&el.selectedIndex<0))throw Error('选项不匹配')
}
function snapshot(){return {format:'bb-teacher/7',values:Object.fromEntries(templateKeys.map(id=>[id,get(id).value])),exceptions:rules()}}
function install(t,verify=true){
 if(!t||t.format!=='bb-teacher/7'||!t.values||!Array.isArray(t.exceptions)||t.exceptions.length>36||
    Object.keys(t.values).length!==templateKeys.length||Object.keys(t).length!==3)throw Error('模板格式不符')
 const previous=snapshot()
 for(const key of templateKeys)fillControl(get(key).cloneNode(true),t.values[key])
 const rows=t.exceptions.map(x=>{if(!x||Object.keys(x).length!==fields.length)throw Error('单项例外缺项');return bindRow(x)})
 for(const key of templateKeys)get(key).value=t.values[key]
 get('exceptions').replaceChildren(...rows)
 mode.value='grade'
 if(verify&&configError()){const message=configError();install(previous,false);throw Error(message)}
 get('extras').open=!!rows.length||!!val('extra')||val('recap')!==initial.recap
 get('identity').open=!!(val('term')||val('site')||val('slot'))
 get('moreScoring').open=['low','digits','late','attempt','lateNote'].some(x=>val(x)!==initial[x])
 get('calculator').open=false
 for(const k of ['sampleLate','sampleTop','sampleRaw'])get(k).value=({sampleLate:'按时',sampleRaw:'60',sampleTop:'100'})[k]
 clearApproval();update()
}
get('saveTemplate').onclick=()=>{
 if(configError()||mode.value!=='grade')return
 const link=document.createElement('a')
 const addr=URL.createObjectURL(new Blob([JSON.stringify(snapshot(),null,2)],{type:'application/json'}))
 link.href=addr;link.download='Blackboard-课程模板-v0.7.json';document.body.append(link);link.click();link.remove()
 setTimeout(()=>URL.revokeObjectURL(addr),3000)
 get('tplMsg').textContent='已请求下载本课程的设置。下次点“载入模板”，核对学期、例外和反馈范围后使用。'
}
get('loadTemplate').onclick=()=>get('templateFile').click()
get('templateFile').onchange=async e=>{
 const f=e.target.files[0]
 if(!f)return
 try{
  if(f.size>132000)throw Error()
  install(JSON.parse(await f.text()))
  get('tplMsg').textContent='已载入课程模板。请核对课程、作业范围、单项例外和学生反馈。提交确认仍为空。'
 }catch{get('tplMsg').textContent='无法载入。请选择本页保存的完整课程模板，不要选择学生作业或复核修改。'}
 finally{e.target.value=''}
}
get('reset').onclick=()=>{
 install({format:'bb-teacher/7',values:initial,exceptions:[]},false)
 get('tplMsg').textContent='已恢复默认选项。本轮不会使用上一门课的设置。'
 course.focus()
}
get('reuse').onclick=()=>{
 const t=snapshot()
 for(const id of ['course','term','slot','site','scope','targets','extra','lateNote','comments','tone','audience','style','length'])t.values[id]=initial[id]
 t.exceptions=[]
 install(t,false)
 get('tplMsg').textContent='换课已清除身份、项目、反馈和补充说明。请检查保留的通用评分要求、给分方式与逾期规则。'
 course.focus()
}
function updateForm(e){
 if(e.target.id==='templateFile')return
 if(!['sampleRaw','sampleTop','sampleLate'].includes(e.target.id))clearApproval()
 update()
}
get('builder').addEventListener('input',updateForm)
get('builder').addEventListener('change',updateForm)
for(const id of ['reviewId','lateAction','authMode','approve'])get(id).addEventListener('input',()=>{
 if(id!=='approve')clearApproval(true)
 updateSend(configError())
})
get('copySend').onclick=()=>{
 if(!get('copySend').disabled&&get('approve').checked)copyText(get('pSend'),get('copySend'),get('sendStatus'),'已复制。请粘贴到同一批次的原对话。')
}
window.addEventListener('pageshow',()=>{clearApproval();update()})
update()
