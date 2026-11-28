"""
VectorPitch 2027 — Authoritative IFAB Laws of the Game 2026/27 Backend Rules Engine
Implements Laws 1–17, Time-Limited Substitution Protocol (10s / 1m), Off-Field Treatment Protocol (1m),
Throw-In & Goal-Kick 5-Second Countdown Protocol, Concussion Substitution Protocol,
'Only the Captain' Protocol, Law 12.3 Goalkeeper 8-Second Rule, Law 14 Complete Penalty Matrix
(including Circular No. 31 Accidental Double-Touch), and Expanded 5-Category VAR Protocol.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
import math


# ---------------------------------------------------------------------------
# LAW 1 & LAW 2: OFFICIAL FIFA / IFAB 2026/27 PITCH & BALL CONSTANTS
# ---------------------------------------------------------------------------
class IFABConstants:
    PITCH_LENGTH_M: float = 105.0          # Law 1.4 International: 100–110m
    PITCH_WIDTH_M: float = 68.0            # Law 1.4 International: 64–75m
    HALF_LENGTH_M: float = 52.5            # Coordinate frame: [-50, +50] playable or [-52.5, +52.5]
    GOAL_WIDTH_M: float = 7.32             # Law 1.10: 7.32m (8 yds)
    GOAL_HEIGHT_M: float = 2.44            # Law 1.10: 2.44m (8 ft)
    PENALTY_AREA_DEPTH_M: float = 16.5     # Law 1.6: 16.5m (18 yds)
    PENALTY_AREA_HALF_WIDTH_M: float = 20.16
    GOAL_AREA_DEPTH_M: float = 5.5         # Law 1.5: 5.5m (6 yds)
    GOAL_AREA_HALF_WIDTH_M: float = 9.16
    PENALTY_MARK_DIST_M: float = 11.0      # Law 1.6: 11m (12 yds)
    REQUIRED_DIST_M: float = 9.15          # Law 1.2 / Law 13 / Law 14 / Law 17: 9.15m (10 yds)
    CORNER_ARC_RADIUS_M: float = 1.0       # Law 1.7: 1m (1 yd)
    WALL_ATTACKER_CLEARANCE_M: float = 1.0 # Law 13.2: 1m from 3+ defender wall
    THROW_IN_CLEARANCE_M: float = 2.0      # Law 15.1: 2m (2 yds)
    DROPPED_BALL_CLEARANCE_M: float = 4.0  # Law 8.2: 4m (4.5 yds)
    CAPTAIN_ONLY_ZONE_M: float = 4.0       # Only the Captain Guidelines: 4m
    BALL_RADIUS_M: float = 0.11            # Law 2.1: 68–70cm circumference (~0.11m radius)
    BALL_MASS_KG: float = 0.43             # Law 2.1: 410–450g
    MIN_PLAYERS_PER_TEAM: int = 7          # Law 3.1: Minimum 7 players to start/continue
    MAX_SUBS_OFFICIAL: int = 5             # Law 3.2: 5 subs in 3 windows (+ Half-Time)
    MAX_SUB_WINDOWS: int = 3
    SUB_EXIT_LIMIT_SEC: float = 10.0       # 2026/27 Time-Limited Substitution Protocol
    OFF_FIELD_PENALTY_SEC: float = 60.0    # 2026/27 1-Minute Off-Field Treatment / Late Sub
    GK_HOLD_LIMIT_SEC: float = 8.0         # Law 12.3: >8s GK control -> Corner Kick
    RESTART_DELAY_COUNTDOWN_SEC: float = 5.0  # 2026/27 Laws 15 & 16 5s Countdown


@dataclass
class RefereeVerdict:
    law_reference: str
    restart_type: str          # DIRECT_FREE_KICK, INDIRECT_FREE_KICK, PENALTY_KICK, CORNER_KICK, GOAL_KICK, THROW_IN, DROPPED_BALL, RETAKE_PENALTY, GOAL, PLAY_ON
    awarded_to_team: int       # 0 = Home, 1 = Away
    card: str = "NONE"         # NONE, YELLOW, SECOND_YELLOW_RED, RED, WARNING
    spot_x: float = 0.0
    spot_z: float = 0.0
    wall_size: int = 0
    var_reviewable: bool = False
    var_category: Optional[str] = None
    explanation: str = ""


class IFAB2026RulesEngine:
    """Authoritative backend evaluator for IFAB Laws of the Game 2026/27."""

    VAR_REVIEWABLE_CATEGORIES = (
        "GOAL_NO_GOAL",
        "PENALTY_NO_PENALTY",
        "RED_CARD_OR_WRONG_SECOND_YELLOW",
        "MISTAKEN_IDENTITY_EITHER_TEAM",
        "INCORRECTLY_AWARDED_CORNER_KICK",
    )

    @staticmethod
    def is_inside_penalty_area(x: float, z: float, defending_team: int, half_len: float = 50.0) -> bool:
        box_line_x = half_len - IFABConstants.PENALTY_AREA_DEPTH_M
        if defending_team == 1:
            return x >= box_line_x and abs(z) <= IFABConstants.PENALTY_AREA_HALF_WIDTH_M
        return x <= -box_line_x and abs(z) <= IFABConstants.PENALTY_AREA_HALF_WIDTH_M

    @staticmethod
    def compute_free_kick_wall_size(fk_x: float, fk_z: float, attacking_team: int, half_len: float = 50.0) -> int:
        """IFAB Law 13 & tactical wall sizing: 0-man wall beyond 32m (midfield/center circle)."""
        goal_x = half_len if attacking_team == 0 else -half_len
        dist_to_goal = math.hypot(goal_x - fk_x, 0.0 - fk_z)
        if dist_to_goal > 32.0:
            return 0
        is_wide = abs(fk_z) > 16.0
        if dist_to_goal <= 22.0 and not is_wide:
            return 4
        return 2 if is_wide else 3

    @classmethod
    def evaluate_foul_law12(
        cls,
        fouler_team: int,
        victim_x: float,
        victim_z: float,
        severity: str,               # CARELESS, RECKLESS, EXCESSIVE_FORCE
        is_dogso: bool = False,
        is_spa: bool = False,
        made_attempt_at_ball: bool = True,
        advantage_goal_scored: bool = False,
        is_deliberate_handball: bool = False,
    ) -> RefereeVerdict:
        """Evaluates Law 12 fouls, DOGSO Double-Jeopardy, and 2026/27 DOGSO Advantage-Goal rule (p. 120, 180)."""
        victim_team = 1 - fouler_team
        in_box = cls.is_inside_penalty_area(victim_x, victim_z, defending_team=fouler_team)
        restart = "PENALTY_KICK" if in_box else "DIRECT_FREE_KICK"
        card = "NONE"
        reason = "Law 12.1 Careless foul"

        # 2026/27 Law 12.4 (p. 120, 180): If referee plays advantage for DOGSO and a goal is scored -> NO card!
        if advantage_goal_scored and is_dogso:
            return RefereeVerdict(
                law_reference="IFAB 2026/27 Law 12.4 (Advantage — DOGSO Goal Scored)",
                restart_type="GOAL",
                awarded_to_team=victim_team,
                card="NONE",
                spot_x=victim_x,
                spot_z=victim_z,
                explanation="Advantage played after DOGSO offence and goal scored: no disciplinary sanction (YC/RC).",
            )

        if severity == "EXCESSIVE_FORCE":
            card = "RED"
            reason = "Law 12.4 Serious Foul Play (excessive force endangering safety)"
        elif is_dogso:
            if is_deliberate_handball:
                card = "RED"
                reason = "Law 12.4 DOGSO via deliberate handball (Red Card anywhere on pitch)"
            elif in_box and made_attempt_at_ball:
                card = "YELLOW"
                reason = "Law 12.4 DOGSO inside penalty area with genuine attempt to play ball (Double-Jeopardy → Yellow)"
            else:
                card = "RED"
                reason = "Law 12.4 DOGSO outside penalty area or holding/pulling with no attempt to play ball (Straight Red)"
        elif severity == "RECKLESS" or is_spa:
            card = "YELLOW"
            reason = "Law 12.4 Stopping a Promising Attack (SPA)" if is_spa else "Law 12.4 Reckless challenge"

        wall_size = 0 if in_box else cls.compute_free_kick_wall_size(victim_x, victim_z, victim_team)
        return RefereeVerdict(
            law_reference="IFAB 2026/27 Law 12 & Law 13",
            restart_type=restart,
            awarded_to_team=victim_team,
            card=card,
            spot_x=38.5 if (in_box and victim_team == 0) else (-38.5 if in_box else victim_x),
            spot_z=0.0 if in_box else victim_z,
            wall_size=wall_size,
            var_reviewable=(in_box or card == "RED"),
            var_category="PENALTY_NO_PENALTY" if in_box else ("RED_CARD_OR_WRONG_SECOND_YELLOW" if card == "RED" else None),
            explanation=reason,
        )

    @classmethod
    def evaluate_penalty_outcome_law14(
        cls,
        goal_scored: bool,
        atk_encroached_impact: bool = False,
        def_encroached_impact: bool = False,
        gk_offended: bool = False,
        accidental_double_touch: bool = False,
        deliberate_double_touch: bool = False,
        kicked_backwards: bool = False,
        illegal_feinting: bool = False,
        attacking_team: int = 0,
    ) -> RefereeVerdict:
        """Exact implementation of the IFAB 2026/27 Law 14 Summary Table (pages 138–139, 190–191)."""
        def_team = 1 - attacking_team

        if kicked_backwards or illegal_feinting:
            return RefereeVerdict(
                law_reference="IFAB 2026/27 Law 14.2–14.3",
                restart_type="INDIRECT_FREE_KICK",
                awarded_to_team=def_team,
                card="YELLOW" if illegal_feinting else "NONE",
                explanation="Illegal feinting after run-up (YC + IFK) or ball kicked backwards (IFK).",
            )

        if deliberate_double_touch:
            return RefereeVerdict(
                law_reference="IFAB 2026/27 Law 14.2 (Deliberate Double Touch)",
                restart_type="INDIRECT_FREE_KICK",
                awarded_to_team=def_team,
                explanation="Kicker deliberately touched the ball a second time before another player -> Indirect Free Kick.",
            )

        if accidental_double_touch:
            if goal_scored or gk_offended:
                return RefereeVerdict(
                    law_reference="IFAB 2026/27 Law 14.2 (Circular No. 31 Accidental Double Touch)",
                    restart_type="RETAKE_PENALTY",
                    awarded_to_team=attacking_team,
                    explanation="Accidental double touch scored (or GK also offended) -> Penalty is retaken.",
                )
            return RefereeVerdict(
                law_reference="IFAB 2026/27 Law 14.2 (Circular No. 31 Accidental Double Touch)",
                restart_type="INDIRECT_FREE_KICK",
                awarded_to_team=def_team,
                explanation="Accidental double touch missed -> Indirect Free Kick to defending team.",
            )

        if atk_encroached_impact and def_encroached_impact:
            return RefereeVerdict(
                law_reference="IFAB 2026/27 Law 14.3 (Simultaneous Encroachment)",
                restart_type="RETAKE_PENALTY",
                awarded_to_team=attacking_team,
                explanation="Impact encroachment by both attacking and defending players -> Penalty is retaken.",
            )

        if atk_encroached_impact:
            return RefereeVerdict(
                law_reference="IFAB 2026/27 Law 14.3 (Attacking Encroachment)",
                restart_type="RETAKE_PENALTY" if goal_scored else "INDIRECT_FREE_KICK",
                awarded_to_team=attacking_team if goal_scored else def_team,
                explanation="Attacking encroachment with impact: Retake if goal scored, Indirect FK if missed.",
            )

        if def_encroached_impact or gk_offended:
            if goal_scored:
                return RefereeVerdict(
                    law_reference="IFAB 2026/27 Law 14.3",
                    restart_type="GOAL",
                    awarded_to_team=attacking_team,
                    explanation="Goal stands despite defensive/GK offence.",
                )
            return RefereeVerdict(
                law_reference="IFAB 2026/27 Law 14.3",
                restart_type="RETAKE_PENALTY",
                awarded_to_team=attacking_team,
                card="WARNING" if gk_offended else "NONE",
                explanation="Defensive/GK offence prevented goal -> Penalty is retaken (GK warned on 1st offence, YC thereafter).",
            )

        return RefereeVerdict(
            law_reference="IFAB 2026/27 Law 14",
            restart_type="GOAL" if goal_scored else "PLAY_ON",
            awarded_to_team=attacking_team,
            explanation="Valid penalty kick outcome.",
        )

    @classmethod
    def evaluate_restart_delay_2026(cls, restart_type: str, delay_seconds: float, team: int) -> RefereeVerdict:
        """IFAB 2026/27 Laws 12.3 (8s GK hold), 15.2 (5s Throw-in countdown), 16.2 (5s Goal-kick countdown)."""
        opp = 1 - team
        if restart_type == "GK_HOLD" and delay_seconds > IFABConstants.GK_HOLD_LIMIT_SEC:
            return RefereeVerdict(
                law_reference="IFAB 2026/27 Law 12.3 & Law 17",
                restart_type="CORNER_KICK",
                awarded_to_team=opp,
                explanation="Goalkeeper controlled ball with hands >8 seconds past 5s countdown -> Corner Kick to opponents.",
            )
        if restart_type == "THROW_IN" and delay_seconds > IFABConstants.RESTART_DELAY_COUNTDOWN_SEC:
            return RefereeVerdict(
                law_reference="IFAB 2026/27 Law 15.2 (5s Countdown Protocol)",
                restart_type="THROW_IN",
                awarded_to_team=opp,
                explanation="Throw-in delayed past 5-second visual countdown -> Throw-in awarded to opposing team.",
            )
        if restart_type == "GOAL_KICK" and delay_seconds > IFABConstants.RESTART_DELAY_COUNTDOWN_SEC:
            return RefereeVerdict(
                law_reference="IFAB 2026/27 Law 16.2 & Law 17 (5s Countdown Protocol)",
                restart_type="CORNER_KICK",
                awarded_to_team=opp,
                explanation="Goal kick delayed past 5-second visual countdown -> Corner Kick awarded to opposing team.",
            )
        return RefereeVerdict(
            law_reference="IFAB 2026/27",
            restart_type=restart_type,
            awarded_to_team=team,
            explanation="Within permitted countdown window.",
        )

    @classmethod
    def evaluate_substitution_protocol(
        cls,
        subs_used: int,
        windows_used: int,
        is_halftime: bool,
        exit_duration_sec: float,
        is_concussion_sub: bool = False,
        concussion_subs_used: int = 0,
    ) -> Dict[str, object]:
        """IFAB 2026/27 Law 3 + Time-Limited Substitution Protocol (10s exit / 1-min delay) + Concussion Protocol."""
        if is_concussion_sub:
            if concussion_subs_used >= 1:
                return {"allowed": False, "reason": "Max 1 permanent concussion substitute per team (p. 39)."}
            return {
                "allowed": True,
                "consumes_normal_sub": False,
                "consumes_window": False,
                "grants_opponent_additional_sub": True,
                "substitute_entry_delay_sec": 0,
                "law_reference": "IFAB 2026/27 Additional Permanent Concussion Substitutions Protocol (p. 38–40)",
            }

        if subs_used >= IFABConstants.MAX_SUBS_OFFICIAL:
            return {"allowed": False, "reason": "All 5 permitted substitutes already used (Law 3.2)."}
        if not is_halftime and windows_used >= IFABConstants.MAX_SUB_WINDOWS:
            return {"allowed": False, "reason": "All 3 in-play substitution opportunities used (Law 3.2)."}

        exceeded_10s = exit_duration_sec > IFABConstants.SUB_EXIT_LIMIT_SEC
        return {
            "allowed": True,
            "consumes_normal_sub": True,
            "consumes_window": not is_halftime,
            "grants_opponent_additional_sub": False,
            "substitute_entry_delay_sec": int(IFABConstants.OFF_FIELD_PENALTY_SEC) if exceeded_10s else 0,
            "law_reference": "IFAB 2026/27 Time-Limited Substitution Protocol (p. 22–23, 61–63)",
            "explanation": (
                "Outgoing player exceeded 10s exit limit: play restarts and substitute enters at first stoppage after 1 minute."
                if exceeded_10s else "Valid substitution within 10-second exit limit."
            ),
        }

    @classmethod
    def evaluate_kickoff_law8(
        cls,
        kicking_team: int,
        event: str = "SETUP",  # SETUP, DOUBLE_TOUCH, DOUBLE_TOUCH_HANDBALL, ENCROACHMENT, DIRECT_GOAL_OPPONENT, DIRECT_OWN_GOAL
        spot_x: float = 0.0,
        spot_z: float = 0.0,
    ) -> RefereeVerdict:
        """
        Exact implementation of IFAB Laws of the Game 2026/27 — Law 8.1 (Kick-off, pp. 97–98):
        - Ball stationary on centre mark; all players except kicker in own half; opponents >= 9.15m until ball clearly moves.
        - Goal may be scored directly against opponents; direct entry into kicker's own goal -> Corner Kick to opponents.
        - Kicker touching ball again before another player -> Indirect Free Kick (or Direct Free Kick for handball).
        - Any other kick-off procedure offence (e.g., encroachment) -> Kick-off is retaken.
        """
        opp = 1 - kicking_team
        ev = event.upper().strip()
        if ev == "DOUBLE_TOUCH":
            return RefereeVerdict(
                law_reference="IFAB 2026/27 Law 8.1 (Kick-off Offences — Double Touch, p. 98)",
                restart_type="INDIRECT_FREE_KICK",
                awarded_to_team=opp,
                spot_x=spot_x,
                spot_z=spot_z,
                explanation="Kick-off taker touched the ball a second time before another player -> Indirect Free Kick to opponents.",
            )
        if ev == "DOUBLE_TOUCH_HANDBALL":
            return RefereeVerdict(
                law_reference="IFAB 2026/27 Law 8.1 (Kick-off Offences — Handball Double Touch, p. 98)",
                restart_type="DIRECT_FREE_KICK",
                awarded_to_team=opp,
                spot_x=spot_x,
                spot_z=spot_z,
                explanation="Kick-off taker committed a handball before another player touched the ball -> Direct Free Kick.",
            )
        if ev == "ENCROACHMENT":
            return RefereeVerdict(
                law_reference="IFAB 2026/27 Law 8.1 (Kick-off Procedure Offence, pp. 97–98)",
                restart_type="RETAKE_KICK_OFF",
                awarded_to_team=kicking_team,
                spot_x=0.0,
                spot_z=0.0,
                explanation="Player entered opponent half or opponents encroached within 9.15m before ball clearly moved -> Kick-off retaken.",
            )
        if ev == "DIRECT_OWN_GOAL":
            return RefereeVerdict(
                law_reference="IFAB 2026/27 Law 8.1 (Direct Own Goal from Kick-off, p. 98)",
                restart_type="CORNER_KICK",
                awarded_to_team=opp,
                explanation="Ball directly entered kicker's own goal from kick-off without another touch -> Corner Kick to opponents.",
            )
        if ev == "DIRECT_GOAL_OPPONENT":
            return RefereeVerdict(
                law_reference="IFAB 2026/27 Law 8.1 (Direct Goal from Kick-off, p. 98)",
                restart_type="GOAL",
                awarded_to_team=kicking_team,
                explanation="A goal may be scored directly against the opponents from a kick-off.",
            )
        return RefereeVerdict(
            law_reference="IFAB 2026/27 Law 8.1 (Kick-off Procedure, p. 97)",
            restart_type="KICK_OFF",
            awarded_to_team=kicking_team,
            spot_x=0.0,
            spot_z=0.0,
            explanation="Ball stationary on centre mark; all players except kicker in own half; opponents >= 9.15m until ball is kicked and clearly moves.",
        )