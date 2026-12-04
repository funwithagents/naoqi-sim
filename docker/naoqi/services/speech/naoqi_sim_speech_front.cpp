// ALTextToSpeech's C++ front (specs/services/speech.md, "Architecture: a C++ front over the Python
// core"; specs/container/service-replacement.md, "Task ids, wait and stop(id): a C++ front").
//
// Only a C++ ALModule serves post/pCall, wait(id), stop(id) and isRunning(id) as a NAO's built-in
// does: the Say and Animated Say boxes and ALAnimatedSpeech start, wait for and stop a sentence by
// task id. This front holds no logic. Every method forwards to the Python core, the hidden
// _NaoqiSimTextToSpeech (docker/services/speech/naoqi_sim_speech_*); a sentence takes its task id with
// getMethodID(), starts in the core, and is polled until done, its stop passed on when
// isStopRequired(id) turns true.
//
// One source for 2.1 (C++98) and 2.8 (NAOQISIM_NAOQI_28): on 2.8 the front also carries the hidden
// _sayWithLocale ALAnimatedSpeech calls and the built-in's hidden signals, fired as member signals
// when the core asks through _fire (never through asObject().post: that crashed naoqi-service).
#include <string>
#include <vector>

#include <alcommon/albroker.h>
#include <alcommon/albrokermanager.h>
#include <alcommon/almodule.h>
#include <alcommon/alproxy.h>
#include <alvalue/alvalue.h>
#include <boost/shared_ptr.hpp>
#include <boost/thread/mutex.hpp>
#include <boost/thread/thread.hpp>
#include "naoqi_sim_front_core.h"
#if defined(NAOQISIM_NAOQI_28) && !defined(NAOQISIM_QI_SIGNALS)
#define NAOQISIM_QI_SIGNALS
#endif
#ifdef NAOQISIM_QI_SIGNALS
#include <qi/anyobject.hpp>
#include <qi/anyvalue.hpp>
#include <qi/future.hpp>
#include <qi/session.hpp>
#include <qi/signal.hpp>
#endif

#ifndef ALCALL
#define ALCALL __attribute__((visibility("default")))
#endif

namespace {
const char* const kCore = "_NaoqiSimTextToSpeech";
using naoqi_sim::Core;
using naoqi_sim::kPollMs;

}  // namespace

class NaoqiSimTextToSpeech : public AL::ALModule {
 public:
  NaoqiSimTextToSpeech(boost::shared_ptr<AL::ALBroker> broker, const std::string& name)
      : AL::ALModule(broker, name), core_(this, kCore) {
    setModuleDescription("naoqi-sim: ALTextToSpeech, a C++ front over the _NaoqiSimTextToSpeech core");

    functionName("say", getName(), "Says the text, blocking until it is spoken or stopped");
    addParam("stringToSay", "the text, with NAOqi's tags");
    BIND_METHOD(NaoqiSimTextToSpeech::say);
    functionName("say", getName(), "Says the text in the given language, for this call only");
    addParam("stringToSay", "the text, with NAOqi's tags");
    addParam("language", "a language name");
    BIND_METHOD(NaoqiSimTextToSpeech::sayIn);

    functionName("sayToFile", getName(), "Not supported on naoqi-sim");
    addParam("stringToSay", "the text");
    addParam("fileName", "the file");
    BIND_METHOD(NaoqiSimTextToSpeech::sayToFile);
    functionName("stopAll", getName(), "Stops all current speech");
    BIND_METHOD(NaoqiSimTextToSpeech::stopAll);
    functionName("setLanguage", getName(), "Sets the language");
    addParam("language", "a language name");
    BIND_METHOD(NaoqiSimTextToSpeech::setLanguage);
    functionName("getLanguage", getName(), "Returns the current language");
    BIND_METHOD(NaoqiSimTextToSpeech::getLanguage);
    functionName("getAvailableLanguages", getName(), "Returns the installed languages");
    BIND_METHOD(NaoqiSimTextToSpeech::getAvailableLanguages);
    functionName("getSupportedLanguages", getName(), "Returns the supported languages");
    BIND_METHOD(NaoqiSimTextToSpeech::getSupportedLanguages);
    functionName("resetSpeed", getName(), "Resets the speed");
    BIND_METHOD(NaoqiSimTextToSpeech::resetSpeed);
    functionName("setParameter", getName(), "Sets a parameter (speed, pitchShift...)");
    addParam("parameter", "its name");
    addParam("value", "its value");
    BIND_METHOD(NaoqiSimTextToSpeech::setParameter);
    functionName("getParameter", getName(), "Gets a parameter");
    addParam("parameter", "its name");
    BIND_METHOD(NaoqiSimTextToSpeech::getParameter);
    functionName("setVoice", getName(), "Sets the voice (ignored)");
    addParam("voiceID", "a voice");
    BIND_METHOD(NaoqiSimTextToSpeech::setVoice);
    functionName("getVoice", getName(), "Returns the voice");
    BIND_METHOD(NaoqiSimTextToSpeech::getVoice);
    functionName("getAvailableVoices", getName(), "Returns the voices");
    BIND_METHOD(NaoqiSimTextToSpeech::getAvailableVoices);
    functionName("setVolume", getName(), "Sets the volume");
    addParam("volume", "[0, 1]");
    BIND_METHOD(NaoqiSimTextToSpeech::setVolume);
    functionName("getVolume", getName(), "Returns the volume");
    BIND_METHOD(NaoqiSimTextToSpeech::getVolume);
    functionName("locale", getName(), "Returns the locale");
    BIND_METHOD(NaoqiSimTextToSpeech::locale);
    functionName("loadVoicePreference", getName(), "Loads a voice preference (ignored)");
    addParam("preferenceName", "a preference");
    BIND_METHOD(NaoqiSimTextToSpeech::loadVoicePreference);
    functionName("setLanguageDefaultVoice", getName(), "Sets a language's default voice (ignored)");
    addParam("language", "a language name");
    addParam("voice", "a voice");
    BIND_METHOD(NaoqiSimTextToSpeech::setLanguageDefaultVoice);
    functionName("enableNotifications", getName(), "Deprecated no-op");
    BIND_METHOD(NaoqiSimTextToSpeech::enableNotifications);
    functionName("disableNotifications", getName(), "Deprecated no-op");
    BIND_METHOD(NaoqiSimTextToSpeech::disableNotifications);
    functionName("whoami", getName(), "Identifies this implementation");
    BIND_METHOD(NaoqiSimTextToSpeech::whoami);

#ifdef NAOQISIM_QI_SIGNALS
    // 2.5 and 2.8: the hidden signals and methods Life and ALAnimatedSpeech look for
    getBuilder().advertiseSignal("_started", &started_);
    getBuilder().advertiseSignal("synchroTTS", &synchro_);  // declared, never fired, as before
    getBuilder().advertiseSignal("languageTTS", &language_);
#ifdef NAOQISIM_NAOQI_28
    functionName("_sayWithLocale", getName(), "ALAnimatedSpeech's say: text, locale, call uuid");
    addParam("stringToSay", "the text, with NAOqi's tags");
    addParam("locale", "{language, region}");
    addParam("uuid", "the caller's id for this call");
    BIND_METHOD(NaoqiSimTextToSpeech::_sayWithLocale);
#endif
    functionName("_pause", getName(), "Pauses (ignored)");
    BIND_METHOD(NaoqiSimTextToSpeech::_pause);
    functionName("_resume", getName(), "Resumes (ignored)");
    BIND_METHOD(NaoqiSimTextToSpeech::_resume);
    functionName("reset", getName(), "Resets (ignored)");
    BIND_METHOD(NaoqiSimTextToSpeech::reset);
    functionName("_fire", getName(), "Fires a hidden signal for the core: _started or languageTTS");
    addParam("signal", "its name");
    addParam("text", "its argument");
    BIND_METHOD(NaoqiSimTextToSpeech::_fire);
#endif
  }

  void say(const std::string& text) { speak(text, ""); }
  void sayIn(const std::string& text, const std::string& language) { speak(text, language); }

  void sayToFile(const std::string& text, const std::string& path) {
    core_.callVoid("sayToFile", text, path);
  }
  void stopAll() { core_.callVoid("stopAll"); }
  void setLanguage(const std::string& language) {
    core_.callVoid("setLanguage", language);
  }
  std::string getLanguage() { return core_.call<std::string>("getLanguage"); }
  std::vector<std::string> getAvailableLanguages() {
    return core_.call<std::vector<std::string> >("getAvailableLanguages");
  }
  std::vector<std::string> getSupportedLanguages() {
    return core_.call<std::vector<std::string> >("getSupportedLanguages");
  }
  void resetSpeed() { core_.callVoid("resetSpeed"); }
  void setParameter(const std::string& name, const float& value) {
    core_.callVoid("setParameter", name, value);
  }
  float getParameter(const std::string& name) {
    return core_.call<float>("getParameter", name);
  }
  void setVoice(const std::string& voice) {
    core_.callVoid("setVoice", voice);
  }
  std::string getVoice() { return core_.call<std::string>("getVoice"); }
  std::vector<std::string> getAvailableVoices() {
    return core_.call<std::vector<std::string> >("getAvailableVoices");
  }
  void setVolume(const float& volume) { core_.callVoid("setVolume", volume); }
  float getVolume() { return core_.call<float>("getVolume"); }
  std::string locale() { return core_.call<std::string>("locale"); }
  void loadVoicePreference(const std::string& name) {
    core_.callVoid("loadVoicePreference", name);
  }
  void setLanguageDefaultVoice(const std::string& language, const std::string& voice) {
    core_.callVoid("setLanguageDefaultVoice", language, voice);
  }
  void enableNotifications() { core_.callVoid("enableNotifications"); }
  void disableNotifications() { core_.callVoid("disableNotifications"); }
  std::string whoami() {
    return "naoqi-sim C++ front over " + core_.call<std::string>("whoami");
  }

#ifdef NAOQISIM_NAOQI_28
  // ALAnimatedSpeech 2.8 calls this as a qi call and stops it by cancelling the call's future,
  // never with stop(id) (measured with `qicli trace`): so the call answers with a future whose
  // cancel stops the sentence in the core, completed by a thread that follows the sentence.
  qi::Future<void> _sayWithLocale(const std::string& text, const qi::AnyValue& /*locale*/,
                                  const std::string& /*uuid*/) {
    const int id = core_.call<int>("newId");
    core_.callVoid("start", id, text, std::string());
    Core* core = &core_;
    qi::Promise<void> promise([core, id](qi::Promise<void>&) { core->callVoid("stopCall", id); });
    boost::thread([core, id, promise]() mutable {
      while (!core->call<bool>("waitDone", id, kPollMs)) {
      }
      if (promise.isCancelRequested()) {
        promise.setCanceled();
      } else {
        promise.setValue(0);
      }
    }).detach();
    return promise.future();
  }
#endif
#ifdef NAOQISIM_QI_SIGNALS
  void _pause() { core_.callVoid("pause"); }
  void _resume() { core_.callVoid("resume"); }
  void reset() { core_.callVoid("reset"); }
  void _fire(const std::string& signal, const std::string& text) {
    if (signal == "_started") {
      started_(text);
    } else if (signal == "languageTTS") {
      language_(text);
    }
  }
#endif

 private:
  // A sentence: the task id post/pCall gave this call (a core id when called blocking), started
  // in the core, polled until done; a stop(id) on it is passed on once.
  void speak(const std::string& text, const std::string& language) {
    const int task = getMethodID();
    const bool posted = task >= 0;
    const int id = posted ? task : core_.call<int>("newId");
    core_.callVoid("start", id, text, language);
    bool stopped = false;
    while (!core_.call<bool>("waitDone", id, kPollMs)) {
      if (posted && !stopped && isStopRequired(id)) {
        core_.callVoid("stopCall", id);
        stopped = true;
      }
    }
  }

  Core core_;
#ifdef NAOQISIM_QI_SIGNALS
  qi::Signal<std::string> started_;
  qi::Signal<qi::uint64_t> synchro_;
  qi::Signal<std::string> language_;
#endif
};

extern "C" {
ALCALL int _createModule(boost::shared_ptr<AL::ALBroker> broker) {
  AL::ALBrokerManager::setInstance(broker->fBrokerManager.lock());
  AL::ALBrokerManager::getInstance()->addBroker(broker);
  AL::ALModule::createModule<NaoqiSimTextToSpeech>(broker, "ALTextToSpeech");
  return 0;
}
ALCALL int _closeModule() { return 0; }
}
