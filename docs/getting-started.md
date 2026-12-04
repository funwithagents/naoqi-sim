# Getting started

Your first simulated NAO: install naoqi-sim, build its images, run the robot, connect to it, stop it. Allow about half an hour, most of it the one-time image build.

This page runs a NAO V6 on NAOqi 2.8, the robot with everything. A Pepper on NAOqi 2.5 follows the same steps: see [A Pepper instead](#a-pepper-instead).

## 1. Check what you need

- macOS on Apple silicon, Linux x86_64 or Windows x64.
- Docker, running: `docker info` must answer.
- [uv](https://docs.astral.sh/uv/): `uv --version` must answer. uv installs the right Python itself.
- Free disk: about 11 GB for NAOqi 2.8, 7 GB for 2.1, 7 GB for 2.5, 21 GB for all three.

## 2. Install

```bash
uv tool install --python 3.12 "naoqi-sim[viewer,webcam] @ git+https://github.com/funwithagents/naoqi-sim"
```

This gives you the `naoqi-sim` command. The `viewer` and `webcam` extras are what the window and the webcam need; leave them out on a server.

## 3. Build the images

```bash
naoqi-sim fetch-and-build-images --naoqi 2.8
```

naoqi-sim downloads Aldebaran's desktop NAOqi, the robot's animations and the C++ SDK for NAOqi 2.8 from Aldebaran's public repositories, checks their hashes, builds the Docker images and boots the robot once to verify it. This takes about 20 minutes and is done once. Use `--naoqi 2.1` for a NAO V5, `--naoqi 2.5` for a Pepper, or several at once (`--naoqi 2.1 2.8`); each version you add is more to download and store.

## 4. Get the NAO's meshes (optional)

```bash
naoqi-sim fetch-meshes
```

The window can draw the robot with Aldebaran's own meshes. They are under CC BY-NC-ND 4.0 (non-commercial): the command explains what it installs, then shows the license, and installs them once you have typed `yes` to both. Without them the robot is drawn with simple shapes, and everything else works the same.

## 5. Run the robot

```bash
naoqi-sim run --naoqi 2.8 --viewer --mic --controls
```

The terminal shows each step of the start, then:

```
NAOqi 2.8 (sim): NAOqi 2.8.7.4 ready at tcp://127.0.0.1:9559 (Ctrl-C to stop)
NAOqi 2.8 (sim): controls at http://127.0.0.1:9564/
```

You now have:

- **a window** showing the robot, crouched and at rest, with what its two cameras see in the corner;
- **the controls page** in your browser, to wake it up, change its posture, switch Autonomous Life on, touch its sensors and cover its cameras;
- **its ears**: your microphone (macOS asks for access once);
- **its voice** on your loudspeaker.

The **Mic** and **Robot** buttons at the top right of the controls page mute your microphone (switched off: the robot hears silence) and your loudspeakers (the robot speaks on, unheard).

On the controls page, click **Wake up**, then **Stand**.

## 6. Connect to it

The robot is at `127.0.0.1`, port 9559, as a NAO on your network would be at its own address.

**Choregraphe**: *Connection > Connect to…*, the fixed IP `127.0.0.1`, port 9559. Then run a behavior: a Say box speaks on your loudspeaker, an animation moves the robot in the window.

**A Python script**, with the `qi` package (it came with naoqi-sim; in a project of yours, see [guides/python.md](guides/python.md)):

```python
import qi

session = qi.Session()
session.connect("tcp://127.0.0.1:9559")
session.service("ALTextToSpeech").say("Hello!")
session.service("ALMotion").wakeUp()
session.service("ALRobotPosture").goToPosture("Stand", 0.8)
```

**Autonomous Life**: on the controls page, switch **Life** on. The robot stands up, looks around and turns to the faces it sees; with `--webcam` added to the command, that face is yours. As on a NAO, what it then says and launches comes from the dialog topics and applications installed on it: install yours from Choregraphe, they stay installed from one run to the next.

## 7. Stop it

`Ctrl-C` in the terminal stops the robot and removes its containers. Closing the window alone does not stop it. If a run died without stopping (a closed laptop, a killed terminal), `naoqi-sim cleanup` removes what it left.

## A Pepper instead

NAOqi 2.5 runs a Pepper. Its meshes are not published for the window yet, so step 4 changes nothing for it: the window draws it with simple shapes.

```bash
naoqi-sim fetch-and-build-images --naoqi 2.5
naoqi-sim run --naoqi 2.5 --viewer --webcam --mic --controls
```

The window shows the Pepper and the controls page its sensors. Click **Wake up**, then **Stand**, and connect Choregraphe 2.5 or a script as in step 6. The robot speaks, plays sounds, hears your microphone, recognises speech, moves its joints and its base, feels touch, and detects your face through the webcam. With Life on (`setup.life_on`, or the Life switch of the controls page), it follows your face, but does not start talking by itself yet. [reference/versions-and-robots.md](reference/versions-and-robots.md) has the list, against a NAO.

## Next

- Other options of `run`, and the other commands: [reference/cli.md](reference/cli.md).
- More languages, Life on at boot, another scene: a config file, [reference/configuration.md](reference/configuration.md).
- What the robot can and cannot do: [features.md](features.md), [reference/differences-from-a-real-robot.md](reference/differences-from-a-real-robot.md).
- Starting the robot from your own program or your tests: [guides/python.md](guides/python.md).
