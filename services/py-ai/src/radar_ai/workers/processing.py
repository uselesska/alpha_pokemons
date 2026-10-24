"""Trusted local ML adapter executed in a killable child process, never a silent baseline."""

import importlib
import inspect
import multiprocessing
import re
import time
from dataclasses import dataclass
from threading import Event
from typing import Any

from .contracts import ProcessingResult, RecommendationInput


class ProcessingFailure(Exception):
    def __init__(self, code: str, *, retryable: bool = False):
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,99}", code):
            code, retryable = "processor_error", False
        super().__init__(code)
        self.code, self.retryable = code, retryable


class WorkerStopping(Exception):
    pass


@dataclass
class ProcessorContext:
    deadline: float
    cancelled: Any

    @property
    def remaining_seconds(self):
        return max(0.0, self.deadline - time.monotonic())


def load_processor(spec: str):
    if not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*:[A-Za-z_]\w*", spec):
        raise ValueError("ML_PROCESSOR must be a local module:function")
    module, name = spec.split(":")
    processor = getattr(importlib.import_module(module), name)
    if not callable(processor) or inspect.iscoroutinefunction(processor):
        raise TypeError("ML_PROCESSOR must be a synchronous callable")
    inspect.signature(processor).bind({}, None)
    return processor


def _child(spec, payload, deadline, cancelled, pipe):
    try:
        processor = load_processor(spec)
        result = processor(payload, ProcessorContext(deadline, cancelled))
        checked = ProcessingResult.model_validate(result)
        pipe.send({"result": checked.model_dump(mode="json")})
    except ProcessingFailure as error:
        pipe.send({"error": error.code, "retryable": error.retryable})
    except Exception:  # noqa: BLE001 -- isolate arbitrary processor failures without leaking provider text
        # Never return provider errors, input text, passwords or tracebacks to logs/DB.
        pipe.send({"error": "processor_error", "retryable": False})
    finally:
        pipe.close()


def process_job(job: RecommendationInput, *, spec: str, timeout: float, heartbeat_seconds: float, renew, stop: Event):
    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe(duplex=False)
    cancelled = ctx.Event()
    deadline = time.monotonic() + timeout
    process = ctx.Process(
        target=_child, args=(spec, job.model_dump(mode="json", exclude_unset=True), deadline, cancelled, child)
    )
    started = False
    try:
        process.start()
        started = True
        child.close()
        next_heartbeat = time.monotonic() + heartbeat_seconds
        while True:
            if stop.is_set():
                raise WorkerStopping()
            now = time.monotonic()
            if now >= deadline:
                raise ProcessingFailure("processor_timeout", retryable=True)
            if now >= next_heartbeat:
                renew()
                next_heartbeat = time.monotonic() + heartbeat_seconds
            if parent.poll(min(0.2, max(0, deadline - now))):
                try:
                    message = parent.recv()
                except EOFError:
                    raise ProcessingFailure("processor_crashed", retryable=True) from None
                if "error" in message:
                    raise ProcessingFailure(message["error"], retryable=message["retryable"])
                try:
                    return ProcessingResult.model_validate(message["result"]).validate_for(job)
                except (ValueError, KeyError, TypeError):
                    raise ProcessingFailure("invalid_result") from None
            if not process.is_alive() and not parent.poll():
                raise ProcessingFailure("processor_crashed", retryable=True)
    finally:
        cancelled.set()
        if started:
            process.join(timeout=0.3)
            if process.is_alive():
                process.terminate()
                process.join(timeout=1)
            if process.is_alive():
                process.kill()
                process.join(timeout=1)
            process.close()
        parent.close()
        child.close()
