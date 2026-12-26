// Run the official Khronos validator on each embedded glTF asset.
const validator = require('gltf-validator');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {createHash} = require('node:crypto');
const {grid:cars,track,stem,modelVariants}=require('./desktop-series.cjs');

// The comparison is only useful when changing the recipe cannot change
// the paint pattern, sponsor lettering, UVs, geometry or camera subject.
function proof(bytes, index) {
    const length=bytes.readUInt32LE(12);
    const description=JSON.parse(bytes.subarray(20,20+length));
    function payload(viewIndex){
        const v=description.bufferViews[viewIndex];
        return bytes.subarray(28+length+v.byteOffset,28+length+v.byteOffset+v.byteLength);
    }
    const fixed=createHash('sha256');
    for(const access of description.accessors)fixed.update(payload(access.bufferView));
    const rm=createHash('sha256');
    for(const [i,map] of description.images.entries()){
        const png=payload(map.bufferView);
        assert.equal(png.readUInt32BE(16),4096);
        assert.equal(png.readUInt32BE(20),4096);
        (i%2?rm:fixed).update(png);
    }
    assert.equal(description.meshes.length,12);
    assert.equal(description.images.length,4);
    assert.equal(description.extensionsUsed.includes('KHR_materials_iridescence'),[3,4].includes(index));
    return [fixed.digest('hex'),rm.digest('hex')];
}

// Khronos treats some material extensions as informational. Check their
// declared wiring as well as the binary header before running the validator.
function trackProof(bytes, car, settings) {
    const size=bytes.readUInt32LE(12);
    assert.equal(bytes.toString('ascii',0,4),'glTF');
    assert.equal(bytes.readUInt32LE(4),2);
    assert.equal(bytes.readUInt32LE(8),bytes.length);
    assert.equal(bytes.toString('ascii',16,20),'JSON');
    assert.equal(bytes.toString('ascii',24+size,28+size),'BIN\0');
    const doc=JSON.parse(bytes.subarray(20,20+size));
    const binary=bytes.readUInt32LE(20+size);
    assert.equal(binary+size+28,bytes.length);
    assert.deepEqual(doc.buffers,[{byteLength:binary}]);
    assert.deepEqual(doc.asset.extras,{atelierSeries:'track',code:car.code});
    assert.equal(doc.scenes[doc.scene].name,car.team+' '+car.code);
    assert.equal(doc.meshes.length,12);
    const variants='KHR_materials_variants',coat='KHR_materials_clearcoat',film='KHR_materials_iridescence';
    const mixes=settings?[]:car.mixes;
    assert.equal(mixes.length,settings?0:3);
    assert.deepEqual(doc.extensions[variants].variants,[{name:car.special},{name:'Season'},
        ...mixes.map(m=>({name:m.name,extras:{...m,livery:'season'}}))]);
    const factory=settings||{recipe:car.finish,gloss:car.gloss};
    const choices=[factory,factory,...mixes],layers=['circuit','season',...mixes.map((_,i)=>'mix'+(i+1))];
    const masks=layers.filter((_,i)=>[3,4].includes(choices[i].recipe)).map(name=>name+'-film');
    const names=[...layers.flatMap(name=>[name,name+'-rm']),...masks];
    assert.equal(doc.extensionsUsed.includes(film),masks.length>0);
    assert.deepEqual(doc.images.map(image=>image.name),names);
    assert.deepEqual(doc.textures,names.map((_,source)=>({source})));
    let edge;
    for(const [i,image] of doc.images.entries()){
        assert.deepEqual(image,{name:names[i],mimeType:'image/png',bufferView:i});
        const {byteOffset,byteLength}=doc.bufferViews[i];
        const png=bytes.subarray(size+28+byteOffset,size+28+byteOffset+byteLength);
        const mask=i>=2*choices.length;
        assert.equal(png.subarray(0,8).toString('hex'),'89504e470d0a1a0a');
        if(i===0){
            edge=png.readUInt32BE(16);
            if(settings)assert.equal(edge,settings.edge===3840?6144:4096);
            else assert([6144,8192].includes(edge),'Unexpected circuit atlas size');
        }
        assert.equal(png.readUInt32BE(16),mask?edge/2:edge);
        assert.equal(png.readUInt32BE(20),mask?edge/2:edge);
        assert.equal(png[24],8);
        assert.equal(png[25],mask?0:6);
    }
    const mappings=choices.map(({recipe,gloss},i)=>{
        const name='Livery.'+layers[i];
        const material=doc.materials.findIndex(m=>m.name===name);
        assert(material>=0,name);
        const {pbrMetallicRoughness:pbr,extensions}=doc.materials[material];
        const rm={index:2*i+1};
        assert.deepEqual(pbr,{baseColorTexture:{index:2*i},metallicRoughnessTexture:rm});
        assert.deepEqual(extensions[coat],{clearcoatTexture:rm,clearcoatRoughnessTexture:rm,
            clearcoatFactor:1,clearcoatRoughnessFactor:.318+.417*(1-gloss/100)});
        const thin=[3,4].includes(recipe);
        assert.equal(film in extensions,thin);
        if(thin)assert.deepEqual(extensions[film],{iridescenceTexture:{index:names.indexOf(layers[i]+'-film')},
            iridescenceFactor:recipe===3 ? .43 : .89,iridescenceIor:recipe===3 ? 1.38 : 1.34,
            iridescenceThicknessMaximum:recipe===3?276:380});
        return {material,variants:[i]};
    });
    let painted=0;
    for(const mesh of doc.meshes)for(const p of mesh.primitives){
        const used=p.extensions?.[variants];
        if(!doc.materials[p.material].name.startsWith('Livery.')){
            assert(!used,'Bare components and tyres cannot switch paints');
            continue;
        }
        assert.equal(p.material,mappings[0].material);
        assert('TEXCOORD_0' in p.attributes);
        assert.deepEqual(used?.mappings,mappings);
        painted++;
    }
    assert(painted>0);
}

async function check(dir) {
    const paired = process.argv.includes('--finishes');
    const custom = process.argv.includes('--captures');
    assert(!paired||!custom,'Select only one set of cars');
    assert(!paired||!track,'The six finish proofs belong to Studio');
    const stems=cars.map(stem);
    const captures=[];
    let names=paired?['enamel','satin','metal','pearl','flip','chrome']:stems;
    if(custom){
        // Match only the captures selected for the catalogue. Other folders
        // in Renders may contain personal variants.
        const data=JSON.parse(fs.readFileSync(path.join(dir,'Checks/Cameras.json'),'utf8'));
        names=data.captures.map(({folder,stem,settings})=>{
            assert(stems.includes(stem)&&/^[\w -]+$/.test(folder));
            assert.equal(stem,stems[cars.findIndex(x=>x.id===settings.team)]);
            assert.equal(settings.series??'studio',track?'track':'studio');
            captures.push(settings);
            return 'Renders/'+folder+'/'+stem;
        });
        assert(names.length>0&&new Set(names).size===names.length);
    }
    const output = {}, shared = new Set(), finishes = new Set();
    for (const [index,name] of names.entries()) {
        const file = name + '.glb';
        const bytes = fs.readFileSync(path.join(dir, file));
        if(paired){
            const [fixed,rm]=proof(bytes,index);
            shared.add(fixed);
            finishes.add(rm);
        }
        if(!paired){
            const settings=captures[index];
            const car=settings?cars.find(c=>c.id===settings.team):cars[index];
            if(track)trackProof(bytes,car,settings);
            else modelVariants(path.join(dir,file),car);
        }
        const report = await validator.validateBytes(bytes, {uri: file, maxIssues: 100});
        const {numErrors, numWarnings, numInfos, numHints, messages} = report.issues;
        console.log(file, {numErrors, numWarnings, numInfos, numHints});
        if (numErrors || numWarnings) {
            console.error(messages.slice(0, 5));
            process.exitCode = 1;
        }
        output[file] = report;
    }
    if(paired){
        assert.equal(shared.size,1,'Geometry, UV coordinates and pigment must be identical');
        assert.equal(finishes.size,names.length,'Each coating must use different surface parameters');
        console.log('PASS: shared geometry, UVs and pigment, six distinct roughness/metallic maps');
    }
    fs.writeFileSync(path.join(dir,custom?'Checks/CaptureValidation.json':'Validation.json'),
        JSON.stringify(output,null,2)+'\n');
}

if(require.main===module)check(process.argv[2]).catch(e => { console.error(e); process.exitCode = 1 });
module.exports={trackProof,proof};
