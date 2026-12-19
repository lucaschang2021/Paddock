// Run the official Khronos validator on each embedded glTF asset.
const validator = require('gltf-validator');
const fs = require('node:fs');
const path = require('node:path');

async function check(dir) {
    const cars = JSON.parse(fs.readFileSync(path.join(__dirname, '../../Paddock/Resources/Atelier.json'), 'utf8'));
    const output = {};
    for (const car of cars) {
        const file = car.code.replaceAll(' ', '-') + '.glb';
        const bytes = fs.readFileSync(path.join(dir, file));
        const report = await validator.validateBytes(new Uint8Array(bytes), {uri: file, maxIssues: 100});
        const {numErrors, numWarnings, numInfos, numHints, messages} = report.issues;
        console.log(file, {numErrors, numWarnings, numInfos, numHints});
        if (numErrors || numWarnings) {
            console.error(messages.slice(0, 5));
            process.exitCode = 1;
        }
        output[file] = report;
    }
    fs.writeFileSync(path.join(dir, 'Validation.json'), JSON.stringify(output, null, 2)+'\n');
}

check(process.argv[2]).catch(e => { console.error(e); process.exitCode = 1 });
