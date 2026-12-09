// ALTabletService on NAOqi 2.5, the C++ front over the Python core _NaoqiSimTablet
// (specs/services/tablet.md, "`ALTabletService` and `_NaoqiSimTablet`, added on 2.5").
//
// A Pepper's tablet app declares the service; here a C++ ALModule in naoqi-service does, so it is
// served on 9559 with the built-ins and can declare qi signals, which a Python ALModule cannot.
// Its members come from one table, naoqi_sim_tablet_api.txt (the tablet app's `name::signature`
// lines), read from NAOQI_SIM_MODULES_DIR: each method is declared with its exact signature on the
// module's qi::DynamicObjectBuilder and passed to the core as call(name, args), its answer converted
// to the declared type; each signal is declared likewise and fired on the module's own object when
// the core calls the hidden _naoqiSimFire(name, args).
//
// 2.5 only (a Pepper's): the 2.1 and 2.8 images compile every service's C++ too, and get an empty
// library from this file, which their autoload never names.
#if defined(NAOQISIM_QI_SIGNALS) && !defined(NAOQISIM_NAOQI_28)
#include <cstdlib>
#include <fstream>
#include <map>
#include <stdexcept>
#include <string>
#include <vector>

#include <alcommon/albroker.h>
#include <alcommon/albrokermanager.h>
#include <alcommon/almodule.h>
#include <alerror/alerror.h>
#include <alvalue/alvalue.h>
#include <boost/bind.hpp>
#include <boost/shared_ptr.hpp>
#include <boost/thread.hpp>
#include <qi/anyfunction.hpp>
#include <qi/anyobject.hpp>
#include <qi/anyvalue.hpp>
#include <qi/log.hpp>
#include <qi/session.hpp>
#include <qi/signature.hpp>

#include "naoqi_sim_front_core.h"

#ifndef ALCALL
#define ALCALL __attribute__((visibility("default")))
#endif

namespace {
const char* const kCore = "_NaoqiSimTablet";
const char* const kTable = "naoqi_sim_tablet_api.txt";

struct Member {
  std::string name;
  std::string ret;                  // empty for a signal
  std::vector<std::string> params;  // one qi type each
};

// "ss[s]i" -> {"s", "s", "[s]", "i"}
std::vector<std::string> splitTypes(const std::string& sig) {
  std::vector<std::string> out;
  std::string cur;
  int depth = 0;
  for (std::string::size_type i = 0; i < sig.size(); ++i) {
    const char c = sig[i];
    cur += c;
    if (c == '[' || c == '(' || c == '{') ++depth;
    if (c == ']' || c == ')' || c == '}') --depth;
    if (depth == 0) {
      out.push_back(cur);
      cur.clear();
    }
  }
  if (!cur.empty() || depth != 0) throw std::runtime_error("unbalanced signature " + sig);
  return out;
}

// "showWebview::b(s)" -> {showWebview, b, [s]}; "onTouchDown::(ff)" -> a signal
Member parseMember(const std::string& line) {
  const std::string::size_type sep = line.find("::");
  const std::string::size_type open = line.find('(', sep);
  if (sep == std::string::npos || open == std::string::npos || line[line.size() - 1] != ')')
    throw std::runtime_error("not a member: " + line);
  Member m;
  m.name = line.substr(0, sep);
  m.ret = line.substr(sep + 2, open - sep - 2);
  m.params = splitTypes(line.substr(open + 1, line.size() - open - 2));
  return m;
}

std::vector<Member> loadTable() {
  const char* dir = std::getenv("NAOQI_SIM_MODULES_DIR");
  const std::string path = std::string(dir ? dir : "/opt/naoqi/modules") + "/" + kTable;
  std::ifstream in(path.c_str());
  if (!in) throw std::runtime_error("cannot read " + path);
  std::vector<Member> members;
  std::string line;
  while (std::getline(in, line)) {
    while (!line.empty() && (line[line.size() - 1] == '\r' || line[line.size() - 1] == ' '))
      line.erase(line.size() - 1);
    if (line.empty() || line[0] == '#') continue;
    members.push_back(parseMember(line));
  }
  return members;
}

AL::ALValue emptyList() {
  AL::ALValue list;
  list.arraySetSize(0);
  return list;
}

std::string joined(const std::vector<std::string>& types) {
  std::string s;
  for (std::size_t i = 0; i < types.size(); ++i) s += types[i];
  return s;
}

// A caller's argument, as the core gets it through ALProxy
AL::ALValue toALValue(const qi::AnyReference& arg, const std::string& type) {
  if (type == "b") return AL::ALValue(arg.toInt() != 0);
  if (type == "i") return AL::ALValue(static_cast<int>(arg.toInt()));
  if (type == "f") return AL::ALValue(static_cast<float>(arg.toDouble()));
  if (type == "s") return AL::ALValue(arg.toString());
  if (type == "[s]") {
    AL::ALValue list = emptyList();
    const std::vector<std::string> items = arg.to<std::vector<std::string> >();
    for (std::size_t i = 0; i < items.size(); ++i) list.arrayPush(items[i]);
    return list;
  }
  throw std::runtime_error("unsupported parameter type " + type);
}

// The core's answer, as the declared return type; owned by the caller
qi::AnyReference fromALValue(const AL::ALValue& v, const std::string& type) {
  if (type == "v") return qi::AnyReference(qi::typeOf<void>());
  if (type == "b") {
    const bool b = v.isValid() && (v.getType() == AL::ALValue::TypeBool ? static_cast<bool>(v)
                                                                        : static_cast<int>(v) != 0);
    return qi::AnyReference::from(b).clone();
  }
  if (type == "i") return qi::AnyReference::from(v.isValid() ? static_cast<int>(v) : 0).clone();
  if (type == "f") {
    const float f = !v.isValid() ? 0.0f
                    : v.getType() == AL::ALValue::TypeInt ? static_cast<float>(static_cast<int>(v))
                                                          : static_cast<float>(v);
    return qi::AnyReference::from(f).clone();
  }
  if (type == "s")
    return qi::AnyReference::from(v.isString() ? static_cast<std::string>(v) : std::string()).clone();
  if (type == "[s]") {
    std::vector<std::string> items;
    if (v.isArray())
      for (unsigned int i = 0; i < v.getSize(); ++i) items.push_back(static_cast<std::string>(v[i]));
    return qi::AnyReference::from(items).clone();
  }
  throw std::runtime_error("unsupported return type " + type);
}

}  // namespace

class NaoqiSimTabletService : public AL::ALModule {
 public:
  NaoqiSimTabletService(boost::shared_ptr<AL::ALBroker> broker, const std::string& name)
      : AL::ALModule(broker, name), core_(this, kCore) {
    setModuleDescription("A Pepper's tablet (naoqi-sim): the tablet app's API over _NaoqiSimTablet");
    const std::vector<Member> members = loadTable();
    for (std::size_t i = 0; i < members.size(); ++i) {
      const Member& m = members[i];
      const qi::Signature params("(" + joined(m.params) + ")");
      if (m.ret.empty()) {
        getBuilder().xAdvertiseSignal(m.name, params);
        signals_[m.name] = m.params;
      } else if (m.name != "version") {  // the module's own version(), overridden below
        getBuilder().xAdvertiseMethod(
            qi::Signature(m.ret), m.name, params,
            qi::AnyFunction::fromDynamicFunction(
                boost::bind(&NaoqiSimTabletService::forward, this, m, _1)));
      }
    }
    functionName("_naoqiSimFire", getName(), "Fires one of the service's signals (the core's call)");
    addParam("name", "the signal");
    addParam("args", "its arguments, as a list");
    BIND_METHOD(NaoqiSimTabletService::_naoqiSimFire);
    watcher_ = boost::thread(&NaoqiSimTabletService::watchPlug, this);
  }

  ~NaoqiSimTabletService() {
    watcher_.interrupt();
    watcher_.join();
  }

  // A Pepper's ALTabletService.version() is the tablet browser's version
  std::string version() { return core_.call<std::string>("call", std::string("version"), emptyList()); }

  void _naoqiSimFire(const std::string& name, const AL::ALValue& args) {
    std::map<std::string, std::vector<std::string> >::const_iterator it = signals_.find(name);
    if (it == signals_.end()) throw std::runtime_error("ALTabletService has no signal " + name);
    const std::vector<std::string>& types = it->second;
    if (!args.isArray() || args.getSize() != types.size())
      throw std::runtime_error("wrong arguments for signal " + name);
    std::vector<qi::AnyReference> refs;
    for (std::size_t i = 0; i < types.size(); ++i) {
      const AL::ALValue& a = args[static_cast<int>(i)];
      if (types[i] == "f") {
        const float f = a.getType() == AL::ALValue::TypeInt ? static_cast<float>(static_cast<int>(a))
                                                            : static_cast<float>(a);
        refs.push_back(qi::AnyReference::from(f).clone());
      } else if (types[i] == "i") {
        refs.push_back(qi::AnyReference::from(static_cast<int>(a)).clone());
      } else if (types[i] == "s") {
        refs.push_back(qi::AnyReference::from(static_cast<std::string>(a)).clone());
      } else {
        for (std::size_t j = 0; j < refs.size(); ++j) refs[j].destroy();
        throw std::runtime_error("unsupported signal argument type " + types[i]);
      }
    }
    asObject().metaPost(name, qi::GenericFunctionParameters(refs));
    for (std::size_t j = 0; j < refs.size(); ++j) refs[j].destroy();
  }

 private:
  qi::AnyReference forward(const Member& m, const qi::AnyReferenceVector& args) {
    // A dynamic method gets the object it is called on ahead of the caller's arguments.
    if (args.size() < m.params.size())
      throw std::runtime_error("ALTabletService." + m.name + ": missing arguments");
    const std::size_t first = args.size() - m.params.size();
    AL::ALValue list = emptyList();
    for (std::size_t i = 0; i < m.params.size(); ++i)
      list.arrayPush(toALValue(args[first + i], m.params[i]));
    try {
      return fromALValue(core_.call<AL::ALValue>("call", m.name, list), m.ret);
    } catch (const AL::ALError& e) {
      throw std::runtime_error(std::string("ALTabletService.") + m.name + ": " + e.what());
    }
  }

  // A Pepper's tablet provides ALTabletService: it goes with the tablet and comes back with it
  // (specs/services/tablet.md, "Unplugging the tablet"). The core knows whether a tablet is
  // plugged; this asks it five times a second and takes the service out of the service directory,
  // or puts it back, so callers find it exactly when a Pepper's would be there.
  void watchPlug() {
    bool served = true;  // NAOqi registers the module at its creation
    while (true) {
      try {
        boost::this_thread::sleep(boost::posix_time::milliseconds(200));
      } catch (const boost::thread_interrupted&) {
        return;
      }
      bool plugged;
      try {
        plugged = core_.call<bool>("plugged");
      } catch (...) {
        continue;  // the core not loaded yet, or stopping
      }
      if (plugged == served) continue;
      try {
        qi::SessionPtr session = getParentBroker()->session();
        if (plugged) {
          session->registerService(getName(), asObject()).value();
        } else {
          const std::vector<qi::ServiceInfo> services = session->services().value();
          for (std::size_t i = 0; i < services.size(); ++i)
            if (services[i].name() == getName())
              session->unregisterService(services[i].serviceId()).value();
        }
        served = plugged;
        qiLogInfo("naoqisim.tablet") << (plugged ? "the tablet is back: ALTabletService registered"
                                                 : "the tablet is gone: ALTabletService unregistered");
      } catch (const std::exception& e) {
        qiLogWarning("naoqisim.tablet") << "ALTabletService " << (plugged ? "back" : "gone") << ": "
                                        << e.what();
      }
    }
  }

  naoqi_sim::Core core_;
  std::map<std::string, std::vector<std::string> > signals_;
  boost::thread watcher_;
};

extern "C" {
ALCALL int _createModule(boost::shared_ptr<AL::ALBroker> broker) {
  AL::ALBrokerManager::setInstance(broker->fBrokerManager.lock());
  AL::ALBrokerManager::getInstance()->addBroker(broker);
  AL::ALModule::createModule<NaoqiSimTabletService>(broker, "ALTabletService");
  return 0;
}
ALCALL int _closeModule() { return 0; }
}
#endif  // 2.5
