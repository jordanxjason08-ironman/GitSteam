import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const read = async file => JSON.parse(await fs.readFile(path.join(root, file), 'utf8'));
const copy = await read('src/project-copy.json');
const {seedOverviews, demoTitles} = await read('src/project-guides.json');
function captioned(items, titles) {
  if (!titles) return items;
  return items.map(item => Object.hasOwn(titles, item.title)
    ? {...item, titleOriginal:item.title, title:titles[item.title]} : item);
}
const inventories = await read('src/media-inventory.json');
if (copy.length !== 16 || new Set(copy.map(p=>p.id)).size !== 16) throw Error('必须恰好保留16个不同项目。');
const grouped = new Map(inventories.map(p=>[p.id,p]));
const publicUrl = value => {
  const url = new URL(value);
  if (!['https:','http:'].includes(url.protocol)) throw Error(`不允许的地址协议: ${url.protocol}`);
  return url.href;
};
const embedUrl = media => {
  if (media.embedUrl) return publicUrl(media.embedUrl);
  const url = new URL(media.url);
  if (/youtube\.com$|youtu\.be$/.test(url.hostname)) {
    const id=url.hostname==='youtu.be'?url.pathname.slice(1):url.searchParams.get('v');
    return id ? `https://www.youtube-nocookie.com/embed/${encodeURIComponent(id)}?autoplay=0` : '';
  }
  if (/bilibili\.com$/.test(url.hostname)) {
    const id=url.pathname.match(/BV[a-zA-Z0-9]+/)?.[0];
    return id ? `https://player.bilibili.com/player.html?bvid=${id}&autoplay=0` : '';
  }
  return '';
};
const projects = copy.map(p=>{
  const inventory=grouped.get(p.id);
  if(!inventory)throw Error(`缺少媒体清单: ${p.id}`);
  const seen=new Set();
  const media=(inventory.media||[]).filter(m=>{
    if(!m.url||seen.has(m.url))return false;
    seen.add(m.url);
    return true;
  }).map((m,index)=>{
    const type=m.embedOnly?'embed':m.type;
    const originalUrl=publicUrl(m.url),url=m.embedOnly?publicUrl(m.sourceUrl):originalUrl,kind=type==='embed'?'video':type==='image'&&(m.kind==='gif'||m.mimeType==='image/gif'||/\.gif(?:[?#]|$)/i.test(url))?'gif':type;
    if(!['video','image','gif','audio'].includes(kind))throw Error(`未知媒体类型 ${p.id}: ${kind}`);
    if(!m.sourceUrl)throw Error(`媒体缺少来源 ${p.id}: ${url}`);
    const sourceUrl=publicUrl(m.sourceUrl);
    let displayNote=kind==='audio'?'官方音效样例':kind==='gif'?'官方演示动图':kind==='image'?'官方展示图片':'官方演示视频';
    if(p.id==='g1-racer'&&!/racer/i.test(url+' '+m.title))displayNote='底层框架补充';
    if(/concept|概念|示意/i.test(m.title||''))displayNote='概念可视化';
    else if(/architecture|架构|pipeline|工作流/i.test(m.title||''))displayNote='原理与流程';
    return {
      id:crypto.createHash('sha1').update(p.id+url).digest('hex').slice(0,12),
      type,kind,url,title:m.title||`${p.name} 官方展示 ${index+1}`,sourceUrl,
      ...(m.poster?{poster:publicUrl(m.poster)}:{}),
      ...(type==='embed'?{embedUrl:m.embedOnly?'':embedUrl(m),provider:/bilibili/.test(url)?'bilibili':/youtu/.test(url)?'youtube':'official'}:{}),
      displayNote:m.embedOnly?'作者原帖观看':displayNote,checked:m.status==='verified',...(m.unavailable?{unavailable:true}: {})
    };
  });
  const preferred=media.find(m=>p.featuredPattern&&`${m.url} ${m.title}`.toLowerCase().includes(p.featuredPattern.toLowerCase()));
  const featured=preferred||media.find(m=>m.kind==='video'&&m.type!=='embed'&&m.checked&&!m.unavailable)||media.find(m=>m.type==='embed'&&!m.unavailable)||media.find(m=>m.kind==='gif'&&!m.unavailable)||media.find(m=>m.kind==='image'&&!m.unavailable)||media[0];
  const sourceSeen=new Set();
  const sources=(inventory.sources||[]).filter(s=>{if(!s.url||sourceSeen.has(s.url))return false;sourceSeen.add(s.url);return true;}).map(s=>({url:publicUrl(s.url),title:(s.title||'官方来源').replace('GitHub connector核对','官方媒体文件说明')}));
  if(!sources.length)sources.push({url:p.readme,title:'GitHub README'});
  const demos=(inventory.liveDemos||[]).map(d=>({url:publicUrl(d.url),title:d.title||'官方体验',embeddable:d.embeddable===true}));
  const note=seedOverviews[p.id];
  const reviewed=note?.repo.toLowerCase()===p.repo.toLowerCase();
  return {...p,media:reviewed?captioned(media,note.mediaTitles):media,featuredId:featured?.id||null,sources,
    liveDemos:reviewed?captioned(demos,demoTitles):demos};
});
const payload=JSON.stringify(projects).replace(/</g,'\\u003c').replace(/\u2028/g,'\\u2028').replace(/\u2029/g,'\\u2029');
await fs.writeFile(path.join(root,'dist/projects.js'),`window.ATLAS_PROJECTS = ${payload};\n`);
const report={projects:projects.length,media:projects.reduce((n,p)=>n+p.media.length,0),sources:projects.reduce((n,p)=>n+p.sources.length,0),perProject:projects.map(p=>({id:p.id,name:p.name,media:p.media.length,video:p.media.filter(m=>m.kind==='video').length,image:p.media.filter(m=>m.kind==='image').length,gif:p.media.filter(m=>m.kind==='gif').length,audio:p.media.filter(m=>m.kind==='audio').length,demos:p.liveDemos.length,sourceOnly:p.media.filter(m=>!m.checked).length}))};
await fs.mkdir(path.join(root,'.work'),{recursive:true});
await fs.writeFile(path.join(root,'.work/assembly-report.json'),JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify(report,null,2));
