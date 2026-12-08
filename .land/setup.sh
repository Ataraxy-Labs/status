#!/bin/sh
# the checks are plain Python 3 with no packages
set -e
command -v python3 >/dev/null || { apt-get update -qq && apt-get install -y -qq python3; }
