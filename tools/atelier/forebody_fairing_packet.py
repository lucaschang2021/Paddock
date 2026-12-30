"""Send the verified STEP shape to Blender without an intermediate mesh file."""
from pathlib import Path
import io
import json
import sys
import numpy as np

from forebody_fairing_fit import CARS, LIP, TOOL, digest, read, verify, reimport, tessellate


def transfer(root, code):
    source = root/'Checks'/(code+'-Fairing.json')
    record = read(source)
    verify(record, code, root)
    item, = record['items']
    shape, = reimport(root/record['file'], CARS[code], [item], **TOOL).values()
    report, (v, f, n, _) = tessellate(shape, LIP)
    assert report == record['mesh'] and len(v) == report['vertices']
    report.update(id=item['id'], part=LIP, group=6)
    packet = dict(code=code, source=record['sha256'], checks=digest(source),
                  script=digest(Path(__file__)), jobs=[report])
    arrays = dict(v=v, f=f, n=n, manifest=np.frombuffer(json.dumps(packet, allow_nan=False).encode(), 'u1'))
    buf = io.BytesIO()
    np.savez(buf, **arrays)
    return buf.getvalue()


if __name__ == '__main__':
    folder, tag = sys.argv[1:]
    assert __debug__ and tag in CARS
    sys.stdout.buffer.write(transfer(Path(folder).resolve(), tag))
