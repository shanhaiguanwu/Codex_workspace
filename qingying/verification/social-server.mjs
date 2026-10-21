import fs from 'node:fs';
import http from 'node:http';
import {createHash,createDecipheriv} from 'node:crypto';
const key=createHash('md5').update('1786613938967^~!@#[-com.qdsj.zxt.hzjc').digest();
let digest;
let profile;
let failNext='';
const token='fixture-session-only';
let comments,replies,favorites,history,received,nextId;
function reset(){digest=createHash('md5').update('fixture-password').digest('hex');profile={user_id:7,user_name:'fixture-user',user_nick_name:'测试影友'};failNext='';comments=[{id:1,user_id:7,user_name:'测试影友',comment_content:'第一条讨论',reply_count:0},{id:2,user_id:8,user_name:'另一位影友',comment_content:'第二条讨论',reply_count:0},{id:3,user_id:9,user_name:'第三位影友',comment_content:'第三条讨论',reply_count:0}];replies=[];favorites=[{vod_id:7,vod_name:'云端测试收藏'}];history=[];received=[];nextId=4;}
reset();
const authMethods=new Set(['current_user_info','update_user_info','change_password','save_comment','save_reply','delete_comment','report_comment','send_dm','vod_collection_save','vod_collection_cancel','vod_collection_list','vod_history_list','sync_offline_history']);
http.createServer(async(req,res)=>{
  try{
    if(req.url==='/long.mp4'){
      const file=new URL('./.fixtures/social-long.mp4',import.meta.url);const size=fs.statSync(file).size;const match=req.headers.range?.match(/bytes=(\d+)-(\d*)/);const start=match?Number(match[1]):0;const end=match&&match[2]?Math.min(Number(match[2]),size-1):size-1;
      if(start>=size){res.writeHead(416);res.end();return;}
      res.writeHead(match?206:200,{'content-type':'video/mp4','accept-ranges':'bytes','content-length':end-start+1,...(match?{'content-range':'bytes '+start+'-'+end+'/'+size}:{})});if(req.method==='HEAD')res.end();else fs.createReadStream(file,{start,end}).pipe(res);return;
    }
    if(req.url?.startsWith('/fail-next?')){failNext=new URL(req.url,'http://localhost').searchParams.get('method');res.end('{}');return;}
    if(req.url==='/reset'){reset();res.end('{}');return;}
    if(req.url==='/state'){res.setHeader('content-type','application/json');res.end(JSON.stringify({received,comments,replies,favorites,history}));return;}
    if(req.url!='/original'){res.writeHead(404);res.end();return;}
    let body='';for await(const chunk of req){body+=chunk;if(body.length>1000000)throw Error('oversized fixture request');}
    const raw=Buffer.from(body,'base64url');const dec=createDecipheriv('aes-128-cbc',key,raw.subarray(0,16));const {method,data}=JSON.parse(Buffer.concat([dec.update(raw.subarray(16)),dec.final()]).toString());
    received.push({method,data});if(failNext===method){failNext='';res.writeHead(503);res.end('{}');return;}let out={code:1,data:{}};
    if(authMethods.has(method)&&data.token!==token)out={code:0,msg:'请先登录'};
    else switch(method){
      case 'reg_username':out={code:1,data:{user_id:7}};break;
      case 'login':out=data.password===digest?{code:1,data:{token,user_id:7,user_name:data.account,user_nick_name:'测试影友'}}:{code:0,msg:'账号或密码不正确'};break;
      case 'current_user_info':out={code:1,data:profile};break;
      case 'update_user_info':profile={...profile,user_nick_name:data.user_nick_name,user_portrait:data.user_portrait};break;
      case 'change_password':if(data.old_password!==digest)out={code:0,msg:'当前密码错误'};else digest=data.new_password;break;
      case 'comment_list':{const p=data.pg??1;out={code:1,data:comments.slice((p-1)*2,p*2),total:comments.length,limit:2};break;}
      case 'reply_list':{const rows=replies.filter(v=>v.pid===data.pid);out={code:1,data:rows,total:rows.length,limit:20};break;}
      case 'save_comment':comments.unshift({id:nextId++,user_id:7,user_name:'测试影友',comment_content:data.content});break;
      case 'save_reply':replies.push({id:nextId++,pid:data.pid,user_id:7,user_name:'测试影友',comment_content:data.content});break;
      case 'delete_comment':comments=comments.filter(v=>v.id!==data.comment_id);break;
      case 'vod_collection_list':out={code:1,data:data.pg===1?favorites:[]};break;
      case 'vod_collection_save':if(!favorites.some(v=>v.vod_id===data.vod_id))favorites.push({vod_id:data.vod_id,vod_name:'本机测试收藏'});break;
      case 'vod_collection_cancel':favorites=favorites.filter(v=>v.vod_id!==data.vod_id);break;
      case 'vod_history_list':out={code:1,data:data.pg===1?history:[]};break;
      case 'sync_offline_history':history=data.history_list;break;
      case 'video_detail':out={code:1,data:{vod_info:{vod_id:data.id,vod_name:'本机测试收藏',type_id:1,vod_url_with_player:[{name:'测试线路',code:'fixture-line',url:'正片$http://10.0.2.2:18767/long.mp4',parse_api:'',parse_secret:false}]}}};break;
      case 'dm_list':out={code:1,data:[{id:1,content:'测试弹幕',color:'#FFFFFF',v_time:1}]};break;
      case 'send_dm':case 'report_comment':break;
      default:out={code:0,msg:'Unknown fixture method '+method};
    }
    res.setHeader('content-type','application/json');res.end(JSON.stringify(out));
  }catch(e){res.writeHead(500);res.end(JSON.stringify({code:0,msg:e.message}));}
}).listen(18767,'127.0.0.1',()=>console.log('Local social fixture on 127.0.0.1:18767; never forwards requests.'));
