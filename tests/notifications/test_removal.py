"""Removing Izmir (`hermes izmir purge`): what ran for Izmir outside its folders goes too.

What must hold: a still-running ntfy that Izmir started is stopped, the `tailscale serve` entries that lead to
Izmir are taken away, and nothing else is touched: no other process, no other Tailscale entry.
"""

import asyncio
import importlib.util
import json
import os
from pathlib import Path

from helpers import APP_URL, module, script, turn_on

PLUGIN_DIR = Path(__file__).resolve().parents[2]  # the plugin (repo root)
IZMIR = {"TCP": {"8790": {"TCPForward": "127.0.0.1:8790"}}}  # `tailscale serve` as set up for Izmir alone
NTFY_WEB = {"my-hermes.example.ts.net:8443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:2586"}}}}  # and for its ntfy


def _purge():
    """The plugin's purge.py on its own (standard library only), as `hermes izmir purge` loads it."""
    spec = importlib.util.spec_from_file_location("izmir_purge_removal_test", PLUGIN_DIR / "purge.py")
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def _fake_tailscale(tmp_path, monkeypatch, purge, serving: dict, allowed: bool = True) -> Path:
    """A stand-in `tailscale`: `serve status --json` prints its state file, `serve --tcp=N off` and
    `serve --https=N off` take that port out of it (or fail like Tailscale does for a non-administrator).
    Returns the file with every call."""
    folder = tmp_path / "tailscale-bin"
    folder.mkdir()
    (folder / "state.json").write_text(json.dumps(serving))
    take_out = (f'/usr/bin/python3 - "$2" "{folder}/state.json" <<\'PY\'\n'
                'import json, sys\n'
                'port = sys.argv[1].split("=")[1]\n'
                'state = json.load(open(sys.argv[2]))\n'
                'state.get("TCP", {}).pop(port, None)\n'
                'state["Web"] = {k: v for k, v in state.get("Web", {}).items() if not k.endswith(":" + port)}\n'
                'json.dump(state, open(sys.argv[2], "w"))\n'
                'PY') if allowed else 'echo "Access denied: serve config denied" >&2; exit 1'
    program = script(folder / "tailscale", f'echo "$@" >> "{folder}/calls"\n'
                     f'if [ "$2" = status ]; then /bin/cat "{folder}/state.json"; exit 0; fi\n{take_out}')
    monkeypatch.setattr(purge, "_tailscale", lambda: program)
    return folder / "calls"


def test_only_the_entries_that_lead_to_izmir_are_listed():
    """The TCP entry to Izmir's port and the HTTPS entry to Izmir's ntfy are found; anything else is left alone."""
    purge = _purge()
    both = {"TCP": {"8790": {"TCPForward": "127.0.0.1:8790"}, "8443": {"HTTPS": True}, "22": {"TCPForward": "127.0.0.1:22"}},
            "Web": {**NTFY_WEB, "my-hermes.example.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:3000"}}}}}
    assert purge.serve_entries(both, 8790, (2586, 8443)) == [["--tcp=8790", "off"], ["--https=8443", "off"]]
    assert purge.serve_entries(both, 8790, None) == [["--tcp=8790", "off"]]
    assert purge.serve_entries(both, None, None) == []
    # The same ports used for something else: not Izmir's, so not listed.
    other = {"TCP": {"8790": {"TCPForward": "127.0.0.1:9999"}, "8443": {"HTTPS": True}},
             "Web": {"my-hermes.example.ts.net:8443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:2586"},
                                                                    "/app": {"Proxy": "http://127.0.0.1:3000"}}}}}
    assert purge.serve_entries(other, 8790, (2586, 8443)) == []
    for odd in ({}, {"TCP": None, "Web": []}, {"TCP": {"8790": "x"}, "Web": {"h:8443": "x"}}):  # never an exception
        assert purge.serve_entries(odd, 8790, (2586, 8443)) == []


def test_ports_come_from_izmirs_notification_settings(tmp_path):
    """ntfy's port and the phones' HTTPS port are read from Izmir's settings; missing or broken settings give none."""
    purge = _purge()
    folder = tmp_path / "izmir" / "ntfy"
    folder.mkdir(parents=True)
    assert purge.ntfy_ports(tmp_path / "izmir") is None
    (folder / "settings.json").write_text(json.dumps({"enabled": True, "app_url": APP_URL, "port": 2599}))
    assert purge.ntfy_ports(tmp_path / "izmir") == (2599, 8443)
    (folder / "settings.json").write_text(json.dumps({"app_url": "https://my-hermes.example.ts.net", "port": 2586}))
    assert purge.ntfy_ports(tmp_path / "izmir") == (2586, 443)
    for broken in ("not json", "[]", json.dumps({"app_url": APP_URL, "port": "x"}), json.dumps({"port": 0})):
        (folder / "settings.json").write_text(broken)
        assert purge.ntfy_ports(tmp_path / "izmir") is None, broken


def test_tailscale_entries_are_taken_away_and_checked(tmp_path, monkeypatch):
    """Izmir's entries go and other entries stay; what Tailscale does not allow is said as a line to run."""
    purge = _purge()
    serving = {"TCP": {**IZMIR["TCP"], "8443": {"HTTPS": True}, "22": {"TCPForward": "127.0.0.1:22"}}, "Web": NTFY_WEB}
    calls = _fake_tailscale(tmp_path, monkeypatch, purge, serving)
    lines = purge.clear_tailscale(8790, (2586, 8443))
    assert [line.strip() for line in lines] == ["took away the Tailscale entry: tailscale serve --tcp=8790 off",
                                                "took away the Tailscale entry: tailscale serve --https=8443 off"]
    left = json.loads((calls.parent / "state.json").read_text())
    assert left["TCP"] == {"22": {"TCPForward": "127.0.0.1:22"}} and left["Web"] == {}
    assert purge.clear_tailscale(8790, (2586, 8443)) == []  # nothing of Izmir's is left
    assert "up" not in calls.read_text() and "down" not in calls.read_text() and "reset" not in calls.read_text()


def test_tailscale_that_refuses_gives_the_line_to_run(tmp_path, monkeypatch):
    """Not an administrator: nothing changes, and the exact line for an administrator is printed."""
    purge = _purge()
    calls = _fake_tailscale(tmp_path, monkeypatch, purge, dict(IZMIR), allowed=False)
    lines = purge.clear_tailscale(8790, None)
    assert len(lines) == 1 and lines[0].endswith("run as an administrator: tailscale serve --tcp=8790 off")
    assert json.loads((calls.parent / "state.json").read_text()) == IZMIR
    # No Tailscale on the machine, or nothing to look for: nothing is said and nothing is run.
    monkeypatch.setattr(purge, "_tailscale", lambda: "")
    assert purge.clear_tailscale(8790, (2586, 8443)) == []
    monkeypatch.setattr(purge, "_tailscale", lambda: str(tmp_path / "must-not-run"))
    assert purge.clear_tailscale(None, None) == []


def test_purge_stops_a_running_ntfy_of_izmir_and_nothing_else(env, ntfy_program):
    """An ntfy that Izmir started and that still runs is stopped by purge; a pid file that names another process
    is ignored."""
    _, manager, _ = env
    cfg = module(manager, "notifications.settings")
    ntfy = module(manager, "notifications.ntfy_server")
    purge = _purge()
    settings = turn_on(manager, ntfy_program)
    data = cfg.folder().parent

    async def flow():
        server = ntfy.NtfyServer(settings)
        assert await server.start(), server.problem
        server._stopping = True  # as after a gateway that ended without stopping ntfy: nothing watches it
        server._watch.cancel()
        pid = server._process.pid
        os.kill(pid, 0)  # it runs
        assert await asyncio.to_thread(purge.stop_ntfy, data) is True
        await asyncio.wait_for(server._process.wait(), timeout=5)
        assert await asyncio.to_thread(purge.stop_ntfy, data) is False  # nothing runs any more

    asyncio.run(flow())
    (cfg.folder() / "ntfy.pid").write_text(str(os.getpid()))  # this test process: not ntfy
    assert purge.stop_ntfy(data) is False
    os.kill(os.getpid(), 0)
    (cfg.folder() / "ntfy.pid").write_text("not a number")
    assert purge.stop_ntfy(data) is False


def test_the_whole_removal(tmp_path, monkeypatch, capsys):
    """`hermes izmir purge` end to end on a Hermes with notifications: it says what it will do, takes Izmir's
    Tailscale entries away, deletes Izmir's data, and leaves the rest of the Hermes alone."""
    purge = _purge()
    root = tmp_path / "hermes"
    data = root / "plugin-data" / "izmir"
    (data / "ntfy").mkdir(parents=True)
    (data / "ntfy" / "settings.json").write_text(json.dumps({"enabled": True, "app_url": APP_URL, "port": 2586}))
    (data / "ntfy" / "ntfy.pid").write_text("999999999")  # ntfy stopped with the gateway: no such process
    (root / ".env").write_text("IZMIR_ENABLED=false\nOTHER=1\n")
    serving = {"TCP": {**IZMIR["TCP"], "8443": {"HTTPS": True}}, "Web": NTFY_WEB}
    calls = _fake_tailscale(tmp_path, monkeypatch, purge, serving)
    answers = iter(["purge izmir", "delete 1 folder"])
    # Port 8790 of the settings: nothing listens there in this test (the listener is given as closed).
    monkeypatch.setattr(purge, "_answers", lambda host, port: False)

    assert purge.run({"HERMES_HOME": str(root)}, ("127.0.0.1", 8790), dry_run=True) == 0
    assert not calls.exists()  # a dry run asks Tailscale nothing and changes nothing
    assert purge.run({"HERMES_HOME": str(root)}, ("127.0.0.1", 8790), ask=lambda _q: next(answers), interactive=True) == 1
    out = capsys.readouterr().out
    assert "An ntfy server that Izmir started is stopped" in out
    assert "tailscale serve --tcp=8790 off" in out and "tailscale serve --https=8443 off" in out
    assert "stopped the ntfy server" not in out  # none was running
    assert not data.exists() and "OTHER=1" in (root / ".env").read_text()
    left = json.loads((calls.parent / "state.json").read_text())
    assert left["TCP"] == {} and left["Web"] == {}
