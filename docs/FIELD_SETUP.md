# SPROUT 10-Minute Field Setup & Demo Guide

Follow this checklist to deploy SPROUT at demonstrations, classrooms, or outdoor fields.

---

## 1. Pre-Flight Preparation (Laptop)

1. **Verify Local Models:**
   ```powershell
   python -m sprout models
   ```
   Ensure `SmolVLM-256M-Instruct-GGUF:Q8_0` and `LiquidAI/lfm2.5-1.2b-instruct:latest` are installed in Ollama.

2. **Run System Doctor:**
   ```powershell
   python -m sprout doctor
   ```
   Confirm Python 3.11+, Cactus Mirage, OpenCV, Silero VAD, and certificates pass.

3. **Launch Server:**
   - **Hardware Rover:** `python -m sprout run`
   - **Simulation Demo:** `python -m sprout sim`

---

## 2. Phone Deployment (iPhone / Android)

1. Connect the phone to the same Wi-Fi network as the laptop.
2. Open the browser and navigate to `https://<LAN_IP>:8443/phone` (or scan the QR code from the laptop dashboard Mission or Phone tab).
3. **Accept Security Warning:** Tap *Advanced* -> *Proceed to <LAN_IP> (unsafe)* to accept the self-signed certificate.
4. **Grant Permissions:** Allow camera and microphone access.
5. **Unlock AudioContext:** Tap the Sprout face on screen once. The prompt text *"Tap to Wake Sprout"* will disappear, and Sprout will greet you!
6. Mount the phone onto the rover phone mount.

---

## 3. Rover Power-On & Arming

1. Switch on the rover battery switch.
2. Observe ESP32 serial output or verify rover ping on the laptop dashboard.
3. Open `https://localhost:8443/` on the laptop.
4. Check that Rover status pill shows green.
5. Click **ARM MOTORS** (or click **Arm & Start Mission** on the Mission tab).
6. Sprout is now fully autonomous!

---

## 4. Demo Interactions

- **Photosynthesis:** Shine a flashlight at Sprout. Sprout will steer toward the light, sit in it for 5 seconds with a loving face, and proclaim satisfaction.
- **Thirst & Begging:** Click *Force Dry* or unplug moisture probe. Sprout will turn around looking for humans, approach to 35cm, beg for water dramatically, and make sad faces.
- **Photosynthesis Satisfaction:** Pour water into soil (or click *Force Wet*). Sprout transitions to `recovered` emotion and expresses gratitude.
- **Conversations:** Say *"KIWI!"* to trigger wake-word. Sprout shows the *Listening* indicator, listens to your prompt, and responds with personality!
