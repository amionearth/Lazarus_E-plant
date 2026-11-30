# E-plant — SPROUT Autonomous Plant-Pet Rover

Welcome to **E-plant**, a locally running robotics project by Team Lazarus. Its rover companion, Sprout, carries a real plant and seeks sunlight, monitors soil moisture, interacts with people, and speaks through an animated phone-based face.

## Project overview

SPROUT combines three cooperating parts:

- **Rover:** ESP32-controlled 4WD chassis with distance, light, and soil-moisture sensors.
- **Phone:** Animated plant character, camera, microphone, and speaker.
- **Laptop brain:** Local FastAPI server, dashboard, perception, voice, and behavior systems.

The software is designed for local operation. Rover motors start disarmed, include a hardware watchdog, and can be stopped with the emergency stop. PIR sensors, servos, and candy dispensers are not part of this build.

## How to run

### Install dependencies

Use Python 3.11 or later. From this repository, install the runtime and development dependencies:

```powershell
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt
```

### Run the simulator

```powershell
python -m sprout sim
```

Open the printed laptop dashboard URL and phone URL. On the phone, accept the local certificate warning, tap the start screen, and grant camera and microphone access.

The SPROUT web app runs on your local machine/network with a self-signed HTTPS certificate. Your browser may show a security risk warning before opening it; proceed only when the address matches the local SPROUT server you started.

### Run with the rover

Connect the laptop to a 2.4 GHz Wi-Fi network. Put that same network's SSID and password in `firmware/sprout_rover_firmware/secrets.example.h`, upload the firmware, then start the laptop server. The ESP32 joins as a client and does not create its own hotspot:

```powershell
python -m sprout run
```

### Verify the installation

```powershell
python -m sprout doctor
python -m sprout models
python -m pytest -q
```

The local vision and personality models run through Ollama. Physical rover operation requires the ESP32 and sensors; simulation does not.

## Project structure

```text
Lazarus_E-plant/
├── README.md
├── PROJECT_SUBMISSION.md   # Team and buildathon submission details
├── sprout/                  # Python application and subsystems
├── web/                     # Phone face, dashboard, and trainer
├── firmware/                # ESP32 rover firmware
├── config/                  # Local behavior and model configuration
├── models/                  # Local wake-word and voice models
├── tests/                   # Automated tests
├── scripts/                 # Setup and verification scripts
└── docs/                    # Architecture, API, wiring, and operation guides
```

## Project documentation

- [Project submission](PROJECT_SUBMISSION.md)
- [Operating manual](WORKING.md)
- [Architecture](docs/ARCHITECTURE.md)
- [API reference](docs/API.md)
- [ESP32 wiring guide](docs/ESP32_WIRING.md)
- [Field setup](docs/FIELD_SETUP.md)
- [Source provenance](docs/PROVENANCE.md)
- [Reverification results](docs/REVERIFICATION.md)

## Important

- Do not commit passwords, API keys, private certificates, recordings, or personal data.
- Keep the phone and laptop on the same local network. Do not expose the control server to the public internet.
- Accept the phone's camera and microphone prompts when starting the phone page.
- Credit third-party libraries, models, datasets, and designs in [THIRD_PARTY.md](THIRD_PARTY.md).
- Physical hardware was not available for the automated software verification; test rover wiring and motor safety on a controlled bench before operation.

Good luck, and happy building!

## Media Gallery

### Project screenshots

| SPROUT preview | SPROUT interface |
| --- | --- |
| ![SPROUT project screenshot](media/Screenshot%202026-11-28%20230739.png) | ![SPROUT project screenshot](media/Screenshot%202026-11-29%20051906.png) |

### Demo videos

<details>
<summary>Video 0</summary>

<video src="media/0.mp4" controls width="640"></video>

[Open video 0](media/0.mp4)
</details>

<details>
<summary>Video 1</summary>

<video src="media/1.mp4" controls width="640"></video>

[Open video 1](media/1.mp4)
</details>

<details>
<summary>Video 2</summary>

<video src="media/2.mp4" controls width="640"></video>

[Open video 2](media/2.mp4)
</details>

<details>
<summary>Video 3</summary>

<video src="media/3.mp4" controls width="640"></video>

[Open video 3](media/3.mp4)
</details>

<details>
<summary>Video 4</summary>

<video src="media/4.mp4" controls width="640"></video>

[Open video 4](media/4.mp4)
</details>

<details>
<summary>Video 5</summary>

<video src="media/5.mp4" controls width="640"></video>

[Open video 5](media/5.mp4)
</details>

<details>
<summary>Video 6</summary>

<video src="media/6.mp4" controls width="640"></video>

[Open video 6](media/6.mp4)
</details>

<details>
<summary>Video 7</summary>

<video src="media/7.mp4" controls width="640"></video>

[Open video 7](media/7.mp4)
</details>

<details>
<summary>Video 8</summary>

<video src="media/8.mp4" controls width="640"></video>

[Open video 8](media/8.mp4)
</details>

<details>
<summary>Video 9</summary>

<video src="media/9.mp4" controls width="640"></video>

[Open video 9](media/9.mp4)
</details>
