#!/bin/bash
# usage: tests/run.sh test_part1.py   (needs Xvfb on :99 and tests/sim.py running on $ZENBENCH_ROOT)
cd "$(dirname "$0")/.."
export ZENBENCH_ROOT=${ZENBENCH_ROOT:-/tmp/claude-0/zsim} HOME=${TEST_HOME:-/tmp/claude-0/zhome} XDG_RUNTIME_DIR=/tmp/claude-0/zrun \
  XDG_CONFIG_HOME=${TEST_HOME:-/tmp/claude-0/zhome}/.config SHOTS=/tmp/claude-0 DISPLAY=${DISPLAY_TEST:-:99} GDK_BACKEND=x11 GSK_RENDERER=cairo
export ZENBENCH_HELPER_CMD="env ZENBENCH_ROOT=$ZENBENCH_ROOT $PWD/zenbench-helper"
mkdir -p "$HOME"
timeout ${TIMEOUT:-120} /usr/bin/python3.12 -u tests/$1 2>&1 | grep -v "DRI3\|dbus\|^$"
exit ${PIPESTATUS[0]}
