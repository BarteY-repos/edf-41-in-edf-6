"""Run independent build jobs (one map, one weather pair) in separate processes, results in the order of the jobs.

The number of processes follows the machine: one per physical core that this process may use, and no more than the free
memory allows. EDF_BUILD_WORKERS sets it by hand (1 = one after the other, no extra processes). The number never changes
the output, only the time.
"""
import ctypes
import os
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from multiprocessing import get_context

MAX_PROCESSES = 61  # limit of ProcessPoolExecutor on Windows
BLAS_THREADS = ('OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'OMP_NUM_THREADS')


class _Core(ctypes.Structure):
    """SYSTEM_LOGICAL_PROCESSOR_INFORMATION"""
    _fields_ = [('mask', ctypes.c_size_t), ('relationship', ctypes.c_int), ('data', ctypes.c_ulonglong * 2)]


def _windows_cores():
    """Physical cores this process may run on, or None."""
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    allowed, system = ctypes.c_size_t(), ctypes.c_size_t()
    if not kernel.GetProcessAffinityMask(ctypes.c_void_p(kernel.GetCurrentProcess()),
                                         ctypes.byref(allowed), ctypes.byref(system)):
        return None
    size = ctypes.c_ulong(0)
    kernel.GetLogicalProcessorInformation(None, ctypes.byref(size))
    if not size.value:
        return None
    rows = (_Core * (size.value // ctypes.sizeof(_Core)))()
    if not kernel.GetLogicalProcessorInformation(rows, ctypes.byref(size)):
        return None
    # The mask is 0 for a process that spans several processor groups (more than 64 logical CPUs).
    return sum(1 for row in rows if row.relationship == 0 and (not allowed.value or row.mask & allowed.value)) or None


def core_count():
    cores = None
    if os.name == 'nt':
        try:
            cores = _windows_cores()
        except (OSError, AttributeError):
            pass
    return max(1, cores or os.cpu_count() or 1)


def has_avx2():
    return os.name == 'nt' and bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(40))  # PF_AVX2_INSTRUCTIONS_AVAILABLE


def pin_numpy(env):
    """Same numbers on every CPU: numpy's OpenBLAS picks its code by CPU model and the last bit of a matrix product can
    differ, which the hash checks of the active NAV stages reject. The AVX2 code runs on all CPUs that have AVX2."""
    if has_avx2():
        env.setdefault('OPENBLAS_CORETYPE', 'Haswell')


def _free_gb():
    class Status(ctypes.Structure):
        _fields_ = [('length', ctypes.c_ulong), ('load', ctypes.c_ulong)] + [
            (name, ctypes.c_ulonglong) for name in ('total', 'free', 'a', 'b', 'c', 'd', 'e')]
    if os.name != 'nt':
        return None
    status = Status(length=ctypes.sizeof(Status))
    return status.free / 2**30 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)) else None


def worker_count(jobs, gb_per_job=3.0):
    chosen = os.environ.get('EDF_BUILD_WORKERS', '').strip()
    if chosen:
        if not chosen.isdigit() or int(chosen) < 1:
            raise ValueError(f'EDF_BUILD_WORKERS must be a whole number from 1, not {chosen!r}')
        limit = int(chosen)
    else:
        limit = core_count()
        free = _free_gb()
        if free is not None:
            limit = min(limit, int(free / gb_per_job))
    return max(1, min(limit, jobs, MAX_PROCESSES))


@contextmanager
def _one_blas_thread():
    """The processes already fill the cores; numpy must not start a thread per core in each of them."""
    added = [name for name in BLAS_THREADS if name not in os.environ]
    os.environ.update(dict.fromkeys(added, '1'))
    try:
        yield
    finally:
        for name in added:
            os.environ.pop(name, None)


def run(function, jobs, gb_per_job=3.0):
    """[function(*job) for job in jobs]; a failed job raises here, as in a plain loop."""
    jobs = list(jobs)
    workers = worker_count(len(jobs), gb_per_job)
    if workers == 1:
        for job in jobs:
            yield function(*job)
        return
    with _one_blas_thread(), ProcessPoolExecutor(max_workers=workers, mp_context=get_context('spawn')) as pool:
        futures = [pool.submit(function, *job) for job in jobs]
        try:
            for future in futures:
                yield future.result()
        except BaseException:
            pool.shutdown(wait=False, cancel_futures=True)
            raise
