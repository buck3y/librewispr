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

## Windows

Run the installer. If you see "Windows protected your PC", choose **More info**, then **Run anyway**. It installs
for your account only and doesn't need an administrator.

Windows doesn't let ordinary apps type into programs that run as administrator. To dictate into one of those,
paste the text yourself from LibreWispr's history.

## macOS

1. Open the DMG and drag LibreWispr to Applications.
2. Open it. If macOS says it can't check the app, go to **System Settings > Privacy & Security**, scroll down, and choose
   **Open Anyway**.
3. Let LibreWispr notice your dictation key and paste for you, when asked. Every app with a key that works everywhere needs this permission. It is in
   **System Settings > Privacy & Security**, and its name depends on your macOS:

   | macOS | The permission | What to do |
   | --- | --- | --- |
   | up to 26 | **Accessibility** | Switch LibreWispr on |
   | 27.0 to 27.2 | **Device Control & Data Access** | Switch LibreWispr on |
   | 27.3 and later | **System & App Protection Override** | Press **+**, choose LibreWispr, then **Override System Protections**. Confirm Apple's warnings and enter your password |

   On 27.3 and later, **Choose Apps** isn't enough. LibreWispr then is in the list, but macOS keeps the dictation key from it. The red warning says what an app with this
   permission could do. What LibreWispr does with it is in [Privacy](privacy.md), and its source is public.
4. Allow the **microphone** the first time you dictate.

The dictation key is **Right Option**, because MacBooks have no right Ctrl. You can change it in Settings, for example to Fn. LibreWispr
lives in the menu bar.

**After an update**, macOS may take the permission from step 3 away, because without a paid certificate it takes the new version for another app. LibreWispr says so in its window. Its entry
is still in the list and may look switched on. Select it, remove it with the minus button, then add it again with **+**. Switching it off and on isn't enough.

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
