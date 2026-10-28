// Windows 11 IExplorerCommand prototype. Requires a native x64 build and MSIX validation.
#include <windows.h>
#include <shobjidl.h>
#include <shlwapi.h>
#include <shellapi.h>
#include <new>
#include <string>
#include <vector>

static const CLSID CLSID_FileLensCommand =
{0x950bf11a,0x8710,0x4830,{0x87,0xc6,0xcf,0x81,0x71,0xe6,0x30,0x71}};
static volatile long objects = 0;
static volatile long locks = 0;
static int moduleMarker = 0;

class FileLensCommand final : public IExplorerCommand {
    volatile long refs = 1;
public:
    FileLensCommand() { InterlockedIncrement(&objects); }
    ~FileLensCommand() { InterlockedDecrement(&objects); }
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID riid, void** result) override {
        if (!result) return E_POINTER;
        *result = nullptr;
        if (riid == IID_IUnknown || riid == IID_IExplorerCommand) {
            *result = static_cast<IExplorerCommand*>(this); AddRef(); return S_OK;
        }
        return E_NOINTERFACE;
    }
    ULONG STDMETHODCALLTYPE AddRef() override { return InterlockedIncrement(&refs); }
    ULONG STDMETHODCALLTYPE Release() override {
        ULONG left = InterlockedDecrement(&refs); if (!left) delete this; return left;
    }
    HRESULT STDMETHODCALLTYPE GetTitle(IShellItemArray*, LPWSTR* title) override {
        return title ? SHStrDupW(L"使用 FileLens 预览", title) : E_POINTER;
    }
    HRESULT STDMETHODCALLTYPE GetIcon(IShellItemArray*, LPWSTR* icon) override {
        if (!icon) return E_POINTER;
        *icon = nullptr;
        HMODULE module = nullptr;
        if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                               reinterpret_cast<LPCWSTR>(&moduleMarker), &module))
            return HRESULT_FROM_WIN32(GetLastError());
        std::vector<wchar_t> location(32768);
        DWORD length = GetModuleFileNameW(module, location.data(), static_cast<DWORD>(location.size()));
        if (!length) return HRESULT_FROM_WIN32(GetLastError());
        if (length >= location.size()) return HRESULT_FROM_WIN32(ERROR_INSUFFICIENT_BUFFER);
        std::wstring resource(location.data(), length);
        resource += L",-101";
        return SHStrDupW(resource.c_str(), icon);
    }
    HRESULT STDMETHODCALLTYPE GetToolTip(IShellItemArray*, LPWSTR* tip) override {
        if (!tip) return E_POINTER; *tip = nullptr; return E_NOTIMPL;
    }
    HRESULT STDMETHODCALLTYPE GetCanonicalName(GUID* name) override {
        if (!name) return E_POINTER; *name = CLSID_FileLensCommand; return S_OK;
    }
    HRESULT STDMETHODCALLTYPE GetState(IShellItemArray* items, BOOL, EXPCMDSTATE* state) override {
        if (!state) return E_POINTER;
        DWORD count = 0;
        // The shell can query state before supplying selection; Invoke validates it again.
        if (!items) { *state = ECS_ENABLED; return S_OK; }
        HRESULT hr = items->GetCount(&count);
        if (FAILED(hr)) return hr;
        *state = count == 1 ? ECS_ENABLED : ECS_HIDDEN;
        return S_OK;
    }
    HRESULT STDMETHODCALLTYPE Invoke(IShellItemArray* items, IBindCtx*) override {
        if (!items) return E_INVALIDARG;
        DWORD count = 0;
        if (FAILED(items->GetCount(&count)) || count != 1) return E_INVALIDARG;
        IShellItem* item = nullptr;
        HRESULT hr = items->GetItemAt(0, &item);
        if (FAILED(hr)) return hr;
        PWSTR path = nullptr;
        hr = item->GetDisplayName(SIGDN_FILESYSPATH, &path);
        item->Release();
        if (FAILED(hr)) return hr;

#ifdef FILELENS_PACKAGED
        HMODULE module = nullptr;
        if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                                reinterpret_cast<LPCWSTR>(&moduleMarker), &module)) {
            CoTaskMemFree(path); return HRESULT_FROM_WIN32(GetLastError());
        }
        std::vector<wchar_t> location(32768);
        DWORD length = GetModuleFileNameW(module, location.data(), static_cast<DWORD>(location.size()));
        if (!length || length >= location.size()) {
            CoTaskMemFree(path); return HRESULT_FROM_WIN32(ERROR_INSUFFICIENT_BUFFER);
        }
        std::wstring executable(location.data(), length);
        size_t slash = executable.find_last_of(L"\\/");
        if (slash == std::wstring::npos) { CoTaskMemFree(path); return E_FAIL; }
        executable.resize(slash + 1);
        executable += L"FileLens.exe";
#else
        // Use the existing per-user installation's quoted executable, never a shell command.
        DWORD bytes = 0;
        const wchar_t* key = L"Software\\Classes\\*\\shell\\FileLensPreview\\command";
        LONG status = RegGetValueW(HKEY_CURRENT_USER, key, nullptr, RRF_RT_REG_SZ, nullptr, nullptr, &bytes);
        if (status != ERROR_SUCCESS || bytes < sizeof(wchar_t) || bytes > 65536) {
            CoTaskMemFree(path); return HRESULT_FROM_WIN32(status ? status : ERROR_INVALID_DATA);
        }
        std::vector<wchar_t> value(bytes / sizeof(wchar_t) + 1, L'\0');
        status = RegGetValueW(HKEY_CURRENT_USER, key, nullptr, RRF_RT_REG_SZ, nullptr, value.data(), &bytes);
        if (status != ERROR_SUCCESS) { CoTaskMemFree(path); return HRESULT_FROM_WIN32(status); }
        int argc = 0;
        LPWSTR* argv = CommandLineToArgvW(value.data(), &argc);
        if (!argv || argc < 1 || _wcsicmp(PathFindFileNameW(argv[0]), L"FileLens.exe") != 0) {
            if (argv) LocalFree(argv); CoTaskMemFree(path); return HRESULT_FROM_WIN32(ERROR_INVALID_DATA);
        }
        std::wstring executable(argv[0]);
        LocalFree(argv);
#endif
        std::wstring command = L"\"" + executable + L"\" \"" + path + L"\"";
        CoTaskMemFree(path);
        STARTUPINFOW startup = {}; startup.cb = sizeof(startup);
        PROCESS_INFORMATION process = {};
        std::vector<wchar_t> mutableCommand(command.begin(), command.end());
        mutableCommand.push_back(L'\0');
        if (!CreateProcessW(executable.c_str(), mutableCommand.data(), nullptr, nullptr, FALSE,
                            0, nullptr, nullptr, &startup, &process)) return HRESULT_FROM_WIN32(GetLastError());
        CloseHandle(process.hThread);
        CloseHandle(process.hProcess);
        return S_OK;
    }
    HRESULT STDMETHODCALLTYPE GetFlags(EXPCMDFLAGS* flags) override {
        if (!flags) return E_POINTER; *flags = ECF_DEFAULT; return S_OK;
    }
    HRESULT STDMETHODCALLTYPE EnumSubCommands(IEnumExplorerCommand** commands) override {
        if (!commands) return E_POINTER; *commands = nullptr; return E_NOTIMPL;
    }
};

class Factory final : public IClassFactory {
    volatile long refs = 1;
public:
    Factory() { InterlockedIncrement(&objects); }
    ~Factory() { InterlockedDecrement(&objects); }
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID riid, void** result) override {
        if (!result) return E_POINTER; *result = nullptr;
        if (riid == IID_IUnknown || riid == IID_IClassFactory) {
            *result = static_cast<IClassFactory*>(this); AddRef(); return S_OK;
        }
        return E_NOINTERFACE;
    }
    ULONG STDMETHODCALLTYPE AddRef() override { return InterlockedIncrement(&refs); }
    ULONG STDMETHODCALLTYPE Release() override { ULONG left = InterlockedDecrement(&refs); if (!left) delete this; return left; }
    HRESULT STDMETHODCALLTYPE CreateInstance(IUnknown* outer, REFIID riid, void** result) override {
        if (!result) return E_POINTER; *result = nullptr;
        if (outer) return CLASS_E_NOAGGREGATION;
        auto command = new(std::nothrow) FileLensCommand();
        if (!command) return E_OUTOFMEMORY;
        HRESULT hr = command->QueryInterface(riid, result);
        command->Release(); return hr;
    }
    HRESULT STDMETHODCALLTYPE LockServer(BOOL lock) override {
        if (lock) InterlockedIncrement(&locks); else InterlockedDecrement(&locks); return S_OK;
    }
};

STDAPI DllGetClassObject(REFCLSID clsid, REFIID riid, void** result) {
    if (!result) return E_POINTER; *result = nullptr;
    if (clsid != CLSID_FileLensCommand) return CLASS_E_CLASSNOTAVAILABLE;
    auto factory = new(std::nothrow) Factory();
    if (!factory) return E_OUTOFMEMORY;
    HRESULT hr = factory->QueryInterface(riid, result); factory->Release(); return hr;
}
STDAPI DllCanUnloadNow() {
    return objects == 0 && locks == 0 ? S_OK : S_FALSE;
}
