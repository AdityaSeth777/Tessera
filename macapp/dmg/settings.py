# dmgbuild settings for the Tessera disk image. Run through macapp/dmg/build_dmg.sh, which passes:
#   -D app=<path/to/Tessera.app>  -D background=<HiDPI .tiff>  (volume name and output come from the command line)
# dmgbuild executes this file with `defines` in scope.
import os.path

app = defines["app"]  # noqa: F821 (provided by dmgbuild)
appname = os.path.basename(app)

# APFS with LZMA compression (ULMO): smallest image; needs macOS 10.15+ to open, fine for a 13.0+ app.
filesystem = "APFS"
format = "ULMO"
size = None  # computed from the contents

files = [app]
symlinks = {"Applications": "/Applications"}
# No hide_extensions: it stores a flag in com.apple.FinderInfo on Tessera.app, which makes
# `codesign --verify --strict` (and Gatekeeper) reject the bundle as "detritus". Finder hides ".app" anyway.

icon = os.path.join(app, "Contents", "Resources", "Tessera.icns")  # volume icon
background = defines["background"]  # noqa: F821

# Window: 640 x 440 points, matching macapp/dmg/background.swift.
window_rect = ((200, 140), (640, 440))
default_view = "icon-view"
show_status_bar = False
show_tab_view = False
show_toolbar = False
show_pathbar = False
show_sidebar = False
show_icon_preview = False
include_icon_view_settings = True
arrange_by = None
grid_offset = (0, 0)
grid_spacing = 100
scroll_position = (0, 0)
label_pos = "bottom"
text_size = 13
icon_size = 112
icon_locations = {
    appname: (170, 150),
    "Applications": (470, 150),
}
