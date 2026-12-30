"""Bounded single-car change set. All offsets and lengths are little-endian bytes.

Copy instructions refer to one of the six existing Track archives, never to a
previous instruction. A literal is stored inline. Directory signatures cover
every input and every reconstructed file including the ordinary draw headers.
"""
from hashlib import sha256
from struct import Struct

FORMATS=('mesh','light','field','wet','shade','rays')
HEADER=Struct('<4I')
ENTRY=Struct('<4I32s32s')
OP=Struct('<2I')
CODE=(0x31544650,1,9,len(FORMATS))
START=HEADER.size+len(FORMATS)*ENTRY.size
LITERAL=0xffffffff
LIMIT=48*1024**2


def demand(check,message):
    if not check:raise ValueError('Track fit • '+message)


def edition(slot):
    # RB22 and VF-26 accept the Sakhir airbox package. The PFT1 payload
    # still has to match all six installed archives and the exact grid row.
    demand(type(slot) is int and slot in (3,4,8,9),'unknown service kit')
    return CODE[0],CODE[1],slot,CODE[3]


def records(blob,slot=CODE[2]):
    demand(START<=len(blob)<=LIMIT and HEADER.unpack_from(blob)==edition(slot),'unknown edition')
    cursor=START
    index={}
    for i,ext in enumerate(FORMATS):
        item=ENTRY.unpack_from(blob,HEADER.size+i*ENTRY.size)
        begin,n,old,new,_,_=item
        demand(begin==cursor and OP.size<=n<=len(blob)-cursor and old>0 and 0<new<=LIMIT,ext+' bounds')
        cursor+=n
        index[ext]=item
    demand(cursor==len(blob),'trailing data')
    return index


def extract(blob,ext,parent,slot=CODE[2]):
    start,n,old,new,source,result=records(blob,slot)[ext]
    demand(len(parent)==old and sha256(parent).digest()==source,ext+' parent')
    cursor=start
    stop=start+n
    output=bytearray()
    raw=memoryview(blob)
    values=memoryview(parent)
    while cursor<stop:
        demand(cursor+OP.size<=stop,ext+' truncated operation')
        at,length=OP.unpack_from(blob,cursor)
        cursor+=OP.size
        demand(0<length<=new-len(output),ext+' output overrun')
        if at==LITERAL:
            demand(length<=stop-cursor,ext+' truncated literal')
            output+=raw[cursor:cursor+length]
            cursor+=length
        else:
            demand(at+length<=old,ext+' invalid copy')
            output+=values[at:at+length]
    demand(len(output)==new and sha256(output).digest()==result,ext+' target')
    return bytes(output)


def encode(sources,targets,slot=CODE[2]):
    """Join nearby changes. Keep large unchanged ranges in the source file."""
    import numpy as np
    out=bytearray(START)
    HEADER.pack_into(out,0,*edition(slot))
    def put(raw):
        if raw:
            out.extend(OP.pack(LITERAL,len(raw)))
            out.extend(raw)
    for i,ext in enumerate(FORMATS):
        parent=sources(ext)
        cursor=len(out)
        chunks=[]
        for at,raw in targets[ext]:
            # at=None marks rebuilt directory/header bytes.
            chunks.append(raw)
            if at is None or len(raw)<48 or at+len(raw)>len(parent):
                put(raw)
                continue
            left=np.frombuffer(parent,dtype='u1',count=len(raw),offset=at)
            right=np.frombuffer(raw,dtype='u1')
            match=left==right
            turns=np.flatnonzero(np.diff(match,prepend=False,append=False)).reshape(-1,2)
            k=0
            for a,b in turns[(turns[:,1]-turns[:,0])>=24].tolist():
                put(raw[k:a])
                out.extend(OP.pack(at+a,b-a))
                k=b
            put(raw[k:])
        full=b''.join(chunks)
        ENTRY.pack_into(out,HEADER.size+i*ENTRY.size,cursor,len(out)-cursor,len(parent),len(full),
                        sha256(parent).digest(),sha256(full).digest())
    for ext in FORMATS:
        demand(extract(out,ext,sources(ext),slot)==b''.join(b for _,b in targets[ext]),ext+' replay')
    return bytes(out)
