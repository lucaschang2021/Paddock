"""Original printed panels for the MCL40 pit wall and cabinet doors.

No photograph or likeness of a person appears on the pit wall. All badges
are sourced from the same verified impressions used for the racing livery.
"""
from pathlib import Path

from print_frame import Board,W
from press import PRINTED


def signs():
    t=Board(4096,400,'24242b')
    papaya='ff8a07'
    for s,num,first,last in [(-1,'1','LANDO','NORRIS'),(1,'81','OSCAR','PIASTRI')]:
        x=1286*s
        t.poly('34343c',(x-759,-200),(x-652,200),(x+758,200),(x+688,-200))
        t.text(num,x-509,0,138 if s==-1 else 239,228,papaya,'bi')
        t.text(first,x-194,73,219,51,W,'i')
        t.text(last,x+2,-30,622,119,W,'bi')
        t.art('speedmark',x+506,0,176,97,papaya)
        t.line('454650',3,(x+374,-106),(x+423,113))
    t.art('mclaren',-133,28,522,87,W)
    t.line('666771',3,(180,-102),(180,126))
    t.art('mastercard',329,11,224,155)
    t.text('F O R M U L A   1   T E A M',-133,-79,421,24,W,'i')
    t.line(papaya,9,(-2047,-191),(2047,-191))
    return t.finish().convert('RGB')


if __name__=='__main__':
    result=signs()
    result.save(Path(__file__).with_name('PitSigns.png'),optimize=True)
    print('Pit signs',sorted(PRINTED))
