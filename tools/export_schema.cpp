// Writes the egs_editor input definitions of an EGSnrc build as JSON.
//
//   export_schema LABEL LIBRARY... > schema.json
//
// LIBRARY is the path to an egs++ geometry, source, shape or ausgab object
// library, or to an application library. Libraries without input definitions
// are skipped. Needs egs_input_struct.h and libegspp, but not Qt.

#include <cstdio>
#include <cstring>
#include <dlfcn.h>
#include <iostream>
#include <memory>
#include <string>
#include <vector>
#include "egs_input_struct.h"

typedef shared_ptr<EGS_BlockInput> (*BlockFunction)();
typedef shared_ptr<EGS_InputStruct> (*StructFunction)();

static string quote(const string &s) {
    string out = "\"";
    for (unsigned char c : s) {
        if (c == '"' || c == '\\') {
            out += '\\';
            out += c;
        }
        else if (c < 0x20) {
            char buf[8];
            snprintf(buf, sizeof(buf), "\\u%04x", c);
            out += buf;
        }
        else {
            out += c;
        }
    }
    return out + "\"";
}

// The conditions under which an input or a block applies
template <class T> static string dependencies(T &item) {
    string out;
    auto inputs = item.getDependencyInp();
    auto values = item.getDependencyVal();
    auto antis = item.getDependencyAnti();
    for (size_t i = 0; i < inputs.size(); i++) {
        if (!inputs[i]) {
            continue;
        }
        out += string(out.empty() ? "" : ", ") + "{\"input\": " + quote(inputs[i]->getTag())
               + ", \"value\": " + quote(i < values.size() ? values[i] : "")
               + ", \"not\": " + (i < antis.size() && antis[i] ? "true" : "false") + "}";
    }
    if (item.getDependencyBlock()) {
        out += string(out.empty() ? "" : ", ") + "{\"block\": " + quote(item.getDependencyBlock()->getTitle())
               + ", \"not\": " + (item.getDependencyBlockAnti() ? "true" : "false") + "}";
    }
    return "[" + out + "]";
}

static void writeBlock(EGS_BlockInput &block, const string &pad) {
    cout << pad << "{\"title\": " << quote(block.getTitle())
         << ", \"depends\": " << dependencies(block) << ",\n" << pad << " \"inputs\": [";
    const char *sep = "\n";
    for (auto &inp : block.getSingleInputs()) {
        cout << sep << pad << "  {\"tag\": " << quote(inp->getTag())
             << ", \"required\": " << (inp->getRequired() ? "true" : "false")
             << ", \"values\": [";
        const char *vsep = "";
        for (auto &v : inp->getValues()) {
            cout << vsep << quote(v);
            vsep = ", ";
        }
        cout << "], \"depends\": " << dependencies(*inp)
             << ", \"description\": " << quote(inp->getDescription()) << "}";
        sep = ",\n";
    }
    cout << "],\n" << pad << " \"blocks\": [";
    sep = "\n";
    for (auto &b : block.getBlockInputs()) {
        cout << sep;
        writeBlock(*b, pad + "  ");
        sep = ",\n";
    }
    cout << "]}";
}

static const char *section = "\n";

static void writeSection(const string &library, const string &kind,
                         const vector<shared_ptr<EGS_BlockInput>> &blocks) {
    cout << section << "  {\"library\": " << quote(library) << ", \"kind\": " << quote(kind) << ", \"blocks\": [";
    const char *sep = "\n";
    for (auto &b : blocks) {
        cout << sep;
        writeBlock(*b, "    ");
        sep = ",\n";
    }
    cout << "]}";
    section = ",\n";
}

int main(int argc, char **argv) {
    if (argc < 3) {
        cerr << "usage: export_schema LABEL LIBRARY...\n";
        return 1;
    }
    bool haveCommon = false;
    int failed = 0;
    cout << "{\"source\": " << quote(argv[1]) << ", \"sections\": [";
    for (int i = 2; i < argc; i++) {
        // Never closed: the definitions are owned by the libraries
        void *lib = dlopen(argv[i], RTLD_LAZY | RTLD_LOCAL);
        if (!lib) {
            cerr << "cannot load " << argv[i] << ": " << dlerror() << "\n";
            failed++;
            continue;
        }
        string name = argv[i];
        name = name.substr(name.rfind('/') + 1);
        name = name.substr(0, name.find('.'));
        if (name.compare(0, 3, "lib") == 0) {
            name = name.substr(3);
        }

        if (auto f = (BlockFunction) dlsym(lib, "getInputs")) {
            auto block = f();
            if (block) {
                writeSection(name, "library", {block});
            }
        }
        // Inputs common to all applications: taken once, like egs_view does
        auto common = (StructFunction) dlsym(lib, "getAppInputs");
        if (common && !haveCommon) {
            auto inputs = common();
            if (inputs) {
                writeSection("common", "common", inputs->getBlockInputs());
                haveCommon = true;
            }
        }
        if (auto f = (StructFunction) dlsym(lib, "getAppSpecificInputs")) {
            auto inputs = f();
            if (inputs) {
                writeSection(name, "application", inputs->getBlockInputs());
            }
        }
    }
    cout << "]}\n";
    return failed ? 1 : 0;
}
