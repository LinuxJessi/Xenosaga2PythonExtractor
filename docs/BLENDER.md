# Models in Blender

This page helps you open the game's 3D models in Blender, the free 3D app,
see them with their textures and poses, and paint them.

## In short

* The kit turns every model on the disc into a `.glb` file. A `.glb` is a 3D
  model file that Blender and most 3D apps open.
* Each file carries the model, the painted pictures wrapped around it
  (textures), and for most characters the skeleton that makes it posable
  (the armature) and the game's own motion clips.
* In Blender you open it with **File ▸ Import ▸ glTF 2.0**. Nothing needs to
  be relinked: the pictures are inside the file.
* You can paint over a texture in Blender and the kit can put your painting
  back into a copy of the disc.

## Step by step

1. **In the app:** run the "Start here" cards **Unpack the discs**, then
   **Convert to files you can open**. The models land in
   `out/browse/models/`, laid out like the disc
   (`chain0/model/char/pc/kosmos00.glb`). All 944 models of Disc 1 take about
   a minute.
   To get one model without unpacking the whole disc, use the card
   **Export one 3D model for Blender** instead.
2. Open Blender and choose **File ▸ Import ▸ glTF 2.0**, then pick a `.glb`.
3. Read the next section, "First look", before you decide something is
   broken.

**From a terminal:**

```sh
python cli.py dump   --iso "Disc 1.iso" --out out/
python cli.py browse --out out/ --kinds models      # or plain `browse`, which does everything
```

The first command unpacks the disc. The second converts only the models.
`out/browse/models.csv` then lists each model: whether it had textures and a
skeleton, its triangle count, and whether every numeric check passed.

One model without dumping the disc first:

```sh
python cli.py model --iso "Disc 1.iso" --path 'model\char\pc\kosmos00.pxy' --out kosmos00.glb
```

This reads KOS-MOS straight from the disc image and writes `kosmos00.glb`.

Where to look first: `model/char/pc/` is the party (`shion00`, `kosmos00`,
`jr00`, ...), `model/enemy/` the enemies and bosses, `model/robo/` the E.S.
craft, `model/mobj/` map objects.

## First look: three things that trip people up

* **It looks grey.** Blender opens in Solid shading, which ignores textures.
  Switch to **Material Preview**: the third of the four shading balls at the
  top right of the 3D view (or `Z`, then Material Preview).
* **It is covered in balls, or there is a stray sphere.** Blender's glTF
  importer gives every bone a custom shape, an Icosphere kept in a hidden
  collection named `glTF_not_exported`. That sphere is not part of the model.
  Hide it by turning off **Bones** in the Overlays menu, or select the
  armature and set Object Data ▸ Viewport Display ▸ Display As to **Stick**.
* **It is off screen or tiny.** Press `Home` (View ▸ Frame All) with the mouse
  over the 3D view. Laptops without a numpad can use the View menu for the
  front/side views.

## What you get

* The mesh, its UVs (how the picture is laid onto the surface) and its
  textures, all inside the `.glb`, nothing to relink.
* Vertex colours.
* Skin weights and an armature for the 562 models with a usable skeleton file.
  The bones sit on the mesh: select the armature, switch to Pose Mode, rotate a
  bone.
* The motion clips, one Blender action per clip (see "Animations" below).

## Choosing the motion clips

By default `model` adds every motion file with the model's name
(`motion\kosmos00.xap`, and `yamamoto\mot\kosmos00.xap` when there is one).
You can change that:

* `--motion PATH[#slots]` picks other motion files by path
  (`--motion 'yamamoto\mot\kosm00.xap#0,1'`).
* `--slots` keeps only some slots.
* `--face` adds the face clips.
* `--no-motion` leaves the motion out.

`browse` adds the same-named motion files too, and lists them in the
`motion` column of `models.csv`.

A clip whose block counts are not the skeleton's may belong to another model.
Its action name then ends in the counts, `motion/gno010#03 [counts A30/55]`,
and `model --matched-only` leaves such clips out ([MOTION.md](MOTION.md),
"Clips whose run counts differ").

## Painting textures and putting them back

1. Paint or replace an image in Blender. The images inside each `.glb` are
   named after the PNG files `browse` writes (`009_kosmos00_mune`), and each
   name is unique per texture page, so the kit knows where it goes.
2. Export as glTF 2.0 (.glb).
3. Put the file under `models/chain0/<same path>.glb` in a folder.
4. Run `texture-import` (the app card **Put edited pictures back**; details
   in [MODDING.md](MODDING.md#editing-textures-texture-import)).

Only the images that changed are written, and they go into a copy of the
disc, never your original. Checked with Blender 5.4.0: a plain import and
export changes nothing, and a painted square lands pixel for pixel.

## What to expect

* **Animations: one action per motion clip, at 30 fps.** Set the scene to 30
  fps before importing (Output Properties ▸ Frame Rate). In the Dope Sheet,
  switch to the Action Editor and pick a clip (`motion/shion00#01`). The
  names are the disc file and the slot, because the game's own names for the
  slots are not known. Face clips (`model --face`) key only the six face
  joints: push the body action down to the NLA and put the face action on a
  strip above it. Hair, coats and skirts do not swing: the game simulates
  them and the kit does not ([MOTION.md](MOTION.md)).
* **Materials are double-sided and faces follow the normals.** About one
  triangle in thirty is stored facing the wrong way, and the game mostly draws
  both sides anyway, so the file order cannot be trusted for which way a face
  points.
* **Bones have numbers, not names.** The skeleton files carry no joint names.

## Limits

* **Fifteen skeletons** (some robots and crowd characters, `bos022`, `midle`)
  differ from their mesh's bind pose on a few joints; those may look bent
  until that is understood.
* **Two models** (`tyusya`, `npcr02a`) have a skeleton file too short for the
  mesh, and three skinned ones have none; they are written without an
  armature.
* **One model** (`mobj241`) fails the facing check and is written anyway; the
  CSV says so.
* **Not yet checked against the running game:** whether models are mirrored,
  the colour scale, and which materials should be transparent. If something
  looks wrong in one of those ways, that is a real report: please open an
  issue.

Swept so far: USA Disc 1 (944 models written, one flagged by a check), Japan
Disc 1 (941, one flagged) and the *Xenosaga Freaks* demo (666, five flagged: four
map objects with a skinned batch in a file marked static, one failing the
facing check). USA Disc 2 shares its model data with Disc 1. How the format
works, and how each part was proven: [MODELS.md](MODELS.md).

## Technical details

### Opening a model from the terminal

`open -a Blender --args --python …` does nothing when Blender is already
running. A file that always opens is a `.blend` built in the background:

```sh
blender --background --python-expr "
import bpy
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath='kosmos00.glb')
for ob in bpy.data.objects:
    if ob.type == 'ARMATURE':
        ob.data.display_type = 'STICK'
        for b in ob.pose.bones: b.custom_shape = None
bpy.ops.wm.save_as_mainfile(filepath='kosmos00.blend')
"
open kosmos00.blend
```

This imports the model into an empty scene, shows the bones as sticks, saves
a `.blend` and opens it. (Seen with Blender 5.4 alpha on USA Disc 1's
`kosmos00.glb`: one armature, 11 meshes, 14 textures inside the file.)

### Facing

About one triangle in thirty is stored facing against its normal, and the
game mostly draws without culling, so the kit makes materials double-sided
and orients faces by their normals.
