"""Check the delivered H.264 frames, cuts and timestamps without opening Blender."""
from argparse import ArgumentParser
from pathlib import Path
import json
import math
import subprocess

import numpy as np

FPS = 24
TAKES = [('front',48),('cockpit',60),('hero',84)]
WIDTH,HEIGHT = 480,300  # one sample per 4-by-4 source pixels


def decode(path, count, fps=FPS, width=WIDTH, height=HEIGHT, *, rgb_first=False):
    sequence = ['-framerate',str(fps),'-start_number','0'] if path.suffix=='.png' else []
    # With subsampled H.264, scaling directly to the measurement size
    # reduces the chroma planes before colour conversion. Convert at
    # native resolution first, then area-average like the RGB source.
    chain = ('format=rgb24,' if rgb_first else '')+f'scale={width}:{height}:flags=area'
    data = subprocess.check_output([
        'ffmpeg','-v','error','-nostdin','-xerror','-threads','3',*sequence,'-i',str(path),
        '-map','0:v:0','-frames:v',str(count),'-an','-vf',chain,
        '-threads','2','-pix_fmt','rgb24','-f','rawvideo','-'])
    return np.frombuffer(data,'u1').reshape(count,height,width,3)


def evaluate(images):
    cursor = 0
    rows = []
    cuts = []
    previous = None
    all_changes = []
    for name,length in TAKES:
        frames = images[cursor:cursor+length]
        if len(frames)<2:
            break
        y = frames.astype('f') @ np.array([.2126,.7152,.0722], dtype='f')
        levels = y.mean(axis=(1,2))
        delta = np.diff(levels)
        changes = np.abs(np.diff(y,axis=0)).mean(axis=(1,2))
        if previous is not None:
            cuts.append(dict(frame=cursor,meanChange=float(np.abs(y[0]-previous).mean())))
        previous = y[-1]
        row = dict(view=name, frames=len(frames), start=cursor, minimumChange=float(changes.min()),
                   medianChange=float(np.median(changes)), maximumChange=float(changes.max()),
                   maxBrightnessStep=float(np.abs(delta).max()),
                   maxBrightnessSecondDifference=float(np.abs(np.diff(delta)).max(initial=0.)))
        if row['minimumChange']<.08 or row['maximumChange']>4.0*row['medianChange']:
            raise ValueError(f'Check duplicate frame or unintended jump: {row}')
        all_changes.append(row['maximumChange'])
        rows.append(row)
        cursor+=length
    if not rows or any(c['meanChange']<max(all_changes) for c in cuts):
        raise ValueError('Check takes or cut positions')
    return rows,cuts


def verify(path, originals=None):
    video = path/'Studio/W17-motion.mp4'
    info = json.loads(subprocess.check_output([
        'ffprobe','-v','error','-select_streams','v:0','-show_frames','-show_streams',
        '-show_entries','stream=codec_name,width,height,pix_fmt,r_frame_rate,duration,color_space:frame=best_effort_timestamp_time',
        '-of','json',str(video)]))
    stream = info['streams'][0]
    count = sum(n for _,n in TAKES)
    expected = ('h264',1920,1200,'yuv420p','24/1','bt709')
    if tuple(stream.get(k) for k in ('codec_name','width','height','pix_fmt','r_frame_rate','color_space'))!=expected:
        raise ValueError(stream)
    times = [float(item['best_effort_timestamp_time']) for item in info['frames']]
    if len(times)!=count or float(stream['duration'])!=count/FPS or max(abs(i/FPS-t) for i,t in enumerate(times))>1.e-5:
        raise ValueError('Unexpected duration or timestamps')
    images = decode(video,count)
    rows,cuts = evaluate(images)
    summary = dict(codec=stream['codec_name'], size=[stream['width'],stream['height']], fps=FPS, frames=count,
                   seconds=count/FPS, sampleSize=[WIDTH, HEIGHT], takes=rows, cuts=cuts)
    if originals:
        source = decode(originals/'%04d.png',count)
        scores=[]
        for frame,reference in zip(images,source):
            mse = float(np.square(frame.astype('f')-reference).mean())
            scores.append(10.*math.log10(255**2/max(1e-10,mse)))
        # A swapped take, wrong colour matrix, truncated frame or missing
        # colour channel is more harmful than compression rounding.
        summary.update(minimumRGBPSNR=min(scores),medianRGBPSNR=float(np.median(scores)))
        if min(scores)<32.:
            raise ValueError(f'Inspect frame {int(np.argmin(scores))} at {min(scores):.2f} dB')
    return summary


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('--frames',type=Path,help='Also compare all frames with their Cycles sources')
    opts=parser.parse_args()
    report=verify(opts.root,opts.frames)
    text=json.dumps(report,indent=2,allow_nan=False)
    (opts.root/'Checks').mkdir(exist_ok=True)
    (opts.root/'Checks/Film.json').write_text(text+'\n',encoding='utf-8')
    print(text)
