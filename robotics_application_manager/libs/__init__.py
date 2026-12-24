"""
Utility library module for Robotics Application Manager.

Contains helper functions for configuration handling,
process management, and GPU acceleration detection.
"""

from .file_watchdog import FileWatchdog
from .launch_world_model import ConfigurationModel, ConfigurationManager
from .process_utils import (
    get_ros_version,
    check_gpu_acceleration,
    is_rosetta,
    wait_for_xserver,
    wait_for_process_to_start,
    stop_process_and_children,
    class_from_module,
    get_class_from_file,
    get_class,
    clean_enviroment,
)
from .server import Server
