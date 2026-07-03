#!/bin/sh
echo "post_turn hook ran at $(date -u +%Y-%m-%dT%H:%M:%SZ)" >> "$NIRMAAN_WORKSPACE/.nirmaan/post_turn.log"
exit 0
