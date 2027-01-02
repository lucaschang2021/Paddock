// Offline check of the actual local book, including projected axle centres.
'use strict';
const fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict"),{pathToFileURL}=require("node:url"),{chromium}=require('playwright-core');
(async()=>{
 const [src,dir,pass='all']=process.argv.slice(2);
 assert(['first','available','all'].includes(pass));
 assert.equal(path.basename(src),'SideMarks.html');
 assert.equal(path.basename(dir),"audit");
 const url=pathToFileURL(src).href, browser=await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true,args:['--disable-background-networking','--disable-gpu']});
 const errors=[];
 try{
  const p=await browser.newPage({viewport:{width:1536,height:930},offline:true,serviceWorkers:'block',colorScheme:'light'});
  p.on("pageerror",e=>errors.push(e.message));p.on("requestfailed",r=>{if(!r.url().endsWith('mp4')&&r.failure().errorText!=='net::ERR_ABORTED')errors.push(r.url())})
  const ready=(box)=>p.locator(box).evaluate(el=>Promise.all(Array.from(el.querySelectorAll('img')).map(i=>i.decode())));
  await p.goto(url+'?plate');await ready('#highlights');
  assert.equal(await p.locator('#teams button').count(),pass!=='first'?11:2);
  assert.equal(await p.locator('#rows section').count(),pass!=='first'?4:2);
  assert.equal(path.basename(fs.realpathSync(dir)),'audit');
  const files={'商标位置':'SideMarks.jpg','曲面衔接':'SideCurves.jpg','内侧漆面':'SideChannels.jpg','实拍三联':'SideRegister.jpg'};
  const verifyPrints=async()=>{
    await p.locator('#rows img[loading=lazy]').evaluateAll(rows=>rows.forEach(i=>i.loading='eager'));
    await ready('#rows');
    const crops=await p.evaluate(()=>{
      if(document.documentElement.scrollWidth>innerWidth)throw Error('wide prints');
      return [...document.querySelectorAll('#rows section')].map((row,j)=>{
        const [code,name,x,y,w,h]=plates[j],c=cars.find(t=>t.code===code);
        const expected=[[c.shot.src,0,c.shot.top,1200],...c.pose.plates];
        if(x<0||y<0||x+w>1200||y+h>c.shot.height)throw Error('outside '+code);
        const triplet=[...row.querySelectorAll('figure .frame')];
        if(triplet.length!==3)throw Error('missing strip '+code);
        const width=triplet[0].getBoundingClientRect().width;
        for(const [i,f] of triplet.entries()){
          const img=f.querySelector('img'),r=img.getBoundingClientRect(),b=f.getBoundingClientRect();
          const [src,left,top,total]=expected[i], k=i?3:1;
          const dx=(x+left/k)*b.width/w,dy=(y+top/k)*b.width/w;
          if(img.naturalWidth!==total||img.src!==new URL(src,location.href).href||img.src!==f.href||
            Math.abs(width-b.width)>.1||Math.abs(r.width-b.width*total/(w*k))>.2||
            Math.abs(b.left-r.left-dx)>.3||Math.abs(b.top-r.top-dy)>.45||
            b.width<235||r.top>b.top+.1||r.bottom<b.bottom-.2)throw Error(code+' triplet '+i);
        }
        return row.querySelector('.rowhead a').hash==='#'+code+'/'+encodeURIComponent(name)+'/overlay';
      });
    });
    assert.equal(crops.length,11);assert(crops.every(Boolean));
  };
  const shown=new Set();
  let y=0;
  for(const btn of await p.locator('#folios button').all()){
    const photo=path.join(dir,files[await btn.textContent()]);
    assert(!fs.existsSync(photo)||fs.lstatSync(photo).isFile());
    await btn.evaluate(el=>el.click());
    await ready('#highlights');
    if((await btn.textContent())==='实拍三联')await verifyPrints();
    else for(const link of await p.locator('.rowhead a').all())shown.add(await link.getAttribute('href'));
    y=await p.locator('#highlights').evaluate(e=>e.getBoundingClientRect().bottom);
    // The last pair can lie below a laptop viewport. Keep the actual
    // capture and the rectangle in the same pixel space in Chromium.
    if(y>p.viewportSize().height)await p.setViewportSize({width:1536,height:Math.ceil(y)+2});
    // Decoded WebPs may have been evicted before Chromium paints the
    // last row. Inspect the real JPEG in memory before publishing it.
    const rects=await p.locator('#rows .frame').evaluateAll(frames=>frames.map(el=>{
      const {x,y,width,height}=el.getBoundingClientRect();
      return [x,y,width,height];
    }));
    let blank;
    for(let attempt=0;attempt<5;attempt++){
      await p.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
      const bytes=await p.screenshot({clip:{x:0,y:0,width:1536,height:Math.ceil(y)},quality:96,type:'jpeg'});
      blank=await p.evaluate(async({raw,rects})=>{
        const jpg=await createImageBitmap(new Blob([Uint8Array.from(atob(raw),v=>v.charCodeAt(0))],{type:'image/jpeg'}));
        const canvas=document.createElement('canvas');canvas.width=32;canvas.height=16;
        const ctx=canvas.getContext('2d',{willReadFrequently:true});
        const result=[];
        rects.forEach(([x,y,w,h],i)=>{
          ctx.drawImage(jpg,x+w*.12,y+h*.21,w*.76,h*.71,0,0,32,16);
          const data=ctx.getImageData(0,0,32,16).data;
          let hi=-1,lo=766;
          for(let j=0;j<data.length;j+=4){
            const l=data[j]+data[j+1]+data[j+2];
            hi=Math.max(hi,l);lo=Math.min(lo,l);
          }
          if(hi-lo<90)result.push(i);
        });
        jpg.close();return result;
      },{raw:bytes.toString('base64'),rects});
      if(!blank.length){fs.writeFileSync(photo,bytes);break}
    }
    assert.deepEqual(blank,[],path.basename(photo)+' unpainted frames '+blank);
  }
  await p.setViewportSize({width:1536,height:930});
  if(pass!=='first')assert.equal(shown.size,11);
  console.log('Visual pairs for',shown.size,'cars');
  const verifyHands=async()=>{
   await ready('#stage');
   const axes=await p.evaluate(()=>{
     let nodes=Array.from(document.querySelectorAll('#sync .aligned'));
     if(nodes.length!==2)throw Error('missing side pair');
     let [ref,model]=nodes,st=ref.querySelector('img'),ren=model.querySelector('img');
     let box=ref.getBoundingClientRect(), b=model.getBoundingClientRect(), src=st.getBoundingClientRect();
     let root=(x,y)=>[src.x-box.x+x*src.width/1200,src.y-box.y+(y+current.shot.top)*src.width/1200];
     let pos=getComputedStyle(ren),m=new DOMMatrixReadOnly(pos.transform),scale=parseFloat(pos.width)/1920;
     let projection=(x,y)=>[parseFloat(pos.left)+scale*(m.a*x+m.c*y),parseFloat(pos.top)+scale*(m.b*x+m.d*y)];
     let check=(pt,raw)=>Math.hypot(...pt.map((q,i)=>q-raw[i]));
     if(onTrack()){
       const [image,x,y,width]=current.pose.plates[original?0:1];
       if(ren.naturalWidth!==width||ren.src!==new URL(image,location.href).href)throw Error('wrong exposure');
       const r=ren.getBoundingClientRect(), factor=r.width/width;
       const at=(u,v)=>[r.x-b.x+(x+3*u)*factor,r.y-b.y+(y+3*v)*factor];
       return [current.shot.rear,current.shot.front].map(p=>check(root(...p), at(...p))).concat(Math.abs(box.width-b.width));
     }
     return [check(root(...current.shot.rear),projection(322,650)),check(root(...current.shot.front),projection(1424,650)), Math.abs(box.width-b.width)];
   });
   assert(Math.max(...axes)<.25,'hub alignment '+axes);
   const height=await p.evaluate(()=>{
     if(!onTrack()||badge<0)return [];
     const [a,b]=document.querySelectorAll('#sync .aligned');
     const [,,,xs,ys]=targets()[badge];
     const local=(node,key)=>node.querySelector(key).getBoundingClientRect().y-node.getBoundingClientRect().y;
     const scale=a.querySelector('img').getBoundingClientRect().width/1200;
     const centre=(node,key)=>node.querySelector(key).getBoundingClientRect().x-node.getBoundingClientRect().x;
     const k=original?1:2;
     return [local(a,'.alt')-local(a,'.level'),local(a,'.level')-local(b,'.level'),
             local(b,'.alt')-local(b,'.level')-(ys[k]-ys[0])*scale,
             centre(b,'.tick')-centre(b,'.rule')-(xs[k]-xs[0])*scale];
   });
   assert(height.every(d=>Math.abs(d)<.28),'mark alignment '+height);
  };
  const verifyOverlay=async()=>{
    const toggle=p.locator('#overlayToggle');
    const check=async alpha=>{
      await verifyHands();
      const data=await p.evaluate(()=>{
        const [a,b]=Array.from(document.querySelectorAll('#sync .frame'));
        const rect=node=>['x','y','width','height'].map(k=>node.getBoundingClientRect()[k]);
        const first=rect(a),second=rect(b);
        return {d:first.map((k,i)=>Math.abs(k-second[i])),
          alpha:Number(getComputedStyle(b.querySelector('img')).opacity),
          positive:first[2]>0&&first[3]>0,
          address:location.hash,clip:document.documentElement.scrollWidth-innerWidth};
      });
      assert(data.positive&&Math.max(...data.d)<.1&&data.address.endsWith('/overlay'),JSON.stringify(data));
      assert.equal(data.alpha,alpha);
      assert(data.clip<=0,'overflow '+data.clip);
      assert.equal(await p.locator('#opacityBar output').textContent(),Math.round(alpha*100)+'%');
    };
    if(await toggle.getAttribute('aria-pressed')!=='true')await toggle.click();
    await check(.5);
    await p.locator('#onlyPhoto').click();await check(0);
    await p.locator('#onlyCar').click();await check(1);
    await p.locator('#opacity').press('ArrowLeft');await check(.99);
    await p.check('#before');await check(.99);
    assert.equal(await p.locator('#onlyCar').textContent(),'修改前');
    await p.uncheck('#before');
    await toggle.click();await verifyHands();
    assert(!(await p.locator('#opacityBar').isVisible()));
    assert(!p.url().endsWith('/overlay'));
  };
  const verifyRoof=async()=>{
    await p.locator('#cockpitZones').waitFor({state:'visible'});
    assert.equal(await p.locator('#cockpitZones button').count(),5);
    for(const index of [1,2,3,4,0]){
      await p.locator('#cockpitZones button').nth(index).click();
      await ready('#stage');
      const sizes=await p.locator('#stage img').evaluateAll(a=>a.map(i=>[i.naturalWidth,i.naturalHeight]));
      assert.deepEqual(sizes,[[1200,750],[1920,1200]]);
      assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    }
    await p.check('#roofOriginal');await ready('#stage');
    assert((await p.locator('#stage img').nth(1).getAttribute('src')).includes('v1_baseline'));
    await p.uncheck('#roofOriginal');await ready('#stage');
    assert(!(await p.locator('#stage img').nth(1).getAttribute('src')).includes('v1_baseline'));
    await p.locator('#links a').nth(2).evaluate(a=>{const i=new Image();i.src=a.href;return i.decode()});
  };
  await p.goto(url+'#W17/cockpit');
  await verifyRoof();
  await p.goto(url+'#W17/TeamViewer/overlay');
  await p.waitForSelector('#sync.overlay');
  await verifyOverlay();
  assert(p.url().endsWith('#W17/TeamViewer'));
  await p.waitForFunction(()=>document.querySelector('#badge')?.value==='4');
  await verifyHands();
  await p.goto(url+'#W17');
  await p.waitForFunction(()=>document.querySelector('#badge')?.value==='');
  await verifyHands();
  assert(await p.locator('#stage').getByText('Microsoft',{exact:false}).count());
  assert.equal(await p.locator('#car').textContent(),'梅赛德斯 W17');
  assert.equal(await p.locator('#badge option').count(),15);
  await p.locator('#registerTable summary').click();
  assert.equal(await p.locator('#registerTable tbody tr').count(),14);
  await p.getByRole('button',{name:'放大检查 TeamViewer',exact:true}).click();
  await verifyHands();
  assert.equal(await p.inputValue('#badge'),'4');
  await p.uncheck('#showGuides');
  assert.equal(await p.locator('#sync .tick:visible').count(),0);
  await p.check('#showGuides');
  assert.equal(await p.locator('#sync .aligned.mute').count(),0);
  for(const lens of ['studio','track']){
   await p.selectOption('#lens',lens);await verifyHands();
   assert.equal(await p.locator('#overlayToggle').isVisible(),lens==='track');
   for(const index of [4,2,7,11,1,8,12,9,3,13,10,5,6,0]){
    await p.selectOption('#badge',String(index));await verifyHands();
    const deltas=async()=>p.evaluate(()=>{
      const [a,b]=document.querySelectorAll('#sync .aligned');
      const x=(n,key)=>n.querySelector(key).getBoundingClientRect().x;
      const [,,w,m]=targets()[badge];
      const scale=b.getBoundingClientRect().width/w;
      return [x(a,'.tick')-x(a,'.rule'),x(a,'.rule')-x(b,'.rule'),
        x(b,'.tick')-x(b,'.rule')-scale*(m[original?1:2]-m[0])];
    });
    for(const state of [true,false]){
      await p.setChecked('#before',state);await verifyHands();
      assert((await deltas()).every(v=>Math.abs(v)<.25),'badge drift '+index);
    }
   }
  }
  await p.locator('#zones button').nth(3).click();await verifyHands();
  await p.locator('#sync .aligned').first().hover();assert(await p.locator('#sync.point').count());
  await p.check('#before');await verifyHands();await p.uncheck('#before');await p.locator('#zones button').first().click();
  await p.locator('#home').click();
  await p.locator('#browse').click();
  for(const b of await p.locator('#teams button').all()){
    const code=await b.getAttribute('data-code');
    await b.click();
    assert.equal(await p.locator('[data-view=roof]').isVisible(),code==='W17');
    await p.locator('[data-view=pair]').click();
    await ready('#stage');
    assert(!(await p.locator('#car').textContent()).match(/\.(jpg|mp4)/));
    if(pass!=='first'){
     for(const op of await p.locator('#cam option').all()){
      const view=await op.getAttribute('value');
      await p.selectOption('#cam',view);
      await ready('#stage');
     }
     await p.locator('[data-view=slide]').click();await ready('#stage');
     await p.locator('#slider').focus();await p.keyboard.press('ArrowLeft');assert.equal(await p.inputValue('#slider'),'499');
     await p.locator('[data-view=ref]').click();await verifyHands();
     await p.check('#before');await verifyHands();
     await p.uncheck('#before');
     await p.selectOption('#lens','studio');await verifyHands();
     if(code!=='W17'){
       await p.selectOption('#badge','0');await verifyHands();
       assert.equal(await p.locator('#sync .tick').count(),1);
       assert(await p.locator('.locate').getByText('虚线指示',{exact:false}).count());
     }
     await p.selectOption('#lens','track');await verifyHands();
     const count=await p.locator('#badge option').count()-1;
     assert(count>=2);
     assert.equal(await p.locator('#registerTable tbody tr').count(),count);
     if(code!=='W17'){
       for(let i=0;i<count;i++){
         await p.selectOption('#badge',String(i));await verifyHands();
         assert.equal(await p.locator('#sync .rule').count(),2);
         assert.equal(await p.locator('#sync .tick').count(),2);
         assert.equal(await p.locator('#sync .alt').count(),2);
         assert(await p.locator('.locate').getByText('高度',{exact:false}).count());
         await p.check('#before');await verifyHands();
         await p.uncheck('#before');await verifyHands();
         assert(await p.evaluate(()=>!document.querySelector('.locate').innerText.includes('NaN')));
       }
     }
     await verifyOverlay();
     for(const z of [5,4,1,2,0]){await p.locator('#zones button').nth(z).click();await verifyHands()}
     await p.locator('[data-view=profile]').click();await ready('#stage');
     await p.locator('[data-view=bank]').click();await ready('#stage');
     if(pass==='all'){
      await p.locator('[data-view=film]').click();await p.waitForFunction(()=>document.querySelector('video')?.readyState>=1,null,{timeout:12000});
     }
    }
    console.log('verified',code);
  }
  await p.setViewportSize({width:393,height:852});
  await p.locator('[data-view=ref]').click();await verifyHands();assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await p.locator('#teams button[data-code=W17]').click();
  await p.locator('#registerTable summary').click();
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await p.selectOption('#badge','7');await verifyHands();
  await verifyOverlay();
  assert.equal(await p.locator('#sync .tick').count(),2);
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await p.locator('[data-view=roof]').click();await verifyRoof();
  await p.locator('[data-view=pair]').click();
  for(const item of ['#detail','#highlights']){
    if(item==='#highlights')await p.locator('#home').click();
    await ready(item);
    assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  }
  if(pass!=='first'){
    await p.goto(url+'#prints');
    await p.waitForSelector('#rows .prints');
    await verifyPrints();
    await p.locator('.rowhead a').first().click();
    await p.waitForSelector('#sync.overlay');
    assert.equal(await p.evaluate(()=>location.hash),'#W17/TeamViewer/overlay');
    await verifyHands();
  }
  assert.deepEqual(errors,[]);console.log('Local book',Math.ceil(y),'px, desktop and mobile');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
