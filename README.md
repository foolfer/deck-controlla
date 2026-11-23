# DeckPad (deck-controlla)

Use a Steam Deck as a **wired USB gamepad** for a Windows PC, like DeckJoy did,
with nothing to install on the PC.

By default the Deck shows up on the PC as an **Xbox 360 controller**. Windows
drives it with its own built-in driver, so Edge / Xbox Cloud Gaming, the Xbox
app and games see a normal Xbox controller. You don't need Steam's controller
translation on the PC.

- **Wired, low latency:** reports go over USB at a 1 ms polling interval, and
  only when something changes.
- **Steam Input still works:** DeckPad reads the controller Steam Input creates
  on the Deck, so your layouts and back-button bindings apply.
- **Rumble:** vibration from the game is played on the Deck.
- **Survives SteamOS updates where possible:** it's one Python file using only
  the standard library. It uses no extra packages, no custom kernel modules and
  no changes to the read-only system, and it sets up the USB port from scratch
  every time it starts.
- **Fallback:** `--mode hid` makes it a generic USB gamepad, as DeckJoy did, if
  Xbox 360 mode doesn't work on your setup.

## How it works

```
Deck controls -> Steam Input -> virtual Xbox pad (evdev) -> deckpad.py
    -> USB device mode (configfs + FunctionFS) -> USB-C cable -> PC sees "Xbox 360 Controller"
```

## Setup (once)

1. **Turn on USB device mode in the BIOS.** Power the Deck off. Hold
   **Volume Up** and press **Power**. Go to **Setup Utility → Advanced →
   USB Configuration → USB Dual Role Device** and set it to **DRD**. Save and
   exit. (If DeckJoy worked before, this is probably already set.)
2. **Get the files onto the Deck.** In Desktop Mode, download this repository
   (*Code → Download ZIP*, or `git clone`) to e.g. `/home/deck/deck-controlla`.
3. **Set a password** if you never did: open Konsole and run `passwd`.
4. **Install.** In Konsole, in the `deck-controlla` folder:
   ```bash
   ./install.sh
   ```
   This copies DeckPad to `/etc/deckpad` and sets up a small system service
   that starts DeckPad when you launch it from Game Mode, then prints a
   `check` report. Your password is only needed here: launching from Game Mode
   uses no sudo at all.
5. **Add to Steam:** Steam → *Games → Add a Non-Steam Game* → *Browse* → pick
   `deck-controlla/deckpad/launch.sh`. You can rename it to "DeckPad".

## Playing

1. Go back to Game Mode and connect the Deck to the PC with a USB-C cable.
   This needs a cable that carries data, not a charge-only one.
2. Launch **DeckPad** from your library. A terminal shows
   `PC connected: Windows sees an Xbox 360 controller.`
3. On the PC, open Xbox Cloud Gaming in Edge directly. You don't need to launch
   it through Steam or the Xbox app.
4. To stop, quit the game from the Steam menu. The USB port goes back to normal.

DeckPad only reads the controller while it is the running game, which is why
it's launched from Game Mode. While it runs, the Deck's USB port is a gamepad,
so a dock or USB stick on that port won't work until you quit DeckPad.

**If you keep launching Edge through Steam on the PC:** Steam may also pick up
the "Xbox 360 controller" and translate it a second time. Either launch Edge
directly, or disable Steam Input for that shortcut on the PC.

## Commands

All commands are run on the Deck with `sudo python3 deckpad/deckpad.py <command>`:

| Command | What it does |
|---|---|
| `check` | Diagnoses BIOS/USB mode, kernel support, gamepads found, install state |
| `test` | Shows the buttons/sticks DeckPad reads, without USB |
| `run` | Starts the gamepad (`--mode xinput\|hid\|auto`, `--swap-xy`, `--no-rumble`, `-v`) |
| `install` / `uninstall` | Sets up / removes the service used for launching from Game Mode |

To pass options from Game Mode, put them in the shortcut's **Launch Options**,
e.g. `--mode hid`.

## Troubleshooting

- **"not installed, or a SteamOS update removed it"**: run `./install.sh` again.
- **Updating DeckPad**: download the new files and run `./install.sh` again.
- **"USB port is not in device mode"**: check the BIOS setting (step 1), and
  that the cable is plugged in to the PC.
- **"kernel lacks usb_f_fs"**: Xbox 360 mode needs FunctionFS. `auto` falls back
  to the generic HID mode by itself. Send the `check` output if neither works.
- **Windows shows "USB device not recognized"** in Xbox mode: try
  `--mode hid`, and report what `run -v` printed.
- **X and Y are swapped**: add `--swap-xy` to the launch options.
- **L2/R2 act backwards in `--mode hid`** (e.g. braking accelerates; Steam on
  the PC shows the triggers as pressed at rest): add `--invert-triggers`.
- **No input reaches the PC**: run `test` from a Game Mode launch (add
  `test` as launch options temporarily). If nothing moves, set the shortcut's
  controller layout to the *Gamepad* template in Steam.
- **Logs**: `/run/deckpad/deckpad.log` (current or last run, until reboot),
  `~/.local/state/deckpad.log` (copy of the last run) and
  `~/.local/state/deckpad-launch.log` (how the launcher started). Service
  status: `systemctl status deckpad.service deckpad.path`.

## Development

```bash
python3 -m unittest discover -s tests
```
