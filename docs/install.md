# Installing LibreWispr

> LibreWispr was called Sotto until December 24, 2026. Version 0.6 still uses the old name in the application, in its folders, and in the command `sotto`.

Get the file for your computer from the [latest release](https://github.com/librewispr-org/librewispr-app/releases/latest).

| Your computer | File |
| --- | --- |
| Windows 10 or 11 | `LibreWispr-…-setup.exe` |
| Mac with Apple silicon (M1 or newer), macOS 14 or later | `LibreWispr-…-apple-silicon.dmg` |
| Mac with an Intel processor, macOS 14 or later | `LibreWispr-…-intel.dmg` |
| Ubuntu, Debian, Linux Mint, Pop!_OS | `librewispr_…_amd64.deb` |
| Any other Linux | `LibreWispr-…-x86_64.AppImage` |

LibreWispr isn't signed with a paid Apple or Microsoft certificate yet, so both systems ask you to confirm the first
time. You can check a download against `SHA256SUMS.txt` in the release, and every file is built in public by
[GitHub Actions](https://github.com/librewispr-org/librewispr-app/actions) from the source in this repository.

## Windows

Run the installer. If you see "Windows protected your PC", choose **More info**, then **Run anyway**. It installs
for your account only and doesn't need an administrator.

Windows doesn't let ordinary apps type into programs that run as administrator. To dictate into one of those,
paste the text yourself from LibreWispr's history.

## macOS

1. Open the DMG and drag LibreWispr to Applications.
2. Open it. If macOS says it can't check the app, go to **System Settings > Privacy & Security**, scroll down, and choose
   **Open Anyway**.
3. Allow **Accessibility** when asked. LibreWispr needs it to notice your dictation key and to paste for you. Newer versions of macOS may use a different name
   and a sterner warning for this permission; the reason is the same for every app with a global key.
4. Allow the **microphone** the first time you dictate.

The dictation key is **Right Option**, because MacBooks have no right Ctrl. You can change it in Settings, for example to Fn. LibreWispr
lives in the menu bar. After an update, macOS may ask for Accessibility again: remove LibreWispr from the list with the
minus button, then add it back.

## Linux

```sh
sudo apt install ./librewispr_*_amd64.deb                               # Debian, Ubuntu, Mint
chmod +x LibreWispr-*.AppImage && ./LibreWispr-*.AppImage                    # anything else
```

### Wayland

Wayland support is new. It has been tested on Sway. On GNOME 48+ and KDE Plasma 6 it's experimental, so please [report](https://github.com/librewispr-org/librewispr-app/issues) how it goes. If something doesn't work, choose the "Xorg" or "X11" session when you log in, if your
system has one.

- **GNOME and KDE:** the first time, your desktop opens a window to choose the shortcut keys, and asks whether LibreWispr may press the paste keys (it calls that remote control). A single key such as F9 works best.
- **Sway, Hyprland, niri and others:** install `wtype` and `wl-clipboard`, and add two key bindings. For Sway:

  ```
  bindsym --no-repeat F9 exec sotto press
  bindsym --release F9 exec sotto release
  ```

- **Any desktop, with the real Right Ctrl key:** if your user may read the keyboard (`sudo usermod -aG input $USER`, then log in again), the dictation key works exactly as it does on X11. Every program you run can then
  read the keyboard too, so decide whether you're comfortable with that.

The AppImage needs `parecord` (from `pulseaudio-utils`) or `pw-record`, which nearly every desktop already has.

## From source

```sh
git clone https://github.com/librewispr-org/librewispr-app && cd librewispr-app
uv sync
uv run sotto
```
