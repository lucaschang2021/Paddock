// Additional side and nose transfers missing from the original 8K sheet.
// DP World publishes its horizontal gradient master in the header of its
// McLaren partnership announcement. The car uses white ink for the type.
// The OMR emblem is a manual vector tracing of the side-ferrari.webp device
// in the project's reference library, not the supplier's original artwork.
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {createHash} = require('node:crypto');
const sharp = require('sharp');
const master = path.join(__dirname, 'dpworld-original.svg');
const output = path.join(__dirname, 'ForebodyPrint.png');
const upstream = 'https://dpw-p-001.sitecorecontenthub.cloud/api/public/content/original-17153a413725497997401c9ce5849cb4?v=f8cab1e7';
const omr = `<svg width="610" height="280" viewBox="0 0 227 104" xmlns="http://www.w3.org/2000/svg">
 <g fill="#fff">
  <circle cx="47" cy="51" r="38.6" stroke="#fff" stroke-width="15.5" fill="none"/>
  <path fill-rule="evenodd" d="M22 64 43 27 51 27 72 64 68 73 27 73Z M34 63H60L47 40Z"/>
  <circle cx="47" cy="25.3" r="6.4"/>
  <path d="M92 98V36L114 8V98Z M119 98V34L139 8V98Z M144 98V34L164 8V98Z"/>
  <path d="M169 20Q176 8 190 8C211 8 224 19 224 36Q224 57 201 62L226 97H201L168 52V45H193C207 45 207 26 194 26H169Z"/>
 </g>
</svg>`;
async function nose() {
  const source=path.join(__dirname,'gainbridge-original.svg');
  const dest=path.join(__dirname,'NosePrint.png');
  const b=fs.readFileSync(source);
  assert.equal(createHash('sha256').update(b).digest('hex'),'48c23690a641d4c0694339651e01d05ffc52403eceeac31ada86f23c66f8be1f','https://gainbridge.com/');
  // In the reference the complete mark is printed in one dark ink.
  // Use alpha only so the colour follows the pigment on the car.
  const single=b.toString().replace('width="100%"','width="1200" height="160"').replaceAll('#FDCF00','white');
  const png=await sharp(Buffer.from(single),{density:216}).resize(1200,160)
    .extend({top:8,bottom:8,left:8,right:8,background:{r:0,g:0,b:0,alpha:0}}).png().toBuffer();
  if(fs.existsSync(dest)){
    assert(!fs.lstatSync(dest).isSymbolicLink());
    assert(fs.readFileSync(dest).equals(png),'Preserve the existing artwork');
  }else fs.writeFileSync(dest,png,{flag:'wx'});
  console.log('NosePrint',png.length,createHash('sha256').update(png).digest('hex'));
}

async function generate() {
  await nose();
  const b=fs.readFileSync(master);
  assert.equal(createHash('sha256').update(b).digest('hex'),'ccf3ad658e861c00976755fbc89b361145325e9142adfeb45a6c84acc537fdb9',upstream);
  const word=Buffer.from(b.toString().replaceAll('#0F0F19','#FFFFFF'));
  const dp=await sharp(word,{density:576}).resize(1092,252).png().toBuffer();
  const em=await sharp(Buffer.from(omr),{density:144}).resize(610,280).png().toBuffer();
  const png=await sharp({create:{width:1728,height:320,channels:4,background:{r:0,g:0,b:0,alpha:0}}})
    .composite([{input:dp,left:6,top:34},{input:em,left:1110,top:20}]).png().toBuffer();
  if(fs.existsSync(output)){
    assert(!fs.lstatSync(output).isSymbolicLink());
    assert(fs.readFileSync(output).equals(png),'Preserve the existing artwork');
  }else fs.writeFileSync(output,png,{flag:'wx'});
  console.log('ForebodyPrint',png.length,createHash('sha256').update(png).digest('hex'));
}
generate().catch(e=>{console.error(e);process.exitCode=1});
