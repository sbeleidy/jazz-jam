import time
import unittest

from jazz_retico.retico_core_compat import (
    AbstractConsumingModule,
    AbstractModule,
    AbstractProducingModule,
    IncrementalUnit,
    UpdateMessage,
    UpdateType,
)


class _DummyIU(IncrementalUnit):
    @staticmethod
    def type():
        return "Dummy IU"

    def __init__(self, creator=None, iuid=None, previous_iu=None, grounded_in=None, payload=None, **kwargs):
        super().__init__(
            creator=creator,
            iuid=iuid,
            previous_iu=previous_iu,
            grounded_in=grounded_in,
            payload=payload,
            **kwargs,
        )


class _Producer(AbstractProducingModule):
    @staticmethod
    def name():
        return "Producer"

    @staticmethod
    def description():
        return "Produces dummy IUs"

    @staticmethod
    def output_iu():
        return _DummyIU

    def __init__(self, items):
        super().__init__()
        self._items = list(items)

    def process_update(self, update_message):
        if not self._items:
            time.sleep(0.01)
            return None
        val = self._items.pop(0)
        iu = self.create_iu()
        iu.payload = val
        return UpdateMessage.from_iu(iu, UpdateType.ADD)


class _Doubler(AbstractModule):
    @staticmethod
    def name():
        return "Doubler"

    @staticmethod
    def description():
        return "Doubles payloads and tracks grounded_in"

    @staticmethod
    def input_ius():
        return [_DummyIU]

    @staticmethod
    def output_iu():
        return _DummyIU

    def process_update(self, update_message):
        out = UpdateMessage()
        for iu, ut in update_message:
            if ut == UpdateType.ADD:
                new_iu = self.create_iu(grounded_in=iu)
                new_iu.payload = iu.payload * 2
                self.current_output.append(new_iu)
                out.add_iu(new_iu, UpdateType.ADD)
            elif ut == UpdateType.REVOKE:
                self.revoke(iu)
        return out if len(out) > 0 else None


class _Sink(AbstractConsumingModule):
    @staticmethod
    def name():
        return "Sink"

    @staticmethod
    def description():
        return "Collects IUs"

    @staticmethod
    def input_ius():
        return [_DummyIU]

    def __init__(self):
        super().__init__()
        self.received = []

    def process_update(self, update_message):
        for iu, ut in update_message:
            self.received.append((iu, ut))


class TestReticoCompat(unittest.TestCase):
    def test_update_message_validation_and_iteration(self):
        prod = _Producer([])
        iu = prod.create_iu()
        iu.payload = 7
        um = UpdateMessage.from_iu(iu, UpdateType.ADD)
        self.assertEqual(len(um), 1)
        self.assertTrue(um.has_valid_ius([_DummyIU]))
        items = list(um)
        self.assertEqual(items, [(iu, UpdateType.ADD)])

    def test_threaded_pipeline_preserves_grounded_in_and_previous_iu(self):
        prod = _Producer([1, 2, 3])
        doubler = _Doubler()
        sink = _Sink()

        prod.subscribe(doubler)
        doubler.subscribe(sink)

        sink.run()
        doubler.run()
        prod.run()
        deadline = time.time() + 1.0
        while len(sink.received) < 3 and time.time() < deadline:
            time.sleep(0.01)
        prod.stop()
        doubler.stop()
        sink.stop()

        self.assertEqual([iu.payload for iu, _ in sink.received], [2, 4, 6])
        first_iu, second_iu = sink.received[0][0], sink.received[1][0]
        self.assertIs(second_iu.previous_iu, first_iu)
        self.assertIsNotNone(first_iu.grounded_in)
        self.assertEqual(first_iu.grounded_in.payload, 1)

    def test_revoke_and_commit_flags(self):
        doubler = _Doubler()
        iu = doubler.create_iu()
        doubler.current_output.append(iu)
        doubler.commit(iu)
        self.assertTrue(iu.committed)
        doubler.revoke(iu)
        self.assertTrue(iu.revoked)
        self.assertNotIn(iu, doubler.current_output)


if __name__ == "__main__":
    unittest.main()
