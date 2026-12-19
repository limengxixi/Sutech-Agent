'use strict';
const get=id=>document.getElementById(id)
const course=get('course'),mode=get('mode'),msg=get('prompt'),statusBox=get('promptStatus')
const heading=['tagline','lineOne','lineTwo'].map(get)
const standard=heading.map(s=>s.textContent)
const preview=['先做演练。','用虚构作业测试本机评阅和模拟浏览器。','不用登录学校，不会写入成绩。']
const notes={
  codex:'在 Codex 桌面端打开解压目录作为项目，在该项目里开始对话。无需另装全局技能。',
  dsh:'在 DeepSeek Harness 桌面端选择解压目录作为工作区，允许本地文件与终端工具。普通网页聊天无法运行此项目。',
  claude:'在 Claude Code 打开解压后的文件夹。已使用命令行的老师，可在这个文件夹内启动 Claude Code。它会读取项目说明 CLAUDE.md。',
  agy:'在 Antigravity 打开解压目录作为工作区，在该工作区的 Agent 对话里发任务。按客户端提示确认项目权限。',
  workbuddy:'在 WorkBuddy 桌面端点“新建任务”，把工作目录选为能看到 TRY.md 的文件夹。保留默认权限，按需确认本项目的操作。',
  doubao:'用豆包工作独立 PC 客户端，选择或授权能看到 TRY.md 的本机文件夹。如果只能上传附件，先停在这一步。'
}
const imports={
  workbuddy:'WorkBuddy 项目目录已带试用技能。若客户端没有发现它，可尝试从“技能 → 添加技能 → 上传技能”导入下方小包，在该项目中发起“Blackboard 兼容性试用”。',
  doubao:'若豆包工作提供“导入本地技能”入口，可尝试导入下方小包，再指定本地解压目录并发起“Blackboard 兼容性试用”。若导入受限，回到上面的试用指令即可。'
}
for(const b of document.querySelectorAll('[data-host]'))b.addEventListener('click',()=>{
  for(const other of document.querySelectorAll('[data-host]'))other.setAttribute('aria-pressed',String(b===other))
  const host=b.dataset.host, test=Object.hasOwn(imports,host)
  clearApproval();update()
  get('clientHelp').textContent=notes[host]
  heading.forEach((node,i)=>{node.textContent=(test?preview:standard)[i]})
  get('trial').hidden=!test
  document.body.classList.toggle('testing',test)
  get('secondLink').textContent=test?'试用步骤':'如何提交'
  get('secondLink').href=test?'#trial':'#review'
  get('skillHelp').textContent=imports[host]||''
  get('copyTrial').textContent='复制试用指令'
  get('trialStatus').textContent='无需输入课程名。试用只使用程序自带的虚构材料。'
  get('skillStatus').textContent='已能复制上面的指令时，可跳过这一步。'
})
@@CONFIG@@
async function copyText(source,button,notice,success){
  let copied=false
  try{await navigator.clipboard.writeText(source.textContent);copied=true}
  catch{
    if(source.id==='prompt')get('previewText').open=true
    const selection=window.getSelection()
    const range=document.createRange();range.selectNodeContents(source)
    selection.removeAllRanges();selection.addRange(range)
    try{copied=document.execCommand('copy')}catch{}
    if(copied)selection.removeAllRanges()
  }
  button.textContent=copied?'已复制 ✓':'请手动复制'
  notice.textContent=copied?success:'文字已选中。请按 Ctrl+C 或 ⌘C，或长按复制。'
}
get('copy').addEventListener('click',()=>copyText(msg,get('copy'),statusBox,
  '已复制。请到客户端的项目对话中粘贴发送。'))
get('copyTrial').addEventListener('click',()=>copyText(get('trialText'),get('copyTrial'),get('trialStatus'),
  '已复制。请在刚解压的项目对话中粘贴发送。'))
get('copyEmail').addEventListener('click',()=>copyText(get('email'),get('copyEmail'),get('emailStatus'),'邮箱已复制，可以粘贴到邮件的收件人栏。'))
function embedded(id,type){
  const src=atob(get(id).textContent.trim())
  const bytes=new Uint8Array(src.length)
  for(let i=0;i<src.length;i++)bytes[i]=src.charCodeAt(i)
  return URL.createObjectURL(new Blob([bytes],{type}))
}
get('openSample').href=embedded('exampleData','text/html;charset=utf-8')
function saveZip(id,name){
  const url=embedded(id,'application/zip')
  const a=document.createElement('a')
  a.href=url;a.download=name
  document.body.append(a);a.click();a.remove()
  setTimeout(()=>URL.revokeObjectURL(url),30000)
}
get('getTrial').addEventListener('click',()=>{
  saveZip('trialArchive','blackboard-trial.zip')
  get('skillStatus').textContent='请选择 blackboard-trial.zip 导入。保留完整通用包的解压目录。'
})
get('download')?.addEventListener('click',()=>{
  saveZip('archive','blackboard-grading-v0.7.zip')
  get('package-note').textContent='如果已下载，请先完整解压，再用客户端打开文件夹。'
})
let folded=[]
window.addEventListener('beforeprint',()=>{
  folded=[...document.querySelectorAll('details:not([open])')]
  folded.forEach(d=>d.open=true)
})
window.addEventListener('afterprint',()=>{folded.forEach(d=>d.open=false);folded=[]})
get('print').addEventListener('click',()=>window.print())
