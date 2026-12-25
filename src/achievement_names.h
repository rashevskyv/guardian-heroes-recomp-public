// Writes <user data>/achievements/names.toml at each start: every achievement's id, gamerscore and its name and
// descriptions in each of the game's languages, from default.xex's XDBF. The runtime's <TitleID>.toml beside it has
// only the unlocks; PortZone (github.com/JohnUzoka/portzone-nx, docs/portzone-json.md#achievements) reads both.
// The same idea as WriteNamesLocked() in fnxf_xiii (renut_engine/gpu/backend/achievement_popup.cpp).
// Shared by gh-recomp, cvhd-recomp, hard-corps-uprising-recompiled and the SotN port: call from OnPostLaunchModule.
#pragma once

#include <filesystem>
#include <fstream>
#include <sstream>
#include <string>
#include <system_error>

#include <fmt/format.h>
#include <rex/logging.h>
#include <rex/runtime.h>
#include <rex/system/kernel_state.h>
#include <rex/system/util/xdbf_utils.h>

namespace achievement_names {

// A TOML basic string: quotes, backslashes and control characters escaped; UTF-8 passes through.
inline std::string Quote(const std::string& s) {
  std::string out = "\"";
  for (unsigned char c : s) {
    if (c == '"' || c == '\\') {
      out += '\\';
      out += char(c);
    } else if (c == '\n') {
      out += "\\n";
    } else if (c < 0x20 || c == 0x7F) {
      out += fmt::format("\\u{:04X}", c);
    } else {
      out += char(c);
    }
  }
  return out + "\"";
}

inline void Write() {
  rex::system::KernelState* ks = rex::system::kernel_state();
  if (!ks || !ks->emulator()) return;
  const std::filesystem::path root = ks->emulator()->user_data_root();
  if (root.empty()) return;
  const rex::system::util::XdbfGameData db = ks->title_xdbf();
  if (!db.is_valid()) return;
  const auto entries = db.GetAchievements();
  if (entries.empty()) return;

  struct Lang {
    rex::system::XLanguage id;
    const char* key;
  };
  static constexpr Lang kLangs[] = {{rex::system::XLanguage::kEnglish, "english"},
                                    {rex::system::XLanguage::kGerman, "german"},
                                    {rex::system::XLanguage::kFrench, "french"},
                                    {rex::system::XLanguage::kSpanish, "spanish"},
                                    {rex::system::XLanguage::kItalian, "italian"}};

  std::ostringstream text;
  text << "# The game's achievements from default.xex, written at each start (for PortZone and other tools).\n\n"
       << "title_id = " << Quote(fmt::format("{:08X}", ks->title_id())) << "\n";
  for (const auto& e : entries) {
    text << "\n[[achievements]]\n"
         << "id = " << uint16_t(e.id) << "\n"
         << "gamerscore = " << uint16_t(e.gamerscore) << "\n"
         << "flags = " << uint32_t(e.flags) << "\n";
    for (const Lang& l : kLangs) {
      if (db.title(l.id).empty()) continue;  // not one of the game's languages
      text << "label_" << l.key << " = " << Quote(db.GetStringTableEntry(l.id, uint16_t(e.label_id))) << "\n"
           << "description_" << l.key << " = " << Quote(db.GetStringTableEntry(l.id, uint16_t(e.description_id)))
           << "\n"
           << "locked_" << l.key << " = " << Quote(db.GetStringTableEntry(l.id, uint16_t(e.unachieved_id))) << "\n";
    }
  }

  const std::filesystem::path path = root / "achievements" / "names.toml";
  {
    std::ifstream in(path, std::ios::binary);
    std::ostringstream old;
    if (in) old << in.rdbuf();
    if (in && old.str() == text.str()) return;  // unchanged: no SD write
  }
  std::error_code ec;
  std::filesystem::create_directories(path.parent_path(), ec);
  std::filesystem::path tmp = path;
  tmp += ".tmp";
  {
    std::ofstream out(tmp, std::ios::binary | std::ios::trunc);
    out << text.str();
    out.close();  // the last bytes reach the SD card here: a full card shows only after close
    if (!out) {
      REXSYS_WARN("[achievements] could not write {}", tmp.string());
      std::filesystem::remove(tmp, ec);
      return;  // the old names.toml stays
    }
  }
  std::filesystem::remove(path, ec);
  std::filesystem::rename(tmp, path, ec);
  REXSYS_INFO("[achievements] {} names written to {}{}", entries.size(), path.string(),
              ec ? " (rename failed: " + ec.message() + ")" : "");
}

}  // namespace achievement_names
