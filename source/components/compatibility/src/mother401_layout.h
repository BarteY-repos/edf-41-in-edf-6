#pragma once
// Pure, donor-free hex-grid geometry and action_list decoder for EDF4.1 UfoMother401.
// Matches EDF41.exe layout controller (0x25eba0 / 0x25f370 / 0x260270 / 0x260e10).
#include <cstdint>

namespace crew::mother401_layout {
inline constexpr float kHexWidth = 172.5f;
inline constexpr float kHexHalf = 86.25f;
inline constexpr float kHexRow = 150.0f;
inline constexpr float kVanishPerMeter = 0.003f;

enum class ActionKind : int {
    Layout = 0,
    FlyIn = 1,
    PlaceAll = 2,
    VanishAll = 3,
    Spin = 4,
    AttackOn = 5,
    AttackOff = 6,
    CoreFlyAway = 7,
    Unknown = -1,
};

inline constexpr ActionKind decodeAction(int raw) noexcept {
    if (raw >= 0 && raw <= 7) return static_cast<ActionKind>(raw);
    return ActionKind::Unknown;
}

inline constexpr void hexCellLocal(int row, int col, int rows, int cols, float out[3]) noexcept {
    const float ox = static_cast<float>(cols) * kHexWidth * 0.5f;
    const float oz = static_cast<float>(rows) * kHexRow * 0.5f;
    out[0] = static_cast<float>(col) * kHexWidth + ((row & 1) ? kHexHalf : 0.0f) - ox;
    out[1] = 0.0f;
    out[2] = static_cast<float>(row) * kHexRow - oz;
}

inline constexpr float vanishDelay(float distMeters) noexcept {
    return distMeters * kVanishPerMeter;
}

inline constexpr int flyInDelay(int randFrames, float distXZ, float leastXZ, float a) noexcept {
    return randFrames + static_cast<int>((distXZ - leastXZ) * a);
}

inline constexpr bool shouldKeepOldPanel(bool hasOld, bool keep, bool killed, bool vanishing, float hp) noexcept {
    return hasOld && keep && !killed && !vanishing && hp > 0.0f;
}
} // namespace crew::mother401_layout
