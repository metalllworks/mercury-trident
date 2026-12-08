# In Text-Only mode, signing in on a console lands in the Mercury prompt, with bash one word away.
case "$(tty)" in /dev/tty[1-6])
  if grep -q 'hermes.mode=text' /proc/cmdline 2>/dev/null && [ -z "$MERCURY_SHELL" ] && [ "$(id -u)" -ne 0 ]; then
    export MERCURY_SHELL=1; echo "Type apps for the app menu (Files, Task Manager, Settings, Store...), linux for a regular shell, exit to log out."; mercury; logout
  fi;;
esac
