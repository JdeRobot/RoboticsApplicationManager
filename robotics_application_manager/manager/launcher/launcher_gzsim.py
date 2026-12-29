import sys
from .launcher_interface import ILauncher
from robotics_application_manager.manager.docker_thread import DockerThread
from robotics_application_manager.manager.vnc import Vnc_server
from robotics_application_manager.libs import (
    wait_for_process_to_start,
    check_gpu_acceleration,
    is_rosetta,
)
import subprocess
import time
import os
import stat
from typing import List, Any
from robotics_application_manager import LogManager

import asyncio
import json
import signal

# In Rosetta these are only used from a separate process
if not is_rosetta():
    from gz.msgs.world_control_pb2 import WorldControl
    from gz.msgs.world_reset_pb2 import WorldReset
    from gz.msgs.entity_pb2 import Entity
    from gz.msgs.boolean_pb2 import Boolean
    from gz.msgs.empty_pb2 import Empty
    from gz.msgs.serialized_map_pb2 import SerializedStepMap
    from gz.transport import Node

_GZ_CONTROL_SCRIPT = """
import json, sys
from gz.transport import Node
from gz.msgs.world_control_pb2 import WorldControl
from gz.msgs.world_reset_pb2 import WorldReset
from gz.msgs.entity_pb2 import Entity
from gz.msgs.boolean_pb2 import Boolean
from gz.msgs.empty_pb2 import Empty
from gz.msgs.serialized_map_pb2 import SerializedStepMap
action = sys.argv[1]
node = Node()
if action == "pause":
    node.request("/world/default/control", WorldControl(pause=True), WorldControl, Boolean, 10000)
elif action == "unpause":
    node.request("/world/default/control", WorldControl(pause=False), WorldControl, Boolean, 10000)
elif action == "reset":
    for entity in json.loads(sys.argv[2]):
        node.request("/world/default/remove/blocking", Entity(name=entity, type=Entity.MODEL), Entity, Boolean, 5000)
    
    node.request("/world/default/control", WorldControl(pause=True), WorldControl, Boolean, 10000)

    node.request(
        f"/world/default/control",
        WorldControl(pause=True, reset=WorldReset(all=True)),
        WorldControl,
        Boolean,
        10000,
    )

    # The reset is only queued, robots launched before it runs are deleted
    # The state is answered once per step and the third one is after the reset
    for _ in range(3):
        node.request(
            f"/world/default/state",
            Empty(),
            Empty,
            SerializedStepMap,
            5000,
        )

    # Clear the contacts of the deleted entities, if a robot with contact
    # sensors is spawned before the next step Gazebo crashes reading them
    node.request(
        f"/world/default/control",
        WorldControl(pause=True, multi_step=2),
        WorldControl,
        Boolean,
        10000,
  )
"""


def run_gz_action_rosetta(action, extra_args=None):
    cmd = [sys.executable, "-c", _GZ_CONTROL_SCRIPT, action]
    if extra_args:
        cmd.extend(extra_args)
    subprocess.run(cmd, timeout=20, check=False)


async def unblock_gz_gui_rosetta(launcher):
    for _ in range(20):
        await asyncio.sleep(1.5)
        if not launcher.running:
            return
        win = subprocess.run(
            f"DISPLAY={launcher.display} xwininfo -root -tree 2>/dev/null | grep -i 'Gazebo Sim'",
            shell=True,
            capture_output=True,
            text=True,
        )
        if win.returncode == 0 and win.stdout.strip():
            return
        pids = subprocess.run(
            "pgrep -x gz-sim-gui-clie 2>/dev/null",
            shell=True,
            capture_output=True,
            text=True,
        )
        if pids.returncode == 0 and pids.stdout.strip():
            for pid_str in pids.stdout.strip().splitlines():
                try:
                    pid = int(pid_str)
                    os.kill(pid, signal.SIGSTOP)
                    await asyncio.sleep(0.25)
                    os.kill(pid, signal.SIGCONT)
                except ProcessLookupError:
                    pass


class LauncherGzsim(ILauncher):
    display: str
    internal_port: int
    external_port: int
    height: int
    width: int
    running: bool = False
    threads: List[Any] = []
    acceptsMsgs: bool = False
    gz_vnc: Any = Vnc_server()

    async def run(self, config_file, callback):
        DRI_PATH = self.get_dri_path()
        ACCELERATION_ENABLED = self.check_device(DRI_PATH)

        LogManager.logger.info(f"Gz: {config_file}")
        if config_file is None:
            config_file = "/opt/jderobot/Launchers/visualization/default.config"

        if ACCELERATION_ENABLED:
            # Starts xserver, x11vnc and novnc
            self.gz_vnc.start_vnc_gpu(
                self.display, self.internal_port, self.external_port, DRI_PATH
            )
            # Write display config and start gzclient
            gzclient_cmd = f"export DISPLAY={self.display}; export VGL_DISPLAY={DRI_PATH}; vglrun gz sim -g -v4 --gui-config {config_file}"
        else:
            # Starts xserver, x11vnc and novnc
            self.gz_vnc.start_vnc(self.display, self.internal_port, self.external_port)
            # Write display config and start gzclient
            gzclient_cmd = f"export DISPLAY={self.display}; gz sim -g -v4 --gui-config {config_file}"

        gzclient_thread = DockerThread(gzclient_cmd)
        gzclient_thread.start()
        self.threads.append(gzclient_thread)

        process_name = "gz sim"
        wait_for_process_to_start(process_name, timeout=60)

        self.running = True
        if is_rosetta():
            asyncio.create_task(unblock_gz_gui_rosetta(self))

    def check_device(self, device_path):
        try:
            return stat.S_ISCHR(os.lstat(device_path)[stat.ST_MODE])
        except:
            return False

    def is_running(self):
        return self.running

    async def terminate(self):
        LogManager.logger.info(f"Start terminating gz tool")
        self.gz_vnc.terminate()
        LogManager.logger.info(f"Terminated vnc for gz")
        for thread in self.threads[:]:
            thread.terminate()
            thread.join()
            self.threads.remove(thread)
        self.running = False
        LogManager.logger.info(f"Terminating gz tool")

    def died(self):
        pass

    def pause(self):
        if is_rosetta():
            run_gz_action_rosetta("pause")
            return

        Node().request(
            f"/world/default/control",
            WorldControl(pause=True),
            WorldControl,
            Boolean,
            10000,
        )

    def unpause(self):
        if is_rosetta():
            run_gz_action_rosetta("unpause")
            return

        Node().request(
            f"/world/default/control",
            WorldControl(pause=False),
            WorldControl,
            Boolean,
            10000,
        )

    def reset(self, robot_entities=[]):
        if is_rosetta():
            run_gz_action_rosetta("reset", [json.dumps(robot_entities)])
            LogManager.logger.info(f"GZ: Sim reset")
            return

        node = Node()

        node.request(
            f"/world/default/control",
            WorldControl(pause=True),
            WorldControl,
            Boolean,
            10000,
        )

        LogManager.logger.info(f"GZ: Sim paused")

        for robot_entity in robot_entities:
            node.request(
                f"/world/default/remove/blocking",
                Entity(name=robot_entity, type=Entity.MODEL),
                Entity,
                Boolean,
                5000,
            )
        LogManager.logger.info(f"GZ: Robots removed")

        node.request(
            f"/world/default/control",
            WorldControl(pause=True, reset=WorldReset(all=True)),
            WorldControl,
            Boolean,
            10000,
        )

        # The reset is only queued, robots launched before it runs are deleted
        # The state is answered once per step and the third one is after the reset
        for _ in range(3):
            node.request(
                f"/world/default/state",
                Empty(),
                Empty,
                SerializedStepMap,
                5000,
            )

        # Clear the contacts of the deleted entities, if a robot with contact
        # sensors is spawned before the next step Gazebo crashes reading them
        node.request(
            f"/world/default/control",
            WorldControl(pause=True, multi_step=2),
            WorldControl,
            Boolean,
            10000,
        )
        LogManager.logger.info(f"GZ: Sim reset")

    def get_dri_path(self):
        directory_path = "/dev/dri"
        dri_path = ""
        if os.path.exists(directory_path) and os.path.isdir(directory_path):
            files = os.listdir(directory_path)
            if "card1" in files:
                dri_path = os.path.join("/dev/dri", os.environ.get("DRI_NAME", "card1"))
            else:
                dri_path = os.path.join("/dev/dri", os.environ.get("DRI_NAME", "card0"))
        return dri_path
