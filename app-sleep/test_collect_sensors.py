"""Host-side tests for the sensorfwd frame parser and timestamp mapping."""

import struct

import collect_sensors as cs


def frame(*records):
    return struct.pack("<I", len(records)) + b"".join(cs.XYZ_RECORD.pack(*r) for r in records)


def test_record_size_matches_sensorfwd():
    # Measured on the watch: 28-byte frame for one sample.
    assert len(frame((1, 0.0, 0.0, 0.0))) == 28


def test_single_and_batched_frames():
    parser = cs.FrameParser()
    out = parser.feed(frame((10, 1.0, 2.0, 3.0)) + frame((20, 4.0, 5.0, 6.0), (30, 7.0, 8.0, 9.0)))
    assert [r[0] for r in out] == [10, 20, 30]
    assert out[2][1:] == (7.0, 8.0, 9.0)


def test_frame_split_across_reads():
    data = frame((10, 1.0, 2.0, 3.0), (20, 4.0, 5.0, 6.0))
    parser = cs.FrameParser()
    assert parser.feed(data[:3]) == []
    assert parser.feed(data[3:17]) == []
    assert [r[0] for r in parser.feed(data[17:])] == [10, 20]
    assert parser.buffer == b""


def test_real_watch_bytes():
    raw = bytes.fromhex("0100000020b70a5600000000506d7444508d5dc22db2d7424ce18200")
    ((ts, x, _y, _z),) = cs.FrameParser().feed(raw)
    assert ts == 0x560AB720
    assert round(x, 1) == 977.7


def test_sample_wall_time_goes_back_by_boottime_delay():
    # sample stamped 2.5 s (boottime) before "now"
    assert cs.sample_wall_time(97_500_000, 1000.0, 100.0) == 997.5


def test_real_watch_heart_rate_bytes():
    raw = bytes.fromhex("01000000f4988b6f00000000010000005e000000")
    ((ts, status, bpm),) = cs.FrameParser(cs.HEART_RATE_RECORD).feed(raw)
    assert (ts, status, bpm) == (0x6F8B98F4, 1, 94)


def test_status_counts_and_publishes(tmp_path, monkeypatch):
    path = tmp_path / "status"
    status = cs.Status(str(path))
    monkeypatch.setattr(cs, "STATUS", status)
    for _ in range(3):
        cs.write_event(_Sink(), "movement", {"accelerometer": {}})
    cs.write_event(_Sink(), "heart_rate", {"heart_rate": {"bpm": None}})
    cs.write_event(_Sink(), "heart_rate", {"heart_rate": {"bpm": 57}})
    status.publish(now=100.0)
    lines = path.read_text().splitlines()
    assert lines[0].split()[0] == "running"
    assert lines[1:] == ["movement 3", "heart_rate 1 57"]
    # Rate-limited while running, but a stop is always written.
    cs.write_event(_Sink(), "movement", {"accelerometer": {}})
    status.publish(now=110.0)
    assert path.read_text().splitlines()[1] == "movement 3"
    status.publish("stopped", "user", now=111.0)
    lines = path.read_text().splitlines()
    assert lines[0].split()[0] == "stopped" and lines[0].split()[3] == "user"
    assert lines[1] == "movement 4"


def test_status_without_a_path_writes_nothing(tmp_path):
    cs.Status("").publish("stopped", "user")
    assert list(tmp_path.iterdir()) == []


class _Sink:
    def write(self, text):
        pass


def test_hal_movement_is_in_sensorfwd_milli_g(tmp_path):
    out = tmp_path / "night.jsonl"
    with open(out, "w") as output:
        assert cs.write_hal_movement(output, "a 5000000000 0 0 9.80665".split())
        assert not cs.write_hal_movement(output, "tick 5000000000".split())
    event = __import__("json").loads(out.read_text())
    assert event["accelerometer"]["sensor_timestamp"] == 5000000
    assert abs(event["accelerometer"]["z"] - 1000.0) < 0.01


def test_hal_heart_rate_drops_warmup_and_takes_the_median(tmp_path, monkeypatch):
    sent = []
    clock = [100.0]
    monkeypatch.setattr(cs, "boottime", lambda: clock[0])
    hr = cs.HalHeartRate(300.0, sent.append)
    out = tmp_path / "night.jsonl"
    with open(out, "w") as output:
        hr.step(output, 100.0)
        assert sent == ["hr 1"]
        first = 101_000_000_000
        for second, bpm in enumerate([120] * 10 + [60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75]):
            hr.receive(output, first + second * 1_000_000_000, bpm, 0)
    assert sent == ["hr 1", "hr 0"]
    event = __import__("json").loads(out.read_text())
    assert event["heart_rate"]["bpm"] == 68 and event["heart_rate"]["samples"] == 16
    assert hr.next_start == 400.0


def test_hal_heart_rate_without_a_reading_writes_null(tmp_path, monkeypatch):
    monkeypatch.setattr(cs, "boottime", lambda: 0.0)
    sent = []
    hr = cs.HalHeartRate(300.0, sent.append)
    out = tmp_path / "night.jsonl"
    with open(out, "w") as output:
        hr.step(output, 0.0)
        hr.step(output, cs.HEART_RATE_WINDOW + 1)
    assert sent == ["hr 1", "hr 0"]
    assert __import__("json").loads(out.read_text())["heart_rate"]["bpm"] is None


def test_hal_continuous_heart_rate_records_every_reading_and_restarts(tmp_path, monkeypatch):
    sent = []
    clock = [100.0]
    monkeypatch.setattr(cs, "boottime", lambda: clock[0])
    hr = cs.HalHeartRate(0.0, sent.append)
    out = tmp_path / "night.jsonl"
    with open(out, "w") as output:
        hr.step(output, 100.0)
        for second in range(200):
            clock[0] = 101.0 + second
            hr.receive(output, int(clock[0] * 1e9), 60, 0)
            hr.step(output, clock[0])
        assert sent == ["hr 1"]          # stays on past HEART_RATE_WINDOW
        clock[0] += cs.HEART_RATE_WINDOW + 1
        hr.step(output, clock[0])        # silent: off
        hr.step(output, clock[0])        # and on again
    assert sent == ["hr 1", "hr 0", "hr 1"]
    events = [__import__("json").loads(line)["heart_rate"] for line in out.read_text().splitlines()]
    assert [e["samples"] for e in events] == [1] * 190 + [0]


def charger(tmp_path, monkeypatch, text):
    path = tmp_path / "present"
    path.write_text(text)
    monkeypatch.setattr(cs, "CHARGER_PRESENT", str(path))
    return path


def test_charger_stops_a_night_put_on_the_charger(tmp_path, monkeypatch):
    path = charger(tmp_path, monkeypatch, "0\n")
    watch = cs.ChargerWatch()
    assert not watch.stop(0.0)
    path.write_text("1\n")
    assert not watch.stop(100.0)
    assert not watch.stop(100.0 + cs.CHARGER_CONFIRM - 1)
    assert watch.stop(100.0 + cs.CHARGER_CONFIRM + cs.CHARGER_CHECK_EVERY)


def test_charger_brief_contact_does_not_stop(tmp_path, monkeypatch):
    path = charger(tmp_path, monkeypatch, "0")
    watch = cs.ChargerWatch()
    watch.stop(0.0)
    for start in (100.0, 200.0):
        path.write_text("1")
        assert not watch.stop(start)
        path.write_text("0")
        assert not watch.stop(start + cs.CHARGER_CHECK_EVERY)


def test_recording_started_on_the_charger_goes_on_until_it_was_off_once(tmp_path, monkeypatch):
    path = charger(tmp_path, monkeypatch, "1")
    watch = cs.ChargerWatch()
    assert not any(watch.stop(t) for t in range(0, 3600, 20))
    path.write_text("0")
    assert not watch.stop(4000.0)
    path.write_text("1")
    assert not watch.stop(5000.0)
    assert watch.stop(5000.0 + cs.CHARGER_CONFIRM)


def test_charger_unreadable_never_stops(tmp_path, monkeypatch):
    monkeypatch.setattr(cs, "CHARGER_PRESENT", str(tmp_path / "missing"))
    watch = cs.ChargerWatch()
    assert not any(watch.stop(t) for t in range(0, 3600, 20))
