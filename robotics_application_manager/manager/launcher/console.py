from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosedOK
import json
import asyncio
import asyncssh
import subprocess
import urllib.parse
import argparse


class Console:
    internal_port: int
    external_port: int

    def __init__(self, internal_port, external_port):
        self.internal_port = internal_port
        self.external_port = external_port
        self.client = None
        self.task_group = None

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
                        return

                async def ssh_to_ws():
                    while True:
                        data = await process.stdout.read(4096)
                        if not data:
                            return
                        await ws.send(data)

                async with asyncio.TaskGroup() as tg:
                    self.task_group = tg
                    tg.create_task(ws_to_ssh())
                    tg.create_task(ssh_to_ws())

    async def run(self):
        server = await serve(self.manage_conection, "127.0.0.1", self.external_port)
        await server.serve_forever()

    async def manage_conection(self, websocket):
        print(f"Client connecting: {self.client}", flush=True)
        if self.client is not None:
            await websocket.close()
            return

        try:
            print(f"Client connected: {self.client}", flush=True)
            self.client = websocket  # Register client
            params = urllib.parse.parse_qs(
                urllib.parse.urlsplit(websocket.request.path).query
            )
            init_cols = int((params.get("cols") or ["80"])[0] or "80")
            init_rows = int((params.get("rows") or ["24"])[0] or "24")
            user = "root"
            await self.ssh_shell(
                websocket, user, self.internal_port, "jderobot", init_cols, init_rows
            )
        except ConnectionClosedOK as e:
            pass
        finally:
            self.client = None


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("internal_port", type=str, help="Internal SSH port")
    parser.add_argument("external_port", type=str, help="External websocket port")
    args = parser.parse_args()

    console = Console(args.internal_port, args.external_port)
    asyncio.run(console.run())
