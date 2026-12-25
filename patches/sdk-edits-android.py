#!/usr/bin/env python3
"""Android host for the ReXGlue SDK 0.10.0, run after switch/sdk-edits.py and patches/sdk-edits-gh.py:

    python3 patches/sdk-edits-android.py /root/gh/rexglue-sdk

Every edit sits behind ANDROID (CMake) or REX_PLATFORM_ANDROID (C++), so the Linux, Windows and Switch
builds compile the same code as before. Idempotent: an edit whose new text is already there is skipped;
a missing anchor stops the script. An edit must leave the text blocks of the two earlier scripts whole:
those scripts run before every build and put a broken block in again.
Needs API 30 or later, arm64 (android/build.sh).

The set of places follows upstream rexglue-sdk PR 804 "Android" (BSD-3, merge e94c0124), which targets a
newer SDK; ASharedMemory, pthread_sigqueue, the ANativeWindow surface and the reservation of the guest memory
span are done the same way as there.
"""
import os, sys

SDK = sys.argv[1]
NL = chr(10)

EDITS = []  # (file, old, new, how many times old must occur)


def edit(rel, old, new, count=1):
    EDITS.append((rel, old, new, count))


# --- CMake -------------------------------------------------------------------------------------------
edit('CMakeLists.txt',
     '''elseif(UNIX AND NOT APPLE)
    if(REX_TARGET_PROCESSOR MATCHES "AMD64|x86_64")
        set(REX_PLATFORM "linux-amd64")
''',
     '''elseif(ANDROID)
    set(REX_PLATFORM "android-arm64")  # platform.h sets the REX_PLATFORM_* macros from __ANDROID__
elseif(UNIX AND NOT APPLE)
    if(REX_TARGET_PROCESSOR MATCHES "AMD64|x86_64")
        set(REX_PLATFORM "linux-amd64")
''')
edit('CMakeLists.txt',
     'if(NOT NINTENDO_SWITCH)\n    # Host tools only.',
     'if(ANDROID)\n    # The host build has the tools.\nelseif(NOT NINTENDO_SWITCH)\n    # Host tools only.')
edit('thirdparty/CMakeLists.txt',
     'if(UNIX AND NOT APPLE)\n    set(SDL_X11 ',
     'if(UNIX AND NOT APPLE AND NOT ANDROID)\n    set(SDL_X11 ')
edit('src/core/CMakeLists.txt',
     '''if(APPLE)
    # Apple's libc++ still gates''',
     '''if(APPLE OR ANDROID)
    # Apple's (and the NDK's) libc++ still gates''')
edit('src/core/CMakeLists.txt',
     'if(NINTENDO_SWITCH)\n    # Horizon: no mmap',
     '''if(ANDROID)
    # No ucontext in bionic: the game passes its own AArch64 fiber source.
    get_target_property(_rexcore_sources rexcore SOURCES)
    list(FILTER _rexcore_sources EXCLUDE REGEX "(fiber|threading)_posix\\\\.cpp$")
    set_property(TARGET rexcore PROPERTY SOURCES ${_rexcore_sources})
    target_sources(rexcore PRIVATE ${REXGLUE_ANDROID_CORE_SOURCES} threading_android.cpp)
endif()

if(NINTENDO_SWITCH)
    # Horizon: no mmap''')
edit('src/core/CMakeLists.txt',
     '''    target_link_libraries(rexcore PRIVATE pthread)
elseif(UNIX AND NOT NINTENDO_SWITCH)''',
     '''    target_link_libraries(rexcore PRIVATE pthread)
elseif(ANDROID)
    target_link_libraries(rexcore PRIVATE dl log android)
elseif(UNIX AND NOT NINTENDO_SWITCH)''')
edit('src/ui/CMakeLists.txt',
     'elseif(NINTENDO_SWITCH)\n    set(REXUI_PLATFORM_SOURCES ${REXGLUE_SWITCH_UI_SOURCES})',
     '''elseif(ANDROID)
    set(REXUI_PLATFORM_SOURCES)  # surface_android.h is header-only
elseif(NINTENDO_SWITCH)
    set(REXUI_PLATFORM_SOURCES ${REXGLUE_SWITCH_UI_SOURCES})''')
edit('src/ui/CMakeLists.txt',
     'if(UNIX AND NOT APPLE AND NOT NINTENDO_SWITCH)\n    find_package(PkgConfig REQUIRED)',
     '''if(ANDROID)
    # no X11 or Wayland
elseif(UNIX AND NOT APPLE AND NOT NINTENDO_SWITCH)
    find_package(PkgConfig REQUIRED)''')

# --- core --------------------------------------------------------------------------------------------
edit('include/rex/string/numeric.h', '#if REX_PLATFORM_MAC\n', '#if REX_PLATFORM_MAC || REX_PLATFORM_ANDROID\n', 4)
edit('include/rex/chrono/chrono.h',
     '#ifdef __APPLE__\n// Apple libc++ does not',
     '#if defined(__APPLE__) || defined(__ANDROID__)\n// Apple libc++ does not')
SWITCH_CONTEXT = '''#if REX_PLATFORM_SWITCH
  // sp, lr, x19-x29, d8-d15: fiber_nx.cpp.
  uint64_t context_[24] = {};
#else
  ucontext_t context_{};
#endif
'''
edit('include/rex/thread/fiber.h', SWITCH_CONTEXT,
     '#if REX_PLATFORM_ANDROID\n  uint64_t context_[24] = {};  // fiber_nx.cpp too\n#else\n' + SWITCH_CONTEXT + '#endif\n')

# switch/sdk-edits.py generates threading_switch.cpp from threading_posix.cpp, so an edit there would change
# the Switch build. Android gets its own generated copy.
THREADING = 'src/core/threading_android.cpp'
GENERATED_FROM = {THREADING: 'src/core/threading_posix.cpp'}
edit(THREADING,
     '''#include <dlfcn.h>

#include <rex/main_android.h>
#include <rex/string.h>
''',
     '#include <rex/string.h>\n')
edit(THREADING,
     '''// May be null if no dynamically loaded functions are required.
static void* android_libc_;
// API 26+.
static int (*android_pthread_getname_np_)(pthread_t pthread, char* buf, size_t n);

void AndroidInitialize() {
  if (rex::GetAndroidApiLevel() >= 26) {
    android_libc_ = dlopen("libc.so", RTLD_NOW);
    assert_not_null(android_libc_);
    if (android_libc_) {
      android_pthread_getname_np_ = reinterpret_cast<decltype(android_pthread_getname_np_)>(
          dlsym(android_libc_, "pthread_getname_np"));
      assert_not_null(android_pthread_getname_np_);
    }
  }
}

void AndroidShutdown() {
  android_pthread_getname_np_ = nullptr;
  if (android_libc_) {
    dlclose(android_libc_);
    android_libc_ = nullptr;
  }
}
''',
     '''// API 26+, always there (min API 30).
static int (*const android_pthread_getname_np_)(pthread_t pthread, char* buf,
                                                size_t n) = &pthread_getname_np;
''')
# bionic has no robust mutexes.
edit(THREADING,
     '#if REX_PLATFORM_LINUX\n    // Use robust mutexes',
     '#if REX_PLATFORM_LINUX && !REX_PLATFORM_ANDROID\n    // Use robust mutexes')
edit(THREADING,
     '#if REX_PLATFORM_LINUX\n    auto native_mutex',
     '#if REX_PLATFORM_LINUX && !REX_PLATFORM_ANDROID\n    auto native_mutex')
edit(THREADING,
     '#if REX_PLATFORM_LINUX\n        auto native_mutex',
     '#if REX_PLATFORM_LINUX && !REX_PLATFORM_ANDROID\n        auto native_mutex')
# glibc ignores the policy in the attributes (inherit-sched); bionic applies it, and pthread_create then
# fails with EPERM, because an app may not use SCHED_FIFO.
edit(THREADING,
     '    if (params.initial_priority != 0) {\n',
     '    if (params.initial_priority != 0 && !REX_PLATFORM_ANDROID) {\n')
edit(THREADING,
     '''#if REX_PLATFORM_ANDROID
    int result = sigqueue(pthread_gettid_np(thread_),
                          GetSystemSignal(SignalType::kThreadUserCallback), value);
#else
    int result = pthread_sigqueue(thread_, GetSystemSignal(SignalType::kThreadUserCallback), value);
#endif
''',
     '    int result = pthread_sigqueue(thread_, GetSystemSignal(SignalType::kThreadUserCallback), value);\n')

MEMORY = 'src/core/memory_posix.cpp'
edit(MEMORY,
     '''#include <string.h>

#include <dlfcn.h>
#include <sys/ioctl.h>

#include <linux/ashmem.h>

// TODO(tomc): Android or maybe na. idk
// #include "xenia/base/main_android.h"
''',
     '#include <android/sharedmem.h>\n')
edit(MEMORY, 'static std::string MakeShmName(', '[[maybe_unused]] static std::string MakeShmName(')
edit(MEMORY,
     '''#if REX_PLATFORM_ANDROID
// May be null if no dynamically loaded functions are required.
static void* libandroid_;
// API 26+.
static int (*android_ASharedMemory_create_)(const char* name, size_t size);

void AndroidInitialize() {
  if (rex::GetAndroidApiLevel() >= 26) {
    libandroid_ = dlopen("libandroid.so", RTLD_NOW);
    assert_not_null(libandroid_);
    if (libandroid_) {
      android_ASharedMemory_create_ = reinterpret_cast<decltype(android_ASharedMemory_create_)>(
          dlsym(libandroid_, "ASharedMemory_create"));
      assert_not_null(android_ASharedMemory_create_);
    }
  }
}

void AndroidShutdown() {
  android_ASharedMemory_create_ = nullptr;
  if (libandroid_) {
    dlclose(libandroid_);
    libandroid_ = nullptr;
  }
}
#endif

''',
     '')
edit(MEMORY,
     '''  // TODO(Triang3l): Check if memfd can be used instead on API 30+.
  if (android_ASharedMemory_create_) {
    int sharedmem_fd = android_ASharedMemory_create_(path.c_str(), length);
    return sharedmem_fd >= 0 ? static_cast<FileMappingHandle>(sharedmem_fd)
                             : kFileMappingHandleInvalid;
  }

  // Use /dev/ashmem on API versions below 26, which added ASharedMemory.
  // /dev/ashmem was disabled on API 29 for apps targeting it.
  // https://chromium.googlesource.com/chromium/src/+/master/third_party/ashmem/ashmem-dev.c
  int ashmem_fd = open("/" ASHMEM_NAME_DEF, O_RDWR);
  if (ashmem_fd < 0) {
    return kFileMappingHandleInvalid;
  }
  char ashmem_name[ASHMEM_NAME_LEN];
  strlcpy(ashmem_name, path.c_str(), rex::countof(ashmem_name));
  if (ioctl(ashmem_fd, ASHMEM_SET_NAME, ashmem_name) < 0 ||
      ioctl(ashmem_fd, ASHMEM_SET_SIZE, length) < 0) {
    close(ashmem_fd);
    return kFileMappingHandleInvalid;
  }
  return static_cast<FileMappingHandle>(ashmem_fd);
''',
     '''  (void)access;
  (void)commit;
  const int sharedmem_fd = ASharedMemory_create(path.c_str(), length);
  return sharedmem_fd >= 0 ? static_cast<FileMappingHandle>(sharedmem_fd)
                           : kFileMappingHandleInvalid;
''')
edit(MEMORY,
     '  void* result = mmap(base_address, length, prot_initial, flags, -1, 0);\n',
     '''  void* result = mmap(base_address, length, prot_initial, flags, -1, 0);
#if REX_PLATFORM_ANDROID
  // Kernels before 4.17 do not know MAP_FIXED_NOREPLACE and take the address as a hint.
  if (result != MAP_FAILED && base_address && result != base_address) {
    munmap(result, length);
    result = MAP_FAILED;
    errno = EEXIST;
  }
#endif
''')
# The views map with MAP_FIXED and would replace what the app process already has there (as in PR 804).
edit('src/system/xmemory.cpp',
     '''    if (!MapViews(mapping_base)) {
      mapping_base_ = mapping_base;
      break;
    }
''',
     '''#if REX_PLATFORM_ANDROID
    constexpr size_t kViewSpan = 0x120000000ull;
    if (!rex::memory::AllocFixed(mapping_base, kViewSpan, rex::memory::AllocationType::kReserve,
                                 rex::memory::PageAccess::kNoAccess)) {
      continue;
    }
#endif
    if (!MapViews(mapping_base)) {
      mapping_base_ = mapping_base;
      break;
    }
#if REX_PLATFORM_ANDROID
    rex::memory::DeallocFixed(mapping_base, kViewSpan, rex::memory::DeallocationType::kRelease);
#endif
''')
# Content URIs need a JNI helper the SDK does not have; the game reads plain paths.
edit('src/core/mapped_memory_posix.cpp',
     '#if REX_PLATFORM_ANDROID\nstd::unique_ptr<MappedMemory> MappedMemory::OpenForAndroidContentUri',
     '#if 0  // REX_PLATFORM_ANDROID: no JNI helper for content URIs\n'
     'std::unique_ptr<MappedMemory> MappedMemory::OpenForAndroidContentUri')
# /proc/self/exe is app_process64: config, log and game folder hang on the folder the activity exports.
edit('src/core/filesystem_posix.cpp',
     '#else\n  char buff[FILENAME_MAX] = "";',
     '''#elif defined(__ANDROID__)
  const char* app_dir = getenv("REX_APP_DIR");
  return std::filesystem::path(app_dir ? app_dir : ".") / "gh";
#else
  char buff[FILENAME_MAX] = "";''')

# --- GPU plugin: the linker finds it in the APK's library folder by name -------------------------------
edit('src/system/gpu_plugin_loader.cpp',
     '''  auto path = rex::filesystem::GetExecutableFolder() / PluginFileName(name);
  if (!std::filesystem::exists(path)) {
''',
     '''#if REX_PLATFORM_ANDROID
  std::filesystem::path path = PluginFileName(name);
#else
  auto path = rex::filesystem::GetExecutableFolder() / PluginFileName(name);
#endif
  if (!REX_PLATFORM_ANDROID && !std::filesystem::exists(path)) {
''')

# --- UI ----------------------------------------------------------------------------------------------
# One app per library: keep REX_DEFINE_APP and GetWindowedAppCreator() as on the desktop.
edit('include/rex/ui/windowed_app.h',
     '''#if REX_PLATFORM_ANDROID
// Multiple apps in a single library instead of separate executables.
#define XE_UI_WINDOWED_APPS_IN_LIBRARY 1
#endif
''',
     '')
edit('src/ui/windowed_app_main_sdl.cpp',
     '#else\n\nint main(int argc, char* argv[]) {',
     '''#elif REX_PLATFORM_ANDROID

// SDLActivity looks this symbol up in libmain.so and calls it on the SDL thread.
extern "C" __attribute__((visibility("default"))) int SDL_main(int argc, char* argv[]) {
  return RunWindowedApp(argc, argv);
}

#else

int main(int argc, char* argv[]) {''')
# Mobile GPUs: Mali has no fillModeNonSolid / geometryShader on many models; the fallbacks exist (macOS).
edit('src/ui/vulkan/vulkan_device.cpp',
     'REXCVAR_DEFINE_BOOL(vulkan_require_geometry_shader, !REX_PLATFORM_MAC,',
     'REXCVAR_DEFINE_BOOL(vulkan_require_geometry_shader, !REX_PLATFORM_MAC && !REX_PLATFORM_ANDROID,')
edit('src/ui/vulkan/vulkan_device.cpp',
     'REXCVAR_DEFINE_BOOL(vulkan_require_fill_mode_non_solid, !REX_PLATFORM_MAC,',
     'REXCVAR_DEFINE_BOOL(vulkan_require_fill_mode_non_solid, !REX_PLATFORM_MAC && !REX_PLATFORM_ANDROID,')

WINDOW = 'src/ui/window_sdl.cpp'
edit(WINDOW,
     '#include <rex/ui/surface_mac.h>\n#else\n#include <X11/Xlib-xcb.h>',
     '#include <rex/ui/surface_mac.h>\n#elif REX_PLATFORM_ANDROID\n#include <rex/ui/surface_android.h>\n'
     '#else\n#include <X11/Xlib-xcb.h>')
edit(WINDOW,
     '''  sdl_window_ = SDL_CreateWindow(GetTitle().c_str(), initial_width, initial_height, flags);
''',
     '''#if REX_PLATFORM_ANDROID
  SDL_SetHintWithPriority(SDL_HINT_ORIENTATIONS, "LandscapeLeft LandscapeRight", SDL_HINT_DEFAULT);
#endif
  sdl_window_ = SDL_CreateWindow(GetTitle().c_str(), initial_width, initial_height, flags);
''')
edit(WINDOW,
     '#else\n  SDL_PropertiesID props = SDL_GetWindowProperties(sdl_window_);\n'
     '  if (allowed_types & Surface::kTypeFlag_WaylandSurface) {',
     '''#elif REX_PLATFORM_ANDROID
  if (allowed_types & Surface::kTypeFlag_AndroidNativeWindow) {
    auto* native_window = static_cast<ANativeWindow*>(
        SDL_GetPointerProperty(SDL_GetWindowProperties(sdl_window_),
                               SDL_PROP_WINDOW_ANDROID_WINDOW_POINTER, nullptr));
    if (native_window) {
      return std::make_unique<AndroidNativeWindowSurface>(native_window);
    }
  }
#else
  SDL_PropertiesID props = SDL_GetWindowProperties(sdl_window_);
  if (allowed_types & Surface::kTypeFlag_WaylandSurface) {''')
# The activity went to the background or came back: the old ANativeWindow is dead, a new one is there.
edit(WINDOW,
     '    case SDL_EVENT_WINDOW_MINIMIZED:\n',
     '''    case SDL_EVENT_WINDOW_MINIMIZED:
#if REX_PLATFORM_ANDROID
      OnSurfaceChanged(false);
#endif
''')
edit(WINDOW,
     '    case SDL_EVENT_WINDOW_RESTORED:\n',
     '''    case SDL_EVENT_WINDOW_RESTORED:
#if REX_PLATFORM_ANDROID
      OnSurfaceChanged(true);
#endif
''')

SURFACE = '''#pragma once
// The SDL activity's ANativeWindow as a presenter surface (written by gh-recomp patches/sdk-edits-android.py).

#include <android/native_window.h>

#include <rex/ui/surface.h>

namespace rex {
namespace ui {

class AndroidNativeWindowSurface final : public Surface {
 public:
  // Holds a reference: SDL releases its own on the Java thread while the presenter may still use the window.
  explicit AndroidNativeWindowSurface(ANativeWindow* window) : window_(window) {
    ANativeWindow_acquire(window_);
  }
  ~AndroidNativeWindowSurface() override { ANativeWindow_release(window_); }
  TypeIndex GetType() const override { return kTypeIndex_AndroidNativeWindow; }
  ANativeWindow* window() const { return window_; }

 protected:
  bool GetSizeImpl(uint32_t& width_out, uint32_t& height_out) const override {
    const int32_t width = ANativeWindow_getWidth(window_);
    const int32_t height = ANativeWindow_getHeight(window_);
    if (width <= 0 || height <= 0) {
      return false;
    }
    width_out = uint32_t(width);
    height_out = uint32_t(height);
    return true;
  }

 private:
  ANativeWindow* window_;
};

}  // namespace ui
}  // namespace rex
'''


def read(rel):
    path = os.path.join(SDK, rel)
    return open(path, encoding='utf-8').read() if os.path.exists(path) else ''


def write(rel, text):
    open(os.path.join(SDK, rel), 'w', encoding='utf-8', newline=NL).write(text)
    print('changed:', rel)


# Check every anchor first: a failed run leaves the tree as it was.
files = {}
for rel, old, new, count in EDITS:
    s = files.setdefault(rel, read(GENERATED_FROM.get(rel, rel)))
    n = s.count(old)
    # Done before: an insertion still holds its anchor, so look for the new text; a replacement does not.
    if (new in s) if old in new else (n == 0 and new in s):
        continue
    assert n == count, f'{rel}: anchor found {n} times, expected {count}: {old[:90]!r}'
    files[rel] = s.replace(old, new)

for rel, s in files.items():
    if s != read(rel):
        write(rel, s)
if read('include/rex/ui/surface_android.h') != SURFACE:
    write('include/rex/ui/surface_android.h', SURFACE)
