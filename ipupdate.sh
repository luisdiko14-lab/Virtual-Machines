#!/bin/bash

# Update the DNSExit dynamic DNS record for the Windows 10 VM.
# Set DNSEXIT_DNS_UPDATE_APIKEY in the environment; never hard-code API keys here.
: "${DNSEXIT_DNS_UPDATE_APIKEY:?Set DNSEXIT_DNS_UPDATE_APIKEY in the environment}"

command=(curl --fail --silent --show-error --get
  --data-urlencode "apikey=${DNSEXIT_DNS_UPDATE_APIKEY}"
  --data-urlencode "host=windows10.publicvm.com"
  https://api.dnsexit.com/dns/ud/)

if [ -d "/var/log" ]; then
  "${command[@]}" >> /var/log/ipupdate.log 2>&1
else
  "${command[@]}"
fi
