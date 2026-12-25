// The on-screen pad (java/org/ghrecomp/TouchPadView.java) as an input device of guest user 0, and the
// phone's vibrator for it. Real gamepads go through the SDK's SDL driver.

#include <algorithm>
#include <cstring>
#include <memory>
#include <mutex>

#include <SDL3/SDL_system.h>
#include <jni.h>

#include <rex/input/input_driver.h>

namespace {

using namespace rex;
using namespace rex::input;

constexpr DeviceId kTouchDevice = static_cast<DeviceId>(0x54434800);

std::mutex g_mutex;
X_INPUT_STATE g_state = {};  // written by the Java UI thread

jclass g_view_class = nullptr;  // a guest thread cannot look up app classes itself
jmethodID g_rumble = nullptr;

int16_t Axis(float v) { return static_cast<int16_t>(std::clamp(v, -1.0f, 1.0f) * 32767.0f); }

class TouchInputDriver final : public InputDriver {
 public:
  TouchInputDriver() : InputDriver(nullptr, 0) {}
  X_STATUS Setup() override { return X_STATUS_SUCCESS; }

  void EnumerateDevices(std::vector<DeviceInfo>& out) override {
    DeviceInfo info;
    info.id = kTouchDevice;
    info.name = "Touch screen";
    info.synthetic = true;  // always guest user 0, never takes a slot from a gamepad
    out.push_back(info);
  }

  X_RESULT GetDeviceState(DeviceId id, X_INPUT_STATE* out_state) override {
    if (id != kTouchDevice) return X_ERROR_DEVICE_NOT_CONNECTED;
    std::lock_guard<std::mutex> lock(g_mutex);
    if (out_state) *out_state = g_state;
    return X_ERROR_SUCCESS;
  }

  X_RESULT GetDeviceCapabilities(DeviceId id, uint32_t, X_INPUT_CAPABILITIES* out_caps) override {
    if (id != kTouchDevice) return X_ERROR_DEVICE_NOT_CONNECTED;
    if (out_caps) {
      std::memset(out_caps, 0xFF, sizeof(*out_caps));  // every button, axis and motor
      out_caps->type = XINPUT_DEVTYPE_GAMEPAD;
      out_caps->sub_type = 1;  // XINPUT_DEVSUBTYPE_GAMEPAD
      out_caps->flags = 0;
      auto& pad = out_caps->gamepad;
      pad.thumb_lx = pad.thumb_ly = pad.thumb_rx = pad.thumb_ry = int16_t(0x7FFF);
    }
    return X_ERROR_SUCCESS;
  }

  X_RESULT SetDeviceVibration(DeviceId id, X_INPUT_VIBRATION* vibration) override {
    if (id != kTouchDevice) return X_ERROR_DEVICE_NOT_CONNECTED;
    // SDL attaches the calling guest thread to the VM and detaches it when the thread ends.
    auto* env = static_cast<JNIEnv*>(SDL_GetAndroidJNIEnv());
    if (env && g_rumble && vibration) {
      env->CallStaticVoidMethod(g_view_class, g_rumble, jint(uint16_t(vibration->left_motor_speed)),
                                jint(uint16_t(vibration->right_motor_speed)));
      if (env->ExceptionCheck()) env->ExceptionClear();
    }
    return X_ERROR_SUCCESS;
  }

  // As the Switch driver: the game reads the pad state only.
  X_RESULT GetDeviceKeystroke(DeviceId id, uint32_t, X_INPUT_KEYSTROKE*) override {
    return id == kTouchDevice ? X_ERROR_EMPTY : X_ERROR_DEVICE_NOT_CONNECTED;
  }
};

}  // namespace

std::unique_ptr<rex::input::InputDriver> CreateTouchInputDriver() { return std::make_unique<TouchInputDriver>(); }

extern "C" JNIEXPORT void JNICALL Java_org_ghrecomp_TouchPadView_nativeInit(JNIEnv* env, jclass cls) {
  if (!g_view_class) g_view_class = static_cast<jclass>(env->NewGlobalRef(cls));
  g_rumble = env->GetStaticMethodID(cls, "rumble", "(II)V");
}

// buttons: the XInput wButtons bits, LT = bit 16, RT = bit 17. Sticks -1..1, y down (screen).
extern "C" JNIEXPORT void JNICALL Java_org_ghrecomp_TouchPadView_nativeState(JNIEnv*, jclass, jint buttons,
                                                                             jfloat lx, jfloat ly, jfloat rx,
                                                                             jfloat ry) {
  std::lock_guard<std::mutex> lock(g_mutex);
  g_state.packet_number = uint32_t(g_state.packet_number) + 1;
  g_state.gamepad.buttons = static_cast<uint16_t>(buttons & 0xFFFF);
  g_state.gamepad.left_trigger = (buttons & 0x10000) ? 0xFF : 0;
  g_state.gamepad.right_trigger = (buttons & 0x20000) ? 0xFF : 0;
  g_state.gamepad.thumb_lx = Axis(lx);
  g_state.gamepad.thumb_ly = Axis(-ly);
  g_state.gamepad.thumb_rx = Axis(rx);
  g_state.gamepad.thumb_ry = Axis(-ry);
}
