#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <objbase.h>
#include <sddl.h>
#include <iostream>
#include <string>
#include "control.h"

namespace {
constexpr wchar_t serviceName[] = L"vpstoClaudeM0";
constexpr wchar_t servicePipe[] =
    LR"(\\.\pipe\ProtectedPrefix\Administrators\vpstoClaude.M0.Status)";

struct Handle {
    HANDLE value;
    ~Handle() { if (value && value != INVALID_HANDLE_VALUE) CloseHandle(value); }
};

// Drain cancellation before the stack-based OVERLAPPED and buffer go out of scope.
template <typename Start>
bool pipeIo(HANDLE pipe, HANDLE stop, HANDLE event, DWORD timeout, DWORD& bytes, Start start)
{
    OVERLAPPED operation{};
    operation.hEvent = event;
    ResetEvent(event);
    if (start(&operation)) return GetOverlappedResult(pipe, &operation, &bytes, FALSE) != FALSE;
    const auto error = GetLastError();
    if (error == ERROR_PIPE_CONNECTED) return true;
    if (error != ERROR_IO_PENDING) return false;
    const HANDLE signals[] = {stop, event};
    if (WaitForMultipleObjects(ARRAYSIZE(signals), signals, FALSE, timeout) == WAIT_OBJECT_0 + 1) {
        return GetOverlappedResult(pipe, &operation, &bytes, FALSE) != FALSE;
    }
    CancelIoEx(pipe, &operation);
    GetOverlappedResult(pipe, &operation, &bytes, TRUE);
    return false;
}

HANDLE createPipe(const wchar_t* name, bool production)
{
    PSECURITY_DESCRIPTOR descriptor = nullptr;
    // Interactive users may send the status opcode but cannot create a server instance.
    if (production && !ConvertStringSecurityDescriptorToSecurityDescriptorW(
            L"D:P(A;;GA;;;SY)(A;;GA;;;BA)(A;;0x00100083;;;IU)",
            SDDL_REVISION_1, &descriptor, nullptr)) return INVALID_HANDLE_VALUE;
    SECURITY_ATTRIBUTES attributes{sizeof(attributes), descriptor, FALSE};
    HANDLE pipe = CreateNamedPipeW(name, PIPE_ACCESS_DUPLEX | FILE_FLAG_OVERLAPPED | FILE_FLAG_FIRST_PIPE_INSTANCE,
                                  PIPE_TYPE_MESSAGE | PIPE_READMODE_MESSAGE | PIPE_REJECT_REMOTE_CLIENTS,
                                  1, 64, 64, 0, production ? &attributes : nullptr);
    const auto error = GetLastError();
    if (descriptor) LocalFree(descriptor);
    SetLastError(error);
    return pipe;
}

void serve(HANDLE pipe, HANDLE stop, HANDLE event)
{
    while (WaitForSingleObject(stop, 0) == WAIT_TIMEOUT) {
        DWORD size = 0;
        if (!pipeIo(pipe, stop, event, INFINITE, size,
                    [&](OVERLAPPED* op) { return ConnectNamedPipe(pipe, op); })) {
            DisconnectNamedPipe(pipe);
            continue;
        }
        unsigned char request[2]{};
        const auto read = [&](OVERLAPPED* op) { return ReadFile(pipe, request, sizeof(request), nullptr, op); };
        if (pipeIo(pipe, stop, event, 350, size, read) && size == 1 && request[0] == 1) {
            const auto response = readControlSnapshot();
            if (pipeIo(pipe, stop, event, 350, size, [&](OVERLAPPED* op) {
                    return WriteFile(pipe, response.data(), static_cast<DWORD>(response.size()), nullptr, op);
                })) {
                // The client acknowledges after consuming the response, before DisconnectNamedPipe.
                pipeIo(pipe, stop, event, 350, size, read);
            }
        }
        DisconnectNamedPipe(pipe);
    }
}

SERVICE_STATUS_HANDLE statusHandle = nullptr;
HANDLE serviceStop = nullptr;

void report(DWORD state, DWORD code = ERROR_SUCCESS)
{
    SERVICE_STATUS status{};
    status.dwServiceType = SERVICE_WIN32_OWN_PROCESS;
    status.dwCurrentState = state;
    status.dwControlsAccepted = state == SERVICE_RUNNING ? SERVICE_ACCEPT_STOP | SERVICE_ACCEPT_SHUTDOWN : 0;
    status.dwWin32ExitCode = code;
    if (state == SERVICE_START_PENDING || state == SERVICE_STOP_PENDING) {
        status.dwCheckPoint = 1;
        status.dwWaitHint = 5000;
    }
    SetServiceStatus(statusHandle, &status);
}

DWORD WINAPI handleControl(DWORD control, DWORD, void*, void*)
{
    if (control == SERVICE_CONTROL_STOP || control == SERVICE_CONTROL_SHUTDOWN) {
        report(SERVICE_STOP_PENDING);
        SetEvent(serviceStop);
    }
    return ERROR_SUCCESS;
}

void WINAPI serviceMain(DWORD, wchar_t**)
{
    Handle stop{CreateEventW(nullptr, TRUE, FALSE, nullptr)};
    const DWORD stopError = stop.value ? ERROR_SUCCESS : GetLastError();
    serviceStop = stop.value;
    statusHandle = RegisterServiceCtrlHandlerExW(serviceName, handleControl, nullptr);
    if (!statusHandle) return;
    report(SERVICE_START_PENDING);
    if (stopError) {
        report(SERVICE_STOPPED, stopError);
        return;
    }
    Handle event{CreateEventW(nullptr, TRUE, FALSE, nullptr)};
    if (!event.value) {
        report(SERVICE_STOPPED, GetLastError());
        return;
    }
    DWORD result = ERROR_SUCCESS;
    {
        Handle pipe{createPipe(servicePipe, true)};
        if (pipe.value == INVALID_HANDLE_VALUE) {
            result = GetLastError();
        } else {
            report(SERVICE_RUNNING);
            serve(pipe.value, stop.value, event.value);
        }
    }
    report(SERVICE_STOPPED, result);
}
}

int runControlService()
{
    SERVICE_TABLE_ENTRYW table[] = {{const_cast<wchar_t*>(serviceName), serviceMain}, {nullptr, nullptr}};
    if (StartServiceCtrlDispatcherW(table)) return 0;
    std::wcerr << L"StartServiceCtrlDispatcher: " << GetLastError() << L'\n';
    return 2;
}

int runControlConsole(const wchar_t* testId)
{
    GUID id{};
    wchar_t canonical[39]{};
    if (FAILED(CLSIDFromString(testId, &id)) || !StringFromGUID2(id, canonical, ARRAYSIZE(canonical))) return 2;
    const auto name = std::wstring(LR"(\\.\pipe\vpstoClaude.M0.Test.)") + canonical;
    Handle stop{CreateEventW(nullptr, TRUE, FALSE, nullptr)};
    Handle event{CreateEventW(nullptr, TRUE, FALSE, nullptr)};
    Handle pipe{createPipe(name.c_str(), false)};
    if (!stop.value || !event.value || pipe.value == INVALID_HANDLE_VALUE) {
        std::wcerr << L"Cannot create test pipe: " << GetLastError() << L'\n';
        return 2;
    }
    std::wcout << L"status-console-ready" << std::endl;
    serve(pipe.value, stop.value, event.value);
    return 0;
}
