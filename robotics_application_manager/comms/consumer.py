"""
WebSocket consumer module for the Robotics Application Manager (RAM).

Handles client connections, message processing, and communication with manager queue.
"""

import json
import logging
from queue import Queue
from uuid import uuid4
from datetime import datetime

from .consumer_message import (
    ManagerConsumerMessageException,
    ManagerConsumerMessage,
)
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosedOK
import asyncio
import ssl
import os
import pathlib


class ManagerConsumer:
    """
    Websocket server consumer for new Robotics Application Manager aka: RAM.

    Supports single client connection to RAM
    TODO: Better handling of single client connections, closing and redirecting
    """

    def __init__(self, host, port, process_callback):
        """
        Initialize the ManagerConsumer with host, port, and manager_queue.

        Args:
            host (str): The host address for the WebSocket server.
            port (int): The port number for the WebSocket server.
            manager_queue (Queue): The queue for communication with the manager.
        """
        self.host = host
        self.port = port
        self.client = None
        self.process_callback = process_callback
        self.server_task = None

        self.ssl_context = None
        # if os.path.exists("/etc/certs/cert.pem"):
        #     self.ssl_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        #     self.ssl_context.load_cert_chain(
        #         certfile="/etc/certs/cert.pem",
        #         keyfile="/etc/certs/privkey.pem",
        #     )

        # Configurar el logger de websocket_server para salida a consola
        self.ws_logger = logging.getLogger("commsmanager.websocket")
        self.ws_logger.propagate = False
        self.ws_logger.setLevel(logging.INFO)
        self.ws_logger.handlers.clear()
        ws_formatter = logging.Formatter(
            "%(asctime)s [%(threadName)-12.12s] [%(levelname)-5.5s] "
            "(%(name)s)  %(message)s",
            "%H:%M:%S",
        )
        ws_console_handler = logging.StreamHandler()
        ws_console_handler.setFormatter(ws_formatter)
        self.ws_logger.addHandler(ws_console_handler)

    # Use the __await__ method to make the class awaitable
    def __await__(self):
        # Call ls the constructor and returns the instance
        return self.create().__await__()

    # A method that creates an instance of the class asynchronously
    async def create(self):
        if self.ssl_context is None:
            self.server = await serve(
                self.manage_conection,
                self.host,
                self.port,
                start_serving=False,
                max_size=None,
                logger=self.ws_logger,
            )
        else:
            self.server = await serve(
                self.manage_conection,
                self.host,
                self.port,
                start_serving=False,
                max_size=None,
                ssl=self.ssl_context,
                logger=self.ws_logger,
            )
        return self

    async def manage_conection(self, websocket):
        if self.client is not None:
            self.ws_logger.info("Client is already connected")
            await websocket.close()
            return

        try:
            self.client = websocket  # Register client
            self.ws_logger.info(f"Client connected: {self.client}")

            await self.process_msg(self.client)
        except Exception as e:
            pass
        finally:
            self.ws_logger.info(f"Client disconnected")
            self.client = None
            await self.process_callback(
                ManagerConsumerMessage(**{"id": str(uuid4()), "command": "disconnect"})
            )

    async def process_msg(self, websocket):
        async for raw_msg in websocket:
            msg_id = str(uuid4())
            try:
                json_msg = json.loads(raw_msg)
                msg_id = json_msg.get("id", msg_id)  # Set the id to the client msg
                await self.process_callback(ManagerConsumerMessage(**json_msg))
            except Exception as e:
                ex = ManagerConsumerMessageException(id=msg_id, message=str(e))
                await self.send_message(ex)
                self.ws_logger.error(e, exc_info=True)

    async def send_message(self, message_data, command=None):
        """
        Send a message to the connected client.

        Args:
            message_data: The message data to send, can be a ManagerConsumerMessage,
                ManagerConsumerMessageException, or other data.
            command (str, optional): The command associated with the message,
                used if message_data is not a ManagerConsumerMessage.
        """
        if self.client is not None and self.server is not None:
            if isinstance(message_data, ManagerConsumerMessage):
                message = message_data
            elif isinstance(message_data, ManagerConsumerMessageException):
                message = message_data.consumer_message()
            else:
                message = ManagerConsumerMessage(
                    id=str(uuid4()), command=command, data=message_data
                )

            await self.client.send(str(message))

    async def start(self):
        """Start the WebSocket server in a separate thread."""
        await self.server.start_serving()

    async def stop(self):
        """Stop the WebSocket server gracefully."""
        self.server.close()
        await self.server.wait_closed()
