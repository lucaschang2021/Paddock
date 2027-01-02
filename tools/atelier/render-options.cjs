// Keep the portable software path for machines without a GPU. An opt-in
// run on the native driver checks the actual interactive colour pipeline.
const hardware=process.env.ATELIER_NATIVE_GPU==='1';
const backend=hardware
    ? ['--enable-gpu',...(process.platform==='win32'?[process.env.ATELIER_VULKAN==='1'?'--use-angle=vulkan':'--use-angle=d3d11']:[])]
    : ['--use-angle=swiftshader','--enable-unsafe-swiftshader'];
module.exports={
    channel:process.env.ATELIER_BROWSER||'msedge',
    headless:true,
    chromiumSandbox:true,
    args:[...backend,'--disable-background-networking']
};
