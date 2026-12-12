"""GPUs of a cluster node, and a CUDA backend that needs only the NVIDIA driver.

`list_gpus()` asks `nvidia-smi` (or the driver) which GPUs there are. `CudaBatchLTI` advances many instances of a
discrete linear state-space system

    x[k+1] = Ad x[k] + Bd u[k]          y[k+1] = C x[k+1] + D u[k]

one instance per GPU thread. The kernel is PTX written here and compiled by the driver when it is loaded
(`cuModuleLoadData`), so no CUDA toolkit, NVRTC, CuPy or PyTorch is needed: `libcuda` is enough. `NumpyBatchLTI`
does the same on the CPU and is the reference the CUDA results are compared with.
"""
from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import threading
from dataclasses import dataclass
from typing import Any

import numpy as np


@dataclass(frozen=True)
class GpuDevice:
    index: int
    name: str
    uuid: str = ""
    memory_total: int = 0
    memory_used: int = 0
    utilization: int = 0
    compute_capability: str = ""

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


def list_gpus() -> list[GpuDevice]:
    """The node's NVIDIA GPUs (indices as nvidia-smi and CUDA_DEVICE_ORDER=PCI_BUS_ID number them)."""
    smi = shutil.which("nvidia-smi")
    if smi:
        try:
            out = subprocess.run(
                [smi, "--query-gpu=index,name,uuid,memory.total,memory.used,utilization.gpu,compute_cap",
                 "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10, check=True).stdout
            gpus = []
            for line in out.strip().splitlines():
                parts = [part.strip() for part in line.split(",")]
                if len(parts) < 7:
                    continue
                number = lambda text: int(float(text)) if text.replace(".", "", 1).isdigit() else 0  # noqa: E731
                gpus.append(GpuDevice(int(parts[0]), parts[1], parts[2], number(parts[3]) << 20, number(parts[4]) << 20,
                                      number(parts[5]), parts[6]))
            return gpus
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
    try:
        driver = CudaDriver()
    except OSError:
        return []
    return [GpuDevice(i, driver.device_name(i), memory_total=driver.device_memory(i),
                      compute_capability="%d.%d" % driver.compute_capability(i)) for i in range(driver.device_count())]


# ----------------------------------------------------------------------------------------------------------------------
# CUDA driver API through ctypes

class CudaError(RuntimeError):
    pass


class CudaDriver:
    _lib = None
    _init_lock = threading.Lock()

    def __init__(self) -> None:
        with CudaDriver._init_lock:                    # nodes open adapters from several threads at once
            self._load()
        self.lib = CudaDriver._lib

    @classmethod
    def _load(cls) -> None:
        if CudaDriver._lib is None:
            # GPU indices follow nvidia-smi (PCI bus order), not CUDA's default fastest-first order.
            os.environ.setdefault("CUDA_DEVICE_ORDER", "PCI_BUS_ID")
            names = ["libcuda.so.1", "libcuda.so", "nvcuda.dll", "libcuda.dylib"]
            last: OSError | None = None
            lib = None
            for name in names:
                try:
                    lib = ctypes.CDLL(name)
                    break
                except OSError as error:
                    last = error
            if lib is None:
                raise OSError(f"CUDA driver library not found: {last}")
            code = lib.cuInit(0)
            if code != 0:
                raise CudaError(f"cuInit failed: {code}")
            CudaDriver._lib = lib                      # published only once initialised

    def _check(self, code: int, what: str) -> None:
        if code != 0:
            text = ctypes.c_char_p()
            try:
                CudaDriver._lib.cuGetErrorString(code, ctypes.byref(text))
            except AttributeError:
                pass
            raise CudaError(f"{what} failed: {code} {text.value.decode() if text.value else ''}".strip())

    def device_count(self) -> int:
        count = ctypes.c_int()
        self._check(self.lib.cuDeviceGetCount(ctypes.byref(count)), "cuDeviceGetCount")
        return count.value

    def device(self, index: int) -> ctypes.c_int:
        device = ctypes.c_int()
        self._check(self.lib.cuDeviceGet(ctypes.byref(device), index), "cuDeviceGet")
        return device

    def device_name(self, index: int) -> str:
        buffer = ctypes.create_string_buffer(256)
        self._check(self.lib.cuDeviceGetName(buffer, 256, self.device(index)), "cuDeviceGetName")
        return buffer.value.decode()

    def device_memory(self, index: int) -> int:
        size = ctypes.c_size_t()
        self._check(self.lib.cuDeviceTotalMem_v2(ctypes.byref(size), self.device(index)), "cuDeviceTotalMem")
        return size.value

    def compute_capability(self, index: int) -> tuple[int, int]:
        major, minor = ctypes.c_int(), ctypes.c_int()
        device = self.device(index)
        self._check(self.lib.cuDeviceGetAttribute(ctypes.byref(major), 75, device), "cuDeviceGetAttribute")
        self._check(self.lib.cuDeviceGetAttribute(ctypes.byref(minor), 76, device), "cuDeviceGetAttribute")
        return major.value, minor.value


class CudaContext:
    """The primary context of one GPU, made current on the calling thread for every operation."""

    def __init__(self, index: int = 0) -> None:
        self.driver = CudaDriver()
        self.index = index
        self.lib = self.driver.lib
        self.device = self.driver.device(index)
        self.context = ctypes.c_void_p()
        self.driver._check(self.lib.cuDevicePrimaryCtxRetain(ctypes.byref(self.context), self.device),
                           "cuDevicePrimaryCtxRetain")
        self.lib.cuMemAlloc_v2.argtypes = [ctypes.POINTER(ctypes.c_uint64), ctypes.c_size_t]
        self.lib.cuMemcpyHtoD_v2.argtypes = [ctypes.c_uint64, ctypes.c_void_p, ctypes.c_size_t]
        self.lib.cuMemcpyDtoH_v2.argtypes = [ctypes.c_void_p, ctypes.c_uint64, ctypes.c_size_t]
        self.lib.cuMemFree_v2.argtypes = [ctypes.c_uint64]
        self._allocations: list[int] = []

    def make_current(self) -> None:
        self.driver._check(self.lib.cuCtxSetCurrent(self.context), "cuCtxSetCurrent")

    def alloc(self, nbytes: int) -> int:
        self.make_current()
        pointer = ctypes.c_uint64()
        self.driver._check(self.lib.cuMemAlloc_v2(ctypes.byref(pointer), max(8, nbytes)), "cuMemAlloc")
        self._allocations.append(pointer.value)
        return pointer.value

    def upload(self, pointer: int, array: np.ndarray) -> None:
        array = np.ascontiguousarray(array)
        self.make_current()
        self.driver._check(self.lib.cuMemcpyHtoD_v2(pointer, array.ctypes.data, array.nbytes), "cuMemcpyHtoD")

    def download(self, pointer: int, array: np.ndarray) -> np.ndarray:
        self.make_current()
        self.driver._check(self.lib.cuMemcpyDtoH_v2(array.ctypes.data, pointer, array.nbytes), "cuMemcpyDtoH")
        return array

    def load_ptx(self, ptx: str, function: str) -> ctypes.c_void_p:
        self.make_current()
        module = ctypes.c_void_p()
        log = ctypes.create_string_buffer(8192)
        # JIT options: CU_JIT_ERROR_LOG_BUFFER (5), CU_JIT_ERROR_LOG_BUFFER_SIZE_BYTES (6)
        options = (ctypes.c_int * 2)(5, 6)
        values = (ctypes.c_void_p * 2)(ctypes.cast(log, ctypes.c_void_p), ctypes.c_void_p(8192))
        code = self.lib.cuModuleLoadDataEx(ctypes.byref(module), ctypes.c_char_p(ptx.encode()), 2, options, values)
        if code != 0:
            raise CudaError(f"PTX load failed ({code}): {log.value.decode(errors='replace')}")
        handle = ctypes.c_void_p()
        self.driver._check(self.lib.cuModuleGetFunction(ctypes.byref(handle), module, function.encode()),
                           "cuModuleGetFunction")
        return handle

    def launch(self, function: ctypes.c_void_p, grid: int, block: int, args: list[Any]) -> None:
        self.make_current()
        holders = [arg if isinstance(arg, ctypes._SimpleCData) else ctypes.c_uint64(arg) for arg in args]
        pointers = (ctypes.c_void_p * len(holders))(*[ctypes.cast(ctypes.pointer(h), ctypes.c_void_p) for h in holders])
        self.driver._check(self.lib.cuLaunchKernel(function, grid, 1, 1, block, 1, 1, 0, None, pointers, None),
                           "cuLaunchKernel")
        self.driver._check(self.lib.cuCtxSynchronize(), "cuCtxSynchronize")

    def close(self) -> None:
        if self.context is None:
            return
        try:
            self.make_current()
            for pointer in self._allocations:
                self.lib.cuMemFree_v2(pointer)
            self._allocations.clear()
            self.lib.cuDevicePrimaryCtxRelease_v2(self.device)
        finally:
            self.context = None


# One thread per instance. Matrices are row-major float64; per-instance matrices follow each other unless `shared`.
LTI_PTX = r"""
.version 6.0
.target sm_50
.address_size 64

.visible .entry lti_step(
    .param .u64 pX, .param .u64 pU, .param .u64 pA, .param .u64 pB,
    .param .u64 pC, .param .u64 pD, .param .u64 pY, .param .u64 pT,
    .param .u32 pN, .param .u32 pn, .param .u32 pm, .param .u32 pp,
    .param .u32 pshared, .param .u32 psteps)
{
    .reg .pred %p<8>;
    .reg .b32 %r<24>;
    .reg .b64 %rd<32>;
    .reg .f64 %fd<4>;

    ld.param.u64 %rd1, [pX];
    ld.param.u64 %rd2, [pU];
    ld.param.u64 %rd3, [pA];
    ld.param.u64 %rd4, [pB];
    ld.param.u64 %rd5, [pC];
    ld.param.u64 %rd6, [pD];
    ld.param.u64 %rd7, [pY];
    ld.param.u64 %rd8, [pT];
    ld.param.u32 %r1, [pN];
    ld.param.u32 %r2, [pn];
    ld.param.u32 %r3, [pm];
    ld.param.u32 %r4, [pp];
    ld.param.u32 %r5, [pshared];
    ld.param.u32 %r6, [psteps];

    mov.u32 %r7, %ctaid.x;
    mov.u32 %r8, %ntid.x;
    mov.u32 %r9, %tid.x;
    mad.lo.u32 %r10, %r7, %r8, %r9;
    setp.ge.u32 %p1, %r10, %r1;
    @%p1 bra DONE;

    mul.wide.u32 %rd9, %r10, %r2;
    shl.b64 %rd9, %rd9, 3;
    add.s64 %rd10, %rd1, %rd9;          // x of this instance
    add.s64 %rd11, %rd8, %rd9;          // scratch of this instance
    mul.wide.u32 %rd12, %r10, %r3;
    shl.b64 %rd12, %rd12, 3;
    add.s64 %rd13, %rd2, %rd12;         // u
    mul.wide.u32 %rd14, %r10, %r4;
    shl.b64 %rd14, %rd14, 3;
    add.s64 %rd15, %rd7, %rd14;         // y

    mov.u64 %rd16, %rd3;
    mov.u64 %rd17, %rd4;
    mov.u64 %rd18, %rd5;
    mov.u64 %rd19, %rd6;
    setp.ne.u32 %p2, %r5, 0;
    @%p2 bra MATS_DONE;
    mul.lo.u32 %r11, %r2, %r2;
    mul.wide.u32 %rd20, %r10, %r11;
    shl.b64 %rd20, %rd20, 3;
    add.s64 %rd16, %rd3, %rd20;
    mul.lo.u32 %r11, %r2, %r3;
    mul.wide.u32 %rd20, %r10, %r11;
    shl.b64 %rd20, %rd20, 3;
    add.s64 %rd17, %rd4, %rd20;
    mul.lo.u32 %r11, %r4, %r2;
    mul.wide.u32 %rd20, %r10, %r11;
    shl.b64 %rd20, %rd20, 3;
    add.s64 %rd18, %rd5, %rd20;
    mul.lo.u32 %r11, %r4, %r3;
    mul.wide.u32 %rd20, %r10, %r11;
    shl.b64 %rd20, %rd20, 3;
    add.s64 %rd19, %rd6, %rd20;
MATS_DONE:

    mov.u32 %r15, 0;
STEP_LOOP:
    setp.ge.u32 %p3, %r15, %r6;
    @%p3 bra OUTPUT;
    mov.u64 %rd21, %rd16;
    mov.u64 %rd22, %rd17;
    mov.u64 %rd23, %rd11;
    mov.u32 %r16, 0;
ROW_LOOP:
    setp.ge.u32 %p4, %r16, %r2;
    @%p4 bra COPY;
    mov.f64 %fd1, 0d0000000000000000;
    mov.u64 %rd24, %rd10;
    mov.u32 %r17, 0;
AX:
    setp.ge.u32 %p5, %r17, %r2;
    @%p5 bra AX_DONE;
    ld.global.f64 %fd2, [%rd21];
    ld.global.f64 %fd3, [%rd24];
    fma.rn.f64 %fd1, %fd2, %fd3, %fd1;
    add.s64 %rd21, %rd21, 8;
    add.s64 %rd24, %rd24, 8;
    add.u32 %r17, %r17, 1;
    bra AX;
AX_DONE:
    mov.u64 %rd24, %rd13;
    mov.u32 %r17, 0;
BU:
    setp.ge.u32 %p5, %r17, %r3;
    @%p5 bra BU_DONE;
    ld.global.f64 %fd2, [%rd22];
    ld.global.f64 %fd3, [%rd24];
    fma.rn.f64 %fd1, %fd2, %fd3, %fd1;
    add.s64 %rd22, %rd22, 8;
    add.s64 %rd24, %rd24, 8;
    add.u32 %r17, %r17, 1;
    bra BU;
BU_DONE:
    st.global.f64 [%rd23], %fd1;
    add.s64 %rd23, %rd23, 8;
    add.u32 %r16, %r16, 1;
    bra ROW_LOOP;
COPY:
    mov.u64 %rd23, %rd11;
    mov.u64 %rd24, %rd10;
    mov.u32 %r16, 0;
CP:
    setp.ge.u32 %p4, %r16, %r2;
    @%p4 bra STEP_NEXT;
    ld.global.f64 %fd2, [%rd23];
    st.global.f64 [%rd24], %fd2;
    add.s64 %rd23, %rd23, 8;
    add.s64 %rd24, %rd24, 8;
    add.u32 %r16, %r16, 1;
    bra CP;
STEP_NEXT:
    add.u32 %r15, %r15, 1;
    bra STEP_LOOP;

OUTPUT:
    mov.u64 %rd21, %rd18;
    mov.u64 %rd22, %rd19;
    mov.u64 %rd23, %rd15;
    mov.u32 %r16, 0;
OROW:
    setp.ge.u32 %p4, %r16, %r4;
    @%p4 bra DONE;
    mov.f64 %fd1, 0d0000000000000000;
    mov.u64 %rd24, %rd10;
    mov.u32 %r17, 0;
CX:
    setp.ge.u32 %p5, %r17, %r2;
    @%p5 bra CX_DONE;
    ld.global.f64 %fd2, [%rd21];
    ld.global.f64 %fd3, [%rd24];
    fma.rn.f64 %fd1, %fd2, %fd3, %fd1;
    add.s64 %rd21, %rd21, 8;
    add.s64 %rd24, %rd24, 8;
    add.u32 %r17, %r17, 1;
    bra CX;
CX_DONE:
    mov.u64 %rd24, %rd13;
    mov.u32 %r17, 0;
DU:
    setp.ge.u32 %p5, %r17, %r3;
    @%p5 bra DU_DONE;
    ld.global.f64 %fd2, [%rd22];
    ld.global.f64 %fd3, [%rd24];
    fma.rn.f64 %fd1, %fd2, %fd3, %fd1;
    add.s64 %rd22, %rd22, 8;
    add.s64 %rd24, %rd24, 8;
    add.u32 %r17, %r17, 1;
    bra DU;
DU_DONE:
    st.global.f64 [%rd23], %fd1;
    add.s64 %rd23, %rd23, 8;
    add.u32 %r16, %r16, 1;
    bra OROW;
DONE:
    ret;
}
"""


def _instance_matrices(matrix: np.ndarray, count: int) -> np.ndarray:
    """(rows, cols) shared or (count, rows, cols) per instance."""
    matrix = np.asarray(matrix, dtype=np.float64)
    return matrix if matrix.ndim == 2 else matrix.reshape(count, *matrix.shape[-2:])


class NumpyBatchLTI:
    backend = "numpy"

    def __init__(self, Ad, Bd, C, D, x0) -> None:
        self.x = np.array(x0, dtype=np.float64)
        self.count, self.n = self.x.shape
        self.Ad, self.Bd = _instance_matrices(Ad, self.count), _instance_matrices(Bd, self.count)
        self.C, self.D = _instance_matrices(C, self.count), _instance_matrices(D, self.count)

    def _apply(self, M: np.ndarray, v: np.ndarray) -> np.ndarray:
        return v @ M.T if M.ndim == 2 else np.einsum("kij,kj->ki", M, v)

    def step(self, u: np.ndarray, steps: int = 1) -> np.ndarray:
        u = np.asarray(u, dtype=np.float64).reshape(self.count, -1)
        for _ in range(steps):
            self.x = self._apply(self.Ad, self.x) + self._apply(self.Bd, u)
        return self._apply(self.C, self.x) + self._apply(self.D, u)

    def state(self) -> np.ndarray:
        return self.x.copy()

    def set_state(self, x: np.ndarray) -> None:
        self.x = np.array(x, dtype=np.float64).reshape(self.count, self.n)

    def close(self) -> None:
        pass


class CudaBatchLTI:
    backend = "cuda"
    BLOCK = 128

    def __init__(self, Ad, Bd, C, D, x0, device: int = 0) -> None:
        x0 = np.ascontiguousarray(x0, dtype=np.float64)
        self.count, self.n = x0.shape
        mats = [_instance_matrices(M, self.count) for M in (Ad, Bd, C, D)]
        self.shared = all(M.ndim == 2 for M in mats)
        if not self.shared:                            # all per instance (broadcast shared ones)
            mats = [M if M.ndim == 3 else np.broadcast_to(M, (self.count, *M.shape)) for M in mats]
        self.m = mats[1].shape[-1]
        self.p = mats[2].shape[-2]
        self.ctx = CudaContext(device)
        self.function = self.ctx.load_ptx(LTI_PTX, "lti_step")
        self.dx = self.ctx.alloc(x0.nbytes)
        self.dt = self.ctx.alloc(x0.nbytes)
        self.du = self.ctx.alloc(self.count * self.m * 8)
        self.dy = self.ctx.alloc(self.count * self.p * 8)
        self.dmats = []
        for M in mats:
            M = np.ascontiguousarray(M, dtype=np.float64)
            pointer = self.ctx.alloc(M.nbytes)
            self.ctx.upload(pointer, M)
            self.dmats.append(pointer)
        self.ctx.upload(self.dx, x0)
        self._y = np.empty((self.count, self.p))

    def step(self, u: np.ndarray, steps: int = 1) -> np.ndarray:
        u = np.ascontiguousarray(np.broadcast_to(np.asarray(u, dtype=np.float64).reshape(self.count, -1),
                                                 (self.count, self.m)))
        self.ctx.upload(self.du, u)
        grid = (self.count + self.BLOCK - 1) // self.BLOCK
        args = [self.dx, self.du, *self.dmats, self.dy, self.dt,
                ctypes.c_uint32(self.count), ctypes.c_uint32(self.n), ctypes.c_uint32(self.m), ctypes.c_uint32(self.p),
                ctypes.c_uint32(1 if self.shared else 0), ctypes.c_uint32(steps)]
        self.ctx.launch(self.function, grid, self.BLOCK, args)
        return self.ctx.download(self.dy, self._y).copy()

    def state(self) -> np.ndarray:
        return self.ctx.download(self.dx, np.empty((self.count, self.n)))

    def set_state(self, x: np.ndarray) -> None:
        self.ctx.upload(self.dx, np.ascontiguousarray(x, dtype=np.float64).reshape(self.count, self.n))

    def close(self) -> None:
        self.ctx.close()


def cuda_available() -> bool:
    try:
        return CudaDriver().device_count() > 0
    except (OSError, CudaError):
        return False


def make_batch_lti(Ad, Bd, C, D, x0, backend: str = "auto", device: int | None = None):
    """`cuda` (GPU `device`, default: the first GPU this process may see), `numpy`, or `auto`."""
    if device is None:
        device = 0
    if backend in ("auto", "cuda"):
        try:
            return CudaBatchLTI(Ad, Bd, C, D, x0, device=device)
        except (OSError, CudaError):
            if backend == "cuda":
                raise
    return NumpyBatchLTI(Ad, Bd, C, D, x0)


def discretize(A, B, h: float) -> tuple[np.ndarray, np.ndarray]:
    """Zero-order-hold discretisation: exp([[A, B], [0, 0]] h). A and B may be stacks (count, n, n) and
    (count, n, m); the exponentials are then computed as one batch."""
    A = np.asarray(A, dtype=np.float64)
    if A.ndim < 2:
        A = np.atleast_2d(A)
    n = A.shape[-1]
    B = np.asarray(B, dtype=np.float64)
    B = B.reshape(*A.shape[:-2], n, -1) if B.ndim == A.ndim else np.broadcast_to(B.reshape(n, -1), (*A.shape[:-2], n, B.size // n))
    m = B.shape[-1]
    M = np.zeros((*A.shape[:-2], n + m, n + m))
    M[..., :n, :n], M[..., :n, n:] = A, B
    try:
        from scipy.linalg import expm
        E = expm(M * h)
    except ImportError:
        E = np.stack([_expm(item) for item in (M * h).reshape(-1, n + m, n + m)]).reshape(M.shape)
    return E[..., :n, :n].copy(), E[..., :n, n:].copy()


def _expm(M: np.ndarray) -> np.ndarray:
    norm = np.linalg.norm(M, 1)
    squarings = max(0, int(np.ceil(np.log2(norm))) + 1) if norm > 0.5 else 0
    X = M / (2 ** squarings)
    result, term = np.eye(len(M)), np.eye(len(M))
    for k in range(1, 20):
        term = term @ X / k
        result = result + term
    for _ in range(squarings):
        result = result @ result
    return result


def visible_device_env(index: int | None) -> dict[str, str]:
    """Environment that pins a child process to one GPU (or hides all with None)."""
    env = {"CUDA_DEVICE_ORDER": "PCI_BUS_ID"}
    env["CUDA_VISIBLE_DEVICES"] = "" if index is None else str(index)
    return env


def physical_to_visible(index: int) -> int:
    """Device number inside this process for a node GPU index, honouring CUDA_VISIBLE_DEVICES."""
    visible = os.environ.get("CUDA_VISIBLE_DEVICES")
    if not visible:
        return index
    ids = [item.strip() for item in visible.split(",") if item.strip()]
    return ids.index(str(index)) if str(index) in ids else 0
