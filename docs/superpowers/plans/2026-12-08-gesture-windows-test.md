# Gesture-controlled windows: first test

Status: plan only. No code yet. Each step waits for your go-ahead.

## Goal

Test whether moving app windows with hand gestures from a desk webcam feels good enough to keep building. Success is a feel test, not a feature: three windows you can grab, move and resize by pinching, with no voice needed.

## Why this first

- Runs on the PC you already have. No glasses, display or new board.
- Tests the hardest part (reliable hand tracking) before any hardware spend.
- Window placement already exists: `windows_ui.py` moves windows with `SetWindowPos`, and `windows.py` finds them with `EnumWindows`.

## Out of scope

- Glasses, displays, the ESP32, and room mapping.
- Face recognition or anything that identifies people.
- Saving camera frames to disk. Frames stay in memory, the same rule as screenshots.

## What you need

- A USB webcam on the desk, facing your hands. Any 720p or 1080p webcam is enough.
- MediaPipe Hand Landmarker for hand tracking. It runs on CPU, so the current PC is fine.
- **Download approval needed:** the `mediapipe` package and its hand model. I'll ask you first with the filename, source and size before anything downloads.

## Steps

1. **Camera check.** Open the webcam, read frames at 15 to 30 fps, and show the frame rate and a dropped-frame count in the log. Pass: steady frame rate with no crashes for 10 minutes.
2. **Hand tracking check.** Run MediaPipe on the frames and log the 21 landmarks for each hand. Pass: the hand is found in normal desk lighting at arm's length, at least 90% of the time over a 2-minute test.
3. **Pinch detection.** A pinch is the thumb tip and index tip closer than a set distance, measured relative to hand size so it works near and far. Add a short hold time so a flicker doesn't count. Pass: 9 out of 10 deliberate pinches register, and no pinch fires when the hand is just resting.
4. **Window mapping.** Map the pinch point from camera space to screen space. Make a pinch over a window's title bar grab that window; moving the pinch moves the window; opening the pinch drops it. Pass: a window follows the pinch with no visible jump, across three test windows.
5. **Resize.** Two-handed pinch on a window's corners resizes it. Pass: resizing works in both directions without flipping the window.
6. **Feel test.** Use it for 15 minutes on normal work. Note how often it misfires, how tired your arm gets, and what you'd change. This decides whether to continue.

## Privacy and safety

- A visible indicator (a small on-screen dot or the webcam's own light) while tracking is on, with a hotkey or voice command to stop it.
- Frames are processed in memory and never written to disk.
- Tracking starts only when you turn it on. It doesn't run in the background by default.

## Decision point

After step 6, decide together:
- **Good feel:** plan the next version, which could add voice and the glasses.
- **Poor feel:** try a different input (for example, the mouse, or pointing with one finger on the desk) before more hardware.

## Files this will touch (estimate)

- A new module for camera and hand tracking, likely `src/jammyvoice/tools/gesture.py`.
- Window mapping reuses `src/jammyvoice/tools/platform/windows_ui.py`.
- Tests in `tests/`, starting with pinch logic on recorded landmark data so they run without a camera.
