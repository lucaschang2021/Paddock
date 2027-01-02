"""Rebuild linked camera books for the SideMarks edition without editing sources.

Invoke with Blender, the Forebody library root, the current working directory
and a book name. Use the original camera builders, including their open/save
checks, against one fixed staging slot on the same volume. Reopen the installed
book before accepting it. Never write through an old snapshot or change a mesh.
"""
from pathlib import Path
import json
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from forebody_side_marks import baseline, ed, safe


def publish(book, ledger, build, verify):
    root = ed.root
    stage = safe(root/'.SideMarks.next.blend')
    report = safe(root/'Checks'/'.SideMarks.next.json')
    original, record = baseline(book), baseline(ledger)
    assert ed.read(record)['sha256'] == ed.digest(original)
    # These books already include a previous shoulder registration.
    # Before changing them, verify both the scene and its own receipt.
    approved = {
        'MAC-26-Surface': ('191805d192d9af041cadfcaa29e9de070f2965109f9ede51ef3252f93ab97beb',
                           '92fffd1ffa882e720dd5f1a7a588121bd5ead4e730cd86c8076278bf69bc96ff'),
        'MAC-26-Planform': ('b8ee7c2fbe627f99713936f9c7cdac654e5f0edb8de1aacd5468cf03a4113e8f',
                            'd2f0935223d71637a68f644ecac0da04d0c76d45bf67034bf2d034d3be9943cc'),
        'A526-Surface': ('ee90d39799fba9a6c1e333a465051f22f6bb18a05cddce5ee6dabb04b7572290',
                         'f77d21365665d707e6437705498406be90cd096ef51d85915858110227fdc5d7'),
        'A526-Horns': ('150c5942ff7410310cfcc492f508d2ae9afb8f5e48c63b894f496ed72f70f763',
                       '7f1f607a9de2a87850924946fe619863057ed554a9dc626847a0b48b727877b0'),
        'A526-Planform': ('282b728e22ecd2919a02e1359c74b72020d061ec2f90b9e238ed9174ee054546',
                          '011f145de59e24d85d8a1f38f8c3a1a35f72a2300f386d6252408b2f7f0e3ef3'),
        'MCL40-Surface': ('51e0757b5535ca11c12ab846e4e2e36159b2873c8705c386cb75ab70ddba3adc',
                          'c16e95f89205671e63051fcae588010072eb44a9654709a698a8c2d128d91895'),
        'AMR26-Surface': ('788a8a1d5da4ce3c057522cc774d2f34ba40a5d903483f840097dc94c8f45ac8',
                          'b8521da0dce57b5561ed7b53adfa8f1e9cde841956a4e002d86356b9324365aa'),
        'FW48-Outrigger': ('272a2163c0fc896625452ef77087818ff9ad8a42c2759d5fc2b46e548376f473',
                           'fb4f3d33ccd3c061fe3e942d843a808e3828f8cfd182309464b0f31d9e3b0ad8'),
        'Sakhir': ('01f45a7807a0fa3b20502699e3b0ec59409b600e1dceb5ce8e84cdda4013729c',
                   'bdfc6068a54bd2da859b268fe3e3e392cec070a8d8f633d81f369869cd7e7afc'),
    }
    # These are the accepted first impressions at the measured lens.
    # A second plate must match both its scene and its exact receipt.
    measured = {
        'R26-Planform': ('d05dfc807f4cc733d176e7653bae9bd38e182f178136dbcc44d073ca4d553bc2',
                          'a0fc87f33d6d43598895fed9420c6372c1f0e2bb702d138afaf338660c91bf5d'),
        'MAC-26-Planform': ('2bcdc4316be8c7bfce5b6ac95eb762fdfe6cf9f8e609fbee3d3ad74a0be0286a',
                             'f9aaa666598f3cf3e88b7f17380998c9f1d52287f0b079de22ec1b7082fcc5c1'),
        'MCL40-Surface': ('6f052592a23bb87ef0eb1c4b3e4229a92211f6d62b5b8bd1695f7b262d533cc2',
                           '6e96be4e8d3e423c93baa980de4e4d572fa452358d7d3361306aef75d66882b4'),
        'A526-Surface': ('e739e0dd02d37b07e59d3792706318b238395e4059839c23d4cc8ebbd79a62aa',
                          '0a06e45bc9de1cb19dcdd8f57c176ac6516bcf205e905837da185ee6c2ce26c5'),
        'FW48-Surface': ('38b01480d2ff95d8b23a68a5050941922de1dc66114d81cfc75a2b5f26e1d42f',
                          'f3e70c951a682b6ed234a39bea59965c20585534c834262c0fb8ca31576d8ffa'),
        'FW48-Outrigger': ('366bcb226f17e04911f75ae5116b4bac8d8372105e4ec5d69c7bc899bbe0fd13',
                            'ed522e208975535d3ea6f8877cf628c04d923186e4901b7610add3e9af58e9b4'),
        'A526-Planform': ('62276092f44f155f7f947b70d11209483686e445919ed0d99df80bc964d6e6fd',
                           '33d44246a01603782a4679b6cd41852f7923d0979ee6e00144732049a322cfdf'),
        'A526-Horns': ('e71615997b94c3db5f52989b4345ad453725d74eeb6c9ff6550b2099acd9ed58',
                        '6eed2a12662f685d8365c8f704d4d3e6c8c08cbe7efb1b5110edaabc476fc1d6'),
        'Lineup': ('3001d3f5a9b916bf3a1fe3711c5d99739fd44ce2d3860e0bbf869178a1fd2a9d',
                    'c558aaee8f25be97b322374b21f45317e779eb224257cbd47dca400f367c3dd7'),
        'Matched': ('1cbb34cb89ddcf9a6821e8d216f1258dc16f4b54ce92593ea193ac20bce43677',
                     'fdfc09b49a1ab53c16767a0547059fda401ed212ff769be86a14a0ab3dc1811b'),
    }
    # Accepted flank proofs before the GR join and the two cockpit marks.
    spacing = {
        'VF-26-Surface': ('614aef1669623ac215705bdbce757b1c57658a83733550a1fb962d1339483f6d',
                          '7db74db784d9de47b0ed94f5a3267eaaba1578798e98f8dc6072741408ce40f4'),
        'SF-26-Surface': ('9af302e217b9706884d75ff42585b9b3368df55f1952eed02a50db019d5b24d4',
                          '3c97f699a55f29fa6d9c24d7a2a88c8e800e87726b6e63d0ba02031d196fa5e5'),
        'Sakhir': ('5e801bfa7f4006697ee041112212f6baeeaaf64497c11dad0583700b37aa1727',
                   '889fa1804580edd04e394f2f4a6902750138b7169cbd1b9c8e92886596d14918'),
        'Lineup': ('244cae91c73b28e77c7b329f1aaaf379a55d72b7390c7aa6be0aad9bccdef05c',
                   '0d94154588cf796accb7a9de4381c180ab43d828e06a21bb807eacdd8915f1d8'),
        'Matched': ('159c168239c02da3a3a6f3b1d0b261e9a3d03363e0dfecb7d284f2a4397f5db4',
                    '2d106ac1548e0dfb8aad8be9272416e9d0775f01fdd183f444f2fe1d60edcfec'),
    }
    expected = ed.digest(book), ed.digest(ledger)
    assert ed.read(ledger)['sha256'] == expected[0]
    if not (book.samefile(original) and ledger.samefile(record)):
        assert expected in (approved.get(book.stem), measured.get(book.stem), spacing.get(book.stem))
    prior = safe(root/'.SideMarks.prev.blend')
    previous = safe(root/'Checks'/'.SideMarks.prev.json')
    assert not prior.exists() and not previous.exists()
    assert not stage.exists() and not report.exists()
    try:
        build(stage, report)
        result = ed.read(report)
        assert result['file'] == stage.name and result['sha256'] == ed.digest(stage)
        result['file'] = book.name
        report.write_text(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=1)+'\n',
                          encoding='utf8')
        assert ed.read(report) == result
        assert expected == (ed.digest(book), ed.digest(ledger))
        os.link(book, prior)
        os.link(ledger, previous)
        os.replace(stage, book)
        try:
            os.replace(report, ledger)
            verify()
            assert ed.read(ledger) == result and ed.digest(book) == result['sha256']
        except BaseException:
            os.replace(prior, book)
            if not ledger.samefile(previous):
                os.replace(previous, ledger)
            raise
        print('Reopened linked book', book.name, result['sha256'], flush=True)
    finally:
        for tmp in (stage, report, prior, previous):
            if safe(tmp).is_file():
                tmp.unlink()


def planform(folder, code):
    import forebody_planform_studio as study
    assert code in ('R26', 'MAC-26', 'A526')
    index = ed.root/'Checks/NoseStudies.json'
    old, current = ed.read(baseline(index)), ed.read(index)
    assert old['refs'] == current['refs']
    for car, row in old['cars'].items():
        fresh = current['cars'][car]
        assert dict(row, record=ed.digest(ed.root/'Checks'/(car+'-Planform.json'))) == fresh
    book, ledger = study.paths(code)

    def build(stage, report):
        sources = study.proof(code)
        meta, fitted = study.binder.packet(code)
        study.setup(code, meta, fitted, folder)
        rows = study.inspect(code, meta)
        study.write_reopen(stage, code)
        assert rows == study.inspect(code, meta) and sources == study.proof(code)
        registry = {k: meta[k] for k in ('code', 'source', 'jobs', 'net', 'shift', 'sectors')}
        data = dict(code=code, sources=sources, views=rows, file=stage.name,
                    sha256=ed.digest(stage), registry=registry)
        with report.open('x', encoding='utf8') as f:
            json.dump(data, f, indent=1, ensure_ascii=False, allow_nan=False)

    publish(book, ledger, build, lambda: study.run(code, 'verify', folder))


def run(name):
    assert __debug__
    if name.endswith('-Planform'):
        return planform(Path(ed.args[3]).resolve(strict=True), name.removesuffix('-Planform'))
    if name in ('FW48-Outrigger', 'VCARB-03-Casings'):
        import forebody_wingcase_pass as camera
        camera.use(name.rsplit('-', 1)[0])
    elif name == 'Sakhir':
        import forebody_sakhir_pass as camera
    elif name == 'A526-Horns':
        import forebody_alpine_studio as camera
    elif name == 'Lineup':
        import forebody_lineup as camera
    else:
        assert name == 'Matched'
        import forebody_matched as camera

    key = 'REGISTER' if name == 'Lineup' else 'NOTE'
    book, ledger = safe(camera.BOOK), safe(getattr(camera, key))
    assert book.stem == name
    options = (camera.CARS,) if name in ('Lineup', 'Matched') else ()

    def build(stage, report):
        camera.BOOK = stage
        setattr(camera, key, report)
        try:
            camera.run('publish', *options)
        finally:
            camera.BOOK = book
            setattr(camera, key, ledger)

    publish(book, ledger, build, lambda: camera.run('verify', *options))


if __name__ == '__main__':
    run(ed.args[2])
