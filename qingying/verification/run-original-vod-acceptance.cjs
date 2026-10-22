const {spawn, execFileSync}=require('node:child_process');
const fs=require('node:fs/promises');
const path=require('node:path');
const flutter=process.argv[2]||'flutter';
const adb=process.argv[3]||'adb';
const device=process.argv[4]||'emulator-5554';
const selected=(process.argv[5]||'电影基准,电影,剧集,综艺,动漫,短剧,AI漫剧').split(',');
const directory=path.join(__dirname,'.fixtures');
async function sample(category,index){
 const args=['test','integration_test/original_matrix_test.dart','-d',device,'--dart-define-from-file=.local/original-defines.json','--dart-define=LIVE_ORIGINAL_TEST=true','--dart-define=ORIGINAL_OBSERVE_SECONDS=20','--dart-define=ORIGINAL_TEST_CATEGORIES='+category];
 const child=process.platform==='win32'?spawn('cmd.exe',['/d','/c',flutter,...args],{cwd:path.resolve(__dirname,'..'),windowsHide:true}):spawn(flutter,args,{cwd:path.resolve(__dirname,'..')});
 let log='',timedOut=false;
 const timer=setTimeout(()=>{timedOut=true;try{execFileSync(adb,['-s',device,'shell','am','force-stop','app.qingying.qingying'],{windowsHide:true});}catch{}try{if(process.platform==='win32')execFileSync('taskkill',['/PID',String(child.pid),'/T','/F'],{windowsHide:true,stdio:'ignore'});else child.kill('SIGTERM');}catch{}},150000);
 child.stdout.on('data',v=>{log+=v.toString();});child.stderr.on('data',v=>{log+=v.toString();});
 return await new Promise(resolve=>{child.on('error',e=>{log+=e.message;});child.on('close',async code=>{clearTimeout(timer);await fs.writeFile(path.join(directory,'vod-'+index+'.log'),log);const evidence=log.split(String.fromCharCode(10)).filter(l=>l.includes('ACCEPT_DECODE')||l.includes('ACCEPT_CONTINUOUS'));const passed=code===0&&!timedOut&&evidence.some(l=>l.includes('ACCEPT_CONTINUOUS category='+category+' '));const row={category,passed,timedOut,exitCode:code,evidence};console.log(JSON.stringify(row));resolve(row);});});
}
(async()=>{await fs.mkdir(directory,{recursive:true});const results=[];for(const [i,c]of selected.entries())results.push(await sample(c,i));await fs.writeFile(path.join(directory,'vod-process-results.json'),JSON.stringify({timestamp:new Date().toISOString(),results},null,2));if(results.some(r=>!r.passed))process.exitCode=1;})().catch(e=>{console.error(e.message);process.exitCode=1;});
