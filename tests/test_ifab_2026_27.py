import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core-sim"))
from ifab_rules_2026_27 import IFAB2026RulesEngine, IFABConstants

def run_all_tests():
    # 1. Law 13: Midfield free kick (44m) must have 0-man wall; 20m central must have 4-man wall
    assert IFAB2026RulesEngine.compute_free_kick_wall_size(6.0, 0.0, attacking_team=0) == 0
    assert IFAB2026RulesEngine.compute_free_kick_wall_size(30.0, 0.0, attacking_team=0) == 4
    assert IFAB2026RulesEngine.compute_free_kick_wall_size(28.0, 20.0, attacking_team=0) == 2

    # 2. Law 12: DOGSO outside box = Straight Red; inside box w/ attempt = Yellow; DOGSO advantage goal = No Card (2026/27)
    v1 = IFAB2026RulesEngine.evaluate_foul_law12(1, 32.0, 0.0, "RECKLESS", is_dogso=True, made_attempt_at_ball=False)
    assert v1.restart_type == "DIRECT_FREE_KICK" and v1.card == "RED"
    v2 = IFAB2026RulesEngine.evaluate_foul_law12(1, 38.0, 0.0, "CARELESS", is_dogso=True, made_attempt_at_ball=True)
    assert v2.restart_type == "PENALTY_KICK" and v2.card == "YELLOW"
    v3 = IFAB2026RulesEngine.evaluate_foul_law12(1, 32.0, 0.0, "RECKLESS", is_dogso=True, advantage_goal_scored=True)
    assert v3.restart_type == "GOAL" and v3.card == "NONE"

    # 3. Law 14 (2026/27 Circular 31): Accidental double-touch scored -> Retake; missed -> Indirect FK; both encroach -> Retake
    p1 = IFAB2026RulesEngine.evaluate_penalty_outcome_law14(goal_scored=True, accidental_double_touch=True)
    assert p1.restart_type == "RETAKE_PENALTY"
    p2 = IFAB2026RulesEngine.evaluate_penalty_outcome_law14(goal_scored=False, accidental_double_touch=True)
    assert p2.restart_type == "INDIRECT_FREE_KICK"
    p3 = IFAB2026RulesEngine.evaluate_penalty_outcome_law14(goal_scored=True, atk_encroached_impact=True, def_encroached_impact=True)
    assert p3.restart_type == "RETAKE_PENALTY"

    # 4. 2026/27 Countdown Protocols (Law 12.3 8s GK Hold -> Corner, Law 15 5s Throw-In -> Reversed, Law 16 5s Goal Kick -> Corner)
    assert IFAB2026RulesEngine.evaluate_restart_delay_2026("GK_HOLD", 8.5, team=1).restart_type == "CORNER_KICK"
    assert IFAB2026RulesEngine.evaluate_restart_delay_2026("THROW_IN", 5.2, team=0).awarded_to_team == 1
    assert IFAB2026RulesEngine.evaluate_restart_delay_2026("GOAL_KICK", 5.5, team=0).restart_type == "CORNER_KICK"

    # 5. 2026/27 Law 3 Time-Limited Substitution (10s -> 60s delay) & Concussion Sub Protocol
    s1 = IFAB2026RulesEngine.evaluate_substitution_protocol(0, 0, False, exit_duration_sec=12.0)
    assert s1["allowed"] and s1["substitute_entry_delay_sec"] == 60
    s2 = IFAB2026RulesEngine.evaluate_substitution_protocol(5, 3, False, exit_duration_sec=5.0, is_concussion_sub=True)
    assert s2["allowed"] and s2["grants_opponent_additional_sub"]

    # 6. 2026/27 Law 8.1 Kick-off Rules (pp. 97-98)
    k1 = IFAB2026RulesEngine.evaluate_kickoff_law8(kicking_team=0, event="DOUBLE_TOUCH", spot_x=4.0, spot_z=2.0)
    assert k1.restart_type == "INDIRECT_FREE_KICK" and k1.awarded_to_team == 1
    k2 = IFAB2026RulesEngine.evaluate_kickoff_law8(kicking_team=0, event="DIRECT_OWN_GOAL")
    assert k2.restart_type == "CORNER_KICK" and k2.awarded_to_team == 1
    k3 = IFAB2026RulesEngine.evaluate_kickoff_law8(kicking_team=0, event="DIRECT_GOAL_OPPONENT")
    assert k3.restart_type == "GOAL" and k3.awarded_to_team == 0
    k4 = IFAB2026RulesEngine.evaluate_kickoff_law8(kicking_team=1, event="ENCROACHMENT")
    assert k4.restart_type == "RETAKE_KICK_OFF" and k4.awarded_to_team == 1

    print("ALL IFAB 2026/27 BACKEND UNIT TESTS PASSED (100% VERIFIED)!")

if __name__ == "__main__":
    run_all_tests()