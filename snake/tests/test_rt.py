import io
import json

from lcd import rt


def test_frames_round_trip_at_every_length():
    for n in (0, 5, 125, 126, 300, 70000):
        text = "x" * n
        frame = rt.encode_frame(text, mask=b"\x01\x02\x03\x04")
        fin, op, data = rt.decode_frame(io.BytesIO(frame).read)
        assert (fin, op, data.decode()) == (True, 1, text)


def test_messages_follow_the_realtime_protocol():
    join = rt.join_message("snake-m1")
    assert join["topic"] == "realtime:snake-m1" and join["event"] == "phx_join"
    assert join["payload"]["config"]["broadcast"]["self"] is False
    out = rt.broadcast_message("snake-m1", "turn", {"seat": "2", "dir": [0, 1]}, 7)
    assert out["payload"] == {"type": "broadcast", "event": "turn", "payload": {"seat": "2", "dir": [0, 1]}}
    assert json.loads(json.dumps(out)) == out


def test_reading_replies_and_broadcasts():
    assert rt.read_message({"event": "phx_reply", "ref": "1", "payload": {"status": "ok"}}) == ("joined", None)
    assert rt.read_message({"event": "phx_reply", "ref": "1", "payload": {"status": "error"}}) == ("refused", None)
    msg = {"event": "broadcast", "payload": {"type": "broadcast", "event": "state", "payload": {"t": 3}}}
    assert rt.read_message(msg) == ("state", {"t": 3})
    assert rt.read_message({"event": "phx_reply", "ref": "hb", "payload": {}}) is None
