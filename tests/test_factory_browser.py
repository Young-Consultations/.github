"""Offline-reviewed hosted qualification harness; not collected by V5 pytest.

Use the dedicated shell driver, not a general browser test against live URLs.
No browser sandbox or host policy bypass. Fail closed on unavailable capability.
Self-tests exercise pure evidence checks without starting a browser.
"""
import errno
import hashlib
import importlib.metadata
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time
import unittest
import zipfile
import tempfile
import stat
import struct
import zlib
from pathlib import PurePosixPath
from contextlib import contextmanager
from urllib.parse import urlsplit

HEAD = "25e28e48ee2372faadce432e2f697d49f6d0b8b8"
PORT = 8765
BROWSER_VERSION = "143.0.7499.4"
ORIGIN = f"http://127.0.0.1:{PORT}"
VIEWS = ("Attention", "Delivery", "Quality", "Operations", "Identity")
CASES = (
    ("Frozen reference", "recorded-exact-head-at-observation", "recent-historical", ()),
    ("Stale observation", "unknown", "stale", ("STALE_OBSERVATION",)),
    ("Missing receipt", "blocked", "recent-historical", ("MISSING_JOURNAL",)),
    ("Conflicting receipt", "blocked", "recent-historical", ("CONFLICTING_JOURNAL",)),
    ("Changed PR + stale observation", "blocked", "stale", ("STALE_OBSERVATION", "PR_REVISION_CHANGED")),
    ("Unknown accounting", "recorded-exact-head-at-observation", "recent-historical", ("ACCOUNTING_UNKNOWN",)),
    ("Altered observation timestamp", "blocked", "unknown", ("OBSERVATION_TIMESTAMP_MISMATCH",)),
)
PROBLEMS = {p for case in CASES for p in case[3]}
SCREENSHOTS = {f"reference-{v.lower()}.png" for v in VIEWS} | {"changed-stale-attention.png"}
ALLOWED_OUTPUTS = SCREENSHOTS | {"summary.json"}
MAX_TRACE_BYTES = 16 * 1024 * 1024
MAX_EVIDENCE_BYTES = 12 * 1024 * 1024


def require(ok, code):
    if not ok:
        raise RuntimeError(code)


def loopback_ip(value):
    try:
        address = ipaddress.ip_address(value)
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        return address.is_loopback
    except ValueError:
        return False


def allowed_url(value):
    """Only actual app origin, no credentials; allow local non-network schemes."""
    try:
        u = urlsplit(value)
        if u.scheme in ("data", "about"):
            return True
        if u.scheme == "blob":
            return value.startswith("blob:" + ORIGIN + "/")
        return (u.scheme in ("http", "ws") and u.hostname == "127.0.0.1"
                and u.port == PORT and u.username is None and u.password is None)
    except ValueError:
        return False


def split_fields(value):
    """Split strace arguments/fields without confusing quoted payloads or nested structs."""
    fields, start, stack, quoted, escaped = [], 0, [], False, False
    closing = {"(": ")", "[": "]", "{": "}"}
    for i, char in enumerate(value):
        if quoted:
            if escaped: escaped = False
            elif char == "\\": escaped = True
            elif char == '"': quoted = False
        elif char == '"': quoted = True
        elif char in closing: stack.append(closing[char])
        elif char in closing.values():
            require(stack and stack.pop() == char, "TRACE_STRUCTURE")
        elif char == "," and not stack:
            fields.append(value[start:i].strip()); start = i + 1
    require(not stack and not quoted, "TRACE_STRUCTURE")
    fields.append(value[start:].strip())
    return fields


def trace_struct(value):
    require(value.startswith("{") and value.endswith("}"), "TRACE_STRUCTURE")
    result = {}
    for field in split_fields(value[1:-1]):
        key, sep, val = field.partition("=")
        require(sep and key and key not in result and val, "TRACE_STRUCTURE")
        result[key] = val
    return result


def trace_counts(lines, work=None):
    """Classify complete selected strace records, not just recognized families.

    Connected sends with NULL/zero names rely on no inherited sockets, the IP
    namespace, and the observed connects. Only private pathname IPC, namespace
    abstract IPC and decoded kernel netlink are allowed; no general IPC sandbox.
    Ambiguous, unsupported, incomplete or truncated records fail closed.
    """
    counts = dict.fromkeys(("ip_loopback", "ip_nonloopback", "ip_unparsed", "unexpected_family",
                            "ipc_private", "ipc_abstract", "ipc_kernel", "ipc_rights", "connected_send", "disconnect", "lines"), 0)
    pending = {}
    private = Path(work).resolve() if work is not None else None
    def destination(address, length, call):
        require(re.fullmatch(r"[0-9]+", length), "TRACE_LENGTH")
        if address == "NULL":
            require(call != "connect" and length == "0", "TRACE_NULL_DESTINATION")
            counts["connected_send"] += 1; return
        fields = trace_struct(address)
        family = fields.get("sa_family")
        if family in ("AF_INET", "AF_INET6"):
            require(int(length) >= (16 if family == "AF_INET" else 28), "TRACE_LENGTH")
            raw = fields.get("sin_addr" if family == "AF_INET" else "sin6_addr", "")
            match = re.fullmatch(r'inet_addr\("([^"]+)"\)', raw) if family == "AF_INET" else re.fullmatch(r'inet_pton\(AF_INET6, "([^"]+)", &[^)]+\)', raw)
            require(match, "TRACE_IP_DECODE")
            ip = ipaddress.ip_address(match[1])
            require(ip.version == (4 if family == "AF_INET" else 6), "TRACE_IP_FAMILY")
            counts["ip_loopback" if loopback_ip(match[1]) else "ip_nonloopback"] += 1
        elif family in ("AF_UNIX", "AF_LOCAL"):
            raw = fields.get("sun_path", "")
            match = re.fullmatch(r'(@?)"([A-Za-z0-9_./-]+)"', raw)
            require(match and int(length) > 2, "TRACE_IPC_DECODE")
            if match[1]: counts["ipc_abstract"] += 1
            else:
                path = Path(match[2])
                require(private and path.is_absolute() and ".." not in path.parts
                        and path.resolve().is_relative_to(private) and path.is_relative_to(private), "TRACE_IPC_PATH")
                counts["ipc_private"] += 1
        elif family == "AF_NETLINK":
            require(fields.get("nl_pid") == "0" and re.fullmatch(r"(?:0x)?0+", fields.get("nl_groups", "")), "TRACE_NETLINK")
            counts["ipc_kernel"] += 1
        elif family == "AF_UNSPEC":
            require(call == "connect" and int(length) >= 2, "TRACE_UNSPEC")
            counts["disconnect"] += 1
        else: counts["unexpected_family"] += 1
    def message(value, call):
        fields = trace_struct(value)
        require("msg_name" in fields and "msg_namelen" in fields, "TRACE_MESSAGE_DESTINATION")
        control, size = fields.get("msg_control", "NULL"), fields.get("msg_controllen", "0")
        if control != "NULL" or size != "0":
            # Chromium uses Unix socketpairs for internal descriptor passing.
            # Only fully decoded SCM_RIGHTS on a connected socket is classified;
            # this observes sends, not the origin/type of every received fd.
            require(fields["msg_name"] == "NULL" and fields["msg_namelen"] == "0"
                    and re.fullmatch(r"[1-9][0-9]*", size) and control.startswith("[") and control.endswith("]"), "TRACE_MESSAGE_CONTROL")
            for item in split_fields(control[1:-1]):
                cmsg = trace_struct(item)
                require(set(cmsg) == {"cmsg_len","cmsg_level","cmsg_type","cmsg_data"} and cmsg["cmsg_level"] == "SOL_SOCKET" and cmsg["cmsg_type"] == "SCM_RIGHTS" and re.fullmatch(r"[1-9][0-9]*",cmsg["cmsg_len"]) and re.fullmatch(r"\[[0-9]+(?:, [0-9]+)*\]", cmsg["cmsg_data"]), "TRACE_MESSAGE_CONTROL")
                counts["ipc_rights"] += 1
        destination(fields["msg_name"], fields["msg_namelen"], call)
    def complete(call, args):
        fields = split_fields(args)
        require(fields and re.fullmatch(r"[0-9]+", fields[0]), "TRACE_FD")
        if call == "connect":
            require(len(fields) == 3, "TRACE_ARGS"); destination(fields[1], fields[2], call)
        elif call == "sendto":
            require(len(fields) == 6, "TRACE_ARGS"); destination(fields[4], fields[5], call)
        elif call == "sendmsg":
            require(len(fields) == 3, "TRACE_ARGS"); message(fields[1], call)
        else:
            require(len(fields) == 4 and re.fullmatch(r"[0-9]+", fields[2]), "TRACE_ARGS")
            value = fields[1]; require(value.startswith("[") and value.endswith("]"), "TRACE_BATCH")
            items = split_fields(value[1:-1]); require(len(items) == int(fields[2]) and 0 < len(items) <= 1024, "TRACE_BATCH")
            for item in items: message(trace_struct(item)["msg_hdr"], call)
    for line in lines:
        counts["lines"] += 1
        try:
            match = re.fullmatch(r"\s*(\d+)\s+(.*)", line.rstrip("\n")); require(match, "TRACE_RECORD")
            pid, body = match.groups()
            if re.fullmatch(r"--- SIG[A-Z0-9]+ .* ---", body): continue
            resumed = re.fullmatch(r"<\.\.\. (connect|sendto|sendmsg|sendmmsg) resumed>(.*)", body)
            if resumed:
                call, tail = resumed.groups()
                require(pid in pending and pending[pid][0] == call, "TRACE_RESUME")
                body = pending.pop(pid)[1] + tail
            if body.endswith("<unfinished ...>"):
                call = re.match(r"(connect|sendto|sendmsg|sendmmsg)\(", body)
                require(call and pid not in pending, "TRACE_UNFINISHED")
                pending[pid] = (call[1], body[:-len("<unfinished ...>")].rstrip()); continue
            record = re.fullmatch(r"(connect|sendto|sendmsg|sendmmsg)\((.*)\)\s+=\s+(?:-?\d+(?: .*)?|\? .*)", body)
            require(record and pid not in pending, "TRACE_RECORD")
            complete(record[1], record[2])
        except (RuntimeError, ValueError, KeyError, TypeError):
            counts["ip_unparsed"] += 1
    counts["ip_unparsed"] += len(pending)
    return counts


def assert_no_inherited_sockets():
    for entry in Path("/proc/self/fd").iterdir():
        try: target = os.readlink(entry)
        except FileNotFoundError: continue  # transient directory iterator fd
        require(not target.startswith("socket:["), "PREFLIGHT_INHERITED_SOCKET")


def assert_isolated():
    require(os.getuid() != 0, "PREFLIGHT_ROOT")
    status = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines() if ":" in line)
    require(all(int(status[k].strip(), 16) == 0 for k in ("CapEff", "CapPrm", "CapBnd", "CapInh", "CapAmb")), "PREFLIGHT_CAPABILITIES")
    require(status["NoNewPrivs"].strip() == "1", "PREFLIGHT_PRIV_ESCALATION")
    interfaces = json.loads(subprocess.check_output(["ip", "-j", "addr", "show"]))
    require(len(interfaces) == 1 and interfaces[0]["ifname"] == "lo" and "UP" in interfaces[0]["flags"], "PREFLIGHT_INTERFACES")
    require(all(loopback_ip(a["local"]) for a in interfaces[0]["addr_info"]), "PREFLIGHT_ADDRESS")
    for family in ("-4", "-6"):
        routes = json.loads(subprocess.check_output(["ip", "-j", family, "route", "show", "table", "all"]))
        require(all(r.get("dev") == "lo" for r in routes), "PREFLIGHT_ROUTE")


def preflight():
    assert_isolated()
    assert_no_inherited_sockets()
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0)); listener.listen(1); listener.settimeout(2)
        with socket.create_connection(listener.getsockname(), timeout=2) as client:
            peer, _ = listener.accept()
            with peer:
                peer.settimeout(2); client.sendall(b"ok")
                require(peer.recv(2) == b"ok", "PREFLIGHT_LOOPBACK")
    for family, dest in ((socket.AF_INET, ("192.0.2.1", 443)), (socket.AF_INET6, ("2001:db8::1", 443))):
        with socket.socket(family, socket.SOCK_STREAM) as probe:
            probe.settimeout(2)
            try:
                probe.connect(dest)
            except OSError as exc:
                require(exc.errno == errno.ENETUNREACH, "PREFLIGHT_UNEXPECTED_DENIAL")
            else:
                require(False, "PREFLIGHT_OUTBOUND_ALLOWED")
    print("ISOLATION_PREFLIGHT_PASS: lo only; IPv4/IPv6 ENETUNREACH; privileges dropped", flush=True)


def run_apptest():
    import streamlit as st
    require(st.config.get_option("browser.gatherUsageStats") is False, "TELEMETRY_EFFECTIVE_TRUE")
    require(st.config.get_option("server.address") == "127.0.0.1", "SERVER_BIND")
    require(st.config.get_option("server.fileWatcherType") == "none", "SERVER_WATCHER")
    import pytest
    class Report:
        def __init__(self): self.passed = self.failed = self.skipped = 0; self.widget = False
        def pytest_runtest_logreport(self, report):
            if report.failed: self.failed += 1
            if report.skipped: self.skipped += 1
            if report.when == "call" and report.passed:
                self.passed += 1
                if report.nodeid.endswith("::test_real_streamlit_widgets_if_installed"): self.widget = True
    result = Report()
    rc = pytest.main(["-q", "--tb=no", "-p", "no:cacheprovider", "tests/test_factory_dashboard.py"], plugins=[result])
    require(rc == 0 and result.passed == 55 and not result.failed and not result.skipped and result.widget, "APPTEST_INCOMPLETE")
    return {"passed": result.passed, "skipped": result.skipped, "actual_widget_test": result.widget}


def choose(page, index, label):
    box = page.get_by_role("combobox").nth(index)
    # Selectboxes may be readonly inputs; click is the supported interaction.
    box.scroll_into_view_if_needed(timeout=5000)
    require(box.is_visible(), "SELECTOR_HIDDEN")
    bounds = page.get_by_test_id("stSelectbox").nth(index).bounding_box()
    require(bounds and bounds["height"] >= 24 and bounds["width"] >= 24 and bounds["x"] >= -1 and bounds["x"] + bounds["width"] <= 391, "SELECTOR_TARGET")
    # A selected value may be absent from the opened menu; no unnecessary click.
    widget = page.get_by_test_id("stSelectbox").nth(index)
    selected = widget.locator('[data-baseweb="select"]')
    if selected.count() == 1 and selected.inner_text().strip() == label:
        return
    box.click(timeout=5000)
    page.get_by_role("option", name=label, exact=True).click(timeout=5000)
    # Streamlit reruns asynchronously. Wait for both the widget and content
    # below to match before assertions; do not use fixed delays or retries.
    page.wait_for_function("""([index, label]) => {
      const w = document.querySelectorAll('[data-testid="stSelectbox"]')[index];
      return w && w.innerText.includes(label);
    }""", arg=[index, label], timeout=5000)


class ExpectedDisplay:
    def __init__(self): self.events = []
    def __getattr__(self, kind):
        require(kind in {"caption", "text", "markdown", "header", "subheader", "warning", "info", "error"}, "EXPECTED_RENDERER_METHOD")
        def add(value):
            if kind == "markdown":
                match = re.fullmatch(r"\[Inspect source: (.+)\]\((https://[^)]+)\)", value)
                require(match, "EXPECTED_LINK_FORMAT")
                self.events.append(["link", match[2]])
            else: self.events.append([kind, value])
        return add


def expected_display(view, expected, freshness, problems, snapshot, status):
    from factory import dashboard as d
    require(snapshot["current_acceptance"] == expected and snapshot["freshness"] == freshness
            and snapshot["problems"] == list(problems), "EXPECTED_CASE_MISMATCH")
    model = ExpectedDisplay()
    model.caption("SF-001 F3.2 | Offline demonstration, not a deployed factory")
    model.caption("Frozen reference is historical; all other scenarios are simulated in memory.")
    model.caption("Scenario application"); model.text(status)
    d.render(model, snapshot, view)
    return model.events


# Streamlit 1.51.0's rendered native elements. Source links are markdown anchors,
# not generated heading-anchor controls. Compare ordered groups including repeated
# captions, duplicate values, alert kind and every associated provenance link.
DOM_EVENTS = r'''() => {
  const selector = '[data-testid="stCaptionContainer"],[data-testid="stText"],'
    + '[data-testid="stHeading"] h2,[data-testid="stHeading"] h3,'
    + '[data-testid="stAlertContentWarning"],[data-testid="stAlertContentError"],'
    + '[data-testid="stAlertContentInfo"],[data-testid="stAlertContentSuccess"],'
    + '[data-testid="stMarkdownContainer"] a';
  return [...document.querySelectorAll(selector)].flatMap(e=>{
    const test=e.getAttribute('data-testid'), value=e.innerText.trim();
    if(e.tagName==='A') {
      if(e.closest('[data-testid="stHeading"]') && (e.getAttribute('href')||'').startsWith('#')) return [];
      return [['link',e.getAttribute('href')]];
    }
    if(test==='stCaptionContainer') return [['caption',value]];
    if(test==='stText') return [['text',value]];
    if(e.tagName==='H2'||e.tagName==='H3') return [[e.tagName==='H2'?'header':'subheader',value]];
    if(test.startsWith('stAlertContent')) return [[test.slice(14).toLowerCase(),value]];
    return [['unexpected',value]];
  });
}'''


def require_display(actual, expected):
    require(actual == expected, "MOBILE_CONTRADICTORY_OR_MISSING_EVIDENCE")


def wait_case(page, view, expected, freshness, problems, snapshot, status):
    events = expected_display(view, expected, freshness, problems, snapshot, status)
    # Wait for the entire rerun to match, then re-read atomically. An old/new
    # mixture, extra error, duplicate claim, or stale source link cannot qualify.
    page.wait_for_function("(expected) => JSON.stringify((" + DOM_EVENTS + ")()) === JSON.stringify(expected)", arg=events, timeout=10000)
    require_display(page.evaluate(DOM_EVENTS), events)
    vals = [value for kind, value in events if kind == "text"]
    warning = page.get_by_text("Execution authority: HELD.", exact=False)
    require(warning.count() == 1 and warning.is_visible(), "MOBILE_HELD_WARNING")
    warning.scroll_into_view_if_needed(timeout=5000)
    bounds = warning.bounding_box()
    require(bounds and bounds["width"] > 0 and bounds["x"] >= -1 and bounds["x"] + bounds["width"] <= 391, "MOBILE_WARNING_CLIPPED")
    # No page-wide horizontal overflow. Long fields may wrap or have a
    # deliberately scrollable inner region; hidden/clipped content fails.
    metrics = page.evaluate("""() => ({width: innerWidth, client:document.documentElement.clientWidth,
       scroll: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth)})""")
    require(metrics["width"] == 390 and metrics["client"] == 390 and metrics["scroll"] <= 391, "MOBILE_VIEWPORT_OVERFLOW")
    long = [v for v in vals if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", v)]
    for value in long:
        element = page.get_by_test_id("stText").filter(has_text=value).first
        require(element.is_visible(), "MOBILE_HASH_HIDDEN")
        readable = element.evaluate("""(el, value) => {
          const nodes = [el, ...el.querySelectorAll('*')];
          const leaf = nodes.findLast(n=>n.textContent.trim()===value && n.children.length===0) || el;
          const range = document.createRange(); range.selectNodeContents(leaf);
          const rects=Array.from(range.getClientRects());
          if (!rects.length) return false;
          const fits=()=>Array.from(range.getClientRects()).every(r=>{
            if(r.left < -1 || r.right > innerWidth+1) return false;
            for(let n=leaf;n && n!==document.body;n=n.parentElement){
              const style=getComputedStyle(n), b=n.getBoundingClientRect();
              if(['hidden','clip','auto','scroll'].includes(style.overflowX) && (r.left<b.left-1||r.right>b.right+1)) return false;
            }
            return true;
          });
          if (fits()) return true;
          for(let n=leaf;n && n!==document.body;n=n.parentElement){
            const style=getComputedStyle(n);
            if(n.scrollWidth>n.clientWidth+1 && ['auto','scroll'].includes(style.overflowX)){
              const old=n.scrollLeft; const b=n.getBoundingClientRect();
              n.scrollLeft=0; const first=Array.from(range.getClientRects())[0];
              n.scrollLeft=n.scrollWidth; const last=Array.from(range.getClientRects()).at(-1);
              const ok=b.left>=-1 && b.right<=innerWidth+1 && first.left>=b.left-1 && first.left<=b.right && last.right<=b.right+1 && last.right>=b.left;
              n.scrollLeft=old; return ok;
            }
          }
          return false;
        }""", value)
        require(readable, "MOBILE_HASH_CLIPPED")
    # All expected links must be safe to navigate, but never click them.
    from factory.dashboard import ALLOWED_LINKS
    for kind, url in page.evaluate(DOM_EVENTS):
        if kind == "link": require(url in ALLOWED_LINKS, "MOBILE_UNEXPECTED_SOURCE_LINK")
    require_display(page.evaluate(DOM_EVENTS), events)
    return len(long)


# Finite diagnostic vocabulary. Never interpolate third-party exception text,
# class names, URLs, paths, browser stderr, or fixture data into these markers.
BROWSER_PHASES = frozenset((
    "BROWSER_SETUP", "SERVER_LOG_OPEN", "SERVER_START", "SERVER_HEALTH",
    "PLAYWRIGHT_START", "BROWSER_LAUNCH", "BROWSER_VERSION", "CONTEXT_CREATE",
    "PAGE_CREATE", "OBSERVERS", "NAVIGATION", "PAGE_READY", "CASE_SELECT",
    "VIEW_CHECK", "SCREENSHOT", "BROWSER_COVERAGE", "CONTEXT_CLOSE",
    "BROWSER_RESULT", "BROWSER_CLOSE", "PLAYWRIGHT_EXIT", "SERVER_STOP",
    "SERVER_LOG_CLOSE",
))
BROWSER_ASSERTION_CODES = frozenset((
    "SERVER_EXITED", "SERVER_HEALTH_TIMEOUT", "BROWSER_VERSION", "PROJECTION_AUTHORITY",
    "BROWSER_NETWORK_OR_PAGE_ERROR", "BROWSER_COVERAGE", "SELECTOR_HIDDEN", "SELECTOR_TARGET",
    "MOBILE_CONTRADICTORY_OR_MISSING_EVIDENCE", "MOBILE_HELD_WARNING", "MOBILE_WARNING_CLIPPED",
    "MOBILE_VIEWPORT_OVERFLOW", "MOBILE_HASH_HIDDEN", "MOBILE_HASH_CLIPPED",
    "MOBILE_UNEXPECTED_SOURCE_LINK",
))
BROWSER_ERROR_CODES = BROWSER_ASSERTION_CODES | frozenset((
    "BROWSER_POLICY_BLOCKED", "SANDBOX_UNAVAILABLE_REPORTED", "NAMESPACE_DENIAL_REPORTED",
    "SHARED_LIBRARY_MISSING_REPORTED", "BROWSER_LAUNCH_AMBIGUOUS", "BROWSER_TARGET_CLOSED",
    "BROWSER_TIMEOUT", "BROWSER_UNKNOWN_ERROR",
))


def classify_browser_error(exc, phase):
    # Only classify recognizable signatures; these are reports, not proof of
    # the underlying OS policy or cause. Never publish the inspected text.
    try:
        message = str(exc)[:16384]
    except Exception:
        return "BROWSER_UNKNOWN_ERROR"
    if type(exc) is RuntimeError and message in BROWSER_ASSERTION_CODES:
        return message
    signatures = set()
    if "ERR_BLOCKED_BY_ADMINISTRATOR" in message:
        signatures.add("BROWSER_POLICY_BLOCKED")
    if phase == "BROWSER_LAUNCH":
        if "Chromium sandboxing failed!" in message or "No usable sandbox!" in message:
            signatures.add("SANDBOX_UNAVAILABLE_REPORTED")
        if re.search(r"Failed to move to new namespace:[^\r\n]{0,512}Operation not permitted", message):
            signatures.add("NAMESPACE_DENIAL_REPORTED")
        if re.search(r"error while loading shared libraries:[^\r\n]{0,512}cannot open shared object file", message):
            signatures.add("SHARED_LIBRARY_MISSING_REPORTED")
    if len(signatures) > 1:
        return "BROWSER_LAUNCH_AMBIGUOUS"
    if signatures:
        return next(iter(signatures))
    if type(exc).__name__ == "TargetClosedError":
        return "BROWSER_TARGET_CLOSED"
    if isinstance(exc, TimeoutError) or type(exc).__name__ == "TimeoutError":
        return "BROWSER_TIMEOUT"
    return "BROWSER_UNKNOWN_ERROR"


class BrowserDiagnostic(RuntimeError):
    """Safe terminal code; the original exception remains the private cause."""
    def __init__(self, code):
        super().__init__(code if code in BROWSER_ERROR_CODES else "BROWSER_UNKNOWN_ERROR")


@contextmanager
def browser_phase(name):
    require(name in BROWSER_PHASES, "DIAGNOSTIC_PHASE_INVALID")
    print(f"PHASE_ENTER: {name}", flush=True)
    try:
        yield
    except BrowserDiagnostic:
        raise
    except Exception as exc:
        code = classify_browser_error(exc, name)
        print(f"PHASE_BLOCKED: {name} {code}", file=sys.stderr, flush=True)
        raise BrowserDiagnostic(code) from exc
    else:
        print(f"PHASE_PASS: {name}", flush=True)


@contextmanager
def preserving_cleanup(name, action):
    """Do not let a secondary cleanup exception replace a primary failure."""
    require(name in BROWSER_PHASES, "DIAGNOSTIC_PHASE_INVALID")
    try:
        yield
    except BaseException:
        primary = sys.exc_info()
        try:
            with browser_phase(name):
                action(*primary)
        except Exception:
            print(f"CLEANUP_SECONDARY: {name}", file=sys.stderr, flush=True)
        raise
    else:
        with browser_phase(name):
            action(None, None, None)


def stop_browser_server(server):
    server.terminate()
    try: server.wait(timeout=8)
    except subprocess.TimeoutExpired: server.kill(); server.wait(timeout=3)


def browser_check(evidence, work):
    with browser_phase("BROWSER_SETUP"):
        from factory import dashboard as d
        from playwright.sync_api import sync_playwright
        from urllib.request import urlopen
    # Use a private log; no raw browser/server logs go to public artifacts.
    with browser_phase("SERVER_LOG_OPEN"):
        log = (work / "server.log").open("w")
    with preserving_cleanup("SERVER_LOG_CLOSE", lambda *_: log.close()):
        with browser_phase("SERVER_START"):
            server = subprocess.Popen([sys.executable, "-m", "streamlit", "run", "factory/dashboard.py",
                "--server.address=127.0.0.1", f"--server.port={PORT}", "--server.headless=true",
                "--server.fileWatcherType=none", "--browser.gatherUsageStats=false"], stdout=log, stderr=subprocess.STDOUT)
        with preserving_cleanup("SERVER_STOP", lambda *_: stop_browser_server(server)):
            with browser_phase("SERVER_HEALTH"):
                deadline = time.monotonic() + 20
                while time.monotonic() < deadline:
                    require(server.poll() is None, "SERVER_EXITED")
                    try:
                        with urlopen(ORIGIN + "/_stcore/health", timeout=1) as response:
                            if response.status == 200: break
                    except OSError: time.sleep(0.2)
                else: require(False, "SERVER_HEALTH_TIMEOUT")
            with browser_phase("PLAYWRIGHT_START"):
                manager = sync_playwright()
                pw = manager.__enter__()
            with preserving_cleanup("PLAYWRIGHT_EXIT", manager.__exit__):
                with browser_phase("BROWSER_LAUNCH"):
                    # Require sandbox support; never retry with --no-sandbox.
                    browser = pw.chromium.launch(executable_path=str(work / "chrome-linux64/chrome"), headless=True, chromium_sandbox=True,
                        args=["--disable-background-networking", "--disable-sync", "--no-first-run", "--disable-component-update"], timeout=20000)
                with preserving_cleanup("BROWSER_CLOSE", lambda *_: browser.close()):
                    with browser_phase("BROWSER_VERSION"):
                        require(browser.version == BROWSER_VERSION, "BROWSER_VERSION")
                    with browser_phase("CONTEXT_CREATE"):
                        context = browser.new_context(viewport={"width":390,"height":844}, device_scale_factor=1,
                            is_mobile=True, has_touch=True, service_workers="block")
                    with browser_phase("PAGE_CREATE"):
                        page = context.new_page(); page.set_default_timeout(10000)
                    with browser_phase("OBSERVERS"):
                        events = {"requests":0,"websockets":0,"nonlocal":0,"page_errors":0}
                        def observe(kind, url):
                            events[kind] += 1
                            if not allowed_url(url): events["nonlocal"] += 1
                        context.on("request", lambda r: observe("requests", r.url))
                        page.on("websocket", lambda ws: observe("websockets", ws.url))
                        def page_error(_): events["page_errors"] += 1
                        page.on("pageerror", page_error)
                    with browser_phase("NAVIGATION"):
                        page.goto(ORIGIN, wait_until="domcontentloaded", timeout=20000)
                    with browser_phase("PAGE_READY"):
                        page.get_by_role("combobox").nth(1).wait_for(timeout=15000)
                    cases = 0; long_fields = 0
                    for i, (scenario, expected, freshness, problems) in enumerate((*CASES, CASES[0])):
                        with browser_phase("CASE_SELECT"):
                            snapshot, status = d.snapshot_for(scenario)
                            require(snapshot["current_authority"] == "held" and snapshot["eligible_for_execution"] is False, "PROJECTION_AUTHORITY")
                            choose(page, 0, scenario)
                        for view in VIEWS:
                            with browser_phase("VIEW_CHECK"):
                                choose(page, 1, view)
                                long_fields += wait_case(page, view, expected, freshness, problems, snapshot, status)
                                cases += 1
                                require(not events["nonlocal"] and not events["page_errors"], "BROWSER_NETWORK_OR_PAGE_ERROR")
                            if i == 0 or (i == 4 and view == "Attention"):
                                with browser_phase("SCREENSHOT"):
                                    name = f"reference-{view.lower()}.png" if i == 0 else "changed-stale-attention.png"
                                    page.screenshot(path=str(evidence / name), full_page=True, timeout=10000)
                    with browser_phase("BROWSER_COVERAGE"):
                        require(cases == 40 and long_fields > 0 and events["requests"] > 0 and events["websockets"] > 0, "BROWSER_COVERAGE")
                    with browser_phase("CONTEXT_CLOSE"):
                        context.close()
                    with browser_phase("BROWSER_RESULT"):
                        require(not events["nonlocal"] and not events["page_errors"], "BROWSER_NETWORK_OR_PAGE_ERROR")
                        return {"browser_version":browser.version,"view_scenario_checks":cases,"long_fields_checked":long_fields, **events}


def extract_browser(archive, destination):
    """Extract official pinned CfT archive as an ordinary user, no traversal,
    symlinks, setuid files or unexpected roots. Bound decompressed size/count.
    The digest records retrieved bytes; no separately trusted browser hash yet.
    """
    require(0 < archive.stat().st_size <= 250_000_000, "BROWSER_ARCHIVE_SIZE")
    with zipfile.ZipFile(archive) as z:
        files = z.infolist()
        require(0 < len(files) <= 4096 and sum(f.file_size for f in files) <= 1_000_000_000, "BROWSER_UNPACK_LIMIT")
        seen = set()
        for f in files:
            path = PurePosixPath(f.filename)
            mode = f.external_attr >> 16
            require(path.parts and path.parts[0] == "chrome-linux64" and not path.is_absolute()
                and ".." not in path.parts and "\\" not in f.filename and str(path) not in seen
                and stat.S_IFMT(mode) in (0, stat.S_IFREG, stat.S_IFDIR)
                and not mode & (stat.S_ISUID | stat.S_ISGID), "BROWSER_UNSAFE_ARCHIVE")
            seen.add(str(path))
        for f in files:
            out = Path(z.extract(f, destination))
            if not f.is_dir(): out.chmod((f.external_attr >> 16) & 0o777 or 0o600)
    chrome = destination / "chrome-linux64/chrome"
    require(chrome.is_file() and os.access(chrome, os.X_OK), "BROWSER_EXECUTABLE")
    with archive.open("rb") as f:
        (destination / "browser.sha256").write_text(hashlib.file_digest(f, "sha256").hexdigest()+"\n")


def run(evidence, work):
    # Preparation already checked immutable bytes. Recheck runtime settings,
    # run real AppTest, then launch actual browser. Any failure stops.
    assert_isolated()
    assert_no_inherited_sockets()
    require(sys.version_info[:3] == (3, 13, 5), "PYTHON_VERSION")
    require(importlib.metadata.version("streamlit") == "1.51.0", "STREAMLIT_VERSION")
    require(importlib.metadata.version("playwright") == "1.57.0", "PLAYWRIGHT_VERSION")
    require(importlib.metadata.version("pytest") == "9.0.2", "PYTEST_VERSION")
    result = {"candidate":HEAD,"telemetry_effective":False,"isolation":"loopback-only",
              "python":"3.13.5","harness_commit":(work / "harness.sha").read_text().strip(),
              "lock_sha256":hashlib.sha256((work / "requirements.lock").read_bytes()).hexdigest(),"dependencies":sorted(f"{d.metadata['Name']}=={d.version}" for d in importlib.metadata.distributions()),
              "tracer_version":subprocess.check_output(["strace", "--version"], text=True).splitlines()[0],
              "browser_archive_sha256": (work / "browser.sha256").read_text().strip()}
    result["apptest"] = run_apptest()
    result["browser"] = browser_check(evidence, work)
    (evidence / "summary.json").write_text(json.dumps(result, indent=2) + "\n")


def checked_trace(path, work):
    require(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= MAX_TRACE_BYTES, "TRACE_SIZE")
    with path.open(encoding="utf-8", errors="strict") as trace: counts = trace_counts(trace, work)
    require(counts["ip_loopback"] > 0 and counts["ip_nonloopback"] == 0 and counts["ip_unparsed"] == 0 and counts["unexpected_family"] == 0, "TRACE_NONLOCAL_OR_UNKNOWN")
    return counts


def finish_trace(path, summary, work=None):
    counts = checked_trace(path, work)
    data = json.loads(summary.read_text())
    data["network_syscall_observation"] = counts
    data["status"] = "passed"
    summary.write_text(json.dumps(data, indent=2) + "\n")


def normalized_dependencies(rows, lock=False):
    result = {}
    for row in rows:
        if lock and (not row.strip() or row.startswith("#")): continue
        pattern = r"([A-Za-z0-9_.-]+)==([A-Za-z0-9_.+!-]+)" + (r" --hash=sha256:[0-9a-f]{64}" if lock else "")
        match = re.fullmatch(pattern, row)
        require(match, "EVIDENCE_DEPENDENCIES")
        name = re.sub(r"[-_.]+", "-", match[1]).lower()
        require(name not in result, "EVIDENCE_DUPLICATE_DEPENDENCY")
        result[name] = match[2]
    return result


def verify_png(path, *, metadata_free=False):
    # Strict PNG chunk framing/CRC, no ancillary data other than known harmless
    # color metadata (no text, EXIF, compressed metadata or trailing bytes).
    # Pillow verifies and fully decodes the bounded image after the framing check.
    from PIL import Image
    raw = path.read_bytes()
    require(raw.startswith(b"\x89PNG\r\n\x1a\n"), "EVIDENCE_PNG")
    pos, chunks = 8, []
    allowed = {b"IHDR", b"IDAT", b"IEND"}
    if not metadata_free: allowed |= {b"sRGB", b"gAMA", b"cHRM", b"pHYs"}
    fixed = {b"IHDR":13,b"IEND":0,b"sRGB":1,b"gAMA":4,b"cHRM":32,b"pHYs":9}
    while pos < len(raw):
        require(len(raw)-pos >= 12, "EVIDENCE_PNG_TRUNCATED")
        size, kind = struct.unpack_from(">I4s", raw, pos)
        end = pos + 12 + size
        require(end <= len(raw) and kind in allowed and (kind not in fixed or size == fixed[kind]), "EVIDENCE_PNG_CHUNK")
        require(kind == b"IDAT" or kind not in chunks, "EVIDENCE_PNG_DUPLICATE")
        require(zlib.crc32(raw[pos+4:end-4]) & 0xffffffff == struct.unpack_from(">I",raw,end-4)[0], "EVIDENCE_PNG_CRC")
        chunks.append(kind); pos=end
        if kind == b"IEND": break
    require(pos == len(raw) and chunks[0:1] == [b"IHDR"] and chunks[-1:] == [b"IEND"] and b"IDAT" in chunks, "EVIDENCE_PNG_STRUCTURE")
    width,height,depth,color = struct.unpack_from(">IIBB",raw,16)
    require(width == 390 and 0 < height <= 20000 and width*height <= 7_800_000 and depth == 8 and color in (2,6), "EVIDENCE_PNG_DIMENSIONS")
    with Image.open(path) as im:
        require(im.format == "PNG" and im.size == (width,height) and getattr(im,"n_frames",1) == 1, "EVIDENCE_PNG_FORMAT")
        im.verify()
    with Image.open(path) as im: im.load()


def strict_object(pairs):
    result = {}
    for key,value in pairs:
        require(key not in result, "EVIDENCE_DUPLICATE_KEY"); result[key]=value
    return result


def count(value, minimum=0, maximum=1_000_000):
    return type(value) is int and minimum <= value <= maximum


def verify_evidence(directory, lock=None, harness_commit=None, browser_digest=None, bootstrap=None, trace_path=None, work=None, *, metadata_free=False):
    require({p.name for p in directory.iterdir()} == ALLOWED_OUTPUTS, "EVIDENCE_FILES")
    require(all(p.is_file() and not p.is_symlink() for p in directory.iterdir()), "EVIDENCE_FILE_TYPE")
    require(sum(p.stat().st_size for p in directory.iterdir()) <= MAX_EVIDENCE_BYTES, "EVIDENCE_SIZE")
    for name in SCREENSHOTS: verify_png(directory / name, metadata_free=metadata_free)
    require(lock is not None and re.fullmatch(r"[0-9a-f]{40}", harness_commit or "") and re.fullmatch(r"[0-9a-f]{64}", browser_digest or "") and harness_commit != "0"*40 and browser_digest != "0"*64, "EVIDENCE_CONTEXT")
    data = json.loads((directory / "summary.json").read_text(), object_pairs_hook=strict_object)
    require(set(data) == {"candidate","telemetry_effective","isolation","python","harness_commit","lock_sha256","dependencies","tracer_version","browser_archive_sha256","apptest","browser","network_syscall_observation","status"}, "EVIDENCE_SCHEMA")
    require(data.get("status") == "passed" and data.get("candidate") == HEAD and data["telemetry_effective"] is False and data["isolation"] == "loopback-only" and data["python"] == "3.13.5", "EVIDENCE_STATUS")
    require(data["harness_commit"] == harness_commit and data["lock_sha256"] == hashlib.sha256(lock.read_bytes()).hexdigest() and data["browser_archive_sha256"] == browser_digest, "EVIDENCE_HASH_BINDING")
    approved = normalized_dependencies(lock.read_text().splitlines(), lock=True)
    require(len(approved) == 43 and "pip" not in approved, "EVIDENCE_LOCK")
    # Only pip from the newly bootstrapped venv; captured by outer driver before installation.
    require(bootstrap is not None and re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", bootstrap), "EVIDENCE_BOOTSTRAP")
    require(type(data["dependencies"]) is list and len(data["dependencies"]) == 44 and normalized_dependencies(data["dependencies"]) == {**approved,"pip":bootstrap}, "EVIDENCE_DEPENDENCIES")
    installed = [f"{d.metadata['Name']}=={d.version}" for d in importlib.metadata.distributions()]
    require(normalized_dependencies(installed) == {**approved,"pip":bootstrap}, "EVIDENCE_INSTALLED_DEPENDENCIES")
    require(re.fullmatch(r"strace -- version [0-9.]+", data["tracer_version"]), "EVIDENCE_TRACER")
    app = data["apptest"]
    require(set(app) == {"passed","skipped","actual_widget_test"} and count(app["passed"],55,55) and count(app["skipped"],0,0) and app["actual_widget_test"] is True, "EVIDENCE_APPTEST")
    browser = data["browser"]
    require(set(browser) == {"browser_version","view_scenario_checks","long_fields_checked","requests","websockets","nonlocal","page_errors"} and browser["browser_version"] == BROWSER_VERSION and count(browser["view_scenario_checks"],40,40) and all(count(browser[k],0,0) for k in ("nonlocal","page_errors")) and all(count(browser[k],1) for k in ("long_fields_checked","requests","websockets")), "EVIDENCE_BROWSER")
    trace = data["network_syscall_observation"]
    keys = set(trace_counts([])); zeros = ("ip_nonloopback","ip_unparsed","unexpected_family")
    require(set(trace) == keys and all(count(v,0,MAX_TRACE_BYTES) for v in trace.values()) and trace["ip_loopback"] > 0 and trace["lines"] > 0 and all(count(trace[k],0,0) for k in zeros), "EVIDENCE_TRACE")
    require(trace_path is not None and work is not None and checked_trace(trace_path, work) == trace, "EVIDENCE_TRACE_BINDING")
    if metadata_free: print("SANITIZED_EVIDENCE_PASS")
    else: print("RAW_EVIDENCE_VALIDATED")


def export_evidence(directory, destination, *context):
    """Publish only newly encoded pixels, never original browser PNG bytes.

    Validate raw evidence first, then validate the fresh allowlisted directory
    and its total size. A failed export stays private; the driver moves only
    the fully validated output. This removes non-pixel payloads, not secrets
    visible in the image itself.
    """
    from PIL import Image
    verify_evidence(directory, *context)
    destination.mkdir(mode=0o700, exist_ok=False)
    for name in sorted(SCREENSHOTS):
        with Image.open(directory / name) as source:
            source.load()
            require(source.mode in ("RGB", "RGBA"), "EVIDENCE_PNG_FORMAT")
            clean = Image.new(source.mode, source.size)
            clean.paste(source)
            clean.save(destination / name, format="PNG")
    (destination / "summary.json").write_bytes((directory / "summary.json").read_bytes())
    verify_evidence(destination, *context, metadata_free=True)


class HarnessSelfTests(unittest.TestCase):
    def test_urls(self):
        for url in (ORIGIN, ORIGIN+"/_stcore/health", "ws://127.0.0.1:8765/_stcore/stream", "data:image/png;base64,x", "about:blank", "blob:"+ORIGIN+"/x"):
            self.assertTrue(allowed_url(url), url)
        for url in ("https://example.com", "http://127.0.0.1:8766", "http://127.0.0.1.evil:8765", "http://user:pass@127.0.0.1:8765", "blob:https://example.com/x", "file:///tmp/x", "http://127.0.0.1:bad"):
            self.assertFalse(allowed_url(url), url)
    def test_trace(self):
        sample = ['23 connect(5, {sa_family=AF_INET, sin_port=htons(8765), sin_addr=inet_addr("127.0.0.1")}, 16) = 0',
            '24 connect(7, {sa_family=AF_INET6, sin6_port=htons(53), sin6_addr=inet_pton(AF_INET6, "2001:db8::1", &x)}, 28) = -1 ENETUNREACH',
            '25 sendto(8, ""..., 20, 0, {sa_family=AF_INET, sin_addr=inet_addr("192.0.2.1")}, 16 <unfinished ...>',
            '25 <... sendto resumed>) = -1 ENETUNREACH',
            '26 connect(9, {sa_family=AF_UNIX, sun_path=""...}, 12) = 0',
            '27 connect(9, {sa_family=AF_INET6, sin6_addr=inet_pton(AF_INET6, "::ffff:127.0.0.1", &x)}, 28) = 0',
            '28 connect(5, {sa_family=AF_INET, ...}, 16) = -1 EINVAL',
            '29 connect(5, {sa_family=AF_INET6, <unfinished ...>']
        expected = trace_counts([])
        expected.update(ip_loopback=2, ip_nonloopback=2, ip_unparsed=3, lines=8)
        self.assertEqual(trace_counts(sample), expected)
    def test_ipv6_and_mapped(self):
        self.assertTrue(loopback_ip("::1")); self.assertTrue(loopback_ip("::ffff:127.0.0.1"))
        self.assertFalse(loopback_ip("::ffff:192.0.2.1")); self.assertFalse(loopback_ip("invalid"))
    def test_empty_trace_cannot_qualify(self):
        self.assertEqual(trace_counts([])["ip_loopback"], 0)
    def test_unexpected_family(self):
        self.assertEqual(trace_counts(['1 connect(5, {sa_family=AF_VSOCK, svm_port=1}, 16) = -1 EINVAL'])["unexpected_family"],1)
    def test_unsafe_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp); z=d/"bad.zip"
            with zipfile.ZipFile(z,"w") as f: f.writestr("chrome-linux64/../escape", "no")
            with self.assertRaisesRegex(RuntimeError,"BROWSER_UNSAFE_ARCHIVE"): extract_browser(z,d)
            self.assertFalse((d/"escape").exists())
    def test_safe_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp); z=d/"ok.zip"
            entry=zipfile.ZipInfo("chrome-linux64/chrome"); entry.create_system=3; entry.external_attr=(stat.S_IFREG|0o755)<<16
            with zipfile.ZipFile(z,"w") as f: f.writestr(entry,"fixture")
            extract_browser(z,d)
            self.assertEqual((d/"chrome-linux64/chrome").read_text(),"fixture")
            self.assertEqual((d/"browser.sha256").read_text().strip(),hashlib.sha256(z.read_bytes()).hexdigest())
    def test_trace_failure_blocks_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp); trace=d/"network.trace"; summary=d/"summary.json"
            summary.write_text('{}')
            for contents in ('', '1 connect(1, {sa_family=AF_INET, sin_addr=inet_addr("192.0.2.1")}, 16) = -1 ENETUNREACH\n', '1 connect(1, {sa_family=AF_INET, ...}, 16) = -1 EINVAL\n'):
                trace.write_text(contents)
                with self.assertRaises(RuntimeError): finish_trace(trace,summary)
                self.assertEqual(summary.read_text(),'{}')
    def test_evidence_unexpected_file_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp); (d/"network.trace").write_text('not public')
            with self.assertRaisesRegex(RuntimeError,"EVIDENCE_FILES"): verify_evidence(d)
    def test_trace_opaque_destinations_fail_with_valid_loopback(self):
        loop = '1 connect(5, {sa_family=AF_INET, sin_addr=inet_addr("127.0.0.1")}, 16) = 0'
        bad = ['2 connect(5, 0xdeadbeef, 16) = -1 EFAULT',
               '2 sendmsg(5, 0xdeadbeef, 0) = -1 EFAULT',
               '2 sendto(5, "x", 1, 0, {sa_family=0x28, sa_data="x"}, 16) = -1 EINVAL',
               '2 sendto(5, "x", 1, 0, NULL, 16) = -1 EINVAL',
               '2 <... connect resumed>) = 0',
               '2 connect(5, {sa_family=AF_INET, sin_addr=inet_addr("127.0.0.1")}, 16 <unfinished ...>',
               '2 sendmsg(5, {msg_name=0x123, msg_namelen=16}, 0) = -1 EFAULT',
               '2 sendmmsg(5, [], 1, 0) = -1 EFAULT']
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp); trace=d/"trace"; summary=d/"summary.json"
            for line in bad:
                with self.subTest(line=line):
                    trace.write_text(loop+"\n"+line+"\n"); summary.write_text('{}')
                    with self.assertRaisesRegex(RuntimeError,"TRACE_NONLOCAL_OR_UNKNOWN"): finish_trace(trace,summary,d)
                    self.assertEqual(summary.read_text(),'{}')
    def test_trace_local_ipc_connected_batch_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp); local = d/"local.sock"
            records = [f'1 connect(9, {{sa_family=AF_UNIX, sun_path="{local}"}}, 32) = 0',
                       '2 connect(9, {sa_family=AF_UNIX, sun_path=@"private"}, 12) = 0',
                       '3 sendto(5, "x", 1, 0, NULL, 0) = 1',
                       '3 sendmsg(5, {msg_name=NULL, msg_namelen=0, msg_control=[{cmsg_len=20, cmsg_level=SOL_SOCKET, cmsg_type=SCM_RIGHTS, cmsg_data=[8]}], msg_controllen=24}, 0) = 1',
                       '4 sendmmsg(5, [{msg_hdr={msg_name=NULL, msg_namelen=0, msg_controllen=0}, msg_len=1}], 1, 0) = 1',
                       '5 connect(5, {sa_family=AF_INET, sin_addr=inet_addr("127.0.0.1")}, 16 <unfinished ...>',
                       '5 <... connect resumed>) = 0',
                       '6 connect(5, {sa_family=AF_NETLINK, nl_pid=0, nl_groups=0}, 12) = 0']
            result=trace_counts(records,d)
            self.assertEqual([result[k] for k in ("ip_unparsed","unexpected_family","ip_nonloopback","ip_loopback","ipc_private","ipc_abstract","ipc_kernel","ipc_rights","connected_send")],[0,0,0,1,1,1,1,1,3])
            for path in ('/run/system.sock', str(d/'..'/'elsewhere.sock'), str(d)+'-other/local.sock'):
                self.assertEqual(trace_counts([f'1 connect(9, {{sa_family=AF_UNIX, sun_path="{path}"}}, 32) = -1 ENOENT'],d)["ip_unparsed"],1)
    def test_inherited_socket_denied(self):
        assert_no_inherited_sockets()
        with socket.socket():
            with self.assertRaisesRegex(RuntimeError,"PREFLIGHT_INHERITED_SOCKET"): assert_no_inherited_sockets()
    def evidence_fixture(self, directory):
        from PIL import Image
        for name in SCREENSHOTS: Image.new("RGB",(390,844),"white").save(directory/name)
        lock = Path(__file__).resolve().parent / "requirements-factory-ui.lock"
        if not lock.is_file(): lock = Path(__file__).resolve().parents[1] / "requirements.lock"
        approved = normalized_dependencies(lock.read_text().splitlines(),lock=True)
        data = {"candidate":HEAD,"telemetry_effective":False,"isolation":"loopback-only","python":"3.13.5",
                "harness_commit":"1"*40,"lock_sha256":hashlib.sha256(lock.read_bytes()).hexdigest(),"browser_archive_sha256":"2"*64,
                "dependencies":[f"{k}=={v}" for k,v in {**approved,"pip":"25.1.1"}.items()],"tracer_version":"strace -- version 6.8",
                "apptest":{"passed":55,"skipped":0,"actual_widget_test":True},
                "browser":{"browser_version":BROWSER_VERSION,"view_scenario_checks":40,"long_fields_checked":8,"requests":10,"websockets":1,"nonlocal":0,"page_errors":0},
                "network_syscall_observation":{**trace_counts([]),"ip_loopback":2,"lines":2},"status":"passed"}
        # Private trace outside the artifact directory, as in the shell driver.
        trace = directory.parent / (directory.name + ".private.trace")
        trace.write_text('1 connect(5, {sa_family=AF_INET, sin_addr=inet_addr("127.0.0.1")}, 16) = 0\n'*2)
        self.addCleanup(trace.unlink, missing_ok=True)
        return data,(directory,lock,"1"*40,"2"*64,"25.1.1",trace,directory)
    def test_evidence_rejects_truncated_png_and_trailing_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp); data,args=self.evidence_fixture(d); (d/"summary.json").write_text(json.dumps(data))
            verify_evidence(*args)
            image=d/next(iter(SCREENSHOTS)); original=image.read_bytes()
            for raw in (original[:24],original+b"extra",original[:50]+bytes([original[50]^1])+original[51:]):
                image.write_bytes(raw)
                with self.assertRaises(RuntimeError): verify_evidence(*args)
    def test_export_reencodes_pixels_and_discards_idat_payload(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            raw=Path(tmp)/"raw"; raw.mkdir(); clean=Path(tmp)/"export"
            data,args=self.evidence_fixture(raw); (raw/"summary.json").write_text(json.dumps(data))
            names=sorted(SCREENSHOTS); path=raw/names[0]
            original=path.read_bytes(); marker=b"SFUI-02a-SYNTHETIC-MARKER"
            pos=original.index(b"IDAT")-4
            size=struct.unpack_from(">I",original,pos)[0]; end=pos+12+size
            payload=original[pos+8:end-4]+marker; chunk=b"IDAT"+payload
            path.write_bytes(original[:pos]+struct.pack(">I",len(payload))+chunk+struct.pack(">I",zlib.crc32(chunk)&0xffffffff)+original[end:])
            # A valid image with permitted ancillary metadata must also export
            # only pixels. Use RGBA to verify alpha is preserved.
            meta=raw/names[1]; Image.new("RGBA",(390,844),(19,42,73,123)).save(meta)
            value=meta.read_bytes(); payload=b"sRGB\x00"
            meta.write_bytes(value[:33]+struct.pack(">I",1)+payload+struct.pack(">I",zlib.crc32(payload)&0xffffffff)+value[33:])
            before={p.name:p.read_bytes() for p in raw.iterdir()}
            verify_evidence(*args)  # original decoder accepts the extra IDAT bytes
            export_evidence(raw,clean,*args[1:])
            self.assertIn(marker,before[path.name]); self.assertNotIn(marker,(clean/path.name).read_bytes())
            self.assertNotEqual(before[path.name],(clean/path.name).read_bytes())
            self.assertEqual(before,{p.name:p.read_bytes() for p in raw.iterdir()})
            self.assertEqual({p.name for p in clean.iterdir()},ALLOWED_OUTPUTS)
            self.assertEqual((clean/"summary.json").read_bytes(),before["summary.json"])
            for name in SCREENSHOTS:
                verify_png(clean/name,metadata_free=True)
                with Image.open(raw/name) as source, Image.open(clean/name) as output:
                    self.assertEqual((source.mode,source.size,source.tobytes()),(output.mode,output.size,output.tobytes()))
                    self.assertEqual(output.info,{})
            self.assertLessEqual(sum(p.stat().st_size for p in clean.iterdir()),MAX_EVIDENCE_BYTES)
            with self.assertRaises(FileExistsError): export_evidence(raw,clean,*args[1:])

    def test_export_rejects_invalid_raw_and_oversized_output(self):
        from PIL import Image
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            raw=Path(tmp)/"raw"; raw.mkdir(); clean=Path(tmp)/"export"
            data,args=self.evidence_fixture(raw); (raw/"summary.json").write_text(json.dumps(data))
            path=raw/sorted(SCREENSHOTS)[0]; original=path.read_bytes()
            path.write_bytes(original[:24])
            with self.assertRaises(RuntimeError): export_evidence(raw,clean,*args[1:])
            self.assertFalse(clean.exists())
            for name in SCREENSHOTS: Image.new("RGB",(390,844),"white").save(raw/name,optimize=True)
            raw_size=sum(p.stat().st_size for p in raw.iterdir())
            # Source fits; default re-encoding exceeds this synthetic budget.
            with patch.object(sys.modules[__name__],"MAX_EVIDENCE_BYTES",raw_size):
                with self.assertRaisesRegex(RuntimeError,"EVIDENCE_SIZE"): export_evidence(raw,clean,*args[1:])
            self.assertGreater(sum(p.stat().st_size for p in clean.iterdir()),raw_size)

    def test_evidence_rejects_unbound_duplicate_and_typed_values(self):
        import copy
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp); valid,args=self.evidence_fixture(d); summary=d/"summary.json"
            variants=[{"dependencies":["unrelated-package==1"]*43}, {"dependencies":["unrelated-package==1"]*44},
                      {"harness_commit":"0"*40},{"lock_sha256":"0"*64},{"browser_archive_sha256":"0"*64},
                      {"dependencies":[*valid["dependencies"][:-1],"pip==999.0"]}]
            for changes in variants:
                summary.write_text(json.dumps({**valid,**changes}))
                with self.assertRaises(RuntimeError): verify_evidence(*args)
            for key,value in (("requests",True),("websockets",-1),("nonlocal",False)):
                invalid=copy.deepcopy(valid); invalid["browser"][key]=value; summary.write_text(json.dumps(invalid))
                with self.assertRaises(RuntimeError): verify_evidence(*args)
            invalid=copy.deepcopy(valid); invalid["network_syscall_observation"]["ip_loopback"]=True; summary.write_text(json.dumps(invalid))
            with self.assertRaises(RuntimeError): verify_evidence(*args)
            invalid=copy.deepcopy(valid); invalid["network_syscall_observation"]["ip_loopback"]=3; summary.write_text(json.dumps(invalid))
            with self.assertRaisesRegex(RuntimeError,"EVIDENCE_TRACE_BINDING"): verify_evidence(*args)
            summary.write_text(json.dumps(valid)); verify_evidence(*args)
    def test_exact_display_rejects_mixed_states(self):
        expected=[["caption","Historical acceptance"],["text","Unknown"],["caption","Evidence confidence"],["text","unknown"]]
        require_display(expected,expected)
        stale=[["caption","Historical acceptance"],["text","recorded-owner-accepted"],["caption","Evidence confidence"],["text","matched-frozen-owner-attestation"],["link","https://github.com/old"]]
        for actual in (expected+stale, expected+[["link","https://github.com/old"]], expected[:-1], expected+expected, list(reversed(expected))):
            with self.assertRaisesRegex(RuntimeError,"MOBILE_CONTRADICTORY_OR_MISSING_EVIDENCE"): require_display(actual,expected)
    def test_expected_cases(self):
        self.assertEqual(len(CASES)*len(VIEWS),35); self.assertEqual(len(ALLOWED_OUTPUTS),7)


class BrowserDiagnosticTests(unittest.TestCase):
    """Synthetic only: patch every server, Playwright and HTTP entry point."""
    def setUp(self):
        from contextlib import ExitStack, redirect_stdout, redirect_stderr
        from io import StringIO
        from types import ModuleType, SimpleNamespace
        from unittest.mock import MagicMock, patch
        self.stack = ExitStack(); self.addCleanup(self.stack.close)
        self.work = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.output = self.stack.enter_context(redirect_stdout(StringIO()))
        self.errors = self.stack.enter_context(redirect_stderr(StringIO()))
        fake_factory = ModuleType("factory")
        fake_factory.dashboard = SimpleNamespace(snapshot_for=lambda _: ({"current_authority":"held","eligible_for_execution":False}, {}))
        self.stack.enter_context(patch.dict(sys.modules, {"factory": fake_factory}))
        self.server = MagicMock(); self.server.poll.return_value = None
        self.spawn = self.stack.enter_context(patch("subprocess.Popen", return_value=self.server))
        self.health = self.stack.enter_context(patch("urllib.request.urlopen"))
        self.health.return_value.__enter__.return_value.status = 200
        self.manager = MagicMock()
        self.playwright = self.stack.enter_context(patch("playwright.sync_api.sync_playwright", return_value=self.manager))
        self.launch = self.manager.__enter__.return_value.chromium.launch
        self.browser = self.launch.return_value; self.browser.version = BROWSER_VERSION
        self.context = self.browser.new_context.return_value
        self.page = self.context.new_page.return_value
        self.context.on.side_effect = lambda kind, callback: callback(SimpleNamespace(url=ORIGIN)) if kind == "request" else None
        self.page.on.side_effect = lambda kind, callback: callback(SimpleNamespace(url="ws://127.0.0.1:8765/_stcore/stream")) if kind == "websocket" else None
        self.choose = self.stack.enter_context(patch.object(sys.modules[__name__], "choose"))
        self.check = self.stack.enter_context(patch.object(sys.modules[__name__], "wait_case", return_value=1))

    def verify_failure(self, phase, code, original):
        with self.assertRaisesRegex(BrowserDiagnostic, "^" + code + "$") as caught:
            browser_check(self.work, self.work)
        self.assertIs(caught.exception.__cause__, original)
        self.assertIn(f"PHASE_ENTER: {phase}\n", self.output.getvalue())
        self.assertNotIn(f"PHASE_PASS: {phase}\n", self.output.getvalue())
        self.assertIn(f"PHASE_BLOCKED: {phase} {code}\n", self.errors.getvalue())
        self.assertNotIn("SENSITIVE_SENTINEL", self.output.getvalue() + self.errors.getvalue() + str(caught.exception))
        self.assertFalse((self.work / "summary.json").exists())
        self.assertEqual(self.launch.call_count, 1)
        self.assertEqual(self.launch.call_args.kwargs, {
            "executable_path":str(self.work / "chrome-linux64/chrome"),"headless":True,"chromium_sandbox":True,
            "args":["--disable-background-networking","--disable-sync","--no-first-run","--disable-component-update"],"timeout":20000})
        self.server.terminate.assert_called_once_with()
        self.manager.__exit__.assert_called_once()

    def test_launch_reports_sandbox_without_payload(self):
        from playwright._impl._errors import TargetClosedError
        original = TargetClosedError("BrowserType.launch: Chromium sandboxing failed!\nSENSITIVE_SENTINEL /private/profile")
        self.launch.side_effect = original
        self.verify_failure("BROWSER_LAUNCH", "SANDBOX_UNAVAILABLE_REPORTED", original)
        self.browser.new_context.assert_not_called(); self.browser.close.assert_not_called()

    def test_navigation_target_closed_reports_phase_not_payload(self):
        from playwright._impl._errors import TargetClosedError
        original = TargetClosedError("SENSITIVE_SENTINEL https://private.example/token")
        self.page.goto.side_effect = original
        self.verify_failure("NAVIGATION", "BROWSER_TARGET_CLOSED", original)
        self.browser.close.assert_called_once_with()
        self.check.assert_not_called(); self.page.screenshot.assert_not_called()

    def test_context_creation_failure_stops_before_page(self):
        original = RuntimeError("SENSITIVE_SENTINEL")
        self.browser.new_context.side_effect = original
        self.verify_failure("CONTEXT_CREATE", "BROWSER_UNKNOWN_ERROR", original)
        self.context.new_page.assert_not_called(); self.browser.close.assert_called_once_with()

    def test_primary_failure_survives_multiple_cleanup_failures(self):
        from playwright._impl._errors import TargetClosedError
        original = TargetClosedError("SENSITIVE_SENTINEL primary")
        self.page.goto.side_effect = original
        self.browser.close.side_effect = RuntimeError("SENSITIVE_SENTINEL browser")
        self.manager.__exit__.side_effect = RuntimeError("SENSITIVE_SENTINEL playwright")
        self.server.terminate.side_effect = RuntimeError("SENSITIVE_SENTINEL server")
        self.verify_failure("NAVIGATION", "BROWSER_TARGET_CLOSED", original)
        for name in ("BROWSER_CLOSE", "PLAYWRIGHT_EXIT", "SERVER_STOP"):
            self.assertIn(f"PHASE_BLOCKED: {name} BROWSER_UNKNOWN_ERROR\n", self.errors.getvalue())
            self.assertIn(f"CLEANUP_SECONDARY: {name}\n", self.errors.getvalue())
        self.assertIn("PHASE_PASS: SERVER_LOG_CLOSE\n", self.output.getvalue())
        self.browser.close.assert_called_once_with()

    def test_cleanup_only_failure_fails_closed(self):
        original = RuntimeError("SENSITIVE_SENTINEL")
        self.browser.close.side_effect = original
        self.verify_failure("BROWSER_CLOSE", "BROWSER_UNKNOWN_ERROR", original)
        self.assertNotIn("CLEANUP_SECONDARY: BROWSER_CLOSE", self.errors.getvalue())
        self.assertEqual(self.check.call_count, 40)
        self.assertEqual(self.page.screenshot.call_count, 6)
        self.context.close.assert_called_once_with()

    def test_success_preserves_browser_result_and_coverage(self):
        result = browser_check(self.work, self.work)
        self.assertEqual(result, {"browser_version":BROWSER_VERSION,"view_scenario_checks":40,"long_fields_checked":40,"requests":1,"websockets":1,"nonlocal":0,"page_errors":0})
        self.assertEqual(self.choose.call_count, 48)
        self.assertEqual(self.check.call_count, 40)
        self.assertEqual({Path(call.kwargs["path"]).name for call in self.page.screenshot.call_args_list}, SCREENSHOTS)
        self.assertEqual(self.page.screenshot.call_count, 6)
        self.assertTrue(all(call.kwargs["full_page"] is True and call.kwargs["timeout"] == 10000 for call in self.page.screenshot.call_args_list))
        self.launch.assert_called_once(); self.assertIs(self.launch.call_args.kwargs["chromium_sandbox"], True)
        self.context.close.assert_called_once_with(); self.browser.close.assert_called_once_with()
        self.manager.__exit__.assert_called_once_with(None,None,None)
        self.server.terminate.assert_called_once_with(); self.server.wait.assert_called_once_with(timeout=8)
        self.assertEqual(self.errors.getvalue(), "")
        self.assertEqual(self.output.getvalue().count("PHASE_PASS: VIEW_CHECK\n"), 40)
        self.assertEqual(self.output.getvalue().count("PHASE_PASS: SCREENSHOT\n"), 6)

    def test_classifier_is_finite_and_phase_specific(self):
        from playwright._impl._errors import TargetClosedError
        examples = (
            (TargetClosedError("No usable sandbox! SENSITIVE_SENTINEL"), "BROWSER_LAUNCH", "SANDBOX_UNAVAILABLE_REPORTED"),
            (TargetClosedError("Failed to move to new namespace: PID namespaces supported, but failed: errno = Operation not permitted"), "BROWSER_LAUNCH", "NAMESPACE_DENIAL_REPORTED"),
            (TargetClosedError("error while loading shared libraries: libsecret.so: cannot open shared object file"), "BROWSER_LAUNCH", "SHARED_LIBRARY_MISSING_REPORTED"),
            (TargetClosedError("No usable sandbox! Failed to move to new namespace: Operation not permitted"), "BROWSER_LAUNCH", "BROWSER_LAUNCH_AMBIGUOUS"),
            (TargetClosedError("No usable sandbox!"), "NAVIGATION", "BROWSER_TARGET_CLOSED"),
            (RuntimeError("Operation not permitted SENSITIVE_SENTINEL"), "BROWSER_LAUNCH", "BROWSER_UNKNOWN_ERROR"),
            (RuntimeError("SENSITIVE_SENTINEL"), "NAVIGATION", "BROWSER_UNKNOWN_ERROR"),
            (RuntimeError("MOBILE_HASH_CLIPPED"), "VIEW_CHECK", "MOBILE_HASH_CLIPPED"),
            (RuntimeError("MOBILE_HASH_CLIPPED SENSITIVE_SENTINEL"), "VIEW_CHECK", "BROWSER_UNKNOWN_ERROR"),
            (TimeoutError("SENSITIVE_SENTINEL"), "PAGE_READY", "BROWSER_TIMEOUT"),
            (RuntimeError("net::ERR_BLOCKED_BY_ADMINISTRATOR SENSITIVE_SENTINEL"), "NAVIGATION", "BROWSER_POLICY_BLOCKED"),
            (type("SENSITIVE_SENTINEL", (Exception,), {})("SENSITIVE_SENTINEL"), "NAVIGATION", "BROWSER_UNKNOWN_ERROR"),
        )
        for exc, phase, expected in examples:
            with self.subTest(phase=phase, expected=expected):
                code = classify_browser_error(exc, phase)
                self.assertEqual(code, expected); self.assertIn(code, BROWSER_ERROR_CODES)
        self.assertEqual(str(BrowserDiagnostic("SENSITIVE_SENTINEL")), "BROWSER_UNKNOWN_ERROR")


if __name__ == "__main__":
    # All operational failures use bounded safe codes. No exception payloads,
    # raw URLs, browser logs, credentials or traces published by the harness.
    try:
        mode = sys.argv[1]
        if mode == "--self-test": unittest.main(argv=[sys.argv[0]], exit=True)
        elif mode == "--preflight": preflight()
        elif mode == "--extract-browser": extract_browser(Path(sys.argv[2]), Path(sys.argv[3]))
        elif mode == "--run": run(Path(sys.argv[2]), Path(sys.argv[3]))
        elif mode == "--trace": finish_trace(Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]))
        elif mode == "--verify-evidence": verify_evidence(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4], sys.argv[5], sys.argv[6], Path(sys.argv[7]), Path(sys.argv[8]))
        elif mode == "--export-evidence": export_evidence(Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]), sys.argv[5], sys.argv[6], sys.argv[7], Path(sys.argv[8]), Path(sys.argv[9]))
        else: require(False, "INVALID_MODE")
    except Exception as exc:
        code = str(exc) if isinstance(exc, RuntimeError) and re.fullmatch(r"[A-Z][A-Z0-9_]+", str(exc)) else type(exc).__name__
        if "ERR_BLOCKED_BY_ADMINISTRATOR" in str(exc): code = "BROWSER_POLICY_BLOCKED"
        print(f"BLOCKED: {code}", file=sys.stderr)
        sys.exit(1)
