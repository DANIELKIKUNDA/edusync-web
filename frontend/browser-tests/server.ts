import {createServer,type IncomingMessage,type ServerResponse} from 'node:http';
import {readFile} from 'node:fs/promises';
import {extname,join} from 'node:path';

/* A small EduSync server for the browser: it serves the compiled app (dist) with its service worker, and answers the API as each
   test decides: slow, silent, broken, refusing. It can also publish a second version whose files are not all available. */
export type Answer={status?:number;body?:unknown;headers?:Record<string,string>;delay?:number;silent?:boolean};
export const school={id:'11111111-1111-4111-8111-111111111111',code:'EXC',name:'École Excellence'};
export const user={id:'22222222-2222-4222-8222-222222222222',full_name:'Secrétariat recette',email:'secr@example.test'};
export const refused=(code:string):Answer=>({status:401,body:{detail:{code,message:'Connexion à refaire'}}});
const permissions=['settings.read','personnel.read','enrollments.create'];
const ACCEPTED:Answer={body:{access_token:'online-fixture-token',scope:'SCHOOL',school,user,permissions}};
const TYPE:Record<string,string>={'.html':'text/html; charset=utf-8','.js':'text/javascript','.css':'text/css','.json':'application/json','.webmanifest':'application/manifest+json','.svg':'image/svg+xml','.png':'image/png','.woff2':'font/woff2','.ico':'image/x-icon'};

export class EduSyncServer{
  refresh:(n:number)=>Answer=()=>ACCEPTED;
  api:Answer|null=null;                 // every answer of the API, sign-in included, when set
  login:(()=>Answer)|null=null;             // answer of the sign-in
  assets=true;                          // false: the code of the application cannot be downloaded
  second=false;missing=false;           // second version published / one of its files cannot be downloaded
  refreshes=0;refreshing=0;together=0;writes:string[]=[];
  private http=createServer((q,r)=>void this.answer(q,r).catch(()=>r.destroy()));
  url='';
  async start(){await new Promise<void>(ok=>this.http.listen(0,'127.0.0.1',ok));this.url=`http://127.0.0.1:${(this.http.address() as {port:number}).port}`;return this}
  async stop(){this.http.closeAllConnections();await new Promise(ok=>this.http.close(ok))}

  private async answer(q:IncomingMessage,r:ServerResponse){
    const path=new URL(q.url||'/',this.url).pathname;
    if(path.startsWith('/api/'))return this.send(r,await this.apiAnswer(path,q));
    if(path==='/health-api')return this.send(r,this.api??{body:{status:'ok'}});
    if(path==='/version.json')return this.send(r,{body:this.second?{version:'99.0.0',build:'second'}:{}});
    if(path==='/assets/second-version.js')return this.second&&!this.missing?this.file(r,'text/javascript','/* second */'):this.send(r,{status:503});
    if(!this.assets&&path.startsWith('/assets/'))return void r.destroy();
    const name=path==='/'||!extname(path)?'/index.html':path;
    let body:Buffer|string;
    try{body=await readFile(join(process.cwd(),'dist',name))}catch{return this.send(r,{status:404})}
    if(this.second&&name==='/index.html')body=String(body).replace('<head>','<head><meta name="edusync-version" content="second"/>');
    if(this.second&&name==='/sw.js')body=String(body).replace(/const CACHE='[^']*';/,"const CACHE='edusync-shell-second';").replace('const PRECACHE=[','const PRECACHE=["/assets/second-version.js",');
    return this.file(r,TYPE[extname(name)]||'application/octet-stream',body);
  }
  private file(r:ServerResponse,type:string,body:Buffer|string){r.writeHead(200,{'Content-Type':type,'Cache-Control':'no-cache'});r.end(body)}
  private async send(r:ServerResponse,a:Answer){
    if(a.silent)return;                                        // the connection stays open and nothing ever comes
    if(a.delay)await new Promise(ok=>setTimeout(ok,a.delay));
    if(r.destroyed)return;
    r.writeHead(a.status??200,{'Content-Type':'application/json','Cache-Control':'no-store',...a.headers});r.end(JSON.stringify(a.body??{}));
  }
  private async apiAnswer(path:string,q:IncomingMessage):Promise<Answer>{
    if(this.api)return this.api;
    if(path.endsWith('/auth/refresh')){
      this.refreshing++;this.together=Math.max(this.together,this.refreshing);
      try{const a=this.refresh(++this.refreshes);if(a.delay){await new Promise(ok=>setTimeout(ok,a.delay));return {...a,delay:0}}return a}finally{this.refreshing--}
    }
    if(path.endsWith('/auth/login')&&this.login)return this.login();
    if(path.endsWith('/auth/contexts')){const a=this.refresh(this.refreshes);return a.status===401?a:a.silent||(a.status??200)>=500?a:{body:{contexts:[],current:{scope:'SCHOOL'},current_valid:true}}}
    if(q.method!=='GET'&&!path.includes('/auth/')){this.writes.push(path);return {body:{ok:true}}}
    if(path.endsWith('/access/me'))return {body:{membership_id:'m',school_id:school.id,role_label:'Secrétariat',permissions,scoped:[],roles:[],
      navigation:[{key:'home',label:'Accueil',icon:'home'},{key:'settings',label:'Paramètres',icon:'settings'},{key:'personnel',label:'Personnel',icon:'users'}],widgets:[],actions:[]}};
    if(path.endsWith('/settings/overview'))return {body:{school:{...school,version:1},readiness:{percent:80,global_blocking:false,items:[]}}};
    if(path.endsWith('/settings/academic-years'))return {body:[{id:'y1',code:'2026-2027',label:'2026-2027',start_date:'2026-09-01',end_date:'2027-07-02',status:'ACTIVE',version:1}]};
    return {body:{items:[],total:0,has_more:false,next_cursor:null,limit:50}};
  }
}
