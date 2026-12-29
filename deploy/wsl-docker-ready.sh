#!/usr/bin/env bash
# Filewit AI - demarre Docker dans WSL s'il ne tourne pas, puis attend qu'il reponde (90 s au plus).
if ! docker info >/dev/null 2>&1; then
  service docker start >/dev/null 2>&1 || (nohup dockerd >/var/log/dockerd.log 2>&1 &)
fi
for _ in $(seq 1 45); do
  if docker info >/dev/null 2>&1; then echo "      Docker pret."; exit 0; fi
  sleep 2
done
echo "Docker ne demarre pas."
exit 1
