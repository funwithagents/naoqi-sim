# naoqi-sim speech engine container: Piper (onnxruntime), native architecture (no emulation).
# Knows nothing about NAOqi: it synthesizes a list of text / mark / pause items, streams PCM to
# the host audio output and returns the timings (specs/container/tts-engine.md).
FROM python:3.12-slim

RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends curl ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# piper-tts is GPL-3.0-or-later (it embeds eSpeak NG): it lives in this container, built on the
# user's machine and never pushed (specs/_overview.md, "Licensing").
RUN pip install --no-cache-dir piper-tts==1.8.0 numpy==2.5.5

# The default languages' voices (server.py's DEFAULT_LANGUAGES, the config's default), so a default
# config speaks with no download at run time. Any other installed language's voice is downloaded
# on its first use into the language packs volume, at /language-packs/tts-voices. Every voice comes from the same piper-voices
# release (server.py's VOICES_TAG); each voice's licence is in tts-engine.md, "Voices". Each file
# is checked against its SHA-256 (server.py's VOICE_SHA256), and any failure fails the build.
ARG VOICES_TAG=v1.0.0
ARG VOICE_BASE=https://huggingface.co/rhasspy/piper-voices/resolve/$VOICES_TAG
WORKDIR /voices-builtin/$VOICES_TAG
RUN set -e; \
    fetch() { curl -sSfL --retry 4 --retry-delay 15 -o "$2" "$VOICE_BASE/$1"; echo "$3  $2" | sha256sum -c -; }; \
    fetch en/en_GB/jenny_dioco/medium/en_GB-jenny_dioco-medium.onnx en_GB-jenny_dioco-medium.onnx \
      469c630d209e139dd392a66bf4abde4ab86390a0269c1e47b4e5d7ce81526b01; \
    fetch en/en_GB/jenny_dioco/medium/en_GB-jenny_dioco-medium.onnx.json en_GB-jenny_dioco-medium.onnx.json \
      a9a7a93a317c9a3cb6563e37eb057df9ef09c06188a8a4341b0fcb58cba54dd4; \
    fetch fr/fr_FR/siwis/medium/fr_FR-siwis-medium.onnx fr_FR-siwis-medium.onnx \
      641d1ab097da2b81128c076810edb052b385decc8be3381814802a64a73baf99; \
    fetch fr/fr_FR/siwis/medium/fr_FR-siwis-medium.onnx.json fr_FR-siwis-medium.onnx.json \
      39479916c2db192b5ac9764daddd0c744d83e023ad890c6976c0633ae4df8959; \
    ls -la

WORKDIR /app
COPY server.py /app/server.py
ENV NAOQI_SIM_SOUNDCARD=host.docker.internal:9562 \
    NAOQI_SIM_LANGUAGES=English,French
EXPOSE 8080
CMD ["python", "-u", "/app/server.py"]
