/* Launcher for the private CPython installation alongside Mana-Agent TUI. */
#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <wchar.h>

static BOOL WINAPI handle_control(DWORD event) {
    /* The child receives its own console event and handles resource cleanup. */
    return event == CTRL_C_EVENT || event == CTRL_BREAK_EVENT;
}

int main(void) {
    wchar_t program[32768];
    wchar_t command[32768];
    DWORD length = GetModuleFileNameW(NULL, program, 32768);
    if (length == 0 || length >= 32768) return 126;
    wchar_t *separator = wcsrchr(program, L'\\');
    if (!separator) return 126;
    *separator = L'\0';
    if (wcscat_s(program, 32768, L"\\runtime\\python.exe")) return 126;

    /* Keep the original quoting of each argument all the way to CPython. */
    const wchar_t *arguments = GetCommandLineW();
    while (*arguments == L' ' || *arguments == L'\t') ++arguments;
    BOOL quoted = FALSE;
    while (*arguments) {
        if (*arguments == L'"') quoted = !quoted;
        else if (!quoted && (*arguments == L' ' || *arguments == L'\t')) break;
        ++arguments;
    }
    if (swprintf_s(command, 32768, L"\"%ls\" -I -m mana_agent%ls", program, arguments) < 0) return 126;
    SetConsoleCtrlHandler(handle_control, TRUE);
    STARTUPINFOW startup = { .cb = sizeof(startup) };
    PROCESS_INFORMATION process = { 0 };
    if (!CreateProcessW(program, command, NULL, NULL, TRUE, 0, NULL, NULL, &startup, &process)) {
        fwprintf(stderr, L"Unable to start the bundled Mana-Agent runtime (%lu).\n", GetLastError());
        return 126;
    }
    CloseHandle(process.hThread);
    WaitForSingleObject(process.hProcess, INFINITE);
    DWORD status = 1;
    GetExitCodeProcess(process.hProcess, &status);
    CloseHandle(process.hProcess);
    return (int)status;
}
#else
#define _XOPEN_SOURCE 700
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#ifdef __APPLE__
#include <mach-o/dyld.h>
#endif

int main(int argc, char **argv) {
    char executable[PATH_MAX];
#ifdef __APPLE__
    char original[PATH_MAX];
    uint32_t length = sizeof(original);
    if (_NSGetExecutablePath(original, &length) || !realpath(original, executable)) return 126;
#else
    ssize_t length = readlink("/proc/self/exe", executable, sizeof(executable) - 1);
    if (length <= 0 || length >= (ssize_t)sizeof(executable) - 1) return 126;
    executable[length] = '\0';
#endif
    char *separator = strrchr(executable, '/');
    if (!separator) return 126;
    *separator = '\0';
    char runtime[PATH_MAX];
    int needed = snprintf(runtime, sizeof(runtime), "%s/runtime/bin/python3", executable);
    if (needed < 0 || needed >= (int)sizeof(runtime)) return 126;

    char **command = calloc((size_t)argc + 4, sizeof(*command));
    if (!command) return 126;
    command[0] = runtime;
    command[1] = "-I";
    command[2] = "-m";
    command[3] = "mana_agent";
    for (int i = 1; i < argc; ++i) command[i + 3] = argv[i];
    execv(runtime, command);
    perror("Unable to start the bundled Mana-Agent runtime");
    free(command);
    return 126;
}
#endif
