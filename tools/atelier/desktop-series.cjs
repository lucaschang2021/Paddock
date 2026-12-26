// The launcher selects a collection before any page is opened. Resolve from
// the installed Source tree, never from a page parameter or the user's CWD.
'use strict';
const fs=require('node:fs'),path=require('node:path');
const series=process.env.ATELIER_SERIES??'studio';
if(series!=='studio'&&series!=='track')throw Error('ATELIER_SERIES must be studio or track');
const track=series==='track';
const branch=root=>track?path.join(root,'Track'):root;
const stem=car=>car.code.replaceAll(' ','-');
const assets=branch(path.resolve(__dirname,'../../Paddock/Resources'));
const grid=JSON.parse(fs.readFileSync(path.join(assets,'Atelier.json'),'utf8'));
if(!Array.isArray(grid)||grid.length!==11||new Set(grid.map(c=>c.id)).size!==grid.length||
    new Set(grid.map(stem)).size!==grid.length||grid.some((c,i)=>c.row!==i||
    !/^[a-z][a-z0-9_]*$/.test(c.id)||!/^[a-zA-Z0-9]+(?:[ -][a-zA-Z0-9]+)*$/.test(c.code)||
    c.plate!==(track?stem(c)+'.png':undefined)))
    throw Error('Wrong or incomplete Atelier catalogue');

function locations(root){
    const home=branch(root),renders=path.join(home,'Renders');
    return {
        viewer:path.join(root,track?'Paddock-Track.html':'Paddock-Atelier.html'),
        models:path.join(home,'GLB'),checks:path.join(home,'Checks'),
        renders,paints:path.join(renders,'paint.json')
    };
}

function selectedCar(job){
    // Earlier Studio pages sent untagged camera packets.
    if(job.series!==undefined&&job.series!==series)throw Error('Wrong Atelier collection');
    const car=grid.find(c=>c.id===job.team);
    if(!car)throw Error('Unknown team');
    return car;
}

// Read only the small JSON chunk. A renamed Studio file must never be
// mistaken for its Track counterpart, even when the chassis code is the same.
function modelVariants(file,car){
    const fd=fs.openSync(file,'r');
    try{
        const header=Buffer.alloc(20);
        if(fs.readSync(fd,header)!==20||header.toString('ascii',0,4)!=='glTF'||
            header.readUInt32LE(4)!==2||header.readUInt32LE(8)!==fs.fstatSync(fd).size||
            header.toString('ascii',16,20)!=='JSON')throw Error('Invalid Atelier GLB');
        const length=header.readUInt32LE(12);
        if(!length||length>4*1024*1024||length+28>header.readUInt32LE(8))throw Error('Invalid GLB directory');
        const json=Buffer.alloc(length);
        if(fs.readSync(fd,json)!==length)throw Error('Incomplete GLB directory');
        const doc=JSON.parse(json.toString('utf8'));
        const meta=doc.asset?.extras,variants=doc.extensions?.KHR_materials_variants?.variants;
        if((meta?.atelierSeries??'studio')!==series||(track&&meta.code!==car.code)||
            doc.scenes?.[doc.scene]?.name!==car.team+' '+car.code||!Array.isArray(variants)||variants.length<2)
            throw Error('GLB belongs to a different collection or team');
        return variants;
    }finally{fs.closeSync(fd)}
}

module.exports={series,track,grid,stem,locations,selectedCar,modelVariants};
