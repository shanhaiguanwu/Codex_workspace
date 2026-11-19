#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <initguid.h>
#include <fwpmu.h>
#include <iphlpapi.h>
#include <objbase.h>
#include <sddl.h>

#include <array>
#include <cwchar>
#include <initializer_list>
#include <iostream>
#include <string>
#include "control.h"

#pragma comment(lib, "fwpuclnt.lib")
#pragma comment(lib, "iphlpapi.lib")
#pragma comment(lib, "ole32.lib")
#pragma comment(lib, "advapi32.lib")
#pragma comment(lib, "ws2_32.lib")

namespace {
constexpr GUID key(unsigned char id)
{
    return {0x1cb3549d, 0xf624, 0x4427, {0xa2, 0xda, 0xa1, 0x32, 0xd5, 0x91, 0x60, id}};
}
constexpr auto providerKey = key(1);
constexpr auto sublayerKey = key(2);
constexpr auto recoveryKey = key(3);
constexpr UINT32 hardBlock = FWPM_FILTER_FLAG_CLEAR_ACTION_RIGHT;

enum Layer { packet, transport, connect, accept, icmpError, forward, layerCount };
const GUID* const layers[layerCount][2] = {
    {&FWPM_LAYER_OUTBOUND_IPPACKET_V4, &FWPM_LAYER_OUTBOUND_IPPACKET_V6},
    {&FWPM_LAYER_OUTBOUND_TRANSPORT_V4, &FWPM_LAYER_OUTBOUND_TRANSPORT_V6},
    {&FWPM_LAYER_ALE_AUTH_CONNECT_V4, &FWPM_LAYER_ALE_AUTH_CONNECT_V6},
    {&FWPM_LAYER_ALE_AUTH_RECV_ACCEPT_V4, &FWPM_LAYER_ALE_AUTH_RECV_ACCEPT_V6},
    {&FWPM_LAYER_OUTBOUND_ICMP_ERROR_V4, &FWPM_LAYER_OUTBOUND_ICMP_ERROR_V6},
    {&FWPM_LAYER_IPFORWARD_V4, &FWPM_LAYER_IPFORWARD_V6},
};

struct Block {
    GUID id;
    const GUID* layer;
    UINT32 flags;
};

auto basePolicy()
{
    std::array<Block, layerCount * 2 + 4> blocks{};
    size_t count = 0;
    for (const auto& pair : layers) {
        for (const auto* layer : pair) {
            blocks[count] = {key(static_cast<unsigned char>(10 + count)), layer,
                             FWPM_FILTER_FLAG_PERSISTENT | hardBlock};
            ++count;
        }
    }
    for (auto group : {packet, forward}) {
        for (const auto* layer : layers[group]) {
            blocks[count] = {key(static_cast<unsigned char>(10 + count)), layer,
                             FWPM_FILTER_FLAG_BOOTTIME | hardBlock};
            ++count;
        }
    }
    return blocks;
}

struct Failure { const wchar_t* operation; DWORD code; };

void check(DWORD code, const wchar_t* operation)
{
    if (code != ERROR_SUCCESS) throw Failure{operation, code};
}

struct Engine {
    HANDLE handle = nullptr;
    explicit Engine(bool dynamic)
    {
        FWPM_SESSION0 session{};
        session.flags = dynamic ? FWPM_SESSION_FLAG_DYNAMIC : 0;
        session.txnWaitTimeoutInMSec = 5000;
        check(FwpmEngineOpen0(nullptr, RPC_C_AUTHN_WINNT, nullptr, &session, &handle),
              L"open BFE");
    }
    ~Engine() { FwpmEngineClose0(handle); }
};

struct Transaction {
    HANDLE engine;
    bool active = true;
    explicit Transaction(HANDLE handle, UINT32 flags = 0) : engine(handle)
    {
        check(FwpmTransactionBegin0(engine, flags), L"begin WFP transaction");
    }
    void commit()
    {
        check(FwpmTransactionCommit0(engine), L"commit WFP transaction");
        active = false;
    }
    ~Transaction() { if (active) FwpmTransactionAbort0(engine); }
};

template <typename T>
struct WfpMemory {
    T* value = nullptr;
    ~WfpMemory()
    {
        void* memory = value;
        if (memory) FwpmFreeMemory0(&memory);
    }
};

bool present(DWORD code, HRESULT absent, const wchar_t* operation)
{
    if (code == static_cast<DWORD>(absent)) return false;
    check(code, operation);
    return true;
}

bool findSublayer(HANDLE engine, const GUID& id)
{
    WfpMemory<FWPM_SUBLAYER0> item;
    if (!present(FwpmSubLayerGetByKey0(engine, &id, &item.value), FWP_E_SUBLAYER_NOT_FOUND,
                 L"read sublayer")) return false;
    if (item.value->flags != FWPM_SUBLAYER_FLAG_PERSISTENT || item.value->weight != 0xffff ||
        (id == sublayerKey && (!item.value->providerKey || *item.value->providerKey != providerKey))) {
        throw Failure{L"unexpected M0 sublayer policy", ERROR_INVALID_DATA};
    }
    return true;
}

enum class State { unlocked, locked, incomplete, recoveryPending };

bool matchesBlock(const FWPM_FILTER0& filter, const Block& block)
{
    constexpr UINT32 flags = FWPM_FILTER_FLAG_BOOTTIME | FWPM_FILTER_FLAG_PERSISTENT | hardBlock;
    return filter.providerKey && *filter.providerKey == providerKey && filter.subLayerKey == sublayerKey &&
        filter.layerKey == *block.layer && filter.action.type == FWP_ACTION_BLOCK &&
        (filter.flags & flags) == block.flags && !filter.numFilterConditions &&
        filter.weight.type == FWP_UINT8 && !filter.weight.uint8 &&
        (!(block.flags & FWPM_FILTER_FLAG_PERSISTENT) || !(filter.flags & FWPM_FILTER_FLAG_DISABLED));
}

State readState(HANDLE engine)
{
    if (findSublayer(engine, recoveryKey)) return State::recoveryPending;
    WfpMemory<FWPM_PROVIDER0> provider;
    const bool ownsProvider = present(FwpmProviderGetByKey0(engine, &providerKey, &provider.value),
                                      FWP_E_PROVIDER_NOT_FOUND, L"read provider");
    const bool ownsSublayer = findSublayer(engine, sublayerKey);
    const auto blocks = basePolicy();
    size_t installed = 0;
    for (const auto& block : blocks) {
        WfpMemory<FWPM_FILTER0> item;
        if (!present(FwpmFilterGetByKey0(engine, &block.id, &item.value), FWP_E_FILTER_NOT_FOUND,
                     L"read block filter")) continue;
        if (!matchesBlock(*item.value, block)) return State::incomplete;
        ++installed;
    }
    if (!ownsProvider && !ownsSublayer && installed == 0) return State::unlocked;
    if (ownsProvider && !provider.value->serviceName &&
        provider.value->flags == FWPM_PROVIDER_FLAG_PERSISTENT &&
        ownsSublayer && installed == blocks.size()) return State::locked;
    return State::incomplete;
}

void event(const wchar_t* message)
{
    SYSTEMTIME now{};
    GetSystemTime(&now);
    wchar_t time[32]{};
    swprintf_s(time, L"%04u-%02u-%02uT%02u:%02u:%02u.%03uZ",
               now.wYear, now.wMonth, now.wDay, now.wHour, now.wMinute, now.wSecond, now.wMilliseconds);
    std::wcout << time << L" m0-wfp-1 " << message << std::endl;
}

void addSublayer(HANDLE engine, const GUID& id, const GUID* provider)
{
    FWPM_SUBLAYER0 item{};
    item.subLayerKey = id;
    item.providerKey = const_cast<GUID*>(provider);
    item.displayData.name = const_cast<wchar_t*>(provider ? L"vpstoClaude M0 policy" : L"vpstoClaude M0 recovery pending");
    item.flags = FWPM_SUBLAYER_FLAG_PERSISTENT;
    item.weight = 0xffff;
    check(FwpmSubLayerAdd0(engine, &item, nullptr), L"add sublayer");
}

void addFilter(HANDLE engine, const GUID& id, const GUID& layer, UINT32 flags,
               FWP_ACTION_TYPE action, std::initializer_list<FWPM_FILTER_CONDITION0> conditions)
{
    FWPM_FILTER0 filter{};
    filter.filterKey = id;
    filter.layerKey = layer;
    filter.subLayerKey = sublayerKey;
    filter.providerKey = const_cast<GUID*>(&providerKey);
    filter.displayData.name = const_cast<wchar_t*>(action == FWP_ACTION_BLOCK ?
        L"vpstoClaude M0 default deny" : L"vpstoClaude M0 session exception");
    filter.flags = flags;
    filter.action.type = action;
    filter.weight.type = FWP_UINT8;
    filter.weight.uint8 = action == FWP_ACTION_BLOCK ? 0 : 15;
    filter.numFilterConditions = static_cast<UINT32>(conditions.size());
    filter.filterCondition = const_cast<FWPM_FILTER_CONDITION0*>(conditions.begin());
    UINT64 filterId = 0;
    check(FwpmFilterAdd0(engine, &filter, nullptr, &filterId), L"add WFP filter");
    std::wcout << L"candidate_filter_id=" << filterId << L" rule=" << static_cast<unsigned>(id.Data4[7]) << std::endl;
}

void lock(HANDLE engine, bool repairMissing = false)
{
    Transaction transaction(engine);
    auto state = readState(engine);
    if (state == State::locked) return;
    if (state != State::unlocked && !(repairMissing && state == State::incomplete)) {
        throw Failure{L"existing policy requires local recovery", ERROR_INVALID_STATE};
    }
    WfpMemory<FWPM_PROVIDER0> existing;
    if (present(FwpmProviderGetByKey0(engine, &providerKey, &existing.value),
                FWP_E_PROVIDER_NOT_FOUND, L"read provider before repair")) {
        if (existing.value->flags != FWPM_PROVIDER_FLAG_PERSISTENT || existing.value->serviceName) {
            throw Failure{L"unexpected provider policy", ERROR_INVALID_DATA};
        }
    } else {
        FWPM_PROVIDER0 provider{};
        provider.providerKey = providerKey;
        provider.displayData.name = const_cast<wchar_t*>(L"vpstoClaude M0");
        provider.flags = FWPM_PROVIDER_FLAG_PERSISTENT;
        check(FwpmProviderAdd0(engine, &provider, nullptr), L"add provider");
    }
    if (!findSublayer(engine, sublayerKey)) addSublayer(engine, sublayerKey, &providerKey);
    for (const auto& block : basePolicy()) {
        WfpMemory<FWPM_FILTER0> item;
        if (present(FwpmFilterGetByKey0(engine, &block.id, &item.value),
                    FWP_E_FILTER_NOT_FOUND, L"read block before repair")) {
            if (!matchesBlock(*item.value, block)) throw Failure{L"conflicting policy", ERROR_INVALID_DATA};
            continue;
        }
        addFilter(engine, block.id, *block.layer, block.flags, FWP_ACTION_BLOCK, {});
    }
    transaction.commit();
}

bool stageRecovery(HANDLE engine)
{
    Transaction transaction(engine);
    auto state = readState(engine);
    if (state == State::unlocked) return false;
    if (state != State::recoveryPending) addSublayer(engine, recoveryKey, nullptr);
    transaction.commit();
    event(L"recovery-pending");
    return true;
}

void recover(HANDLE engine)
{
    if (!stageRecovery(engine)) return;
    Transaction transaction(engine);
    for (const auto& block : basePolicy()) {
        WfpMemory<FWPM_FILTER0> item;
        if (!present(FwpmFilterGetByKey0(engine, &block.id, &item.value),
                     FWP_E_FILTER_NOT_FOUND, L"read owned block before recovery")) continue;
        if (!item.value->providerKey || *item.value->providerKey != providerKey ||
            item.value->subLayerKey != sublayerKey) {
            throw Failure{L"unexpected ownership; recovery left this filter intact", ERROR_INVALID_DATA};
        }
        check(FwpmFilterDeleteByKey0(engine, &block.id), L"remove owned block");
    }
    // An active exception session keeps this sublayer in use and rolls back all deletions.
    present(FwpmSubLayerDeleteByKey0(engine, &sublayerKey), FWP_E_SUBLAYER_NOT_FOUND, L"remove policy sublayer");
    present(FwpmProviderDeleteByKey0(engine, &providerKey), FWP_E_PROVIDER_NOT_FOUND, L"remove provider");
    present(FwpmSubLayerDeleteByKey0(engine, &recoveryKey), FWP_E_SUBLAYER_NOT_FOUND, L"clear recovery marker");
    transaction.commit();
}

void requireLocalAdmin()
{
    BYTE sid[SECURITY_MAX_SID_SIZE]{};
    DWORD size = sizeof(sid);
    BOOL isAdmin = FALSE;
    DWORD session = 0;
    DWORD console = WTSGetActiveConsoleSessionId();
    DWORD mode = 0;
    if (!CreateWellKnownSid(WinBuiltinAdministratorsSid, nullptr, sid, &size) ||
        !CheckTokenMembership(nullptr, sid, &isAdmin) || !isAdmin ||
        !ProcessIdToSessionId(GetCurrentProcessId(), &session) || console == 0xffffffff ||
        session != console || !GetConsoleMode(GetStdHandle(STD_INPUT_HANDLE), &mode)) {
        throw Failure{L"requires an elevated terminal at the Windows local console", ERROR_ACCESS_DENIED};
    }
}

void requireSystem()
{
    HANDLE token = nullptr;
    if (!OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &token)) throw Failure{L"read process token", GetLastError()};
    alignas(TOKEN_USER) BYTE info[sizeof(TOKEN_USER) + SECURITY_MAX_SID_SIZE]{};
    DWORD bytes = 0;
    const bool isSystem = GetTokenInformation(token, TokenUser, info, sizeof(info), &bytes) &&
        IsWellKnownSid(reinterpret_cast<TOKEN_USER*>(info)->User.Sid, WinLocalSystemSid);
    CloseHandle(token);
    if (!isSystem) throw Failure{L"requires LocalSystem", ERROR_ACCESS_DENIED};
}

bool confirm(const wchar_t* phrase)
{
    std::wstring input;
    std::wcout << L"Type " << phrase << L" to confirm: " << std::flush;
    return std::getline(std::wcin, input) && input == phrase;
}

bool parsePort(const wchar_t* text, UINT16& port)
{
    unsigned value = 0;
    if (!*text) return false;
    for (; *text; ++text) {
        if (*text < L'0' || *text > L'9') return false;
        value = value * 10 + (*text - L'0');
        if (value > 65535) return false;
    }
    if (!value) return false;
    port = static_cast<UINT16>(value);
    return true;
}

DWORD parsePid(const wchar_t* text)
{
    DWORD value = 0;
    for (; *text; ++text) {
        if (*text < L'0' || *text > L'9' || value > (MAXDWORD - (*text - L'0')) / 10) return 0;
        value = value * 10 + (*text - L'0');
    }
    return value;
}

FWPM_FILTER_CONDITION0 condition(const GUID& field, FWP_DATA_TYPE type)
{
    FWPM_FILTER_CONDITION0 c{};
    c.fieldKey = field;
    c.matchType = FWP_MATCH_EQUAL;
    c.conditionValue.type = type;
    return c;
}

MIB_IF_ROW2 readTunnel(const GUID& guid)
{
    MIB_IF_ROW2 row{};
    check(ConvertInterfaceGuidToLuid(&guid, &row.InterfaceLuid), L"resolve tunnel GUID");
    check(GetIfEntry2(&row), L"read tunnel interface");
    if (row.InterfaceGuid != guid || row.InterfaceAndOperStatusFlags.HardwareInterface ||
        wcscmp(row.Alias, L"vpstom0") != 0) {
        throw Failure{L"expected the lab's Wintun adapter", ERROR_INVALID_PARAMETER};
    }
    return row;
}

void allow(HANDLE engine, wchar_t** args)
{
    auto remote = condition(FWPM_CONDITION_IP_REMOTE_ADDRESS, FWP_UINT32);
    IN_ADDR address{};
    UINT16 remotePort = 0;
    UINT16 sourcePort = 0;
    GUID guid{};
    const bool dual = wcscmp(args[5], L"dual") == 0;
    if (InetPtonW(AF_INET, args[1], &address) != 1 || !parsePort(args[2], remotePort) ||
        !parsePort(args[3], sourcePort) || FAILED(CLSIDFromString(args[4], &guid)) ||
        (!dual && wcscmp(args[5], L"ipv4") != 0)) {
        throw Failure{L"invalid endpoint, UDP ports, adapter GUID or address mode", ERROR_INVALID_PARAMETER};
    }
    remote.conditionValue.uint32 = ntohl(address.S_un.S_addr);
    const UINT32 firstOctet = remote.conditionValue.uint32 >> 24;
    if (!firstOctet || firstOctet == 127 || firstOctet >= 224) {
        throw Failure{L"endpoint must be unicast IPv4", ERROR_INVALID_PARAMETER};
    }
    auto tunnel = readTunnel(guid);
    struct Handle {
        HANDLE value;
        ~Handle() { if (value) CloseHandle(value); }
    } process{OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE, FALSE, parsePid(args[0]))};
    if (!process.value) throw Failure{L"open wireguard-go process", GetLastError()};
    wchar_t path[32768]{};
    DWORD pathLength = ARRAYSIZE(path);
    if (!QueryFullProcessImageNameW(process.value, 0, path, &pathLength)) {
        throw Failure{L"read wireguard-go image path", GetLastError()};
    }
    const auto* name = wcsrchr(path, L'\\');
    if (!name || _wcsicmp(name + 1, L"wireguard-go.exe") != 0) {
        throw Failure{L"expected the dedicated wireguard-go.exe process", ERROR_INVALID_PARAMETER};
    }
    Handle token{nullptr};
    if (!OpenProcessToken(process.value, TOKEN_QUERY, &token.value)) {
        throw Failure{L"open wireguard-go process token", GetLastError()};
    }
    alignas(TOKEN_USER) BYTE tokenInfo[sizeof(TOKEN_USER) + SECURITY_MAX_SID_SIZE]{};
    DWORD tokenSize = 0;
    if (!GetTokenInformation(token.value, TokenUser, tokenInfo, sizeof(tokenInfo), &tokenSize)) {
        throw Failure{L"read wireguard-go process user", GetLastError()};
    }
    if (!IsWellKnownSid(reinterpret_cast<TOKEN_USER*>(tokenInfo)->User.Sid, WinLocalSystemSid)) {
        throw Failure{L"wireguard-go must be running as LocalSystem", ERROR_ACCESS_DENIED};
    }
    WfpMemory<FWP_BYTE_BLOB> appId;
    check(FwpmGetAppIdFromFileName0(path, &appId.value), L"resolve wireguard-go binary identity");
    struct LocalDescriptor {
        PSECURITY_DESCRIPTOR value = nullptr;
        ~LocalDescriptor() { if (value) LocalFree(value); }
    } descriptor;
    if (!ConvertStringSecurityDescriptorToSecurityDescriptorW(
            L"D:(A;;0x1;;;SY)", SDDL_REVISION_1, &descriptor.value, nullptr)) {
        throw Failure{L"build LocalSystem match", GetLastError()};
    }
    FWP_BYTE_BLOB userBlob{GetSecurityDescriptorLength(descriptor.value),
                           static_cast<UINT8*>(descriptor.value)};
    auto user = condition(FWPM_CONDITION_ALE_USER_ID, FWP_SECURITY_DESCRIPTOR_TYPE);
    user.conditionValue.sd = &userBlob;
    auto app = condition(FWPM_CONDITION_ALE_APP_ID, FWP_BYTE_BLOB_TYPE);
    app.conditionValue.byteBlob = appId.value;
    auto protocol = condition(FWPM_CONDITION_IP_PROTOCOL, FWP_UINT8);
    protocol.conditionValue.uint8 = IPPROTO_UDP;
    auto port = condition(FWPM_CONDITION_IP_REMOTE_PORT, FWP_UINT16);
    port.conditionValue.uint16 = remotePort;
    auto localPort = condition(FWPM_CONDITION_IP_LOCAL_PORT, FWP_UINT16);
    localPort.conditionValue.uint16 = sourcePort;

    auto localInterface = condition(FWPM_CONDITION_IP_LOCAL_INTERFACE, FWP_UINT64);
    localInterface.conditionValue.uint64 = &tunnel.InterfaceLuid.Value;
    auto interfaceIndex = condition(FWPM_CONDITION_INTERFACE_INDEX, FWP_UINT32);
    interfaceIndex.conditionValue.uint32 = tunnel.InterfaceIndex;
    auto nextHop = localInterface;
    nextHop.fieldKey = FWPM_CONDITION_IP_NEXTHOP_INTERFACE;
    auto arrival = localInterface;
    arrival.fieldKey = FWPM_CONDITION_IP_ARRIVAL_INTERFACE;
    auto loopback = condition(FWPM_CONDITION_FLAGS, FWP_UINT32);
    loopback.matchType = FWP_MATCH_FLAGS_ALL_SET;
    loopback.conditionValue.uint32 = FWP_CONDITION_FLAG_IS_LOOPBACK;

    Transaction transaction(engine);
    if (readState(engine) != State::locked) {
        throw Failure{L"runtime exceptions require a complete locked base policy", ERROR_INVALID_STATE};
    }
    // ALE identifies the socket owner. Packet and transport rules limit the remaining physical tuple.
    addFilter(engine, key(50), *layers[packet][0], 0, FWP_ACTION_PERMIT, {remote});
    addFilter(engine, key(51), *layers[transport][0], 0, FWP_ACTION_PERMIT,
              {remote, protocol, port, localPort});
    for (auto layer : {connect, accept}) {
        addFilter(engine, key(static_cast<unsigned char>(52 + layer - connect)),
                  *layers[layer][0], 0, FWP_ACTION_PERMIT, {remote, protocol, port, localPort, app, user});
    }
    for (int family = 0; family < 2; ++family) {
        for (auto layer : {packet, transport, connect, accept, icmpError}) {
            const auto id = static_cast<unsigned char>(60 + family * 16 + layer);
            addFilter(engine, key(id), *layers[layer][family], 0, FWP_ACTION_PERMIT, {loopback});
            if (family == 1 && !dual) continue;
            switch (layer) {
            case packet:
            case transport:
            case icmpError:
                addFilter(engine, key(id + 8), *layers[layer][family], 0, FWP_ACTION_PERMIT,
                          {localInterface, interfaceIndex});
                break;
            case connect:
                addFilter(engine, key(id + 8), *layers[layer][family], 0, FWP_ACTION_PERMIT, {nextHop});
                break;
            case accept:
                addFilter(engine, key(id + 8), *layers[layer][family], 0, FWP_ACTION_PERMIT, {arrival});
                break;
            default:
                throw Failure{L"unexpected tunnel layer", ERROR_INVALID_DATA};
            }
        }
    }
    transaction.commit();
    event(L"exceptions-active; tunnel and exit unverified; Ctrl+C closes this session");
    DWORD wait = 0;
    while ((wait = WaitForSingleObject(process.value, 500)) == WAIT_TIMEOUT) {
        const auto current = readTunnel(guid);
        if (current.InterfaceLuid.Value != tunnel.InterfaceLuid.Value ||
            current.InterfaceIndex != tunnel.InterfaceIndex) {
            throw Failure{L"tunnel adapter changed; session exceptions removed", ERROR_INVALID_STATE};
        }
    }
    if (wait != WAIT_OBJECT_0) throw Failure{L"wait for wireguard-go process", GetLastError()};
}

State snapshot(HANDLE engine)
{
    Transaction transaction(engine, FWPM_TXN_READ_ONLY);
    return readState(engine);
}

int status(HANDLE engine)
{
    switch (snapshot(engine)) {
    case State::locked: event(L"base-policy-present; enforcement and exit unverified"); return 0;
    case State::unlocked: event(L"M0-policy-absent"); return 0;
    case State::incomplete: event(L"policy-incomplete"); return 2;
    case State::recoveryPending: event(L"recovery-pending"); return 2;
    }
    return 2;
}

int selfTest()
{
    const auto policy = basePolicy();
    if (policy.size() != 16) return 2;
    for (size_t i = 0; i < policy.size(); ++i) {
        const auto& rule = policy[i];
        if (rule.id != key(static_cast<unsigned char>(10 + i)) ||
            rule.layer != (i < 12 ? layers[i / 2][i % 2] : layers[i < 14 ? packet : forward][i % 2]) ||
            rule.flags != ((i < 12 ? FWPM_FILTER_FLAG_PERSISTENT : FWPM_FILTER_FLAG_BOOTTIME) | hardBlock)) {
            return 2;
        }
    }
    UINT16 port = 0;
    if (!parsePort(L"65535", port) || port != 65535 || parsePort(L"65536", port) ||
        parsePort(L"0", port) || parsePort(L"+1", port) || parsePort(L"1 ", port) ||
        parsePid(L"4294967295") != MAXDWORD || parsePid(L"4294967296") != 0 ||
        parsePid(L"12x") != 0) return 2;
    event(L"self-test-ok");
    return 0;
}
} // namespace

ControlSnapshot readControlSnapshot()
{
    ControlSnapshot result{'M', '0', 1, 0, 0};
    try {
        Engine engine(false);
        Transaction transaction(engine.handle, FWPM_TXN_READ_ONLY);
        unsigned char policy = 0;
        switch (readState(engine.handle)) {
        case State::unlocked: policy = 1; break;
        case State::locked: policy = 2; break;
        case State::incomplete: policy = 3; break;
        case State::recoveryPending: policy = 4; break;
        }
        const auto marker = key(50);
        WfpMemory<FWPM_FILTER0> item;
        const bool active = present(FwpmFilterGetByKey0(engine.handle, &marker, &item.value),
                                    FWP_E_FILTER_NOT_FOUND, L"read session exception");
        result[3] = policy;
        result[4] = active ? 2 : 1;
    } catch (const Failure&) {
        // Access failure leaves both facts unknown rather than reusing a previous reading.
    }
    return result;
}

int wmain(int argc, wchar_t** argv)
{
    const std::wstring command = argc > 1 ? argv[1] : L"";
    try {
        if (argc == 2 && command == L"client-state") {
            requireSystem();
            const auto state = readControlSnapshot();
            std::cout << static_cast<int>(state[3]) << ' ' << static_cast<int>(state[4]) << '\n';
            return state[3] ? 0 : 2;
        }
        if (argc == 2 && (command == L"client-lock" || command == L"client-recover")) {
            requireSystem();
            Engine engine(false);
            if (command == L"client-lock") {
                lock(engine.handle, true);
                return snapshot(engine.handle) == State::locked ? 0 : 2;
            }
            recover(engine.handle);
            return snapshot(engine.handle) == State::unlocked ? 0 : 2;
        }
        if (argc == 8 && command == L"client-allow") {
            requireSystem();
            Engine engine(true);
            allow(engine.handle, argv + 2);
            return 0;
        }
        if (argc == 2 && command == L"service") return runControlService();
        if (argc == 3 && command == L"status-console") return runControlConsole(argv[2]);
        if (argc == 2 && command == L"self-test") return selfTest();
        if (argc == 2 && command == L"status") {
            Engine engine(false);
            return status(engine.handle);
        }
        if (argc == 2 && command == L"recovery-check") {
            requireLocalAdmin();
            Engine engine(false);
            event(L"local-admin-recovery-entry-ready");
            return status(engine.handle);
        }
        if (argc == 2 && (command == L"lock" || command == L"recover" || command == L"recover-stage")) {
            requireLocalAdmin();
            Engine engine(false);
            event(command == L"lock" ? L"lock requested; network will be cut, including remote access"
                                      : L"recovery requested; direct traffic may resume");
            if (!confirm(command == L"lock" ? L"LOCK M0" : L"RECOVER M0")) return 1;
            if (command == L"lock") {
                lock(engine.handle);
                if (snapshot(engine.handle) != State::locked) return status(engine.handle) | 2;
                event(L"lock-confirmed-by-rule-readback; packet capture required");
                return 0;
            }
            if (command == L"recover-stage") return stageRecovery(engine.handle) ? 0 : status(engine.handle);
            recover(engine.handle);
            return snapshot(engine.handle) == State::unlocked ? status(engine.handle) : 2;
        }
        if (argc == 8 && command == L"allow") {
            requireLocalAdmin();
            Engine engine(true);
            allow(engine.handle, argv + 2);
            event(L"transport-exited; closing session exceptions");
            return 0;
        }
        std::wcerr << L"Usage: m0-lock status|self-test|recovery-check|lock|recover|recover-stage\n"
                   << L"       m0-lock allow <wireguard-go-PID> <VPS-IPv4> <remote-port>"
                   << L" <local-port> <{adapter-GUID}> <ipv4|dual>\n";
        return 1;
    } catch (const Failure& failure) {
        event(command == L"status" ? L"policy-unknown" : L"operation-failed; use status to read current policy");
        std::wcerr << failure.operation << L": 0x" << std::hex << failure.code << L'\n';
        return 2;
    }
}
