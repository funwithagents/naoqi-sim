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

LEFT_OUT="audioout peopleperception sittingpeopledetection engagementzones gazeanalysis wavingdetection" # ALTextToSpeech's and ALAudioPlayer's library; ALPeoplePerception's and the four modules chained to its graph (specs/services/perception-stubs.md)
OURS="naoqi_sim_audio_device_relay,naoqi_sim_loader,naoqi_sim_speech_front,naoqi_sim_audio_player_front"
MODULES="naoqi_sim_status_almodule naoqi_sim_system_qiservice naoqi_sim_speech_almodule naoqi_sim_audio_device_almodule naoqi_sim_audio_player_almodule naoqi_sim_speech_recognition_almodule naoqi_sim_face_detection_almodule naoqi_sim_people_perception_almodule naoqi_sim_engagement_zones_almodule naoqi_sim_launchpad_people_almodule naoqi_sim_perception_stubs_almodule naoqi_sim_brightness_statistics_qiservice" # ours, loaded by the loader in order
REPLACED="ALTextToSpeech ALAudioPlayer ALPeoplePerception" # the built-in names our modules take
ADDED="ALSystem ALAudioDevice _NaoqiSimAudioRelay _NaoqiSimTextToSpeech _NaoqiSimAudioPlayer ALSpeechRecognition ALFaceDetection ALEngagementZones ALGazeAnalysis ALSittingPeopleDetection ALWavingDetection _UserIdentification _NaoqiSimPerceptionSources _NaoqiSimLaunchpadPeople _ALBrightnessStatistics" # names no built-in holds, which we register (after ALEngagementZones: stubs)
# The services naoqi-bin holds in the suite's layout, loaded here in naoqi-service, and their names.
LAUNCHER_ENTRIES="launcher:logmanager.LogManager,packagemanager.PackageManager,servicemanager.ALServiceManager"
LAUNCHER="LogManager PackageManager ALServiceManager"
LAST="ALDialog"                           # registered last at boot (dialog, the last entry)
# The tracking processes awareness follows a person with: the suite's own, once the segmentation
# settings the people library loaded are loaded in its place (specs/services/perception-stubs.md).
KEPT="_ALFastPersonTracking _ALFindPersonHead"
# The built-ins a Pepper autoloads that the suite ships but does not, which Life calls (expressiveness;
# blinking is a qi module, named with its service as the suite names those;
# after behaviormanager; blinking and autonomous moves after basicawareness, which autonomous
# moves needs loaded first (measured: after alpanoramacompass it registers nothing), so before
# autonomouslife), and the names they register.
ADDED_ENTRIES="behaviormanager:expressiveness basicawareness:autonomousblinking.ALAutonomousBlinking,autonomousmoves"
BUILTINS="_ALExpressiveness ALAutonomousBlinking ALAutonomousMoves"

# A Pepper's tablet (specs/services/tablet.md), when the sim has one: ALTabletService's C++ front
# after the other fronts, its core _NaoqiSimTablet loaded by the loader with our other modules.
# The suite's own _ALAutonomousTablet after the dialog, as a Pepper autoloads it: Life's
# configuration drives the tablet through it.
if [ "${NAOQI_SIM_TABLET:-0}" = 1 ]; then
  OURS="$OURS,naoqi_sim_tablet_front"
  MODULES="$MODULES naoqi_sim_tablet_almodule"
  ADDED="$ADDED ALTabletService _NaoqiSimTablet"
  ADDED_ENTRIES="$ADDED_ENTRIES dialog:autonomoustablet._ALAutonomousTablet"
  BUILTINS="$BUILTINS _ALAutonomousTablet"
fi

# A Pepper's web server (specs/services/tablet.md, "The robot's web server"): nginx with the robot's
# locations, and the robot's own QiMessaging bridge, which nginx proxies socket.io to on 8002.
WEB_PORT=${NAOQI_SIM_WEB_PORT:-80}
NGINX_CONF="$NAOQI_HOME/etc/naoqi-sim-nginx.conf"
BRIDGE="$NAOQI_HOME/bin/qimessaging-json"

# web_get <path>: whether the web server answers a GET of <path> with 200 (bash's /dev/tcp).
web_get() {
  local status
  exec 3<>"/dev/tcp/127.0.0.1/$WEB_PORT" || return 1
  printf 'GET %s HTTP/1.0\r\nHost: localhost\r\n\r\n' "$1" >&3
  read -r -t 3 status <&3
  exec 3<&- 3>&-
  case "$status" in *" 200 "*) return 0 ;; esac
  return 1
}

# tablet_life_off: a Pepper's tablet with Life off from boot shows the idle screen in its
# `disabled` state (0), as Life leaves it when it goes `disabled` (specs/services/tablet.md,
# "`_ALAutonomousTablet` and Life's transitions"): Life starting `disabled` never runs that rule,
# and the screen kept the tablet's default look. The head keeps the state until the tablet connects.
tablet_life_off() {
  [[ ${NAOQI_SIM_TABLET:-0} == 1 && ${NAOQI_SIM_ROBOT_LIFE:-off} != on ]] || return 0
  local out
  out=$(call ALTabletService._setOpenGLState 0 --hidden --json 2>&1) \
    || fail "ALTabletService._setOpenGLState failed: $out"
  log "tablet: the idle screen in Life's disabled state"
}

# web_server: nginx and the bridge, run beside NAOqi and stopped with it, then checked through
# nginx: a JavaScript library and the bridge's socket.io handshake.
web_server() {
  nginx -c "$NGINX_CONF" -g "daemon off;" &
  local nginx=$!
  HELPER_PIDS="$HELPER_PIDS $nginx"
  python2 "$BRIDGE" "tcp://127.0.0.1:$PUBLIC_PORT" >/dev/null 2>&1 &  # NAOqi, its one argument
  HELPER_PIDS="$HELPER_PIDS $!"
  trap 'kill -TERM $NAOQI_PID $HELPER_PIDS 2>/dev/null' TERM INT
  local i
  for i in $(seq 1 100); do
    if web_get /libs/qi/2/qi.js 2>/dev/null && web_get /libs/qimessaging/2/socket.io/1/ 2>/dev/null; then
      log "web server on $WEB_PORT: the libraries and the QiMessaging bridge answer"
      return
    fi
    kill -0 "$nginx" 2>/dev/null || fail "nginx exited: the web server is not running"
    sleep 0.1
  done
  fail "the web server did not answer on $WEB_PORT (nginx, or the QiMessaging bridge behind it)"
}

robot_model 1.8 pepper  # a Pepper 1.8, the one robot this NAOqi runs
write_autoload "$LEFT_OUT" "pythonbridge:$OURS" "$LAUNCHER_ENTRIES" "modularityperception:naoqi_sim_perception_sources" $ADDED_ENTRIES
export NAOQI_SIM_MODULARITY_PROGRAMS="$NAOQI_HOME/share/naoqi/vision/mds/peopleperception_sources.mds"
export NAOQI_SIM_PYTHON_MODULES="$MODULES" NAOQI_SIM_MODULES_DIR="$NAOQI_HOME/modules"
export NAOQI_SIM_INTERNAL_PORT=$PUBLIC_PORT  # where our modules reach NAOqi
naoqi_on_9559  # 127.0.0.1:9559 is NAOqi, itself or redirected to it (NaoqiSim/Loopback9559)
# naoqi-service reads its autoload file and its prefix from the environment, as naoqi-bin gives
# them to it in the suite's layout. AL_DISABLE_LIFE: Life stays `disabled` at boot instead of
# starting in `solitary`, and a client's setState still works (specs/container/autonomous-life.md).
export AL_AUTOLOAD_FILE="$AUTOLOAD" QI_SDK_PREFIX="$NAOQI_HOME" AL_DISABLE_LIFE=1
NAOQI_BIN=naoqi-service
start_naoqi "tcp://127.0.0.1:$PUBLIC_PORT" --qi-standalone --qi-listen-url "tcp://0.0.0.0:$PUBLIC_PORT" "$@"
wait_for_naoqi ALLauncher ALPythonBridge $LAUNCHER $LAST
check_answer replaced $REPLACED
check_answer added $ADDED
check_answer "launcher's" $LAUNCHER
check_answer "kept built-in" $KEPT
check_answer "added built-in" $BUILTINS
vision_2d _ALFastPersonTracking _ALFindPersonHead ALMovementDetection
dialog_language
engagement_zones
robot_state
tablet_life_off
web_server
mark_ready
