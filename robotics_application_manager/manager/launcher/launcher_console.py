import os
import json
import subprocess
from typing import List, Any
from .launcher_interface import ILauncher
from robotics_application_manager import LogManager
from robotics_application_manager.manager.docker_thread import DockerThread


class LauncherConsole(ILauncher):
    internal_port: int
    external_port: int
    running: bool = False
    threads: List[Any] = []
    acceptsMsgs: bool = False

    async def run(self, config_file, callback):
        LogManager.logger.info(f"Console started")

        console = os.path.join(os.path.dirname(__file__), "console.py")
        cmd = f"python3 {console} {self.internal_port} {self.external_port}"

        gzclient_thread = DockerThread(cmd)
        gzclient_thread.start()
        self.threads.append(gzclient_thread)

        self.running = True

    def pause(self):
        pass

    def unpause(self):
        pass

    def reset(self, robot_entities=[]):
        pass

    def is_running(self):
        return self.running

    async def terminate(self):
        LogManager.logger.info(f"Start terminating console")
        for thread in self.threads[:]:
            thread.terminate()
            thread.join()
            self.threads.remove(thread)
        self.running = False
        LogManager.logger.info(f"Terminating console")

    def died(self):
        pass

    async def from_config(cls, config):
        obj = await cls(**config)
        return obj
