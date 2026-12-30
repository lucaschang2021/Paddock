// PFT1 contains six independent recipes against the embedded Track files.
// COPY reads only from its own parent. Literal bytes can unalign the next op.
async function readFit({slot,payload}){
    const count=6,header=16+80*count,limit=48*1024*1024;
    const file=await unpack(payload,limit);
    const bytes=new Uint8Array(file),view=new DataView(file);
    const word=p=>view.getUint32(p,true);
    const requireFit=ok=>{if(!ok)throw Error('装配数据与当前车型不匹配')};
    requireFit(bytes.length>=header&&word(0)===0x31544650&&word(4)===1&&word(8)===slot&&word(12)===count);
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
    const kits=new Map();
    for(const kit of [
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
            button.textContent=stock?'原版'+(kit.base||kit.part):'巴林'+kit.part;
            button.setAttribute('aria-describedby',status.id);
            button.onclick=()=>select(kit,stock);
            choices.append(button);
            return button;
        }
        if(kit.stock)kit.original=option(kit.stock,true);
        kit.button=option(kit.control,false);
        kits.set(kit.slot,kit);
    }
    let request=0,pending=false;
    function sync(message=''){
        const kit=nextIndex===idx&&kits.get(idx),on=!!installed&&installed!==standard;
        group.hidden=!kit;
        for(const item of kits.values()){
            item.button.hidden=item!==kit;
            item.button.setAttribute('aria-pressed',String(item===kit&&on));
            item.button.setAttribute('aria-busy',String(item===kit&&pending));
            if(item.original){
                item.original.hidden=item!==kit;
                item.original.setAttribute('aria-pressed',String(item===kit&&!on));
            }
        }
        if(kit){
            choices.setAttribute('aria-label',kit.code+' '+kit.part+'装配');
            kit.button.title=pending?'取消装配':on?(kit.original?'巴林':'恢复原版')+kit.part:'切换至巴林'+kit.part;
            canvas.dataset.fit=on?'bahrain':'standard';
        }
        else delete canvas.dataset.fit;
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
        if(installed!==standard){
            if(kit.original&&!stock)return;
            install(standard);sync();draw();return;
        }
        if(stock)return;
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
            for(const other of kits.values())if(other!==kit)other.loaded=null;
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
