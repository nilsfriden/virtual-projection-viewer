"""
ndi_input.py: NDI source discovery and frame capture.

Wraps ndi-python, which includes the NDI library itself. Without it the app
still runs, with only the built-in test pattern.
"""

import numpy as np

# --- Try to import NDI bindings ---
try:
    import NDIlib as ndi
    NDI_AVAILABLE = True
except ImportError:
    NDI_AVAILABLE = False
    print("[ndi_input] ndi-python not found, so there is only the test pattern.")
    print("            Install with: pip install ndi-python")


class NDIReceiver:
    """
    Discovers NDI sources on the network and receives BGRA video frames.
    """

    def __init__(self):
        self._finder = None
        self._recv = None
        self._connected_source_name: str = ""
        self._sources: list = []
        self._frame_width: int = 0
        self._frame_height: int = 0
        self._initialized = False

        if NDI_AVAILABLE:
            if not ndi.initialize():
                print("[ndi_input] ERROR: Failed to initialize NDI.")
                return
            self._finder = ndi.find_create_v2()
            if self._finder is None:
                print("[ndi_input] ERROR: Failed to create NDI finder.")
                return
            self._initialized = True
            print("[ndi_input] NDI initialized. Searching for sources...")

    @property
    def available(self) -> bool:
        return self._initialized

    @property
    def connected_source(self) -> str:
        return self._connected_source_name

    @property
    def is_connected(self) -> bool:
        """Whether the source is there right now."""
        return self._recv is not None and ndi.recv_get_no_connections(self._recv) > 0

    def discover_sources(self, wait_ms: int = 500) -> list[str]:
        """
        Returns a list of NDI source names currently visible on the network.
        """
        if not self._initialized:
            return []

        # Give the finder a moment to discover
        ndi.find_wait_for_sources(self._finder, wait_ms)
        sources = ndi.find_get_current_sources(self._finder)
        self._sources = sources
        return [s.ndi_name for s in sources]

    def connect(self, source_name: str) -> bool:
        """
        Connect to a specific NDI source by name.
        """
        if not self._initialized:
            return False

        # Find the matching source object
        target = None
        for s in self._sources:
            if s.ndi_name == source_name:
                target = s
                break

        if target is None:
            print(f"[ndi_input] Source not found: {source_name}")
            return False

        # Disconnect existing receiver
        self.disconnect()

        # Create receiver
        recv_create = ndi.RecvCreateV3()
        recv_create.color_format = ndi.RECV_COLOR_FORMAT_BGRX_BGRA
        self._recv = ndi.recv_create_v3(recv_create)

        if self._recv is None:
            print("[ndi_input] ERROR: Failed to create NDI receiver.")
            return False

        ndi.recv_connect(self._recv, target)
        self._connected_source_name = source_name
        print(f"[ndi_input] Connected to: {source_name}")
        return True

    def disconnect(self):
        """Disconnect from current source."""
        if self._recv is not None:
            ndi.recv_destroy(self._recv)
            self._recv = None
            self._connected_source_name = ""

    def capture_frame(self) -> np.ndarray | None:
        """
        Attempt to capture a single video frame.

        Returns:
            np.ndarray of shape (height, width, 4) in BGRA format, or None.
        """
        if self._recv is None:
            return None

        try:
            # ndi-python returns (frame_type, video, audio, metadata).
            # Video only: sound would have to be fetched and freed as well.
            result = ndi.recv_capture_v2(self._recv, 0, True, False, False)
            frame_type = result[0]
            video_frame = result[1]

            if frame_type == ndi.FRAME_TYPE_VIDEO and video_frame is not None:
                self._frame_width = video_frame.xres
                self._frame_height = video_frame.yres

                # Copy frame data to numpy array
                frame_data = np.copy(video_frame.data)

                # Free the NDI frame buffer
                try:
                    ndi.recv_free_video_v2(self._recv, video_frame)
                except (TypeError, AttributeError):
                    pass  # Some versions manage memory automatically

                return frame_data.reshape((self._frame_height, self._frame_width, 4))

        except Exception as e:
            print(f"[ndi_input] Capture error: {e}")

        return None

    def destroy(self):
        """Clean up NDI resources."""
        self.disconnect()
        if self._finder is not None:
            ndi.find_destroy(self._finder)
            self._finder = None
        if self._initialized:
            ndi.destroy()
            self._initialized = False


class TestPatternGenerator:
    """
    Generates a simple animated test pattern, for use without an NDI source.
    Outputs BGRA uint8 arrays matching the NDI frame format.
    """

    def __init__(self, width: int = 1920, height: int = 1080):
        self.width = width
        self.height = height
        self._frame_count = 0

    def capture_frame(self) -> np.ndarray:
        """Generate a color-bar test pattern with moving indicator."""
        frame = np.zeros((self.height, self.width, 4), dtype=np.uint8)

        # Color bars (BGRA)
        colors = [
            (255, 255, 255, 255),  # White
            (0,   255, 255, 255),  # Yellow (BGR)
            (255, 255, 0,   255),  # Cyan
            (0,   255, 0,   255),  # Green
            (255, 0,   255, 255),  # Magenta
            (0,   0,   255, 255),  # Red
            (255, 0,   0,   255),  # Blue
            (0,   0,   0,   255),  # Black
        ]

        bar_width = self.width // len(colors)
        for i, color in enumerate(colors):
            x_start = i * bar_width
            x_end = (i + 1) * bar_width if i < len(colors) - 1 else self.width
            frame[:, x_start:x_end] = color

        # Moving vertical line as a "signal alive" indicator
        line_x = int((self._frame_count * 3) % self.width)
        frame[:, max(0, line_x - 1):min(self.width, line_x + 2)] = (0, 128, 255, 255)

        self._frame_count += 1
        return frame
