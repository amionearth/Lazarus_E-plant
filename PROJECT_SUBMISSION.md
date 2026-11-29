# Project Submission

## 1. Team details

- **Team name: Lazarus**
- **Team leader: Muhammed Ameen**
- **Team members: Richard MR**
- **College / institution: Jain Kochi**
- **Contact email or phone (team leader): mhdameenamz@gmail.com**

## 2. Project overview

- **Project title: E-plant**
- **Problem statement:**
  Plants just sit there. They never chase sunlight, never ask for water, and never have an opinion. Nobody asked for a plant that does all of this, so we built one.
- **Proposed solution:**
  E-plant is a small rover that carries a real plant and acts like a clingy, clumsy pet named Sprout. It moves toward light, screams when it needs water, runs up to people and begs, and roasts other plants that look unhealthy. It also judges the people it meets and hands out candy or advice. It talks in happy, sad or angry voices, and only wakes up when called by name.
- **Who benefits from this project?**
  Nobody needs it, but everybody wants to see it. It is made for fun, and for anyone who forgets to water their plants.

## 3. Technical details

- **Hardware / components used:**
  Rover chassis with motors, ESP32 board, soil moisture sensor, light sensors, distance sensor, motion sensor, small candy dispenser, a plant in a pot, an iPhone, a laptop, and batteries.
- **Software / programming languages / frameworks used:**
  Arduino (C++) for the rover, Python for the laptop, a web page for the phone, and small AI models for seeing, thinking and talking.
- **Sensors, boards, or modules used:**
  ESP32, soil moisture sensor, light sensors, ultrasonic distance sensor, motion sensor, and the phone's camera and microphone.
- **Communication protocols / connectivity (if any):**
  WiFi between the rover, the phone and the laptop.

## 4. Implementation

- **Body (rover):** the ESP32 reads the sensors and drives the wheels. It chases light, avoids obstacles, wanders at night and notices when the soil is dry.
- **Face and senses (phone):** the iPhone sits on the rover and works as its screen, camera, microphone and speaker.
- **Brain (laptop):** the laptop receives what the phone sees and hears, decides how Sprout feels, picks what to say, and sends the voice back to the phone.
- **Key idea:** the rover's basic movement works on its own, so the robot never freezes even if the AI is slow. The AI only adds the personality.

## 5. Setup and usage

1. Build the rover and connect the sensors to the ESP32.
2. Upload the rover program to the ESP32.
3. Start the program on the laptop.
4. Open the Sprout web page on the iPhone and tap "Wake Sprout".
5. Place the plant on the rover and switch it on.
6. Try it out: shine a light, let the soil dry, show it a person or another plant, and call its name.

## 6. Demo

- **Demo video link (if available):** [phtos and videos](https://youtube.com/shorts/dALJdPrJ8N8?si=95wjorjT8TefgF36)
- **Photos / screenshots:** [videos and photo](https://github.com/amionearth/Lazarus_E-plant/tree/main/media)
- **Circuit diagram / CAD / block diagram:** [youtuve](https://youtube.com/shorts/dALJdPrJ8N8?si=95wjorjT8TefgF36)

## 7. Challenges and future improvements

- **Challenges faced:**
  Running the AI on a normal laptop, getting the phone's camera and microphone to work, and keeping a tall plant from tipping over.
- **How you addressed them:**
  We used small, fast AI models, set up a secure link for the phone, and built a low, wide base.
- **What would you improve next?**
  A real watering pump so Sprout can water itself, a built-in computer so no laptop is needed, and a more expressive voice.

## 8. Credits and references

Open-source tools and models: Cactus Compute (Whistle, Mirage), LiquidAI LFM2.5, SmolVLM, YOLO, Piper, OpenCV, FastAPI, Ollama, Cloudflare Tunnel, and the Arduino ESP32 libraries. AI assistants were used for brainstorming and planning.

## 9. Declaration

We confirm that this project is our team's work and that all third-party material is credited above.

- **Team leader name:** Muhammed Ameen
- **Date:** *29-11-2026*