// Embedded into the standalone viewer. Original colours only. Viewing a still
// does not reset framing or any team's saved paint.
const portraits=JSON.parse($('#printData').textContent);
$('#printData').remove();
const gallery=$('#gallery'),table=$('#lightTable'),still=$('#still');
const held=new Map();
let magnification=1,tx=0,ty=0,shot=0;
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
function showPhoto(i){
    stop();
    const car=grid[idx];
    if(!portraits[car.id])return;
    if(!gallery.open)gallery.showModal();
    shot=(i+3)%3;
    const name=car.team+'  '+car.code;
    $('#printName').textContent=name;
    $('#printFinish').textContent='原漆光追样片 · '+car.special;
    still.alt=name+' · '+$('#printAngles').children[shot].textContent;
    still.onload=positionStill;
    still.src='data:image/jpeg;base64,'+portraits[car.id][shot];
    magnification=1;tx=ty=0;held.clear();
    still.style.transform='';
    active('#printAngles',shot);
}
$('#prints').onclick=()=>showPhoto(view===4?2:view===5?1:0);
$('#closePrint').onclick=()=>gallery.close();
gallery.onclose=()=>{still.removeAttribute('src');held.clear()};
document.querySelectorAll('#printAngles button').forEach((b,i)=>b.onclick=()=>showPhoto(i));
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
    if(e.key==='ArrowRight')showPhoto(shot+1);
    if(e.key==='ArrowLeft')showPhoto(shot-1);
    if(e.key==='+'||e.key==='=')zoomStill(magnification*1.4);
    if(e.key==='-')zoomStill(magnification/1.4);
};
window.addEventListener('resize',()=>{if(gallery.open)positionStill()});
