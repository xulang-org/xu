"""Negative compile-time & JSON diagnostic cases for the v0.18 feature gate."""

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class NegCase:
    name: str
    code: str
    expect_substrings: tuple[str, ...]
    diag_code: Optional[str] = None
    check_timeline_json: bool = False
    allow_noise: bool = False


NEG_CASES: list[NegCase] = [
    # Stage 1 (P0): disjoint field borrows, M156, ownership codes, JSON timeline
    NegCase(
        name="p0_same_field_mut_conflict",
        code="""@main
struct Pair { a int\n b int }
fn main() {
    $s := Pair{a: 1, b: 2}
    p := $&s.a
    q := $&s.a
    *p = 3
    *q = 4
}
""",
        expect_substrings=("cannot borrow", "mutable"),
        diag_code="XU021",
        check_timeline_json=True,
    ),
    NegCase(
        name="p0_shared_field_write_conflict",
        code="""@main
struct Pair { a int\n b int }
fn main() {
    $s := Pair{a: 1, b: 2}
    p := &s.a
    s.a = 3
    println(str(*p))
}
""",
        expect_substrings=("cannot assign", "borrowed"),
        diag_code="XU021",
        check_timeline_json=True,
    ),
    NegCase(
        name="p0_xu022_immutable_field_write",
        code="""@main
struct Pair { a int\n b int }
fn main() {
    s := Pair{a: 1, b: 2}
    s.a = 3
}
""",
        expect_substrings=("cannot assign", "immutable"),
        diag_code="XU022",
    ),
    NegCase(
        name="p0_parent_child_overlap",
        code="""@main
struct Inner { x int\n y int }
struct Outer { sub Inner\n other int }
fn main() {
    $o := Outer{sub: Inner{x: 1, y: 2}, other: 3}
    p := $&o.sub
    q := $&o.sub.x
    p.y = 5
    *q = 6
}
""",
        expect_substrings=("cannot borrow", "mutable"),
        diag_code="XU021",
    ),
    NegCase(
        name="p0_whole_and_field_overlap",
        code="""@main
struct Pair { a int\n b int }
fn main() {
    $s := Pair{a: 1, b: 2}
    p := $&s
    q := $&s.a
    p.b = 5
    *q = 6
}
""",
        expect_substrings=("cannot borrow", "mutable"),
        diag_code="XU021",
        check_timeline_json=True,
    ),
    NegCase(
        name="p0_union_field_overlap",
        code="""@main
@repr(C)
union U { a int\n b int }
struct Holder { u U\n z int }
fn main() {
    $h := Holder{u: U{a: 1}, z: 2}
    unsafe {
        pa := $&h.u.a
        pb := $&h.u.b
        *pa = 10
        *pb = 20
    }
}
""",
        expect_substrings=("cannot borrow", "mutable"),
        diag_code="XU021",
    ),
    NegCase(
        name="p0_same_array_dynamic_index_overlap",
        code="""@main
struct Buckets { xs []int\n ys []int }
fn main() {
    $bk := Buckets{xs: [1, 2], ys: [3, 4]}
    i := 0
    j := 0
    rx := $&bk.xs[i]
    ry := $&bk.xs[j]
    *rx = 10
    *ry = 20
}
""",
        expect_substrings=("cannot borrow", "mutable"),
        diag_code="XU021",
    ),
    NegCase(
        name="p0_same_vec_push_len_conflict",
        code="""@main
struct State { marks []int\n other []int }
fn main() {
    $st := State{marks: [1], other: [2]}
    st.marks.push(st.marks.len)
}
""",
        expect_substrings=("cannot", "borrow"),
    ),
    NegCase(
        name="p0_call_return_subpath_soundness",
        code="""@main
struct Inner { x int\n y int }
struct Outer { sub Inner\n other int }
fn pick(o $&Outer) $&Inner {
    << $&o.sub
}
fn main() {
    $o := Outer{sub: Inner{x: 1, y: 2}, other: 3}
    r := pick($&o)
    q := $&r.y
    p := $&o.sub
    p.y = 10
    *q = 20
}
""",
        expect_substrings=("cannot", "borrow"),
        diag_code="XU021",
    ),
    NegCase(
        name="p0_call_return_sub_prefix_soundness",
        code="""@main
struct Inner { x int\n y int }
struct Outer { sub Inner\n other int }
fn pick_x(s $&Inner) $&int {
    << $&s.x
}
fn main() {
    $o := Outer{sub: Inner{x: 1, y: 2}, other: 3}
    rx := pick_x($&o.sub)
    py := $&o.sub.y
    *rx = 10
    *py = 20
}
""",
        expect_substrings=("cannot borrow", "mutable"),
        diag_code="XU021",
    ),
    NegCase(
        name="p0_call_return_whole_soundness",
        code="""@main
struct Inner { x int\n y int }
struct Outer { sub Inner\n other int }
fn id_outer(o $&Outer) $&Outer {
    << o
}
fn main() {
    $o := Outer{sub: Inner{x: 1, y: 2}, other: 3}
    r := id_outer($&o)
    q := $&r.other
    p := $&o.sub
    p.x = 10
    *q = 20
}
""",
        expect_substrings=("cannot borrow", "mutable"),
        diag_code="XU021",
    ),
    NegCase(
        name="p0_shared_ref_intermediate_mut_borrow",
        code="""@main
struct Inner { x int\n y int }
struct Outer { sub Inner\n other int }
fn bad(p &Outer) {
    q := $&p.sub.x
    *q = 10
}
fn main() {
    o := Outer{sub: Inner{x: 1, y: 2}, other: 3}
    bad(&o)
}
""",
        expect_substrings=("cannot", "mutable"),
        diag_code="XU021",
    ),
    NegCase(
        name="p0_m156_local_escape_via_wrap",
        code="""@main
fn choose(cond bool, a &a int, b &a int) &a int {
    if cond { << a }
    << b
}
fn bad(p &a int) &a int {
    loc := 1
    << choose(true, p, &loc)
}
fn main() {
    x := 5
    r := bad(&x)
    println(str(*r))
}
""",
        expect_substrings=("cannot return", "local"),
        diag_code="XU023",
    ),
    NegCase(
        name="p0_xu020_move_after_use",
        code="""@main
fn take(s string) {
    println(s)
}
fn main() {
    $s := "hello"
    take(s)
    println(s)
}
""",
        expect_substrings=("moved",),
        diag_code="XU020",
    ),
    # Stage 2 Track 2 (P1-1): split_mut, xu.scope, sync.Shared
    NegCase(
        name="p1_1_mutate_owner_while_split_live",
        code="""@main
fn main() int {
    $xs := [1, 2, 3, 4]
    $sp := xs.split_mut(2)
    xs.push(5)
    sp.left[0] = 9
    << xs[0]
}
""",
        expect_substrings=("borrow", "mut", "moved", "cannot"),
    ),
    NegCase(
        name="p1_1_read_owner_while_split_live",
        code="""@main
fn main() int {
    $xs := [1, 2, 3, 4]
    $sp := xs.split_mut(2)
    tmp := xs[0]
    sp.left[0] = 9 + tmp
    << 0
}
""",
        expect_substrings=("borrow", "cannot", "xs"),
    ),
    NegCase(
        name="p1_1_duplicate_split_mut_field_in_scope",
        code="""@main
fn bump(s $&[$]int) { s[0] = 7 }
fn main() int {
    $xs := [1, 2, 3, 4]
    $sp := xs.split_mut(2)
    xu.scope {
        xu bump($&sp.left)
        xu bump($&sp.left)
    }
    << xs[0]
}
""",
        expect_substrings=("borrow", "cannot", "mut"),
    ),
    NegCase(
        name="p1_1_push_on_slice_view",
        code="""@main
fn main() int {
    $xs := [1, 2, 3, 4]
    $sp := xs.split_mut(2)
    sp.left.push(9)
    << 0
}
""",
        expect_substrings=("view", "[$]int", "push", "cannot"),
    ),
    NegCase(
        name="p1_1_reserve_on_slice_view",
        code="""@main
fn main() int {
    $xs := [1, 2, 3, 4]
    $sp := xs.split_mut(2)
    sp.left.reserve(8)
    << 0
}
""",
        expect_substrings=("view", "[$]int", "reserve", "cannot"),
    ),
    NegCase(
        name="p1_1_return_split_borrowing_local",
        code="""@main
fn leak() [$]int {
    $xs := [1, 2, 3, 4]
    $sp := xs.split_mut(2)
    << sp.left
}
fn main() int {
    v := leak()
    << v.len
}
""",
        expect_substrings=("local", "borrow", "return", "cannot"),
    ),
    NegCase(
        name="p1_1_detached_xu_borrow_outside_scope",
        code="""@main
fn reader(p &int) { _ := *p }
fn main() int {
    x := 42
    xu reader(&x)
    << 0
}
""",
        expect_substrings=("xu", "borrow", "scope", "cannot"),
    ),
    NegCase(
        name="p1_1_scoped_xu_borrow_inner_if_local",
        code="""@main
fn reader(p &int) { _ := *p }
fn main() int {
    xu.scope {
        if true {
            inner := 9
            xu reader(&inner)
        }
    }
    << 0
}
""",
        expect_substrings=("drops before xu.scope", "xu.scope"),
    ),
    NegCase(
        name="p1_1_two_mut_tasks_same_var_in_scope",
        code="""@main
fn bump(p $&int) { *p += 1 }
fn main() int {
    $x := 0
    xu.scope {
        xu bump($&x)
        xu bump($&x)
    }
    << x
}
""",
        expect_substrings=("borrow", "mut", "cannot"),
    ),
    NegCase(
        name="p1_1_mut_task_in_loop_inside_scope",
        code="""@main
fn bump(p $&int) { *p += 1 }
fn main() int {
    $x := 0
    xu.scope {
        for _ in 0:3 {
            xu bump($&x)
        }
    }
    << x
}
""",
        expect_substrings=("loop", "xu.scope", "mut", "cannot"),
    ),
    NegCase(
        name="p1_1_read_task_then_mutate_in_scope",
        code="""@main
fn reader(p &int) { _ := *p }
fn main() int {
    $x := 1
    xu.scope {
        xu reader(&x)
        x = 2
    }
    << x
}
""",
        expect_substrings=("borrow", "cannot", "x"),
    ),
    NegCase(
        name="p1_1_shared_non_send_ref",
        code="""@main
#sync
fn main() int {
    x := 7
    _ := sync.shared(&x)
    << 0
}
""",
        expect_substrings=("Send", "sync.shared"),
    ),
    NegCase(
        name="p1_1_move_shared_while_get_ref_live",
        code="""@main
#sync
fn take(s sync.Shared#[]int) { _ := s.strong_count() }
fn main() int {
    s := sync.shared([1, 2, 3])
    r := s.get()
    take(s)
    << r[0]
}
""",
        expect_substrings=("borrow", "cannot", "s"),
    ),
    NegCase(
        name="p1_1_use_after_move_shared",
        code="""@main
#sync
fn take(s sync.Shared#[]int) { _ := s.strong_count() }
fn main() int {
    s := sync.shared([1, 2, 3])
    take(s)
    << s.strong_count()
}
""",
        expect_substrings=("moved", "cannot"),
    ),
    NegCase(
        name="p1_1_reject_tilde_clone_shared",
        code="""@main
#sync
fn main() int {
    s := sync.shared([1, 2, 3])
    s2 := ~s
    << s2.strong_count()
}
""",
        expect_substrings=("resource", "cannot", "clone", "~"),
    ),
    # Stage 2 Track 3 (P1-2): @fields, for const, if const, field_*, @acquire/@release
    NegCase(
        name="p1_2_fields_non_struct",
        code="""@main
fn main() int {
    for const f in @fields(int) {
        _ = f.name
    }
    << 0
}
""",
        expect_substrings=("struct", "@fields"),
    ),
    NegCase(
        name="p1_2_fields_union",
        code="""@main
@repr(C)
union U { a int
 b f64 }
fn main() int {
    for const f in @fields(U) {
        _ = f.name
    }
    << 0
}
""",
        expect_substrings=("not supported on union",),
    ),
    NegCase(
        name="p1_2_for_const_runtime_bound",
        code="""@main
fn main() int {
    n := 3
    for const i in 0:n {
        _ = i
    }
    << 0
}
""",
        expect_substrings=("const", "for const"),
    ),
    NegCase(
        name="p1_2_for_const_exceeds_limit",
        code="""@main
fn main() int {
    $acc := 0
    for const i in 0:300 {
        acc += i
    }
    << acc
}
""",
        expect_substrings=("256", "exceeds"),
    ),
    NegCase(
        name="p1_2_if_const_runtime_cond",
        code="""@main
fn main() int {
    flag := true
    if const flag {
        << 1
    }
    << 0
}
""",
        expect_substrings=("const", "if const"),
    ),
    NegCase(
        name="p1_2_break_directly_in_for_const",
        code="""@main
fn main() int {
    for const i in 0:3 {
        if i == 1 { <- }
    }
    << 0
}
""",
        expect_substrings=("for const", "<-"),
    ),
    NegCase(
        name="p1_2_escape_comptime_field_value",
        code="""@main
struct S { a int }
fn main() int {
    for const f in @fields(S) {
        x := f
        _ = x
    }
    << 0
}
""",
        expect_substrings=("compile-time",),
    ),
    NegCase(
        name="p1_2_field_get_mut_on_shared_ref",
        code="""@main
struct S { a int
 b int }
fn bad(s &S) int {
    r := field_get_mut(s, 0)
    << *r
}
fn main() int {
    s := S{a: 1, b: 2}
    << bad(&s)
}
""",
        expect_substrings=("requires a mutable struct variable", "writable"),
    ),
    NegCase(
        name="p1_2_conflicting_field_get_mut_same_field",
        code="""@main
struct S { a int
 b int }
fn take2(x $&int, y $&int) int { << *x + *y }
fn main() int {
    $s := S{a: 1, b: 2}
    << take2(field_get_mut($&s, 0), field_get_mut($&s, 0))
}
""",
        expect_substrings=("cannot borrow", "mutable"),
    ),
    NegCase(
        name="p1_2_field_set_overwrites_obligation",
        code="""@main
@obligation
struct Res { fd int }
struct Holder { r Res
 n int }
fn main() int {
    $h := Holder{r: Res{fd: 1}, n: 2}
    field_set($&h, 0, Res{fd: 3})
    << 0
}
""",
        expect_substrings=("cannot overwrite live @obligation",),
    ),
    NegCase(
        name="p1_2_ffi_acquire_non_obligation_ret",
        code="""@main
@repr("C")
struct Plain { fd int }
@acquire
extern "C" fn open_plain() Plain
fn main() int { << 0 }
""",
        expect_substrings=("@acquire", "@obligation"),
    ),
    NegCase(
        name="p1_2_ffi_release_non_obligation_param",
        code="""@main
@repr("C")
struct Plain { fd int }
@release
extern "C" fn close_plain(p Plain)
fn main() int { << 0 }
""",
        expect_substrings=("@release", "@obligation"),
    ),
    NegCase(
        name="p1_2_ffi_acquire_undischarged_obligation",
        code="""@main
@repr("C")
@obligation
struct FHandle { fd int }
@acquire
extern "C" fn f_open(v int) FHandle
@release
extern "C" fn f_close(h FHandle)
fn main() int {
    unsafe {
        _h := f_open(7)
    }
    << 0
}
""",
        expect_substrings=("obligation", "discharged", "consumed"),
    ),
    # Stage 3 Track 1 (P2-1): ref-bearing enums and loop back-edge reborrows
    NegCase(
        name="p2_1_dangling_loop_local_back_edge",
        code="""@main
fn main() {
    x := 1
    $r := &x
    for i in 0:2 {
        y := i
        r = &y
    }
    println(*r)
}
""",
        expect_substrings=("loop back-edge",),
    ),
    NegCase(
        name="p2_1_dangling_loop_local_via_continue",
        code="""@main
fn main() {
    x := 1
    $r := &x
    for i in 0:3 {
        y := i
        if i == 1 {
            r = &y
            ->
        }
    }
    println(*r)
}
""",
        expect_substrings=("loop back-edge",),
    ),
    NegCase(
        name="p2_1_dangling_loop_local_via_break",
        code="""@main
fn main() {
    x := 1
    $r := &x
    for i in 0:3 {
        y := i
        r = &y
        <-
    }
    println(*r)
}
""",
        expect_substrings=("loop back-edge",),
    ),
    NegCase(
        name="p2_1_second_iteration_conflict",
        code="""@main
fn main() {
    a := 1
    $b := 2
    $r := &a
    for i in 0:2 {
        b += 1
        v := *r
        println(v)
        r = &b
    }
}
""",
        expect_substrings=("cannot assign to", "borrowed"),
    ),
    NegCase(
        name="p2_1_push_mut_ref_duplicate_in_loop",
        code="""@main
fn main() {
    $x := 1
    $xs := []$&int{}
    for i in 0:2 {
        xs.push($&x)
    }
    println(xs.len)
}
""",
        expect_substrings=("cannot borrow",),
    ),
    NegCase(
        name="p2_1_push_loop_local_ref_in_loop",
        code="""@main
fn main() {
    $xs := []&int{}
    for i in 0:2 {
        y := i
        xs.push(&y)
    }
    println(*xs[0])
}
""",
        expect_substrings=("loop back-edge",),
    ),
    NegCase(
        name="p2_1_return_local_ref_in_enum",
        code="""@main
enum Opt#T { None, Some(T) }
fn bad() Opt#&int {
    x := 42
    << Opt.Some(&x)
}
fn main() {}
""",
        expect_substrings=("cannot return", "local"),
    ),
    NegCase(
        name="p2_1_return_local_ref_via_branch_overwrite_enum",
        code="""@main
enum Opt#T { None, Some(T) }
fn bad(x &int, flag bool) Opt#&int {
    y := 99
    $o := Opt.Some(x)
    if flag {
        o = Opt.Some(&y)
    } else {
        o = Opt#&int.None
    }
    << o
}
fn main() {}
""",
        expect_substrings=("cannot return", "local"),
    ),
    NegCase(
        name="p2_1_ambiguous_multi_ref_enum_return",
        code="""@main
enum Opt#T { None, Some(T) }
fn bad(a &int, b &int, flag bool) Opt#&int {
    if flag {
        << Opt.Some(a)
    }
    << Opt.Some(b)
}
fn main() {}
""",
        expect_substrings=("cannot return", "without explicit lifetimes"),
    ),
    NegCase(
        name="p2_1_mutate_owner_while_enum_holds_ref",
        code="""@main
enum Opt#T { None, Some(T) }
fn main() {
    $x := 10
    o := Opt.Some(&x)
    x = 20
    match o {
        Opt.Some(r) { println(*r) }
        Opt.None {}
    }
}
""",
        expect_substrings=("cannot assign to", "borrowed"),
    ),
    # M156 & M162 soundness negatives from v0.18 audit fixes
    NegCase(
        name="m156_bad_return_wrong_lifetime",
        code="""@main
fn bad(a &a int, b &int) &a int {
    << b
}
fn main() int {
    x := 1
    y := 2
    println(*bad(&x, &y))
    << 0
}
""",
        expect_substrings=("does not match lifetime",),
    ),
    NegCase(
        name="m156_bad_let_returned_param_frozen",
        code="""@main
fn pick_first(a &a int, b &int) &a int {
    _ := *b
    << a
}
fn main() int {
    $x := 1
    $y := 2
    r := pick_first(&x, &y)
    x = 5
    println(*r)
    << 0
}
""",
        expect_substrings=("borrowed",),
    ),
    NegCase(
        name="p162_a2_unrebound_field_still_locked",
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
    shared_b := &b
    println(shared_b.len)
    p.x.push_str("1")
    p.y.push_str("2")
    << 0
}
""",
        expect_substrings=("borrowed as mutable",),
    ),
    NegCase(
        name="p162_d_opaque_factory_soundness",
        code="""@main
struct H {
    r $&string
}
fn make_h(r $&string) H {
    << H{r: r}
}
fn main() int {
    $a := "a" + "b"
    $b := "c" + "d"
    $h := make_h($&a)
    h.r = $&b
    shared := &a
    println(shared.len)
    h.r.push_str("x")
    << 0
}
""",
        expect_substrings=("borrowed as mutable",),
    ),
    NegCase(
        name="p162_e1_one_branch_rebind_still_locked",
        code="""@main
struct H {
    r $&string
}
fn main() int {
    $a := "a" + "b"
    $b := "c" + "d"
    $h := H{r: $&a}
    cond := true
    if cond {
        h.r = $&b
    }
    shared := &a
    println(shared.len)
    h.r.push_str("x")
    << 0
}
""",
        expect_substrings=("borrowed as mutable",),
    ),
    NegCase(
        name="p162_e3_two_branch_rebind_locks_b",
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
    sb := &b
    println(sb.len)
    h.r.push_str("x")
    << 0
}
""",
        expect_substrings=("borrowed as mutable",),
    ),
    NegCase(
        name="p162_e3_two_branch_rebind_locks_c",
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
    sc := &c
    println(sc.len)
    h.r.push_str("x")
    << 0
}
""",
        expect_substrings=("borrowed as mutable",),
    ),
    NegCase(
        name="interp_brace_empty",
        code="""@main
fn main() {
    s := "${}"
    println(s)
}
""",
        expect_substrings=("invalid string interpolation",),
        allow_noise=True,
    ),
    NegCase(
        name="interp_brace_unclosed",
        code="""@main
fn main() {
    x := 1
    s := "${x"
    println(s)
}
""",
        expect_substrings=("invalid string interpolation",),
        allow_noise=True,
    ),
    NegCase(
        name="interp_brace_expr",
        code="""@main
fn main() {
    x := 1
    s := "${x + 1}"
    println(s)
}
""",
        expect_substrings=("invalid string interpolation",),
        allow_noise=True,
    ),
    NegCase(
        name="interp_brace_ident_start_digit",
        code="""@main
fn main() {
    s := "${1x}"
    println(s)
}
""",
        expect_substrings=("invalid string interpolation",),
        allow_noise=True,
    ),
    NegCase(
        name="narrow_int_const_type_mismatch",
        code="""@main
const BAD = u8(1) == i32(1)
fn main() int {
    _ := BAD
    << 0
}
""",
        expect_substrings=("type mismatch",),
    ),
    NegCase(
        name="noreturn_may_return_fallthrough",
        code="""@main
@noreturn
fn halt() {
    println(1)
}
fn main() {
    halt()
}
""",
        expect_substrings=("may return normally",),
    ),
    NegCase(
        name="noreturn_loop_with_break_may_return",
        code="""@main
@noreturn
fn halt_bad() {
    while true {
        <-
    }
}
fn main() {
    halt_bad()
}
""",
        expect_substrings=("may return normally",),
    ),
]
