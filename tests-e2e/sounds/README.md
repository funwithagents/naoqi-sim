# Test sounds

`tone-440hz-1s.mp3`: the live tier's MP3 (`test_audio_player_live.py`), a 440 Hz tone of our own, 1 s,
44.1 kHz mono, 64 kbit/s. Made in a throwaway container, the host having no MP3 encoder:

```
docker run --rm -v "$PWD/tests-e2e/sounds:/w" python:3.12-slim sh -c 'pip install -q lameenc && python -I -c "
import math, struct, lameenc
rate, n = 44100, 44100
pcm = b\"\".join(struct.pack(\"<h\", int(0.3 * 32767 * math.sin(2 * math.pi * 440 * i / rate)) if 441 < i < n - 441 else 0) for i in range(n))
e = lameenc.Encoder(); e.set_bit_rate(64); e.set_in_sample_rate(rate); e.set_channels(1); e.set_quality(2)
open(\"/w/tone-440hz-1s.mp3\", \"wb\").write(e.encode(pcm) + e.flush())
"'
```
