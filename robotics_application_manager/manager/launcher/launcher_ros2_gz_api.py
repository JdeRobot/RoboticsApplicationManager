import os
import sys
from typing import List, Any
import time
import stat

from .launcher_interface import (
    ILauncher,
    LauncherException,
)
from robotics_application_manager.manager.docker_thread import DockerThread
import subprocess
from robotics_application_manager import LogManager
from robotics_application_manager.libs import is_rosetta
import json
import logging

# In Rosetta these are only used from a separate process
if not is_rosetta():
    from gz.transport import Node
    from gz.msgs.empty_pb2 import Empty
    from gz.msgs.scene_pb2 import Scene

_SCENE_INFO_SCRIPT = """
import json
from gz.transport import Node
from gz.msgs.empty_pb2 import Empty
from gz.msgs.scene_pb2 import Scene
node = Node()
resp, output = node.request("/world/default/scene/info", Empty(), Empty, Scene, 2000)
print(json.dumps([m.name for m in output.model]) if resp else "[]")
"""


def wait_robots_spawn_rosetta(entities):
    missing_entities = entities
    while len(missing_entities) > 0:
        try:
            res = subprocess.run(
                [sys.executable, "-c", _SCENE_INFO_SCRIPT],
                capture_output=True,
                text=True,
                timeout=10,
            )
        except subprocess.TimeoutExpired:
            continue
        if res.returncode == 0 and res.stdout.strip():
            for name in json.loads(res.stdout.strip().splitlines()[-1]):
                if name in missing_entities:
                    missing_entities.remove(name)
                    LogManager.logger.info(f"Robot ${name} spawned OK")
        if missing_entities:
            time.sleep(1)


class LauncherRos2GzApi(ILauncher):
    type: str
    module: str
    launch_file: str
    threads: List[Any] = []

    async def run(self, callback):
        DRI_PATH = self.get_dri_path()
        ACCELERATION_ENABLED = self.check_device(DRI_PATH)

        logging.getLogger("roslaunch").setLevel(logging.CRITICAL)

        xserver_cmd = f"/usr/bin/Xorg -quiet -noreset +extension GLX +extension RANDR +extension RENDER -logfile ./xdummy.log -config ./xorg.conf :0"
        xserver_thread = DockerThread(xserver_cmd)
        xserver_thread.start()
        self.threads.append(xserver_thread)

        if ACCELERATION_ENABLED:
            exercise_launch_cmd = f"source /.env;export VGL_DISPLAY={DRI_PATH}; vglrun ros2 launch {self.launch_file}"
        else:
            exercise_launch_cmd = f"source /.env;ros2 launch {self.launch_file}"

        exercise_launch_thread = DockerThread(exercise_launch_cmd)
        exercise_launch_thread.start()
        self.threads.append(exercise_launch_thread)

    async def terminate(self):
        LogManager.logger.info(f"Terminating world launcher")
        for thread in self.threads[:]:
            if thread.is_alive():
                thread.terminate()
                thread.join()
            self.threads.remove(thread)

    def wait_robots_spawn(self, entities):
        # Wait until robots entities has spawned
        if is_rosetta():
            wait_robots_spawn_rosetta(entities)
            return

        node = Node()
        missing_entities = entities
        while len(missing_entities) > 0:
            resp, output = node.request(
                f"/world/default/scene/info",
                Empty(),
                Empty,
                Scene,
                1000,
            )
            if resp:
                for model in output.model:
                    if model.name in missing_entities:
                        missing_entities.remove(model.name)
                        LogManager.logger.info(f"Robot ${model.name} spawned OK")
