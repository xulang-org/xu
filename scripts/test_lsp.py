#!/usr/bin/env python3
"""End-to-end JSON-RPC 2.0 test suite for xu-lsp."""

from __future__ import annotations

import argparse
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any


class LspClient:
    """Minimal JSON-RPC 2.0 LSP client over stdio."""

    def __init__(self, lsp_bin: str, env: dict[str, str], timeout: float = 15.0) -> None:
        self.timeout = timeout
        self.proc = subprocess.Popen(
            [lsp_bin],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )
        self._next_id = 1
        self._responses: dict[int, dict[str, Any]] = {}
        self._notifications: list[dict[str, Any]] = []
        self._msg_queue: queue.Queue[dict[str, Any] | None] = queue.Queue()
        self._stderr_lines: list[str] = []
        self._reader_thread = threading.Thread(target=self._read_loop, daemon=True)
        self._stderr_thread = threading.Thread(target=self._stderr_loop, daemon=True)
        self._reader_thread.start()
        self._stderr_thread.start()

    def _stderr_loop(self) -> None:
        assert self.proc.stderr is not None
        while True:
            line = self.proc.stderr.readline()
            if not line:
                break
            self._stderr_lines.append(line.decode("utf-8", errors="replace"))

    def _read_loop(self) -> None:
        assert self.proc.stdout is not None
        stdout = self.proc.stdout
        try:
            while True:
                headers: dict[str, str] = {}
                while True:
                    line_bytes = stdout.readline()
                    if not line_bytes:
                        self._msg_queue.put(None)
                        return
                    line = line_bytes.decode("ascii", errors="replace").strip()
                    if line == "":
                        break
                    if ":" in line:
                        k, v = line.split(":", 1)
                        headers[k.strip().lower()] = v.strip()
                cl_str = headers.get("content-length")
                if cl_str is None:
                    continue
                length = int(cl_str)
                body = b""
                while len(body) < length:
                    chunk = stdout.read(length - len(body))
                    if not chunk:
                        self._msg_queue.put(None)
                        return
                    body += chunk
                msg = json.loads(body.decode("utf-8"))
                self._msg_queue.put(msg)
        except Exception as exc:  # pragma: no cover
            self._stderr_lines.append(f"[reader error] {exc}\n")
            self._msg_queue.put(None)

    def _send(self, payload: dict[str, Any]) -> None:
        assert self.proc.stdin is not None
        raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        frame = f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii") + raw
        self.proc.stdin.write(frame)
        self.proc.stdin.flush()

    def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        msg: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        self._send(msg)

    def request(self, method: str, params: dict[str, Any] | None = None) -> Any:
        req_id = self._next_id
        self._next_id += 1
        msg: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            msg["params"] = params
        self._send(msg)

        deadline = time.monotonic() + self.timeout
        while True:
            if req_id in self._responses:
                resp = self._responses.pop(req_id)
                if "error" in resp:
                    raise AssertionError(f"LSP error for {method}: {resp['error']}")
                return resp.get("result")
            rem = deadline - time.monotonic()
            if rem <= 0:
                raise TimeoutError(
                    f"Timed out waiting for response to {method} (id={req_id}). "
                    f"stderr={''.join(self._stderr_lines)}"
                )
            item = self._msg_queue.get(timeout=rem)
            if item is None:
                raise EOFError(
                    f"LSP closed stdout before responding to {method}. "
                    f"stderr={''.join(self._stderr_lines)}"
                )
            if "id" in item and item["id"] is not None:
                self._responses[int(item["id"])] = item
            else:
                self._notifications.append(item)

    def wait_notification(
        self, method: str, uri: str | None = None, timeout: float | None = None
    ) -> dict[str, Any]:
        t = timeout if timeout is not None else self.timeout
        deadline = time.monotonic() + t
        while True:
            for idx, n in enumerate(self._notifications):
                if n.get("method") == method:
                    if uri is None or n.get("params", {}).get("uri") == uri:
                        return self._notifications.pop(idx)
            rem = deadline - time.monotonic()
            if rem <= 0:
                raise TimeoutError(
                    f"Timed out waiting for notification {method} uri={uri}. "
                    f"stderr={''.join(self._stderr_lines)}"
                )
            item = self._msg_queue.get(timeout=rem)
            if item is None:
                raise EOFError(
                    f"LSP closed stdout before notification {method}. "
                    f"stderr={''.join(self._stderr_lines)}"
                )
            if "id" in item and item["id"] is not None:
                self._responses[int(item["id"])] = item
            else:
                self._notifications.append(item)

    def close(self) -> int:
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
        except Exception:
            pass
        return self.proc.wait(timeout=self.timeout)


def run_tests(lsp_bin: str, compiler_bin: str) -> None:
    repo_root = Path(__file__).resolve().parents[1]
    stdlib_root = repo_root / "src"

    lsp_path = Path(lsp_bin)
    if not lsp_path.is_absolute():
        lsp_path = (repo_root / lsp_path).resolve()
    compiler_path = Path(compiler_bin)
    if not compiler_path.is_absolute():
        compiler_path = (repo_root / compiler_path).resolve()

    assert lsp_path.is_file(), f"LSP binary not found: {lsp_path}"
    assert compiler_path.is_file(), f"Compiler binary not found: {compiler_path}"

    env = os.environ.copy()
    env["XU_STDLIB_ROOT"] = str(stdlib_root)
    env["XUPATH"] = ""
    env["XU"] = str(compiler_path)

    with tempfile.TemporaryDirectory(prefix="xu-lsp-e2e-") as tmpdir:
        ws = Path(tmpdir)
        ws_uri = ws.as_uri()

        # Auxiliary workspace file on disk (not opened in editor) for workspace/symbol test
        helper_file = ws / "helper.xu"
        helper_file.write_text(
            "@helper\n"
            "pub const HELPER_MAGIC = 42\n"
            "pub struct Widget {\n"
            "    pub width int\n"
            "    pub height int\n"
            "}\n"
            "pub fn compute_area(w int, h int) int {\n"
            "    << w * h\n"
            "}\n",
            encoding="utf-8",
        )

        # Ignored directory should be skipped by workspace walk
        ignored_dir = ws / "node_modules"
        ignored_dir.mkdir()
        (ignored_dir / "ignored.xu").write_text(
            "pub fn should_not_appear() int {\n    << 0\n}\n", encoding="utf-8"
        )

        main_file = ws / "main.xu"
        main_src = (
            "@main\n"
            "#strings\n"
            "\n"
            "const DEFAULT_LIMIT = 10\n"
            "\n"
            "enum Mode {\n"
            "    Fast\n"
            "    Safe\n"
            "}\n"
            "\n"
            "struct Point {\n"
            "    x int\n"
            "    y int\n"
            "}\n"
            "\n"
            "// Adds two integers.\n"
            "fn add(alpha int, beta int) int {\n"
            "    << alpha + beta\n"
            "}\n"
            "\n"
            "fn (p &Point) sum() int {\n"
            "    << p.x + p.y\n"
            "}\n"
            "\n"
            "fn main() int {\n"
            "    alpha := 5\n"
            "    total := add(alpha, 20)\n"
            "    raw := \"a,b\"\n"
            "    parts := strings.split(&raw, \",\")\n"
            "    println(str(total + parts.len))\n"
            "    << 0\n"
            "}\n"
        )
        main_file.write_text(main_src, encoding="utf-8")
        main_uri = main_file.as_uri()

        broken_file = ws / "broken.xu"
        broken_src = (
            "@main\n"
            "fn main() int {\n"
            "    count := 1\n"
            "    count = 2\n"
            "    << count\n"
            "}\n"
        )
        broken_file.write_text(broken_src, encoding="utf-8")
        broken_uri = broken_file.as_uri()

        unformatted_file = ws / "fmt.xu"
        unformatted_src = "@main\nfn main() int {\n$x:=1+2\n<< x\n}\n"
        unformatted_file.write_text(unformatted_src, encoding="utf-8")
        unformatted_uri = unformatted_file.as_uri()

        or_file = ws / "deprecated_or.xu"
        or_src = (
            "@main\n"
            "fn main() int {\n"
            "    data := read_file(\"/tmp/nonexistent\") or (err) {\n"
            "        << 1\n"
            "    }\n"
            "    << data.len\n"
            "}\n"
        )
        or_file.write_text(or_src, encoding="utf-8")
        or_uri = or_file.as_uri()

        client = LspClient(str(lsp_path), env=env)
        try:
            # 1. initialize
            init_res = client.request(
                "initialize",
                {
                    "processId": os.getpid(),
                    "rootUri": ws_uri,
                    "capabilities": {},
                },
            )
            assert init_res["serverInfo"]["name"] == "xu-lsp"
            assert init_res["serverInfo"]["version"] == "0.4.0", init_res
            caps = init_res["capabilities"]
            assert caps["signatureHelpProvider"]["triggerCharacters"] == ["(", ","], caps
            assert caps["workspaceSymbolProvider"] is True, caps
            assert caps["codeActionProvider"] is True, caps
            assert caps["inlayHintProvider"] is True, caps
            print("PASS initialize")

            # 2. initialized
            client.notify("initialized", {})
            print("PASS initialized")

            # 3. textDocument/didOpen + publishDiagnostics (clean + broken)
            client.notify(
                "textDocument/didOpen",
                {
                    "textDocument": {
                        "uri": main_uri,
                        "languageId": "xu",
                        "version": 1,
                        "text": main_src,
                    }
                },
            )
            diag_clean = client.wait_notification("textDocument/publishDiagnostics", uri=main_uri)
            assert diag_clean["params"]["diagnostics"] == [], diag_clean

            client.notify(
                "textDocument/didOpen",
                {
                    "textDocument": {
                        "uri": broken_uri,
                        "languageId": "xu",
                        "version": 1,
                        "text": broken_src,
                    }
                },
            )
            diag_broken = client.wait_notification("textDocument/publishDiagnostics", uri=broken_uri)
            broken_diags = diag_broken["params"]["diagnostics"]
            assert len(broken_diags) >= 1, diag_broken
            assert any("immutable" in d["message"].lower() for d in broken_diags), broken_diags
            print("PASS textDocument/didOpen + publishDiagnostics")

            # 4. textDocument/formatting
            client.notify(
                "textDocument/didOpen",
                {
                    "textDocument": {
                        "uri": unformatted_uri,
                        "languageId": "xu",
                        "version": 1,
                        "text": unformatted_src,
                    }
                },
            )
            _ = client.wait_notification("textDocument/publishDiagnostics", uri=unformatted_uri)
            fmt_edits = client.request(
                "textDocument/formatting",
                {"textDocument": {"uri": unformatted_uri}, "options": {"tabSize": 4, "insertSpaces": True}},
            )
            assert isinstance(fmt_edits, list) and len(fmt_edits) == 1, fmt_edits
            assert "x := 1 + 2" in fmt_edits[0]["newText"], fmt_edits
            print("PASS textDocument/formatting")

            # 5. textDocument/documentSymbol
            doc_syms = client.request(
                "textDocument/documentSymbol",
                {"textDocument": {"uri": main_uri}},
            )
            sym_names = [s["name"] for s in doc_syms]
            for expected in ["DEFAULT_LIMIT", "Mode", "Point", "add", "sum", "main"]:
                assert expected in sym_names, f"Missing {expected} in {sym_names}"
            print("PASS textDocument/documentSymbol")

            # 6. textDocument/hover (builtin + local fn + stdlib member)
            # line 29: "    println(str(total + parts.len))"
            hover_builtin = client.request(
                "textDocument/hover",
                {"textDocument": {"uri": main_uri}, "position": {"line": 29, "character": 6}},
            )
            assert hover_builtin and "println" in hover_builtin["contents"]["value"], hover_builtin

            # line 26: "    total := add(alpha, 20)" -> 'add' at col 13
            hover_local = client.request(
                "textDocument/hover",
                {"textDocument": {"uri": main_uri}, "position": {"line": 26, "character": 14}},
            )
            assert hover_local and "Adds two integers" in hover_local["contents"]["value"], hover_local

            # line 28: "    parts := strings.split(&raw, \",\")" -> 'split' at col 22
            hover_std = client.request(
                "textDocument/hover",
                {"textDocument": {"uri": main_uri}, "position": {"line": 28, "character": 22}},
            )
            assert hover_std and "fn split(" in hover_std["contents"]["value"], hover_std
            print("PASS textDocument/hover")

            # 7. textDocument/definition
            def_local = client.request(
                "textDocument/definition",
                {"textDocument": {"uri": main_uri}, "position": {"line": 26, "character": 14}},
            )
            assert def_local and def_local["uri"] == main_uri, def_local
            assert def_local["range"]["start"]["line"] == 16, def_local

            def_std = client.request(
                "textDocument/definition",
                {"textDocument": {"uri": main_uri}, "position": {"line": 28, "character": 22}},
            )
            assert def_std and def_std["uri"].endswith("/src/strings/mod.xu"), def_std
            print("PASS textDocument/definition")

            # 8. textDocument/completion (prefix + dot-completion strings.sp)
            # Create a completion scratch line in a test doc
            comp_file = ws / "comp.xu"
            comp_src = (
                "@main\n"
                "#strings\n"
                "fn main() int {\n"
                "    pri\n"
                "    strings.sp\n"
                "    << 0\n"
                "}\n"
            )
            comp_uri = comp_file.as_uri()
            client.notify(
                "textDocument/didOpen",
                {
                    "textDocument": {
                        "uri": comp_uri,
                        "languageId": "xu",
                        "version": 1,
                        "text": comp_src,
                    }
                },
            )
            _ = client.wait_notification("textDocument/publishDiagnostics", uri=comp_uri)

            comp_kw = client.request(
                "textDocument/completion",
                {"textDocument": {"uri": comp_uri}, "position": {"line": 3, "character": 7}},
            )
            kw_labels = [it["label"] for it in comp_kw["items"]]
            assert "print" in kw_labels and "println" in kw_labels, kw_labels

            comp_dot = client.request(
                "textDocument/completion",
                {"textDocument": {"uri": comp_uri}, "position": {"line": 4, "character": 14}},
            )
            dot_labels = [it["label"] for it in comp_dot["items"]]
            assert "split" in dot_labels and "split_n" in dot_labels, dot_labels
            assert "trim_space" not in dot_labels, dot_labels
            print("PASS textDocument/completion")

            # 9. textDocument/references
            refs = client.request(
                "textDocument/references",
                {"textDocument": {"uri": main_uri}, "position": {"line": 16, "character": 4}},
            )
            ref_lines = [r["range"]["start"]["line"] for r in refs]
            assert 16 in ref_lines and 26 in ref_lines, refs
            print("PASS textDocument/references")

            # 10. textDocument/prepareRename
            prep = client.request(
                "textDocument/prepareRename",
                {"textDocument": {"uri": main_uri}, "position": {"line": 26, "character": 14}},
            )
            assert prep and prep["placeholder"] == "add", prep
            print("PASS textDocument/prepareRename")

            # 11. textDocument/rename
            ren = client.request(
                "textDocument/rename",
                {
                    "textDocument": {"uri": main_uri},
                    "position": {"line": 26, "character": 14},
                    "newName": "sum_two",
                },
            )
            assert ren and main_uri in ren["changes"], ren
            assert len(ren["changes"][main_uri]) == 2, ren
            print("PASS textDocument/rename")

            # 12. textDocument/signatureHelp (local, stdlib, builtin, activeParameter + clamp)
            sig_file = ws / "sig.xu"
            sig_src = (
                "@main\n"
                "#strings\n"
                "fn combine(first int, second string, third bool) int {\n"
                "    << first\n"
                "}\n"
                "fn main() int {\n"
                "    a := combine(1, \"x\"\n"
                "    b := combine(1, \"x\", true, 99\n"
                "    c := strings.split(&s, \",\"\n"
                "    d := write_file(\"/tmp/f\", \"hi\"\n"
                "    << 0\n"
                "}\n"
            )
            sig_uri = sig_file.as_uri()
            client.notify(
                "textDocument/didOpen",
                {
                    "textDocument": {
                        "uri": sig_uri,
                        "languageId": "xu",
                        "version": 1,
                        "text": sig_src,
                    }
                },
            )
            _ = client.wait_notification("textDocument/publishDiagnostics", uri=sig_uri)

            sig_local = client.request(
                "textDocument/signatureHelp",
                {"textDocument": {"uri": sig_uri}, "position": {"line": 6, "character": 23}},
            )
            assert sig_local is not None
            assert sig_local["activeSignature"] == 0
            assert sig_local["activeParameter"] == 1, sig_local
            assert len(sig_local["signatures"][0]["parameters"]) == 3, sig_local

            sig_clamped = client.request(
                "textDocument/signatureHelp",
                {"textDocument": {"uri": sig_uri}, "position": {"line": 7, "character": 33}},
            )
            assert sig_clamped["activeParameter"] == 2, sig_clamped

            sig_std = client.request(
                "textDocument/signatureHelp",
                {"textDocument": {"uri": sig_uri}, "position": {"line": 8, "character": 30}},
            )
            assert sig_std is not None and sig_std["activeParameter"] == 1, sig_std
            assert "split" in sig_std["signatures"][0]["label"], sig_std

            sig_builtin = client.request(
                "textDocument/signatureHelp",
                {"textDocument": {"uri": sig_uri}, "position": {"line": 9, "character": 34}},
            )
            assert sig_builtin is not None and sig_builtin["activeParameter"] == 1, sig_builtin
            assert "write_file" in sig_builtin["signatures"][0]["label"], sig_builtin
            print("PASS textDocument/signatureHelp")

            # 13. workspace/symbol
            ws_all = client.request("workspace/symbol", {"query": ""})
            ws_names = [s["name"] for s in ws_all]
            assert "Widget" in ws_names and "compute_area" in ws_names, ws_names
            assert "Point" in ws_names and "DEFAULT_LIMIT" in ws_names, ws_names
            assert "should_not_appear" not in ws_names, ws_names

            ws_filtered = client.request("workspace/symbol", {"query": "comp"})
            ws_filt_names = [s["name"] for s in ws_filtered]
            assert "compute_area" in ws_filt_names, ws_filt_names
            assert "Widget" not in ws_filt_names, ws_filt_names
            print("PASS workspace/symbol")

            # 14. textDocument/codeAction (both quickfixes + source.formatDocument)
            ca_imm = client.request(
                "textDocument/codeAction",
                {
                    "textDocument": {"uri": broken_uri},
                    "range": {"start": {"line": 3, "character": 4}, "end": {"line": 3, "character": 9}},
                    "context": {"diagnostics": broken_diags},
                },
            )
            ca_imm_titles = [a["title"] for a in ca_imm]
            assert "Make 'count' mutable ($count)" in ca_imm_titles, ca_imm
            imm_act = [a for a in ca_imm if a["title"] == "Make 'count' mutable ($count)"][0]
            imm_edit = imm_act["edit"]["changes"][broken_uri][0]
            assert imm_edit["newText"] == "$" and imm_edit["range"]["start"] == {"line": 2, "character": 4}, imm_edit

            client.notify(
                "textDocument/didOpen",
                {
                    "textDocument": {
                        "uri": or_uri,
                        "languageId": "xu",
                        "version": 1,
                        "text": or_src,
                    }
                },
            )
            _ = client.wait_notification("textDocument/publishDiagnostics", uri=or_uri)
            ca_or = client.request(
                "textDocument/codeAction",
                {
                    "textDocument": {"uri": or_uri},
                    "range": {"start": {"line": 2, "character": 0}, "end": {"line": 2, "character": 50}},
                    "context": {"diagnostics": []},
                },
            )
            ca_or_titles = [a["title"] for a in ca_or]
            assert "Replace deprecated 'or' with '>>>'" in ca_or_titles, ca_or
            or_act = [a for a in ca_or if a["title"] == "Replace deprecated 'or' with '>>>'"][0]
            assert or_act["edit"]["changes"][or_uri][0]["newText"] == " >>> (", or_act

            ca_fmt = client.request(
                "textDocument/codeAction",
                {
                    "textDocument": {"uri": unformatted_uri},
                    "range": {"start": {"line": 0, "character": 0}, "end": {"line": 4, "character": 1}},
                    "context": {"diagnostics": []},
                },
            )
            assert any(
                a.get("title") == "Format Document" and a.get("kind") == "source.formatDocument"
                for a in ca_fmt
            ), ca_fmt
            print("PASS textDocument/codeAction")

            # 15. textDocument/inlayHint
            # main.xu line 26: "    total := add(alpha, 20)"
            # alpha == param[0] ("alpha") -> skipped!
            # 20 != param[1] ("beta") -> emitted as "beta:" (kind 2)!
            # total / raw / parts inferred types -> emitted as ": <ty>" (kind 1)!
            hints = client.request(
                "textDocument/inlayHint",
                {
                    "textDocument": {"uri": main_uri},
                    "range": {"start": {"line": 24, "character": 0}, "end": {"line": 31, "character": 0}},
                },
            )
            param_hints = [h for h in hints if h.get("kind") == 2]
            type_hints = [h for h in hints if h.get("kind") == 1]
            assert len(param_hints) == 1, hints
            assert param_hints[0]["label"] == "beta:", param_hints[0]
            assert param_hints[0]["position"] == {"line": 26, "character": 24}, param_hints[0]
            assert param_hints[0]["paddingRight"] is True, param_hints[0]
            assert any(h.get("label") == ": int" and h["position"]["line"] == 26 for h in type_hints), type_hints
            print("PASS textDocument/inlayHint")

            # 16. Borrow timeline relatedInformation (push + pull diagnostics)
            borrow_file = ws / "borrow_timeline.xu"
            borrow_src = (
                "@main\n"
                "fn main() int {\n"
                "    $x := 10\n"
                "    r := &x\n"
                "    x = 20\n"
                "    println(*r)\n"
                "    << 0\n"
                "}\n"
            )
            borrow_uri = borrow_file.as_uri()
            client.notify(
                "textDocument/didOpen",
                {
                    "textDocument": {
                        "uri": borrow_uri,
                        "languageId": "xu",
                        "version": 1,
                        "text": borrow_src,
                    }
                },
            )
            diag_borrow = client.wait_notification("textDocument/publishDiagnostics", uri=borrow_uri)
            borrow_diags = diag_borrow["params"]["diagnostics"]
            assert len(borrow_diags) >= 1, diag_borrow
            rel_diags = [d for d in borrow_diags if d.get("relatedInformation")]
            assert len(rel_diags) >= 1, borrow_diags
            rels = rel_diags[0]["relatedInformation"]
            assert len(rels) >= 1, rel_diags
            for rel in rels:
                loc_uri = rel["location"]["uri"]
                assert loc_uri == borrow_uri, f"Expected mapped URI {borrow_uri}, got {loc_uri}"
                assert ".xu-lsp-live-" not in loc_uri, rel
                assert rel["message"], rel
                assert rel["location"]["range"]["start"]["line"] >= 0, rel
            assert any("starts here" in r["message"] or "last used" in r["message"] for r in rels), rels

            borrow_file.write_text(borrow_src, encoding="utf-8")
            pull_borrow = client.request("textDocument/diagnostic", {"textDocument": {"uri": borrow_uri}})
            assert pull_borrow["kind"] == "full", pull_borrow
            pull_rel_diags = [d for d in pull_borrow["items"] if d.get("relatedInformation")]
            assert len(pull_rel_diags) >= 1, pull_borrow
            print("PASS borrow timeline relatedInformation")

            # 17. non-exhaustive match quickfix codeAction (apply edit and verify 0 errors)
            match_file = ws / "match_missing.xu"
            match_src = (
                "@main\n"
                "enum DeviceState {\n"
                "    Normal(string)\n"
                "    Error(int, string)\n"
                "    Offline\n"
                "}\n"
                "fn handle(st DeviceState) int {\n"
                "    match st {\n"
                "        DeviceState.Normal(n) {\n"
                "            println(n)\n"
                "        }\n"
                "    }\n"
                "    << 0\n"
                "}\n"
                "fn main() int {\n"
                "    << handle(DeviceState.Offline)\n"
                "}\n"
            )
            match_uri = match_file.as_uri()
            client.notify(
                "textDocument/didOpen",
                {
                    "textDocument": {
                        "uri": match_uri,
                        "languageId": "xu",
                        "version": 1,
                        "text": match_src,
                    }
                },
            )
            diag_match = client.wait_notification("textDocument/publishDiagnostics", uri=match_uri)
            match_diags = diag_match["params"]["diagnostics"]
            assert any("non-exhaustive match" in d["message"] for d in match_diags), match_diags

            ca_match = client.request(
                "textDocument/codeAction",
                {
                    "textDocument": {"uri": match_uri},
                    "range": {"start": {"line": 7, "character": 4}, "end": {"line": 7, "character": 12}},
                    "context": {"diagnostics": match_diags},
                },
            )
            match_acts = [
                a for a in ca_match
                if a.get("title") == "Add missing match arm(s) for 'DeviceState'" and a.get("kind") == "quickfix"
            ]
            assert len(match_acts) == 1, ca_match
            edit = match_acts[0]["edit"]["changes"][match_uri][0]
            ins_line = edit["range"]["start"]["line"]
            ins_col = edit["range"]["start"]["character"]
            new_text = edit["newText"]
            assert "DeviceState.Error(v0, v1)" in new_text, edit
            assert "DeviceState.Offline" in new_text, edit

            match_lines = match_src.splitlines(keepends=True)
            prefix_text = "".join(match_lines[:ins_line]) + match_lines[ins_line][:ins_col]
            suffix_text = match_lines[ins_line][ins_col:] + "".join(match_lines[ins_line + 1:])
            updated_match_src = prefix_text + new_text + suffix_text

            client.notify(
                "textDocument/didChange",
                {
                    "textDocument": {"uri": match_uri, "version": 2},
                    "contentChanges": [{"text": updated_match_src}],
                },
            )
            diag_match_after = client.wait_notification("textDocument/publishDiagnostics", uri=match_uri)
            assert diag_match_after["params"]["diagnostics"] == [], (
                f"Expected 0 diagnostics after applying match quickfix, got: {diag_match_after}\nsrc:\n{updated_match_src}"
            )
            print("PASS non-exhaustive match quickfix")

            # 18. Stage 3 semantic inlay hints (ownership/@obligation/@no_send), hover badges, & lint warnings on UNSAVED buffer
            s3_file = ws / "stage3_dx_unsaved.xu"
            s3_src = (
                "@main\n"
                "#errors\n"
                "@obligation\n"
                "struct Obl {\n"
                "    v int\n"
                "}\n"
                "@release\n"
                "fn close_obl(o Obl) {\n"
                "    _ := o.v\n"
                "}\n"
                "@no_send\n"
                "struct Tok {\n"
                "    id int\n"
                "}\n"
                "fn bg() { }\n"
                "fn may_fail(k int) int {\n"
                "    if k < 0 { >> errors.new(\"neg\") }\n"
                "    << k\n"
                "}\n"
                "fn main() int {\n"
                "    x := may_fail(1) >>> (err) { << 0 }\n"
                "    ob := Obl{v: 1}\n"
                "    tk := Tok{id: 2}\n"
                "    $unused_m := 5\n"
                "    _ := unused_m\n"
                "    _ := tk.id\n"
                "    _ := x\n"
                "    $i := 0\n"
                "    while i < 1 {\n"
                "        xu bg()\n"
                "        i += 1\n"
                "    }\n"
                "    close_obl(ob)\n"
                "    << 0\n"
                "}\n"
            )
            # Intentionally keep s3_file unsaved on disk to prove resident buffer introspection works.
            assert not s3_file.exists()
            s3_uri = s3_file.as_uri()
            client.notify(
                "textDocument/didOpen",
                {
                    "textDocument": {
                        "uri": s3_uri,
                        "languageId": "xu",
                        "version": 1,
                        "text": s3_src,
                    }
                },
            )
            diag_s3 = client.wait_notification("textDocument/publishDiagnostics", uri=s3_uri)
            s3_diags = diag_s3["params"]["diagnostics"]
            warn_codes = {d.get("code") for d in s3_diags if d.get("severity") == 2}
            assert "XL001" in warn_codes, s3_diags
            assert "XL004" in warn_codes, s3_diags
            assert "XL005" in warn_codes, s3_diags

            hov_ob = client.request(
                "textDocument/hover",
                {"textDocument": {"uri": s3_uri}, "position": {"line": 21, "character": 5}},
            )
            assert hov_ob and "@obligation" in hov_ob["contents"]["value"] and "owned" in hov_ob["contents"]["value"], hov_ob

            s3_hints = client.request(
                "textDocument/inlayHint",
                {
                    "textDocument": {"uri": s3_uri},
                    "range": {"start": {"line": 19, "character": 0}, "end": {"line": 25, "character": 0}},
                },
            )
            s3_labels = [h.get("label", "") for h in s3_hints if h.get("kind") == 1]
            assert any("@obligation" in lbl for lbl in s3_labels), s3_hints
            assert any("@no_send" in lbl for lbl in s3_labels), s3_hints

            s3_src_v2 = s3_src.replace("$unused_m := 5\n", "unused_m := 5\n")
            client.notify(
                "textDocument/didChange",
                {
                    "textDocument": {"uri": s3_uri, "version": 2},
                    "contentChanges": [{"text": s3_src_v2}],
                },
            )
            diag_s3_v2 = client.wait_notification("textDocument/publishDiagnostics", uri=s3_uri)
            warn_codes_v2 = {d.get("code") for d in diag_s3_v2["params"]["diagnostics"] if d.get("severity") == 2}
            assert "XL001" not in warn_codes_v2 and "XL004" in warn_codes_v2, diag_s3_v2
            assert list(ws.glob(".xu-lsp-live-*")) == []
            print("PASS stage3 hover/inlayHint/lint warnings")

            # 19. shutdown + 20. exit
            shut_res = client.request("shutdown", None)
            assert shut_res is None, shut_res
            print("PASS shutdown")

            client.notify("exit", None)
            rc = client.close()
            assert rc == 0, f"Expected exit code 0, got {rc}"
            print("PASS exit")
        except Exception:
            client.proc.kill()
            raise

    # 21. Single-resident introspect process verification (didOpen + diagnostic + hover + def + inlayHint + didChange + hover)
    with tempfile.TemporaryDirectory(prefix="xu-lsp-resident-") as tmpdir2:
        ws2 = Path(tmpdir2)
        log_file = ws2 / "invocations.log"
        wrapper = ws2 / "xu_wrapper.sh"
        wrapper.write_text(
            f"#!/bin/sh\n"
            f'printf "%s\\n" "$*" >> "{log_file}"\n'
            f'exec "{compiler_path}" "$@"\n',
            encoding="utf-8",
        )
        wrapper.chmod(0o755)
        env2 = dict(env)
        env2["XU"] = str(wrapper)

        res_file = ws2 / "res.xu"
        res_src = (
            "@main\n"
            "fn inc(v int) int {\n"
            "    << v + 1\n"
            "}\n"
            "fn main() int {\n"
            "    $x := inc(10)\n"
            "    << x\n"
            "}\n"
        )
        res_uri = res_file.as_uri()
        client2 = LspClient(str(lsp_path), env=env2)
        try:
            _ = client2.request("initialize", {"processId": os.getpid(), "rootUri": ws2.as_uri(), "capabilities": {}})
            client2.notify("initialized", {})
            client2.notify(
                "textDocument/didOpen",
                {"textDocument": {"uri": res_uri, "languageId": "xu", "version": 1, "text": res_src}},
            )
            d1 = client2.wait_notification("textDocument/publishDiagnostics", uri=res_uri)
            assert any(d.get("code") == "XL001" for d in d1["params"]["diagnostics"]), d1

            pull1 = client2.request("textDocument/diagnostic", {"textDocument": {"uri": res_uri}})
            assert any(d.get("code") == "XL001" for d in pull1["items"]), pull1

            hov1 = client2.request("textDocument/hover", {"textDocument": {"uri": res_uri}, "position": {"line": 5, "character": 5}})
            assert hov1 and "int" in hov1["contents"]["value"], hov1

            def1 = client2.request("textDocument/definition", {"textDocument": {"uri": res_uri}, "position": {"line": 5, "character": 11}})
            assert def1 and def1["range"]["start"]["line"] == 1, def1

            ih1 = client2.request(
                "textDocument/inlayHint",
                {"textDocument": {"uri": res_uri}, "range": {"start": {"line": 4, "character": 0}, "end": {"line": 7, "character": 0}}},
            )
            assert any(h.get("kind") == 1 for h in ih1), ih1

            res_src_v2 = res_src.replace("$x := inc(10)", "x := inc(10)")
            client2.notify(
                "textDocument/didChange",
                {"textDocument": {"uri": res_uri, "version": 2}, "contentChanges": [{"text": res_src_v2}]},
            )
            d2 = client2.wait_notification("textDocument/publishDiagnostics", uri=res_uri)
            assert d2["params"]["diagnostics"] == [], d2

            hov2 = client2.request("textDocument/hover", {"textDocument": {"uri": res_uri}, "position": {"line": 6, "character": 7}})
            assert hov2 and "int" in hov2["contents"]["value"], hov2

            _ = client2.request("shutdown", None)
            client2.notify("exit", None)
            rc2 = client2.close()
            assert rc2 == 0, rc2
        except Exception:
            client2.proc.kill()
            raise

        invocations = [ln.strip() for ln in log_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
        assert invocations == ["introspect --jsonl --lint"], f"Expected 1 resident introspect call, got: {invocations}"
        assert list(ws2.glob(".xu-lsp-live-*")) == []
        print("PASS resident introspect --jsonl --lint single-process reuse")


def main() -> int:
    parser = argparse.ArgumentParser(description="End-to-end JSON-RPC 2.0 tests for xu-lsp.")
    parser.add_argument("--lsp", default="bin/xu-lsp", help="Path to xu-lsp binary")
    parser.add_argument("--compiler", default="bin/xu", help="Path to xu compiler binary")
    args = parser.parse_args()

    run_tests(args.lsp, args.compiler)
    print("ALL LSP E2E TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
