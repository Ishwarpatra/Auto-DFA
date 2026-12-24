"""Slow work: off the event loop, time limited, bounded."""
import asyncio
import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from fastapi import HTTPException
from starlette.responses import Response

logger = logging.getLogger(__name__)


class WorkPool:
    """
    Run blocking work on a few threads.

    A request waits at most `timeout` seconds, queueing included. A thread cannot
    be stopped: work that has started keeps running (and keeps its place in
    `max_pending`) after its request got a 504. Work still queued is dropped.
    Once `max_pending` jobs are running or queued, further ones are refused.
    """

    def __init__(self, workers: int, max_pending: int, timeout: float):
        self.timeout = timeout
        self._executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="api-work")
        self._slots = threading.BoundedSemaphore(max_pending)

    async def run(self, func, *args):
        if not self._slots.acquire(blocking=False):
            raise HTTPException(
                status_code=503,
                detail={
                    "error": "The server is busy.",
                    "error_type": "ServerBusy",
                    "hint": "Try again in a few seconds."
                },
                headers={"Retry-After": "5"}
            )
        future = self._executor.submit(func, *args)
        future.add_done_callback(lambda _: self._slots.release())
        try:
            return await asyncio.wait_for(asyncio.wrap_future(future), self.timeout)
        except asyncio.TimeoutError:
            logger.warning(f"[API] {func.__name__} exceeded {self.timeout}s")

            def log_late_failure(job):
                if not job.cancelled() and job.exception() is not None:
                    logger.error(
                        f"[API] {func.__name__} failed after its request timed out",
                        exc_info=job.exception()
                    )

            future.add_done_callback(log_late_failure)
            raise HTTPException(
                status_code=504,
                detail={
                    "error": "The request took too long to process.",
                    "error_type": "Timeout",
                    "hint": "Try a simpler request."
                }
            )


# Room in the queue for a whole class (70 to 80) pressing the button together.
compute_pool = WorkPool(workers=4, max_pending=200, timeout=10)
# Image reading waits on an outside AI service, so it gets its own threads.
# The time limit stays under nginx's default 60s proxy_read_timeout.
vision_pool = WorkPool(workers=2, max_pending=6, timeout=55)


# Returning a dict or model would make FastAPI serialise it on the event loop, so
# every worker returns the finished bytes.
def json_bytes(data: Any) -> bytes:
    return json.dumps(
        data, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode("utf-8")


def json_response(body: bytes) -> Response:
    return Response(content=body, media_type="application/json")
