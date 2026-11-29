from abc import ABC, abstractmethod
from typing import Dict, Any, Union
from pathlib import Path

class STTEngine(ABC):
    @abstractmethod
    def load(self) -> None:
        pass

    @abstractmethod
    def unload(self) -> None:
        pass

    @abstractmethod
    def transcribe(self, audio_path: Union[str, Path]) -> Dict[str, Any]:
        """Transcribe a 16kHz WAV audio clip and return result dictionary."""
        pass

    @abstractmethod
    def is_ready() -> bool:
        pass

    @abstractmethod
    def get_status() -> Dict[str, Any]:
        pass
