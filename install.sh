#!/bin/bash
set -e

# Installs slabcli and its dependencies in editable mode, so a `git pull` updates the tool in place
pip3 install -e "$(dirname "$0")"
