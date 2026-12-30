// Exercise the actual offline inspection desk. No remote page or network calls.
'use strict';
const assert=require('node:assert/strict'), fs=require('node:fs'), path=require('node:path');
const {fileURLToPath,pathToFileURL}=require('node:url');
const runtime=path.join(require('node:os').homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node');
const {chromium}=require(require.resolve('playwright-core',{paths:[__dirname,runtime]}));
const [pagePath,...flags]=process.argv.slice(2);
const preview=flags.includes('--draft'), proof=flags.includes('--preview');
const partial=flags.includes('--compact');
const options=require('./render-options.cjs');
options.args=['--disable-gpu','--disable-background-networking','--no-first-run'];
const url=pathToFileURL(path.resolve(pagePath)).href;
(async()=>{
  const browser=await chromium.launch(options);
  try{
    const page=await browser.newPage({offline:true,serviceWorkers:'block',reducedMotion:'reduce',
        deviceScaleFactor:1,viewport:{width:1440,height:1000}});
    const errors=[],visited=[];
    page.on('pageerror',e=>errors.push(String(e)));
    page.on('requestfailed',r=>errors.push(r.url()));
    const go=async(label)=>{
      if(!visited.length||label.split('/')[1]!==visited.at(-1).split('/')[1])console.log('Checking',label);
      await page.evaluate(h=>{if(location.hash!=='#'+h)location.hash=h},label);
      await page.waitForFunction(k=>document.body.dataset.ready===k||!document.getElementById('error').hidden,
          label,{timeout:45000});
      assert.equal(await page.locator('#error').isVisible(),false,await page.locator('#error').textContent());
      const item=await page.evaluate(()=>{
        const i=document.getElementById('images');
        const plots=!i.hidden?[...i.querySelectorAll('canvas')]:[...document.querySelectorAll('#lines canvas')];
        return {
          box:plots.filter(x=>x.parentElement.offsetWidth).map(c=>[c.width,c.height]),
          phone:document.getElementById('phone').href,
          album:document.getElementById('album').href,
          guide:document.getElementById('matched')?.title,
          book:document.getElementById('matched')?.href,
          title:document.title,caption:document.getElementById('caption').textContent,
          overflow:document.documentElement.scrollWidth-innerWidth,
          empty:[...document.querySelectorAll('a')].filter(a=>!a.hidden&&!a.href).length
        };
      });
      assert(item.box.length>0&&item.box.every(p=>p[0]>270&&p[1]>64),label+' '+JSON.stringify(item));
      assert(item.caption&&!item.caption.includes('undefined')&&item.overflow<2&&item.empty===0,JSON.stringify(item));
      if(!preview){
        const [code,,view]=label.split('/');
        const expected={NoseRoot:'NoseRoot',NoseLip:'NoseLip',Hoop:'Hoop',CameraTest:'Camera',FitRoofAlternate:'Camera',FitSakhirTrack:'Fit'}[view];
        const guideLetter={NoseLip:'A',NoseRoot:'B',Hoop:'C',FitRoofPrimary:'D',
          FitRoofAlternate:'G',FitLightRace:'L',FitLightSide:'K',FitLettersLeft:'O',FitLettersRight:'P',PortSide:'N',PortBore:'N',FitCasingsSide:'J',
          FitOutriggerPrimary:'H',FitOutriggerAlternate:'I'}[view];
        if(view.startsWith('FitHorns')){
          const pick={Primary:'02',Alternate:'04',Wide:'06',Clay:'04',Zebra:'04'}[view.slice(8)];
          assert(code==='A526'&&item.book.endsWith('/A526-Horns.blend')&&item.guide.includes('A526 / '+pick+' '),item.guide);
          assert(fs.statSync(fileURLToPath(item.book)).size>100000);
          assert.equal(new URL(item.phone).hash,'#A526/Camera');
        }else{
          assert(item.book.endsWith('/Matched.blend')&&item.guide.includes('Matched.blend')&&item.guide.includes(' '+code+' '),item.guide);
        }
        if(guideLetter)assert(item.guide.includes(guideLetter+'    '+code),item.guide);
        const gallery=new URL(item.album);
        assert(gallery.pathname.endsWith('/Forebody/Photos.html')&&gallery.hash.startsWith('#'+code+'/'));
        const href=new URL(item.phone);
        assert(href.protocol==='file:'&&href.pathname.endsWith('/Forebody/Mobile.html'));
        assert.equal(href.hash.split('/')[0],'#'+code);
        if(expected)assert.equal(href.hash,'#'+code+'/'+expected);
      }
      visited.push(label);
    };
    await page.goto(url,{waitUntil:'load'});
    const hasCurrent=await page.evaluate(()=>Boolean(D.W17.edition));
    if(!preview)assert(hasCurrent);
    const firstHash=hasCurrent?'W17/Edition/Track':'W17/Photo/Full';
    assert.equal(await page.evaluate(()=>location.hash),'#'+firstHash);
    await go(firstHash);
    const rows=await page.evaluate(()=>Object.keys(D).map(c=>({
      c,seats:D[c].seats?.parts||0,files:[D[c].print,D[c].seats?.plate,D[c].seats?.scene,D[c].assembly,D[c].studio,D[c].fit,D[c].step,D[c].glb,D[c].pose,
               D[c].locked,...Object.values(D[c].images),...Object.values(D[c].prints)].filter(Boolean),
      shots:Object.keys(D[c].prints).length,
      menu:Object.keys(modes).filter(m=>m!=='Cuts').flatMap(m=>Object.keys(series(m,D[c])).map(v=>m+'/'+v))
    })));
    assert.equal(rows.length,11);
    if(flags.includes('--pairs')||!preview){
      for(const width of [1440,390]){
        await page.setViewportSize({width,height:width===390?844:1000});
        const counts={nose:0,halo:0};
        for(const {c} of rows){
          await go(c+'/Edition/Track');
          assert.ok(await page.locator('#pairAudit summary').isVisible(),c);
          await page.locator('#pairAudit summary').click();
          for(const kind of ['nose','halo']){
            const area=page.locator('#pairAreas [data-key="'+kind+'"]');
            await area.click();
            const cols=await page.evaluate(k=>d.edition.trace.mesh.pairs[k].columns.filter(p=>!p.skip),kind);
            counts[kind]+=cols.length;
            if(!cols.length){
              assert(kind==='nose'&&['SF-26','RB22','VCARB-03'].includes(c));
              assert(await page.locator('#pairMeter').isHidden());
              assert.match(await page.locator('#pairNote').textContent(),/下缘/);
              continue;
            }
            assert.equal(await page.locator('#pairColumns button').count(),cols.length);
            // The canvas contains a second local file. Test its rendered
            // appearance without relaxing browser file-origin protection.
            const image=async()=>{
              const shot=await page.locator('#pairPhoto').screenshot({animations:'disabled'});
              assert(shot.length>1900,'empty photograph '+c+'/'+kind);
              return require('node:crypto').createHash('sha256').update(shot).digest('hex');
            };
            const wait=async i=>{
              await page.waitForFunction(([car,zone,x])=>{
                const s=$('pairPhoto').dataset;
                return s.car===car&&s.area===zone&&Number(s.column)===x;
              },[c,kind,cols[i].x],{timeout:10000});
              assert(await page.evaluate(p=>{
                const photo=$('pairPhoto'),ctx=photo.getContext('2d');
                const height=v=>fixed(v[1]-v[0],2)+' px';
                return Math.abs((p.model[1]-p.model[0])-(p.photo[1]-p.photo[0])-p.height)<.00002&&
                  Math.abs(p.centre-(p.model[0]+p.model[1]-p.photo[0]-p.photo[1])*.5)<.00002&&
                  $('pairRef').textContent===height(p.photo)&&$('pairModel').textContent===height(p.model)&&
                  (Math.abs(p.height)<.005||$('pairDelta').textContent.includes(fixed(Math.abs(p.height),2)))&&
                  (Math.abs(p.centre)<.005||$('pairShift').textContent.includes(fixed(Math.abs(p.centre),2)))&&
                  photo.clientWidth>190&&photo.height>305&&photo.width>610&&!ctx.isContextLost()&&
                  document.documentElement.scrollWidth-innerWidth<2;
              },cols[i]),c+'/'+kind+' '+i);
              return image();
            };
            const first=page.locator('#pairColumns button').first();
            await first.click();await wait(0);
            if(cols.length>1){
              await first.press('End');await wait(cols.length-1);
              await page.keyboard.press('Home');await wait(0);
            }
            if(c==='A526'&&kind==='nose'){
              const snap=await image();
              await page.locator('#pairClear').click();
              assert.notEqual(await wait(0),snap);
              await page.locator('#pairClear').click();
              assert.equal(await wait(0),snap);
              if(proof){
                assert.equal(path.basename(path.dirname(pagePath)),'preview');
                const f=path.join(path.dirname(pagePath),'paired-'+width+'.png');
                assert(!fs.existsSync(f)||fs.lstatSync(f).isFile()&&fs.lstatSync(f).nlink===1);
                await page.locator('#pairAudit').screenshot({path:f,animations:'disabled'});
              }
            }
          }
          await page.locator('#pairAudit summary').click();
        }
        console.log('Paired sections',width,counts);
        assert.deepEqual(counts,{nose:19,halo:82});
      }
      assert.deepEqual(errors,[]);
      await page.setViewportSize({width:1440,height:1000});
      await go(firstHash);
      if(flags.includes('--pairs'))return;
    }
    if(flags.includes('--cuts')||!preview){
      for(const width of [1440,390]){
        await page.setViewportSize({width,height:width===390?844:1000});
        for(let index=0;index<rows.length;index++){
          const c=rows[index].c,t=rows[(index+1)%rows.length].c;
          await go(c+'/Cuts/N35');
          const peer=page.locator('#cutPeer');
          await peer.selectOption(t);
          for(const k of ['N35','A-660','A940']){
            if(k!=='N35')await go(c+'/Cuts/'+k);
            const r=await page.evaluate(([target,key])=>{
              const p=D[target],b=d.profile.new.sections[key],a=p.profile.new.sections[key];
              const values=$('numbers').textContent;
              const hit=keys.every(k=>{
                const cut=d.survey.cuts[k],sec=d.profile.new.sections[k];
                return cut.extremumMM<.002&&cut.worstMM<.02&&cut.samples===128&&sec.edge.length===128;
              });
              return hit&&Object.keys(d.survey.files).some(k=>k===('Checks/'+code+'-Complete.json'))&&
                   $('cutPeer').options.length===11&&$('cutPeer').value===target&&cutBase()===p&&
                   $('comment').textContent.includes(code+' 比 '+target)&&$('cutTarget').textContent===code&&
                   $('caption').textContent.includes(key[0]==='N'?'鼻唇最前端':'前轴中心')&&
                   values.includes(fixed(a.h,1))&&values.includes(fixed(b.h,1))&&
                   document.documentElement.scrollWidth<=innerWidth+1;
            },[t,k]);
            assert(r,[c,t,k,width].join('/'));
          }
          if(proof&&c==='A526'){
            assert.equal(path.basename(path.dirname(pagePath)),'preview');
            const f=path.join(path.dirname(pagePath),'sections-'+width+'.png');
            assert(!fs.existsSync(f)||fs.lstatSync(f).isFile());
            await page.locator('#lines').screenshot({path:f,animations:'disabled'});
          }
          await peer.selectOption('');
          assert.match(await page.locator('#caption').textContent(),/精修前/);
        }
      }
      await page.setViewportSize({width:1440,height:1000});
      assert.deepEqual(errors,[]);
      console.log('Installed sections and cross-team overlays',rows.length*59,'cuts',visited.length);
      if(flags.includes('--cuts'))return;
    }
    const edition=rows.filter(r=>r.menu.includes('Edition/Track'));
    if(!preview)assert.equal(edition.length,11);
    const eleven=await page.evaluate(()=>LINKS.eleven);
    if(eleven||!preview){
      assert(eleven.endsWith('/Eleven.webp'));
      assert.equal(await page.locator('#eleven').getAttribute('href'),eleven);
      assert(await page.locator('#eleven').isVisible());
      const dims=await page.evaluate(async url=>{
        const picture=new Image();
        picture.src=url;
        await picture.decode();
        return [picture.naturalWidth,picture.naturalHeight];
      },eleven);
      assert.deepEqual(dims,[2480,3981]);
      const dialog=page.locator('#fleet');
      const testBoard=async key=>{
        const button=dialog.locator('[data-key="'+key+'"]');
        await button.click();
        await page.waitForFunction(k=>document.querySelector('#fleet').dataset.ready===k||
          !document.querySelector('#fleetFault').hidden,key,{timeout:60000});
        assert.equal(await dialog.locator('#fleetFault').isVisible(),false,
          await dialog.locator('#fleetFault').textContent());
        const sizes=await dialog.locator('canvas').evaluateAll(list=>list.map(c=>[c.width,c.height]));
        assert.equal(sizes.length,22);
        assert(sizes.every(s=>s[0]>174&&s[1]>60),key+' '+JSON.stringify(sizes));
        for(let i=0;i<sizes.length;i+=2)assert.deepEqual(sizes[i],sizes[i+1]);
        assert(await dialog.evaluate(d=>d.scrollWidth<=d.clientWidth+1));
        assert.equal(await button.getAttribute('aria-pressed'),'true');
      };
      // A full run opens the dialog from the final cross-team section.
      // Arrow keys must leave that exact parent view in place.
      const parentHash='#'+visited.at(-1);
      assert.equal(await page.evaluate(()=>location.hash),parentHash);
      await page.locator('#eleven').click();
      await page.waitForSelector('#fleet[open]');
      for(const v of ['Track','NoseLip','NoseRoot','Hoop','Camera','Flank','Wake'])await testBoard(v);
      if(!preview||await dialog.locator('[data-key="Depth"]').count())await testBoard('Depth');
      await testBoard('NoseRoot');
      const snapGrid=async size=>{
        if(!proof||!flags.includes('--fleet'))return;
        const dest=path.join(path.dirname(pagePath),'grid-'+size+'.png');
        assert.equal(path.basename(path.dirname(dest)),'preview');
        assert(!fs.existsSync(dest)||!fs.lstatSync(dest).isSymbolicLink());
        await page.screenshot({path:dest,fullPage:false,animations:'disabled'});
      };
      await page.waitForSelector('#fleet [data-car="W17"] [data-native="true"]');
      assert(await dialog.locator('canvas').first().evaluate(n=>n.width>500));
      await snapGrid(1440);
      await dialog.locator('#fleetWipe').click();
      const bottom=dialog.locator('.fleet-images').first();
      await bottom.click({position:{x:136,y:56}});
      const ratio=Number(await dialog.locator('#fleetX').inputValue());
      assert(ratio>=12&&ratio<=22);
      assert.equal(await dialog.locator('.fleet-images canvas:first-child').evaluateAll(nodes=>
        new Set(nodes.map(n=>getComputedStyle(n).clipPath)).size),1);
      await page.keyboard.press('ArrowRight');
      assert.equal(await page.evaluate(()=>location.hash),parentHash);
      assert.equal(await page.evaluate(()=>document.body.dataset.ready),parentHash.slice(1));
      await page.setViewportSize({width:390,height:844});
      await testBoard('Hoop');
      await page.waitForSelector('#fleet [data-car="W17"] [data-native="true"]');
      await snapGrid(390);
      await dialog.locator('#fleetWipe').click();
      assert.equal(await dialog.locator('#fleetX').isVisible(),false);
      await dialog.locator('[data-car="MCL40"] a').click();
      await page.waitForFunction(()=>document.body.dataset.ready==='MCL40/Edition/Hoop');
      assert.equal(await dialog.isVisible(),false);
      await page.locator('#eleven').click();
      await page.waitForSelector('#fleet[data-ready="Hoop"]');
      await page.keyboard.press('Escape');
      await page.waitForSelector('#fleet:not([open])',{state:'attached'});
      await page.setViewportSize({width:1440,height:1000});
      await go(firstHash);
      assert.deepEqual(errors,[]);
      console.log('Fleet',11,'pairs, both widths, split and drill-down');
      if(flags.includes('--fleet'))return;
    }
    const lineup=await page.evaluate(()=>LINKS.lineup);
    if(lineup||!preview){
      assert(lineup.endsWith('/Lineup.blend'));
      assert.equal(await page.locator('#lineup').getAttribute('href'),lineup);
      const n=fs.statSync(fileURLToPath(lineup)).size;
      assert(n>1024&&n<8*1024*1024);
    }
    const matched=await page.evaluate(()=>LINKS.matched);
    if(matched||!preview){
      assert(matched.endsWith('/Matched.blend'));
      assert.equal(await page.locator('#matched').getAttribute('href'),matched);
      const n=fs.statSync(fileURLToPath(matched)).size;
      assert(n>1024*1024&&n<56*1024*1024);
    }
    const horns=await page.evaluate(()=>!!D.A526.edition.views.FitHornsPrimary);
    const letters=await page.evaluate(()=>!!D['SF-26'].edition.views.FitLettersLeft);
    const light=await page.evaluate(()=>!!D.FW48.edition.views.FitLightRace);
    const primers=await page.evaluate(()=>Object.keys(D).filter(c=>D[c].edition.views.Primer));
    if(!preview)assert.equal(primers.length,11);
    const ports=await page.evaluate(()=>Object.keys(D).filter(c=>D[c].edition.views.PortSide));
    if(!preview)assert.equal(ports.length,10);
    assert(!ports.includes('VCARB-03'));
    const extrasFor=code=>{
      const names=new Set(['Edition/CameraTest']);
      const family=(key,labels)=>labels.split(' ').forEach(s=>names.add('Edition/'+key+s));
      const pair='Primary Alternate', meshes=' Clay Zebra', triple=pair+' Reverse';
      if(primers.includes(code))names.add('Edition/Primer');
      if(ports.includes(code))family('Port','Side Bore'+meshes);
      family('FitRoof',pair+(['VF-26','R26'].includes(code)?meshes:''));
      if(['SF-26','MCL40','AMR26','FW48','R26','MAC-26'].includes(code))names.add('Edition/OpticCases');
      if(['SF-26','MCL40','FW48','VCARB-03','MAC-26'].includes(code))family('FitInduction',pair+meshes);
      if(['MCL40','AMR26','FW48','VCARB-03','MAC-26'].includes(code))family('FitNoseFilm','Side Angle');
      if(['AMR26','FW48','MAC-26'].includes(code))family('FitCollar',pair);
      if(['SF-26','FW48'].includes(code)){
        family('FitSatin',triple);
        family('FitVanes',triple+meshes);
      }
      if(['RB22','VF-26'].includes(code))family('FitSakhir','Track Angle'+meshes);
      switch(code){
        case 'W17':family('Aerials','Side Japan Reverse'+meshes);break;
        case 'SF-26':family('FitSpan',pair+' Side'+meshes);
          if(letters||!preview)family('FitLetters','Left Right');break;
        case 'AMR26':family('FitFlags',triple+' Front'+meshes);break;
        case 'A526':
          family('Tower','Side Reverse'+meshes);
          if(horns||!preview)family('FitHorns',pair+' Wide'+meshes);
          for(const key of ['Studs','Spoon','Web','Chin'])family('Fit'+key,'Side High LowJP Foot Zebra');
          family('Solar','High Wide Sun');
          break;
        case 'FW48':
          if(light||!preview)family('FitLight','Side Race');
          family('FitCopper',triple);
          family('FitOutrigger',pair+meshes);break;
        case 'VCARB-03':
          for(const key of ['Struts','Service'])family(key,'Side Reverse'+meshes);
          family('FitRadius',triple+meshes);family('FitCasings',pair+' Side'+meshes);break;
        case 'R26':family('FitPickup',pair+meshes);break;
        case 'MAC-26':family('FitCheek','Angle Bahrain Opposite');break;
      }
      return names;
    };
    for(const item of edition){
      const all=item.menu.filter(k=>k.startsWith('Edition/'));
      const extras=extrasFor(item.c);
      for(const view of extras)assert(all.includes(view),item.c+' missing '+view);
      assert.equal(new Set(all).size,all.length,'Duplicate inspection route: '+item.c);
      const count=({R26:5,AMR26:6,'MAC-26':6})[item.c]||4;
      const depth=all.includes('Edition/Depth');
      assert(preview||depth);
      const fairing=all.includes('Edition/JointTrack');
      const elevation=await page.evaluate(c=>!!D[c].edition.views.Track.elevation,item.c);
      assert(preview||elevation);
      assert(preview||fairing);
      const datum=all.includes('Edition/DatumArch');
      assert.equal(datum,item.c==='A526');
      if(datum)for(const tag of ['Ridge','Arch','RidgeJP','ArchJP','NoseFoot','ArcFoot','NoseZebra','ArcZebra']){
        assert(all.includes('Edition/Datum'+tag));
      }
      const bridge=all.includes('Edition/MountRidge');
      const metal=item.c==='W17',kind=metal?'Mantle':'Board';
      const shell=all.includes('Edition/'+kind+'Foot');
      const artwork=all.includes('Edition/SilverSide');
      const apron=all.includes('Edition/ApronSide');
      const keyline=all.includes('Edition/KeylineSide');
      const register=all.includes('Edition/RegisterSide');
      if(register||(!preview&&item.c==='RB22'))for(const tag of ['Side','Reverse','China']){
        assert(item.c==='RB22'&&all.includes('Edition/Register'+tag));
      }
      const inlet=all.includes('Edition/InletSide');
      const painted=['VF-26','RB22'].includes(item.c);
      if(inlet||(!preview&&painted))for(const tag of ['Side','Reverse',item.c==='RB22'?'China':'Bahrain','Clay','Zebra']){
        assert(painted&&all.includes('Edition/Inlet'+tag));
      }
      if(keyline||(!preview&&painted))for(const tag of [item.c==='RB22'?'Japan':'Bahrain','Side','Reverse']){
        assert(painted&&all.includes('Edition/Keyline'+tag));
      }
      if(apron||(!preview&&item.c==='VF-26'))for(const tag of ['Side','Reverse','Clay','Zebra']){
        assert(item.c==='VF-26'&&all.includes('Edition/Apron'+tag));
      }
      if(!preview||shell)for(const tag of ['Foot','Zebra'])assert(all.includes('Edition/'+kind+tag));
      if(artwork||(!preview&&metal))for(const tag of ['Side','Reverse','Crown']){
        assert(metal&&all.includes('Edition/Silver'+tag));
      }
      assert.equal(all.length,count+extras.size+17+Number(depth)+4*Number(fairing)+8*Number(datum)+
        6*Number(bridge)+2*Number(shell)+3*Number(artwork)+4*Number(apron)+3*Number(keyline)+5*Number(inlet)+3*Number(register),item.c+' / '+all.join(' '));
      if(fairing)for(const tag of ['JointTrack','JointOblique','JointFoot','JointZebra'])assert(all.includes('Edition/'+tag));
      if(item.c==='MCL40'&&!preview)
        for(const tag of ['Ridge','RidgeJP','NoseFoot','NoseZebra','WingFoot','WingZebra'])
          assert(all.includes('Edition/Mount'+tag));
      for(const tag of ['WingSide','WingClay','WingZebra'])assert(all.includes('Edition/'+tag));
      if(item.c==='MAC-26'){
        assert(all.includes('Edition/FrontInkblack'));
        assert(all.includes('Edition/FrontInkwhite'));
      }
      if(item.c==='AMR26'){
        assert(all.includes('Edition/FrontPort'));
        assert(all.includes('Edition/FrontStarboard'));
      }
      assert(all.includes('Edition/FrontUnder'));
      assert.equal(all.filter(k=>k.startsWith('Edition/Front')).length,count);
      for(const key of all){
        await go(item.c+'/'+key);
        assert(await page.evaluate(()=>{
          const selected=id=>document.querySelectorAll('#'+id+' button[aria-pressed=true]').length===1;
          const m=d.edition;
          return selected('views')&&selected('zones')&&selected('modes')&&selected('readAreas')&&!$('surface').hidden&&
            Object.keys(m.swatches).length===10&&$('coatRows').children.length===3&&
            m.profile.length===(code==='A526'?24:22)&&Number($('stationTotal').textContent)===m.profile.length&&m.poses===25&&m.points>=19&&m.housing[1]<m.housing[0]&&
            m.combined[1]<m.combined[0]&&m.base<=3400&&m.width<=1900&&
            frames.length===2&&frames[0][0]===frames[1][0]&&(m.views[view].elevation?
              !m.views[view].earlier&&m.views[view].samples===128&&frames[0][1]===frames[1][1]&&
              frames[0][2]+frames[0][4]<=frames[1][2]&&$('caption').textContent.includes('轮心对齐'):
              frames[0][1]<frames[1][1]||
                (m.views[view].board&&frames[0][1]===frames[1][1]&&frames[0][2]+frames[0][4]<=frames[1][2]))&&
            frames.every(a=>a[1]+a[3]<=a[0].naturalWidth&&a[2]+a[4]<=a[0].naturalHeight);
        }),item.c+'/'+key);
        if(extras.has(key))assert(await page.evaluate(()=>{
          const r=d.edition.views[view], pair=proofChoice();
          const cols=r.board||r.project?[0,1]:[0,2];
          return !pair.picked&&r.crops.length===(r.board||r.project?4:3)&&
            (r.project||r.samples>0)&&(r.project||r.board||!!r.source)&&
            frames.every((f,i)=>f.slice(1).join()===r.crops[cols[i]].join());
        }),item.c+'/'+key+' initial crops');
        if(extras.has(key)||/^Edition\/(Silver|Board|Mantle|Apron|Keyline|Inlet|Register)/.test(key)||key==='Edition/Hoop'||(elevation&&['Edition/Track','Edition/NoseLip','Edition/NoseRoot'].includes(key))||key==='Edition/Depth'||key==='Edition/Flow'||key.startsWith('Edition/Front')||key.startsWith('Edition/Wing')||key.startsWith('Edition/Joint')||key.startsWith('Edition/Mount')||key.startsWith('Edition/Datum')){
          const prev=await page.evaluate(()=>frames[0].slice(1,3).join(','));
          await page.locator('#compareTo').click();
          await page.waitForFunction(x=>$('images').dataset.wait==='false'&&frames&&frames[0].slice(1,3).join(',')!==x,prev,{timeout:30000});
          assert.equal(await page.locator('#compareTo').getAttribute('aria-pressed'),'true');
          if(extras.has(key))assert(await page.evaluate(()=>{
            const r=d.edition.views[view], pair=proofChoice();
            const cols=r.board||r.project?[2,3]:[1,2];
            if(r.primer&&pair.labels[1]!=='哑光白底漆')return false;
            if(r.port&&pair.labels[1]!== (r.board?'试件网格':'N · 内壁试件'))return false;
            if(r.project&&pair.labels[1]!=='叠加投影 · Halo')return false;
            if(r.solar&&pair.labels[0]!=='维修区光源')return false;
            if(r.single&&pair.labels[1]!==('选装横件'+(r.board?'网格':'')))return false;
            if(r.kit&&pair.labels[1]!== (r.board?'测试网格':'巴林测试配置'))return false;
            return pair.picked&&pair.cols.join()===cols.join()&&
              frames.every((f,i)=>f.slice(1).join()===r.crops[cols[i]].join());
          }),item.c+'/'+key+' comparison crops');
          if(key.startsWith('Edition/Mount')){
            assert(await page.evaluate(()=>{
              const q=d.edition.views[view];
              return q.bridge&&frames[1][1]===q.crops[2][0]&&frames[0][1]===q.crops[q.survey?0:1][0]&&
                (q.survey||$('caption').textContent.includes('13 个横坐标'));
            }),item.c+'/'+key);
          }
          if(key.startsWith('Edition/Datum')){
            assert(await page.evaluate(()=>{
              const r=d.edition.views[view];
              return r.datum&&frames[1][1]===r.crops[2][0]&&frames[0][1]===r.crops[r.survey?0:1][0]&&
                (r.survey?$('images').dataset.wait==='false':
                 r.measurements[1]<r.measurements[0]&&$('caption').textContent.includes('平均绝对偏差'))&&
                $('coatLead').textContent.includes(/Arc|Arch/.test(view)?'Halo':'鼻');
            }),item.c+'/'+key);
          }
          if(key.startsWith('Edition/Joint')){
            assert(await page.evaluate(()=>{
              const data=d.edition.views[view];
              return data.joint.flank[1]<data.joint.flank[0]&&data.joint.centre[1]<data.joint.centre[0]&&
                frames[1][1]===data.crops[2][0]&&frames[0][1]===data.crops[data.survey?0:1][0]&&
                $('caption').textContent.includes('法线夹角')&&$('coatLead').textContent.includes('Halo');
            }),item.c+'/'+key);
          }
          if(/^Edition\/(Board|Mantle|ApronClay|ApronZebra|InletClay|InletZebra)/.test(key)){
            assert(await page.evaluate(()=>{
              const q=d.edition.views[view], a=$('caption').textContent;
              return q.board&&proofChoice().labels[1]==='精修网格'&&a.includes('网格')&&
                frames[0][2]===q.crops[2][1]&&frames[1][1]===q.crops[3][0]&&
                (q.inlet?a.includes(code==='RB22'?'外肩':'下唇'):q.apron?a.includes('盖板'):q.mantle?a.includes('肩板'):(q.margin>0&&a.includes('余量')));
            }),item.c+'/'+key);
          }
          if(key.startsWith('Edition/Silver')||key.startsWith('Edition/Keyline')||/^Edition\/(Apron|Inlet|Register)(Side|Reverse|Bahrain|China)$/.test(key)){
            assert(await page.evaluate(()=>{
              const q=d.edition.views[view];
              if(view.startsWith('Register')){
                if(!q.register||!q.register[0].every((row,i)=>row[0]<q.register[1][i][0]))return false;
              }
              return (q.silver||q.apron||q.transfer||q.inlet)&&q.source&&proofChoice().labels[0]==='调整前'&&
                frames[0][1]===q.crops[1][0]&&frames[1][1]===q.crops[2][0];
            }),item.c+'/'+key);
          }
          if(key==='Edition/Depth'){
            assert(await page.evaluate(()=>frames[1][1]===d.edition.views.Depth.crops[3][0]&&
              $('caption').textContent.includes('最大高度差')&&proofChoice().labels[1]==='等比例设计外廓'));
          }
          await page.locator('#compareTo').click();
          await page.waitForFunction(x=>frames&&frames[0].slice(1,3).join(',')===x,prev);
        }
      }
      const links=await page.locator('#latestFiles a').evaluateAll(a=>a.map(el=>el.href));
      assert(links.length>=11&&links[0].endsWith('/'+item.c+'-Surface.blend'));
      assert(await page.locator('#latestFiles > a').count()>=2);
      assert(await page.locator('#latestFiles details a').count()>=links.length-3);
      await page.locator('#latestFiles summary').click();
      assert(await page.locator('#latestFiles details a').first().isVisible());
      await page.locator('#latestFiles summary').click();
      if(['AMR26','FW48','A526','VF-26','MCL40','R26'].includes(item.c))
        for(const s of ['-Flick.step','-Flick.json','-FlickPatch.npz'])assert(links.some(v=>v.endsWith('/'+item.c+s)));
      if(elevation){
        for(const ext of ['.webp','.json'])assert(links.some(v=>v.endsWith('/'+item.c+'-Elevation'+ext)));
        assert(links.some(v=>v.endsWith('/'+item.c+'-Surface.webp')));
      }
      if(fairing)for(const ext of ['.webp','.json','.step'])assert(links.some(v=>v.endsWith('/'+item.c+'-Fairing'+ext)));
      if(datum){
        for(const suffix of ['A526-Datum.step','A526-Datum.json','A526-DatumPatch.npz','A526-Datum.webp',
                              'DatumSurvey.json','DatumAngles.json','gp-alpine-7.webp']){
          assert(links.some(v=>v.endsWith('/'+suffix)),suffix);
        }
      }
      if(depth)for(const ext of ['.webp','.json'])assert(links.some(v=>v.endsWith('/'+item.c+'-Depth'+ext)));
      if(fairing){
        assert(links.some(v=>v.endsWith('/FairingProjection.json')));
        assert(links.some(v=>v.endsWith('/WheelTrace.json')));
        await page.locator('#traceJump').click();
        assert(await page.locator('#traceAudit').evaluate(el=>el.open&&el.contains(document.activeElement)));
        const chooseMeasurement=async (area,layer)=>{
          await page.locator('#traceArea [data-key="'+area+'"]').click();
          await page.locator('#traceMode [data-key="'+layer+'"]').click();
          await page.waitForFunction(([car,zone,style])=>{
            const s=$('traceCanvas').dataset;
            return s.car===car&&s.area===zone&&s.layer===style;
          },[item.c,area,layer],{timeout:12000});
          assert(await page.evaluate(()=>{
            const a=d.edition.trace,g=a.groups;
            return !$('traceAudit').hidden&&$('traceCanvas').width===2000&&
              $('traceCanvas').clientWidth>100&&!$('traceReport').textContent.includes('读取')&&
              $('traceKey').hidden===($('traceCanvas').dataset.layer==='photo'||$('traceCanvas').dataset.area==='hubs')&&
              g.root.points.length===7&&g.crest.points.length===12&&g.window.points.length===7&&
              [g.root,g.crest,g.top,g.lower,g.window].every(x=>Number.isFinite(x.mae)&&x.max>=x.mae)&&
              document.querySelectorAll('#traceToolbar [aria-pressed=true]').length===3;
          }));
        };
        for(const pair of [['all','photo'],['hubs','error'],['root','line'],['halo','error'],['crest','line']])
          await chooseMeasurement(...pair);
        if(!preview||await page.locator('#tracePose [data-key="mesh"]').count()){
          await page.locator('#tracePose [data-key="mesh"]').click();
          await page.waitForFunction(()=>$('traceCanvas').dataset.pose==='mesh'&&$('traceCanvas').dataset.car===code);
          for(const area of ['root','crest','halo']){
            await chooseMeasurement(area,'line');
            assert(await page.evaluate(()=>{
              const g=d.edition.trace.mesh.groups;
              return $('traceCanvas').dataset.pose==='mesh'&&$('traceCalibration').textContent.includes('三角面')&&
                $('traceReport').textContent.includes('点可见')&&Object.values(g).every(m=>
                  m.points.filter(row=>row[3]==='clear').length===m.visible.count);
            }),item.c+'/'+area);
          }
          await chooseMeasurement('crest','error');
          assert(await page.locator('#traceReport').evaluate(el=>el.textContent.includes('最大偏差')));
        }
        for(const pose of ['original','wheel']){
          await page.locator('#tracePose [data-key="'+pose+'"]').click();
          await page.waitForFunction(p=>$('traceCanvas').dataset.car===code&&$('traceCanvas').dataset.pose===p,pose);
          assert(await page.evaluate(()=>$('traceCalibration').textContent.includes('轮圈')&&
             (d.edition.trace.wheel.review.length>0)===(code==='A526')));
        }
        if(datum){
          for(const pose of ['prior','japan','datum']){
            await page.locator('#tracePose [data-key="'+pose+'"]').click();
            await page.waitForFunction(p=>$('traceCanvas').dataset.car===code&&$('traceCanvas').dataset.pose===p,pose);
            const jp=pose!=='datum';
            assert(await page.evaluate(j=>{
              const a=d.edition.trace;
              return ['root','hubs'].every(t=>document.querySelector('#traceArea [data-key="'+t+'"]').hidden===j)&&
                $('traceCalibration').textContent.includes(j?'日本站':'轮圈')&&
                a.datum.arch<a.wheel.arch&&['top','lower','crest'].every(k=>
                  a.oblique.after.groups[k].mae<a.oblique.before.groups[k].mae&&
                  a.datum.groups[k].mae<a.wheel.groups[k].mae);
            },jp));
            await chooseMeasurement('halo','error');
            await chooseMeasurement('all','line');
            await chooseMeasurement('crest','photo');
          }
        }
        if(links.some(v=>v.endsWith('/Secondary.json'))){
          await page.locator('#tracePose [data-key="facing"]').click();
          await page.waitForFunction(()=>$('traceCanvas').dataset.car===code&&$('traceCanvas').dataset.pose==='facing');
          for(const pair of [['all','photo'],['crest','line'],['crest','error'],['halo','error']]){
            await chooseMeasurement(...pair);
            assert(await page.evaluate(()=>{
              const g=d.edition.trace.extra,s=$('traceCanvas').dataset;
              return s.pose==='facing'&&['root','hubs'].every(k=>document.querySelector('#traceArea [data-key="'+k+'"]').hidden)
                &&g.trials.length===8&&g.halo.points.length===4&&g.nose.points.length>=4&&g.nose.points.length<=6
                &&$('traceCalibration').textContent.includes('八组机位')&&$('traceKey').lastElementChild.hidden
                &&(s.layer!=='error'||$('traceReport').textContent.includes('白圈'));
            }));
          }
          await page.locator('#tracePose [data-key="wheel"]').click();
          await page.waitForFunction(()=>$('traceCanvas').dataset.car===code&&$('traceCanvas').dataset.pose==='wheel');
          assert(await page.evaluate(()=>!$('traceKey').lastElementChild.hidden));
          if(await page.evaluate(()=>!!d.edition.trace.supports)){
            const key=item.c==='A526'?'datum':'wheel';
            await chooseMeasurement('mount','line');
            assert(await page.evaluate(k=>!$('traceMode').hidden&&$('traceKey').classList.contains('supports')&&
              $('traceKey').children.length===3&&$('traceReport').textContent.includes('支座露出')&&
              $('traceCanvas').dataset.pose===k&&Array.from($('tracePose').children).filter(b=>!b.hidden).length===2,key));
            await chooseMeasurement('mount','photo');
            await chooseMeasurement('mount','error');
            assert(await page.evaluate(()=>$('traceKey').children.length===4&&
              $('traceCalibration').textContent.includes('虚线')));
            await page.locator('#tracePose [data-key="facing"]').click();
            await page.waitForFunction(()=>$('traceCanvas').dataset.pose==='facing'&&$('traceCanvas').dataset.area==='mount');
            assert(await page.evaluate(()=>{
              const z=d.edition.trace.supports.angle;
              return $('traceReport').textContent.includes('支座露出')&&
                (code!=='MCL40'||(z.measured.installedBlocked===0&&$('traceReport').textContent.includes('透空区')))&&
                (code!=='AMR26'||(z.visible===0&&$('traceReport').textContent.includes('0.0%')))&&
                z.samples>0&&z.contours.isolated.length;
            }));
            await chooseMeasurement('halo','line');
            assert(await page.evaluate(()=>!$('traceKey').classList.contains('supports')&&
              $('traceKey').firstElementChild.textContent==='实拍测点'&&$('traceKey').lastElementChild.hidden));
            await page.locator('#tracePose [data-key="wheel"]').click();
            await page.waitForFunction(()=>$('traceCanvas').dataset.pose==='wheel');
          }else assert(preview);
        }else assert(preview);
        await page.locator('#traceAudit summary').click();
      }
      if(item.c==='W17')assert(links.some(v=>v.endsWith('/W17-Foil.webp')));
      if(item.c==='A526')assert(links.some(v=>v.endsWith('/A526-NoseStations.webp')));
      for(const suffix of ['-Wing.webp','-Wall.step','-Wall.json','-WallPatch.npz','-WingPrint.png','-NoseHalo.webp','-Cowl.step','-NosePrint.png','-Brow.step','-Brow.json','-Under.step','-Under.json','-Complete.json'])
        assert(links.some(s=>s.endsWith('/'+item.c+suffix)));
      if(item.c==='SF-26')assert(links.some(s=>s.endsWith('/SF-26-Pylons.step')));
      for(const image of ['Reflectors','ArchInk','WingInk'])assert(links.some(s=>s.endsWith('/'+image+'.webp')));
      for(const href of links)assert(fs.statSync(fileURLToPath(href)).size>20,href);
    }
    if(hasCurrent){
      await go('W17/Edition/Hoop');
      await page.locator('#readCoat summary').click();
      assert.match(await page.locator('#coatLead').innerText(),/Halo/);
      for(const part of ['tub','hood','pod','front','floor','rear','wheel','tyre','nose','halo']){
        await page.locator('#readAreas [data-key="'+part+'"]').click();
        assert(await page.evaluate(key=>{
          const chip=document.querySelector('#readAreas [aria-pressed=true]');
          return chip.dataset.key===key&&$('coatLead').textContent.includes(chip.textContent)&&
            Array.from($('coatRows').children).every((r,i)=>{
              const row=d.edition.swatches[key].rows[i];
              const bar=r.querySelector('.lightTrack');
              return r.getAttribute('aria-label').includes(row.rgb.map(Math.round).join(', '))&&
                bar.querySelectorAll('b').length===3&&Math.abs(parseFloat(bar.firstChild.style.left)-row.light[0])<.01;
            });
        },part));
      }
      await page.locator('#readCoat summary').click();
      await page.locator('#depths summary').click();
      let was=await page.locator('#sectionReadout').textContent();
      await page.locator('#station').press('ArrowRight');
      let now=await page.locator('#sectionReadout').textContent();
      assert.notEqual(was,now);
      assert.match(now,/mm/);
      await page.locator('#depths summary').click();
      await page.locator('#switch').click();
      await page.locator('#expand').click();
      assert(await page.locator('#drag').isVisible()&&await page.locator('#loupe').isVisible());
      await page.locator('#wipe').press('ArrowLeft');
      await page.keyboard.press('Escape');
      for(const [width,height] of [[1440,948],[390,844]]){
        await page.setViewportSize({width,height});
        await go('W17/Edition/NoseRoot');
        await go('W17/Edition/Hoop');
        if(proof){
          const dest=path.join(path.dirname(pagePath),'surface-'+width+'.png');
          assert.equal(path.basename(path.dirname(dest)),'preview');
          assert(!fs.existsSync(dest)||fs.lstatSync(dest).isFile());
          await page.evaluate(()=>scrollTo(0,0));
          await page.screenshot({path:dest,fullPage:false,animations:'disabled'});
        }
      }
      await page.setViewportSize({width:1440,height:1000});
    }
    if(flags.includes('--surface')){
      assert.deepEqual(errors,[]);
      console.log('Current sheets',edition.length,'routes',visited.length);
      return;
    }
    await go('W17/Photo/Full');
    const seatProof=async(car)=>{
      const toggle=page.locator('#seats summary');
      await toggle.click();
      for(const mode of [0,1,2,1]){
        await page.locator('#seatMode button[data-mode="'+mode+'"]').click();
        await page.waitForFunction(key=>document.querySelector('#seatImage').dataset.loaded===key,car+'-'+mode);
        assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1));
      }
      await toggle.click();
    };
    const checkMounted=async item=>{
      const stages=item.menu.filter(s=>s.startsWith('Fitted/'));
      const hasPhoto=await page.evaluate(c=>!!D[c].rear?.photo,item.c);
      const cap=await page.evaluate(c=>!!D[c].cap,item.c);
      const extra=await page.evaluate(c=>D[c].front?.pairs||[],item.c);
      const exportSet=await page.evaluate(c=>{const q=D[c];return [q.display,q.glb,q.buffer,...(q.inset?[q.inset]:[])]},item.c);
      for(const file of exportSet)assert(fs.statSync(fileURLToPath(file)).size>1000,file);
      const installed=JSON.parse(fs.readFileSync(fileURLToPath(exportSet[0]),'utf8'));
      assert.deepEqual(installed.buffers.slice(0,2).map(b=>b.uri),exportSet.slice(1,3).map(u=>path.basename(fileURLToPath(u))));
      if(!preview){
        assert.equal(cap,item.c==='MCL40');
        assert.equal(extra.length,({MCL40:5,W17:10,AMR26:15,RB22:5})[item.c]||0);
        assert.equal(stages.length,(hasPhoto?6:5)+(cap?5:0)+extra.length);
        assert(await page.evaluate(c=>D[c].holdout.edges.count>0,item.c));
      }
      for(const step of stages){
        await go(item.c+'/'+step);
        const info=await page.evaluate(()=>{
          const [a,b]=frames;
          return {ok:frames.every(([im,x,y,w,h])=>x>=0&&y>=0&&w>0&&h>0&&
                   x+w<=im.naturalWidth+.01&&y+h<=im.naturalHeight+.01),
                  aspect:Math.abs(a[3]/a[4]-b[3]/b[4]),
                  distinct:a[0]!==b[0]||a[1]!==b[1]||a[2]!==b[2],
                  trim:trimFrame(),cap:capFrame(),offset:[a[1],b[1],a[2],b[2]],
                  row:b[2]>=proofSet().height,
                  url:document.querySelector('#png').href,
                  ref:proofSet().url};
        });
        assert(info.ok&&info.distinct&&info.aspect<.0001,item.c+' '+step+' '+JSON.stringify(info));
        assert.equal(info.url,info.ref);
        if(info.trim){
          const n=extra.indexOf(step.split('/')[1].slice(4));
          assert(n>=0);
          assert.deepEqual(info.offset,[0,1440,n*810,n*810]);
        }else if(info.cap){
          const n=['Crown','Socket','Resin','Stripes','Topology'].indexOf(step.split('/')[1]);
          assert(n>=0);
          assert.deepEqual(info.offset,[0,1440,n*810,n*810]);
        }else assert.equal(info.row,!['Fitted/Build','Fitted/Edge'].includes(step));
        assert(fs.statSync(fileURLToPath(info.url)).size>1000);
      }
      if(stages.includes('Fitted/Build')){
        await go(item.c+'/Photo/Full');
        assert(await page.evaluate(()=>frames[1][0].src===(d.front?.side.url||d.cap?.side.url||d.installed.side.url)&&frames[1][2]===0&&frames[1][4]===d.installed.side.height));
      }
    };
    const checkRoll=async car=>{
      const rec=await page.evaluate(c=>D[c].roll,car);
      assert(rec&&rec.count>0&&rec.mae[1]<rec.mae[0]&&rec.radius>0);
      assert.equal(await page.locator('#workshop').isVisible(),!!rec.workshop);
      assert.equal(await page.locator('#finish').isVisible(),!!rec.finish);
      assert(rec.step&&(preview||rec.plate&&rec.finish&&rec.workshop));
      const front=await page.evaluate(c=>!!D[c].front,car);
      assert.equal(await page.locator('#inset').isVisible(),front||car==='MCL40');
      assert.equal(await page.locator('#finish').getAttribute('href'),rec.finish);
      assert(rec.finish.endsWith(car+(front?'-Front.blend':car==='MCL40'?'-Nose.blend':'-Finish.blend')));
      for(const uri of [rec.step,rec.plate,rec.workshop,rec.finish].filter(Boolean))
        assert(fs.statSync(fileURLToPath(uri)).size>1000,uri);
      if(!rec.plate)return;
      assert.deepEqual(rec.region.slice(2).map((v,i)=>v-rec.region[i]),[266,112]);
      const toggle=page.locator('#rollStudy summary');
      await toggle.click();
      for(const name of ['Base','Curl','Cure','Zebra','Sweep']){
        await page.locator('#rollMode button[data-key="'+name+'"]').click();
        await page.waitForFunction(v=>['rollActual','rollPlate'].every(k=>document.getElementById(k).dataset.loaded===v),car+'-'+name);
        await page.locator('#rollSamples').setChecked(name==='Base'||name==='Curl');
        assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
      }
      assert.match(await page.locator('#rollCaption').textContent(),/太阳方向/);
      await toggle.click();
    };
    const testRear=async car=>{
      const rec=await page.evaluate(c=>D[c].rear,car);
      if(preview&&!rec)return;
      assert(rec&&rec.size>=27&&rec.size<=31);
      if(rec.article)assert.equal(rec.article,JSON.parse(fs.readFileSync(path.join(__dirname,'forebody_aft.json'),'utf8')).cars[car].page);
      assert(Math.abs(rec.visible.new-rec.observed)<Math.abs(rec.visible.old-rec.observed));
      for(const uri of [rec.step,rec.photo,rec.before,rec.after,rec.plate,rec.assembly].filter(Boolean)){
        assert(fs.statSync(fileURLToPath(uri)).size>1000,uri);
      }
      const toggle=page.locator('#tailStudy summary');
      await toggle.click();
      await page.locator('#tailObserved').waitFor({state:'visible',timeout:5000});
      assert.match(await page.locator('#tailObserved').textContent(),/\d/);
      assert.equal(await page.locator('#rearScene').isVisible(),!!rec.assembly);
      if(rec.photo){
        for(const [key,lamp]of [['old',0],['new',1],['new',0]]){
          await page.locator('#rearMode button[data-key="'+key+'"]').click();
          await page.locator('#rearLamp').setChecked(!!lamp);
          await page.waitForFunction(k=>['tailTrace','tailPhoto'].every(id=>document.getElementById(id).dataset.loaded===k),
                                     car+'-'+key+'-'+lamp);
          assert.match(await page.locator('#rearError').textContent(),/偏差 .*px/);
        }
      }else{
        await page.waitForFunction(k=>document.getElementById('rearDirection').dataset.loaded===k,car);
      }
      if(rec.plate){
        for(const name of ['Stock','Fit','Zebra','Eye','Service']){
          await page.locator('#rearStage button[data-key="'+name+'"]').click();
          await page.waitForFunction(k=>document.getElementById('rearParts').dataset.loaded===k,car+'-'+name);
          assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
        }
      }else assert(preview);
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
      await toggle.click();
    };
    if(!preview)assert.equal(rows.reduce((n,r)=>n+r.seats,0),59);
    const measurements=await page.evaluate(()=>[Object.values(D).flatMap(c=>c.evidence).length,
      Object.values(D).flatMap(c=>c.evidence.filter(p=>p.photo)).length,
      Object.values(D).flatMap(c=>c.evidence.filter(p=>p.usable)).length,
      Object.values(D).flatMap(c=>c.secondary.values).length]);
    assert.deepEqual(measurements,[109,52,37,36]);
    const span=async car=>{
      const toggle=page.locator('#measure summary');
      await toggle.click();
      await page.waitForFunction(k=>document.getElementById('caliper').dataset.car===k,car,{timeout:10000});
      assert(await page.locator('#spanStudy').isVisible());
      assert((await page.locator('#spanTable tr').count())>2);
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
      assert.match(await page.locator('#secondary').textContent(),/768/);
      await toggle.click();
    };
    for(const item of rows){
      for(const file of item.files)assert(fs.statSync(fileURLToPath(file)).size>1000,file);
      if(!preview){assert.equal(item.shots,33);assert.equal(item.files.length,52)}
      await checkMounted(item);
      await go(item.c+'/Photo/Lens');
      await checkRoll(item.c);
      await testRear(item.c);
      assert.match(await page.locator('#comment').textContent(),/独立检查/);
      const changed=await page.evaluate(()=> {
        // Measure just the two projected curves without reading local photographs.
        const pixels=[true,false].map(first=>{
          const buf=document.createElement('canvas');
          buf.width=710;buf.height=d.frame[1]-6;
          lensPlot(buf.getContext('2d'),buf.width,buf.height,1,first);
          return buf;
        });
        const w=Math.min(...pixels.map(p=>p.width)),h=Math.min(...pixels.map(p=>p.height));
        const [a,b]=pixels.map(c=>c.getContext('2d').getImageData(0,0,w,h).data);
        let n=0;
        for(let i=0;i<a.length;i+=4)if(Math.abs(a[i]-b[i])+Math.abs(a[i+2]-b[i+2])>60)n++;
        return n/(w*h);
      });
      assert(changed>.0005&&changed<.1,item.c+' lens overlay '+changed);
      await page.locator('#mechanism summary').click();
      for(const key of ['front-left','front-right','rear-right','rear-left']){
        await page.locator('#corners button[data-key="'+key+'"]').click();
        assert.equal(await page.locator('#slices polygon').count(),6);
        assert.match(await page.locator('#rigTilt').textContent(),/推杆|拉杆/);
      }
      for(const [key,frame] of [['Home',1],['End',25]]){
        await page.locator('#rigRange').press(key);
        assert.equal(await page.locator('#rigFrame').textContent(),'第 '+frame+' 帧');
        const readouts=await page.locator('#travel output').allTextContents();
        assert.equal(readouts.length,6);
        assert.equal(readouts.filter(s=>s==='固定').length,['W17','AMR26'].includes(item.c)?3:2);
        assert.equal(parseFloat(readouts[5])>0,frame===25);
      }
      await page.locator('#mechanism summary').click();
      await go(item.c+'/Photo/Window');
      if(!partial){
        await go(item.c+'/Compared/Window');
        await go(item.c+'/Angle/Nose');
        if(['W17','R26','MCL40','FW48'].includes(item.c))await span(item.c);
        await go(item.c+'/Cuts/A-145');
        const dense=await page.evaluate(()=>Object.keys(d.profile.new.sections).length===59);
        if(!preview)assert(dense);
        if(dense){
          assert(await page.evaluate(()=>{
            const p=d.profile;
            return keys.length===59&&keys.every((key,i)=>{
              const a=p.old.sections[key],b=p.new.sections[key],m=d.survey.cuts[key];
              return a.edge.length===128&&b.edge.length===128&&a.h>0&&b.h>0&&m.worstMM<.02&&
                     (!i||b.x>p.new.sections[keys[i-1]].x);
            })&&p.new.sections.A940.arch?.length>0&&p.old.arc.length>=3&&p.new.arc.length>=3;
          }),item.c);
          for(const k of ['N5','N10','N160','A940'])await go(item.c+'/Cuts/'+k);
          await page.locator('#zoomCut').click();
          assert.equal(await page.locator('#zoomCut').getAttribute('aria-pressed'),'true');
          assert.match(await page.locator('#caption').textContent(),/Halo/);
          await page.locator('#zoomCut').click();
        }
        if(!preview)for(const key of ['Whole/fore45','Mechanical/caliper','Mechanical/noseTravel','Mechanical/LinkageTravel']){
          await go(item.c+'/'+key);
          if(key.includes('Travel')){
            assert.equal(await page.locator('#switch').isVisible(),true);
            assert.match(await page.locator('#right').textContent(),/25/);
          }
        }
      }
    }
    const references=JSON.parse(fs.readFileSync(path.join(__dirname,'forebody_aft.json'),'utf8')).cars;
    for(const [id,item] of await page.locator('a:not([hidden])').evaluateAll(as=>as.map(a=>[a.id,a.href]))){
      if(id==='rearReport'&&item.startsWith('https://')){
        assert.equal(item,references[rows.at(-1).c].page);
        continue;
      }
      assert(fs.existsSync(fileURLToPath(item)),item);
    }
    const keys=rows[0].menu;
    for(const key of keys)if(!partial||!key.includes('Full'))await go('W17/'+key);
    await go('W17/Cuts/A-145');
    const cutStart=Number(await page.locator('#cut').inputValue());
    await page.locator('#cut').press('ArrowRight');
    assert.equal(Number(await page.locator('#cut').inputValue()),cutStart+1);
    assert.equal(await page.evaluate(()=>document.body.dataset.ready),await page.evaluate(()=>location.hash.slice(1)));
    await go('W17/Angle/Nose');
    for(const id of ['edges','occluded','original','points'])await page.locator('#'+id).check();
    await page.locator('#spots button').first().click();
    assert((await page.locator('#spot').textContent()).includes('px'));
    await go('FW48/Compared/Window');
    await page.locator('#sample').check();
    await page.locator('#miss').check();
    const snap=async()=>{
      if(proof){
        const trial=path.join(path.dirname(pagePath),'desk-trial.png');
        assert(path.basename(path.dirname(trial))==='preview');
        assert(!fs.existsSync(trial)||fs.lstatSync(trial).isFile());
        await page.evaluate(()=>scrollTo(0,0));
        await page.screenshot({path:trial,fullPage:true,animations:'disabled'});
      }
    };
    await snap();
    await page.locator('#switch').click();
    await page.locator('#wipe').press('ArrowRight');
    await page.locator('#expand').click();
    assert(await page.locator('#drag').isVisible()&&await page.locator('#loupe').isVisible());
    await page.locator('#centre').click();
    await page.keyboard.press('Escape');
    for(const item of rows.filter(r=>r.seats)){
      await go(item.c+'/Photo/Full');
      await seatProof(item.c);
    }
    await page.setViewportSize({width:390,height:844});
    if(!preview||rows.find(r=>r.c==='AMR26').menu.includes('Fitted/TrimFencePaint')){
      for(const route of ['W17/Fitted/TrimFootMesh','MCL40/Fitted/TrimFence',
                           'RB22/Fitted/TrimTipBands','AMR26/Fitted/TrimFencePaint']){
        await go(route);
        assert(await page.evaluate(()=>{
          const picks=selector=>document.querySelectorAll(selector+' button[aria-pressed=true]').length;
          return picks('#zones')===1&&picks('#views')===1&&document.querySelector('#views').children.length<=5;
        }));
      }
      const chooseZone=async(key,label)=>{
        await page.locator('#zones button[data-key="'+key+'"]').click();
        await page.waitForFunction(x=>document.body.dataset.ready===x,label,{timeout:15000});
        await go(label);
      };
      await chooseZone('Tip','AMR26/Fitted/TrimTipPaint');
      await chooseZone('Foot','AMR26/Fitted/TrimFootPaint');
      await page.goBack();
      await page.waitForFunction(()=>document.body.dataset.ready==='AMR26/Fitted/TrimTipPaint');
      await page.locator('#cars button[data-key="MCL40"]').click();
      await page.waitForFunction(()=>document.body.dataset.ready==='MCL40/Fitted/Resin');
      await chooseZone('Fence','MCL40/Fitted/TrimFencePaint');
      await page.setViewportSize({width:360,height:780});
      await go('AMR26/Fitted/TrimFootWhite');
      assert(await page.evaluate(()=>document.getElementById('zones').clientHeight<=74));
      if(proof)await snap();
      if(+await page.locator('#cut').getAttribute('max')===58){
        await go('AMR26/Cuts/A940');
        await page.locator('#zoomCut').click();
        await page.locator('#cut').press('Home');
        assert.equal(await page.evaluate(()=>document.body.dataset.ready),'AMR26/Cuts/N5');
        await page.locator('#zoomCut').click();
        await go('AMR26/Cuts/A940');
        if(proof)await snap();
      }
      await page.setViewportSize({width:390,height:844});
    }
    for(const route of ['W17/Photo/Full','W17/Photo/Lens','RB22/Photo/Nose','A526/Compared/Wheel',
      'AMR26/Angle/Nose','W17/Whole/front','W17/Whole/arch',preview?'W17/Whole/archWire':'AMR26/Whole/archWire',
      'W17/Mechanical/caliper','W17/Mechanical/noseTravel','W17/Mechanical/LinkageTravel','W17/Study/Bands','R26/Cuts/A-145','FW48/Compared/Window']){
      await go(route);
    }
    await span('FW48');
    await testRear('FW48');await checkRoll('FW48');
    await go('W17/Photo/Nose');await testRear('W17');
    await go('FW48/Compared/Window');
    if(rows.find(r=>r.c==='FW48').seats)await seatProof('FW48');
    await page.locator('#down').click();
    await page.waitForFunction(()=>document.body.dataset.ready==='VCARB-03/Compared/Window');
    const checkArc=async(c,which)=>{
      const button=page.locator('#archZone [data-key="'+which+'"]');
      await button.click();
      assert.equal(await button.getAttribute('aria-pressed'),'true');
      assert(await page.evaluate(([code,which,preview])=>{
         const pair=Array.from(document.querySelectorAll('#archPairs svg'));
         const data=D[code].arc;
         return pair.length===2&&pair[0].getAttribute('viewBox')===pair[1].getAttribute('viewBox')&&
            pair.every(el=>el.clientWidth>250&&el.clientHeight>120&&el.querySelectorAll(':scope>path[fill-rule]').length>=6)&&
            !!pair[0].querySelector('path[fill="url(#hatchConflict)"]')&&!pair[1].querySelector('path[fill="url(#hatchConflict)"]')&&
            data.y===1.25&&data.before>1000&&data.after<1&&Object.keys(data.downloads).length>=(preview?3:5)&&
            document.querySelector('#archCaption').textContent.includes(code)&&fitZone===which&&
            document.documentElement.scrollWidth<=innerWidth;
      },[c,which,preview]),c+' '+which);
    };
    await page.evaluate(()=>{location.hash='W17/Cuts/A780/Fit'});
    await page.waitForFunction(()=>document.querySelector('#archSeat').open&&document.body.dataset.ready==='W17/Cuts/A780');
    for(const row of rows){
      await go(row.c+'/Cuts/A780');
      for(const which of ['Root','Top','All'])await checkArc(row.c,which);
    }
    await page.setViewportSize({width:1440,height:1000});
    await go('W17/Cuts/A780');
    await checkArc('W17','Root');
    if(proof){
      const trial=path.join(path.dirname(pagePath),'desk-trial.png');
      assert(path.basename(path.dirname(trial))==='preview'&&(!fs.existsSync(trial)||fs.lstatSync(trial).isFile()));
      await page.locator('#archSeat').screenshot({path:trial,animations:'disabled'});
    }
    await page.setViewportSize({width:360,height:780});
    await checkArc('W17','Top');
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({cars:rows.length,checks:visited.length,views:keys.length,
           measurements,seats:rows.reduce((n,r)=>n+r.seats,0),mobile:true,offline:true,overflow:0,errors:errors.length}));
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
