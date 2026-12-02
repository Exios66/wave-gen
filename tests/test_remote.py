"""Remote rendering: sharding, the cost guard and resumable frame folders, with a fake GPU backend.
No test here ever calls Modal."""
import pytest

from wavegen import config, remote
from wavegen.frames import StaleFramesError

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 16


class FakeBackend:
    def __init__(self):
        self.calls = []

    def __call__(self, cfg, frames):
        self.calls.append(list(frames))
        return {f: PNG for f in frames}


@pytest.fixture
def fake_backend():
    return FakeBackend()


def _short(preset="poolrooms"):
    return config.load(preset, ["render.seconds=0.1"])          # 3 frames at 30 fps


def test_shards_are_contiguous_and_never_empty():
    assert remote.shard([1, 2, 3, 4, 5], 2) == [[1, 2, 3], [4, 5]]
    assert remote.shard([1, 2], 8) == [[1], [2]]
    assert remote.shard([], 4) == []


def test_the_estimate_grows_with_pixels_samples_and_frames():
    cfg = config.load("poolrooms")
    one = remote.estimate_gpu_minutes(1, cfg)
    assert 0.1 < one < 1.0                                       # ~20 s for a 1080p, 96-sample frame
    assert remote.estimate_gpu_minutes(10, cfg) == pytest.approx(10 * one)
    half = config.load("poolrooms", ["render.percentage=50"])
    assert remote.estimate_gpu_minutes(1, half) == pytest.approx(one / 4)


def test_remote_render_writes_every_requested_frame(tmp_path, fake_backend):
    paths = remote.render_frames_remote(tmp_path, _short(), None, fake_backend, shards=2, confirmed=True)
    assert [p.name for p in paths] == ["frame_00001.png", "frame_00002.png", "frame_00003.png"]
    assert all(p.read_bytes() == PNG for p in paths)
    assert fake_backend.calls == [[1, 2], [3]]
    assert not list(tmp_path.glob(".part_*"))


def test_remote_render_skips_frames_already_rendered(tmp_path, fake_backend):
    remote.render_frames_remote(tmp_path, _short(), [1, 2], fake_backend, confirmed=True)
    remote.render_frames_remote(tmp_path, _short(), [1, 2, 3], fake_backend, confirmed=True)
    assert fake_backend.calls == [[1, 2], [3]]


def test_a_job_over_budget_needs_yes(tmp_path, fake_backend):
    with pytest.raises(SystemExit, match="--yes"):
        remote.render_frames_remote(tmp_path, config.load("poolrooms"), None, fake_backend)
    assert fake_backend.calls == []


def test_a_stale_folder_is_refused_before_any_gpu_call(tmp_path, fake_backend):
    remote.render_frames_remote(tmp_path, _short(), [1], fake_backend, confirmed=True)
    with pytest.raises(StaleFramesError):
        remote.render_frames_remote(tmp_path, _short("poolrooms_night"), [1], fake_backend, confirmed=True)
    assert len(fake_backend.calls) == 1


def test_a_backend_that_drops_a_frame_is_an_error(tmp_path):
    with pytest.raises(RuntimeError, match="frame 2"):
        remote.render_frames_remote(tmp_path, _short(), [1, 2], lambda cfg, fr: {1: PNG}, confirmed=True)


def test_missing_modal_tokens_are_named(monkeypatch):
    monkeypatch.setenv("MODAL_TOKEN_SECRET", "x")
    monkeypatch.delenv("MODAL_TOKEN_ID", raising=False)
    with pytest.raises(SystemExit, match="MODAL_TOKEN_ID.*MODAL_TOKEN_SECRET"):
        remote.check_tokens()


def test_tokens_present_pass(monkeypatch):
    monkeypatch.setenv("MODAL_TOKEN_ID", "ak-x")
    monkeypatch.setenv("MODAL_TOKEN_SECRET", "as-x")
    remote.check_tokens()
