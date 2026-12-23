(function(){
var root=document.documentElement,body=document.body;
function get(k,d){try{return localStorage.getItem('sbs.'+k)||d}catch(e){return d}}
function put(k,v){try{localStorage.setItem('sbs.'+k,v)}catch(e){}}
function theme(t){root.dataset.theme=t;put('theme',t);
 var b=document.getElementById('theme');if(b)b.textContent=t==='dark'?'☀':'☾'}
theme(get('theme',matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'));
var tb=document.getElementById('theme');if(tb)tb.onclick=function(){
 theme(root.dataset.theme==='dark'?'light':'dark')};
if(!document.querySelector('.page'))return;
function mode(m){body.classList.remove('m-both','m-tgt','m-src');body.classList.add('m-'+m);
 put('mode',m);document.querySelectorAll('[data-mode]').forEach(function(b){
 b.setAttribute('aria-pressed',b.dataset.mode===m)});layout()}
function boxes(on){body.classList.toggle('noboxes',!on);put('boxes',on?'1':'0');
 var b=document.getElementById('boxes');if(b)b.setAttribute('aria-pressed',on)}
function size(px){px=Math.max(12,Math.min(22,px));root.style.setProperty('--fs',px+'px');
 put('fs',px);layout()}
document.querySelectorAll('[data-mode]').forEach(function(b){
 b.onclick=function(){mode(b.dataset.mode)}});
document.getElementById('boxes').onclick=function(){
 boxes(body.classList.contains('noboxes'))};
document.getElementById('smaller').onclick=function(){size(parseFloat(get('fs','15'))-1)};
document.getElementById('bigger').onclick=function(){size(parseFloat(get('fs','15'))+1)};
var nav=document.getElementById('chapter');if(nav)nav.onchange=function(){location.href=nav.value};
function layout(){
 var narrow=matchMedia('(max-width:900px)').matches;
 document.querySelectorAll('.page').forEach(function(p){
  var img=p.querySelector('img'),notes=p.querySelector('.notes');
  var cards=notes.querySelectorAll('.card');
  if(narrow||!img.naturalWidth){notes.classList.add('flow');notes.style.height='';
   cards.forEach(function(c){c.style.top=''});return}
  notes.classList.remove('flow');
  var h=img.getBoundingClientRect().height,bottom=0;
  cards.forEach(function(c){if(getComputedStyle(c).display==='none')return;
   var want=parseFloat(c.dataset.y)*h,top=Math.max(want-6,bottom);
   c.style.top=top+'px';bottom=top+c.offsetHeight+8});
  notes.style.height=Math.max(h,bottom)+'px'})}
document.querySelectorAll('.page img').forEach(function(i){
 if(i.complete)layout();else i.addEventListener('load',layout)});
addEventListener('resize',layout);
function pair(el,on){var p=el.closest('.page'),n=el.dataset.n;
 p.querySelectorAll('[data-n="'+n+'"]').forEach(function(x){x.classList.toggle('hot',on)})}
document.querySelectorAll('.card,.box').forEach(function(el){
 el.addEventListener('mouseenter',function(){pair(el,true)});
 el.addEventListener('mouseleave',function(){pair(el,false)})});
document.querySelectorAll('.box').forEach(function(b){b.onclick=function(){
 var c=b.closest('.page').querySelector('.card[data-n="'+b.dataset.n+'"]');
 if(c)c.scrollIntoView({block:'center'})}});
var toast=document.getElementById('toast');
function say(t){toast.textContent=t;toast.classList.add('on');
 setTimeout(function(){toast.classList.remove('on')},1400)}
function copy(t){if(navigator.clipboard&&navigator.clipboard.writeText){
 navigator.clipboard.writeText(t).then(function(){say('copiado')},function(){old(t)})}else old(t)}
function old(t){var a=document.createElement('textarea');a.value=t;body.appendChild(a);a.select();
 try{document.execCommand('copy');say('copiado')}catch(e){say('não foi possível copiar')}
 a.remove()}
document.querySelectorAll('.cp').forEach(function(b){b.onclick=function(e){e.stopPropagation();
 copy(b.closest('.card').querySelector('.tgt').innerText)}});
function chapterText(){var out=[];document.querySelectorAll('.page').forEach(function(p){
 out.push('## '+p.dataset.path);p.querySelectorAll('.card').forEach(function(c){
 var t=c.querySelector('.tgt');out.push(c.dataset.n+'. '+(t?t.innerText:''))});out.push('')});
 return out.join('\n')}
document.getElementById('copyall').onclick=function(){copy(chapterText())};
document.getElementById('save').onclick=function(){
 var a=document.createElement('a');a.href=URL.createObjectURL(new Blob([chapterText()],
 {type:'text/plain;charset=utf-8'}));a.download=document.title.split(' —')[0]+'.txt';a.click()};
var q=document.getElementById('q'),hits=[],at=-1;
function search(){var v=q.value.trim().toLowerCase();hits=[];at=-1;
 document.querySelectorAll('.card').forEach(function(c){c.classList.remove('dim','match');
  if(!v)return;var ok=c.innerText.toLowerCase().indexOf(v)>=0;
  c.classList.toggle('match',ok);c.classList.toggle('dim',!ok);if(ok)hits.push(c)});
 document.getElementById('hits').textContent=v?hits.length+' encontrado(s)':''}
q.addEventListener('input',search);q.addEventListener('keydown',function(e){
 if(e.key==='Enter'&&hits.length){at=(at+1)%hits.length;
 hits[at].scrollIntoView({block:'center'})}});
function filter(f){body.classList.remove('f-all','f-speech','f-untr');
 body.classList.add('f-'+f);put('filter',f);document.querySelectorAll('[data-filter]').forEach(
 function(b){b.setAttribute('aria-pressed',b.dataset.filter===f)});layout()}
document.querySelectorAll('[data-filter]').forEach(function(b){
 b.onclick=function(){filter(b.dataset.filter)}});
filter(get('filter','all'));
var sel=null,pickInput=null;
var DEF={fs:2.2,font:'',bg:'#ffffff',fg:'#111111',clear:false,rot:0,del:false,text:''};
function pathOf(st){return st.closest('.page').dataset.path}
function load(key){try{return JSON.parse(get(key,'{}'))||{}}catch(e){return {}}}
function newIds(path){try{return JSON.parse(get('ovnew.'+path,'[]'))||[]}catch(e){return []}}
function ovFont(o){o.style.fontSize=(parseFloat(o._d.fs)*o.parentNode.clientWidth/100)+'px'}
function ovApply(o){var d=o._d;o.style.fontFamily=d.font||'';o.style.color=d.fg;
 o.style.background=d.clear?'transparent':d.bg;o.style.transform=d.rot?'rotate('+d.rot+'deg)':'';
 o.classList.toggle('gone',!!d.del);if(d.text)o.textContent=d.text;ovFont(o)}
function ovSave(o){var st=o.parentNode,w=st.clientWidth,h=st.clientHeight,d=o._d;
 d.x=100*o.offsetLeft/w;d.y=100*o.offsetTop/h;d.w=100*o.offsetWidth/w;d.h=100*o.offsetHeight/h;
 d.text=(o.dataset.edited||o.classList.contains('new'))?o.innerText:'';put(o.dataset.key,JSON.stringify(d))}
function ovBuild(st,n,box,cls,orig,key,auto){var o=document.createElement('div'),d=load(key);
 o.dataset.n=n;o.dataset.key=key;o.className='ov'+cls;o.dataset.orig=orig;
 o._auto=auto||{};o._d=Object.assign({},DEF,o._auto,d);
 o.style.left=d.x!=null?d.x+'%':box.left;o.style.top=d.y!=null?d.y+'%':box.top;
 o.style.width=d.w!=null?d.w+'%':box.width;o.style.height=d.h!=null?d.h+'%':box.height;
 if(d.text){o.dataset.edited='1'}else o.textContent=orig;
 st.appendChild(o);ovApply(o);ovDrag(o);return o}
function ovMake(st){var page=st.closest('.page'),path=pathOf(st);
 st.querySelectorAll('.box').forEach(function(b){var n=b.dataset.n;
  var card=page.querySelector('.card[data-n="'+n+'"]');
  if(!card||st.querySelector('.ov[data-n="'+n+'"]'))return;
  ovBuild(st,n,b.style,(b.classList.contains('untr')?' untr':'')+
   (b.classList.contains('other')?' other':''),card.querySelector('.tgt').innerText,
   'ov.'+path+'#'+n,b.dataset.bg?{bg:b.dataset.bg,fg:b.dataset.fg}:null)});
 newIds(path).forEach(function(id){if(st.querySelector('.ov[data-n="n'+id+'"]'))return;
  ovBuild(st,'n'+id,{left:'30%',top:'10%',width:'40%',height:'4%'},' new','novo texto',
   'ov.'+path+'#n'+id)})}
function ovDrag(o){var sx,sy,ox,oy,moving=false,w0,h0;
 o.addEventListener('pointerdown',function(e){if(o.isContentEditable)return;select(o);
  var r=o.getBoundingClientRect();if(e.clientX>r.right-16&&e.clientY>r.bottom-16){
  w0=o.offsetWidth;h0=o.offsetHeight;return}
  moving=true;sx=e.clientX;sy=e.clientY;ox=o.offsetLeft;oy=o.offsetTop;
  o.setPointerCapture(e.pointerId);e.preventDefault()});
 o.addEventListener('pointermove',function(e){if(!moving)return;var st=o.parentNode;
  var x=Math.max(-o.offsetWidth/2,Math.min(st.clientWidth-o.offsetWidth/2,ox+e.clientX-sx));
  var y=Math.max(-o.offsetHeight/2,Math.min(st.clientHeight-o.offsetHeight/2,oy+e.clientY-sy));
  o.style.left=100*x/st.clientWidth+'%';o.style.top=100*y/st.clientHeight+'%'});
 o.addEventListener('pointerup',function(){if(moving){moving=false;ovSave(o)}
  else if(w0!=null&&(o.offsetWidth!==w0||o.offsetHeight!==h0)){ovSave(o)}w0=null});
 o.addEventListener('dblclick',function(){o.contentEditable='true';o.focus()});
 o.addEventListener('blur',function(){if(!o.isContentEditable)return;o.contentEditable='false';
  if(o.innerText!==o.dataset.orig)o.dataset.edited='1';ovSave(o)})}
function $(id){return document.getElementById(id)}
function select(o){if(sel)sel.classList.remove('sel');sel=o;if(o)o.classList.add('sel');
 var d=o?o._d:DEF;$('font').value=d.font||'';$('fg').value=d.fg;$('bg').value=d.bg;
 $('clear').setAttribute('aria-pressed',!!d.clear);$('rot').value=d.rot||0;
 $('rotv').textContent=(d.rot||0)+'°';$('selinfo').textContent=o?'quadro '+o.dataset.n:
 'nenhum quadro selecionado: as mudanças valem para todos desta tela'}
function targets(){return sel?[sel]:Array.prototype.slice.call(document.querySelectorAll('.ov:not(.gone)'))}
function each(fn){targets().forEach(function(o){fn(o._d,o);ovApply(o);ovSave(o)})}
function overlay(on){body.classList.toggle('overlay',on);put('overlay',on?'1':'0');
 $('overlay').setAttribute('aria-pressed',on);
 if(on)document.querySelectorAll('.stage').forEach(function(st){ovMake(st)});select(sel)}
$('overlay').onclick=function(){overlay(!body.classList.contains('overlay'))};
$('font').onchange=function(e){each(function(d){d.font=e.target.value})};
$('fg').oninput=function(e){each(function(d){d.fg=e.target.value})};
$('bg').oninput=function(e){each(function(d){d.bg=e.target.value;d.clear=false});select(sel)};
$('auto').onclick=function(){each(function(d,o){d.bg=o._auto.bg||DEF.bg;d.fg=o._auto.fg||DEF.fg;d.clear=false});select(sel);say('cores automáticas aplicadas')};
$('clear').onclick=function(){var on=!(sel?sel._d.clear:false);each(function(d){d.clear=on});select(sel)};
function bump(k){each(function(d){d.fs=+Math.max(0.6,Math.min(10,d.fs*k)).toFixed(2)})}
$('ovsmall').onclick=function(){bump(1/1.1)};$('ovbig').onclick=function(){bump(1.1)};
$('rot').oninput=function(e){var v=+e.target.value;each(function(d){d.rot=v});$('rotv').textContent=v+'°'};
$('rotl').onclick=function(){each(function(d){d.rot=((d.rot||0)-5)});select(sel)};
$('rotr').onclick=function(){each(function(d){d.rot=((d.rot||0)+5)});select(sel)};
function drop(which){if(!window.EyeDropper){say('conta-gotas indisponível neste navegador (use Chrome ou Edge)');return}
 new EyeDropper().open().then(function(r){each(function(d){d[which]=r.sRGBHex;if(which==='bg')d.clear=false});
 select(sel)},function(){})}
$('pickbg').onclick=function(){drop('bg')};$('pickfg').onclick=function(){drop('fg')};
function currentStage(){if(sel)return sel.parentNode;var best=null,score=-1;
 document.querySelectorAll('.stage').forEach(function(st){var r=st.getBoundingClientRect();
  var v=Math.min(r.bottom,innerHeight)-Math.max(r.top,0);if(v>score){score=v;best=st}});return best}
$('ovnew').onclick=function(){var st=currentStage();if(!st)return;var path=pathOf(st);
 var ids=newIds(path),id=Date.now().toString(36);ids.push(id);put('ovnew.'+path,JSON.stringify(ids));
 var r=st.getBoundingClientRect(),mid=Math.max(0,Math.min(1,(innerHeight/2-r.top)/r.height));
 var key='ov.'+path+'#n'+id;put(key,JSON.stringify({x:30,y:100*mid,w:40,h:Math.max(1,6*r.width/r.height),text:'novo texto'}));
 ovMake(st);var o=st.querySelector('.ov[data-n="n'+id+'"]');select(o);
 o.contentEditable='true';o.focus();document.execCommand&&document.execCommand('selectAll',false,null)};
$('ovdel').onclick=function(){if(!sel){say('selecione um quadro para apagar');return}var o=sel;select(null);
 if(o.classList.contains('new')){var path=pathOf(o.parentNode);
  put('ovnew.'+path,JSON.stringify(newIds(path).filter(function(i){return 'n'+i!==o.dataset.n})));
  try{localStorage.removeItem('sbs.'+o.dataset.key)}catch(e){}o.remove()}
 else{o._d.del=true;ovApply(o);ovSave(o)}say('quadro apagado (restaurar traz de volta os originais)')};
$('ovreset').onclick=function(){
 if(!sel&&!confirm('Nenhum quadro selecionado: restaurar TODOS os quadros originais desta página e desfazer as exclusões?'))return;
 var list=sel?[sel]:Array.prototype.slice.call(document.querySelectorAll('.ov:not(.new)'));
 list.forEach(function(o){if(o.classList.contains('new')){var t=o.innerText;o._d=Object.assign({},DEF);
  ovApply(o);o.textContent=t;ovSave(o);return}
  try{localStorage.removeItem('sbs.'+o.dataset.key)}catch(e){}var st=o.parentNode;o.remove();ovMake(st)});select(null)};
document.addEventListener('pointerdown',function(e){
 if(!e.target.closest('.ov')&&!e.target.closest('.bar'))select(null)});
document.addEventListener('keydown',function(e){if(!sel||sel.isContentEditable||e.target.closest&&e.target.closest('input,select'))return;
 if(e.key==='Delete'){$('ovdel').click();e.preventDefault()}});
addEventListener('resize',function(){document.querySelectorAll('.ov').forEach(ovFont)});
document.querySelectorAll('.page img').forEach(function(i){i.addEventListener('load',function(){
 i.parentNode.querySelectorAll('.ov').forEach(ovFont)})});
function wrap(ctx,text,maxw){var out=[];text.split('\n').forEach(function(par){var line='';
 par.split(/(\s+)/).forEach(function(tok){if(!tok)return;var tryl=line+tok;
  if(ctx.measureText(tryl).width<=maxw||!line.trim()){
   if(ctx.measureText(tryl).width>maxw&&!/\s/.test(tok)){for(var i=0;i<tok.length;i++){
    if(ctx.measureText(line+tok[i]).width>maxw&&line){out.push(line);line=''}line+=tok[i]}}
   else line=tryl}
  else{out.push(line.trim());line=/\s/.test(tok)?'':tok}});out.push(line.trim())});return out}
function rrect(ctx,x,y,w,h,r){ctx.beginPath();ctx.moveTo(x+r,y);ctx.arcTo(x+w,y,x+w,y+h,r);
 ctx.arcTo(x+w,y+h,x,y+h,r);ctx.arcTo(x,y+h,x,y,r);ctx.arcTo(x,y,x+w,y,r);ctx.closePath()}
function render(st,img){var W=img.naturalWidth,H=img.naturalHeight,k=W/st.clientWidth;
 var c=document.createElement('canvas');c.width=W;c.height=H;var ctx=c.getContext('2d');
 ctx.drawImage(img,0,0);
 st.querySelectorAll('.ov').forEach(function(o){if(getComputedStyle(o).display==='none')return;
  var d=o._d,x=o.offsetLeft*k,y=o.offsetTop*k,w=o.offsetWidth*k,h=o.offsetHeight*k;
  var cs=getComputedStyle(o);ctx.save();ctx.translate(x+w/2,y+h/2);ctx.rotate((d.rot||0)*Math.PI/180);
  if(!d.clear){ctx.fillStyle=d.bg;rrect(ctx,-w/2,-h/2,w,h,8*k);ctx.fill()}
  var fpx=parseFloat(cs.fontSize)*k;ctx.font='700 '+fpx+'px '+cs.fontFamily;ctx.fillStyle=d.fg;
  ctx.textAlign='center';ctx.textBaseline='middle';
  var lines=wrap(ctx,o.innerText,w-10*k),lh=fpx*1.15,y0=-(lines.length-1)*lh/2;
  lines.forEach(function(l,i){ctx.fillText(l,0,y0+i*lh)});ctx.restore()});
 return c}
function loadImg(src){return new Promise(function(ok,bad){var i=new Image();
 i.onload=function(){ok(i)};i.onerror=bad;i.src=src})}
function readable(img){try{var c=document.createElement('canvas');c.width=c.height=1;
 var x=c.getContext('2d');x.drawImage(img,0,0,1,1);x.getImageData(0,0,1,1);return true}
 catch(e){return false}}
function outName(st){var f=pathOf(st).split('/').pop(),jpg=/\.jpe?g$/i.test(f);
 return {name:f.replace(/\.[^.]+$/,'')+'-traduzida'+(jpg?'.jpg':'.png'),
  type:jpg?'image/jpeg':'image/png'}}
function toBlob(c,type){return new Promise(function(ok){c.toBlob(ok,type,0.95)})}
function save(blob,name){var a=document.createElement('a');a.href=URL.createObjectURL(blob);
 a.download=name;a.click();setTimeout(function(){URL.revokeObjectURL(a.href)},10000)}
function askFiles(stages){return new Promise(function(ok){
 var names=stages.map(function(st){return pathOf(st).split('/').pop()});
 if(!confirm('O navegador não deixa a página ler as imagens abertas direto do disco.\n\n'+
  'Clique OK e selecione '+(names.length>1?'TODAS as imagens deste capítulo (Ctrl+A)':
  'a imagem '+names[0])+' na pasta imagens/'+pathOf(stages[0]).split('/').slice(0,-1).join('/')+
  '.\nNada é enviado para fora do computador e o original não é alterado.')){ok(null);return}
 if(!pickInput){pickInput=document.createElement('input');pickInput.type='file';
  pickInput.accept='image/*'}
 pickInput.multiple=names.length>1;pickInput.value='';
 pickInput.onchange=function(){var m={};Array.prototype.forEach.call(pickInput.files,
  function(f){m[f.name]=f});ok(m)};pickInput.click()})}
function sources(stages){var tests=stages.map(function(st){
  return loadImg(st.querySelector('img').src).then(function(i){return i},function(){return null})});
 return Promise.all(tests).then(function(imgs){
  if(imgs.every(function(i){return i&&readable(i)}))return imgs;
  return askFiles(stages).then(function(m){if(!m)return null;
   return Promise.all(stages.map(function(st,k){var f=m[pathOf(st).split('/').pop()];
    if(!f)return null;var u=URL.createObjectURL(f);
    return loadImg(u).then(function(i){var ref=st.querySelector('img');
     if(i.naturalWidth!==ref.naturalWidth&&ref.naturalWidth)return null;return i},
     function(){return null})}))})})}
function exportStages(stages,zipName){if(!stages.length)return;
 if(!body.classList.contains('overlay'))overlay(true);
 stages.forEach(function(st){ovMake(st)});select(null);say('preparando exportação…');
 sources(stages).then(function(imgs){if(!imgs)return;var files=[],skipped=0;
  var chain=Promise.resolve();
  stages.forEach(function(st,k){chain=chain.then(function(){var im=imgs[k];
   if(!im){skipped++;return}var o=outName(st);
   return toBlob(render(st,im),o.type).then(function(b){files.push({name:o.name,blob:b})})})});
  return chain.then(function(){if(!files.length){say('nenhuma imagem exportada');return}
   if(!zipName){save(files[0].blob,files[0].name);say('imagem exportada: '+files[0].name);return}
   return zip(files).then(function(z){save(z,zipName);
    say(files.length+' imagens exportadas em '+zipName+(skipped?' ('+skipped+' faltaram)':''))})})})}
var CRC=(function(){var t=[];for(var n=0;n<256;n++){var c=n;
 for(var k=0;k<8;k++)c=c&1?0xEDB88320^(c>>>1):c>>>1;t[n]=c>>>0}return t})();
function crc32(u){var c=0xFFFFFFFF;for(var i=0;i<u.length;i++)c=CRC[(c^u[i])&255]^(c>>>8);
 return (c^0xFFFFFFFF)>>>0}
function zip(files){return Promise.all(files.map(function(f){return f.blob.arrayBuffer()}))
 .then(function(bufs){var parts=[],central=[],off=0,enc=new TextEncoder();
  files.forEach(function(f,i){var data=new Uint8Array(bufs[i]),name=enc.encode(f.name),
   crc=crc32(data),h=new DataView(new ArrayBuffer(30));
   h.setUint32(0,0x04034b50,true);h.setUint16(4,20,true);h.setUint16(6,0x0800,true);
   h.setUint32(14,crc,true);h.setUint32(18,data.length,true);h.setUint32(22,data.length,true);
   h.setUint16(26,name.length,true);parts.push(h.buffer,name,data);
   var c=new DataView(new ArrayBuffer(46));c.setUint32(0,0x02014b50,true);
   c.setUint16(4,20,true);c.setUint16(6,20,true);c.setUint16(8,0x0800,true);
   c.setUint32(16,crc,true);c.setUint32(20,data.length,true);c.setUint32(24,data.length,true);
   c.setUint16(28,name.length,true);c.setUint32(42,off,true);central.push(c.buffer,name);
   off+=30+name.length+data.length});
  var size=central.reduce(function(s,b){return s+b.byteLength},0),e=new DataView(new ArrayBuffer(22));
  e.setUint32(0,0x06054b50,true);e.setUint16(8,files.length,true);e.setUint16(10,files.length,true);
  e.setUint32(12,size,true);e.setUint32(16,off,true);
  return new Blob(parts.concat(central,[e.buffer]),{type:'application/zip'})})}
$('ovexport').onclick=function(){var st=currentStage();if(st)exportStages([st])};
$('exportall').onclick=function(){
 exportStages(Array.prototype.slice.call(document.querySelectorAll('.stage')),
  document.title.split(' —')[0].replace(/[^\w\u00C0-\u017F-]+/g,'_')+'-traduzido.zip')};
document.querySelectorAll('.pexp').forEach(function(b){b.onclick=function(){
 exportStages([b.closest('.page').querySelector('.stage')])}});
var ctxbar=document.createElement('div');ctxbar.className='ctxbar';
ctxbar.innerHTML='<button data-do="ovdel" class="danger" title="apagar este balão (Delete)">🗑 apagar</button>'+
 '<button data-do="rotl" title="girar para a esquerda">⟲</button>'+
 '<button data-do="rotr" title="girar para a direita">⟳</button>'+
 '<button data-do="ovsmall" title="texto menor">a&minus;</button>'+
 '<button data-do="ovbig" title="texto maior">a+</button>'+
 '<button data-do="pickbg" title="conta-gotas: cor do balão">💧</button>'+
 '<button data-do="clear" title="sem fundo">sem fundo</button>'+
 '<button data-do="edit" title="editar o texto">✎</button>';
ctxbar.addEventListener('pointerdown',function(e){e.stopPropagation()});
ctxbar.querySelectorAll('button').forEach(function(b){b.onclick=function(e){e.stopPropagation();
 if(b.dataset.do==='edit'){if(sel){sel.contentEditable='true';sel.focus()}return}
 $(b.dataset.do).click();placeCtx()}});
function placeCtx(){if(!sel||!sel.parentNode||sel.classList.contains('gone')){ctxbar.remove();return}
 var st=sel.parentNode;st.appendChild(ctxbar);
 var top=sel.offsetTop-ctxbar.offsetHeight-6;if(top<0)top=sel.offsetTop+sel.offsetHeight+6;
 ctxbar.style.top=top+'px';
 ctxbar.style.left=Math.max(0,Math.min(st.clientWidth-ctxbar.offsetWidth,sel.offsetLeft))+'px'}
var _select=select;select=function(o){_select(o);placeCtx()};
document.addEventListener('pointerup',function(){if(sel)setTimeout(placeCtx,0)});
overlay(get('overlay','0')==='1');
mode(get('mode','both'));boxes(get('boxes','1')==='1');size(parseFloat(get('fs','15')));
})();
