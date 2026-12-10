"""Bounded per-client queues: a slow dashboard cannot delay sensor processing."""

import asyncio
from dataclasses import dataclass, field

from fastapi import WebSocket


@dataclass(eq=False)
class Client:
    socket: WebSocket
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(maxsize=64))


class WebSocketManager:
    def __init__(self):
        self.clients: set[Client] = set()

    def subscribe(self, socket, initial_snapshot):
        client = Client(socket)
        client.queue.put_nowait(initial_snapshot)
        self.clients.add(client)
        return client

    def remove(self, client):
        self.clients.discard(client)

    def broadcast(self, message):
        for client in list(self.clients):
            try:
                client.queue.put_nowait(message)
            except asyncio.QueueFull:
                # Never silently lose an alarm. Force reconnect + fresh snapshot.
                self.clients.discard(client)
                while not client.queue.empty():
                    client.queue.get_nowait()
                client.queue.put_nowait(None)

    async def writer(self, client):
        while True:
            message = await client.queue.get()
            if message is None:
                await client.socket.close(
                    code=1013, reason="Reconnect for current snapshot"
                )
                return
            await asyncio.wait_for(client.socket.send_json(message), timeout=5)

    async def close(self):
        for client in list(self.clients):
            try:
                await asyncio.wait_for(client.socket.close(code=1001), timeout=1)
            except Exception:
                pass
        self.clients.clear()
