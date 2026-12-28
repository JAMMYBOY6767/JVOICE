# Holodeck, hands and simulations

## Holodeck ("show me a heart")

Folder: `src/jammyvoice/holodeck`.

```mermaid
flowchart LR
  A["show me a heart"] --> B["Search Sketchfab"]
  B --> C["Download, or use a saved copy"]
  C --> D["Page in a browser window"]
  E["Camera and your hands"] --> D
```

- `source.py`: searches Sketchfab, using your key.
- `cache.py`: keeps downloaded models, up to 2 GB, then drops the oldest unused.
- `server.py`: a tiny website only your PC can see. `window.py` opens it in your browser without the usual bars.
- `controller.py`: links your voice, your hands and the page.
- `web/`: the page itself, in JavaScript. `scene.js` draws the 3D, `hands.js` handles grabbing, `panels.js` the information.

## Hand camera (ring menu, clap to close apps)

Folder: `src/jammyvoice/hud`. `gestures.py` turns hand positions into pinches, fists and claps. `web/hud.js` draws the skeleton and the ring menu. `apps.py` closes apps politely, so unsaved work still asks to be saved.

## Hand control (your hand as a mouse)

`tools/gesture.py` finds your hands using MediaPipe, a free Google tool. `tools/pointer.py` turns that into mouse movement. Camera pictures are never saved.

The camera is picked by name: `hands.camera`, normally "camo", which is your phone through Camo Studio.

## 3D models to print ("make this: a cable clip")

`tools/cad.py`. The AI writes a shape as a small OpenSCAD file, OpenSCAD turns it into a printable STL, and the code checks for floating pieces and tries again if it finds any. Saved in `Documents/Jarvis 3D`.

## Simulations ("simulate a pendulum")

Folder: `src/jammyvoice/lab`. The AI writes a small Python program. `runner.py` runs it in a sealed box: no files, no internet, 1 GB of memory and 60 seconds at most. Saved in `Documents/Jarvis Lab`.

Next: [[11 Music and games]]
