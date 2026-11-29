import psutil
import os
import gc
from typing import Dict, Any

class ResourceMonitor:
    @staticmethod
    def get_metrics() -> Dict[str, Any]:
        process = psutil.Process(os.getpid())
        mem_info = process.memory_info()
        sys_mem = psutil.virtual_memory()
        
        return {
            "process_cpu_percent": round(process.cpu_percent(interval=None), 1),
            "system_cpu_percent": round(psutil.cpu_percent(interval=None), 1),
            "ram_mb": round(mem_info.rss / (1024 * 1024), 1),
            "ram_percent": round(sys_mem.percent, 1),
            "system_available_ram_mb": round(sys_mem.available / (1024 * 1024), 1)
        }

    @staticmethod
    def clean_memory():
        gc.collect()
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass

    @staticmethod
    def set_thread_limit(threads: int = 4):
        try:
            import torch
            torch.set_num_threads(threads)
        except Exception:
            pass
