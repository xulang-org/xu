#!/usr/bin/env python3
"""End-to-end tests for Xu's M:N multi-core coroutine scheduler & thread-safe runtime."""

import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
XU = ROOT / "bin" / "xu"


def xu_env(work: Path, extra=None) -> dict:
    env = dict(
        os.environ,
        XU_ROOT=str(ROOT),
        XU_STDLIB_ROOT=str(ROOT / "src"),
        XU_CACHE=str(work / "cache"),
        XU_TASK_POLL="0",
    )
    if extra:
        env.update(extra)
    return env


def build_and_run(work: Path, name: str, source: str, extra_env=None, check=True):
    src = work / f"{name}.xu"
    exe = work / f"{name}_bin"
    src.write_text(source, encoding="utf-8")
    env = xu_env(work, extra_env)
    subprocess.run([str(XU), "build", str(src), "-o", str(exe)], env=env, check=True)
    return subprocess.run([str(exe)], env=env, text=True, capture_output=True, timeout=60, check=check)


def test_heap_and_ffi_multicore_stress(work: Path):
    src = r'''@main
pool #sync/pool

fn heap_worker(wid int, iters int, out chan int) {
    $m := map[string]int{}
    $acc := 0
    for i in 0:iters {
        s := "w" + str(wid) + "_" + str(i & 63)
        $arr := [i, i + 1, wid]
        arr.push(s.len)
        m[s] = i
        acc += (m[s] & 255) + arr[3]
    }
    out <- acc
}

fn main() int {
    np := pool.set_max_procs(4)
    if np < 2 {
        eprintln("expected >= 2 procs, got " + str(np))
        << 1
    }
    if pool.max_procs() != np {
        eprintln("max_procs mismatch")
        << 1
    }
    n_workers := 8
    iters := 3000
    ch := chan int{cap: 8}
    for w in 0:n_workers {
        xu heap_worker(w, iters, ch)
    }
    $total := 0
    for _ in 0:n_workers {
        total += <- ch
    }
    pool.stop_scheduler()
    if pool.max_procs() != 1 {
        eprintln("expected max_procs == 1 after stop, got " + str(pool.max_procs()))
        << 1
    }
    println("HEAP_STRESS_OK total=" + str(total))
    << 0
}
'''
    r1 = build_and_run(work, "heap_stress", src)
    assert "HEAP_STRESS_OK total=" in r1.stdout, r1.stdout + r1.stderr
    # Run once with single proc for deterministic checksum equivalence.
    src_1t = src.replace("pool.set_max_procs(4)", "1").replace("np < 2", "false").replace("pool.stop_scheduler()", "")
    r2 = build_and_run(work, "heap_stress_1t", src_1t, extra_env={"XU_PROCS": "1"})
    t4 = int(re.search(r"total=(\d+)", r1.stdout).group(1))
    t1 = int(re.search(r"total=(\d+)", r2.stdout).group(1))
    assert t4 == t1 and t4 > 0, (t4, t1)
    print(f"M:N heap+map+string stress (8 tasks x 3000 iters on 4 OS threads, total={t4}) PASS")


def test_default_multicore_zero_import(work: Path):
    src = r'''@main
#time

fn cpu_worker(wid int, iters int, out chan int) {
    $x := wid * 131 + 7
    $sum := 0
    for i in 0:iters {
        x = ((x * 1103515245 + 12345) >> 1) & 0x7FFFFFFF
        sum += x & 1023
    }
    out <- sum
}

fn main() int {
    n_tasks := 8
    iters := 10000000
    ch := chan int{cap: 8}
    t0 := time.now()
    for w in 0:n_tasks {
        xu cpu_worker(w, iters, ch)
    }
    $total := 0
    for _ in 0:n_tasks {
        total += <- ch
    }
    dt_ns := time.now() - t0
    println("TOTAL=" + str(total) + " NS=" + str(dt_ns))
    << 0
}
'''
    exe = work / "default_mt_bin"
    sfile = work / "default_mt.xu"
    sfile.write_text(src, encoding="utf-8")
    subprocess.run([str(XU), "build", str(sfile), "-o", str(exe)], env=xu_env(work), check=True)

    env1 = xu_env(work, {"XU_PROCS": "1"})
    envd = xu_env(work)
    envd.pop("XU_PROCS", None)
    r1 = subprocess.run([str(exe)], env=env1, text=True, capture_output=True, timeout=60, check=True)
    rd = subprocess.run([str(exe)], env=envd, text=True, capture_output=True, timeout=60, check=True)

    m1 = re.search(r"TOTAL=(\d+) NS=(\d+)", r1.stdout)
    md = re.search(r"TOTAL=(\d+) NS=(\d+)", rd.stdout)
    assert m1 and md, (r1.stdout, rd.stdout)
    tot1, ns1 = int(m1.group(1)), int(m1.group(2))
    totd, nsd = int(md.group(1)), int(md.group(2))
    assert tot1 == totd and tot1 > 0, (tot1, totd)
    sp = ns1 / max(nsd, 1)
    print(f"[Default zero-import xu CPU speedup] 1-core={ns1/1e6:.1f}ms vs default-multicore={nsd/1e6:.1f}ms ({sp:.2f}x)")
    assert sp > 2.0, sp


def test_multicore_xu_task_speedup(work: Path):
    src = r'''@main
pool #sync/pool
#time

fn cpu_worker(wid int, iters int, out chan int) {
    $x := wid * 131 + 7
    $sum := 0
    for i in 0:iters {
        x = ((x * 1103515245 + 12345) >> 1) & 0x7FFFFFFF
        sum += x & 1023
    }
    out <- sum
}

fn main() int {
    np := pool.set_max_procs(0)
    n_tasks := 8
    iters := 8000000
    ch := chan int{cap: 8}
    t0 := time.now()
    for w in 0:n_tasks {
        xu cpu_worker(w, iters, ch)
    }
    $total := 0
    for _ in 0:n_tasks {
        total += <- ch
    }
    dt_ns := time.now() - t0
    pool.stop_scheduler()
    println("PROCS=" + str(np) + " TOTAL=" + str(total) + " NS=" + str(dt_ns))
    << 0
}
'''
    exe = work / "mn_speedup_bin"
    sfile = work / "mn_speedup.xu"
    sfile.write_text(src, encoding="utf-8")
    subprocess.run([str(XU), "build", str(sfile), "-o", str(exe)], env=xu_env(work), check=True)

    r1 = subprocess.run([str(exe)], env=xu_env(work, {"XU_PROCS": "1"}), text=True, capture_output=True, timeout=60, check=True)
    r4 = subprocess.run([str(exe)], env=xu_env(work, {"XU_PROCS": "4"}), text=True, capture_output=True, timeout=60, check=True)

    m1 = re.search(r"PROCS=(\d+) TOTAL=(\d+) NS=(\d+)", r1.stdout)
    m4 = re.search(r"PROCS=(\d+) TOTAL=(\d+) NS=(\d+)", r4.stdout)
    assert m1 and m4, (r1.stdout, r4.stdout)
    p1, tot1, ns1 = int(m1.group(1)), int(m1.group(2)), int(m1.group(3))
    p4, tot4, ns4 = int(m4.group(1)), int(m4.group(2)), int(m4.group(3))
    assert p1 == 1 and p4 == 4, (p1, p4)
    assert tot1 == tot4 and tot1 > 0, (tot1, tot4)
    sp = ns1 / max(ns4, 1)
    print(f"[M:N 8 green threads CPU speedup] 1-core={ns1/1e6:.1f}ms vs 4-core={ns4/1e6:.1f}ms ({sp:.2f}x)")
    assert sp > 2.0, sp


def test_channels_select_mutex_wg_stress(work: Path):
    src = r'''@main
pool #sync/pool
sync #sync

fn buf_producer(id int, n int, ch chan int) {
    for i in 0:n {
        ch <- (id * 10000 + i + 1)
    }
}

fn unbuf_producer(id int, n int, ch chan int) {
    for i in 0:n {
        ch <- (id * 10000 + i + 1)
    }
}

fn sel_producer(id int, n int, c0 chan int, c1 chan int, c2 chan int) {
    for i in 0:n {
        v := id * 10000 + i + 1
        which := i % 3
        if which == 0 {
            c0 <- v
        } else if which == 1 {
            c1 <- v
        } else {
            c2 <- v
        }
    }
}

fn mutex_wg_worker(n int, box chan int, wg sync.WaitGroup) {
    for _ in 0:n {
        v := <- box
        box <- (v + 1)
    }
    $w := wg
    w.done()
}

fn main() int {
    _ := pool.set_max_procs(4)

    // 1. 8 buffered producers -> main consumer (8 * 1000 = 8000 items)
    bch := chan int{cap: 16}
    for p in 0:8 { xu buf_producer(p, 1000, bch) }
    $bsum := 0
    for _ in 0:8000 { bsum += <- bch }

    // 2. 4 unbuffered producers -> main consumer (4 * 500 = 2000 items)
    uch := chan int{cap: 0}
    for p in 0:4 { xu unbuf_producer(p, 500, uch) }
    $usum := 0
    for _ in 0:2000 { usum += <- uch }

    // 3. 3-arm select across 3 producers (3 * 500 = 1500 items)
    s0 := chan int{cap: 4}
    s1 := chan int{cap: 4}
    s2 := chan int{cap: 4}
    for p in 0:3 { xu sel_producer(p, 500, s0, s1, s2) }
    $ssum := 0
    for _ in 0:1500 {
        select {
            v0 := <- s0 { ssum += v0 }
            v1 := <- s1 { ssum += v1 }
            v2 := <- s2 { ssum += v2 }
        }
    }

    // 4. Token channel lock + WaitGroup across 8 tasks x 1000 ops = 8000 increments
    box := chan int{cap: 1}
    box <- 0
    $wg := sync.wait_group()
    wg.add(8)
    for _ in 0:8 { xu mutex_wg_worker(1000, box, wg) }
    wg.wait_pending()
    cnt := <- box
    if cnt != 8000 {
        eprintln("mutex/wg count mismatch: " + str(cnt))
        << 1
    }

    pool.stop_scheduler()
    println("CHAN_SELECT_WG_OK bsum=" + str(bsum) + " usum=" + str(usum) + " ssum=" + str(ssum) + " cnt=" + str(cnt))
    << 0
}
'''
    r = build_and_run(work, "chan_select_wg", src)
    expected_bsum = sum(p * 10000 + i + 1 for p in range(8) for i in range(1000))
    expected_usum = sum(p * 10000 + i + 1 for p in range(4) for i in range(500))
    expected_ssum = sum(p * 10000 + i + 1 for p in range(3) for i in range(500))
    want = f"CHAN_SELECT_WG_OK bsum={expected_bsum} usum={expected_usum} ssum={expected_ssum} cnt=8000"
    assert want in r.stdout, (want, r.stdout + r.stderr)
    print("M:N buffered + unbuffered + 3-arm select + WaitGroup stress (19500 ops) PASS")


def test_preemption_and_drain(work: Path):
    src = r'''@main
pool #sync/pool
#ffi

fn busy_task(id int, out_ptr c_ptr) {
    $x := id + 1
    for i in 0:300000 {
        x = (x * 1664525 + 1013904223) & 0x7FFFFFFF
    }
    _ := atomic_add(out_ptr, 1)
    if x < 0 { println("neg") }
}

fn main() int {
    _ := pool.set_max_procs(4)
    $cnt := 0
    ptr := c_ptr(0)
    // Use an OS-visible atomic counter inside main stack? No, main returns before drain!
    // Use heap C memory via ffi.calloc so busy_task writes cleanly after main returns.
    unsafe {
        p := ffi.calloc(8)
        for i in 0:16 {
            xu busy_task(i, p)
        }
        // Poll wait loop? No, intentionally exit main WITHOUT waiting or calling stop_scheduler
        // to test task_drain(); print marker if heap survives, or run a second drain helper!
        println("MAIN_EXITING p_init=" + str(atomic_load(p)))
        _ = p
    }
    << 0
}
'''
    # Even simpler & cleaner observability: each busy_task println("TASK_DONE") during task_drain!
    src2 = r'''@main
pool #sync/pool

fn busy_task(id int) {
    $x := id + 1
    for _ in 0:400000 {
        x = (x * 1664525 + 1013904223) & 0x7FFFFFFF
    }
    println("TASK_DONE_" + str(id))
}

fn main() int {
    _ := pool.set_max_procs(4)
    for i in 0:16 {
        xu busy_task(i)
    }
    println("MAIN_EXITING")
    << 0
}
'''
    r = build_and_run(work, "drain_test", src2)
    assert "MAIN_EXITING\n" in r.stdout, r.stdout
    for i in range(16):
        assert f"TASK_DONE_{i}\n" in r.stdout, f"missing TASK_DONE_{i} in:\n{r.stdout}"
    print("M:N 16-task fair preemption & task_drain() PASS")


def test_deadlock_detection(work: Path):
    src_1t = r'''@main
fn main() int {
    ch := chan int{cap: 0}
    v := <- ch
    println(str(v))
    << 0
}
'''
    r1 = build_and_run(work, "deadlock_1t", src_1t, check=False)
    assert r1.returncode != 0 and "deadlock" in (r1.stdout + r1.stderr).lower(), (r1.returncode, r1.stdout, r1.stderr)

    src_mt = r'''@main
pool #sync/pool

fn blocked_peer(ch chan int) {
    _ := <- ch
}

fn main() int {
    _ := pool.set_max_procs(4)
    ch := chan int{cap: 0}
    xu blocked_peer(ch)
    _ := <- ch
    << 0
}
'''
    r2 = build_and_run(work, "deadlock_mt", src_mt, check=False)
    assert r2.returncode != 0 and "deadlock" in (r2.stdout + r2.stderr).lower(), (r2.returncode, r2.stdout, r2.stderr)
    print("Deadlock detection (1T & 4T M:N) PASS")


def test_targeted_channel_wake_no_thundering_herd(work: Path):
    src = r'''@main
#time

fn idle_waiter(ch chan int, done chan int) {
    _ := <- ch
    done <- 1
}

fn ping_pong(a chan int, b chan int, n int, done chan int) {
    for i in 0:n {
        v := <- a
        b <- (v + 1)
    }
    done <- 1
}

fn main() int {
    n_idle := 400
    $idles := []chan int{}
    idle_done := chan int{cap: n_idle}
    for _ in 0:n_idle {
        c := chan int{cap: 0}
        idles.push(c)
        xu idle_waiter(c, idle_done)
    }
    // Let idle waiters park on their own channel queues.
    a := chan int{cap: 0}
    b := chan int{cap: 0}
    pp_done := chan int{cap: 1}
    rounds := 10000
    t0 := time.now()
    xu ping_pong(a, b, rounds, pp_done)
    $acc := 0
    for i in 0:rounds {
        a <- i
        acc += <- b
    }
    _ := <- pp_done
    dt_ns := time.now() - t0
    for i in 0:n_idle {
        close(idles[i])
    }
    $closed_ok := 0
    for _ in 0:n_idle {
        closed_ok += <- idle_done
    }
    println("TARGETED_WAKE_OK acc=" + str(acc) + " closed=" + str(closed_ok) + " NS=" + str(dt_ns))
    << 0
}
'''
    r = build_and_run(work, "targeted_wake", src)
    expected_acc = sum(i + 1 for i in range(10000))
    m = re.search(r"TARGETED_WAKE_OK acc=(\d+) closed=(\d+) NS=(\d+)", r.stdout)
    assert m, r.stdout + r.stderr
    acc, closed_ok, dt_ns = int(m.group(1)), int(m.group(2)), int(m.group(3))
    assert acc == expected_acc and closed_ok == 400, (acc, expected_acc, closed_ok)
    print(f"[Targeted channel wake: 400 idle chans + 10k unbuf ping-pong] {dt_ns/1e6:.1f}ms PASS")
    assert dt_ns < 5_000_000_000, f"too slow ({dt_ns/1e6:.1f}ms), possible thundering herd"


def test_mcache_alloc_scaling(work: Path):
    src = r'''@main
#time

fn alloc_worker(wid int, iters int, out chan int) {
    $acc := 0
    for i in 0:iters {
        $arr := [i, i + 1, wid, i ^ wid]
        arr.push(i + 2)
        arr.push(i + 3)
        s := "k_" + str(wid) + "_" + str(i & 255)
        acc += arr[5] + s.len
    }
    out <- acc
}

fn main() int {
    n_tasks := 8
    iters := 60000
    ch := chan int{cap: 8}
    t0 := time.now()
    for w in 0:n_tasks {
        xu alloc_worker(w, iters, ch)
    }
    $total := 0
    for _ in 0:n_tasks {
        total += <- ch
    }
    dt_ns := time.now() - t0
    println("ALLOC_TOTAL=" + str(total) + " NS=" + str(dt_ns))
    << 0
}
'''
    exe = work / "mcache_scale_bin"
    sfile = work / "mcache_scale.xu"
    sfile.write_text(src, encoding="utf-8")
    subprocess.run([str(XU), "build", str(sfile), "-o", str(exe)], env=xu_env(work), check=True)
    r1 = subprocess.run([str(exe)], env=xu_env(work, {"XU_PROCS": "1"}), text=True, capture_output=True, timeout=60, check=True)
    r4 = subprocess.run([str(exe)], env=xu_env(work, {"XU_PROCS": "4"}), text=True, capture_output=True, timeout=60, check=True)
    m1 = re.search(r"ALLOC_TOTAL=(\d+) NS=(\d+)", r1.stdout)
    m4 = re.search(r"ALLOC_TOTAL=(\d+) NS=(\d+)", r4.stdout)
    assert m1 and m4, (r1.stdout, r4.stdout)
    tot1, ns1 = int(m1.group(1)), int(m1.group(2))
    tot4, ns4 = int(m4.group(1)), int(m4.group(2))
    assert tot1 == tot4 and tot1 > 0, (tot1, tot4)
    sp = ns1 / max(ns4, 1)
    print(f"[Per-M mcache alloc scaling] 1-core={ns1/1e6:.1f}ms vs 4-core={ns4/1e6:.1f}ms ({sp:.2f}x)")
    assert sp > 1.5, f"expected mcache scaling > 1.5x, got {sp:.2f}x"


def test_chan_coro_correctness_matrix(work: Path):
    """Exhaustive coroutine + channel communication correctness & race torture suite."""
    src = r'''@main
pool #sync/pool
sync #sync

struct WideMsg {
    pub pid int
    pub seq int
    pub checksum int
    pub label string
    pub nums []int
}

struct RpcReq {
    pub id int
    pub payload string
    pub reply chan string
}

fn pre_mt_sender(ch chan int, v int) {
    ch <- v
}

fn mpmc_int_prod(pid int, n int, ch chan int) {
    for i in 0:n {
        ch <- (pid * 100000 + i)
    }
}

fn mpmc_int_cons(n int, ch chan int, out chan []int) {
    $got := []int{}
    for _ in 0:n {
        got.push(<- ch)
    }
    out <- got
}

fn mpmc_wide_prod(pid int, n int, ch chan WideMsg) {
    for i in 0:n {
        ck := (pid * 131 + i * 17) ^ 0x5A5A
        msg := WideMsg{
            pid: pid,
            seq: i,
            checksum: ck,
            label: "p" + str(pid) + "_s" + str(i),
            nums: [pid, i, ck, pid + i]
        }
        ch <- msg
    }
}

fn mpmc_wide_cons(n int, ch chan WideMsg, out chan int) {
    $ok := 0
    for _ in 0:n {
        m := <- ch
        exp_ck := (m.pid * 131 + m.seq * 17) ^ 0x5A5A
        exp_lbl := "p" + str(m.pid) + "_s" + str(m.seq)
        if m.checksum == exp_ck && m.label == exp_lbl && m.nums.len == 4 && m.nums[0] == m.pid && m.nums[1] == m.seq && m.nums[2] == exp_ck && m.nums[3] == m.pid + m.seq {
            ok += 1
        }
    }
    out <- ok
}

fn fifo_sender(n int, ch chan int) {
    for i in 0:n { ch <- i }
}

fn range_drain_worker(ch chan int, out chan int) {
    $acc := 0
    for v in ch {
        acc += v
    }
    out <- acc
}

fn unbuf_close_waiter(ch chan int, out chan int) {
    v := <- ch
    out <- (v + 1)
}

fn drop_unread_worker(wid int, done chan int) {
    // Fill owning channels (string & WideMsg) and drop without draining.
    for r in 0:25 {
        cs := chan string{cap: 8}
        for j in 0:6 {
            cs <- ("unread_" + str(wid) + "_" + str(r) + "_" + str(j))
        }
        // Drain 2, leave 4 unread to be dropped by chan_release -> chan_take_unread.
        _ := <- cs
        _ := <- cs

        cw := chan WideMsg{cap: 4}
        for j in 0:3 {
            cw <- WideMsg{pid: wid, seq: j, checksum: 1, label: "drop_" + str(j), nums: [wid, j]}
        }
    }
    done <- 1
}

fn select_unbuf_receiver(ch chan int, n int, out chan int) {
    $sum := 0
    for _ in 0:n {
        sum += <- ch
    }
    out <- sum
}

fn select_unbuf_sender(ch chan int, n int) {
    for i in 0:n {
        ch <- (i + 1)
    }
}

fn pipe_stage(inp chan WideMsg, out chan WideMsg) {
    for m in inp {
        $next := m
        ck := next.checksum + 1
        next.checksum = ck
        next.nums.push(ck)
        out <- next
    }
    close(out)
}

fn rpc_server(reqs chan RpcReq, done chan int) {
    for req in reqs {
        req.reply <- ("ok:" + str(req.id) + ":" + req.payload)
    }
    done <- 1
}

fn rpc_client(cid int, n int, reqs chan RpcReq, out chan int) {
    $ok := 0
    for i in 0:n {
        rep := chan string{cap: 0}
        id := cid * 1000 + i
        reqs <- RpcReq{id: id, payload: "q" + str(i), reply: rep}
        ans := <- rep
        if ans == "ok:" + str(id) + ":q" + str(i) {
            ok += 1
        }
    }
    out <- ok
}

fn tree_spawn(depth int, id int, out chan int) {
    if depth <= 0 {
        out <- (id + 1)
        <<
    }
    c := chan int{cap: 2}
    xu tree_spawn(depth - 1, id * 2, c)
    xu tree_spawn(depth - 1, id * 2 + 1, c)
    a := <- c
    b := <- c
    out <- (a + b)
}

fn main() int {
    // 1. Pre-MT select/default on unbuffered channel, THEN first xu spawn!
    // Verifies stale ST C_WAITER never corrupts MT C_UNBUF_WAITER / MT_BLK_COUNT.
    pre_ch := chan int{cap: 0}
    $pre_def := 0
    select {
        pv := <- pre_ch {
            _ := pv
            pre_def = -1
        }
        else { pre_def = 1 }
    }
    if pre_def != 1 {
        eprintln("pre_mt select default failed")
        << 1
    }
    xu pre_mt_sender(pre_ch, 777)
    if <- pre_ch != 777 {
        eprintln("pre_mt unbuf recv failed")
        << 2
    }

    // 2. Strict FIFO order on cap:0, cap:1, cap:16
    for cap_i in [0, 1, 16] {
        fch := chan int{cap: cap_i}
        xu fifo_sender(2000, fch)
        for i in 0:2000 {
            v := <- fch
            if v != i {
                eprintln("FIFO violation cap=" + str(cap_i) + " got=" + str(v) + " want=" + str(i))
                << 3
            }
        }
    }

    // 3. MPMC exact-once verification on unbuffered (cap:0) and buffered (cap:1, cap:13)
    for cap_i in [0, 1, 13] {
        n_p := 8
        per_p := 400
        total := n_p * per_p
        mch := chan int{cap: cap_i}
        for p in 0:n_p { xu mpmc_int_prod(p, per_p, mch) }
        out := chan []int{cap: 8}
        for _ in 0:8 { xu mpmc_int_cons(total / 8, mch, out) }
        $seen := []int{}
        for _ in 0:total { seen.push(0) }
        for _ in 0:8 {
            batch := <- out
            for j in 0:batch.len {
                v := batch[j]
                pid := v / 100000
                seq := v % 100000
                idx := pid * per_p + seq
                if idx < 0 || idx >= total {
                    eprintln("MPMC oob val=" + str(v))
                    << 4
                }
                seen[idx] = seen[idx] + 1
            }
        }
        for k in 0:total {
            if seen[k] != 1 {
                eprintln("MPMC exact-once violation cap=" + str(cap_i) + " idx=" + str(k) + " cnt=" + str(seen[k]))
                << 5
            }
        }
    }

    // 4. MPMC wide owning structs (string + []int) on cap:0 and cap:7
    for cap_i in [0, 7] {
        wch := chan WideMsg{cap: cap_i}
        for p in 0:8 { xu mpmc_wide_prod(p, 200, wch) }
        wout := chan int{cap: 8}
        for _ in 0:8 { xu mpmc_wide_cons(200, wch, wout) }
        $wok := 0
        for _ in 0:8 { wok += <- wout }
        if wok != 1600 {
            eprintln("MPMC wide mismatch cap=" + str(cap_i) + " wok=" + str(wok))
            << 6
        }
    }

    // 5. Concurrent unread owning-channel drop (tests chan_take_unread under MT)
    ddone := chan int{cap: 8}
    for w in 0:8 { xu drop_unread_worker(w, ddone) }
    for _ in 0:8 { _ := <- ddone }

    // 6. Close + range drain (buffered) & close broadcast (unbuffered)
    dr_ch := chan int{cap: 500}
    $exp_dr := 0
    for i in 1:501 {
        dr_ch <- i
        exp_dr += i
    }
    close(dr_ch)
    dr_out := chan int{cap: 8}
    for _ in 0:8 { xu range_drain_worker(dr_ch, dr_out) }
    $got_dr := 0
    for _ in 0:8 { got_dr += <- dr_out }
    if got_dr != exp_dr {
        eprintln("close range drain mismatch: " + str(got_dr) + " vs " + str(exp_dr))
        << 7
    }

    bc_ch := chan int{cap: 0}
    bc_out := chan int{cap: 16}
    for _ in 0:16 { xu unbuf_close_waiter(bc_ch, bc_out) }
    close(bc_ch)
    $bc_sum := 0
    for _ in 0:16 { bc_sum += <- bc_out }
    if bc_sum != 16 {
        eprintln("unbuf close broadcast mismatch: " + str(bc_sum))
        << 8
    }

    // 7. Complex select: default + unbuf send + unbuf recv + closed channel
    su_send := chan int{cap: 0}
    su_out := chan int{cap: 1}
    xu select_unbuf_receiver(su_send, 300, su_out)
    for i in 0:300 {
        select {
            su_send <- (i + 1) {}
        }
    }
    if <- su_out != 300 * 301 / 2 {
        eprintln("select unbuf send mismatch")
        << 9
    }

    su_recv := chan int{cap: 0}
    xu select_unbuf_sender(su_recv, 300)
    $sr_sum := 0
    for _ in 0:300 {
        // Interleave non-blocking select/default before blocking select
        dummy := chan int{cap: 0}
        select {
            dv := <- dummy { _ := dv }
            else {}
        }
        select {
            v := <- su_recv { sr_sum += v }
        }
    }
    if sr_sum != 300 * 301 / 2 {
        eprintln("select unbuf recv mismatch: " + str(sr_sum))
        << 10
    }

    // 8. 6-stage coroutine pipeline with wide owning structs
    $p_in := chan WideMsg{cap: 8}
    p_head := p_in
    for _ in 0:6 {
        p_next := chan WideMsg{cap: 8}
        xu pipe_stage(p_in, p_next)
        p_in = p_next
    }
    xu mpmc_wide_prod(1, 300, p_head)
    // Wait for all 300 items through all 6 stages
    for i in 0:300 {
        m := <- p_in
        exp_ck := ((1 * 131 + i * 17) ^ 0x5A5A) + 6
        if m.seq != i || m.checksum != exp_ck || m.nums.len != 10 {
            eprintln("pipeline mismatch at " + str(i))
            << 11
        }
    }
    close(p_head)
    // Drain closed tail
    for _ in p_in {}

    // 9. Channel-of-channels RPC (12 clients x 80 reqs -> 4 servers, unbuf reply chans)
    reqs := chan RpcReq{cap: 16}
    sdone := chan int{cap: 4}
    for _ in 0:4 { xu rpc_server(reqs, sdone) }
    cout := chan int{cap: 12}
    for c in 0:12 { xu rpc_client(c, 80, reqs, cout) }
    $rpc_ok := 0
    for _ in 0:12 { rpc_ok += <- cout }
    close(reqs)
    for _ in 0:4 { _ := <- sdone }
    if rpc_ok != 960 {
        eprintln("RPC mismatch: " + str(rpc_ok))
        << 12
    }

    // 10. Nested recursive tree spawn (depth 7 -> 255 coroutines)
    t_out := chan int{cap: 1}
    xu tree_spawn(7, 0, t_out)
    t_sum := <- t_out
    // Leaves are id = 0..127 -> sum(id + 1) = 128*129/2 = 8256
    if t_sum != 8256 {
        eprintln("tree_spawn mismatch: " + str(t_sum))
        << 13
    }

    // 11. Scheduler stop & restart cycle
    pool.stop_scheduler()
    np2 := pool.set_max_procs(4)
    if np2 < 2 {
        eprintln("restart set_max_procs failed: " + str(np2))
        << 14
    }
    rch := chan int{cap: 0}
    xu fifo_sender(500, rch)
    for i in 0:500 {
        if <- rch != i {
            eprintln("post-restart FIFO failed")
            << 15
        }
    }
    pool.stop_scheduler()

    println("CHAN_CORO_MATRIX_OK")
    << 0
}
'''
    exe = work / "chan_coro_matrix_bin"
    exe_noopt = work / "chan_coro_matrix_noopt_bin"
    sfile = work / "chan_coro_matrix.xu"
    sfile.write_text(src, encoding="utf-8")
    subprocess.run([str(XU), "build", str(sfile), "-o", str(exe)], env=xu_env(work), check=True)
    subprocess.run([str(XU), "build", "--no-opt", str(sfile), "-o", str(exe_noopt)], env=xu_env(work), check=True)

    # Run 10 repeated default multi-core iterations + XU_DEBUG_FREE=1 + no-opt + XU_PROCS=1
    env_mt = xu_env(work)
    env_mt.pop("XU_PROCS", None)
    for it in range(10):
        r = subprocess.run([str(exe)], env=env_mt, text=True, capture_output=True, timeout=60, check=True)
        assert "CHAN_CORO_MATRIX_OK" in r.stdout, (it, r.stdout, r.stderr)
    r_df = subprocess.run([str(exe)], env=dict(env_mt, XU_DEBUG_FREE="1"), text=True, capture_output=True, timeout=60, check=True)
    assert "CHAN_CORO_MATRIX_OK" in r_df.stdout, (r_df.stdout, r_df.stderr)
    r_no = subprocess.run([str(exe_noopt)], env=env_mt, text=True, capture_output=True, timeout=60, check=True)
    assert "CHAN_CORO_MATRIX_OK" in r_no.stdout, (r_no.stdout, r_no.stderr)
    r_1t = subprocess.run([str(exe)], env=xu_env(work, {"XU_PROCS": "1"}), text=True, capture_output=True, timeout=60, check=True)
    assert "CHAN_CORO_MATRIX_OK" in r_1t.stdout, (r_1t.stdout, r_1t.stderr)

    # 12. Panic on send to closed channel (both immediate & concurrent blocked sender)
    panic_src = r'''@main
fn blocked_sender(ch chan int, ready chan int) {
    ch <- 1
    ready <- 1
    ch <- 2 // blocks until closed -> must panic
}
fn main() int {
    ch := chan int{cap: 1}
    ready := chan int{cap: 0}
    xu blocked_sender(ch, ready)
    _ := <- ready
    close(ch)
    << 0
}
'''
    rp = build_and_run(work, "panic_closed_mt", panic_src, check=False)
    assert rp.returncode != 0 and "send on closed channel" in (rp.stdout + rp.stderr), (rp.returncode, rp.stdout, rp.stderr)
    print("Coroutine + Channel torture matrix (10x MT + XU_DEBUG_FREE + no-opt + 1T + closed-send panic) PASS")


def test_eventset_background_drain(work: Path):
    src = r'''@main
#net
#net/http
#strconv

fn handle(c http.Context) {
    c.text(200, "ok:" + c.path()) >>> (err) { << }
}

fn serve(lfd int) {
    http.serve_listener(lfd, handle) >>> (err) { << }
}

fn client_worker(addr string, n int, done chan int) {
    $ok := 0
    for i in 0:n {
        fd := net.dial_ns(addr + "", 3000000000) >>> (err) {
            done <- -1
            <<
        }
        req := "GET /k/" + strconv.itoa(i) + " HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n"
        net.conn_write(fd, &req) >>> (err) {
            net.conn_close(fd) >>> (err) { << }
            done <- -1
            <<
        }
        $got := ""
        while true {
            part := net.conn_read(fd, 4096) >>> (err) { <- }
            if part.len == 0 { <- }
            got = got + part
        }
        net.conn_close(fd) >>> (err) { << }
        if got.len > 0 { ok += 1 }
    }
    done <- ok
}

fn try_listen(addr string) int {
    << net.listen(addr) >>> (err) { << -1 }
}

fn main() int {
    $port := 19980
    $lfd := -1
    for _ in 0:64 {
        addr := "127.0.0.1:" + strconv.itoa(port)
        lfd = try_listen(addr + "")
        if lfd >= 0 { <- }
        port += 1
    }
    if lfd < 0 { << 1 }
    addr := "127.0.0.1:" + strconv.itoa(port)
    xu serve(lfd)
    done := chan int{cap: 4}
    for _ in 0:4 {
        xu client_worker(addr + "", 10, done)
    }
    $total := 0
    for _ in 0:4 {
        v := <- done
        if v < 0 { << 2 }
        total += v
    }
    println("EVENTSET_DRAIN_OK total=" + str(total))
    << 0
}
'''
    exe = work / "eventset_drain_bin"
    sfile = work / "eventset_drain.xu"
    sfile.write_text(src, encoding="utf-8")
    subprocess.run([str(XU), "build", str(sfile), "-o", str(exe)], env=xu_env(work), check=True)
    for procs_env in [{}, {"XU_PROCS": "2"}, {"XU_PROCS": "1"}]:
        env = xu_env(work, procs_env)
        if not procs_env:
            env.pop("XU_PROCS", None)
        r = subprocess.run([str(exe)], env=env, text=True, capture_output=True, timeout=5, check=True)
        assert "EVENTSET_DRAIN_OK total=40\n" in r.stdout, (procs_env, r.stdout, r.stderr)
    print("M:N background EventSet server drain (default, 2T, 1T) PASS")


def test_drain_external_poll_exits(work: Path):
    # (a) Infinite background timer-polling task must not hang task_drain().
    sleep_src = r'''@main
fn idle_loop(ready chan int) {
    ready <- 1
    while true {
        sleep_ns(1000000)
    }
}

fn main() int {
    ready := chan int{cap: 1}
    xu idle_loop(ready)
    _ := <- ready
    println("SLEEP_DRAIN_OK")
    << 0
}
'''
    sleep_sfile = work / "drain_sleep.xu"
    sleep_exe = work / "drain_sleep_bin"
    sleep_sfile.write_text(sleep_src, encoding="utf-8")
    subprocess.run([str(XU), "build", str(sleep_sfile), "-o", str(sleep_exe)], env=xu_env(work), check=True)
    for procs in ("1", "4"):
        r = subprocess.run([str(sleep_exe)], env=xu_env(work, {"XU_PROCS": procs}), text=True, capture_output=True, timeout=5, check=True)
        assert "SLEEP_DRAIN_OK\n" in r.stdout, (procs, r.stdout, r.stderr)

    # (b) Unclosed background http.serve_listener task must exit cleanly when main returns.
    http_src = r'''@main
#errors
#net
#net/http
#os
#strings

fn close_quiet(fd int) {
    net.conn_close(fd) >>> (err) { << }
}

fn exchange(fd int) int {
    req := "GET / HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n"
    $sent := 0
    while sent < req.len {
        part := req[sent:req.len]
        n := net.conn_write(fd, &part) >>>
        if n <= 0 || n > part.len { >> errors.new("write invalid") }
        sent += n
    }
    $resp := ""
    while resp.len < 8192 {
        part := net.conn_read(fd, 1024) >>>
        if part.len == 0 { >> errors.new("eof") }
        resp = resp + part
        if strings.index_of(&resp, "\r\n\r\nok") >= 0 { << 1 }
    }
    >> errors.new("too large")
}

fn client_worker(addr string, out chan int) {
    $ok := 0
    for _ in 0:3 {
        fd := net.dial_ns(addr, 2000000000) >>> (err) {
            eprintln(err.msg())
            out <- -1
            <<
        }
        os.set_sock_timeout(fd, 2000000000) >>> (err) {
            close_quiet(fd)
            out <- -1
            <<
        }
        r := exchange(fd) >>> (err) {
            close_quiet(fd)
            out <- -1
            <<
        }
        close_quiet(fd)
        ok += r
    }
    out <- ok
}

fn handler(c http.Context) {
    c.text(200, "ok") >>> (err) { << }
}

fn serve(lfd int) {
    _ := http.serve_listener(lfd, handler) >>> (err) { << }
}

fn main() int {
    av := args()
    if av.len != 2 { << 2 }
    addr := av[1] + ""
    lfd := net.listen(addr + "") >>> (err) {
        eprintln(err.msg())
        << 1
    }
    xu serve(lfd)
    out := chan int{cap: 2}
    for _ in 0:2 { xu client_worker(addr + "", out) }
    if <- out != 3 || <- out != 3 { << 3 }
    println("HTTP_DRAIN_OK")
    << 0
}
'''
    http_sfile = work / "drain_http.xu"
    http_exe = work / "drain_http_bin"
    http_sfile.write_text(http_src, encoding="utf-8")
    subprocess.run([str(XU), "build", str(http_sfile), "-o", str(http_exe)], env=xu_env(work), check=True)
    for procs in ("1", "4"):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            addr = f"127.0.0.1:{sock.getsockname()[1]}"
        r = subprocess.run([str(http_exe), addr], env=xu_env(work, {"XU_PROCS": procs}), text=True, capture_output=True, timeout=5, check=True)
        assert "HTTP_DRAIN_OK\n" in r.stdout, (procs, r.stdout, r.stderr)

    # (c) CPU-bound tasks under XU_TASK_POLL=1 must still run to completion during task_drain().
    cpu_poll_src = r'''@main
pool #sync/pool

fn busy_task(id int) {
    $x := id + 1
    for _ in 0:400000 {
        x = (x * 1664525 + 1013904223) & 0x7FFFFFFF
    }
    println("TASK_DONE_" + str(id))
}

fn main() int {
    _ := pool.set_max_procs(4)
    for i in 0:16 {
        xu busy_task(i)
    }
    println("MAIN_EXITING")
    << 0
}
'''
    r_poll = build_and_run(work, "drain_cpu_task_poll", cpu_poll_src, extra_env={"XU_TASK_POLL": "1", "XU_PROCS": "4"})
    assert "MAIN_EXITING\n" in r_poll.stdout, r_poll.stdout
    for i in range(16):
        assert f"TASK_DONE_{i}\n" in r_poll.stdout, f"missing TASK_DONE_{i} with XU_TASK_POLL=1 in:\n{r_poll.stdout}"
    print("M:N drain external-poll exit (sleep_ns + http.serve_listener + XU_TASK_POLL=1 CPU tasks) PASS")


def test_short_task_spawn_exit_throughput(work: Path):
    src = r'''@main
#time

fn short_leaf(id int, out chan int) {
    out <- ((id * 131 + 17) ^ 0x5A5A)
}

fn main() int {
    batches := 40
    per_batch := 100
    $total := 0
    t0 := time.now()
    for b in 0:batches {
        ch := chan int{cap: 100}
        base := b * per_batch
        for i in 0:per_batch {
            xu short_leaf(base + i, ch)
        }
        for _ in 0:per_batch {
            total += <- ch
        }
    }
    dt_ns := time.now() - t0
    println("SHORT_SPAWN_OK total=" + str(total) + " NS=" + str(dt_ns))
    << 0
}
'''
    exe = work / "short_spawn_bin"
    sfile = work / "short_spawn.xu"
    sfile.write_text(src, encoding="utf-8")
    subprocess.run([str(XU), "build", str(sfile), "-o", str(exe)], env=xu_env(work), check=True)
    r1 = subprocess.run([str(exe)], env=xu_env(work, {"XU_PROCS": "1"}), text=True, capture_output=True, timeout=60, check=True)
    r4 = subprocess.run([str(exe)], env=xu_env(work, {"XU_PROCS": "4"}), text=True, capture_output=True, timeout=60, check=True)
    m1 = re.search(r"SHORT_SPAWN_OK total=(\d+) NS=(\d+)", r1.stdout)
    m4 = re.search(r"SHORT_SPAWN_OK total=(\d+) NS=(\d+)", r4.stdout)
    assert m1 and m4, (r1.stdout, r4.stdout, r1.stderr, r4.stderr)
    tot1, ns1 = int(m1.group(1)), int(m1.group(2))
    tot4, ns4 = int(m4.group(1)), int(m4.group(2))
    expected = sum(((i * 131 + 17) ^ 0x5A5A) for i in range(4000))
    assert tot1 == expected and tot4 == expected, (tot1, tot4, expected)
    print(f"[Short task spawn/exit: 4000 tasks] 1T={ns1/1e6:.1f}ms 4T={ns4/1e6:.1f}ms")


def test_netpoll_concurrent_io_stress(work: Path):
    src = r'''@main
#errors
#net
#os
#strconv

fn close_quiet(fd int) {
    net.conn_close(fd) >>> (err) { << }
}

fn write_all(fd int, data string) int {
    $sent := 0
    while sent < data.len {
        part := data[sent:data.len]
        n := net.conn_write(fd, &part) >>>
        if n <= 0 || n > part.len { >> errors.new("short write") }
        sent += n
    }
    << sent
}

fn read_exact(fd int, want int) string {
    $buf := ""
    while buf.len < want {
        part := net.conn_read(fd, want - buf.len) >>>
        if part.len == 0 { >> errors.new("eof") }
        buf = buf + part
    }
    << buf
}

fn handle_conn(cfd int, stop_idle chan int) {
    first := net.conn_read(cfd, 1024) >>> (err) {
        close_quiet(cfd)
        <<
    }
    if first.len == 0 {
        close_quiet(cfd)
        <<
    }
    if (first[0] & 255) == 72 {
        _ := <- stop_idle
        close_quiet(cfd)
        <<
    }
    write_all(cfd, first) >>> (err) {
        close_quiet(cfd)
        <<
    }
    while true {
        part := net.conn_read(cfd, 1024) >>> (err) { <- }
        if part.len == 0 { <- }
        write_all(cfd, part) >>> (err) { <- }
    }
    close_quiet(cfd)
}

fn serve_loop(lfd int, stop_idle chan int) {
    while true {
        cfd := net.accept(lfd) >>> (err) { << }
        xu handle_conn(cfd, stop_idle)
    }
}

fn echo_client(cid int, addr string, rounds int, out_trips chan int, out_csum chan int) {
    fd := net.dial_ns(addr + "", 3000000000) >>> (err) {
        out_trips <- -1
        out_csum <- 0
        <<
    }
    os.set_sock_timeout(fd, 2000000000) >>> (err) {
        close_quiet(fd)
        out_trips <- -1
        out_csum <- 0
        <<
    }
    $ok := 0
    $csum := 0
    for r in 0:rounds {
        payload := "M:" + strconv.itoa(cid) + ":" + strconv.itoa(r) + ":" + strconv.itoa(cid * 31 + r * 7) + "\n"
        write_all(fd, payload + "") >>> (err) {
            close_quiet(fd)
            out_trips <- -1
            out_csum <- 0
            <<
        }
        resp := read_exact(fd, payload.len) >>> (err) {
            close_quiet(fd)
            out_trips <- -1
            out_csum <- 0
            <<
        }
        if resp != payload {
            close_quiet(fd)
            out_trips <- -1
            out_csum <- 0
            <<
        }
        $ck := 0
        for j in 0:resp.len {
            ck += (resp[j] & 255) * (j + 1)
        }
        csum += ck
        ok += 1
    }
    close_quiet(fd)
    out_trips <- ok
    out_csum <- csum
}

fn wait_timeout(fd int) int {
    _ := net.conn_read(fd, 64) >>> (err) { << 1 }
    << 0
}

fn main() int {
    av := args()
    if av.len != 2 { << 2 }
    addr := av[1] + ""
    lfd := net.listen(addr + "") >>> (err) {
        eprintln(err.msg())
        << 1
    }
    stop_idle := chan int{cap: 1}
    xu serve_loop(lfd, stop_idle)

    n_clients := 16
    rounds := 20
    out_trips := chan int{cap: 16}
    out_csum := chan int{cap: 16}
    for c in 0:n_clients {
        xu echo_client(c, addr + "", rounds, out_trips, out_csum)
    }

    // Idle accepted socket short-timeout test (netpoller timer add/expiry + host_close)
    tfd := net.dial_ns(addr + "", 3000000000) >>> (err) {
        eprintln(err.msg())
        << 3
    }
    write_all(tfd, "H\n") >>> (err) {
        close_quiet(tfd)
        << 4
    }
    os.set_sock_timeout(tfd, 50000000) >>> (err) {
        close_quiet(tfd)
        << 5
    }
    timed_out := wait_timeout(tfd)
    close_quiet(tfd)

    $total_trips := 0
    $total_csum := 0
    for _ in 0:n_clients {
        tr := <- out_trips
        cs := <- out_csum
        if tr < 0 {
            close(stop_idle)
            close_quiet(lfd)
            << 6
        }
        total_trips += tr
        total_csum += cs
    }
    close(stop_idle)
    close_quiet(lfd)
    println("NETPOLL_IO_OK trips=" + str(total_trips) + " csum=" + str(total_csum) + " timeout=" + str(timed_out))
    << 0
}
'''
    exe = work / "netpoll_io_stress_bin"
    sfile = work / "netpoll_io_stress.xu"
    sfile.write_text(src, encoding="utf-8")
    subprocess.run([str(XU), "build", str(sfile), "-o", str(exe)], env=xu_env(work), check=True)
    expected_csum = 0
    for cid in range(16):
        for r in range(20):
            msg = f"M:{cid}:{r}:{cid * 31 + r * 7}\n".encode()
            expected_csum += sum(b * (j + 1) for j, b in enumerate(msg))
    for procs in ("1", "4"):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            addr = f"127.0.0.1:{sock.getsockname()[1]}"
        r = subprocess.run([str(exe), addr], env=xu_env(work, {"XU_PROCS": procs}), text=True, capture_output=True, timeout=15, check=True)
        m = re.search(r"NETPOLL_IO_OK trips=(\d+) csum=(\d+) timeout=(\d+)", r.stdout)
        assert m, (procs, r.stdout, r.stderr)
        trips, csum, timed_out = int(m.group(1)), int(m.group(2)), int(m.group(3))
        assert trips == 320 and csum == expected_csum and timed_out == 1, (procs, trips, csum, expected_csum, timed_out)
    print(f"[Netpoll concurrent I/O stress: 16x20 echo + timeout + close] 1T & 4T (csum={expected_csum}) PASS")


def test_select_contention_stress(work: Path):
    src = r'''@main
pool #sync/pool

fn sel_producer(pid int, n int, bch chan int, uch chan int, cch chan int, done chan int) {
    for i in 0:n {
        base := pid * 10000 + i
        bch <- (base + 1)
        uch <- (base + 1001)
        cch <- (base + 2001)
    }
    done <- 1
}

fn sel_worker(tickets chan int, bch chan int, uch chan int, cch chan int, out chan int) {
    $sum := 0
    for _ in tickets {
        $got := 0
        select {
            v0 := <- bch { got = v0 }
            v1 := <- uch { got = v1 }
            v2 := <- cch { got = v2 }
            else { got = -1 }
        }
        if got == -1 {
            select {
                v0 := <- bch { got = v0 }
                v1 := <- uch { got = v1 }
                v2 := <- cch { got = v2 }
            }
        }
        sum += got
    }
    out <- sum
}

fn sel_closed_worker(iters int, bch chan int, uch chan int, cch chan int, out chan int) {
    $csum := 0
    for _ in 0:iters {
        select {
            v0 := <- bch { csum += v0 + 1000000 }
            v1 := <- uch { csum += v1 + 1000000 }
            v2 := <- cch { csum += v2 + 1 }
        }
        select {
            v0 := <- bch { csum += v0 + 1000000 }
            v1 := <- uch { csum += v1 + 1000000 }
            v2 := <- bch { csum += v2 + 1000000 }
            else { csum += 2 }
        }
    }
    out <- csum
}

fn main() int {
    np := pool.set_max_procs(4)
    if np < 2 {
        eprintln("expected >= 2 procs, got " + str(np))
        << 1
    }
    bch := chan int{cap: 8}
    uch := chan int{cap: 0}
    cch := chan int{cap: 8}
    tickets := chan int{cap: 3600}
    for _ in 0:3600 {
        tickets <- 1
    }
    close(tickets)

    pdone := chan int{cap: 8}
    for p in 0:8 {
        xu sel_producer(p, 150, bch, uch, cch, pdone)
    }
    out1 := chan int{cap: 8}
    for _ in 0:8 {
        xu sel_worker(tickets, bch, uch, cch, out1)
    }
    $p1 := 0
    for _ in 0:8 {
        p1 += <- out1
    }
    for _ in 0:8 {
        _ := <- pdone
    }

    close(cch)
    out2 := chan int{cap: 8}
    for _ in 0:8 {
        xu sel_closed_worker(200, bch, uch, cch, out2)
    }
    $p2 := 0
    for _ in 0:8 {
        p2 += <- out2
    }

    pool.stop_scheduler()
    println("SELECT_CONTENTION_OK p1=" + str(p1) + " p2=" + str(p2))
    << 0
}
'''
    r = build_and_run(work, "select_contention_stress", src)
    exp_p1 = sum(
        (p * 10000 + i + 1) + (p * 10000 + i + 1001) + (p * 10000 + i + 2001)
        for p in range(8)
        for i in range(150)
    )
    exp_p2 = 8 * 200 * 3
    m = re.search(r"SELECT_CONTENTION_OK p1=(\d+) p2=(\d+)", r.stdout)
    assert m, r.stdout + r.stderr
    p1, p2 = int(m.group(1)), int(m.group(2))
    assert p1 == exp_p1 and p2 == exp_p2, (p1, exp_p1, p2, exp_p2)
    print(f"[Select contention stress: 8 workers x 3-arm buf+unbuf+closed+else on 4T] p1={p1} p2={p2} PASS")


def test_thread_ring_throughput(work: Path):
    src = r'''@main
#time

fn ring_node(id int, in_ch chan int, out_ch chan int, winner chan int, done chan int) {
    for tok in in_ch {
        if tok == 0 {
            winner <- id
            <-
        }
        out_ch <- (tok - 1)
    }
    done <- 1
}

fn main() int {
    n_nodes := 503
    hops := 20000
    $chans := []chan int{}
    for _ in 0:n_nodes {
        chans.push(chan int{cap: 1})
    }
    winner := chan int{cap: 1}
    done := chan int{cap: n_nodes}
    for i in 0:n_nodes {
        xu ring_node(i + 1, chans[i], chans[(i + 1) % n_nodes], winner, done)
    }
    t0 := time.now()
    chans[0] <- hops
    w := <- winner
    dt_ns := time.now() - t0
    for i in 0:n_nodes {
        close(chans[i])
    }
    for _ in 0:n_nodes {
        _ := <- done
    }
    println("THREAD_RING_OK winner=" + str(w) + " NS=" + str(dt_ns))
    << 0
}
'''
    exe = work / "thread_ring_bin"
    sfile = work / "thread_ring.xu"
    sfile.write_text(src, encoding="utf-8")
    subprocess.run([str(XU), "build", str(sfile), "-o", str(exe)], env=xu_env(work), check=True)
    env_mt = xu_env(work)
    env_mt.pop("XU_PROCS", None)
    r1 = subprocess.run([str(exe)], env=xu_env(work, {"XU_PROCS": "1"}), text=True, capture_output=True, timeout=60, check=True)
    r_mt = subprocess.run([str(exe)], env=env_mt, text=True, capture_output=True, timeout=60, check=True)
    m1 = re.search(r"THREAD_RING_OK winner=(\d+) NS=(\d+)", r1.stdout)
    m_mt = re.search(r"THREAD_RING_OK winner=(\d+) NS=(\d+)", r_mt.stdout)
    assert m1 and m_mt, (r1.stdout, r_mt.stdout, r1.stderr, r_mt.stderr)
    w1, ns1 = int(m1.group(1)), int(m1.group(2))
    w_mt, ns_mt = int(m_mt.group(1)), int(m_mt.group(2))
    expected = (20000 % 503) + 1
    assert w1 == expected and w_mt == expected, (w1, w_mt, expected)
    print(f"[Thread ring throughput: 503 nodes x 20000 hops] 1T={ns1/1e6:.1f}ms MT={ns_mt/1e6:.1f}ms winner={w_mt} PASS")


def test_http_io_concurrent_stress(work: Path):
    src = r'''@main
#errors
#net
#net/http
#os
#strconv
#strings

fn close_quiet(fd int) {
    net.conn_close(fd) >>> (err) { << }
}

fn write_all(fd int, data string) int {
    $sent := 0
    while sent < data.len {
        part := data[sent:data.len]
        n := net.conn_write(fd, &part) >>>
        if n <= 0 || n > part.len { >> errors.new("short write") }
        sent += n
    }
    << sent
}

fn handle(c http.Context) {
    p := c.path()
    c.text(200, "resp:" + p) >>> (err) { << }
}

fn serve(lfd int) {
    _ := http.serve_listener(lfd, handle) >>> (err) { << }
}

fn http_client(cid int, addr string, rounds int, out_ok chan int, out_csum chan int) {
    $ok := 0
    $csum := 0
    for r in 0:rounds {
        path := "/c/" + strconv.itoa(cid) + "/" + strconv.itoa(r)
        req := "GET " + path + " HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n"
        fd := net.dial_ns(addr + "", 3000000000) >>> (err) {
            out_ok <- -1
            out_csum <- 0
            <<
        }
        os.set_sock_timeout(fd, 2000000000) >>> (err) {
            close_quiet(fd)
            out_ok <- -1
            out_csum <- 0
            <<
        }
        write_all(fd, req + "") >>> (err) {
            close_quiet(fd)
            out_ok <- -1
            out_csum <- 0
            <<
        }
        $resp := ""
        while true {
            part := net.conn_read(fd, 65536) >>> (err) {
                close_quiet(fd)
                out_ok <- -1
                out_csum <- 0
                <<
            }
            if part.len == 0 { <- }
            resp = resp + part
        }
        close_quiet(fd)
        sep := strings.index_of(&resp, "\r\n\r\n")
        if sep < 0 {
            out_ok <- -1
            out_csum <- 0
            <<
        }
        body := resp[(sep + 4):resp.len]
        want := "resp:" + path
        if body != want {
            out_ok <- -1
            out_csum <- 0
            <<
        }
        $ck := 0
        for j in 0:body.len {
            ck += (body[j] & 255) * (j + 1)
        }
        csum += ck
        ok += 1
    }
    out_ok <- ok
    out_csum <- csum
}

fn main() int {
    av := args()
    if av.len != 2 { << 2 }
    addr := av[1] + ""
    lfd := net.listen(addr + "") >>> (err) {
        eprintln(err.msg())
        << 1
    }
    xu serve(lfd)
    n_clients := 8
    rounds := 30
    out_ok := chan int{cap: 8}
    out_csum := chan int{cap: 8}
    for c in 0:n_clients {
        xu http_client(c, addr + "", rounds, out_ok, out_csum)
    }
    $total_ok := 0
    $total_csum := 0
    for _ in 0:n_clients {
        ok := <- out_ok
        cs := <- out_csum
        if ok != rounds { << 3 }
        total_ok += ok
        total_csum += cs
    }
    println("HTTP_IO_OK ok=" + str(total_ok) + " csum=" + str(total_csum))
    << 0
}
'''
    exe = work / "http_io_stress_bin"
    sfile = work / "http_io_stress.xu"
    sfile.write_text(src, encoding="utf-8")
    subprocess.run([str(XU), "build", str(sfile), "-o", str(exe)], env=xu_env(work), check=True)
    expected_csum = 0
    for cid in range(8):
        for r in range(30):
            body = f"resp:/c/{cid}/{r}".encode()
            expected_csum += sum(b * (j + 1) for j, b in enumerate(body))
    env_mt = xu_env(work)
    env_mt.pop("XU_PROCS", None)
    runs = [
        ("MT", env_mt),
        ("1T", xu_env(work, {"XU_PROCS": "1"})),
        ("XU_DEBUG_FREE", dict(env_mt, XU_DEBUG_FREE="1")),
    ]
    for label, env in runs:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            addr = f"127.0.0.1:{sock.getsockname()[1]}"
        r = subprocess.run([str(exe), addr], env=env, text=True, capture_output=True, timeout=30, check=True)
        m = re.search(r"HTTP_IO_OK ok=(\d+) csum=(\d+)", r.stdout)
        assert m, (label, r.stdout, r.stderr)
        ok, csum = int(m.group(1)), int(m.group(2))
        assert ok == 240 and csum == expected_csum, (label, ok, csum, expected_csum)
    print(f"[HTTP concurrent I/O stress: 8x30 reqs via serve_listener] MT + 1T + XU_DEBUG_FREE (csum={expected_csum}) PASS")


def test_mt_signal_delivery(work: Path):
    if os.name == "nt":
        return

    def run_sig_case(name: str, src: str, expected: str):
        exe = work / f"{name}_bin"
        sfile = work / f"{name}.xu"
        sfile.write_text(src, encoding="utf-8")
        env = xu_env(work)
        env.pop("XU_PROCS", None)
        subprocess.run([str(XU), "build", str(sfile), "-o", str(exe)], env=env, check=True)
        proc = subprocess.Popen(
            [str(exe)],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            deadline = time.time() + 5.0
            ready = proc.stdout.readline().strip()
            assert ready == "READY", (name, ready, proc.poll())
            proc.send_signal(signal.SIGTERM)
            out, err = proc.communicate(timeout=max(0.5, deadline - time.time()))
            assert proc.returncode == 0, (name, proc.returncode, out, err)
            assert expected in out, (name, out, err)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()

    # Case 1: xu worker + TCP listener started BEFORE signal.notify(SIGTERM).
    src_listener = r'''@main
net #net
signal #os/signal
#time

fn close_quiet(fd int) {
    net.conn_close(fd) >>> (err) { << }
}

fn accept_idle(lfd int, stop chan int) {
    while true {
        select {
            _ := <- stop { << }
            else {}
        }
        cfd := net.accept(lfd) >>> (err) { << }
        close_quiet(cfd)
    }
}

fn main() int {
    lfd := net.listen("127.0.0.1:0") >>> (err) { << 2 }
    stop := chan int{cap: 1}
    xu accept_idle(lfd, stop)
    time.sleep(20000000)

    sig_ch := chan int{cap: 4}
    signal.notify(sig_ch, signal.SIGTERM) >>> (err) { << 3 }
    println("READY")
    s := <- sig_ch
    stop <- 1
    close_quiet(lfd)
    signal.stop(sig_ch)
    if s == signal.SIGTERM {
        println("CAUGHT_SIGTERM")
        << 0
    }
    << 4
}
'''
    run_sig_case("sig_mt_listener", src_listener, "CAUGHT_SIGTERM")

    # Case 2: M:N active with zero sockets/timers (NP_WAIT_COUNT == 0).
    src_idle = r'''@main
signal #os/signal

fn noop(done chan int) {
    done <- 1
}

fn main() int {
    done := chan int{cap: 1}
    xu noop(done)
    _ := <- done

    sig_ch := chan int{cap: 4}
    signal.notify(sig_ch, signal.SIGTERM) >>> (err) { << 2 }
    println("READY")
    s := <- sig_ch
    signal.stop(sig_ch)
    if s == signal.SIGTERM {
        println("CAUGHT_SIGTERM_IDLE")
        << 0
    }
    << 3
}
'''
    run_sig_case("sig_mt_idle", src_idle, "CAUGHT_SIGTERM_IDLE")

    # Case 3: background task blocked on <-sig_ch while main() returns 0; task_drain must exit cleanly.
    src_drain = r'''@main
signal #os/signal
#time

fn watcher(sig_ch chan int) {
    _ := <- sig_ch
}

fn main() int {
    sig_ch := chan int{cap: 4}
    signal.notify(sig_ch, signal.SIGTERM) >>> (err) { << 2 }
    xu watcher(sig_ch)
    time.sleep(20000000)
    println("DRAIN_MAIN_EXIT")
    << 0
}
'''
    sfile = work / "sig_mt_drain.xu"
    exe = work / "sig_mt_drain_bin"
    sfile.write_text(src_drain, encoding="utf-8")
    env = xu_env(work)
    env.pop("XU_PROCS", None)
    subprocess.run([str(XU), "build", str(sfile), "-o", str(exe)], env=env, check=True)
    res = subprocess.run([str(exe)], env=env, text=True, capture_output=True, timeout=5, check=True)
    assert "DRAIN_MAIN_EXIT" in res.stdout, res.stdout + res.stderr
    print("[M:N os/signal delivery: listener + zero-waiter idle + clean drain] PASS")


def main():
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        test_default_multicore_zero_import(work)
        test_heap_and_ffi_multicore_stress(work)
        test_multicore_xu_task_speedup(work)
        test_channels_select_mutex_wg_stress(work)
        test_targeted_channel_wake_no_thundering_herd(work)
        test_mcache_alloc_scaling(work)
        test_chan_coro_correctness_matrix(work)
        test_preemption_and_drain(work)
        test_eventset_background_drain(work)
        test_drain_external_poll_exits(work)
        test_deadlock_detection(work)
        test_short_task_spawn_exit_throughput(work)
        test_netpoll_concurrent_io_stress(work)
        test_select_contention_stress(work)
        test_thread_ring_throughput(work)
        test_http_io_concurrent_stress(work)
        test_mt_signal_delivery(work)


if __name__ == "__main__":
    main()
