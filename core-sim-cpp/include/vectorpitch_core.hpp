#pragma once
#include <cmath>
#include <cstdint>
#include <string>
#include <vector>

namespace vectorpitch {

// Official IFAB Laws of the Game 2026/27 Constants
struct IFAB2026Constants {
    static constexpr float PITCH_LENGTH_M = 105.0f;
    static constexpr float PITCH_WIDTH_M = 68.0f;
    static constexpr float GOAL_WIDTH_M = 7.32f;
    static constexpr float GOAL_HEIGHT_M = 2.44f;
    static constexpr float REQUIRED_DIST_M = 9.15f;
    static constexpr float WALL_ATTACKER_CLEARANCE_M = 1.0f;
    static constexpr float BALL_RADIUS_M = 0.11f;
    static constexpr float GK_HOLD_LIMIT_SEC = 8.0f;
    static constexpr float RESTART_COUNTDOWN_SEC = 5.0f;
    static constexpr float SUB_EXIT_LIMIT_SEC = 10.0f;
};

// FCIQ Context-Based Phase of Play
enum class FCIQPhase : uint8_t {
    BUILD_UP = 0,
    FINAL_THIRD_ATTACK = 1,
    TRANSITION_ATTACK = 2,
    HIGH_PRESS = 3,
    COMPACT_LOW_BLOCK = 4
};

struct Vec3 {
    float x = 0.0f, y = 0.0f, z = 0.0f;
};

struct BallState {
    Vec3 pos{0.0f, 0.11f, 0.0f};
    Vec3 vel{0.0f, 0.0f, 0.0f};
    float spinY = 0.0f; // rad/s for Magnus curve
};

struct PlayerState {
    uint8_t id = 0;
    uint8_t team = 0; // 0 = Home, 1 = Away
    Vec3 pos{0.0f, 0.0f, 0.0f};
    Vec3 vel{0.0f, 0.0f, 0.0f};
    float pace = 8.0f;
    float stamina = 100.0f;
    bool hasPossession = false;
    bool sentOff = false;
};

class SimulationCore {
public:
    static void stepBall240Hz(BallState& b, float dt = 1.0f / 240.0f) {
        constexpr float g = 9.81f;
        constexpr float drag = 0.24f;
        constexpr float magnusK = 0.0018f;

        float speed = std::sqrt(b.vel.x * b.vel.x + b.vel.y * b.vel.y + b.vel.z * b.vel.z);
        if (speed > 0.01f) {
            float dragF = drag * speed;
            b.vel.x -= (b.vel.x / speed) * dragF * dt;
            b.vel.z -= (b.vel.z / speed) * dragF * dt;
            // Magnus lateral swerve
            b.vel.x += (-b.vel.z * b.spinY * magnusK) * dt;
            b.vel.z += (b.vel.x * b.spinY * magnusK) * dt;
        }
        b.vel.y -= g * dt;
        b.pos.x += b.vel.x * dt;
        b.pos.y += b.vel.y * dt;
        b.pos.z += b.vel.z * dt;

        if (b.pos.y < IFAB2026Constants::BALL_RADIUS_M) {
            b.pos.y = IFAB2026Constants::BALL_RADIUS_M;
            b.vel.y = std::abs(b.vel.y) > 0.4f ? -b.vel.y * 0.58f : 0.0f;
            b.vel.x *= 0.992f;
            b.vel.z *= 0.992f;
            b.spinY *= 0.97f;
        }
    }

    // IFAB Law 13 Distance-Based Free Kick Wall Sizing
    static int computeFreeKickWallSize(float fkX, float fkZ, uint8_t attackingTeam) {
        float goalX = (attackingTeam == 0) ? 50.0f : -50.0f;
        float dist = std::hypot(goalX - fkX, -fkZ);
        if (dist > 32.0f) return 0; // No wall in midfield / center circle
        bool isWide = std::abs(fkZ) > 16.0f;
        if (dist <= 22.0f && !isWide) return 4;
        return isWide ? 2 : 3;
    }

    // FCIQ Context-Based Phase Evaluator
    static FCIQPhase evaluateTeamPhase(uint8_t team, bool teamHasBall, float ballX) {
        float attackingX = (team == 0) ? ballX : -ballX;
        if (teamHasBall) {
            return (attackingX > 18.0f) ? FCIQPhase::FINAL_THIRD_ATTACK : FCIQPhase::BUILD_UP;
        }
        return (attackingX > 10.0f) ? FCIQPhase::HIGH_PRESS : FCIQPhase::COMPACT_LOW_BLOCK;
    }
};

} // namespace vectorpitch
