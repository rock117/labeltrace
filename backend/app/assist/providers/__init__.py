"""可插拔辅助推理 Provider（集成身份，非传输名）。"""

from app.assist.providers.base import AssistProposal, AssistInferenceProvider
from app.assist.providers.registry import get_inference_provider

__all__ = [
    "AssistProposal",
    "AssistInferenceProvider",
    "get_inference_provider",
]
