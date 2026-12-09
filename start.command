#!/usr/bin/env bash
# Double-click this file in Finder to start FDE Trainer on a Mac.
# The first time, macOS may ask you to confirm: right-click the file and choose Open.
cd "$(dirname "$0")"
bash ./run.sh   # bash: works also when the file lost its "executable" mark (a ZIP download)
echo
read -n 1 -s -r -p "The app has stopped. Press any key to close this window."
