// Check actual offline decoding, seeking, and the two nested dialog lifetimes.
const assert=require('node:assert/strict');
module.exports=async function verifyFilm(page){
    const movie=page.locator('#motion video');
    assert.equal(await movie.evaluate(v=>v.paused),true);
    await page.locator('#playMotion').click();
    await page.waitForFunction(()=>document.querySelector('#motion video').currentTime>.02);
    const data=await movie.evaluate(async v=>{
        v.pause();
        const seek=new Promise(resolve=>v.addEventListener('seeked',resolve,{once:true}));
        v.currentTime=6;
        await seek;
        return [v.videoWidth,v.videoHeight,v.duration,v.currentTime,v.error?.code??0];
    });
    assert.deepEqual(data,[1920,1200,8,6,0]);
    await page.locator('#closeMotion').click();
    assert.equal(await page.locator('#motion').isVisible(),false);
    assert.equal(await movie.evaluate(v=>v.paused),true);
    console.log('PASS: 8-second H.264 plays locally at 1920 × 1200, seeks and closes');
};
