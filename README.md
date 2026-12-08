![Deckrolla](assets/steam-wide.png)

# Deckrolla

Use your **Steam Deck as a wired gamepad for your PC**. Plug in a USB-C cable
and the PC sees a game controller. Nothing needs to be installed on the PC.

- **Wired, low latency:** no Wi-Fi, no streaming, 1 ms polling.
- **Your Steam Input layouts work:** back buttons, remaps and gyro bindings
  from the Deck carry over.
- **No terminal:** install, settings, updates and problem reports are all
  point-and-click (or tap-and-scan).

<p align="center">
  <img src="docs/images/main-window.png" width="720" alt="The Deckrolla screen on the Deck: Connected, with Screen off, Test controls, Troubleshoot, Settings and Stop Deckrolla buttons">
</p>

## What you need

- A **Steam Deck** (LCD or OLED) running **SteamOS 3**.
- A **USB-C cable that carries data** (a charge-only cable won't work). A
  USB-C to USB-A cable is fine if your PC has no USB-C port.
- A **Windows PC**. Steam on the PC is recommended (see
  [On the PC](#on-the-pc)), but not required.

## Install (once, about 2 minutes)

1. **Turn on USB device mode in the BIOS** (skip if you used DeckJoy before):
   power the Deck off, hold **Volume Up** and press **Power**, choose
   **Setup Utility → Advanced → USB Configuration → USB Dual Role Device →
   DRD**, then save and exit.
2. Switch to **Desktop Mode** (Steam button → Power → Switch to Desktop).
3. Right-click **[Install Deckrolla.desktop](https://github.com/foolfer/deck-controlla/raw/main/Install%20Deckrolla.desktop)**,
   choose **Save Link As…**, and save it to Downloads. Then double-click it in
   your Downloads folder. If you're asked whether to run it, choose
   **Continue** or **Execute**.
4. Follow the dialogs. You'll be asked for your Deck's password once. If you
   never set one, the installer helps you set it.

Deckrolla is now in your Steam library, under *Non-Steam*.

## Play

1. In **Game Mode**, connect the Deck to the PC with a USB-C cable that
   carries data (not a charge-only cable).
2. Start **Deckrolla** from your library. The gamepad starts right away and the
   Deckrolla screen shows what's happening: *Plug the Deck into your PC* →
   *Connected ✓*.
3. On the PC, the Deck shows up as a gamepad. Steam on the PC can translate it
   for any game, the same way it handles other controllers.
4. When you're done, quit Deckrolla like any game (or tap **Stop Deckrolla**). The
   USB port goes back to normal.

The Deckrolla screen is operated by **touch**, so every button and stick keeps
going to the PC while it's open. Its buttons:

| Button | What it does |
|---|---|
| **Screen off** | Turns the Deck's screen off while you play on the PC; the controls keep working. Tap anywhere to turn it back on |
| **Test controls** | A picture of the Deck whose buttons light up as you press them, with the sticks and how far L2/R2 are pressed |
| **Troubleshoot** | Checks the BIOS setting, SteamOS support, leftovers from DeckJoy, the cable/PC connection and its speed, the controls, L2/R2 and vibration, and whether an update is out. Says how to fix what's wrong; can flip L2/R2, test vibration, and **report a problem** with your phone |
| **Settings** | Connection mode, swap X/Y, flip L2/R2, vibration, stick dead zone; applied immediately |
| **Stop Deckrolla** | Stops the gamepad (then **Start** or **Quit**) |

While Deckrolla runs, the Deck's USB-C port is the gamepad, so a dock or USB
stick on that port won't work until you quit Deckrolla.

<p align="center">
  <img src="docs/images/test-controls.png" width="640" alt="Test controls: a drawing of the Deck whose buttons light up as they are pressed">
</p>

## On the PC

There is nothing to install on the PC: Windows recognises the Deck as a USB
gamepad on its own (it appears as **Deckrolla Gamepad**).

- **Games on Steam:** just play. Steam on the PC translates the gamepad for
  every game, like it does for other controllers. If a game doesn't react, open
  **Steam → Settings → Controller** on the PC and turn on support for
  **generic gamepads** (the exact name varies between Steam versions). The
  first time, Steam may ask you to set the controller up; the standard layout
  is right.
- **Games outside Steam** (Xbox app, Epic, Xbox Cloud Gaming in a browser…):
  many of these only understand Xbox controllers. Either add the game (or the
  browser) to Steam with **Games → Add a Non-Steam Game** and start it from
  Steam, so Steam translates the gamepad; or try the experimental **Xbox 360
  controller** mode in Deckrolla's Settings.
- **Check that it works:** press Win + R, type `joy.cpl` and press Enter. The
  Deck is listed there, and its **Properties** show the buttons and sticks
  react.

## Settings, repair, update, uninstall

In Desktop Mode, open the application menu and look under **Deckrolla** (Games):

| Entry | What it does |
|---|---|
| **Deckrolla Settings** | How the Deck connects, swap X/Y, flip L2/R2, vibration, stick dead zone |
| **Deckrolla Repair** | Sets Deckrolla up again, e.g. after a SteamOS update |
| **Deckrolla Report a problem** | Shows a QR code that opens a filled-in problem report on your phone, even if Deckrolla won't start in Game Mode |
| **Deckrolla Update** | Downloads and installs the newest Deckrolla |
| **Deckrolla Uninstall** | Removes Deckrolla |

**Connection modes** (in Settings):

- **Generic gamepad** (default, recommended): works the way DeckJoy did. Use it
  together with Steam on the PC.
- **Xbox 360 controller** (experimental): the PC sees an Xbox 360 controller
  directly, without needing Steam, and vibration is passed to the Deck. Windows
  recognises it, but on some PCs the input doesn't get through yet.

## Troubleshooting

- **"Deckrolla needs to be set up again"** when starting it: a SteamOS update
  removed its system part. Run **Deckrolla Repair** in Desktop Mode.
- **The PC doesn't react:** check the cable carries data, try another USB port
  on the PC (rear ports are best), and check the BIOS setting from step 1.
- **L2/R2 act backwards** (braking accelerates, triggers read as pressed at
  rest): tap **Troubleshoot → Flip L2 / R2** (or flip them in **Deckrolla Settings**).
- **Coming from DeckJoy:** Deckrolla frees the USB port from DeckJoy's leftover
  setup by itself when it starts.
- **X and Y are swapped:** swap them in **Deckrolla Settings**.
- **A stick drifts** (the game moves when you let go of it): raise **Stick
  dead zone** in Settings, e.g. to 10%. Small movements inside the dead zone
  count as centred; past it the stick still goes smoothly to full.
- **No input reaches the PC:** in Game Mode, open Deckrolla's controller settings
  and pick the **Gamepad** template.
- **Deckrolla won't start in Game Mode,** or anything else: use **Report a
  problem** (below). It also works from the Desktop Mode menu.

**Reporting a problem:** in Deckrolla, tap **Troubleshoot → Report a
problem** and scan the QR code with your phone. It opens a new GitHub issue
with Deckrolla's report already filled in; check it and tap **Submit**. No
typing on the Deck, and nothing is sent until you submit. The full report is
also saved as `Deckrolla-report.txt` on the desktop. Ideas and requests:
[open an issue](https://github.com/foolfer/deck-controlla/issues/new/choose).

<p align="center">
  <img src="docs/images/report-a-problem.png" width="640" alt="Report a problem: a QR code to scan with a phone, and the steps to send the report">
</p>

## Questions

**Is it safe? Can I remove it?** Deckrolla only changes the Deck's USB port
while it runs; quit it and the port works as before. **Deckrolla Uninstall**
removes everything it installed. The BIOS setting from step 1 can stay on: the
port still charges and works with docks.

**Do I need DeckJoy?** No. Deckrolla replaces it and cleans up DeckJoy's
leftovers on its own.

**Bluetooth?** Not yet; it's planned
([#4](https://github.com/foolfer/deck-controlla/issues/4)). For now Deckrolla
is wired only.

**How do I update?** Desktop Mode → application menu → **Deckrolla Update**.
**Troubleshoot** in Game Mode also tells you when a new version is out.
Your settings are kept.

**Mac or Linux PC?** The generic gamepad is a standard USB HID gamepad, so
other systems should see it too, but only Windows is tested.

## How it works

```
Deck controls -> Steam Input -> virtual gamepad (evdev) -> deckrolla.py (root service)
    -> USB device mode (configfs: FunctionFS or HID gadget) -> USB-C cable -> PC
```

- `deckrolla/deckrolla.py` is a single standard-library Python file. It reads
  Steam Input's virtual pad and presents a USB gadget: a generic HID gamepad,
  or an Xbox 360 controller (FunctionFS) that Windows drives with its built-in
  driver.
- The installer copies it to `/etc/deckrolla` and sets up `deckrolla.service` plus
  `deckrolla.path`. The Steam shortcut (`~/.local/share/deckrolla/Deckrolla`) runs
  without root: it writes a request file that the path unit watches, and the
  service runs only while the game does.
- User files live in `~/.local/share/deckrolla` (program),
  `~/.config/deckrolla/options` (settings) and `~/.local/state/` (logs), which
  SteamOS updates keep.

### Command line (advanced)

`sudo python3 ~/.local/share/deckrolla/deckrolla/deckrolla.py <command>`:

| Command | What it does |
|---|---|
| `check` | Diagnoses BIOS/USB mode, kernel support, gamepads found, install state |
| `test` | Shows the buttons/sticks Deckrolla reads, without USB |
| `run` | Starts the gamepad (`--mode hid\|xinput\|auto`, `--swap-xy`, `--invert-triggers`, `--no-rumble`, `--deadzone PERCENT`, `-v`) |
| `install` / `uninstall` | Sets up / removes the system service |

Steam launch options on the Deckrolla shortcut are added after the saved
settings; `test` or `check` as launch options run those diagnostics from Game
Mode. Logs: `/run/deckrolla/deckrolla.log` (until reboot),
`~/.local/state/deckrolla.log`, `~/.local/state/deckrolla-launch.log`; service
status: `systemctl status deckrolla.service deckrolla.path`.

### Artwork

`assets/logo.svg` is the logo. `python3 assets/make_art.py` renders the app
icon and the Steam library art (cover, banner, hero, logo) from it; the
installer puts them on Deckrolla's Steam shortcut and menu entries.
`deckrolla/tester.py` draws the Test controls screen (cairo + Xlib via ctypes,
no extra packages); `python3 deckrolla/tester.py --demo` shows it with fake
input.

### Development

```bash
python3 -m unittest discover -s tests
```

The installer downloads `https://github.com/foolfer/deck-controlla/archive/refs/heads/main.tar.gz`
(override with `DECKROLLA_REPO`, `DECKROLLA_REF` or `DECKROLLA_URL`), so `main`
is always the current release. Tagged versions are listed under
[Releases](https://github.com/foolfer/deck-controlla/releases).

### Under the hood

- Python standard library only, no packages to install on the Deck or the PC.
- Linux USB gadget stack through configfs: a HID gamepad, or an Xbox 360
  controller over FunctionFS, with rumble passed back to the Deck.
- Reads Steam Input's virtual pad through evdev; a systemd path unit starts the
  root service on request, so the Steam shortcut itself never needs root.
- The on-Deck screens (controller test, status, report) are drawn with cairo
  and Xlib through ctypes, and work inside Game Mode's gamescope compositor.
- A small built-in QR code encoder (`deckrolla/qr.py`) turns a diagnostic
  report into a pre-filled GitHub issue link.
- Unit tests: `python3 -m unittest discover -s tests`.

## License

[MIT](LICENSE): free to use, change and share, including commercially; keep
the copyright notice.
