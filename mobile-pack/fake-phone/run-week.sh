#!/bin/sh
# The fake phone's week, against a real Hermes, and it checks its own claims.
#
#   # kotlinc and swift on PATH; a Hermes checkout with its own .venv; the connector's directory
#   mkdir -p "$TMPDIR/week" && bash mobile-pack/fake-phone/run-week.sh "$TMPDIR/week" \
#       /path/to/hermes-agent \
#       /path/to/hermes-mobile-app-connector \
#       "$TMPDIR/week/run.log"
#
# Two weeks, each on its own host, each in its own scratch home:
#   the Kotlin week  - the story: host up, host off for Wednesday, host back, then four check-in moments
#   the Swift week   - the same events again, to show both cores send the same bytes
# They are separate hosts so the Swift run cannot change the Kotlin run's counts.
#
# Every event POST carries the device token and nothing else. The session token is the dashboard's own credential
# for pairing, and the loopback stand-in in front of each host adds it for the phone. The log says which side
# carried what.
#
# The Kotlin phone pauses on Tuesday, in the middle of the bus journey (week.json, the "pause" callback): it sends
# what is waiting, this script reads the host, and the phone goes on. That is the one checkpoint taken while the
# host holds a journey that has started and not ended.
#
# A phone that exits non-zero fails the week at once, naming the phase. The week's own checks run at the end, and
# the script exits non-zero if any of them fails.
#
# Nothing is downloaded, and no model or credential is used: the trigger's job is a shell script.
set -eu

SELF_TEST=0
SELF_TEST_TRAP=0
if [ "${1:-}" = "--self-test" ]; then
    SELF_TEST=1
fi
if [ "${1:-}" = "--self-test-trap" ]; then
    SELF_TEST_TRAP=1
fi

SCRATCH=${1:-}
HERMES_REPO=${2:-}
CONNECTOR=${3:-}
LOG=${4:-}
if [ "$SELF_TEST" -eq 1 ]; then
    SCRATCH=$(mktemp -d "${TMPDIR:-/tmp}/run-week-self-test.XXXXXX")
    LOG=$SCRATCH/self-test.log
    : >"$LOG"
fi
if [ "$SELF_TEST_TRAP" -eq 1 ]; then
    trap_dir=${SELF_TEST_TRAP_DIR:?SELF_TEST_TRAP_DIR must name the self-test directory}
    mkdir -p "$trap_dir"
    SCRATCH=$trap_dir/scratch
    mkdir -p "$SCRATCH"
    LOG=$SCRATCH/self-test-trap.log
    : >"$LOG"
fi

if [ "$SELF_TEST" -eq 0 ] && [ "$SELF_TEST_TRAP" -eq 0 ] && [ "${PHONE_SIGNALS_IN_NETNS:-}" != "1" ]; then
    echo "run-week: entering an isolated network namespace" >>"$LOG"
    PHONE_SIGNALS_IN_NETNS=1 SCRATCH="$SCRATCH" HERMES_REPO="$HERMES_REPO" CONNECTOR="$CONNECTOR" LOG="$LOG" \
        exec unshare -rn env PHONE_SIGNALS_IN_NETNS=1 SCRATCH="$SCRATCH" HERMES_REPO="$HERMES_REPO" \
        CONNECTOR="$CONNECTOR" LOG="$LOG" \
        PATH="$PATH:/usr/bin:/bin${JAVA_HOME:+:$JAVA_HOME/bin}" \
        bash "$0" "$SCRATCH" "$HERMES_REPO" "$CONNECTOR" "$LOG"
fi

here=$(cd "$(dirname "$0")" && pwd)
pack=$(cd "$here/.." && pwd)
if [ "$SELF_TEST" -eq 0 ] && [ "$SELF_TEST_TRAP" -eq 0 ]; then
    ip link set lo up
fi

say() { echo "$@" | tee -a "$LOG"; }

python=$HERMES_REPO/.venv/bin/python
device_token=$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')
session=$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')

host_pid=
forward_pid=
phone_pid=

# Stop whatever is still running on every exit path: a phone failure, an error under `set -e`, or Ctrl-C.
cleanup() {
    status=$?
    trap - EXIT INT TERM
    if [ -n "${phone_pid:-}" ]; then
        kill "$phone_pid" 2>/dev/null || true
        wait "$phone_pid" 2>/dev/null || true
        say "PHONE stopped: $phone_pid"
        phone_pid=
    fi
    if [ -n "${forward_pid:-}" ]; then
        kill "$forward_pid" 2>/dev/null || true
        wait "$forward_pid" 2>/dev/null || true
        say "STAND-IN stopped: $forward_pid"
        forward_pid=
    fi
    if [ -n "${host_pid:-}" ]; then
        stopped=$host_pid
        kill "$stopped" 2>/dev/null || true
        wait "$stopped" 2>/dev/null || true
        if kill -0 "$stopped" 2>/dev/null; then
            say "HOST still running: $stopped"
        else
            say "HOST stopped: $stopped"
        fi
        host_pid=
    fi
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
grants="device.read,notifications.read,location.geofence,signals.power,signals.rhythm,signals.health,signals.food,signals.network,signals.focus,signals.devices,signals.travel,signals.taps"
features="device.status,notifications.recent,geofences,signals.power,signals.rhythm,signals.health,signals.food,signals.network,signals.focus,signals.devices,signals.travel,signals.taps"

# --- one scratch home per phone -------------------------------------------------------------------------------------
setup_home() {
    home=$1
    job_log=$2
    hermes_home=$home/.hermes
    home_label=${home#"$SCRATCH"/}
    mkdir -p "$hermes_home/plugins" "$hermes_home/scripts" "$SCRATCH/tmp"
    ln -sfn "$CONNECTOR" "$hermes_home/plugins/hermes-mobile-app-connector"
    cat >"$hermes_home/config.yaml" <<EOF
plugins:
  enabled:
    - hermes-mobile-app-connector
signals:
  triggers:
    - kind: checkin.tapped
      label: gym
      cron_job: Gym book
EOF
    # A cron job's script must live in the home's own scripts directory, or Hermes refuses to run it.
    sed "s|__JOB_LOG__|$job_log|" "$here/job.sh" >"$hermes_home/scripts/gym-book.sh"
    chmod +x "$hermes_home/scripts/gym-book.sh"
    env -i HOME="$home" PATH=/usr/bin:/bin LANG=C.UTF-8 TMPDIR="$SCRATCH/tmp" HERMES_HOME="$hermes_home" \
        PYTHONPATH="$HERMES_REPO:$HERMES_REPO/.venv/lib/python3.14/site-packages" \
        "$python" - >>"$LOG" 2>&1 <<PY
import sys
sys.path.insert(0, "$HERMES_REPO")
from cron.jobs import create_job
job = create_job(prompt=None, schedule="0 3 * * *", name="Gym book",
                 script="$hermes_home/scripts/gym-book.sh", no_agent=True)
print("JOB created in $home_label:", job.get("id"), job.get("name"))
PY
}

start_host() {
    home=$1
    port=$2
    standin=$3
    hermes_home=$home/.hermes
    dash="http://127.0.0.1:$port/api/plugins/hermes-mobile-app-connector"
    base="http://127.0.0.1:$standin"
    env -i HOME="$home" PATH=/usr/bin:/bin LANG=C.UTF-8 TMPDIR="$SCRATCH/tmp" \
        HERMES_HOME="$hermes_home" HERMES_DASHBOARD_SESSION_TOKEN="$session" \
        "$python" -m hermes_cli.main dashboard --port "$port" --host 127.0.0.1 --skip-build --no-open \
        >>"$SCRATCH/dashboard-$port.log" 2>&1 &
    host_pid=$!
    "$python" "$here/host_ctl.py" wait "$dash" "$session" >>"$LOG" 2>&1
    # The phone talks to a loopback stand-in that adds the dashboard's own session header, so every event POST
    # carries the device token and nothing else.
    "$python" "$here/host_ctl.py" forward "$standin" "$dash" "$session" >>"$LOG" 2>&1 &
    forward_pid=$!
    sleep 1
}

stop_host() {
    if [ -n "${forward_pid:-}" ]; then
        kill "$forward_pid" 2>/dev/null || true
        wait "$forward_pid" 2>/dev/null || true
        say "STAND-IN stopped: $forward_pid"
        forward_pid=
    fi
    if [ -n "${host_pid:-}" ]; then
        kill "$host_pid" 2>/dev/null || true
        wait "$host_pid" 2>/dev/null || true
        if kill -0 "$host_pid" 2>/dev/null; then
            say "HOST still running: $host_pid"
            return 1
        fi
        say "HOST stopped: $host_pid"
        host_pid=
    fi
}

pair() {
    say "PAIR $1 headers=session-token"
    "$python" "$here/host_ctl.py" register "$dash" "$session" "$1" "$device_token" "$2" "$3" 2>&1 | tee -a "$LOG"
}

# checkpoint <home> <job log> <name> [--now <time in the week>]: the host's own data, as read now, or as the host would
# read it at that moment of the week (its clock is the week's, not today's).
checkpoint() {
    cp_home=$1
    cp_log=$2
    cp_name=$3
    shift 3
    "$python" "$here/read_host.py" "$CONNECTOR" "$cp_home/.hermes" "$cp_log" "$cp_name" "$SCRATCH" "$@" \
        >"$SCRATCH/$cp_name.json" 2>>"$LOG"
    tee -a "$LOG" <"$SCRATCH/$cp_name.json"
}

kotlin_jar=$SCRATCH/fake-phone.jar
swift_bin=$pack/core-swift/.build/out/Products/Debug-linux-x86_64/FakePhone
: >"$SCRATCH/bodies-kotlin.txt"
: >"$SCRATCH/bodies-swift.txt"

# A phone that exits non-zero fails the week at once, and says which phase it was in.
run_phone() {
    phase=$1
    shift
    status=0
    "$@" >"$SCRATCH/phase-$phase.txt" 2>&1 || status=$?
    tee -a "$LOG" <"$SCRATCH/phase-$phase.txt"
    if [ "$status" -ne 0 ]; then
        say "PHONE FAILED in phase $phase (exit $status)"
        exit 1
    fi
}

# The self-test's child: start two loopback listeners, then fail like a phone would. The EXIT trap must stop them.
if [ "$SELF_TEST_TRAP" -eq 1 ]; then
    python3 -c '
import http.server, sys
from pathlib import Path
class Quiet(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(204)
        self.end_headers()
    def log_message(self, *args):
        return
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
Path(sys.argv[1]).write_text(str(server.server_address[1]))
server.serve_forever()
' "$trap_dir/host.port" >"$trap_dir/host.out" 2>&1 &
    host_pid=$!
    python3 -c '
import http.server, sys
from pathlib import Path
class Quiet(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(204)
        self.end_headers()
    def log_message(self, *args):
        return
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
Path(sys.argv[1]).write_text(str(server.server_address[1]))
server.serve_forever()
' "$trap_dir/forward.port" >"$trap_dir/forward.out" 2>&1 &
    forward_pid=$!
    tries=0
    while [ "$tries" -lt 50 ]; do
        if [ -s "$trap_dir/host.port" ] && [ -s "$trap_dir/forward.port" ]; then
            break
        fi
        tries=$((tries + 1))
        sleep 0.1
    done
    if [ ! -s "$trap_dir/host.port" ] || [ ! -s "$trap_dir/forward.port" ]; then
        echo "SELF-TEST trap could not start its listeners"
        exit 1
    fi
    host_port=$(tr -d ' \n' <"$trap_dir/host.port")
    forward_port=$(tr -d ' \n' <"$trap_dir/forward.port")
    if [ -z "$host_port" ] || [ -z "$forward_port" ]; then
        echo "SELF-TEST trap could not read its listeners' ports"
        exit 1
    fi
    printf '%s %s\n%s %s\n' "$host_pid" "$host_port" "$forward_pid" "$forward_port" >"$trap_dir/listeners.txt"
    echo "SELF-TEST trap listening host=$host_pid:$host_port forward=$forward_pid:$forward_port"
    run_phone self-test-trap false
    exit 1
fi

# The fail-fast, tested by the harness: run_phone must stop the week when a phone exits non-zero, and the trap
# must leave nothing listening behind.
if [ "$SELF_TEST" -eq 1 ]; then
    if ( run_phone self-test false ) >/dev/null 2>&1; then
        echo "FAIL  run_phone carried on after the phone exited non-zero"
        exit 1
    fi
    if ! grep -q "PHONE FAILED in phase self-test" "$LOG"; then
        echo "FAIL  run_phone did not say which phase failed"
        exit 1
    fi
    echo "PASS  run_phone stops the week and names the phase"

    trap_dir=$SCRATCH/trap-check
    mkdir -p "$trap_dir"
    trap_status=0
    SELF_TEST_TRAP_DIR="$trap_dir" bash "$0" --self-test-trap >"$trap_dir/child.out" 2>&1 || trap_status=$?
    if [ "$trap_status" -eq 0 ]; then
        echo "FAIL  the phone failure self-test did not fail as it should"
        exit 1
    fi
    if ! grep -q "SELF-TEST trap listening" "$trap_dir/child.out"; then
        echo "FAIL  the self-test did not start its listeners"
        exit 1
    fi
    if ! grep -q "PHONE FAILED in phase self-test-trap" "$trap_dir/child.out"; then
        echo "FAIL  the self-test trap run did not name its failed phase"
        exit 1
    fi
    leftovers=0
    while read -r pid port; do
        [ -n "$pid" ] || continue
        if kill -0 "$pid" 2>/dev/null; then
            echo "FAIL  listener $pid is still running after a phone failure"
            kill "$pid" 2>/dev/null || true
            leftovers=1
        fi
        if python3 -c 'import socket,sys
s = socket.socket()
s.settimeout(0.5)
raise SystemExit(0 if s.connect_ex(("127.0.0.1", int(sys.argv[1]))) == 0 else 1)' "$port"; then
            echo "FAIL  port $port is still listening after a phone failure"
            leftovers=1
        fi
    done <"$trap_dir/listeners.txt"
    if [ "$leftovers" -ne 0 ]; then
        sleep 0.2
        exit 1
    fi
    echo "PASS  nothing is left listening after a phone failure"
    exit 0
fi

kotlin_phase() {
    phase=$1
    shift
    run_phone "kotlin-$phase" java -Djava.io.tmpdir="$SCRATCH/tmp" -jar "$kotlin_jar" --week "$here/week.json" \
        --url "$base" --token "$device_token" --device phone \
        --outbox "$SCRATCH/outbox.json" --bodies "$SCRATCH/bodies-kotlin.txt" --phase "$phase" "$@"
}

swift_phase() {
    phase=$1
    shift
    run_phone "swift-$phase" "$swift_bin" --week "$here/week.json" --url "$base" --token "$device_token" \
        --device phone-swift --outbox "$SCRATCH/outbox-swift.json" --bodies "$SCRATCH/bodies-swift.txt" \
        --phase "$phase" "$@"
}

# A Kotlin phase that pauses partway (week.json's "pause" callback named $2). The phone runs in the background; when
# it says it has paused, the host is read as it would read at $3, and the phone is let go on.
kotlin_phase_paused() {
    phase=$1
    pause_name=$2
    pause_time=$3
    shift 3
    pause_dir=$SCRATCH/pause-$pause_name
    mkdir -p "$pause_dir"
    out=$SCRATCH/phase-kotlin-$phase.txt
    java -Djava.io.tmpdir="$SCRATCH/tmp" -jar "$kotlin_jar" --week "$here/week.json" \
        --url "$base" --token "$device_token" --device phone \
        --outbox "$SCRATCH/outbox.json" --bodies "$SCRATCH/bodies-kotlin.txt" --phase "$phase" \
        --pause-dir "$pause_dir" "$@" >"$out" 2>&1 &
    phone_pid=$!
    waited=0
    while [ ! -f "$pause_dir/$pause_name.paused" ]; do
        if ! kill -0 "$phone_pid" 2>/dev/null; then
            wait "$phone_pid" 2>/dev/null || true
            phone_pid=
            tee -a "$LOG" <"$out"
            say "PHONE FAILED in phase kotlin-$phase: it ended before it paused at $pause_name"
            exit 1
        fi
        waited=$((waited + 1))
        if [ "$waited" -gt 1200 ]; then
            say "PHONE FAILED in phase kotlin-$phase: it did not pause at $pause_name within two minutes"
            exit 1
        fi
        sleep 0.1
    done
    say "== the phone is paused at $pause_name; the host is read as it reads at $pause_time =="
    checkpoint "$kotlin_home" "$kotlin_job_log" "checkpoint-$pause_name" --now "$pause_time"
    : >"$pause_dir/$pause_name.resume"
    status=0
    wait "$phone_pid" || status=$?
    phone_pid=
    tee -a "$LOG" <"$out"
    if [ "$status" -ne 0 ]; then
        say "PHONE FAILED in phase kotlin-$phase (exit $status)"
        exit 1
    fi
}

cd "$HERMES_REPO"

# Build the fake phones when they are missing, rather than failing halfway through the week.
if [ ! -f "$kotlin_jar" ]; then
    say "BUILD fake-phone.jar"
    if ! command -v kotlinc >/dev/null 2>&1; then
        say "run-week: kotlinc is not on PATH. Put it there, or build the jar with:"
        say "  cd mobile-pack/core-kotlin && kotlinc src/*.kt src/hooks/*.kt ../fake-phone/kotlin/FakePhone.kt -include-runtime -d \"$kotlin_jar\""
        exit 1
    fi
    if ! (cd "$pack/core-kotlin" && kotlinc src/*.kt src/hooks/*.kt ../fake-phone/kotlin/FakePhone.kt \
        -include-runtime -d "$kotlin_jar") >>"$LOG" 2>&1; then
        say "run-week: could not build fake-phone.jar (see the log above)"
        exit 1
    fi
fi
if [ ! -x "$swift_bin" ]; then
    say "BUILD FakePhone (Swift)"
    if ! command -v swift >/dev/null 2>&1; then
        say "run-week: swift is not on PATH. Put it there, or build it with:"
        say "  cd mobile-pack/core-swift && swift build"
        exit 1
    fi
    if ! (cd "$pack/core-swift" && swift build) >>"$LOG" 2>&1; then
        say "run-week: swift build failed (see the log above)"
        exit 1
    fi
fi

# ================================ the Kotlin week =================================
kotlin_home=$SCRATCH/home-kotlin
kotlin_job_log=$SCRATCH/job-runs-kotlin.log
setup_home "$kotlin_home" "$kotlin_job_log"

say "== the Kotlin week starts =="
start_host "$kotlin_home" 9137 9138
pair phone "$grants" "$features"

say "== the user's home area: one place, thirty kilometres round home =="
"$python" "$here/place.py" "$CONNECTOR" "$kotlin_home/.hermes" "phone" "$device_token" "home-area" 30000 10.0 10.0 2>&1 | tee -a "$LOG"

say "== phase 1: Monday and Tuesday, the host is up =="
kotlin_phase_paused monday-to-tuesday commute 2026-12-15T08:15:00+00:00 \
    --drop-after-store 6a7b8c9d-a3b4-4acb-8c9d-6e7f8a9b0c1d
checkpoint "$kotlin_home" "$kotlin_job_log" checkpoint-1

say "== phase 2: Wednesday, the host is off =="
stop_host
kotlin_phase wednesday-outage --offline true

say "== phase 3: the host is back; what waited through Wednesday goes first =="
start_host "$kotlin_home" 9137 9138
kotlin_phase none
checkpoint "$kotlin_home" "$kotlin_job_log" checkpoint-2

# The flush delivered Tuesday's check-in; give its job time to finish before Thursday's arrives, so the two are
# two runs rather than one run and a join.
sleep 10

say "== the desktop revokes the health family, now that Wednesday has arrived =="
grants_revoked="device.read,notifications.read,location.geofence,signals.power,signals.rhythm,signals.food,signals.network,signals.focus,signals.devices,signals.travel,signals.taps"
features_revoked="device.status,notifications.recent,geofences,signals.power,signals.rhythm,signals.food,signals.network,signals.focus,signals.devices,signals.travel,signals.taps"
pair phone "$grants_revoked" "$features_revoked"

say "== phase 4: Thursday and Friday =="
kotlin_phase thursday-to-friday
sleep 5
checkpoint "$kotlin_home" "$kotlin_job_log" checkpoint-3

say "== phase 5: Saturday =="
kotlin_phase saturday
sleep 10

say "== phase 6: Sunday, two taps a second apart, so the second joins the run the first started =="
kotlin_phase burst
sleep 10

say "== phase 7: Sunday =="
kotlin_phase sunday
sleep 5
checkpoint "$kotlin_home" "$kotlin_job_log" checkpoint-4

stop_host
cat "$SCRATCH/dashboard-9137.log" "$kotlin_home"/.hermes/logs/*.log >"$SCRATCH/host-kotlin.log" 2>/dev/null \
    || cp "$SCRATCH/dashboard-9137.log" "$SCRATCH/host-kotlin.log"
say "== the Kotlin week ends =="

# ================================ the Swift week, on its own host =================================
swift_home=$SCRATCH/home-swift
swift_job_log=$SCRATCH/job-runs-swift.log
setup_home "$swift_home" "$swift_job_log"

say "== the Swift week starts, on its own host =="
start_host "$swift_home" 9139 9140
pair phone-swift "$grants_revoked" "$features_revoked"
# No outage and no revocation here: the Swift week exists to show the two cores send the same bytes, and the
# outage choreography belongs to the Kotlin story.
for phase in monday-to-tuesday wednesday-outage thursday-to-friday saturday burst sunday; do
    swift_phase "$phase"
done
stop_host
say "== the Swift week ends =="

# --- the two cores' bytes -----------------------------------------------------------------------------------------
# One line per attempt, so a retried event appears twice: compare the distinct bodies, in the order they first went,
# with the event id blanked out so the comparison is about the body and never about an id that may differ.
normalise() {
    awk '!seen[$0]++' "$1" | sed 's/"event_id":"[^"]*"/"event_id":"*"/'
}
normalise "$SCRATCH/bodies-kotlin.txt" >"$SCRATCH/bodies-kotlin.unique"
normalise "$SCRATCH/bodies-swift.txt" >"$SCRATCH/bodies-swift.unique"
if cmp -s "$SCRATCH/bodies-kotlin.unique" "$SCRATCH/bodies-swift.unique"; then
    say "BODIES identical: $(wc -l <"$SCRATCH/bodies-kotlin.unique") distinct bodies"
else
    say "BODIES differ"
    diff "$SCRATCH/bodies-kotlin.unique" "$SCRATCH/bodies-swift.unique" | head -10 >>"$LOG" || true
fi

say "== the week checks its own claims =="
checks=0
"$python" "$here/check_week.py" "$SCRATCH" \
    "$SCRATCH/checkpoint-commute.json" \
    "$SCRATCH/checkpoint-1.json" "$SCRATCH/checkpoint-2.json" "$SCRATCH/checkpoint-3.json" \
    "$SCRATCH/checkpoint-4.json" \
    --job-log "$kotlin_job_log" --host-log "$SCRATCH/host-kotlin.log" \
    --bodies-kotlin "$SCRATCH/bodies-kotlin.unique" --bodies-swift "$SCRATCH/bodies-swift.unique" \
    >"$SCRATCH/checks.txt" 2>&1 || checks=$?
tee -a "$LOG" <"$SCRATCH/checks.txt"

say "== stopping everything =="
say "listeners left: dashboards $(pgrep -af '[h]ermes_cli.main dashboard' | wc -l), stand-ins $(pgrep -af '[h]ost_ctl.py forward' | wc -l)"
if [ "$checks" -ne 0 ]; then
    say "== the week FAILED its own checks =="
    exit 1
fi
say "== the week ends =="
