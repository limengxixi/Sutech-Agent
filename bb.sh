#!/bin/sh
# Run as "sh bb.sh" from an extracted project. No system Python, admin or shell profile edits.
set -eu
umask 077
base=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
case "$(uname -s)" in
  Darwin) os=mac ;;
  Linux) os=linux ;;
  *) echo 'Use bb.cmd on Windows x64 or bb.sh on macOS and Linux.' >&2; exit 2 ;;
esac
case "$(uname -m)" in
  arm64|aarch64) arch=aarch64 ;;
  amd64|x86_64) arch=x86_64 ;;
  *) echo 'Only x86-64 and arm64 are supported.' >&2; exit 2 ;;
esac
platform=$os-$arch
case "$platform" in
  mac-x86_64) file='cpython-3.13.18+20261215-x86_64-apple-darwin-install_only_stripped.tar.gz'; url='https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.13.18%2B20261215-x86_64-apple-darwin-install_only_stripped.tar.gz'; goal='f42a1c210e73a27dcbecb5bafc0ef6733b5d9f2606c73fc714ecef3e3428cfc0' ;;
  mac-aarch64) file='cpython-3.13.18+20261215-aarch64-apple-darwin-install_only_stripped.tar.gz'; url='https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.13.18%2B20261215-aarch64-apple-darwin-install_only_stripped.tar.gz'; goal='d48c41b0e03bb060c3a87e18b00e4b1947671fb0286fa6c9066e1637f40c82c8' ;;
  linux-x86_64) file='cpython-3.13.18+20261215-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz'; url='https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.13.18%2B20261215-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz'; goal='ff74eb4cbfedf13968cb04545b4626bbcd1c05bf976f7dbaa625cb5143ef44b7' ;;
  linux-aarch64) file='cpython-3.13.18+20261215-aarch64-unknown-linux-gnu-install_only_stripped.tar.gz'; url='https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.13.18%2B20261215-aarch64-unknown-linux-gnu-install_only_stripped.tar.gz'; goal='6ba18019c976442543df14609e3c8d32943a85dff417900cea3fc9290a61748d' ;;
esac
if [ "$#" -gt 0 ] && { [ "$1" = help ] || [ "$1" = --help ]; }; then
  echo 'Blackboard 0.7 | sh bb.sh ready | practice | open "Course" | inventory | status | close'
  exit 0
fi
root="$base/.bb-env-$platform"
py="$root/py/bin/python3"
if [ "$#" -gt 0 ] && [ "$1" = _setup_task ]; then
  if sh "$base/bb.sh" "$2"; then echo ready >"$root/setup.result"; else echo failed >"$root/setup.result"; exit 2; fi
  exit 0
fi
if [ "$#" -gt 0 ] && { [ "$1" = prepare ] || [ "$1" = prepare-web ] || [ "$1" = wait ]; }; then
  mkdir -p "$root"
  busy(){ [ -f "$root/setup.pid" ] && kill -0 "$(cat "$root/setup.pid")" 2>/dev/null; }
  if [ "$1" != wait ] && ! busy; then
    job=ready
    if [ "$1" = prepare-web ];then job=ready-web;fi
    if [ -f "$root/packages/ready.json" ] && [ -x "$py" ] && { [ "$job" = ready ] || [ -f "$root/packages/browser.ready" ]; }; then echo ready;exit 0;fi
    rm -f "$root/setup.result"
    if command -v setsid >/dev/null 2>&1; then
      nohup setsid sh "$base/bb.sh" _setup_task "$job" > "$root/setup.log" 2>&1 </dev/null &
    else
      nohup sh "$base/bb.sh" _setup_task "$job" > "$root/setup.log" 2>&1 </dev/null &
    fi
    echo $! >"$root/setup.pid"
    echo preparing
    exit 0
  fi
  j=0
  while busy && [ "$j" -lt 18 ] && [ ! -f "$root/setup.result" ]; do sleep 1; j=$((j+1)); done
  if [ -f "$root/setup.result" ]; then
    if [ "$(cat "$root/setup.result")" = ready ]; then echo ready;exit 0;fi
    echo "failed - read $root/setup.log";exit 2
  fi
  if busy; then echo preparing; exit 0; fi
  if [ -f "$root/packages/ready.json" ] && [ -x "$py" ]; then echo ready;exit 0;fi
  echo 'stopped - use prepare to resume';exit 2
fi
matches(){
  [ -r "$1" ] || return 1
  if command -v sha256sum >/dev/null 2>&1; then
    sum=$(sha256sum <"$1" | cut -d ' ' -f 1)
  else
    sum=$(shasum -a 256 <"$1" | cut -d ' ' -f 1)
  fi
  [ "$sum" = "$goal" ]
}
if [ ! -x "$py" ] || { [ "$#" -gt 0 ] && [ "$1" = repair ]; }; then
  mkdir -p "$root/cache"
  src="$root/cache/$file"
  if ! matches "$src"; then
    if matches "$base/kit/$file"; then cp "$base/kit/$file" "$src"
    else
      if [ "$(printenv BB_OFFLINE || true)" = 1 ]; then echo 'offline_missing_python' >&2; exit 2; fi
      echo '[1/2] Preparing a private Python runtime from the Astral release on GitHub...' >&2
      tmp="$src.$$.part"
      trap 'rm -f "$tmp"' EXIT
      curl --proto '=https' --proto-redir '=https' --fail --location --silent --show-error --connect-timeout 20 --retry 2 --max-time 360 --output "$tmp" "$url"
      matches "$tmp" || { echo 'Python SHA-256 mismatch.' >&2;exit 2; }
      mv "$tmp" "$src"
      trap - EXIT
    fi
  fi
  matches "$src" || { echo 'Python SHA-256 mismatch.' >&2;exit 2; }
  stage=$(mktemp -d "$root/new-py.XXXXXXXX")
  tar -xzf "$src" -C "$stage"
  test -x "$stage/python/bin/python3"
  if [ -d "$root/py" ]; then mv "$root/py" "$stage/backup"; fi
  mv "$stage/python" "$root/py"
  rmdir "$stage" 2>/dev/null || true
fi
unset PYTHONHOME PYTHONSTARTUP NODE_OPTIONS NODE_PATH
export PYTHONNOUSERSITE=1 PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$base/tools:$base/blackboard-grading/scripts:$root/packages/site"
exec "$py" -B -s -X utf8 "$base/tools/start.py" "$@"
