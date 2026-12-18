"""Sensor modules for local environment and process metrics (no SQL)."""

from sensors.mem_stats import get_process_memory_mb
from sensors.screen_workarea import enable_dpi_awareness, get_work_area

__all__ = ["enable_dpi_awareness", "get_process_memory_mb", "get_work_area"]
