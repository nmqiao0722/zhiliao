"""Characterize v0.10 storage semantics with invented data. No transport or worker."""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Backend/Runtime/src"))
from zhiliao_local_store import CardStore, peer_id


def probe(root):
    clock = [100.0]
    store = CardStore(root, clock=lambda: clock[0])

    def add(n, text="fixture"):
        msg = SimpleNamespace(talker=f"fixture-{n}", message_id=str(n),
                              text=text, chat_name="synthetic")
        return store.add("fake", msg, ["dummy"])

    first, held = add(0), add(1)
    store.decide(dict(id=held, revision=1, action="hold"), running=True)
    clock[0] += 2.99
    assert not store.take_actions()
    clock[0] = 103
    actions = store.take_actions()
    assert [(a["id"], a["state"]) for a in actions] == [(first, "submitting")]
    assert not store.take_actions()
    assert store.find("fake", ("fixture-1", "1"))["state"] == "editing"
    print("timeout=one claim at 3s, held=editing, no transport")

    def seed(n):
        item = add(n)
        store.decide(dict(id=item, revision=1, action="cancel"), running=True)
        store.feedback(dict(id=item, revision=2, approved=True, tag="good",
                            scope="peer", rewrite=[f"sample-{n}"]))
        return item

    oldest = seed(2)
    for n in range(3, 203):
        seed(n)
    snap = store.snapshot()
    assert len(snap["feedback"]) == 200
    assert oldest not in {f["id"] for f in snap["feedback"]}
    peer = peer_id("fake", "fixture-2")
    assert store.examples(peer) == [["sample-2"]]
    assert store.examples(peer_id("fake", "other")) == []
    print("201 feedback rows: oldest absent from snapshot, still retrieved for source peer")
    store.remove_feedback(oldest)
    assert not store.examples(peer)
    assert store.find("fake", ("fixture-2", "2"))["incoming"] == "fixture"
    print("withdrawal removes example, source card retained")

    large = CardStore(root / "size", clock=lambda: clock[0])
    store = large
    for n in range(60):
        add(n, "测" * 12000)
    data = large.snapshot()
    assert len(data["items"]) == 60
    size = len(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode())
    client = (ROOT / "Sources/Core/LocalWeChatClient.swift").read_text()
    assert "lineLimit = 2_000_000" in client and size > 2_000_000
    print(f"synthetic snapshot={size} bytes before envelope, IPC cap=2000000")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O for assertions")
    with TemporaryDirectory() as temp:
        probe(Path(temp).resolve() / "isolated")
