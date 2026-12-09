# naoqi-sim tablet container: a Pepper's tablet as a headless Chromium driven by Playwright, the
# machine's own architecture (specs/services/tablet.md, "The screen, a `tablet` container").
# Knows nothing of NAOqi but the head's link: it connects to ALTabletService's core on the
# tablet's network and draws what it is told.
FROM python:3.12-slim

# Debian's Chromium: built with H.264 and AAC, which the tablet's documentation asks videos in
# (Playwright's own Chromium is built without). socat relays the DevTools port to the container's
# address, so the published port's DevTools URLs are valid from the host. PulseAudio is the tablet's
# loudspeakers: Chromium plays into its one sink, whose monitor goes to the host's audio output.
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      chromium socat fonts-dejavu-core fonts-noto-cjk ca-certificates \
      pulseaudio pulseaudio-utils \
 && rm -rf /var/lib/apt/lists/*

# Playwright (Apache-2.0) drives that Chromium over the DevTools protocol, with no browser of its
# own; aiohttp (Apache-2.0) serves the viewer and the API; Pillow (MIT-CMU) decodes the screen's
# frames for a picture of it in the sim window.
RUN pip install --no-cache-dir playwright==1.49.1 aiohttp==3.11.11 pillow==11.0.0

WORKDIR /app
COPY naoqi_sim_tablet.py shell.html viewer.html /app/
# 9565: the viewer and the API; 9567: Chromium's DevTools, for a test's own Playwright
EXPOSE 9565 9567
HEALTHCHECK --interval=2s --timeout=5s --start-period=60s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:9565/health', timeout=4)"]
CMD ["python", "-u", "/app/naoqi_sim_tablet.py"]
