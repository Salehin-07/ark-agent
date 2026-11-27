"""Small text assets installed into the VM: shell shims that make common tools behave under proot.

Everything here is plain text written into the guest (``/usr/local/bin``, ``~/.ark_env``): nothing runs on the host.
These were hard-won in Ark-Agent (Kali, Ubuntu 26.04, Arch and Alpine each tripped over something under proot).
"""

GAMES_PATH_SNIPPET = ('case ":$PATH:" in *:/usr/games:*) ;; *) PATH="$PATH:/usr/games:/usr/local/games"; export PATH ;; esac\n')
ENV_FILE = ".ark_env"
# systemd's postinst runs `journalctl --update-catalog`. Inside a VM there is no real /proc mount and
# the catalog files are not usable, so it prints "/proc/ is not mounted ... Failed to update catalog".
# There is no journal in a VM anyway, so that one call is skipped; everything else runs the real binary.
JOURNALCTL_SHIM_TEXT = """#!/bin/sh
# Managed by ark: no journal exists in a VM, so rebuilding its message catalog is a no-op.
for _a; do
  [ "$_a" = "--update-catalog" ] && exit 0
done
for _j in /usr/bin/journalctl /bin/journalctl; do
  [ -x "$_j" ] && exec "$_j" "$@"
done
echo "journalctl: command not found" >&2
exit 127
"""
# /dev is the host's (read-only for us) inside a VM, and it already has fd/stdin/stdout/stderr. Login
# scripts (Kali's) that try to re-create those links would print "Permission denied" on every command.
# udev's install script rebuilds the hardware database (`systemd-hwdb update`); writing it fails with
# "Function not implemented" under proot, and a VM has no hardware to describe, so that call is skipped.
HWDB_SHIM_TEXT = """#!/bin/sh
# Managed by ark: no hardware database is needed (or writable) in a VM, so `update` is a no-op.
for _a; do
  case "$_a" in update|--update|-u) exit 0 ;; esac
done
for _j in /usr/bin/systemd-hwdb /bin/systemd-hwdb /usr/lib/systemd/systemd-hwdb; do
  [ -x "$_j" ] && exec "$_j" "$@"
done
echo "systemd-hwdb: command not found" >&2
exit 127
"""
UDEVADM_SHIM_TEXT = """#!/bin/sh
# Managed by ark: `udevadm hwdb --update` is a no-op in a VM; everything else is the real udevadm.
if [ "$1" = "hwdb" ]; then
  for _a; do
    case "$_a" in --update|-u) exit 0 ;; esac
  done
fi
for _j in /usr/bin/udevadm /bin/udevadm; do
  [ -x "$_j" ] && exec "$_j" "$@"
done
echo "udevadm: command not found" >&2
exit 127
"""
PS_SHIM_TEXT = """#!/bin/sh
# ark: busybox ps (Alpine) refuses to run without /proc/self ("do this: mount -t proc proc /proc"), which a
# VM without its own PID namespace cannot have. There, list this VM's processes from its own /proc view.
if [ -e /proc/self ]; then
  for p in /bin/ps /usr/bin/ps; do [ -x "$p" ] && exec "$p" "$@"; done
fi
u=$(id -u 2>/dev/null); [ "$u" = 0 ] && u=root
printf '%5s %-8s %5s  %s\\n' PID USER TIME COMMAND
for d in /proc/[0-9]*; do
  [ -r "$d/stat" ] || continue
  pid=${d#/proc/}
  st=$(cat "$d/stat" 2>/dev/null) || continue
  rest=${st##*) }
  set -- $rest
  t=$(( (${12:-0} + ${13:-0}) / 100 ))
  cmd=$(tr '\\0' ' ' < "$d/cmdline" 2>/dev/null)
  if [ -z "$cmd" ]; then c=${st#*(}; cmd="[${c%%)*}]"; fi
  printf '%5s %-8s %2d:%02d  %s\\n' "$pid" "$u" $((t / 60)) $((t % 60)) "$cmd"
done
"""

TOP_SHIM_TEXT = """#!/bin/sh
# ark: busybox top (Alpine) refuses to run without /proc/self. Without it, show this VM's own processes
# from its built /proc. Options: -n COUNT (number of refreshes), -d SECONDS (delay), -b (no screen clearing).
if [ -e /proc/self ]; then
  for p in /bin/top /usr/bin/top; do [ -x "$p" ] && exec "$p" "$@"; done
fi
n=0; delay=3; batch=0
while [ $# -gt 0 ]; do
  case "$1" in
    -n) n=$2; shift;; -d) delay=$2; shift;; -b) batch=1;;
    -n[0-9]*) n=${1#-n};; -d[0-9]*) delay=${1#-d};;
  esac
  shift
done
i=0
while :; do
  [ "$batch" = 1 ] || printf '\\033[H\\033[2J'
  read -r up _ < /proc/uptime 2>/dev/null
  read -r l1 l2 l3 _ < /proc/loadavg 2>/dev/null
  printf 'up %ss  load average: %s %s %s\\n' "${up%%.*}" "$l1" "$l2" "$l3"
  awk '/^MemTotal/{t=$2} /^MemAvailable/{a=$2} END{printf "Mem: %d kB total, %d kB available\\n", t, a}' /proc/meminfo 2>/dev/null
  echo
  /usr/local/bin/ps
  i=$((i + 1))
  [ "$n" -gt 0 ] && [ "$i" -ge "$n" ] && break
  sleep "$delay"
done
"""

LN_SHIM_TEXT = """#!/bin/sh
# Managed by ark: skip re-creating the standard /dev links that already exist.
for _last; do :; done
case "$_last" in
  /dev/fd|/dev/stdin|/dev/stdout|/dev/stderr)
    if [ -e "$_last" ] || [ -L "$_last" ]; then exit 0; fi ;;
esac
exec /bin/ln "$@"
"""
# Read by every non-interactive bash (BASH_ENV): makes `vm run`, plain commands and
# scripts see what a login shell would — e.g. PATH lines installers append to
# ~/.profile — once per process tree.
ENV_FILE_TEXT = """# Managed by ark: lets non-interactive commands see your login profile.
# Put PATH/exports in ~/.profile (or ~/.bash_profile) and they apply everywhere.
if [ -z "$ARK_PROFILE_LOADED" ]; then
  export ARK_PROFILE_LOADED=1
  for _rc_f in "$HOME/.bash_profile" "$HOME/.bash_login" "$HOME/.profile"; do
    if [ -r "$_rc_f" ]; then . "$_rc_f" >/dev/null 2>&1; break; fi
  done
  unset _rc_f
fi
""" + GAMES_PATH_SNIPPET
