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


def test_remote_still_checks_tokens_before_building(monkeypatch, tmp_path):
    monkeypatch.delenv("MODAL_TOKEN_ID", raising=False)
    monkeypatch.delenv("MODAL_TOKEN_SECRET", raising=False)
    monkeypatch.setenv("MODAL_CONFIG_PATH", str(tmp_path / "no-modal.toml"))   # ignore a saved `modal setup`
    monkeypatch.setattr(cli, "_remote_backend", lambda *a: pytest.fail("reached the real Modal backend"))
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


# --- the deployed app: fingerprint, stale-code guard and cancel-on-exit (fakes only, no Modal calls) ---

def test_source_hash_changes_with_the_code_and_ignores_bytecode(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n")
    first = remote.source_hash(tmp_path)
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "a.cpython-313.py").write_text("junk")
    assert remote.source_hash(tmp_path) == first
    (tmp_path / "a.py").write_text("x = 2\n")
    assert remote.source_hash(tmp_path) != first


def test_jobs_refuse_an_undeployed_or_stale_app():
    with pytest.raises(SystemExit, match="not deployed"):
        remote.check_deployed(None, "abc")
    with pytest.raises(SystemExit, match="older wavegen code"):
        remote.check_deployed("old", "new")
    remote.check_deployed("same", "same")


class _FakeCall:
    def __init__(self, batch, log, ready=True):
        self.batch, self.log, self.ready, self.object_id = batch, log, ready, f"fc-{batch[0]}"

    def get(self, timeout=None):
        import modal
        if not self.ready:
            raise modal.exception.TimeoutError("not yet")
        return {f: PNG for f in self.batch}

    def cancel(self, terminate_containers=False):
        self.log.append((self.batch[0], terminate_containers))


def _fake_modal(monkeypatch, ready):
    pytest.importorskip("modal")
    from wavegen.remote import modal_app
    cancelled, spawned = [], []

    class Method:
        def spawn(self, cfg, b, expect_source=None):
            assert expect_source == remote.source_hash()          # every batch names the caller's code
            spawned.append(b)
            return _FakeCall(b, cancelled, ready(b))

    class Instance:
        render = Method()

    class Cls:
        def with_options(self, **kw):
            self.opts = kw
            return lambda: Instance()

    monkeypatch.setattr(modal_app, "deployed_hash", lambda: remote.source_hash())
    monkeypatch.setattr(modal_app.modal.Cls, "from_name", staticmethod(lambda app, name: Cls()))
    monkeypatch.setattr(modal_app, "POLL_S", 0)
    return modal_app, cancelled, spawned


def test_the_deployed_backend_yields_every_batch(monkeypatch):
    modal_app, cancelled, spawned = _fake_modal(monkeypatch, lambda b: True)
    out = list(modal_app.backend("L4")({}, [[1, 2], [3]], 2))
    assert sorted(f for o in out for f in o) == [1, 2, 3] and spawned == [[1, 2], [3]] and cancelled == []


def test_stopping_a_job_cancels_every_unfinished_batch(monkeypatch):
    modal_app, cancelled, spawned = _fake_modal(monkeypatch, lambda b: b[0] == 1)
    gen = modal_app.backend("L4")({}, [[1, 2], [3, 4], [5]], 2)
    assert next(gen) == {1: PNG, 2: PNG}
    gen.close()                                          # what Ctrl-C / SIGTERM / an error does
    assert sorted(cancelled) == [(3, True), (5, True)]


def test_a_local_emblem_font_travels_to_the_container(tmp_path, fake_backend):
    font = tmp_path / "Brand.ttf"
    font.write_bytes(b"fontdata")
    cfg = config.load("poolrooms", ["render.seconds=0.1", f'computer.emblem.font="{font}"'])
    sent = remote.pack_local_files(cfg)
    assert cfg["computer"]["emblem"]["font"] == str(font) and "_remote_files" not in cfg   # caller's cfg untouched
    remote_cfg = remote.unpack_local_files(sent, tmp_path / "container")
    landed = remote_cfg["computer"]["emblem"]["font"]
    assert landed != str(font) and landed.endswith("Brand.ttf") and open(landed, "rb").read() == b"fontdata"
    assert "_remote_files" not in remote_cfg


def test_a_missing_font_stops_before_any_gpu_call(tmp_path, fake_backend):
    cfg = config.load("poolrooms", ["render.seconds=0.1", f'computer.emblem.font="{tmp_path / "nope.ttf"}"'])
    with pytest.raises(SystemExit, match="not a file"):
        remote.render_frames_remote(tmp_path / "f", cfg, None, fake_backend, confirmed=True)
    assert fake_backend.calls == []


def test_a_config_without_local_files_is_sent_unchanged():
    cfg = _short()
    assert remote.pack_local_files(cfg) == cfg


def _rendered(tmp_path, fake_backend):
    remote.render_frames_remote(tmp_path, _short(), None, fake_backend, confirmed=True)
    return sorted(p.name for p in tmp_path.glob("frame_*.png"))


def test_overwrite_keeps_frames_when_the_budget_stops_the_job(tmp_path, fake_backend):
    before = _rendered(tmp_path, fake_backend)
    with pytest.raises(SystemExit, match="--yes"):
        remote.render_frames_remote(tmp_path, _short(), None, fake_backend, overwrite=True, budget_minutes=0)
    assert sorted(p.name for p in tmp_path.glob("frame_*.png")) == before


def test_overwrite_keeps_frames_when_the_backend_preflight_refuses(tmp_path, fake_backend):
    before = _rendered(tmp_path, fake_backend)

    def stale():
        raise SystemExit("stale app")
    fake_backend.preflight = stale
    with pytest.raises(SystemExit, match="stale app"):
        remote.render_frames_remote(tmp_path, _short(), None, fake_backend, overwrite=True, confirmed=True)
    assert sorted(p.name for p in tmp_path.glob("frame_*.png")) == before


def test_the_modal_backend_checks_the_deployed_code_in_preflight(monkeypatch):
    modal_app, _, _ = _fake_modal(monkeypatch, lambda b: True)
    monkeypatch.setattr(modal_app, "deployed_hash", lambda: None)
    with pytest.raises(SystemExit, match="not deployed"):
        modal_app.backend("L4").preflight()


def test_a_saved_home_relative_font_is_fingerprinted(tmp_path, monkeypatch):
    from wavegen.frames import file_digest
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "Brand.ttf").write_bytes(b"v1")
    first = file_digest("~/Brand.ttf")
    assert first is not None
    (tmp_path / "Brand.ttf").write_bytes(b"v2")
    assert file_digest("~/Brand.ttf") != first


@pytest.mark.parametrize("gpu", ["L4", "l4", "L4:2", "A100-80GB:4"])
def test_valid_gpu_specs_pass(gpu):
    remote.check_gpu(gpu)


@pytest.mark.parametrize("gpu", ["L4:bad", "L4:0", "", ":2", "L4:"])
def test_a_malformed_gpu_spec_stops_before_frames_are_touched(gpu):
    with pytest.raises(SystemExit, match="--gpu"):
        remote.check_gpu(gpu)


def test_the_modal_preflight_checks_the_gpu_too(monkeypatch):
    modal_app, _, _ = _fake_modal(monkeypatch, lambda b: True)
    with pytest.raises(SystemExit, match="--gpu"):
        modal_app.backend("L4:bad").preflight()


def test_a_deploy_that_fails_leaves_no_trusted_fingerprint(monkeypatch):
    pytest.importorskip("modal")
    from wavegen.remote import modal_app
    written = []
    monkeypatch.setattr(modal_app, "_write_hash", written.append)

    def boom(**kw):
        raise RuntimeError("deploy failed")
    monkeypatch.setattr(modal_app.app, "deploy", boom)
    with pytest.raises(RuntimeError):
        modal_app.deploy()
    assert written == [modal_app.DEPLOYING]                 # cleared first, never set to the new hash
    with pytest.raises(SystemExit, match="deploy"):
        remote.check_deployed(modal_app.DEPLOYING, remote.source_hash())


def test_a_container_running_other_code_refuses_the_batch(monkeypatch):
    pytest.importorskip("modal")
    from wavegen.remote import modal_app
    method = modal_app.Renderer._get_user_cls().__dict__["render"]._get_raw_f()   # the plain function
    with pytest.raises(remote.SourceMismatch, match="redeploy"):
        method(object(), {}, [1], expect_source="not-this-code")


@pytest.mark.parametrize("sent", [None, ""])
def test_a_batch_without_a_source_fingerprint_is_refused(sent):
    pytest.importorskip("modal")
    from wavegen.remote import modal_app
    method = modal_app.Renderer._get_user_cls().__dict__["render"]._get_raw_f()
    with pytest.raises(remote.SourceMismatch, match="no source fingerprint"):
        method(object(), {}, [1], expect_source=sent)
    with pytest.raises(remote.SourceMismatch, match="no source fingerprint"):
        method(object(), {}, [1])                      # an older client's call shape
