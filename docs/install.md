# Installing Sotto

Get the file for your computer from the [latest release](https://github.com/buck3y/sotto/releases/latest).

| Your computer | File |
| --- | --- |
| Windows 10 or 11 | `Sotto-…-setup.exe` |
| Mac with Apple silicon (M1 or newer), macOS 14 or later | `Sotto-…-apple-silicon.dmg` |
| Mac with an Intel processor, macOS 14 or later | `Sotto-…-intel.dmg` |
| Ubuntu, Debian, Linux Mint, Pop!_OS | `sotto_…_amd64.deb` |
| Any other Linux | `Sotto-…-x86_64.AppImage` |

Sotto isn't signed with a paid Apple or Microsoft certificate yet, so both systems ask you to confirm the first
time. You can check a download against `SHA256SUMS.txt` in the release, and every file is built in public by
[GitHub Actions](https://github.com/buck3y/sotto/actions) from the source in this repository.

## Windows

Run the installer. If you see "Windows protected your PC", choose **More info**, then **Run anyway**. It installs
for your account only and doesn't need an administrator.

Windows doesn't let ordinary apps type into programs that run as administrator. To dictate into one of those,
paste the text yourself from Sotto's history.

## macOS

1. Open the DMG and drag Sotto to Applications.
2. Open it. If macOS says it can't check the app, go to **System Settings > Privacy & Security**, scroll down, and choose
   **Open Anyway**.
3. Allow **Accessibility** when asked. Sotto needs it to notice your dictation key and to paste for you. Newer versions of macOS may use a different name
   and a sterner warning for this permission; the reason is the same for every app with a global key.
4. Allow the **microphone** the first time you dictate.

The dictation key is **Right Option**, because MacBooks have no right Ctrl. You can change it in Settings, for example to Fn. Sotto
lives in the menu bar. After an update, macOS may ask for Accessibility again: remove Sotto from the list with the
minus button, then add it back.

## Linux

```sh
sudo apt install ./sotto_*_amd64.deb                               # Debian, Ubuntu, Mint
chmod +x Sotto-*.AppImage && ./Sotto-*.AppImage                    # anything else
```

You need an **X11 (Xorg) session**. Wayland stops apps from watching for a key and from pasting into other apps. If you
use GNOME or KDE on Wayland, pick the "Xorg" or "X11" session from the gear on the login screen, if your system has one.
The AppImage needs `parecord` (from `pulseaudio-utils`) or `pw-record`, which nearly every desktop already has.

## From source

```sh
git clone https://github.com/buck3y/sotto && cd sotto
uv sync
uv run sotto
```
