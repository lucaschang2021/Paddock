// Run the official Khronos validator on each embedded glTF asset.
const validator = require('gltf-validator');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {createHash} = require('node:crypto');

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

async function check(dir) {
    const cars = JSON.parse(fs.readFileSync(path.join(__dirname, '../../Paddock/Resources/Atelier.json'), 'utf8'));
    const paired = process.argv.includes('--finishes');
    const custom = process.argv.includes('--captures');
    assert(!paired||!custom,'Select only one set of cars');
    const stems=cars.map(c=>c.code.replaceAll(' ', '-'));
    let names=paired?['enamel','satin','metal','pearl','flip','chrome']:stems;
    if(custom){
        // Match only the captures selected for the catalogue. Other folders
        // in Renders may contain personal variants.
        const data=JSON.parse(fs.readFileSync(path.join(dir,'Checks/Cameras.json'),'utf8'));
        names=data.captures.map(({folder,stem,settings})=>{
            assert(stems.includes(stem)&&/^[\w -]+$/.test(folder));
            assert.equal(stem,stems[cars.findIndex(x=>x.id===settings.team)]);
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
        const report = await validator.validateBytes(new Uint8Array(bytes), {uri: file, maxIssues: 100});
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

check(process.argv[2]).catch(e => { console.error(e); process.exitCode = 1 });
