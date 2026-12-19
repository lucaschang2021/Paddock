// Embedded into the standalone viewer. The two sets share one loupe. Viewing a still
// does not reset framing or any team's saved paint.
const gallery=$('#gallery'),table=$('#lightTable'),still=$('#still');
const held=new Map();
let magnification=1,tx=0,ty=0,shot=0;
let paintStudy=false,lastAngle=0,lastPaint=0;
const angles=Array.from($('#printAngles').children,b=>b.textContent);
function positionStill(){
    if(!still.naturalWidth)return;
    const w=table.clientWidth,h=table.clientHeight;
    const scale=Math.min(w/still.naturalWidth,h/still.naturalHeight)*magnification;
    const maxX=Math.max(0,(still.naturalWidth*scale-w)/2);
    const maxY=Math.max(0,(still.naturalHeight*scale-h)/2);
    tx=Math.max(-maxX,Math.min(maxX,tx));ty=Math.max(-maxY,Math.min(maxY,ty));
    still.style.transform='translate('+tx+'px,'+ty+'px) scale('+magnification+')';
    table.classList.toggle('enlarged',magnification>1);
    $('#magnify').setAttribute('aria-label',magnification>1?'适合窗口':'放大样片');
    $('#magnify path').setAttribute('d','M15 15l6 6M7 10h6'+(magnification>1?'':'M10 7v6'));
}
function showPhoto(i,paints=false){
    if(canvas.dataset.ready)stop();
    const car=grid[idx];
    if(!portraits[car.id])return;
    const available=portraits[car.id].length===7;
    const preserve=gallery.open&&paintStudy&&paints;
    if(!gallery.open){
        lastAngle=view===4?2:view===5?1:view===11?3:0;
        lastPaint=Math.max(0,currentMix(car));
        gallery.showModal();
    }
    paintStudy=paints&&available;
    const labels=paintStudy?car.mixes.map(m=>m.name):angles.slice(0,portraits[car.id].length);
    const count=labels.length;
    $('#paintPhotos').hidden=!available;
    $('#paintPhotos').textContent=paintStudy?'原漆样片':'车队特调';
    $('#printAngles').setAttribute('aria-label',paintStudy?'车队特调':'样片视角');
    Array.from($('#printAngles').children).forEach((button,index)=>{
        button.hidden=index>=count;
        button.textContent=labels[index]||'';
    });
    shot=(i+count)%count;
    if(paintStudy)lastPaint=shot;else lastAngle=shot;
    const name=car.team+'  '+car.code;
    $('#printName').textContent=name;
    const mix=car.mixes[shot];
    $('#printFinish').textContent=paintStudy?
        '赛季涂装 · '+materials[mix.recipe]+' '+mix.gloss+'% · #'+mix.color.toUpperCase():
        '原漆光追样片 · '+(shot===3?car.signature:car.special);
    const movie=$('#playMotion');
    if(movie)movie.hidden=car.id!=='mercedes';
    still.alt=name+' · '+$('#printAngles').children[shot].textContent;
    still.onload=positionStill;
    still.src='data:image/jpeg;base64,'+portraits[car.id][shot+(paintStudy?4:0)];
    if(!preserve){
        magnification=1;tx=ty=0;
        still.style.transform='';
    }
    held.clear();
    active('#printAngles',shot);
}
$('#prints').onclick=()=>{
    const car=grid[idx],mix=mode? -1:currentMix(car);
    if(mix>=0&&portraits[car.id].length===7)showPhoto(mix,true);
    else showPhoto(view===4?2:view===5?1:view===11?3:0);
};
$('#paintPhotos').onclick=()=>showPhoto(paintStudy?lastAngle:lastPaint,!paintStudy);
$('#closePrint').onclick=()=>gallery.close();
gallery.onclose=()=>{still.removeAttribute('src');held.clear()};
document.querySelectorAll('#printAngles button').forEach((b,i)=>b.onclick=()=>showPhoto(i,paintStudy));
function zoomStill(scale,e){
    const rect=table.getBoundingClientRect();
    const x=e?e.clientX-rect.left-rect.width/2:0,y=e?e.clientY-rect.top-rect.height/2:0;
    const next=Math.min(7,Math.max(1,scale));
    tx=x+(tx-x)*next/magnification;ty=y+(ty-y)*next/magnification;
    magnification=next;positionStill();
}
$('#magnify').onclick=()=>zoomStill(magnification>1?1:2.8);
table.ondblclick=e=>zoomStill(magnification>1?1:2.8,e);
table.onwheel=e=>{e.preventDefault();zoomStill(magnification*Math.exp(-e.deltaY*.0018),e)};
table.onpointerdown=e=>{table.setPointerCapture(e.pointerId);held.set(e.pointerId,e)};
table.onpointerup=table.onpointercancel=e=>held.delete(e.pointerId);
table.onpointermove=e=>{
    const prev=held.get(e.pointerId);
    if(!prev)return;
    held.set(e.pointerId,e);
    if(held.size===1){tx+=e.clientX-prev.clientX;ty+=e.clientY-prev.clientY;positionStill()}
    else if(held.size===2){
        const other=Array.from(held.values()).find(p=>p.pointerId!==e.pointerId);
        const gap=p=>Math.hypot(other.clientX-p.clientX,other.clientY-p.clientY);
        zoomStill(magnification*gap(e)/Math.max(1,gap(prev)),{
            clientX:(e.clientX+other.clientX)/2,clientY:(e.clientY+other.clientY)/2
        });
    }
};
gallery.onkeydown=e=>{
    if(shot>=0&&e.key==='ArrowRight')showPhoto(shot+1,paintStudy);
    if(shot>=0&&e.key==='ArrowLeft')showPhoto(shot-1,paintStudy);
    if(e.key==='+'||e.key==='=')zoomStill(magnification*1.4);
    if(e.key==='-')zoomStill(magnification/1.4);
};
window.addEventListener('resize',()=>{if(gallery.open)positionStill()});
