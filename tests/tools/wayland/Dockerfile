FROM fedora:latest
RUN dnf install -qy --skip-unavailable --setopt=install_weak_deps=False gnome-shell mutter kwin kwin-wayland sway wtype libcap wl-clipboard ydotool xorg-x11-server-Xwayland \
    xdg-desktop-portal xdg-desktop-portal-gnome xdg-desktop-portal-kde xdg-desktop-portal-wlr gnome-control-center dbus-daemon dbus-x11 dbus-tools at-spi2-core \
    pipewire wireplumber mesa-dri-drivers mesa-libGL mesa-libEGL libxkbcommon-x11 xcb-util-cursor xcb-util-wm xcb-util-keysyms xcb-util-image pulseaudio-utils \
    google-noto-sans-fonts python3-gobject gtk4 gtk3 foot grim ImageMagick procps-ng xprop xclip gnome-text-editor python3-dbusmock util-linux at-spi2-core kglobalacceld plasma-workspace ; \
    dnf clean all; for b in sway kwin_wayland gnome-shell mutter; do setcap -r $(command -v $b) 2>/dev/null; done; true
RUN dnf install -qy --setopt=install_weak_deps=False kwrite && dnf clean all
RUN useradd -m tester
