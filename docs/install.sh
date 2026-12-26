#!/bin/sh
# Set Herdwright up on a Mac with one command: curl -fsSL https://hw.sumitkpandit.com/install.sh | sh
# It gets git (Apple's command line tools), gets the code into ~/herdwright and runs its bin/hw-setup, which installs
# the rest and opens Herdwright. A checkout already there is used as it is: never pulled, moved or written over.
# Everything is in functions and main is called on the last line, so a download that was cut short runs nothing.
# Apple's installer works in a window of its own: wait, until that window's app is gone without the tools.
wait_for_apple_tools() {
  seen=; tries=0
  until xcode-select -p >/dev/null 2>&1; do
    if pgrep -f 'Install Command Line Developer Tools' >/dev/null 2>&1; then
      seen=1
    elif [ -n "$seen" ] || [ "$tries" -ge 12 ]; then
      xcode-select -p >/dev/null 2>&1; return
    fi
    tries=$((tries + 1)); sleep 5
  done
}
main() {
  checkout=$HOME/herdwright
  source=https://github.com/SumitKPandit/Herdwright.git
  again='run the same command again'
  if [ "$(uname -s)" != Darwin ]; then
    echo 'This command sets up macOS only. Follow "Install": https://github.com/SumitKPandit/Herdwright/blob/main/docs/reference.md#install'
    return 1
  fi
  # The script arrives on stdin, so the person's answers come from the terminal itself.
  if ! (: </dev/tty) 2>/dev/null; then
    echo 'Setup asks you questions and found no terminal: paste the command into Terminal.'
    return 1
  fi
  if ! xcode-select -p >/dev/null 2>&1; then
    echo "Installing Apple's command line tools (git comes with them): choose Install in the window that opens."
    echo 'It takes some minutes.'
    xcode-select --install
    if ! wait_for_apple_tools; then
      echo "Apple's tools were not installed: $again, and choose Install."
      return 1
    fi
  fi
  if [ ! -e "$checkout" ]; then
    echo "Getting Herdwright into $checkout"
    git clone -q "$source" "$checkout" || { echo "The download failed: check your connection, then $again."; return 1; }
  elif [ ! -f "$checkout/bin/hw-setup" ] || [ ! -e "$checkout/.git" ]; then
    echo "$checkout exists and is not Herdwright: move it aside, then $again."
    return 1
  elif ! grep -q -e '--start' "$checkout/bin/hw-setup"; then
    echo "$checkout is older than this command: update it with git -C $checkout pull, then $again."
    return 1
  fi
  # By its own name (/dev/ttys001): Claude Code and OpenCode cannot watch /dev/tty on macOS.
  "$checkout/bin/hw-setup" --start <"/dev/$(ps -o tty= -p $$ | tr -d ' ')" || { echo "Herdwright was not started: see what is listed above, then $again."; return 1; }
}
main
