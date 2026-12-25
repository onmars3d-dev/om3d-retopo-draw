# Changelog

## Unreleased

### After updating

- Upgrading from 0.8.4 or older: turn that version off or uninstall it first. Blender sees it as a different add-on and keeps both. While the old one is on, this version waits and shows a button at the top of the OM3D tab that turns it off. Before, turning the old one off broke the new one until you restarted Blender. The Reference and settings saved in your files carry over.
- Lock Reference keeps track of the high poly when you rename it. Before, a renamed one stayed unselectable after you picked another reference. If you had made the high poly unselectable yourself, it now stays that way. In a file from an earlier version, click Lock Reference off and on once, or its high poly stays unselectable when you pick another one.

### References, Mirror and Surface Offset

- Every retopo mesh remembers the reference it was drawn on, and Live Conform, Conform Selected, Bridge Selected, Mirror and Surface Offset use that one. Before, they all used whatever Reference was set in the panel, so in a scene with a body and boots a small edit could throw the body's verts onto the boots. When you pick another Reference and start Retopo Draw, you get a new mesh for it, and the mesh you were on stays as it is. If you replace a high poly with a new version, pick that one and its retopo mesh goes by it. Meshes from earlier versions follow the panel until you draw on them again, and their Mirror and Surface Offset now switch along when you pick another Reference.
- New button: Move to This Reference puts a retopo mesh on another high poly, a second version of the sculpt for example. It shows up under Reference when the active retopo mesh follows another one than you picked, with a line that says which. Verts go to the nearest point on the new surface, Mirror and Surface Offset go along, and one Ctrl+Z brings it all back.
- Mirror and Surface Offset stay with the mesh they were made for. If you had switched Mirror off in the panel for another mesh, Live Conform pulled the center line of a mirrored mesh apart, and starting Retopo Draw on that mesh took its Mirror away. Now the panel takes over what the mesh has when you start on it, and a new mesh gets what the panel says. Changing one of the two no longer removes the other.
- With a high poly that came in with an object scale of 0.01, as many FBX files do, Mirror no longer pulls verts onto the center line that aren't on it. On a 2 m character it welded everything closer than about 1 cm, so the middle of the nose, the lips and the chin. Start Retopo Draw once on a mesh you already have to put it right. With a big scale on the parent of the high poly, Keep Verts on Surface left verts alone that were clearly off the surface; that's fixed too.
- With Mirror on, a quad strip or pen stroke that goes over the center line stops there. It was built on both sides before, and its mirrored half lay on top of it, so you had two layers of faces that looked like one. A pen loop around the middle, for a mouth, is now half a loop from the line to the line. A strip down the middle is half as wide, with its mirrored half next to it. Shift fill, Grid Fill and Bridge no longer make a face across the line and tell you why.
- With Mirror on, a vert on the center line stays on it when you drag it, or an edge it belongs to, next to another vert or edge. The snap pulled it off the line, which left a gap in the middle of the model. In the same way a vert next to the line no longer snaps to something on the other half. Extending a border that lies on the center line adds nothing now and says why: the mirrored half goes on from there.
- With Mirror on, a dot next to the center line goes onto the surface there, also when the high poly stands turned in the scene. Some ended up inside the model before, on a turned monkey head up to one in six. With a high poly in millimetres (object scale 0.001), a dot on the upper lip could stay next to the line when you looked from the side, because the nose is in front of it there.
- Retopo Draw no longer draws into whatever mesh happens to be selected. If the active mesh has faces and you haven't drawn on it before, it makes a new retopo mesh and leaves the other one alone. To carry on with a retopo you started somewhere else, go into Edit Mode on it before you click Retopo Draw the first time.
- Starting Retopo Draw with a reference that's switched off in the Outliner (its monitor icon, or its collection) now tells you so. Before, it stopped with a Python error and left an empty retopo mesh and Edit Mode behind. Conform Selected and Bridge Selected tell you too, and Live Conform waits until the reference is back on.
- Clicking Retopo Draw while the retopo mesh itself is switched off in the Outliner (its monitor icon) now tells you so. It stopped with a Python error before.
- When two scenes have the same high poly as their locked Reference, picking another one in the first scene no longer unlocks it for the second.

### Drawing

- Esc or a right-click in the middle of a drag cancels it: verts go back, a new dot or a half extended border is gone, and a strip or pen stroke isn't built. They did nothing before, so you had to finish the drag and undo it. A delete stroke stops there, and one Ctrl+Z brings its faces back.
- On thin parts, a blade, an ear or a shirt under a jacket for example, the mouse takes the edge or face on the side you're looking at. It often took one on the back, so you dragged or deleted the wrong one, and once the back was done, clicks on the front placed no dots.
- On a high poly with a thin wall, a helmet or a sleeve for example, what you build stays on the side of the wall that you work on. A new quad could face inwards there, and the verts of an inserted loop, Grid Fill, Bridge, Relax and the pen could land on the inside of the wall. With Mirror on, so could a vert or an edge that you took past the center line. The same went for a shirt right under a jacket.
- Extending or moving a loop that goes all the way round an arm or a leg keeps its far half on the far side. That half used to land on the near side, on top of the front half. Now the whole loop goes along the surface, stays even where the arm gets thinner, and joins the retopo it meets at the back too.
- Dragging or extending an edge onto a border joins every end that has a snap mark. When both ends landed on the same longer edge, or one on a vert and the other on the edge next to it, only one was joined. The other lay loose on top, so the border looked closed and wasn't.
- A dot or an edge that you drop on a border edge lands on the surface of the reference. Before, it stayed on the straight line between the two corners, so on a round shape it was a little under the surface. With Keep Verts on Surface off it stayed there.
- On a mesh that goes all the way round the model, an edge or face on the far side no longer blocks the one in front of it. Hovering, dragging or deleting at such a spot did nothing.
- Faces and edges you hid with H are left alone. The mouse still found them, so you could drag or delete a face you couldn't see. Inserting, deleting, moving or extending a loop also went on into the hidden part. It stops where that part begins now, like Blender's own loop cut, and there the mesh works like a border. Deleting a vert or an edge where it begins no longer takes hidden faces along.
- Dragging a vert or an edge past the outline of the model no longer leaves it on top of a neighbour. If another vert caught it on the way out, it stayed there without joining, so you got two verts in one place. Now it goes back to its own last spot.
- Extending a border edge straight off the model (Alt+drag past its outline) no longer adds a face without area, with two new verts on top of the old ones. Nothing is added now, and when only one end finds no surface you get a triangle.
- Inserting a loop (Ctrl+click) also works where the ring of faces crosses itself, which happens easily around poles. You get a vert at the crossing, the same as with Blender's loop cut. A ring that comes back to an edge with a third face on it works too. Both stopped halfway with an error before, with the edges cut and the faces not, and the mode ended.
- Bridge: you can cut a loop, extend or draw between the first B and the second. It works out both borders when you press B the second time. A loop cut through the marked edge ended the mode with an error before, and one right next to it gave a bridge that wasn't joined to the new vert. When the marked edge isn't a border any more, its mark goes away.
- Clicking a vert, edge or face no longer nudges it when the mouse slips by a pixel or two. The nudge had no undo step of its own, so the next Ctrl+Z took back more than you expected.
- Deleting a vert (Ctrl+Shift+click) takes along the edges and verts that only belonged to its faces, the way deleting a face does. It left loose edges behind, a corner of a strip for example, and those came along in an export.
- Clear Dots is greyed out unless the active mesh is one you drew with Retopo Draw. It used to delete the loose verts of any mesh, a point cloud or a guide for example.
- Blender's Adjust Last Operation panel (bottom left, after a loop cut for example) can be opened and used while the mode is on. A click on it used to count as a click in the viewport, so it could even drop a dot behind the panel.
- The key list in the status bar comes back after you use one of Blender's own tools in the mode (loop cut, grab, knife). It stayed empty until you restarted the mode. It also changes along when you switch the Extend Key.
- Keep Verts on Surface leaves alone what is off the surface when you switch it on. If you had it off to build the inside of a mouth, for example, the next dot after switching it on flattened that part onto the model, and Ctrl+Z didn't bring it back. Live Conform did the same with that part on your first edit after you left the mode.

### Views

- Quad View: you can draw in all four views, the mode moves along with the mouse. It only worked in one of them before, and closing Quad View could remove the view it was holding on to.
- Blender's navigation gizmo works while the mode is on: the ball with the axes, and the zoom, pan, camera and perspective buttons under it. Clicks there did nothing before, which left you without a way to turn the view if you work on a tablet and don't use a middle button.
- While a Grid Fill, Bridge or pen preview is up, you can use the sidebar and the navigation gizmo too. A click there counted as a click in the viewport before: it applied the fill or the bridge, and with a pen preview nothing happened. In Quad View the preview moves along with the mouse. When you switch Mirror or undo something from the Edit menu in the meantime, the preview goes away and tells you.
- If you turn the view with Alt and the left mouse button (Blender's Industry Compatible keymap), set Extend Key to Tab. Alt with a mouse button then goes to Blender, also while a preview is up. It moved a face or dropped a dot before. Only a plain right-click ends the mode now, so Alt+right-click and Shift+right-click (the 3D cursor) work as usual.
- You can draw in the view of an orthographic camera (Numpad 0). Every click missed the model there, without a message.
- In an orthographic view the tools no longer reach through the model. Before, Relax also moved verts on the far side, a dragged vert could merge with one behind it, and the mouse could grab verts you couldn't see.
- Clicks in an orthographic view that you turned with the numpad no longer miss the model or land on its far side. Small props had it worst: on a 2 cm model it was up to one click in four.
- Switching to another workspace, or closing the viewport you were drawing in, now ends Retopo Draw and tells you so. Before, it kept running unseen and clicks elsewhere could still add verts to the retopo mesh.
- When you maximize the viewport (Ctrl+Space) or go back, Retopo Draw moves along and you can go on drawing. Before, that ended the mode without a message.

### Undo, saving and recovery

- Retopo Draw writes a recovery copy to the temp folder while you draw. Blender pauses its own autosave while the mode is on, so a crash could lose everything since your last save. The copy follows your Auto Save preference and never touches your own file.
- Starting Retopo Draw now saves an undo step. Before, the first Ctrl+Z after your first action could go back to before the retopo object existed and end the session.
- Ctrl+Z no longer ends the mode when it goes back over something that was made or deleted in the meantime, by Separate or by another add-on for example. Blender replaces the mesh object then, and the mode now picks it up again.
- Ctrl+Z leaves the strip width you set with Alt+Wheel alone. It went back to an old value along with the strip when something was made or deleted in the meantime, and in Blender 5.3 also after you had switched Mirror and pressed Ctrl+Z. Before 5.3, other settings you changed while drawing could go back the same way, the Extend Key for example.
- A file you save while you draw keeps your own setting of Blender's Retopology overlay. Retopo Draw has that overlay on while it runs, and a file saved in the middle of it opened with the overlay on for good. The same went for your viewports when you opened another file with Load UI off, and for File > Recover > Last Session. That last one still happens on Blender 4.5, which doesn't tell an add-on that it's closing.
- In Blender 4.2, opening another file after you had drawn could crash Blender in rare cases. The tint left the old scene behind in a place where Blender still looked for it.

### Live Conform

- In Blender 5.3, Ctrl+Z in Edit Mode no longer gets Live Conform and your snapping settings mixed up. Before, a file you saved after such a Ctrl+Z kept Face Nearest snapping instead of your own settings, and after a Ctrl+Z back into Edit Mode the verts no longer stuck to the reference while you dragged them.
- With Live Conform on, Ctrl+Z gives you back the mesh as you saw it. Pressing Tab and then Ctrl+Z could leave verts off the surface that Live Conform had put on it. And going back to something you had made with Live Conform off flattened that part onto the model.
- Switching to another scene while Live Conform is on no longer changes the snapping settings of that scene. Turning the add-on off gives every scene its own settings back.
- Live Conform only turns on face snapping while the reference is visible. With the reference hidden, a vert you dragged could snap to whatever else was in view.
- Live Conform and Keep Verts on Surface leave the verts of Blender's own tools on your side of a thin wall too. After Subdivide on the outside of a helmet, the new verts could go to the inside of it.
- Live Conform follows a reference that was sculpted or edited. Before, a reshaped reference with the same face count kept the old shape until the file was reloaded.
- Live Conform with Mirror no longer re-runs forever on a center-line vert that can't reach the surface (a reference with a gap at its center line, or one that sits off center). It could re-check the whole mesh about 20 times a second while in Edit Mode.
- Live Conform and Keep Verts on Surface also work while an add-on shows your keys on screen, for a recording for example. They used to wait until no other tool was running, and an add-on like that runs all the time.
- Live Conform no longer prints an error for every change when a script or another tool opens a file and goes on working in it.

### Speed

- Moving the mouse over a dense retopo mesh is a lot cheaper. On a sphere with 9,800 faces every mouse move took about 67 ms, and more than 170 ms with Shift or Ctrl held. It's about 20 ms now, whichever key you hold.
- Starting a drag on a dense retopo mesh no longer makes Blender wait. On a sphere with 9,800 faces, every press on a vert, edge or face took 0.15 to 0.5 seconds before anything moved. It's now 0.01 to 0.05 seconds.
- Dragging on a dense retopo mesh is smoother, because Retopo Draw now draws its tint the same fast way while it's on. On a sphere with 9,800 faces every step of a drag took about 140 ms and now takes about 40 ms. The edge line along the mirror plane is a solid line now, without specks of the mirrored half's color in it.
- Extending or moving a whole loop on a dense retopo mesh keeps up with the mouse. With 96 verts in the loop and 9,600 faces, every step took about 0.4 seconds longer than it does now.
- The Retopo Overlay no longer slows the viewport down on a dense retopo mesh. With 22,472 faces in view, a redraw took about 92 ms while turning the view, 261 ms while moving any other object and 48 ms during playback. All three now take about 8 ms or less. The tint is only worked out again when the mesh itself changes.
- With a pen tablet, the highlight only looks at the newest position and skips the points the pen sends in between. On a dense retopo mesh it could fall behind the pen. Drags and pen strokes still use every point.
- In Object Mode the add-on no longer looks through every object in the scene four times a second.

### Panel and overlay

- Every text in the OM3D tab is readable at the sidebar's default width, also with a larger Resolution Scale. Reference, Conform Selected and half of the shortcut list were cut off. Conform Selected and Bridge Selected now sit one below the other, and the long shortcut texts are shorter.
- The name of the mode at the top of the viewport and the hint under it follow Blender's Resolution Scale. Both had a fixed size, so at a scale of 2 the hint was only half as big as Blender's own text. A loop with one edge no longer says "1 edges".
- Outside Retopo Draw, turning off Show Overlays in a viewport now hides the retopo tint along with Blender's own overlays, so a clean look or a screenshot really is clean. While you draw, the tint stays.
- Clearing Reference with Mirror on no longer makes the Retopo Overlay disappear from every retopo mesh. The mirrored half and the offset of the tint now come from each mesh's own Mirror and Surface Offset, so they're right with several retopo meshes in a scene.
- README: the controls table now shows the default extend key (Alt) and lists Ctrl+Alt+LMB drag for extending a border loop. The Mirror tooltip and README say the mirror is across the reference's origin, which is what it has always done.

### For developers

- Internal: the preview geometry of Grid Fill, Bridge and Pen (grid relaxing, bridge rows, pen rings and their width cap) is worked out in `fills.py` and tested on a sphere without a viewport. No change to what the tools build.
- Internal: snapping, surface normals, ray hits, the mirror plane and their tolerances now live in `surface.py`, shared by the drawing tool and Live Conform (one BVH tree instead of two). The tolerances themselves are unchanged.

## 0.8.5
- Mirror and Surface Offset only add their modifiers to a mesh Retopo Draw has worked on. Before, changing them with an unrelated mesh active put the modifiers on that mesh.
- Retopo Draw never draws into a linked duplicate of the reference (which shares its mesh) or into linked library data. It makes a new retopo mesh instead.
- Opening a file, closing the window or disabling the add-on while Retopo Draw is running now cleans up properly: no leftover viewport drawing, status bar text or stuck "on" state.
- Your own snapping settings are kept in the file while Live Conform overrides them, so saving and reopening in the middle no longer loses them. Live Conform also works when "Exclude Non-Selectable" snapping is on and the reference is locked.
- Disabling the add-on unlocks a locked reference, so the high poly isn't left unclickable.
- Numpad Enter exits the mode, like Enter.
- Shift+D and Alt+D work as usual while the mode is on (D on its own still draws a pen loop). A Tab or D released outside the viewport no longer stays "held".
- A clear message when the reference was deleted from the scene.
- A reference with negative scale no longer switches off Keep Verts on Surface.

## 0.8.4
- Shift fill prefers quads that use your dots and refuses thin sliver quads.
- The extension id and folder are now `om3d_retopo_draw`, to match the name. Blender sees this as a new add-on, so remove the old `om3d_topo_draw` install first. Settings and keymaps start fresh.

## 0.8.3
- With Mirror on, the open border along the symmetry line is no longer treated as a hole.

## 0.8.2
- Shift fill inside a hole can close a one-quad notch.

## 0.8.1
- Shift fill with a dot inside a hole builds the dot's quad instead of offering Grid Fill.

## 0.8.0
- Renamed to OM3D Retopo Draw (previously OM3D Topo Draw). The extension id stays `om3d_topo_draw`.

## 0.7.x
- Lock Reference toggle.
- B, B bridges the facing parts of two borders, edge counts don't need to match.
- Retopo Overlay: the tool's look outside the mode, with a viewport header toggle, and Blender's own selection left visible in Edit Mode.
- Shift+click inside a hole fills it (one quad or Grid Fill).
- Ctrl+Shift highlights only the edge loop.
- Live Conform in plain Edit Mode, Conform Selected, Bridge Selected.
- Ctrl+Shift+LMB deletes, Ctrl+Shift+MMB moves edge loops.

## 0.6.0
- Mirror, live snapping to verts and edges, surface offset, Tab+MMB loop extend.

## 0.5.0
- Quad-draw parity pass and a Grid Fill layout fix.

## 0.4.0
- Edge and face drag, edge delete, Keep Verts on Surface, backface culling.

## 0.3.x
- Grid Fill, Bridge, Pen loops and strips, face and edge color and opacity.

## 0.2.0
- Loop extend, loop insert, relax, Clear Dots, Alt as extend key, native undo.

## 0.1.x
- Dots, Shift fill, Tab extend.
