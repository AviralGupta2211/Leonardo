"""Minimal procedural articulated robot scene builder, executed inside Blender."""
import argparse,json,sys
from pathlib import Path
import bpy
from mathutils import Vector

def args():
    a=sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
    p=argparse.ArgumentParser(); p.add_argument("--spec",required=True); p.add_argument("--out",required=True); p.add_argument("--blend",required=True)
    return p.parse_args(a)

def mat(name,color,metallic=0.7,roughness=0.28,emission=0.0):
    m=bpy.data.materials.new(name); m.diffuse_color=(*color,1); m.use_nodes=True
    bs=m.node_tree.nodes.get("Principled BSDF"); bs.inputs["Base Color"].default_value=(*color,1); bs.inputs["Metallic"].default_value=metallic; bs.inputs["Roughness"].default_value=roughness
    if emission: bs.inputs["Emission Color"].default_value=(*color,1); bs.inputs["Emission Strength"].default_value=emission
    return m

def main():
    a=args(); spec=json.loads(Path(a.spec).read_text()); out=Path(a.out); (out/"frames").mkdir(parents=True,exist_ok=True)
    bpy.ops.object.select_all(action="SELECT"); bpy.ops.object.delete(use_global=False)
    mats={"titanium":mat("Titanium",(.32,.39,.46)),"gunmetal":mat("Gunmetal",(.055,.075,.095)),"brass":mat("Brass",(.55,.31,.09)),"chrome":mat("Chrome",(.72,.78,.83),.95,.13),"energy":mat("Reactor",(.02,.55,1),.35,.2,4)}
    objects={}
    for c in spec["components"]:
        kind=c["kind"]; loc=c["location"]; dims=c["dimensions"]
        if kind=="empty":
            obj=bpy.data.objects.new(c["name"],None); bpy.context.collection.objects.link(obj); obj.location=loc
        elif kind=="cube":
            bpy.ops.mesh.primitive_cube_add(size=1,location=loc); obj=bpy.context.object; obj.dimensions=dims; bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
        elif kind=="sphere":
            bpy.ops.mesh.primitive_uv_sphere_add(segments=24,ring_count=12,location=loc); obj=bpy.context.object; obj.dimensions=dims; bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
        elif kind=="cylinder":
            bpy.ops.mesh.primitive_cylinder_add(vertices=24,radius=.5,depth=1,location=loc); obj=bpy.context.object; obj.dimensions=dims; bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
        else:
            bpy.ops.mesh.primitive_torus_add(location=loc); obj=bpy.context.object
        obj.name=c["name"]; obj.data.materials.append(mats.get(c["material"],mats["titanium"]))
        if c.get("bevel",0) and obj.type=="MESH":
            mod=obj.modifiers.new("Machined edge radii","BEVEL"); mod.width=min(c["bevel"],.08); mod.segments=3
            obj.modifiers.new("Weighted corner normals","WEIGHTED_NORMAL")
        obj.rotation_euler=c.get("rotation",(0,0,0)); objects[c["name"]]=obj
    for c in spec["components"]:
        if c.get("parent"): objects[c["name"]].parent=objects[c["parent"]]
    scene=bpy.context.scene; end=max(2,round(spec["render"]["duration_seconds"]*spec["render"]["fps"]))
    scene.frame_end=end
    for name in ("shoulder_L","shoulder_R","chest_core"):
        if name in objects:
            o=objects[name]; o.rotation_euler[1]=-.08 if name.endswith("L") else .08
            o.keyframe_insert("rotation_euler",frame=1); o.rotation_euler[1]=0; o.keyframe_insert("rotation_euler",frame=end)
    bpy.ops.mesh.primitive_plane_add(size=200,location=(0,0,-.05)); floor=bpy.context.object; floor.name="Stage"; floor.data.materials.append(mat("Stage",(.012,.018,.027),.25,.48))
    bpy.ops.object.camera_add(location=tuple(spec["camera_location"])); camera=bpy.context.object; camera.name="Leonardo_Camera"
    target=Vector(spec["camera_target"]); camera.rotation_euler=(target-camera.location).to_track_quat("-Z","Y").to_euler(); camera.data.lens=55; scene.camera=camera
    for name,loc,power,size,color in [("Key",(4,-7,8),1800,7,(.68,.82,1)),("Rim",(-5,2,5),2200,5,(.18,.48,1)),("Fill",(4,4,3),900,4,(1,.48,.2))]:
        bpy.ops.object.light_add(type="AREA",location=loc); l=bpy.context.object; l.name=name; l.data.energy=power; l.data.shape="DISK"; l.data.size=size; l.data.color=color; l.rotation_euler=(Vector((0,0,2.3))-l.location).to_track_quat("-Z","Y").to_euler()
    scene.render.engine=spec["render"].get("engine","BLENDER_EEVEE_NEXT")
    scene.render.resolution_x=spec["render"]["width"]; scene.render.resolution_y=spec["render"]["height"]; scene.render.resolution_percentage=100
    scene.render.fps=spec["render"]["fps"]; scene.render.image_settings.file_format="PNG"; scene.render.filepath=str(out/"frames"/"frame_")
    scene.render.threads_mode="AUTO"; scene.world.color=(.025,.025,.025)
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(a.blend).resolve())); bpy.ops.render.render(animation=True)
    marker={"blender_version":bpy.app.version_string,"frame_start":scene.frame_start,"frame_end":scene.frame_end,"render_engine":scene.render.engine,"component_count":len(spec["components"])}
    (out/"blender-completion.json").write_text(json.dumps(marker,indent=2))
if __name__=="__main__": main()
