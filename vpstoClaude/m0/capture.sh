#!/bin/sh
# Run on the independent Linux observation device, not on the protected host.
set -eu
if [ "$#" -ne 2 ]; then
    echo "Usage: sh capture.sh INTERFACE /private/path/R01-T03-gateway.pcap" >&2
    exit 1
fi
case "$2" in
    /*.pcap) ;;
    *) echo "Use an absolute .pcap path in a private evidence directory." >&2; exit 1 ;;
esac
umask 077
set -C
{
    printf 'start_utc=%s interface=%s\n' "$(date -u +%FT%TZ)" "$1" >&2
    # tcpdump receives Ctrl+C directly and writes its packet/drop counts to stderr.
    result=0
    tcpdump -i "$1" -U -s 0 -w - > "$2" || result=$?
    printf 'end_utc=%s tcpdump_exit=%s\n' "$(date -u +%FT%TZ)" "$result" >&2
    exit "$result"
} 2> "$2.log"
