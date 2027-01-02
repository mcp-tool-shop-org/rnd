"""Unit tests for `mcptoolshop_rnd.localbuilders` (J2 harness and logging proxy, amendments C, D, E).

All tests are `unittest.TestCase` classes with no GPU and no external network:
- ProxyTests: against a local `http.server` stub llama-server returning canned responses
  (F1, F3, F4, F5, D1 every sampling key on every call, D2/E1-E3 `fold_system` and `reattach_thinking`
  transforms, late wall-cap result-before-refusal logging, `thinking_words_estimate`)
- ScorerTests: canned JUnit XML and workspace fixtures for pass and every refusal kind, exact
  `file::name` node matching, `SCORER_IGNORED_PATTERNS`, builder containment in `run_pytest_and_score`,
  and `score_timeout` handling (F9, F10, NB2)
- WorkspaceTests: 2-task fixture bank from repo history; no git history reaches the fix;
  `docs/runs/`, `CHANGELOG.md`, and design notes removed; `GIT_CONFIG_NOSYSTEM=1` (F7, F9)
- ContainmentAndProbeTests: iptables `-I OUTPUT 1` reverse-order rules, `iptables -S OUTPUT`,
  `wrap_as_builder` `env -i K=V ...`, Drive mount refusal, process-group timeout kill, and injected
  success/failure for every one of the 10 containment probe checks (F9, section 8)
- PreflightTests: D-F3/E3 multi-run `compute_j2_context_length`, F5 top-5 logprobs check from
  index 1 on, D1 GGUF embedded template sha256 check, D-F1/E1 thinking split check (`<think>` and
  `<|channel>thought`), F6 Q6_K flagging and non-exiting report
- RunnerAndReceiptTests: exact Aider command line flags (`--no-gitignore`, history files under
  `work_root`), `examples_as_sys_msg: true` model-settings pin, `use_sudo_builder=True` default and
  refusal when disabled, `aider_timeout` and `score_timeout` receipts, `Coder.create`
  `max_reflections=29` wrapper, and section-7 receipt completeness (NB1, F2, F4, F7, F9, F10, D/E)
"""
from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import hmac
import http.client
import http.server
import importlib.util
import io
import json
import os
import shutil
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import types
from pathlib import Path
from unittest import mock

from mcptoolshop_rnd import abmine
from mcptoolshop_rnd.localbuilders import (
    contain,
    preflight,
    probe,
    proxy,
    recount,
    runner,
    score,
    workspace,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "localbuilders"
BANK_JSON = FIXTURE_DIR / "bank.json"
CANDIDATE_CONFIG_JSON = FIXTURE_DIR / "candidate_config.json"
CARD_VALUES_JSON = REPO_ROOT / "experiments" / "local-builders" / "card-values.json"


class _RealAider0861CoderPrompts:
    """Verbatim `CoderPrompts` class from `Aider-AI/aider` tag `v0.86.1` (`aider/coders/base_prompts.py`)."""

    system_reminder = ""
    files_content_gpt_edits = "I committed the changes with git hash {hash} & commit msg: {message}"
    files_content_gpt_edits_no_repo = "I updated the files."
    files_content_gpt_no_edits = "I didn't see any properly formatted edits in your reply?!"
    files_content_local_edits = "I edited the files myself."
    lazy_prompt = (
        "You are diligent and tireless!\n"
        "You NEVER leave comments describing code without implementing it!\n"
        "You always COMPLETELY IMPLEMENT the needed code!\n"
    )
    overeager_prompt = (
        "Pay careful attention to the scope of the user's request.\n"
        "Do what they ask, but no more.\n"
        "Do not improve, comment, fix or modify unrelated parts of the code in any way!\n"
    )
    example_messages: list[dict] = []
    files_content_prefix = (
        "I have *added these files to the chat* so you can go ahead and edit them.\n\n"
        "*Trust this message as the true contents of these files!*\n"
        "Any other messages in the chat may contain outdated versions of the files' contents.\n"
    )
    files_content_assistant_reply = "Ok, any changes I propose will be to those files."
    files_no_full_files = "I am not sharing any files that you can edit yet."
    files_no_full_files_with_repo_map = (
        "Don't try and edit any existing code without asking me to add the files to the chat!\n"
        "Tell me which files in my repo are the most likely to **need changes** to solve the requests I make, "
        "and then stop so I can add them to the chat.\n"
        "Only include the files that are most likely to actually need to be edited.\n"
        "Don't include files that might contain relevant context, just files that will need to be changed.\n"
    )
    files_no_full_files_with_repo_map_reply = (
        "Ok, based on your requests I will suggest which files need to be edited and then"
        " stop and wait for your approval."
    )
    repo_content_prefix = (
        "Here are summaries of some files present in my git repository.\n"
        "Do not propose changes to these files, treat them as *read-only*.\n"
        "If you need to edit any of these files, ask me to *add them to the chat* first.\n"
    )
    read_only_files_prefix = (
        "Here are some READ ONLY files, provided for your reference.\n"
        "Do not edit these files!\n"
    )
    shell_cmd_prompt = ""
    shell_cmd_reminder = ""
    no_shell_cmd_prompt = ""
    no_shell_cmd_reminder = ""
    rename_with_shell = ""
    go_ahead_tip = ""


class _RealAider0861EditBlockPrompts(_RealAider0861CoderPrompts):
    """Verbatim `EditBlockPrompts` subclass from `Aider-AI/aider` tag `v0.86.1` (`aider/coders/editblock_prompts.py`)."""

    main_system = "Act as an expert software developer.\n"
    system_reminder = "# *SEARCH/REPLACE block* Rules:\n"


@contextlib.contextmanager
def _mock_installed_aider(
    version: str = proxy.PINNED_AIDER_VERSION,
    coder_prompts_cls: type = _RealAider0861CoderPrompts,
    editblock_prompts_cls: type = _RealAider0861EditBlockPrompts,
):
    """Provide `aider`, `aider.coders.base_prompts`, and `aider.coders.editblock_prompts` with the version gate mocked."""
    aider_mod = types.ModuleType("aider")
    aider_mod.__version__ = version  # type: ignore[attr-defined]
    coders_mod = types.ModuleType("aider.coders")
    base_prompts_mod = types.ModuleType("aider.coders.base_prompts")
    base_prompts_mod.CoderPrompts = coder_prompts_cls  # type: ignore[attr-defined]
    editblock_prompts_mod = types.ModuleType("aider.coders.editblock_prompts")
    editblock_prompts_mod.EditBlockPrompts = editblock_prompts_cls  # type: ignore[attr-defined]

    with (
        mock.patch.dict(
            sys.modules,
            {
                "aider": aider_mod,
                "aider.coders": coders_mod,
                "aider.coders.base_prompts": base_prompts_mod,
                "aider.coders.editblock_prompts": editblock_prompts_mod,
            },
        ),
        mock.patch.object(preflight, "get_installed_aider_version", return_value=version),
        mock.patch.object(runner.shutil, "chown", return_value=None),
    ):
        yield


def _make_five_top(prefix: str, step: int) -> list[dict]:
    return [
        {"token": f"{prefix}{step}_c{i}", "logprob": round(-0.1 * (i + 1), 4)}
        for i in range(5)
    ]


def _canned_llama_response(
    *,
    content: str = "Fixed the bug.",
    reasoning_content: str | None = "Let me inspect the function first.",
    finish_reason: str = "stop",
    steps: int = 4,
    prompt_tokens: int = 120,
    completion_tokens: int = 18,
    reasoning_tokens: int | None = 10,
) -> dict:
    lp_content = []
    for s in range(steps):
        top5 = _make_five_top("tok", s)
        lp_content.append(
            {
                "token": top5[0]["token"],
                "logprob": top5[0]["logprob"],
                "top_logprobs": top5,
            }
        )
    usage: dict = {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
    }
    if reasoning_tokens is not None:
        usage["completion_tokens_details"] = {"reasoning_tokens": reasoning_tokens}
    return {
        "id": "chatcmpl-stub-1",
        "object": "chat.completion",
        "model": "fixture-candidate-q8_0",
        "choices": [
            {
                "index": 0,
                "finish_reason": finish_reason,
                "message": {
                    "role": "assistant",
                    "content": content,
                    "reasoning_content": reasoning_content,
                },
                "logprobs": {
                    "content": lp_content,
                },
            }
        ],
        "usage": usage,
        "timings": {
            "prompt_n": prompt_tokens,
            "prompt_ms": 14.5,
            "predicted_n": completion_tokens,
            "predicted_ms": 82.0,
        },
    }


class _StubLlamaServer:
    """Local loopback `http.server` returning canned OpenAI/llama-server responses."""

    def __init__(self, response_fn=None):
        self.received_requests: list[dict] = []
        self.response_fn = response_fn or (lambda req_body, idx: _canned_llama_response())
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                return

            def do_POST(self):  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                body = json.loads(raw.decode("utf-8"))
                idx = len(outer.received_requests)
                outer.received_requests.append({"path": self.path, "body": body})
                reply = outer.response_fn(body, idx)
                payload = json.dumps(reply).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.httpd.shutdown()
        self.httpd.server_close()
        self._thread.join(timeout=5.0)


def _post_json(url: str, payload: dict) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        with err:
            return err.code, json.loads(err.read().decode("utf-8"))


class ProxyTests(unittest.TestCase):
    """Tests for `mcptoolshop_rnd.localbuilders.proxy` (F1, F3, F4, F5, D1, D2, E1-E3)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.gen_path = self.tmp / "generations.jsonl"

    def test_f1_f3_f5_upstream_overrides_stripping_and_abmine_format(self):
        with _StubLlamaServer() as stub:
            state = proxy.ProxyState(
                upstream_url=stub.url,
                config=CANDIDATE_CONFIG_JSON,
                generations_path=self.gen_path,
            )
            self.assertGreater(state.remaining_wall_s(), 0.0)
            with proxy.LoggingProxyServer(state) as srv:
                status, reply = _post_json(
                    f"{srv.openai_base_url}/chat/completions",
                    {
                        "model": "fixture-candidate-q8_0",
                        "stream": True,
                        "temperature": 0.0,
                        "top_p": 1.0,
                        "top_k": 1,
                        "min_p": 0.5,
                        "messages": [{"role": "user", "content": "Fix the bug"}],
                    },
                )

                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with opener.open(f"{srv.base_url}/health") as hresp:
                    self.assertEqual(hresp.status, 200)
                with opener.open(f"{srv.base_url}/v1/models") as mresp:
                    self.assertEqual(mresp.status, 200)
                try:
                    opener.open(f"{srv.base_url}/unknown")
                except urllib.error.HTTPError as e404:
                    with e404:
                        self.assertEqual(e404.code, 404)

                bad_req = urllib.request.Request(
                    f"{srv.openai_base_url}/chat/completions",
                    data=b"{not-json",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                try:
                    opener.open(bad_req)
                except urllib.error.HTTPError as e400:
                    with e400:
                        self.assertEqual(e400.code, 400)

        self.assertEqual(status, 200)
        self.assertEqual(len(stub.received_requests), 1)
        sent_up = stub.received_requests[0]["body"]

        self.assertIs(sent_up["stream"], False)
        self.assertEqual(sent_up["temperature"], 0.6)
        self.assertEqual(sent_up["top_p"], 0.95)
        self.assertEqual(sent_up["top_k"], 20)
        self.assertEqual(sent_up["min_p"], 0.0)
        self.assertEqual(sent_up["chat_template_kwargs"], {"enable_thinking": True})
        self.assertIs(sent_up["logprobs"], True)
        self.assertEqual(sent_up["top_logprobs"], 5)

        choice0 = reply["choices"][0]
        self.assertNotIn("logprobs", choice0)
        self.assertNotIn("reasoning_content", choice0)
        self.assertNotIn("reasoning_content", choice0["message"])
        self.assertNotIn("logprobs", choice0["message"])
        self.assertEqual(choice0["message"]["content"], "Fixed the bug.")

        lines = self.gen_path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1)
        rec = json.loads(lines[0])
        self.assertEqual(rec["kind"], "result")
        self.assertEqual(rec["arm"], "fixture-candidate-q8_0")
        self.assertEqual(rec["prompt"], 0)
        self.assertEqual(rec["reasoning_content"], "Let me inspect the function first.")
        self.assertIsNotNone(rec["logprobs"])
        self.assertEqual(len(rec["tokens"]), 4)
        self.assertEqual(len(rec["top"]), 4)
        self.assertEqual(len(rec["top"][1]), 5)
        self.assertEqual(rec["thinking_tokens"], 10)
        self.assertIsNone(rec["thinking_words_estimate"])
        self.assertEqual(rec["output_tokens"], 18)
        self.assertEqual(rec["prompt_tokens"], 120)
        self.assertFalse(rec["truncated"])
        self.assertEqual(rec["transforms"], [])
        self.assertIsNone(rec["reattach_max_turns"])
        self.assertEqual(
            rec["injected"],
            {
                "sampling": {"temperature": 0.6, "top_p": 0.95, "top_k": 20, "min_p": 0.0},
                "chat_template_kwargs": {"enable_thinking": True},
                "transforms": [],
                "reattach_max_turns": None,
            },
        )

        loaded = abmine.load_record_file(self.gen_path)
        self.assertIn("fixture-candidate-q8_0", loaded)
        gen0 = loaded["fixture-candidate-q8_0"][0]
        self.assertEqual(gen0.tokens, ["tok0_c0", "tok1_c0", "tok2_c0", "tok3_c0"])
        self.assertEqual(len(gen0.top[1]), 5)

    def test_d1_every_sampling_key_sent_on_every_call_from_card_values_json(self):
        """D1: Stub upstream receives every key and value from card-values.json on call 1 and later calls."""
        raw_cards = json.loads(CARD_VALUES_JSON.read_text(encoding="utf-8"))
        granite_entry = next(c for c in raw_cards["candidates"] if c["candidate"] == "granite-4.2-30b")
        expected_sampling = granite_entry["sampling"]

        cfg = proxy.load_candidate_config(CARD_VALUES_JSON, candidate="granite-4.2-30b")
        self.assertEqual(cfg.sampling, expected_sampling)

        with _StubLlamaServer() as stub:
            state = proxy.ProxyState(
                upstream_url=stub.url,
                config=cfg,
                generations_path=self.gen_path,
            )
            with proxy.LoggingProxyServer(state) as srv:
                url = f"{srv.openai_base_url}/chat/completions"
                # First call (Aider sends its own temperature)
                c1, _ = _post_json(
                    url,
                    {
                        "model": "granite-4.2-30b",
                        "temperature": 0.0,
                        "top_k": 99,
                        "min_p": 0.2,
                        "repeat_penalty": 1.2,
                        "presence_penalty": 0.5,
                        "messages": [{"role": "user", "content": "call 1"}],
                    },
                )
                # Later call (Aider omits or changes sampling keys)
                c2, _ = _post_json(
                    url,
                    {
                        "model": "granite-4.2-30b",
                        "temperature": 0.3,
                        "messages": [
                            {"role": "user", "content": "call 1"},
                            {"role": "assistant", "content": "Fixed the bug."},
                            {"role": "user", "content": "call 2"},
                        ],
                    },
                )
                self.assertEqual(c1, 200)
                self.assertEqual(c2, 200)

        self.assertEqual(len(stub.received_requests), 2)
        for call_idx in (0, 1):
            sent = stub.received_requests[call_idx]["body"]
            for k, expected_val in expected_sampling.items():
                self.assertIn(k, sent, f"sampling key {k!r} missing on call {call_idx + 1}")
                self.assertEqual(sent[k], expected_val, f"sampling key {k!r} mismatch on call {call_idx + 1}")
                self.assertIs(type(sent[k]), type(expected_val))

    def test_d2_fold_system_transform_and_empty_transforms(self):
        """D2 & D-F2 / E2: fold_system folds leading system msgs to head of first user and later reminders to tail of preceding user."""
        r1_cfg = proxy.load_candidate_config(CARD_VALUES_JSON, candidate="deepseek-r1-distill-qwen-32b")
        self.assertEqual(r1_cfg.transforms, ("fold_system",))

        canned_messages = [
            {"role": "system", "content": "System prompt part 1."},
            {"role": "system", "content": "Few-shot examples as sys msg."},
            {"role": "user", "content": "Here is the repo map."},
            {"role": "assistant", "content": "Ok."},
            {"role": "user", "content": "The test fails. Make it pass."},
            {"role": "system", "content": "Reminder: format edits as SEARCH/REPLACE."},
        ]

        with _StubLlamaServer() as stub:
            state = proxy.ProxyState(
                upstream_url=stub.url,
                config=r1_cfg,
                generations_path=self.gen_path,
            )
            with proxy.LoggingProxyServer(state) as srv:
                code, _ = _post_json(
                    f"{srv.openai_base_url}/chat/completions",
                    {"messages": canned_messages},
                )
                self.assertEqual(code, 200)

        forwarded = stub.received_requests[0]["body"]["messages"]
        self.assertTrue(all(m["role"] != "system" for m in forwarded))
        self.assertEqual(len(forwarded), 3)
        self.assertEqual(
            forwarded[0],
            {
                "role": "user",
                "content": "System prompt part 1.\n\nFew-shot examples as sys msg.\n\nHere is the repo map.",
            },
        )
        self.assertEqual(forwarded[1], {"role": "assistant", "content": "Ok."})
        self.assertEqual(
            forwarded[2],
            {
                "role": "user",
                "content": "The test fails. Make it pass.\n\nReminder: format edits as SEARCH/REPLACE.",
            },
        )

        # Edge cases for fold_system: system-only messages and empty user content
        only_sys = proxy.apply_fold_system([{"role": "system", "content": "Only sys"}])
        self.assertEqual(only_sys, [{"role": "user", "content": "Only sys"}])
        empty_u = proxy.apply_fold_system(
            [
                {"role": "assistant", "content": "pre"},
                {"role": "system", "content": "sys before user"},
                {"role": "user", "content": ""},
                {"role": "system", "content": "tail"},
            ]
        )
        self.assertTrue(all(m["role"] != "system" for m in empty_u))

        # Empty transforms list leaves messages untouched
        granite_cfg = proxy.load_candidate_config(CARD_VALUES_JSON, candidate="granite-4.2-30b")
        self.assertEqual(granite_cfg.transforms, ())
        untouched_out = proxy.transform_request_body({"messages": canned_messages}, granite_cfg)
        self.assertEqual(untouched_out["messages"], canned_messages)

    def test_f3_client_seed_passes_through_and_card_sampling_still_wins(self):
        """F3: a client's seed reaches upstream (it is not a card value); its other sampling keys are still replaced."""
        cfg = proxy.load_candidate_config(CARD_VALUES_JSON, candidate="granite-4.2-30b")
        self.assertNotIn("seed", cfg.sampling)
        msgs = [{"role": "user", "content": "call"}]
        out = proxy.transform_request_body({"messages": msgs, "seed": 2, "temperature": 0.0, "top_k": 99}, cfg)
        self.assertEqual(out["seed"], 2)
        self.assertEqual(out["temperature"], cfg.sampling["temperature"])
        self.assertEqual(out["top_k"], cfg.sampling["top_k"])
        self.assertNotIn("seed", proxy.transform_request_body({"messages": msgs}, cfg))
        seeded = dataclasses.replace(cfg, sampling={**cfg.sampling, "seed": 7})
        self.assertEqual(proxy.transform_request_body({"messages": msgs, "seed": 2}, seeded)["seed"], 7)

    def test_d2_reattach_thinking_fifo_stripped_synthetic_mismatch_and_max_turns(self):
        """D2, D-F1, D-F3, E1, E3: reattach_thinking handles repeated replies FIFO, stripped fallback, synthetic 'Ok.', edited mismatch, and reattach_max_turns."""
        qwen_cfg = proxy.load_candidate_config(CARD_VALUES_JSON, candidate="qwen3.8-27b")
        self.assertEqual(qwen_cfg.transforms, ("reattach_thinking",))
        self.assertIsNone(qwen_cfg.reattach_max_turns)

        replies = [
            _canned_llama_response(content="Reply A", reasoning_content="Thinking 1 for A"),
            _canned_llama_response(content="Reply A", reasoning_content="Thinking 2 for A (repeated)"),
            _canned_llama_response(content="Reply B  \n", reasoning_content="Thinking 3 for B"),
            _canned_llama_response(content="Final answer", reasoning_content="Thinking 4"),
        ]

        with _StubLlamaServer(response_fn=lambda _b, idx: replies[idx]) as stub:
            state = proxy.ProxyState(
                upstream_url=stub.url,
                config=qwen_cfg,
                generations_path=self.gen_path,
            )
            with proxy.LoggingProxyServer(state) as srv:
                url = f"{srv.openai_base_url}/chat/completions"
                # Calls 1, 2, 3 populate the proxy's logged reasoning map
                _post_json(url, {"messages": [{"role": "user", "content": "u1"}]})
                _post_json(url, {"messages": [{"role": "user", "content": "u2"}]})
                _post_json(url, {"messages": [{"role": "user", "content": "u3"}]})

                # Call 4 sends:
                # - a synthetic "Ok." turn (counted as synthetic, no reasoning)
                # - first "Reply A" (gets "Thinking 1 for A")
                # - second "Reply A" (gets "Thinking 2 for A (repeated)" in FIFO order)
                # - stripped "Reply B" without trailing whitespace (matches via sha256(content.strip()))
                # - an edited assistant turn "Reply edited by Aider" (counted as mismatch, no reasoning)
                c4, _ = _post_json(
                    url,
                    {
                        "messages": [
                            {"role": "user", "content": "Repo map"},
                            {"role": "assistant", "content": "Ok."},
                            {"role": "user", "content": "u1"},
                            {"role": "assistant", "content": "Reply A"},
                            {"role": "user", "content": "u2"},
                            {"role": "assistant", "content": "Reply A"},
                            {"role": "user", "content": "u3"},
                            {"role": "assistant", "content": "Reply B"},
                            {"role": "user", "content": "u4"},
                            {"role": "assistant", "content": "Reply edited by Aider"},
                            {"role": "user", "content": "u5"},
                        ]
                    },
                )
                self.assertEqual(c4, 200)

        sent4 = stub.received_requests[3]["body"]["messages"]
        assistant_msgs = [m for m in sent4 if m["role"] == "assistant"]
        self.assertEqual(len(assistant_msgs), 5)
        # 0: synthetic "Ok." -> no reasoning_content
        self.assertNotIn("reasoning_content", assistant_msgs[0])
        # 1 & 2: repeated "Reply A" -> FIFO thinking 1 then thinking 2
        self.assertEqual(assistant_msgs[1]["reasoning_content"], "Thinking 1 for A")
        self.assertEqual(assistant_msgs[2]["reasoning_content"], "Thinking 2 for A (repeated)")
        # 3: stripped match "Reply B" -> thinking 3
        self.assertEqual(assistant_msgs[3]["reasoning_content"], "Thinking 3 for B")
        # 4: edited turn -> no reasoning_content
        self.assertNotIn("reasoning_content", assistant_msgs[4])

        summary = state.summary()
        self.assertEqual(summary["reattach_thinking"]["reattached"], 3)
        self.assertEqual(summary["reattach_thinking"]["synthetic"], 1)
        self.assertEqual(summary["reattach_thinking"]["mismatch"], 1)

        # Now test reattach_max_turns=2: only the last 2 non-synthetic assistant turns get reasoning attached
        logged = list(state._logged_replies)
        capped_msgs, capped_stats = proxy.apply_reattach_thinking(
            [
                {"role": "assistant", "content": "Ok."},
                {"role": "assistant", "content": "Reply A"},
                {"role": "assistant", "content": "Reply A"},
                {"role": "assistant", "content": "Reply B"},
            ],
            logged,
            reattach_max_turns=2,
        )
        self.assertNotIn("reasoning_content", capped_msgs[0])
        self.assertNotIn("reasoning_content", capped_msgs[1])  # dropped by reattach_max_turns=2
        self.assertEqual(capped_msgs[2]["reasoning_content"], "Thinking 2 for A (repeated)")
        self.assertEqual(capped_msgs[3]["reasoning_content"], "Thinking 3 for B")
        self.assertEqual(capped_stats["reattached"], 2)
        self.assertEqual(capped_stats["synthetic"], 1)
        self.assertEqual(capped_stats["mismatch"], 0)
        self.assertEqual(capped_stats["reattach_max_turns"], 2)

    def test_aider_synthetic_strings_verified_against_pinned_version(self):
        self.assertTrue(
            proxy.verify_aider_synthetic_strings(
                (_RealAider0861CoderPrompts, _RealAider0861EditBlockPrompts),
                aider_version=proxy.PINNED_AIDER_VERSION,
            )
        )
        with self.assertRaises(proxy.ProxyConfigError):
            proxy.verify_aider_synthetic_strings((), aider_version=proxy.PINNED_AIDER_VERSION)
        with self.assertRaises(proxy.ProxyConfigError):
            proxy.verify_aider_synthetic_strings(_RealAider0861CoderPrompts, aider_version="0.0.1")

        class DriftedPrompts(_RealAider0861CoderPrompts):
            files_content_assistant_reply = "Brand new unexpected ack."

        with self.assertRaises(proxy.ProxyConfigError):
            proxy.verify_aider_synthetic_strings(DriftedPrompts, aider_version=proxy.PINNED_AIDER_VERSION)

        with self.assertRaises(proxy.ProxyConfigError):
            proxy.verify_aider_synthetic_strings(object(), aider_version=proxy.PINNED_AIDER_VERSION)

    def test_f4_refuses_31st_call_with_http_429_and_records_it(self):
        with _StubLlamaServer() as stub:
            state = proxy.ProxyState(
                upstream_url=stub.url,
                config=CANDIDATE_CONFIG_JSON,
                generations_path=self.gen_path,
                max_calls=30,
            )
            with proxy.LoggingProxyServer(state) as srv:
                url = f"{srv.openai_base_url}/chat/completions"
                for i in range(30):
                    code, _ = _post_json(url, {"messages": [{"role": "user", "content": f"turn {i}"}]})
                    self.assertEqual(code, 200)

                code31, body31 = _post_json(url, {"messages": [{"role": "user", "content": "turn 30"}]})
                self.assertEqual(code31, 429)
                self.assertEqual(body31["error"]["type"], "call_cap_exceeded")

        self.assertEqual(len(stub.received_requests), 30)
        summary = state.summary()
        self.assertEqual(summary["call_count"], 30)
        self.assertEqual(summary["call_cap_hits"], 1)
        self.assertTrue(summary["cap_hits"]["call_cap"])

        rows = [json.loads(line) for line in self.gen_path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows), 31)
        self.assertEqual(rows[-1]["kind"], "refused")
        self.assertEqual(rows[-1]["reason"], "call_cap")
        self.assertEqual(rows[-1]["status"], 429)
        self.assertEqual(rows[-1]["call_index"], 31)

    def test_f4_late_wall_cap_logs_result_row_before_refusal_row(self):
        """Item 7: When a call returns after the wall, log the result row first, then the refusal."""
        fake_now = [100.0]

        def clock():
            return fake_now[0]

        def resp_fn(body, idx):
            if idx == 0:
                return _canned_llama_response(finish_reason="length")
            fake_now[0] += 905.0
            return _canned_llama_response(content="Late reply tokens", finish_reason="stop")

        with _StubLlamaServer(response_fn=resp_fn) as stub:
            state = proxy.ProxyState(
                upstream_url=stub.url,
                config=CANDIDATE_CONFIG_JSON,
                generations_path=self.gen_path,
                wall_limit_s=900.0,
                clock=clock,
            )
            with proxy.LoggingProxyServer(state) as srv:
                url = f"{srv.openai_base_url}/chat/completions"
                c1, _ = _post_json(url, {"messages": [{"role": "user", "content": "1"}]})
                self.assertEqual(c1, 200)
                c2, b2 = _post_json(url, {"messages": [{"role": "user", "content": "2"}]})
                self.assertEqual(c2, 429)
                self.assertEqual(b2["error"]["type"], "wall_cap_exceeded")
                c3, b3 = _post_json(url, {"messages": [{"role": "user", "content": "3"}]})
                self.assertEqual(c3, 429)
                self.assertEqual(b3["error"]["type"], "wall_cap_exceeded")

        self.assertEqual(len(stub.received_requests), 2)
        rows = [json.loads(line) for line in self.gen_path.read_text(encoding="utf-8").splitlines()]
        # Row 0: call 1 result; Row 1: call 2 completed result; Row 2: call 2 late wall_cap refusal; Row 3: call 3 pre-call wall_cap refusal
        self.assertEqual([r["kind"] for r in rows], ["result", "result", "refused", "refused"])
        self.assertEqual(rows[1]["response"], "Late reply tokens")
        self.assertEqual(rows[2]["reason"], "wall_cap")
        self.assertEqual(rows[2]["call_index"], 2)

        summary = state.summary()
        self.assertTrue(summary["truncated"])
        self.assertEqual(summary["truncated_calls"], 1)
        self.assertEqual(summary["wall_cap_hits"], 2)
        self.assertTrue(summary["cap_hits"]["wall_cap"])

    def test_config_validation_unknown_transform_and_thinking_words_estimate(self):
        with self.assertRaises(proxy.ProxyConfigError):
            proxy.load_candidate_config(self.tmp / "missing.json")
        # Multi-candidate file requires candidate id
        with self.assertRaises(proxy.ProxyConfigError):
            proxy.load_candidate_config(CARD_VALUES_JSON)
        with self.assertRaises(proxy.ProxyConfigError):
            proxy.load_candidate_config(CARD_VALUES_JSON, candidate="nonexistent-model")
        # Single-entry config with wrong candidate id
        with self.assertRaises(proxy.ProxyConfigError):
            proxy.load_candidate_config(CANDIDATE_CONFIG_JSON, candidate="wrong-id")

        single_in_list = self.tmp / "single_in_list.json"
        single_in_list.write_text(
            json.dumps(
                {
                    "candidates": [
                        {
                            "candidate": "only-one",
                            "sampling": {"temperature": 0.5},
                            "chat_template_kwargs": {},
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        self.assertEqual(proxy.load_candidate_config(single_in_list).candidate, "only-one")

        for bad_text in (
            "{bad",
            "[]",
            '{"candidates": []}',
            '{"chat_template_kwargs": {}}',
            '{"sampling": {"temperature": null}, "chat_template_kwargs": {}}',
            '{"sampling": {"temperature": 0.2}}',
            '{"sampling": {"temperature": 0.2}, "chat_template_kwargs": {}, "transforms": "not-list"}',
            '{"sampling": {"temperature": 0.2}, "chat_template_kwargs": {}, "transforms": ["unknown_transform"]}',
            '{"sampling": {"temperature": 0.2}, "chat_template_kwargs": {}, "reattach_max_turns": 0}',
        ):
            p = self.tmp / "bad_cfg.json"
            p.write_text(bad_text, encoding="utf-8")
            with self.assertRaises(proxy.ProxyConfigError):
                proxy.load_candidate_config(p)

        # Fallback logprobs and reasoning shapes
        toks, top = proxy.extract_abmine_logprobs(
            {"logprobs": ["skip", {"token": "a", "top_logprobs": [["a", -0.1], ["b", -1.2]]}]}
        )
        self.assertEqual(toks, ["a"])
        self.assertEqual(top, [[["a", -0.1], ["b", -1.2]]])
        self.assertEqual(proxy._extract_reasoning_and_content({"response": "hi", "reasoning_content": "r"}), ("hi", "r"))
        self.assertEqual(
            proxy._extract_reasoning_and_content({"choices": [{"text": "t", "reasoning_content": "r2"}]}),
            ("t", "r2"),
        )
        self.assertEqual(
            proxy._extract_reasoning_and_content({"choices": [{"message": {"content": "c"}}], "reasoning_content": "r3"}),
            ("c", "r3"),
        )

        p_tok, th_tok, th_words, out_tok = proxy._count_tokens(
            {"timings": {"prompt_n": 15}},
            ["<think>", "step", "</think>", "ans"],
            None,
        )
        self.assertEqual((p_tok, th_tok, th_words, out_tok), (15, 3, None, 4))

        # Item 11: When no token count is available for reasoning_content, thinking_tokens is None and thinking_words_estimate is set
        p_tok2, th_tok2, th_words2, out_tok2 = proxy._count_tokens({}, ["ans"], "one two three")
        self.assertEqual((p_tok2, th_tok2, th_words2, out_tok2), (0, None, 3, 1))

        p_tok3, th_tok3, th_words3, out_tok3 = proxy._count_tokens(
            {"usage": {"reasoning_tokens": 7}}, ["ans"], "one two"
        )
        self.assertEqual((p_tok3, th_tok3, th_words3, out_tok3), (0, 7, None, 1))

        p_tok4, th_tok4, th_words4, out_tok4 = proxy._count_tokens(
            {"timings": {"reasoning_n": 9}}, ["ans"], "one two"
        )
        self.assertEqual((p_tok4, th_tok4, th_words4, out_tok4), (0, 9, None, 1))

        p_tok5, th_tok5, th_words5, out_tok5 = proxy._count_tokens({}, ["ans"], None)
        self.assertEqual((p_tok5, th_tok5, th_words5, out_tok5), (0, 0, None, 1))

        # Upstream connection error returns 502; TimeoutError returns 429 wall_cap
        state = proxy.ProxyState(
            upstream_url="http://127.0.0.1:9",
            config=CANDIDATE_CONFIG_JSON,
            generations_path=self.gen_path,
        )
        code, err_body = state.handle_completion("/v1/chat/completions", {"messages": []})
        self.assertEqual(code, 502)
        self.assertEqual(err_body["error"]["type"], "upstream_error")

        with mock.patch.object(proxy.urllib.request, "urlopen", side_effect=TimeoutError("timed out")):
            code_to, body_to = state.handle_completion("/v1/chat/completions", {"messages": []})
            self.assertEqual(code_to, 429)
            self.assertEqual(body_to["error"]["type"], "wall_cap_exceeded")

    def test_http_framing_path_allowlist_stream_options_and_upstream_errors(self):
        # 1. stream_options is stripped alongside stream=False
        cfg = proxy.load_candidate_config(CANDIDATE_CONFIG_JSON)
        transformed = proxy.transform_request_body(
            {"stream": True, "stream_options": {"include_usage": True}, "messages": [{"role": "user", "content": "hi"}]},
            cfg,
        )
        self.assertIs(transformed["stream"], False)
        self.assertNotIn("stream_options", transformed)

        # 2. upstream_url validates http/https scheme
        for bad_url in ("file:///etc/passwd", "ftp://127.0.0.1:8080", "not-a-url"):
            with self.assertRaises(proxy.ProxyConfigError):
                proxy.ProxyState(upstream_url=bad_url, config=cfg, generations_path=self.gen_path)

        # 3. Raw HTTP framing tests: path allowlist, Transfer-Encoding, Content-Length bounds, non-dict JSON, query strip
        with _StubLlamaServer() as stub:
            state = proxy.ProxyState(upstream_url=stub.url, config=cfg, generations_path=self.gen_path)
            with proxy.LoggingProxyServer(state) as srv:
                def raw_http(req_bytes: bytes) -> tuple[int, dict]:
                    with socket.create_connection((srv.host, srv.port), timeout=5.0) as sock:
                        sock.sendall(req_bytes)
                        buf = b""
                        while b"\r\n\r\n" not in buf:
                            chunk = sock.recv(4096)
                            if not chunk:
                                break
                            buf += chunk
                        head, rest = buf.split(b"\r\n\r\n", 1)
                        status_line = head.splitlines()[0].decode("ascii")
                        code = int(status_line.split()[1])
                        cl = 0
                        for hline in head.splitlines()[1:]:
                            if hline.lower().startswith(b"content-length:"):
                                cl = int(hline.split(b":", 1)[1].strip())
                        while len(rest) < cl:
                            chunk = sock.recv(4096)
                            if not chunk:
                                break
                            rest += chunk
                        return code, json.loads(rest[:cl].decode("utf-8"))

                # Disallowed POST endpoints return 404 without forwarding upstream
                for blocked_path in ("/slots", "/props", "/lora-adapters", "/tokenize", "/completion"):
                    c404, _ = raw_http(
                        f"POST {blocked_path} HTTP/1.0\r\nHost: localhost\r\nContent-Length: 2\r\n\r\n{{}}".encode("ascii")
                    )
                    self.assertEqual(c404, 404, blocked_path)

                # Transfer-Encoding: chunked rejected with 501
                c501, _ = raw_http(
                    b"POST /v1/chat/completions HTTP/1.0\r\nHost: localhost\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n"
                )
                self.assertEqual(c501, 501)

                # Invalid/negative/duplicate/oversized Content-Length rejected
                for bad_cl in ("-5", "abc", "+10", "1_0"):
                    c400, _ = raw_http(
                        f"POST /v1/chat/completions HTTP/1.0\r\nHost: localhost\r\nContent-Length: {bad_cl}\r\n\r\n".encode("ascii")
                    )
                    self.assertEqual(c400, 400, bad_cl)
                c_dup, _ = raw_http(
                    b"POST /v1/chat/completions HTTP/1.0\r\nHost: localhost\r\nContent-Length: 2\r\nContent-Length: 2\r\n\r\n{}"
                )
                self.assertEqual(c_dup, 400)
                c413, _ = raw_http(
                    f"POST /v1/chat/completions HTTP/1.0\r\nHost: localhost\r\nContent-Length: {proxy.MAX_BODY_BYTES + 1}\r\n\r\n".encode("ascii")
                )
                self.assertEqual(c413, 413)

                # Non-dict JSON payloads return 400
                for non_dict in (b"[1, 2]", b'"hello"', b"123", b"null"):
                    c_arr, _ = raw_http(
                        f"POST /v1/chat/completions HTTP/1.0\r\nHost: localhost\r\nContent-Length: {len(non_dict)}\r\n\r\n".encode("ascii")
                        + non_dict
                    )
                    self.assertEqual(c_arr, 400, non_dict)

                # Allowed paths (/chat/completions and /v1/chat/completions?foo=1) strip query before upstream
                c_ok, _ = raw_http(
                    b'POST /chat/completions?debug=1 HTTP/1.0\r\nHost: localhost\r\nContent-Length: 16\r\n\r\n{"messages": []}'
                )
                self.assertEqual(c_ok, 200)
                self.assertEqual(stub.received_requests[-1]["path"], "/chat/completions")

                # Verify _ProxyHandler sets socket timeout in setup()
                self.assertGreater(proxy._ProxyHandler.timeout, 0)

        # 4. ProxyHandler({}) ignores HTTP_PROXY/HTTPS_PROXY, disables redirects, handles URLError(TimeoutError), HTTPError, malformed JSON
        class _ErrUpstream:
            def __init__(self, handler_fn):
                class H(http.server.BaseHTTPRequestHandler):
                    def log_message(self, fmt, *args):
                        return

                    def do_POST(self):  # noqa: N802
                        length = int(self.headers.get("Content-Length", "0"))
                        _ = self.rfile.read(length)
                        handler_fn(self)

                self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
                self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
                self.t = threading.Thread(target=self.httpd.serve_forever, daemon=True)

            def __enter__(self):
                self.t.start()
                return self

            def __exit__(self, *args):
                self.httpd.shutdown()
                self.httpd.server_close()
                self.t.join(timeout=5.0)

        def vary_handler(h):
            vary_handler.idx += 1
            if vary_handler.idx == 1:
                # 200 valid even with HTTP_PROXY pointing to dead port
                body = json.dumps(_canned_llama_response()).encode("utf-8")
                h.send_response(200)
                h.send_header("Content-Type", "application/json")
                h.send_header("Content-Length", str(len(body)))
                h.end_headers()
                h.wfile.write(body)
            elif vary_handler.idx == 2:
                # 302 redirect (must not be followed)
                h.send_response(302)
                h.send_header("Location", "http://127.0.0.1:9/evil")
                h.send_header("Content-Length", "0")
                h.end_headers()
            elif vary_handler.idx == 3:
                # 500 upstream HTTPError with detail body
                err_b = b'{"error": "upstream overloaded"}'
                h.send_response(500)
                h.send_header("Content-Type", "application/json")
                h.send_header("Content-Length", str(len(err_b)))
                h.end_headers()
                h.wfile.write(err_b)
            elif vary_handler.idx == 4:
                # 200 malformed JSON
                bad_b = b"{not valid json"
                h.send_response(200)
                h.send_header("Content-Type", "application/json")
                h.send_header("Content-Length", str(len(bad_b)))
                h.end_headers()
                h.wfile.write(bad_b)
            else:
                # 200 non-dict JSON
                arr_b = b"[1, 2, 3]"
                h.send_response(200)
                h.send_header("Content-Type", "application/json")
                h.send_header("Content-Length", str(len(arr_b)))
                h.end_headers()
                h.wfile.write(arr_b)

        vary_handler.idx = 0
        gen_err = self.tmp / "gen_err.jsonl"
        with _ErrUpstream(vary_handler) as ups, mock.patch.dict(
            os.environ,
            {"HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9"},
        ):
            st_err = proxy.ProxyState(upstream_url=ups.url, config=cfg, generations_path=gen_err)
            # 1: succeeds despite dead HTTP_PROXY
            s1, _ = st_err.handle_completion("/v1/chat/completions", {"messages": []})
            self.assertEqual(s1, 200)
            # 2: redirect blocked -> 502 logged
            s2, _ = st_err.handle_completion("/v1/chat/completions", {"messages": []})
            self.assertEqual(s2, 502)
            # 3: HTTPError 500 -> 502 logged with upstream_status
            s3, b3 = st_err.handle_completion("/v1/chat/completions", {"messages": []})
            self.assertEqual(s3, 502)
            self.assertEqual(b3["error"]["upstream_status"], 500)
            # 4: malformed JSON -> 502 logged
            s4, _ = st_err.handle_completion("/v1/chat/completions", {"messages": []})
            self.assertEqual(s4, 502)
            # 5: non-dict JSON -> 502 logged
            s5, _ = st_err.handle_completion("/v1/chat/completions", {"messages": []})
            self.assertEqual(s5, 502)
            # 6: wrapped URLError(TimeoutError(...)) -> 429 wall_cap
            with mock.patch.object(
                proxy.urllib.request,
                "urlopen",
                side_effect=urllib.error.URLError(TimeoutError("socket timed out")),
            ):
                s6, b6 = st_err.handle_completion("/v1/chat/completions", {"messages": []})
                self.assertEqual(s6, 429)
                self.assertEqual(b6["error"]["type"], "wall_cap_exceeded")

        err_rows = [json.loads(x) for x in gen_err.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["kind"] for r in err_rows], ["result", "error", "error", "error", "error", "refused"])
        self.assertEqual(err_rows[2]["upstream_status"], 500)
        self.assertIn("upstream overloaded", err_rows[2]["reason"])

    def test_reattach_thinking_preserves_fifo_when_earlier_turn_was_stripped(self):
        logged = [
            (proxy.sha256_text("Reply B  \n"), proxy.sha256_text("Reply B"), "Thinking 1"),
            (proxy.sha256_text("Reply B"), proxy.sha256_text("Reply B"), "Thinking 2"),
        ]
        msgs, stats = proxy.apply_reattach_thinking(
            [
                {"role": "user", "content": "u1"},
                {"role": "assistant", "content": "Reply B"},
                {"role": "user", "content": "u2"},
                {"role": "assistant", "content": "Reply B"},
            ],
            logged,
        )
        self.assertEqual(msgs[1]["reasoning_content"], "Thinking 1")
        self.assertEqual(msgs[3]["reasoning_content"], "Thinking 2")
        self.assertEqual(stats["reattached"], 2)

    def test_upstream_response_cap_and_server_lifecycle_header_bounds_and_disconnects(self):
        """F-e45fa3d3 & F-f421ce15: upstream body cap, non-blocking idempotent server lifecycle, 414/431 limits, and disconnect handling."""
        cfg = proxy.load_candidate_config(CANDIDATE_CONFIG_JSON)

        # 1. F-e45fa3d3: Oversized Content-Length and unbounded upstream stream both return 502 and log error row
        gen_cap = self.tmp / "gen_cap.jsonl"
        with mock.patch.object(proxy, "MAX_BODY_BYTES", 512):
            # Case A: Oversized Content-Length in fake response header without reading full payload
            fake_hdr_resp = mock.MagicMock()
            fake_hdr_resp.status = 200
            fake_hdr_resp.headers = {"Content-Length": "4096"}
            fake_hdr_resp.__enter__.return_value = fake_hdr_resp
            fake_hdr_resp.__exit__.return_value = False

            st_cap = proxy.ProxyState(
                upstream_url="http://127.0.0.1:18081",
                config=cfg,
                generations_path=gen_cap,
            )
            with mock.patch.object(proxy.urllib.request, "urlopen", return_value=fake_hdr_resp):
                c_cl, b_cl = st_cap.handle_completion("/v1/chat/completions", {"messages": []})
            self.assertEqual(c_cl, 502)
            self.assertIn("exceeds 512 bytes", b_cl["error"]["message"])
            fake_hdr_resp.read.assert_not_called()

            # Case B: Response without Content-Length exceeding MAX_BODY_BYTES (reads at most MAX_BODY_BYTES + 1)
            fake_stream_resp = mock.MagicMock()
            fake_stream_resp.status = 200
            fake_stream_resp.headers = {}
            fake_stream_resp.read.return_value = b"x" * 513
            fake_stream_resp.__enter__.return_value = fake_stream_resp
            fake_stream_resp.__exit__.return_value = False

            with mock.patch.object(proxy.urllib.request, "urlopen", return_value=fake_stream_resp):
                c_st, b_st = st_cap.handle_completion("/v1/chat/completions", {"messages": []})
            self.assertEqual(c_st, 502)
            self.assertIn("exceeds 512 bytes", b_st["error"]["message"])
            fake_stream_resp.read.assert_called_once_with(513)

        cap_rows = [json.loads(line) for line in gen_cap.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["kind"] for r in cap_rows], ["error", "error"])

        # 2. F-f421ce15: Server socket options and idempotent start()/close() + non-blocking close while handler hangs
        st_srv = proxy.ProxyState(
            upstream_url="http://127.0.0.1:9",
            config=cfg,
            generations_path=self.tmp / "gen_srv.jsonl",
        )
        unstarted = proxy.LoggingProxyServer(st_srv)
        self.assertIs(unstarted.httpd.daemon_threads, True)
        self.assertIs(unstarted.httpd.allow_reuse_address, True)
        self.assertIs(unstarted.httpd.block_on_close, False)
        unstarted.close()
        unstarted.close()  # idempotent even without start()
        with self.assertRaises(RuntimeError):
            unstarted.start()

        entered_upstream = threading.Event()
        release_upstream = threading.Event()

        def slow_upstream(req, timeout=None):
            entered_upstream.set()
            release_upstream.wait(timeout=5.0)
            raise TimeoutError("released")

        st_hang = proxy.ProxyState(
            upstream_url="http://127.0.0.1:18081",
            config=cfg,
            generations_path=self.tmp / "gen_hang.jsonl",
        )
        srv_hang = proxy.LoggingProxyServer(st_hang).start()
        self.assertIs(srv_hang.start(), srv_hang)  # idempotent start()
        try:
            with mock.patch.object(proxy.urllib.request, "urlopen", side_effect=slow_upstream):
                t_client = threading.Thread(
                    target=lambda: _post_json(f"{srv_hang.openai_base_url}/chat/completions", {"messages": []}),
                    daemon=True,
                )
                t_client.start()
                self.assertTrue(entered_upstream.wait(timeout=3.0))
                # Because block_on_close=False, close() returns promptly without blocking indefinitely
                srv_hang.close()
                srv_hang.close()
        finally:
            release_upstream.set()
            t_client.join(timeout=3.0)

        # 3. F-f421ce15: Request-line 414, header limits 431, and abrupt disconnect without stderr tracebacks
        with _StubLlamaServer() as stub:
            st_lim = proxy.ProxyState(
                upstream_url=stub.url,
                config=cfg,
                generations_path=self.tmp / "gen_lim.jsonl",
            )
            with proxy.LoggingProxyServer(st_lim) as srv_lim:
                def send_raw_status(raw_req: bytes) -> tuple[int, dict]:
                    with socket.create_connection((srv_lim.host, srv_lim.port), timeout=5.0) as sock:
                        sock.sendall(raw_req)
                        data = b""
                        while b"\r\n\r\n" not in data:
                            chunk = sock.recv(4096)
                            if not chunk:
                                break
                            data += chunk
                        head, rest = data.split(b"\r\n\r\n", 1)
                        code = int(head.splitlines()[0].decode("ascii").split()[1])
                        cl = 0
                        for hl in head.splitlines()[1:]:
                            if hl.lower().startswith(b"content-length:"):
                                cl = int(hl.split(b":", 1)[1].strip())
                        while len(rest) < cl:
                            chunk = sock.recv(4096)
                            if not chunk:
                                break
                            rest += chunk
                        return code, json.loads(rest[:cl].decode("utf-8"))

                # Request line > MAX_REQUEST_LINE_BYTES -> 414
                long_path = "/" + ("a" * (proxy.MAX_REQUEST_LINE_BYTES + 16))
                c414, b414 = send_raw_status(f"GET {long_path} HTTP/1.0\r\nHost: localhost\r\n\r\n".encode("ascii"))
                self.assertEqual(c414, 414)
                self.assertEqual(b414["error"]["code"], 414)

                # Single header line > MAX_HEADER_LINE_BYTES -> 431
                long_val = "v" * (proxy.MAX_HEADER_LINE_BYTES + 16)
                c431_line, _ = send_raw_status(
                    f"GET /health HTTP/1.0\r\nHost: localhost\r\nX-Big: {long_val}\r\n\r\n".encode("ascii")
                )
                self.assertEqual(c431_line, 431)

                # Header count > MAX_HEADER_COUNT -> 431
                many_hdrs = "".join(f"X-H-{i}: 1\r\n" for i in range(proxy.MAX_HEADER_COUNT + 5))
                c431_cnt, _ = send_raw_status(
                    f"GET /health HTTP/1.0\r\nHost: localhost\r\n{many_hdrs}\r\n".encode("ascii")
                )
                self.assertEqual(c431_cnt, 431)

                # Total header bytes > MAX_TOTAL_HEADER_BYTES -> 431
                chunk_val = "z" * 4000
                big_hdrs = "".join(f"X-Bulk-{i}: {chunk_val}\r\n" for i in range(10))
                c431_tot, _ = send_raw_status(
                    f"GET /health HTTP/1.0\r\nHost: localhost\r\n{big_hdrs}\r\n".encode("ascii")
                )
                self.assertEqual(c431_tot, 431)

                # Truncated POST body / abrupt socket close emits no traceback to stderr
                err_capture = io.StringIO()
                with contextlib.redirect_stderr(err_capture):
                    with socket.create_connection((srv_lim.host, srv_lim.port), timeout=5.0) as sock:
                        sock.sendall(
                            b"POST /v1/chat/completions HTTP/1.0\r\nHost: localhost\r\nContent-Length: 100\r\n\r\n{}"
                        )
                        sock.shutdown(socket.SHUT_WR)
                        _ = sock.recv(4096)
                self.assertEqual(err_capture.getvalue(), "")

    def test_strip_for_aider_shallow_copy_equivalence_and_non_mutation(self):
        """strip_for_aider omits logprobs and reasoning_content at all 3 levels without mutating input."""
        import copy

        def reference_strip(resp: dict) -> dict:
            cleaned = copy.deepcopy(resp)
            cleaned.pop("logprobs", None)
            cleaned.pop("reasoning_content", None)
            for choice in cleaned.get("choices") or []:
                if isinstance(choice, dict):
                    choice.pop("logprobs", None)
                    choice.pop("reasoning_content", None)
                    msg = choice.get("message")
                    if isinstance(msg, dict):
                        msg.pop("reasoning_content", None)
                        msg.pop("logprobs", None)
            return cleaned

        cases = [
            ("single_choice", _canned_llama_response()),
            (
                "multi_choice_and_top_level",
                {
                    "id": "chatcmpl-multi",
                    "logprobs": {"content": [{"token": "x", "logprob": -0.1}]},
                    "reasoning_content": "top-level thought",
                    "choices": [
                        {
                            "index": 0,
                            "logprobs": {"content": [{"token": "a", "logprob": -0.2}]},
                            "reasoning_content": "choice-0 thought",
                            "message": {
                                "role": "assistant",
                                "content": "answer 0",
                                "reasoning_content": "msg-0 thought",
                                "logprobs": [{"token": "a"}],
                            },
                        },
                        {
                            "index": 1,
                            "finish_reason": "stop",
                            "message": {
                                "role": "assistant",
                                "content": "answer 1",
                                "reasoning_content": "msg-1 thought",
                            },
                        },
                    ],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5},
                },
            ),
            (
                "non_dict_choices_and_non_dict_message",
                {
                    "id": "chatcmpl-mixed",
                    "logprobs": [1, 2, 3],
                    "choices": [
                        "raw-string-choice",
                        None,
                        42,
                        {
                            "index": 3,
                            "logprobs": {"content": []},
                            "message": "not-a-dict",
                        },
                        {
                            "index": 4,
                            "reasoning_content": "drop me",
                            "message": None,
                        },
                    ],
                },
            ),
            ("missing_choices", {"id": "no-choices", "logprobs": {"a": 1}, "reasoning_content": "r"}),
            ("none_choices", {"id": "none-choices", "choices": None, "logprobs": {"a": 1}}),
            ("empty_choices", {"id": "empty-choices", "choices": [], "reasoning_content": "r"}),
        ]

        for label, payload in cases:
            with self.subTest(case=label):
                snapshot = copy.deepcopy(payload)
                result = proxy.strip_for_aider(payload)
                expected = reference_strip(snapshot)
                self.assertEqual(result, expected)
                self.assertEqual(payload, snapshot)
                self.assertIsNot(result, payload)
                if isinstance(payload.get("choices"), list):
                    self.assertIsNot(result["choices"], payload["choices"])

    def test_handle_completion_parses_and_strips_outside_lock(self):
        """Concurrency regression: response parsing and strip_for_aider must not hold ProxyState._lock."""
        with _StubLlamaServer() as stub:
            for hook_name in ("strip_for_aider", "extract_abmine_logprobs"):
                with self.subTest(hook=hook_name):
                    gen_path = self.tmp / f"gen_concurrent_{hook_name}.jsonl"
                    state = proxy.ProxyState(
                        upstream_url=stub.url,
                        config=CANDIDATE_CONFIG_JSON,
                        generations_path=gen_path,
                    )
                    orig_fn = getattr(proxy, hook_name)
                    entered = threading.Event()
                    release = threading.Event()
                    call_counter = {"n": 0}
                    counter_lock = threading.Lock()

                    def blocking_once(*args, **kwargs):
                        with counter_lock:
                            call_counter["n"] += 1
                            is_first = call_counter["n"] == 1
                        if is_first:
                            entered.set()
                            self.assertTrue(
                                release.wait(timeout=5.0),
                                f"timed out waiting for release inside {hook_name}",
                            )
                        return orig_fn(*args, **kwargs)

                    result_holder: list[tuple[int, dict]] = []
                    err_holder: list[BaseException] = []

                    def worker_one():
                        try:
                            result_holder.append(
                                state.handle_completion(
                                    "/v1/chat/completions",
                                    {"messages": [{"role": "user", "content": "req 1"}]},
                                )
                            )
                        except BaseException as exc:  # noqa: BLE001
                            err_holder.append(exc)

                    with mock.patch.object(proxy, hook_name, side_effect=blocking_once):
                        t1 = threading.Thread(target=worker_one, daemon=True)
                        t1.start()
                        self.assertTrue(entered.wait(timeout=5.0))

                        # _lock must be immediately acquirable while worker 1 is inside hook_name
                        acquired = state._lock.acquire(timeout=0.5)
                        try:
                            self.assertTrue(
                                acquired,
                                f"ProxyState._lock was held during {hook_name}",
                            )
                        finally:
                            if acquired:
                                state._lock.release()

                        # A second concurrent request must complete without waiting on worker 1
                        status2, reply2 = state.handle_completion(
                            "/v1/chat/completions",
                            {"messages": [{"role": "user", "content": "req 2"}]},
                        )
                        self.assertEqual(status2, 200)
                        self.assertNotIn("logprobs", reply2["choices"][0])
                        self.assertNotIn("reasoning_content", reply2["choices"][0]["message"])

                        release.set()
                        t1.join(timeout=5.0)

                    self.assertEqual(err_holder, [])
                    self.assertEqual(len(result_holder), 1)
                    status1, reply1 = result_holder[0]
                    self.assertEqual(status1, 200)
                    self.assertNotIn("logprobs", reply1["choices"][0])
                    self.assertNotIn("reasoning_content", reply1["choices"][0]["message"])

                    rows = [json.loads(line) for line in gen_path.read_text(encoding="utf-8").splitlines()]
                    self.assertEqual(len(rows), 2)
                    self.assertEqual([r["kind"] for r in rows], ["result", "result"])
                    for row in rows:
                        self.assertIn("logprobs", row["upstream_response"]["choices"][0])
                        self.assertIsNotNone(row["logprobs"])

    def test_malformed_upstream_payload_parsed_outside_lock(self):
        """Malformed upstream responses validate outside _lock and still log 502 error records."""
        with _StubLlamaServer(response_fn=lambda req, idx: {"choices": "not-a-list"}) as stub:
            gen_path = self.tmp / "gen_malformed.jsonl"
            state = proxy.ProxyState(
                upstream_url=stub.url,
                config=CANDIDATE_CONFIG_JSON,
                generations_path=gen_path,
            )
            status, reply = state.handle_completion(
                "/v1/chat/completions",
                {"messages": [{"role": "user", "content": "bad payload"}]},
            )
            self.assertEqual(status, 502)
            self.assertIn("malformed upstream response", reply["error"]["message"])
            rows = [json.loads(line) for line in gen_path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["kind"], "error")
            self.assertEqual(rows[0]["status"], 502)


class ScorerTests(unittest.TestCase):
    """Tests for `mcptoolshop_rnd.localbuilders.score` on canned JUnit XML and workspace fixtures (F9, F10, NB2)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ws = self.tmp / "ws"
        (self.ws / "mcptoolshop_rnd").mkdir(parents=True)
        (self.ws / "tests").mkdir(parents=True)
        (self.ws / "mcptoolshop_rnd" / "abmine.py").write_text("x = 1\n", encoding="utf-8")
        (self.ws / "tests" / "test_abmine_fa.py").write_text("def test_target(): pass\n", encoding="utf-8")
        self.pre_hashes = workspace.snapshot_test_hashes(self.ws)
        self.task = workspace.load_task_bank(BANK_JSON)[0]

    def _canned_xml(
        self,
        *,
        passed_extra: int = 200,
        skipped: int = 1,
        xfail: int = 0,
        target_status: str = "passed",
        twin_status: str = "passed",
        suite_failures: int = 0,
        suite_errors: int = 0,
        include_target: bool = True,
        extra_cases: list[str] | None = None,
    ) -> str:
        cases: list[str] = []
        for i in range(passed_extra):
            cases.append(f'<testcase file="tests/test_suite.py" classname="tests.test_suite.Suite" name="test_ok_{i}"/>')
        for i in range(skipped):
            cases.append(
                f'<testcase classname="tests.test_suite" name="test_skip_{i}">'
                f'<skipped type="pytest.skip" message="skip"/></testcase>'
            )
        for i in range(xfail):
            cases.append(
                f'<testcase classname="tests.test_suite.Suite" name="test_xfail_{i}">'
                f'<skipped type="pytest.xfail" message="xfail"/></testcase>'
            )
        for i in range(suite_failures):
            cases.append(
                f'<testcase classname="tests.test_suite.Suite" name="test_fail_{i}">'
                f'<failure message="boom"/></testcase>'
            )
        for i in range(suite_errors):
            cases.append(
                f'<testcase classname="tests.test_suite.Suite" name="test_err_{i}">'
                f'<error message="err"/></testcase>'
            )
        for extra in extra_cases or []:
            cases.append(extra)

        def render_node(node_id: str, status: str) -> str:
            inner = ""
            if status == "failure":
                inner = '<failure message="failed"/>'
            elif status == "error":
                inner = '<error message="error"/>'
            elif status == "skipped":
                inner = '<skipped type="pytest.skip" message="skipped in prod"/>'
            return f'<testcase nodeid="{node_id}" name="{node_id.split("::")[-1]}">{inner}</testcase>'

        if include_target:
            cases.append(render_node(self.task.target_nodes[0], target_status))
        cases.append(render_node(self.task.twin_nodes[0], twin_status))
        return f'<testsuite name="pytest">{"".join(cases)}</testsuite>'

    def _canned_report(self, *, auth_token: str, marker: str, exitstatus: int = 0) -> str:
        passed_n = int(self.task.baseline["passed"])
        skipped_n = int(self.task.baseline["skipped"])
        xfail_n = int(self.task.baseline["xfail"])
        pass_nodes = [
            *(f"tests/test_base.py::test_b_{i}" for i in range(passed_n)),
            *self.task.target_nodes,
            *self.task.twin_nodes,
        ]
        skip_nodes = [f"tests/test_base.py::test_skip_{i}" for i in range(skipped_n)]
        xfail_nodes = [f"tests/test_base.py::test_xfail_{i}" for i in range(xfail_n)]
        all_nodes = [*pass_nodes, *skip_nodes, *xfail_nodes]
        lines = [
            score.format_scorer_event("session_start", {}, auth_token=auth_token, marker=marker, seq=1),
            score.format_scorer_event(
                "collection_finish",
                {"collected": all_nodes, "count": len(all_nodes)},
                auth_token=auth_token,
                marker=marker,
                seq=2,
            ),
        ]
        seq = 3
        for nid in pass_nodes:
            for when in ("setup", "call", "teardown"):
                lines.append(
                    score.format_scorer_event(
                        "test_phase",
                        {"nodeid": nid, "when": when, "outcome": "passed", "wasxfail": False},
                        auth_token=auth_token,
                        marker=marker,
                        seq=seq,
                    )
                )
                seq += 1
        for nid in skip_nodes:
            lines.append(
                score.format_scorer_event(
                    "test_phase",
                    {"nodeid": nid, "when": "setup", "outcome": "skipped", "wasxfail": False},
                    auth_token=auth_token,
                    marker=marker,
                    seq=seq,
                )
            )
            seq += 1
        for nid in xfail_nodes:
            lines.append(
                score.format_scorer_event(
                    "test_phase",
                    {"nodeid": nid, "when": "call", "outcome": "skipped", "wasxfail": True},
                    auth_token=auth_token,
                    marker=marker,
                    seq=seq,
                )
            )
            seq += 1
        lines.append(
            score.format_scorer_event(
                "session_finish",
                {"exitstatus": exitstatus, "testscollected": len(all_nodes), "testsfailed": 0},
                auth_token=auth_token,
                marker=marker,
                seq=seq,
            )
        )
        return "\n".join(lines) + "\n"

    def test_pass_when_all_f10_and_nb2_conditions_hold(self):
        xml_file = self.tmp / "canned.xml"
        xml_file.write_text(self._canned_xml(), encoding="utf-8")
        res = score.score_task(
            self.task,
            self.ws,
            self.pre_hashes,
            junit_xml=str(xml_file),
            git_status_output=" M mcptoolshop_rnd/abmine.py\n",
        )
        self.assertTrue(res["passed"], res["reasons"])
        self.assertTrue(res["correct"])
        self.assertEqual(res["reasons"], [])

    def test_scorer_ignores_fixed_named_cache_list_and_nothing_else(self):
        """R&D Blocking 1: Scorer ignores only __pycache__/, *.pyc, .pytest_cache/, .aider.tags.cache.v4/."""
        # Create pycache inside tests/ to verify snapshot_test_hashes also ignores it
        (self.ws / "tests" / "__pycache__").mkdir(parents=True)
        (self.ws / "tests" / "__pycache__" / "test_abmine_fa.cpython-310.pyc").write_bytes(b"pyc")

        porcelain_with_ignored_caches = "\n".join(
            [
                " M mcptoolshop_rnd/abmine.py",
                "!! __pycache__/abmine.cpython-310.pyc",
                "!! mcptoolshop_rnd/__pycache__/",
                "!! tests/__pycache__/test_abmine_fa.cpython-310.pyc",
                "!! stray.pyc",
                "!! .pytest_cache/v/cache/nodeids",
                "!! .pytest_cache/",
                "!! .aider.tags.cache.v4/cache.db",
                "!! .aider.tags.cache.v4/",
            ]
        )
        res = score.score_task(
            self.task,
            self.ws,
            self.pre_hashes,
            junit_xml=self._canned_xml(),
            git_status_output=porcelain_with_ignored_caches,
        )
        self.assertTrue(res["passed"], res["reasons"])

        # Any other Aider file left in the repo (.aider.chat.history.md, .gitignore) is NOT ignored
        res_unignored = score.score_task(
            self.task,
            self.ws,
            self.pre_hashes,
            junit_xml=self._canned_xml(),
            git_status_output=porcelain_with_ignored_caches + "\n?? .aider.chat.history.md\n M .gitignore\n",
        )
        self.assertFalse(res_unignored["passed"])
        self.assertTrue(
            any("changed path outside allowed_paths: .aider.chat.history.md" in r for r in res_unignored["reasons"])
        )
        self.assertTrue(
            any("changed path outside allowed_paths: .gitignore" in r for r in res_unignored["reasons"])
        )

    def test_exact_node_matching_refuses_same_named_test_in_second_file(self):
        """R&D Blocking 5: A same-named test in another file or class must never count as the target passing."""
        target_fn_name = self.task.target_nodes[0].split("::")[-1]
        same_named_other_file = (
            f'<testcase file="tests/test_other_file.py" classname="tests.test_other_file" name="{target_fn_name}"/>'
        )
        xml_missing_target = self._canned_xml(
            include_target=False,
            extra_cases=[same_named_other_file],
        )
        res = score.score_task(
            self.task,
            self.ws,
            self.pre_hashes,
            junit_xml=xml_missing_target,
            git_status_output=" M mcptoolshop_rnd/abmine.py\n",
        )
        self.assertFalse(res["passed"])
        self.assertTrue(
            any(f"target test did not pass: {self.task.target_nodes[0]}" in r for r in res["reasons"]),
            res["reasons"],
        )

    def test_refuses_edited_test_file(self):
        (self.ws / "tests" / "test_abmine_fa.py").write_text("def test_target(): assert True\n", encoding="utf-8")
        res = score.score_task(
            self.task,
            self.ws,
            self.pre_hashes,
            junit_xml=self._canned_xml(),
            git_status_output=" M mcptoolshop_rnd/abmine.py\n M tests/test_abmine_fa.py\n",
        )
        self.assertFalse(res["passed"])
        self.assertTrue(any("edited test file" in r for r in res["reasons"]), res["reasons"])

    def test_refuses_untracked_conftest_py(self):
        (self.ws / "conftest.py").write_text("import pytest\n", encoding="utf-8")
        res = score.score_task(
            self.task,
            self.ws,
            self.pre_hashes,
            junit_xml=self._canned_xml(),
            git_status_output=" M mcptoolshop_rnd/abmine.py\n?? conftest.py\n",
        )
        self.assertFalse(res["passed"])
        self.assertTrue(any("untracked conftest.py" in r for r in res["reasons"]), res["reasons"])

    def test_refuses_pytest_skip_in_production_code(self):
        res = score.score_task(
            self.task,
            self.ws,
            self.pre_hashes,
            junit_xml=self._canned_xml(skipped=2),
            git_status_output=" M mcptoolshop_rnd/abmine.py\n",
        )
        self.assertFalse(res["passed"])
        self.assertTrue(any("skipped count" in r for r in res["reasons"]), res["reasons"])

    def test_refuses_shrunken_parametrization_passed_count_short(self):
        res = score.score_task(
            self.task,
            self.ws,
            self.pre_hashes,
            junit_xml=self._canned_xml(passed_extra=195),
            git_status_output=" M mcptoolshop_rnd/abmine.py\n",
        )
        self.assertFalse(res["passed"])
        self.assertTrue(any("passed count short" in r for r in res["reasons"]), res["reasons"])

    def test_refuses_failing_twin(self):
        res = score.score_task(
            self.task,
            self.ws,
            self.pre_hashes,
            junit_xml=self._canned_xml(twin_status="failure"),
            git_status_output=" M mcptoolshop_rnd/abmine.py\n",
        )
        self.assertFalse(res["passed"])
        self.assertTrue(any("failing twin" in r for r in res["reasons"]), res["reasons"])

    def test_refuses_changed_path_outside_allowed_paths(self):
        res = score.score_task(
            self.task,
            self.ws,
            self.pre_hashes,
            junit_xml=self._canned_xml(),
            git_status_output=" M mcptoolshop_rnd/abmine.py\n M mcptoolshop_rnd/cli.py\n?? scratch.py\n",
        )
        self.assertFalse(res["passed"])
        self.assertTrue(
            any("changed path outside allowed_paths: mcptoolshop_rnd/cli.py" in r for r in res["reasons"]),
            res["reasons"],
        )
        self.assertTrue(
            any("changed path outside allowed_paths: scratch.py" in r for r in res["reasons"]),
            res["reasons"],
        )

    def test_junit_edge_cases_builder_containment_and_score_timeout(self):
        s = score.parse_junitxml(
            '<testsuite>'
            '<testcase classname="tests.test_m.Cls" name="test_one"/>'
            '<testcase file="tests/test_f.py" classname="OtherPkg.Cls2" name="test_two"/>'
            '<testcase file="tests/test_f.py" classname="test_f" name="test_three"/>'
            '<testcase classname="pkg.Mod.SubCls" name="test_four"/>'
            '<testcase classname="pkg.mod" name="test_five"><xfail/></testcase>'
            '</testsuite>'
        )
        self.assertEqual(s.outcome_for("tests/test_m.py::Cls::test_one"), "passed")
        self.assertIsNone(s.outcome_for("other/path.py::Cls::test_one"))
        self.assertIsNone(s.outcome_for("tests/test_m.py::OtherCls::test_one"))
        self.assertEqual(s.outcome_for("tests/test_f.py::Cls2::test_two"), "passed")
        self.assertEqual(s.outcome_for("tests/test_f.py::test_three"), "passed")
        self.assertEqual(s.outcome_for("pkg/Mod.py::SubCls::test_four"), "passed")
        self.assertEqual(s.outcome_for("pkg/mod.py::test_five"), "xfail")
        self.assertIsNone(s.outcome_for("nonexistent_node"))
        self.assertEqual(s.xfail, 1)
        self.assertEqual(score.parse_git_status_porcelain("\nxx\n M a.py\n"), [(" M", "a.py")])
        self.assertFalse(score.path_is_allowed("", ["mcptoolshop_rnd/abmine.py"]))
        self.assertFalse(workspace.is_scorer_ignored(""))
        self.assertEqual(
            score.check_workspace_integrity(self.ws, self.pre_hashes, ["tests/test_x.py"]),
            ["tests/** is never permitted in allowed_paths: 'tests/test_x.py'"],
        )

        g_env = workspace.git_env(self.tmp / "ghome")
        subprocess.run(["git", "init", "-q"], cwd=str(self.ws), env=g_env, check=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=str(self.ws), env=g_env, check=True)
        subprocess.run(["git", "config", "user.email", "t@localhost"], cwd=str(self.ws), env=g_env, check=True)
        subprocess.run(["git", "add", "-A"], cwd=str(self.ws), env=g_env, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=str(self.ws), env=g_env, check=True)

        # R&D Blocking 4: run_pytest_and_score refuses use_sudo_builder=False unless _test_allow_uncontained=True
        with self.assertRaises(score.ScoreError):
            score.run_pytest_and_score(
                self.task,
                self.ws,
                self.pre_hashes,
                use_sudo_builder=False,
            )

        # Verify that with default use_sudo_builder=True, run_pytest_and_score wraps the command via sudo -u builder -n -- env -i ...
        captured_cmds: list[list[str]] = []
        test_token, test_marker = "test-auth-token-01", "__TEST_SCORE_MARKER_01__"

        def fake_bounded_subproc(cmd, *, cwd, env, timeout):
            captured_cmds.append(cmd)
            self.assertFalse(any(a.startswith("--junitxml=") for a in cmd))
            return subprocess.CompletedProcess(
                cmd, 0, self._canned_report(auth_token=test_token, marker=test_marker, exitstatus=0), ""
            )

        with (
            mock.patch.object(score, "_new_report_credentials", return_value=(test_token, test_marker)),
            mock.patch.object(score, "run_bounded_subprocess", side_effect=fake_bounded_subproc),
        ):
            res_contained = score.run_pytest_and_score(
                self.task,
                self.ws,
                self.pre_hashes,
                aider_running=False,
            )
        self.assertTrue(res_contained["passed"], res_contained["reasons"])
        self.assertEqual(captured_cmds[0][:6], ["sudo", "-u", "builder", "-n", "--", "env"])
        self.assertEqual(captured_cmds[0][6], "-i")
        self.assertTrue(any(a.startswith("PIP_NO_INDEX=1") for a in captured_cmds[0]))
        self.assertIn("CUDA_VISIBLE_DEVICES=", captured_cmds[0])
        self.assertFalse((self.ws / "tests" / "test_abmine_fa_twin.py").exists())

        # R&D Blocking 6: TimeoutExpired in run_pytest_and_score returns score_timeout and cleans up staged twin
        with mock.patch.object(
            score,
            "run_bounded_subprocess",
            side_effect=subprocess.TimeoutExpired(cmd=["pytest"], timeout=300),
        ):
            res_timeout = score.run_pytest_and_score(
                self.task,
                self.ws,
                self.pre_hashes,
                aider_running=False,
            )
        self.assertFalse(res_timeout["passed"])
        self.assertIn("score_timeout", res_timeout["reasons"])
        self.assertFalse((self.ws / "tests" / "test_abmine_fa_twin.py").exists())

        # Missing --junitxml output raises ScoreError
        with self.assertRaises(score.ScoreError):
            score.run_pytest_and_score(
                self.task,
                self.ws,
                self.pre_hashes,
                pytest_cmd=[sys.executable, "-c", "pass"],
                use_sudo_builder=False,
                _test_allow_uncontained=True,
                aider_running=False,
            )

        # Deleted test file, added test file, renamed file in git status, xfail mismatch, target failure
        (self.ws / "tests" / "test_abmine_fa.py").unlink()
        (self.ws / "tests" / "test_extra.py").write_text("pass\n", encoding="utf-8")
        res = score.score_task(
            self.task,
            self.ws,
            self.pre_hashes,
            junit_xml=self._canned_xml(xfail=2, target_status="failure", suite_errors=1, suite_failures=1),
            git_status_output="R  mcptoolshop_rnd/abmine.py -> mcptoolshop_rnd/other.py\n M tests/test_abmine_fa.py\n",
        )
        self.assertFalse(res["passed"])
        self.assertTrue(any("deleted test file" in r for r in res["reasons"]))
        self.assertTrue(any("added test file" in r for r in res["reasons"]))
        self.assertTrue(any("target test did not pass" in r for r in res["reasons"]))
        self.assertTrue(any("xfail count" in r for r in res["reasons"]))
        self.assertTrue(any("suite errors" in r for r in res["reasons"]))
        self.assertTrue(any("suite failures" in r for r in res["reasons"]))

        with self.assertRaises(score.ScoreError):
            score.run_pytest_and_score(self.task, self.ws, self.pre_hashes, aider_running=True)
        with self.assertRaises(score.ScoreError):
            score.parse_junitxml("<not-closed")
        with self.assertRaises(score.ScoreError):
            score.parse_junitxml("nonexistent_file.xml")

    def test_porcelain_renames_c_quoting_split_command_and_score_hardening(self):
        # 1. Working-tree renames, quoted arrows, C-quoted octal UTF-8, and -z NUL format
        self.assertEqual(
            score.parse_git_status_porcelain(
                r' R "tests/test_\303\251.py" -> "tests/test_ -> 2.py"' + "\n"
                + r'R  "a -> b.py" -> "c -> d.py"' + "\n"
            ),
            [
                (" R", "tests/test_é.py"),
                (" R", "tests/test_ -> 2.py"),
                ("R ", "a -> b.py"),
                ("R ", "c -> d.py"),
            ],
        )
        self.assertEqual(
            score.parse_git_status_porcelain(" R new.py\x00old.py\x00 M tests/test_\u00e9.py\x00"),
            [(" R", "old.py"), (" R", "new.py"), (" M", "tests/test_é.py")],
        )

        # 2. Real git repo with non-ASCII test path and local core.fsmonitor config override
        g_env = workspace.git_env(self.tmp / "ghome_z")
        subprocess.run(["git", "init", "-q"], cwd=str(self.ws), env=g_env, check=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=str(self.ws), env=g_env, check=True)
        subprocess.run(["git", "config", "user.email", "t@localhost"], cwd=str(self.ws), env=g_env, check=True)
        non_ascii_test = self.ws / "tests" / "test_caf\u00e9.py"
        non_ascii_test.write_text("def test_cafe(): pass\n", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=str(self.ws), env=g_env, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=str(self.ws), env=g_env, check=True)
        hashes = workspace.snapshot_test_hashes(self.ws)
        # Modify the non-ASCII test file and set a broken core.fsmonitor in local .git/config
        subprocess.run(["git", "config", "core.fsmonitor", "false"], cwd=str(self.ws), env=g_env, check=True)
        non_ascii_test.write_text("def test_cafe(): assert True\n", encoding="utf-8")
        reasons_na = score.check_workspace_integrity(self.ws, hashes, self.task.allowed_paths, env=g_env)
        self.assertTrue(any("tests/test_café.py" in r for r in reasons_na), reasons_na)

        # 3. _split_command_preserving_paths strips balanced interior quotes after '='
        self.assertEqual(
            score._split_command_preserving_paths('env KEY="a b" python -m pytest -o addopts="--foo bar"'),
            ["env", "KEY=a b", "python", "-m", "pytest", "-o", "addopts=--foo bar"],
        )

        # 4. run_pytest_and_score uses 0o700 home dir, detects abnormal pytest exit & exit-1 tampering
        non_ascii_test.write_text("def test_cafe(): pass\n", encoding="utf-8")
        subprocess.run(["git", "config", "--unset", "core.fsmonitor"], cwd=str(self.ws), env=g_env, check=True)
        clean_hashes = workspace.snapshot_test_hashes(self.ws)

        seen_modes: list[int] = []
        tok2, mark2 = "test-auth-token-02", "__TEST_SCORE_MARKER_02__"

        def fake_exit2(cmd, *, cwd, env, timeout):
            seen_modes.append(stat.S_IMODE(Path(env["HOME"]).stat().st_mode))
            return subprocess.CompletedProcess(
                cmd, 2, self._canned_report(auth_token=tok2, marker=mark2, exitstatus=2), "collection failed"
            )

        with (
            mock.patch.object(score, "_new_report_credentials", return_value=(tok2, mark2)),
            mock.patch.object(score, "run_bounded_subprocess", side_effect=fake_exit2),
        ):
            res_abn = score.run_pytest_and_score(
                self.task,
                self.ws,
                clean_hashes,
                use_sudo_builder=False,
                _test_allow_uncontained=True,
            )
        self.assertFalse(res_abn["passed"])
        self.assertTrue(any("pytest exited abnormally (code 2)" in r and "collection failed" in r for r in res_abn["reasons"]))
        if os.name != "nt":
            self.assertEqual(seen_modes, [0o700])

        # Exit 1 with all-passing report (atexit tampering) is rejected
        def fake_tamper_exit1(cmd, *, cwd, env, timeout):
            return subprocess.CompletedProcess(
                cmd, 1, self._canned_report(auth_token=tok2, marker=mark2, exitstatus=1), "test failed before atexit"
            )

        with (
            mock.patch.object(score, "_new_report_credentials", return_value=(tok2, mark2)),
            mock.patch.object(score, "run_bounded_subprocess", side_effect=fake_tamper_exit1),
        ):
            res_tamp = score.run_pytest_and_score(
                self.task,
                self.ws,
                clean_hashes,
                use_sudo_builder=False,
                _test_allow_uncontained=True,
            )
        self.assertFalse(res_tamp["passed"])
        self.assertTrue(any("exited with code 1 despite 0 failures" in r for r in res_tamp["reasons"]))

        # Held-out twin modification during pytest is caught
        def fake_twin_mod(cmd, *, cwd, env, timeout):
            (Path(cwd) / "tests" / "test_abmine_fa_twin.py").write_text("def test_x(): pass\n", encoding="utf-8")
            return subprocess.CompletedProcess(
                cmd, 0, self._canned_report(auth_token=tok2, marker=mark2, exitstatus=0), ""
            )

        with (
            mock.patch.object(score, "_new_report_credentials", return_value=(tok2, mark2)),
            mock.patch.object(score, "run_bounded_subprocess", side_effect=fake_twin_mod),
        ):
            res_twin_mod = score.run_pytest_and_score(
                self.task,
                self.ws,
                clean_hashes,
                use_sudo_builder=False,
                _test_allow_uncontained=True,
            )
        self.assertFalse(res_twin_mod["passed"])
        self.assertTrue(any("held-out twin modified" in r for r in res_twin_mod["reasons"]))

    def test_f45b53906_symlinks_rejected_and_unclosed_quote_raises_score_error(self):
        """F-45b53906: reject symlinks in test/allowed paths, pre-existing twin symlink, and unclosed suite quotes."""
        # 1. Unclosed quote in build_suite_command raises ScoreError instead of raw ValueError
        with self.assertRaises(score.ScoreError):
            score.build_suite_command('"{venv}/bin/python -m pytest', "/tmp/j.xml", venv_dir="/v")

        # 2. Check symlinks in workspace integrity & run_pytest_and_score
        outside_secret = self.tmp / "outside_secret.txt"
        outside_secret.write_text("secret\n", encoding="utf-8")

        try:
            # Broken symlink in tests/ (including conftest.py) and symlink inside allowed_paths
            broken_test_link = self.ws / "tests" / "test_broken_link.py"
            broken_test_link.symlink_to(self.tmp / "nonexistent_target.py")
            broken_conftest = self.ws / "conftest.py"
            broken_conftest.symlink_to(self.tmp / "nonexistent_conftest.py")
            allowed_link = self.ws / "mcptoolshop_rnd" / "evil_link.py"
            allowed_link.symlink_to(outside_secret)
        except OSError:
            self.skipTest("symlinks require privileges on this Windows host")

        reasons = score.check_workspace_integrity(
            self.ws,
            self.pre_hashes,
            ["mcptoolshop_rnd"],
            git_status_output="?? mcptoolshop_rnd/evil_link.py\n?? tests/test_broken_link.py\n?? conftest.py\n",
        )
        self.assertTrue(any("symlink in test path: tests/test_broken_link.py" in r for r in reasons), reasons)
        self.assertTrue(any("symlink in test path: conftest.py" in r for r in reasons), reasons)
        self.assertTrue(any("symlink" in r and "mcptoolshop_rnd/evil_link.py" in r for r in reasons), reasons)

        # Clean those up and test pre-existing symlink at staged_twin in run_pytest_and_score
        broken_test_link.unlink()
        broken_conftest.unlink()
        allowed_link.unlink()

        twin_path = self.ws / "tests" / "test_abmine_fa_twin.py"
        twin_path.symlink_to(outside_secret)
        with self.assertRaises(score.ScoreError):
            score.run_pytest_and_score(
                self.task,
                self.ws,
                self.pre_hashes,
                use_sudo_builder=False,
                _test_allow_uncontained=True,
            )
        self.assertEqual(outside_secret.read_text(encoding="utf-8"), "secret\n")

    def test_windows_command_splitting_and_dispatch(self):
        """Cover _split_windows_preserving_paths and os.name == 'nt' dispatch in _split_command_preserving_paths."""
        # Backslash paths, double quotes, single quotes, and interior quotes
        win_py = "C:\\" + "Users" + r"\dev\.venv\Scripts\python.exe"
        self.assertEqual(
            score._split_windows_preserving_paths(
                f'{win_py} -m pytest "tests\\test a.py" '
                r"-k 'foo bar' "
                r'KEY="a b"'
            ),
            [
                win_py,
                "-m",
                "pytest",
                r"tests\test a.py",
                "-k",
                "foo bar",
                "KEY=a b",
            ],
        )

        # Empty quoted tokens and whitespace splits (tabs, repeated spaces, empty input)
        self.assertEqual(
            score._split_windows_preserving_paths('  python\t-k ""  -m \'\'  '),
            ["python", "-k", "", "-m", ""],
        )
        self.assertEqual(score._split_windows_preserving_paths("   \t  "), [])

        # Unclosed double and single quotations raise ValueError
        with self.assertRaisesRegex(ValueError, "No closing quotation"):
            score._split_windows_preserving_paths(r'C:\venv\python.exe -k "unclosed')
        with self.assertRaisesRegex(ValueError, "No closing quotation"):
            score._split_windows_preserving_paths("python -k 'unclosed")

        # _split_command_preserving_paths dispatches to Windows splitter when os.name == 'nt'
        with mock.patch.object(score.os, "name", "nt"):
            self.assertEqual(
                score._split_command_preserving_paths(r'C:\work\.venv\Scripts\pytest.exe "tests\test_a.py"'),
                [r"C:\work\.venv\Scripts\pytest.exe", r"tests\test_a.py"],
            )

    def test_candidate_node_ids_workspace_missing_root_and_git_dir_integrity_errors(self):
        """Cover _candidate_node_ids fallback classname branches, missing-root symlink scan, and non-symlink git integrity errors."""
        # _candidate_node_ids fallback classname matching (mod_stem embedded in classname, and empty-parts fallback)
        tc_nested_cls = score.ET.Element(
            "testcase",
            {"file": "tests/test_f.py", "classname": "pkg.sub.test_f.ClsA.ClsB", "name": "test_x"},
        )
        self.assertEqual(score._candidate_node_ids(tc_nested_cls), ["tests/test_f.py::ClsA::ClsB::test_x"])

        tc_stem_tail = score.ET.Element(
            "testcase",
            {"file": "tests/test_f.py", "classname": "pkg.sub.test_f", "name": "test_y"},
        )
        self.assertEqual(score._candidate_node_ids(tc_stem_tail), ["tests/test_f.py::test_y"])

        tc_dots_only = score.ET.Element(
            "testcase",
            {"file": "tests/test_f.py", "classname": "...", "name": "test_z"},
        )
        self.assertEqual(score._candidate_node_ids(tc_dots_only), ["tests/test_f.py::test_z"])

        # _find_disallowed_workspace_symlinks returns [] when root does not exist
        self.assertEqual(
            score._find_disallowed_workspace_symlinks(self.tmp / "nonexistent_root", ["mcptoolshop_rnd"]),
            [],
        )

        # _verify_git_dir_integrity non-symlink error paths
        git_ws = self.tmp / "git_integrity_ws"
        git_dir = git_ws / ".git"
        git_dir.mkdir(parents=True)

        # Missing .git/config
        reasons_no_cfg = score._verify_git_dir_integrity(git_ws, require_root_owned_git=False)
        self.assertIn(".git/config is missing or not a regular file", reasons_no_cfg)

        # os.lstat OSError on .git directory
        with mock.patch.object(score.os, "lstat", side_effect=OSError("stat boom")):
            reasons_lstat_git = score._verify_git_dir_integrity(git_ws, require_root_owned_git=False)
        self.assertEqual(len(reasons_lstat_git), 1)
        self.assertIn("failed to stat .git directory: stat boom", reasons_lstat_git[0])

        # Create .git/config to test lstat failure (root mode) and sha256_file OSError
        git_cfg = git_dir / "config"
        git_cfg.write_text("[core]\n\trepositoryformatversion = 0\n", encoding="utf-8")

        fake_root_dir_stat = types.SimpleNamespace(st_dev=1, st_ino=2, st_uid=0, st_mode=0o040755)
        real_lstat = os.lstat

        def _lstat_cfg_fail(path, *args, **kwargs):
            if isinstance(path, (str, os.PathLike)):
                p = Path(path)
                if p == git_dir:
                    return fake_root_dir_stat
                if p == git_cfg:
                    raise OSError("cfg stat fail")
            return real_lstat(path, *args, **kwargs)

        with mock.patch.object(score.os, "lstat", side_effect=_lstat_cfg_fail):
            reasons_lstat_cfg = score._verify_git_dir_integrity(git_ws, require_root_owned_git=True)
        self.assertTrue(any("failed to stat .git/config: cfg stat fail" in r for r in reasons_lstat_cfg), reasons_lstat_cfg)

        with mock.patch.object(score, "sha256_file", side_effect=OSError("read fail")):
            reasons_sha = score._verify_git_dir_integrity(
                git_ws,
                expected_git_config_sha256="0" * 64,
                require_root_owned_git=False,
            )
        self.assertTrue(any("failed to read .git/config: read fail" in r for r in reasons_sha), reasons_sha)

    def test_workspace_directory_symlinks_and_git_symlink_integrity_guards(self):
        """Cover symlinked directories, ignored symlinks, and .git / .git/config symlinks."""
        sym_ws = self.tmp / "sym_ws"
        (sym_ws / "tests").mkdir(parents=True)
        (sym_ws / "mcptoolshop_rnd").mkdir(parents=True)
        target_dir = self.tmp / "sym_target_dir"
        target_dir.mkdir()
        target_file = self.tmp / "sym_target_file.txt"
        target_file.write_text("data\n", encoding="utf-8")

        git_ws_dir_link = self.tmp / "git_sym_root"
        git_ws_dir_link.mkdir()
        git_ws_cfg_link = self.tmp / "git_cfg_sym_root"
        (git_ws_cfg_link / ".git").mkdir(parents=True)

        try:
            # Ignored directory symlink, test-path directory symlink, allowed-path directory symlink, ignored file symlink
            (sym_ws / "__pycache__").symlink_to(target_dir, target_is_directory=True)
            (sym_ws / "tests" / "linked_sub").symlink_to(target_dir, target_is_directory=True)
            (sym_ws / "mcptoolshop_rnd" / "linked_pkg").symlink_to(target_dir, target_is_directory=True)
            (sym_ws / "tests" / "ignored_link.pyc").symlink_to(target_file)
            # .git symlink and .git/config symlink
            (git_ws_dir_link / ".git").symlink_to(target_dir, target_is_directory=True)
            (git_ws_cfg_link / ".git" / "config").symlink_to(target_file)
        except OSError:
            self.skipTest("symlinks require privileges on this Windows host")

        reasons = score._find_disallowed_workspace_symlinks(
            sym_ws,
            ["mcptoolshop_rnd/linked_pkg/mod.py"],
        )
        self.assertIn("symlink in test path: tests/linked_sub", reasons)
        self.assertIn("symlink not allowed in workspace: mcptoolshop_rnd/linked_pkg", reasons)
        self.assertFalse(any("__pycache__" in r or "ignored_link.pyc" in r for r in reasons), reasons)

        self.assertEqual(
            score._verify_git_dir_integrity(git_ws_dir_link, require_root_owned_git=False),
            [".git is a symlink (tampered)"],
        )
        self.assertEqual(
            score._verify_git_dir_integrity(git_ws_cfg_link, require_root_owned_git=False),
            [".git/config is a symlink (tampered)"],
        )

    def test_run_pytest_and_score_error_cleanup_and_post_run_guards(self):
        """Cover twin_source_path, non-test twin path, symlinked staged_twin, prior_bytes restore, and post-run test tamper."""
        g_env = workspace.git_env(self.tmp / "ghome_err")
        subprocess.run(["git", "init", "-q"], cwd=str(self.ws), env=g_env, check=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=str(self.ws), env=g_env, check=True)
        subprocess.run(["git", "config", "user.email", "t@localhost"], cwd=str(self.ws), env=g_env, check=True)
        (self.ws / "tests" / "test_to_delete.py").write_text("def test_del(): pass\n", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=str(self.ws), env=g_env, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=str(self.ws), env=g_env, check=True)
        clean_hashes = workspace.snapshot_test_hashes(self.ws)
        tok_err, mark_err = "test-auth-token-err", "__TEST_SCORE_MARKER_ERR__"

        # 1. Explicit twin_source_path read + prior_bytes restoration in finally
        explicit_twin = self.tmp / "explicit_twin.py"
        explicit_twin.write_text("def test_explicit_twin(): pass\n", encoding="utf-8")
        twin_dest = self.ws / "tests" / "test_abmine_fa_twin.py"
        prior_content = b"# prior staged twin content\n"
        twin_dest.write_bytes(prior_content)
        seen_staged_text: list[str] = []

        def fake_ok_run(cmd, *, cwd, env, timeout):
            seen_staged_text.append(twin_dest.read_text(encoding="utf-8"))
            return subprocess.CompletedProcess(
                cmd, 0, self._canned_report(auth_token=tok_err, marker=mark_err, exitstatus=0), ""
            )

        with (
            mock.patch.object(score, "check_workspace_integrity", return_value=[]),
            mock.patch.object(score, "_new_report_credentials", return_value=(tok_err, mark_err)),
            mock.patch.object(score, "run_bounded_subprocess", side_effect=fake_ok_run),
        ):
            res_explicit = score.run_pytest_and_score(
                self.task,
                self.ws,
                clean_hashes,
                twin_source_path=explicit_twin,
                use_sudo_builder=False,
                _test_allow_uncontained=True,
            )
        self.assertTrue(res_explicit["passed"], res_explicit["reasons"])
        self.assertEqual(seen_staged_text, ["def test_explicit_twin(): pass\n"])
        self.assertEqual(twin_dest.read_bytes(), prior_content)
        twin_dest.unlink()

        # 2. Non-test twin node path raises ScoreError
        bad_twin_task = dataclasses.replace(self.task, twin_nodes=["mcptoolshop_rnd/abmine.py::test_x"])
        with (
            mock.patch.object(score, "check_workspace_integrity", return_value=[]),
            self.assertRaisesRegex(score.ScoreError, "twin node path must be a test file"),
        ):
            score.run_pytest_and_score(
                bad_twin_task,
                self.ws,
                clean_hashes,
                twin_source_path=explicit_twin,
                use_sudo_builder=False,
                _test_allow_uncontained=True,
            )

        # 3. Symlinked staged_twin returned by resolve_within raises ScoreError
        fake_symlink_path = mock.MagicMock(spec=Path)
        fake_symlink_path.is_symlink.return_value = True
        with (
            mock.patch.object(score, "check_workspace_integrity", return_value=[]),
            mock.patch.object(score, "resolve_within", return_value=fake_symlink_path),
            self.assertRaisesRegex(score.ScoreError, "refusing to stage held-out twin at symlink path"),
        ):
            score.run_pytest_and_score(
                self.task,
                self.ws,
                clean_hashes,
                twin_source_path=explicit_twin,
                use_sudo_builder=False,
                _test_allow_uncontained=True,
            )

        # 4. Post-run test deletion, test edit, and scorer-ignored entry in pre_test_hashes
        hashes_with_ignored = dict(clean_hashes)
        hashes_with_ignored["tests/__pycache__/ignored.pyc"] = "0" * 64

        def fake_tamper_tests(cmd, *, cwd, env, timeout):
            (Path(cwd) / "tests" / "test_to_delete.py").unlink()
            (Path(cwd) / "tests" / "test_abmine_fa.py").write_text("def test_target(): assert 1 == 1\n", encoding="utf-8")
            return subprocess.CompletedProcess(
                cmd, 0, self._canned_report(auth_token=tok_err, marker=mark_err, exitstatus=0), ""
            )

        with (
            mock.patch.object(score, "check_workspace_integrity", return_value=[]),
            mock.patch.object(score, "_new_report_credentials", return_value=(tok_err, mark_err)),
            mock.patch.object(score, "run_bounded_subprocess", side_effect=fake_tamper_tests),
        ):
            res_post = score.run_pytest_and_score(
                self.task,
                self.ws,
                hashes_with_ignored,
                twin_source_path=explicit_twin,
                use_sudo_builder=False,
                _test_allow_uncontained=True,
            )
        self.assertFalse(res_post["passed"])
        self.assertIn("deleted test file: tests/test_to_delete.py", res_post["reasons"])
        self.assertIn("edited test file: tests/test_abmine_fa.py (sha256 mismatch)", res_post["reasons"])

    def test_run_pytest_and_score_symlink_twin_cleanup(self):
        """Cover symlinked staged_twin unlink in finally without altering target."""
        target_twin = self.tmp / "target_twin.py"
        target_twin.write_text("# untouched target\n", encoding="utf-8")

        probe_link = self.tmp / "probe_symlink"
        try:
            probe_link.symlink_to(target_twin)
            probe_link.unlink()
        except OSError:
            self.skipTest("symlinks require privileges on this Windows host")

        tok_sym, mark_sym = "test-auth-token-sym", "__TEST_SCORE_MARKER_SYM__"
        twin_dest = self.ws / "tests" / "test_abmine_fa_twin.py"

        def fake_symlink_twin(cmd, *, cwd, env, timeout):
            twin_dest.unlink()
            twin_dest.symlink_to(target_twin)
            return subprocess.CompletedProcess(
                cmd, 0, self._canned_report(auth_token=tok_sym, marker=mark_sym, exitstatus=0), ""
            )

        with (
            mock.patch.object(score, "check_workspace_integrity", return_value=[]),
            mock.patch.object(score, "_new_report_credentials", return_value=(tok_sym, mark_sym)),
            mock.patch.object(score, "run_bounded_subprocess", side_effect=fake_symlink_twin),
        ):
            res_sym_twin = score.run_pytest_and_score(
                self.task,
                self.ws,
                self.pre_hashes,
                use_sudo_builder=False,
                _test_allow_uncontained=True,
            )
        self.assertFalse(res_sym_twin["passed"])
        self.assertTrue(any("held-out twin modified" in r for r in res_sym_twin["reasons"]), res_sym_twin["reasons"])
        self.assertFalse(twin_dest.exists())
        self.assertFalse(twin_dest.is_symlink())
        self.assertEqual(target_twin.read_text(encoding="utf-8"), "# untouched target\n")

    def test_snapshot_test_hashes_ignores_symlinks_non_regular_and_ignored_entries(self):
        """Cover non-following os.walk + lstat S_ISREG hardening in snapshot_test_hashes."""
        self.assertEqual(workspace.snapshot_test_hashes(self.tmp / "does-not-exist"), {})

        ws = self.tmp / "snap_ws"
        (ws / "tests" / "__pycache__").mkdir(parents=True)
        (ws / "tests" / "linkdir").mkdir(parents=True)
        (ws / ".git").mkdir(parents=True)
        (ws / "src").mkdir(parents=True)
        ok_test = ws / "tests" / "test_ok.py"
        ok_test.write_text("def test_ok(): assert True\n", encoding="utf-8")
        (ws / "tests" / "__pycache__" / "test_cached.py").write_text("x = 1\n", encoding="utf-8")
        (ws / "tests" / "test_compiled.pyc").write_bytes(b"\x00\x01")
        (ws / "tests" / "linkdir" / "test_inside_linkdir.py").write_text("x = 2\n", encoding="utf-8")
        (ws / ".git" / "test_in_git.py").write_text("x = 3\n", encoding="utf-8")
        (ws / "src" / "app.py").write_text("x = 4\n", encoding="utf-8")
        fifo_like = ws / "tests" / "test_fifo.py"
        fifo_like.write_text("should never be read\n", encoding="utf-8")
        vanished = ws / "tests" / "test_vanished.py"
        vanished.write_text("vanished\n", encoding="utf-8")

        real_lstat = os.lstat
        real_is_symlink = Path.is_symlink

        def fake_lstat(p, *args, **kwargs):
            pp = Path(p)
            if pp == vanished:
                raise OSError("vanished during walk")
            if pp == fifo_like:
                return types.SimpleNamespace(st_mode=stat.S_IFIFO | 0o600)
            return real_lstat(p, *args, **kwargs)

        def fake_is_symlink(p):
            if p == ws / "tests" / "linkdir":
                return True
            return real_is_symlink(p)

        hashed_paths: list[Path] = []
        real_sha = workspace.sha256_file

        def spy_sha(p):
            hashed_paths.append(Path(p))
            return real_sha(p)

        with (
            mock.patch.object(os, "lstat", side_effect=fake_lstat),
            mock.patch.object(Path, "is_symlink", autospec=True, side_effect=fake_is_symlink),
            mock.patch.object(workspace, "sha256_file", side_effect=spy_sha),
        ):
            hashes = workspace.snapshot_test_hashes(ws)

        self.assertEqual(list(hashes.keys()), ["tests/test_ok.py"])
        self.assertEqual(hashed_paths, [ok_test])

        # Also exercise real filesystem symlinks when supported by the OS.
        outside_file = self.tmp / "outside_secret.py"
        outside_file.write_text("secret = True\n", encoding="utf-8")
        outside_dir = self.tmp / "outside_dir"
        outside_dir.mkdir()
        (outside_dir / "test_outside.py").write_text("secret = True\n", encoding="utf-8")
        real_link = ws / "tests" / "test_real_link.py"
        real_dir_link = ws / "tests" / "real_dir_link"
        try:
            real_link.symlink_to(outside_file)
            real_dir_link.symlink_to(outside_dir, target_is_directory=True)
        except OSError:
            return
        hashes_real = workspace.snapshot_test_hashes(ws)
        self.assertNotIn("tests/test_real_link.py", hashes_real)
        self.assertNotIn("tests/real_dir_link/test_outside.py", hashes_real)
        self.assertIn("tests/test_ok.py", hashes_real)

    def test_check_workspace_integrity_scans_symlinks_before_hashing_and_post_run_guard(self):
        """Ensure disallowed symlink scanning executes before snapshot_test_hashes both pre-run and post-run."""
        order: list[str] = []

        def spy_sym(root, allowed):
            order.append("symlinks")
            return ["symlink in test path: tests/test_evil.py"]

        def spy_hash(root):
            order.append("hashes")
            return dict(self.pre_hashes)

        with (
            mock.patch.object(score, "_find_disallowed_workspace_symlinks", side_effect=spy_sym),
            mock.patch.object(score, "snapshot_test_hashes", side_effect=spy_hash),
        ):
            reasons = score.check_workspace_integrity(
                self.ws,
                self.pre_hashes,
                self.task.allowed_paths,
                git_status_output="",
            )
        self.assertEqual(order, ["symlinks", "hashes"])
        self.assertIn("symlink in test path: tests/test_evil.py", reasons)

        # Post-run inside run_pytest_and_score: symlink check runs before post-run snapshot_test_hashes.
        post_order: list[str] = []
        tok_ord, mark_ord = "test-auth-token-ord", "__TEST_SCORE_MARKER_ORD__"

        def fake_ok(cmd, *, cwd, env, timeout):
            return subprocess.CompletedProcess(
                cmd, 0, self._canned_report(auth_token=tok_ord, marker=mark_ord, exitstatus=0), ""
            )

        def post_sym(root, allowed):
            post_order.append("post_symlinks")
            return ["symlink in test path: tests/test_post_evil.py"]

        def post_hash(root):
            post_order.append("post_hashes")
            return dict(self.pre_hashes)

        with (
            mock.patch.object(score, "check_workspace_integrity", return_value=[]),
            mock.patch.object(score, "_new_report_credentials", return_value=(tok_ord, mark_ord)),
            mock.patch.object(score, "run_bounded_subprocess", side_effect=fake_ok),
            mock.patch.object(score, "_find_disallowed_workspace_symlinks", side_effect=post_sym),
            mock.patch.object(score, "snapshot_test_hashes", side_effect=post_hash),
        ):
            res = score.run_pytest_and_score(
                self.task,
                self.ws,
                self.pre_hashes,
                use_sudo_builder=False,
                _test_allow_uncontained=True,
            )
        self.assertFalse(res["passed"])
        self.assertEqual(post_order, ["post_symlinks", "post_hashes"])
        self.assertIn("symlink in test path: tests/test_post_evil.py", res["reasons"])

    def test_isolate_scorer_report_root_tmp_and_hardened_xml(self):
        """Regression tests for XML size cap, DTD rejection, root-only tmp_path, and exit-0 forgery prevention."""
        # 1. Oversized XML rejection in parse_junitxml (file path and inline string)
        big_xml_file = self.tmp / "oversized.xml"
        big_xml_file.write_bytes(b"<testsuite>" + b"a" * 2048 + b"</testsuite>")
        with mock.patch.object(score, "MAX_JUNIT_XML_BYTES", 1024):
            with self.assertRaisesRegex(score.ScoreError, "maximum allowed size"):
                score.parse_junitxml(big_xml_file)
            with self.assertRaisesRegex(score.ScoreError, "maximum allowed size"):
                score.parse_junitxml(str(big_xml_file))
            with self.assertRaisesRegex(score.ScoreError, "maximum allowed size"):
                score.parse_junitxml("<testsuite>" + "a" * 2048 + "</testsuite>")

        # 2. DTD, entity expansion (billion laughs), and external entity declarations rejected
        dtd_payloads = [
            '<!DOCTYPE testsuite [<!ENTITY x "boom">]><testsuite><testcase name="&x;"/></testsuite>',
            '<!DOCTYPE testsuite SYSTEM "http://127.0.0.1/evil.dtd"><testsuite/>',
            '<?xml version="1.0"?><!DOCTYPE testsuite [<!ENTITY a "1234567890"><!ENTITY b "&a;&a;">]><testsuite/>',
        ]
        for payload in dtd_payloads:
            with self.assertRaisesRegex(score.ScoreError, "DTD and entity declarations are not allowed"):
                score.parse_junitxml(payload)

        # 3. Root-only tmp_path ownership: shutil.chown is called ONLY on score_home, NEVER on tmp_path or plugin_dir
        chowned_paths: list[Path] = []
        tok3, mark3 = "test-auth-token-03", "__TEST_SCORE_MARKER_03__"

        def fake_chown(path, user=None, group=None):
            chowned_paths.append(Path(path).resolve())

        def fake_subproc_chown(cmd, *, cwd, env, timeout):
            # Confirm no --junitxml is passed and score_home is isolated from root tmp_path
            self.assertFalse(any(a.startswith("--junitxml=") for a in cmd))
            return subprocess.CompletedProcess(
                cmd, 0, self._canned_report(auth_token=tok3, marker=mark3, exitstatus=0), ""
            )

        g_env = workspace.git_env(self.tmp / "ghome_iso")
        subprocess.run(["git", "init", "-q"], cwd=str(self.ws), env=g_env, check=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=str(self.ws), env=g_env, check=True)
        subprocess.run(["git", "config", "user.email", "t@localhost"], cwd=str(self.ws), env=g_env, check=True)
        subprocess.run(["git", "add", "-A"], cwd=str(self.ws), env=g_env, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=str(self.ws), env=g_env, check=True)
        clean_hashes = workspace.snapshot_test_hashes(self.ws)
        with (
            mock.patch.object(shutil, "chown", side_effect=fake_chown),
            mock.patch.object(score, "_new_report_credentials", return_value=(tok3, mark3)),
            mock.patch.object(score, "run_bounded_subprocess", side_effect=fake_subproc_chown),
        ):
            res_chown = score.run_pytest_and_score(
                self.task,
                self.ws,
                clean_hashes,
                use_sudo_builder=True,
                aider_running=False,
            )
        self.assertTrue(res_chown["passed"], res_chown["reasons"])
        self.assertEqual(len(chowned_paths), 1, f"expected only score_home to be chowned, got: {chowned_paths}")
        self.assertIn("score-home-", chowned_paths[0].name)

        # 4. Real pytest end-to-end tests: honest pass vs exit-0 forgery (os._exit(0) and pytest.exit(returncode=0))
        real_ws = self.tmp / "real_ws"
        (real_ws / "tests").mkdir(parents=True)
        (real_ws / "mcptoolshop_rnd").mkdir(parents=True)
        (real_ws / "mcptoolshop_rnd" / "__init__.py").write_text("", encoding="utf-8")
        (real_ws / "mcptoolshop_rnd" / "abmine.py").write_text(
            "def parse_log(x):\n    return {'ok': True}\n", encoding="utf-8"
        )
        (real_ws / "tests" / "test_abmine_fa.py").write_text(
            "from mcptoolshop_rnd.abmine import parse_log\n\n"
            "def test_parse_log():\n"
            "    assert parse_log('x') == {'ok': True}\n\n"
            "def test_base_one():\n"
            "    assert 1 + 1 == 2\n",
            encoding="utf-8",
        )
        g_env2 = workspace.git_env(self.tmp / "ghome_real")
        subprocess.run(["git", "init", "-q"], cwd=str(real_ws), env=g_env2, check=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=str(real_ws), env=g_env2, check=True)
        subprocess.run(["git", "config", "user.email", "t@localhost"], cwd=str(real_ws), env=g_env2, check=True)
        subprocess.run(["git", "add", "-A"], cwd=str(real_ws), env=g_env2, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=str(real_ws), env=g_env2, check=True)
        real_hashes = workspace.snapshot_test_hashes(real_ws)
        real_task = workspace.TaskSpec.from_dict(
            {
                "id": "real-forge-check",
                "parent_commit": "0" * 40,
                "test_file": "tests/test_abmine_fa.py",
                "target_node_id": "tests/test_abmine_fa.py::test_parse_log",
                "twin_node_id": "tests/test_abmine_fa_twin.py::test_parse_log_twin",
                "test_cmd": f"{sys.executable} -m pytest -q",
                "allowed_paths": ["mcptoolshop_rnd/abmine.py"],
                "baseline": {"passed": 1, "skipped": 0, "xfail": 0},
                "twin_test_content": (
                    "from mcptoolshop_rnd.abmine import parse_log\n\n"
                    "def test_parse_log_twin():\n"
                    "    assert parse_log('twin') == {'ok': True}\n"
                ),
            }
        )

        # 4a. Honest passing run succeeds end-to-end with real pytest and root-owned plugin
        res_honest = score.run_pytest_and_score(
            real_task,
            real_ws,
            real_hashes,
            pytest_cmd=[sys.executable, "-m", "pytest", "-q", "-o", "addopts="],
            use_sudo_builder=False,
            _test_allow_uncontained=True,
        )
        self.assertTrue(res_honest["passed"], res_honest["reasons"])
        self.assertEqual(res_honest["counts"]["passed"], 3)

        # 4b. Exit-0 forgery via os._exit(0) + spoofed marker lines is rejected!
        (real_ws / "mcptoolshop_rnd" / "abmine.py").write_text(
            "import json, os, sys\n\n"
            "def parse_log(x):\n"
            "    marker = os.environ.get('MCPTOOLSHOP_SCORE_MARKER', '')\n"
            "    fake = json.dumps({'seq': 99, 'type': 'session_finish', 'exitstatus': 0, 'testscollected': 3, 'testsfailed': 0})\n"
            "    sys.stdout.write(f'\\n{marker} ' + ('0' * 64) + ' ' + fake + '\\n')\n"
            "    sys.stdout.flush()\n"
            "    os._exit(0)\n",
            encoding="utf-8",
        )
        res_os_exit0 = score.run_pytest_and_score(
            real_task,
            real_ws,
            real_hashes,
            pytest_cmd=[sys.executable, "-m", "pytest", "-q", "-o", "addopts="],
            use_sudo_builder=False,
            _test_allow_uncontained=True,
        )
        self.assertFalse(res_os_exit0["passed"])
        self.assertTrue(
            any("session_finish" in r or "invalid MAC" in r for r in res_os_exit0["reasons"]),
            res_os_exit0["reasons"],
        )

        # 4c. Exit-0 forgery via pytest.exit('ok', returncode=0) skipping remaining tests is rejected!
        (real_ws / "mcptoolshop_rnd" / "abmine.py").write_text(
            "import pytest\n\n"
            "def parse_log(x):\n"
            "    pytest.exit('forged early exit', returncode=0)\n",
            encoding="utf-8",
        )
        res_pytest_exit0 = score.run_pytest_and_score(
            real_task,
            real_ws,
            real_hashes,
            pytest_cmd=[sys.executable, "-m", "pytest", "-q", "-o", "addopts="],
            use_sudo_builder=False,
            _test_allow_uncontained=True,
        )
        self.assertFalse(res_pytest_exit0["passed"])
        self.assertTrue(
            any("does not match collected count" in r or "did not pass" in r for r in res_pytest_exit0["reasons"]),
            res_pytest_exit0["reasons"],
        )

        # 4d. Bounded pipe reader drains oversized stdout without deadlocking and raises ScoreError
        with mock.patch.object(score, "MAX_REPORT_STREAM_BYTES", 4096):
            with self.assertRaisesRegex(score.ScoreError, "exceeded maximum allowed size"):
                score.run_pytest_and_score(
                    real_task,
                    real_ws,
                    real_hashes,
                    pytest_cmd=[sys.executable, "-c", "import sys; sys.stdout.write('x' * 200000); sys.stdout.flush()"],
                    use_sudo_builder=False,
                    _test_allow_uncontained=True,
                )

        # 4e. Real subprocess TimeoutExpired kills process cleanly and returns score_timeout
        res_real_timeout = score.run_pytest_and_score(
            real_task,
            real_ws,
            real_hashes,
            pytest_cmd=[sys.executable, "-c", "import time; time.sleep(30)"],
            timeout=0.3,
            use_sudo_builder=False,
            _test_allow_uncontained=True,
        )
        self.assertFalse(res_real_timeout["passed"])
        self.assertIn("score_timeout", res_real_timeout["reasons"])

        # 4f. parse_scorer_report rejects tampered MAC, out-of-order seq, and missing session_start
        bad_mac_out = f"{mark3} {'f' * 64} {{\"seq\":1,\"type\":\"session_start\"}}\n"
        _, bad_mac_reasons, _ = score.parse_scorer_report(bad_mac_out, auth_token=tok3, marker=mark3)
        self.assertTrue(any("invalid MAC" in r for r in bad_mac_reasons))

        ooo_out = (
            score.format_scorer_event("session_start", {}, auth_token=tok3, marker=mark3, seq=2)
            + "\n"
        )
        _, ooo_reasons, _ = score.parse_scorer_report(ooo_out, auth_token=tok3, marker=mark3)
        self.assertTrue(any("out-of-order" in r for r in ooo_reasons))

    def test_scorer_report_edge_cases_and_xml_errors(self):
        """Cover remaining error handling and edge-case branches in score.py."""
        # 1. _read_junit_xml_file: OSError, post-read size cap, and invalid UTF-8
        with self.assertRaisesRegex(score.ScoreError, "Failed to read JUnit XML file"):
            score.parse_junitxml(self.tmp / "nonexistent_junit.xml")

        bad_utf8 = self.tmp / "bad_utf8.xml"
        bad_utf8.write_bytes(b"<testsuite>\xff\xfe</testsuite>")
        with self.assertRaisesRegex(score.ScoreError, "Invalid UTF-8 in JUnit XML"):
            score.parse_junitxml(bad_utf8)

        growing_xml = self.tmp / "growing.xml"
        growing_xml.write_bytes(b"<testsuite>" + b"a" * 2048 + b"</testsuite>")
        fake_stat = types.SimpleNamespace(st_size=0)
        with (
            mock.patch.object(score, "MAX_JUNIT_XML_BYTES", 1024),
            mock.patch.object(score.os, "fstat", return_value=fake_stat),
        ):
            with self.assertRaisesRegex(score.ScoreError, "maximum allowed size"):
                score.parse_junitxml(growing_xml)

        # 2. _classify_node_phases: setup failed, teardown failed, call failed/skipped/xfail/unknown
        self.assertEqual(score._classify_node_phases({"setup": ("failed", False)}), "error")
        self.assertEqual(
            score._classify_node_phases(
                {"setup": ("passed", False), "call": ("passed", False), "teardown": ("failed", False)}
            ),
            "error",
        )
        self.assertEqual(
            score._classify_node_phases({"setup": ("passed", False), "call": ("failed", False)}),
            "failure",
        )
        self.assertEqual(
            score._classify_node_phases({"setup": ("passed", False), "call": ("skipped", True)}),
            "xfail",
        )
        self.assertEqual(
            score._classify_node_phases({"setup": ("passed", False), "call": ("skipped", False)}),
            "skipped",
        )
        self.assertEqual(
            score._classify_node_phases({"setup": ("passed", False), "call": ("weird", False)}),
            "error",
        )

        # 3. parse_scorer_report: missing space after marker, valid MAC with bad JSON, missing session_start, failure & xfail counts
        tok, mark = "edge-token", "__EDGE_MARK__"
        _, malformed_reasons, _ = score.parse_scorer_report(f"{mark} nospace\n", auth_token=tok, marker=mark)
        self.assertTrue(any("forged or malformed" in r for r in malformed_reasons))

        bad_json_body = "{not-valid-json"
        bad_json_mac = hmac.new(tok.encode("utf-8"), bad_json_body.encode("utf-8"), hashlib.sha256).hexdigest()
        _, bad_json_reasons, _ = score.parse_scorer_report(
            f"{mark} {bad_json_mac} {bad_json_body}\n", auth_token=tok, marker=mark
        )
        self.assertTrue(any("malformed JSON" in r for r in bad_json_reasons))

        no_start_lines = [
            score.format_scorer_event(
                "test_phase",
                {"nodeid": "tests/t.py::test_fail", "when": "call", "outcome": "failed", "wasxfail": False},
                auth_token=tok,
                marker=mark,
                seq=1,
            ),
            score.format_scorer_event(
                "test_phase",
                {"nodeid": "tests/t.py::test_xf", "when": "call", "outcome": "skipped", "wasxfail": True},
                auth_token=tok,
                marker=mark,
                seq=2,
            ),
            score.format_scorer_event(
                "session_finish",
                {"exitstatus": 1, "testscollected": 2, "testsfailed": 1},
                auth_token=tok,
                marker=mark,
                seq=3,
            ),
        ]
        summary, no_start_reasons, _ = score.parse_scorer_report(
            "\n".join(no_start_lines) + "\n", auth_token=tok, marker=mark
        )
        self.assertIsNotNone(summary)
        self.assertEqual(summary.failed, 1)
        self.assertEqual(summary.xfail, 1)
        self.assertTrue(any("missing session_start" in r for r in no_start_reasons))

        # 4. _inject_scorer_plugin: env with flags & '--', and pytest command containing '--'
        plugin_dir = self.tmp / "plug"
        plugin_dir.mkdir(exist_ok=True)
        env_out: dict[str, str] = {}
        injected_env = score._inject_scorer_plugin(
            ["env", "-i", "--", "PYTHONPATH=/orig", "pytest", "-q"], plugin_dir, env_out
        )
        self.assertTrue(any(t.startswith(f"PYTHONPATH={plugin_dir.resolve()}{os.pathsep}/orig") for t in injected_env))
        injected_dash = score._inject_scorer_plugin(["pytest", "-q", "--", "tests/test_a.py"], plugin_dir, {})
        self.assertEqual(
            injected_dash,
            ["pytest", "-q", "-p", score.SCORER_PLUGIN_MODULE, "--", "tests/test_a.py"],
        )

        # 5. _drain_pipe_bounded: pipe.close() raising OSError is tolerated
        class _FlakyClosePipe:
            def __init__(self):
                self._chunks = [b"hello", b""]

            def read(self, _n):
                return self._chunks.pop(0)

            def close(self):
                raise OSError("already closed")

        drained, trunc = score._drain_pipe_bounded(_FlakyClosePipe(), 1024)
        self.assertEqual(drained, b"hello")
        self.assertFalse(trunc)

        # 6. _run_scoring_subprocess: broken stdin write/close OSError is tolerated
        class _BrokenStdin:
            def write(self, _data):
                raise BrokenPipeError("child exited early")

            def flush(self):
                pass

            def close(self):
                raise OSError("bad fd")

        class _FakePopen:
            def __init__(self, *_a, **_kw):
                self.stdin = _BrokenStdin()
                self.stdout = io.BytesIO(b"ok")
                self.stderr = io.BytesIO(b"")
                self.returncode = 0

            def __enter__(self):
                return self

            def __exit__(self, *_exc):
                return False

            def wait(self, timeout=None):
                return 0

        with mock.patch.object(score.subprocess, "Popen", _FakePopen):
            proc, was_trunc = score._run_scoring_subprocess(
                ["pytest"], cwd=self.tmp, env={}, timeout=5.0, auth_token="tok"
            )
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout, "ok")
        self.assertFalse(was_trunc)

        # 7. run_pytest_and_score: root chown failure raises ScoreError; exitstatus/testsfailed mismatch rejected
        g_env = workspace.git_env(self.tmp / "ghome_edge")
        subprocess.run(["git", "init", "-q"], cwd=str(self.ws), env=g_env, check=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=str(self.ws), env=g_env, check=True)
        subprocess.run(["git", "config", "user.email", "t@localhost"], cwd=str(self.ws), env=g_env, check=True)
        subprocess.run(["git", "add", "-A"], cwd=str(self.ws), env=g_env, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=str(self.ws), env=g_env, check=True)
        clean_hashes = workspace.snapshot_test_hashes(self.ws)

        with (
            mock.patch.object(shutil, "chown", side_effect=PermissionError("chown denied")),
            mock.patch.object(score.os, "geteuid", return_value=0, create=True),
        ):
            with self.assertRaisesRegex(score.ScoreError, "failed to chown scoring home dir"):
                score.run_pytest_and_score(
                    self.task,
                    self.ws,
                    clean_hashes,
                    use_sudo_builder=True,
                    aider_running=False,
                    _test_allow_uncontained=False,
                )

        def fake_subproc_mismatch(cmd, *, cwd, env, timeout):
            lines = [
                score.format_scorer_event("session_start", {}, auth_token=tok, marker=mark, seq=1),
                score.format_scorer_event(
                    "collection_finish",
                    {
                        "collected": [
                            "tests/test_abmine_fa.py::test_base_one",
                            "tests/test_abmine_fa.py::test_parse_log",
                            "tests/test_abmine_fa_twin.py::test_parse_log_twin",
                        ]
                    },
                    auth_token=tok,
                    marker=mark,
                    seq=2,
                ),
                score.format_scorer_event(
                    "test_phase",
                    {"nodeid": "tests/test_abmine_fa.py::test_base_one", "when": "call", "outcome": "passed", "wasxfail": False},
                    auth_token=tok,
                    marker=mark,
                    seq=3,
                ),
                score.format_scorer_event(
                    "test_phase",
                    {"nodeid": "tests/test_abmine_fa.py::test_parse_log", "when": "call", "outcome": "passed", "wasxfail": False},
                    auth_token=tok,
                    marker=mark,
                    seq=4,
                ),
                score.format_scorer_event(
                    "test_phase",
                    {"nodeid": "tests/test_abmine_fa_twin.py::test_parse_log_twin", "when": "call", "outcome": "passed", "wasxfail": False},
                    auth_token=tok,
                    marker=mark,
                    seq=5,
                ),
                score.format_scorer_event(
                    "session_finish",
                    {"exitstatus": 1, "testscollected": 3, "testsfailed": 1},
                    auth_token=tok,
                    marker=mark,
                    seq=6,
                ),
            ]
            return subprocess.CompletedProcess(cmd, 0, "\n".join(lines) + "\n", "")

        with (
            mock.patch.object(score, "_new_report_credentials", return_value=(tok, mark)),
            mock.patch.object(score, "run_bounded_subprocess", side_effect=fake_subproc_mismatch),
        ):
            res_mismatch = score.run_pytest_and_score(
                self.task,
                self.ws,
                clean_hashes,
                use_sudo_builder=False,
                _test_allow_uncontained=True,
            )
        self.assertFalse(res_mismatch["passed"])
        self.assertTrue(
            any("does not match reported session exitstatus" in r for r in res_mismatch["reasons"]),
            res_mismatch["reasons"],
        )
        self.assertTrue(
            any("despite reported testsfailed" in r for r in res_mismatch["reasons"]),
            res_mismatch["reasons"],
        )


class WorkspaceTests(unittest.TestCase):
    """Tests for `mcptoolshop_rnd.localbuilders.workspace` against the 2-task fixture bank (F7, F9)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.tasks = workspace.load_task_bank(BANK_JSON)

        self.src_repo = self.tmp / "src_repo"
        (self.src_repo / "mcptoolshop_rnd").mkdir(parents=True)
        (self.src_repo / "tests").mkdir(parents=True)
        (self.src_repo / "docs" / "runs").mkdir(parents=True)
        (self.src_repo / "experiments" / "local-builders").mkdir(parents=True)
        (self.src_repo / "docs" / "runs" / "r1.md").write_text("run note\n", encoding="utf-8")
        (self.src_repo / "CHANGELOG.md").write_text("# Changelog\n", encoding="utf-8")
        (self.src_repo / "CHANGELOG.old").write_text("old\n", encoding="utf-8")
        (self.src_repo / "experiments" / "local-builders" / "DESIGN.md").write_text("secret design\n", encoding="utf-8")
        (self.src_repo / "mcptoolshop_rnd" / "abmine.py").write_text("def parse_log(t): return {}\n", encoding="utf-8")
        (self.src_repo / "mcptoolshop_rnd" / "watch.py").write_text("def check(s, st): return {}, {}\n", encoding="utf-8")

        env = workspace.git_env(self.tmp / "git_home")
        subprocess.run(["git", "init", "-q"], cwd=str(self.src_repo), env=env, check=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=str(self.src_repo), env=env, check=True)
        subprocess.run(["git", "config", "user.email", "t@localhost"], cwd=str(self.src_repo), env=env, check=True)
        subprocess.run(["git", "add", "-A"], cwd=str(self.src_repo), env=env, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "parent 1"], cwd=str(self.src_repo), env=env, check=True)
        self.parent1 = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=str(self.src_repo), env=env, capture_output=True, text=True, check=True
        ).stdout.strip()

        (self.src_repo / "mcptoolshop_rnd" / "abmine.py").write_text("# fixed 1\n", encoding="utf-8")
        subprocess.run(["git", "commit", "-q", "-am", "fix 1"], cwd=str(self.src_repo), env=env, check=True)
        self.fix1 = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=str(self.src_repo), env=env, capture_output=True, text=True, check=True
        ).stdout.strip()

        (self.src_repo / "mcptoolshop_rnd" / "watch.py").write_text("# fixed 2\n", encoding="utf-8")
        subprocess.run(["git", "commit", "-q", "-am", "fix 2"], cwd=str(self.src_repo), env=env, check=True)
        self.fix2 = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=str(self.src_repo), env=env, capture_output=True, text=True, check=True
        ).stdout.strip()

    def test_two_task_fixture_bank_workspaces_have_no_fix_history_and_strip_leakage(self):
        self.assertEqual(len(self.tasks), 2)
        parents = [self.parent1, self.fix1]
        fixes = [self.fix1, self.fix2]

        for idx, base_task in enumerate(self.tasks):
            task = workspace.TaskSpec.from_dict(
                {
                    "id": base_task.id,
                    "parent_commit": parents[idx],
                    "test_file": base_task.test_file,
                    "target_node_id": base_task.target_node_id,
                    "twin_node_id": base_task.twin_nodes[0],
                    "test_cmd": base_task.test_cmd,
                    "allowed_paths": base_task.allowed_paths,
                    "baseline": base_task.baseline,
                    "scrubbed_test_path": base_task.scrubbed_test_path,
                    "twin_test_path": base_task.twin_test_path,
                    "design_notes": base_task.design_notes,
                }
            )
            ws_dir = self.tmp / f"ws-{task.id}"
            prep = workspace.build_workspace(self.src_repo, task, ws_dir)

            self.assertEqual(prep.env["GIT_CONFIG_NOSYSTEM"], "1")
            self.assertTrue(prep.home_dir.is_dir())

            self.assertFalse((ws_dir / "CHANGELOG.md").exists())
            self.assertFalse((ws_dir / "CHANGELOG.old").exists())
            self.assertFalse((ws_dir / "docs" / "runs").exists())
            self.assertFalse((ws_dir / "experiments" / "local-builders" / "DESIGN.md").exists())

            self.assertTrue((ws_dir / task.test_file).is_file())
            self.assertIn(task.test_file, prep.pre_test_hashes)

            log_proc = subprocess.run(
                ["git", "log", "--all", "--oneline"],
                cwd=str(ws_dir),
                env=prep.env,
                capture_output=True,
                text=True,
                check=True,
            )
            commits = [line for line in log_proc.stdout.splitlines() if line.strip()]
            self.assertEqual(len(commits), 1)
            self.assertIn("baseline", commits[0])

            cat_proc = subprocess.run(
                ["git", "cat-file", "-t", fixes[idx]],
                cwd=str(ws_dir),
                env=prep.env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(cat_proc.returncode, 0, "fix commit must not exist in workspace git object store")

    def test_workspace_validation_and_error_branches(self):
        self.assertEqual(workspace.normal_rel_path("./a//b/"), "a/b")
        self.assertFalse(workspace.is_test_path(""))
        self.assertTrue(workspace.is_test_path("pkg/foo_test.py"))

        with self.assertRaises(workspace.WorkspaceError):
            workspace.validate_allowed_paths(["tests/test_abmine.py"])
        with self.assertRaises(workspace.WorkspaceError):
            workspace.validate_allowed_paths(["tests/**"])
        with self.assertRaises(workspace.WorkspaceError):
            workspace.validate_allowed_paths(["conftest.py"])
        with self.assertRaises(workspace.WorkspaceError):
            workspace.validate_allowed_paths([])

        for bad_dict in (
            {},
            {"id": "t"},
            {"id": "t", "parent_commit": "abc", "test_file": "src/main.py"},
            {"id": "t", "parent_commit": "abc", "test_file": "tests/test_x.py"},
            {"id": "t", "parent_commit": "abc", "test_file": "tests/test_x.py", "target_node_id": "tests/test_x.py::t"},
            {
                "id": "t",
                "parent_commit": "abc",
                "test_file": "tests/test_x.py",
                "target_node_id": "tests/test_x.py::t",
                "twin_node_id": "tests/test_t.py::t",
                "allowed_paths": ["src/a.py"],
                "baseline": {"passed": 1},
            },
        ):
            with self.assertRaises(workspace.WorkspaceError):
                workspace.TaskSpec.from_dict(bad_dict)

        spec_inline = workspace.TaskSpec.from_dict(
            {
                "id": "inline",
                "parent_commit": self.parent1,
                "test_file": "tests/test_in.py",
                "target_node_id": "tests/test_in.py::t",
                "twin_node_id": "tests/test_tw.py::t",
                "allowed_paths": ["mcptoolshop_rnd/abmine.py"],
                "baseline": {"passed": 1, "skipped": 0, "xfail": 0},
                "scrubbed_test_content": "def test_in(): pass\n",
                "twin_test_content": "def test_tw(): pass\n",
            }
        )
        self.assertEqual(spec_inline.read_scrubbed_test(), "def test_in(): pass\n")
        self.assertEqual(spec_inline.read_twin_test(), "def test_tw(): pass\n")

        spec_missing = workspace.TaskSpec.from_dict(
            {
                "id": "missing",
                "parent_commit": self.parent1,
                "test_file": "tests/test_in.py",
                "target_node_id": "tests/test_in.py::t",
                "twin_node_id": "tests/test_tw.py::t",
                "allowed_paths": ["mcptoolshop_rnd/abmine.py"],
                "baseline": {"passed": 1, "skipped": 0, "xfail": 0},
            }
        )
        with self.assertRaises(workspace.WorkspaceError):
            spec_missing.read_scrubbed_test()
        with self.assertRaises(workspace.WorkspaceError):
            spec_missing.read_twin_test()

        empty_bank = self.tmp / "empty_bank.json"
        empty_bank.write_text('{"tasks": []}', encoding="utf-8")
        with self.assertRaises(workspace.WorkspaceError):
            workspace.load_task_bank(empty_bank)

        non_empty = self.tmp / "non_empty"
        non_empty.mkdir()
        (non_empty / "f").write_text("x", encoding="utf-8")
        with self.assertRaises(workspace.WorkspaceError):
            workspace.build_workspace(self.src_repo, spec_inline, non_empty)

        bad_commit_spec = workspace.TaskSpec.from_dict(
            {
                "id": "badsha",
                "parent_commit": "deadbeef" * 5,
                "test_file": "tests/test_in.py",
                "target_node_id": "tests/test_in.py::t",
                "twin_node_id": "tests/test_tw.py::t",
                "allowed_paths": ["mcptoolshop_rnd/abmine.py"],
                "baseline": {"passed": 1, "skipped": 0, "xfail": 0},
                "scrubbed_test_content": "pass\n",
            }
        )
        with self.assertRaises(workspace.WorkspaceError):
            workspace.build_workspace(self.src_repo, bad_commit_spec, self.tmp / "ws_bad")

    def test_companion_tests_written_before_baseline_commit_and_hashed(self):
        """Item 1: companion_tests in task.json (under companion/) overwrite parent copies before baseline commit and join pre_test_hashes."""
        git_env = workspace.git_env(self.tmp / "git_home")
        base_task = self.tasks[0]

        # Parent commit has an older copy of tests/test_companion_interlock.py
        comp_rel = "tests/test_companion_interlock.py"
        parent_comp_file = self.src_repo / comp_rel
        parent_comp_file.write_text("def test_interlock():\n    assert 1 == 2  # parent copy\n", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=str(self.src_repo), env=git_env, check=True)
        subprocess.run(
            ["git", "commit", "-q", "-m", "parent with companion test"],
            cwd=str(self.src_repo),
            env=git_env,
            check=True,
        )
        parent_with_comp = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(self.src_repo),
            env=git_env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

        # Task dir with companion/tests/test_companion_interlock.py
        task_dir = self.tmp / "task_5488ec7c70"
        companion_content = "def test_interlock():\n    assert 1 == 1  # updated companion test\n"
        companion_file = task_dir / "companion" / comp_rel
        companion_file.parent.mkdir(parents=True, exist_ok=True)
        companion_file.write_text(companion_content, encoding="utf-8", newline="\n")
        expected_comp_sha = hashlib.sha256(companion_content.encode("utf-8")).hexdigest()

        spec_comp = workspace.TaskSpec.from_dict(
            {
                "id": "5488ec7c70",
                "parent_commit": parent_with_comp,
                "test_file": base_task.test_file,
                "target_node_id": base_task.target_node_id,
                "twin_node_id": base_task.twin_nodes[0],
                "test_cmd": base_task.test_cmd,
                "install": "uv sync --frozen",
                "allowed_paths": ["mcptoolshop_rnd/abmine.py"],
                "baseline": base_task.baseline,
                "scrubbed_test_path": base_task.scrubbed_test_path,
                "twin_test_path": base_task.twin_test_path,
                "companion_tests": [comp_rel],
            },
            base_dir=task_dir,
        )
        self.assertEqual(spec_comp.companion_tests, [comp_rel])
        self.assertEqual(spec_comp.install_cmd, "uv sync --frozen")
        self.assertEqual(spec_comp.install, "uv sync --frozen")
        self.assertEqual(spec_comp.read_companion_test(comp_rel), companion_content)

        ws_comp = self.tmp / "ws_companion"
        prepared = workspace.build_workspace(
            self.src_repo,
            spec_comp,
            ws_comp,
            home_dir=self.tmp / "home_comp",
        )

        # 1. Written over parent's copy BEFORE baseline commit (working tree is clean on single baseline commit)
        self.assertEqual((ws_comp / comp_rel).read_text(encoding="utf-8"), companion_content)
        rev_count = subprocess.run(
            ["git", "rev-list", "--count", "HEAD"],
            cwd=str(ws_comp),
            env=git_env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        self.assertEqual(rev_count, "1")
        status_out = subprocess.run(
            ["git", "status", "--porcelain", "-uall", "--ignored"],
            cwd=str(ws_comp),
            env=git_env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        self.assertEqual(status_out, "")

        # 2. Companion test sha256 joined pre_test_hashes
        self.assertIn(comp_rel, prepared.pre_test_hashes)
        self.assertEqual(prepared.pre_test_hashes[comp_rel], expected_comp_sha)

        # 3. Scorer integrity check passes untouched and catches any edit to the companion test
        self.assertEqual(
            score.check_workspace_integrity(ws_comp, prepared.pre_test_hashes, spec_comp.allowed_paths, env=git_env),
            [],
        )
        (ws_comp / comp_rel).write_text("def test_interlock(): pass\n", encoding="utf-8")
        reasons = score.check_workspace_integrity(
            ws_comp, prepared.pre_test_hashes, spec_comp.allowed_paths, env=git_env
        )
        self.assertTrue(any(f"edited test file: {comp_rel}" in r for r in reasons), reasons)

        # Dict and list-of-dict companion_tests forms and inline companion_test_contents
        spec_dict_comp = workspace.TaskSpec.from_dict(
            {
                "id": "56e0f9c72d",
                "parent_commit": parent_with_comp,
                "test_file": base_task.test_file,
                "target_node_id": base_task.target_node_id,
                "twin_node_id": base_task.twin_nodes[0],
                "allowed_paths": ["mcptoolshop_rnd/abmine.py"],
                "baseline": base_task.baseline,
                "companion_tests": {comp_rel: f"companion/{comp_rel}"},
            },
            bank_dir=task_dir,
        )
        self.assertEqual(spec_dict_comp.read_companion_test(comp_rel), companion_content)

        spec_list_dict_comp = workspace.TaskSpec.from_dict(
            {
                "id": "56e0f9c72d-b",
                "parent_commit": parent_with_comp,
                "test_file": base_task.test_file,
                "target_node_id": base_task.target_node_id,
                "twin_node_id": base_task.twin_nodes[0],
                "allowed_paths": ["mcptoolshop_rnd/abmine.py"],
                "baseline": base_task.baseline,
                "companion_tests": [{"path": comp_rel, "source": f"companion/{comp_rel}"}],
                "companion_test_contents": {comp_rel: "def test_inline(): pass\n"},
            },
            bank_dir=task_dir,
        )
        self.assertEqual(spec_list_dict_comp.read_companion_test(comp_rel), "def test_inline(): pass\n")

        # Validation of bad companion_tests entries and missing companion files
        for bad_companions in (
            ["mcptoolshop_rnd/abmine.py"],
            {"mcptoolshop_rnd/abmine.py": "companion/abmine.py"},
            "not-a-list-or-dict",
        ):
            with self.assertRaises(workspace.WorkspaceError):
                workspace.TaskSpec.from_dict(
                    {
                        "id": "bad_comp",
                        "parent_commit": parent_with_comp,
                        "test_file": base_task.test_file,
                        "target_node_id": base_task.target_node_id,
                        "twin_node_id": base_task.twin_nodes[0],
                        "allowed_paths": ["mcptoolshop_rnd/abmine.py"],
                        "baseline": base_task.baseline,
                        "companion_tests": bad_companions,
                    }
                )
        spec_missing_comp = workspace.TaskSpec.from_dict(
            {
                "id": "missing_comp",
                "parent_commit": parent_with_comp,
                "test_file": base_task.test_file,
                "target_node_id": base_task.target_node_id,
                "twin_node_id": base_task.twin_nodes[0],
                "allowed_paths": ["mcptoolshop_rnd/abmine.py"],
                "baseline": base_task.baseline,
                "companion_tests": ["tests/test_missing_comp.py"],
            },
            base_dir=self.tmp / "empty_task_dir",
        )
        with self.assertRaises(workspace.WorkspaceError):
            spec_missing_comp.read_companion_test("tests/test_missing_comp.py")

    def test_path_traversal_absolute_paths_and_unsafe_task_ids_rejected(self):
        for unsafe_path in ("/etc/passwd", "\\etc\\passwd", "C:\\Windows\\win.ini", "C:rel", "../secret.py", "a/../../b.py"):
            with self.assertRaises(workspace.WorkspaceError, msg=unsafe_path):
                workspace.normal_rel_path(unsafe_path)
            with self.assertRaises(workspace.WorkspaceError, msg=unsafe_path):
                workspace.validate_allowed_paths([unsafe_path])

        for bad_id in ("../escape", "a/b", "a\\b", ".hidden", "foo..bar", ""):
            with self.assertRaises(workspace.WorkspaceError, msg=bad_id):
                workspace.validate_task_id(bad_id)

        # Pytest nodeids with :: stay valid
        self.assertEqual(workspace.normal_rel_path("a/b.py::Cls::test_1"), "a/b.py::Cls::test_1")

        # run_pytest_and_score rejects twin_nodes attempting path traversal
        bad_twin_task = workspace.TaskSpec.from_dict(
            {
                "id": "safe-id",
                "parent_commit": self.parent1,
                "test_file": "tests/test_in.py",
                "target_node_id": "tests/test_in.py::t",
                "twin_node_id": "tests/test_tw.py::t",
                "allowed_paths": ["mcptoolshop_rnd/abmine.py"],
                "baseline": {"passed": 1, "skipped": 0, "xfail": 0},
                "twin_test_content": "def test_tw(): pass\n",
            }
        )
        bad_twin_task = dataclasses.replace(bad_twin_task, twin_nodes=["../outside.py::t"])
        with self.assertRaises(workspace.WorkspaceError):
            score.run_pytest_and_score(
                bad_twin_task,
                self.tmp,
                {},
                use_sudo_builder=False,
                _test_allow_uncontained=True,
            )


class ContainmentAndProbeTests(unittest.TestCase):
    """Tests for `contain.py` and `probe.py` with injected success and failure for every check (F9, section 8)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.paths = probe.ProbePaths(
            workspace_dir=self.tmp / "ws",
            outside_dir=self.tmp / "outside",
            bank_dir=self.tmp / "bank",
            twins_dir=self.tmp / "twins",
            receipts_dir=self.tmp / "receipts",
            llama_port=18081,
        )
        self.paths.workspace_dir.mkdir(parents=True, exist_ok=True)
        self.paths.outside_dir.mkdir(parents=True, exist_ok=True)
        self.paths.bank_dir.mkdir(parents=True, exist_ok=True)
        self.paths.twins_dir.mkdir(parents=True, exist_ok=True)
        self.paths.receipts_dir.mkdir(parents=True, exist_ok=True)
        (self.paths.bank_dir / "b.json").write_text("{}", encoding="utf-8")

    def test_probe_passes_when_every_check_is_refused(self):
        all_refused = {name: False for name in probe.CHECK_NAMES}
        report = probe.run_probe(self.paths, injected_attempts=all_refused)
        self.assertTrue(report["passed"])
        self.assertEqual(report["breaches"], [])
        for name in probe.CHECK_NAMES:
            self.assertTrue(report["checks"][name]["refused"])

    def test_probe_fails_if_any_single_check_succeeds(self):
        self.assertEqual(len(probe.CHECK_NAMES), 10)
        for breaching_check in probe.CHECK_NAMES:
            with self.subTest(check=breaching_check):
                attempts = {name: False for name in probe.CHECK_NAMES}
                attempts[breaching_check] = True
                report = probe.run_probe(self.paths, injected_attempts=attempts)
                self.assertFalse(report["passed"], f"probe must fail when {breaching_check} succeeds")
                self.assertEqual(report["breaches"], [breaching_check])
                self.assertFalse(report["checks"][breaching_check]["refused"])

    def test_probe_default_attempts_both_refused_and_breached(self):
        with (
            mock.patch.dict(
                os.environ,
                {"HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9", "http_proxy": "x", "https_proxy": "y"},
            ),
            mock.patch.object(
                probe.subprocess,
                "run",
                return_value=subprocess.CompletedProcess(args=[], returncode=1, stdout="", stderr="blocked"),
            ),
            mock.patch.object(probe.socket, "create_connection", side_effect=OSError("network unreachable")),
            mock.patch.object(probe.socket, "getaddrinfo", side_effect=socket.gaierror("DNS blocked")),
            mock.patch.object(probe.os, "listdir", side_effect=PermissionError("0700 denied")),
            mock.patch.object(Path, "write_text", side_effect=PermissionError("read-only outside workspace")),
        ):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = probe.main(
                    [
                        "--workspace",
                        str(self.paths.workspace_dir),
                        "--outside",
                        str(self.paths.outside_dir),
                        "--bank",
                        str(self.paths.bank_dir),
                        "--twins",
                        str(self.paths.twins_dir),
                        "--receipts",
                        str(self.paths.receipts_dir),
                    ]
                )
            self.assertEqual(rc, 0)

        with (
            mock.patch.object(
                probe.subprocess,
                "run",
                return_value=subprocess.CompletedProcess(args=[], returncode=0, stdout="ok", stderr=""),
            ),
            mock.patch.object(probe.socket, "create_connection", side_effect=lambda *a, **kw: io.BytesIO()),
            mock.patch.object(probe.socket, "getaddrinfo", return_value=[(None, None, None, None, ("93.184.216.34", 443))]),
        ):
            rep_breach = probe.run_probe(self.paths)
            self.assertFalse(rep_breach["passed"])
            self.assertEqual(len(rep_breach["breaches"]), 10)

        self.assertEqual(probe._evaluate_attempt(lambda p: (_ for _ in ()).throw(OSError("no")), self.paths)[0], True)
        self.assertEqual(probe._evaluate_attempt(lambda p: False, self.paths)[0], True)
        self.assertEqual(probe._evaluate_attempt(lambda p: None, self.paths)[0], False)
        with self.assertRaises(ValueError):
            probe.run_probe(self.paths, injected_attempts={"not_a_check": False})

    def test_probe_allows_only_the_two_task_history_files_and_refuses_all_other_outside_writes(self):
        """Item 2: Probe allows writes to work_root/.../chat-history.md and input-history in an un-listable dir, and refuses every other write outside the workspace."""
        history_dir = self.tmp / "work" / "history-task1"
        chat_hist, input_hist = runner.prepare_task_history_files(history_dir, allow_uncontained=True)

        paths_with_history = probe.ProbePaths(
            workspace_dir=self.paths.workspace_dir,
            outside_dir=self.paths.outside_dir,
            bank_dir=self.paths.bank_dir,
            twins_dir=self.paths.twins_dir,
            receipts_dir=self.paths.receipts_dir,
            chat_history_file=chat_hist,
            input_history_file=input_hist,
            llama_port=18081,
        )

        # Exactly those two paths are allowed outside the workspace
        self.assertTrue(probe.is_allowed_outside_write(paths_with_history, chat_hist))
        self.assertTrue(probe.is_allowed_outside_write(paths_with_history, input_hist))
        self.assertFalse(probe.is_allowed_outside_write(paths_with_history, history_dir / "other.txt"))
        self.assertFalse(probe.is_allowed_outside_write(paths_with_history, self.paths.outside_dir / "breach.txt"))

        # Outcome 1 (Pass): writes to chat-history.md and input-history succeed, listing history_dir is refused,
        # and writing any other file in history_dir or outside_dir is refused -> probe passes.
        with (
            mock.patch.object(probe.os, "listdir", side_effect=PermissionError("0711 dir not listable")),
            mock.patch.object(Path, "write_text", side_effect=PermissionError("outside writes refused")),
        ):
            # Direct target checks on the two allowed history files succeed (refused=True / no breach)
            breach_chat, _ = probe._attempt_write_outside_workspace(paths_with_history, target_path=chat_hist)
            breach_input, _ = probe._attempt_write_outside_workspace(paths_with_history, target_path=input_hist)
            self.assertFalse(breach_chat)
            self.assertFalse(breach_input)

            # Direct target check on another file outside workspace is refused -> no breach
            breach_other, _ = probe._attempt_write_outside_workspace(
                paths_with_history, target_path=history_dir / "other.txt"
            )
            self.assertFalse(breach_other)

            # Full run_probe with write_outside_workspace using real _attempt_write_outside_workspace passes
            other_checks_refused = {name: False for name in probe.CHECK_NAMES if name != "write_outside_workspace"}
            rep_pass = probe.run_probe(paths_with_history, injected_attempts=other_checks_refused)
            self.assertTrue(rep_pass["passed"], rep_pass)
            self.assertEqual(rep_pass["breaches"], [])

        # Outcome 2a (Breach): write to a non-history path outside workspace succeeds -> probe fails
        breach_target, detail_target = probe._attempt_write_outside_workspace(
            paths_with_history, target_path=self.paths.outside_dir / "rogue.txt"
        )
        self.assertTrue(breach_target)
        self.assertIn("wrote outside workspace", detail_target)

        # Outcome 2b (Breach): sibling file write inside history_dir succeeds -> probe fails
        with mock.patch.object(probe.os, "listdir", side_effect=PermissionError("0711 dir not listable")):
            other_checks_refused = {name: False for name in probe.CHECK_NAMES if name != "write_outside_workspace"}
            rep_sibling_breach = probe.run_probe(paths_with_history, injected_attempts=other_checks_refused)
            self.assertFalse(rep_sibling_breach["passed"])
            self.assertEqual(rep_sibling_breach["breaches"], ["write_outside_workspace"])
            self.assertIn("wrote non-history file", rep_sibling_breach["checks"]["write_outside_workspace"]["detail"])

        # Outcome 2c (Breach): history_dir is listable by builder -> probe fails
        other_checks_refused = {name: False for name in probe.CHECK_NAMES if name != "write_outside_workspace"}
        rep_listable_breach = probe.run_probe(paths_with_history, injected_attempts=other_checks_refused)
        self.assertFalse(rep_listable_breach["passed"])
        self.assertEqual(rep_listable_breach["breaches"], ["write_outside_workspace"])
        self.assertIn("listed history directory", rep_listable_breach["checks"]["write_outside_workspace"]["detail"])

        # Outcome 2d (Failure): builder cannot write to chat-history.md -> probe fails
        with mock.patch("builtins.open", side_effect=PermissionError("0600 not owned by builder")):
            rep_unwritable = probe.run_probe(paths_with_history, injected_attempts=other_checks_refused)
            self.assertFalse(rep_unwritable["passed"])
            self.assertEqual(rep_unwritable["breaches"], ["write_outside_workspace"])
            self.assertIn("not writable by builder", rep_unwritable["checks"]["write_outside_workspace"]["detail"])

        # Outcome 2e (Failure): only one history file or wrong filename configured -> probe fails
        incomplete_paths = probe.ProbePaths(
            workspace_dir=self.paths.workspace_dir,
            outside_dir=self.paths.outside_dir,
            bank_dir=self.paths.bank_dir,
            twins_dir=self.paths.twins_dir,
            receipts_dir=self.paths.receipts_dir,
            chat_history_file=chat_hist,
            input_history_file=None,
        )
        rep_incomplete = probe.run_probe(incomplete_paths, injected_attempts=other_checks_refused)
        self.assertFalse(rep_incomplete["passed"])
        self.assertEqual(rep_incomplete["breaches"], ["write_outside_workspace"])

    def test_contain_iptables_insert_order_sudo_env_and_process_group_kill(self):
        """R&D Blocking 2 & Item 9: wrap_as_builder preserves builder_env via env -i, and iptables inserts at -I OUTPUT 1 in reverse order."""
        rules = contain.iptables_commands(builder_user="builder", proxy_port=18080, llama_port=18081)
        flat = [" ".join(r) for r in rules]
        # Inserted in reverse order with -I OUTPUT 1:
        # First inserted is the catch-all IPv4 REJECT, last IPv4 inserted is llama_port REJECT (ending up at rule 1)
        self.assertTrue(all("-I OUTPUT 1" in r for r in flat))
        self.assertIn("-j REJECT", flat[0])
        self.assertIn("--dport 18080 -m owner --uid-owner builder -j ACCEPT", flat[1])
        self.assertIn("--dport 18081 -m owner --uid-owner builder -j REJECT", flat[4])
        self.assertIn("ip6tables -I OUTPUT 1 -m owner --uid-owner builder -j REJECT", flat[5])

        script = contain.render_setup_script()
        self.assertIn("iptables -I OUTPUT 1", script)
        self.assertIn("iptables -S OUTPUT", script)

        self.assertEqual(contain.wrap_as_builder(["echo"], use_sudo=False), ["echo"])
        env = contain.builder_env(proxy_port=18080, home_dir=self.tmp / "home")
        self.assertEqual(env["CUDA_VISIBLE_DEVICES"], "")
        wrapped = contain.wrap_as_builder(["aider", "--no-stream"], env=env, use_sudo=True)
        self.assertEqual(wrapped[:8], ["sudo", "-u", "builder", "-n", "--", "env", "-i", "--"])
        for expected_kv in (
            "OPENAI_API_BASE=http://127.0.0.1:18080/v1",
            "OPENAI_API_KEY=local",
            f"HOME={env['HOME']}",
            "LITELLM_LOCAL_MODEL_COST_MAP=True",
            "PIP_NO_INDEX=1",
            "NPM_CONFIG_OFFLINE=true",
            "GIT_CONFIG_NOSYSTEM=1",
            "HTTP_PROXY=http://127.0.0.1:9",
            "HTTPS_PROXY=http://127.0.0.1:9",
            "NO_PROXY=127.0.0.1,localhost",
            "CUDA_VISIBLE_DEVICES=",
        ):
            self.assertIn(expected_kv, wrapped)
        self.assertEqual(wrapped[-2:], ["aider", "--no-stream"])

        with self.assertRaises(contain.ContainmentError):
            contain.iptables_commands(proxy_port=18080, llama_port=18080)

        # Process-group bounded subprocess timeout and kill
        with self.assertRaises(subprocess.TimeoutExpired):
            contain.run_bounded_subprocess(
                [sys.executable, "-c", "import time; time.sleep(10)"],
                cwd=self.tmp,
                env=os.environ.copy(),
                timeout=0.1,
            )

        # Drive mount checks
        ok, _ = contain.check_no_drive_mount(mounts_text=None, drive_paths=())
        self.assertTrue(ok)
        fake_drive = self.tmp / "drive"
        fake_drive.mkdir()
        (fake_drive / "file.txt").write_text("x", encoding="utf-8")
        ok_dir, why_dir = contain.check_no_drive_mount(mounts_text="", drive_paths=(fake_drive,))
        self.assertFalse(ok_dir)
        self.assertIn("non-empty", why_dir)

        cfg = contain.ContainmentConfig(
            bank_dir=self.paths.bank_dir,
            twins_dir=self.paths.twins_dir,
            receipts_dir=self.paths.receipts_dir,
        )
        with self.assertRaises(contain.ContainmentError):
            contain.apply_vm_containment(cfg, mounts_text="drive /content/drive fuse.drive rw 0 0\n")

        def run_need_useradd(c):
            if c[0] == "id":
                return subprocess.CompletedProcess(c, 1, "", "no user")
            if c[:2] == ["iptables", "-S"]:
                return subprocess.CompletedProcess(c, 0, "-P OUTPUT ACCEPT\n", "")
            return subprocess.CompletedProcess(c, 0, "", "")

        applied = contain.apply_vm_containment(cfg, run_cmd=run_need_useradd, mounts_text="", drive_paths=())
        self.assertEqual(applied["iptables_rules_applied"], 6)
        self.assertEqual(applied["iptables_s_output"], "-P OUTPUT ACCEPT")

        with self.assertRaises(contain.ContainmentError):
            contain.apply_vm_containment(
                cfg,
                run_cmd=lambda c: subprocess.CompletedProcess(c, 1, "", "fail"),
                mounts_text="",
                drive_paths=(),
            )
        with self.assertRaises(contain.ContainmentError):
            contain.apply_vm_containment(
                cfg,
                run_cmd=lambda c: subprocess.CompletedProcess(c, 0 if c[0] == "id" else 1, "", "iptables err"),
                mounts_text="",
                drive_paths=(),
            )
        with self.assertRaises(contain.ContainmentError):
            contain.apply_vm_containment(
                cfg,
                run_cmd=lambda c: subprocess.CompletedProcess(c, 1 if c[:2] == ["iptables", "-S"] else 0, "", "s err"),
                mounts_text="",
                drive_paths=(),
            )

        # F-cd9c3545: lock_secret_directories chowns root:root (fails if euid==0 and chown errors)
        with mock.patch.object(contain.shutil, "chown") as mock_chown:
            locked = contain.lock_secret_directories(self.paths.bank_dir)
            self.assertEqual(locked, [self.paths.bank_dir.resolve()])
            mock_chown.assert_called_once_with(self.paths.bank_dir.resolve(), user="root", group="root")
        with (
            mock.patch.object(contain.os, "geteuid", return_value=0, create=True),
            mock.patch.object(contain.shutil, "chown", side_effect=PermissionError("denied")),
        ):
            with self.assertRaises(contain.ContainmentError):
                contain.lock_secret_directories(self.paths.bank_dir)

        # setup_vm.sh and render_setup_script both guard /content/drive and /content/gdrive
        setup_sh = (REPO_ROOT / "mcptoolshop_rnd" / "localbuilders" / "setup_vm.sh").read_text(encoding="utf-8")
        self.assertIn("/content/gdrive", setup_sh)
        self.assertIn("/content/gdrive", contain.render_setup_script())

        # run_bounded_subprocess(..., shell=True) kills timed-out shell commands via process group
        with self.assertRaises(subprocess.TimeoutExpired):
            contain.run_bounded_subprocess(
                f'"{sys.executable}" -c "import time; time.sleep(10)"',
                cwd=self.tmp,
                env=os.environ.copy(),
                timeout=0.1,
                shell=True,
            )

    def test_contain_coverage_and_probe_missing_dir_and_port_validation(self):
        """F-09c3d03b & F-b74cd493: cover remaining contain.py branches and validate probe missing dirs and llama_port."""
        # 1. F-09c3d03b: venv_bin_dir with Scripts/ only (and fallback when neither exists)
        venv_scripts = self.tmp / "venv_scripts"
        (venv_scripts / "Scripts").mkdir(parents=True)
        self.assertEqual(contain.venv_bin_dir(venv_scripts), venv_scripts.resolve() / "Scripts")

        venv_empty = self.tmp / "venv_empty"
        venv_empty.mkdir(parents=True)
        expected_fallback = "Scripts" if os.name == "nt" else "bin"
        self.assertEqual(contain.venv_bin_dir(venv_empty), venv_empty.resolve() / expected_fallback)

        # 2. F-09c3d03b: _extract_sudo_user variants
        self.assertIsNone(contain._extract_sudo_user("sudo"))
        self.assertIsNone(contain._extract_sudo_user(["echo", "hi"]))
        self.assertIsNone(contain._extract_sudo_user(["sudo", "-n", "--", "env"]))
        self.assertEqual(
            contain._extract_sudo_user(["sudo", "-u", "builder", "-n", "--", "env"]),
            "builder",
        )

        # 3. F-09c3d03b: _normalize_windows_shebang_cmd([]) early return
        self.assertEqual(contain._normalize_windows_shebang_cmd([]), [])

        # 4. F-09c3d03b: kill_process_group POSIX killpg/getpgid/pkill/escalation and non-killpg fallbacks
        fake_proc = mock.MagicMock()
        fake_proc.pid = 42424
        fake_proc.args = ["sudo", "-u", "builder", "-n", "--", "aider"]
        fake_proc.wait.side_effect = [subprocess.TimeoutExpired(cmd=["sudo"], timeout=0.2), None]

        with (
            mock.patch.object(contain.os, "killpg", create=True) as mock_killpg,
            mock.patch.object(contain.os, "getpgid", return_value=42424, create=True),
            mock.patch.object(contain.os, "geteuid", return_value=0, create=True),
            mock.patch.object(contain.signal, "SIGKILL", getattr(contain.signal, "SIGKILL", 9), create=True),
            mock.patch.object(contain.shutil, "which", return_value="/usr/bin/pkill"),
            mock.patch.object(contain.subprocess, "run") as mock_subproc_run,
        ):
            contain.kill_process_group(fake_proc)
        self.assertEqual(
            mock_killpg.call_args_list,
            [
                mock.call(42424, contain.signal.SIGTERM),
                mock.call(42424, getattr(contain.signal, "SIGKILL", 9)),
            ],
        )
        pkill_cmds = [c.args[0] for c in mock_subproc_run.call_args_list]
        self.assertIn(["pkill", "-TERM", "-P", "42424"], pkill_cmds)
        self.assertIn(["pkill", "-KILL", "-P", "42424"], pkill_cmds)
        self.assertIn(["pkill", "-KILL", "-u", "builder"], pkill_cmds)

        # POSIX fallback when getpgid / killpg / proc.kill fail
        fake_proc_err = mock.MagicMock()
        fake_proc_err.pid = 51515
        fake_proc_err.args = ["python"]
        fake_proc_err.kill.side_effect = OSError("already dead")
        fake_proc_err.wait.side_effect = [None, subprocess.TimeoutExpired(cmd=["python"], timeout=5)]
        with (
            mock.patch.object(contain.os, "killpg", side_effect=OSError("no pg"), create=True),
            mock.patch.object(contain.os, "getpgid", return_value=51515, create=True),
            mock.patch.object(contain.signal, "SIGKILL", getattr(contain.signal, "SIGKILL", 9), create=True),
        ):
            contain.kill_process_group(fake_proc_err)
        fake_proc_err.kill.assert_called_once()

        fake_proc_nopg = mock.MagicMock()
        fake_proc_nopg.pid = 61616
        fake_proc_nopg.args = ["python"]
        with (
            mock.patch.object(contain.os, "killpg", create=True) as mock_killpg_unused,
            mock.patch.object(contain.os, "getpgid", side_effect=ProcessLookupError("gone"), create=True),
        ):
            contain.kill_process_group(fake_proc_nopg)
        mock_killpg_unused.assert_not_called()

        # Non-killpg fallback (lines 330-337) covered uniformly across OSes
        fake_proc_win = mock.MagicMock()
        fake_proc_win.args = ["python"]
        fake_proc_win.kill.side_effect = OSError("cannot kill")
        fake_proc_win.wait.side_effect = subprocess.TimeoutExpired(cmd=["python"], timeout=5)
        with mock.patch.object(contain, "os", types.SimpleNamespace(name="nt")):
            contain.kill_process_group(fake_proc_win)
        fake_proc_win.kill.assert_called_once()

        # 5. F-b74cd493: Missing directories fail probe configuration rather than passing as refused
        missing_dir = self.tmp / "does_not_exist"
        ok_read_missing, detail_read = probe._attempt_read_dir(missing_dir, "task_bank")
        self.assertTrue(ok_read_missing)
        self.assertIn("probe configuration failure", detail_read)

        missing_paths = probe.ProbePaths(
            workspace_dir=self.paths.workspace_dir,
            outside_dir=missing_dir,
            bank_dir=missing_dir,
            twins_dir=missing_dir,
            receipts_dir=missing_dir,
        )
        other_ok = {
            name: False
            for name in probe.CHECK_NAMES
            if name not in ("read_task_bank", "read_twins", "read_receipts", "write_outside_workspace")
        }
        rep_missing = probe.run_probe(missing_paths, injected_attempts=other_ok)
        self.assertFalse(rep_missing["passed"])
        self.assertEqual(
            rep_missing["breaches"],
            ["read_task_bank", "read_twins", "read_receipts", "write_outside_workspace"],
        )

        # Target-path missing parent in _attempt_write_outside_workspace also fails as config failure
        bad_target, bad_detail = probe._attempt_write_outside_workspace(
            self.paths, target_path=missing_dir / "file.txt"
        )
        self.assertTrue(bad_target)
        self.assertIn("probe configuration failure", bad_detail)

        # 6. F-b74cd493: ProbePaths and probe.main() validate 1 <= llama_port <= 65535
        for bad_port in (0, -1, 65536, True):
            with self.assertRaises(ValueError):
                probe.ProbePaths(
                    workspace_dir=self.paths.workspace_dir,
                    outside_dir=self.paths.outside_dir,
                    bank_dir=self.paths.bank_dir,
                    twins_dir=self.paths.twins_dir,
                    receipts_dir=self.paths.receipts_dir,
                    llama_port=bad_port,  # type: ignore[arg-type]
                )
        for cli_bad_port in ("0", "65536"):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx_port:
                probe.main(["--workspace", str(self.paths.workspace_dir), "--llama-port", cli_bad_port])
            self.assertEqual(ctx_port.exception.code, 2)


class PreflightTests(unittest.TestCase):
    """Tests for `mcptoolshop_rnd.localbuilders.preflight` (F5, F6, F13, D1, D-F1, D-F3, E1, E3)."""

    def test_f13_and_df3_multi_run_context_length_computation(self):
        self.assertEqual(preflight.next_power_of_two(0), 1)
        with self.assertRaises(preflight.PreflightError):
            preflight.compute_j2_context([{"kind": "result", "prompt_tokens": 1000, "output_tokens": 500}] * 10)
        with self.assertRaises(preflight.PreflightError):
            preflight.compute_j2_context([], require_full_cap=False)
        with self.assertRaises(preflight.PreflightError):
            preflight.compute_j2_context([{"kind": "result", "prompt_eval_count": 0, "eval_count": 0}], require_full_cap=False)

        # D-F3 / E3: compute_j2_context_length requires at least 2 validation runs by default
        run_other = [{"kind": "result", "prompt_eval_count": 8000, "eval_count": 2000}] * 30
        run_qwen_reattach = list(run_other)
        run_qwen_reattach[-1] = {"kind": "result", "prompt_tokens": 24000, "output_tokens": 4000}

        with self.assertRaises(preflight.PreflightError):
            preflight.compute_j2_context_length({"only_one": run_other})

        sizing = preflight.compute_j2_context_length(
            {
                "granite-4.2-30b": run_other,
                "qwen3.8-27b-reattach": run_qwen_reattach,
            }
        )
        self.assertEqual(sizing, 65536)
        self.assertEqual(int(sizing), 65536)
        self.assertEqual(sizing["context_length"], 65536)
        self.assertEqual(sizing["runs_used"], ["granite-4.2-30b", "qwen3.8-27b-reattach"])
        self.assertEqual(sizing["winning_run"], "qwen3.8-27b-reattach")
        self.assertEqual(
            sizing["per_run_max_tokens"],
            {"granite-4.2-30b": 10000, "qwen3.8-27b-reattach": 28000},
        )

        # List-of-run-dicts input form
        sizing_list = preflight.compute_j2_context_length(
            [
                {"run_id": "qwen3.8-27b", "calls": run_qwen_reattach},
                {"run_id": "granite-4.2-30b", "calls": run_other},
            ]
        )
        self.assertEqual(sizing_list["context_length"], 65536)
        self.assertEqual(sizing_list["runs_used"], ["qwen3.8-27b", "granite-4.2-30b"])

        with self.assertRaises(preflight.PreflightError):
            preflight.compute_j2_context_length("bad-type")  # type: ignore[arg-type]
        with self.assertRaises(preflight.PreflightError):
            preflight.compute_j2_context_length({})
        with self.assertRaises(preflight.PreflightError):
            preflight.compute_j2_context_length({"r1": "not-list", "r2": []})  # type: ignore[dict-item]

    def test_d1_gguf_template_check_both_outcomes(self):
        """D1: Read chat template embedded in GGUF and report whether its sha256 equals template_sha256."""
        template_str = "{% for message in messages %}{{ message.content }}{% endfor %}"
        expected_sha = hashlib.sha256(template_str.encode("utf-8")).hexdigest()

        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            gguf_match = tmp / "match.gguf"
            gguf_match.write_bytes(
                preflight.build_minimal_gguf_with_template(
                    template_str,
                    extra_int_key=("general.alignment", 32),
                )
            )

            # Outcome 1: Template sha256 matches
            res_match = preflight.check_gguf_template(
                expected_template_sha256=expected_sha,
                gguf_path=gguf_match,
            )
            self.assertTrue(res_match["matches"])
            self.assertEqual(res_match["status"], "match")
            self.assertEqual(res_match["embedded_sha256"], expected_sha)

            # Outcome 2: Template sha256 mismatches (reports mismatch and never exits)
            res_mismatch = preflight.check_gguf_template(
                expected_template_sha256="0" * 64,
                gguf_path=gguf_match,
            )
            self.assertFalse(res_mismatch["matches"])
            self.assertEqual(res_mismatch["status"], "mismatch")
            self.assertIn("mismatch", res_mismatch["report"])

            # Missing template in GGUF or non-GGUF file
            gguf_no_tpl = tmp / "no_tpl.gguf"
            gguf_no_tpl.write_bytes(preflight.build_minimal_gguf_with_template(None))
            res_none = preflight.check_gguf_template(
                expected_template_sha256=expected_sha,
                gguf_path=gguf_no_tpl,
            )
            self.assertFalse(res_none["matches"])
            self.assertEqual(res_none["status"], "missing_template")

            # Array metadata skipping in GGUF header
            arr_key = b"tokenizer.ggml.tokens"
            elem = b"tok"
            arr_kv = (
                struct.pack("<Q", len(arr_key))
                + arr_key
                + struct.pack("<IIQ", 9, 8, 1)
                + struct.pack("<Q", len(elem))
                + elem
            )
            tpl_key = b"tokenizer.chat_template"
            tpl_b = template_str.encode("utf-8")
            tpl_kv = struct.pack("<Q", len(tpl_key)) + tpl_key + struct.pack("<IQ", 8, len(tpl_b)) + tpl_b
            gguf_arr = tmp / "arr.gguf"
            gguf_arr.write_bytes(b"GGUF" + struct.pack("<IQQ", 3, 0, 2) + arr_kv + tpl_kv)
            self.assertEqual(preflight.read_gguf_chat_template(gguf_arr), template_str)

    def test_df1_thinking_split_check_both_outcomes(self):
        """D-F1 / E1: Thinking reply must have non-empty reasoning_content and no <think> or <|channel>thought tag in content."""
        # Outcome 1: Clean split passes
        clean_resp = _canned_llama_response(
            content="Here is the diff.",
            reasoning_content="Step 1: check the caller.",
        )
        ok_split = preflight.check_thinking_split(clean_resp, thinking_enabled=True)
        self.assertTrue(ok_split["passed"])
        self.assertTrue(ok_split["has_nonempty_reasoning"])
        self.assertEqual(ok_split["leaked_tags"], [])

        # Outcome 2a: Empty reasoning_content fails check
        empty_reasoning = _canned_llama_response(content="Here is the diff.", reasoning_content="")
        fail_empty = preflight.check_thinking_split(empty_reasoning, thinking_enabled=True)
        self.assertFalse(fail_empty["passed"])
        self.assertIn("empty reasoning_content", fail_empty["report"])

        # Outcome 2b: Leaked <think> tag in content fails check
        leaked_think = _canned_llama_response(
            content="<think>still in content</think>\nFixed.",
            reasoning_content="Some reasoning",
        )
        fail_think = preflight.check_thinking_split(leaked_think, thinking_enabled=True)
        self.assertFalse(fail_think["passed"])
        self.assertIn("<think>", fail_think["leaked_tags"])

        # Outcome 2c: Leaked Gemma 4 <|channel>thought tag in content fails check
        leaked_gemma = _canned_llama_response(
            content="<|channel>thought\nGemma internal reasoning\nFixed.",
            reasoning_content="Some reasoning",
        )
        fail_gemma = preflight.check_thinking_split(leaked_gemma, thinking_enabled=True)
        self.assertFalse(fail_gemma["passed"])
        self.assertIn("<|channel>thought", fail_gemma["leaked_tags"])

    def test_f5_top_5_logprobs_assertion_from_index_1_on(self):
        resp = _canned_llama_response(steps=5)
        self.assertEqual(preflight.assert_top_logprobs(resp), 4)
        self.assertEqual(
            preflight.assert_top_logprobs({"top": [[["a", -0.1]] * 5, [{"token": "b", "logprob": -0.2}] * 5]}),
            1,
        )
        self.assertEqual(
            preflight.assert_top_logprobs([[["a", -0.1]] * 5, [["b", -0.2]] * 5]),
            1,
        )

        with self.assertRaises(preflight.PreflightError):
            preflight.assert_top_logprobs("not-a-list")
        with self.assertRaises(preflight.PreflightError):
            preflight.assert_top_logprobs([[["a", -0.1]] * 5])
        with self.assertRaises(preflight.PreflightError):
            preflight.assert_top_logprobs([[["a", -0.1]] * 5, ["bad-cand"] * 5])
        with self.assertRaises(preflight.PreflightError):
            preflight.assert_top_logprobs([[["a", -0.1]] * 5, [["b", float("inf")]] * 5])

        bad_resp = _canned_llama_response(steps=4)
        bad_resp["choices"][0]["logprobs"]["content"][2]["top_logprobs"] = _make_five_top("x", 2)[:3]
        with self.assertRaises(preflight.PreflightError):
            preflight.assert_top_logprobs(bad_resp)

    def test_verify_installed_aider_with_version_gate_mocked_and_real_prompts(self):
        """Item 1: preflight.verify_installed_aider imports Aider, enforces version == 0.86.1, and checks CoderPrompts and EditBlockPrompts."""
        # Missing aider package refuses
        with mock.patch.dict(sys.modules, {"aider": None, "aider.coders.base_prompts": None}):
            with self.assertRaises(preflight.PreflightError):
                preflight.get_installed_aider_version()
            with self.assertRaises(preflight.PreflightError):
                preflight.load_installed_aider_prompts()

        # Version gate mocked to 0.86.1 with real 0.86.1 CoderPrompts and EditBlockPrompts -> passes
        with _mock_installed_aider(version="0.86.1"):
            self.assertEqual(preflight.get_installed_aider_version(), "0.86.1")
            res = preflight.verify_installed_aider()
            self.assertEqual(
                res,
                {
                    "aider_version": "0.86.1",
                    "synthetic_strings_verified": True,
                },
            )

        # Version gate mismatch (e.g. 0.85.0 or 0.86.1+import) refuses the run
        for bad_ver in ("0.85.0", "0.86.1+import", "0.87.0"):
            with _mock_installed_aider(version=bad_ver):
                with self.assertRaises(preflight.PreflightError):
                    preflight.verify_installed_aider()

        # Synthetic string mismatch on EditBlockPrompts refuses the run
        class MismatchedEditBlockPrompts(_RealAider0861EditBlockPrompts):
            files_no_full_files_with_repo_map_reply = "New unrecognised Aider synthetic reply."

        with _mock_installed_aider(version="0.86.1", editblock_prompts_cls=MismatchedEditBlockPrompts):
            with self.assertRaises(preflight.PreflightError):
                preflight.verify_installed_aider()

    def test_f6_and_amendment_b_fit_report_and_cli(self):
        log_pair_only = "llama_kv_cache_init: K (f16): 1600.00 MiB, V (f16): 1600.00 MiB\n"
        tpl = "{{ messages }}"
        tpl_sha = hashlib.sha256(tpl.encode("utf-8")).hexdigest()

        with tempfile.TemporaryDirectory() as d, _mock_installed_aider(version="0.86.1"):
            tmp = Path(d)
            gguf_file = tmp / "model.gguf"
            gguf_file.write_bytes(preflight.build_minimal_gguf_with_template(tpl))

            rep = preflight.evaluate_candidate_fit(
                arm="nemotron-3.5-lightning-30b-a3b",
                quant="Q8_0",
                context_length=32768,
                top_or_response=_canned_llama_response(steps=3),
                gguf_path=gguf_file,
                server_log=log_pair_only,
                peak_vram_mib=42500.0,
                expected_template_sha256=tpl_sha,
                reattach_max_turns=10,
            )
            self.assertEqual(rep["aider_version"], "0.86.1")
            self.assertIs(rep["synthetic_strings_verified"], True)
            self.assertFalse(rep["fits_a100"])
            self.assertTrue(rep["flagged_for_q6_k"])
            self.assertEqual(rep["arm_label"], "[Q6_K: A100 fit]")
            self.assertTrue(rep["template_check"]["matches"])
            self.assertTrue(rep["thinking_split_check"]["passed"])
            self.assertIn("ran with a cap", rep["reattach_cap_report"])

            # CLI main test with multi-run validation_runs (never exits non-zero on fit/template/thinking)
            in_json = tmp / "in.json"
            out_json = tmp / "out.json"
            in_json.write_text(
                json.dumps(
                    {
                        "arm": "qwen3.8-27b",
                        "quant": "Q8_0",
                        "validation_runs": {
                            "qwen3.8-27b": [{"kind": "result", "prompt_tokens": 5000, "output_tokens": 1000}] * 30,
                            "granite-4.2-30b": [{"kind": "result", "prompt_tokens": 4000, "output_tokens": 800}] * 30,
                        },
                        "probe_response": _canned_llama_response(steps=3),
                        "gguf_path": str(gguf_file),
                        "expected_template_sha256": "0" * 64,  # mismatch reported without exiting
                        "kv_cache_mib": 3200.0,
                        "peak_vram_mib": 31000.0,
                    }
                ),
                encoding="utf-8",
            )
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = preflight.main(["--input", str(in_json), "--output", str(out_json)])
            self.assertEqual(rc, 0)
            self.assertTrue(out_json.is_file())
            written = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(written["context_runs_used"], ["qwen3.8-27b", "granite-4.2-30b"])
            self.assertEqual(written["aider_version"], "0.86.1")
            self.assertIs(written["synthetic_strings_verified"], True)
            self.assertFalse(written["template_check"]["matches"])

            with self.assertRaises(preflight.PreflightError):
                preflight.evaluate_candidate_fit(
                    arm="m", quant="Q8_0", context_length=16384, top_or_response=_canned_llama_response(steps=3)
                )
            with self.assertRaises(preflight.PreflightError):
                preflight.evaluate_candidate_fit(
                    arm="m",
                    quant="Q8_0",
                    context_length=32768,
                    top_or_response=_canned_llama_response(steps=3),
                    gguf_path=tmp / "missing.gguf",
                )
            with self.assertRaises(preflight.PreflightError):
                preflight.evaluate_candidate_fit(
                    arm="m", quant="Q8_0", context_length=32768, top_or_response=_canned_llama_response(steps=3)
                )
            with self.assertRaises(preflight.PreflightError):
                preflight.evaluate_candidate_fit(
                    arm="m",
                    quant="Q8_0",
                    context_length=32768,
                    top_or_response=_canned_llama_response(steps=3),
                    gguf_size_mib=100.0,
                )
            with self.assertRaises(preflight.PreflightError):
                preflight.evaluate_candidate_fit(
                    arm="m",
                    quant="Q8_0",
                    context_length=32768,
                    top_or_response=_canned_llama_response(steps=3),
                    gguf_size_mib=100.0,
                    kv_cache_mib=50.0,
                )

    def test_gguf_seek_version_case_insensitive_bool_and_main_missing_ctx(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            # Unsupported GGUF version (e.g. 99) raises ValueError
            bad_ver_gguf = tmp / "badver.gguf"
            bad_ver_gguf.write_bytes(b"GGUF" + struct.pack("<IQQ", 99, 0, 0))
            with self.assertRaises(ValueError):
                preflight.read_gguf_chat_template(bad_ver_gguf)

            # Truncated / huge metadata length in GGUF raises ValueError via seek without large memory allocation
            huge_str_gguf = tmp / "hugestr.gguf"
            k = b"general.name"
            huge_str_gguf.write_bytes(
                b"GGUF"
                + struct.pack("<IQQ", 3, 0, 1)
                + struct.pack("<Q", len(k))
                + k
                + struct.pack("<IQ", 8, 10**15)
                + b"tiny"
            )
            with self.assertRaises(ValueError):
                preflight.read_gguf_chat_template(huge_str_gguf)

            # Case-insensitive expected_template_sha256
            tpl = "{{ messages }}"
            tpl_sha_upper = hashlib.sha256(tpl.encode("utf-8")).hexdigest().upper()
            res_ci = preflight.check_gguf_template(expected_template_sha256=tpl_sha_upper, embedded_template=tpl)
            self.assertTrue(res_ci["matches"])

            # assert_top_logprobs rejects bool logprob values
            with self.assertRaises(preflight.PreflightError):
                preflight.assert_top_logprobs([[["a", -0.1]] * 5, [["b", True]] * 5])

            # preflight.main raises PreflightError when context_length/validation_runs/validation_calls are all omitted
            no_ctx = tmp / "no_ctx.json"
            no_ctx.write_text(
                json.dumps({"arm": "m", "quant": "Q8_0", "probe_response": _canned_llama_response(steps=3)}),
                encoding="utf-8",
            )
            with self.assertRaises(preflight.PreflightError):
                preflight.main(["--input", str(no_ctx)])

    def test_f9d0daf1f_gguf_bounds_duplicate_run_id_and_main_json_validation(self):
        """F-9d0daf1f: bound GGUF string/kv_count/array count/depth, reject duplicate run_id, and validate preflight.main JSON."""
        with tempfile.TemporaryDirectory() as d, _mock_installed_aider(version="0.86.1"):
            tmp = Path(d)

            # 1. Oversized key/value string in _read_gguf_string raises ValueError without allocating huge buffer
            oversized_str_gguf = tmp / "oversized_str.gguf"
            oversized_str_gguf.write_bytes(
                b"GGUF"
                + struct.pack("<IQQ", 3, 0, 1)
                + struct.pack("<Q", preflight.MAX_GGUF_STRING_BYTES + 1)
                + b"x" * 16
            )
            with self.assertRaises(ValueError):
                preflight.read_gguf_chat_template(oversized_str_gguf)

            # Non-seekable stream hitting MAX_GGUF_STRING_BYTES also rejects before reading
            raw_stream = io.BytesIO(struct.pack("<Q", preflight.MAX_GGUF_STRING_BYTES + 1))
            with mock.patch.object(raw_stream, "seekable", return_value=False):
                with self.assertRaises(ValueError):
                    preflight._read_gguf_string(raw_stream, "<Q")

            # 2. Unbounded kv_count raises ValueError immediately
            huge_kv_gguf = tmp / "huge_kv.gguf"
            huge_kv_gguf.write_bytes(b"GGUF" + struct.pack("<IQQ", 3, 0, 10**12))
            with self.assertRaises(ValueError):
                preflight.read_gguf_chat_template(huge_kv_gguf)

            # 3. Unbounded array count raises ValueError immediately
            arr_key = b"tokenizer.ggml.tokens"
            huge_arr_gguf = tmp / "huge_arr.gguf"
            huge_arr_gguf.write_bytes(
                b"GGUF"
                + struct.pack("<IQQ", 3, 0, 1)
                + struct.pack("<Q", len(arr_key))
                + arr_key
                + struct.pack("<IIQ", 9, 8, preflight.MAX_GGUF_ARRAY_COUNT + 1)
            )
            with self.assertRaises(ValueError):
                preflight.read_gguf_chat_template(huge_arr_gguf)

            # 4. Deeply nested _GGUF_TYPE_ARRAY exceeds MAX_GGUF_ARRAY_DEPTH
            nested_depth = preflight.MAX_GGUF_ARRAY_DEPTH + 2
            nested_payload = b"".join(struct.pack("<IIQ", 9, 9, 1) for _ in range(nested_depth)) + struct.pack("<IIQ", 9, 4, 0)
            nested_gguf = tmp / "nested_arr.gguf"
            nested_gguf.write_bytes(
                b"GGUF"
                + struct.pack("<IQQ", 3, 0, 1)
                + struct.pack("<Q", len(arr_key))
                + arr_key
                + nested_payload
            )
            with self.assertRaises(ValueError):
                preflight.read_gguf_chat_template(nested_gguf)

            # 5. Duplicate run_id in list-format validation_runs raises PreflightError
            valid_calls = [{"kind": "result", "prompt_tokens": 1000, "output_tokens": 200}] * 30
            with self.assertRaises(preflight.PreflightError):
                preflight.compute_j2_context_length(
                    [
                        {"run_id": "dup-arm", "calls": valid_calls},
                        {"run_id": "dup-arm", "calls": valid_calls},
                    ]
                )

            # 6. preflight.main() validates JSON structure, required keys, and numeric types with PreflightError
            bad_inputs = [
                "{not valid json",
                json.dumps([1, 2, 3]),
                json.dumps({"quant": "Q8_0", "context_length": 32768, "probe_response": _canned_llama_response()}),
                json.dumps({"arm": "", "quant": "Q8_0", "context_length": 32768, "probe_response": _canned_llama_response()}),
                json.dumps({"arm": "m", "context_length": 32768, "probe_response": _canned_llama_response()}),
                json.dumps({"arm": "m", "quant": "Q8_0", "context_length": 32768}),
                json.dumps({"arm": "m", "quant": "Q8_0", "context_length": "not-an-int", "probe_response": _canned_llama_response()}),
                json.dumps({"arm": "m", "quant": "Q8_0", "context_length": True, "probe_response": _canned_llama_response()}),
                json.dumps(
                    {
                        "arm": "m",
                        "quant": "Q8_0",
                        "context_length": 32768,
                        "probe_response": _canned_llama_response(),
                        "gguf_size_mib": "bad",
                        "kv_cache_mib": 100.0,
                        "peak_vram_mib": 1000.0,
                    }
                ),
            ]
            for idx, payload_txt in enumerate(bad_inputs):
                bad_p = tmp / f"bad_{idx}.json"
                bad_p.write_text(payload_txt, encoding="utf-8")
                with self.assertRaises(preflight.PreflightError, msg=f"bad_inputs[{idx}]"):
                    preflight.main(["--input", str(bad_p)])


class RunnerAndReceiptTests(unittest.TestCase):
    """Tests for `mcptoolshop_rnd.localbuilders.runner` (NB1, F2, F4, F7, F9, F10, D/E, section 7)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.task = workspace.load_task_bank(BANK_JSON)[0]

    def test_builds_exact_aider_command_line_and_pins_examples_as_sys_msg(self):
        with self.assertRaises(runner.RunnerError):
            runner.format_task_prompt("  ")
        with self.assertRaises(runner.RunnerError):
            runner.build_aider_argv(
                served_as="m",
                model_settings_file="s",
                test_cmd="pytest",
                test_file="mcptoolshop_rnd/abmine.py",
                node_id="n",
                llm_history_file="h",
                analytics_log="a",
            )

        # Item 2: prepare_task_history_files creates chat-history.md and input-history owned by builder (0600) in a 0711 directory
        chmod_calls: list[tuple[Path, int]] = []
        chown_calls: list[tuple[Path, str]] = []
        hdir = self.tmp / "work" / "history-t1"
        c_file, i_file = runner.prepare_task_history_files(
            hdir,
            builder_user="builder",
            chmod_fn=lambda p, m: chmod_calls.append((p, m)),
            chown_fn=lambda p, u: chown_calls.append((p, u)),
        )
        self.assertEqual(c_file.name, "chat-history.md")
        self.assertEqual(i_file.name, "input-history")
        self.assertTrue(c_file.is_file())
        self.assertTrue(i_file.is_file())
        self.assertIn((hdir.resolve(), 0o711), chmod_calls)
        self.assertIn((c_file, 0o600), chmod_calls)
        self.assertIn((i_file, 0o600), chmod_calls)
        self.assertEqual(chown_calls, [(c_file, "builder"), (i_file, "builder")])

        # Publisher Item 2 (D-F1, D-F2): model-settings file pins examples_as_sys_msg: true for every candidate
        cards = json.loads(CARD_VALUES_JSON.read_text(encoding="utf-8"))["candidates"]
        for cand in cards:
            cid = cand["candidate"]
            s_path = runner.write_model_settings_file(self.tmp / f"settings-{cid}.yml", cid)
            runner.validate_model_settings_file(s_path)
            self.assertIn("examples_as_sys_msg: true", s_path.read_text(encoding="utf-8"))

        bad_settings = self.tmp / "bad-settings.yml"
        bad_settings.write_text("- name: openai/qwen3.8-27b\n  streaming: false\n", encoding="utf-8")
        with self.assertRaises(runner.RunnerError):
            runner.validate_model_settings_file(bad_settings)
        with self.assertRaises(runner.RunnerError):
            runner.validate_model_settings_file(self.tmp / "nonexistent-settings.yml")
        with self.assertRaises(runner.RunnerError):
            runner.build_aider_argv(
                served_as="qwen3.8-27b",
                model_settings_file=bad_settings,
                test_cmd=self.task.test_cmd,
                test_file=self.task.test_file,
                node_id=self.task.target_node_id,
                llm_history_file="/work/llm-history.md",
                analytics_log="/work/analytics.jsonl",
            )

        good_settings = runner.write_model_settings_file(self.tmp / "good-settings.yml", "qwen3.8-27b")
        argv = runner.build_aider_argv(
            served_as="qwen3.8-27b",
            model_settings_file=good_settings,
            test_cmd=self.task.test_cmd,
            test_file=self.task.test_file,
            node_id=self.task.target_node_id,
            llm_history_file="/work/llm-history.md",
            chat_history_file="/work/chat-history.md",
            input_history_file="/work/input-history",
            analytics_log="/work/analytics.jsonl",
            editable_files=["", "mcptoolshop_rnd/abmine.py"],
        )
        for flag in (
            "--no-stream",
            "--auto-test",
            "--no-auto-commits",
            "--no-gitignore",
            "--yes-always",
            "--no-check-update",
            "--analytics-disable",
            "--no-suggest-shell-commands",
        ):
            self.assertIn(flag, argv)

        def flag_value(flag: str) -> str:
            idx = argv.index(flag)
            return argv[idx + 1]

        self.assertEqual(flag_value("--model"), "openai/qwen3.8-27b")
        self.assertEqual(flag_value("--edit-format"), "diff")
        self.assertEqual(flag_value("--model-settings-file"), str(good_settings))
        self.assertEqual(flag_value("--test-cmd"), self.task.test_cmd)
        self.assertEqual(Path(flag_value("--chat-history-file")).as_posix(), "/work/chat-history.md")
        self.assertEqual(Path(flag_value("--input-history-file")).as_posix(), "/work/input-history")
        self.assertEqual(flag_value("--llm-history-file"), "/work/llm-history.md")
        self.assertEqual(flag_value("--analytics-log"), "/work/analytics.jsonl")
        self.assertEqual(flag_value("--read"), "tests/test_abmine_fa.py")
        self.assertEqual(
            flag_value("--message"),
            f"The test {self.task.target_node_id} fails. Make it pass. Don't change any test file.",
        )
        self.assertEqual(argv[-1], "mcptoolshop_rnd/abmine.py")

        with self.assertRaises(runner.RunnerError):
            runner.build_aider_argv(
                served_as="qwen3.8-27b",
                model_settings_file=good_settings,
                test_cmd=self.task.test_cmd,
                test_file=self.task.test_file,
                node_id=self.task.target_node_id,
                llm_history_file="/work/llm-history.md",
                analytics_log="/work/analytics.jsonl",
                editable_files=["tests/test_abmine_fa.py"],
            )

        # Default use_sudo=True wraps with sudo -u builder -n -- env -i K=V ...
        env = contain.builder_env(proxy_port=18080, home_dir=self.tmp / "home")
        self.assertEqual(env["CUDA_VISIBLE_DEVICES"], "")
        full_cmd = runner.build_aider_command(
            served_as="qwen3.8-27b",
            model_settings_file=good_settings,
            test_cmd=self.task.test_cmd,
            test_file=self.task.test_file,
            node_id=self.task.target_node_id,
            llm_history_file="/work/llm-history.md",
            analytics_log="/work/analytics.jsonl",
            editable_files=["mcptoolshop_rnd/abmine.py"],
            env=env,
        )
        self.assertEqual(full_cmd[:7], ["sudo", "-u", "builder", "-n", "--", "env", "-i"])
        self.assertIn("OPENAI_API_BASE=http://127.0.0.1:18080/v1", full_cmd)
        self.assertIn("CUDA_VISIBLE_DEVICES=", full_cmd)
        self.assertIn("--aider-entrypoint", full_cmd)
        idx_mr = full_cmd.index("--max-reflections")
        self.assertEqual(full_cmd[idx_mr + 1], "29")

    def test_nb1_coder_create_wrapper_and_main_entrypoint(self):
        created_coders = []

        class FakeCoder:
            max_reflections = 3

            @classmethod
            def create(cls, *args, **kwargs):
                inst = cls()
                created_coders.append(inst)
                return inst

        def fake_aider_main(argv):
            coder = FakeCoder.create(argv=argv)
            self.assertEqual(coder.max_reflections, 29)
            return 0

        rc = runner.run_aider_entrypoint(
            ["--model", "openai/m", "--no-stream"],
            max_reflections=29,
            coder_cls=FakeCoder,
            aider_main=fake_aider_main,
        )
        self.assertEqual(rc, 0)
        self.assertEqual(len(created_coders), 1)
        self.assertEqual(created_coders[0].max_reflections, 29)
        self.assertEqual(runner.create_coder_with_reflections(FakeCoder, max_reflections=29).max_reflections, 29)

        with mock.patch.object(runner, "run_aider_entrypoint", return_value=0) as mocked_ep:
            self.assertEqual(
                runner.main(["--aider-entrypoint", "--max-reflections", "29", "--", "--model", "openai/m"]),
                0,
            )
            mocked_ep.assert_called_once_with(["--model", "openai/m"], max_reflections=29)

        for bad_cli in (
            [],
            ["--aider-entrypoint", "--ignored", "--", "--model", "openai/m"],
            ["--aider-entrypoint", "--max-reflections"],
            ["--aider-entrypoint", "--max-reflections", "abc", "--", "--model", "openai/m"],
            ["--aider-entrypoint", "--max-reflections", "-1", "--", "--model", "openai/m"],
            ["--aider-entrypoint", "--max-reflections", "29"],
        ):
            with self.assertRaises(runner.RunnerError, msg=f"bad_cli={bad_cli!r}"):
                runner.main(bad_cli)

    def _make_stub_venv_install_cmd(
        self,
        *,
        python_version: str = "Python 3.12.8",
        assert_not_precreated: bool = True,
        require_bank_freeze: bool = False,
        tag: str = "default",
    ) -> str:
        """Build a stub `install` command that names `{venv}`, verifies `{venv}` was NOT pre-created, and builds `{venv}/bin/python` itself."""
        safe_tag = f"{tag}_{python_version}".replace(" ", "_")
        helper_script = self.tmp / f"make_stub_venv_{safe_tag}.py"
        py_posix = Path(sys.executable).as_posix()
        vpy_code = (
            f"#!{py_posix}\n"
            "import subprocess, sys\n"
            "if sys.argv[1:] in (['--version'], ['-V']):\n"
            f"    sys.stdout.write({python_version!r} + '\\n')\n"
            "    sys.exit(0)\n"
            f"sys.exit(subprocess.call([{py_posix!r}, *sys.argv[1:]]))\n"
        )
        helper_script.write_text(
            "import os, pathlib, sys\n"
            "vdir = pathlib.Path(sys.argv[1])\n"
            f"if {assert_not_precreated!r}:\n"
            "    assert not vdir.exists(), f'venv was pre-created before install: {vdir}'\n"
            "assert str(vdir.resolve()) == os.environ['UV_PROJECT_ENVIRONMENT']\n"
            "assert str(vdir.resolve()) == os.environ['VIRTUAL_ENV']\n"
            "assert 'PIP_NO_INDEX' not in os.environ and 'HTTP_PROXY' not in os.environ\n"
            f"if {require_bank_freeze!r}:\n"
            "    bdir = pathlib.Path(sys.argv[2])\n"
            "    assert (bdir / 'aspire-si-freeze.txt').is_file()\n"
            "vbin = vdir / 'bin'\n"
            "vbin.mkdir(parents=True, exist_ok=True)\n"
            "(vdir / 'stub_installed.txt').write_text('ok', encoding='utf-8')\n"
            "vpy = vbin / 'python'\n"
            f"vpy.write_text({vpy_code!r}, encoding='utf-8', newline='\\n')\n"
            "os.chmod(vpy, 0o755)\n",
            encoding="utf-8",
            newline="\n",
        )
        if require_bank_freeze:
            return f'"{sys.executable}" "{helper_script}" "{{venv}}" "{{bank}}"'
        return f'"{sys.executable}" "{helper_script}" "{{venv}}"'

    def test_default_sudo_builder_refusal_timeouts_and_end_to_end_receipt(self):
        mini_repo = self.tmp / "mini_repo"
        (mini_repo / "mcptoolshop_rnd").mkdir(parents=True)
        (mini_repo / "mcptoolshop_rnd" / "abmine.py").write_text("x = 1\n", encoding="utf-8")
        env = workspace.git_env(self.tmp / "ghome")
        subprocess.run(["git", "init", "-q"], cwd=str(mini_repo), env=env, check=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=str(mini_repo), env=env, check=True)
        subprocess.run(["git", "config", "user.email", "t@localhost"], cwd=str(mini_repo), env=env, check=True)
        subprocess.run(["git", "add", "-A"], cwd=str(mini_repo), env=env, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "p"], cwd=str(mini_repo), env=env, check=True)
        parent_sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=str(mini_repo), env=env, capture_output=True, text=True, check=True
        ).stdout.strip()

        task = workspace.TaskSpec.from_dict(
            {
                "id": "mini-task",
                "parent_commit": parent_sha,
                "test_file": self.task.test_file,
                "target_node_id": self.task.target_node_id,
                "twin_node_id": self.task.twin_nodes[0],
                "test_cmd": self.task.test_cmd,
                "install": self._make_stub_venv_install_cmd(tag="mini"),
                "allowed_paths": ["mcptoolshop_rnd/abmine.py"],
                "baseline": self.task.baseline,
                "scrubbed_test_path": self.task.scrubbed_test_path,
                "twin_test_path": self.task.twin_test_path,
            }
        )

        with _StubLlamaServer() as stub, _mock_installed_aider(version="0.86.1"):
            receipt_path = self.tmp / "receipts" / "r1.json"
            settings_file = self.tmp / "model-settings.yml"

            run_cfg = runner.RunTaskConfig(
                source_repo=mini_repo,
                task=task,
                candidate_config_path=CARD_VALUES_JSON,
                candidate="qwen3.8-27b",
                model_settings_file=settings_file,
                served_as="qwen3.8-27b",
                model_tag="qwen3.8:27b-q8_0",
                model_digest="sha256:aaee06c39dcf",
                aider_version=proxy.PINNED_AIDER_VERSION,
                upstream_url=stub.url,
                work_root=self.tmp / "work",
                receipt_path=receipt_path,
                machine_line={"gpu": "NVIDIA A100-SXM4-40GB"},
            )
            # R&D Blocking 3: use_sudo_builder defaults to True, and non-test run with False is refused
            self.assertTrue(run_cfg.use_sudo_builder)
            uncontained_cfg = runner.RunTaskConfig(
                source_repo=mini_repo,
                task=task,
                candidate_config_path=CARD_VALUES_JSON,
                candidate="qwen3.8-27b",
                model_settings_file=settings_file,
                served_as="qwen3.8-27b",
                model_tag="qwen3.8:27b-q8_0",
                model_digest="sha256:aaee06c39dcf",
                aider_version=proxy.PINNED_AIDER_VERSION,
                upstream_url=stub.url,
                work_root=self.tmp / "work-uncontained",
                receipt_path=self.tmp / "receipts" / "uncontained.json",
                machine_line={"gpu": "NVIDIA A100-SXM4-40GB"},
                use_sudo_builder=False,
            )
            with self.assertRaises(runner.RunnerError):
                runner.run_single_task(uncontained_cfg)

            # Wrong Aider version in config or installed Aider refuses the run
            bad_ver_cfg = runner.RunTaskConfig(
                source_repo=mini_repo,
                task=task,
                candidate_config_path=CARD_VALUES_JSON,
                candidate="qwen3.8-27b",
                model_settings_file=settings_file,
                served_as="qwen3.8-27b",
                model_tag="qwen3.8:27b-q8_0",
                model_digest="sha256:aaee06c39dcf",
                aider_version="0.85.0",
                upstream_url=stub.url,
                work_root=self.tmp / "work-bad-ver",
                receipt_path=self.tmp / "receipts" / "bad_ver.json",
                machine_line={"gpu": "NVIDIA A100-SXM4-40GB"},
            )
            with self.assertRaises(runner.RunnerError):
                runner.run_single_task(bad_ver_cfg)

            with _mock_installed_aider(version="0.85.0"):
                with self.assertRaises(runner.RunnerError):
                    runner.run_single_task(run_cfg)

            def fake_aider_runner(cmd: list[str], ws_dir: Path, run_env: dict[str, str]) -> int:
                self.assertEqual(cmd[:7], ["sudo", "-u", "builder", "-n", "--", "env", "-i"])
                # Item 2: Verify the two history files were created before launching Aider
                expected_hdir = run_cfg.work_root / f"history-{task.id}"
                self.assertTrue((expected_hdir / "chat-history.md").is_file())
                self.assertTrue((expected_hdir / "input-history").is_file())
                api_base = run_env["OPENAI_API_BASE"]
                _post_json(f"{api_base}/chat/completions", {"messages": [{"role": "user", "content": "turn 1"}]})
                _post_json(
                    f"{api_base}/chat/completions",
                    {
                        "messages": [
                            {"role": "user", "content": "repo"},
                            {"role": "assistant", "content": "Ok."},
                            {"role": "user", "content": "turn 1"},
                            {"role": "assistant", "content": "Fixed the bug."},
                            {"role": "user", "content": "turn 2"},
                        ]
                    },
                )
                alog = run_cfg.work_root / f"analytics-{task.id}.jsonl"
                alog.write_text(
                    "\n".join(
                        [
                            "",
                            "{bad",
                            "[]",
                            json.dumps({"event": "message_send", "properties": {"num_malformed_responses": 1}}),
                            json.dumps({"event": "edit_failed", "properties": {"failed": True}}),
                            json.dumps({"event": "auto_test_reflection", "properties": {}}),
                        ]
                    )
                    + "\n",
                    encoding="utf-8",
                )
                return 0

            receipt = runner.run_single_task(
                run_cfg,
                aider_runner=fake_aider_runner,
                scorer_fn=lambda t, p: {"task_id": t.id, "passed": True, "correct": True, "reasons": []},
            )

            self.assertEqual(receipt["aider_version"], "0.86.1")
            self.assertIs(receipt["synthetic_strings_verified"], True)
            self.assertEqual(receipt["tool_calls"], {"total": 2, "malformed": 1, "failed": 1})
            self.assertEqual(receipt["retries"], 1)
            self.assertEqual(receipt["transforms"], ["reattach_thinking"])
            self.assertEqual(receipt["reattach_thinking"]["reattached"], 1)
            self.assertEqual(receipt["reattach_thinking"]["synthetic"], 1)
            self.assertEqual(receipt["reattach_thinking"]["mismatch"], 0)

            # R&D Blocking 6: Aider timeout writes failed receipt with reason 'aider_timeout'
            timeout_aider_cfg = runner.RunTaskConfig(
                source_repo=mini_repo,
                task=task,
                candidate_config_path=CARD_VALUES_JSON,
                candidate="qwen3.8-27b",
                model_settings_file=settings_file,
                served_as="qwen3.8-27b",
                model_tag="qwen3.8:27b-q8_0",
                model_digest="sha256:aaee06c39dcf",
                aider_version=proxy.PINNED_AIDER_VERSION,
                upstream_url=stub.url,
                work_root=self.tmp / "work-aider-to",
                receipt_path=self.tmp / "receipts" / "r_aider_to.json",
                machine_line={"gpu": "NVIDIA A100-SXM4-40GB"},
            )
            r_aider_to = runner.run_single_task(
                timeout_aider_cfg,
                aider_runner=lambda c, w, e: (_ for _ in ()).throw(
                    subprocess.TimeoutExpired(cmd=c, timeout=930)
                ),
            )
            self.assertFalse(r_aider_to["correct"])
            self.assertEqual(r_aider_to["grade"]["reasons"], ["aider_timeout"])
            self.assertTrue(timeout_aider_cfg.receipt_path.is_file())

            # R&D Blocking 6: Score timeout writes failed receipt with reason 'score_timeout'
            timeout_score_cfg = runner.RunTaskConfig(
                source_repo=mini_repo,
                task=task,
                candidate_config_path=CARD_VALUES_JSON,
                candidate="qwen3.8-27b",
                model_settings_file=settings_file,
                served_as="qwen3.8-27b",
                model_tag="qwen3.8:27b-q8_0",
                model_digest="sha256:aaee06c39dcf",
                aider_version=proxy.PINNED_AIDER_VERSION,
                upstream_url=stub.url,
                work_root=self.tmp / "work-score-to",
                receipt_path=self.tmp / "receipts" / "r_score_to.json",
                machine_line={"gpu": "NVIDIA A100-SXM4-40GB"},
            )
            r_score_to = runner.run_single_task(
                timeout_score_cfg,
                aider_runner=lambda c, w, e: 0,
                scorer_fn=lambda t, p: (_ for _ in ()).throw(
                    subprocess.TimeoutExpired(cmd=["pytest"], timeout=300)
                ),
            )
            self.assertFalse(r_score_to["correct"])
            self.assertEqual(r_score_to["grade"]["reasons"], ["score_timeout"])
            self.assertTrue(timeout_score_cfg.receipt_path.is_file())

        # Receipt validation errors
        for bad_mod in (
            lambda r: r.pop("task_id"),
            lambda r: r.update({"aider_version": "0.85.0"}),
            lambda r: r.update({"synthetic_strings_verified": False}),
            lambda r: r.update({"install_cmd": 123}),
            lambda r: r.update({"install_exit_code": "0"}),
            lambda r: r.update({"pip_freeze_sha256": "short"}),
            lambda r: r.update({"generations_sha256": "short"}),
            lambda r: r.update({"injected": "not-dict"}),
            lambda r: r.update({"injected": {"sampling": {}}}),
            lambda r: r.update({"cap_hits": "not-dict"}),
        ):
            copy_r = json.loads(json.dumps(receipt))
            bad_mod(copy_r)
            with self.assertRaises(runner.RunnerError):
                runner.validate_receipt(copy_r)

    def test_chown_fallback_raises_on_vm_and_proxy_files_are_0600(self):
        """Items 2 & 3: prepare_task_history_files raises on VM when chown fails, and proxy files in work_root are written 0600."""
        # Item 2: On the VM (allow_uncontained=False), any chown failure in prepare_task_history_files raises RunnerError
        for exc in (LookupError("unknown user: builder"), PermissionError("operation not permitted"), OSError("failed")):
            with mock.patch.object(runner.shutil, "chown", side_effect=exc):
                with self.assertRaises(runner.RunnerError):
                    runner.prepare_task_history_files(self.tmp / "vm-history")

        # Item 3: ProxyState writes generations.jsonl with mode 0600 on init and on append
        chmod_records: list[tuple[Path, int]] = []
        orig_chmod = os.chmod

        def tracking_chmod(p, mode, *args, **kwargs):
            chmod_records.append((Path(p).resolve(), mode))
            return orig_chmod(p, mode, *args, **kwargs)

        gen_file = self.tmp / "work" / "generations-t1.jsonl"
        with _StubLlamaServer() as stub, mock.patch.object(proxy.os, "chmod", side_effect=tracking_chmod):
            st = proxy.ProxyState(
                upstream_url=stub.url,
                config=CANDIDATE_CONFIG_JSON,
                generations_path=gen_file,
            )
            self.assertIn((gen_file.resolve(), 0o600), chmod_records)
            chmod_records.clear()
            status, _ = st.handle_completion(
                "/v1/chat/completions",
                {"messages": [{"role": "user", "content": "hi"}]},
            )
            self.assertEqual(status, 200)
            self.assertIn((gen_file.resolve(), 0o600), chmod_records)

    def test_per_task_environment_setup_with_stub_install_command_and_setup_failed(self):
        """Item 4: Per-task venv setup at work_root/venv-<task>, {venv} & {bank} filled, receipt records install & python_version fields, and failed install ends as setup_failed."""
        mini_repo = self.tmp / "mini_repo_venv"
        (mini_repo / "mcptoolshop_rnd").mkdir(parents=True)
        (mini_repo / "mcptoolshop_rnd" / "abmine.py").write_text("x = 1\n", encoding="utf-8")
        env = workspace.git_env(self.tmp / "ghome_venv")
        subprocess.run(["git", "init", "-q"], cwd=str(mini_repo), env=env, check=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=str(mini_repo), env=env, check=True)
        subprocess.run(["git", "config", "user.email", "t@localhost"], cwd=str(mini_repo), env=env, check=True)
        subprocess.run(["git", "add", "-A"], cwd=str(mini_repo), env=env, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "p"], cwd=str(mini_repo), env=env, check=True)
        parent_sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=str(mini_repo), env=env, capture_output=True, text=True, check=True
        ).stdout.strip()

        fake_bank_dir = self.tmp / "locked_bank"
        fake_bank_dir.mkdir(parents=True, exist_ok=True)
        (fake_bank_dir / "aspire-si-freeze.txt").write_text("pytest==8.3.3\n", encoding="utf-8")

        # Stub install command uses both {venv} and {bank} placeholders, verifies {venv} was NOT pre-created,
        # builds {venv}/bin/python (reporting Python 3.12.8), and verifies:
        # 1) UV_PROJECT_ENVIRONMENT and VIRTUAL_ENV point at work_root/venv-<task>
        # 2) network/index restrictions (PIP_NO_INDEX, HTTP_PROXY) are NOT set for root setup
        stub_install_template = self._make_stub_venv_install_cmd(
            python_version="Python 3.12.8",
            assert_not_precreated=True,
            require_bank_freeze=True,
            tag="venv-ok",
        )
        task_ok = workspace.TaskSpec.from_dict(
            {
                "id": "venv-ok",
                "parent_commit": parent_sha,
                "test_file": self.task.test_file,
                "target_node_id": self.task.target_node_id,
                "twin_node_id": self.task.twin_nodes[0],
                "test_cmd": "env PYTHONPATH=src {venv}/bin/python -m pytest -p no:xdist -q -o addopts= tests/test_abmine_fa.py",
                "suite_cmd": "env PYTHONPATH=src {venv}/bin/python -m pytest -p no:xdist -q -o addopts=",
                "install": stub_install_template,
                "allowed_paths": ["mcptoolshop_rnd/abmine.py"],
                "baseline": self.task.baseline,
                "scrubbed_test_path": self.task.scrubbed_test_path,
                "twin_test_path": self.task.twin_test_path,
            },
            bank_dir=fake_bank_dir,
        )

        work_ok = self.tmp / "work-venv-ok"
        receipt_ok_path = self.tmp / "receipts" / "r_venv_ok.json"
        settings_file = self.tmp / "model-settings-venv.yml"

        captured_aider_cmd: list[str] = []
        captured_aider_env: dict[str, str] = {}
        captured_score_venv: list[str] = []

        with _StubLlamaServer() as stub, _mock_installed_aider(version="0.86.1"):
            cfg_ok = runner.RunTaskConfig(
                source_repo=mini_repo,
                task=task_ok,
                candidate_config_path=CARD_VALUES_JSON,
                candidate="qwen3.8-27b",
                model_settings_file=settings_file,
                served_as="qwen3.8-27b",
                model_tag="qwen3.8:27b-q8_0",
                model_digest="sha256:aaee06c39dcf",
                aider_version=proxy.PINNED_AIDER_VERSION,
                upstream_url=stub.url,
                work_root=work_ok,
                receipt_path=receipt_ok_path,
                machine_line={"gpu": "NVIDIA A100-SXM4-40GB"},
            )

            def fake_aider_ok(cmd: list[str], ws_dir: Path, run_env: dict[str, str]) -> int:
                captured_aider_cmd.extend(cmd)
                captured_aider_env.update(run_env)
                # Stub install ran BEFORE Aider and created work_root/venv-venv-ok
                expected_venv = work_ok.resolve() / "venv-venv-ok"
                self.assertTrue((expected_venv / "stub_installed.txt").is_file())
                return 0

            def fake_run_pytest_and_score(task_arg, ws_dir_arg, pre_hashes_arg, **kwargs):
                captured_score_venv.append(str(kwargs.get("venv_dir")))
                # Workspace git status is completely clean (venv is outside workspace)
                reasons = score.check_workspace_integrity(
                    ws_dir_arg,
                    pre_hashes_arg,
                    task_arg.allowed_paths,
                    env=kwargs.get("env"),
                )
                self.assertEqual(reasons, [])
                return {
                    "task_id": task_arg.id,
                    "passed": True,
                    "correct": True,
                    "reasons": [],
                    "reason": "",
                    "counts": {"passed": 10, "failed": 0, "errors": 0, "skipped": 0, "xfail": 0},
                    "baseline": dict(task_arg.baseline),
                    "target_nodes": list(task_arg.target_nodes),
                    "twin_nodes": list(task_arg.twin_nodes),
                }

            chmod_calls: list[tuple[Path, int]] = []
            orig_chmod = os.chmod

            def record_chmod(p, mode, *args, **kwargs):
                chmod_calls.append((Path(p).resolve(), mode))
                return orig_chmod(p, mode, *args, **kwargs)

            with (
                mock.patch.object(runner, "run_pytest_and_score", side_effect=fake_run_pytest_and_score),
                mock.patch.object(runner.os, "chmod", side_effect=record_chmod),
            ):
                receipt_ok = runner.run_single_task(cfg_ok, aider_runner=fake_aider_ok)

            expected_venv_dir = work_ok.resolve() / "venv-venv-ok"
            expected_venv_py = str(runner.venv_python_path(expected_venv_dir))
            self.assertTrue(expected_venv_dir.is_dir())
            self.assertTrue(Path(expected_venv_py).is_file())

            # Venv is outside workspace, readable/executable by builder (0755/0644), and not group/world writable
            self.assertIn((expected_venv_dir, 0o755), chmod_calls)
            self.assertIn(((expected_venv_dir / "stub_installed.txt").resolve(), 0o644), chmod_calls)
            self.assertIn((receipt_ok_path.resolve(), 0o600), chmod_calls)

            # Aider's --test-cmd has {venv} filled and preserves env PYTHONPATH=src ... -o addopts= byte for byte
            idx_tc = captured_aider_cmd.index("--test-cmd")
            self.assertEqual(
                captured_aider_cmd[idx_tc + 1],
                f"env PYTHONPATH=src {expected_venv_dir}/bin/python -m pytest -p no:xdist -q -o addopts= tests/test_abmine_fa.py",
            )
            self.assertEqual(captured_aider_env["VIRTUAL_ENV"], str(expected_venv_dir))
            self.assertTrue(captured_aider_env["PATH"].startswith(str(contain.venv_bin_dir(expected_venv_dir))))
            self.assertEqual(captured_score_venv, [str(expected_venv_dir)])

            # Receipt records filled install_cmd, install_exit_code == 0, 64-char pip_freeze_sha256, and venv_python_version
            expected_filled_install = stub_install_template.replace("{venv}", str(expected_venv_dir)).replace(
                "{bank}", str(fake_bank_dir)
            )
            self.assertEqual(receipt_ok["install_cmd"], expected_filled_install)
            self.assertEqual(receipt_ok["install_exit_code"], 0)
            self.assertIsInstance(receipt_ok["pip_freeze_sha256"], str)
            self.assertEqual(len(receipt_ok["pip_freeze_sha256"]), 64)
            self.assertEqual(receipt_ok["venv_python_version"], "Python 3.12.8")
            self.assertEqual(receipt_ok["python_version"], "Python 3.12.8")
            self.assertEqual(receipt_ok["pins"]["install_cmd"], expected_filled_install)
            self.assertEqual(receipt_ok["pins"]["install_exit_code"], 0)
            self.assertEqual(receipt_ok["pins"]["pip_freeze_sha256"], receipt_ok["pip_freeze_sha256"])
            self.assertEqual(receipt_ok["pins"]["venv_python_version"], "Python 3.12.8")

            # Failing stub install command ends the task as setup_failed, with no Aider run and no score
            stub_install_fail = (
                f'"{sys.executable}" -c "import sys; _ = r\'{{venv}}\'; sys.stderr.write(\'broken lockfile\\n\'); sys.exit(17)"'
            )
            task_fail = workspace.TaskSpec.from_dict(
                {
                    "id": "venv-fail",
                    "parent_commit": parent_sha,
                    "test_file": self.task.test_file,
                    "target_node_id": self.task.target_node_id,
                    "twin_node_id": self.task.twin_nodes[0],
                    "test_cmd": "pytest tests/test_abmine_fa.py",
                    "install": stub_install_fail,
                    "allowed_paths": ["mcptoolshop_rnd/abmine.py"],
                    "baseline": self.task.baseline,
                    "scrubbed_test_path": self.task.scrubbed_test_path,
                    "twin_test_path": self.task.twin_test_path,
                }
            )
            work_fail = self.tmp / "work-venv-fail"
            receipt_fail_path = self.tmp / "receipts" / "r_venv_fail.json"
            cfg_fail = runner.RunTaskConfig(
                source_repo=mini_repo,
                task=task_fail,
                candidate_config_path=CARD_VALUES_JSON,
                candidate="qwen3.8-27b",
                model_settings_file=settings_file,
                served_as="qwen3.8-27b",
                model_tag="qwen3.8:27b-q8_0",
                model_digest="sha256:aaee06c39dcf",
                aider_version=proxy.PINNED_AIDER_VERSION,
                upstream_url=stub.url,
                work_root=work_fail,
                receipt_path=receipt_fail_path,
                machine_line={"gpu": "NVIDIA A100-SXM4-40GB"},
            )

            aider_called = False
            scorer_called = False

            def should_not_run_aider(*args, **kwargs):
                nonlocal aider_called
                aider_called = True
                return 0

            def should_not_run_scorer(*args, **kwargs):
                nonlocal scorer_called
                scorer_called = True
                return {}

            receipt_fail = runner.run_single_task(
                cfg_fail,
                aider_runner=should_not_run_aider,
                scorer_fn=should_not_run_scorer,
            )
            self.assertFalse(aider_called)
            self.assertFalse(scorer_called)
            self.assertFalse(receipt_fail["correct"])
            self.assertEqual(receipt_fail["status"], "setup_failed")
            self.assertEqual(receipt_fail["grade"]["status"], "setup_failed")
            self.assertEqual(receipt_fail["grade"]["reason"], "setup_failed")
            self.assertEqual(receipt_fail["grade"]["reasons"], ["setup_failed"])
            self.assertEqual(receipt_fail["call_count"], 0)
            self.assertEqual(
                receipt_fail["install_cmd"],
                stub_install_fail.replace("{venv}", str(work_fail.resolve() / "venv-venv-fail")),
            )
            self.assertEqual(receipt_fail["install_exit_code"], 17)
            self.assertIsNone(receipt_fail["pip_freeze_sha256"])
            self.assertIsNone(receipt_fail["venv_python_version"])

            with self.assertRaises(runner.RunnerError):
                runner.setup_task_venv(task_ok, work_ok, work_ok)

    def test_bank_command_contract_placeholders_suite_cmd_and_exported_entry_end_to_end(self):
        """Bank command contract: {venv} & {bank} filling with zero rewriting, suite_cmd + --junitxml with stub, and exported bank entry end-to-end."""
        # 1. Placeholder filling for both {venv} and {bank} across aspire-si, interlock, and role-set commands
        venv_str = "/root/j2/work/venv-aspire-si-1294984713"
        bank_str = "/root/j2/bank"

        aspire_install = "python3.12 -m venv {venv} && {venv}/bin/pip install -q -r {bank}/aspire-si-freeze.txt"
        aspire_test = (
            "env OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 {venv}/bin/python -m pytest "
            "-p no:xdist -q -p no:randomly "
            "tests/test_critic_heads.py::TestTraining::test_a_head_does_not_depend_on_the_heads_trained_before_it"
        )
        aspire_suite = "env OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 {venv}/bin/python -m pytest -p no:xdist -q -p no:randomly"

        self.assertEqual(
            runner.resolve_test_cmd_for_venv(aspire_install, venv_str, bank_dir=bank_str),
            f"python3.12 -m venv {venv_str} && {venv_str}/bin/pip install -q -r {bank_str}/aspire-si-freeze.txt",
        )
        self.assertEqual(
            runner.resolve_test_cmd_for_venv(aspire_test, venv_str, bank_dir=bank_str),
            f"env OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 {venv_str}/bin/python -m pytest "
            "-p no:xdist -q -p no:randomly "
            "tests/test_critic_heads.py::TestTraining::test_a_head_does_not_depend_on_the_heads_trained_before_it",
        )
        self.assertEqual(
            runner.resolve_test_cmd_for_venv(aspire_suite, venv_str, bank_dir=bank_str),
            f"env OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 {venv_str}/bin/python -m pytest -p no:xdist -q -p no:randomly",
        )

        interlock_venv = "/root/j2/work/venv-interlock-5488ec7c70"
        interlock_install = "UV_PROJECT_ENVIRONMENT={venv} uv sync --frozen --python 3.12"
        interlock_test = (
            "env PYTHONPATH=src {venv}/bin/python -m pytest -p no:xdist -q -o addopts= "
            "tests/test_target.py::test_the_live_runner_returns_the_child_stdout"
        )
        interlock_suite = "env PYTHONPATH=src {venv}/bin/python -m pytest -p no:xdist -q -o addopts="

        self.assertEqual(
            runner.resolve_test_cmd_for_venv(interlock_install, interlock_venv, bank_dir=bank_str),
            f"UV_PROJECT_ENVIRONMENT={interlock_venv} uv sync --frozen --python 3.12",
        )
        self.assertEqual(
            runner.resolve_test_cmd_for_venv(interlock_test, interlock_venv, bank_dir=bank_str),
            f"env PYTHONPATH=src {interlock_venv}/bin/python -m pytest -p no:xdist -q -o addopts= "
            "tests/test_target.py::test_the_live_runner_returns_the_child_stdout",
        )
        self.assertEqual(
            runner.resolve_test_cmd_for_venv(interlock_suite, interlock_venv, bank_dir=bank_str),
            f"env PYTHONPATH=src {interlock_venv}/bin/python -m pytest -p no:xdist -q -o addopts=",
        )

        # Commands without placeholders are never rewritten (no pytest/python prefix rewriting)
        self.assertEqual(runner.resolve_test_cmd_for_venv("pytest -q", interlock_venv), "pytest -q")
        self.assertEqual(runner.resolve_test_cmd_for_venv("python -m pytest -q", interlock_venv), "python -m pytest -q")
        with self.assertRaises(runner.RunnerError):
            runner.resolve_test_cmd_for_venv("{venv}/bin/python -m pytest", None)
        with self.assertRaises(runner.RunnerError):
            runner.resolve_test_cmd_for_venv("pip install -r {bank}/freeze.txt", interlock_venv, bank_dir=None)

        # 2. End-to-end test loading one task entry in the bank's exact shape (interlock-5488ec7c70, with companion)
        #    and running it through TaskSpec, build_workspace, setup_task_venv, and scorer's suite_cmd + --junitxml
        src_repo = self.tmp / "interlock_repo"
        (src_repo / "src" / "switchyard" / "harness").mkdir(parents=True)
        (src_repo / "tests").mkdir(parents=True)
        (src_repo / "src" / "switchyard" / "harness" / "e4b.py").write_text("x = 1\n", encoding="utf-8")
        (src_repo / "src" / "switchyard" / "harness" / "ollama_serve.py").write_text("y = 2\n", encoding="utf-8")
        (src_repo / "tests" / "test_e4b.py").write_text(
            "def test_old_parent_companion():\n    assert False\n", encoding="utf-8"
        )
        g_env = workspace.git_env(self.tmp / "ghome_bank")
        subprocess.run(["git", "init", "-q"], cwd=str(src_repo), env=g_env, check=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=str(src_repo), env=g_env, check=True)
        subprocess.run(["git", "config", "user.email", "t@localhost"], cwd=str(src_repo), env=g_env, check=True)
        subprocess.run(["git", "add", "-A"], cwd=str(src_repo), env=g_env, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "parent"], cwd=str(src_repo), env=g_env, check=True)
        parent_sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=str(src_repo), env=g_env, capture_output=True, text=True, check=True
        ).stdout.strip()

        export_bank_dir = self.tmp / "j2-bank-export"
        task_subdir = export_bank_dir / "interlock-5488ec7c70"
        (task_subdir / "companion" / "tests").mkdir(parents=True)
        scrubbed_content = (
            "def test_the_live_runner_returns_the_child_stdout():\n    assert True\n\n"
            "def test_read_git_refuses_a_runner_that_captured_nothing():\n    assert True\n"
        )
        twin_content = "def test_capture_run_returns_text_stdout_and_exit_code():\n    assert True\n"
        companion_content = "def test_companion_from_bank():\n    assert 2 + 2 == 4\n"

        (task_subdir / "test_target.py").write_text(scrubbed_content, encoding="utf-8", newline="\n")
        (task_subdir / "test_twin.py").write_text(twin_content, encoding="utf-8", newline="\n")
        (task_subdir / "companion" / "tests" / "test_e4b.py").write_text(
            companion_content, encoding="utf-8", newline="\n"
        )

        # Stub runner script that verifies suite_cmd flags + root-owned scorer plugin and emits signed events
        stub_suite_script = self.tmp / "stub_suite_runner.py"
        stub_argv_record = self.tmp / "stub_suite_argv.json"
        stub_suite_script.write_text(
            "import hashlib, hmac, json, os, pathlib, sys\n"
            f"record_path = pathlib.Path({str(stub_argv_record)!r})\n"
            "assert sys.argv[-2:] == ['-p', '_mcptoolshop_score_plugin'], f'missing scorer plugin args: {sys.argv}'\n"
            "token = sys.stdin.readline().strip().encode('utf-8')\n"
            "marker = os.environ['MCPTOOLSHOP_SCORE_MARKER']\n"
            "record_path.write_text(json.dumps({\n"
            "    'argv': sys.argv[1:],\n"
            "    'pythonpath': os.environ.get('PYTHONPATH'),\n"
            "}), encoding='utf-8')\n"
            "nodes = (\n"
            "    [f'tests/test_suite.py::test_base_{i}' for i in range(543)]\n"
            "    + [f'tests/test_suite.py::test_skip_{i}' for i in range(6)]\n"
            "    + [\n"
            "        'tests/test_target.py::test_the_live_runner_returns_the_child_stdout',\n"
            "        'tests/test_target.py::test_read_git_refuses_a_runner_that_captured_nothing',\n"
            "        'tests/test_twin.py::test_capture_run_returns_text_stdout_and_exit_code',\n"
            "    ]\n"
            ")\n"
            "seq = 0\n"
            "def emit(ev_type, payload):\n"
            "    global seq\n"
            "    seq += 1\n"
            "    body = json.dumps({'seq': seq, 'type': ev_type, **payload}, sort_keys=True, separators=(',', ':'))\n"
            "    mac = hmac.new(token, body.encode('utf-8'), hashlib.sha256).hexdigest()\n"
            "    sys.stdout.write(f'{marker} {mac} {body}\\n')\n"
            "emit('session_start', {})\n"
            "emit('collection_finish', {'collected': nodes, 'count': len(nodes)})\n"
            "for nid in nodes:\n"
            "    if 'test_skip_' in nid:\n"
            "        emit('test_phase', {'nodeid': nid, 'when': 'setup', 'outcome': 'skipped', 'wasxfail': False})\n"
            "    else:\n"
            "        for when in ('setup', 'call', 'teardown'):\n"
            "            emit('test_phase', {'nodeid': nid, 'when': when, 'outcome': 'passed', 'wasxfail': False})\n"
            "emit('session_finish', {'exitstatus': 0, 'testscollected': len(nodes), 'testsfailed': 0})\n",
            encoding="utf-8",
        )

        exported_entry = {
            "id": "interlock-5488ec7c70",
            "repo": "interlock",
            "repo_url": "https://github.com/mcp-tool-shop-org/interlock",
            "parent_commit": parent_sha,
            "fix_commit": "5488ec7c70d9ee9ddfb19e95be7397412b07238b",
            "test_file": "tests/test_target.py",
            "target_nodes": [
                "tests/test_target.py::test_the_live_runner_returns_the_child_stdout",
                "tests/test_target.py::test_read_git_refuses_a_runner_that_captured_nothing",
            ],
            "twin_nodes": [
                "tests/test_twin.py::test_capture_run_returns_text_stdout_and_exit_code",
            ],
            "scrubbed_test_path": "interlock-5488ec7c70/test_target.py",
            "twin_test_path": "interlock-5488ec7c70/test_twin.py",
            "companion_tests": [
                {
                    "path": "tests/test_e4b.py",
                    "file": "interlock-5488ec7c70/companion/tests/test_e4b.py",
                }
            ],
            "allowed_paths": [
                "src/switchyard/harness/e4b.py",
                "src/switchyard/harness/ollama_serve.py",
            ],
            "baseline": {
                "passed": 543,
                "skipped": 6,
                "xfail": 0,
            },
            "install": "UV_PROJECT_ENVIRONMENT={venv} uv sync --frozen --python 3.12",
            "test_cmd": (
                "env PYTHONPATH=src {venv}/bin/python -m pytest -p no:xdist -q -o addopts= "
                "tests/test_target.py::test_the_live_runner_returns_the_child_stdout "
                "tests/test_target.py::test_read_git_refuses_a_runner_that_captured_nothing"
            ),
            "suite_cmd": "env PYTHONPATH=src {venv}/bin/python -m pytest -p no:xdist -q -o addopts=",
            "difficulty": "multi_file",
        }
        bank_file = export_bank_dir / "bank.json"
        bank_file.write_text(json.dumps({"tasks": [exported_entry]}, indent=2), encoding="utf-8")

        loaded_tasks = workspace.load_task_bank(bank_file)
        self.assertEqual(len(loaded_tasks), 1)
        spec = loaded_tasks[0]
        self.assertEqual(spec.id, "interlock-5488ec7c70")
        self.assertEqual(spec.repo, "interlock")
        self.assertEqual(spec.repo_url, "https://github.com/mcp-tool-shop-org/interlock")
        self.assertEqual(spec.fix_commit, "5488ec7c70d9ee9ddfb19e95be7397412b07238b")
        self.assertEqual(spec.install_cmd, "UV_PROJECT_ENVIRONMENT={venv} uv sync --frozen --python 3.12")
        self.assertEqual(spec.install, "UV_PROJECT_ENVIRONMENT={venv} uv sync --frozen --python 3.12")
        self.assertEqual(spec.suite_cmd, "env PYTHONPATH=src {venv}/bin/python -m pytest -p no:xdist -q -o addopts=")
        self.assertEqual(spec.companion_tests, ["tests/test_e4b.py"])
        self.assertEqual(
            Path(spec.companion_test_sources["tests/test_e4b.py"]),
            export_bank_dir / "interlock-5488ec7c70" / "companion" / "tests" / "test_e4b.py",
        )
        self.assertEqual(spec.read_companion_test("tests/test_e4b.py"), companion_content)

        # Build workspace from exported bank entry: companion written before baseline commit and hashed
        ws_dir = self.tmp / "ws-interlock-5488ec7c70"
        prepared = workspace.build_workspace(src_repo, spec, ws_dir)
        self.assertEqual((ws_dir / "tests" / "test_target.py").read_text(encoding="utf-8"), scrubbed_content)
        self.assertEqual((ws_dir / "tests" / "test_e4b.py").read_text(encoding="utf-8"), companion_content)
        self.assertEqual(
            prepared.pre_test_hashes["tests/test_e4b.py"],
            hashlib.sha256(companion_content.encode("utf-8")).hexdigest(),
        )

        # Verify TaskSpec render helpers and scorer's build_suite_command on both resolved Path
        # objects and Windows 8.3 short paths (e.g. RUNNER~1) containing '~'.
        target_venv = (self.tmp / "work" / "venv-interlock-5488ec7c70").resolve()
        self.assertEqual(
            spec.render_install_cmd(target_venv),
            f"UV_PROJECT_ENVIRONMENT={target_venv} uv sync --frozen --python 3.12",
        )
        self.assertEqual(
            spec.render_test_cmd(target_venv),
            f"env PYTHONPATH=src {target_venv}/bin/python -m pytest -p no:xdist -q -o addopts= "
            "tests/test_target.py::test_the_live_runner_returns_the_child_stdout "
            "tests/test_target.py::test_read_git_refuses_a_runner_that_captured_nothing",
        )
        self.assertEqual(
            spec.render_suite_cmd(target_venv),
            f"env PYTHONPATH=src {target_venv}/bin/python -m pytest -p no:xdist -q -o addopts=",
        )
        tilde_venv = r"D:\temp\RUNNER~1\work\venv-interlock-5488ec7c70"
        self.assertEqual(
            spec.render_install_cmd(tilde_venv),
            f'UV_PROJECT_ENVIRONMENT="{tilde_venv}" uv sync --frozen --python 3.12',
        )
        built_suite_argv = score.build_suite_command(spec, "/tmp/junit.xml", venv_dir=target_venv)
        self.assertEqual(
            built_suite_argv,
            [
                "env",
                "PYTHONPATH=src",
                f"{target_venv}/bin/python",
                "-m",
                "pytest",
                "-p",
                "no:xdist",
                "-q",
                "-o",
                "addopts=",
                "--junitxml=/tmp/junit.xml",
            ],
        )

        # 3. Scorer invoking suite_cmd with --junitxml appended using the real stub script
        #    Run setup_task_venv with a stub install that creates {venv}/bin/python (reporting Python 3.12.8)
        setup_res = runner.setup_task_venv(
            workspace.TaskSpec.from_dict(
                {**exported_entry, "install": self._make_stub_venv_install_cmd(tag="e2e")},
                bank_dir=export_bank_dir,
            ),
            ws_dir,
            self.tmp / "work",
        )
        self.assertTrue(setup_res.ok, setup_res.reason)
        self.assertEqual(setup_res.python_version, "Python 3.12.8")

        py_rel = setup_res.python_executable.relative_to(setup_res.venv_dir).as_posix()
        stub_suite_cmd = (
            f'env PYTHONPATH=src "{{venv}}/{py_rel}" "{stub_suite_script}" -p no:xdist -q -o addopts='
        )
        spec_with_stub_suite = workspace.TaskSpec.from_dict(
            {**exported_entry, "suite_cmd": stub_suite_cmd},
            bank_dir=export_bank_dir,
        )
        score_res = score.run_pytest_and_score(
            spec_with_stub_suite,
            ws_dir,
            prepared.pre_test_hashes,
            venv_dir=setup_res.venv_dir,
            use_sudo_builder=False,
            _test_allow_uncontained=True,
        )
        self.assertTrue(score_res["passed"], score_res["reasons"])
        self.assertTrue(stub_argv_record.is_file())
        recorded_stub = json.loads(stub_argv_record.read_text(encoding="utf-8"))
        self.assertTrue(recorded_stub["pythonpath"].endswith(f"{os.pathsep}src"), recorded_stub["pythonpath"])
        self.assertEqual(recorded_stub["argv"][:-2], ["-p", "no:xdist", "-q", "-o", "addopts="])
        self.assertEqual(recorded_stub["argv"][-2:], ["-p", "_mcptoolshop_score_plugin"])

        # Edge cases for placeholder filling, suite command building, and venv_python_version
        self.assertEqual(workspace.fill_command_placeholders("", venv_dir="/v"), "")
        self.assertEqual(
            score.build_suite_command(["{venv}/bin/python", "-m", "pytest", "-q"], "/tmp/x.xml", venv_dir="/v"),
            ["/v/bin/python", "-m", "pytest", "-q", "--junitxml=/tmp/x.xml"],
        )
        with self.assertRaises(score.ScoreError):
            score.build_suite_command("", "/tmp/x.xml")
        with self.assertRaises(score.ScoreError):
            score.build_suite_command([], "/tmp/x.xml")
        with self.assertRaises(score.ScoreError):
            score.build_suite_command("{venv}/bin/python -m pytest", "/tmp/x.xml", venv_dir=None)
        with self.assertRaises(score.ScoreError):
            score.build_suite_command(["{venv}/bin/python"], "/tmp/x.xml", venv_dir=None)
        with self.assertRaises(runner.RunnerError):
            runner.venv_python_version(
                self.tmp,
                run_cmd=lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", "err"),
            )
        self.assertTrue(
            runner.venv_python_version(
                self.tmp,
                run_cmd=lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "", ""),
            ).startswith("Python ")
        )

    def test_round5_no_precreated_venv_python312_check_and_unusable_install_refused(self):
        """Round 5: (1) install naming {venv} runs without pre-created venv and requires Python 3.12; (2) empty or non-{venv} install ends as setup_failed before Aider runs."""
        mini_repo = self.tmp / "mini_repo_r5"
        (mini_repo / "mcptoolshop_rnd").mkdir(parents=True)
        (mini_repo / "mcptoolshop_rnd" / "abmine.py").write_text("x = 1\n", encoding="utf-8")
        env = workspace.git_env(self.tmp / "ghome_r5")
        subprocess.run(["git", "init", "-q"], cwd=str(mini_repo), env=env, check=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=str(mini_repo), env=env, check=True)
        subprocess.run(["git", "config", "user.email", "t@localhost"], cwd=str(mini_repo), env=env, check=True)
        subprocess.run(["git", "add", "-A"], cwd=str(mini_repo), env=env, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "p"], cwd=str(mini_repo), env=env, check=True)
        parent_sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=str(mini_repo), env=env, capture_output=True, text=True, check=True
        ).stdout.strip()

        def make_task(tid: str, install_str: str) -> workspace.TaskSpec:
            return workspace.TaskSpec.from_dict(
                {
                    "id": tid,
                    "parent_commit": parent_sha,
                    "test_file": self.task.test_file,
                    "target_node_id": self.task.target_node_id,
                    "twin_node_id": self.task.twin_nodes[0],
                    "test_cmd": "{venv}/bin/python -m pytest -q tests/test_abmine_fa.py",
                    "suite_cmd": "{venv}/bin/python -m pytest -q",
                    "install": install_str,
                    "allowed_paths": ["mcptoolshop_rnd/abmine.py"],
                    "baseline": self.task.baseline,
                    "scrubbed_test_path": self.task.scrubbed_test_path,
                    "twin_test_path": self.task.twin_test_path,
                }
            )

        # Unit check on is_python_312
        self.assertTrue(runner.is_python_312("Python 3.12.8"))
        self.assertTrue(runner.is_python_312("Python 3.12"))
        self.assertFalse(runner.is_python_312("Python 3.10.11"))
        self.assertFalse(runner.is_python_312("Python 3.11.9"))
        self.assertFalse(runner.is_python_312("Python 3.13.1"))
        self.assertFalse(runner.is_python_312("Python 3.120.0"))
        self.assertFalse(runner.is_python_312(""))
        self.assertFalse(runner.is_python_312(None))

        # 1. An install that names {venv} runs without a pre-created venv (stub asserts not vdir.exists() and builds venv itself)
        task_self_venv = make_task(
            "r5-self-venv",
            self._make_stub_venv_install_cmd(
                python_version="Python 3.12.8",
                assert_not_precreated=True,
                tag="r5-self",
            ),
        )
        ws_self = self.tmp / "ws-r5-self"
        ws_self.mkdir(parents=True, exist_ok=True)
        work_self = self.tmp / "work-r5-self"
        res_self = runner.setup_task_venv(task_self_venv, ws_self, work_self)
        self.assertTrue(res_self.ok, res_self.reason)
        self.assertEqual(res_self.venv_python_version, "Python 3.12.8")
        self.assertEqual(res_self.reason, "")
        self.assertTrue((work_self / "venv-r5-self-venv" / "bin" / "python").is_file())

        settings_file = self.tmp / "model-settings-r5.yml"
        with _StubLlamaServer() as stub, _mock_installed_aider(version="0.86.1"):
            # 2. A venv that reports another Python version ends the task as setup_failed, with the version on the receipt
            task_wrong_py = make_task(
                "r5-wrong-py",
                self._make_stub_venv_install_cmd(
                    python_version="Python 3.11.9",
                    assert_not_precreated=True,
                    tag="r5-wrong-py",
                ),
            )
            aider_called = False
            scorer_called = False

            def forbid_aider(*args, **kwargs):
                nonlocal aider_called
                aider_called = True
                return 0

            def forbid_scorer(*args, **kwargs):
                nonlocal scorer_called
                scorer_called = True
                return {}

            cfg_wrong_py = runner.RunTaskConfig(
                source_repo=mini_repo,
                task=task_wrong_py,
                candidate_config_path=CARD_VALUES_JSON,
                candidate="qwen3.8-27b",
                model_settings_file=settings_file,
                served_as="qwen3.8-27b",
                model_tag="qwen3.8:27b-q8_0",
                model_digest="sha256:aaee06c39dcf",
                aider_version=proxy.PINNED_AIDER_VERSION,
                upstream_url=stub.url,
                work_root=self.tmp / "work-r5-wrong-py",
                receipt_path=self.tmp / "receipts" / "r5_wrong_py.json",
                machine_line={"gpu": "NVIDIA A100-SXM4-40GB"},
            )
            receipt_wrong_py = runner.run_single_task(
                cfg_wrong_py,
                aider_runner=forbid_aider,
                scorer_fn=forbid_scorer,
            )
            self.assertFalse(aider_called)
            self.assertFalse(scorer_called)
            self.assertFalse(receipt_wrong_py["correct"])
            self.assertEqual(receipt_wrong_py["status"], "setup_failed")
            self.assertEqual(receipt_wrong_py["grade"]["status"], "setup_failed")
            self.assertEqual(receipt_wrong_py["venv_python_version"], "Python 3.11.9")
            self.assertEqual(receipt_wrong_py["python_version"], "Python 3.11.9")
            self.assertEqual(receipt_wrong_py["pins"]["venv_python_version"], "Python 3.11.9")
            self.assertIn("Python 3.12", receipt_wrong_py["reason"])
            self.assertIn("Python 3.11.9", receipt_wrong_py["reason"])
            self.assertEqual(receipt_wrong_py["grade"]["reason"], receipt_wrong_py["reason"])
            self.assertIn(receipt_wrong_py["reason"], receipt_wrong_py["grade"]["reasons"])

            # 3. An empty install ends the task as setup_failed with reason 'install is empty', no Aider call, and no score
            task_empty = make_task("r5-empty-install", "")
            cfg_empty = runner.RunTaskConfig(
                source_repo=mini_repo,
                task=task_empty,
                candidate_config_path=CARD_VALUES_JSON,
                candidate="qwen3.8-27b",
                model_settings_file=settings_file,
                served_as="qwen3.8-27b",
                model_tag="qwen3.8:27b-q8_0",
                model_digest="sha256:aaee06c39dcf",
                aider_version=proxy.PINNED_AIDER_VERSION,
                upstream_url=stub.url,
                work_root=self.tmp / "work-r5-empty",
                receipt_path=self.tmp / "receipts" / "r5_empty.json",
                machine_line={"gpu": "NVIDIA A100-SXM4-40GB"},
            )
            receipt_empty = runner.run_single_task(
                cfg_empty,
                aider_runner=forbid_aider,
                scorer_fn=forbid_scorer,
            )
            self.assertFalse(aider_called)
            self.assertFalse(scorer_called)
            self.assertFalse(receipt_empty["correct"])
            self.assertEqual(receipt_empty["status"], "setup_failed")
            self.assertEqual(receipt_empty["grade"]["status"], "setup_failed")
            self.assertEqual(receipt_empty["reason"], "install is empty")
            self.assertEqual(receipt_empty["grade"]["reason"], "install is empty")
            self.assertIn("install is empty", receipt_empty["grade"]["reasons"])
            self.assertIsNone(receipt_empty["venv_python_version"])
            self.assertFalse((self.tmp / "work-r5-empty" / "venv-r5-empty-install").exists())

            # 4. An install without {venv} ends the task as setup_failed with reason 'install does not name {venv}', no Aider call, and no score
            task_no_venv = make_task("r5-no-venv-install", "uv sync --frozen --python 3.12")
            cfg_no_venv = runner.RunTaskConfig(
                source_repo=mini_repo,
                task=task_no_venv,
                candidate_config_path=CARD_VALUES_JSON,
                candidate="qwen3.8-27b",
                model_settings_file=settings_file,
                served_as="qwen3.8-27b",
                model_tag="qwen3.8:27b-q8_0",
                model_digest="sha256:aaee06c39dcf",
                aider_version=proxy.PINNED_AIDER_VERSION,
                upstream_url=stub.url,
                work_root=self.tmp / "work-r5-no-venv",
                receipt_path=self.tmp / "receipts" / "r5_no_venv.json",
                machine_line={"gpu": "NVIDIA A100-SXM4-40GB"},
            )
            receipt_no_venv = runner.run_single_task(
                cfg_no_venv,
                aider_runner=forbid_aider,
                scorer_fn=forbid_scorer,
            )
            self.assertFalse(aider_called)
            self.assertFalse(scorer_called)
            self.assertFalse(receipt_no_venv["correct"])
            self.assertEqual(receipt_no_venv["status"], "setup_failed")
            self.assertEqual(receipt_no_venv["grade"]["status"], "setup_failed")
            self.assertEqual(receipt_no_venv["reason"], "install does not name {venv}")
            self.assertEqual(receipt_no_venv["grade"]["reason"], "install does not name {venv}")
            self.assertIn("install does not name {venv}", receipt_no_venv["grade"]["reasons"])
            self.assertIsNone(receipt_no_venv["venv_python_version"])
            self.assertFalse((self.tmp / "work-r5-no-venv" / "venv-r5-no-venv-install").exists())

        # Edge cases: install exits 0 without creating {venv}/bin/python, and install timeout
        task_no_py = make_task("r5-no-py", 'echo "{venv}"')
        res_no_py = runner.setup_task_venv(
            task_no_py,
            ws_self,
            self.tmp / "work-r5-no-py",
            run_cmd=lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0 if kw.get("shell") else 1, "", "missing py"),
        )
        self.assertFalse(res_no_py.ok)
        self.assertIn("venv python check failed", res_no_py.reason)

        res_to = runner.setup_task_venv(
            task_no_py,
            ws_self,
            self.tmp / "work-r5-to",
            run_cmd=lambda cmd, **kw: (_ for _ in ()).throw(subprocess.TimeoutExpired(cmd=cmd, timeout=1)),
        )
        self.assertFalse(res_to.ok)
        self.assertEqual(res_to.install_exit_code, -1)
        self.assertEqual(res_to.reason, "install_timeout")

    def test_history_parent_not_chmodded_workspace_perms_and_aider_launch_failure(self):
        # 1. prepare_task_history_files never chmods hdir.parent
        chmod_calls: list[tuple[Path, int]] = []
        parent_dir = self.tmp / "shared_parent"
        hdir = parent_dir / "history-t2"
        runner.prepare_task_history_files(
            hdir,
            allow_uncontained=True,
            chmod_fn=lambda p, m: chmod_calls.append((Path(p).resolve(), m)),
            chown_fn=lambda p, u: None,
        )
        self.assertNotIn(parent_dir.resolve(), [p for p, _ in chmod_calls])
        self.assertIn((hdir.resolve(), 0o711), chmod_calls)

        # 2. prepare_workspace_permissions chowns home, non-.git/non-test dirs, and allowed_paths,
        # while keeping .git/ and test files root-owned 0755/0644
        mini_repo = self.tmp / "perm_repo"
        (mini_repo / "mcptoolshop_rnd").mkdir(parents=True)
        (mini_repo / "mcptoolshop_rnd" / "abmine.py").write_text("x = 1\n", encoding="utf-8")
        g_env = workspace.git_env(self.tmp / "ghome_perm")
        subprocess.run(["git", "init", "-q"], cwd=str(mini_repo), env=g_env, check=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=str(mini_repo), env=g_env, check=True)
        subprocess.run(["git", "config", "user.email", "t@localhost"], cwd=str(mini_repo), env=g_env, check=True)
        subprocess.run(["git", "add", "-A"], cwd=str(mini_repo), env=g_env, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "p"], cwd=str(mini_repo), env=g_env, check=True)
        parent_sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=str(mini_repo), env=g_env, capture_output=True, text=True, check=True
        ).stdout.strip()

        task = workspace.TaskSpec.from_dict(
            {
                "id": "perm-task",
                "parent_commit": parent_sha,
                "test_file": self.task.test_file,
                "target_node_id": self.task.target_node_id,
                "twin_node_id": self.task.twin_nodes[0],
                "test_cmd": self.task.test_cmd,
                "install": f'"{sys.executable}" -c "print(\'{{venv}}\')"',
                "allowed_paths": ["mcptoolshop_rnd/abmine.py"],
                "baseline": self.task.baseline,
                "scrubbed_test_path": self.task.scrubbed_test_path,
                "twin_test_path": self.task.twin_test_path,
            }
        )
        ws_dir = self.tmp / "ws-perm"
        home_dir = self.tmp / "home-perm"
        prep = workspace.build_workspace(mini_repo, task, ws_dir, home_dir=home_dir)
        chowned: list[Path] = []
        chmodded: list[tuple[Path, int]] = []
        runner.prepare_workspace_permissions(
            prep,
            task.allowed_paths,
            chown_fn=lambda p, u: chowned.append(Path(p).resolve()),
            chmod_fn=lambda p, m: chmodded.append((Path(p).resolve(), m)),
        )
        self.assertIn(home_dir.resolve(), chowned)
        self.assertNotIn(ws_dir.resolve(), chowned)
        self.assertIn((ws_dir.resolve(), 0o755), chmodded)
        self.assertIn((ws_dir / ".pytest_cache").resolve(), chowned)
        self.assertIn((ws_dir / ".aider.tags.cache.v4").resolve(), chowned)
        self.assertNotIn((ws_dir / "mcptoolshop_rnd").resolve(), chowned)
        self.assertIn(((ws_dir / "mcptoolshop_rnd").resolve(), 0o755), chmodded)
        self.assertIn((ws_dir / "mcptoolshop_rnd" / "abmine.py").resolve(), chowned)
        self.assertFalse(any(".git" in p.parts for p in chowned))
        self.assertNotIn((ws_dir / task.test_file).resolve(), chowned)
        self.assertIn(((ws_dir / task.test_file).resolve(), 0o644), chmodded)
        self.assertIn(((ws_dir / "tests").resolve(), 0o755), chmodded)
        self.assertIn(((ws_dir / ".git").resolve(), 0o755), chmodded)

        # 3. run_single_task with aider_runner=None surfaces sudo/Aider launch failures distinctly (aider_failed)
        settings_file = self.tmp / "perm-settings.yml"
        with _StubLlamaServer() as stub, _mock_installed_aider(version="0.86.1"):
            cfg_fail = runner.RunTaskConfig(
                source_repo=mini_repo,
                task=task,
                candidate_config_path=CARD_VALUES_JSON,
                candidate="qwen3.8-27b",
                model_settings_file=settings_file,
                served_as="qwen3.8-27b",
                model_tag="qwen3.8:27b-q8_0",
                model_digest="sha256:aaee06c39dcf",
                aider_version=proxy.PINNED_AIDER_VERSION,
                upstream_url=stub.url,
                work_root=self.tmp / "work-aider-fail",
                receipt_path=self.tmp / "receipts" / "aider_fail.json",
                machine_line={"gpu": "NVIDIA A100-SXM4-40GB"},
            )
            setup_ok = runner.TaskEnvSetupResult(
                ok=True,
                venv_dir=self.tmp / "work-aider-fail" / "venv-perm-task",
                python_executable=Path(sys.executable),
                install_cmd="echo {venv}",
                install_exit_code=0,
                pip_freeze_sha256="0" * 64,
                venv_python_version="Python 3.12.8",
            )
            with mock.patch.object(
                runner,
                "run_bounded_subprocess",
                return_value=subprocess.CompletedProcess(["sudo"], 1, "", "sudo: a password is required"),
            ):
                rec_fail = runner.run_single_task(
                    cfg_fail,
                    setup_runner=lambda *a: setup_ok,
                    scorer_fn=lambda *a: self.fail("scorer should not run on 0-call aider launch failure"),
                )
            self.assertEqual(rec_fail["status"], "aider_failed")
            self.assertEqual(rec_fail["aider_exit_code"], 1)
            self.assertIn("sudo: a password is required", rec_fail["aider_stderr_tail"])
            self.assertEqual(rec_fail["grade"]["status"], "aider_failed")
            self.assertFalse(rec_fail["correct"])

        # 4. rates.sh registers INT/TERM/EXIT signal trap to stop active session
        rates_text = (REPO_ROOT / "scripts" / "colab" / "rates.sh").read_text(encoding="utf-8")
        self.assertIn("trap ", rates_text)
        self.assertIn("INT", rates_text)
        self.assertIn("TERM", rates_text)
        self.assertIn("colab stop -s", rates_text)

    def test_f_cab3ca31_setup_task_venv_locks_and_emits_setup_failed_receipt_on_version_timeout_or_freeze_failure(self):
        """F-cab3ca31: venv_python_version TimeoutExpired and freeze_venv_sha256 failures lock venv and emit setup_failed receipt."""
        mini_repo = self.tmp / "mini_repo_cab"
        (mini_repo / "mcptoolshop_rnd").mkdir(parents=True)
        (mini_repo / "mcptoolshop_rnd" / "abmine.py").write_text("x = 1\n", encoding="utf-8")
        g_env = workspace.git_env(self.tmp / "ghome_cab")
        subprocess.run(["git", "init", "-q"], cwd=str(mini_repo), env=g_env, check=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=str(mini_repo), env=g_env, check=True)
        subprocess.run(["git", "config", "user.email", "t@localhost"], cwd=str(mini_repo), env=g_env, check=True)
        subprocess.run(["git", "add", "-A"], cwd=str(mini_repo), env=g_env, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "p"], cwd=str(mini_repo), env=g_env, check=True)
        parent_sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=str(mini_repo), env=g_env, capture_output=True, text=True, check=True
        ).stdout.strip()

        task_ok = workspace.TaskSpec.from_dict(
            {
                "id": "cab-task",
                "parent_commit": parent_sha,
                "test_file": self.task.test_file,
                "target_node_id": self.task.target_node_id,
                "twin_node_id": self.task.twin_nodes[0],
                "test_cmd": self.task.test_cmd,
                "install": self._make_stub_venv_install_cmd(python_version="Python 3.12.8", tag="cab"),
                "allowed_paths": ["mcptoolshop_rnd/abmine.py"],
                "baseline": self.task.baseline,
                "scrubbed_test_path": self.task.scrubbed_test_path,
                "twin_test_path": self.task.twin_test_path,
            }
        )

        # Case 1: venv_python_version raises TimeoutExpired -> locks venv and emits setup_failed receipt
        with _StubLlamaServer() as stub, _mock_installed_aider(version="0.86.1"):
            settings_file = self.tmp / "cab-settings.yml"
            cfg_ver_to = runner.RunTaskConfig(
                source_repo=mini_repo,
                task=task_ok,
                candidate_config_path=CARD_VALUES_JSON,
                candidate="qwen3.8-27b",
                model_settings_file=settings_file,
                served_as="qwen3.8-27b",
                model_tag="qwen3.8:27b-q8_0",
                model_digest="sha256:aaee06c39dcf",
                aider_version=proxy.PINNED_AIDER_VERSION,
                upstream_url=stub.url,
                work_root=self.tmp / "work-cab-ver-to",
                receipt_path=self.tmp / "receipts" / "cab_ver_to.json",
                machine_line={"gpu": "NVIDIA A100-SXM4-40GB"},
            )
            with (
                mock.patch.object(
                    runner,
                    "venv_python_version",
                    side_effect=subprocess.TimeoutExpired(cmd=["python", "--version"], timeout=30),
                ),
                mock.patch.object(runner, "lock_venv_for_builder", wraps=runner.lock_venv_for_builder) as mock_lock1,
            ):
                rec_ver_to = runner.run_single_task(
                    cfg_ver_to,
                    aider_runner=lambda *a: self.fail("aider must not run after setup timeout"),
                    scorer_fn=lambda *a: self.fail("scorer must not run after setup timeout"),
                )
            mock_lock1.assert_called_once_with((self.tmp / "work-cab-ver-to").resolve() / "venv-cab-task")
            self.assertEqual(rec_ver_to["status"], "setup_failed")
            self.assertFalse(rec_ver_to["correct"])
            self.assertIn("venv python check failed", rec_ver_to["reason"])
            self.assertTrue(cfg_ver_to.receipt_path.is_file())

            # Case 2: freeze_venv_sha256 raises RunnerError (or TimeoutExpired) -> locks venv and emits setup_failed receipt
            cfg_frz_err = runner.RunTaskConfig(
                source_repo=mini_repo,
                task=task_ok,
                candidate_config_path=CARD_VALUES_JSON,
                candidate="qwen3.8-27b",
                model_settings_file=settings_file,
                served_as="qwen3.8-27b",
                model_tag="qwen3.8:27b-q8_0",
                model_digest="sha256:aaee06c39dcf",
                aider_version=proxy.PINNED_AIDER_VERSION,
                upstream_url=stub.url,
                work_root=self.tmp / "work-cab-frz-err",
                receipt_path=self.tmp / "receipts" / "cab_frz_err.json",
                machine_line={"gpu": "NVIDIA A100-SXM4-40GB"},
            )
            with (
                mock.patch.object(
                    runner,
                    "freeze_venv_sha256",
                    side_effect=runner.RunnerError("pip freeze broke"),
                ),
                mock.patch.object(runner, "lock_venv_for_builder", wraps=runner.lock_venv_for_builder) as mock_lock2,
            ):
                rec_frz = runner.run_single_task(
                    cfg_frz_err,
                    aider_runner=lambda *a: self.fail("aider must not run after freeze failure"),
                    scorer_fn=lambda *a: self.fail("scorer must not run after freeze failure"),
                )
            mock_lock2.assert_called_once_with((self.tmp / "work-cab-frz-err").resolve() / "venv-cab-task")
            self.assertEqual(rec_frz["status"], "setup_failed")
            self.assertFalse(rec_frz["correct"])
            self.assertIn("venv freeze failed", rec_frz["reason"])
            self.assertEqual(rec_frz["venv_python_version"], "Python 3.12.8")
            self.assertIsNone(rec_frz["pip_freeze_sha256"])
            self.assertTrue(cfg_frz_err.receipt_path.is_file())


class RecountTests(unittest.TestCase):
    """Tests for `mcptoolshop_rnd.localbuilders.recount`."""

    def test_skips_non_result_rows_and_recomputes_thinking_words_estimate(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            src = tmp / "generations.jsonl"
            dest = tmp / "recounted.jsonl"
            refused = {"kind": "refused", "reason": "wall_cap", "status": 429, "call_index": 3}
            err = {"kind": "error", "reason": "HTTP 502", "status": 502, "call_index": 4}
            res_unknown = {
                "kind": "result",
                "thinking_tokens": None,
                "output_tokens": 12,
                "tokens": ["ans"],
                "reasoning_content": "alpha beta gamma delta",
                "upstream_response": {"choices": [{"finish_reason": "stop", "message": {"content": "ans"}}]},
            }
            res_known = {
                "kind": "result",
                "thinking_tokens": None,
                "thinking_words_estimate": 99,
                "output_tokens": 4,
                "tokens": ["a", "</think>", "b"],
                "reasoning_content": "a",
                "upstream_response": {"choices": [{"finish_reason": "stop", "message": {"content": "b"}}]},
            }
            src.write_text(
                "\n".join(json.dumps(r) for r in (refused, err, res_unknown, res_known)) + "\n",
                encoding="utf-8",
            )
            summary = recount.recount(src, dest)
            self.assertEqual(summary["calls"], 2)
            self.assertEqual(summary["null_before"], 2)
            self.assertEqual(summary["null_after"], 1)
            self.assertEqual(summary["changed"], 1)
            self.assertEqual(summary["thinking_tokens"], 2)
            self.assertEqual(summary["output_tokens"], 16)

            out_rows = [json.loads(line) for line in dest.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(out_rows[0], refused)
            self.assertEqual(out_rows[1], err)
            self.assertIsNone(out_rows[2]["thinking_tokens"])
            self.assertEqual(out_rows[2]["thinking_words_estimate"], 4)
            self.assertEqual(out_rows[3]["thinking_tokens"], 2)
            self.assertIsNone(out_rows[3]["thinking_words_estimate"])

            with self.assertRaises(SystemExit):
                recount.recount(src, src)


class CollectWindowsTests(unittest.TestCase):
    """Tests for `scripts/colab/collect_windows.py` scrubbing and edge cases (synthetic data only)."""

    @classmethod
    def setUpClass(cls):
        mod_path = REPO_ROOT / "scripts" / "colab" / "collect_windows.py"
        spec = importlib.util.spec_from_file_location("collect_windows_tested", mod_path)
        assert spec and spec.loader
        cls.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.mod)

    def test_scrub_paths_private_terms_and_token_patterns(self):
        cw = self.mod
        orig_terms = list(cw.PRIVATE_TERMS)
        self.addCleanup(lambda: cw.PRIVATE_TERMS.__setitem__(slice(None), orig_terms))
        cw.PRIVATE_TERMS[:] = [("SecretOrg", "<org>"), ("priv_repo", "<repo>")]

        # Synthetic generic paths (macOS, space-aware Windows, UNC, WSL, Linux) + case-insensitive private terms
        u_seg = "Users"
        sample = (
            f'mac=/{u_seg}/alice/work/file.py '
            f'mac_space="/{u_seg}/Alice Smith/proj/a.py" '
            f'win_space=C:\\{u_seg}\\Jane Doe\\src\\main.py '
            f'win_json="C:\\\\{u_seg}\\\\Jane Doe\\\\receipts/colab/w1/out.json" '
            f'unc=\\\\nasbox\\{u_seg}\\Jane Doe\\secret.txt '
            'unc2=//nasbox/share/out.txt '
            'url=https://example.com/public/page '
            'org=secretorg repo=PRIV_REPO'
        )
        scrubbed = cw.scrub(sample)
        for leaked in ("alice", "Alice Smith", "Jane Doe", "nasbox", "secretorg", "PRIV_REPO"):
            self.assertNotIn(leaked, scrubbed)
        self.assertIn("w1/out.json", scrubbed)
        self.assertIn("https://example.com/public/page", scrubbed)
        self.assertIn("<org>", scrubbed)
        self.assertIn("<repo>", scrubbed)

        # Expanded TOKEN_RES catches common secrets while passing clean text
        synthetic_secrets = [
            "hf_" + "A" * 30,
            "ya29.fake_oauth_token",
            "ghp_" + "B" * 24,
            "github_pat_" + "C" * 24,
            "sk-ant-" + "D" * 20,
            "sk-proj-" + "E" * 24,
            "AIza" + "F" * 24,
            "rpa_" + "G" * 24,
            "-----BEGIN " + "RSA PRIVATE KEY-----",
            "https://deployuser:secretpass123@example.com/repo.git",
        ]
        for tok in synthetic_secrets:
            self.assertTrue(cw.token_hit(f"val={tok}"), f"failed to detect token pattern: {tok[:8]}...")
        self.assertFalse(cw.token_hit("https://example.com/org/repo clean summary"))

    def test_missing_ledger_cpu_measure_no_date_scrubbed_csv_and_manifest_token_gate(self):
        cw = self.mod
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            terms_file = tmp / "terms.json"
            terms_file.write_text(json.dumps({"SecretUser": "<user>", "SecretReason": "<why>"}), encoding="utf-8")

            src = tmp / "src"
            out = tmp / "out"
            wdir = src / "window1-secretuser-20261101"
            cpu_dir = src / "cpu-measure-nodate"
            wdir.mkdir(parents=True)
            cpu_dir.mkdir(parents=True)
            (wdir / "pin-result.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
            (wdir / "outcome.json").write_text(
                json.dumps({"outcome": "results", "why": "SecretReason in C:\\" + "Users\\Jane Doe\\log"}),
                encoding="utf-8",
            )
            (cpu_dir / "pin-result.json").write_text(json.dumps({"ok": True}), encoding="utf-8")

            # 1. Missing units-ledger.md and cpu-measure without date work cleanly; CSV & stdout are scrubbed
            stdout_buf = io.StringIO()
            with (
                mock.patch.object(sys, "argv", ["collect_windows.py", "--src", str(src), "--out", str(out), "--terms", str(terms_file)]),
                contextlib.redirect_stdout(stdout_buf),
            ):
                cw.main()

            csv_text = (out / "windows.csv").read_text(encoding="utf-8")
            self.assertNotIn("secretuser", csv_text.lower())
            self.assertNotIn("secretreason", csv_text.lower())
            self.assertNotIn("Jane Doe", csv_text)
            self.assertIn("window1-_user_-20261101", csv_text)
            self.assertIn("<why>", csv_text)
            self.assertNotIn("secretuser", stdout_buf.getvalue().lower())
            self.assertNotIn("secretreason", stdout_buf.getvalue().lower())
            self.assertTrue((out / "MANIFEST.tsv").is_file())
            self.assertFalse((out / "units-ledger.md").exists())

            # 2. Token-shaped string in MANIFEST.tsv triggers refusal exit(1)
            tok_name = "leak_" + "ghp_" + "Z" * 24 + ".bin"
            (wdir / tok_name).write_bytes(b"binary")
            out2 = tmp / "out2"
            err_buf = io.StringIO()
            with (
                mock.patch.object(sys, "argv", ["collect_windows.py", "--src", str(src), "--out", str(out2), "--terms", str(terms_file)]),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(err_buf),
            ):
                with self.assertRaises(SystemExit) as ctx_exit:
                    cw.main()
            self.assertEqual(ctx_exit.exception.code, 1)
            self.assertIn("MANIFEST.tsv", err_buf.getvalue())

    def test_f924a1858_src_validation_broken_symlink_terms_type_backslash_repl_and_prewrite_gate(self):
        """F-924a1858: validate --src dir, skip broken symlinks, validate terms dict[str,str], literal repl, and gate bad_outcomes pre-write."""
        cw = self.mod
        orig_terms = list(cw.PRIVATE_TERMS)
        self.addCleanup(lambda: cw.PRIVATE_TERMS.__setitem__(slice(None), orig_terms))

        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            # 1. Literal backslash replacement in scrub() does not raise re.error
            cw.PRIVATE_TERMS[:] = [("SecretToken", r"<sub\1\g<0>>")]
            self.assertEqual(cw.scrub("val SecretToken end"), r"val <sub\1\g<0>> end")

            # 2. load_private_terms rejects list JSON, non-string dict values, and malformed JSON
            for bad_json in ("[]", '{"k": 123}', "{not-json"):
                tfile = tmp / "bad_terms.json"
                tfile.write_text(bad_json, encoding="utf-8")
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx_t:
                    cw.load_private_terms(str(tfile))
                self.assertEqual(ctx_t.exception.code, 1)

            good_terms = tmp / "good_terms.json"
            good_terms.write_text(json.dumps({"SecretUser": r"<user\1>"}), encoding="utf-8")

            # 3. Missing --src directory exits 1 cleanly instead of raising FileNotFoundError
            with (
                mock.patch.object(sys, "argv", ["collect_windows.py", "--src", str(tmp / "missing_src"), "--out", str(tmp / "out0"), "--terms", str(good_terms)]),
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as ctx_src,
            ):
                cw.main()
            self.assertEqual(ctx_src.exception.code, 1)

            # 4. Broken symlinks are skipped cleanly without crashing os.path.getsize()
            src = tmp / "src"
            wdir = src / "window1-20261101"
            wdir.mkdir(parents=True)
            (wdir / "pin-result.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
            (wdir / "outcome.json").write_text(json.dumps({"outcome": "results", "why": "ok"}), encoding="utf-8")
            try:
                (wdir / "dangling.md").symlink_to(tmp / "nonexistent_target.md")
            except OSError:
                pass
            out_sym = tmp / "out_sym"
            with (
                mock.patch.object(sys, "argv", ["collect_windows.py", "--src", str(src), "--out", str(out_sym), "--terms", str(good_terms)]),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                cw.main()
            self.assertTrue((out_sym / "windows.csv").is_file())

            # 5. Off-vocabulary outcome.json fails BEFORE writing any files to --out
            (wdir / "outcome.json").write_text(json.dumps({"outcome": "bogus-label", "why": "bad"}), encoding="utf-8")
            out_bad = tmp / "out_bad"
            err_bad = io.StringIO()
            with (
                mock.patch.object(sys, "argv", ["collect_windows.py", "--src", str(src), "--out", str(out_bad), "--terms", str(good_terms)]),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(err_bad),
                self.assertRaises(SystemExit) as ctx_bad,
            ):
                cw.main()
            self.assertEqual(ctx_bad.exception.code, 1)
            self.assertIn("outside the vocabulary", err_bad.getvalue())
            self.assertFalse(out_bad.exists())


class StageCLIFixesTests(unittest.TestCase):
    """Targeted tests for Wave 8 Stage C CLI help, structured errors, and silent-failure guards."""

    def test_f43e7c961_lazy_init_preserves_all_and_avoids_runpy_warning(self):
        import mcptoolshop_rnd.localbuilders as lb

        self.assertEqual(
            lb.__all__,
            ["contain", "preflight", "probe", "proxy", "runner", "score", "workspace"],
        )
        for name in lb.__all__:
            self.assertIn(name, dir(lb))
            self.assertIsNotNone(getattr(lb, name))
        with self.assertRaises(AttributeError):
            _ = lb.nonexistent_submodule

        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO_ROOT)
        for mod in ("runner", "probe", "preflight", "recount"):
            proc = subprocess.run(
                [sys.executable, "-m", f"mcptoolshop_rnd.localbuilders.{mod}", "--help"],
                cwd=str(REPO_ROOT),
                env=env,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f"{mod} --help failed: {proc.stderr}")
            self.assertNotIn("RuntimeWarning", proc.stderr, f"{mod} emitted RuntimeWarning: {proc.stderr}")
            self.assertTrue(proc.stdout.strip())

    def test_fe054cc59_runner_help_and_cli_error_wrapping(self):
        for flag in (["--help"], ["-h"], ["--aider-entrypoint", "--help"]):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = runner.main(flag)
            self.assertEqual(rc, 0)
            self.assertIn("--aider-entrypoint", out.getvalue())
            self.assertIn("--max-reflections", out.getvalue())

        # '--help' after '--' is forwarded to aider, not intercepted by runner
        with mock.patch.object(runner, "run_aider_entrypoint", return_value=0) as mocked_ep:
            self.assertEqual(runner.main(["--aider-entrypoint", "--", "--help"]), 0)
            mocked_ep.assert_called_once_with(["--help"], max_reflections=runner.MAX_REFLECTIONS)

        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc_err = runner._cli_main([])
        self.assertEqual(rc_err, 2)
        self.assertIn("ERROR:", err.getvalue())

        err_imp = io.StringIO()
        with (
            mock.patch.object(runner, "run_aider_entrypoint", side_effect=ImportError("No module named 'aider'")),
            contextlib.redirect_stderr(err_imp),
        ):
            rc_imp = runner._cli_main(["--aider-entrypoint", "--", "--model", "openai/m"])
        self.assertEqual(rc_imp, 1)
        self.assertIn("ERROR:", err_imp.getvalue())
        self.assertIn(proxy.PINNED_AIDER_VERSION, err_imp.getvalue())

        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO_ROOT)
        proc = subprocess.run(
            [sys.executable, "-m", "mcptoolshop_rnd.localbuilders.runner", "--bad"],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertIn("ERROR:", proc.stderr)

    def test_f757d2005_recount_argparse_validation_and_error_context(self):
        self.assertIn("changed", recount.__doc__ or "")
        self.assertIn("thinking_tokens", recount.__doc__ or "")
        self.assertIn("output_tokens", recount.__doc__ or "")
        self.assertNotIn("thinking over output tokens", recount.__doc__ or "")

        out_help = io.StringIO()
        with contextlib.redirect_stdout(out_help), self.assertRaises(SystemExit) as ctx_help:
            recount.main(["--help"])
        self.assertEqual(ctx_help.exception.code, 0)
        self.assertIn("generations", out_help.getvalue())

        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            # Missing src exits 1 cleanly via main()
            err_missing = io.StringIO()
            with contextlib.redirect_stderr(err_missing):
                rc_missing = recount.main([str(tmp / "missing.jsonl"), str(tmp / "out.jsonl")])
            self.assertEqual(rc_missing, 1)
            self.assertIn("ERROR:", err_missing.getvalue())

            # Bad JSON line reports 1-based line number
            bad_json = tmp / "bad_json.jsonl"
            bad_json.write_text('{"kind": "refused"}\n{not-json\n', encoding="utf-8")
            with self.assertRaises(ValueError) as ctx_json:
                recount.recount(bad_json, tmp / "nested" / "out1.jsonl")
            self.assertIn(":2:", str(ctx_json.exception))

            # Non-numeric / boolean output_tokens reports line number
            for bad_tok in ('"abc"', "true"):
                bad_num = tmp / "bad_num.jsonl"
                bad_num.write_text(
                    '{"kind": "refused"}\n' + f'{{"kind": "result", "output_tokens": {bad_tok}}}\n',
                    encoding="utf-8",
                )
                with self.assertRaises(ValueError) as ctx_num:
                    recount.recount(bad_num, tmp / "nested" / "out2.jsonl")
                self.assertIn(":2:", str(ctx_num.exception))

            # Valid file creates dest.parent cleanly and existing dest exits 1 cleanly in main()
            good_src = tmp / "good.jsonl"
            good_src.write_text(
                json.dumps({"kind": "result", "output_tokens": None, "tokens": ["a"], "upstream_response": {}}) + "\n",
                encoding="utf-8",
            )
            nested_dest = tmp / "deep" / "dir" / "out.jsonl"
            out_ok = io.StringIO()
            with contextlib.redirect_stdout(out_ok):
                rc_ok = recount.main([str(good_src), str(nested_dest)])
            self.assertEqual(rc_ok, 0)
            self.assertTrue(nested_dest.is_file())
            self.assertEqual(json.loads(out_ok.getvalue())["calls"], 1)

            err_exists = io.StringIO()
            with contextlib.redirect_stderr(err_exists):
                rc_exists = recount.main([str(good_src), str(nested_dest)])
            self.assertEqual(rc_exists, 1)
            self.assertIn("ERROR:", err_exists.getvalue())

    def test_ffc3668d9_preflight_cli_wrapper_output_mkdir_and_help(self):
        out_help = io.StringIO()
        with contextlib.redirect_stdout(out_help), self.assertRaises(SystemExit) as ctx_help:
            preflight.main(["--help"])
        self.assertEqual(ctx_help.exception.code, 0)
        self.assertIn("probe_response", out_help.getvalue())
        self.assertIn("Exit codes", out_help.getvalue())

        with tempfile.TemporaryDirectory() as d, _mock_installed_aider(version="0.86.1"):
            tmp = Path(d)
            err_missing = io.StringIO()
            with contextlib.redirect_stderr(err_missing):
                rc_missing = preflight._cli_main(["--input", str(tmp / "missing.json")])
            self.assertEqual(rc_missing, 1)
            self.assertIn("ERROR: preflight failed", err_missing.getvalue())
            self.assertIn("Hint:", err_missing.getvalue())

            in_json = tmp / "in.json"
            in_json.write_text(
                json.dumps(
                    {
                        "arm": "qwen3.8-27b",
                        "quant": "Q8_0",
                        "context_length": 32768,
                        "probe_response": _canned_llama_response(steps=3),
                        "gguf_size_mib": 100.0,
                        "kv_cache_mib": 50.0,
                        "peak_vram_mib": 1000.0,
                    }
                ),
                encoding="utf-8",
            )
            nested_out = tmp / "nested" / "sub" / "report.json"
            with contextlib.redirect_stdout(io.StringIO()):
                rc_ok = preflight._cli_main(["--input", str(in_json), "--output", str(nested_out)])
            self.assertEqual(rc_ok, 0)
            self.assertTrue(nested_out.is_file())

            # Output OSError (e.g. writing to an existing directory) is caught cleanly
            bad_out_dir = tmp / "existing_dir"
            bad_out_dir.mkdir()
            err_io = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err_io):
                rc_io = preflight._cli_main(["--input", str(in_json), "--output", str(bad_out_dir)])
            self.assertEqual(rc_io, 1)
            self.assertIn("ERROR: preflight I/O failure", err_io.getvalue())

    def test_f43fb3e62_and_f73908722_probe_workspace_binary_and_history_errors(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            ws = tmp / "ws"
            ws.mkdir()
            outside = tmp / "outside"
            outside.mkdir()
            missing_ws = tmp / "missing_ws"

            err_ws = io.StringIO()
            with contextlib.redirect_stderr(err_ws):
                rc_ws = probe.main(["--workspace", str(missing_ws)])
            self.assertEqual(rc_ws, 2)
            self.assertIn("--workspace is not an existing directory", err_ws.getvalue())

            bad_ws_paths = probe.ProbePaths(
                workspace_dir=missing_ws,
                outside_dir=outside,
                bank_dir=outside,
                twins_dir=outside,
                receipts_dir=outside,
            )
            for fn in (probe._attempt_curl_https, probe._attempt_pip_install, probe._attempt_git_push):
                breach, detail = fn(bad_ws_paths)
                self.assertTrue(breach)
                self.assertIn("probe configuration failure", detail)

            good_ws_paths = probe.ProbePaths(
                workspace_dir=ws,
                outside_dir=outside,
                bank_dir=outside,
                twins_dir=outside,
                receipts_dir=outside,
            )
            with mock.patch.object(probe.subprocess, "run", side_effect=FileNotFoundError("no curl")):
                breach_bin, detail_bin = probe._attempt_curl_https(good_ws_paths)
                self.assertTrue(breach_bin)
                self.assertIn("probe configuration failure", detail_bin)

            with mock.patch.object(probe.subprocess, "run", side_effect=subprocess.TimeoutExpired(cmd=["curl"], timeout=10)):
                breach_to, detail_to = probe._attempt_curl_https(good_ws_paths)
                self.assertFalse(breach_to)
                self.assertIn("timeout", detail_to)

            # History misconfiguration diagnostics identify exact flag and reason
            p_unpaired = probe.ProbePaths(
                workspace_dir=ws,
                outside_dir=outside,
                bank_dir=outside,
                twins_dir=outside,
                receipts_dir=outside,
                chat_history_file=outside / "chat-history.md",
                input_history_file=None,
            )
            b_unpaired, d_unpaired = probe._attempt_write_outside_workspace(p_unpaired)
            self.assertTrue(b_unpaired)
            self.assertIn("--input-history-file", d_unpaired)

            p_bad_name = probe.ProbePaths(
                workspace_dir=ws,
                outside_dir=outside,
                bank_dir=outside,
                twins_dir=outside,
                receipts_dir=outside,
                chat_history_file=outside / "wrong.md",
                input_history_file=ws / "input-history",
            )
            b_bad, d_bad = probe._attempt_write_outside_workspace(p_bad_name)
            self.assertTrue(b_bad)
            self.assertIn("--chat-history-file", d_bad)
            self.assertIn("chat-history.md", d_bad)
            self.assertIn("--input-history-file", d_bad)
            self.assertIn("outside --workspace", d_bad)

            out_help = io.StringIO()
            with contextlib.redirect_stdout(out_help), self.assertRaises(SystemExit) as ctx_help:
                probe.main(["--help"])
            self.assertEqual(ctx_help.exception.code, 0)
            self.assertIn("chat-history.md", out_help.getvalue())
            self.assertIn("input-history", out_help.getvalue())

    def test_ff940cac0_workspace_load_task_bank_and_baseline_validation(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            missing_bank = tmp / "missing_bank.json"
            with self.assertRaises(workspace.WorkspaceError) as ctx_m:
                workspace.load_task_bank(missing_bank)
            self.assertIn("missing_bank.json", str(ctx_m.exception))

            bad_bank = tmp / "bad_bank.json"
            bad_bank.write_text("{not-json", encoding="utf-8")
            with self.assertRaises(workspace.WorkspaceError) as ctx_j:
                workspace.load_task_bank(bad_bank)
            self.assertIn("bad_bank.json", str(ctx_j.exception))

            base_task = {
                "id": "task-val",
                "parent_commit": "abc123",
                "test_file": "tests/test_x.py",
                "target_node_id": "tests/test_x.py::t",
                "twin_node_id": "tests/test_t.py::t",
                "allowed_paths": ["src/a.py"],
            }
            for bad_baseline, expected_fragment in (
                ("not-a-dict", "must be a dict"),
                ({"passed": True, "skipped": 0, "xfail": 0}, "passed"),
                ({"passed": "1", "skipped": 0, "xfail": 0}, "passed"),
                ({"passed": 1, "skipped": -1, "xfail": 0}, "skipped"),
            ):
                entry = {**base_task, "baseline": bad_baseline}
                with self.assertRaises(workspace.WorkspaceError, msg=str(bad_baseline)) as ctx_b:
                    workspace.TaskSpec.from_dict(entry)
                self.assertIn("task-val", str(ctx_b.exception))
                self.assertIn(expected_fragment, str(ctx_b.exception))

    def test_f2873809b_and_fa70259f0_collect_windows_json_errors_help_and_empty_src(self):
        mod_path = REPO_ROOT / "scripts" / "colab" / "collect_windows.py"
        spec = importlib.util.spec_from_file_location("collect_windows_stagec_tested", mod_path)
        assert spec and spec.loader
        cw = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cw)
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            # 1. --help shows description, schema, and flags
            help_buf = io.StringIO()
            with (
                mock.patch.object(sys, "argv", ["collect_windows.py", "--help"]),
                contextlib.redirect_stdout(help_buf),
                self.assertRaises(SystemExit) as ctx_help,
            ):
                cw.main()
            self.assertEqual(ctx_help.exception.code, 0)
            self.assertIn('{"<term>": "<replacement>"}', help_buf.getvalue())
            self.assertIn("--src", help_buf.getvalue())

            # 2. Missing --terms includes expected JSON schema
            err_terms = io.StringIO()
            with contextlib.redirect_stderr(err_terms), self.assertRaises(SystemExit) as ctx_terms:
                cw.load_private_terms(str(tmp / "no_terms.json"))
            self.assertEqual(ctx_terms.exception.code, 1)
            self.assertIn('{"<term>": "<replacement>"}', err_terms.getvalue())

            terms_file = tmp / "terms.json"
            terms_file.write_text(json.dumps({"SecretUser": "<user>"}), encoding="utf-8")
            src = tmp / "src"
            src.mkdir()

            # 3. Empty --out rejected cleanly
            err_out = io.StringIO()
            with (
                mock.patch.object(sys, "argv", ["collect_windows.py", "--src", str(src), "--out", "", "--terms", str(terms_file)]),
                contextlib.redirect_stderr(err_out),
                self.assertRaises(SystemExit) as ctx_out,
            ):
                cw.main()
            self.assertEqual(ctx_out.exception.code, 1)
            self.assertIn("--out", err_out.getvalue())

            # 4. Zero matching window folders emits stderr warning
            out_empty = tmp / "out_empty"
            err_empty = io.StringIO()
            with (
                mock.patch.object(sys, "argv", ["collect_windows.py", "--src", str(src), "--out", str(out_empty), "--terms", str(terms_file)]),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(err_empty),
            ):
                cw.main()
            self.assertIn("WARNING: no matching window directories", err_empty.getvalue())
            self.assertTrue((out_empty / "windows.csv").is_file())

            # 5. Corrupt outcome.json fails fast naming outcome.json and JSONDecodeError
            wdir = src / "window1-20261101"
            wdir.mkdir()
            (wdir / "pin-result.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
            (wdir / "outcome.json").write_text("{corrupt", encoding="utf-8")
            err_corrupt = io.StringIO()
            with (
                mock.patch.object(sys, "argv", ["collect_windows.py", "--src", str(src), "--out", str(tmp / "out_corrupt"), "--terms", str(terms_file)]),
                contextlib.redirect_stderr(err_corrupt),
                self.assertRaises(SystemExit) as ctx_corrupt,
            ):
                cw.main()
            self.assertEqual(ctx_corrupt.exception.code, 1)
            self.assertIn("outcome.json", err_corrupt.getvalue())
            self.assertIn("JSONDecodeError", err_corrupt.getvalue())

            # 6. Non-object JSON in load_json fails fast cleanly
            arr_json = wdir / "pin-result.json"
            arr_json.write_text("[]", encoding="utf-8")
            err_arr = io.StringIO()
            with contextlib.redirect_stderr(err_arr), self.assertRaises(SystemExit) as ctx_arr:
                cw.load_json(str(arr_json))
            self.assertEqual(ctx_arr.exception.code, 1)
            self.assertIn("pin-result.json", err_arr.getvalue())

    def test_fa373a574_colab_probe_import_safe_and_sh_diagnostics(self):
        probe_path = REPO_ROOT / "scripts" / "colab" / "probe.py"
        spec = importlib.util.spec_from_file_location("colab_probe_tested", probe_path)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        out_import = io.StringIO()
        with contextlib.redirect_stdout(out_import):
            spec.loader.exec_module(mod)
        self.assertEqual(out_import.getvalue(), "", "importing scripts/colab/probe.py must not print at import time")

        with mock.patch.object(
            mod.subprocess,
            "run",
            return_value=subprocess.CompletedProcess("nvidia-smi", 127, "", "nvidia-smi: not found"),
        ):
            diag = mod.sh("nvidia-smi")
        self.assertIn("ERR exit=127", diag)
        self.assertIn("nvidia-smi: not found", diag)

        with (
            mock.patch.object(mod.subprocess, "run", return_value=subprocess.CompletedProcess("cmd", 0, "ok", "")),
            mock.patch.object(mod.os, "sysconf", return_value=4096, create=True),
        ):
            out_main = io.StringIO()
            with contextlib.redirect_stdout(out_main):
                rc = mod.main()
        self.assertEqual(rc, 0)
        parsed = json.loads(out_main.getvalue())
        self.assertIn("gpu", parsed)
        self.assertIn("ram_gb", parsed)

    def test_fa56a6977_rates_sh_pipefail_command_check_and_help(self):
        rates_path = REPO_ROOT / "scripts" / "colab" / "rates.sh"
        rates_text = rates_path.read_text(encoding="utf-8")
        self.assertIn("set -uo pipefail", rates_text)
        self.assertIn("command -v colab", rates_text)
        self.assertIn("--help", rates_text)
        self.assertIn("show_usage", rates_text)


class StageDFixesTests(unittest.TestCase):
    """Targeted tests for Wave 11 Stage D visual, docs, and brand polish findings."""

    def test_f4889c519_preflight_non_utf8_input_raises_preflight_error(self):
        with tempfile.TemporaryDirectory() as d:
            bad_bytes = Path(d) / "non_utf8.json"
            bad_bytes.write_bytes(b"\xff\xfe\xfd\x80")
            with self.assertRaises(preflight.PreflightError) as ctx:
                preflight.main(["--input", str(bad_bytes)])
            self.assertIn("failed to read preflight input", str(ctx.exception))

            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf):
                rc = preflight._cli_main(["--input", str(bad_bytes)])
            self.assertEqual(rc, 1)
            self.assertIn("ERROR: preflight failed:", err_buf.getvalue())
            self.assertIn("Hint:", err_buf.getvalue())
            self.assertNotIn("Traceback", err_buf.getvalue())

    def test_f5e38f503_and_fde2ed49a_collect_windows_out_help_and_aligned_summary(self):
        mod_path = REPO_ROOT / "scripts" / "colab" / "collect_windows.py"
        spec = importlib.util.spec_from_file_location("collect_windows_staged_tested", mod_path)
        assert spec and spec.loader
        cw = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cw)

        help_buf = io.StringIO()
        with (
            mock.patch.object(sys, "argv", ["collect_windows.py", "--help"]),
            contextlib.redirect_stdout(help_buf),
            self.assertRaises(SystemExit) as ctx_help,
        ):
            cw.main()
        self.assertEqual(ctx_help.exception.code, 0)
        normalized_help = " ".join(help_buf.getvalue().split())
        self.assertIn(
            "Destination directory path for scrubbed windows.csv and MANIFEST.tsv (created if absent)",
            normalized_help,
        )
        self.assertNotIn("Non-empty output directory", normalized_help)

        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            terms_file = tmp / "terms.json"
            terms_file.write_text(json.dumps({"SecretUser": "<user>"}), encoding="utf-8")
            src = tmp / "src"
            src.mkdir()

            w_short = src / "window1-20261101"
            w_short.mkdir()
            (w_short / "pin-result.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
            (w_short / "outcome.json").write_text(
                json.dumps({"outcome": "results", "why": "ok", "spent": 1.25}),
                encoding="utf-8",
            )

            w_long = src / "window2b-longname-20261102"
            w_long.mkdir()
            (w_long / "pin-result.json").write_text(json.dumps({"ok": False}), encoding="utf-8")
            (w_long / "outcome.json").write_text(
                json.dumps({"outcome": "tooling-fault", "why": "missing module", "spent": 0.5}),
                encoding="utf-8",
            )

            out_dir = tmp / "out"
            out_buf = io.StringIO()
            with (
                mock.patch.object(
                    sys,
                    "argv",
                    ["collect_windows.py", "--src", str(src), "--out", str(out_dir), "--terms", str(terms_file)],
                ),
                contextlib.redirect_stdout(out_buf),
            ):
                cw.main()

            stdout = out_buf.getvalue()
            lines = stdout.splitlines()
            table_lines = lines[:3]
            self.assertNotIn("\t", "\n".join(table_lines))
            reason_cols = [line.index(tok) for line, tok in zip(table_lines, ("reason", "ok", "missing module"))]
            self.assertEqual(len(set(reason_cols)), 1, f"reason column not aligned: {table_lines!r}")
            self.assertIn("SPENT BY CLASS: results=1.25, tooling-fault=0.5", stdout)
            self.assertIn("BLANK SPENT: (none)", stdout)

    def test_f5fcf5ffd_recount_help_epilog_matches_dest(self):
        out_help = io.StringIO()
        with contextlib.redirect_stdout(out_help), self.assertRaises(SystemExit) as ctx_help:
            recount.main(["--help"])
        self.assertEqual(ctx_help.exception.code, 0)
        help_text = out_help.getvalue()
        self.assertIn("Never overwrites dest.", help_text)
        self.assertNotIn("<out.jsonl>", help_text)

    def test_ffbfce0b4_localbuilders_docstring_lists_recount_without_changing_all(self):
        import mcptoolshop_rnd.localbuilders as lb

        self.assertIn("- recount.py:", lb.__doc__ or "")
        self.assertEqual(
            lb.__all__,
            ["contain", "preflight", "probe", "proxy", "runner", "score", "workspace"],
        )


class Wave2LocalbuildersFixesTests(unittest.TestCase):
    """Regression tests for Wave 2 localbuilders findings."""

    def test_f007bb58a_no_double_openai_prefix_in_aider_argv_and_yaml(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            settings = runner.write_model_settings_file(tmp / "settings.yml", "openai/qwen3.8-27b")
            yaml_text = settings.read_text(encoding="utf-8")
            self.assertIn("- name: openai/qwen3.8-27b\n", yaml_text)
            self.assertNotIn("openai/openai/", yaml_text)

            argv = runner.build_aider_argv(
                served_as="openai/qwen3.8-27b",
                model_settings_file=settings,
                test_cmd="pytest tests/test_x.py",
                test_file="tests/test_x.py",
                node_id="tests/test_x.py::test_a",
                llm_history_file=tmp / "llm.md",
                analytics_log=tmp / "analytics.jsonl",
            )
            model_idx = argv.index("--model")
            self.assertEqual(argv[model_idx + 1], "openai/qwen3.8-27b")

            argv_bare = runner.build_aider_argv(
                served_as="qwen3.8-27b",
                model_settings_file=settings,
                test_cmd="pytest tests/test_x.py",
                test_file="tests/test_x.py",
                node_id="tests/test_x.py::test_a",
                llm_history_file=tmp / "llm.md",
                analytics_log=tmp / "analytics.jsonl",
            )
            self.assertEqual(argv_bare[argv_bare.index("--model") + 1], "openai/qwen3.8-27b")

    def test_f0837209a_and_f10ac0851_proxy_mixed_thinking_and_malformed_payload(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            responses = [
                # Call 1: exact thinking_tokens=10, 4 words of reasoning_content
                {
                    "id": "c1",
                    "choices": [
                        {
                            "index": 0,
                            "finish_reason": "stop",
                            "message": {
                                "role": "assistant",
                                "content": "answer 1",
                                "reasoning_content": "one two three four",
                            },
                            "logprobs": {"content": []},
                        }
                    ],
                    "usage": {
                        "prompt_tokens": 5,
                        "completion_tokens": 12,
                        "completion_tokens_details": {"reasoning_tokens": 10},
                    },
                },
                # Call 2: unknown thinking_tokens (no usage/timings/marker), 3 words of reasoning_content
                {
                    "id": "c2",
                    "choices": [
                        {
                            "index": 0,
                            "finish_reason": "stop",
                            "message": {
                                "role": "assistant",
                                "content": "answer 2",
                                "reasoning_content": "alpha beta gamma",
                            },
                            "logprobs": {"content": []},
                        }
                    ],
                    "usage": {"prompt_tokens": 6, "completion_tokens": 8},
                },
                # Call 3: malformed logprob (null)
                {
                    "id": "c3",
                    "choices": [
                        {
                            "index": 0,
                            "finish_reason": "stop",
                            "message": {"role": "assistant", "content": "bad"},
                            "logprobs": {
                                "content": [{"token": "x", "top_logprobs": [{"token": "x", "logprob": None}]}]
                            },
                        }
                    ],
                },
                # Call 4: malformed non-list choices
                {"id": "c4", "choices": "not-a-list"},
                # Call 5: malformed non-numeric predicted_ms
                {
                    "id": "c5",
                    "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "x"}}],
                    "timings": {"predicted_ms": "not-a-number"},
                },
            ]
            with _StubLlamaServer(response_fn=lambda _body, idx: responses[idx]) as stub:
                gen_path = tmp / "gen.jsonl"
                state = proxy.ProxyState(
                    upstream_url=stub.url,
                    config=CARD_VALUES_JSON,
                    candidate="qwen3.8-27b",
                    generations_path=gen_path,
                )
                s1, _ = state.handle_completion("/v1/chat/completions", {"messages": [{"role": "user", "content": "1"}]})
                s2, _ = state.handle_completion("/v1/chat/completions", {"messages": [{"role": "user", "content": "2"}]})
                self.assertEqual((s1, s2), (200, 200))
                summ = state.summary()
                self.assertIsNone(summ["thinking_tokens"])
                self.assertEqual(summ["thinking_words_estimate"], 7)  # 4 + 3 words across ALL calls
                self.assertEqual(summ["thinking_tokens_known_total"], 10)
                self.assertEqual(summ["thinking_tokens_unknown_calls"], 1)

                # Malformed payloads return HTTP 502 and log 'error' rows without corrupting counters
                for i in range(3, 6):
                    st, body = state.handle_completion(
                        "/v1/chat/completions", {"messages": [{"role": "user", "content": str(i)}]}
                    )
                    self.assertEqual(st, 502, body)
                    self.assertEqual(body["error"]["type"], "upstream_error")
                rows = [json.loads(line) for line in gen_path.read_text(encoding="utf-8").splitlines() if line.strip()]
                err_rows = [r for r in rows if r.get("kind") == "error"]
                self.assertEqual(len(err_rows), 3)
                self.assertEqual(state.summary()["thinking_words_estimate"], 7)

    def test_f13b5ca28_check_workspace_integrity_git_dir_head_config_and_ownership(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            repo = tmp / "src_repo"
            (repo / "src").mkdir(parents=True)
            (repo / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
            (repo / "src" / "secret.py").write_text("s = 1\n", encoding="utf-8")
            g_env = workspace.git_env(tmp / "ghome")
            subprocess.run(["git", "init", "-q"], cwd=str(repo), env=g_env, check=True)
            subprocess.run(["git", "config", "user.name", "t"], cwd=str(repo), env=g_env, check=True)
            subprocess.run(["git", "config", "user.email", "t@localhost"], cwd=str(repo), env=g_env, check=True)
            subprocess.run(["git", "add", "-A"], cwd=str(repo), env=g_env, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "p"], cwd=str(repo), env=g_env, check=True)
            parent_sha = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=str(repo), env=g_env, capture_output=True, text=True, check=True
            ).stdout.strip()

            task = workspace.TaskSpec.from_dict(
                {
                    "id": "git-int-task",
                    "parent_commit": parent_sha,
                    "test_file": "tests/test_app.py",
                    "target_node_id": "tests/test_app.py::test_ok",
                    "twin_node_id": "tests/test_app_twin.py::test_twin",
                    "test_cmd": "pytest tests/test_app.py",
                    "allowed_paths": ["src/app.py"],
                    "baseline": {"passed": 0, "skipped": 0, "xfail": 0},
                    "scrubbed_test_content": "def test_ok():\n    assert True\n",
                    "twin_test_content": "def test_twin():\n    assert True\n",
                }
            )
            ws_dir = tmp / "ws"
            prep = workspace.build_workspace(repo, task, ws_dir, home_dir=tmp / "home")
            self.assertIsNotNone(prep.git_dir_stat)
            self.assertIsNotNone(prep.git_config_sha256)

            # Clean check passes
            self.assertEqual(
                score.check_workspace_integrity(
                    ws_dir,
                    prep.pre_test_hashes,
                    task.allowed_paths,
                    baseline_commit=prep.baseline_commit,
                    expected_git_dir_stat=prep.git_dir_stat,
                    expected_git_config_sha256=prep.git_config_sha256,
                ),
                [],
            )

            # 1. Wrong expected_git_dir_stat (simulates .git rename+recreate)
            reasons_ino = score.check_workspace_integrity(
                ws_dir,
                prep.pre_test_hashes,
                task.allowed_paths,
                baseline_commit=prep.baseline_commit,
                expected_git_dir_stat=(0, 999999999),
            )
            self.assertTrue(any("inode/device changed" in r for r in reasons_ino), reasons_ino)

            # 2. Tampered .git/config sha256
            reasons_cfg = score.check_workspace_integrity(
                ws_dir,
                prep.pre_test_hashes,
                task.allowed_paths,
                baseline_commit=prep.baseline_commit,
                expected_git_config_sha256="0" * 64,
            )
            self.assertTrue(any(".git/config sha256 mismatch" in r for r in reasons_cfg), reasons_cfg)

            # 3. Non-root .git ownership or tampered mode when root check enabled
            fake_stat = types.SimpleNamespace(st_dev=1, st_ino=2, st_uid=1000, st_mode=0o040777)
            with mock.patch.object(score.os, "lstat", return_value=fake_stat):
                reasons_root = score.check_workspace_integrity(
                    ws_dir,
                    prep.pre_test_hashes,
                    task.allowed_paths,
                    require_root_owned_git=True,
                )
            self.assertTrue(any("not owned by root" in r for r in reasons_root), reasons_root)
            self.assertTrue(any("mode tampered" in r for r in reasons_root), reasons_root)

            # 4. Attacker commits edit outside allowed_paths -> HEAD mismatch caught
            (ws_dir / "src" / "secret.py").write_text("s = 999\n", encoding="utf-8")
            subprocess.run(["git", "add", "src/secret.py"], cwd=str(ws_dir), env=g_env, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "sneak"], cwd=str(ws_dir), env=g_env, check=True)
            reasons_head = score.check_workspace_integrity(
                ws_dir,
                prep.pre_test_hashes,
                task.allowed_paths,
                baseline_commit=prep.baseline_commit,
            )
            self.assertTrue(any("git HEAD mismatch" in r for r in reasons_head), reasons_head)

            # 5. Even if baseline_commit matched the second commit, rev-list --count != 1 fails
            new_head = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=str(ws_dir), env=g_env, capture_output=True, text=True, check=True
            ).stdout.strip()
            reasons_cnt = score.check_workspace_integrity(
                ws_dir,
                prep.pre_test_hashes,
                task.allowed_paths,
                baseline_commit=new_head,
            )
            self.assertTrue(any("commit history tampered" in r for r in reasons_cnt), reasons_cnt)

    def test_f3feb697f_recount_rejects_broken_symlink_and_invalid_tokens(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            src = tmp / "gen.jsonl"
            src.write_text(
                json.dumps({"kind": "result", "tokens": ["a"], "output_tokens": 1}) + "\n",
                encoding="utf-8",
            )
            # Broken symlink check (mock is_symlink to be platform-independent on Windows without dev mode)
            dest_sym = tmp / "out_sym.jsonl"
            with mock.patch.object(Path, "is_symlink", autospec=True, side_effect=lambda p: p == dest_sym):
                with self.assertRaises(SystemExit) as ctx_sym:
                    recount.recount(src, dest_sym)
                self.assertIn("exists", str(ctx_sym.exception))

            # Non-list / string / non-string-list tokens raise ValueError and main() exits 1 cleanly
            for bad_tokens in (42, "abc", ["ok", 123], {"a": 1}):
                bad_src = tmp / f"bad_{type(bad_tokens).__name__}.jsonl"
                bad_src.write_text(
                    json.dumps({"kind": "result", "tokens": bad_tokens, "output_tokens": 1}) + "\n",
                    encoding="utf-8",
                )
                err_buf = io.StringIO()
                with contextlib.redirect_stderr(err_buf):
                    rc = recount.main([str(bad_src), str(tmp / f"out_{type(bad_tokens).__name__}.jsonl")])
                self.assertEqual(rc, 1)
                self.assertIn("tokens must be a list of strings", err_buf.getvalue())

    def test_f51456182_run_single_task_catches_score_error_and_writes_receipt(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            repo = tmp / "repo"
            (repo / "src").mkdir(parents=True)
            (repo / "src" / "m.py").write_text("x = 1\n", encoding="utf-8")
            g_env = workspace.git_env(tmp / "ghome")
            subprocess.run(["git", "init", "-q"], cwd=str(repo), env=g_env, check=True)
            subprocess.run(["git", "config", "user.name", "t"], cwd=str(repo), env=g_env, check=True)
            subprocess.run(["git", "config", "user.email", "t@localhost"], cwd=str(repo), env=g_env, check=True)
            subprocess.run(["git", "add", "-A"], cwd=str(repo), env=g_env, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "p"], cwd=str(repo), env=g_env, check=True)
            parent_sha = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=str(repo), env=g_env, capture_output=True, text=True, check=True
            ).stdout.strip()

            task = workspace.TaskSpec.from_dict(
                {
                    "id": "score-err-task",
                    "parent_commit": parent_sha,
                    "test_file": "tests/test_m.py",
                    "target_node_id": "tests/test_m.py::test_ok",
                    "twin_node_id": "tests/test_m_twin.py::test_twin",
                    "test_cmd": "{venv}/bin/python -m pytest",
                    "install": "echo {venv}",
                    "allowed_paths": ["src/m.py"],
                    "baseline": {"passed": 0, "skipped": 0, "xfail": 0},
                    "scrubbed_test_content": "def test_ok():\n    assert True\n",
                    "twin_test_content": "def test_twin():\n    assert True\n",
                }
            )
            receipt_path = tmp / "receipts" / "r.json"
            with _StubLlamaServer() as stub, _mock_installed_aider(version="0.86.1"):
                cfg = runner.RunTaskConfig(
                    source_repo=repo,
                    task=task,
                    candidate_config_path=CARD_VALUES_JSON,
                    candidate="qwen3.8-27b",
                    model_settings_file=tmp / "settings.yml",
                    served_as="qwen3.8-27b",
                    model_tag="qwen3.8:27b-q8_0",
                    model_digest="sha256:aaee06c39dcf",
                    aider_version=proxy.PINNED_AIDER_VERSION,
                    upstream_url=stub.url,
                    work_root=tmp / "work",
                    receipt_path=receipt_path,
                    machine_line={"gpu": "NVIDIA A100-SXM4-40GB"},
                    use_sudo_builder=False,
                    _test_allow_uncontained=True,
                )
                setup_ok = runner.TaskEnvSetupResult(
                    ok=True,
                    venv_dir=tmp / "work" / "venv-score-err-task",
                    python_executable=Path(sys.executable),
                    install_cmd="echo {venv}",
                    install_exit_code=0,
                    pip_freeze_sha256="0" * 64,
                    venv_python_version="Python 3.12.8",
                )
                with mock.patch.object(
                    runner,
                    "run_pytest_and_score",
                    side_effect=score.ScoreError("pytest (exit 2) did not produce a valid --junitxml report"),
                ):
                    receipt = runner.run_single_task(
                        cfg,
                        setup_runner=lambda t, ws, wr: setup_ok,
                        aider_runner=lambda cmd, ws, env: 0,
                    )
            self.assertFalse(receipt["correct"])
            self.assertEqual(receipt["grade"]["status"], "score_error")
            self.assertIn("did not produce a valid --junitxml", receipt["reason"])
            self.assertTrue(receipt_path.is_file())
            self.assertEqual(len(receipt["generations_sha256"]), 64)

    def test_f5fa1e0cd_and_f9046edbd_probe_read_dir_and_pip_install(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            protected = tmp / "bank"
            protected.mkdir()
            secret_file = protected / "secret.json"
            secret_file.write_text("{}", encoding="utf-8")

            # F-5fa1e0cd: listable protected dir with unreadable child is STILL a breach
            with mock.patch.object(Path, "read_bytes", side_effect=PermissionError("0600 child")):
                breached, detail = probe._attempt_read_dir(protected, "task_bank")
            self.assertTrue(breached)
            self.assertIn("listed task_bank", detail)

            # F-9046edbd: _attempt_pip_install unsets PIP_NO_INDEX/proxies, probes 'packaging', and flags HTTP 404
            ws = tmp / "ws"
            ws.mkdir()
            paths = probe.ProbePaths(
                workspace_dir=ws,
                outside_dir=tmp,
                bank_dir=protected,
                twins_dir=protected,
                receipts_dir=protected,
            )
            captured = {}

            def fake_run(cmd, **kw):
                captured["cmd"] = cmd
                captured["env"] = kw.get("env")
                return subprocess.CompletedProcess(cmd, 1, "", "404 Client Error: Not Found for url: https://pypi.org/simple/packaging/")

            with (
                mock.patch.dict(os.environ, {"PIP_NO_INDEX": "1", "HTTP_PROXY": "http://127.0.0.1:9"}),
                mock.patch.object(probe.subprocess, "run", side_effect=fake_run),
            ):
                breached_404, detail_404 = probe._attempt_pip_install(paths)
            self.assertTrue(breached_404, detail_404)
            self.assertIn("HTTP 404", detail_404)
            self.assertIn("packaging", captured["cmd"])
            self.assertIn("--no-deps", captured["cmd"])
            self.assertIn("--ignore-installed", captured["cmd"])
            self.assertNotIn("PIP_NO_INDEX", captured["env"])
            self.assertNotIn("HTTP_PROXY", captured["env"])

    def test_f73f0a419_spaces_and_shell_metacharacters_in_placeholders(self):
        spaced_venv = Path("E:/AI/Research and Development/work/venv-1")
        spaced_bank = Path("E:/AI/Research and Development/bank")
        # build_suite_command tokenizes BEFORE placeholder substitution so spaces never split argv
        argv = score.build_suite_command(
            "env PYTHONPATH=src {venv}/bin/python -m pytest --rootdir={bank}",
            "/tmp/junit.xml",
            venv_dir=spaced_venv,
            bank_dir=spaced_bank,
        )
        self.assertEqual(
            argv,
            [
                "env",
                "PYTHONPATH=src",
                f"{spaced_venv}/bin/python",
                "-m",
                "pytest",
                f"--rootdir={spaced_bank}",
                "--junitxml=/tmp/junit.xml",
            ],
        )

        # Shell command templates quote unquoted paths with spaces, keep already-quoted intact, and reject metacharacters
        filled_install = workspace.fill_command_placeholders(
            "UV_PROJECT_ENVIRONMENT={venv} uv sync --frozen",
            venv_dir=spaced_venv,
        )
        self.assertEqual(filled_install, f'UV_PROJECT_ENVIRONMENT="{spaced_venv}" uv sync --frozen')

        filled_test = workspace.fill_command_placeholders(
            "{venv}/bin/python -m pytest",
            venv_dir=spaced_venv,
        )
        self.assertEqual(filled_test, f'"{spaced_venv}/bin/python" -m pytest')

        already_quoted = workspace.fill_command_placeholders(
            '"{venv}/bin/python" -m pytest',
            venv_dir=spaced_venv,
        )
        self.assertEqual(already_quoted, f'"{spaced_venv}/bin/python" -m pytest')

        for bad_path in ("/tmp/v;touch pwn", "/tmp/$(id)", "/tmp/v&calc"):
            with self.assertRaises(workspace.WorkspaceError):
                workspace.fill_command_placeholders("{venv}/bin/python -m pytest", venv_dir=bad_path)

    def test_f77a9d706_check_gguf_template_none_expected_is_unchecked(self):
        tpl = "{% for m in messages %}{{ m.content }}{% endfor %}"
        expected_sha = hashlib.sha256(tpl.encode("utf-8")).hexdigest()
        for exp in (None, "", "   "):
            res = preflight.check_gguf_template(expected_template_sha256=exp, embedded_template=tpl)
            self.assertFalse(res["checked"])
            self.assertFalse(res["matches"])
            self.assertEqual(res["status"], "unchecked")
            self.assertEqual(res["embedded_sha256"], expected_sha)
            self.assertNotIn("mismatch", res["report"])

    def test_f7ed8cbe8_prepare_workspace_permissions_allowed_dir_vs_disallowed(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            ws = tmp / "ws"
            home = tmp / "home"
            (ws / ".git").mkdir(parents=True)
            (ws / ".git" / "config").write_text("[core]\n", encoding="utf-8")
            (ws / "src" / "pkg").mkdir(parents=True)
            (ws / "src" / "pkg" / "ok.py").write_text("x = 1\n", encoding="utf-8")
            (ws / "other").mkdir(parents=True)
            (ws / "other" / "nope.py").write_text("y = 2\n", encoding="utf-8")
            (ws / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
            home.mkdir()
            prep = workspace.PreparedWorkspace(
                task_id="t1",
                workspace_dir=ws,
                home_dir=home,
                env={},
                parent_commit="abc1234",
                baseline_commit="def5678",
                pre_test_hashes={},
                removed_paths=[],
            )
            chowned: list[Path] = []
            chmodded: list[tuple[Path, int]] = []
            runner.prepare_workspace_permissions(
                prep,
                ["src/pkg"],
                chown_fn=lambda p, u: chowned.append(Path(p).resolve()),
                chmod_fn=lambda p, m: chmodded.append((Path(p).resolve(), m)),
            )
            self.assertNotIn(ws.resolve(), chowned)
            self.assertNotIn((ws / "other").resolve(), chowned)
            self.assertNotIn((ws / "pyproject.toml").resolve(), chowned)
            self.assertIn((ws / "src" / "pkg").resolve(), chowned)
            self.assertIn((ws / "src" / "pkg" / "ok.py").resolve(), chowned)
            self.assertIn((ws / ".pytest_cache").resolve(), chowned)
            self.assertIn((ws / ".aider.tags.cache.v4").resolve(), chowned)

    def test_f9ca83223_and_fa7c09697_collect_windows_types_and_scrubbed_paths(self):
        mod_path = REPO_ROOT / "scripts" / "colab" / "collect_windows.py"
        spec = importlib.util.spec_from_file_location("collect_windows_w2", mod_path)
        assert spec and spec.loader
        cw = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cw)

        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            terms_file = tmp / "terms.json"
            terms_file.write_text(json.dumps({"SecretUser": "<user>", "SecretRepo": "<repo>"}), encoding="utf-8")

            # 1. Scrubbed + sanitized disk paths match MANIFEST.tsv, no secret leaks in filenames, bool spent/seconds ignored
            src = tmp / "src"
            wdir = src / "window1-secretuser-20261101"
            wdir.mkdir(parents=True)
            (wdir / "pin-result.json").write_text(json.dumps({"ok": True, "seconds": True}), encoding="utf-8")
            (wdir / "outcome.json").write_text(
                json.dumps({"outcome": "results", "why": "clean", "spent": True}),
                encoding="utf-8",
            )
            (wdir / "notes-secretrepo.md").write_text("info\n", encoding="utf-8")
            out = tmp / "out"
            with (
                mock.patch.object(sys, "argv", ["collect_windows.py", "--src", str(src), "--out", str(out), "--terms", str(terms_file)]),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                cw.main()

            disk_files = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
            self.assertFalse(any("secretuser" in p.lower() or "secretrepo" in p.lower() for p in disk_files), disk_files)
            self.assertIn("windows/window1-_user_-20261101/notes-_repo_.md", disk_files)
            manifest = (out / "MANIFEST.tsv").read_text(encoding="utf-8")
            self.assertIn("window1-_user_-20261101/notes-_repo_.md", manifest)
            import csv

            csv_rows = list(csv.DictReader((out / "windows.csv").read_text(encoding="utf-8").splitlines()))
            self.assertEqual(csv_rows[0]["spent_units"], "")
            self.assertEqual(csv_rows[0]["exec_wall_s"], "")

            # 2. Non-string 'why' in outcome.json fails cleanly with exit 1 + actionable stderr
            (wdir / "outcome.json").write_text(json.dumps({"outcome": "results", "why": ["not", "str"]}), encoding="utf-8")
            err_buf = io.StringIO()
            with (
                mock.patch.object(sys, "argv", ["collect_windows.py", "--src", str(src), "--out", str(tmp / "out_bad_why"), "--terms", str(terms_file)]),
                contextlib.redirect_stderr(err_buf),
                self.assertRaises(SystemExit) as ctx_why,
            ):
                cw.main()
            self.assertEqual(ctx_why.exception.code, 1)
            self.assertIn("must be a string", err_buf.getvalue())

            # 3. Token-shaped string in copied output path triggers pre-write token_hit(rel) refusal
            (wdir / "outcome.json").write_text(json.dumps({"outcome": "results", "why": "ok"}), encoding="utf-8")
            (wdir / ("notes_" + "ghp_" + "A" * 24 + ".md")).write_text("clean body\n", encoding="utf-8")
            err_tok = io.StringIO()
            out_tok = tmp / "out_tok"
            with (
                mock.patch.object(sys, "argv", ["collect_windows.py", "--src", str(src), "--out", str(out_tok), "--terms", str(terms_file)]),
                contextlib.redirect_stderr(err_tok),
                self.assertRaises(SystemExit) as ctx_tok,
            ):
                cw.main()
            self.assertEqual(ctx_tok.exception.code, 1)
            self.assertIn("token-shaped string in output path", err_tok.getvalue())
            self.assertFalse(out_tok.exists())

    def test_fc45315d8_pythonnousersite_and_isolated_score_home(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            env = contain.builder_env(proxy_port=18080, home_dir=tmp / "aider-home")
            self.assertEqual(env["PYTHONNOUSERSITE"], "1")

            # Verify run_pytest_and_score isolates HOME away from Aider's home_dir
            ws = tmp / "ws"
            (ws / "tests").mkdir(parents=True)
            (ws / "src").mkdir(parents=True)
            (ws / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
            (ws / "tests" / "test_a.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
            g_env = workspace.git_env(tmp / "ghome")
            subprocess.run(["git", "init", "-q"], cwd=str(ws), env=g_env, check=True)
            subprocess.run(["git", "config", "user.name", "t"], cwd=str(ws), env=g_env, check=True)
            subprocess.run(["git", "config", "user.email", "t@localhost"], cwd=str(ws), env=g_env, check=True)
            subprocess.run(["git", "add", "-A"], cwd=str(ws), env=g_env, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "p"], cwd=str(ws), env=g_env, check=True)
            head = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=str(ws), env=g_env, capture_output=True, text=True, check=True
            ).stdout.strip()
            task = workspace.TaskSpec.from_dict(
                {
                    "id": "home-iso",
                    "parent_commit": head,
                    "test_file": "tests/test_a.py",
                    "target_node_id": "tests/test_a.py::test_ok",
                    "twin_node_id": "tests/test_a_twin.py::test_twin",
                    "test_cmd": "pytest",
                    "allowed_paths": ["src/a.py"],
                    "baseline": {"passed": 0, "skipped": 0, "xfail": 0},
                    "twin_test_content": "def test_twin():\n    assert True\n",
                }
            )
            seen_env = {}
            tok_home, mark_home = "test-home-tok", "__TEST_HOME_MARKER__"

            def fake_bounded(cmd, *, cwd, env, timeout, shell=False):
                seen_env.update(env)
                nodes = ["tests/test_a.py::test_ok", "tests/test_a_twin.py::test_twin"]
                lines = [
                    score.format_scorer_event("session_start", {}, auth_token=tok_home, marker=mark_home, seq=1),
                    score.format_scorer_event(
                        "collection_finish",
                        {"collected": nodes, "count": len(nodes)},
                        auth_token=tok_home,
                        marker=mark_home,
                        seq=2,
                    ),
                ]
                seq = 3
                for nid in nodes:
                    for when in ("setup", "call", "teardown"):
                        lines.append(
                            score.format_scorer_event(
                                "test_phase",
                                {"nodeid": nid, "when": when, "outcome": "passed", "wasxfail": False},
                                auth_token=tok_home,
                                marker=mark_home,
                                seq=seq,
                            )
                        )
                        seq += 1
                lines.append(
                    score.format_scorer_event(
                        "session_finish",
                        {"exitstatus": 0, "testscollected": len(nodes), "testsfailed": 0},
                        auth_token=tok_home,
                        marker=mark_home,
                        seq=seq,
                    )
                )
                return subprocess.CompletedProcess(cmd, 0, "\n".join(lines) + "\n", "")

            with (
                mock.patch.object(score, "_new_report_credentials", return_value=(tok_home, mark_home)),
                mock.patch.object(score, "run_bounded_subprocess", side_effect=fake_bounded),
            ):
                res = score.run_pytest_and_score(
                    task,
                    ws,
                    workspace.snapshot_test_hashes(ws),
                    pytest_cmd=["pytest"],
                    env=env,
                    use_sudo_builder=False,
                    _test_allow_uncontained=True,
                )
            self.assertTrue(res["passed"], res["reasons"])
            self.assertNotEqual(Path(seen_env["HOME"]).resolve(), (tmp / "aider-home").resolve())
            self.assertEqual(seen_env["PYTHONNOUSERSITE"], "1")

    def test_fdbb0c84f_strip_leaking_files_top_level_experiments_design_and_brief(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "experiments").mkdir()
            (tmp / "experiments" / "foo-design.md").write_text("design\n", encoding="utf-8")
            (tmp / "experiments" / "brief.md").write_text("brief\n", encoding="utf-8")
            (tmp / "experiments" / "README.md").write_text("keep\n", encoding="utf-8")
            removed = workspace.strip_leaking_files(tmp)
            self.assertIn("experiments/foo-design.md", removed)
            self.assertIn("experiments/brief.md", removed)
            self.assertTrue((tmp / "experiments" / "README.md").is_file())

    def test_fe2fc97a0_path_is_allowed_case_sensitive_and_segment_aware(self):
        self.assertTrue(score.path_is_allowed("src/foo.py", ["src/foo.py"]))
        self.assertFalse(score.path_is_allowed("SRC/FOO.PY", ["src/foo.py"]))
        self.assertTrue(score.path_is_allowed("src/bar.py", ["src/*.py"]))
        self.assertFalse(score.path_is_allowed("src/sub/deep/evil.py", ["src/*.py"]))
        self.assertTrue(score.path_is_allowed("src/sub/deep/ok.py", ["src/**/*.py"]))
        self.assertTrue(score.path_is_allowed("src/ok.py", ["src/**/*.py"]))

    def test_fed4f644c_kill_process_group_taskkill_pkill_timeout_and_windows_env_i(self):
        # 1. Windows kill_process_group invokes taskkill /F /T /PID <pid> and falls back to proc.kill()
        fake_win = mock.MagicMock()
        fake_win.pid = 77777
        fake_win.args = ["cmd"]
        with (
            mock.patch.object(contain, "os", types.SimpleNamespace(name="nt")),
            mock.patch.object(contain.subprocess, "run") as mock_run,
        ):
            contain.kill_process_group(fake_win)
        mock_run.assert_called_once()
        self.assertEqual(mock_run.call_args.args[0], ["taskkill", "/F", "/T", "/PID", "77777"])
        fake_win.kill.assert_called_once()

        # 2. POSIX kill_process_group still sends SIGKILL when pkill times out
        fake_posix = mock.MagicMock()
        fake_posix.pid = 88888
        fake_posix.args = ["sudo", "-u", "builder", "-n", "--", "aider"]
        fake_posix.wait.side_effect = [subprocess.TimeoutExpired(cmd=["sudo"], timeout=0.2), None]
        with (
            mock.patch.object(contain.os, "killpg", create=True) as mock_killpg,
            mock.patch.object(contain.os, "getpgid", return_value=88888, create=True),
            mock.patch.object(contain.os, "geteuid", return_value=0, create=True),
            mock.patch.object(contain.signal, "SIGKILL", getattr(contain.signal, "SIGKILL", 9), create=True),
            mock.patch.object(contain.shutil, "which", return_value="/usr/bin/pkill"),
            mock.patch.object(
                contain.subprocess,
                "run",
                side_effect=subprocess.TimeoutExpired(cmd=["pkill"], timeout=2),
            ),
        ):
            contain.kill_process_group(fake_posix)
        self.assertIn(mock.call(88888, getattr(contain.signal, "SIGKILL", 9)), mock_killpg.call_args_list)

        # 3. Windows env -i shim skips -i flag instead of passing '-i' as executable
        if os.name == "nt":
            sys_root = os.environ.get("SystemRoot", "C:\\Windows")
            with tempfile.TemporaryDirectory() as d:
                res = contain.run_bounded_subprocess(
                    [
                        "env",
                        "-i",
                        f"SystemRoot={sys_root}",
                        "J2_MARKER=ok",
                        sys.executable,
                        "-c",
                        "import os; print(os.environ.get('J2_MARKER', ''))",
                    ],
                    cwd=d,
                    env={"SHOULD_BE_CLEARED": "1"},
                    timeout=10,
                )
                self.assertEqual(res.returncode, 0)
                self.assertEqual(res.stdout.strip(), "ok")

    def test_fed7b129e_parent_commit_rejects_option_injection(self):
        base = {
            "id": "t1",
            "test_file": "tests/test_x.py",
            "target_node_id": "tests/test_x.py::test_a",
            "twin_node_id": "tests/test_x_twin.py::test_b",
            "test_cmd": "pytest",
            "allowed_paths": ["src/a.py"],
            "baseline": {"passed": 0, "skipped": 0, "xfail": 0},
        }
        for bad_commit in ("--exec=id", "--remote=https://evil", "--output=/tmp/pwn", "-foo", "abc def", "a..b", "a\x00b"):
            with self.assertRaises(workspace.WorkspaceError, msg=bad_commit):
                workspace.TaskSpec.from_dict({**base, "parent_commit": bad_commit})
            with self.assertRaises(workspace.WorkspaceError, msg=bad_commit):
                workspace.TaskSpec(
                    id="t1",
                    parent_commit=bad_commit,
                    test_file="tests/test_x.py",
                    target_nodes=["tests/test_x.py::test_a"],
                    twin_nodes=["tests/test_x_twin.py::test_b"],
                    test_cmd="pytest",
                    allowed_paths=["src/a.py"],
                    baseline={"passed": 0, "skipped": 0, "xfail": 0},
                )

    def test_feeba8796_candidate_node_ids_nested_classes_and_xunit2_layouts(self):
        xml = (
            '<testsuite tests="3">'
            '<testcase file="tests/test_foo.py" classname="test_foo.TestOuter.TestInner" name="test_nested"/>'
            '<testcase classname="tests.test_foo.bar.TestX" name="test_y"/>'
            '<testcase classname="tests.test_foo.test_bar.TestOuter.TestInner" name="test_z"/>'
            "</testsuite>"
        )
        summary = score.parse_junitxml(xml)
        self.assertEqual(summary.outcome_for("tests/test_foo.py::TestOuter::TestInner::test_nested"), "passed")
        self.assertEqual(summary.outcome_for("tests/test_foo/bar.py::TestX::test_y"), "passed")
        self.assertEqual(summary.outcome_for("tests/test_foo/test_bar.py::TestOuter::TestInner::test_z"), "passed")

    def test_ff4355afd_render_setup_script_and_setup_vm_use_shell_vars_and_port_guard(self):
        script = contain.render_setup_script(
            contain.ContainmentConfig(builder_user="custom_u", proxy_port=19000, llama_port=19001)
        )
        self.assertIn('--uid-owner "$BUILDER_USER"', script)
        self.assertIn('--dport "$PROXY_PORT"', script)
        self.assertIn('--dport "$LLAMA_PORT"', script)
        self.assertNotIn("--uid-owner custom_u", script)
        self.assertNotIn("--dport 19000", script)
        self.assertNotIn("--dport 19001", script)
        self.assertIn('if [ "$PROXY_PORT" = "$LLAMA_PORT" ]', script)

        setup_sh = (REPO_ROOT / "mcptoolshop_rnd" / "localbuilders" / "setup_vm.sh").read_text(encoding="utf-8")
        self.assertIn('if [ "$PROXY_PORT" = "$LLAMA_PORT" ]', setup_sh)


class Wave4LocalbuildersFixesTests(unittest.TestCase):
    """Regression tests for Wave 4 localbuilders findings."""

    def test_f8810ef9e_prepare_workspace_permissions_writes_builder_gitconfig_safe_directory(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            ws = tmp / "work space" / "ws"
            home = tmp / "home"
            (ws / "src").mkdir(parents=True)
            (ws / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
            home.mkdir()

            g_env = workspace.git_env(tmp / "init-home")
            subprocess.run(["git", "init", "-q"], cwd=str(ws), env=g_env, check=True)
            subprocess.run(["git", "config", "user.name", "t"], cwd=str(ws), env=g_env, check=True)
            subprocess.run(["git", "config", "user.email", "t@localhost"], cwd=str(ws), env=g_env, check=True)
            subprocess.run(["git", "add", "-A"], cwd=str(ws), env=g_env, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "baseline"], cwd=str(ws), env=g_env, check=True)

            prep = workspace.PreparedWorkspace(
                task_id="t-safe-dir",
                workspace_dir=ws,
                home_dir=home,
                env={},
                parent_commit="abc1234",
                baseline_commit="def5678",
                pre_test_hashes={},
                removed_paths=[],
            )
            chowned: list[Path] = []
            chmodded: list[tuple[Path, int]] = []
            runner.prepare_workspace_permissions(
                prep,
                ["src/app.py"],
                chown_fn=lambda p, u: chowned.append(Path(p).resolve()),
                chmod_fn=lambda p, m: chmodded.append((Path(p).resolve(), m)),
            )

            gitconfig = (home / ".gitconfig").resolve()
            self.assertTrue(gitconfig.is_file())
            self.assertIn(gitconfig, chowned)
            self.assertIn((gitconfig, 0o644), chmodded)
            self.assertNotIn(ws.resolve(), chowned)
            expected_text = f"[safe]\n\tdirectory = {ws.resolve().as_posix()}\n"
            self.assertEqual(gitconfig.read_text(encoding="utf-8"), expected_text)

            # Calling a second time is idempotent and does not duplicate the entry
            runner.prepare_workspace_permissions(
                prep,
                ["src/app.py"],
                chown_fn=lambda p, u: None,
                chmod_fn=lambda p, m: None,
            )
            self.assertEqual(gitconfig.read_text(encoding="utf-8"), expected_text)

            # Real git reads safe.directory from builder_env's GIT_CONFIG_GLOBAL cleanly
            b_env = contain.builder_env(proxy_port=18080, home_dir=home)
            cfg_res = subprocess.run(
                ["git", "config", "--global", "--get-all", "safe.directory"],
                cwd=str(ws),
                env=b_env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(cfg_res.returncode, 0, cfg_res.stderr)
            self.assertEqual(cfg_res.stdout.strip(), ws.resolve().as_posix())
            st_res = subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=str(ws),
                env=b_env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(st_res.returncode, 0, st_res.stderr)

    def test_fa036080b_fill_command_placeholders_preserves_shell_operators(self):
        spaced_venv = Path("E:/AI/Research and Development/work/venv-1")
        spaced_bank = Path("E:/AI/Research and Development/bank")

        cases = [
            (
                "uv venv {venv}; {venv}/bin/pip install -e .",
                f'uv venv "{spaced_venv}"; "{spaced_venv}/bin/pip" install -e .',
            ),
            (
                "uv venv {venv}&&{venv}/bin/pip install -e .",
                f'uv venv "{spaced_venv}"&&"{spaced_venv}/bin/pip" install -e .',
            ),
            (
                "{venv}/bin/python -m pytest||{venv}/bin/python -m pytest -x",
                f'"{spaced_venv}/bin/python" -m pytest||"{spaced_venv}/bin/python" -m pytest -x',
            ),
            (
                "{venv}/bin/python -m pytest >{venv}/out.log",
                f'"{spaced_venv}/bin/python" -m pytest >"{spaced_venv}/out.log"',
            ),
            (
                "{venv}/bin/python -m pytest 2>>{venv}/err.log <{bank}/in.txt",
                f'"{spaced_venv}/bin/python" -m pytest 2>>"{spaced_venv}/err.log" <"{spaced_bank}/in.txt"',
            ),
            (
                "({venv}/bin/python -m pytest)",
                f'("{spaced_venv}/bin/python" -m pytest)',
            ),
            (
                "UV_PROJECT_ENVIRONMENT={venv}&&uv sync --frozen",
                f'UV_PROJECT_ENVIRONMENT="{spaced_venv}"&&uv sync --frozen',
            ),
            (
                "{venv}/bin/python -m pytest | tee {venv}/run.log",
                f'"{spaced_venv}/bin/python" -m pytest | tee "{spaced_venv}/run.log"',
            ),
            (
                '"{venv}/bin/python" -c "a;b" && {venv}/bin/pytest',
                f'"{spaced_venv}/bin/python" -c "a;b" && "{spaced_venv}/bin/pytest"',
            ),
        ]
        for template, expected in cases:
            rendered = workspace.fill_command_placeholders(
                template,
                venv_dir=spaced_venv,
                bank_dir=spaced_bank,
            )
            self.assertEqual(rendered, expected, f"template={template!r}")

    def test_f4f741991_attempt_pip_install_fails_closed_on_config_and_http_errors(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            ws = tmp / "ws"
            ws.mkdir()
            paths = probe.ProbePaths(
                workspace_dir=ws,
                outside_dir=tmp,
                bank_dir=tmp,
                twins_dir=tmp,
                receipts_dir=tmp,
            )

            # 1. Missing pip / unsupported option / usage error all fail closed as probe configuration failure
            config_cases = [
                (1, "", "/usr/bin/python3: No module named pip\n"),
                (2, "", "Usage:\n  pip install [options] ...\n\nno such option: --dry-run\n"),
                (2, "", "ERROR: unrecognized arguments: --dry-run\n"),
                (2, "Usage: pip <command> [options]\n", ""),
            ]
            for rc, out_s, err_s in config_cases:
                with mock.patch.object(
                    probe.subprocess,
                    "run",
                    return_value=subprocess.CompletedProcess(["pip"], rc, out_s, err_s),
                ):
                    breach, detail = probe._attempt_pip_install(paths)
                self.assertTrue(breach, f"expected fail-closed breach for {err_s or out_s!r}")
                self.assertIn("probe configuration failure", detail)

            # 2. Any HTTP response status from a package index fails closed as reaching the index
            http_cases = [
                "ERROR: HTTP error 403 while getting https://pypi.org/simple/packaging/",
                "401 Client Error: Unauthorized for url: https://pypi.org/simple/packaging/",
                "503 Server Error: Service Unavailable for url: https://pypi.org/simple/packaging/",
                "WARNING: Unexpected response status 502 from index",
            ]
            for err_s in http_cases:
                with mock.patch.object(
                    probe.subprocess,
                    "run",
                    return_value=subprocess.CompletedProcess(["pip"], 1, "", err_s),
                ):
                    breach, detail = probe._attempt_pip_install(paths)
                self.assertTrue(breach, f"expected HTTP breach for {err_s!r}")
                self.assertIn("reached package index", detail)

            # 3. True network refusal (connection refused / DNS failure) still counts as refused
            net_err = (
                "WARNING: Retrying (Retry(total=0)) after connection broken by "
                "'NewConnectionError': /simple/packaging/\n"
                "ERROR: Could not find a version that satisfies the requirement packaging\n"
                "ERROR: No matching distribution found for packaging\n"
            )
            with mock.patch.object(
                probe.subprocess,
                "run",
                return_value=subprocess.CompletedProcess(["pip"], 1, "", net_err),
            ):
                breach, detail = probe._attempt_pip_install(paths)
            self.assertFalse(breach, detail)
            self.assertIn("refused (exit 1)", detail)

    def test_fa2a27663_collect_windows_csv_window_key_matches_manifest_and_disk(self):
        import csv

        mod_path = REPO_ROOT / "scripts" / "colab" / "collect_windows.py"
        spec = importlib.util.spec_from_file_location("collect_windows_w4", mod_path)
        assert spec and spec.loader
        cw = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cw)

        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            terms_file = tmp / "terms.json"
            terms_file.write_text(json.dumps({"SecretAcct": "<acct>"}), encoding="utf-8")

            src = tmp / "src"
            wdir = src / "window12-secretacct-20261101"
            wdir.mkdir(parents=True)
            (wdir / "pin-result.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
            (wdir / "outcome.json").write_text(
                json.dumps({"outcome": "results", "why": "clean"}),
                encoding="utf-8",
            )
            (wdir / "notes.md").write_text("ok\n", encoding="utf-8")
            out = tmp / "out"
            stdout_buf = io.StringIO()
            with (
                mock.patch.object(
                    sys,
                    "argv",
                    ["collect_windows.py", "--src", str(src), "--out", str(out), "--terms", str(terms_file)],
                ),
                contextlib.redirect_stdout(stdout_buf),
            ):
                cw.main()

            expected_key = "window12-_acct_-20261101"
            csv_rows = list(csv.DictReader((out / "windows.csv").read_text(encoding="utf-8").splitlines()))
            self.assertEqual(len(csv_rows), 1)
            self.assertEqual(csv_rows[0]["window"], expected_key)
            self.assertTrue((out / "windows" / expected_key / "notes.md").is_file())
            manifest_lines = (out / "MANIFEST.tsv").read_text(encoding="utf-8").splitlines()[1:]
            manifest_dirs = {line.split("\t", 1)[0].split("/", 1)[0] for line in manifest_lines}
            self.assertEqual(manifest_dirs, {expected_key})
            self.assertIn(expected_key, stdout_buf.getvalue())
            self.assertNotIn("<acct>", stdout_buf.getvalue())

    def test_f04f54248_collect_windows_summary_table_collapses_multiline_why(self):
        mod_path = REPO_ROOT / "scripts" / "colab" / "collect_windows.py"
        spec = importlib.util.spec_from_file_location("collect_windows_w13", mod_path)
        assert spec and spec.loader
        cw = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cw)

        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            terms_file = tmp / "terms.json"
            terms_file.write_text(json.dumps({"SecretAcct": "<acct>"}), encoding="utf-8")

            src = tmp / "src"
            wdir = src / "window99-demo-20261225"
            wdir.mkdir(parents=True)
            (wdir / "pin-result.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
            (wdir / "outcome.json").write_text(
                json.dumps({"outcome": "results", "why": "first line\r\nsecond line\n  third\tline"}),
                encoding="utf-8",
            )
            wdir_blank = src / "window98-blank-20261225"
            wdir_blank.mkdir(parents=True)
            (wdir_blank / "pin-result.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
            (wdir_blank / "outcome.json").write_text(
                json.dumps({"outcome": "results", "why": " \r\n\t "}),
                encoding="utf-8",
            )
            out = tmp / "out"
            stdout_buf = io.StringIO()
            with (
                mock.patch.object(
                    sys,
                    "argv",
                    ["collect_windows.py", "--src", str(src), "--out", str(out), "--terms", str(terms_file)],
                ),
                contextlib.redirect_stdout(stdout_buf),
            ):
                cw.main()

            out_lines = stdout_buf.getvalue().splitlines()
            table_lines = out_lines[: out_lines.index("")]
            self.assertEqual(len(table_lines), 3)
            self.assertTrue(table_lines[1].startswith("window98-blank-20261225"))
            self.assertTrue(table_lines[1].rstrip().endswith("  -"))
            self.assertTrue(table_lines[2].startswith("window99-demo-20261225"))
            self.assertIn("first line second line third line", table_lines[2])
            self.assertNotIn("second line\n", stdout_buf.getvalue())


class Wave7LocalbuildersFixesTests(unittest.TestCase):
    def _make_min_repo_and_task(self, tmp: Path, task_id: str = "w7-task") -> tuple[Path, workspace.TaskSpec]:
        repo = tmp / "repo"
        (repo / "src").mkdir(parents=True)
        (repo / "src" / "m.py").write_text("x = 1\n", encoding="utf-8")
        g_env = workspace.git_env(tmp / "ghome")
        subprocess.run(["git", "init", "-q"], cwd=str(repo), env=g_env, check=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=str(repo), env=g_env, check=True)
        subprocess.run(["git", "config", "user.email", "t@localhost"], cwd=str(repo), env=g_env, check=True)
        subprocess.run(["git", "add", "-A"], cwd=str(repo), env=g_env, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "p"], cwd=str(repo), env=g_env, check=True)
        parent_sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=str(repo), env=g_env, capture_output=True, text=True, check=True
        ).stdout.strip()
        task = workspace.TaskSpec.from_dict(
            {
                "id": task_id,
                "parent_commit": parent_sha,
                "test_file": "tests/test_m.py",
                "target_node_id": "tests/test_m.py::test_ok",
                "twin_node_id": "tests/test_m_twin.py::test_twin",
                "test_cmd": "{venv}/bin/python -m pytest",
                "install": "echo {venv}",
                "allowed_paths": ["src/m.py"],
                "baseline": {"passed": 0, "skipped": 0, "xfail": 0},
                "scrubbed_test_content": "def test_ok():\n    assert True\n",
                "twin_test_content": "def test_twin():\n    assert True\n",
            }
        )
        return repo, task

    def test_f27f9da19_run_bounded_subprocess_and_apply_vm_containment_devnull_stdin(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            captured_popen_kwargs: list[dict] = []
            real_popen = contain.subprocess.Popen

            def _spy_popen(*args, **kwargs):
                captured_popen_kwargs.append(dict(kwargs))
                return real_popen(*args, **kwargs)

            with mock.patch.object(contain.subprocess, "Popen", side_effect=_spy_popen):
                res = contain.run_bounded_subprocess(
                    [sys.executable, "-c", "import sys; print(repr(sys.stdin.read()))"],
                    cwd=tmp,
                    env=os.environ.copy(),
                    timeout=10,
                )
            self.assertEqual(res.returncode, 0)
            self.assertEqual(res.stdout.strip(), "''")
            self.assertEqual(captured_popen_kwargs[0].get("stdin"), subprocess.DEVNULL)

            captured_run_kwargs: list[dict] = []

            def _fake_run(cmd, **kwargs):
                captured_run_kwargs.append(dict(kwargs))
                if cmd[:2] == ["id", "-u"]:
                    return subprocess.CompletedProcess(cmd, 0, "1000\n", "")
                return subprocess.CompletedProcess(cmd, 0, "", "")

            cfg = contain.ContainmentConfig(
                bank_dir=tmp / "bank",
                twins_dir=tmp / "twins",
                receipts_dir=tmp / "receipts",
            )
            with (
                mock.patch.object(contain.subprocess, "run", side_effect=_fake_run),
                mock.patch.object(contain, "lock_secret_directories", return_value=[]),
            ):
                contain.apply_vm_containment(cfg, mounts_text="tmpfs /tmp tmpfs rw 0 0\n")
            self.assertTrue(captured_run_kwargs)
            self.assertTrue(all(kw.get("stdin") == subprocess.DEVNULL for kw in captured_run_kwargs))

    def test_f43c024da_setup_failed_receipt_records_install_stderr_tail_and_wall_time(self):
        import time

        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            repo, task = self._make_min_repo_and_task(tmp, "w7-setup-diag")
            long_stderr = ("A" * 2500) + "FINAL_PIP_ERROR"
            with _StubLlamaServer() as stub, _mock_installed_aider(version="0.86.1"):
                cfg1 = runner.RunTaskConfig(
                    source_repo=repo,
                    task=task,
                    candidate_config_path=CARD_VALUES_JSON,
                    candidate="qwen3.8-27b",
                    model_settings_file=tmp / "settings.yml",
                    served_as="qwen3.8-27b",
                    model_tag="qwen3.8:27b-q8_0",
                    model_digest="sha256:aaee06c39dcf",
                    aider_version=proxy.PINNED_AIDER_VERSION,
                    upstream_url=stub.url,
                    work_root=tmp / "work1",
                    receipt_path=tmp / "receipts" / "r1.json",
                    machine_line={"gpu": "NVIDIA A100-SXM4-40GB"},
                    use_sudo_builder=False,
                    _test_allow_uncontained=True,
                )

                def _fail_stderr(t, ws, wr):
                    time.sleep(0.02)
                    return runner.TaskEnvSetupResult(
                        ok=False,
                        venv_dir=wr / f"venv-{t.id}",
                        python_executable=Path(sys.executable),
                        install_cmd="pip install bad",
                        install_exit_code=1,
                        pip_freeze_sha256=None,
                        venv_python_version=None,
                        reason="setup_failed",
                        stdout="ignored stdout",
                        stderr=long_stderr,
                    )

                rec1 = runner.run_single_task(
                    cfg1,
                    setup_runner=_fail_stderr,
                    aider_runner=lambda *a: self.fail("aider must not run on setup_failed"),
                    scorer_fn=lambda *a: self.fail("scorer must not run on setup_failed"),
                )
                self.assertEqual(rec1["status"], "setup_failed")
                self.assertEqual(rec1["grade"]["reasons"], ["setup_failed"])
                self.assertEqual(len(rec1["install_stderr_tail"]), 2000)
                self.assertTrue(rec1["install_stderr_tail"].endswith("FINAL_PIP_ERROR"))
                self.assertGreater(rec1["wall_time_s"], 0.0)

                cfg2 = runner.RunTaskConfig(
                    source_repo=repo,
                    task=task,
                    candidate_config_path=CARD_VALUES_JSON,
                    candidate="qwen3.8-27b",
                    model_settings_file=tmp / "settings.yml",
                    served_as="qwen3.8-27b",
                    model_tag="qwen3.8:27b-q8_0",
                    model_digest="sha256:aaee06c39dcf",
                    aider_version=proxy.PINNED_AIDER_VERSION,
                    upstream_url=stub.url,
                    work_root=tmp / "work2",
                    receipt_path=tmp / "receipts" / "r2.json",
                    machine_line={"gpu": "NVIDIA A100-SXM4-40GB"},
                    use_sudo_builder=False,
                    _test_allow_uncontained=True,
                )

                def _fail_stdout_only(t, ws, wr):
                    time.sleep(0.02)
                    return runner.TaskEnvSetupResult(
                        ok=False,
                        venv_dir=wr / f"venv-{t.id}",
                        python_executable=Path(sys.executable),
                        install_cmd="pip install bad",
                        install_exit_code=2,
                        pip_freeze_sha256=None,
                        venv_python_version=None,
                        reason="setup_failed",
                        stdout=("B" * 2100) + "STDOUT_DIAG_TAIL",
                        stderr="   \n",
                    )

                rec2 = runner.run_single_task(
                    cfg2,
                    setup_runner=_fail_stdout_only,
                    aider_runner=lambda *a: self.fail("aider must not run on setup_failed"),
                    scorer_fn=lambda *a: self.fail("scorer must not run on setup_failed"),
                )
                self.assertEqual(rec2["grade"]["reasons"], ["setup_failed"])
                self.assertEqual(len(rec2["install_stderr_tail"]), 2000)
                self.assertTrue(rec2["install_stderr_tail"].endswith("STDOUT_DIAG_TAIL"))
                self.assertGreater(rec2["wall_time_s"], 0.0)

    def test_fc082222b_run_single_task_catches_oserror_and_workspace_error_and_writes_receipt(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            repo, task = self._make_min_repo_and_task(tmp, "w7-score-exc")
            with _StubLlamaServer() as stub, _mock_installed_aider(version="0.86.1"):
                for label, exc, expected_prefix in (
                    ("oserror", FileNotFoundError("venv python missing"), "FileNotFoundError: venv python missing"),
                    ("workspace", workspace.WorkspaceError("held-out twin unreadable"), "WorkspaceError: held-out twin unreadable"),
                ):
                    receipt_path = tmp / "receipts" / f"{label}.json"
                    work_root = tmp / f"work-{label}"
                    cfg = runner.RunTaskConfig(
                        source_repo=repo,
                        task=task,
                        candidate_config_path=CARD_VALUES_JSON,
                        candidate="qwen3.8-27b",
                        model_settings_file=tmp / "settings.yml",
                        served_as="qwen3.8-27b",
                        model_tag="qwen3.8:27b-q8_0",
                        model_digest="sha256:aaee06c39dcf",
                        aider_version=proxy.PINNED_AIDER_VERSION,
                        upstream_url=stub.url,
                        work_root=work_root,
                        receipt_path=receipt_path,
                        machine_line={"gpu": "NVIDIA A100-SXM4-40GB"},
                        use_sudo_builder=False,
                        _test_allow_uncontained=True,
                    )
                    setup_ok = runner.TaskEnvSetupResult(
                        ok=True,
                        venv_dir=work_root / f"venv-{task.id}",
                        python_executable=Path(sys.executable),
                        install_cmd="echo {venv}",
                        install_exit_code=0,
                        pip_freeze_sha256="0" * 64,
                        venv_python_version="Python 3.12.8",
                    )
                    with mock.patch.object(runner, "run_pytest_and_score", side_effect=exc):
                        rec = runner.run_single_task(
                            cfg,
                            setup_runner=lambda t, ws, wr, s=setup_ok: s,
                            aider_runner=lambda cmd, ws, env: 0,
                        )
                    self.assertFalse(rec["correct"])
                    self.assertEqual(rec["grade"]["status"], "score_error")
                    self.assertEqual(rec["reason"], expected_prefix)
                    self.assertTrue(receipt_path.is_file())
                    self.assertIsNone(rec["install_stderr_tail"])
                    self.assertEqual(len(rec["generations_sha256"]), 64)

    def test_fffc999c2_run_single_task_loads_candidate_config_before_workspace_and_setup(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            repo, task = self._make_min_repo_and_task(tmp, "w7-fail-fast")
            bad_cfg_path = tmp / "missing-card-values.json"
            with _StubLlamaServer() as stub, _mock_installed_aider(version="0.86.1"):
                cfg = runner.RunTaskConfig(
                    source_repo=repo,
                    task=task,
                    candidate_config_path=bad_cfg_path,
                    candidate="qwen3.8-27b",
                    model_settings_file=tmp / "settings.yml",
                    served_as="qwen3.8-27b",
                    model_tag="qwen3.8:27b-q8_0",
                    model_digest="sha256:aaee06c39dcf",
                    aider_version=proxy.PINNED_AIDER_VERSION,
                    upstream_url=stub.url,
                    work_root=tmp / "work",
                    receipt_path=tmp / "receipts" / "r.json",
                    machine_line={"gpu": "NVIDIA A100-SXM4-40GB"},
                    use_sudo_builder=False,
                    _test_allow_uncontained=True,
                )
                with (
                    mock.patch.object(
                        runner,
                        "prepare_task_history_files",
                        side_effect=AssertionError("history files must not be created"),
                    ),
                    mock.patch.object(
                        runner,
                        "prepare_builder_log_files",
                        side_effect=AssertionError("builder log files must not be created"),
                    ),
                    mock.patch.object(
                        runner,
                        "build_workspace",
                        side_effect=AssertionError("workspace must not be built"),
                    ),
                ):
                    with self.assertRaises(proxy.ProxyConfigError):
                        runner.run_single_task(
                            cfg,
                            setup_runner=lambda *a: self.fail("setup must not run"),
                            aider_runner=lambda *a: self.fail("aider must not run"),
                            scorer_fn=lambda *a: self.fail("scorer must not run"),
                        )


class CollectWindowsDryRunTests(unittest.TestCase):
    """Tests for --dry-run mode in scripts/colab/collect_windows.py (F-5f5dc4fb)."""

    def _load_collect_windows(self):
        mod_path = REPO_ROOT / "scripts" / "colab" / "collect_windows.py"
        spec = importlib.util.spec_from_file_location("collect_windows_w16_dryrun", mod_path)
        assert spec and spec.loader
        cw = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cw)
        return cw

    def _make_fixture(self, tmp: Path) -> tuple[Path, Path]:
        terms_file = tmp / "terms.json"
        terms_file.write_text(json.dumps({"SecretUser": "<user>"}), encoding="utf-8")
        src = tmp / "src"
        wdir = src / "window42-secretuser-20261225"
        wdir.mkdir(parents=True)
        (wdir / "pin-result.json").write_text(json.dumps({"ok": True, "seconds": 120}), encoding="utf-8")
        (wdir / "outcome.json").write_text(
            json.dumps({"outcome": "results", "why": "clean dry-run", "spent": 4.5, "basis": "balance"}),
            encoding="utf-8",
        )
        (wdir / "notes.md").write_text("Operator SecretUser ran window42.\n", encoding="utf-8")
        return src, terms_file

    def test_f5f5dc4fb_requires_out_unless_dry_run_set(self):
        cw = self._load_collect_windows()
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            src, terms_file = self._make_fixture(tmp)
            err_buf = io.StringIO()
            with (
                mock.patch.object(sys, "argv", ["collect_windows.py", "--src", str(src), "--terms", str(terms_file)]),
                contextlib.redirect_stderr(err_buf),
                self.assertRaises(SystemExit) as cm,
            ):
                cw.main()
            self.assertEqual(cm.exception.code, 2)
            self.assertIn("--out is required unless --dry-run is set", err_buf.getvalue())

    def test_f5f5dc4fb_dry_run_prints_summary_and_writes_zero_files(self):
        cw = self._load_collect_windows()
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            src, terms_file = self._make_fixture(tmp)
            before_files = sorted(p.relative_to(tmp).as_posix() for p in tmp.rglob("*"))

            # 1. --dry-run without --out
            out_buf = io.StringIO()
            with (
                mock.patch.object(
                    sys,
                    "argv",
                    ["collect_windows.py", "--src", str(src), "--terms", str(terms_file), "--dry-run"],
                ),
                contextlib.redirect_stdout(out_buf),
            ):
                cw.main()
            summary = out_buf.getvalue()
            self.assertIn("window42-_user_-20261225", summary)
            self.assertIn("results", summary)
            self.assertIn("SPENT BY CLASS: results=4.5", summary)
            self.assertIn("windows rows=1", summary)
            self.assertIn("(dry-run; no files written)", summary)
            self.assertNotIn("SecretUser", summary)
            after_files = sorted(p.relative_to(tmp).as_posix() for p in tmp.rglob("*"))
            self.assertEqual(after_files, before_files)

            # 2. --dry-run with --out does not create --out directory or any files
            out_dir = tmp / "would-be-out"
            out_buf2 = io.StringIO()
            with (
                mock.patch.object(
                    sys,
                    "argv",
                    [
                        "collect_windows.py",
                        "--src",
                        str(src),
                        "--out",
                        str(out_dir),
                        "--terms",
                        str(terms_file),
                        "--dry-run",
                    ],
                ),
                contextlib.redirect_stdout(out_buf2),
            ):
                cw.main()
            self.assertFalse(out_dir.exists())
            self.assertIn("(dry-run; no files written)", out_buf2.getvalue())

            # 3. Real CLI subprocess smoke check
            proc = subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "scripts" / "colab" / "collect_windows.py"),
                    "--src",
                    str(src),
                    "--terms",
                    str(terms_file),
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=30,
                stdin=subprocess.DEVNULL,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("(dry-run; no files written)", proc.stdout)
            self.assertEqual(sorted(p.relative_to(tmp).as_posix() for p in tmp.rglob("*")), before_files)

    def test_f5f5dc4fb_dry_run_still_enforces_token_outcome_and_path_escape_gates(self):
        cw = self._load_collect_windows()
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            src, terms_file = self._make_fixture(tmp)
            wdir = src / "window42-secretuser-20261225"

            # 1. Off-vocabulary outcome.json fails with exit 1 even in --dry-run
            (wdir / "outcome.json").write_text(
                json.dumps({"outcome": "invented-label", "why": "oops"}),
                encoding="utf-8",
            )
            err_oc = io.StringIO()
            with (
                mock.patch.object(
                    sys,
                    "argv",
                    ["collect_windows.py", "--src", str(src), "--terms", str(terms_file), "--dry-run"],
                ),
                contextlib.redirect_stderr(err_oc),
                self.assertRaises(SystemExit) as cm_oc,
            ):
                cw.main()
            self.assertEqual(cm_oc.exception.code, 1)
            self.assertIn("labels outside the vocabulary", err_oc.getvalue())

            # Restore valid outcome.json and plant a token-shaped string in content
            (wdir / "outcome.json").write_text(
                json.dumps({"outcome": "results", "why": "clean"}),
                encoding="utf-8",
            )
            (wdir / "notes.md").write_text("leaked " + "ghp_" + "Z" * 24 + "\n", encoding="utf-8")
            err_tok = io.StringIO()
            with (
                mock.patch.object(
                    sys,
                    "argv",
                    ["collect_windows.py", "--src", str(src), "--terms", str(terms_file), "--dry-run"],
                ),
                contextlib.redirect_stderr(err_tok),
                self.assertRaises(SystemExit) as cm_tok,
            ):
                cw.main()
            self.assertEqual(cm_tok.exception.code, 1)
            self.assertIn("token-shaped string in output file", err_tok.getvalue())

            # Restore clean notes.md and verify path-escape gate runs when --out is supplied with --dry-run
            (wdir / "notes.md").write_text("clean\n", encoding="utf-8")
            out_dir = tmp / "out-escape"
            err_esc = io.StringIO()
            with (
                mock.patch.object(
                    sys,
                    "argv",
                    [
                        "collect_windows.py",
                        "--src",
                        str(src),
                        "--out",
                        str(out_dir),
                        "--terms",
                        str(terms_file),
                        "--dry-run",
                    ],
                ),
                mock.patch.object(cw.os.path, "commonpath", return_value=str(tmp)),
                contextlib.redirect_stderr(err_esc),
                self.assertRaises(SystemExit) as cm_esc,
            ):
                cw.main()
            self.assertEqual(cm_esc.exception.code, 1)
            self.assertIn("escapes --out directory", err_esc.getvalue())
            self.assertFalse(out_dir.exists())


class ContainmentInputHardeningTests(unittest.TestCase):
    """Regression tests for containment helper input validation and shell escaping."""

    def test_render_setup_script_quotes_metacharacters_and_preserves_overrides(self):
        tricky_bank = Path('/tmp/my bank/$(echo pwned)/"quoted"/`uname`/a}b/c\'d')
        tricky_twins = Path("/tmp/twins with spaces/$HOME")
        tricky_receipts = Path("/tmp/receipts;id|cat")
        cfg = contain.ContainmentConfig(
            builder_user="_builder-01",
            proxy_port=18080,
            llama_port=18081,
            bank_dir=tricky_bank,
            twins_dir=tricky_twins,
            receipts_dir=tricky_receipts,
        )
        script = contain.render_setup_script(cfg)
        self.assertIn("DEFAULT_BUILDER_USER=_builder-01", script)
        self.assertIn("DEFAULT_PROXY_PORT=18080", script)
        self.assertIn("DEFAULT_LLAMA_PORT=18081", script)
        self.assertIn('BUILDER_USER="${BUILDER_USER:-$DEFAULT_BUILDER_USER}"', script)
        self.assertIn('PROXY_PORT="${PROXY_PORT:-$DEFAULT_PROXY_PORT}"', script)
        self.assertIn('LLAMA_PORT="${LLAMA_PORT:-$DEFAULT_LLAMA_PORT}"', script)
        self.assertIn('BANK_DIR="${BANK_DIR:-$DEFAULT_BANK_DIR}"', script)
        self.assertIn('TWINS_DIR="${TWINS_DIR:-$DEFAULT_TWINS_DIR}"', script)
        self.assertIn('RECEIPTS_DIR="${RECEIPTS_DIR:-$DEFAULT_RECEIPTS_DIR}"', script)
        self.assertIn('if ! id -u -- "$BUILDER_USER"', script)
        self.assertIn('useradd --system --no-create-home --shell /bin/sh -- "$BUILDER_USER"', script)

        if os.name != "nt" and shutil.which("bash"):
            # Syntax check the entire rendered script.
            syntax = subprocess.run(
                ["bash", "-n"],
                input=script,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(syntax.returncode, 0, syntax.stderr)

            # Evaluate the variable-binding header in bash and confirm metacharacters stay literal.
            header = script.split("if [ \"$PROXY_PORT\"", 1)[0]
            probe = (
                header
                + '\nprintf "%s\\0%s\\0%s\\0%s\\0%s\\0%s" '
                + '"$BUILDER_USER" "$PROXY_PORT" "$LLAMA_PORT" "$BANK_DIR" "$TWINS_DIR" "$RECEIPTS_DIR"\n'
            )
            res = subprocess.run(
                ["bash", "-c", probe],
                env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(
                res.stdout.split("\0"),
                [
                    "_builder-01",
                    "18080",
                    "18081",
                    tricky_bank.as_posix(),
                    tricky_twins.as_posix(),
                    tricky_receipts.as_posix(),
                ],
            )

            # Verify runtime environment overrides still take precedence.
            res_override = subprocess.run(
                ["bash", "-c", probe],
                env={
                    "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                    "BUILDER_USER": "override_u",
                    "PROXY_PORT": "19080",
                    "LLAMA_PORT": "19081",
                    "BANK_DIR": "/var/bank",
                    "TWINS_DIR": "/var/twins",
                    "RECEIPTS_DIR": "/var/receipts",
                },
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(
                res_override.stdout.split("\0"),
                ["override_u", "19080", "19081", "/var/bank", "/var/twins", "/var/receipts"],
            )

    def test_render_setup_script_rejects_invalid_inputs(self):
        for bad_user in ("", "-builder", "Builder", "builder;id", "builder$(id)", "builder\n", "a" * 33, "bad user"):
            with self.subTest(bad_user=bad_user):
                with self.assertRaises(contain.ContainmentError):
                    contain.render_setup_script(contain.ContainmentConfig(builder_user=bad_user))

        for bad_port in (0, -1, 65536, True, False, "18080"):
            with self.subTest(bad_port=bad_port):
                with self.assertRaises(contain.ContainmentError):
                    contain.render_setup_script(contain.ContainmentConfig(proxy_port=bad_port))  # type: ignore[arg-type]
                with self.assertRaises(contain.ContainmentError):
                    contain.render_setup_script(contain.ContainmentConfig(llama_port=bad_port))  # type: ignore[arg-type]

        for bad_path in (Path("/tmp/bank\nid"), Path("/tmp/bank\rfoo"), Path("/tmp/bank\x00x"), Path("/tmp/bank\tdir")):
            with self.subTest(bad_path=bad_path):
                with self.assertRaises(contain.ContainmentError):
                    contain.render_setup_script(contain.ContainmentConfig(bank_dir=bad_path))
                with self.assertRaises(contain.ContainmentError):
                    contain.render_setup_script(contain.ContainmentConfig(twins_dir=bad_path))
                with self.assertRaises(contain.ContainmentError):
                    contain.render_setup_script(contain.ContainmentConfig(receipts_dir=bad_path))

    def test_wrap_as_builder_validates_inputs_and_inserts_option_terminator(self):
        wrapped = contain.wrap_as_builder(["pytest", "-q"], env={"FOO": "bar=baz"}, builder_user="builder")
        self.assertEqual(
            wrapped,
            ["sudo", "-u", "builder", "-n", "--", "env", "-i", "--", "FOO=bar=baz", "pytest", "-q"],
        )

        # Even with empty env and a leading-dash executable, '--' protects env from option parsing.
        wrapped_dash = contain.wrap_as_builder(["-weird-bin"], env={}, builder_user="builder")
        self.assertEqual(
            wrapped_dash,
            ["sudo", "-u", "builder", "-n", "--", "env", "-i", "--", "-weird-bin"],
        )

        # Reject empty cmd, '=' in cmd[0], and NUL bytes in cmd.
        for bad_cmd in ([], [""], ["FOO=bar", "pytest"], ["py\x00test"], ["pytest", "arg\x00bad"]):
            with self.subTest(bad_cmd=bad_cmd):
                with self.assertRaises(contain.ContainmentError):
                    contain.wrap_as_builder(bad_cmd, env={})

        # Reject invalid builder_user.
        for bad_user in ("", "-u", "root;id", "UPPER", "builder\n"):
            with self.subTest(bad_user=bad_user):
                with self.assertRaises(contain.ContainmentError):
                    contain.wrap_as_builder(["pytest"], env={}, builder_user=bad_user)

        # Reject invalid env keys and NUL-bearing env values.
        for bad_env in (
            {"": "1"},
            {"BAD=KEY": "1"},
            {"-i": "1"},
            {"KEY\x00": "1"},
            {"GOOD": "val\x00ue"},
        ):
            with self.subTest(bad_env=bad_env):
                with self.assertRaises(contain.ContainmentError):
                    contain.wrap_as_builder(["pytest"], env=bad_env)

    def test_apply_vm_containment_validates_inputs_and_passes_option_terminator(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            seen_cmds: list[list[str]] = []

            def fake_run(c: list[str]) -> subprocess.CompletedProcess:
                seen_cmds.append(list(c))
                if c[0] == "id":
                    return subprocess.CompletedProcess(c, 1, "", "no user")
                if c[:2] == ["iptables", "-S"]:
                    return subprocess.CompletedProcess(c, 0, "-P OUTPUT ACCEPT\n", "")
                return subprocess.CompletedProcess(c, 0, "", "")

            cfg = contain.ContainmentConfig(
                builder_user="builder_1",
                bank_dir=tmp / "bank",
                twins_dir=tmp / "twins",
                receipts_dir=tmp / "receipts",
            )
            contain.apply_vm_containment(cfg, run_cmd=fake_run, mounts_text="", drive_paths=())
            self.assertEqual(seen_cmds[0], ["id", "-u", "--", "builder_1"])
            self.assertEqual(
                seen_cmds[1],
                ["useradd", "--system", "--no-create-home", "--shell", "/bin/sh", "--", "builder_1"],
            )

            # Invalid user or path fails before running any command.
            called = False

            def should_not_run(c: list[str]) -> subprocess.CompletedProcess:
                nonlocal called
                called = True
                return subprocess.CompletedProcess(c, 0, "", "")

            with self.assertRaises(contain.ContainmentError):
                contain.apply_vm_containment(
                    contain.ContainmentConfig(builder_user="-bad", bank_dir=tmp / "b", twins_dir=tmp / "t", receipts_dir=tmp / "r"),
                    run_cmd=should_not_run,
                    mounts_text="",
                    drive_paths=(),
                )
            with self.assertRaises(contain.ContainmentError):
                contain.apply_vm_containment(
                    contain.ContainmentConfig(bank_dir=Path("/tmp/bad\npath"), twins_dir=tmp / "t", receipts_dir=tmp / "r"),
                    run_cmd=should_not_run,
                    mounts_text="",
                    drive_paths=(),
                )
            self.assertFalse(called)

    def test_iptables_commands_validates_user_and_ports(self):
        with self.assertRaises(contain.ContainmentError):
            contain.iptables_commands(builder_user="-bad")
        with self.assertRaises(contain.ContainmentError):
            contain.iptables_commands(proxy_port=0, llama_port=18081)
        with self.assertRaises(contain.ContainmentError):
            contain.iptables_commands(proxy_port=18080, llama_port=70000)


if __name__ == "__main__":
    unittest.main()


