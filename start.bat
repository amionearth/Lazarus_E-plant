@echo off
setlocal
echo Starting SPROUT Autonomous Plant-Pet Rover...
if exist .venv\Scripts\activate.bat (
    call .venv\Scripts\activate.bat
)
python -m sprout run %*
pause
