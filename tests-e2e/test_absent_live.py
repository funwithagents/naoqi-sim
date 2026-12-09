"""Services the Choregraphe boxes call that a NAO has and naoqi-sim does not: the desktop suites do
not ship them (perception, recognition, photo and video capture, infrared, the tablet). A client
calling one gets an error, as on any target without it. A box that needs one cannot run on naoqi-sim
(plans/202610132100_api-coverage-from-boxes.md). `ALFaceDetection` is not among them since
Oct 29, 2026: naoqi-sim adds it (specs/services/face-detection.md); nor `ALSpeechRecognition` since
Nov 21, 2026 (specs/services/speech-recognition.md); nor `ALSystem` since Dec 9, 2026
(specs/services/system.md)."""

import pytest

ABSENT = {
    "ALFaceCharacteristics",
    "ALLandMarkDetection",
    "ALVisionRecognition",
    "ALPhotoCapture",
    "ALVideoRecorder",
    "ALSoundLocalization",
    "ALAudioSourceLocalization",
    "ALSoundDetection",
    "ALBacklightingDetection",
    "ALDarknessDetection",
    "ALInfrared",
    "ALTabletService",
}
# 2.8's desktop suite loads ALVisionRecognition (measured Oct 13, 2026), as 2.5's does; 2.1's
# does not.
# A Pepper on 2.5 has its tablet (specs/services/tablet.md).
PRESENT_ON = {
    "2.5": {"ALVisionRecognition", "ALTabletService"},
    "2.8": {"ALVisionRecognition"},
}


def test_the_services_a_nao_has_and_naoqi_sim_does_not(nao):
    present = {s["name"] for s in nao.session.services()}
    assert not (ABSENT - PRESENT_ON.get(nao.version.name, set())) & present


def test_calling_an_absent_service_fails(nao):
    with pytest.raises(RuntimeError):
        nao.service("ALSoundLocalization")
