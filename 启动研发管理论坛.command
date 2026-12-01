#!/bin/zsh
set -eu
cd -- "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if [[ ! -f .local/ready ]]; then
    ./forum setup
fi
./forum start
open 'http://127.0.0.1:4567/'
