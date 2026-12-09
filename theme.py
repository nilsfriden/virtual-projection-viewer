"""
theme.py: the shared look for Dear ImGui. Colors, fonts and the widgets ImGui does not have.

Sizes are written in pixels at 100% display scale. Those used while drawing go through px().
"""

import math
import sys
from pathlib import Path

from imgui_bundle import hello_imgui, imgui

ASSETS = Path(__file__).resolve().parent / "assets"

BG = 0x1A1A1C
WELL = 0x111113
CONTROL = 0x2C2C30
HOVER = 0x38383D
TRACK = 0x3E3E43
LINE = 0x2C2C30
FIELD_LINE = 0x6A6A70
TEXT = 0xEDEDEA
MUTED = 0xA3A3A8
DISABLED = 0x66666B
ACCENT = 0xF2A541
ACCENT_HI = 0xF7BC6B
ACCENT_LOW = 0xD98C2B
ON_ACCENT = 0x1A1A1C
SELECTED = 0x3A2E1C
OK = 0x8FD6A5
ERROR = 0xF19A96
ERROR_BG = 0x45201F

ROW = 30        # height of a button, a field and a settings row
LIST_ROW = 28

# ImGui measures a font by its line height, so a 13 px face needs a larger number.
INTER_LINE = 1.21

_fonts = {}     # Inter by weight: 400, 500, 600
_drag = {}      # slider being dragged: its position on the rail
_typed = {}     # value field being edited: the number typed so far


def rgb(color: int) -> tuple[float, float, float]:
    return ((color >> 16) / 255, (color >> 8 & 255) / 255, (color & 255) / 255)


def vec(color: int):
    return imgui.ImVec4(*rgb(color), 1.0)


def u32(color: int) -> int:
    return imgui.color_convert_float4_to_u32(vec(color))


def px(n: float) -> float:
    return n * hello_imgui.dpi_window_size_factor()


# ---------------------------------------------------------------------------
# Setup, called by HelloImGui
# ---------------------------------------------------------------------------

def load_fonts():
    for weight in (400, 500, 600):      # the first one is the font of everything not set otherwise
        _fonts[weight] = hello_imgui.load_font(f"fonts/Inter-{weight}.ttf", 13 * INTER_LINE)


def apply_style():
    style = imgui.get_style()
    C = imgui.Col_
    for names, color in (
        ((C.window_bg, C.child_bg, C.title_bg, C.title_bg_active, C.menu_bar_bg), BG),
        ((C.frame_bg, C.frame_bg_hovered, C.frame_bg_active, C.scrollbar_bg), WELL),
        ((C.popup_bg, C.button), CONTROL),
        ((C.button_hovered, C.header_hovered), HOVER),
        ((C.button_active, C.scrollbar_grab, C.slider_grab), TRACK),
        ((C.scrollbar_grab_hovered, C.scrollbar_grab_active), FIELD_LINE),
        ((C.border, C.separator), LINE),
        ((C.text, C.input_text_cursor), TEXT),
        ((C.text_disabled,), MUTED),
        ((C.check_mark, C.nav_cursor, C.slider_grab_active, C.plot_histogram), ACCENT),
        ((C.header, C.header_active, C.text_selected_bg), SELECTED),
    ):
        for name in names:
            style.set_color_(name, vec(color))
    # Not through px(): HelloImGui scales the style itself, on the second frame
    style.window_rounding = 0
    style.window_border_size = 0
    style.child_border_size = 0
    style.frame_rounding = 6
    style.grab_rounding = 6
    style.popup_rounding = 8
    style.scrollbar_rounding = 5
    style.scrollbar_size = 10
    style.frame_border_size = 1
    style.window_padding = (16, 16)
    style.frame_padding = (12, 7)
    style.item_spacing = (8, 8)


def _dress_mac_window():
    import ctypes
    from ctypes import c_bool, c_char_p, c_double, c_void_p
    ctypes.CDLL("/System/Library/Frameworks/AppKit.framework/AppKit")
    objc = ctypes.CDLL("/usr/lib/libobjc.dylib")
    objc.objc_getClass.restype = objc.sel_registerName.restype = c_void_p
    objc.objc_getClass.argtypes = objc.sel_registerName.argtypes = [c_char_p]
    address = ctypes.cast(objc.objc_msgSend, c_void_p).value

    def send(target, message, *values, types=()):
        call = ctypes.CFUNCTYPE(c_void_p, c_void_p, c_void_p, *types)(address)
        return call(target, objc.sel_registerName(message), *values)

    name = send(objc.objc_getClass(b"NSString"), b"stringWithUTF8String:",
                b"NSAppearanceNameDarkAqua", types=[c_char_p])
    dark = send(objc.objc_getClass(b"NSAppearance"), b"appearanceNamed:", name, types=[c_void_p])
    color = send(objc.objc_getClass(b"NSColor"), b"colorWithSRGBRed:green:blue:alpha:",
                 *rgb(BG), 1.0, types=[c_double] * 4)
    app = send(objc.objc_getClass(b"NSApplication"), b"sharedApplication")
    send(app, b"setAppearance:", dark, types=[c_void_p])
    window = send(send(app, b"windows"), b"firstObject")
    if window:
        send(window, b"setTitlebarAppearsTransparent:", True, types=[c_bool])
        send(window, b"setBackgroundColor:", color, types=[c_void_p])


def dress_window(title: str):
    """A title bar in the window's color, and on Windows the window icon."""
    if sys.platform == "darwin":
        _dress_mac_window()
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import c_int, c_void_p, c_wchar_p
    user32 = ctypes.WinDLL("user32")
    user32.FindWindowW.restype = user32.LoadImageW.restype = c_void_p
    user32.LoadImageW.argtypes = c_void_p, c_wchar_p, c_int, c_int, c_int, c_int
    user32.SendMessageW.argtypes = c_void_p, c_int, c_void_p, c_void_p
    window = c_void_p(user32.FindWindowW(None, title))
    for which, metric in ((0, 49), (1, 11)):            # small and large, each from its own drawing
        size = user32.GetSystemMetrics(metric)
        icon = user32.LoadImageW(None, str(ASSETS / "icon.ico"), 1, size, size, 0x10)
        user32.SendMessageW(window, 0x80, which, icon)
    color = (BG & 255) << 16 | BG & 0xFF00 | BG >> 16   # Windows counts blue, green, red
    for attribute, value in ((20, 1), (35, color)):     # dark mode, caption color (Windows 11)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(window, attribute, ctypes.byref(c_int(value)), 4)


# ---------------------------------------------------------------------------
# Text
# ---------------------------------------------------------------------------

def push_text(size: float = 13, weight: int = 400):
    """Inter at a letter size. 500 is for what you press, 600 for names. End with imgui.pop_font()."""
    imgui.push_font(_fonts[weight], size * INTER_LINE)


def shorten(text: str, width: float) -> str:
    """Cut text to a width, ending in an ellipsis."""
    if imgui.calc_text_size(text).x <= width:
        return text
    while text and imgui.calc_text_size(text + "…").x > width:
        text = text[:-1]
    return text + "…"


def tooltip(text: str):
    if imgui.is_item_hovered(imgui.HoveredFlags_.delay_normal):
        imgui.push_style_var(imgui.StyleVar_.window_padding, (px(8), px(6)))
        imgui.push_style_var(imgui.StyleVar_.window_rounding, px(6))
        push_text(12)
        imgui.set_tooltip(text)
        imgui.pop_font()
        imgui.pop_style_var(2)


# ---------------------------------------------------------------------------
# Widgets
# ---------------------------------------------------------------------------

def button(label: str, width: float = 0, primary: bool = False) -> bool:
    """A filled button. Leave the width out and it is as wide as its label."""
    if primary:
        for name, color in ((imgui.Col_.button, ACCENT), (imgui.Col_.button_hovered, ACCENT_HI),
                            (imgui.Col_.button_active, ACCENT_LOW), (imgui.Col_.text, ON_ACCENT)):
            imgui.push_style_color(name, vec(color))
    imgui.push_style_var(imgui.StyleVar_.frame_border_size, 0)      # the fill is the button
    push_text(13, 500)
    clicked = imgui.button(label, (width, px(ROW)))
    imgui.pop_font()
    imgui.pop_style_var()
    if primary:
        imgui.pop_style_color(4)
    return clicked


def link(label: str, color: int) -> bool:
    """Underlined words to click, in the color of the text around them."""
    x, y = imgui.get_cursor_screen_pos()
    size = imgui.calc_text_size(label.split("##")[0])
    clicked = imgui.invisible_button(label, (size.x, size.y))
    draw = imgui.get_window_draw_list()
    shade = u32(TEXT if imgui.is_item_hovered() else color)
    draw.add_text((round(x), round(y)), shade, label.split("##")[0])
    under = round(y + size.y - px(1.5))
    draw.add_line((round(x), under), (round(x + size.x), under), shade)
    return clicked


def section(name: str, is_open: bool | None = None, actions: tuple = ()) -> tuple[bool, str]:
    """A muted label, and quiet actions at the right. The space above it separates the sections.

    Pass is_open for a section that folds. Returns (is_open, the action clicked or "").
    """
    push_text(12, 500)
    draw = imgui.get_window_draw_list()
    height = px(20)
    x, y = imgui.get_cursor_screen_pos()
    if imgui.get_cursor_pos_y() > px(20):
        y += px(12)                 # with the gap under the last row, the space that separates the sections
        imgui.set_cursor_screen_pos((x, y))
    right = x + imgui.get_content_region_avail().x
    text_y = y + (height - imgui.get_text_line_height()) / 2
    start, clicked_action = x, ""

    widths = [imgui.calc_text_size(a).x for a in actions]
    actions_x = right - sum(widths) - px(16) * max(len(actions) - 1, 0)

    color = MUTED
    if is_open is not None:
        label_width = px(14) + imgui.calc_text_size(name).x
        if imgui.invisible_button(f"##fold {name}", (label_width, height)):
            is_open = not is_open
        if imgui.is_item_hovered():
            color = TEXT
        cx, cy, r = x + px(4), y + height / 2, px(3.5)
        if is_open:
            points = (cx - r, cy - r / 2), (cx + r, cy - r / 2), (cx, cy + r * 0.7)
        else:
            points = (cx - r / 2, cy - r), (cx + r * 0.7, cy), (cx - r / 2, cy + r)
        draw.add_triangle_filled(*points, u32(color))
        start += px(14)
    draw.add_text((round(start), round(text_y)), u32(color), name)

    for action, width in zip(actions, widths):
        imgui.set_cursor_screen_pos((actions_x, y))
        if imgui.invisible_button(f"{action}##{name}", (width, height)):
            clicked_action = action
        draw.add_text((round(actions_x), round(text_y)),
                      u32(TEXT if imgui.is_item_hovered() else MUTED), action)
        actions_x += width + px(16)
    imgui.set_cursor_screen_pos((x, y + height + px(6)))
    imgui.dummy((0, 0))
    imgui.set_cursor_screen_pos((x, y + height + px(6)))
    imgui.pop_font()
    return bool(is_open), clicked_action


def _row_label(label: str) -> tuple[float, float, float]:
    """Draw the label of a settings row. Returns x, y and the width of the rest of the row."""
    x, y = imgui.get_cursor_screen_pos()
    width = imgui.get_content_region_avail().x
    imgui.get_window_draw_list().add_text(
        (round(x), round(y + (px(ROW) - imgui.get_text_line_height()) / 2)), u32(MUTED), label)
    return x + px(92), y, width - px(92)


def segments(label: str, options: list[str], index: int) -> int:
    """A row of choices where one is on."""
    x, y, width = _row_label(label)
    draw = imgui.get_window_draw_list()
    each, height = width / len(options), px(ROW)
    draw.add_rect_filled((x, y), (x + width, y + height), u32(CONTROL), px(6))
    push_text(13, 500)
    for i, option in enumerate(options):
        left = x + each * i
        imgui.set_cursor_screen_pos((left, y))
        if imgui.invisible_button(f"{option}##{label}", (each, height)):
            index = i
        if i == index or imgui.is_item_hovered():
            draw.add_rect_filled((left, y), (left + each, y + height),
                                 u32(TRACK if i == index else HOVER), px(6))
        size = imgui.calc_text_size(option)
        draw.add_text((round(left + (each - size.x) / 2), round(y + (height - size.y) / 2)),
                      u32(TEXT if i == index else MUTED), option)
    imgui.pop_font()
    return index


def slider(label: str, value: float, low: float, high: float, default: float,
           decimals: int = 2, log: bool = False, limits: tuple[float, float] | None = None) -> float:
    """Label, rail, value. Shift-drag is ten times finer, double-click resets, the value can be typed.

    The rail runs from low to high. A typed value may go past the rail, up to limits.
    """
    x, y, width = _row_label(label)
    draw = imgui.get_window_draw_list()
    field = px(72)
    rail = width - field - px(20)
    left, middle = x + px(6), y + px(ROW) / 2
    rail -= px(6)

    def to_rail(v):
        if log:
            t = math.log(max(v, low) / low) / math.log(high / low)
        else:
            t = (v - low) / (high - low)
        return min(max(t, 0.0), 1.0)

    def from_rail(t):
        return round(low * (high / low) ** t if log else low + t * (high - low), decimals)

    imgui.set_cursor_screen_pos((x, y))
    imgui.invisible_button(f"##rail {label}", (rail + px(12), px(ROW)))
    io = imgui.get_io()
    hot = imgui.is_item_hovered() or imgui.is_item_active()
    if imgui.is_item_hovered() and imgui.is_mouse_double_clicked(0):
        value = default
        _drag.pop(label, None)
    elif imgui.is_item_activated() and imgui.is_mouse_down(0):
        here = to_rail(value)
        if abs(io.mouse_pos.x - (left + here * rail)) > px(8):
            here = min(max((io.mouse_pos.x - left) / rail, 0.0), 1.0)
            value = from_rail(here)
        _drag[label] = here
    elif imgui.is_item_active() and label in _drag:
        if io.mouse_delta.x:
            _drag[label] += io.mouse_delta.x / rail * (0.1 if io.key_shift else 1.0)
            value = from_rail(min(max(_drag[label], 0.0), 1.0))
    elif not imgui.is_item_active():
        _drag.pop(label, None)

    thumb, home = left + to_rail(value) * rail, left + to_rail(default) * rail
    draw.add_rect_filled((left, middle - px(3)), (left + rail, middle + px(3)), u32(TRACK), px(3))
    if abs(thumb - home) >= 1:      # lit from where the value rests to where it is
        draw.add_rect_filled((min(home, thumb), middle - px(3)), (max(home, thumb), middle + px(3)),
                             u32(ACCENT), px(3))
    draw.add_circle_filled((thumb, middle), px(8), u32(BG))
    draw.add_circle_filled((thumb, middle), px(6.5 if hot else 6), u32(TEXT))

    # The value: plain and right-aligned, a field while it is being typed
    key = f"##value {label}"
    shown = f"%.{decimals}f"
    text = shown % (value + 0.0)
    if float(text) == 0:
        value, text = 0.0, shown % 0
    imgui.set_cursor_screen_pos((x + width - field, y))
    imgui.set_next_item_width(field)
    imgui.push_style_var(imgui.StyleVar_.frame_padding,
                         (px(8), (px(ROW) - imgui.get_text_line_height()) / 2))
    editing = key in _typed
    hidden = imgui.ImVec4(0, 0, 0, 0)
    if editing:
        imgui.push_style_color(imgui.Col_.border, vec(ACCENT))
        imgui.push_style_var(imgui.StyleVar_.frame_border_size, 2)
    else:
        for name in (imgui.Col_.text, imgui.Col_.border, imgui.Col_.frame_bg,
                     imgui.Col_.frame_bg_hovered, imgui.Col_.frame_bg_active):
            imgui.push_style_color(name, hidden)
    changed, number = imgui.input_float(key, value, format=shown,
                                        flags=imgui.InputTextFlags_.auto_select_all)
    if editing:
        imgui.pop_style_var()
        imgui.pop_style_color()
    else:
        imgui.pop_style_color(5)
    if imgui.is_item_activated():
        _typed[key] = value
    if changed and key in _typed:
        _typed[key] = number
    if imgui.is_item_deactivated():
        number = _typed.pop(key, value)
        if imgui.is_item_deactivated_after_edit() and math.isfinite(number):
            value = min(max(number, limits[0]), limits[1]) if limits else number
    imgui.pop_style_var()
    if not editing:
        size = imgui.calc_text_size(text)
        draw.add_text((round(x + width - size.x), round(middle - size.y / 2)), u32(TEXT), text)
    return value


def list_row(text: str, selected: bool, dot: int, key: str) -> bool:
    """A row in a list: a status dot and a name, shortened to fit."""
    x, y = imgui.get_cursor_screen_pos()
    width, height = imgui.get_content_region_avail().x, px(LIST_ROW)
    draw = imgui.get_window_draw_list()
    clicked = imgui.invisible_button(f"##row {key}", (width, height))
    if selected or imgui.is_item_hovered():
        draw.add_rect_filled((x, y), (x + width, y + height), u32(SELECTED if selected else CONTROL), px(6))
    draw.add_circle_filled((x + px(12), y + height / 2), px(4), u32(dot))
    short = shorten(text, width - px(32))
    draw.add_text((round(x + px(24)), round(y + (height - imgui.get_text_line_height()) / 2)), u32(TEXT), short)
    if short != text:
        tooltip(text)
    imgui.set_cursor_screen_pos((x, y + height))
    return clicked
