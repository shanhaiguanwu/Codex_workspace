#pragma once
#include <flutter/method_channel.h>
#include <flutter/encodable_value.h>
#include <windows.h>
#include <memory>

class DesktopBridge {
 public:
  DesktopBridge(flutter::BinaryMessenger* messenger, HWND window);
 private:
  HWND window_;
  std::unique_ptr<flutter::MethodChannel<flutter::EncodableValue>> channel_;
  WINDOWPLACEMENT saved_ = {sizeof(WINDOWPLACEMENT)};
  LONG_PTR style_ = 0;
  bool fullscreen_ = false;
  bool pip_ = false;
  void RestoreWindow();
};
