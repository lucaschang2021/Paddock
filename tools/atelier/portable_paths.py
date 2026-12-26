"""Keep self-contained Blender files independent of the build machine."""
from pathlib import PurePosixPath
import bpy


def local_images():
    for img in bpy.data.images:
        if img.source!='FILE' or not img.users:continue
        assert img.packed_file, img.name
        name=PurePosixPath(img.filepath.replace('\\','/')).name
        assert ':' not in name and name not in ('','.','..')
        # Multi-tile or stereo images must not be collapsed to one filename.
        assert len(img.packed_files)==1
        img.filepath_raw='//'+name
        for part in img.packed_files:part.filepath=img.filepath_raw
        assert img.filepath_raw==img.filepath and len(img.packed_file.data)>0
