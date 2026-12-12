#include "desktop_bridge.h"
#include <flutter/standard_method_codec.h>
#include <shlobj.h>
#include <shobjidl.h>
#include <wincrypt.h>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <stdexcept>

namespace {
using Value = flutter::EncodableValue;
using Map = flutter::EncodableMap;
std::filesystem::path SessionPath() {
  PWSTR raw = nullptr;
  if (FAILED(SHGetKnownFolderPath(FOLDERID_LocalAppData, 0, nullptr, &raw)))
    throw std::runtime_error("Cannot locate application data");
  std::filesystem::path dir(raw);
  CoTaskMemFree(raw);
  dir /= L"Qingying";
  std::filesystem::create_directories(dir);
  return dir / L"session.bin";
}
std::string ReadSession() {
  auto path = SessionPath();
  if (!std::filesystem::exists(path)) return {};
  std::ifstream stream(path, std::ios::binary);
  std::vector<BYTE> bytes((std::istreambuf_iterator<char>(stream)), {});
  if (bytes.empty()) return {};
  DATA_BLOB in = {static_cast<DWORD>(bytes.size()), bytes.data()}, out = {};
  if (!CryptUnprotectData(&in, nullptr, nullptr, nullptr, nullptr, CRYPTPROTECT_UI_FORBIDDEN, &out))
    throw std::runtime_error("Cannot decrypt saved session");
  std::string value(reinterpret_cast<char*>(out.pbData), out.cbData);
  SecureZeroMemory(out.pbData, out.cbData);
  LocalFree(out.pbData);
  return value;
}
void SaveSession(const std::string& value) {
  DATA_BLOB in = {static_cast<DWORD>(value.size()), reinterpret_cast<BYTE*>(const_cast<char*>(value.data()))}, out = {};
  if (!CryptProtectData(&in, L"Qingying session", nullptr, nullptr, nullptr, CRYPTPROTECT_UI_FORBIDDEN, &out))
    throw std::runtime_error("Cannot protect session");
  const auto path = SessionPath();
  const auto temporary = path.wstring() + L".tmp";
  std::ofstream stream(temporary, std::ios::binary | std::ios::trunc);
  stream.write(reinterpret_cast<char*>(out.pbData), out.cbData);
  LocalFree(out.pbData);
  stream.close();
  if (!stream || !MoveFileExW(temporary.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH))
    throw std::runtime_error("Cannot save protected session");
}
}

void DesktopBridge::RestoreWindow() {
  SetWindowLongPtr(window_, GWL_STYLE, style_);
  SetWindowPos(window_, HWND_NOTOPMOST, 0, 0, 0, 0,
    SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED);
  SetWindowPlacement(window_, &saved_);
  fullscreen_ = false;
  pip_ = false;
}

DesktopBridge::DesktopBridge(flutter::BinaryMessenger* messenger, HWND window) : window_(window) {
  channel_ = std::make_unique<flutter::MethodChannel<Value>>(messenger,
    "app.qingying/platform", &flutter::StandardMethodCodec::GetInstance());
  channel_->SetMethodCallHandler([this](const auto& call, auto result) {
    try {
      const auto& method = call.method_name();
      const auto* args = call.arguments() ? std::get_if<Map>(call.arguments()) : nullptr;
      if (method == "sessionRead") {
        const auto value = ReadSession();
        if (value.empty()) result->Success(); else result->Success(Value(value));
      } else if (method == "sessionSave") {
        SaveSession(std::get<std::string>(args->at(Value("value"))));
        result->Success();
      } else if (method == "sessionClear") {
        std::filesystem::remove(SessionPath());
        result->Success();
      } else if (method == "pickVideo") {
        IFileOpenDialog* dialog = nullptr;
        if (FAILED(CoCreateInstance(CLSID_FileOpenDialog, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&dialog)))) {
          result->Error("file_picker", "Cannot open file dialog"); return;
        }
        const COMDLG_FILTERSPEC filters[] = {{L"Video", L"*.mp4;*.mkv;*.avi;*.mov;*.webm;*.m3u8;*.ts;*.flv;*.m4v"}, {L"All files", L"*.*"}};
        dialog->SetFileTypes(2, filters);
        dialog->SetOptions(FOS_FILEMUSTEXIST | FOS_PATHMUSTEXIST | FOS_FORCEFILESYSTEM);
        std::string selected;
        if (SUCCEEDED(dialog->Show(window_))) {
          IShellItem* item = nullptr;
          if (SUCCEEDED(dialog->GetResult(&item))) {
            PWSTR raw = nullptr;
            if (SUCCEEDED(item->GetDisplayName(SIGDN_FILESYSPATH, &raw))) {
              selected = std::filesystem::path(raw).u8string();
              CoTaskMemFree(raw);
            }
            item->Release();
          }
        }
        dialog->Release();
        if (selected.empty()) result->Success(); else result->Success(Value(selected));
      } else if (method == "fullscreen") {
        const bool enabled = std::get<bool>(args->at(Value("value")));
        if (enabled && !fullscreen_) {
          if (pip_) RestoreWindow();
          GetWindowPlacement(window_, &saved_);
          style_ = GetWindowLongPtr(window_, GWL_STYLE);
          MONITORINFO info = {sizeof(MONITORINFO)};
          GetMonitorInfo(MonitorFromWindow(window_, MONITOR_DEFAULTTONEAREST), &info);
          SetWindowLongPtr(window_, GWL_STYLE, style_ & ~WS_OVERLAPPEDWINDOW);
          SetWindowPos(window_, HWND_TOP, info.rcMonitor.left, info.rcMonitor.top,
            info.rcMonitor.right - info.rcMonitor.left, info.rcMonitor.bottom - info.rcMonitor.top,
            SWP_FRAMECHANGED | SWP_SHOWWINDOW);
          fullscreen_ = true;
        } else if (!enabled && fullscreen_) RestoreWindow();
        result->Success();
      } else if (method == "pip") {
        if (fullscreen_ || pip_) RestoreWindow();
        GetWindowPlacement(window_, &saved_);
        style_ = GetWindowLongPtr(window_, GWL_STYLE);
        SetWindowPos(window_, HWND_TOPMOST, 0, 0, 520, 340, SWP_NOMOVE | SWP_SHOWWINDOW);
        pip_ = true;
        result->Success();
      } else if (method == "pipExit") {
        if (pip_) RestoreWindow();
        result->Success();
      } else if (method == "isEmulator") {
        result->Success(Value(false));
      } else if (method == "brightnessReset") {
        result->Success();
      } else {
        result->Error("unsupported", "This control is not available on Windows");
      }
    } catch (const std::exception&) {
      result->Error("desktop_error", "The Windows operation could not be completed");
    }
  });
}
