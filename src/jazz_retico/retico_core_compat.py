"""ReTiCo core compatibility bridge.

Uses upstream ``retico_core.abstract`` directly when installed and importable
(e.g., when ``retico-core`` + ``pyaudio`` are present). Otherwise falls back to
a zero-dependency, API-compatible implementation of ReTiCo's Incremental Unit
(IU) and AbstractModule primitives so the jazz simulator and tests run in any
standard Python 3.10+ environment.
"""

from __future__ import annotations

import copy
import enum
import queue
import threading
import time
import uuid

try:  # pragma: no cover - exercised when upstream retico-core is installed
    from retico_core.abstract import (
        AbstractConsumingModule,
        AbstractModule,
        AbstractProducingModule,
        AbstractTriggerModule,
        IncrementalQueue,
        IncrementalUnit,
        UpdateMessage,
        UpdateType,
    )

    USING_UPSTREAM_RETICO = True
except Exception:
    USING_UPSTREAM_RETICO = False

    class UpdateType(enum.Enum):
        """Standard ReTiCo incremental update message types."""

        ADD = "add"
        UPDATE = "update"
        REVOKE = "revoke"
        COMMIT = "commit"

    class IncrementalQueue(queue.Queue):
        """Per-subscriber queue linking a provider module to a consumer module."""

        def __init__(self, provider, consumer, maxsize=0):
            super().__init__(maxsize=maxsize)
            self.provider = provider
            self.consumer = consumer

        def remove(self):
            self.provider.remove_right_buffer(self)
            self.consumer.remove_left_buffer(self)

    class IncrementalUnit:
        """Base Incremental Unit (IU) with same-level (previous_iu) and grounded_in provenance."""

        MAX_DEPTH = 50

        @staticmethod
        def type():
            return "Abstract IU"

        def __init__(
            self,
            creator=None,
            iuid=None,
            previous_iu=None,
            grounded_in=None,
            payload=None,
            **kwargs,
        ):
            self.creator = creator
            self.creator_id = creator.id if creator is not None else None
            self.iuid = iuid if iuid is not None else str(hash(self))
            self.previous_iu = previous_iu
            self.grounded_in = grounded_in
            self._processed_list = []
            self.payload = payload
            self.mutex = threading.Lock()

            self.committed = False
            self.revoked = False

            self.meta_data = {}
            if grounded_in is not None:
                self.meta_data = {**grounded_in.meta_data}

            self.created_at = time.time()
            self._remove_old_links()

        def _remove_old_links(self):
            depth = 0
            node = self.previous_iu
            while node is not None:
                if depth == self.MAX_DEPTH:
                    node.previous_iu = None
                    break
                node = node.previous_iu
                depth += 1

            depth = 0
            node = self.grounded_in
            while node is not None:
                if depth == self.MAX_DEPTH:
                    node.grounded_in = None
                    break
                node = node.grounded_in
                depth += 1

        def age(self) -> float:
            return time.time() - self.created_at

        def older_than(self, seconds: float) -> bool:
            return self.age() > seconds

        def set_processed(self, module):
            self._processed_list.append(module)

        def is_processed(self, module) -> bool:
            return module in self._processed_list

    class UpdateMessage:
        """Container for (IncrementalUnit, UpdateType) pairs passed between modules."""

        def __init__(self):
            self._msgs = []
            self.found_invalid_iu = None

        def __len__(self):
            return len(self._msgs)

        def __iter__(self):
            return iter(self._msgs)

        @classmethod
        def from_iu(cls, iu, update_type):
            um = cls()
            um.add_iu(iu, update_type)
            return um

        @classmethod
        def from_iu_list(cls, iu_list):
            um = cls()
            um.add_ius(iu_list)
            return um

        def add_iu(self, iu, update_type, strict_update_type=True):
            if not isinstance(iu, IncrementalUnit):
                raise TypeError(f"IU is of type {type(iu)} but should be IncrementalUnit")
            if strict_update_type and not isinstance(update_type, UpdateType):
                update_type = UpdateType(update_type)
            self._msgs.append((iu, update_type))

        def add_ius(self, iu_list, strict_update_type=True):
            for iu, ut in iu_list:
                self.add_iu(iu, ut, strict_update_type=strict_update_type)

        def incremental_units(self):
            for iu, _ in self._msgs:
                yield iu

        def update_types(self):
            for _, ut in self._msgs:
                yield ut

        def has_valid_ius(self, iu_classes) -> bool:
            if iu_classes is None:
                return False
            if not isinstance(iu_classes, (list, tuple)):
                iu_classes = [iu_classes]
            allowed = tuple(iu_classes)
            for iu in self.incremental_units():
                if not isinstance(iu, allowed):
                    self.found_invalid_iu = type(iu)
                    return False
            return True

    class AbstractModule:
        """ReTiCo-compatible incremental processing module with left/right buffers."""

        EVENT_START = "start"
        EVENT_STOP = "stop"
        EVENT_SUBSCRIBE = "subscribe"

        @staticmethod
        def name():
            raise NotImplementedError()

        @staticmethod
        def description():
            raise NotImplementedError()

        @staticmethod
        def input_ius():
            raise NotImplementedError()

        @staticmethod
        def output_iu():
            raise NotImplementedError()

        def __init__(self, queue_class=IncrementalQueue, meta_data=None, sleep_interval=0.005):
            self._left_buffers = []
            self._right_buffers = []
            self._is_running = False
            self._previous_iu = None
            self._thread = None
            self.mutex = threading.Lock()
            self.events = {}

            self.current_input = []
            self.current_output = []
            self.meta_data = dict(meta_data) if meta_data else {}

            self.queue_class = (
                queue_class if issubclass(queue_class, IncrementalQueue) else IncrementalQueue
            )
            self.iu_counter = 0
            self.id = str(uuid.uuid4())
            self._sleep_interval = sleep_interval

        def revoke(self, iu, remove_revoked=True):
            if iu in self.current_input:
                self.current_input[self.current_input.index(iu)].revoked = True
                if remove_revoked:
                    self.current_input.remove(iu)
            if iu in self.current_output:
                self.current_output[self.current_output.index(iu)].revoked = True
                if remove_revoked:
                    self.current_output.remove(iu)

        def commit(self, iu):
            if iu in self.current_input:
                self.current_input[self.current_input.index(iu)].committed = True
            if iu in self.current_output:
                self.current_output[self.current_output.index(iu)].committed = True

        def input_committed(self) -> bool:
            return all(iu.committed for iu in self.current_input)

        def add_left_buffer(self, left_buffer):
            if not left_buffer or not isinstance(left_buffer, IncrementalQueue):
                return
            if self._is_running:
                self.stop()
            self._left_buffers.append(left_buffer)

        def remove_left_buffer(self, left_buffer):
            if self._is_running:
                self.stop()
            self._left_buffers.remove(left_buffer)

        def left_buffers(self):
            return list(self._left_buffers)

        def add_right_buffer(self, right_buffer):
            if not right_buffer or not isinstance(right_buffer, IncrementalQueue):
                return
            if self._is_running:
                self.stop()
            self._right_buffers.append(right_buffer)

        def remove_right_buffer(self, right_buffer):
            if self._is_running:
                self.stop()
            self._right_buffers.remove(right_buffer)

        def right_buffers(self):
            return list(self._right_buffers)

        def append(self, update_message):
            if not update_message or len(update_message) == 0:
                return
            if not isinstance(update_message, UpdateMessage):
                raise TypeError(
                    f"Update message is of type {type(update_message)} but should be UpdateMessage"
                )
            for q in self._right_buffers:
                q.put(copy.copy(update_message))

        def subscribe(self, module, q=None):
            if not q:
                self.event_call(self.EVENT_SUBSCRIBE, {"module": module})
                q = self.queue_class(self, module)
                module.add_left_buffer(q)
            self._right_buffers.append(q)
            return q

        def remove_from_rb(self, module):
            if self._is_running:
                self.stop()
            for buf in self.right_buffers():
                if buf.consumer == module:
                    buf.remove()

        def remove_from_lb(self, module):
            if self._is_running:
                self.stop()
            for buf in self.left_buffers():
                if buf.producer == module:
                    buf.remove()

        def remove(self):
            if self._is_running:
                self.stop()
            for buf in self.left_buffers():
                buf.remove()
            for buf in self.right_buffers():
                buf.remove()

        def setup(self):
            pass

        def prepare_run(self):
            pass

        def shutdown(self):
            pass

        def process_update(self, update_message):
            raise NotImplementedError()

        def _dispatch_message(self, update_message):
            if not update_message.has_valid_ius(self.input_ius()):
                raise TypeError(
                    f"{self.name()} received invalid IU type {update_message.found_invalid_iu}"
                )
            out = self.process_update(update_message)
            if out and len(out) > 0:
                if self.output_iu() is not None and not out.has_valid_ius(self.output_iu()):
                    raise TypeError(
                        f"{self.name()} emitted invalid IU type {out.found_invalid_iu}"
                    )
                self.append(out)

        def step_once(self) -> int:
            """Deterministically drain currently queued messages from all left buffers."""
            processed = 0
            for buf in self._left_buffers:
                while not buf.empty():
                    try:
                        um = buf.get_nowait()
                    except queue.Empty:
                        break
                    with self.mutex:
                        self._dispatch_message(um)
                    processed += 1
            return processed

        def _run(self):
            self.prepare_run()
            self._is_running = True
            while self._is_running:
                processed = self.step_once()
                if processed == 0:
                    time.sleep(self._sleep_interval)
            self.shutdown()

        def run(self, run_setup=True):
            if run_setup:
                self.setup()
            for q in self.right_buffers():
                with q.mutex:
                    q.queue.clear()
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
            self.event_call(self.EVENT_START)

        def stop(self, clear_buffer=True):
            self._is_running = False
            if self._thread is not None and self._thread.is_alive():
                self._thread.join(timeout=1.0)
            if clear_buffer:
                for buf in self.right_buffers():
                    while not buf.empty():
                        try:
                            buf.get_nowait()
                        except queue.Empty:
                            break
            self.event_call(self.EVENT_STOP)

        def create_iu(self, grounded_in=None, iu_cls=None, **kwargs):
            cls = iu_cls if iu_cls is not None else self.output_iu()
            new_iu = cls(
                creator=self,
                iuid=f"{self.name()}:{self.iu_counter}",
                previous_iu=self._previous_iu,
                grounded_in=grounded_in,
                **kwargs,
            )
            self.iu_counter += 1
            self._previous_iu = new_iu
            return new_iu

        def latest_iu(self):
            return self._previous_iu

        def __repr__(self):
            return self.name()

        def event_subscribe(self, event_name, callback):
            self.events.setdefault(event_name, []).append(callback)

        def event_call(self, event_name, data=None):
            if event_name == "*":
                return
            payload = data if data is not None else {}
            for cb in self.events.get(event_name, []):
                threading.Thread(target=cb, args=(self, event_name, payload), daemon=True).start()
            for cb in self.events.get("*", []):
                threading.Thread(target=cb, args=(self, event_name, payload), daemon=True).start()

    class AbstractProducingModule(AbstractModule):
        """Module with no input IUs that generates IUs continuously or on step_once()."""

        @staticmethod
        def input_ius():
            return []

        def step_once(self) -> int:
            with self.mutex:
                out = self.process_update(None)
                if out and len(out) > 0:
                    if not out.has_valid_ius(self.output_iu()):
                        raise TypeError(
                            f"{self.name()} emitted invalid IU type {out.found_invalid_iu}"
                        )
                    self.append(out)
                    return 1
            return 0

        def _run(self):
            self.prepare_run()
            self._is_running = True
            while self._is_running:
                produced = self.step_once()
                if produced == 0:
                    time.sleep(self._sleep_interval)
            self.shutdown()

    class AbstractConsumingModule(AbstractModule):
        """Sink module that consumes IUs and produces no downstream outputs."""

        @staticmethod
        def output_iu():
            return None

        def subscribe(self, module, q=None):
            raise ValueError("Consuming Modules do not produce any output")

    class AbstractTriggerModule(AbstractProducingModule):
        """Producing module that emits only when trigger() is called."""

        def _run(self):
            self.prepare_run()
            self._is_running = True
            while self._is_running:
                time.sleep(self._sleep_interval)
            self.shutdown()

        def process_update(self, update_message):
            return None

        def trigger(self, data=None, update_type=UpdateType.ADD):
            raise NotImplementedError()
