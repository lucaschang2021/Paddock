"""Local, read-only overlay of the held photographs and the measured edges."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
from urllib.parse import quote

from PIL import Image


HERE=Path(__file__).resolve().parent
CAPTIONS={
    "W17": "日本站侧照。银色上缘较清楚，尖端下方的黑色支脚与前翼在阴影里相接。用前轮远侧的弧顶约束拍摄高度。",
    "SF-26": "日本站练习时的斜前照。车轮和车号都有明显拖影，轮毂中心无法确认，仅取能读出的轮胎外缘。适合看整体弧线，不能据此确定鼻底高度。",
    "MCL40": "日本站练习时的低机位。近轮很大，轮辋透视变形明显。黑色鼻尖落在红色护墙前，Halo 前端有一部分被轮胎挡住。",
    "RB22": "巴林测试的高侧照。黄色鼻尖和黑色前翼有清晰色界。应沿黄色外壳看曲率，鼻侧的白线是图案。高机位能看清弓顶回转。",
    "AMR26": "澳大利亚站练习时的侧照。注意上方短缓段如何转向尖端，以及 Halo 最高点到前柱的过渡。浅色背景容易吃掉细小的弓顶翼片。",
    "A526": "日本站练习时的低机位。黑色鼻尖一直延伸到端板前方，底下可以看到支座开口。近侧轮胎遮住了粉色前柱的末端。",
    "FW48": "日本站侧照。蓝色上缘和黑色下沿共同确定鼻尖的楔形。前翼端板遮住内侧支柱，不能沿白色印花描边。",
    "VCARB-03": "冲刺排位的正前斜照。黄漆在黑色前帽上方结束。单看色界容易把鼻锥截短。正前方车轮有转角，白模保持直行。",
    "VF-26": "澳大利亚站练习时的侧照。白色上缘在尾段放缓，黑色底部在端板上方露出。前柱下端和白色围边有重叠。",
    "R26": "巴塞罗那试车的近距离照片。车上是带槽轮胎，展示模型用光头胎。镜头近，前后轮比例差异明显。留意鼻锥下方的深色连接件。",
    "MAC-26": "巴林测试的远距离低机位。黑白涂装在鼻尖会合，远侧轮胎部分遮挡。可对照黄色相机下方的 Halo 拱顶。"
}


def build(data,track,reference,folder):
    folder=folder.resolve()
    if folder.is_relative_to(track.resolve()) or folder.name!='audit':
        raise ValueError('Keep the inspection local in latest/audit')
    index=HERE/'alternate_views.json'
    measurements=json.loads(index.read_bytes())
    report=json.loads(data.read_bytes())
    cars=report['cars']
    assert report['measurements']==sha256(index.read_bytes()).hexdigest()
    assert report['mesh']==json.loads((track/'Checks/NoseVolume.json').read_bytes())['mesh']
    assert list(measurements)==list(CAPTIONS)==[r['code']for r in cars]
    assert len(cars)==11 and len(report['perturbations'])==8
    for row in cars:
        code=row['code']
        src=measurements[code]
        path=reference/src['file']
        assert sha256(path.read_bytes()).hexdigest()==src['sha256']
        with Image.open(path)as image:
            assert list(image.size)==src['size']
        row['image']=quote(Path(os.path.relpath(path,folder)).as_posix())
        row['caption']=CAPTIONS[code]
        row['photo']=src
        assert row['after']['silhouette'] and len(row['tyres'])==4
        for part in ('nose','halo'):
            for version in ('before','after'):
                block=row[version][part]
                assert block['path'] and len(block['error'])==len(src[part])==len(block['edge'])
                for point,contact,d in zip(src[part],block['edge'],block['error'],strict=True):
                    assert abs(sum((x-y)**2 for x,y in zip(point,contact))**.5-d)<.001
    text=(HERE/'alternate_review.html').read_text(encoding='utf8')
    assert text.count('__ROWS__')==1
    content=json.dumps(report,ensure_ascii=False,allow_nan=False,separators=(',',':'))
    file=folder/'Alternate.html'
    file.write_text(text.replace('__ROWS__',content.replace('<','\\u003c')),encoding='utf8')
    print(file,file.stat().st_size)


if __name__=='__main__':
    cli=ArgumentParser(description=__doc__)
    for item in ('data','track','reference','folder'):cli.add_argument(item,type=Path)
    args=cli.parse_args()
    build(**vars(args))
