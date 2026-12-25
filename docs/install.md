# Installing LibreWispr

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

## Linux and macOS, from the terminal

```sh
curl -fsSL https://raw.githubusercontent.com/librewispr-org/librewispr-app/main/packaging/install.sh | sh
```

downloads the right file, checks it against `SHA256SUMS.txt`, and installs it in your home folder without root. It offers the `.deb` where there is apt, and to [connect your coding agents](connect.md). Run it again to update, or with
`| sh -s -- --uninstall` to take LibreWispr away. [The script](../packaging/install.sh) is short, if you'd like to read it first.

## New versions

LibreWispr asks once whether it should look for a new version every day. If you say yes, Home tells you when there is one, and a button opens the page with the files. It never installs anything by itself. [What is sent](privacy.md#new-versions)

To update, get the new file and install it in the same way as the first time. Your settings, words, history and models stay. In a terminal on Linux or macOS, run the line above again.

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
sudo apt install ./librewispr_*_amd64.deb                          # Debian, Ubuntu, Mint
chmod +x LibreWispr-*.AppImage && ./LibreWispr-*.AppImage                    # anything else
```

### Wayland

Wayland support is new. It has been tested on GNOME, KDE Plasma 6.8 and Sway. If something doesn't work, choose the "Xorg" or "X11" session when you log in, if your system has one, and please
[report](https://github.com/librewispr-org/librewispr-app/issues) it.

- **GNOME 48+:** the first time, your desktop opens a window with the shortcut keys: change them if you like, and press **Add**. After your first dictation, press **Paste for me** on the pill, and your desktop asks once whether
  LibreWispr may press the paste keys. It calls that remote control: turn on **Allow Remote Interaction**, then press **Share**. A single key such as F9 is the easiest to hold.
- **KDE Plasma 6:** the same two questions. In the window with the shortcut keys, press **OK**. After your first dictation, press **Paste for me** on the pill. When KDE asks about remote control, leave the box ticked so that it
  doesn't ask again, and press **Allow**.
  - A single key such as F9 is best. If you let go of Ctrl and Alt before Space, KDE types spaces into your text for as long as you still hold Space.
  - Closed the window, or want other keys? KDE shows it only once. After that, the keys are in **System Settings**, under **Keyboard > Shortcuts > LibreWispr**.
  - Each time LibreWispr starts, KDE says **Remote Control Started**, and an icon for it stays in the system tray. That's how it should be: it means LibreWispr may press the paste keys. If you choose **End** there, LibreWispr copies the text
    instead, and offers **Paste for me** again.
  - Tested with Plasma 6.8.4 and xdg-desktop-portal 1.22.2 on Fedora 45, on a virtual screen: both questions, pasting into a GTK app and into KWrite, and getting back what you had copied. Older versions of Plasma 6, several
    screens and scaled screens haven't been tried.
- **Sway, Hyprland, niri and others:** install `wtype` and `wl-clipboard`, and add two key bindings. For Sway:

  ```
  bindsym --no-repeat F9 exec librewispr press
  bindsym --release F9 exec librewispr release
  ```

- **Any desktop, with the real Right Ctrl key:** if your user may read the keyboard (`sudo usermod -aG input $USER`, then log in again), the dictation key works exactly as it does on X11. Every program you run can then
  read the keyboard too, so decide whether you're comfortable with that.

The AppImage needs `parecord` (from `pulseaudio-utils`) or `pw-record`, which nearly every desktop already has.

## From source

```sh
git clone https://github.com/librewispr-org/librewispr-app && cd librewispr-app
uv sync
uv run librewispr
```
