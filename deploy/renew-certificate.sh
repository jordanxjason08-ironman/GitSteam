#!/bin/sh
set -eu
case "${RENEWED_LINEAGE:-}" in
  /etc/letsencrypt/live/gitsteam.example.com|/etc/letsencrypt/live/legacy.example.com)
    /usr/sbin/nginx -t
    /usr/bin/systemctl reload nginx
    ;;
esac
