# SPDX-License-Identifier: GPL-3.0-or-later
"""A recovery copy while Retopo Draw is on. Blender pauses its own autosave for as long as a
modal tool is running, and a drawing session is one, so without this a crash would lose
everything since the last save.

It follows the user's Auto Save preference and interval and writes to the same temp folder.
A copy only ever gets a name that isn't taken, so it can't overwrite anything."""
import os
import tempfile

import bpy

_last = {"blend": None, "path": None, "mtime": None}  # the newest copy this Blender wrote


def due(context, seconds):
    """Is a copy wanted, this long after the last one?"""
    fp = context.preferences.filepaths
    return fp.use_auto_save_temporary_files and seconds >= fp.auto_save_time * 60 and bpy.data.is_dirty


def _free_path(folder):
    stem = os.path.splitext(os.path.basename(bpy.data.filepath))[0] or "untitled"
    n = 1
    while True:
        path = os.path.join(folder, f"{stem}_{os.getpid()}_retopo_autosave_{n}.blend")
        if not os.path.exists(path):
            return path
        n += 1


def save(context):
    """Write the copy, then remove the previous one of the same file. Raises RuntimeError
    or OSError when it can't be written."""
    folder = context.preferences.filepaths.temporary_directory
    folder = bpy.path.abspath(folder) if folder else ""
    if not os.path.isdir(folder):
        folder = tempfile.gettempdir()
    path = _free_path(folder)
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True, check_existing=False)
    old = dict(_last)
    _last.update(blend=bpy.data.filepath, path=path, mtime=os.stat(path).st_mtime_ns)
    # a copy that was changed since is one the artist opened and saved: that one is theirs
    if (old["path"] and old["blend"] == bpy.data.filepath and os.path.exists(old["path"])
            and os.stat(old["path"]).st_mtime_ns == old["mtime"]):
        os.remove(old["path"])
