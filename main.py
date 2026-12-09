"""
main.py: Virtual Projection Viewer

Usage:
    python main.py                          # Starts with the last model, or a test cube
    python main.py --model room.obj         # Load a specific .obj model

Controls (Maya-style):
    Alt + LMB drag    Orbit (tumble)
    Alt + MMB drag    Pan
    Alt + RMB drag    Dolly
    Scroll            Dolly
    F                 Fit camera to model
    Escape            Quit
"""

import argparse
import sys
import time
from pathlib import Path

import moderngl
import numpy as np
import glm

from imgui_bundle import imgui, hello_imgui

import theme
from theme import px
from camera import Camera
from renderer import SceneRenderer
from ndi_input import NDIReceiver, TestPatternGenerator
from obj_loader import load_obj, generate_test_cube
from settings import load_settings, save_settings

VERSION = "1.9"
NAME = "Virtual Projection Viewer"

PANEL_W = 340
HEADER_H = 40
STATUS_H = 28

TEST_PATTERN = ""       # the source name that stands for the built-in test pattern

ROTATIONS = ["0°", "90°", "180°", "270°"]
RESOLUTIONS = ["Full", "1/2", "1/4", "1/8"]
RES_FACTORS = [1, 2, 4, 8]

FIXED_WINDOW = (imgui.WindowFlags_.no_decoration
                | imgui.WindowFlags_.no_move
                | imgui.WindowFlags_.no_saved_settings
                | imgui.WindowFlags_.no_bring_to_front_on_focus)


class App:
    WINDOW_TITLE = f"{NAME} v{VERSION}"

    def __init__(self, args):
        self.args = args
        s = self.settings = load_settings()

        # Initialised in post_init()
        self.ctx: moderngl.Context | None = None
        self.scene: SceneRenderer | None = None

        # Camera, restored from settings
        self.camera = Camera()
        self.camera.target_x = s["camera_target_x"]
        self.camera.target_y = s["camera_target_y"]
        self.camera.target_z = s["camera_target_z"]
        self.camera.azimuth = s["camera_azimuth"]
        self.camera.elevation = s["camera_elevation"]
        self.camera.distance = s["camera_distance"]
        self.camera.fov = args.fov if args.fov else s["camera_fov"]

        # Picture source. self.source is the one the user picked; it stays
        # picked while it is off the network, and connects when it appears.
        self.ndi = NDIReceiver()
        self.pattern = TestPatternGenerator()
        self.ndi_sources: list[str] = []
        self.source: str = s["last_ndi_source"]
        if not self.ndi.available or self.source == "Test Pattern":   # saved by v1.7 without NDI
            self.source = TEST_PATTERN
        self._next_source_check = 0.0
        self._last_frame: np.ndarray | None = None
        self._last_frame_time = 0.0

        # Model transform
        self.model_pos = [s["model_pos_x"], s["model_pos_y"], s["model_pos_z"]]
        self.model_scale = s["model_scale"]
        self.model_rot_y = s["model_rot_y"]

        # Texture
        self.texture_rotation: int = s["texture_rotation"]
        self.res_scale: int = s["res_scale"]
        self._uploaded: tuple | None = None     # rotation and resolution of the texture on screen

        # Model
        self._bounds: dict = generate_test_cube()['bounds']
        self._model_path: str = s["last_model_path"]
        self._file_dialog = None
        self._notice: tuple[str, str] | None = None     # sentence, detail

        self._closed_sections = set(s["closed_sections"])

        # Frames per second, on screen and from the source
        self._count_since = time.perf_counter()
        self._screen_count = self._video_count = 0
        self._screen_fps = self._video_fps = 0.0

    # -------------------------------------------------------------------
    # hello_imgui callbacks
    # -------------------------------------------------------------------

    def post_init(self):
        theme.dress_window(self.WINDOW_TITLE)
        self.ctx = moderngl.create_context(standalone=False)
        self.scene = SceneRenderer(self.ctx, background=theme.rgb(theme.WELL),
                                   grid=theme.rgb(theme.LINE), blank=theme.rgb(theme.TRACK))
        self.scene.brightness = self.settings["brightness"]

        # Load model: command line, then the saved one, then the test cube.
        # The saved camera belongs to the saved model.
        saved = self._model_path
        path = self.args.model or saved
        if not (path and self._load_model(path, fit_camera=path != saved)):
            cube = generate_test_cube()
            self._show_model(cube, "", fit_camera=bool(path) or not self.settings["found"])

    def custom_background(self):
        """Draw the 3D view in the area right of the panel."""
        if self.scene is None:
            return
        self._update_source()
        self._update_picture()

        io = imgui.get_io()
        fb = io.display_framebuffer_scale
        left, top, right, bottom = self._view_area()
        x, y = int(left * fb.x), int((io.display_size.y - bottom) * fb.y)   # OpenGL counts from below
        width, height = int(right * fb.x) - x, int((bottom - top) * fb.y)

        # ImGui saves power by slowing down when the mouse is still. A live
        # picture must not, so allow it only while the window is minimized.
        hello_imgui.get_runner_params().fps_idling.enable_idling = width <= 0 or height <= 0
        if width <= 0 or height <= 0:
            return

        self.scene.set_model_transform(
            pos=glm.vec3(*self.model_pos),
            scale=self.model_scale,
            rot_y=self.model_rot_y,
        )
        self.scene.render(self.camera.get_view_matrix(),
                          self.camera.get_projection_matrix(width / height),
                          (x, y, width, height))
        self._count_frames()

    def show_gui(self):
        self._handle_mouse()
        self._handle_keyboard()
        self._poll_file_dialog()
        self._draw_header()
        self._draw_panel()
        self._draw_status_bar()

    def before_exit(self):
        self._save_current_settings()
        self.ndi.destroy()
        if self.scene:
            self.scene.destroy()

    # -------------------------------------------------------------------
    # Picture
    # -------------------------------------------------------------------

    def _update_source(self):
        """Keep the list of NDI sources current and connect to the picked one."""
        now = time.perf_counter()
        if now < self._next_source_check:
            return
        self._next_source_check = now + 1.0
        self.ndi_sources = self.ndi.discover_sources(wait_ms=0)
        if self.source in self.ndi_sources and self.ndi.connected_source != self.source:
            self.ndi.connect(self.source)

    def _pick_source(self, name: str):
        if name == self.source:
            return
        self.source = name
        self.ndi.disconnect()
        self._last_frame = None
        self.scene.clear_texture()
        self._next_source_check = 0.0

    def _update_picture(self):
        if self.source == TEST_PATTERN:
            frame = self.pattern.capture_frame()
        else:
            frame = self.ndi.capture_frame()
        if frame is not None:
            self._last_frame = frame
            self._last_frame_time = time.perf_counter()
            self._video_count += 1

        look = (self.texture_rotation, self.res_scale)
        if self._last_frame is None or (frame is None and look == self._uploaded):
            return
        picture = self._last_frame
        factor = RES_FACTORS[self.res_scale]
        if factor > 1:
            picture = picture[::factor, ::factor]
        if self.texture_rotation != 0:
            picture = np.rot90(picture, k=self.texture_rotation)
        self.scene.update_texture(np.ascontiguousarray(picture))
        self._uploaded = look

    def _source_state(self) -> tuple[str, int]:
        """The status token and its color."""
        if self.source == TEST_PATTERN:
            return "Test pattern", theme.MUTED
        if self._last_frame is not None and time.perf_counter() - self._last_frame_time < 2:
            return "Live", theme.ACCENT
        if self.ndi.is_connected:
            return "No new frames", theme.MUTED
        return "Waiting for source", theme.MUTED

    # -------------------------------------------------------------------
    # Window
    # -------------------------------------------------------------------

    def _view_area(self) -> tuple[float, float, float, float]:
        size = imgui.get_io().display_size
        return px(PANEL_W) + 1, px(HEADER_H), size.x, size.y - px(STATUS_H)

    def _begin(self, name: str, left: float, top: float, right: float, bottom: float, padding=(16, 0)):
        imgui.set_next_window_pos((left, top))
        imgui.set_next_window_size((right - left, bottom - top))
        imgui.push_style_var(imgui.StyleVar_.window_padding, (px(padding[0]), px(padding[1])))
        imgui.begin(name, flags=FIXED_WINDOW)
        imgui.pop_style_var()

    def _draw_header(self):
        width = imgui.get_io().display_size.x
        height = px(HEADER_H)
        self._begin("##header", 0, 0, width, height)
        draw = imgui.get_window_draw_list()
        draw.add_line((0, height - 1), (width, height - 1), theme.u32(theme.LINE))
        draw.add_circle_filled((px(20), height / 2), px(4), theme.u32(theme.ACCENT))

        theme.push_text(13, 600)
        y = (height - imgui.get_text_line_height()) / 2
        draw.add_text((round(px(36)), round(y)), theme.u32(theme.TEXT), NAME)
        end = px(36) + imgui.calc_text_size(NAME).x
        imgui.pop_font()

        theme.push_text(12)
        y = (height - imgui.get_text_line_height()) / 2
        draw.add_text((round(end + px(12)), round(y)), theme.u32(theme.MUTED), f"v{VERSION}")
        end += px(12) + imgui.calc_text_size(f"v{VERSION}").x
        imgui.pop_font()

        theme.push_text(12, 500)
        token, color = self._source_state()
        x = width - px(16) - imgui.calc_text_size(token).x
        if x > end + px(16):
            y = (height - imgui.get_text_line_height()) / 2
            draw.add_text((round(x), round(y)), theme.u32(color), token)
        imgui.pop_font()
        imgui.end()

    def _draw_status_bar(self):
        left, _, right, top = self._view_area()
        self._begin("##status", left, top, right, imgui.get_io().display_size.y)
        draw = imgui.get_window_draw_list()
        draw.add_line((left, top), (right, top), theme.u32(theme.LINE))
        theme.push_text(12)
        y = round(top + (px(STATUS_H) - imgui.get_text_line_height()) / 2)
        facts = f"{self._screen_fps:.0f} fps on screen"
        if self.scene.texture_size:
            w, h = self.scene.texture_size
            if self.texture_rotation % 2:
                w, h = h, w
            facts = f"Shown at {w} × {h} · " + facts
        x = round(right - px(16) - imgui.calc_text_size(facts).x)
        draw.add_text((x, y), theme.u32(theme.MUTED), facts)
        alt = "Option" if sys.platform == "darwin" else "Alt"
        hints = [f"{alt}-drag to orbit", "middle to pan", "right or scroll to zoom", "F to fit"]
        while hints and left + px(40) + imgui.calc_text_size(" · ".join(hints)).x > x:
            hints.pop()     # a narrow window shows fewer
        draw.add_text((round(left + px(16)), y), theme.u32(theme.MUTED), " · ".join(hints))
        imgui.pop_font()
        imgui.end()

    def _draw_panel(self):
        bottom = imgui.get_io().display_size.y
        self._begin("##panel", 0, px(HEADER_H), px(PANEL_W) + 1, bottom, padding=(0, 0))
        draw = imgui.get_window_draw_list()
        draw.add_line((px(PANEL_W), px(HEADER_H)), (px(PANEL_W), bottom), theme.u32(theme.LINE))

        # The foot is measured while it is drawn, so its height is the one from the last frame
        foot = getattr(self, "_foot_height", px(theme.ROW + 24))
        imgui.push_style_var(imgui.StyleVar_.window_padding, (px(16), px(12)))
        imgui.begin_child("##settings", (px(PANEL_W), bottom - px(HEADER_H) - foot),
                          imgui.ChildFlags_.always_use_window_padding)
        imgui.pop_style_var()
        self._draw_source_section()
        self._draw_picture_section()
        self._draw_camera_section()
        self._draw_position_section()
        imgui.end_child()

        draw.add_line((0, bottom - foot), (px(PANEL_W), bottom - foot), theme.u32(theme.LINE))
        imgui.set_cursor_screen_pos((px(16), bottom - foot + px(12)))
        imgui.begin_group()
        self._draw_notice()
        self._draw_model_row()
        imgui.end_group()
        self._foot_height = imgui.get_item_rect_size().y + px(24)
        imgui.end()

    def _section(self, name: str, *actions: str) -> tuple[bool, str]:
        key = name.upper()      # as the settings file has had it since v1.8
        was_open = key not in self._closed_sections
        is_open, action = theme.section(name, was_open, actions)
        if is_open != was_open:
            self._closed_sections.symmetric_difference_update([key])
        return is_open, action

    def _draw_source_section(self):
        theme.section("Source")
        names = list(self.ndi_sources)
        if self.source != TEST_PATTERN and self.source not in names:
            names.insert(0, self.source)
        token, _ = self._source_state()
        imgui.push_style_var(imgui.StyleVar_.item_spacing, (px(8), 0))
        for name in names:
            picked = name == self.source
            dot = theme.OK if picked and token == "Live" else theme.FIELD_LINE
            if theme.list_row(name, picked, dot, name):
                self._pick_source(name)
        picked = self.source == TEST_PATTERN
        if theme.list_row("Test pattern", picked, theme.OK if picked else theme.FIELD_LINE, "test pattern"):
            self._pick_source(TEST_PATTERN)
        imgui.pop_style_var()

        if not self.ndi.available:
            line = "NDI could not start on this computer"
        elif token == "Waiting for source":
            line = "Connects when the source is back"
        elif self._last_frame is not None and self.source != TEST_PATTERN:
            h, w = self._last_frame.shape[:2]
            line = f"{w} × {h} · {self._video_fps:.0f} fps"
        elif not self.ndi_sources:
            line = "No NDI sources on the network"
        else:
            line = ""
        imgui.dummy((0, 0))
        theme.push_text(12)
        imgui.text_colored(theme.vec(theme.MUTED), line)
        imgui.pop_font()

    def _draw_picture_section(self):
        is_open, _ = self._section("Picture")
        if not is_open:
            return
        self.texture_rotation = theme.segments("Rotate", ROTATIONS, self.texture_rotation)
        self._next_row(8)
        self.res_scale = theme.segments("Resolution", RESOLUTIONS, self.res_scale)
        self._next_row(8)
        self.scene.brightness = theme.slider("Brightness", self.scene.brightness, 0, 2, 1, limits=(0, 2))
        self._next_row()

    def _draw_camera_section(self):
        is_open, action = self._section("Camera", "Fit", "Reset")
        c = self.camera
        if action == "Reset":
            c.fov = 60.0
        if action:
            c.fit_to_bounds(self._bounds)
        if not is_open:
            return
        center, size = self._bounds['center'], c.model_size
        anything = (-1e6, 1e6)
        for axis, i in (("x", 0), ("y", 1), ("z", 2)):
            middle = float(center[i])
            setattr(c, f"target_{axis}", theme.slider(
                f"Target {axis.upper()}", getattr(c, f"target_{axis}"),
                middle - size, middle + size, middle, limits=anything))
            self._next_row()
        c.azimuth = theme.slider("Azimuth", c.azimuth, -180, 180, 0, 1, limits=(-180, 180))
        self._next_row()
        c.elevation = theme.slider("Elevation", c.elevation, -89, 89, 15, 1, limits=(-89, 89))
        self._next_row()
        c.distance = theme.slider("Distance", c.distance, max(size * 0.02, c.MIN_DISTANCE), size * 10,
                                  c.fit_distance(), log=True, limits=(c.MIN_DISTANCE, c.max_distance))
        self._next_row()
        c.fov = theme.slider("FOV", c.fov, 10, 150, 60, 1, limits=(10, 150))
        self._next_row()

    def _draw_position_section(self):
        is_open, action = self._section("Model position", "Reset")
        if action == "Reset":
            self._reset_position()
        if not is_open:
            return
        size = self.camera.model_size
        for i, axis in enumerate("XYZ"):
            self.model_pos[i] = theme.slider(f"Move {axis}", self.model_pos[i], -size, size, 0, limits=(-1e6, 1e6))
            self._next_row()
        self.model_scale = theme.slider("Scale", self.model_scale, 0.01, 100, 1, log=True, limits=(0.01, 100))
        self._next_row()
        self.model_rot_y = theme.slider("Turn", self.model_rot_y, -180, 180, 0, 1, limits=(-180, 180))
        self._next_row()

    def _next_row(self, gap: float = 4):
        """Move below the row that was just drawn. A row of buttons needs more room than a slider."""
        x = imgui.get_window_pos().x + px(16)
        y = imgui.get_item_rect_min().y + px(theme.ROW + gap)
        imgui.set_cursor_screen_pos((x, y))
        imgui.dummy((0, 0))
        imgui.set_cursor_screen_pos((x, y))

    def _draw_notice(self):
        """A message about a model that could not be loaded, above the load button."""
        if not self._notice:
            return
        sentence, detail = self._notice
        width = px(PANEL_W - 32)
        imgui.push_style_color(imgui.Col_.child_bg, theme.vec(theme.ERROR_BG))
        imgui.push_style_var(imgui.StyleVar_.child_rounding, px(8))
        imgui.push_style_var(imgui.StyleVar_.window_padding, (px(12), px(8)))
        imgui.begin_child("##notice", (width, 0),
                          imgui.ChildFlags_.always_use_window_padding | imgui.ChildFlags_.auto_resize_y)
        imgui.push_style_var(imgui.StyleVar_.item_spacing, (px(8), px(4)))
        imgui.push_text_wrap_pos(0)
        imgui.text_colored(theme.vec(theme.ERROR), sentence)
        theme.push_text(12)
        if detail:
            imgui.text_colored(imgui.ImVec4(*theme.rgb(theme.ERROR), 0.85), detail)
        imgui.pop_text_wrap_pos()
        if theme.link("Dismiss", theme.ERROR):
            self._notice = None
        imgui.pop_font()
        imgui.pop_style_var()
        imgui.end_child()
        imgui.pop_style_var(2)
        imgui.pop_style_color()

    def _draw_model_row(self):
        imgui.begin_disabled(self._file_dialog is not None)
        # Amber until there is a model: then the picture is what matters
        if theme.button("Load model…", primary=not self._model_path):
            self._open_file_dialog()
        imgui.end_disabled()
        button_width = imgui.get_item_rect_size().x
        imgui.same_line(0, px(12))
        name = Path(self._model_path).name if self._model_path else "Test cube"
        imgui.align_text_to_frame_padding()
        imgui.text(theme.shorten(name, px(PANEL_W - 32 - 12) - button_width))
        if self._model_path:
            theme.tooltip(self._model_path)

    # -------------------------------------------------------------------
    # Input: Maya-style
    # -------------------------------------------------------------------

    def _handle_mouse(self):
        io = imgui.get_io()
        if io.want_capture_mouse:
            return

        alt_held = (imgui.is_key_down(imgui.Key.left_alt)
                    or imgui.is_key_down(imgui.Key.right_alt))

        if alt_held:
            dx = io.mouse_delta.x
            dy = io.mouse_delta.y

            if io.mouse_down[0]:
                self.camera.orbit(dx, dy)
            elif io.mouse_down[2]:
                self.camera.pan(dx, dy)
            elif io.mouse_down[1]:
                self.camera.dolly(dy, sensitivity=0.005)

        if abs(io.mouse_wheel) > 0.01:
            self.camera.dolly(io.mouse_wheel, sensitivity=0.1)

    def _handle_keyboard(self):
        # Keys belong to a value field only while one is being typed in
        if imgui.get_io().want_text_input:
            return

        if imgui.is_key_pressed(imgui.Key.f):
            self.camera.fit_to_bounds(self._bounds)

        if imgui.is_key_pressed(imgui.Key.escape):
            hello_imgui.get_runner_params().app_shall_exit = True

    # -------------------------------------------------------------------
    # Model loading
    # -------------------------------------------------------------------

    def _load_model(self, path: str, fit_camera: bool = True) -> bool:
        """Load an .obj file. If that fails, say so in the window and keep what is there."""
        name = Path(path).name
        try:
            model = load_obj(path)
        except FileNotFoundError:
            self._notice = (f"{name} is not where it was. Load it from its new place.", path)
            return False
        except Exception as e:
            self._notice = (f"Could not read {name}. Export it again as a Wavefront .obj file.", str(e))
            return False
        self._notice = None
        if not model['has_uvs']:
            self._notice = (f"{name} has no UVs, so the picture cannot be placed on it. "
                            "Export it again with UVs.", "")
        self._show_model(model, path, fit_camera)
        return True

    def _show_model(self, model: dict, path: str, fit_camera: bool):
        bounds = self._bounds = model['bounds']
        self._model_path = path
        self.scene.load_model(model['vertices'])
        self.camera.set_model_size(bounds)
        if fit_camera:
            self.camera.fit_to_bounds(bounds)
            self._reset_position()

        self.scene.rebuild_grid(
            y_level=float(bounds['min'][1]),
            center_x=float(bounds['center'][0]),
            center_z=float(bounds['center'][2]),
            grid_size=max(float(max(bounds['size'][0], bounds['size'][2])) * 1.5, 5.0),
        )

    def _reset_position(self):
        self.model_pos = [0.0, 0.0, 0.0]
        self.model_scale = 1.0
        self.model_rot_y = 0.0

    def _open_file_dialog(self):
        """Open a native file picker.

        Uses portable-file-dialogs rather than tkinter. tkinter creates its
        own NSApplication and wants the main run loop, which HelloImGui/GLFW
        already owns: on macOS that combination aborts the process the
        moment the dialog opens.
        """
        try:
            from imgui_bundle import portable_file_dialogs as pfd
            self._file_dialog = pfd.open_file(
                "Load a room model",
                str(Path(self._model_path).parent) if self._model_path else "",
                ["Wavefront OBJ", "*.obj", "All files", "*"],
            )
        except Exception as e:
            self._file_dialog = None
            self._notice = ("The file picker could not open.", str(e))

    def _poll_file_dialog(self):
        """Check an open picker once per frame. The selection arrives some
        frames after the dialog was opened."""
        if self._file_dialog is None:
            return
        try:
            if not self._file_dialog.ready(0):
                return
            paths = self._file_dialog.result()
        except Exception as e:
            paths = []
            self._notice = ("The file picker stopped working. Try again.", str(e))
        self._file_dialog = None
        if paths:
            self._load_model(paths[0])

    # -------------------------------------------------------------------
    # Settings persistence
    # -------------------------------------------------------------------

    def _save_current_settings(self):
        save_settings({
            "camera_target_x": self.camera.target_x,
            "camera_target_y": self.camera.target_y,
            "camera_target_z": self.camera.target_z,
            "camera_azimuth": self.camera.azimuth,
            "camera_elevation": self.camera.elevation,
            "camera_distance": self.camera.distance,
            "camera_fov": self.camera.fov,
            "model_pos_x": self.model_pos[0],
            "model_pos_y": self.model_pos[1],
            "model_pos_z": self.model_pos[2],
            "model_scale": self.model_scale,
            "model_rot_y": self.model_rot_y,
            "brightness": self.scene.brightness if self.scene else 1.0,
            "texture_rotation": self.texture_rotation,
            "res_scale": self.res_scale,
            "last_model_path": self._model_path,
            "last_ndi_source": self.source,
            "closed_sections": sorted(self._closed_sections),
        })

    def _count_frames(self):
        self._screen_count += 1
        now = time.perf_counter()
        elapsed = now - self._count_since
        if elapsed >= 1.0:
            self._screen_fps = self._screen_count / elapsed
            self._video_fps = self._video_count / elapsed
            self._screen_count = self._video_count = 0
            self._count_since = now


def main():
    parser = argparse.ArgumentParser(description=f"{NAME}: preview NDI on 3D models")
    parser.add_argument(
        "--model", "-m", type=str, default=None,
        help="Path to .obj model file",
    )
    parser.add_argument(
        "--fov", type=float, default=None,
        help="Initial field of view in degrees",
    )
    args = parser.parse_args()

    app = App(args)

    hello_imgui.set_assets_folder(str(theme.ASSETS))
    params = hello_imgui.RunnerParams()
    params.app_window_params.window_title = App.WINDOW_TITLE
    params.app_window_params.window_geometry.size = (1600, 900)
    params.ini_disable = True       # settings.py keeps what matters

    params.callbacks.load_additional_fonts = theme.load_fonts
    params.callbacks.setup_imgui_style = theme.apply_style
    params.callbacks.post_init = app.post_init
    params.callbacks.custom_background = app.custom_background
    params.callbacks.show_gui = app.show_gui
    params.callbacks.before_exit = app.before_exit

    params.imgui_window_params.default_imgui_window_type = (
        hello_imgui.DefaultImGuiWindowType.no_default_window
    )

    hello_imgui.run(params)


if __name__ == "__main__":
    main()
