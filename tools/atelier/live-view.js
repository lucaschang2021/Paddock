// Optional desktop mode. Reuse a result only while the complete physical
// job is unchanged. A stale, in-flight render must never cover a new view.
if(typeof window.atelierWindow==='function'){
    const toggle=$('#autoTrace'),leave=$('#traceStop'),label=leave.querySelector('span');
    const picture=document.createElement('img');
    picture.id='tracePicture';picture.alt='当前车漆与机位的 Cycles 光追预览';
    picture.hidden=true;picture.draggable=false;
    canvas.after(picture);
    toggle.hidden=false;
    let enabled=false,working=false,last='',requested='',epoch=0,timer;
    const setStatus=s=>{if(label.textContent!==s)label.textContent=s};
    const show=visible=>{
        picture.hidden=!visible;
        document.body.classList.toggle('traced',visible);
    };
    const idle=()=>enabled&&!busy&&!spin&&!document.hidden&&!pointers.size&&!document.querySelector('dialog[open]');
    const key=()=>JSON.stringify(frame());
    const failed=()=>{
        setStatus('光追未完成');
        leave.title='光追未完成，可切换机位重试或点此退出';
    };
    async function run(snapshot,ticket){
        if(ticket!==epoch||!idle()||key()!==snapshot||working)return;
        working=true;requested=snapshot;
        setStatus('正在追踪光线');
        try{
            const info=await window.atelierWindow(JSON.parse(snapshot));
            if(ticket!==epoch||!info||!idle()||key()!==snapshot)return;
            if((info.series??'studio')!==cameraSeries||(info.team!==undefined&&info.team!==grid[idx].id))
                throw Error('Wrong viewport result');
            const completed=new Image();
            completed.src='data:image/jpeg;base64,'+info.jpeg;
            await completed.decode();
            if(ticket!==epoch||!idle()||key()!==snapshot)return;
            picture.src=completed.src;
            last=snapshot;
            picture.dataset.reused=String(info.reused);
            picture.dataset.job=last;
            picture.dataset.runtime=String(info.seconds);
            leave.title='Cycles · '+info.device+' · '+info.width+' × '+info.height+' · '+info.samples+' 次采样，点击关闭';
            setStatus('光追预览');show(true);
        }catch{
            if(ticket===epoch&&key()===snapshot)failed();
        }finally{
            working=false;requested='';
            if(enabled&&(ticket!==epoch||key()!==snapshot))stationary();
        }
    }
    stationary=()=>{
        clearTimeout(timer);
        if(!enabled)return;
        const snapshot=key();
        if(spin||snapshot!==last)show(false);
        if(snapshot===last&&!spin){
            show(true);setStatus('光追预览');return;
        }
        if(working&&requested===snapshot)return;
        setStatus('实时预览');
        if(!idle()||working)return;
        timer=setTimeout(run,720,snapshot,epoch);
    };
    function switchTrace(on){
        enabled=on;epoch++;
        last='';
        leave.hidden=!enabled;
        toggle.setAttribute('aria-pressed',String(enabled));
        toggle.firstElementChild.textContent=enabled?'关闭自动光追':'停下后自动光追';
        toggle.lastElementChild.textContent=enabled?'返回实时预览':'在展厅中预览';
        document.body.classList.toggle('tracing',enabled);
        show(false);
        picture.removeAttribute('src');delete picture.dataset.job;
        if(!on)window.atelierWindow(null).catch(()=>{});
        else setStatus('实时预览');
        stationary();
    }
    toggle.onclick=()=>{
        if(busy)return;
        panel.close();
        switchTrace(!enabled);
        canvas.focus({preventScroll:true});
    };
    leave.onclick=()=>{switchTrace(false);canvas.focus({preventScroll:true})};
    window.addEventListener('atelierWindowStage',e=>{
        if(enabled&&working&&requested===key())setStatus(e.detail);
    });
    document.addEventListener('visibilitychange',stationary);
    for(const dialog of document.querySelectorAll('dialog'))dialog.addEventListener('close',stationary);
    for(const event of ['pointerup','pointercancel'])canvas.addEventListener(event,stationary);
}
