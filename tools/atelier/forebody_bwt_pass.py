"""Re-seat the Alpine die or restore the Cadillac seam on both shoulders.

The artists' four sets of shoulders share one graph. The race cameras use
the same die from forebody_deck. Never write to the linked geometry or the
unpainted study. Run with the same Blender arguments as the clearance pass.
"""
import sys
import json
from pathlib import Path
import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from forebody_deck_pass import baseline, check, ed, open_scene, safe, stock, surface_deck
from forebody_mark_books import publish


def run(mode, code=stock.ALPINE):
    assert __debug__ and mode in ('verify', 'publish')
    assert code in (stock.ALPINE, stock.CADILLAC)
    file, receipt = safe(ed.path(code)), safe(ed.receipt(code))

    def read(updated):
        doc = surface_deck(ed.root, code)
        assert doc['sha256'] == ed.digest(file)
        assert ed.digest(baseline(file)) == doc['sideMarks']['parent']
        assert ed.digest(baseline(receipt)) == doc['sideMarks']['record']
        open_scene(file)
        check(code, doc, doc['sideMarks']['geometry'])
        assert stock.REGISTER not in bpy.data.scenes[ed.title(code, 5)]
        if updated:
            assert doc['returnFilm']['authors'] in (stock.authors(), stock.rail_authors())
            assert all(row == stock.spec(code) for row in doc['returnFilm']['groups'].values())
        return doc

    def build(stage, report):
        doc = read(False)
        originals = set()
        with stock.die(code):
            graph = stock.banks.graph(code, False)
        if code == stock.CADILLAC:
            stock.stripe(graph)
        stamp = ed.digest(Path(stock.rail.__file__))
        seen = set()
        for k in '1234':
            scene = bpy.data.scenes[ed.title(code, int(k))]
            assert stock.REGISTER not in scene
            for material, shell in stock.banks.panels(scene, code):
                assert not shell
                if material in seen:
                    continue
                seen.add(material)
                node, = [n for n in material.node_tree.nodes if n.label == stock.TAG]
                originals.add(node.node_tree)
                node.node_tree = graph
            if code == stock.ALPINE:
                scene[stock.REGISTER] = stamp
        assert len(originals) == 1 and graph.users == len(seen) >= 2
        previous, = originals
        assert previous.users == 0
        bpy.data.node_groups.remove(previous)
        doc['returnFilm'] = dict(groups={k: stock.spec(code) for k in '1234'}, authors=stock.authors())
        mesh = doc['sideMarks']['geometry']
        check(code, doc, mesh)
        ed.relative()
        ed.save_staged(stage)
        open_scene(stage)
        check(code, doc, mesh)
        doc.update(file=stage.name, sha256=ed.digest(stage))
        with report.open('x', encoding='utf8') as stream:
            json.dump(doc, stream, ensure_ascii=False, indent=1, allow_nan=False)
        print('Linked shoulders', code, len(seen), mesh, doc['sha256'], flush=True)

    if mode == 'verify' or 'forebody_wheel_print.py' in ed.read(receipt)['returnFilm']['authors']:
        print('Verified shoulders', code, read(True)['sha256'], flush=True)
    else:
        publish(file, receipt, build, lambda: read(True))


if __name__ == '__main__':
    run(*ed.args[2:])
