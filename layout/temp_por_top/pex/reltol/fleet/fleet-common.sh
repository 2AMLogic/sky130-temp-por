# Sourced by every shell helper of the reltol=1e-4 submit window (issue #845); not run itself.
#
# The window's values are parameters, read from the environment, and none has a default: a helper that lacks one
# exits 2 before doing anything, so it cannot fall back to an earlier window's directory, record or client build.
#   SCRATCH      the window's scratch directory, where the submits write and the monitors read
#   RECORD       the record directory under layout/temp_por_top/pex/records/; its pextb-grid/ declares the requests
#   KLT_PIN      the klayout-tools commit the client runs as (layout/pdk.json klt_commit_pin)
#   PROVISIONER  (fleet-holds.sh) the provisioner's batch-fleet-provision.sh, from a checkout of 2AMLogic/2am
#
# After the need_* calls a helper wants: scratch, record, klt_cmd (the client as an array, for `timeout`),
# klt (the same as a function), record_rails and record_corners (the declared request names, each in name order) and
# declared <request>, which refuses a request the record does not declare.

export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 AWS_METADATA_SERVICE_TIMEOUT=10 AWS_METADATA_SERVICE_NUM_ATTEMPTS=8

die() { echo "${0##*/}: $*" >&2; exit 2; }

# The client as need_pin builds it, and the function that runs it.
klt_cmd=()
klt() { [ "${#klt_cmd[@]}" -gt 0 ] || die "the client was asked for before need_pin"; "${klt_cmd[@]}" "$@"; }

need_scratch() {
  [ -n "${SCRATCH:-}" ] || die "SCRATCH=<directory> is required: the window's scratch directory (no default)"
  scratch="$SCRATCH"
  export SCRATCH
}

need_record() {
  [ -n "${RECORD:-}" ] || die "RECORD=<record> is required: the record directory under layout/temp_por_top/pex/records/ (no default)"
  record="$(cd "$RECORD" 2>/dev/null && pwd)" || die "RECORD=$RECORD is not a directory"
  [ -d "$record/pextb-grid" ] || die "RECORD=$RECORD holds no pextb-grid/"
  record_rails=()
  record_corners=()
  local path name
  for path in "$record"/pextb-grid/request-*.json; do
    [ -e "$path" ] || continue
    name="${path##*/request-}"; name="${name%.json}"
    if [[ "$name" =~ ^ramp-[0-9]p[0-9]{3}$ ]]; then record_rails+=("$name")
    elif [[ "$name" =~ ^ramp-[0-9]p[0-9]{3}-[a-z]{2}n?[0-9]+c$ ]]; then record_corners+=("$name")
    else die "pextb-grid/request-$name.json names neither a rail request nor a one-corner request"; fi
  done
  [ "${#record_rails[@]}" -gt 0 ] || die "RECORD=$RECORD declares no rail request under pextb-grid/"
  export RECORD
}

need_pin() {
  [[ "${KLT_PIN:-}" =~ ^[0-9a-f]{7,40}$ ]] || die "KLT_PIN=<commit> is required: the klayout-tools commit the client runs as, layout/pdk.json klt_commit_pin (no default)"
  klt_cmd=(uvx --from "git+https://github.com/2AMLogic/klayout-tools@$KLT_PIN" klt)
  export KLT_PIN
}

# A run directory, a timeline or an attempt file of a request the record does not declare is refused, never skipped.
refuse_undeclared() {
  local path name undeclared=()
  local known=" ${record_rails[*]} ${record_corners[*]+"${record_corners[*]}"} "
  for path in "$scratch"/ramp-*/ "$scratch"/*.timeline "$scratch"/att/*; do
    [ -e "$path" ] || continue
    name="${path%/}"; name="${name##*/}"
    case "$name" in *.attempt*) name="${name%%.attempt*}" ;; *.timeline) name="${name%.timeline}" ;; esac
    case "$name" in ramp-*) [[ "$known" == *" $name "* ]] || undeclared+=("$name") ;; esac
  done
  [ "${#undeclared[@]}" -eq 0 ] || die "$scratch holds evidence of a request $RECORD does not declare: ${undeclared[*]}"
}

declared() { [ -f "$record/pextb-grid/request-$1.json" ] || die "request $1 is not declared: $record/pextb-grid/request-$1.json does not exist"; }
