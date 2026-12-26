"""The additive Track deliverables. No rendering, globbing in user Renders,
network access, or dependency on Blender in the packaging environment.
"""
from pathlib import Path, PurePosixPath
import json
import re

import road_assets

TOOLS = 'Source/tools/atelier/'
BASE = 'Source/Paddock/Resources/'
ASSETS = BASE+'Track/'
ROAD = 'Source/Road/'
STILLS = ASSETS+'Stills/'
DOC = 'Source/docs/frontend/ATELIER_TRACK.md'
COMMANDS = {'Paddock-Track.cmd': 'launch-track.cmd', 'Paddock-Cycles.cmd': 'launch.cmd'}
DATA = ('alignment_history.json', 'bahrain.json', 'calibration_axles.json', 'impressions.json',
        'oblique.json', 'same_number.json', 'side_review.json', 'track_helmet_sources.json', 'road_assets.json',
        'CircuitPrint.png', 'PitSigns.png','EventRims.png','EventCover.png','EventWing.png','nose_points.json','nose_transitions.json','forebody_points.json','support_views.json','bridge_targets.json','camera_targets.json','mirror_targets.json','endplate_targets.json','rear_targets.json')
ARCHIVES = ('json', 'mesh', 'light', 'field', 'shade', 'wet', 'rays', 'coat')
VIEWS = ('hero', 'front', 'cockpit', 'feature', 'side', 'angle', 'mix1', 'mix2', 'mix3')
# The independent structural shot is a rendered plate. Only a full
# studio view carries its own .blend and appears in VIEWS.
MOBILE_VIEWS = VIEWS[:6] + ('survey',) + VIEWS[6:]
STRUCTURE_VIEWS = ('side','angle','survey','plan','front','rear','under','frame','intake',
                   'suspension','deck','cowling','outlet','diffuser','floor','sole','plank','heel')
PROFILE_REPORT = 'Track/Checks/Profiles.json'
REPORTS = ('Angles.json', 'Side.json', 'Outlines.json', 'Coating.json', 'Contacts.json', 'Impressions.json',
           'RayTree.json', 'Rays.json', 'Geometry.json', 'Harness.json', 'Models.csv', 'Parts.csv', 'TrackResources.json',
           'Nose.json','NoseVolume.json','Forebody.json','NosePorts.json','Bridges.json','CameraHead.json','CameraPlan.json','Mirrors.json','Endplates.json','Stern.json','WheelPose.json','Shutters.json','Wheels.json','W17-Registration.json','Intakes.json','Radiators.json',
           'Suspension.json','StationDetails.json','CameraSensitivity.json','Mobile.json','Steering.json')
# Static inputs required by the two offline entry points and the rebuilding tools.
SCRIPTS = tuple("""
    pack.py pack_track.py verify_track_package.py road_assets.py TRACK_TRANSFER.md requirements.txt
    launch.cmd launch-track.cmd desktop.cjs desktop-series.cjs desktop-layout.cjs live.cjs studio.cjs
    desktop-series-check.cjs render-options.cjs ray-check.cjs bake.cjs glb-check.cjs capture-look.cjs paintbook.cjs
    preview.html audit_track.html track_book.html comparison.html darkroom.html motion.html
    catalogue.html inspection.html sections.html paintbook.html darkroom.js lightbox.js live-view.js ray.js
    cone.glsl finishes.glsl floor.glsl liveries.glsl microsurface.glsl plate.glsl ray.glsl reflections.glsl
    secondary.glsl surface.glsl track.glsl wet.glsl wings.glsl
    longitudinal.py longitudinal_review.py longitudinal_review.html longitudinal-review-check.cjs
    build.py edition.py grid.py geometry.py verify.py glb.py step.py live_cycles.py audit_track.py
    aero.py assembly.py bodywork.py closeups.py colourways.py comparison.py emblems.py flanks.py
    film_check.py framing.py framing_check.py lights.py microfinish.py nose_print.py oblique.py optics.py
    photography.py press.py scene_check.py
    print_frame.py print_layout.py ray_tree.py registration.py running_gear.py sculpt.py sweep_spec.py
    w17_flare.py w17_visible_edge.py w17_pose.py wing_print.py wolf_print.py appearance.py catalogue.py coating.py contacts.py
    distance_field.py feature.py floor_light.py front_registration.py inspection.py irradiance.py
    light_basis.py light_groups.py light_solver.py look.py marks.py mix_studies.py motion.py
    photometry.py pit_signs.py plate.py portable_paths.py ray_probes.py compact_faces.py road_meter.py road_solver.py road_horizon.py track_reflector.py survey_sun.py survey_return.py survey_meter.py survey_marks.py sections.py
    sweep.py sweep_check.py test_frames.py instruments.py event_rim_print.py event_cover_print.py event_wing_print.py track_session_print.py track_compounds.py wet_floor.py
    track_aero.py track_aperture.py track_body.py track_fittings.py track_book.py track_coating.py track_finish.py
    track_glb_check.py track_helmet.py track_helmet_check.py track_helmet_paint.py track_lens.py track_bench.py track_meter.py track_mobile.py track_library.py track_library_check.py
    track_marks.py track_profiles.py track_shutter.py track_spindle_probe.py track_projection.py track_resource_check.py track_restraints.py track_road.py
    track_r26_mobile.py track_fit.py fit.js track_test_lacquer.py track_test_surface.py
    track_amr_kit.py track_amr_check.py amr_witness.py track_amr_interface.py
    track_amr_proof.py track_amr_review.py track_amr_review.html track-amr-check.cjs
    track_r26_kit.py track_r26_check.py track_r26_interface.py track_r26_witness.py track_r26_proof.py
    track_r26_review.py track_r26_review.html track-r26-check.cjs
    track_setup.py track_steering.py track_studio.py track_trim.py track_weather.py
    track_camera_plan.py track_rear_wall.py track_rear_check.py track_finprint.py white_stern.py
    track_nose_volume.py track_nose_check.py white_noses.py
    track_halo.py track_root.py track_crest.py track_root_check.py white_roots.py
    track_wheel_dimensions.py track_wheels.py track_w17_wing.py track_w17_wall.py track_endplate_check.py
    profile_meter.py profile_surfaces.py profile_solver.py profile_colour.py profile_return.py track_light_levels.py track_rim_meter.py track_telephoto.py track_test_tyres.py
    track_links.py track_links_check.py track_station_check.py track_pits.py track_sections.py track_boards.py track_sills.py track_straps.py track_seat.py
    track_intake.py track_intake_check.py track_endplates.py track_verify_check.py
    nose_registration.py track_camera_check.py track_clay.py track_cooling.py track_cuts.py track_floor.py
    track_rollover.py track_motion.py mobile_geometry.py
    track_mould.py track_hardware.py track_brake.py track_brake_check.py track_stamp.py
    track_foreplane.py track_monocoque.py track_bridge.py track_access.py track_bridge_check.py track_mast_check.py track_mirrors.py track_mirror_check.py mirror_proof.py track_pose_study.py track_port_check.py track_plank.py track_pods.py track_radiators.py track_radiators_check.py
    track_shoulders.py track_stern.py track_structure.py track_structure.html track-structure-check.cjs
    track_shutter_check.py track_daylight.py track_survey.py track_tail.py track_vents.py track_w17_span.py sections-check.cjs
    white_audit.py white_build.py white_guard.py white_inventory.py white_kinematics.py white_pose_check.py
    white_continuity.py white_measure.py white_micro.py track-print-check.cjs
    wing-distance.cjs white_travel.py white_travel.html travel_review.py white-travel-check.cjs
    white_materials.py white_motion_check.py white_packet.py white_readback.py white_review.html
    white_review.py white_snapshot.py white-review-check.cjs white_wall.py white_atlas.py white_atlas.html white-atlas-check.cjs
    track_outlines.py track_review.py track_review.html track_keel_slice.html track_forebody_review.py track_forebody_review.html track-forebody-check.cjs track-review-check.cjs track-book-check.cjs audit-track-check.cjs
""".split())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_sightlines(tip, team):
    """Bind the point readout to the same signed projections as the report."""
    from math import hypot
    points, traces = tip['points'], tip.get('sights', [])
    require(len(traces)==len(points)>0, 'Missing oblique sightlines '+team)
    for pt,ray in zip(points,traces):
        hit = ray['hit']
        require(len(hit)==2 and 0<=hit[0]<768 and 0<=hit[1]<432 and
                abs(hypot(pt[0]-hit[0],pt[1]-hit[1])-abs(ray['offset']))<.00002,
                'Projected edge changed '+team)
        require(-1301<ray['xf']<=107 and type(ray['limit']) is bool and
                (not ray['limit'] or 0<ray['xf']<=107),
                'Invalid nose station '+team)
        first,station,sides = ray['first'],ray['firstXF'],ray['sides']
        require(len(sides)==2 and all(isinstance(name,str) and 0<len(name)<90
                and name.isprintable() for name in (first,*sides)), 'Missing part name '+team)
        require((first=='Air' and station is None) or
                (first!='Air' and isinstance(station,(int,float)) and -1700<station<4800),
                'Invalid first intersection '+team)
        count = sides.count('Survival cell and nose')
        state = 'limit' if ray['limit'] else ('masked','edge','continues')[count]
        require(state==ray['reading'], 'Wrong first-hit state '+team)
    for key,want in zip(('prior','offset'),tip['errors']):
        average = sum(abs(ray[key]) for ray in traces)/len(traces)
        require(abs(average-want)<.000006, 'Inconsistent nose reading '+team)


def check_name(name):
    parts = name.split('/')
    require(name and not re.search(r'[:\\\x00-\x1f]', name) and all(
        part and not part.endswith(('.', ' ')) for part in parts), 'Invalid package path '+name)
    require(not name.lower().endswith(('.blend1', '.blend2', '.tmp', '.part', '.log', '.pyc')),
            'Unexpected intermediate file '+name)


def cars_by_stem(rows):
    require(len(rows) == len({c['id'] for c in rows}) == 11, 'Track needs eleven teams')
    cars = {}
    for i, car in enumerate(rows):
        stem = car['code'].replace(' ', '-')
        require(re.fullmatch(r'[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*', stem) and car['row'] == i and
                car['plate'] == stem+'.png' and len(car['mixes']) == 3, 'Invalid Track catalogue entry')
        cars[stem] = car
    require(len(cars) == 11, 'Duplicate Track code')
    return cars


def helmet_files(helmet, cars):
    transfers = helmet['transfers']
    require(set(transfers) == set(cars) | {'W17-Silver'}, 'Incomplete helmet transfers')
    result = {'track_helmet_art/'+key+'.png': value for key, value in transfers.items()}
    for item in helmet['supplemental']:
        path = item['asset']
        require(path not in result and re.fullmatch(r'track_helmet_art/[a-z0-9_-]+\.png', path),
                'Invalid or duplicate helmet illustration')
        result[path] = item['assetSHA256']
    require(len(result) == 30, 'Expected 12 helmet transfers and 18 auxiliary marks')
    return {TOOLS+name: value for name, value in result.items()}


def source_names(cars, helmet, movies):
    names = {TOOLS+file for file in DATA}
    names.update(('Source/specs/fia_2026_11teams_spec.json','Source/assets_ref/index.json',
                  'Source/audit_report.md','Source/upgrade_log.md'))
    names.update(helmet_files(helmet, cars))
    names.update(ASSETS+'Atelier.'+ext for ext in ARCHIVES)
    names.add(ASSETS+'Atelier.fit')
    names.add(ASSETS+'AMR26.fit')
    names.update(ROAD+row['file'] for row in road_assets.catalogue())
    names.add(ROAD+'surfaces.json')
    for stem in cars:
        names.add(ASSETS+stem+'.png')
        names.update(STILLS+stem+'-'+view+'.jpg' for view in MOBILE_VIEWS)
        if movies:
            names.add(STILLS+stem+'-light.mp4')
    return names


def profile_names(cars):
    return ({PROFILE_REPORT, 'Track/Review.html','Track/Checks/LightLevels.json','Track/Checks/SurveyMarks.json'} |
            {f'Track/Checks/Proofs/{stem}-profile-01.png' for stem in cars} | {f'Track/Profiles/{stem}.{ext}' for stem in cars for ext in ('png', 'blend', 'json')})


def structure_names(cars):
    names={'Track/Structure.html','Track/Sections.html','Track/Longitudinal.html','Track/Checks/Structure.json',
           'Track/AMR26-Vents.html','Track/STEP/AMR26-Vents.step','Track/Studio/AMR26-survey.blend',
           'Track/Checks/AMR26-Vents.json','Track/Checks/AMR26-Interface.json',
           'Track/Checks/AMR26-Drive.json','Track/Checks/AMR26-Returns.json',
           'Track/R26-Bahrain.html','Track/STEP/R26-Bahrain.step',
           'Track/Checks/R26-Bahrain.json','Track/Checks/R26-Rear.json','Track/Checks/R26-Interface.json','Track/Checks/R26-Drive.json','Track/Checks/R26-Returns.json',
           'Track/Checks/Sections.json','Track/Checks/Clay.json','Track/Checks/StructureViews.json'}
    for stem in cars:
        names.update((f'Track/Structure/{stem}.js',f'Track/DXF/{stem}-left.dxf',f'Track/DXF/{stem}-nose.dxf'))
        names.update(f'Track/Structure/{stem}-{view}.png' for view in STRUCTURE_VIEWS)
        names.update(f'Track/Studio/{stem}-survey.{ext}' for ext in ('png','json'))
    return names


WHITE_DETAILS = {
    'W17': ('Linkage', '尾翼连杆'),
    'SF-26': ('roll', '双层导流翼'),
    'MCL40': ('Latch', '快拆扣件'),
    'RB22': ('hub', '前轮锁止'),
    'AMR26': ('cowl', '高肩百叶'),
    'A526': ('T-Cam', '相机与气流整流片'),
    'FW48': ('nose', '鼻肩与翼脚'),
    'VCARB-03': ('nose', '鼻锥折肩'),
    'VF-26': ('joint', '单体壳接缝'),
    'R26': ('waist', '侧箱腰线'),
    'MAC-26': ('RIS', '尾灯腔体'),
}
WHITE_INDEX = 'Track/White/Index.html'
WHITE_SHEETS = ('-form.webp','-assembly.webp','-lines.webp','-wire.webp')
WHITE_SUFFIXES = ('.blend','.png','.json','-micro.png') + WHITE_SHEETS


def white_names(cars):
    names = {WHITE_INDEX,'Track/White/Travel.html','Track/White/Endplates.jpg','Track/White/Crests.jpg','Track/White/Stern.jpg','Track/White/Noses.jpg','Track/White/Roots.jpg','Track/White/Halos.jpg','Track/White/Pitots.jpg','Track/White/Seats.jpg','Track/White/CameraPlan.jpg','Track/White/Comparison.jpg','Track/White/Details.jpg','Track/White/Measurements.json','Track/White/Continuity.json','Track/White/Details.json','Track/White/Actuation.json'}
    names.update('Track/White/'+stem+'-'+WHITE_DETAILS[stem][0]+'.png' for stem in cars)
    names.update('Track/White/'+stem+suffix for stem in cars for suffix in WHITE_SUFFIXES)
    return names


def output_names(cars, movies, profiles=False, white=False):
    names = {'Paddock-Track.html', 'Track/Track.html', 'Track/Alignment.html',
             'Track/GLB/Validation.json', 'Track/STEP/Grid.json'}
    names.update('Track/Checks/'+file for file in REPORTS)
    if white:
        names.update(white_names(cars))
    if profiles:
        names.update(profile_names(cars))
        names.update(structure_names(cars))
    names.update('Track/Checks/Proofs/'+stem+'-angle-01.png' for stem in cars)
    names.update('Track/Checks/Proofs/W17-'+view+'-01.png' for view in ('front', 'cockpit'))
    if movies:
        names.add('Track/Checks/Sweeps.json')
    for stem in cars:
        names.update(('Track/GLB/'+stem+'.glb', 'Track/STEP/'+stem+'.step'))
        for view in VIEWS:
            key = 'Track/Studio/'+stem+'-'+view
            names.update(key+suffix for suffix in ('.json', '.png', '.blend'))
        if movies:
            names.update('Track/Sweeps/'+stem+suffix for suffix in ('.mp4', '.blend'))
    return names


def optional_output(name):
    # Public review sheets only. Never recurse through captures, contact
    # sheets in progress, unselected camera settings or Blender backups.
    if name == 'Track/README.md':
        return True
    if not name.startswith('Track/Checks/'):
        return False
    path = PurePosixPath(name)
    if re.search(r'(?i)(?:^|[-_])(?:test|tmp|temp|debug|draft|preview|scratch|personal|private|backup|old|camera|capture)',
                 path.name):
        return False
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]*\.[a-z0-9]+', path.name):
        return False
    parent = path.parent.as_posix()
    if parent == 'Track/Checks':
        return path.suffix in ('.json', '.csv') and name not in (PROFILE_REPORT, 'Track/Checks/Sweeps.json')
    if parent == 'Track/Checks/Proofs':
        return path.suffix in ('.png', '.jpg', '.svg') and path.name.casefold() not in (
            'references.jpg', 'overview.jpg', 'cockpits.jpg', 'helmets.jpg')
    if parent == 'Track/Checks/Proofs/Helmets':
        # A separate internal comparison booklet contains reference photos.
        # Only the Cycles-only release booklet may be distributed.
        return path.name in ('index.html', 'helmets.jpg', 'cockpits.jpg', 'sources.json', 'Ink2.json', 'Ink4-W17.json',
                             'HelmetLibrary.blend', 'Verified.json')
    return parent == 'Track/Checks/Proofs/Helmets/Cycles' and path.suffix == '.png'


def source_path(repo, road, name):
    if name.startswith(ROAD):
        return road/name.removeprefix(ROAD)
    return repo/name.removeprefix('Source/')


def regular(file, root):
    require(file.is_file() and file.stat().st_size > 0 and not file.is_symlink() and
            file.resolve().is_relative_to(root.resolve()), 'Missing or non-local file '+file.name)
    return file


def sources(repo, road):
    road_assets.verify(road)
    cars = cars_by_stem(json.loads((repo/(ASSETS+'Atelier.json').removeprefix('Source/')).read_bytes()))
    helmet = json.loads((repo/'tools/atelier/track_helmet_sources.json').read_bytes())
    movies = any(source_path(repo, road, STILLS+stem+'-light.mp4').is_file() for stem in cars)
    names = source_names(cars, helmet, movies)
    if source_path(repo, road, DOC).is_file():
        names.add(DOC)
    for name in sorted(names):
        file = source_path(repo, road, name)
        yield regular(file, road if name.startswith(ROAD) else repo), name


def outputs(folder, cars, movies):
    profiles = any((folder/name).exists() for name in profile_names(cars))
    white = any((folder/name).exists() for name in white_names(cars))
    names = output_names(cars, movies, profiles, white)
    if (folder/'Track/README.md').is_file():
        names.add('Track/README.md')
    for section in ('', 'Proofs', 'Proofs/Helmets', 'Proofs/Helmets/Cycles'):
        directory = folder/'Track/Checks'/section
        if directory.is_dir():
            for file in directory.iterdir():
                name = file.relative_to(folder).as_posix()
                if file.is_file() and optional_output(name):
                    names.add(name)
    # A half-copied optional set must not silently look like an edition
    # without movies. An unrelated file in Sweeps never becomes a member.
    if not movies:
        require(not (folder/'Track/Checks/Sweeps.json').exists() and
                not any((folder/'Track/Sweeps'/(stem+ext)).exists()
                        for stem in cars for ext in ('.mp4', '.blend')), 'Missing eleven mobile light passes')
    for name in sorted(names):
        yield regular(folder/name, folder), name


def command_bytes(data):
    return data.decode('ascii').replace('\r\n', '\n').replace('\n', '\r\n').encode('ascii')


def launchers(root, tools):
    for name, template in COMMANDS.items():
        file = root/name
        file.write_bytes(command_bytes((tools/template).read_bytes()))
        yield file, name
