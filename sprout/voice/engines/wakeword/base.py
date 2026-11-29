from abc import ABC, abstractmethod
from typing import Dict, Any, Optional
import numpy as np

class WakeWordEngine(ABC):
    @abstractmethod
    def load(self) -> None:
        pass

    @abstractmethod
    def unload(self) -> None:
        pass

    @abstractmethod
    def process_frame(self, pcm16: np.ndarray) -> Dict[str, Any]:
        """Process a frame of 16kHz 16-bit PCM samples and return detection results."""
        pass

    @abstractmethod
    def is_ready(self) -> bool:
        pass

    @abstractmethod
    def get_status(self) -> Dict[str, Any]:
        pass

    def score_wav(self, path: str) -> float:
        raise NotImplementedError("score_wav not implemented for this engine")
