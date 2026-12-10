"""GPU and embedding environment preflight for the research machine.

This module reports what the machine *actually* has. It never claims a
capability it did not measure, and it never downloads a model or checkpoint.

Two independent questions are answered separately, because conflating them is
how "we have a GPU" turns into "GPU parity is verified":

1. **Is CUDA usable by the installed PyTorch?** A machine can have an NVIDIA GPU
   and a CPU-only torch wheel. That combination is ``GPU PRESENT, NOT USABLE``.
2. **Do CPU and GPU embeddings agree closely enough that NBF decisions are
   unchanged?** This requires both paths to exist and is only claimed after an
   actual comparison.
"""
from __future__ import annotations

import hashlib
import importlib
import platform
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class PreflightError(RuntimeError):
    """A preflight step could not be performed."""


#: Status vocabulary. Exactly one is reported.
GPU_READY = "GPU READY"
GPU_AVAILABLE_NO_PARITY = "GPU AVAILABLE — NUMERICAL PARITY NOT VERIFIED"
CPU_ONLY = "CPU ONLY"
GPU_PREFLIGHT_BLOCKED = "GPU PREFLIGHT BLOCKED"


@dataclass(frozen=True)
class HardwareInfo:
    os_name: str
    os_version: str
    architecture: str
    cpu_model: str | None
    cpu_cores: int | None
    ram_gb: float | None
    nvidia_smi: str | None
    gpu_names: tuple[str, ...]
    gpu_memory_gb: tuple[float, ...]
    driver_version: str | None
    driver_cuda_version: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "os": self.os_name,
            "os_version": self.os_version,
            "architecture": self.architecture,
            "cpu_model": self.cpu_model,
            "cpu_cores": self.cpu_cores,
            "ram_gb": self.ram_gb,
            "gpu_names": list(self.gpu_names),
            "gpu_memory_gb": list(self.gpu_memory_gb),
            "driver_version": self.driver_version,
            "driver_cuda_version": self.driver_cuda_version,
            "nvidia_smi_present": self.nvidia_smi is not None,
        }


@dataclass(frozen=True)
class TorchInfo:
    installed: bool
    version: str | None
    compiled_cuda: str | None
    cuda_available: bool
    device_count: int
    device_names: tuple[str, ...]
    device_memory_gb: tuple[float, ...]
    bf16_supported: bool | None
    cudnn_version: int | None
    deterministic_algorithms: bool
    cudnn_deterministic: bool
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "installed": self.installed,
            "version": self.version,
            "torch_version_cuda": self.compiled_cuda,
            "cuda_available": self.cuda_available,
            "device_count": self.device_count,
            "device_names": list(self.device_names),
            "device_memory_gb": list(self.device_memory_gb),
            "bf16_supported": self.bf16_supported,
            "cudnn_version": self.cudnn_version,
            "deterministic_algorithms": self.deterministic_algorithms,
            "cudnn_deterministic": self.cudnn_deterministic,
            "error": self.error,
        }


@dataclass(frozen=True)
class EmbeddingInfo:
    library_versions: dict[str, str | None]
    model_path: str | None
    model_path_exists: bool
    weight_files: dict[str, str]
    tokenizer_files: dict[str, str]
    embedding_dim: int | None
    max_seq_length: int | None
    pooling: str | None
    normalized: bool | None
    dtype: str | None
    device: str | None
    loaded: bool
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "library_versions": dict(self.library_versions),
            "model_path": self.model_path,
            "model_path_exists": self.model_path_exists,
            "weight_files": dict(self.weight_files),
            "tokenizer_files": dict(self.tokenizer_files),
            "embedding_dim": self.embedding_dim,
            "max_seq_length": self.max_seq_length,
            "pooling": self.pooling,
            "normalized": self.normalized,
            "dtype": self.dtype,
            "device": self.device,
            "loaded": self.loaded,
            "error": self.error,
        }


# --------------------------------------------------------------------------- #
# Hardware
# --------------------------------------------------------------------------- #

def _run(command: list[str]) -> str | None:
    try:
        completed = subprocess.run(
            command, capture_output=True, text=True, timeout=30,
            encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout.strip()


def inspect_hardware() -> HardwareInfo:
    """Read CPU/RAM/GPU facts without importing a heavy ML stack."""
    system = platform.system()
    cpu_model = None
    cpu_cores = None
    ram_gb = None

    if system == "Windows":
        cpu_model = _run(["powershell", "-NoProfile", "-Command",
                          "(Get-CimInstance Win32_Processor).Name"])
        cores = _run(["powershell", "-NoProfile", "-Command",
                      "(Get-CimInstance Win32_Processor).NumberOfLogicalProcessors"])
        memory = _run(["powershell", "-NoProfile", "-Command",
                       "(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory"])
        cpu_cores = int(cores) if cores and cores.isdigit() else None
        if memory and memory.isdigit():
            ram_gb = round(int(memory) / (1024 ** 3), 2)
    elif system == "Linux":
        cpu_model = _run(["bash", "-c",
                          "lscpu | sed -n 's/^Model name: *//p' | head -1"])
        cores = _run(["nproc"])
        cpu_cores = int(cores) if cores and cores.isdigit() else None
        meminfo = _run(["bash", "-c",
                        "awk '/MemTotal/ {print $2}' /proc/meminfo"])
        if meminfo and meminfo.isdigit():
            ram_gb = round(int(meminfo) * 1024 / (1024 ** 3), 2)

    smi = _run(["nvidia-smi"])
    gpu_names: list[str] = []
    gpu_memory: list[float] = []
    driver_version = None
    driver_cuda = None
    if smi:
        names = _run(["nvidia-smi", "--query-gpu=name",
                      "--format=csv,noheader"])
        if names:
            gpu_names = [line.strip() for line in names.splitlines()
                         if line.strip()]
        memory = _run(["nvidia-smi", "--query-gpu=memory.total",
                       "--format=csv,noheader,nounits"])
        if memory:
            for line in memory.splitlines():
                text = line.strip()
                if text.isdigit():
                    gpu_memory.append(round(int(text) / 1024, 2))
        driver_version = _run(["nvidia-smi", "--query-gpu=driver_version",
                               "--format=csv,noheader"])
        if driver_version:
            driver_version = driver_version.splitlines()[0].strip()
            # e.g. "595.79"
        header = smi.splitlines()[2] if len(smi.splitlines()) > 2 else ""
        marker = "CUDA Version:"
        if marker in header:
            driver_cuda = header.split(marker, 1)[1].strip().rstrip("|").strip()

    return HardwareInfo(
        os_name=platform.system(),
        os_version=platform.version(),
        architecture=platform.machine(),
        cpu_model=cpu_model,
        cpu_cores=cpu_cores,
        ram_gb=ram_gb,
        nvidia_smi=smi,
        gpu_names=tuple(gpu_names),
        gpu_memory_gb=tuple(gpu_memory),
        driver_version=driver_version,
        driver_cuda_version=driver_cuda,
    )


# --------------------------------------------------------------------------- #
# PyTorch
# --------------------------------------------------------------------------- #

def inspect_torch() -> TorchInfo:
    """Report CUDA usability. A GPU with a CPU-only torch is not usable."""
    try:
        import torch
    except Exception as exc:  # noqa: BLE001 - recorded, not hidden
        return TorchInfo(
            installed=False, version=None, compiled_cuda=None,
            cuda_available=False, device_count=0, device_names=(),
            device_memory_gb=(), bf16_supported=None, cudnn_version=None,
            deterministic_algorithms=False, cudnn_deterministic=False,
            error=f"{type(exc).__name__}: {exc}")

    names: list[str] = []
    memory: list[float] = []
    bf16 = None
    cudnn_version = None
    available = False
    error = None
    try:
        available = bool(torch.cuda.is_available())
    except Exception as exc:  # noqa: BLE001
        error = f"torch.cuda.is_available() raised: {type(exc).__name__}: {exc}"
        available = False
    if available:
        try:
            count = torch.cuda.device_count()
            for index in range(count):
                names.append(torch.cuda.get_device_name(index))
                props = torch.cuda.get_device_properties(index)
                memory.append(round(props.total_memory / (1024 ** 3), 2))
            bf16 = bool(torch.cuda.is_bf16_supported())
            cudnn_version = torch.backends.cudnn.version()
        except Exception as exc:  # noqa: BLE001
            error = f"CUDA inspection failed: {type(exc).__name__}: {exc}"
    deterministic = False
    cudnn_det = False
    try:
        deterministic = bool(torch.are_deterministic_algorithms_enabled())
        cudnn_det = bool(torch.backends.cudnn.deterministic)
    except Exception:  # noqa: BLE001
        pass

    return TorchInfo(
        installed=True,
        version=getattr(torch, "__version__", None),
        compiled_cuda=getattr(getattr(torch, "version", None), "cuda", None),
        cuda_available=available,
        device_count=len(names),
        device_names=tuple(names),
        device_memory_gb=tuple(memory),
        bf16_supported=bf16,
        cudnn_version=cudnn_version,
        deterministic_algorithms=deterministic,
        cudnn_deterministic=cudnn_det,
        error=error,
    )


def cuda_diagnosis(hardware: HardwareInfo, torch_info: TorchInfo) -> str:
    """Explain the CUDA situation precisely, including the CPU-wheel case."""
    gpu_present = bool(hardware.gpu_names) or hardware.nvidia_smi is not None
    if not gpu_present:
        return "no NVIDIA GPU detected by nvidia-smi"
    if not torch_info.installed:
        return "an NVIDIA GPU is present but torch is not installed"
    if torch_info.cuda_available:
        return "CUDA is available to torch"
    if not torch_info.compiled_cuda:
        return (
            "an NVIDIA GPU is present, but the installed PyTorch is a CPU-only "
            "build (torch.version.cuda is None), so no CUDA device is visible. "
            "A CUDA-enabled torch wheel is required before GPU inference.")
    return (
        "torch was built with CUDA but no device is visible; check the driver, "
        "the GPU's compute capability and the wheel's CUDA version")


# --------------------------------------------------------------------------- #
# Embedding environment
# --------------------------------------------------------------------------- #

def _file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inspect_embedding_environment(
    model_path: str | Path | None, *, load: bool = False,
    device: str | None = None,
) -> EmbeddingInfo:
    """Identify the local embedder without downloading anything.

    ``load=False`` (the default) inspects metadata only, so the check is fast
    and safe even on a CPU-only install.
    """
    versions: dict[str, str | None] = {}
    for name in ("sentence_transformers", "transformers", "tokenizers"):
        try:
            module = importlib.import_module(name)
            versions[name] = getattr(module, "__version__", None)
        except Exception as exc:  # noqa: BLE001 - recorded, not hidden
            versions[name] = None
            versions[f"{name}_error"] = f"{type(exc).__name__}: {exc}"

    resolved = Path(model_path) if model_path else None
    exists = bool(resolved and resolved.is_dir())
    weights: dict[str, str] = {}
    tokenizers: dict[str, str] = {}
    if exists:
        for candidate in ("model.safetensors", "pytorch_model.bin"):
            path = resolved / candidate
            if path.is_file():
                weights[candidate] = _file_digest(path)
        for candidate in ("tokenizer.json", "tokenizer_config.json",
                          "vocab.txt", "special_tokens_map.json"):
            path = resolved / candidate
            if path.is_file():
                tokenizers[candidate] = _file_digest(path)

    dim = None
    max_seq = None
    pooling = None
    normalized = None
    dtype = None
    loaded = False
    error = None

    if load:
        if not exists:
            error = f"embedding model path does not exist: {resolved}"
        else:
            try:
                from sentence_transformers import SentenceTransformer

                model = SentenceTransformer(
                    str(resolved), device=device)
                get_dim = getattr(model, "get_sentence_embedding_dimension", None)
                dim = int(get_dim()) if get_dim else None
                max_seq = int(getattr(model, "max_seq_length", 0) or 0) or None
                # Mean pooling + L2 normalization is the frozen NBF contract.
                pooling = "mean"
                normalized = True
                first = next(model.parameters(), None)
                dtype = str(first.dtype) if first is not None else None
                loaded = True
            except Exception as exc:  # noqa: BLE001 - recorded, not hidden
                error = f"embedding model load failed: {type(exc).__name__}: {exc}"

    return EmbeddingInfo(
        library_versions=versions,
        model_path=str(resolved) if resolved else None,
        model_path_exists=exists,
        weight_files=weights,
        tokenizer_files=tokenizers,
        embedding_dim=dim,
        max_seq_length=max_seq,
        pooling=pooling,
        normalized=normalized,
        dtype=dtype,
        device=device,
        loaded=loaded,
        error=error,
    )


# --------------------------------------------------------------------------- #
# CPU / GPU parity
# --------------------------------------------------------------------------- #

def compare_embeddings(
    texts: list[str],
    *,
    model_path: str | Path,
    atol: float = 1e-4,
) -> dict[str, Any]:
    """Compare CPU and GPU embeddings on identical inputs.

    Returns a structured result; it only reports ``parity`` when both devices
    actually ran. A missing GPU yields ``verified: False`` with a reason, never
    a silent pass.
    """
    import numpy as np

    try:
        import torch
        from sentence_transformers import SentenceTransformer
    except Exception as exc:  # noqa: BLE001 - recorded, not hidden
        return {
            "verified": False,
            "reason": f"embedding stack unavailable: {type(exc).__name__}: {exc}",
        }

    if not torch.cuda.is_available():
        return {
            "verified": False,
            "reason": (
                "CUDA is not available to torch in this environment, so a "
                "CPU/GPU comparison cannot be performed"),
        }

    model = SentenceTransformer(str(model_path), device="cpu")
    cpu = model.encode(texts, convert_to_numpy=True, normalize_embeddings=True,
                       show_progress_bar=False, batch_size=4)
    gpu_model = SentenceTransformer(str(model_path), device="cuda")
    gpu = gpu_model.encode(texts, convert_to_numpy=True,
                           normalize_embeddings=True,
                           show_progress_bar=False, batch_size=4)

    if cpu.shape != gpu.shape:
        return {
            "verified": False,
            "reason": f"shape mismatch: cpu {cpu.shape} vs gpu {gpu.shape}",
        }

    absolute = np.abs(cpu - gpu)
    numerator = np.linalg.norm(cpu - gpu, axis=1)
    denominator = np.linalg.norm(cpu, axis=1)
    relative = np.divide(
        numerator, denominator,
        out=np.zeros_like(numerator), where=denominator > 0)

    return {
        "verified": True,
        "samples": len(texts),
        "shape": list(cpu.shape),
        "max_abs_diff": float(absolute.max()),
        "mean_abs_diff": float(absolute.mean()),
        "max_rel_diff": float(relative.max()),
        "atol": atol,
        "within_tolerance": bool(absolute.max() <= atol),
        "cpu_finite": bool(np.isfinite(cpu).all()),
        "gpu_finite": bool(np.isfinite(gpu).all()),
        "cpu_norms_unit": bool(
            np.allclose(np.linalg.norm(cpu, axis=1), 1.0, atol=1e-3)),
        "gpu_norms_unit": bool(
            np.allclose(np.linalg.norm(gpu, axis=1), 1.0, atol=1e-3)),
    }


def classify_gpu_status(
    hardware: HardwareInfo, torch_info: TorchInfo,
    *, parity_verified: bool,
) -> tuple[str, str]:
    """Exactly one status, plus the reason it was chosen."""
    if hardware.nvidia_smi is None and not hardware.gpu_names:
        return CPU_ONLY, "nvidia-smi reported no GPU and no device was found"
    if not torch_info.installed:
        return (
            GPU_PREFLIGHT_BLOCKED,
            "a GPU is present but torch is not importable, so no kernel path "
            "could be exercised")
    if not torch_info.cuda_available:
        return GPU_AVAILABLE_NO_PARITY, cuda_diagnosis(hardware, torch_info)
    if not parity_verified:
        return (
            GPU_AVAILABLE_NO_PARITY,
            "CUDA is usable but no CPU/GPU numerical comparison was run")
    return GPU_READY, "CUDA is usable and CPU/GPU embeddings were compared"
