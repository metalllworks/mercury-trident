/* Opens a Cinnabar web app in its own window: Edge or Chrome app mode, else the default browser.
 * Built with -DAPP_NAME=L"..." -DAPP_URL=L"..." */
#ifndef UNICODE
#define UNICODE
#endif
#include <windows.h>
#include <shellapi.h>
#include <wchar.h>

static int run(const wchar_t *exe, const wchar_t *args) {
    return (INT_PTR)ShellExecuteW(NULL, L"open", exe, args, NULL, SW_SHOWNORMAL) > 32;
}

int WINAPI wWinMain(HINSTANCE h, HINSTANCE p, PWSTR cmd, int show) {
    wchar_t args[1024];
    swprintf(args, 1024, L"--app=%ls --new-window", APP_URL);
    if (run(L"msedge.exe", args) || run(L"chrome.exe", args) || run(APP_URL, NULL)) return 0;
    MessageBoxW(NULL, L"No web browser was found to open " APP_NAME L".", APP_NAME, MB_ICONERROR);
    return 1;
}
