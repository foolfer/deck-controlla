# DeckPad

Use your **Steam Deck as a wired gamepad for your PC**. Plug in a USB-C cable
and the PC sees a game controller. Nothing needs to be installed on the PC.

- **Wired, low latency:** no Wi-Fi, no streaming.
- **Your Steam Input layouts work:** back buttons, remaps and gyro bindings
  from the Deck carry over.
- **No terminal:** install, settings and updates are all point-and-click.

## Install (once, about 2 minutes)

1. **Turn on USB device mode in the BIOS** (skip if you used DeckJoy before):
   power the Deck off, hold **Volume Up** and press **Power**, choose
   **Setup Utility → Advanced → USB Configuration → USB Dual Role Device →
   DRD**, then save and exit.
2. Switch to **Desktop Mode** (Steam button → Power → Switch to Desktop).
3. Right-click **[Install DeckPad.desktop](https://github.com/foolfer/deck-controlla/raw/main/Install%20DeckPad.desktop)**,
   choose **Save Link As…**, and save it to Downloads. Then double-click it in
   your Downloads folder. If you're asked whether to run it, choose
   **Continue** or **Execute**.
4. Follow the dialogs. You'll be asked for your Deck's password once. If you
   never set one, the installer helps you set it.

DeckPad is now in your Steam library, under *Non-Steam*.

## Play

1. In **Game Mode**, connect the Deck to the PC with a USB-C cable that
   carries data (not a charge-only cable).
2. Start **DeckPad** from your library. The gamepad starts right away and the
   DeckPad screen shows what's happening: *Plug the Deck into your PC* →
   *Connected ✓*.
3. On the PC, the Deck shows up as a gamepad. Steam on the PC can translate it
   for any game, the same way it handles other controllers.
4. When you're done, quit DeckPad like any game (or tap **Stop DeckPad**). The
   USB port goes back to normal.

The DeckPad screen is operated by **touch**, so every button and stick keeps
going to the PC while it's open. Its buttons:

| Button | What it does |
|---|---|
| **Screen off** | Turns the Deck's screen off while you play on the PC; the controls keep working. Tap anywhere to turn it back on |
| **Test controls** | A picture of the Deck whose buttons light up as you press them, with the sticks and how far L2/R2 are pressed |
| **Troubleshoot** | Checks the BIOS setting, SteamOS support, leftovers from DeckJoy, the cable/PC connection and its speed, the controls, L2/R2 and vibration, and whether an update is out. Says how to fix what's wrong; can flip L2/R2, test vibration and save a report for support |
| **Settings** | Connection mode, swap X/Y, flip L2/R2, vibration; applied immediately |
| **Stop DeckPad** | Stops the gamepad (then **Start** or **Quit**) |

While DeckPad runs, the Deck's USB-C port is the gamepad, so a dock or USB
stick on that port won't work until you quit DeckPad.

## Settings, repair, update, uninstall

In Desktop Mode, open the application menu and look under **DeckPad** (Games):

| Entry | What it does |
|---|---|
| **DeckPad Settings** | How the Deck connects, swap X/Y, flip L2/R2, vibration |
| **DeckPad Repair** | Sets DeckPad up again, e.g. after a SteamOS update |
| **DeckPad Update** | Downloads and installs the newest DeckPad |
| **DeckPad Uninstall** | Removes DeckPad |

**Connection modes** (in Settings):

- **Generic gamepad** (default, recommended): works the way DeckJoy did. Use it
  together with Steam on the PC.
- **Xbox 360 controller** (experimental): the PC sees an Xbox 360 controller
  directly, without needing Steam, and vibration is passed to the Deck. Windows
  recognises it, but on some PCs the input doesn't get through yet.

## Troubleshooting

- **"DeckPad needs to be set up again"** when starting it: a SteamOS update
  removed its system part. Run **DeckPad Repair** in Desktop Mode.
- **The PC doesn't react:** check the cable carries data, try another USB port
  on the PC (rear ports are best), and check the BIOS setting from step 1.
- **L2/R2 act backwards** (braking accelerates, triggers read as pressed at
  rest): tap **Troubleshoot → Flip L2 / R2** (or flip them in **DeckPad Settings**).
- **Coming from DeckJoy:** DeckPad frees the USB port from DeckJoy's leftover
  setup by itself when it starts.
- **X and Y are swapped:** swap them in **DeckPad Settings**.
- **No input reaches the PC:** in Game Mode, open DeckPad's controller settings
  and pick the **Gamepad** template.

When asking for help, tap **Troubleshoot → Save report** in DeckPad and
attach `DeckPad-report.txt`, which appears on the desktop in Desktop Mode.

## How it works

```
Deck controls -> Steam Input -> virtual gamepad (evdev) -> deckpad.py (root service)
    -> USB device mode (configfs: FunctionFS or HID gadget) -> USB-C cable -> PC
```

- `deckpad/deckpad.py` is a single standard-library Python file. It reads
  Steam Input's virtual pad and presents a USB gadget: a generic HID gamepad,
  or an Xbox 360 controller (FunctionFS) that Windows drives with its built-in
  driver.
- The installer copies it to `/etc/deckpad` and sets up `deckpad.service` plus
  `deckpad.path`. The Steam shortcut (`~/.local/share/deckpad/DeckPad`) runs
  without root: it writes a request file that the path unit watches, and the
  service runs only while the game does.
- User files live in `~/.local/share/deckpad` (program),
  `~/.config/deckpad/options` (settings) and `~/.local/state/` (logs), which
  SteamOS updates keep.

### Command line (advanced)

`sudo python3 ~/.local/share/deckpad/deckpad/deckpad.py <command>`:

| Command | What it does |
|---|---|
| `check` | Diagnoses BIOS/USB mode, kernel support, gamepads found, install state |
| `test` | Shows the buttons/sticks DeckPad reads, without USB |
| `run` | Starts the gamepad (`--mode hid\|xinput\|auto`, `--swap-xy`, `--invert-triggers`, `--no-rumble`, `-v`) |
| `install` / `uninstall` | Sets up / removes the system service |

Steam launch options on the DeckPad shortcut are added after the saved
settings; `test` or `check` as launch options run those diagnostics from Game
Mode. Logs: `/run/deckpad/deckpad.log` (until reboot),
`~/.local/state/deckpad.log`, `~/.local/state/deckpad-launch.log`; service
status: `systemctl status deckpad.service deckpad.path`.

### Artwork

`assets/logo.svg` is the logo. `python3 assets/make_art.py` renders the app
icon and the Steam library art (cover, banner, hero, logo) from it; the
installer puts them on DeckPad's Steam shortcut and menu entries.
`deckpad/tester.py` draws the Test controls screen (cairo + Xlib via ctypes,
no extra packages); `python3 deckpad/tester.py --demo` shows it with fake
input.

### Development

```bash
python3 -m unittest discover -s tests
```

The installer downloads `https://github.com/foolfer/deck-controlla/archive/refs/heads/main.tar.gz`
(override with `DECKPAD_REPO`, `DECKPAD_REF` or `DECKPAD_URL`), so releases
are whatever is on `main`.
