#!/bin/sh
# The trigger's job, as a template: run-week.sh copies it with __JOB_LOG__ replaced by the week's own log, so the
# job needs nothing from the environment. It is a script-only cron job, which is why the week runs with no model and
# no credentials; the line it writes is how the run is counted.
set -eu
# A job worth running takes a while: the sleep is what makes "one run covers a burst" observable in the week.
sleep 3
printf '%s job-ran %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "${1:-no-prompt}" >> "__JOB_LOG__"
