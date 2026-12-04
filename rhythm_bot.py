#!/usr/bin/env python3
"""
Auto player for 2 / 4 / 6-key modes (macOS).

How it works
  - Every scan it looks at a stretch of each lane (above the PERFECT/GREAT text),
    finds every note in it, and works out exactly when each one will be over
    the button. A separate timer presses the key at that moment.
  - Note speed is measured automatically from how far notes move between scans.
  - Holds: once a key is down, a hold trail turns white just above the buttons.
    While it's white the key stays held.

Hotkeys (you may need to hold fn):
  F9  = print mouse position (use it to set the numbers below)
  F8  = start / stop
  F10 = quit
"""
import time
import threading
import statistics
from collections import deque

import numpy as np
from pynput import keyboard, mouse

# ---------------- settings (screen points, use F9 to check) ----------------
# For each mode: (key, lane center x, note color)
MODES = {
    "2": [("f", 723, "green"), ("j", 789, "red")],
    "4": [("x", 657, "green"), ("c", 723, "red"), ("v", 789, "yellow"), ("b", 855, "blue")],
    "5": [("x", 624, "green"), ("c", 690, "red"), ("v", 756, "yellow"), ("b", 822, "blue"),
          ("n", 888, "orange")],
}
SCAN_TOP = 470      # top of the stretch of lane the bot looks at
SCAN_BOTTOM = 645   # bottom of it (must stay above the PERFECT/GREAT text)
HOLD_Y = 697        # between the judgment text and the buttons
HIT_Y = 737         # center of the buttons
SIDE = 4            # also checks this many points left/right of each lane's center

LAG = 0.03            # screen + key + game lag in seconds. Usually leave this alone.
TAP_LENGTH = 0.035    # shortest a tap stays pressed
HOLD_CHECK = 0.07     # how long to wait for a hold trail to turn white before calling it a tap
HOLD_RELEASE = 0.10   # after a hold trail leaves HOLD_Y, wait this long before letting go
KEY_GAP = 0.02        # min time a key stays up between two presses, so the game sees both
# ----------------------------------------------------------------------------

NOTE_SIZE = 26        # a note's height in points
MIN_SIGHTINGS = 3     # a note must be seen this many times before it's played (filters junk)


# note colors: (lowest hue, highest hue, min saturation, min brightness)
COLORS = {
    "red":    (-15, 15, 0.45, 80),
    "orange": (15, 40, 0.45, 100),
    "yellow": (40, 65, 0.40, 100),
    "green":  (75, 160, 0.15, 55),
    "blue":   (190, 240, 0.30, 70),
}


def note_mask(rgb, color):
    """rgb: int array (..., 3). True where the pixel looks like a note of this color."""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    span = np.maximum(mx - mn, 1)
    hue = np.where(mx == r, 60 * (g - b) / span,
          np.where(mx == g, 120 + 60 * (b - r) / span, 240 + 60 * (r - g) / span))
    hue = np.where(hue > 345, hue - 360, hue)           # so red wraps around to just below 0
    sat = (mx - mn) / np.maximum(mx, 1)
    lo, hi, min_sat, min_val = COLORS[color]
    own = (hue >= lo) & (hue <= hi) & (sat >= min_sat) & (mx >= min_val)
    cyan = (hue >= 170) & (hue <= 200) & (sat >= 0.4) & (mx >= 150)    # star power notes
    return own | cyan


# ---------------- screen capture (picks the fastest that works) ----------------
def make_grabbers():
    grabbers = {}
    try:
        import Quartz

        def quartz(region):
            rect = Quartz.CGRectMake(region["left"], region["top"], region["width"], region["height"])
            img = Quartz.CGDisplayCreateImageForRect(Quartz.CGMainDisplayID(), rect)
            if img is None:
                return None
            w, h = Quartz.CGImageGetWidth(img), Quartz.CGImageGetHeight(img)
            bpr = Quartz.CGImageGetBytesPerRow(img)
            data = Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(img))
            return np.frombuffer(data, dtype=np.uint8).reshape(h, bpr // 4, 4)[:, :w]

        grabbers["quartz"] = quartz
    except ImportError:
        pass
    try:
        import mss
        sct = mss.mss()

        def mss_grab(region):
            img = sct.grab(region)
            return np.frombuffer(img.bgra, dtype=np.uint8).reshape(img.height, img.width, 4)

        grabbers["mss"] = mss_grab
    except ImportError:
        pass
    return grabbers


def pick_grabber(region):
    best = None
    for name, fn in make_grabbers().items():
        try:
            if fn(region) is None:
                continue
            t = time.perf_counter()
            for _ in range(10):
                fn(region)
            ms = (time.perf_counter() - t) * 100
            print(f"  {name} capture: {ms:.1f} ms")
            if best is None or ms < best[1]:
                best = (name, ms, fn)
        except Exception as e:
            print(f"  {name} capture failed: {e}")
    if best is None:
        raise SystemExit("No screen capture works. Check Screen Recording permission.")
    print(f"Using {best[0]}")
    return best[2]


# ---------------- finding notes in one screenshot ----------------
def find_notes(img, lane_x, color, region, scale):
    """Returns the y (points) of each note center in this lane, top to bottom."""
    cols = [int((x - region["left"]) * scale) for x in (lane_x - SIDE, lane_x, lane_x + SIDE)]
    y0 = int((SCAN_TOP - region["top"]) * scale)
    y1 = int((SCAN_BOTTOM - region["top"]) * scale)
    strip = img[y0:y1, cols, :3][..., ::-1].astype(np.int16)        # BGRA -> RGB
    hit = note_mask(strip, color).sum(axis=1) >= 2                    # 2 of 3 columns agree
    edges = np.diff(np.concatenate(([0], hit.astype(np.int8), [0])))
    starts, ends = np.where(edges == 1)[0], np.where(edges == -1)[0]
    notes = []
    for a, b in zip(starts, ends):
        length = (b - a) / scale
        if b >= len(hit) or length < NOTE_SIZE * 0.7:
            continue        # cut off at the bottom, or too small to be a note (text, sparks)
        if a == 0 and length < NOTE_SIZE * 1.3:
            continue        # cut off at the top
        bottom = SCAN_TOP + b / scale
        notes.append(bottom - NOTE_SIZE / 2)   # use the bottom edge: a hold's trail can sit above it
    return notes


def main():
    mode = input(f"Which mode? ({' / '.join(MODES)}): ").strip()
    if mode not in MODES:
        raise SystemExit(f"Mode {mode!r} isn't set up yet.")
    lanes_cfg = MODES[mode]

    xs = [x for _, x, _ in lanes_cfg]
    region = {
        "left": min(xs) - SIDE,
        "top": SCAN_TOP,
        "width": max(xs) - min(xs) + 2 * SIDE + 1,
        "height": HOLD_Y - SCAN_TOP + 1,
    }
    grab = pick_grabber(region)

    kb = keyboard.Controller()
    ms = mouse.Controller()
    lock = threading.Lock()
    run = {"on": False, "quit": False}
    speeds = deque([360.0], maxlen=40)
    lanes = {
        key: {"x": x, "color": color, "queue": [], "white": False, "last_note": 0.0,
              "down": False, "pressed_at": 0.0, "released_at": 0.0,
              "is_hold": False, "white_gone": None}
        for key, x, color in lanes_cfg
    }

    def release(k):
        L = lanes[k]
        if L["down"]:
            kb.release(k)
            L["down"] = False
            L["released_at"] = time.perf_counter()

    # ---------- timer thread: presses / releases keys at the right moment ----------
    def player():
        while not run["quit"]:
            now = time.perf_counter()
            with lock:
                for k, L in lanes.items():
                    if not run["on"]:
                        release(k)
                        continue
                    q = L["queue"]
                    too_close = 0.6 * (NOTE_SIZE + 6) / statistics.median(speeds)
                    while q and q[0]["t"] <= now and (
                            q[0]["seen"] < MIN_SIGHTINGS                   # barely seen: junk
                            or q[0]["t"] - L["last_note"] < too_close):    # same note twice
                        q.pop(0)
                    due = q and q[0]["t"] <= now
                    soon = q and q[0]["t"] - now < KEY_GAP + 0.01
                    holding = L["down"] and L["is_hold"] and L["white"]

                    if due and holding:
                        L["last_note"] = q.pop(0)["t"]    # that "note" was the hold's trail
                    elif due:
                        if L["down"]:
                            release(k)                    # let go first so the game sees a new press
                        elif now - L["released_at"] >= KEY_GAP:
                            L["last_note"] = q.pop(0)["t"]
                            kb.press(k)
                            L.update(down=True, pressed_at=now, is_hold=False, white_gone=None)
                    elif L["down"]:
                        held_for = now - L["pressed_at"]
                        if L["white"] and held_for > TAP_LENGTH:
                            L["is_hold"] = True
                            L["white_gone"] = None
                        elif not L["is_hold"]:
                            if held_for > HOLD_CHECK or (soon and held_for > TAP_LENGTH):
                                release(k)                # tap finished
                        else:
                            L["white_gone"] = L["white_gone"] or now
                            if now - L["white_gone"] >= HOLD_RELEASE:
                                release(k)                # hold finished
            time.sleep(0.0005)

    threading.Thread(target=player, daemon=True).start()

    def on_press(key):
        if key == keyboard.Key.f8:
            run["on"] = not run["on"]
            if not run["on"]:
                with lock:
                    for L in lanes.values():
                        L["queue"].clear()
            print("ON" if run["on"] else "OFF")
        elif key == keyboard.Key.f9:
            x, y = (int(v) for v in ms.position)
            print(f"mouse: ({x}, {y})")
        elif key == keyboard.Key.f10:
            run["quit"] = True
            return False

    keyboard.Listener(on_press=on_press).start()
    print("Ready. F9 = mouse position, F8 = start/stop, F10 = quit")

    scans, t0 = 0, time.perf_counter()
    while not run["quit"]:
        if not run["on"]:
            time.sleep(0.01)
            continue

        before = time.perf_counter()
        img = grab(region)
        t = (before + time.perf_counter()) / 2          # moment the screenshot was taken
        scale = img.shape[1] / region["width"]           # 2.0 on Retina
        speed = statistics.median(speeds)
        hy = int((HOLD_Y - region["top"]) * scale)

        with lock:
            for k, L in lanes.items():
                notes = find_notes(img, L["x"], L["color"], region, scale)

                # schedule each note for when it reaches the button.
                # A note seen again updates its entry; once it has been tracked for a
                # while, its total distance / time gives an accurate note speed.
                for y in notes:
                    when = t + (HIT_Y - y) / speed - LAG
                    match = 14 / speed                   # same note if within 14 points of travel
                    for ev in L["queue"]:
                        if abs(ev["t"] - when) < match:
                            ev["t"] = when
                            ev["seen"] += 1
                            if t - ev["t0"] > 0.15 and y > ev["y0"]:
                                speeds.append((y - ev["y0"]) / (t - ev["t0"]))
                            break
                    else:
                        L["queue"].append({"t": when, "seen": 1, "y0": y, "t0": t})
                        L["queue"].sort(key=lambda e: e["t"])

                # hold trail check
                x = int((L["x"] - region["left"]) * scale)
                s = int(SIDE * scale)
                row = img[hy, [x - s, x, x + s], :3].astype(np.int16)
                L["white"] = int((row.min(axis=1) > 170).sum()) >= 2

        scans += 1
        now = time.perf_counter()
        if now - t0 >= 3:
            print(f"{(now - t0) / scans * 1000:.1f} ms per scan, note speed {statistics.median(speeds):.0f}")
            scans, t0 = 0, now

    with lock:
        for k in lanes:
            release(k)
    print("Bye")


if __name__ == "__main__":
    main()
