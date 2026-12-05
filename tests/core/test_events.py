import asyncio

from jammyvoice.core.events import Event, EventBus


async def test_all_subscribers_get_event():
    bus = EventBus()
    a, b = bus.subscribe(), bus.subscribe()
    bus.publish(Event("state", None, {"state": "idle"}))
    assert (await a.get()).data == {"state": "idle"}
    assert (await b.get()).type == "state"


async def test_full_queue_drops_oldest_without_blocking():
    bus = EventBus(maxsize=3)
    q = bus.subscribe()
    for i in range(5):
        bus.publish(Event("n", None, {"i": i}))
    got = [q.get_nowait().data["i"] for _ in range(q.qsize())]
    assert got == [2, 3, 4]


async def test_publish_threadsafe_from_other_thread():
    bus = EventBus()
    q = bus.subscribe()
    loop = asyncio.get_running_loop()
    bus.bind(loop)
    await loop.run_in_executor(None, bus.publish_threadsafe, Event("x", "t1", {}))
    ev = await asyncio.wait_for(q.get(), 1)
    assert ev.turn_id == "t1"


async def test_unsubscribe_stops_delivery():
    bus = EventBus()
    q = bus.subscribe()
    bus.unsubscribe(q)
    bus.publish(Event("x", None, {}))
    assert q.empty()


def test_event_has_timestamp():
    assert Event("x", None, {}).ts > 0
