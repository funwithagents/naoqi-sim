#!/bin/bash
# NAOqi 2.8 entrypoint. naoqi-bin is a launcher on the loopback port 9558: the classic modules run
# in naoqi-service, the suite's packages run as services under ALServiceManager, and the core
# package's qi-secure-gateway serves the public port (9559, or the sim's: specs/runtime/several-sims.md),
# relaying every process, as on a NAO 6.
# Our modules are qi.Session services in naoqi-service, which connect to NAOQI_SIM_INTERNAL_PORT.
#
# Our modules take the place of ALTextToSpeech and ALAudioPlayer in NAOqi's own boot: naoqi-service
# loads an autoload copy without the built-ins' libraries and with ours right after pythonbridge
# (the relay, the loader, which loads our Python modules, then the C++ fronts, with the hidden
# signals ALAnimatedSpeech connects to). The package services that call them (ALDialog,
# ALAnimatedSpeech...) register after them (specs/container/service-replacement.md, "Replacing a
# built-in"; specs/container/container.md, "Entrypoint").
. "$(dirname "$0")/entrypoint-lib.sh"

LEFT_OUT="audioplayer ttsinterface peopleperception sittingpeopledetection engagementzones gazeanalysis wavingdetection" # ALAudioPlayer's and ALTextToSpeech's libraries; ALPeoplePerception's and the four modules chained to its graph (specs/services/perception-stubs.md)
OURS="naoqi_sim_audio_device_relay,naoqi_sim_loader,naoqi_sim_speech_front,naoqi_sim_audio_player_front"
MODULES="naoqi_sim_status_qiservice naoqi_sim_system_qiservice naoqi_sim_life_qiservice naoqi_sim_speech_qiservice naoqi_sim_audio_device_qiservice naoqi_sim_audio_player_qiservice naoqi_sim_speech_recognition_qiservice naoqi_sim_face_detection_qiservice naoqi_sim_people_perception_qiservice naoqi_sim_engagement_zones_qiservice naoqi_sim_launchpad_people_qiservice naoqi_sim_perception_stubs_qiservice naoqi_sim_brightness_statistics_qiservice naoqi_sim_posture_library_qiservice" # ours, loaded by the loader in order
REPLACED="ALTextToSpeech ALAudioPlayer ALPeoplePerception" # the built-in names our modules take
ADDED="ALSystem ALAudioDevice _NaoqiSimAudioRelay _NaoqiSimTextToSpeech _NaoqiSimAudioPlayer ALSpeechRecognition _AsrCompiler1 ALFaceDetection ALEngagementZones ALGazeAnalysis ALSittingPeopleDetection ALWavingDetection _UserIdentification _NaoqiSimPerceptionSources _NaoqiSimLaunchpadPeople _ALBrightnessStatistics _NaoqiSimPostureLibrary" # names no built-in holds, which we register (after ALFaceDetection: stubs)
# Registered last at boot: the last autoload entry, and the package services that call our modules.
LAST="ALPanoramaCompass ALAnimatedSpeech ALDialog ALAutonomousLife"

# The tracking libraries stay: the people-perception sources they read, loaded right after
# ALModularity registers (specs/services/perception-stubs.md, "The tracking processes").
KEPT="_ALFastPersonTracking _ALFindPersonHead"
# Before NAOqi starts, so the robot packages it starts at boot find NAOqi on 127.0.0.1:9559.
# 2.8's service manager writes each service's output (NAOqi's log lines included) to a file of its
# own: naoqi-service's, where our modules run, is system.Naoqi.log; the dialog's, Life's, every
# package's, theirs. The entrypoint follows them into the container's output, so `naoqi-sim logs`
# shows the whole of NAOqi's log, as on 2.1 where it is all naoqi-bin's (specs/container/container.md).
SERVICE_LOGS=${NAOQI_SIM_SERVICE_LOGS:-/home/nao/.local/share/PackageManager/logs}

# clear_service_logs: the files of an earlier boot (the image's verification) go, so that every file
# followed is this boot's, from its first line.
clear_service_logs() {
  mkdir -p "$SERVICE_LOGS" && rm -f "$SERVICE_LOGS"/*.log "$SERVICE_LOGS"/*.log.old
}

# relay_service_logs: each *.log in the folder followed from its first line as soon as it appears,
# by name (a service that restarts renames its file to .old and starts a new one), while NAOqi runs.
relay_service_logs() {
  (
    followed=" "
    while kill -0 "$NAOQI_PID" 2>/dev/null; do
      for f in "$SERVICE_LOGS"/*.log; do
        [ -e "$f" ] || continue
        case "$followed" in *" $f "*) continue ;; esac
        followed="$followed$f "
        tail -n +1 -F "$f" 2>/dev/null &
      done
      sleep "${NAOQI_SIM_POLL_INTERVAL:-1}"
    done
    kill $(jobs -p) 2>/dev/null
  ) &
}

loopback_to_naoqi 9558
gateway_port  # the gateway on the sim's port, 9559 on the default sim
robot_model v6  # a NAO V6 unless the config names another robot this NAOqi runs
write_autoload "$LEFT_OUT" "pythonbridge:$OURS" "modularityperception:naoqi_sim_perception_sources"
export NAOQI_SIM_MODULARITY_PROGRAMS="$NAOQI_HOME/share/naoqi/vision/mds/peopleperception_sources.mds"
export NAOQI_SIM_PYTHON_MODULES="$MODULES" NAOQI_SIM_MODULES_DIR="$NAOQI_HOME/modules"
export NAOQI_SIM_INTERNAL_PORT=9558  # inherited by naoqi-service, where our modules read it
clear_service_logs
start_naoqi tcp://127.0.0.1:9558 \
  --qi-listen-url tcp://127.0.0.1:9558 --autoload-file "$AUTOLOAD" "$@"
relay_service_logs
wait_for_naoqi ALLauncher ALPythonBridge $LAST
check_answer replaced $REPLACED
check_answer added $ADDED
check_answer "kept built-in" $KEPT
vision_2d _ALFastPersonTracking _ALFindPersonHead ALMovementDetection
choose_languages
engagement_zones
upright_posture_library
robot_state
mark_ready
