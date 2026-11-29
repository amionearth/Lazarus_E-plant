# Contributing to SPROUT

Thank you for contributing to SPROUT!

## Development Guidelines

1. **Safety First:**
   - Motors must always initialize in a DISARMED state.
   - Emergency Stop (E-STOP) must override all autonomous behaviors and manually commanded motions immediately.
   - Sensor telemetry older than 1.0s must halt the rover.

2. **No Cloud Dependencies:**
   - All AI models (VLM, LLM, STT, TTS, Wake Word) must run locally on device.
   - Do not integrate external cloud APIs, public tunnels, or third-party tracking.

3. **Sensor Constraints:**
   - SPROUT does NOT use a PIR motion sensor, servo motor, or physical candy dispenser. Do not add code or documentation referencing PIR.

4. **Code Quality:**
   - Run tests before committing: `python -m sprout test`.
   - Verify environment integrity: `python -m sprout doctor`.
   - Never commit `.env`, Wi-Fi credentials, private certificates, or user audio recordings.
