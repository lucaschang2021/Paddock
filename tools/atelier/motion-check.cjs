// Check actual offline decoding, seeking, and the two nested dialog lifetimes.
const assert=require('node:assert/strict');
module.exports=async function verifyFilm(page,sweep=null){
    const movie=page.locator('#motion video');
    assert.equal(await movie.evaluate(v=>v.paused),true);
    await page.locator('#playMotion').click();
    await page.waitForFunction(()=>document.querySelector('#motion video').currentTime>.02);
    if(sweep){
        assert.equal(await page.locator('#playMotion').getAttribute('aria-label'),'检漆短片');
        assert((await page.locator('#motion strong').textContent()).includes(sweep.code));
        const correct=await movie.evaluate((v,key)=>v.getAttribute('src')==='data:video/mp4;base64,'+
            document.getElementById('sweep-'+key).textContent,sweep.code.replaceAll(' ','-'));
        assert(correct,'Playing another car’s light pass');
    }
    const data=await movie.evaluate(async (v,seconds)=>{
        v.pause();
        const seek=new Promise(resolve=>v.addEventListener('seeked',resolve,{once:true}));
        v.currentTime=seconds;
        await seek;
        return [v.videoWidth,v.videoHeight,v.duration,v.currentTime,v.error?.code??0];
    },sweep?3:6);
    assert.deepEqual(data,sweep?[...sweep.size,4.7,3,0]:[1920,1200,8,6,0]);
    await page.locator('#closeMotion').click();
    assert.equal(await page.locator('#motion').isVisible(),false);
    assert.equal(await movie.evaluate(v=>v.paused),true);
    if(!sweep)console.log('PASS: 8-second H.264 plays locally at 1920 × 1200, seeks and closes');
};
