"""Build the local VSE edit in a factory-startup background Blender process."""

import json
import sys
from pathlib import Path

import bpy

arg = json.loads(Path(sys.argv[-1]).read_text(encoding="utf-8"))
out = Path(arg["destination"])
stem = arg["kind"]
if bpy.data.filepath or not bpy.app.background:
    raise RuntimeError("需要新的后台进程")
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.filepaths.file_preview_type = "NONE"
s = bpy.context.scene
s.name = "Xingchang / " + stem
s.render.resolution_x = 1920
s.render.resolution_y = 1080
s.render.resolution_percentage = 100
s.render.fps = arg["fps"]
s.render.use_sequencer = True
s.render.use_compositing = False
s.view_settings.view_transform = "Standard"
s.view_settings.look = "None"
s.sequencer_colorspace_settings.name = "sRGB"
seq = s.sequence_editor_create()
strips = seq.strips
s.frame_start = 1
s.frame_end = arg["frames"]
frame = 1
for clip in arg["clips"]:
    n = clip["frames"]
    if clip["type"] == "still":
        item = strips.new_image(clip["label"], clip["source"], 1, frame, fit_method="FIT")
        item.frame_final_duration = n
    else:
        item = strips.new_movie(clip["label"], clip["source"], 1, frame, fit_method="FIT")
        if item.frame_final_duration != n:
            raise ValueError((clip["label"], item.frame_final_duration, n))
    s.timeline_markers.new(clip["label"], frame=frame)
    frame += n
assert frame == s.frame_end + 1
if arg["proof"]:
    for marker in s.timeline_markers:
        s.frame_set(marker.frame)
        s.render.image_settings.file_format = "PNG"
        s.render.filepath = str(out / f"proof-{marker.frame:06d}.png")
        bpy.ops.render.render(write_still=True)
else:
    prefix = "render-"
    # Prepare a useful timeline view for opening the project.
    if bpy.context.screen:
        areas = [a for a in bpy.context.screen.areas if a.type == "VIEW_3D"]
        for a0 in areas:
            a0.type = "SEQUENCE_EDITOR"
            a0.spaces.active.view_type = "SEQUENCER_PREVIEW"
    s.frame_set(1)
    s.render.image_settings.media_type = "VIDEO"
    s.render.image_settings.file_format = "FFMPEG"
    s.render.ffmpeg.format = "MPEG4"
    s.render.ffmpeg.codec = "H264"
    s.render.ffmpeg.constant_rate_factor = "PERC_LOSSLESS"
    s.render.ffmpeg.audio_codec = "NONE"
    s.render.filepath = "//exports/" + prefix
    dest = out / (stem + ".blend")
    if dest.exists():
        dest = out / (stem + "-retry.blend")
    for strip in seq.strips:
        if strip.type == "MOVIE":
            strip.filepath = bpy.path.relpath(strip.filepath, start=str(out))
        elif strip.type == "IMAGE":
            strip.directory = bpy.path.relpath(strip.directory, start=str(out)).rstrip("/\\") + "/"
    bpy.ops.wm.save_as_mainfile(filepath=str(dest), compress=True, relative_remap=False)
    bpy.ops.wm.open_mainfile(filepath=str(dest))
    s = bpy.context.scene
    for item in s.sequence_editor.strips:
        if item.type == "MOVIE":
            assert Path(bpy.path.abspath(item.filepath)).is_file(), item.filepath
        elif item.type == "IMAGE":
            assert (Path(bpy.path.abspath(item.directory)) / item.elements[0].filename).is_file(), (
                item.directory
            )
    s.render.filepath = str(out / prefix)
    bpy.ops.render.render(animation=True)
    print("SHOWCASE RENDERED", s.frame_end)
