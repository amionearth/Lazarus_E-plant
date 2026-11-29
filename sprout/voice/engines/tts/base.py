from abc import ABC, abstractmethod
from typing import Dict, Any, List, Union
from pathlib import Path

class TTSEngine(ABC):
    @abstractmethod
    def load(self) -> None:
        pass

    @abstractmethod
    def unload(self) -> None:
        pass

    @abstractmethod
    def generate(self, text: str, out_path: Union[str, Path], voice: str = "",
                 speed: float = 1.0, pitch: float = 0.0, volume: float = 1.0) -> Dict[str, Any]:
        """Synthesize text to speech WAV file and return performance metrics."""
        pass

    @abstractmethod
    def get_voices(self) -> List[str]:
        pass

    @abstractmethod
    def is_ready() -> bool:
        pass

    @abstractmethod
    def get_status() -> Dict[str, Any]:
        pass
