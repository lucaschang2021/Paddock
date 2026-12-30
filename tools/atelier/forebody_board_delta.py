"""Limit the delta to registered vane, stay, shoulder and inlet changes.

Coordinates, normals, materials and topology on every protected interval
must match the prior draw exactly, even after its byte offsets change.
"""
from pathlib import Path
import numpy as np
from grid import GRID
from ray_tree import read_block
from track_fit import extract
from forebody_fairing_delta import compare, fingerprint

# Vertex lengths in the previous, reopened draw. Faces are counted
# from the actual index stream, including compacted cap triangles.
STAYS = {561:739, 572:767}
SHELLS = {96:4593, 157:4604, 171:8020}
ANTENNAS = {196:480, 197:288, 198:480, 199:288}
FLANK = {42:7257, 106:7245}


def match_interval(a, f, b, g):
    """Prove connectivity even when the packer chose another face corner.

    Preserve the vertex sharing graph, every signed position, normal,
    material, triangle index within the stream and orientation. Allow a
    cyclic shift of corners on a face. Refuse ambiguous vertex matches.
    """
    assert a.shape==b.shape and f.shape==g.shape
    different = np.flatnonzero((a[:,:7]!=b[:,:7]).any(axis=1))
    order = np.arange(len(a))
    if len(different):
        reverse = {v.tobytes():i for i,v in zip(different,a[different,:7],strict=True)}
        assert len(reverse)==len(different)
        order[different] = [reverse[v.tobytes()] for v in b[different,:7]]
        assert np.array_equal(np.sort(order[different]),different)
        assert np.array_equal(a[order,:7],b[:,:7])
    aligned = order[g]
    shifted = (aligned!=f).any(axis=1)
    if shifted.any():
        q = aligned[shifted]
        assert np.all((np.roll(q,1,axis=1)==f[shifted]).all(axis=1) |
                      (np.roll(q,2,axis=1)==f[shifted]).all(axis=1))
    return int((a[order,7]!=b[:,7]).sum()),len(different),int(shifted.sum())


def compare_boards(code, before, after, spans):
    (a, f), (b, g) = before, after
    assert spans
    if code=='W17':
        assert [p['local'] for p in spans] == [*SHELLS,*ANTENNAS]
    fixed = intact = ao = 0
    v = t = w = s = 0
    relabelled = cycled = 0
    changes = []
    # Lattice compaction may freely retessellate planar end faces.
    # Recover their actual encoded count from the old index stream.
    frontier = np.maximum.accumulate(f.max(axis=1))

    def unchanged(last, end):
        nonlocal v, t, w, s, fixed, intact, ao, relabelled, cycled
        nv, nf = last-w, end-s
        assert nv >= 0 and nf >= 0
        if nv:
            assert w <= g[s:end].min() and g[s:end].max() < last
            assert v <= f[t:t+nf].min() and f[t:t+nf].max() < v+nv
            delta, perm, rotations = match_interval(a[v:v+nv],f[t:t+nf].astype('i')-v,
                                                    b[w:last],g[s:end].astype('i')-w)
            ao += delta
            relabelled += perm
            cycled += rotations
        fixed += nv
        intact += nf
        v, t, w, s = v+nv, t+nf, last, end

    for item in spans:
        j = item['local']
        lo, hi = item['vertices']
        start, end = item['triangles']
        unchanged(lo, start)
        stay = code == 'RB22' and j in STAYS
        cap = code == 'VF-26' and j in (1090, 1091)
        if code=='W17':
            nv=ANTENNAS[j] if j in ANTENNAS else SHELLS[j]
        elif code=='RB22' and j in FLANK:
            nv=FLANK[j]
        else:
            nv=STAYS[j] if stay else 437 if cap else hi-lo
        nf = int(np.searchsorted(frontier, v+nv))-t
        assert nf > 0
        assert v <= f[t:t+nf].min() and f[t:t+nf].max() < v+nv
        assert w <= g[s:end].min() and g[s:end].max() < hi
        kinds=set(a[v:v+nv, 6])
        assert kinds==set(b[w:hi,6])
        row = dict(item, priorVertices=[v, v+nv], priorTriangles=[t, t+nf])
        if code=='W17' and j in ANTENNAS:
            assert kinds=={5*32+6} and item['name'] in ('Aerial grommet','Telemetry antenna','Aerial lead')
            former,now=a[v:v+nv,:3].astype('i'),b[w:hi,:3].astype('i')
            assert np.max(abs(former[:,2]))<9*8
            if j in (196,197):assert now[:,2].max()<-30*8
            if j in (196,198):assert np.max(now[:,1])-np.max(former[:,1])==8*(18 if j==196 else 17)
            row['apexDeltaMM']=float(np.max(now[:,1])-np.max(former[:,1]))/8
        elif code=='W17':
            assert item['name']==('Engine cowling' if j==171 else 'Cockpit shoulder rail')
            assert len(kinds)==3 and nv!=hi-lo
            row['profile']=True
        elif cap:
            assert item['name'] == 'Halo front return'
            original, replacement = a[v:v+nv,:3].astype('i'), b[w:hi,:3].astype('i')
            spans = [np.ptp(p,axis=0)/8. for p in (original,replacement)]
            assert spans[1][2] < .7*spans[0][2]
            assert min(replacement[:,0]) > min(original[:,0])
            row['apronMM'] = [list(q) for q in spans]
        elif code=='VF-26' and j in (43,124):
            assert item['name']=='Sidepod and radiator throat'
            assert nf==end-start==16844 and np.array_equal(a[v:v+nv,6],b[w:hi,6])
            old=f[t:t+nf].astype('i')-v
            fresh=g[s:end].astype('i')-w
            assert np.array_equal(old,fresh)
            diff=b[w:hi,:3].astype('i')-a[v:v+nv,:3].astype('i')
            assert np.any(diff) and np.all(abs(diff)<=51*8)
            row['inletMM']=(np.max(abs(diff),axis=0)/8.).tolist()
            row['moved']=int(np.count_nonzero(diff.any(axis=1)))
            assert row['moved'] < .36*nv
        elif code=='VCARB-03' and item['name']=='Nose pylon':
            from forebody_vcarb_arch import LEGS
            assert j in LEGS and nf==end-start==892 and nv==hi-lo
            assert np.array_equal(a[v:v+nv,6],b[w:hi,6])
            shift=b[w:hi,:3].astype('i')-a[v:v+nv,:3].astype('i')
            # The shoe and nose retain their pin heights on both casts.
            assert np.all(shift[:,1]==0)
            assert (abs(shift)>0).any() and np.max(abs(shift))<=25*8
            row['strutMM']=(np.max(abs(shift),axis=0)/8.).tolist()
        elif code=='A526' and item['name'] not in ('Tyre wake board','Wake return'):
            from forebody_tcam import IDS,TOWER,RIGID,RISE,FORE,AFT,LEAD,HOUSING
            assert j in IDS and nv==hi-lo and np.array_equal(a[v:v+nv,6],b[w:hi,6])
            # An integral number of eighth-millimetres preserves every
            # mounted lens point. Allow one grid step for half-way ties.
            shift=b[w:hi,:3].astype('i')-a[v:v+nv,:3].astype('i')
            assert np.all(shift[:,2]==0) and np.all(shift[:,1]>=0)
            if j in RIGID:
                assert np.all(shift[:,0]==0) and np.max(abs(shift[:,1]-8*RISE))<=1
            elif j==HOUSING:
                # The terminal caps are re-faired. Keep the lens hardware,
                # central belt and inboard posts on the old ordinate.
                assert item['name']=='Onboard camera'
                wide=abs(b[w:hi,2].astype('i'))>95*8
                assert wide.any() and (~wide).any()
                assert np.max(abs(shift[~wide,0]))<=1
                assert np.max(abs(shift[~wide,1]-8*RISE))<=1
                assert 64<np.max(abs(shift[wide,0]))<13*8
                assert np.max(abs(shift[:,1]-8*RISE))<=6*8
            elif j==TOWER:
                assert np.all(shift[:,0]==0) and np.any(shift[:,1]==0)
                assert abs(np.max(shift[:,1])-8*RISE)<=1
            else:
                assert 0<=shift[:,0].min()<shift[:,0].max()<=25
                assert abs(shift[:,1].min()-8*RISE)<=1
                assert abs(shift[:,1].max()-8*(RISE+(AFT if j==LEAD else FORE)))<=1
            row['towerMM']=(np.max(abs(shift),axis=0)/8.).tolist()
        elif code=='RB22' and item['name'] not in ('Board hanger','Tyre wake board','Wake return'):
            from forebody_rb_flank import IDS
            assert j in IDS
            row['flank']=True
            if j in FLANK:
                assert item['name']=='Sidepod and radiator throat'
                assert abs(nf-(end-start))<100 and abs(nv-(hi-lo))<50
            else:
                assert item['name'].startswith(('Panel fastener','Sidebox latch','Hex socket'))
                assert nv==hi-lo and np.array_equal(a[v:v+nv,6],b[w:hi,6])
                # Half the digitisation step on each XYZ component at
                # each end of the part. Use the distances independently
                # of its new rotation and any alternate cap diagonal.
                from scipy.spatial.distance import pdist
                left=pdist(a[v:v+nv,:3].astype('d')/8.)
                right=pdist(b[w:hi,:3].astype('d')/8.)
                assert np.max(abs(left-right))<=.434,(j,np.max(abs(left-right)))
        elif stay:
            assert item['name'] == 'Board hanger'
            row['remilled'] = True
        else:
            assert item['name'] in ('Tyre wake board', 'Wake return')
            diff = b[w:hi, :3].astype('i')-a[v:v+nv, :3]
            assert diff.any() and (code == 'MAC-26' or not diff[:, 1].any())
            row['moved'] = int(np.count_nonzero(diff.any(axis=1)))
            row['mm'] = (np.abs(diff).max(0)/8.).tolist()
            row['faceDelta'] = end-start-nf
            if not row['faceDelta']:
                row['recut'] = int(np.count_nonzero(np.any(f[t:t+nf].astype('i')-v !=
                                                            g[s:end].astype('i')-w, axis=1)))
            assert max(row['mm']) <= 42.125
        changes.append(row)
        v, t, w, s = v+nv, t+nf, hi, end
    unchanged(len(b), len(g))
    assert (v, t) == (len(a), len(f))
    return dict(vertices=fixed, triangles=intact, aoUpdates=ao, changed=changes,
                relabelled=relabelled, cyclicCorners=cycled)


def aerial_pair(after, entries):
    """Extract the added W17 forward fin and socket, leaving all earlier draws."""
    from forebody_w17_aerial import EXTRA
    assert [r['local'] for r in entries]==list(EXTRA)
    v,f=after
    a=lo=entries[0]['vertices'][0]
    t=begin=entries[0]['triangles'][0]
    assert f[:t].max()<a
    for row,kind in zip(entries,('Telemetry antenna','Aerial grommet'),strict=True):
        l,r=row['vertices']
        b,e=row['triangles']
        assert row['name']==kind and l==a and b==t
        assert np.all(v[a:r,6]==5*32+6)
        assert np.all(v[a:r,2]>0)
        assert a<=f[t:e].min() and f[t:e].max()<r
        assert len(np.unique(f[t:e]))==r-a
        a,t=r,e
    assert len(v)==a and len(f)==t
    return v[:lo],f[:begin]


def service_body(after, entries):
    """Isolate the eight new parts, never discount a moved legacy vertex."""
    from forebody_vcarb_panel import FIRST, COUNT
    b, g = after
    assert [p['local'] for p in entries] == list(range(FIRST, FIRST+COUNT))
    v0 = v = entries[0]['vertices'][0]
    t0 = t = entries[0]['triangles'][0]
    assert v0 > 0 and t0 > 0 and g[:t0].max() < v0
    labels = (('service bead',8), ('cam seat',8), ('cam head',6), ('cam socket',8))
    for j, entry in enumerate(entries):
        lo, hi = entry['vertices']
        a, end = entry['triangles']
        name, material = labels[j%4]
        assert entry['name']=='Shoulder '+name
        assert lo == v < hi and a == t < end
        assert np.all(b[v:hi,6]==(3+j//4)*32+material)
        assert v <= g[t:end].min() and g[t:end].max() < hi
        assert len(np.unique(g[t:end])) == hi-v
        v, t = hi, end
    assert len(b)==v and len(g)==t
    return b[:v0], g[:t0]


def survey(previous, proposed, drive, baseline, kits=True):
    a, b = previous/'Atelier.mesh', proposed/'Atelier.mesh'
    assert not a.samefile(b)
    x, y = a.read_bytes(), b.read_bytes()
    assert drive['surface'] and drive['mesh'] == fingerprint(y) != fingerprint(x) == baseline['mesh']
    assert max(len(x),len(y)) < 100*1024**2
    parts = {'common': compare(read_block(x, 0), read_block(y, 0))}
    for slot, car in enumerate(GRID):
        code = car.code.replace(' ', '-')
        draws = [read_block(v, slot+1) for v in (x, y)]
        group = drive['cars'][code]
        field = 'mantleSpans' if code=='W17' else 'boardSpans'
        if code=='W17':
            from forebody_w17_aerial import IDS as TV
            assert tuple(p['local'] for p in group['aerialSpans'])==TV
            draws[1]=aerial_pair(draws[1],group['aerialSpans'][4:])
        if code == 'VF-26':
            assert [p['local'] for p in group['apronSpans']] == [1090, 1091]
            assert [p['local'] for p in group['inletSpans']] == [43, 124]
        if code=='RB22':
            from forebody_rb_flank import IDS
            assert tuple(p['local'] for p in group['flankSpans'])==IDS
        if code=='A526':
            from forebody_tcam import IDS
            assert tuple(p['local'] for p in group['towerSpans'])==IDS
        if code=='VCARB-03':
            from forebody_vcarb_arch import LEGS
            assert tuple(p['local'] for p in group['strutSpans'])==LEGS
            draws[1]=service_body(draws[1],group['serviceSpans'])
        zones=(group[field]+group.get('apronSpans',[])+group.get('inletSpans',[])
               +group.get('flankSpans',[])+group.get('towerSpans',[])+group.get('strutSpans',[]))
        if code=='W17':zones+=group['aerialSpans'][:4]
        spans=sorted(zones,key=lambda q:q['vertices'][0])
        parts[code] = compare_boards(code, *draws, spans)
        if code=='W17':parts[code]['additional']=group['aerialSpans'][4:]
        if code=='VCARB-03':
            parts[code]['service']=group['serviceSpans']
        if not kits or slot not in (4, 9):
            continue
        filename = 'AMR26.fit' if slot == 4 else 'Atelier.fit'
        prior, candidate = [(directory/filename).read_bytes() for directory in (previous, proposed)]
        assert fingerprint(candidate) == drive['kits'][code]['archive']
        before = extract(prior, 'mesh', x, slot)
        after = extract(candidate, 'mesh', y, slot)
        for variant, base in ((before, x), (after, y)):
            assert all(np.array_equal(s, t) for s, t in
                       zip(read_block(variant, 0), read_block(base, 0), strict=True))
        parts[code+'-kit'] = compare_boards(code, read_block(before, 1), read_block(after, 1),
                                             drive['kits'][code]['boardSpans'])
    assert len(parts) == (14 if kits else 12)
    return dict(previous=fingerprint(x), current=fingerprint(y), size=len(y),
                unchangedVertices=sum(s['vertices'] for s in parts.values()),
                unchangedTriangles=sum(s['triangles'] for s in parts.values()),
                examiner=fingerprint(Path(__file__).read_bytes()), draws=parts)
