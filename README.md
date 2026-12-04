<img width="1044" height="498" alt="image" src="https://github.com/user-attachments/assets/178679a0-4419-44f9-9b53-4f4c2d03d478" />


# Rhythm Bot

An auto player for the Roblox rhythm game, for macOS. It watches the note lanes and presses the keys for you, including tap notes, hold notes and star power notes.

**Supported modes**

| Mode  | Keys          |
|-------|---------------|
| 2-key | F J           |
| 4-key | X C V B       |
| 5-key | X C V B N     |

> Heads up: Roblox's rules don't allow automation tools, so using this can get your account banned. If you're playing with other people, let them know you're using it.

---

## Setup (one time)

1. **Put the file somewhere easy.** Put `rhythm_bot.py` in your **Downloads** folder.

2. **Open Terminal.** Press Cmd+Space, type **Terminal** and press Enter.

3. **Check that Python is installed.**
   ```
   python3 --version
   ```
   If it asks to install developer tools, click **Install** and wait for it to finish.

4. **Install the libraries.**
   ```
   pip3 install mss pynput numpy pyobjc-framework-Quartz
   ```

5. **Give Terminal permission.** Go to System Settings → Privacy & Security and turn Terminal on under:
   - **Screen Recording** lets it see the notes.
   - **Accessibility** lets it press keys.
   - **Input Monitoring** lets it hear the hotkeys.

   Then quit Terminal (Cmd+Q) and open it again.

---

## Running it

```
cd ~/Downloads
python3 rhythm_bot.py
```

1. When it asks `Which mode?`, type **2**, **4** or **5** to match the game and press Enter.
2. Wait for `Ready.`
3. In the game, start a song and press **F8** to turn the bot on.

**Hotkeys** (hold **fn** if they change your brightness or volume)

| Key | What it does                          |
|-----|---------------------------------------|
| F8  | Turn the bot on / off                 |
| F9  | Print the mouse position (for setup)  |
| F10 | Quit                                  |

To switch modes, quit with F10 and run it again.

**For 4 and 5-key:** set **STATS** and **STAR POWER** at the bottom of the game screen to hide. Otherwise the score panel and meter cover some lanes, and the bot can't play notes it can't see.

---

## How it works

- Each scan, it looks at a stretch of every lane above the PERFECT/GREAT text and finds every note there.
- It measures how fast the notes are falling and works out exactly when each one will be over its button. A separate timer presses the key at that moment, so slow scans don't make it late.
- **Holds:** when you're holding a hold note, its trail turns white. The bot keeps the key down as long as that trail is white just above the buttons.
- Note speed is measured automatically, so faster or slower songs need no tuning.

---

## What the Terminal shows

```
18.5 ms per scan, note speed 355
```

- **ms per scan:** how long each screen check takes. Lower is better.
- **note speed:** how fast notes are falling. It should stay roughly steady during a song.

---

## Settings

All settings are at the top of `rhythm_bot.py`. Positions are in screen points; hover with your mouse and press **F9** to read them.

| Setting        | What it is                                                         |
|----------------|--------------------------------------------------------------------|
| `MODES`        | Each lane's key, center x position, and note color                 |
| `SCAN_TOP`     | Top of the stretch of lane the bot looks at                        |
| `SCAN_BOTTOM`  | Bottom of it, which must stay above the PERFECT/GREAT text         |
| `HOLD_Y`       | Spot between the judgment text and the buttons, used for holds     |
| `HIT_Y`        | Center of the buttons                                              |
| `LAG`          | Lag allowance in seconds. Raise it if hits are late, lower it if early |
| `HOLD_RELEASE` | How long it keeps holding after a trail ends. Raise it if holds cut out early |

The default positions are for Roblox in full screen on a 14" MacBook Pro at default display scaling.

---

## Troubleshooting

| Problem                                    | Fix |
|--------------------------------------------|-----|
| Nothing happens at all                     | Check all three permissions in Setup step 5, then restart Terminal |
| `No screen capture works`                  | Turn on Screen Recording for Terminal and restart it |
| Hotkeys don't work                         | Hold **fn**, and check Input Monitoring |
| Presses happen in the wrong place          | Hover over each button, press F9, and update `MODES` / `HIT_Y` |
| Hits are consistently a bit late or early  | Adjust `LAG` a little (for example 0.02 or 0.04) |
| Misses notes in one lane in 4/5-key        | Make sure STATS and STAR POWER are hidden |
| Orange notes are ignored                   | The orange color is a guess. Send a screenshot with orange notes so it can be fixed |
