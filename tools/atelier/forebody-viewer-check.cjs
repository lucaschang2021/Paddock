// node tools/atelier/forebody-viewer-check.cjs <local/Paddock-Track.html>
// Default test uses only live cars. Add --album on the installed exhibition
// to verify all 110 prints, car-specific gallery links and 11 movies too.
// Use --desktop to repeat this with the launcher's actual isolation rules.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const {createHash} = require('node:crypto');
const desktop = process.argv[3] === '--desktop';
const runtime = path.join(require('node:os').homedir(), '.cache/codex-runtimes/codex-primary-runtime/dependencies/node');
const {chromium} = require(require.resolve('playwright-core', {paths: [__dirname, runtime]}));
const assets = path.resolve(__dirname, '../../Paddock/Resources/Track');
const read = name => fs.readFileSync(path.join(assets, name));
const digest = bytes => createHash('sha256').update(bytes).digest('hex');
const noses = {
    audi: {file: 'R26-Nose.fit', on: '#audiNose', off: '#audiRace'},
    alpine: {file: 'A526-Nose.fit', on: '#alpineNose', off: '#alpineRace'},
    cadillac: {file: 'MAC-26-Nose.fit', on: '#cadillacNose', off: '#cadillacRace'}
};
const kits = {
    redbull: {file: 'RB22.fit', on: '#redBullFoils', off: '#redBullStock', view: 4, row: 3},
    haas: {file: 'VF-26.fit', on: '#haasFoils', off: '#haasStock', view: 4, row: 8},
    aston_martin: {file: 'AMR26.fit', on: '#vents', off: '#stockVents', view: 4, row: 4},
    audi: {file: 'Atelier.fit', on: '#sidepod', off: '#sidepod', view: 12, row: 9.25}
};

// Compare uploaded vertices and indices, excluding directory, shared wheels and padding.
function chassis(mesh, row) {
    const entry = 16 * (row + 2), word = at => mesh.readUInt32LE(entry + at);
    const start = word(0), length = word(4) * 16 + word(8) * word(12);
    assert(length && start + length <= mesh.length);
    return digest(mesh.subarray(start, start + length));
}

// Replay just the native PFT1 mesh entry, independently of the viewer's fit.js.
function fittedMesh(parent, kit, row) {
    const data = read(kit.file), word = at => data.readUInt32LE(at);
    assert.deepEqual([0, 4, 8, 12].map(word), [0x31544650, 1, row, 6]);
    assert.equal(word(24), parent.length);
    assert.equal(data.toString('hex', 32, 64), digest(parent), kit.file + ' stale parent');
    assert(word(28) > 0 && word(28) <= 48 * 1024 ** 2);
    const result = Buffer.alloc(word(28)), end = word(16) + word(20);
    let p = word(16), written = 0;
    while (p < end) {
        const from = word(p), size = word(p + 4), literal = from === 0xffffffff;
        p += 8;
        const at = literal ? p : from;
        assert(size && written + size <= result.length);
        assert.equal((literal ? data : parent).copy(result, written, at, at + size), size);
        if (literal) p += size;
        written += size;
    }
    assert.equal(p, end);
    assert.equal(written, result.length);
    assert.equal(digest(result), data.toString('hex', 64, 96), kit.file);
    return result;
}

function catalogue() {
    const cars = JSON.parse(read('Atelier.json')), mesh = read('Atelier.mesh');
    assert.equal(cars.length, 11);
    assert.equal(new Set(cars.map(c => c.id)).size, 11);
    assert.equal(mesh.readUInt32LE(8), 12);
    return cars.map((car, i) => {
        assert.equal(car.row, i);
        const kit = kits[car.id], stock = chassis(mesh, i);
        const fitted = kit && chassis(fittedMesh(mesh, kit, i), 0);
        if (kit) assert.notEqual(fitted, stock, car.code);
        const nose = noses[car.id];
        const profile = nose && chassis(fittedMesh(mesh, nose, 100 + i), 0);
        if (profile) assert(![stock, fitted].includes(profile), car.code);
        return {...car, kit, stock, fitted, nose, profile};
    });
}

// Optional end-to-end check of the *installed* viewer. Test the photo actually
// decoded in the loupe, not just the base64 array or source directory.
async function inspectPrints(page, car, source, proofs) {
    const code = car.code.replaceAll(' ', '-');
    const gallery = page.locator('#gallery');
    const choices = page.locator('#printAngles button');
    await page.locator('#prints').click();
    await gallery.waitFor({state: 'visible'});
    for (const [mix, views] of [
        [false, ['hero', 'front', 'cockpit', 'feature', 'side', 'angle', 'survey']],
        [true, ['mix1', 'mix2', 'mix3']]
    ]) {
        if (await page.locator('#printAngles').getAttribute('aria-label') !== (mix ? '车队特调' : '样片视角')) {
            await page.locator('#paintPhotos').click();
        }
        for (const [idx, view] of views.entries()) {
            const key = code+'-'+view+'.jpg';
            const row = proofs[key];
            await choices.nth(idx).click();
            const print = await page.locator('#still').evaluate(async el => {
                await el.decode();
                const s = el.currentSrc, head = 'data:image/jpeg;base64,';
                if (!s.startsWith(head)) throw Error('Non-embedded photograph');
                const bytes = Uint8Array.from(atob(s.slice(head.length)), x => x.charCodeAt(0));
                const sum = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
                return {hash: Array.from(sum, n => n.toString(16).padStart(2,'0')).join(''),
                        size:[el.naturalWidth, el.naturalHeight]};
            });
            assert.equal(print.hash, row.mobile, key+' old photograph');
            assert.deepEqual(print.size, row.size, key);
            assert.equal(await page.locator('#albumLink').getAttribute('href'),
                'Forebody/Photos.html#'+code+'/'+view, key+' old album');
            if (mix) assert.equal(await page.locator('#playMotion').isVisible(), false, key);
        }
        if (!mix) {
            const key = code+'-light.mp4';
            const movie = path.join(assets, 'Stills', key);
            const local = pathToFileURL(movie).href;
            const installed = await page.locator('#sweep-'+code).getAttribute('data-file');
            assert.equal(new URL(installed, source).href, local, key+' old light sweep');
            assert.equal(digest(fs.readFileSync(movie)), proofs[key].mobile, key);
            await require('./motion-check.cjs')(page, {size:proofs[key].size, code:car.code, local, installed});
            if (desktop && ['W17','RB22'].includes(code)) {
                const [popup] = await Promise.all([page.waitForEvent('popup'), page.locator('#albumLink').click()]);
                try {
                    const target = new URL('Forebody/Photos.html#'+code+'/survey', source).href;
                    await popup.waitForURL(target);
                    const image = await popup.locator('#shot').evaluate(async el => {
                        await el.decode();
                        return [el.currentSrc.split('/').pop(), el.naturalWidth, el.naturalHeight,
                            typeof window.atelierWindow, typeof window.atelierCapture, typeof window.atelierPalettes];
                    });
                    const key = code+'-survey.jpg';
                    assert.deepEqual(image,[key,...proofs[key].size,'undefined','undefined','undefined']);
                    console.log('Verified isolated desktop gallery',key);
                } finally {
                    await popup.close();
                    await page.bringToFront();
                }
            }
        }
    }
    await page.locator('#closePrint').click();
    await gallery.waitFor({state:'hidden'});
    console.log('Verified installed prints and seek', code);
}

async function test(page, cars, source) {
    const proofs = desktop || process.argv[3] === '--album' ?
        JSON.parse(fs.readFileSync(new URL('Forebody/Checks/Mobile.json', source), 'utf8')).assets : null;
    const errors = [], fronts = new Set(), checked = [];
    page.on('pageerror', e => errors.push(e.message));
    page.on('console', m => { if (m.type() === 'error') errors.push(m.text().slice(0, 240)) });
    page.on('request', r => { if (/^(https?|wss?):/i.test(r.url())) errors.push(r.url()) });
    page.setDefaultTimeout(120000);
    if (page.url() !== source) await page.goto(source);
    if (process.env.ATELIER_DRIVE_PASS === 'installed' && process.env.ATELIER_BODY_PASS === 'surface') {
        assert.equal(await page.locator('#albumLink').getAttribute('href'), 'Forebody/Photos.html');
    }
    await page.waitForSelector('canvas[data-ready=true], main[data-stills], .warn[data-failed]', {state: 'attached'});
    const canvas = page.locator('canvas');
    assert.equal(await canvas.getAttribute('data-ready'), 'true', await page.locator('.warn').textContent());
    assert.deepEqual(await page.locator('#teams option').evaluateAll(a => a.map(o => o.value)), cars.map(c => c.id));
    assert.equal(await page.locator('#views button').count(), 13);

    // Draw and sample in one task before Chromium discards the backbuffer.
    // The light studio's cockpit and sidepod cameras end on the chassis VAO.
    async function frame(car, view, fitted = false, checkMesh = false) {
        const show = fitted === 'show';
        const label = [car.code, view, show ? 'show' : fitted ? 'Bahrain' : 'standard'].join(' ');
        const result = await canvas.evaluate(async (el, [view, checkMesh]) => {
            const q = s => document.querySelector(s), gl = el.getContext('webgl2');
            if (view === null) window.onresize();
            else q('#views').children[view].click();
            const uniform = name => {
                const program = gl.getParameter(gl.CURRENT_PROGRAM);
                return gl.getUniform(program, gl.getUniformLocation(program, name));
            };
            const sample = document.createElement('canvas');
            sample.width = 256; sample.height = 144;
            const ctx = sample.getContext('2d');
            ctx.drawImage(el, 0, 0, 256, 144);
            const pixels = ctx.getImageData(0, 0, 256, 144).data;
            let visible = 0;
            for (let i = 3; i < pixels.length; i += 4) if (pixels[i] >= 248) visible++;
            const sha = async bytes => Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)),
                b => b.toString(16).padStart(2, '0')).join('');
            const state = {code: q('h1').textContent, plate: el.dataset.plate, fit: el.dataset.fit || null,
                row: uniform('settings')[0], active: [...q('#views').children].indexOf(q('#views [aria-pressed=true]'))};
            let mesh;
            if (checkMesh) {
                const previous = gl.getParameter(gl.ARRAY_BUFFER_BINDING);
                gl.bindBuffer(gl.ARRAY_BUFFER, gl.getVertexAttrib(0, gl.VERTEX_ATTRIB_ARRAY_BUFFER_BINDING));
                const size = target => gl.getBufferParameter(target, gl.BUFFER_SIZE);
                const split = size(gl.ARRAY_BUFFER), data = new Uint8Array(split + size(gl.ELEMENT_ARRAY_BUFFER));
                gl.getBufferSubData(gl.ARRAY_BUFFER, 0, data, 0, split);
                gl.getBufferSubData(gl.ELEMENT_ARRAY_BUFFER, 0, data, split);
                gl.bindBuffer(gl.ARRAY_BUFFER, previous);
                mesh = await sha(data);
            }
            return {state, mesh, visible, image: await sha(pixels), error: gl.getError(), lost: gl.isContextLost()};
        }, [view, checkMesh]);
        assert.deepEqual(errors, [], label + ' ' + errors.join(', '));
        assert(!result.lost && !result.error && result.visible > 340, label + ' ' + JSON.stringify(result));
        assert.deepEqual(result.state, {code: car.code, plate: car.id, fit: show ? 'show' : fitted ? 'bahrain' : car.kit || car.nose ? 'standard' : null,
            row: show ? car.row + .125 : fitted ? car.kit.row : car.row, active: view ?? -1}, label);
        if (checkMesh) assert.equal(result.mesh, show ? car.profile : fitted ? car.fitted : car.stock, label + ' native chassis');
        return result.image;
    }

    for (const car of cars) {
        await page.locator('#teams').selectOption(car.id);
        await page.waitForFunction(id => document.querySelector('canvas:not([aria-busy])')?.dataset.plate === id, car.id);
        if (proofs) await inspectPrints(page, car, source, proofs);
        const kit = car.kit;
        for (const id of new Set(Object.values(kits).flatMap(k => [k.on, k.off]))) {
            assert.equal(await page.locator(id).isVisible(), id === kit?.on || id === kit?.off, car.code + ' ' + id);
        }
        const wing = await frame(car, 3), cockpit = await frame(car, 4, false, true), front = await frame(car, 5);
        assert.equal(new Set([wing, cockpit, front]).size, 3, car.code + ' static camera');
        fronts.add(front);
        for (const option of Object.values(noses)) {
            assert.equal(await page.locator(option.on).isVisible(), option === car.nose);
            assert.equal(await page.locator(option.off).isVisible(), option === car.nose);
        }
        if (car.nose) {
            const toggle = async choice => {
                await page.locator(choice).click();
                await page.locator(car.nose.on + '[aria-busy=false]').waitFor();
            };
            await toggle(car.nose.on);
            assert.notEqual(wing, await frame(car, 3, 'show'), car.code + ' profile');
            assert.notEqual(front, await frame(car, 5, 'show'), car.code + ' front');
            await frame(car, 4, 'show', true);
            if (kit) {
                await toggle(kit.on);
                await frame(car, kit.view, true, true);
                await toggle(car.nose.on);
                await frame(car, 4, 'show', true);
            }
            await toggle(car.nose.off);
            assert.equal(await frame(car, 4, false, true), cockpit, car.code + ' restore');
            checked.push(car.nose.file);
        }
        if (kit) {
            const original = await frame(car, kit.view);
            for (const on of [true, false]) {
                await page.locator(on ? kit.on : kit.off).click();
                await page.locator(kit.on + '[aria-busy=false]').waitFor();
                assert.equal(await page.locator(kit.on).getAttribute('aria-pressed'), String(on), car.code);
                assert.equal(await page.locator('#views button').nth(kit.view).getAttribute('aria-pressed'), 'true');
                const image = await frame(car, kit.view, on, true);
                if (on) assert.notEqual(image, original, car.code + ' invisible fit');
                else assert.equal(image, original, car.code + ' original frame not restored');
            }
            checked.push(kit.file);
        }
        console.log('PASS', car.code, 'front wing, cockpit, front, native chassis', kit?.file ?? '');
    }
    assert.equal(fronts.size, 11, 'Repeated front views');
    assert.deepEqual(checked.sort(), ['A526-Nose.fit', 'AMR26.fit', 'Atelier.fit', 'MAC-26-Nose.fit', 'R26-Nose.fit', 'RB22.fit', 'VF-26.fit']);
    await page.locator('#next').click();
    const first = cars[0];
    await page.waitForFunction(id => document.querySelector('canvas:not([aria-busy])')?.dataset.plate === id, first.id);
    const home = await frame(first, 0);
    await canvas.press('ArrowRight');
    assert.notEqual(await frame(first, null), home, 'rotation');
    await page.locator('#reset').click();
    assert.equal(await page.locator('#views button').first().getAttribute('aria-pressed'), 'true');
    const detail = await frame(first, 11);
    await page.locator('#lamp').click();
    const lighting = new Set([detail]);
    for (const position of [-100, 100]) {
        await page.locator('#lampSlide').evaluate((slider, value) => {
            slider.value = value;
            slider.dispatchEvent(new Event('input'));
        }, position);
        lighting.add(await frame(first, 11));
    }
    assert.equal(lighting.size, 3, 'lamp');
    await page.locator('#lamp').click();
    assert.equal(await frame(first, 11), detail, 'lamp off');
    await page.locator('#recipe').selectOption('mix-0');
    assert.notEqual(await frame(first, 11), detail, 'custom paint');
    await page.locator('#modes button').nth(1).click();
    assert.equal(await frame(first, 11), detail, 'factory paint');
    assert.deepEqual(errors, []);
    console.log('PASS offline Track: 11 live cars, 7 reversible fits, 18 native chassis, rotation, reset, lamp and paint');
}

(async () => {
    assert(process.argv.length === 3 || (process.argv.length === 4 && (desktop || process.argv[3] === '--album')),
        'Pass the path to a local Paddock-Track.html [--album|--desktop]');
    const source = pathToFileURL(path.resolve(process.argv[2]));
    assert(!source.host && fs.statSync(source).isFile(), 'Expected a local file');
    const cars = catalogue();
    const root = path.dirname(path.resolve(process.argv[2]));
    const host = desktop && require(path.join(root, 'Source/tools/atelier/desktop.cjs'));
    const opts = desktop ? host.launchOptions(root) : require('./render-options.cjs');
    opts.headless = true;
    opts.args = opts.args.filter(x => x !== '--start-maximized');
    if (desktop) assert.equal(process.env.ATELIER_SERIES,'track');
    const start = Date.now();
    const browser = await chromium.launch(opts);
    try {
        const viewport = {offline: true, serviceWorkers: 'block', reducedMotion: 'reduce',
            colorScheme: 'light', viewport: {width: 720, height: 580}};
        const page = desktop ? await host.openStudio(browser, root, viewport) : await browser.newPage(viewport);
        if (desktop) {
            const renderer = await page.locator('canvas').evaluate(c => {
                const gl = c.getContext('webgl2'), info = gl.getExtension('WEBGL_debug_renderer_info');
                return info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : 'unreported';
            });
            console.log('Desktop ready in', (Date.now()-start)/1000, 's', renderer);
            if (opts.args.includes('--use-angle=vulkan') && renderer !== 'unreported') {
                assert.match(renderer,/Vulkan/i);
                assert.doesNotMatch(renderer,/SwiftShader/i);
            }
        }
        await test(page, cars, source.href);
    } finally { await browser.close() }
})().catch(error => { console.error(error); process.exitCode = 1 });
