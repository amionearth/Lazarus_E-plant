"""
Sprout Voice Lab - Local Offline Dialog Responder
Provides rule-based, intelligent conversational responses and command interpretation
for the Sprout robotics companion without requiring an LLM or cloud connection.
"""
import re
import datetime
import random
from typing import Dict, Any

class SproutDialogManager:
    """
    Offline dialog manager for Sprout.
    Matches user intents and generates natural spoken responses.
    """
    def __init__(self):
        pass

    def generate_response(self, text: str, mode: str = "assistant") -> str:
        """
        Given the recognized user transcription text, generate Sprout's spoken reply.
        If mode == 'echo', returns the user's text verbatim (echo loopback mode).
        If mode == 'assistant', returns an intelligent offline robot response.
        """
        if not text or not text.strip():
            return "I am listening. Please speak a command."

        text_clean = text.strip()
        if mode == "echo":
            return text_clean

        norm = re.sub(r"[^\w\s]", "", text_clean.lower()).strip()
        words = norm.split()

        # 1. Greetings
        if any(w in norm for w in ["hello", "hi", "hey", "good morning", "good afternoon", "good evening"]):
            greetings = [
                "Hello! I am Sprout, your robot friend. I am ready!",
                "Hi there! Sprout is online and listening.",
                "Hey! It is great to hear you. What can I do for you?",
                "Hello! All systems are ready."
            ]
            return random.choice(greetings)

        # 2. Identity / Name / What are you doing
        if any(p in norm for p in ["what are you doing", "what r u doing", "what you doing"]):
            return "I am listening to your voice commands and keeping Sprout's systems ready for action!"
        if any(p in norm for p in ["who are you", "what is your name", "what are you", "who made you"]):
            return "I am Sprout, an offline AI robotics workbench companion running locally on your PC!"

        # 3. Status / Well-being
        if any(p in norm for p in ["how are you", "oh are you", "how are you doing", "how do you feel", "how is it going", "are you ready"]):
            return "I am feeling wonderful! All my audio and speech systems are working perfectly."

        # 4. Capability / Help
        if any(p in norm for p in ["what can you do", "help", "commands", "options", "features"]):
            return "I can detect the wake word kiwi, transcribe your voice with Whistle, and speak with local Piper and Kokoro voices!"

        # 5. Time query
        if any(p in norm for p in ["what time is it", "what is the time", "tell me the time", "current time", "what time"]):
            now = datetime.datetime.now()
            time_str = now.strftime("%I:%M %p").lstrip("0")
            return f"The current time is {time_str}."

        # 6. Date query
        if any(p in norm for p in ["what is today", "what day is it", "what is the date", "todays date", "today date"]):
            now = datetime.datetime.now()
            date_str = now.strftime("%A, %B %d")
            return f"Today is {date_str}."

        # 7. Robot Motion / Physical Commands
        if any(w in words for w in ["forward", "ahead"]):
            return "Command received: Moving forward!"
        if any(w in words for w in ["backward", "back", "reverse"]):
            return "Command received: Moving backward!"
        if "left" in words:
            return "Command received: Turning left."
        if "right" in words:
            return "Command received: Turning right."
        if any(w in words for w in ["stop", "halt", "freeze"]):
            return "Stopping all motors and robot motion immediately."
        if any(w in words for w in ["dance", "spin", "jump"]):
            return "Executing robot dance routine! Let's go!"

        # 8. Microphone / System check
        if any(p in norm for p in ["testing", "can you hear me", "microphone check", "mic test", "one two three", "1 2 3"]):
            return "Loud and clear! Microphone capture and speech recognition are operating at one hundred percent."

        # 9. Gratitude / Compliments
        if any(p in norm for p in ["thank you", "thanks", "good job", "great job", "well done", "awesome"]):
            replies = [
                "You are very welcome! Sprout is always happy to help.",
                "Thank you! I try my best every day.",
                "Anytime! Ready for your next command."
            ]
            return random.choice(replies)

        # 10. Parting
        if any(w in words for w in ["bye", "goodbye", "exit", "quit", "see you"]):
            return "Goodbye! Say Kiwi whenever you need me again."

        # 11. General acknowledge / response
        return f"I heard you say: {text_clean}. Command received."

dialog_manager = SproutDialogManager()
