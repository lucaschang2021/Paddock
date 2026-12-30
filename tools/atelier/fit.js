// PFT1 contains six independent recipes against the embedded Track files.
// COPY reads only from its own parent. Literal bytes can unalign the next op.
async function readFit({slot,payload,nose}){
    const count=6,header=16+80*count,limit=48*1024*1024;
    const file=await unpack(payload,limit);
    const bytes=new Uint8Array(file),view=new DataView(file);
    const word=p=>view.getUint32(p,true);
    const requireFit=ok=>{if(!ok)throw Error('装配数据与当前车型不匹配')};
    requireFit(bytes.length>=header&&word(0)===0x31544650&&word(4)===1&&word(8)===(nose?100+slot:slot)&&word(12)===count);
    let cursor=header;
    const directory=Array.from({length:count},(_,i)=>{
        const entry=16+80*i,start=word(entry),size=word(entry+4);
        const source=word(entry+8),output=word(entry+12);
        requireFit(start===cursor&&size>=8&&size<=limit&&start+size<=bytes.length);
        requireFit(source>0&&output>0&&output<=limit);
        cursor+=size;
        return {start,end:cursor,source,output,hash:entry+16};
    });
    requireFit(cursor===bytes.length);
    async function verify(data,at){
        if(!window.isSecureContext)return;
        const digest=new Uint8Array(await crypto.subtle.digest('SHA-256',data));
        requireFit(digest.every((v,i)=>v===bytes[at+i]));
    }
    const result=[];
    for(const [i,{start,end,source,output,hash}] of directory.entries()){
        // SDF-only devices need the parent ray bytes just for this verification.
        const parent=originals[i]||await unpack(encoded[i]);
        requireFit(parent.byteLength===source);
        await verify(parent,hash);
        const input=new Uint8Array(parent),target=new Uint8Array(output);
        let p=start,w=0;
        while(p<end){
            requireFit(p+8<=end);
            const from=word(p),length=word(p+4);
            p+=8;
            requireFit(length>0&&w+length<=output);
            if(from===0xffffffff){
                requireFit(p+length<=end);
                target.set(bytes.subarray(p,p+length),w);
                p+=length;
            }else{
                requireFit(from+length<=source);
                target.set(input.subarray(from,from+length),w);
            }
            w+=length;
        }
        requireFit(w===output);
        await verify(target,hash+32);
        result.push(target.buffer);
    }
    const model=assembly(result,1),rays=new Uint32Array(model.rayData,0,4);
    requireFit(model.meshHash.every((v,i)=>v===bytes[directory[0].hash+32+i]));
    requireFit([0x31525642,1,3,2048].every((v,i)=>rays[i]===v));
    requireFit(new Uint8Array(model.rayData,16,32).every((v,i)=>v===model.meshHash[i]));
    if(!pathProgram)model.rayData=null;
    model.variant=nose?'show':'bahrain';
    return model;
}

if(circuit&&(fitBytes||ventBytes||redBullFoils||haasFoils)){
    const group=document.createElement('div'),choices=document.createElement('div');
    const status=document.createElement('small'),camera=$('#shoot');
    group.id='fitBar';group.hidden=true;
    choices.id='fitChoices';choices.setAttribute('role','group');
    status.id='fitStatus';status.setAttribute('role','status');
    group.append(choices,status);
    $('.edition').append(group);
    const kits=[];
    for(const kit of [
        {slot:5,id:'alpine',code:'A526',part:'鼻锥',nose:true,payload:'__ALPINE_NOSE__',control:'alpineNose',stock:'alpineRace'},
        {slot:9,id:'audi',code:'R26',part:'鼻锥',nose:true,payload:'__AUDI_NOSE__',control:'audiNose',stock:'audiRace'},
        {slot:10,id:'cadillac',code:'MAC-26',part:'鼻锥',nose:true,payload:'__CADILLAC_NOSE__',control:'cadillacNose',stock:'cadillacRace'},
        {slot:3,id:'redbull',code:'RB22',part:'短翼',base:'进气口',payload:redBullFoils,control:'redBullFoils',stock:'redBullStock'},
        {slot:8,id:'haas',code:'VF-26',part:'短翼',base:'进气口',payload:haasFoils,control:'haasFoils',stock:'haasStock'},
        {slot:9,id:'audi',code:'R26',part:'侧箱',payload:fitBytes,control:'sidepod'},
        {slot:4,id:'aston_martin',code:'AMR26',part:'百叶',payload:ventBytes,control:'vents',stock:'stockVents'}
    ]){
        const car=grid[kit.slot];
        if(!kit.payload||car?.id!==kit.id||car.code!==kit.code||car.row!==kit.slot)continue;
        function option(id,stock){
            const button=document.createElement('button');
            button.id=id;button.type='button';button.hidden=true;
            button.textContent=kit.nose?(stock?'赛道版':'展车鼻锥'):(stock?'原版'+(kit.base||kit.part):'巴林'+kit.part);
            button.setAttribute('aria-describedby',status.id);
            button.onclick=()=>select(kit,stock);
            choices.append(button);
            return button;
        }
        if(kit.stock)kit.original=option(kit.stock,true);
        kit.button=option(kit.control,false);
        kits.push(kit);
    }
    let request=0,pending=false;
    function sync(message=''){
        const available=kits.filter(item=>nextIndex===idx&&item.slot===idx);
        const active=installed&&installed!==standard?installed.variant:'standard';
        const on=active!=='standard';
        group.hidden=!available.length;
        for(const item of kits){
            const matches=available.includes(item),selected=matches&&active===(item.nose?'show':'bahrain');
            item.button.hidden=!matches;
            item.button.setAttribute('aria-pressed',String(selected));
            item.button.setAttribute('aria-busy',String(matches&&pending));
            item.button.title=pending?'取消装配':selected&&!item.original?'恢复赛道版':item.button.textContent;
            if(item.original){
                item.original.hidden=!matches;
                item.original.setAttribute('aria-pressed',String(matches&&!on));
            }
        }
        if(available.length){
            choices.setAttribute('aria-label',available[0].code+' 车身装配');
            canvas.dataset.fit=active;
        }else delete canvas.dataset.fit;
        const desktop=camera&&!camera.hidden;
        if(desktop){
            camera.disabled=pending||on;
            if(camera.disabled)camera.title='请恢复原版后再使用光追拍摄';
            else if(camera.getAttribute('aria-busy')!=='true')camera.title='按当前机位和车漆拍摄成片';
        }
        status.textContent=message||(pending?'正在装配，点击取消':on&&desktop?'仅实时预览 · 原版可光追拍摄':'');
    }
    function reset(){
        ++request;pending=false;sync();
    }
    fit={reset};
    async function select(kit,stock){
        if(group.hidden||idx!==kit.slot||nextIndex!==idx)return;
        if(pending)return reset();
        if(stock||installed?.variant===(kit.nose?'show':'bahrain')){
            if(installed!==standard&&(stock||!kit.original)){
                install(standard);sync();draw();
            }
            return;
        }
        const ticket=++request;
        pending=true;
        // The desktop Cycles service only knows the original body. Its own
        // exit action also invalidates any outstanding asynchronous picture.
        const leave=$('#traceStop');
        if(leave&&!leave.hidden)leave.click();
        sync();
        try{
            // Keep just the selected alternate in addition to the stock set.
            // Tickets also guard against late decodes after a team change.
            for(const other of kits)if(other!==kit)other.loaded=null;
            kit.loaded??=readFit(kit).catch(error=>{kit.loaded=null;throw error});
            const model=await kit.loaded;
            if(ticket!==request||idx!==kit.slot||nextIndex!==idx)return;
            install(model);
            pending=false;sync();draw();
        }catch(error){
            if(ticket!==request)return;
            kit.loaded=null;pending=false;
            if(installed!==standard){install(standard);draw()}
            sync('装配失败，已保留原版');
            console.warn(error);
        }
    }
}
