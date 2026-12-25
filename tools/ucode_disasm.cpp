// Host tool, built and run by tools/mrg_shaders.py: the SDK's disassembly of microcode files, the input of
// tools/xenos2glsl.py. For each shader_<hash>.ucode.bin.<vert|frag> it writes shader_<hash>.ucode.<vert|frag> beside it,
// as Shader::DumpUcode does for a shader the game loads.
#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>

#include <rex/graphics/pipeline/shader/shader.h>
#include <rex/string/buffer.h>

int main(int argc, char** argv) {
  using namespace rex;
  for (int i = 1; i < argc; i++) {
    std::string path = argv[i];
    const size_t bin = path.rfind(".bin.");
    FILE* in = std::fopen(path.c_str(), "rb");
    if (!in || bin == std::string::npos) { std::fprintf(stderr, "cannot read %s\n", path.c_str()); return 1; }
    std::vector<uint32_t> dwords(1 << 16);
    dwords.resize(std::fread(dwords.data(), 4, dwords.size(), in));
    std::fclose(in);
    const bool vertex = path.compare(bin + 5, std::string::npos, "vert") == 0;
    graphics::Shader shader(vertex ? graphics::xenos::ShaderType::kVertex : graphics::xenos::ShaderType::kPixel, 0, dwords.data(),
                            dwords.size(), std::endian::little);
    string::StringBuffer text;
    shader.AnalyzeUcode(text);
    path.erase(bin, 4);
    FILE* out = std::fopen(path.c_str(), "w");
    if (!out || std::fputs(shader.ucode_disassembly().c_str(), out) < 0 || std::fclose(out) != 0) { std::fprintf(stderr, "cannot write %s\n", path.c_str()); return 1; }
  }
  return 0;
}
