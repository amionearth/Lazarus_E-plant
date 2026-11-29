"""Integration and unit tests for SPROUT Behavior Engine and autonomous life state machine."""

import asyncio
import time
import pytest

from sprout.brain.behavior import BehaviorEngine
from sprout.brain.drives import DriveEvaluator
from sprout.brain.speech_manager import SpeechManager
from sprout.brain.uniqueness import DialogueUniquenessChecker, difflib_similarity, trigram_jaccard_similarity
from sprout.face.face_bridge import FaceBridge
from sprout.rover.sim_rover import SimRover


def test_behavior_full_simulation_lifecycle():
    async def _test():
        rover = SimRover(arena_width=300, arena_height=300)
        face = FaceBridge()
        speech = SpeechManager()
        drives = DriveEvaluator(sun_dwell_seconds=0.2, lonely_after_seconds=0.5)
        engine = BehaviorEngine(rover=rover, face_bridge=face, speech_manager=speech, drives=drives)

        await rover.start()
        await engine.start()

        # 1. Initially DISARMED
        await asyncio.sleep(0.05)
        assert engine.world.behavior_state == "DISARMED"
        assert engine.world.is_armed is False

        # 2. Arm and Start Mission
        engine.arm_and_start_mission()
        assert engine.world.is_armed is True
        assert engine.world.mission_active is True

        # 3. DAY Mode: Seeking Sun
        engine.world.environment_mode = "force_on"
        # Place sun in arena
        rover.set_sun_position(250, 150, enabled=True)
        await asyncio.sleep(0.15)
        assert engine.world.behavior_state in ("SEEK_SUN", "SIT_IN_SUN", "WANDER")

        # Simulate arriving in strong sun by placing sun lamp right next to rover in front
        rover.set_sun_position(rover.x + 10.0, rover.y, enabled=True)
        rover.heading = 0.0  # Facing right (+X) directly toward sun
        await asyncio.sleep(0.50)

        # 4. Sunlight satisfied -> transitions to WANDER
        assert engine.world.sun_satisfied is True
        assert engine.world.behavior_state == "WANDER"

        # 5. Switch to NIGHT (force_off) -> immediate night wandering
        engine.world.environment_mode = "force_off"
        await asyncio.sleep(0.15)
        assert engine.world.is_night is True
        assert engine.world.behavior_state == "WANDER"
        assert engine.world.current_emotion == "sleepy"

        # 6. FORCE DRY: overrides wandering -> triggers SEEK_HUMAN
        engine.world.water_mode = "FORCE_DRY"
        await asyncio.sleep(0.15)
        assert engine.world.is_thirsty is True
        assert engine.world.behavior_state in ("SEEK_HUMAN", "BEG")

        # Provide a human detection and close distance (<35cm) -> BEG
        engine.world.humans_detected = [{"id": "human_1", "bbox": [0.4, 0.2, 0.6, 0.8]}]
        rover.sonar_override = 30.0
        await asyncio.sleep(0.20)
        assert engine.world.behavior_state == "BEG"

        # 7. FORCE WET: restores moisture -> triggers RECOVERED
        engine.world.water_mode = "FORCE_WET"
        await asyncio.sleep(0.15)
        assert engine.world.is_thirsty is False
        assert engine.world.behavior_state in ("RECOVERED", "IDLE", "WANDER")

        # Cleanup
        await engine.stop()
        await rover.stop()

    asyncio.run(_test())


def test_dialogue_uniqueness_checker():
    checker = DialogueUniquenessChecker(difflib_ratio_max=0.60, word_trigram_jaccard_max=0.30)

    line1 = "You look like a very confused potato today."
    checker.add_line(line1)

    # Completely different line -> unique
    line2 = "The sunlight here is absolutely magnificent for photosynthesis."
    is_uniq, diff_score, tri_score, _ = checker.is_unique(line2)
    assert is_uniq is True
    assert diff_score < 0.60
    assert tri_score < 0.30

    # Nearly identical line -> rejected as duplicate
    line3 = "You look like a rather confused potato today!"
    is_uniq3, diff_score3, tri_score3, _ = checker.is_unique(line3)
    assert is_uniq3 is False
    assert diff_score3 > 0.60 or tri_score3 > 0.30


def test_difflib_and_trigram_metrics():
    a = "one two three four five"
    b = "one two three four six"
    assert trigram_jaccard_similarity(a, b) > 0.0
    assert difflib_similarity(a, b) > 0.80
