# Bambu Studio CLI (official release, same slicer and P2S profiles as the desktop app)
# The AppImage is unpacked without running it, so this also builds on machines that cannot execute it.
FROM ubuntu:24.04 AS unpack
ARG BS_VERSION=v02.09.01.70
ARG BS_BUILD=20261103183404
ARG BS_SHA256=668dabb1be53c758189ed6bc89935285dea5e0af46216546b1bafd6882e9aff0
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl squashfs-tools python3 \
 && rm -rf /var/lib/apt/lists/*
RUN curl -fsSL -o /bs.AppImage \
      "https://github.com/bambulab/BambuStudio/releases/download/${BS_VERSION}/BambuStudio_ubu24-${BS_VERSION}-${BS_BUILD}.AppImage" \
 && echo "${BS_SHA256}  /bs.AppImage" | sha256sum -c - \
 && OFFSET=$(python3 -c "import struct; f=open('/bs.AppImage','rb'); h=f.read(64); \
shoff=struct.unpack_from('<Q',h,0x28)[0]; ent,num=struct.unpack_from('<HH',h,0x3A); print(shoff+ent*num)") \
 && unsquashfs -q -o "$OFFSET" -d /opt/bambu-studio /bs.AppImage \
 && chmod -R a+rX /opt/bambu-studio \
 && rm /bs.AppImage

FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive LC_ALL=C
RUN apt-get update && apt-get install -y --no-install-recommends \
      xvfb xauth libgl1 libglu1-mesa libgl1-mesa-dri libegl1 libfontconfig1 libdbus-1-3 \
      libgtk-3-0t64 libwebkit2gtk-4.1-0 libgstreamer1.0-0 libgstreamer-plugins-base1.0-0 \
      libwayland-server0 libwayland-client0 libx11-6 libpangoft2-1.0-0 fonts-dejavu-core \
      python3 python3-venv \
 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /srv/
RUN python3 -m venv /srv/venv && /srv/venv/bin/pip install --no-cache-dir -r /srv/requirements.txt
COPY --from=unpack /opt/bambu-studio /opt/bambu-studio
COPY profiles.py server.py /srv/
ENV LD_LIBRARY_PATH=/opt/bambu-studio/bin HOME=/tmp PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
# uid 1000 is the built-in "ubuntu" user
USER 1000
EXPOSE 8000
CMD ["/srv/venv/bin/uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8000"]
