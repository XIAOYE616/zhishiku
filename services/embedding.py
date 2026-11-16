"""本地中文 Embedding 服务，使用 RTX GPU 生成文本向量。"""

import os
import site
from pathlib import Path


MODEL_NAME = "BAAI/bge-small-zh-v1.5"
EMBEDDING_DIMENSION = 512

_model = None
_dll_handles = []


def _configure_windows_cuda_dlls() -> None:
    """让 Windows 能找到 pip 安装的 CUDA 和 cuDNN DLL。"""
    if os.name != "nt":
        return

    site_packages = next(
        (
            Path(path)
            for path in site.getsitepackages()
            if (Path(path) / "nvidia").is_dir()
        ),
        None,
    )
    if site_packages is None:
        raise RuntimeError("未找到 NVIDIA Python 运行库，请检查 .venv311 的 GPU 依赖。")
    # Support the CUDA 12 runtime used by Paddle GPU as well as the legacy
    # layout used by older Torch/ONNX packages. Do not assume CUDA 13 here:
    # Paddle's document worker deliberately pins CUDA 12.6.
    dll_dirs = (
        site_packages / "nvidia" / "cublas" / "bin",
        site_packages / "nvidia" / "cuda_runtime" / "bin",
        site_packages / "nvidia" / "cuda_nvrtc" / "bin",
        site_packages / "nvidia" / "cudnn" / "bin",
        site_packages / "nvidia" / "cufft" / "bin",
        site_packages / "nvidia" / "curand" / "bin",
        site_packages / "nvidia" / "cusolver" / "bin",
        site_packages / "nvidia" / "cusparse" / "bin",
        site_packages / "nvidia" / "nvjitlink" / "bin",
        site_packages / "nvidia" / "cu13" / "bin" / "x86_64",
    )

    existing_dirs = [str(path) for path in dll_dirs if path.is_dir()]
    if not existing_dirs:
        raise RuntimeError("未找到 CUDA 运行库，请检查 .venv311 的 GPU 依赖是否安装完成。")

    os.environ["PATH"] = os.pathsep.join([*existing_dirs, os.environ["PATH"]])
    for directory in existing_dirs:
        _dll_handles.append(os.add_dll_directory(directory))


def get_embedding_model():
    """按需加载模型，避免 FastAPI 刚启动时就占用显存。"""
    global _model

    if _model is None:
        _configure_windows_cuda_dlls()
        from fastembed import TextEmbedding

        _model = TextEmbedding(
            model_name=MODEL_NAME,
            cache_dir=".model-cache",
            providers=["CUDAExecutionProvider", "CPUExecutionProvider"],
        )

        providers = _model.model.model.get_providers()
        if "CUDAExecutionProvider" not in providers:
            raise RuntimeError("Embedding 模型没有使用 GPU，请检查 CUDA/cuDNN 运行库。")

    return _model


def embed_texts(texts: list[str]) -> list[list[float]]:
    """把多段文本转换为可写入向量库的普通 Python 列表。"""
    if not texts:
        return []

    model = get_embedding_model()
    from services.embedding_tokens import token_count, TOKEN_LIMIT
    if any(token_count(text) > TOKEN_LIMIT for text in texts):
        raise ValueError('Embedding 输入超出窗口，请使用Token安全切分后重新建立索引')
    return [vector.tolist() for vector in model.embed(texts)]


def embed_query(text: str) -> list[float]:
    """把用户的问题转换为一个 512 维查询向量。"""
    from services.embedding_tokens import fitting_prefix, TOKEN_LIMIT
    return embed_texts([fitting_prefix(text, TOKEN_LIMIT)])[0]
