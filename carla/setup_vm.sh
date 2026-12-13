#!/usr/bin/env bash
# Run on the Lambda VM (Lambda Stack image, A10). Pulls CARLA 0.9.16, starts it headless,
# installs the Python client. Idempotent: safe to re-run.
set -euo pipefail

IMG=carlasim/carla:0.9.16

# Docker + NVIDIA runtime ship with Lambda Stack; make sure our user can use docker.
if ! docker info >/dev/null 2>&1; then
  sudo usermod -aG docker "$USER" || true
  DOCKER="sudo docker"
else
  DOCKER="docker"
fi

# Lambda ships a compute-only NVIDIA driver: add the matching GL/Vulkan libs and
# regenerate the CDI spec, or CARLA falls back to CPU Vulkan (lavapipe) and crashes.
DRV=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader)
if ! ls /usr/lib/x86_64-linux-gnu/libGLX_nvidia.so.0 >/dev/null 2>&1; then
  PKG=$(dpkg -l | awk '/libnvidia-compute-[0-9]+/{print $2; exit}' | sed 's/compute/gl/; s/:amd64//')
  VER=$(dpkg -l | awk '/libnvidia-compute-[0-9]+/{print $3; exit}')
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q "$PKG=$VER"
  sudo nvidia-ctk cdi generate --output=/var/run/cdi/nvidia.yaml
fi
echo "driver $DRV"

$DOCKER pull "$IMG"

if ! $DOCKER ps --format '{{.Names}}' | grep -qx carla; then
  $DOCKER rm -f carla >/dev/null 2>&1 || true
  $DOCKER run -d --name carla --privileged --gpus all --net=host -e NVIDIA_DRIVER_CAPABILITIES=all -e NVIDIA_VISIBLE_DEVICES=all \
    "$IMG" bash CarlaUE4.sh -RenderOffScreen -nosound -quality-level=Epic
fi

python3 -m pip install --user --break-system-packages --quiet carla==0.9.16 numpy pillow

# Wait for the RPC port (2000) to answer.
for i in $(seq 1 60); do
  if python3 -c "import carla; c=carla.Client('localhost',2000); c.set_timeout(5); print(c.get_world().get_map().name)" 2>/dev/null; then
    echo "CARLA up"; exit 0
  fi
  sleep 5
done
echo "CARLA did not come up; check: $DOCKER logs carla" >&2
exit 1
