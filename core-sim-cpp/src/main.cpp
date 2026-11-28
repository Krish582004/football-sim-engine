#include "../include/vectorpitch_core.hpp"
#include <cassert>
#include <iostream>

int main() {
    using namespace vectorpitch;

    // 1. Verify 240Hz Magnus Ball Physics
    BallState ball;
    ball.vel = {22.0f, 5.5f, 0.0f};
    ball.spinY = 32.0f; // Finesse curl
    for (int i = 0; i < 240; ++i) {
        SimulationCore::stepBall240Hz(ball);
    }
    assert(ball.pos.x > 15.0f && std::abs(ball.pos.z) > 0.2f);

    // 2. Verify IFAB Law 13 Wall Sizing (0-man in midfield, 4-man at 20m central)
    assert(SimulationCore::computeFreeKickWallSize(6.0f, 0.0f, 0) == 0);
    assert(SimulationCore::computeFreeKickWallSize(30.0f, 0.0f, 0) == 4);
    assert(SimulationCore::computeFreeKickWallSize(28.0f, 20.0f, 0) == 2);

    // 3. Verify FCIQ Context-Based Phase Switching
    assert(SimulationCore::evaluateTeamPhase(0, true, 25.0f) == FCIQPhase::FINAL_THIRD_ATTACK);
    assert(SimulationCore::evaluateTeamPhase(0, false, -20.0f) == FCIQPhase::COMPACT_LOW_BLOCK);

    std::cout << "VectorPitch 2027 C++20 Core Engine: 240Hz Physics, IFAB 2026/27 & FCIQ AI PASSED! "
              << "(1s Finesse Shot Pos: X=" << ball.pos.x << "m, Z=" << ball.pos.z << "m)\n";
    return 0;
}
