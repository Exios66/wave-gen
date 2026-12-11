"""Remote rendering: sharding, the cost guard and resumable frame folders, with a fake GPU backend.
No test here ever calls Modal."""
import pytest

from wavegen import config, remote
from wavegen.frames import StaleFramesError

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 16


class FakeBackend:
    def __init__(self):
        self.calls = []

    def __call__(self, cfg, batches, parallel):
        self.parallel = parallel
        for b in batches:
            self.calls.append(list(b))
            yield {f: PNG for f in b}


@pytest.fixture
def fake_backend():
    return FakeBackend()


def _short(preset="poolrooms"):
    return config.load(preset, ["render.seconds=0.1"])          # 3 frames at 30 fps


def test_batches_are_contiguous_and_never_empty():
    assert remote.batches([1, 2, 3, 4, 5], 2) == [[1, 2], [3, 4], [5]]
    assert remote.batches([1, 2], 8) == [[1, 2]]
    assert remote.batches([], 4) == []


def test_the_estimate_grows_with_pixels_samples_and_frames():
    cfg = config.load("poolrooms")
    one = remote.estimate_gpu_minutes(1, cfg)
    assert 0.1 < one < 1.0                                       # ~20 s for a 1080p, 96-sample frame
    assert remote.estimate_gpu_minutes(10, cfg) == pytest.approx(10 * one)
    half = config.load("poolrooms", ["render.percentage=50"])
    assert remote.estimate_gpu_minutes(1, half) == pytest.approx(one / 4)


def test_remote_render_writes_every_requested_frame(tmp_path, fake_backend):
    paths = remote.render_frames_remote(tmp_path, _short(), None, fake_backend, shards=2, batch=2, confirmed=True)
    assert [p.name for p in paths] == ["frame_00001.png", "frame_00002.png", "frame_00003.png"]
    assert all(p.read_bytes() == PNG for p in paths)
    assert fake_backend.calls == [[1, 2], [3]] and fake_backend.parallel == 2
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


def test_a_backend_that_drops_a_frame_is_an_error_but_keeps_what_arrived(tmp_path):
    with pytest.raises(RuntimeError, match="frame 2"):
        remote.render_frames_remote(tmp_path, _short(), [1, 2], lambda cfg, b, n: iter([{1: PNG}]), confirmed=True)
    assert (tmp_path / "frame_00001.png").read_bytes() == PNG         # a rerun bills only frame 2


def test_nothing_to_render_makes_no_gpu_call(tmp_path, fake_backend):
    remote.render_frames_remote(tmp_path, _short(), [1], fake_backend, confirmed=True)
    remote.render_frames_remote(tmp_path, _short(), [1], fake_backend, confirmed=True)
    assert fake_backend.calls == [[1]]


def test_missing_modal_tokens_are_named(monkeypatch, tmp_path):
    monkeypatch.setenv("MODAL_CONFIG_PATH", str(tmp_path / "none.toml"))
    monkeypatch.setenv("MODAL_TOKEN_SECRET", "x")
    monkeypatch.delenv("MODAL_TOKEN_ID", raising=False)
    with pytest.raises(SystemExit, match="MODAL_TOKEN_ID.*MODAL_TOKEN_SECRET"):
        remote.check_tokens()


def test_tokens_present_pass(monkeypatch):
    monkeypatch.setenv("MODAL_TOKEN_ID", "ak-x")
    monkeypatch.setenv("MODAL_TOKEN_SECRET", "as-x")
    remote.check_tokens()


# ---------- the CLI ----------

from wavegen import cli  # noqa: E402


@pytest.fixture
def cli_backend(monkeypatch, fake_backend):
    monkeypatch.setenv("MODAL_TOKEN_ID", "ak-x")
    monkeypatch.setenv("MODAL_TOKEN_SECRET", "as-x")
    seen = {}

    def make_backend(kind, gpu):
        seen.update(kind=kind, gpu=gpu)
        return fake_backend
    monkeypatch.setattr(cli, "_remote_backend", make_backend)
    fake_backend.seen = seen
    return fake_backend


def test_remote_still_checks_tokens_before_building(monkeypatch):
    monkeypatch.delenv("MODAL_TOKEN_ID", raising=False)
    monkeypatch.setattr("wavegen.scene.build_scene", lambda *a, **k: pytest.fail("built a scene"))
    with pytest.raises(SystemExit, match="MODAL_TOKEN_ID"):
        cli.main(["still", "--remote", "modal", "-o", "out/x.png"])


def test_remote_still_lands_where_a_local_one_would(tmp_path, cli_backend, monkeypatch):
    monkeypatch.setattr("wavegen.scene.build_scene", lambda *a, **k: pytest.fail("built a scene locally"))
    out = tmp_path / "still.png"
    cli.main(["still", "--remote", "modal", "--gpu", "A10G", "--frame", "3", "-o", str(out)])
    assert out.read_bytes() == PNG and cli_backend.calls == [[3]]
    assert cli_backend.seen == {"kind": "modal", "gpu": "A10G"}
    assert not list(tmp_path.glob(".*_tmp"))


def test_remote_make_renders_frames_without_a_local_scene(tmp_path, cli_backend, monkeypatch):
    monkeypatch.setattr("wavegen.scene.build_scene", lambda *a, **k: pytest.fail("built a scene locally"))
    cli.main(["make", "--remote", "modal", "--shards", "4", "--seconds", "0.1", "--frames", "1-2",
              "-o", str(tmp_path / "run")])
    assert sorted(p.name for p in (tmp_path / "run" / "frames").glob("frame_*")) == ["frame_00001.png", "frame_00002.png"]
    assert cli_backend.parallel == 4


def test_a_big_remote_make_needs_yes(tmp_path, cli_backend):
    with pytest.raises(SystemExit, match="--yes"):
        cli.main(["make", "--remote", "modal", "-o", str(tmp_path / "run")])
    assert cli_backend.calls == []


def test_a_token_saved_by_modal_setup_passes(monkeypatch, tmp_path):
    # `modal setup` writes the token to ~/.modal.toml (or MODAL_CONFIG_PATH), not the environment
    cfg = tmp_path / "modal.toml"
    cfg.write_text('[me]\ntoken_id = "ak-x"\ntoken_secret = "as-x"\nactive = true\n')
    monkeypatch.setenv("MODAL_CONFIG_PATH", str(cfg))
    for v in remote.TOKEN_VARS:
        monkeypatch.delenv(v, raising=False)
    remote.check_tokens()


def test_a_modal_config_without_a_token_is_refused(monkeypatch, tmp_path):
    cfg = tmp_path / "modal.toml"
    cfg.write_text('[me]\nactive = true\n')
    monkeypatch.setenv("MODAL_CONFIG_PATH", str(cfg))
    for v in remote.TOKEN_VARS:
        monkeypatch.delenv(v, raising=False)
    with pytest.raises(SystemExit, match="modal setup"):
        remote.check_tokens()
