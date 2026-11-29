"""SPROUT Behavior Engine: Deterministic 10 Hz Autonomous Life State Machine."""

from __future__ import annotations

import asyncio
import logging
import random
import time
from typing import Any, Callable, Coroutine, Optional

from sprout.brain.drives import DriveEvaluator
from sprout.brain.speech_manager import SpeechManager
from sprout.brain.uniqueness import DialogueUniquenessChecker
from sprout.brain.world_state import WorldState
from sprout.face.face_bridge import FaceBridge
from sprout.rover.esp_client import EspRoverClient

logger = logging.getLogger("sprout.behavior")


class BehaviorEngine:
    """SPROUT Deterministic Life Cycle State Machine."""

    def __init__(
        self,
        rover: Any,  # EspRoverClient or SimRover
        face_bridge: FaceBridge,
        speech_manager: SpeechManager,
        drives: Optional[DriveEvaluator] = None,
        uniqueness: Optional[DialogueUniquenessChecker] = None,
        config: Optional[dict[str, Any]] = None,
    ) -> None:
        self.rover = rover
        self.face = face_bridge
        self.speech = speech_manager
        self.drives = drives or DriveEvaluator()
        self.uniqueness = uniqueness or DialogueUniquenessChecker()
        self.cfg = config or {}

        self.world = WorldState()
        self._running = False
        self._loop_task: Optional[asyncio.Task] = None
        self._last_tick_time = time.perf_counter()

        # Timers & Hysteresis
        self._sun_dwell_start = 0.0
        self._last_beg_time = 0.0
        self._last_lonely_time = 0.0
        self._wander_action_end = 0.0
        self._wander_current_dir = "S"

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self.world.behavior_state = "DISARMED"
        self._last_tick_time = time.perf_counter()
        self._loop_task = asyncio.create_task(self._main_loop())
        logger.info("BehaviorEngine started (10 Hz main loop).")

    async def stop(self) -> None:
        self._running = False
        if self._loop_task:
            self._loop_task.cancel()
            self._loop_task = None
        await self.rover.send_stop(reason="behavior_engine_stop")
        logger.info("BehaviorEngine stopped.")

    def arm_and_start_mission(self) -> None:
        self.rover.arm()
        self.world.is_armed = True
        self.world.mission_active = True
        self.world.behavior_state = "IDLE"
        logger.info("Mission started: Motors ARMED, autonomy engaged.")

    def pause_mission(self) -> None:
        self.world.mission_active = False
        asyncio.create_task(self.rover.send_stop(reason="pause_mission"))
        logger.info("Mission paused.")

    def reset_behavior(self) -> None:
        self.world.sun_satisfied = False
        self.world.sun_dwell_remaining_s = 5.0
        self.world.is_thirsty = False
        self.world.current_target_id = None
        self.world.behavior_state = "IDLE"
        logger.info("Behavior state reset to IDLE.")

    async def _main_loop(self) -> None:
        interval = 0.10  # 10 Hz
        while self._running:
            try:
                now = time.perf_counter()
                dt = now - self._last_tick_time
                self._last_tick_time = now

                # 1. Ingest telemetry from rover
                self._sync_rover_telemetry()

                # 2. Update drives and modes
                self.drives.update_drives(self.world, dt)

                # 3. Step State Machine
                await self._step_state_machine(dt)

            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("Error in behavior main loop: %s", exc)

            await asyncio.sleep(interval)

    def _sync_rover_telemetry(self) -> None:
        telem = self.rover.latest_telemetry
        self.world.is_armed = self.rover.is_armed
        self.world.is_estop = self.rover.is_estop
        self.world.distance_cm = telem.get("dist", -1.0)
        self.world.moisture_raw = telem.get("moist", 0)
        self.world.moisture_pct = telem.get("moist_pct", 50.0)
        self.world.light_level = telem.get("light_level", 0.5)
        self.world.light_direction_error = telem.get("light_direction_error", 0.0)
        self.world.telemetry_age_s = telem.get("age_seconds", 0.0)
        self.world.telemetry_stale = self.rover.is_telemetry_stale()

    async def _set_emotion(self, emotion: str, duration: float = 0.5) -> None:
        self.world.current_emotion = emotion
        await self.face.set_emotion(emotion, duration)

    async def _step_state_machine(self, dt: float) -> None:
        # Priority 1: E-STOP, Disarm, Stale Telemetry & Obstacle Safety
        if self.world.is_estop:
            await self._transition_state("E_STOP", "S", "Emergency stop active")
            await self._set_emotion("scared", 0.2)
            return

        if not self.world.is_armed or not self.world.mission_active:
            await self._transition_state("DISARMED", "S", "Motors disarmed or mission inactive")
            return

        if self.world.telemetry_stale:
            await self._transition_state("IDLE", "S", "Halting on stale rover telemetry (>1.0s)")
            return

        # Priority 2: Active User Conversation Overlay
        if self.world.is_listening:
            await self._transition_state("LISTENING", "S", "Listening to user speech")
            await self._set_emotion("listening", 0.2)
            return

        if self.world.is_speaking or self.speech.is_speaking:
            await self._transition_state("SPEAKING", "S", "Sprout is speaking")
            return

        # Priority 3: Thirst & Water Seeking Behavior
        if self.world.is_thirsty:
            await self._step_water_seeking(dt)
            return

        # Was thirsty, now recovered!
        if self.world.behavior_state == "BEG" and not self.world.is_thirsty:
            await self._step_water_recovery()
            return

        # Priority 4: Daytime Sunlight Seeking & 5s Dwell
        if self.world.is_day and not self.world.sun_satisfied:
            await self._step_sun_seeking(dt)
            return

        # Priority 5: Wandering & Judging (Day or Night)
        if self.world.is_night:
            await self._step_night_wandering(dt)
        else:
            await self._step_day_wandering(dt)

    async def _step_sun_seeking(self, dt: float) -> None:
        ldr_err = self.world.light_direction_error
        level = self.world.light_level

        # Check if already arrived in strong light
        dwell_target = getattr(self.drives, "sun_dwell_seconds", 5.0)
        if level >= 0.70 and abs(ldr_err) < 0.25:
            # SITTING IN SUN!
            if self.world.behavior_state != "SIT_IN_SUN":
                self._sun_dwell_start = time.time()
                self.world.sun_dwell_remaining_s = dwell_target
                await self._transition_state("SIT_IN_SUN", "S", f"Arrived in bright sunlight! Commencing {dwell_target:.1f}s dwell.")
                await self._set_emotion("love", 0.5)
                await self.rover.move("S")
                return

            # Advance dwell countdown
            elapsed = time.time() - self._sun_dwell_start
            self.world.sun_dwell_remaining_s = max(0.0, dwell_target - elapsed)

            if elapsed >= dwell_target:
                self.world.sun_satisfied = True
                self.world.sun_sat_timestamp = time.time()
                await self._set_emotion("happy", 0.8)
                await self.speech.enqueue("Ahhh, delicious photosynthesis! I feel fully charged.", category="greeting")
                await self._transition_state("WANDER", "S", "Sunlight dwell satisfied! Resuming exploration.")
            return

        # Light lost while dwelling? Reset!
        if self.world.behavior_state == "SIT_IN_SUN" and level < 0.60:
            logger.info("Sunlight lost during dwell. Resetting dwell timer.")
            self.world.sun_dwell_remaining_s = dwell_target
            await self._transition_state("SEEK_SUN", "S", "Lost sunlight during dwell, re-orienting")

        # Steering toward brightest light
        await self._transition_state("SEEK_SUN", "F" if abs(ldr_err) < 0.2 else ("R" if ldr_err > 0 else "L"),
                                    f"Steering toward sun (lvl={level:.2f}, err={ldr_err:+.2f})")
        await self._set_emotion("excited", 0.5)

        if ldr_err > 0.2:
            await self.rover.move("R")
        elif ldr_err < -0.2:
            await self.rover.move("L")
        else:
            await self.rover.move("F")

    async def _step_water_seeking(self, dt: float) -> None:
        now = time.time()
        # Find humans using camera Mirage detections
        humans = self.world.humans_detected

        if not humans:
            # Search spin scan with pauses
            await self._transition_state("SEEK_HUMAN", "L", "Thirsty: searching room for a human with water")
            await self._set_emotion("dying", 0.5)
            await self.rover.move("L")
            return

        # Human found! Approach them
        human = humans[0]
        dist = self.world.distance_cm

        if dist != -1 and dist <= 35.0:
            # Arrived at safe approach stop distance (35cm)
            await self._transition_state("BEG", "S", f"Reached human at {dist:.1f}cm. Begging for water!")
            await self._set_emotion("begging", 0.5)
            await self.rover.move("S")

            # Periodic dramatic begging speech
            if (now - self._last_beg_time) > 20.0:
                self._last_beg_time = now
                beg_lines = [
                    "Water me! My leaves are withering into crunchy crisps!",
                    "Please, human! Just a single drop of water, I am begging you!",
                    "Look at my soil! It is drier than the Sahara desert!",
                ]
                chosen = random.choice(beg_lines)
                await self.speech.enqueue(chosen, category="begging", emotion="begging")
            return

        # Steer toward human bounding box
        bbox = human.get("bbox", [0, 0, 1, 1])
        center_x = (bbox[0] + bbox[2]) / 2.0  # 0.0 left to 1.0 right

        if center_x < 0.4:
            await self.rover.move("L")
        elif center_x > 0.6:
            await self.rover.move("R")
        else:
            await self.rover.move("F")
        await self._transition_state("SEEK_HUMAN", "F", f"Approaching human (dist={dist:.1f}cm)")

    async def _step_water_recovery(self) -> None:
        await self._transition_state("RECOVERED", "S", "Water level restored! Thanking human.")
        await self._set_emotion("recovered", 1.0)
        await self.speech.enqueue("Delicious! Thank you, human! My roots are quenched.", category="recovered", emotion="recovered")
        await asyncio.sleep(2.0)
        self.world.behavior_state = "IDLE"

    async def _step_day_wandering(self, dt: float) -> None:
        now = time.time()

        # Check Loneliness Trigger (30s without humans)
        if self.world.loneliness_timer_s >= 30.0 and (now - self._last_lonely_time) > 45.0:
            self._last_lonely_time = now
            await self._transition_state("LONELY", "S", f"No humans seen for {self.world.loneliness_timer_s:.0f}s. Dramatic monologue.")
            await self._set_emotion("lonely", 1.0)
            await self.speech.enqueue("Did everyone abandon me? Am I just a lonely salad on wheels?", category="lonely", emotion="lonely")
            await self.rover.move("S")
            return

        # Check Obstacle Avoidance
        if self.world.distance_cm != -1 and self.world.distance_cm < 25.0:
            await self._transition_state("WANDER", "L", f"Obstacle at {self.world.distance_cm:.1f}cm! Turning.")
            await self.rover.move("L")
            self._wander_action_end = now + 1.0
            return

        # Random gentle wander movement
        if now >= self._wander_action_end:
            choice = random.choice(["F", "F", "F", "L", "R", "S"])
            duration = random.uniform(1.0, 3.0)
            self._wander_current_dir = choice
            self._wander_action_end = now + duration
            await self.rover.move(choice)
            await self._set_emotion("playful", 0.5)

        await self._transition_state("WANDER", self._wander_current_dir, "Daytime wandering and exploring")

    async def _step_night_wandering(self, dt: float) -> None:
        now = time.time()
        # Night mode: slower, sleepy face, obstacle avoidance
        if self.world.distance_cm != -1 and self.world.distance_cm < 25.0:
            await self.rover.move("R")
            self._wander_action_end = now + 1.2
            return

        if now >= self._wander_action_end:
            choice = random.choice(["F", "F", "S", "L", "R"])
            duration = random.uniform(1.5, 3.5)
            self._wander_current_dir = choice
            self._wander_action_end = now + duration
            await self.rover.move(choice)

        await self._set_emotion("sleepy", 0.8)
        await self._transition_state("WANDER", self._wander_current_dir, "Night mode: drowsy quiet wandering")

    async def _transition_state(self, new_state: str, action: str, reason: str) -> None:
        if self.world.behavior_state != new_state or self.world.last_motor_action != action:
            logger.info("Behavior -> [%s] Action: %s (%s)", new_state, action, reason)
        self.world.log_decision(new_state, action, reason)
