#!/bin/bash
# NAOqi 2.5 entrypoint. One naoqi-service process holds every module and is itself the service
# directory on the public port 9559; our modules are naoqi.ALModule objects registered in it, as on
# 2.1. The suite's own layout (naoqi-bin, a launcher that starts naoqi-service on a port of its own)
# is not used: a client outside the container cannot reach that second process
# (specs/container/container.md, "Network layout"). The launcher's three services load from the
# autoload copy's core section instead, right after `launcher`.
#
# Our modules take the place of ALTextToSpeech and ALAudioPlayer in NAOqi's own boot: the autoload
# copy is without the built-ins' library and with ours right after pythonbridge (the relay, the
# loader, which loads our Python modules, then the C++ fronts), so every module loaded afterwards
# finds them (specs/container/service-replacement.md, "Replacing a built-in";
# specs/container/container.md, "Entrypoint").
. "$(dirname "$0")/entrypoint-lib.sh"

LEFT_OUT="audioout"                       # ALTextToSpeech's and ALAudioPlayer's library
OURS="naoqi_sim_audio_device_relay,naoqi_sim_loader,naoqi_sim_speech_front,naoqi_sim_audio_player_front"
MODULES="naoqi_sim_status_almodule naoqi_sim_speech_almodule naoqi_sim_audio_device_almodule naoqi_sim_audio_player_almodule" # ours, loaded by the loader in order
REPLACED="ALTextToSpeech ALAudioPlayer"   # the built-in names our modules take
ADDED="ALAudioDevice _NaoqiSimAudioRelay _NaoqiSimTextToSpeech _NaoqiSimAudioPlayer" # names no built-in holds, which we register
# The services naoqi-bin holds in the suite's layout, loaded here in naoqi-service, and their names.
LAUNCHER_ENTRIES="launcher:logmanager.LogManager,packagemanager.PackageManager,servicemanager.ALServiceManager"
LAUNCHER="LogManager PackageManager ALServiceManager"
LAST="ALDialog"                           # registered last at boot (dialog, the last entry)

robot_model 1.8 pepper  # a Pepper 1.8, the one robot this NAOqi runs
write_autoload "$LEFT_OUT" "pythonbridge:$OURS" "$LAUNCHER_ENTRIES"
export NAOQI_SIM_PYTHON_MODULES="$MODULES" NAOQI_SIM_MODULES_DIR="$NAOQI_HOME/modules"
export NAOQI_SIM_LOOPBACK_9559=naoqi  # NAOqi is 9559, inside as outside (NaoqiSim/Loopback9559)
# naoqi-service reads its autoload file and its prefix from the environment, as naoqi-bin gives
# them to it in the suite's layout. AL_DISABLE_LIFE: Life stays `disabled` at boot instead of
# starting in `solitary`, and a client's setState still works (specs/container/autonomous-life.md).
export AL_AUTOLOAD_FILE="$AUTOLOAD" QI_SDK_PREFIX="$NAOQI_HOME" AL_DISABLE_LIFE=1
NAOQI_BIN=naoqi-service
start_naoqi tcp://127.0.0.1:9559 --qi-standalone --qi-listen-url tcp://0.0.0.0:9559 "$@"
wait_for_naoqi ALLauncher ALPythonBridge $LAUNCHER $LAST
check_answer replaced $REPLACED
check_answer added $ADDED
check_answer "launcher's" $LAUNCHER
robot_state
mark_ready
