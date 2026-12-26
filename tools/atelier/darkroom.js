// Optional local Cycles connection installed only by the desktop launcher.
// The portable HTML never opens a port, polls a server or needs a network.
if(typeof window.atelierCapture==='function'){
    const open=$('#shoot'),panel=$('#capture'),go=$('#captureNow'),settings=$('#resolution');
    const lastPrint=$('#lastPrint'),status=$('#renderProgress');
    let ready=null,busy=false,unread=false,framing=null,preparing=false;
    open.hidden=false;
    open.title='按当前机位和车漆拍摄成片';
    document.body.classList.add('hasCamera');
    const cameraSeries=circuit?'track':'studio';
    function frame(){
        const aspect=canvas.width/canvas.height;
        return {series:cameraSeries,team:grid[idx].id,colour:col,gloss:Math.round(finish*100),recipe,mode,
            view,yaw,pitch,centre:[cx,cy,cz],span:span(aspect),aspect,...(inspecting?{lamp:lampPosition}:{})};
    }
    function dimensions(){
        const edge=Number(settings.value),a=framing.aspect;
        $('#outputSize').textContent=Math.round(edge*Math.min(1,a))+' × '+Math.round(edge*Math.min(1,1/a))+' px';
    }
    function refreshCamera(){
        const text=busy?'拍摄中':unread?'查看成片':'光追拍摄';
        open.querySelector('span').textContent=text;
        open.setAttribute('aria-label',text);
        open.title=text;
        open.setAttribute('aria-busy',String(busy));
        go.disabled=busy||preparing||!framing||!$('#cameraFrame').hasAttribute('src');
        settings.disabled=busy;
        $('#autoTrace').disabled=busy;
        lastPrint.hidden=!ready;
        panel.classList.toggle('exposing',busy);
    }
    function proof(side){
        if(!ready)return;
        const preview=side===0;
        active('#proofViews',side);
        $('#printName').textContent=ready.name;
        $('#printFinish').textContent=preview?'拍摄时的实时画面 · 可放大后切换比较':
            '已保存 PNG、GLB 和 Blender 工程 · '+(circuit?'Track / Renders / ':'Renders / ')+ready.directory;
        still.alt=ready.name+(preview?' · 实时预览':' · 光追成片');
        still.classList.toggle('preview',preview);
        still.classList.toggle('night',ready.night);
        still.src=preview?ready.preview:'data:image/png;base64,'+ready.png;
    }
    document.querySelectorAll('#proofViews button').forEach((button,i)=>button.onclick=()=>proof(i));
    function develop(){
        if(!ready)return;
        unread=false;refreshCamera();
        panel.close();
        gallery.classList.add('developed');
        magnification=1;tx=ty=0;held.clear();shot=-1;
        still.style.transform='';
        still.onload=positionStill;
        gallery.showModal();
        proof(1);
    }
    function progress(message){
        status.textContent=message;
        open.title=message||open.getAttribute('aria-label');
    }
    window.addEventListener('atelierProgress',e=>progress(e.detail));
    settings.onchange=dimensions;
    function takePreview(snapshot){
        // Keep the very frame the user chose. A second supersampled draw
        // and synchronous PNG readback used to block the camera dialog.
        const photo=$('#cameraFrame');
        photo.removeAttribute('src');
        const finish=src=>{
            if(snapshot!==framing)return;
            preparing=false;
            if(src)photo.src=src;
            progress(src?'':'预览未能读取，请关闭拍摄窗口后再试。');
            refreshCamera();
        };
        canvas.toBlob(blob=>{
            if(snapshot!==framing)return;
            if(!blob)return finish(null);
            const reader=new FileReader();
            reader.onload=()=>finish(reader.result);
            reader.onerror=()=>finish(null);
            reader.readAsDataURL(blob);
        },'image/png');
    }
    __VIEW__
    open.onclick=()=>{
        stop();
        if(unread)return develop();
        if(!busy){
            preparing=true;
            framing=frame();
            $('#cameraFrame').classList.toggle('night',document.body.classList.contains('dark'));
            const name=grid[idx].code+'　'+materials[framing.recipe]+'　#'+col.toUpperCase()+'　'+framing.gloss+'%'
                +(framing.lamp===undefined?'':'　检漆灯 '+(framing.lamp>0?'+':'')+framing.lamp.toFixed(2)+' m');
            $('#shotLabel').textContent=name;
            progress('正在读取当前画面…');
            dimensions();
        }
        refreshCamera();
        panel.showModal();
        if(!busy)takePreview(framing);
    };
    lastPrint.onclick=develop;
    $('#closeCapture').onclick=()=>panel.close();
    go.onclick=async()=>{
        if(busy||preparing||!framing||!$('#cameraFrame').hasAttribute('src'))return;
        busy=true;refreshCamera();
        const name=$('#shotLabel').textContent;
        const preview=$('#cameraFrame').src,night=$('#cameraFrame').classList.contains('night');
        progress('正在生成车身涂装…');
        try{
            const result=await window.atelierCapture({...framing,edge:Number(settings.value)});
            if((result.series??'studio')!==cameraSeries||(result.team!==undefined&&result.team!==framing.team))
                throw Error('Wrong camera result');
            ready={name,preview,night,...result};unread=true;
            if(panel.open)develop();
        }catch(error){
            console.error(error);
            progress('拍摄未完成，请检查本机渲染环境和可用磁盘空间。');
            if(!panel.open)panel.showModal();
        }finally{
            busy=false;refreshCamera();stationary?.();
        }
    };
    gallery.addEventListener('close',()=>{
        gallery.classList.remove('developed');
        still.classList.remove('night','preview');
    });
}
