"""Nexlori Arcade (nexlori://game): ein lokales Snake in den Farben des aktiven Themes, ohne Internet.

Die Seite läuft ohne eigene Webadresse, deshalb steht ``localStorage`` nicht zur Verfügung. Rekorde meldet sie über
eine Konsolenzeile an den Browser, der sie prüft und lokal speichert (siehe ``core/arcade.py``).
"""
from __future__ import annotations

import json

from .core.arcade import MESSAGE_PREFIX, MODES
from .core.themes import BUILTIN_THEMES, Theme, contrast_ratio, relative_luminance
from .start_page import logo_svg


def snake_colors(theme: Theme) -> list[str]:
    """Farbverlauf der Schlange: Akzent und Theme-Streifen, soweit sie sich vom Spielfeld abheben."""
    colors = [theme.accent, *theme.stripes]
    visible = [color for color in dict.fromkeys(colors) if contrast_ratio(color, theme.surface) >= 2.2]
    return visible or [theme.fg]


def game_page_html(theme: Theme | None = None, bests: dict[str, int] | None = None, *, motion: str = "full") -> str:
    theme = theme or BUILTIN_THEMES["dunkel"]
    config = {
        "bests": {mode: int((bests or {}).get(mode, 0)) for mode in MODES},
        "snake": snake_colors(theme),
        "fg": theme.fg, "bg": theme.bg, "board": theme.surface, "accent": theme.accent,
        "motion": motion != "off", "prefix": MESSAGE_PREFIX,
    }
    values = {
        "@BG@": theme.bg, "@FG@": theme.fg, "@SURFACE@": theme.surface, "@ACCENT@": theme.accent,
        "@SCHEME@": "light" if relative_luminance(theme.bg) >= 0.5 else "dark",
        "@LOGO@": logo_svg(theme),
        "@NOMOTION@": "" if motion != "off" else "*,*::before,*::after{animation:none!important;transition:none!important}",
        "@CONFIG@": json.dumps(config).replace("<", "\\u003c"),
    }
    page = _PAGE
    for key, value in values.items():
        page = page.replace(key, value)
    return page


_PAGE = r"""<!doctype html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Nexlori Arcade</title>
<style>
:root{color-scheme:@SCHEME@;--bg:@BG@;--fg:@FG@;--surface:@SURFACE@;--accent:@ACCENT@}
*{box-sizing:border-box}
html,body{height:100%}
body{margin:0;overflow:hidden;background:var(--bg);color:var(--fg);font:15px/1.5 'Segoe UI',sans-serif;display:flex;flex-direction:column;user-select:none}
button{font:inherit;color:inherit;border:0;background:none;cursor:pointer}
button:focus-visible,a:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
header{flex:none;display:flex;align-items:center;gap:26px;width:min(1080px,100%);margin:0 auto;padding:16px 24px 12px}
.brand{display:flex;align-items:center;gap:10px;font-size:19px;font-weight:700;letter-spacing:-.02em;margin-right:auto;color:inherit;text-decoration:none}
.brand svg{width:25px;height:25px}
.stat{text-align:right;line-height:1.15}
.stat small{display:block;font-size:12px;opacity:.65}
.stat strong{font-size:23px;font-weight:700;font-variant-numeric:tabular-nums}
.stat.bump strong{animation:bump .26s ease}
@keyframes bump{40%{transform:scale(1.22);color:var(--accent)}}
.stat strong{display:inline-block}
.tools{display:flex;gap:4px}
.icon{width:38px;height:38px;border-radius:50%;display:grid;place-items:center;transition:background .18s}
.icon:hover{background:var(--surface)}
.icon svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.9;stroke-linecap:round;stroke-linejoin:round}
main{flex:1;min-height:0;display:grid;place-items:center;padding:0 24px 24px}
#stage{position:relative;border-radius:16px;overflow:hidden;background:var(--surface)}
canvas{display:block;width:100%;height:100%;touch-action:none}
#combo{position:absolute;top:14px;left:50%;transform:translateX(-50%);padding:3px 13px;border-radius:14px;background:var(--accent);color:var(--bg);font-weight:700;font-size:14px;opacity:0;transition:opacity .2s}
#combo.on{opacity:1}
.layer{position:absolute;inset:0;display:none;place-items:center;text-align:center;padding:18px;overflow:auto;background:color-mix(in srgb,var(--surface) 86%,transparent)}
.layer.on{display:grid;animation:fade .22s ease}
@keyframes fade{from{opacity:0}}
.layer.on .box{animation:rise .32s cubic-bezier(.2,.8,.2,1)}
@keyframes rise{from{transform:translateY(12px)}}
.box{width:min(560px,100%)}
h1,h2{margin:0;font-size:34px;font-weight:700;letter-spacing:-.03em;line-height:1.15}
.box p{margin:8px 0 0;opacity:.78}
.modes{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin:22px 0}
.mode{padding:14px 10px;border-radius:12px;background:var(--bg);box-shadow:inset 0 0 0 1px transparent;transition:box-shadow .16s}
.mode b,.mode span,.mode em{display:block}
.mode b{font-size:16px}
.mode span{font-size:13px;opacity:.72;line-height:1.35;margin-top:3px}
.mode em{font-style:normal;font-size:13px;margin-top:9px;color:var(--accent);font-weight:600}
.mode:hover{box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--fg) 30%,transparent)}
.mode[aria-pressed=true]{box-shadow:inset 0 0 0 2px var(--accent)}
.main{min-width:170px;padding:12px 26px;border-radius:24px;background:var(--accent);color:var(--bg);font-weight:700;font-size:16px;transition:filter .16s,transform .16s}
.main:hover{filter:brightness(1.1)}.main:active{transform:scale(.97)}
.ghost{padding:12px 20px;border-radius:24px;font-weight:600}
.ghost:hover{background:var(--bg)}
.keys{font-size:13px}
.result{font-size:64px;font-weight:700;line-height:1.1;letter-spacing:-.04em;font-variant-numeric:tabular-nums;margin-top:6px}
#newbest{color:var(--accent);font-weight:700;opacity:1}
.actions{margin-top:22px;display:flex;justify-content:center;gap:8px;flex-wrap:wrap}
@media(max-width:600px){header{gap:14px;padding:12px}main{padding:0 12px 12px}.modes{grid-template-columns:1fr;margin:14px 0}.brand span{display:none}h1,h2{font-size:26px}}
@media(max-height:560px){.box p.keys{display:none}.modes{margin:12px 0}}
@NOMOTION@
</style></head><body>
<header>
<a class="brand" href="nexlori://browser/home" title="Zur Startseite">@LOGO@<span>Arcade</span></a>
<div class="stat" id="scoreBox"><small>Punkte</small><strong id="score">0</strong></div>
<div class="stat"><small>Rekord</small><strong id="best">0</strong></div>
<div class="tools">
<button class="icon" id="sound" aria-pressed="false" title="Ton einschalten" aria-label="Ton"><svg viewBox="0 0 24 24"><path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5z"/><path id="waves" d="m16 9.5 5 5m0-5-5 5"/></svg></button>
<button class="icon" id="pause" title="Pause (Leertaste)" aria-label="Pause"><svg viewBox="0 0 24 24"><path d="M9 6v12M15 6v12"/></svg></button>
</div></header>
<main><div id="stage"><canvas id="board" aria-label="Spielfeld von Snake"></canvas><div id="combo"></div>
<section class="layer on" id="menu"><div class="box"><h1>Snake</h1><p>Friss, wachse und beiß dir nicht in den Schwanz.</p>
<div class="modes" id="modes">
<button class="mode" data-mode="classic"><b>Klassisch</b><span>Mit Wänden, wird langsam schneller</span><em></em></button>
<button class="mode" data-mode="endless"><b>Endlos</b><span>Durch den Rand auf die andere Seite</span><em></em></button>
<button class="mode" data-mode="turbo"><b>Turbo</b><span>Von Anfang an schnell, doppelte Punkte</span><em></em></button></div>
<button class="main" id="start">Spielen</button>
<p class="keys">Pfeiltasten oder WASD zum Steuern, Leertaste für Pause. Auf dem Touchscreen wischen.</p></div></section>
<section class="layer" id="paused"><div class="box"><h2>Pause</h2><div class="actions"><button class="main" id="resume">Weiterspielen</button><button class="ghost" id="quit">Zum Menü</button></div></div></section>
<section class="layer" id="over"><div class="box"><h2 id="reason">Runde vorbei</h2><div class="result" id="final">0</div><p id="newbest">Neuer Rekord!</p><p id="summary"></p>
<div class="actions"><button class="main" id="again">Noch eine Runde</button><button class="ghost" id="tomenu">Zum Menü</button></div></div></section>
</div></main>
<script>
(()=>{'use strict';
const C=@CONFIG@, $=id=>document.getElementById(id);
const COLS=26, ROWS=16, stage=$('stage'), canvas=$('board'), ctx=canvas.getContext('2d');
const MODES={classic:{start:135,min:75,walls:true,factor:1},endless:{start:125,min:95,walls:false,factor:1},turbo:{start:88,min:56,walls:true,factor:2}};
const GOLD='#F5B700', GOLD_MS=6500, COMBO_MS=3200;
let mode='classic', state='menu', snake, tail, dir, queue, food, gold, score, eaten, combo, maxCombo, lastEat, acc, last=0, shake=0, sparks=[], pops=[], cell=20, sound=false, audio=null;

function fit(){
 const box=stage.parentElement, css=getComputedStyle(box);
 const w=box.clientWidth-parseFloat(css.paddingLeft)-parseFloat(css.paddingRight), h=box.clientHeight-parseFloat(css.paddingBottom);
 cell=Math.max(8,Math.floor(Math.min(w/COLS,h/ROWS,44)));
 stage.style.width=cell*COLS+'px'; stage.style.height=cell*ROWS+'px';
 const dpr=window.devicePixelRatio||1; canvas.width=Math.round(cell*COLS*dpr); canvas.height=Math.round(cell*ROWS*dpr);
 ctx.setTransform(dpr,0,0,dpr,0,0); draw(1);
}
const free=()=>{const list=[];for(let x=0;x<COLS;x++)for(let y=0;y<ROWS;y++)
 if(!snake.some(s=>s.x===x&&s.y===y)&&!(food&&food.x===x&&food.y===y)&&!(gold&&gold.x===x&&gold.y===y))list.push({x,y});
 return list.length?list[Math.floor(Math.random()*list.length)]:null};
function reset(){
 const y=ROWS>>1; snake=[];for(let i=0;i<4;i++)snake.push({x:8-i,y}); tail={x:4,y};
 dir={x:1,y:0};queue=[];food=null;gold=null;food=free();score=0;eaten=0;combo=1;maxCombo=1;lastEat=-1e9;acc=0;sparks=[];pops=[];shake=0;
 $('score').textContent='0'; showCombo();
}
function show(id){for(const l of ['menu','paused','over'])$(l).classList.toggle('on',l===id)}
function records(){document.querySelectorAll('.mode').forEach(b=>{b.setAttribute('aria-pressed',b.dataset.mode===mode);
 const r=C.bests[b.dataset.mode];b.querySelector('em').textContent=r?'Rekord '+r:'Noch kein Rekord'});$('best').textContent=C.bests[mode]}
function menu(){state='menu';reset();records();show('menu');$('start').focus({preventScroll:true})}
function start(){reset();records();state='play';show(null);last=performance.now();document.activeElement&&document.activeElement.blur()}
function pause(){if(state!=='play')return;state='pause';show('paused');$('resume').focus({preventScroll:true})}
function resume(){if(state!=='pause')return;state='play';show(null);last=performance.now()}
const speed=()=>{const m=MODES[mode];return Math.max(m.min,m.start-Math.floor(eaten/4)*4)};
function turn(x,y){
 if(state==='menu'||state==='over')return;
 if(state==='pause')resume();
 const from=queue.length?queue[queue.length-1]:dir;
 if((x===from.x&&y===from.y)||(x===-from.x&&y===-from.y)||queue.length>=2)return;
 queue.push({x,y});
}
function step(now){
 if(queue.length)dir=queue.shift();
 const head={x:snake[0].x+dir.x,y:snake[0].y+dir.y}, m=MODES[mode];
 if(head.x<0||head.y<0||head.x>=COLS||head.y>=ROWS){
  if(m.walls)return end('Gegen die Wand');
  head.x=(head.x+COLS)%COLS;head.y=(head.y+ROWS)%ROWS;
 }
 const onFood=food&&head.x===food.x&&head.y===food.y, onGold=gold&&head.x===gold.x&&head.y===gold.y, grows=onFood||onGold;
 const body=grows?snake:snake.slice(0,-1);
 if(body.some(s=>s.x===head.x&&s.y===head.y))return end('Selbst gebissen');
 snake.unshift(head); tail=grows?snake[snake.length-1]:snake.pop();
 if(grows){
  combo=now-lastEat<COMBO_MS?Math.min(5,combo+1):1;maxCombo=Math.max(maxCombo,combo);lastEat=now;
  const points=(onGold?50:10)*combo*m.factor;score+=points;eaten++;
  burst(head,onGold?GOLD:C.accent,'+'+points);beep(onGold?880:440+combo*60,.09);
  if(onGold)gold=null;else{food=null;food=free();if(eaten%5===0&&!gold){const p=free();if(p)gold={...p,left:GOLD_MS}}}
  $('score').textContent=score;const b=$('scoreBox');b.classList.remove('bump');void b.offsetWidth;b.classList.add('bump');
  if(!food&&!gold)return end('Spielfeld voll, stark!');
 }
}
function end(reason){
 state='over';acc=0;tail=snake[snake.length-1];shake=C.motion?1:0;beep(130,.32);burst(snake[0],C.fg,'');
 const record=score>C.bests[mode];
 if(record){C.bests[mode]=score;console.log(C.prefix+JSON.stringify({mode,score}))}
 records();$('reason').textContent=reason;$('final').textContent=score;$('newbest').style.display=record?'':'none';
 $('summary').textContent='Länge '+snake.length+(maxCombo>1?', beste Kombo ×'+maxCombo:'');
 setTimeout(()=>{if(state==='over'){show('over');$('again').focus({preventScroll:true})}},C.motion?520:0);
}
function showCombo(){const on=combo>1&&state==='play';$('combo').classList.toggle('on',on);if(on)$('combo').textContent='Kombo ×'+combo}
function burst(at,color,text){
 if(!C.motion)return;
 for(let i=0;i<16;i++){const a=Math.random()*6.283,v=1.5+Math.random()*4.5;sparks.push({x:at.x+.5,y:at.y+.5,vx:Math.cos(a)*v,vy:Math.sin(a)*v,life:1,color})}
 if(text)pops.push({x:at.x+.5,y:at.y,life:1,text});
}
function beep(freq,time){
 if(!sound)return;
 try{audio=audio||new AudioContext();const o=audio.createOscillator(),g=audio.createGain(),t=audio.currentTime;
 o.type='triangle';o.frequency.value=freq;g.gain.setValueAtTime(.09,t);g.gain.exponentialRampToValueAtTime(.0001,t+time);o.connect(g).connect(audio.destination);o.start(t);o.stop(t+time)}catch(_){}
}
const PARTS=5; // Teilstücke pro Feld für einen weichen Farbverlauf
const wrap=(d,n)=>d>1?d-n:d<-1?d+n:d;
function disc(x,y,r,color){ctx.fillStyle=color;ctx.beginPath();ctx.arc(x*cell,y*cell,r*cell,0,6.2832);ctx.fill()}
function drawSnake(t){
 const pts=[tail,...snake.slice().reverse()], n=pts.length, colors=C.snake;
 ctx.lineCap='round';
 // Vom Schwanz zum Kopf; das erste und letzte Teilstück bewegt sich zwischen zwei Feldern.
 for(let i=0;i<n-1;i++){
  const a=pts[i], dx=wrap(pts[i+1].x-a.x,COLS), dy=wrap(pts[i+1].y-a.y,ROWS), from=i===0?t:0, to=i===n-2?t:1;
  const jump=Math.abs(pts[i+1].x-a.x)>1||Math.abs(pts[i+1].y-a.y)>1;
  for(let part=0;part<PARTS;part++){
   const p=from+(to-from)*part/PARTS, q=from+(to-from)*(part+1)/PARTS;
   const place=Math.min(1,Math.max(0,(n-1-i-q)/Math.max(1,n-2))), at=place*(colors.length-1), k=Math.min(colors.length-2,Math.floor(at));
   ctx.strokeStyle=colors.length>1?mix(colors[k],colors[k+1],at-k):colors[0];
   ctx.lineWidth=cell*(.78-.26*place*place);
   for(const o of jump?[a,{x:pts[i+1].x-dx,y:pts[i+1].y-dy}]:[a]){
    ctx.beginPath();ctx.moveTo((o.x+.5+dx*p)*cell,(o.y+.5+dy*p)*cell);ctx.lineTo((o.x+.5+dx*q)*cell,(o.y+.5+dy*q)*cell);ctx.stroke()}
  }
 }
 const neck=pts[n-2], hx=wrap(snake[0].x-neck.x,COLS), hy=wrap(snake[0].y-neck.y,ROWS), x=snake[0].x+.5-hx*(1-t), y=snake[0].y+.5-hy*(1-t);
 disc(x,y,.46,colors[0]);
 for(const s of [-1,1]){const ex=x+dir.x*.13-dir.y*.19*s, ey=y+dir.y*.13+dir.x*.19*s;disc(ex,ey,.125,'#fff');
  if(state==='over'){disc(ex,ey,.05,'#111')}else disc(ex+dir.x*.045,ey+dir.y*.045,.066,'#111')}
}
function mix(a,b,t){const v=c=>[1,3,5].map(i=>parseInt(c.slice(i,i+2),16)),p=v(a),q=v(b);return 'rgb('+p.map((n,i)=>Math.round(n+(q[i]-n)*t)).join(',')+')'}
function apple(p,color,now,ring){
 const beat=C.motion?1+Math.sin(now/260)*.05:1, x=p.x+.5, y=p.y+.54;
 disc(x,y,.33*beat,color);ctx.globalAlpha=.45;disc(x-.11,y-.12,.075,'#fff');ctx.globalAlpha=1;
 ctx.strokeStyle='#3E9B4F';ctx.lineWidth=cell*.09;ctx.lineCap='round';ctx.beginPath();ctx.moveTo(x*cell,(y-.3)*cell);ctx.quadraticCurveTo((x+.05)*cell,(y-.46)*cell,(x+.2)*cell,(y-.46)*cell);ctx.stroke();
 if(ring!=null){ctx.strokeStyle=color;ctx.lineWidth=cell*.08;ctx.beginPath();ctx.arc(x*cell,(p.y+.5)*cell,cell*.58,-1.5708,-1.5708+6.2832*ring);ctx.stroke()}
}
function draw(t,now=0){
 if(!snake)return;
 ctx.save();ctx.fillStyle=C.board;ctx.fillRect(0,0,cell*COLS,cell*ROWS);
 if(shake>0)ctx.translate(Math.sin(now/18)*shake*cell*.18,Math.cos(now/15)*shake*cell*.12);
 ctx.fillStyle=C.fg;ctx.globalAlpha=.028;for(let x=0;x<COLS;x++)for(let y=x%2;y<ROWS;y+=2)ctx.fillRect(x*cell,y*cell,cell,cell);ctx.globalAlpha=1;
 if(state==='menu'){ctx.restore();return}
 if(food)apple(food,'#E5484D',now);
 if(gold)apple(gold,GOLD,now,gold.left/GOLD_MS);
 drawSnake(C.motion?t:1);
 for(const s of sparks){ctx.globalAlpha=s.life;disc(s.x,s.y,.09*s.life+.02,s.color)}
 ctx.textAlign='center';ctx.font='700 '+Math.round(cell*.72)+'px "Segoe UI",sans-serif';ctx.fillStyle=C.fg;
 for(const p of pops){ctx.globalAlpha=Math.min(1,p.life*1.6);ctx.fillText(p.text,Math.min(COLS-1.2,Math.max(1.2,p.x))*cell,Math.max(.9,p.y-(1-p.life)*1.3)*cell)}
 ctx.globalAlpha=1;ctx.restore();
}
function frame(now){
 requestAnimationFrame(frame);
 const dt=Math.min(120,now-last);last=now;
 if(state==='play'){
  acc+=dt;if(gold&&(gold.left-=dt)<=0)gold=null;
  let guard=0;while(state==='play'&&acc>=speed()&&guard++<3){acc-=speed();step(now)}
  if(combo>1&&now-lastEat>COMBO_MS)combo=1;
  showCombo();
 }else if(state==='menu'||state==='pause'){if(!sparks.length&&!pops.length)return}
 const s=dt/1000;shake=Math.max(0,shake-s*2.4);
 sparks=sparks.filter(p=>{p.x+=p.vx*s;p.y+=p.vy*s;p.vx*=.94;p.vy*=.94;return(p.life-=s*1.9)>0});
 pops=pops.filter(p=>(p.life-=s*1.3)>0);
 draw(state==='play'?Math.min(1,acc/speed()):1,now);
}
const KEYS={ArrowUp:[0,-1],KeyW:[0,-1],ArrowDown:[0,1],KeyS:[0,1],ArrowLeft:[-1,0],KeyA:[-1,0],ArrowRight:[1,0],KeyD:[1,0]}, ORDER=['classic','endless','turbo'];
document.addEventListener('keydown',e=>{
 if(e.ctrlKey||e.altKey||e.metaKey)return;
 const d=KEYS[e.code];
 if(d){e.preventDefault();
  if(state==='menu'&&d[0]&&!e.repeat){mode=ORDER[(ORDER.indexOf(mode)+d[0]+3)%3];records()}else if(!e.repeat)turn(...d)}
 else if(e.code==='Space'||e.code==='Escape'||e.code==='KeyP'){
  if(state==='play'){e.preventDefault();pause()}else if(state==='pause'){e.preventDefault();e.code==='Escape'?menu():resume()}
  else if(state==='over'&&!$('over').classList.contains('on'))e.preventDefault()}
});
document.querySelectorAll('.mode').forEach(b=>b.addEventListener('click',()=>{mode=b.dataset.mode;records()}));
$('start').onclick=start;$('again').onclick=start;$('resume').onclick=resume;$('quit').onclick=menu;$('tomenu').onclick=menu;
$('pause').onclick=e=>{e.currentTarget.blur();state==='pause'?resume():pause()};
$('sound').onclick=e=>{sound=!sound;const b=e.currentTarget;b.setAttribute('aria-pressed',sound);b.title=sound?'Ton ausschalten':'Ton einschalten';
 $('waves').setAttribute('d',sound?'M15.5 9a4 4 0 0 1 0 6M18 6.5a8 8 0 0 1 0 11':'m16 9.5 5 5m0-5-5 5');b.blur();beep(660,.1)};
let touch=null;canvas.addEventListener('pointerdown',e=>{touch=[e.clientX,e.clientY]});
canvas.addEventListener('pointermove',e=>{if(!touch)return;const x=e.clientX-touch[0],y=e.clientY-touch[1];if(Math.max(Math.abs(x),Math.abs(y))<22)return;
 Math.abs(x)>Math.abs(y)?turn(Math.sign(x),0):turn(0,Math.sign(y));touch=[e.clientX,e.clientY]});
window.addEventListener('pointerup',()=>touch=null);
document.addEventListener('visibilitychange',()=>{if(document.hidden)pause()});window.addEventListener('blur',pause);
window.addEventListener('resize',fit);
window.nexloriArcade={get state(){return state},get score(){return score},get mode(){return mode},get snake(){return snake},get food(){return food}};
menu();fit();requestAnimationFrame(frame);
})();
</script></body></html>"""
