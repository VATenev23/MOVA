#!/usr/bin/env bash
# Create, or find, MOVA's Oracle Cloud server with the OCI CLI (decision 0004).
# Run on a laptop once `oci` works (~/.oci/config with an API key, README §0).
#
#   bash deploy/oracle-up.sh                    # network + one pass over the 3 ADs
#   RETRY_HOURS=8 bash deploy/oracle-up.sh      # keep retrying "Out of host capacity"
#   bash deploy/oracle-up.sh budget <email>     # €1/month budget: email on any cost
#
# Safe to run again: every resource is looked up by name before it is created,
# and a second server is never launched. Always Free sizes only: A1.Flex with
# 2 OCPU / 12 GB (falls back to 1 OCPU / 6 GB), a 50 GB boot volume.
# Prints the public IP and the next command (deploy/push.sh).
set -euo pipefail
export SUPPRESS_LABEL_WARNING=True

OCI="${OCI:-$(command -v oci || echo "$HOME/.oci/cli-venv/bin/oci")}"
CONFIG="${OCI_CLI_CONFIG_FILE:-$HOME/.oci/config}"
SSH_PUB="${SSH_PUB:-$HOME/.ssh/mova_server.pub}"
RETRY_HOURS="${RETRY_HOURS:-0}"
NAME=mova
SHAPE=VM.Standard.A1.Flex
SIZES=('{"ocpus":2,"memoryInGBs":12}' '{"ocpus":1,"memoryInGBs":6}')

[ -x "$OCI" ] || { echo "OCI CLI not found: pip install oci-cli (README §0)"; exit 1; }
T=$(awk -F= '/^tenancy/{print $2; exit}' "$CONFIG")
[ -n "$T" ] || { echo "no tenancy in $CONFIG"; exit 1; }
say() { echo "$(date -u +%H:%M:%S) $*"; }
q() { "$OCI" "$@" --raw-output 2>/dev/null || true; }   # first match or ""

if [ "${1:-}" = budget ]; then
    EMAIL="${2:?usage: oracle-up.sh budget <email>}"
    B=$(q budgets budget list -c "$T" --display-name mova-1eur --query 'data[0].id')
    if [ -z "$B" ]; then
        B=$("$OCI" budgets budget create -c "$T" --target-type COMPARTMENT --targets "[\"$T\"]" \
            --amount 1 --reset-period MONTHLY --display-name mova-1eur \
            --description "MOVA should cost 0; any actual spend sends an email" \
            --query data.id --raw-output)
        "$OCI" budgets alert-rule create --budget-id "$B" --type ACTUAL --threshold 1 \
            --threshold-type PERCENTAGE --display-name any-spend --recipients "$EMAIL" \
            --message "Oracle Cloud is charging for something: MOVA should cost 0." > /dev/null
    fi
    say "budget mova-1eur: $B"
    exit 0
fi

# --- Network: VCN, internet gateway, route to it, firewall, public subnet ---
VCN=$(q network vcn list -c "$T" --display-name "$NAME-vcn" --lifecycle-state AVAILABLE --query 'data[0].id')
if [ -z "$VCN" ]; then
    VCN=$("$OCI" network vcn create -c "$T" --cidr-block 10.0.0.0/16 --display-name "$NAME-vcn" \
        --dns-label "$NAME" --wait-for-state AVAILABLE --query data.id --raw-output 2>/dev/null)
    say "created VCN"
fi
IGW=$(q network internet-gateway list -c "$T" --vcn-id "$VCN" --display-name "$NAME-igw" --query 'data[0].id')
if [ -z "$IGW" ]; then
    IGW=$("$OCI" network internet-gateway create -c "$T" --vcn-id "$VCN" --is-enabled true \
        --display-name "$NAME-igw" --wait-for-state AVAILABLE --query data.id --raw-output 2>/dev/null)
    say "created internet gateway"
fi
RT=$(q network vcn get --vcn-id "$VCN" --query 'data."default-route-table-id"')
SL=$(q network vcn get --vcn-id "$VCN" --query 'data."default-security-list-id"')

# Rewritten every run, so the firewall is always exactly this list.
"$OCI" network route-table update --rt-id "$RT" --force \
    --route-rules "[{\"destination\":\"0.0.0.0/0\",\"destinationType\":\"CIDR_BLOCK\",\"networkEntityId\":\"$IGW\"}]" > /dev/null 2>&1
tcp() { echo "{\"protocol\":\"6\",\"source\":\"0.0.0.0/0\",\"sourceType\":\"CIDR_BLOCK\",\"isStateless\":false,\"tcpOptions\":{\"destinationPortRange\":{\"min\":$1,\"max\":$1}},\"description\":\"$2\"}"; }
INGRESS="[$(tcp 22 SSH),$(tcp 80 HTTP),$(tcp 443 HTTPS),
  {\"protocol\":\"1\",\"source\":\"0.0.0.0/0\",\"icmpOptions\":{\"type\":3,\"code\":4}},
  {\"protocol\":\"1\",\"source\":\"10.0.0.0/16\",\"icmpOptions\":{\"type\":3}}]"
EGRESS='[{"protocol":"all","destination":"0.0.0.0/0","destinationType":"CIDR_BLOCK","isStateless":false}]'
"$OCI" network security-list update --security-list-id "$SL" --force \
    --ingress-security-rules "$INGRESS" --egress-security-rules "$EGRESS" > /dev/null 2>&1
say "firewall: TCP 22, 80, 443 in; everything out"

SUBNET=$(q network subnet list -c "$T" --vcn-id "$VCN" --display-name "$NAME-public" --query 'data[0].id')
if [ -z "$SUBNET" ]; then
    SUBNET=$("$OCI" network subnet create -c "$T" --vcn-id "$VCN" --cidr-block 10.0.0.0/24 \
        --display-name "$NAME-public" --dns-label public --wait-for-state AVAILABLE \
        --query data.id --raw-output 2>/dev/null)
    say "created subnet"
fi

# --- Server ---
existing() {
    for state in RUNNING PROVISIONING STARTING STOPPED STOPPING; do
        id=$(q compute instance list -c "$T" --display-name "$NAME" --lifecycle-state "$state" --query 'data[0].id')
        [ -n "$id" ] && { echo "$id"; return 0; }
    done
    return 0
}
public_ip() {
    q compute instance list-vnics --instance-id "$1" --query 'data[0]."public-ip"'
}

ID=$(existing)
if [ -z "$ID" ]; then
    [ -f "$SSH_PUB" ] || { echo "no SSH public key at $SSH_PUB"; exit 1; }
    IMAGE=$(q compute image list -c "$T" --operating-system "Canonical Ubuntu" --operating-system-version 24.04 \
        --shape "$SHAPE" --sort-by TIMECREATED --sort-order DESC --query 'data[0].id')
    [ -n "$IMAGE" ] || { echo "no Ubuntu 24.04 image for $SHAPE"; exit 1; }
    # Plain word splitting, not mapfile: macOS still ships bash 3.2.
    ADS=($("$OCI" iam availability-domain list -c "$T" --query 'data[].name' 2>/dev/null | tr -d '[]", '))
    deadline=$(( $(date +%s) + RETRY_HOURS * 3600 ))
    err=$(mktemp)
    while [ -z "$ID" ]; do
        for size in "${SIZES[@]}"; do
            for ad in "${ADS[@]}"; do
                # Another run may have launched it meanwhile: never launch twice.
                ID=$(existing); [ -n "$ID" ] && break 3
                if ID=$("$OCI" compute instance launch -c "$T" --availability-domain "$ad" \
                        --shape "$SHAPE" --shape-config "$size" --image-id "$IMAGE" \
                        --subnet-id "$SUBNET" --assign-public-ip true \
                        --ssh-authorized-keys-file "$SSH_PUB" --boot-volume-size-in-gbs 50 \
                        --display-name "$NAME" --wait-for-state RUNNING --max-wait-seconds 900 \
                        --query data.id --raw-output 2>"$err"); then
                    say "launched in $ad with $size"; break 3
                fi
                ID=""
                say "$ad $size: $(grep -o '"message": "[^"]*"' "$err" | head -1 | cut -d'"' -f4)"
                sleep 20
            done
        done
        if [ "$(date +%s)" -ge "$deadline" ]; then
            rm -f "$err"
            echo "No capacity yet. Run again later, or with RETRY_HOURS=8 to keep trying."
            exit 2
        fi
        sleep 90
    done
    rm -f "$err"
fi

IP=$(public_ip "$ID")
say "server $NAME: ${IP:-no public IP yet}"
[ -n "$IP" ] && echo "Next: bash deploy/push.sh ubuntu@$IP"
