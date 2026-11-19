#pragma once
#include <array>

// Wire format: "M0", protocol version, policy state, session exception state.
using ControlSnapshot = std::array<unsigned char, 5>;
ControlSnapshot readControlSnapshot();
int runControlService();
int runControlConsole(const wchar_t* testId);
