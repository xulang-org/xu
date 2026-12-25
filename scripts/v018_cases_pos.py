"""Positive test cases (plus runtime trap cases) for the v0.18 feature gate."""

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class PosCase:
    name: str
    code: str
    expect_stdout: Optional[str] = None
    expect_stdout_lines: tuple[str, ...] = ()
    expect_trap: bool = False
    expect_trap_substrings: tuple[str, ...] = ()
    modes: tuple[str, ...] = ("default", "--fast", "--no-opt")


POS_CASES: list[PosCase] = [
    PosCase(
        name="p0_borrow_disjoint_fields",
        code="""@main

struct Pair {
    a int
    b int
}

struct Inner {
    x int
    y int
}

struct Outer {
    sub Inner
    other int
}

struct State {
    marks []int
    other []int
}

struct Buckets {
    xs []int
    ys []int
}

struct Player {
    hp int
    mp int
}

fn add_to(p $&int, delta int) {
    *p = *p + delta
}

fn swap_ints(a $&int, b $&int) {
    tmp := *a
    *a = *b
    *b = tmp
}

fn push_len(s $&State) {
    s.marks.push(s.other.len)
}

fn bump_player(p $&Player) {
    rhp := $&p.hp
    rmp := $&p.mp
    *rhp = *rhp + 10
    *rmp = *rmp - 3
    swap_ints($&p.hp, $&p.mp)
}

fn choose(cond bool, a &a int, b &a int) &a int {
    if cond {
        << a
    }
    << b
}

fn wrap(a &a int, b &a int) &a int {
    << choose(true, a, b)
}

fn pick_first(a &a int, b &int) &a int {
    _ := *b
    << a
}

fn keep_first(p &a int) &a int {
    loc := 999
    << pick_first(p, &loc)
}

fn pick_sub(s $&Inner) $&int {
    << $&s.x
}

fn check_eq(got int, want int, label string) int {
    if got != want {
        eprintln("FAIL " + label + ": got " + str(got) + " want " + str(want))
        << 1
    }
    << 0
}

fn main() int {
    $errs := 0
    // 1. Disjoint top-level struct fields
    $s := Pair{a: 10, b: 20}
    pa := $&s.a
    pb := $&s.b
    add_to(pa, 5)
    add_to(pb, 7)
    errs += check_eq(s.a, 15, "pair.a")
    errs += check_eq(s.b, 27, "pair.b")

    // 2. Nested mutable field borrows
    $o := Outer{sub: Inner{x: 1, y: 2}, other: 9}
    px := $&o.sub.x
    py := $&o.sub.y
    *px = *px + 10
    *py = *py + 20
    errs += check_eq(o.sub.x, 11, "outer.sub.x")
    errs += check_eq(o.sub.y, 22, "outer.sub.y")

    // 3. Method push reading disjoint field without manual hoisting
    $st := State{marks: [1], other: [10, 20, 30]}
    st.marks.push(st.other.len)
    push_len($&st)
    errs += check_eq(st.marks.len, 3, "marks.len")
    errs += check_eq(st.marks[1], 3, "marks[1]")
    errs += check_eq(st.marks[2], 3, "marks[2]")

    // 4. Disjoint reborrows on $&Player parameter + swap($&p.hp, $&p.mp)
    $pl := Player{hp: 50, mp: 30}
    bump_player($&pl)
    errs += check_eq(pl.hp, 27, "pl.hp")
    errs += check_eq(pl.mp, 60, "pl.mp")

    // 5. Disjoint slice container fields
    $bk := Buckets{xs: [4, 5], ys: [8, 9]}
    $i := 0
    $j := 1
    rx := $&bk.xs[i]
    ry := $&bk.ys[j]
    *rx = 40
    *ry = 90
    errs += check_eq(bk.xs[0], 40, "bk.xs[0]")
    errs += check_eq(bk.ys[1], 90, "bk.ys[1]")

    // 6. Multi-origin M156 lifetime propagation
    x := 111
    y := 222
    w := wrap(&x, &y)
    errs += check_eq(*w, 111, "wrap")
    r_keep := keep_first(&x)
    errs += check_eq(*r_keep, 111, "keep_first")

    // 7. Call return weakening keeps outer disjoint field writable while sub-ref is live
    sub_ref := pick_sub($&o.sub)
    o.other = 42
    *sub_ref = *sub_ref + 1
    errs += check_eq(o.other, 42, "outer.other")
    errs += check_eq(o.sub.x, 12, "outer.sub.x after pick_sub")

    if errs != 0 {
        << 1
    }
    println("PASS: test_borrow_disjoint_fields")
    << 0
}
""",
        expect_stdout_lines=("PASS: test_borrow_disjoint_fields",),
    ),
    PosCase(
        name="p0_fast_dev_mode",
        code="""@main

#errors

struct Acc {
    sum int
    fp f64
}

fn check_div(a int, b int) int {
    if b == 0 {
        >> errors.new("divide by zero")
    }
    << a / b
}

fn safe_div(a int, b int) int {
    r := check_div(a, b) >>> (err) {
        _ := err
        << 0
    }
    << r
}

fn fib(n int) int {
    if n <= 1 {
        << n
    }
    << fib(n - 1) + fib(n - 2)
}

enum Op {
    Mul
    Xor
    Shift
    Div
}

fn step_op(k int, x int) int {
    $op := Op.Div
    if k == 0 { op = Op.Mul }
    else if k == 1 { op = Op.Xor }
    else if k == 2 { op = Op.Shift }
    match op {
        Op.Mul   { << x * 3 + 1 }
        Op.Xor   { << (x ^ 0x55aa) + 7 }
        Op.Shift { << (x << 2) - 5 }
        Op.Div   { << x / 3 + 19 }
    }
}

fn kernel(iters int) Acc {
    $acc := Acc{sum: 0, fp: 1.5}
    $xs := [3, 5, 7, 11, 13, 17, 19, 23]
    for i in 0:iters {
        v := step_op(i & 3, xs[i & 7] + i)
        $den := (i & 3) + 1
        if (i & 15) == 15 { den = 0 }
        q := safe_div(v, den)
        acc.sum = acc.sum + q + (v & 31)
        acc.fp = acc.fp * 1.0001 + 0.25
        if (i & 63) == 0 {
            acc.sum = acc.sum ^ fib(8)
        }
    }
    << acc
}

fn main() {
    r := kernel(5000)
    fp_i := int(r.fp * 100.0)
    println("sum=" + str(r.sum) + " fp=" + str(fp_i))
}
""",
        expect_stdout_lines=("sum=27440704 fp=162417",),
    ),
    PosCase(
        name="p1_1_concurrency_and_split",
        code="""@main

#sync

struct Pair {
    a int
    b int
}

struct Bag {
    tag string
    items []string
}

fn fill_slice(s $&[$]int, base int) {
    for i in 0:s.len {
        s[i] = base + i
    }
}

fn sum_view(s &[$]int) int {
    $acc := 0
    for i in 0:s.len {
        acc += s[i]
    }
    << acc
}

fn add_mut(p $&int, delta int) {
    *p += delta
}

fn scope_reader(xs &[]int, out chan int) {
    $acc := 0
    for i in 0:xs.len {
        acc += xs[i]
    }
    out <- acc
}

fn scope_double_slice(s $&[$]int) {
    for i in 0:s.len {
        s[i] = s[i] * 2
    }
}

fn scope_set_flag(flag $&int, v int) {
    *flag = v
}

fn shared_sum_consume(sh sync.Shared#[]int) int {
    r := sh.get()
    $acc := 0
    for i in 0:r.len {
        acc += r[i]
    }
    << acc
}

fn shared_worker(out chan int, sh sync.Shared#[]int) {
    acc := shared_sum_consume(sh)
    out <- acc
}

fn shared_ref_worker(out chan int, sh &sync.Shared#Bag) {
    r := sh.get()
    out <- r.tag.len * 100 + r.items.len
}

fn test_split_mut_and_view() int {
    $errs := 0
    // 1. Basic []int split_mut and in-place mutation reflected in owner
    $xs := [10, 20, 30, 40, 50]
    $sp := xs.split_mut(2)
    if sp.left.len != 2 || sp.right.len != 3 {
        eprintln("FAIL split_mut lens")
        errs += 1
    }
    sp.left[0] += 1
    sp.left[1] += 2
    sp.right[0] += 3
    sp.right[2] += 5
    fill_slice($&sp.right, 100)
    if sum_view(&sp.left) != 33 {
        eprintln("FAIL sum_view left")
        errs += 1
    }
    sliced := sp.left[1:2]
    if sliced.len != 1 || sliced[0] != 22 {
        eprintln("FAIL sliced from view")
        errs += 1
    }
    // Re-read xs after sp's last use
    if xs[0] != 11 || xs[1] != 22 || xs[2] != 100 || xs[3] != 101 || xs[4] != 102 {
        eprintln("FAIL xs after split_mut mutations")
        errs += 1
    }

    // 2. Edge splits: mid == 0 and mid == len
    $ed := [1, 2, 3]
    $sp0 := ed.split_mut(0)
    if sp0.left.len != 0 || sp0.right.len != 3 {
        eprintln("FAIL mid==0")
        errs += 1
    }
    sp0.right[0] = 99
    if ed[0] != 99 {
        eprintln("FAIL mid==0 write")
        errs += 1
    }
    ed_len := ed.len
    $sp_end := ed.split_mut(ed_len)
    if sp_end.left.len != 3 || sp_end.right.len != 0 {
        eprintln("FAIL mid==len")
        errs += 1
    }
    sp_end.left[2] = 77
    if ed[2] != 77 {
        eprintln("FAIL mid==len write")
        errs += 1
    }

    // 3. []u8 (1-byte element byte-offset math)
    $bs := [u8(10), u8(20), u8(30), u8(40)]
    $spb := bs.split_mut(1)
    spb.left[0] = u8(11)
    spb.right[0] = u8(21)
    spb.right[2] = u8(41)
    if bs[0] != u8(11) || bs[1] != u8(21) || bs[3] != u8(41) {
        eprintln("FAIL []u8 split_mut")
        errs += 1
    }

    // 4. []string (owning element overwrite without double-free)
    $ss := ["alpha", "beta", "gamma", "delta"]
    $sps := ss.split_mut(2)
    sps.left[1] = "BETA_NEW_" + str(42)
    sps.right[1] = "DELTA_NEW_" + str(99)
    if ss[0] != "alpha" || ss[1] != "BETA_NEW_42" || ss[2] != "gamma" || ss[3] != "DELTA_NEW_99" {
        eprintln("FAIL []string split_mut")
        errs += 1
    }

    // 5. Recursive split_mut on split_mut view
    $rec := [1, 2, 3, 4, 5, 6]
    $r1 := rec.split_mut(2)
    r1.left[0] = 10
    $r2 := r1.right.split_mut(2)
    r2.left[1] = 40
    r2.right[1] = 60
    if rec[0] != 10 || rec[3] != 40 || rec[5] != 60 {
        eprintln("FAIL recursive split_mut")
        errs += 1
    }
    << errs
}

fn early_return_in_scope(flag $&int) int {
    xu.scope {
        xu scope_set_flag(flag, 777)
        << 55
    }
    << 0
}

fn test_xu_scope() int {
    $errs := 0

    // 1. Concurrent &data readers in a loop
    data := [1, 2, 3, 4, 5, 6, 7, 8]
    ch := chan int{cap: 8}
    xu.scope {
        for _ in 0:4 {
            xu scope_reader(&data, ch)
        }
    }
    $total := 0
    for _ in 0:4 {
        total += <- ch
    }
    if total != 144 {
        eprintln("FAIL scope concurrent readers: " + str(total))
        errs += 1
    }

    // 2. Disjoint mutable struct fields
    $pair := Pair{a: 1, b: 2}
    xu.scope {
        xu add_mut($&pair.a, 10)
        xu add_mut($&pair.b, 20)
    }
    if pair.a != 11 || pair.b != 22 {
        eprintln("FAIL scope disjoint fields")
        errs += 1
    }

    // 3. split_mut outside xu.scope and top-level inside xu.scope
    $arr1 := [1, 2, 3, 4, 5, 6]
    $sp1 := arr1.split_mut(3)
    xu.scope {
        xu scope_double_slice($&sp1.left)
        xu scope_double_slice($&sp1.right)
    }
    if arr1[0] != 2 || arr1[2] != 6 || arr1[3] != 8 || arr1[5] != 12 {
        eprintln("FAIL split_mut outside xu.scope")
        errs += 1
    }

    $arr2 := [10, 20, 30, 40]
    xu.scope {
        $sp2 := arr2.split_mut(2)
        xu scope_double_slice($&sp2.left)
        xu scope_double_slice($&sp2.right)
    }
    if arr2[0] != 20 || arr2[1] != 40 || arr2[2] != 60 || arr2[3] != 80 {
        eprintln("FAIL split_mut top-level inside xu.scope")
        errs += 1
    }

    // 4. Nested xu.scope and early return inside xu.scope
    $outer := Pair{a: 5, b: 6}
    xu.scope {
        xu add_mut($&outer.a, 5)
        xu.scope {
            xu add_mut($&outer.b, 14)
        }
    }
    if outer.a != 10 || outer.b != 20 {
        eprintln("FAIL nested xu.scope")
        errs += 1
    }

    $flag := 0
    retv := early_return_in_scope($&flag)
    if retv != 55 || flag != 777 {
        eprintln("FAIL early return xu.scope: ret=" + str(retv) + " flag=" + str(flag))
        errs += 1
    }

    << errs
}

fn test_sync_shared() int {
    $errs := 0
    sh := sync.shared([10, 20, 30, 40])
    if sh.strong_count() != 1 {
        eprintln("FAIL strong_count initial")
        errs += 1
    }
    if true {
        c1 := sh.clone()
        c2 := sh.clone()
        if sh.strong_count() != 3 || c2.strong_count() != 3 {
            eprintln("FAIL strong_count 3")
            errs += 1
        }
        r := c1.get()
        if r.len != 4 || r[2] != 30 {
            eprintln("FAIL shared.get")
            errs += 1
        }
    }
    if sh.strong_count() != 1 {
        eprintln("FAIL strong_count after block drop")
        errs += 1
    }

    // Detached xu tasks sharing cloned handles
    out := chan int{cap: 4}
    for _ in 0:4 {
        xu shared_worker(out, sh.clone())
    }
    $sum := 0
    for _ in 0:4 {
        sum += <- out
    }
    if sum != 400 || sh.strong_count() != 1 {
        eprintln("FAIL detached shared workers")
        errs += 1
    }

    // Nested owning struct inside Shared#Bag shared by &sh in xu.scope
    bsh := sync.shared(Bag{tag: "hello_" + str(1), items: ["one_" + str(1), "two_" + str(2), "three_" + str(3)]})
    bout := chan int{cap: 4}
    xu.scope {
        for _ in 0:2 {
            xu shared_ref_worker(bout, &bsh)
        }
    }
    $bsum := 0
    for _ in 0:2 {
        bsum += <- bout
    }
    if bsum != 1406 || bsh.strong_count() != 1 {
        eprintln("FAIL scoped &Shared#Bag: " + str(bsum))
        errs += 1
    }

    << errs
}

fn main() int {
    $errs := 0
    errs += test_split_mut_and_view()
    errs += test_xu_scope()
    errs += test_sync_shared()
    if errs == 0 {
        println("PASS: test_p11_concurrency_and_split")
    }
    << errs
}
""",
        expect_stdout_lines=("PASS: test_p11_concurrency_and_split",),
    ),
    PosCase(
        name="p1_2_comptime_and_ffi_obligations",
        code="""@main

struct User {
pub:
    id int
    name string
    active bool
}

struct Config {
pub:
    port int
    host string
    retries int
    tls bool
}

@obligation
struct Token {
    id int
}

@release
fn release_token(t Token) {
    tid := t.id
    if tid < 0 { println(str(tid)) }
}

fn take_two(a $&int, b $&int) int {
    *a += 10
    *b += 20
    << *a + *b
}

fn marshal_json_ct#T(v &T) string {
    $out := "{"
    for const f in @fields(T) {
        if const f.index > 0 {
            out = out + ","
        }
        out = out + "\\"" + f.name + "\\":"
        if const f.type_name == "int" {
            out = out + str(*f.get(v) + 0)
        } else if const f.type_name == "string" {
            out = out + "\\"" + *f.get(v) + "\\""
        } else if const f.type_name == "bool" {
            if *f.get(v) {
                out = out + "true"
            } else {
                out = out + "false"
            }
        }
    }
    out = out + "}"
    << out
}

fn inspect_user(u &User) int {
    $acc := 0
    for const f in @fields(User) {
        if f.size <= 0 || f.align <= 0 { << -1 }
        if !f.is_pub { << -2 }
        if f.offset < 0 { << -3 }
        acc += f.index + 1
    }
    << acc
}

fn bump_pair(x $&int, y $&bool) {
    *x += 5
    *y = !*y
}

fn main() int {
    $u := User{id: 42, name: "alice", active: true}
    j1 := marshal_json_ct(&u)
    if j1 != "{\\"id\\":42,\\"name\\":\\"alice\\",\\"active\\":true}" {
        println("bad j1: " + j1)
        << 1
    }

    c := Config{port: 8080, host: "localhost", retries: 3, tls: false}
    j2 := marshal_json_ct(&c)
    if j2 != "{\\"port\\":8080,\\"host\\":\\"localhost\\",\\"retries\\":3,\\"tls\\":false}" {
        println("bad j2: " + j2)
        << 2
    }

    if inspect_user(&u) != 6 { << 3 }

    // Range for const + field_type + field_is_pub + field_get
    $fcount := 0
    for const i in 0:field_count(User) {
        if !field_is_pub(User, i) { << 4 }
        if const i == 0 && field_type(User, i) != "int" { << 5 }
        if const i == 1 && field_type(User, i) != "string" { << 6 }
        if const i == 2 && field_type(User, i) != "bool" { << 7 }
        if const field_type(User, i) == "string" {
            sr := field_get(&u, i)
            if sr.len != 5 { << 8 }
        }
        fcount += 1
    }
    if fcount != 3 { << 9 }

    // Disjoint field_get_mut borrows coexisting simultaneously
    rid := field_get_mut($&u, 0)
    ract := field_get_mut($&u, 2)
    bump_pair(rid, ract)
    if u.id != 47 || u.active { << 10 }

    // Comptime f.get_mut and f.set (including owning string replacement)
    for const f in @fields(User) {
        if const f.name == "id" {
            p := f.get_mut($&u)
            *p += 3
        } else if const f.name == "name" {
            f.set($&u, "bob_" + "new")
        }
    }
    if u.id != 50 || u.name != "bob_new" { << 11 }

    // Nested for const + nested runtime loop break/continue
    $grid := 0
    for const r in 0:3 {
        for const col in 0:4 {
            $k := 0
            while k < 5 {
                k += 1
                if k == 2 { -> }
                if k == 4 { <- }
                grid += r * 10 + col + k
            }
        }
    }
    if grid <= 0 { << 12 }

    // field_set via index on Copy and Owning fields
    field_set($&u, 0, 99)
    field_set($&u, 1, "final")
    if u.id != 99 || u.name != "final" { << 13 }

    // Disjoint field_get_mut in simultaneous call args
    $c2 := Config{port: 10, host: "x", retries: 20, tls: true}
    if take_two(field_get_mut($&c2, 0), field_get_mut($&c2, 2)) != 60 { << 14 }
    if c2.port != 20 || c2.retries != 40 { << 15 }

    // @release free function on @obligation struct
    tok := Token{id: 77}
    release_token(tok)

    println("P1-2 comptime & obligation PASS: " + j1)
    << 0
}
""",
        expect_stdout_lines=('P1-2 comptime & obligation PASS: {"id":42,"name":"alice","active":true}',),
    ),
    PosCase(
        name="p1_3_drop_reuse_and_remat",
        code="""@main

#os

struct PairBuf {
    vals []int
}

struct StrWrap {
    txt string
}

fn check_slice_int(xs &[]int, want &[]int, label string) int {
    if xs.len != want.len {
        eprintln("FAIL " + label + " len: got " + str(xs.len) + " want " + str(want.len))
        << 1
    }
    for i in 0:xs.len {
        if xs[i] != want[i] {
            eprintln("FAIL " + label + "[" + str(i) + "]: got " + str(xs[i]) + " want " + str(want[i]))
            << 1
        }
    }
    << 0
}

fn escape_desc(p &PairBuf) int {
    << p.vals.len
}

fn escape_str(w &StrWrap) int {
    << w.txt.len
}

fn test_drop_reuse_slices() int {
    $errs := 0
    // 1. SROA'd []int and []u8 repeated reassignments (~ys and slicing)
    $xs := [10, 20, 30, 40, 50, 60, 70, 80]
    a := [1, 2, 3, 4]
    b := [5, 6, 7, 8, 9, 10]
    $bs := [u8(1), u8(2), u8(3), u8(4), u8(5), u8(6)]
    bz := [u8(9), u8(8), u8(7)]
    for i in 0:8 {
        if (i & 1) == 0 {
            xs = ~a
            bs = ~bz
        } else {
            xs = b[1:5]
            bs = bz[0:2]
        }
    }
    errs += check_slice_int(&xs, &[6, 7, 8, 9], "xs_loop")
    if bs.len != 2 || bs[0] != u8(9) || bs[1] != u8(8) {
        eprintln("FAIL bs_loop")
        errs += 1
    }

    // 2. Non-SROA 3-slot descriptor (address taken by escape_desc)
    $p := PairBuf{vals: [1, 2, 3, 4, 5, 6]}
    _ := escape_desc(&p)
    xs2 := [11, 22, 33, 44]
    $v := [9, 8, 7, 6, 5, 4]
    _ := escape_desc(&PairBuf{vals: ~xs2})
    v = ~xs2
    errs += check_slice_int(&v, &xs2, "non_sroa_copy")
    v = [100, 200, 300, 400, 500, 600, 700, 800, 900, 1000]
    errs += check_slice_int(&v, &[100, 200, 300, 400, 500, 600, 700, 800, 900, 1000], "grow_past_cap")

    // 3. []f64 reassignment
    $fs := [1.0, 2.0, 3.0, 4.0]
    src_f := [9.5, 8.5, 7.5]
    for _ in 0:4 {
        fs = ~src_f
    }
    if fs.len != 3 || int(fs[0] * 10.0) != 95 || int(fs[2] * 10.0) != 75 {
        eprintln("FAIL fs_loop")
        errs += 1
    }

    // 4. Self-slicing overlap safety & empty slice
    $self_arr := [10, 20, 30, 40, 50]
    self_arr = self_arr[1:4]
    errs += check_slice_int(&self_arr, &[20, 30, 40], "self_slice")
    self_arr = self_arr[2:2]
    if self_arr.len != 0 {
        eprintln("FAIL empty_self_slice")
        errs += 1
    }
    _ := escape_desc(&p)

    // 5. Owning-element []string reassignment (must clone elements & never double-free)
    $ss := ["alpha", "beta", "gamma", "delta"]
    s1 := ["one", "two"]
    s2 := ["three", "four", "five"]
    for i in 0:6 {
        if (i & 1) == 0 {
            ss = ~s1
        } else {
            ss = s2[0:2]
        }
    }
    if ss.len != 2 || ss[0] != "three" || ss[1] != "four" || s1[0] != "one" || s2[2] != "five" {
        eprintln("FAIL owning_str_slice")
        errs += 1
    }
    << errs
}

fn test_drop_reuse_strings(base int) int {
    $errs := 0
    a := "alpha-" + str(base) + "-0123456789abcdef"
    b := "beta-" + str(base + 1) + "-uvwxyz012345"
    // 1. SROA'd string repeated reassignments (~a and s[lo:hi])
    $s := "init-" + str(base) + "-0123456789abcdefghijklmnop"
    for i in 0:8 {
        if (i & 1) == 0 {
            s = ~a
        } else {
            s = b[1:14]
        }
    }
    if s != b[1:14] {
        eprintln("FAIL s_loop: got " + s)
        errs += 1
    }

    // 2. Non-SROA 3-slot string descriptor (address taken by escape_str)
    $w := StrWrap{txt: ~a}
    _ := escape_str(&w)
    $ns := "non-sroa-init-" + str(base) + "-0123456789abcdef"
    _ := escape_str(&StrWrap{txt: ~ns})
    for i in 0:4 {
        if (i & 1) == 0 {
            ns = ~b
        } else {
            ns = a[2:12]
        }
    }
    if ns != a[2:12] {
        eprintln("FAIL ns_loop: got " + ns)
        errs += 1
    }
    // Growth past capacity + self-slice overlap safety + zero-len slice
    ns = a + "-" + b + "-extra-growth-tail"
    ns = ns[3:15]
    if ns.len != 12 || ns != (a + "-" + b + "-extra-growth-tail")[3:15] {
        eprintln("FAIL str_self_slice")
        errs += 1
    }
    ns = ns[4:4]
    if ns.len != 0 {
        eprintln("FAIL str_empty")
        errs += 1
    }
    _ := escape_str(&w)
    << errs
}

fn mix_step(a int, b int, c int, d int, depth int) int {
    if depth > 0 {
        << mix_step(b, c, d, a ^ depth, depth - 1)
    }
    << ((a * 3 + b * 5) ^ (c * 7 - d)) & 0xfffffff
}

struct AffPair {
    x int
    y int
    z int
}

fn read_aff_pair(p &AffPair) int {
    << p.x + p.y * 3 + p.z * 5
}

// High GPR pressure with runtime-opaque base and non-inlined recursive call so
// affine offsets (`base + const` & `addr(loc) + const`) cross call boundaries.
fn high_pressure_affine(base int, iters int) int {
    $acc := 0
    $buf := [1, 2, 3, 4, 5, 6, 7, 8]
    $ap := AffPair{x: base, y: base + 1, z: base + 2}
    for i in 0:iters {
        o1 := base + 8
        o2 := base + 16
        o3 := base + 24
        o4 := base + 32
        o5 := base + 40
        o6 := base + 48
        o7 := base + 56
        o8 := base + 64
        o9 := base + 72
        o10 := base + 80
        o11 := base + 96
        o12 := base - 12
        ap.y = o1 + i
        ap.z = o12 - i
        m1 := mix_step(o1, o2, o3, o4, 1)
        m2 := mix_step(o5, o6, o7, o8, 1)
        m3 := mix_step(o9, o10, o11, o12, 1)
        m4 := read_aff_pair(&ap)
        acc = acc + m1 + m2 + m3 + m4 + o1 + o4 + o8 + o12 + buf[i & 7]
        buf[i & 7] = (buf[i & 7] + 1) & 1023
    }
    << acc
}

fn main() int {
    opaque_base := 1000 + os.args().len
    $errs := test_drop_reuse_slices()
    errs += test_drop_reuse_strings(opaque_base)
    hp := high_pressure_affine(opaque_base, 200)
    if hp == 0 {
        eprintln("FAIL high_pressure_affine")
        errs += 1
    }
    if errs != 0 {
        << 1
    }
    println("PASS: test_p13_drop_reuse_and_remat hp=" + str(hp))
    << 0
}
""",
        expect_stdout_lines=("PASS: test_p13_drop_reuse_and_remat hp=8644700",),
    ),
    PosCase(
        name="p2_1_loop_reborrow_and_ref_enum",
        code="""@main

enum Opt#T {
    None
    Some(T)
}

enum RefPair {
    Empty
    Pair(&int, &int)
}

struct Node {
    val int
    next []Node
}

struct Holder {
    items []int
}

fn find_gt(xs &[]int, threshold int) Opt#&int {
    for i in 0:xs.len {
        if xs[i] > threshold {
            << Opt.Some(&xs[i])
        }
    }
    << Opt#&int.None
}

fn find_mut_gt(xs $&[]int, threshold int) Opt#$&int {
    for i in 0:xs.len {
        if xs[i] > threshold {
            << Opt.Some($&xs[i])
        }
    }
    << Opt#$&int.None
}

fn (self &Holder) first_over(limit int) Opt#&int {
    << find_gt(&self.items, limit)
}

fn extract_or_zero(opt Opt#&int) int {
    match opt {
        Opt.Some(r) { << *r }
        Opt.None { << 0 }
    }
}

fn peek_or_fallback(xs &[]int, limit int) &int {
    match find_gt(xs, limit) {
        Opt.Some(r) { << r }
        Opt.None { << &xs[0] }
    }
}

fn next_node_mut(cur $&Node) Opt#$&Node {
    if cur.next.len > 0 {
        << Opt.Some($&cur.next[0])
    }
    << Opt#$&Node.None
}

fn test_ref_enums() int {
    $xs := [3, 11, 27, 5]
    a := find_gt(&xs, 20)
    b := find_gt(&xs, 100)
    v1 := extract_or_zero(a)
    v2 := extract_or_zero(b)
    v3 := *peek_or_fallback(&xs, 10)
    h := Holder{items: [1, 8, 19]}
    h_opt := h.first_over(15)
    v4 := extract_or_zero(h_opt)

    match find_mut_gt($&xs, 25) {
        Opt.Some(mr) {
            *mr += 3
        }
        Opt.None {}
    }
    p1 := 7
    p2 := 9
    rp := RefPair.Pair(&p1, &p2)
    $psum := 0
    match rp {
        RefPair.Pair(ra, rb) {
            psum = *ra + *rb
        }
        RefPair.Empty {
            psum = -1
        }
    }
    << v1 + v2 + v3 + v4 + xs[2] + psum
}

fn test_loop_cond_and_outer_rebind() int {
    xs := [4, 19, 7, 42, 13]
    $best := &xs[0]
    for i in 1:xs.len {
        if xs[i] > *best {
            best = &xs[i]
        }
    }

    $a := 10
    $b := 20
    $c := 30
    $r := &a
    for step in 0:3 {
        if step == 1 {
            r = &b
        } else if step == 2 {
            r = &c
        }
    }

    $ma := 5
    $mb := 7
    $mr := $&ma
    for k in 0:2 {
        *mr += 1
        if k == 0 {
            mr = $&mb
        }
    }
    << *best + *r + ma + mb
}

fn test_while_self_reborrow_and_continue_break() int {
    $root := Node{
        val: 2,
        next: [Node{
            val: 5,
            next: [Node{val: 11, next: []Node{}}]
        }]
    }
    $sum := 0
    $cur := $&root
    $hops := 0
    while hops < 3 {
        cur.val += 1
        sum += cur.val
        hops += 1
        if cur.next.len == 0 {
            <-
        }
        cur = $&cur.next[0]
    }

    $head := Node{
        val: 100,
        next: [Node{val: 200, next: []Node{}}]
    }
    $wsum := 0
    $iter := 0
    $pos := $&head
    while iter < 4 {
        iter += 1
        wsum += pos.val
        match next_node_mut(pos) {
            Opt.Some(nxt) {
                pos = nxt
                ->
            }
            Opt.None {
                <-
            }
        }
    }

    o1 := 13
    o2 := 17
    $refs := []&int{}
    for j in 0:2 {
        if j == 0 {
            refs.push(&o1)
        } else {
            refs.push(&o2)
        }
    }
    $rsum := 0
    for j in 0:refs.len {
        rsum += *refs[j]
    }
    << sum + wsum + rsum
}

fn test_ref_enum_rebind_in_loop() int {
    x := 50
    y := 60
    $opt := Opt#&int.None
    for i in 0:3 {
        if i == 0 {
            opt = Opt.Some(&x)
        } else {
            opt = Opt.Some(&y)
        }
    }
    << extract_or_zero(opt)
}

fn main() {
    a := test_ref_enums()
    b := test_loop_cond_and_outer_rebind()
    c := test_while_self_reborrow_and_continue_break()
    d := test_ref_enum_rebind_in_loop()
    if a != 103 || b != 86 || c != 351 || d != 60 {
        eprintln("FAIL: a=" + str(a) + " b=" + str(b) + " c=" + str(c) + " d=" + str(d))
        <<< 1
    }
    println("P2-1 loop reborrow & ref enum PASS: " + str(a + b + c + d))
}
""",
        expect_stdout_lines=("P2-1 loop reborrow & ref enum PASS: 600",),
    ),
    PosCase(
        name="m156_ok_let_unrelated_arg",
        code="""@main
fn pick_first(a &a int, b &int) &a int {
    _ := *b
    << a
}
fn main() int {
    $x := 1
    $y := 2
    r := pick_first(&x, &y)
    y = 5
    println(*r)
    println(y)
    << 0
}
""",
        expect_stdout="1\n5\n",
    ),
    PosCase(
        name="m156_method_recv_lifetime_ok",
        code="""@main
struct S { v int }
fn (s &a S) get(o &int) &a int {
    _ := *o
    << &s.v
}
fn keep(s &a S) &a int {
    loc := 3
    << s.get(&loc)
}
fn main() int {
    s := S{v: 4}
    println(*keep(&s))
    << 0
}
""",
        expect_stdout="4\n",
    ),
    PosCase(
        name="p162_ref_field_nll_rebind",
        code="""@main

struct H {
    r $&string
}

fn main() int {
    $a := "a" + "b"
    $b := "c" + "d"
    $h := H{r: $&a}
    h.r = $&b
    shared := &a
    println(shared.len)
    h.r.push_str("x")
    println(b)
    << 0
}
""",
        expect_stdout="2\ncdx\n",
    ),
    PosCase(
        name="p162_a1_disjoint_field_rebind",
        code="""@main

struct Pair {
    x $&string
    y $&string
}

fn main() int {
    $a := "a" + "b"
    $b := "c" + "d"
    $c := "e" + "f"
    $p := Pair{x: $&a, y: $&b}
    p.x = $&c
    shared := &a
    println(shared.len)
    p.x.push_str("1")
    p.y.push_str("2")
    println(c)
    println(b)
    << 0
}
""",
        expect_stdout="2\nef1\ncd2\n",
    ),
    PosCase(
        name="p162_b_same_owner_rebind",
        code="""@main

struct H {
    r $&string
}

fn main() int {
    $a := "a" + "b"
    $h := H{r: $&a}
    h.r = $&a
    h.r.push_str("x")
    println(a)
    << 0
}
""",
        expect_stdout="abx\n",
    ),
    PosCase(
        name="p162_c_move_preserves_field_tags",
        code="""@main

struct H {
    r $&string
}

fn main() int {
    $a := "a" + "b"
    $b := "c" + "d"
    $h := H{r: $&a}
    $h2 := h
    h2.r = $&b
    shared := &a
    println(shared.len)
    h2.r.push_str("x")
    println(b)
    << 0
}
""",
        expect_stdout="2\ncdx\n",
    ),
    PosCase(
        name="p162_e2_both_branch_rebind",
        code="""@main

struct H {
    r $&string
}

fn main() int {
    $a := "a" + "b"
    $b := "c" + "d"
    $c := "e" + "f"
    $h := H{r: $&a}
    cond := true
    if cond {
        h.r = $&b
    } else {
        h.r = $&c
    }
    shared := &a
    println(shared.len)
    h.r.push_str("x")
    println(b)
    << 0
}
""",
        expect_stdout="2\ncdx\n",
    ),
    PosCase(
        name="p1_1_split_mut_oob_neg",
        code="""@main
fn main() int {
    $xs := [10, 20, 30]
    $sp := xs.split_mut(-1)
    << sp.left.len
}
""",
        expect_trap=True,
    ),
    PosCase(
        name="p1_1_split_mut_oob_over",
        code="""@main
fn main() int {
    $xs := [10, 20, 30]
    n := xs.len
    $sp := xs.split_mut(n + 1)
    << sp.left.len
}
""",
        expect_trap=True,
    ),
    PosCase(
        name="interp_brace_and_literal_dollar",
        code="""@main
const RAW_CONST = "${not_interp}"
static_assert(true, "msg ${not_interp}")
fn main() int {
    name := "Ada"
    n := 42
    println("hi ${name} #${n}")
    println("esc \\${name} bare=$ $1 $$ $name $(cmd) CONOUT$")
    raw := `${name}`
    println(RAW_CONST + "|" + raw)
    match raw {
        "${name}" { println("match_literal") }
        else { println("match_miss") }
    }
    << 0
}
""",
        expect_stdout="hi Ada #42\nesc ${name} bare=$ $1 $$ $name $(cmd) CONOUT$\n${not_interp}|${name}\nmatch_literal\n",
    ),
    PosCase(
        name="divc_signed_overflow_and_parse_duration",
        code="""@main

#time

fn limit(s &string) int {
    c := (*s)[0] & 255
    if c < 48 || c > 57 { << 0 }
    << ((-9223372036854775807 - 1) + (c - 48)) / 10
}

fn mul_wrap_div(a int, b int) int {
    if a < 0 || b < 0 { << 0 }
    << (a * b) / 10
}

fn main() int {
    println(str(limit(&"1")) + "|" + str(limit(&"0")) + "|" + str(limit(&"9")))
    println(mul_wrap_div(1 << 40, 1 << 23))
    specs := ["0", "1ns", "1us", "1ms", "1s", "1m", "1h30m", "-2s500ms"]
    for i in 0:specs.len {
        d := time.parse_duration(&specs[i]) >>> (err) {
            eprintln("ERR " + specs[i] + ": " + err.msg())
            << 1
        }
        println(specs[i] + "=" + str(d))
    }
    << 0
}
""",
        expect_stdout=(
            "-922337203685477580|-922337203685477580|-922337203685477579\n"
            "-922337203685477580\n"
            "0=0\n1ns=1\n1us=1000\n1ms=1000000\n1s=1000000000\n"
            "1m=60000000000\n1h30m=5400000000000\n-2s500ms=-2500000000\n"
        ),
    ),
    PosCase(
        name="shared_temp_clone_drop",
        code="""@main

#sync

struct Tracked {
    id int
}

fn (t $&Tracked) drop() {
    println("drop:" + str(t.id))
}

fn peek_shared(s &sync.Shared#Tracked) int {
    << s.strong_count()
}

fn run_scope() int {
    h := sync.shared(Tracked{id: 42})
    if true {
        c := h.clone()
        println("named:" + str(c.strong_count()))
    }
    println("after_named:" + str(h.strong_count()))
    println("temp_sc:" + str(h.clone().strong_count()))
    println("after_temp_sc:" + str(h.strong_count()))
    if true {
        c2 := h.clone().clone()
        println("chain:" + str(c2.strong_count()))
    }
    println("after_chain:" + str(h.strong_count()))
    println("temp_get:" + str(h.clone().get().id))
    println("after_temp_get:" + str(h.strong_count()))
    println("borrow_temp:" + str(peek_shared(&h.clone())))
    println("after_borrow:" + str(h.strong_count()))
    h.clone()
    println("after_discard:" + str(h.strong_count()))
    println("oneshot_sc:" + str(sync.shared(Tracked{id: 7}).strong_count()))
    println("oneshot_get:" + str(sync.shared(Tracked{id: 8}).get().id))
    << h.strong_count()
}

fn main() int {
    rem := run_scope()
    println("done:" + str(rem))
    << 0
}
""",
        expect_stdout=(
            "named:2\nafter_named:1\n"
            "temp_sc:2\nafter_temp_sc:1\n"
            "chain:2\nafter_chain:1\n"
            "temp_get:42\nafter_temp_get:1\n"
            "borrow_temp:2\nafter_borrow:1\n"
            "after_discard:1\n"
            "oneshot_sc:1\ndrop:7\n"
            "oneshot_get:8\ndrop:8\n"
            "drop:42\ndone:1\n"
        ),
    ),
    PosCase(
        name="narrow_int_const_and_saturate_u32_mul",
        code="""@main

#errors

const D = int(u8(255) + u8(1))
const I8_WRAP = int(i8(127) + i8(1))
const U8_LIT = int(u8(255) + 1)
const U16_WRAP = int(u16(65535) + u16(2))

fn rt_u8_add(a u8, b u8) int {
    << int(a + b)
}

@arith(saturate)
fn sat_u32_mul(a u32, b u32) u32 {
    << a * b
}

@noreturn
fn halt_exit() {
    <<< 0
}

@noreturn
fn halt_spin() {
    while true {}
}

fn may_read(fail bool) int {
    if fail { >> errors.new("boom") }
    << 9
}

fn catch_if_return(use_first bool) int {
    n := may_read(true) >>> (e) {
        _ := e.msg()
        if use_first {
            << 1
        } else {
            << 2
        }
    }
    << n
}

fn catch_loop_ctrl(stop bool) int {
    $acc := 0
    $k := 0
    while k < 3 {
        k += 1
        x := may_read(k == 2) >>> (e) {
            _ := e.msg()
            if stop {
                <-
            } else {
                ->
            }
        }
        acc += x
    }
    << acc
}

fn catch_match_return(sel int) int {
    n := may_read(true) >>> (e) {
        _ := e.msg()
        match sel {
            0 { << 30 }
            else { << 40 }
        }
    }
    << n
}

fn main() int {
    _ := halt_exit
    _ := halt_spin
    println(str(D) + "|" + str(rt_u8_add(u8(255), u8(1))) + "|" + str(I8_WRAP) + "|" + str(U8_LIT) + "|" + str(U16_WRAP))
    println(str(int(sat_u32_mul(u32(4000000000), u32(4000000000)))) + "|" + str(int(sat_u32_mul(u32(4000000000), u32(2)))) + "|" + str(int(sat_u32_mul(u32(3), u32(4)))))
    println(str(catch_if_return(true)) + "|" + str(catch_if_return(false)) + "|" + str(catch_loop_ctrl(true)) + "|" + str(catch_loop_ctrl(false)) + "|" + str(catch_match_return(0)) + "|" + str(catch_match_return(1)))
    << 0
}
""",
        expect_stdout=(
            "0|0|-128|0|1\n"
            "4294967295|4294967295|12\n"
            "1|2|9|18|30|40\n"
        ),
    ),
    PosCase(
        name="stdlib_csv_utf8_time9999_json_stream",
        code="""@main

#encoding/csv
#encoding/json
#time

fn main() int {
    // 1. CSV multi-byte UTF-8 delimiter U+FF0C (EF BC 8C)
    $w := csv.new_writer()
    w.set_comma(65292)
    w.write(&["a", "b"])
    w.write(&["x，1", "y"])
    txt := w.text()
    r0 := strings_index_ok(&txt)
    $rd := csv.new_reader(txt)
    rd.set_comma(65292)
    rows := rd.read_all() >>> (err) {
        println("CSV_ERR:" + err.msg())
        << 1
    }
    if rows.len != 2 || rows[0].len != 2 || rows[0][0] != "a" || rows[0][1] != "b" || rows[1][0] != "x，1" || rows[1][1] != "y" {
        println("CSV_MISMATCH")
        << 1
    }
    println("CSV=" + r0 + "|" + str(rows.len) + "|" + rows[1][0])

    // 2. Unix milli/micro year 9999 and negative boundary round-trip
    t9999 := time.date(9999, 12, 31, 23, 59, 59, 123000000)
    tm := time.unix_milli(t9999.unix_milli())
    tu := time.unix_micro(t9999.unix_micro())
    tneg := time.unix_milli(-1)
    println("TIME=" + str(tm.year()) + "-" + str(tm.month()) + "-" + str(tm.day()) + "|" + str(tu.year()) + "-" + str(tu.month()) + "-" + str(tu.day()) + "|" + str(tneg.sec) + "." + str(tneg.nsec))

    // 3. Streaming JSON token() + more() + decode_next()
    $dec := json.new_decoder(&"[1, 2]")
    t0 := dec.token() >>> (err) {
        println("J0:" + err.msg())
        << 1
    }
    $vals := []string{}
    while dec.more() {
        sub := dec.decode_next() >>> (err) {
            println("JN:" + err.msg())
            << 1
        }
        vals.push(sub.text(sub.root_idx))
    }
    t1 := dec.token() >>> (err) {
        println("J1:" + err.msg())
        << 1
    }
    $dec2 := json.new_decoder(&"{\\"a\\":[10,20],\\"b\\":30}")
    _ := dec2.token() >>> (err) { << 1 }
    $kvals := []string{}
    while dec2.more() {
        kt := dec2.token() >>> (err) { << 1 }
        dv := dec2.decode_next() >>> (err) { << 1 }
        if dv.kind(dv.root_idx) == 1 {
            kvals.push(kt.text + ":" + dv.text(dv.at(dv.root_idx, 0)) + "+" + dv.text(dv.at(dv.root_idx, 1)))
        } else {
            kvals.push(kt.text + ":" + dv.text(dv.root_idx))
        }
    }
    _ := dec2.token() >>> (err) { << 1 }
    println("JSON=" + str(t0.kind) + "|" + vals[0] + "," + vals[1] + "|" + str(t1.kind) + "|" + kvals[0] + "," + kvals[1])
    << 0
}

fn strings_index_ok(s &string) string {
    if s.len >= 5 && ((*s)[1] & 255) == 0xEF && ((*s)[2] & 255) == 0xBC && ((*s)[3] & 255) == 0x8C {
        << "EFBC8C"
    }
    << "BADBYTES"
}
""",
        expect_stdout=(
            "CSV=EFBC8C|2|x，1\n"
            "TIME=9999-12-31|9999-12-31|-1.999000000\n"
            "JSON=3|1,2|4|a:10+20,b:30\n"
        ),
    ),
    PosCase(
        name="os_entries_newline_filename",
        code=r"""@main

#os

fn expect_missing_entries(p string) bool {
    _ := os.entries(p) >>> (err) {
        _ := err
        << true
    }
    << false
}

fn path_exists(p string) bool {
    _ := os.stat(p) >>> (err) {
        _ := err
        << false
    }
    << true
}

fn main() int {
    base := os.temp_dir()
    dir := base + "/xu_nl_test_" + str(os.getpid())
    _ := os.remove_all(dir + "")
    os.mkdir_all(dir + "") >>> (err) {
        println("MKDIR_ERR:" + err.msg())
        << 1
    }
    nl_name := "day1\nday2.txt"
    os.write(dir + "/" + nl_name, "hello-nl") >>> (err) {
        println("WRITE_NL_ERR:" + err.msg())
        << 1
    }
    os.write(dir + "/plain.txt", "hello-plain") >>> (err) {
        println("WRITE_PLAIN_ERR:" + err.msg())
        << 1
    }
    ents := os.entries(dir + "") >>> (err) {
        println("ENTRIES_ERR:" + err.msg())
        << 1
    }
    $found_nl := false
    $found_plain := false
    for i in 0:ents.len {
        if ents[i].name == nl_name && !ents[i].is_dir {
            found_nl = true
        } else if ents[i].name == "plain.txt" && !ents[i].is_dir {
            found_plain = true
        }
    }
    if ents.len != 2 || !found_nl || !found_plain {
        println("ENTRIES_MISMATCH:" + str(ents.len))
        << 1
    }
    dfs := os.dir_fs(dir + "")
    dents := dfs.read_dir(".") >>> (err) {
        println("DIRFS_ERR:" + err.msg())
        << 1
    }
    $df_nl := false
    for i in 0:dents.len {
        if dents[i].name == nl_name && !dents[i].is_dir {
            df_nl = true
        }
    }
    if dents.len != 2 || !df_nl {
        println("DIRFS_MISMATCH:" + str(dents.len))
        << 1
    }
    got := os.read(dir + "/" + nl_name) >>> (err) {
        println("READ_NL_ERR:" + err.msg())
        << 1
    }
    if got != "hello-nl" {
        println("READ_MISMATCH:" + got)
        << 1
    }
    if !expect_missing_entries(dir + "/does-not-exist") {
        println("MISSING_NO_ERR")
        << 1
    }
    rc := os.remove_all(dir + "")
    if rc != 0 || path_exists(dir + "") {
        println("RM_FAIL:" + str(rc))
        << 1
    }
    println("OS_ENTRIES_NL=PASS")
    << 0
}
""",
        expect_stdout="OS_ENTRIES_NL=PASS\n",
    ),
    PosCase(
        name="stdlib_script_soft_errors_fiber_aot",
        code=r"""@main

bc #script/bytecode
sc #script/compiler
vm #script/vm
aot #script/aot
#math
#strings
#errors

fn near(a f64, b f64) bool {
    << math.abs(a - b) < 0.000001
}

fn compile_err_contains(src string, schema string, needle string) bool {
    _ := sc.compile(src, schema, "probe.xus") >>> (err) {
        msg := err.msg()
        << strings.contains(&msg, needle)
    }
    << false
}

fn run() int {
    schema_err := "{\"profile\":\"xu-scalar-v1\",\"module\":\"demo/probe\",\"class\":\"Probe\",\"fields\":[{\"id\":1,\"name\":\"acc\",\"type\":\"f64\",\"default\":0.0}],\"handlers\":[{\"id\":10,\"name\":\"on_hit\"}],\"coroutines\":[{\"id\":20,\"name\":\"co_run\"}]}"
    assert(compile_err_contains("@demo/probe\n'bad'\n", schema_err + "", "probe.xus:2:1: error:"))
    assert(compile_err_contains("@demo/probe\nstruct Probe {", schema_err + "", "error:"))
    assert(compile_err_contains("module demo", schema_err + "", "probe.xus:1:1: error:"))
    assert(compile_err_contains("@demo/probe\nstruct Probe {\n    acc f64\n}\nfn (self $&Probe) tick(a f64, b f64) f64 {\n    emit_signal#f64(\"moved\", 1.0)\n    << a\n}\n", schema_err + "", "outside the scalar script profile"))
    assert(compile_err_contains("@demo/probe\nstruct Probe {\n    acc f64\n}\nfn (self $&Probe) tick(a f64, b f64) f64 {\n    emit_signal#(\"moved\", 1.0)\n    << a\n}\n", schema_err + "", "error:"))

    bad_coro := "@demo/probe\nstruct Probe {\n    acc f64\n}\nfn (self $&Probe) tick(a f64, b f64) f64 {\n    << a + b\n}\nfn (self $&Probe) on_hit(v f64) f64 {\n    << v\n}\nfn (self $&Probe) co_run() f64 {\n    << 0.0\n}\n"
    assert(compile_err_contains(bad_coro, schema_err + "", "coroutine callback requires one immutable f64 argument"))

    schema := "{\"profile\":\"xu-scalar-v1\",\"module\":\"demo/actor\",\"class\":\"Actor\",\"fields\":[{\"id\":1,\"name\":\"acc\",\"type\":\"f64\",\"default\":1.0},{\"id\":2,\"name\":\"bonus\",\"type\":\"f64\",\"default\":2.0}],\"signals\":[{\"id\":7,\"name\":\"fired\"}],\"handlers\":[{\"id\":11,\"name\":\"on_boost\"}],\"coroutines\":[{\"id\":21,\"name\":\"pulse\"}]}"
    src := "@demo/actor\nstruct Actor {\n    acc f64\n    bonus f64\n}\nfn (self $&Actor) tick(arg0 f64, arg1 f64) f64 {\n    self.acc = self.acc + arg0\n    h := fetch_bonus(arg1)\n    total := self.acc + self.bonus + h\n    emit_signal(\"fired\", total)\n    << total\n}\nfn (self $&Actor) on_boost(v f64) f64 {\n    h := fetch_bonus(v)\n    << self.bonus + h\n}\nfn (self $&Actor) pulse(seed f64) f64 {\n    self.acc = self.acc + seed\n    yield_frame()\n    sig := yield_signal(7.0)\n    self.bonus = self.bonus + sig\n    << self.acc + self.bonus\n}\n"

    opts := sc.CompileOptions{
        primary_name: "tick",
        arg0_name: "arg0",
        arg1_name: "arg1",
        intrinsics: [sc.HostIntrinsic{name: "fetch_bonus", id: 101, argc: 1}]
    }
    prog := sc.compile_with_options(src, schema, "actor.xus", &opts) >>>
    encoded := prog.encode() >>>
    decoded := bc.decode(&encoded) >>>
    assert(decoded.fingerprint() == prog.fingerprint())

    $inst := vm.instantiate(decoded) >>>
    inst.begin_sync_main(3.0, 5.0, vm.DEFAULT_BUDGET, 10000.0) >>>
    s1 := inst.resume_sync_fiber() >>>
    assert(s1.status == vm.STEP_HOST_CALL && s1.host_fn == 101)
    inst.set_state(2, 50.0) >>>
    inst.set_state(1, 999.0) >>>
    inst.provide_sync_host_result(10.0) >>>
    s2 := inst.resume_sync_fiber() >>>
    assert(s2.status == vm.STEP_COMPLETED && near(s2.value, 64.0))
    assert(near(inst.state(1) >>>, 4.0) && near(inst.state(2) >>>, 50.0))

    inst.begin_sync_handler(11, 2.0, vm.DEFAULT_BUDGET, 10000.0) >>>
    hs1 := inst.resume_sync_fiber() >>>
    assert(hs1.status == vm.STEP_HOST_CALL)
    inst.set_state(2, 100.0) >>>
    inst.provide_sync_host_result(7.0) >>>
    hs2 := inst.resume_sync_fiber() >>>
    assert(hs2.status == vm.STEP_COMPLETED && near(hs2.value, 107.0))

    pure_schema := "{\"profile\":\"xu-scalar-v1\",\"module\":\"demo/pure\",\"class\":\"Pure\",\"fields\":[{\"id\":1,\"name\":\"x\",\"type\":\"f64\",\"default\":2.0}],\"signals\":[]}"
    pure_src := "@demo/pure\nstruct Pure {\n    x f64\n}\nfn (self $&Pure) tick(arg0 f64, arg1 f64) f64 {\n    v := clamp(self.x + arg0 * arg1, 0.0, 100.0)\n    self.x = v\n    << v\n}\n"
    pure_mod := sc.compile(pure_src, pure_schema, "pure.xus") >>>
    bundle := aot.compile_aot(&pure_mod, "demo_pure_aot", "pure_") >>>
    assert(bundle.fingerprint == pure_mod.fingerprint())
    println("STDLIB_SCRIPT=PASS")
    << 0
}

fn main() int {
    << run() >>> (err) {
        println("ERR:" + err.msg())
        << 1
    }
}
""",
        expect_stdout="STDLIB_SCRIPT=PASS\n",
    ),
    PosCase(
        name="r47_opt_pillars",
        code="""@main
#container/heap

struct Pair {
    a []int
    b []int
}

fn sum_pair(p &Pair, n int) int {
    $s := 0
    for i in 0:n {
        if p.a[i] >= 0 {
            s += p.b[i]
        }
    }
    << s
}

fn less_desc(a &int, b &int) bool {
    << *a > *b
}

fn run() int {
    $h := heap.new_indexed_ints()
    s0 := h.push(50)
    s1 := h.push(20)
    s2 := h.push(40)
    _ := h.decrease_key(s0, 10)
    _ := h.update(s2, 5)
    assert(h.contains(s1) && (h.peek() >>>) == 5 && (h.peek_slot() >>>) == s2)
    v0 := h.pop() >>>
    v1 := h.remove_slot(s1) >>>
    s3 := h.push(15)
    v2 := h.pop() >>>
    v3 := h.pop() >>>
    assert(v0 == 5 && v1 == 20 && v2 == 10 && v3 == 15 && h.is_empty() && !h.contains(s3))

    $gh := heap.new_indexed_heap#int(less_desc)
    gs0 := gh.push(12)
    gs1 := gh.push(30)
    _ := gh.update(gs0, 45)
    assert((gh.peek() >>>) == 45 && (gh.pop_slot() >>>) == gs0 && (gh.pop() >>>) == 30 && !gh.contains(gs1))

    $p := Pair{a: []int{}, b: []int{}}
    for i in 0:16 {
        p.a.push(i & 7)
        p.b.push(250 + i * 3)
    }
    $acc := sum_pair(&p, 16)
    for i in 0:16 {
        d := p.b[p.a[i]]
        acc += (i * 1000) / d
    }
    println(acc)
    << 0
}

fn main() int {
    << run() >>> (err) {
        println("ERR:" + err.msg())
        << 1
    }
}
""",
        expect_stdout="4810\n",
    ),
    PosCase(
        name="r48_opt_pillars",
        code="""@main

struct ArenaTree {
    vals []int
    lefts []int
    rights []int
    count int
    root int
}

fn tree_new(cap int) ArenaTree {
    $v := []int{}
    $l := []int{}
    $r := []int{}
    $i := 0
    while i < cap {
        v.push(0)
        l.push(-1)
        r.push(-1)
        i += 1
    }
    << ArenaTree{ vals: ~v, lefts: ~l, rights: ~r, count: 0, root: -1 }
}

fn tree_alloc(t $&ArenaTree, x int) int {
    nid := t.count
    t.count = nid + 1
    t.vals[nid] = x
    t.lefts[nid] = -1
    t.rights[nid] = -1
    << nid
}

fn tree_sum_chain(t &ArenaTree) int {
    $cur := t.root
    $acc := 0
    while cur != -1 {
        acc += t.vals[cur]
        cur = t.rights[cur]
    }
    << acc
}

fn l2_sq16(a &[]int, oa int, b &[]int, ob int) int {
    $s := 0
    $k := 0
    while k < 16 {
        d := a[oa + k] - b[ob + k]
        s += d * d
        k += 1
    }
    << s
}

fn main() {
    $t := tree_new(32)
    n0 := tree_alloc($&t, 10)
    n1 := tree_alloc($&t, 25)
    n2 := tree_alloc($&t, 40)
    t.root = n0
    t.rights[n0] = n1
    t.rights[n1] = n2
    println(tree_sum_chain(&t))

    $va := []int{}
    $vb := []int{}
    $hist := []int{}
    for _ in 0:4 { hist.push(0) }
    $i := 0
    while i < 64 {
        va.push((i * 7 - 50) & 127)
        vb.push((i * 3 - 20) & 127)
        hist[i & 3] += 1
        i += 1
    }
    println(l2_sq16(&va, 0, &vb, 16))

    $classes := 1
    $rk := []int{}
    for _ in 0:64 { rk.push(0) }
    $j := 1
    while j < 64 {
        if (va[j] & 3) != (va[j - 1] & 3) { classes += 1 }
        rk[j] = classes - 1
        j += 1
    }
    $eq_cnt := 0
    $idx := 53 & (0 - 32)
    target := hist[0] & 3
    while idx < 53 {
        if (va[idx] & 3) == target { eq_cnt += 1 }
        idx += 1
    }
    println(rk[63] + hist[0] + eq_cnt)
}
""",
        expect_stdout_lines=("75", "42304", "84"),
    ),
]
