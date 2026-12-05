"""Memory guard for runs that load a time-indexed MILP. The 1590-route models of the original MILP have up to
10.2 billion nonzeros. A solver needs at least B bytes per nonzero just to hold the matrix: 12 for a sparse
matrix of 8-byte values and 4-byte indices (CPLEX), 24 for CP-SAT, since OR-Tools keeps the MILP and its CP-SAT
copy. If that lower bound already exceeds the memory of the job, the run is recorded as MEMORY_LIMIT with the
exact count, instead of spending hours writing and loading a model that cannot fit."""
import os


def mem_limit_bytes():
    v = os.environ.get("SLURM_MEM_PER_NODE")            # MB, set by sbatch --mem
    if v and v.isdigit():
        return int(v) * 1024 ** 2
    for p in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        try:
            s = open(p).read().strip()
            if s.isdigit() and int(s) < 1 << 60:
                return int(s)
        except OSError:
            pass
    return None


def check(builder, inst, rd, key, bytes_per_nnz):
    """None if the run may proceed, else a dict describing why the model cannot fit."""
    lim = mem_limit_bytes()
    if lim is None:
        return None
    info = builder(inst, rd, key, dry=True)
    need = bytes_per_nnz * info["nnz"]
    if need <= lim:
        return None
    return {"status": "MEMORY_LIMIT", "rows": info["rows"], "cols": info["cols"], "nnz": info["nnz"],
            "bytes_per_nnz_lower_bound": bytes_per_nnz, "min_gb_needed": round(need / 1024 ** 3, 1),
            "mem_limit_gb": round(lim / 1024 ** 3, 1)}
