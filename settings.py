"""
settings.py: Persistent settings via JSON file.

Saves and loads user preferences between sessions, in the user's own settings
folder. Writing inside a macOS app breaks its signature, and a new version of
the app would not find the file.
"""

import json
import os
import sys
from pathlib import Path


def _settings_folder() -> Path:
    home = Path.home()
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or home)
    elif sys.platform == "darwin":
        base = home / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    return base / "VirtualProjectionViewer"


SETTINGS_FILE = _settings_folder() / "settings.json"
OLD_SETTINGS_FILE = Path(__file__).parent / "settings.json"     # up to v1.7

# Defaults
DEFAULTS = {
    # Camera
    "camera_target_x": 0.0,
    "camera_target_y": 0.0,
    "camera_target_z": 0.0,
    "camera_azimuth": 0.0,
    "camera_elevation": 15.0,
    "camera_distance": 10.0,
    "camera_fov": 60.0,

    # Model transform
    "model_pos_x": 0.0,
    "model_pos_y": 0.0,
    "model_pos_z": 0.0,
    "model_scale": 1.0,
    "model_rot_y": 0.0,
    "brightness": 1.0,

    # Texture
    "texture_rotation": 3,
    "res_scale": 2,

    # Paths / sources
    "last_model_path": "",
    "last_ndi_source": "",

    # Panel
    "closed_sections": ["MODEL POSITION"],
}


def load_settings() -> dict:
    """Load settings from JSON file, falling back to defaults.

    The extra key "found" says whether there was a file.
    """
    settings = dict(DEFAULTS, found=False)
    for path in (SETTINGS_FILE, OLD_SETTINGS_FILE):
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            # Merge saved values over defaults (handles new keys gracefully)
            settings.update({key: saved[key] for key in DEFAULTS if key in saved})
            settings["found"] = True
            break
        except FileNotFoundError:
            continue
        except Exception as e:
            print(f"[settings] Error loading {path}: {e}")
    return settings


def save_settings(settings: dict):
    """Save settings to JSON file."""
    try:
        # Only save keys that exist in DEFAULTS (don't store junk)
        clean = {k: settings[k] for k in DEFAULTS if k in settings}
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(json.dumps(clean, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"[settings] Error saving settings: {e}")
