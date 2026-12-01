/* CipherExt native console bridge: no windows, dialogs, wxWidgets or secret arguments. */
#include <cstdio>
#include <cstring>
#include "Tcdefs.h"
#include "Crypto.h"
#include "Tests.h"
#include "cpu.h"

extern "C" int AutoTestFailureLine;

int main(int argc, char **argv)
{
    if (argc != 2 || strcmp(argv[1], "--self-test") != 0)
    {
        std::fprintf(stderr, "usage: CipherCore.exe --self-test\n");
        return 2;
    }
#if defined(_M_X64) || defined(_M_IX86)
    DetectX86Features();
#endif
    const BOOL passed = AutoTestAlgorithms();
    std::printf("{\"passed\":%s,\"failure_source_line\":%d,\"suite\":\"AutoTestAlgorithms\",\"includes\":[\"AES\",\"ARIA\",\"SM4\",\"XTS\",\"PBKDF2\"]}\n", passed ? "true" : "false", AutoTestFailureLine);
    return passed ? 0 : 1;
}
