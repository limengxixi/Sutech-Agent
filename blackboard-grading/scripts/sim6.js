/* Local acceptance test only. All browser requests are intercepted. The test cannot
 * connect to an LMS. Its courses and receipt ledger are isolated from live tasks. */
'use strict'
const fs=require('fs'),path=require('path'),cp=require('child_process'),assert=require('assert').strict
const {serve,store}=require('./room6'),{classroom}=require('./ui_test')
const home=path.resolve(process.argv[2])
const run=async(ctx,args,dir)=>{
  const root=path.join(dir,'example')
  assert.equal(args.kind,'simulation')
  assert.equal(args.site,'https://example.invalid/')
  cp.execFileSync(process.env.PYTHON,['-B','-X','utf8',path.join(__dirname,'trial4.py'),'create',root],{windowsHide:true})
  const demo=JSON.parse(fs.readFileSync(path.join(root,'ui-demo.json'),'utf8'))
  const fake=classroom(demo), errors=[]
  await ctx.route('**/*', async route=>{
    try{
      if(new URL(route.request().url()).host!=='example.invalid')return route.abort()
      await fake.dispatch(route,root)
    }catch(e){errors.push(String(e.message));await route.abort().catch(()=>{})}
    store(path.join(home,'sim-results.json'),{posted:fake.posted.size,scores:[...fake.posted.values()],feedback:[...fake.feedback.values()],zips:fake.zips,errors})
  })
  const p=await ctx.newPage()
  await p.goto(fake.href('home'))
}
serve(home,run).catch(e=>{
  store(path.join(home,'state.json'),{closed:true,error:String(e.message).slice(0,200)})
  process.exitCode=1
})
