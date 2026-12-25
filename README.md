# OM3D Retopo Draw

A Blender add-on for drawing retopology straight onto a high-poly reference mesh. Drop dots, fill quads, extend borders, insert loops and relax, all while the new mesh stays stuck to the surface. If you've used a quad-draw style retopo tool in other 3D apps, it should feel familiar.

Made by Aunmar at [OnMars3D](https://onmars3d.com). Built with Claude.

![Blender's viewport in Retopo Draw mode: a grey monkey head mostly covered in blue quads, with light blue dots on the bare part and a green preview quad next to them](docs/images/retopo-draw-mode.png)

*Drop dots on the high poly, hold Shift, and the green preview shows the quad your click will make.*

## Requirements

- Blender 4.2 or newer (tested on 4.2, 4.5, 5.2 and 5.3)
- A high-poly reference mesh

## Install

1. Download the latest zip from the Releases page, or zip the `om3d_retopo_draw` folder yourself.
2. In Blender go to Edit > Preferences > Get Extensions, open the menu at the top right and choose Install from Disk.
3. Pick the zip. The panel shows up in the 3D Viewport sidebar (N) under the OM3D tab.

If you have version 0.8.4 or older, turn it off or uninstall it first. Blender sees it as a different add-on and keeps both, but only one of them can be on. If you forget, the OM3D tab shows a button that turns the old one off. The Reference and settings saved in your files carry over.

## Quick start

1. In the OM3D tab, set Reference to your high-poly mesh.
2. Click Retopo Draw. It makes a new mesh named after the reference, and the viewport shows RETOPO DRAW MODE.
3. Click on the surface to drop dots, then hold Shift and click between four dots or verts to fill a quad.
4. Press Esc, Enter or right-click to leave the mode.

![The grey high-poly monkey head with its dense triangles on the left, the blue retopo with far fewer faces on the right](docs/images/monkey-before-after.jpg)

*Left, the reference with 23,616 triangles. Right, the retopo I drew on it: 962 faces with Mirror on.*

To carry on later, select the retopo mesh and click Retopo Draw again. Reference has to show the high poly you drew it on. If you picked another one, you get a new mesh for that one, and the mesh you had selected stays as it is.

If you already have a retopo you started by hand or in another tool, select it and go into Edit Mode before you click Retopo Draw. You only need to do that the first time. A mesh with faces that you haven't drawn on before is left alone in Object Mode, so you can't end up drawing into a prop that was still selected.

## Controls in Retopo Draw mode

The extend key is Alt by default and can be switched to Tab in the panel. Do that if you turn the view with Alt, as in Blender's Industry Compatible keymap: Alt with a mouse button then does what it always does in Blender. The key is written as Alt below.

| ![A green preview quad between the border of the mesh and a light blue dot](docs/images/fill-quads.png) | ![A new row of quads pulled out of the border, its outer edge in orange](docs/images/extend-border.png) |
| :---: | :---: |
| Shift+LMB fills a quad between dots and verts | Alt+MMB drag extends the whole border loop |
| ![A finished strip of quads on top of the head and an orange stroke for the next one](docs/images/quad-strip.png) | ![A yellow preview line running through a row of quads](docs/images/insert-loop.png) |
| Alt+LMB drag draws a quad strip | Ctrl+LMB inserts an edge loop |

**Off the mesh**

| Input | Action |
| --- | --- |
| LMB | Drop a dot, or drag a dot (snaps to verts and edges) |
| Shift+LMB | Fill a quad between dots and verts. Inside a hole: 4 edges fill as one quad, an even count opens Grid Fill |
| Alt+LMB drag | Draw a quad strip (Alt+Wheel changes its width) |
| D+drag | Pen: draw a loop or strip |
| Ctrl+Shift+LMB | Delete a dot |

**On the mesh**

| Input | Action |
| --- | --- |
| LMB drag | Move a vert, edge or face (snaps live) |
| Ctrl+LMB | Insert an edge loop |
| Shift+drag | Relax |
| Alt+LMB drag | Extend a border edge |
| Alt+MMB drag, or Ctrl+Alt+LMB drag | Extend a whole border loop |
| Ctrl+Shift+LMB | Delete a vert or face, click an edge to delete its loop, drag to delete faces |
| Ctrl+Shift+MMB drag | Move an edge loop |
| F | Grid fill the hole under the cursor |
| B, then B | Bridge the facing parts of two borders (Ctrl+Wheel for rows, Enter to apply) |
| Ctrl+Shift+RMB | Options popup |
| Esc or RMB during a drag | Cancel the drag |
| Ctrl+Z | Undo |

## Working in plain Edit Mode

You don't have to stay in Retopo Draw. With Live Conform on, Blender's own tools keep the retopo mesh on the reference surface: G, R, S, extrude (E then S is a quick way to copy an edge loop outward), inset, loop cut and bevel. The panel also has:

- **Conform Selected** snaps the selected verts, edges or faces back onto the surface.
- **Bridge Selected** bridges two selected edge loops with divisions that follow the surface.

You can hide the reference with H and verts still land on it. If you switch it off in the Outliner instead (its monitor icon, or its collection), Blender has no mesh to follow, so Live Conform waits until it's back on.

Each retopo mesh remembers the reference it was drawn on, so a scene can hold several (a body and boots, say) and every mesh stays on its own, whichever one the panel shows.

To move a mesh to another high poly on purpose, select it and pick the other one as Reference. A line under it says which one the mesh follows, with the button **Move to This Reference** below it. Every vert goes to the nearest point on the new surface, so line the two up first. Mirror and Surface Offset go along, and one Ctrl+Z brings it all back.

If you delete a high poly and import a new version of it, pick the new one as Reference. The retopo mesh goes by that one from then on, and Conform Selected brings its verts over.

## Recovery copy

Blender pauses its autosave while a tool like Retopo Draw is running, so the add-on keeps its own recovery copy while you draw. It follows Blender's Auto Save preference: same switch, same interval, same temp folder (Preferences > Save & Load, and File Paths > Temporary Files). The copy is named after your file, for example `body_12345_retopo_autosave_1.blend`, and each new one replaces the last. Your own file is never written to.

After a crash, open the copy from the temp folder and use Save As to put it back with your work. The copies stay in the temp folder when Blender closes and are safe to delete. Saving with Ctrl+S now and then is still a good habit, in Blender 4.2 most of all. When the copy is written, that version forgets that your own file has unsaved changes until your next edit, so it can close without asking you to save.

## Panel settings

- **Lock Reference** (icon next to Reference) makes the reference unselectable so clicks only hit the retopo mesh.
- **Mirror** with an X, Y or Z axis adds a mirror across the reference's origin (its orange dot, which is not always the middle of the mesh). Verts on the symmetry line stay on it. A quad strip or pen stroke that goes over the line is cut there, and the mirrored half makes the rest: draw a whole loop around the mouth and you get half of one, closed by its mirror image. What stays is the side your mesh is on, or the side you started on when there's no mesh yet.
- **Surface Offset** pushes the retopo mesh slightly off the surface. Mirror and Surface Offset stay with the mesh they were made for: start Retopo Draw on a mesh again and the panel shows what that one has. A new mesh gets what the panel says.
- **Snap to Edges** lets dragged verts snap onto nearby edges as well as verts.
- **Live Conform** keeps Edit Mode tools on the surface.
- **Display:** face and edge color and opacity, Retopo Overlay (the same look outside the mode, also a button in the viewport header), Backface Culling and Keep Verts on Surface (what Blender's own tools make in the mode snaps back onto the reference; switch it off to build the inside of a mouth, say, and that part stays when you switch it on again).
- **Sizes and Relax:** strip width, pick, fill and weld radius, relax radius and strength.

## Known limitations

- If the reference is scaled differently on X, Y and Z, apply its scale first (Ctrl+A > Scale). Verts still land on the surface without that, but they can slide further than they should.
- Very large jumps off the surface conform to the nearest point, which can fold geometry onto ridges. Work in small moves.
- Shift fill picks the best quad around the cursor from nearby open verts. If it picks the wrong one, drop a dot where you want the corner, since quads that use your dots win.

## About this tool

I built this for my own workflow and I'm sharing it as a starting point. Use it, change it, make it yours. It's provided as is, so test it on a copy of your scene first.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
