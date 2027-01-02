// Embedded into the standalone viewer. The two sets share one loupe. Viewing a still
// does not reset framing or any team's saved paint.
const gallery=$('#gallery'),table=$('#lightTable'),still=$('#still');
const registeredAlbum=$('#albumLink')?.getAttribute('href')==='Forebody/Photos.html';
const held=new Map();
let magnification=1,tx=0,ty=0,shot=0;
let paintStudy=false,lastAngle=0,lastPaint=0;
const angles=Array.from($('#printAngles').children,b=>b.textContent);
// Photographs record a specific build, independently of the current 3D selection.
function photoBody(car,key){
    if(!circuit)return '';
    if(car.id==='audi')return key==='angle'||key==='survey'?' · 巴林侧箱':' · 原版侧箱';
    if(car.id==='aston_martin')return key==='survey'?' · 巴林弧形百叶':' · 原版百叶';
    return '';
}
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
    const available=portraits[car.id].length===mixStart+3;
    const preserve=gallery.open&&paintStudy&&paints;
    if(!gallery.open){
        lastAngle=printAngle();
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
        (circuit?'车队特调 · ':'赛季涂装 · ')+materials[mix.recipe]+' '+mix.gloss+'% · #'+mix.color.toUpperCase():
        (circuit?(shot===5?'赛道光追 · ':'赛道涂装 · '):'原漆光追样片 · ')+(shot===3?car.signature:car.special);
    const body=photoBody(car,paintStudy?null:printKeys[shot]);
    if(body)$('#printFinish').textContent+=body;
    const book=$('#albumLink');
    if(book&&registeredAlbum){
        const code=car.code.replaceAll(' ','-');
        const view=paintStudy?'mix'+(shot+1):printKeys[shot];
        book.href='Forebody/Photos.html#'+code+'/'+view;
    }else if(book){
        const survey=!paintStudy&&printKeys[shot]==='survey';
        book.textContent=survey?'看复审':'摄影册';
        book.href=survey?'Track/Review.html#'+car.id+'/survey':
                          'Track/Track.html#'+car.id+'/'+(paintStudy?'mix'+(shot+1):printKeys[shot]);
    }
    const movie=$('#playMotion');
    if(movie){
        const key='sweep-'+car.code.replaceAll(' ','-');
        const rail=!paintStudy&&(circuit||shot===3||car.id!=='mercedes')&&document.getElementById(key);
        movie.hidden=!rail&&(circuit||car.id!=='mercedes');
        movie.dataset.light=rail?key:'';
        movie.dataset.name=name;
        movie.title=rail?'检漆短片':'光追短片';
        movie.setAttribute('aria-label',movie.title);
    }
    still.alt=name+' · '+$('#printAngles').children[shot].textContent+body;
    still.onload=positionStill;
    still.src='data:image/jpeg;base64,'+portraits[car.id][shot+(paintStudy?mixStart:0)];
    if(!preserve){
        magnification=1;tx=ty=0;
        still.style.transform='';
    }
    held.clear();
    active('#printAngles',shot);
}
$('#prints').onclick=()=>{
    const car=grid[idx],mix=mode? -1:currentMix(car);
    if(mix>=0&&portraits[car.id].length===mixStart+3)showPhoto(mix,true);
    else showPhoto(printAngle());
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
