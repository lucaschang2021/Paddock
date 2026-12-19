"""Sample the Cycles display transform for the live Metal and WebGL cameras.

The input is a generated linear RGB lattice, not an image of the car. Save it
through Blender's own view processor, read raw display code values and verify
the interpolated response on independent radiance samples. No external files.
"""
import argparse
from pathlib import Path
import tempfile

import bpy
import numpy as np


SIZE=32
STOPS=14
SCALE=256


def render(samples):
    scene=bpy.context.scene
    scene.view_settings.view_transform='AgX'
    scene.view_settings.look='AgX - Medium High Contrast'
    # Lighting is already exposed in the live shader.
    scene.view_settings.exposure=0.
    scene.render.image_settings.file_format='PNG'
    scene.render.image_settings.color_depth='16'
    scene.render.image_settings.color_mode='RGB'
    scene.render.dither_intensity=0.
    w=1024
    h=len(samples)//w
    assert w*h==len(samples)
    chart=bpy.data.images.new('Linear radiance',w,h,alpha=True,float_buffer=True)
    chart.colorspace_settings.name='Linear Rec.709'
    rgba=np.ones((len(samples),4),dtype='f')
    rgba[:,:3]=samples
    chart.pixels.foreach_set(rgba.ravel())
    chart.update()
    with tempfile.TemporaryDirectory() as tmp:
        file=Path(tmp)/'display.png'
        chart.save_render(str(file),scene=scene)
        result=bpy.data.images.load(str(file),check_existing=False)
        result.colorspace_settings.name='Non-Color'
        result.pixels.foreach_get(rgba.ravel())
        bpy.data.images.remove(result)
    bpy.data.images.remove(chart)
    return rgba


def decode(u):
    return (np.exp2(STOPS*u)-1.)/SCALE


def build():
    # R varies fastest. Textures use a half-texel offset in all three axes.
    points=np.linspace(0,1,SIZE)
    b,g,r=np.meshgrid(points,points,points,indexing='ij')
    lattice=np.stack((r,g,b),axis=-1).reshape(-1,3)
    probes=np.random.default_rng(318).random((8192,3))
    values=render(decode(np.vstack([lattice,probes])))
    grid=np.uint8(np.rint(np.clip(values[:len(lattice)],0.,1.)*255)).reshape(SIZE,SIZE,SIZE,4)
    f=probes*(SIZE-1)
    k=np.floor(f).astype(int)
    approx=np.zeros_like(probes)
    for corner in np.ndindex(2,2,2):
        i,j,l=(k+corner).T
        weight=np.where(corner,f-k,1.-(f-k)).prod(axis=1)
        approx+=grid[l,j,i,:3]*weight[:,None]
    error=np.abs(approx-values[len(lattice):,:3]*255)
    print('Display interpolation error (8-bit), mean/p99/max',error.mean(),np.quantile(error,.99),error.max())
    grey=grid[np.arange(SIZE),np.arange(SIZE),np.arange(SIZE),:3].astype(int)
    assert grey[0].max()<4 and grey[-1].min()>240 and (np.diff(grey,axis=0)>=0).all()
    assert error.mean()<1 and np.quantile(error,.99)<5
    assert np.all(grid[:,:,:,3]==255)
    return grid


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path,nargs='?',default=Path(__file__).resolve().parents[2]/'Paddock/Resources/Atelier.look')
    options=parser.parse_args()
    data=build()
    options.output.write_bytes(data.tobytes())
    print('Saved',options.output,data.nbytes)
