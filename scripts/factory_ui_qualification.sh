#!/usr/bin/env bash
# Hosted-runner only. Preparation can use approved public package/browser
# endpoints; application/browser execution is in a fresh network namespace.
# No host-global network or browser policy modifications. Fail on missing tools.
set -euo pipefail
umask 077
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
HEAD=25e28e48ee2372faadce432e2f697d49f6d0b8b8
# Guard local invocation: this harness is not a Pi installer or generic runner.
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted && ${GITHUB_REPOSITORY:-} == Young-Consultations/.github && ${GITHUB_REF:-} == refs/heads/sf001-f3-2e-ui-qualification-2 && ${GITHUB_EVENT_NAME:-} == push && ${GITHUB_RUN_ATTEMPT:-} == 1 ]] || { echo 'BLOCKED: runner/event scope'; exit 1; }
[[ $(uname -m) == x86_64 && $(id -u) != 0 ]] || { echo 'BLOCKED: platform/user'; exit 1; }
source /etc/os-release
[[ $ID == ubuntu && $VERSION_ID == 24.04 ]] || { echo 'BLOCKED: runner OS'; exit 1; }
[[ $# == 2 && -n ${RUNNER_TEMP:-} ]] || exit 1
CANDIDATE=$(realpath -e -- "$1")
EVIDENCE="$RUNNER_TEMP/sf-ui-evidence"
[[ $2 == "$EVIDENCE" && ! -e $EVIDENCE && ! -L $EVIDENCE ]] || exit 1
[[ ${GITHUB_SHA:-} =~ ^[0-9a-f]{40}$ && $(git -C "$ROOT" rev-parse HEAD) == "$GITHUB_SHA" && -z $(git -C "$ROOT" status --porcelain --untracked-files=all) ]] || { echo 'BLOCKED: harness revision or cleanliness'; exit 1; }
[[ $(git -C "$CANDIDATE" rev-parse HEAD) == "$HEAD" && -z $(git -C "$CANDIDATE" status --porcelain --untracked-files=all) ]] || { echo 'BLOCKED: candidate revision or cleanliness'; exit 1; }
python -c 'import sys; assert sys.version_info[:3] == (3,13,5)'
for cmd in sudo unshare setpriv ip timeout git curl; do command -v "$cmd" >/dev/null || exit 1; done
sudo -n true
# Fresh hosted VM only; OS tracer is a platform dependency, not a Python wheel.
# No package upgrade or service configuration; exact installed version recorded.
if ! command -v strace >/dev/null; then
  timeout 90 sudo -n apt-get -o Acquire::Retries=0 -o Acquire::http::Timeout=10 -o Acquire::https::Timeout=10 update >/dev/null
  timeout 90 sudo -n apt-get -o Acquire::Retries=0 -o Acquire::http::Timeout=10 -o Acquire::https::Timeout=10 install -y --no-install-recommends strace >/dev/null
fi
WORK=$(mktemp -d "$RUNNER_TEMP/sf-ui.XXXXXX")
trap 'rm -rf -- "$WORK"' EXIT
mkdir -p "$WORK/source" "$WORK/home/.streamlit" "$WORK/tmp" "$WORK/wheels" "$WORK/evidence" "$WORK/runtime"
# Copy only exact reviewed application/test bytes; no .git, other workflows,
# raw repository metadata, credentials, or arbitrary source paths in the app.
while read -r hash path; do
  [[ -f "$CANDIDATE/$path" && ! -L "$CANDIDATE/$path" && $(git -C "$CANDIDATE" rev-parse "HEAD:$path") == "$hash" && $(git hash-object --no-filters "$CANDIDATE/$path") == "$hash" ]] || { echo 'BLOCKED: source identity'; exit 1; }
  mkdir -p "$WORK/source/$(dirname "$path")"
  cp -- "$CANDIDATE/$path" "$WORK/source/$path"
done <<'HASHES'
985523b055bd8d7ca4db8b45d865c0af84c29209 factory/dashboard.py
c5504e5295cab96b200612dbae7a9e8d5d1b669e factory/projection.py
52dd4f72aa802c1867d1d422cec461c70b9adf92 factory/__init__.py
c677d2efc7ce1c1798a4066da36d4dd3d9ec59c6 tests/fixtures/factory/v5-delivery-178.json
88fa92b3765dfaa62807ddd308e84c7ee07ff03d tests/test_factory_dashboard.py
HASHES
cp -- "$ROOT/tests/test_factory_browser.py" "$WORK/source/qualification.py"
cp -- "$ROOT/tests/requirements-factory-ui.lock" "$WORK/requirements.lock"
readonly HARNESS_COMMIT="$GITHUB_SHA"
LOCK_DIGEST=$(sha256sum "$ROOT/tests/requirements-factory-ui.lock" | cut -d' ' -f1)
readonly LOCK_DIGEST
printf "%s\n" "$HARNESS_COMMIT" > "$WORK/harness.sha"
cat > "$WORK/home/.streamlit/config.toml" <<'CONFIG'
[browser]
gatherUsageStats = false
[server]
address = "127.0.0.1"
headless = true
fileWatcherType = "none"
port = 8765
CONFIG
# Clean environment for all preparation; no GitHub token, proxy config, cache,
# model keys or checkout credentials. The job's outer read-only token is not
# made available to the child. HTTPS public dependency downloads precede test.
PYTHON=$(command -v python)
CLEAN=(env -i "HOME=$WORK/home" "TMPDIR=$WORK/tmp" "PATH=$(dirname "$PYTHON"):/usr/bin:/bin" "LANG=C.UTF-8" "PYTHONDONTWRITEBYTECODE=1" "PLAYWRIGHT_BROWSERS_PATH=$WORK/browsers")
"${CLEAN[@]}" "$PYTHON" -m venv "$WORK/venv"
PY="$WORK/venv/bin/python"
BOOTSTRAP_PIP=$("${CLEAN[@]}" "$PY" -c 'import importlib.metadata; print(importlib.metadata.version("pip"))')
readonly BOOTSTRAP_PIP
"${CLEAN[@]}" timeout 120 "$PY" -m pip --isolated --disable-pip-version-check download --index-url https://pypi.org/simple --no-cache-dir --timeout 10 --retries 0 --only-binary=:all: --require-hashes --no-deps -r "$WORK/requirements.lock" -d "$WORK/wheels" >/dev/null
"${CLEAN[@]}" "$PY" -m pip --isolated --disable-pip-version-check install --no-index --find-links "$WORK/wheels" --only-binary=:all: --require-hashes --no-deps -r "$WORK/requirements.lock" >/dev/null
"${CLEAN[@]}" "$PY" -m pip check
# Chrome for Testing 143.0.7499.4 matches Playwright 1.57.0 browsers.json.
# One official HTTPS acquisition, no downloader-internal retries, no fallback.
# Browser archive digest is observed, not independently pinned to a trusted hash.
"${CLEAN[@]}" curl --fail --silent --show-error --proto '=https' --connect-timeout 10 --max-time 120 --retry 0 --max-filesize 250000000 --output "$WORK/chrome.zip" https://storage.googleapis.com/chrome-for-testing-public/143.0.7499.4/linux64/chrome-linux64.zip
BROWSER_DIGEST=$(sha256sum "$WORK/chrome.zip" | cut -d' ' -f1)
readonly BROWSER_DIGEST
"${CLEAN[@]}" "$PY" "$WORK/source/qualification.py" --extract-browser "$WORK/chrome.zip" "$WORK"
# Namespace lifetime owned by unshare; PID namespace kills orphan descendants
# on exit. No persistent named namespace or veth.
# Root only brings up lo; then drop ALL capabilities and privilege escalation.
# No app/browser is launched unless the isolation probe actually passes.
# strace observes selected connect/send destinations across descendants.
# Bounded strings allow decoded sockaddr paths; raw payload fragments can occur
# in this private trace, never uploaded. Ambiguous/truncated destinations fail.
# Raw trace and server logs stay private and are removed; only validated summary
# and fixture screenshots are exported. Timeout/trace failure stops the job.
UID_NUM=$(id -u); GID_NUM=$(id -g)
cd "$WORK/source"
timeout --kill-after=10 420 sudo -n unshare --net --pid --mount-proc --fork --kill-child=SIGKILL /bin/bash -c '
  set -euo pipefail
  /usr/sbin/ip link set lo up
  exec /usr/bin/setpriv --reuid "$1" --regid "$2" --clear-groups --no-new-privs --inh-caps=-all --ambient-caps=-all --bounding-set=-all /usr/bin/env -i HOME="$3/home" TMPDIR="$3/tmp" XDG_RUNTIME_DIR="$3/runtime" PATH="$3/venv/bin:/usr/bin:/bin:/usr/sbin" LANG=C.UTF-8 PYTHONDONTWRITEBYTECODE=1 PLAYWRIGHT_BROWSERS_PATH="$3/browsers" /bin/bash -c '\''
    set -euo pipefail
    umask 077
    ulimit -f 32768
    python qualification.py --preflight
    strace -f -qq -s 256 -e trace=connect,sendto,sendmsg,sendmmsg -e abbrev=none -o "$1/network.trace" python qualification.py --run "$1/evidence" "$1"
    python qualification.py --trace "$1/network.trace" "$1/evidence/summary.json" "$1"
  '\'' _ "$3"
' _ "$UID_NUM" "$GID_NUM" "$WORK"
# Never publish raw logs, trace, package files, profiles, HTML or network URLs.
# Require precise allowed file names and cap total published bytes.
[[ $(sha256sum "$ROOT/tests/requirements-factory-ui.lock" | cut -d' ' -f1) == "$LOCK_DIGEST" && $(sha256sum "$WORK/requirements.lock" | cut -d' ' -f1) == "$LOCK_DIGEST" && $(sha256sum "$WORK/chrome.zip" | cut -d' ' -f1) == "$BROWSER_DIGEST" && $(git -C "$ROOT" rev-parse HEAD) == "$HARNESS_COMMIT" && -z $(git -C "$ROOT" status --porcelain --untracked-files=all) ]] || { echo 'BLOCKED: evidence input drift'; exit 1; }
"${CLEAN[@]}" "$PY" "$ROOT/tests/test_factory_browser.py" --export-evidence "$WORK/evidence" "$WORK/export" "$ROOT/tests/requirements-factory-ui.lock" "$HARNESS_COMMIT" "$BROWSER_DIGEST" "$BOOTSTRAP_PIP" "$WORK/network.trace" "$WORK"
# Export only the fresh, re-encoded and revalidated PNGs and bound summary.
mv -- "$WORK/export" "$EVIDENCE"
echo 'Factory UI qualification PASS; review artifacts before acceptance.'
