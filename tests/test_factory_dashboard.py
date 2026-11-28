import json
import os
import socket
import subprocess
import sys
from types import ModuleType
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import pytest

from factory import dashboard as d, projection as p


class RecordingUI:
    """Minimal UI double: unknown methods are errors, not silently accepted."""
    def __init__(self):
        self.events = []

    def __getattr__(self, name):
        assert name in {"caption", "text", "markdown", "warning", "error", "info", "header", "subheader"}
        return lambda value: self.events.append((name, value))

    def text_values(self):
        return [value for method, value in self.events if method == "text"]

    def messages(self, method):
        return [value for kind, value in self.events if kind == method]


@pytest.mark.parametrize("scenario,expected,freshness,problems", [
    ("Frozen reference", "recorded-exact-head-at-observation", "recent-historical", []),
    ("Stale observation", "unknown", "stale", ["STALE_OBSERVATION"]),
    ("Missing receipt", "blocked", "recent-historical", ["MISSING_JOURNAL"]),
    ("Conflicting receipt", "blocked", "recent-historical", ["CONFLICTING_JOURNAL"]),
    ("Changed PR + stale observation", "blocked", "stale", ["STALE_OBSERVATION", "PR_REVISION_CHANGED"]),
    ("Unknown accounting", "recorded-exact-head-at-observation", "recent-historical", ["ACCOUNTING_UNKNOWN"]),
    ("Altered observation timestamp", "blocked", "unknown", ["OBSERVATION_TIMESTAMP_MISMATCH"]),
])
@pytest.mark.parametrize("view", d.VIEWS)
def test_each_view_and_scenario(scenario, expected, freshness, problems, view):
    before = d.FIXTURE.read_bytes()
    snap = d.snapshot_for(scenario)
    ui = RecordingUI()
    d.render(ui, snap, view)
    assert snap["current_acceptance"] == expected
    assert snap["freshness"] == freshness
    assert snap["problems"] == problems
    assert snap["current_authority"] == "held" and snap["eligible_for_execution"] is False
    assert expected in ui.text_values() and freshness in ui.text_values()
    assert snap["provenance"]["current_acceptance"]["confidence"] in ui.text_values()
    assert "Execution authority: HELD" in ui.messages("warning")[0]
    assert "simulation" in ui.messages("warning")[0]
    assert ui.messages("header") == [view]
    assert bool(ui.messages("error")) == bool(problems)
    assert all(problem in ui.text_values() for problem in problems)
    assert all(link.rsplit("](", 1)[1][:-1] in d.ALLOWED_LINKS for link in ui.messages("markdown"))
    assert d.FIXTURE.read_bytes() == before
    assert snap == d.snapshot_for(scenario)


def test_reference_delivery_and_quality_evidence():
    snap = d.snapshot_for(d.SCENARIOS[0])
    ui = RecordingUI()
    d.render(ui, snap, "Delivery")
    for val in (p.HEAD, p.BASE, p.DELIVERY, p.CONTROL, p.ADAPTER, "recorded-owner-accepted",
                "observed-open-draft-unmerged", "matched-frozen-pr-observation"):
        assert val in ui.text_values()
    for axis in ("admission", "execution", "historical_acceptance", "integration"):
        assert snap["provenance"][axis]["confidence"] in ui.text_values()
        for source in snap["provenance"][axis]["sources"]:
            assert any(link.endswith(f"]({source})") for link in ui.messages("markdown"))
    ui = RecordingUI()
    d.render(ui, snap, "Quality")
    assert p.RESULT_DIGEST in ui.text_values() and p.EFFECT_DIGEST in ui.text_values()
    for row in snap["ci_evidence"]:
        assert any(link.endswith(f"]({row['url']})") for link in ui.messages("markdown"))
    assert ui.text_values().count("Unknown") >= len(snap["metrics"])


def test_changed_revision_not_linked_or_current():
    snap = d.snapshot_for("Changed PR + stale observation")
    ui = RecordingUI()
    d.render(ui, snap, "Delivery")
    assert "unverified-fixture-claim" in ui.text_values()
    assert "recorded-owner-accepted" in ui.text_values()
    assert "observed-open-draft-unmerged" not in ui.text_values()
    assert "a" * 40 in ui.text_values()
    assert all("a" * 40 not in link for link in ui.messages("markdown"))


def test_accounting_and_identity_not_live():
    ui = RecordingUI()
    d.render(ui, d.snapshot_for("Frozen reference"), "Operations")
    assert "0.05018" in ui.text_values()
    assert "Historical estimated USD (not invoice)" in ui.messages("caption")
    ui = RecordingUI()
    d.render(ui, d.snapshot_for("Unknown accounting"), "Operations")
    assert "0.05018" not in ui.text_values() and "Unknown" in ui.text_values()
    assert "False" in ui.text_values()
    ui = RecordingUI()
    d.render(ui, d.snapshot_for("Frozen reference"), "Identity")
    assert any("Installation and grants not verified" in x for x in ui.text_values())
    assert any(d.PERMISSIONS_URL in x for x in ui.messages("markdown"))


@pytest.mark.parametrize("raw", [None, b'{"secret":"DO-NOT-ECHO",', b'x' * (p.MAX_BYTES + 1),
    b'{"schema_version":1,"instructions":"DO-NOT-ECHO"}'])
def test_unavailable_malformed_fixture_safe(tmp_path, monkeypatch, raw):
    fixture = tmp_path / "fixture.json"
    if raw is not None:
        fixture.write_bytes(raw)
    monkeypatch.setattr(d, "FIXTURE", fixture)
    # Synthetic scenarios cannot conceal a pre-existing evidence problem.
    for scenario in d.SCENARIOS:
        snap = d.snapshot_for(scenario)
        assert snap["current_acceptance"] == "blocked" and snap["current_authority"] == "held"
        assert snap["problems"] and not snap["ci_evidence"]
        ui = RecordingUI()
        for view in d.VIEWS:
            d.render(ui, snap, view)
        assert "DO-NOT-ECHO" not in json.dumps(ui.events)


def test_untrusted_link_and_unknown_view():
    ui = RecordingUI()
    d._links(ui, ["https://untrusted.invalid/secret", p.PR_URL, p.PR_URL])
    assert len(ui.messages("markdown")) == 1 and "untrusted.invalid" not in str(ui.events)
    d.render(ui, d.snapshot_for("Frozen reference"), "unrecognized")
    assert "Unknown view; no action authorized." in ui.messages("error")
    assert d.snapshot_for("unrecognized")["current_acceptance"] == "blocked"


def test_no_application_external_effects():
    effects = []
    def deny(*args, **kwargs):
        effects.append(1)
        raise AssertionError("forbidden effect")
    original_open = Path.open
    def fixture_only(path, mode="r", *args, **kwargs):
        if path != d.FIXTURE or mode != "rb":
            return deny()
        return original_open(path, mode, *args, **kwargs)
    with ExitStack() as stack:
        for obj, names in ((socket, ("socket", "create_connection", "getaddrinfo")),
                           (subprocess, ("Popen",)), (os, ("system", "open", "remove", "unlink", "rename",
                            "replace", "mkdir", "rmdir", "chmod", "link", "symlink", "getenv", "putenv", "unsetenv")),
                           (type(os.environ), ("__getitem__", "__setitem__", "__delitem__", "__iter__")),
                           (Path, ("write_text", "write_bytes"))):
            for name in names:
                stack.enter_context(patch.object(obj, name, deny))
        stack.enter_context(patch.object(Path, "open", fixture_only))
        stack.enter_context(patch("builtins.open", deny))
        for scenario in d.SCENARIOS:
            snap = d.snapshot_for(scenario)
            for view in d.VIEWS:
                d.render(RecordingUI(), snap, view)
    assert effects == []


def test_real_streamlit_widgets_if_installed(monkeypatch):
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("STREAMLIT_BROWSER_GATHER_USAGE_STATS", "false")
    app = AppTest.from_file(str(Path(d.__file__))).run()
    assert not app.exception
    assert "HELD" in app.warning[0].value
    for scenario in ("Frozen reference", "Changed PR + stale observation", "Missing receipt"):
        app.selectbox[0].set_value(scenario).run()
        for view in d.VIEWS:
            app.selectbox[1].set_value(view).run()
            assert not app.exception
            assert app.header[0].value == view
            assert "HELD" in app.warning[0].value
        assert bool(app.error) == (scenario != "Frozen reference")


def test_nonregular_fixture_not_opened(tmp_path, monkeypatch):
    # A fixed reference path is not permission to read a substituted symlink or FIFO.
    target = tmp_path / "not-evidence"
    target.write_text("secret")
    symlink = tmp_path / "fixture.json"
    symlink.symlink_to(target)
    fifo = tmp_path / "fifo.json"
    os.mkfifo(fifo)
    for path in (symlink, fifo, tmp_path):
        monkeypatch.setattr(d, "FIXTURE", path)
        with patch.object(Path, "open", side_effect=AssertionError("nonregular fixture opened")) as open_:
            snap = d.snapshot_for("Frozen reference")
            assert snap["current_acceptance"] == "blocked"
            assert snap["problems"] == ["LOCAL_FIXTURE_UNAVAILABLE_OR_INVALID"]
            open_.assert_not_called()


def test_main_entrypoint_with_recording_ui(monkeypatch):
    class EntryUI(RecordingUI):
        def set_page_config(self, **kwargs):
            self.events.append(("config", kwargs))
        def title(self, value):
            self.events.append(("title", value))
        def selectbox(self, label, options):
            self.events.append(("selectbox", (label, options)))
            return "Changed PR + stale observation" if options == d.SCENARIOS else "Delivery"
    ui = EntryUI()
    module = ModuleType("streamlit")
    for name in ("set_page_config", "title", "selectbox", "caption", "text", "markdown", "warning", "error", "info", "header", "subheader"):
        setattr(module, name, getattr(ui, name))
    monkeypatch.setitem(sys.modules, "streamlit", module)
    d.main()
    assert ui.messages("config") == [{"page_title": "Software Factory", "layout": "centered"}]
    assert ui.messages("header") == ["Delivery"]
    assert "PR_REVISION_CHANGED" in ui.text_values()
    assert "STALE_OBSERVATION" in ui.text_values()
    assert "HELD" in ui.messages("warning")[0]
