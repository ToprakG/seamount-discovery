"""Build and render a Blender underwater seamount scene from SOJN04MV."""

from __future__ import annotations

import argparse
import math
import random
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
OBJ = ROOT / "data" / "blender" / "sm00f_crop.obj"
OUT = ROOT / "data" / "blender_frames_15s"


def hexc(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)) + (1.0,)


def clear():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for d in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras):
        for x in list(d):
            d.remove(x)


def terrain():
    bpy.ops.wm.obj_import(filepath=str(OBJ), forward_axis='Y', up_axis='Z')
    obj = bpy.context.selected_objects[0]
    obj.name = "SOJN04MV"
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.normals_make_consistent(inside=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    mat = bpy.data.materials.new("Seafloor")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tex = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    mr = nt.nodes.new("ShaderNodeMapRange")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    bump = nt.nodes.new("ShaderNodeBump")
    mr.inputs["From Min"].default_value = -16.0
    mr.inputs["From Max"].default_value = -2.0
    mr.inputs["To Min"].default_value = 0.0
    mr.inputs["To Max"].default_value = 1.0
    mr.clamp = True
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = hexc("#021018")
    ramp.color_ramp.elements[1].position = 0.35
    ramp.color_ramp.elements[1].color = hexc("#07323A")
    e = ramp.color_ramp.elements.new(0.62); e.color = hexc("#146A70")
    e = ramp.color_ramp.elements.new(0.82); e.color = hexc("#49BFB7")
    e = ramp.color_ramp.elements.new(1.0); e.color = hexc("#C8FFF4")
    noise.inputs["Scale"].default_value = 1.8
    noise.inputs["Detail"].default_value = 4.0
    bump.inputs["Strength"].default_value = 0.12
    nt.links.new(tex.outputs["Object"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    bsdf.inputs["Roughness"].default_value = 0.72
    bsdf.inputs["Metallic"].default_value = 0.08
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    obj.data.materials.append(mat)

    # A coarse emissive wireframe overlay makes it read as sonar data.
    dup = obj.copy(); dup.data = obj.data.copy(); dup.name = "SonarWire"
    bpy.context.collection.objects.link(dup)
    wire = bpy.data.materials.new("SonarWireMat")
    wire.use_nodes = True
    wnt = wire.node_tree; wnt.nodes.clear()
    wo = wnt.nodes.new("ShaderNodeOutputMaterial")
    wb = wnt.nodes.new("ShaderNodeBsdfPrincipled")
    wb.inputs["Base Color"].default_value = hexc("#00F0FF")
    wb.inputs["Emission Color"].default_value = hexc("#00F0FF")
    wb.inputs["Emission Strength"].default_value = 0.18
    wb.inputs["Alpha"].default_value = 0.07
    wnt.links.new(wb.outputs["BSDF"], wo.inputs["Surface"])
    wire.blend_method = "BLEND"
    dup.data.materials.append(wire)
    mod = dup.modifiers.new("Wire", "WIREFRAME")
    mod.thickness = 0.07
    mod.use_replace = True
    dup.hide_render = True
    return obj


def beacon():
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.07, location=(0.0, 0.0, -2.5))
    b = bpy.context.object
    mat = bpy.data.materials.new("Beacon")
    mat.use_nodes = True
    nt = mat.node_tree; nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = hexc("#FFB800")
    em.inputs["Strength"].default_value = 4.0
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    b.data.materials.append(mat)
    return b


def seabed():
    bpy.ops.mesh.primitive_plane_add(size=20000, location=(0, 0, -31))
    p = bpy.context.object; p.name = "Seabed"
    mat = bpy.data.materials.new("SeabedMat")
    mat.use_nodes = True
    nt = mat.node_tree; nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bs = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bs.inputs["Base Color"].default_value = hexc("#02141A")
    bs.inputs["Roughness"].default_value = 0.9
    nt.links.new(bs.outputs["BSDF"], out.inputs["Surface"])
    p.data.materials.append(mat)


def volume():
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, -500))
    c = bpy.context.object; c.scale = (3000, 3000, 2000); c.name = "WaterVolume"
    mat = bpy.data.materials.new("WaterVolume")
    mat.use_nodes = True
    nt = mat.node_tree; nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    vol = nt.nodes.new("ShaderNodeVolumeScatter")
    vol.inputs["Color"].default_value = hexc("#02141A")
    vol.inputs["Density"].default_value = 0.012
    vol.inputs["Anisotropy"].default_value = 0.35
    nt.links.new(vol.outputs["Volume"], out.inputs["Volume"])
    c.data.materials.append(mat)


def particles():
    rng = random.Random(8)
    mat = bpy.data.materials.new("MarineSnow")
    mat.use_nodes = True
    nt = mat.node_tree; nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = hexc("#5FB8B4")
    em.inputs["Strength"].default_value = 0.22
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    for _ in range(320):
        near = rng.random() < 0.35
        r = rng.uniform(0.035, 0.085) if near else rng.uniform(0.010, 0.028)
        span = 7.0 if near else 15.0
        bpy.ops.mesh.primitive_ico_sphere_add(
            subdivisions=2 if near else 1, radius=r,
            location=(rng.uniform(-span, span), rng.uniform(-span, span),
                      rng.uniform(-14, 3)))
        bpy.context.object.data.materials.append(mat)


def lights():
    bpy.ops.object.light_add(type="SPOT", location=(0, 10, 30))
    s = bpy.context.object; s.name = "Shaft"
    s.data.energy = 11000; s.data.color = hexc("#B8FFF8")[:3]
    s.data.spot_size = math.radians(42); s.data.spot_blend = 0.35
    s.rotation_euler = (math.radians(15), 0, 0)
    bpy.ops.object.light_add(type="AREA", location=(-35, -25, -5))
    a = bpy.context.object; a.name = "GoldRim"
    a.data.energy = 1600; a.data.color = (1.0, 0.55, 0.05)
    a.data.size = 22
    bpy.ops.object.light_add(type="AREA", location=(30, 15, -1))
    f = bpy.context.object; f.name = "CyanFill"
    f.data.energy = 2500; f.data.color = (0.0, 0.55, 0.65); f.data.size = 25
    for loc, energy, color in [((0, 0, 22), 6000, (0.4, 1.0, 0.95)),
                               ((18, -18, 0), 4500, (0.0, 0.5, 0.6)),
                               ((-18, 18, 0), 3500, (1.0, 0.5, 0.05))]:
        bpy.ops.object.light_add(type="POINT", location=loc)
        p = bpy.context.object
        p.data.energy = energy; p.data.color = color; p.data.shadow_soft_size = 6
    bpy.ops.object.light_add(type="POINT", location=(0, 0, -2))
    g = bpy.context.object; g.name = "SummitGold"
    g.data.energy = 150; g.data.color = (1.0, 0.55, 0.05); g.data.shadow_soft_size = 1.5


def camera():
    bpy.ops.object.camera_add(location=(0, -75, 6))
    cam = bpy.context.object; cam.name = "Camera"
    cam.data.lens = 42
    cam.data.clip_start = 0.1
    cam.data.clip_end = 20000.0
    bpy.ops.object.empty_add(location=(0, 0, -7.5))
    target = bpy.context.object; target.name = "Target"
    tc = cam.constraints.new("TRACK_TO"); tc.target = target
    tc.track_axis = "TRACK_NEGATIVE_Z"; tc.up_axis = "UP_Y"
    keys = [
        (1, (0, -38, 8)),
        (54, (10, -34, 5)),
        (108, (24, -28, 2)),
        (162, (18, -24, 0)),
        (216, (0, -22, 0)),
        (270, (-18, -24, 0)),
        (318, (-26, -32, 4)),
        (360, (0, -40, 8)),
    ]
    for f, p in keys:
        cam.location = p
        cam.keyframe_insert(data_path="location", frame=f)
    for fc in cam.animation_data.action.fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = "BEZIER"
    bpy.context.scene.camera = cam


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--still", type=int, default=0)
    ap.add_argument("--frames", type=int, default=360)
    import sys
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    args = ap.parse_args(argv)
    clear()
    terrain(); seabed(); volume(); particles(); lights(); camera()
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_EEVEE_NEXT"
    sc.render.resolution_x = 1920
    sc.render.resolution_y = 1080
    sc.render.resolution_percentage = 100
    sc.render.fps = 24
    sc.frame_start = 1
    sc.frame_end = args.frames
    sc.render.image_settings.file_format = "PNG"
    sc.render.film_transparent = False
    sc.render.filepath = str(OUT / "frame_")
    if sc.world is None:
        sc.world = bpy.data.worlds.new("World")
    sc.world.use_nodes = True
    bg = sc.world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = hexc("#020D11")
        bg.inputs["Strength"].default_value = 0.10
    try:
        sc.eevee.taa_render_samples = 8
        sc.eevee.use_volumetric_lights = True
        sc.eevee.volumetric_start = 0.1
        sc.eevee.volumetric_end = 2000.0
        sc.eevee.volumetric_tile_size = "8"
    except Exception:
        pass
    OUT.mkdir(parents=True, exist_ok=True)
    if args.still:
        sc.frame_set(args.still)
        sc.render.filepath = str(OUT / f"still_{args.still:04d}.png")
        bpy.ops.render.render(write_still=True)
    else:
        bpy.ops.render.render(animation=True)


if __name__ == "__main__":
    main()
