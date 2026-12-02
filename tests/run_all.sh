#!/bin/bash
# Full headless test run, three lanes in parallel (same tests, same real-time checks):
#   A = GUI tests on Xvfb :99 + sim root A     B = helper-only tests on sim root B     C = pure-logic tests
# Each lane has its own fake laptop, home and logs, so nothing is shared.   usage: tests/run_all.sh
cd "$(dirname "$0")/.."
T=/tmp/claude-0
RA=$T/zsim RB=$T/zsim2
pkill -f tests/sim.py; pkill -f fake_zencool.py
pgrep -f "Xvfb :99" >/dev/null || { Xvfb :99 -screen 0 1440x1000x24 >/dev/null 2>&1 & sleep 1; }
for r in $RA $RB; do rm -rf "$r"; mkdir -p "$r"; done
mkdir -p $T/zrun; chmod 700 $T/zrun
python3 tests/sim.py $RA & SA=$!
python3 tests/sim.py $RB & SB=$!
sleep 1.5
ZENBENCH_ROOT=$RA TEST_HOME=$T/zhome tests/make_fakes.sh

laneA() {
  export ZENBENCH_ROOT=$RA TEST_HOME=$T/zhome
  f=0
  tests/run.sh test_part1.py || f=1
  ZENBENCH_STRESS_SECS=4 TIMEOUT=200 tests/run.sh test_part2.py || f=1
  TIMEOUT=150 tests/run.sh test_part3.py || f=1
  TIMEOUT=90 tests/run.sh test_regression.py || f=1
  TIMEOUT=150 tests/run.sh test_memory.py || f=1
  TIMEOUT=90 tests/run.sh test_light.py || f=1
  TIMEOUT=120 tests/run.sh test_gui_fans_clocks.py || f=1
  TIMEOUT=120 tests/run.sh test_budget.py || f=1
  TIMEOUT=240 tests/run.sh test_zencool.py || f=1
  TIMEOUT=150 tests/run.sh test_sessions.py || f=1
  ZENBENCH_STRESS_SECS=4 TIMEOUT=150 tests/run.sh test_history.py || f=1
  TIMEOUT=90 tests/run.sh test_gui_ai.py || f=1
  TIMEOUT=90 tests/run.sh test_sensors_page.py || f=1
  TIMEOUT=200 tests/run.sh test_lab.py || f=1
  TIMEOUT=60 tests/run.sh test_palette.py || f=1
  TIMEOUT=60 tests/run.sh test_onboarding.py || f=1
  TIMEOUT=60 tests/run.sh test_layout_budget.py || f=1
  TIMEOUT=300 tests/run.sh test_gui_explore.py || f=1
  return $f
}
laneB() {
  export ZENBENCH_ROOT=$RB
  f=0
  ZENBENCH_TEST_LOCK=$T/zlock-b timeout 400 python3 tests/test_fans_clocks.py || f=1
  timeout 300 python3 tests/test_power_set.py || f=1
  ZENBENCH_TEST_LOCK=$T/zlock-b timeout 300 python3 tests/test_helper_v2.py || f=1
  timeout 1200 /usr/bin/python3.12 tests/test_ai_helper.py || f=1
  timeout 900 /usr/bin/python3.12 tests/test_explore_helper.py || f=1
  return $f
}
laneC() {
  f=0
  for t in test_unit_core test_store test_zencool_unit test_controllers_unit test_swcurve_unit test_validity test_lab_unit \
           test_report_unit test_explore_unit; do
    /usr/bin/python3.12 tests/$t.py || f=1
  done
  timeout 300 /usr/bin/python3.12 tests/test_optimizer.py || f=1
  timeout 300 /usr/bin/python3.12 tests/test_ai_profile.py || f=1
  timeout 600 /usr/bin/python3.12 tests/test_brain.py || f=1
  return $f
}
t0=$(date +%s)
laneA > $T/laneA.log 2>&1 & PA=$!
laneB > $T/laneB.log 2>&1 & PB=$!
laneC > $T/laneC.log 2>&1 & PC=$!
fail=0
wait $PA || fail=1
wait $PB || fail=1
wait $PC || fail=1
kill $SA $SB 2>/dev/null
for l in A B C; do
  n=$(grep -c "^.*FAIL" $T/lane$l.log)
  echo "lane $l: $n failure line(s)"; grep "FAIL" $T/lane$l.log | head -20
done
echo "time: $(( ($(date +%s) - t0) / 60 )) min"
[ $fail = 0 ] && echo "ALL TESTS PASSED" || echo "SOME TESTS FAILED"
exit $fail
