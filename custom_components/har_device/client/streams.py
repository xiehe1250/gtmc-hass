from __future__ import annotations

import asyncio
from typing import AsyncIterator
import logging

from .http_client import HarHttpClient


async def ws_messages(client: HarHttpClient) -> AsyncIterator[str]:
    ws = await client.ws_connect()
    logger = logging.getLogger(__name__)
    try:
        async for msg in ws:
            if msg.type == 1:
                yield msg.data
            elif msg.type == 257:
                break
            else:
                logger.debug("ws other message type: %s", msg.type)
    finally:
        await ws.close()
