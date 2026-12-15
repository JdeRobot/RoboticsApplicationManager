from .launcher_interface import ILauncher
from robotics_application_manager import LogManager
from typing import List, Any
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosedOK
from robotics_application_manager import LogManager
import json
import asyncio
import asyncssh
import subprocess
import urllib.parse


class LauncherConsole:
    internal_port: int
    external_port: int
    running: bool = False
    acceptsMsgs: bool = False

    def __init__(self, type, module, internal_port, external_port):
        self.internal_port = internal_port
        self.external_port = external_port
        self.client = None
        self.task_group = None

    def __await__(self):
        return self.create().__await__()

    async def create(self):
        self.server = await serve(
            self.manage_conection, "127.0.0.1", self.external_port, start_serving=False
        )
        return self

    async def ssh_shell(
        self,
        ws,
        user: str,
        port: int,
        passwd: str,
        init_cols: int = 80,
        init_rows: int = 24,
        workspace: str = "/",
    ):
        subprocess.run(["/usr/sbin/sshd"])
        async with asyncssh.connect(
            "localhost", port=port, username=user, password=passwd, known_hosts=None
        ) as conn:
            async with conn.create_process(
                term_type="xterm-color",
                term_size=(init_cols, init_rows),
                stderr=asyncssh.STDOUT,
            ) as process:

                async def ws_to_ssh():
                    try:
                        async for raw in ws:
                            if type(raw) == str:
                                process.stdin.write(raw)
                                await process.stdin.drain()
                            elif type(raw) == bytes:
                                data = raw
                                msg = json.loads(data.decode("utf-8"))
                                if "resize" in msg:
                                    cols = int(msg["resize"].get("cols", init_cols))
                                    rows = int(msg["resize"].get("rows", init_rows))
                                    process.change_terminal_size(cols, rows)
                    except:
                        # raise UserWarning("ws-to-ssh ws disconnect")
                        return

                async def ssh_to_ws():
                    while True:
                        data = await process.stdout.read(4096)
                        if not data:
                            # raise UserWarning("ssh-to-ws process close")
                            return
                        await ws.send(data)

                async with asyncio.TaskGroup() as tg:
                    self.task_group = tg
                    tg.create_task(ws_to_ssh())
                    tg.create_task(ssh_to_ws())

    async def run(self, config_file, callback):
        LogManager.logger.info(f"Console started")
        await self.server.start_serving()
        self.running = True

    async def manage_conection(self, websocket):
        if self.client is not None:
            await websocket.close()
            return

        try:
            self.client = websocket  # Register client
            LogManager.logger.info(f"Client connected: {self.client}")
            params = urllib.parse.parse_qs(
                urllib.parse.urlsplit(websocket.request.path).query
            )
            init_cols = int(params.get("cols")[0] or "80")
            init_rows = int(params.get("rows")[0] or "24")
            user = "root"
            await self.ssh_shell(
                websocket, user, self.internal_port, "jderobot", init_cols, init_rows
            )
        except ConnectionClosedOK as e:
            pass
        finally:
            LogManager.logger.info("Console: Connection with client closed")
            self.client = None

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
        if self.task_group is not None:
            self.task_group._abort()
        self.server.close()
        await self.server.wait_closed()
        self.running = False
        subprocess.call(
            "pkill -9 ssh-agent",
            shell=True,
            stdout=subprocess.PIPE,
            bufsize=1024,
            universal_newlines=True,
        )
        LogManager.logger.info(f"Terminating console")

    def died(self):
        pass

    async def from_config(cls, config):
        obj = await cls(**config)
        return obj
