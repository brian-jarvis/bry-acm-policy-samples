#!/bin/bash
# Builds the Go render harness (hbin) with podman, so no local Go toolchain is needed.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
WORK=${HARNESS_WORK:-${TMPDIR:-/tmp}/cluster-upgrades-harness}
mkdir -p "$WORK/src"
cp "$HERE/main.go" "$HERE/go.mod" "$HERE/go.sum" "$WORK/src/"
podman run --rm \
  -v "$WORK/src":/src:Z -v "$WORK":/out:Z -v cluster-upgrades-gomod:/go \
  -w /src -e GOFLAGS=-mod=mod -e CGO_ENABLED=0 -e GOCACHE=/tmp/gocache \
  docker.io/library/golang:1.24 go build -o /out/hbin .
echo "built $WORK/hbin"
