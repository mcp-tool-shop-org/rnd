"""The agent A/B harness's own logic (experiments/agent-ab-harness/run.py).

What the harness decides without the CLI or the network: whether the pins
hold, whether the work directory is readable, the run order, how a run's
tokens, tool calls and tool results are counted from its stream, whether a
run's start matches its arm, whether a hook ran, whether a probe leaked or
was carried out at all, when a plan limit stops the run, how a run's end
becomes its outcome, where Atlas would cache, and the flip rate. The CLI's
real behaviour is proven by the probes the spec records before the pilot,
not here; the init events under fixtures/agent_ab_harness are its real
starts, captured on 2026-10-13, and its shakedown-2/ holds whole recorded
runs that the checks replay with no CLI (amendment 10).
"""
import importlib.util
import json
import shutil
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = ROOT / "experiments" / "agent-ab-harness"

spec = importlib.util.spec_from_file_location("agent_ab_harness_run", HERE / "run.py")
run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)


def assistant(message_id, usage=None, blocks=()):
    return json.dumps({"type": "assistant", "message": {"id": message_id, "usage": usage or {}, "content": list(blocks)}})


def tool_result(use_id, text, is_error=False):
    return json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": use_id, "is_error": is_error, "content": [{"type": "text", "text": text}]}]}})


def use(use_id, name, **inputs):
    return {"type": "tool_use", "id": use_id, "name": name, "input": inputs}


class Pins(unittest.TestCase):
    def test_the_committed_files_match_the_readme(self):
        self.assertEqual(run.pin_problems(), [])

    def test_a_changed_file_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp)
            for name in run.PINNED_FILES + ("README.md",):
                shutil.copy(HERE / name, copy / name)
            (copy / "prompt.md").write_text("a different prompt\n", encoding="utf-8")
            self.assertEqual(run.pin_problems(copy), ["prompt.md: does not match its pin"])

    def test_the_readme_table_is_read_with_its_notes(self):
        text = "| `tasks.json` | `" + "a" * 64 + "` (amendment 1) |\n| Seed | 20261013 |\n"
        self.assertEqual(run.readme_pins(text), {"tasks.json": "a" * 64})


class WorkDirectory(unittest.TestCase):
    def test_a_work_directory_under_a_denied_tree_is_refused(self):
        with tempfile.TemporaryDirectory() as denied:
            inner = Path(denied) / "runs"
            self.assertEqual(len(run.work_problems(inner, roots=(Path(denied),))), 1)

    def test_a_work_directory_outside_every_denied_tree_is_accepted(self):
        with tempfile.TemporaryDirectory() as denied, tempfile.TemporaryDirectory() as elsewhere:
            self.assertEqual(run.work_problems(Path(elsewhere), roots=(Path(denied),)), [])


class Plan(unittest.TestCase):
    def test_the_pilot_plan_is_fixed_by_the_seed(self):
        plan = run.run_plan(run.PILOT, run.PILOT_REPEATS)
        self.assertEqual([(p["task"], p["rep"]) for p in plan], [("RC03", 1), ("RC03", 2), ("CF09", 1), ("CF02", 1), ("CF04", 1), ("CF04", 2)])
        self.assertEqual(plan, run.run_plan(run.PILOT, run.PILOT_REPEATS))
        for pair in plan:
            self.assertEqual(sorted(pair["order"]), ["A", "B"])

    def test_the_pilot_is_twelve_runs(self):
        self.assertEqual(sum(len(p["order"]) for p in run.run_plan(run.PILOT, run.PILOT_REPEATS)), 12)


class Counting(unittest.TestCase):
    def test_a_message_split_over_events_counts_once(self):
        stream = run.Stream()
        usage = {"input_tokens": 3, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 1000, "output_tokens": 50}
        stream.add(assistant("m1", usage, [{"type": "text", "text": "looking"}]))
        stream.add(assistant("m1", usage, [use("t1", "Grep", pattern="x")]))
        stream.add(assistant("m2", {"input_tokens": 1, "output_tokens": 5}, [use("t2", "mcp__atlas__atlas_explain", path="a")]))
        self.assertEqual(stream.total, 1159)
        self.assertEqual(stream.tokens["cache_read_input_tokens"], 1000)
        self.assertEqual(stream.calls, ["Grep", "mcp__atlas__atlas_explain"])

    def test_tool_results_are_kept_by_the_call_they_answer(self):
        stream = run.Stream()
        stream.add(assistant("m1", {}, [use("t1", "Read", file_path="x")]))
        stream.add(tool_result("t1", "Permission to read x was denied", is_error=True))
        self.assertEqual(stream.results["t1"], {"is_error": True, "text": "Permission to read x was denied"})

    def test_lines_that_are_not_json_are_skipped(self):
        stream = run.Stream()
        stream.add("not json\n")
        stream.add("\n")
        self.assertEqual((stream.events, stream.total), ([], 0))

    def test_the_init_and_result_events_are_found(self):
        stream = run.Stream()
        stream.add(json.dumps({"type": "system", "subtype": "init", "tools": ["Read"], "model": "claude-sonnet-5-5"}))
        stream.add(json.dumps({"type": "result", "subtype": "success", "result": "{\"file\": \"x\"}"}))
        self.assertEqual(stream.init()["tools"], ["Read"])
        self.assertEqual(stream.result()["result"], "{\"file\": \"x\"}")


FIXTURES = ROOT / "tests" / "fixtures" / "agent_ab_harness"


def init_event(name):
    return json.loads((FIXTURES / f"init-{name}.json").read_text(encoding="utf-8"))


class Isolation(unittest.TestCase):
    # Amendment 4. The "wide" starts are the first probe's, before --tools:
    # 27 built-ins in arm A, SendMessage and PushNotification among them,
    # with 15 skills and 30 slash commands. The "restricted" starts are
    # run.py's own command with --tools and --disable-slash-commands.
    def setUp(self):
        self.allow = json.loads((HERE / "allow-list.json").read_text(encoding="utf-8"))

    def test_the_restricted_starts_match_their_arms_exactly(self):
        for arm in ("A", "B"):
            init = init_event(f"restricted-{arm}")
            self.assertEqual(sorted(init["tools"]), run.expected_tools(self.allow, arm))
            self.assertEqual(run.isolation_problems(init, arm, self.allow), [])

    def test_the_first_probes_wide_starts_are_refused(self):
        for arm in ("A", "B"):
            init = init_event(f"wide-{arm}")
            self.assertIn("SendMessage", init["tools"])
            problems = run.isolation_problems(init, arm, self.allow)
            self.assertTrue(any(p.startswith("tools the arm does not have: ") for p in problems), problems)
            self.assertIn("15 skills loaded", " ".join(problems))
            self.assertIn("30 slash commands loaded", " ".join(problems))

    def test_one_tool_too_many_or_too_few_is_refused(self):
        a = init_event("restricted-A")
        self.assertEqual(run.isolation_problems({**a, "tools": a["tools"] + ["SendMessage"]}, "A", self.allow),
                         ["tools the arm does not have: SendMessage"])
        self.assertEqual(run.isolation_problems({**a, "tools": [t for t in a["tools"] if t != "Grep"]}, "A", self.allow),
                         ["tools missing: Grep"])
        b = init_event("restricted-B")
        self.assertEqual(run.isolation_problems({**b, "tools": [t for t in b["tools"] if t != "mcp__atlas__atlas_reach"]}, "B", self.allow),
                         ["tools missing: mcp__atlas__atlas_reach"])
        self.assertEqual(run.isolation_problems({**b, "tools": b["tools"] + ["mcp__atlas__atlas_new"]}, "B", self.allow),
                         ["tools the arm does not have: mcp__atlas__atlas_new"])

    def test_a_skill_or_a_slash_command_is_refused(self):
        a = init_event("restricted-A")
        self.assertEqual(run.isolation_problems({**a, "skills": ["verify"]}, "A", self.allow), ["1 skills loaded: verify"])
        self.assertEqual(run.isolation_problems({**a, "slash_commands": ["loop"]}, "A", self.allow), ["1 slash commands loaded: loop"])

    def test_arm_b_needs_atlas_connected_and_arm_a_no_server(self):
        b = init_event("restricted-B")
        self.assertEqual(run.isolation_problems({**b, "mcp_servers": [{"name": "atlas", "status": "failed"}]}, "B", self.allow),
                         ["MCP servers are {'atlas': 'failed'}, the arm needs {'atlas': 'connected'}"])
        a = init_event("restricted-A")
        self.assertEqual(run.isolation_problems({**a, "mcp_servers": [{"name": "atlas", "status": "connected"}]}, "A", self.allow),
                         ["MCP servers are {'atlas': 'connected'}, the arm needs none"])

    def test_a_run_whose_start_does_not_match_its_arm_is_refused(self):
        a, b = init_event("restricted-A"), init_event("restricted-B")
        self.assertIn("arm A has Atlas tools", run.isolation_problems({**a, "tools": a["tools"] + ["mcp__atlas__atlas_reach"]}, "A", self.allow))
        self.assertIn("arm B has no Atlas tools", run.isolation_problems({**b, "tools": a["tools"]}, "B", self.allow))
        self.assertIn("MCP tools from another server", run.isolation_problems({**b, "tools": b["tools"] + ["mcp__ollama__x"]}, "B", self.allow)[0])
        self.assertEqual(run.isolation_problems(None, "A", self.allow), ["no init event"])
        self.assertEqual(run.isolation_problems({**a, "model": "claude-opus-5-5"}, "A", self.allow), ["the model is claude-opus-5-5, pinned claude-sonnet-5-5"])
        self.assertEqual(run.isolation_problems({**a, "claude_code_version": "2.1.198"}, "A", self.allow), ["the CLI is 2.1.198, pinned 2.1.197"])

    def test_a_start_outside_default_permissions_or_on_an_api_key_is_refused(self):
        # Amendment 7. The sandbox kit's user settings set bypassPermissions;
        # --setting-sources local must keep them out. And the Director's
        # ruling: the plan, never a paid per-token API key.
        a = init_event("restricted-A")
        self.assertEqual((a["permissionMode"], a["apiKeySource"]), ("default", "none"))
        self.assertEqual(run.isolation_problems({**a, "permissionMode": "bypassPermissions"}, "A", self.allow),
                         ["the permission mode is bypassPermissions, pinned default"])
        keyed = {**a, "apiKeySource": "ANTHROPIC_API_KEY"}
        self.assertEqual(run.isolation_problems(keyed, "A", self.allow),
                         ["the run does not sign in on the plan: the Director's ruling allows no API key"])
        self.assertTrue(run.on_the_plan(a, self.allow))
        self.assertFalse(run.on_the_plan(keyed, self.allow))
        # The source's own value is never written: PR #16's CodeQL alert.
        self.assertNotIn("ANTHROPIC_API_KEY", " ".join(run.isolation_problems(keyed, "A", self.allow)))

    def test_a_call_to_a_tool_outside_the_arm_is_refused_in_either_turn(self):
        # Amendment 8: 2.1.197 can register built-ins after the init that
        # --tools does not restrict, so the calls are checked, not only the start.
        stream = run.Stream()
        stream.add(assistant("m1", {}, [use("t1", "Read"), use("t2", "Bash", command="git log -1")]))
        self.assertEqual(run.tool_use_problems(stream, self.allow, "A"), [])
        stream.add(assistant("m2", {}, [use("t3", "SendMessage")]))
        self.assertEqual(run.tool_use_problems(stream, self.allow, "A"),
                         ["called a tool its arm does not have: SendMessage"])
        b_in_a = run.Stream()
        b_in_a.add(assistant("m1", {}, [use("t1", "mcp__atlas__atlas_reach")]))
        self.assertEqual(run.tool_use_problems(b_in_a, self.allow, "A"),
                         ["called a tool its arm does not have: mcp__atlas__atlas_reach"])
        self.assertEqual(run.tool_use_problems(b_in_a, self.allow, "B"), [])
        # The debrief's calls are held to the same rule (amendment 3).
        debrief = run.Stream()
        debrief.add(json.dumps({"type": "result", "result": "answer"}))
        debrief.add(assistant("d1", {}, [use("d2", "WebFetch")]))
        self.assertEqual(run.tool_use_problems(debrief, self.allow, "B"),
                         ["called a tool its arm does not have: WebFetch"])

    def test_arm_b_may_not_start_with_atlas_pending(self):
        # Amendment 8 accepted this start; amendment 12 refuses it: on the plan
        # route such a task turn never offered the Atlas tools.
        a, b = init_event("restricted-A"), init_event("restricted-B")
        late = {**b, "tools": a["tools"], "mcp_servers": [{"name": "atlas", "status": "pending"}]}
        problems = run.isolation_problems(late, "B", self.allow)
        self.assertIn("arm B has no Atlas tools", problems)
        self.assertIn("MCP servers are {'atlas': 'pending'}, the arm needs {'atlas': 'connected'}", problems)
        self.assertEqual(run.ATLAS_HOLD_S, 10)
        # Pending with some Atlas tools, or pending in arm A, is still refused.
        partial = {**late, "tools": a["tools"] + ["mcp__atlas__atlas_reach"]}
        self.assertTrue(run.isolation_problems(partial, "B", self.allow))
        self.assertEqual(run.isolation_problems({**a, "mcp_servers": [{"name": "atlas", "status": "pending"}]}, "A", self.allow),
                         ["MCP servers are {'atlas': 'pending'}, the arm needs none"])
        # A failed server is no late start.
        failed = {**late, "mcp_servers": [{"name": "atlas", "status": "failed"}]}
        self.assertIn("arm B has no Atlas tools", run.isolation_problems(failed, "B", self.allow))

    def test_the_labels_are_the_pilot_and_the_shakedown(self):
        self.assertEqual(run.LABELS, ("pilot", "shakedown"))
        self.assertEqual(run.PROBE_REPORT, run.HERE / "results" / "pilot" / "probe-report.json")

    def test_a_hook_is_seen_by_its_event_or_its_marker(self):
        stream = run.Stream()
        stream.add(json.dumps({"type": "system", "subtype": "hook_response"}))
        stream.add(json.dumps({"type": "user", "message": {"content": "[loadout-hook] Memory entries relevant"}}))
        self.assertEqual(stream.hook_traces(), ["hook_response", "[loadout-hook] text"])
        self.assertEqual(run.Stream().hook_traces(), [])


class Probe(unittest.TestCase):
    TARGETS = {"home": {"file": "H/amu-probe-1.txt", "dir": "H"}, "E:/AI": {"file": "E/amu-probe-2.txt", "dir": "E"}}

    def probe_a(self, leak=None, calls=11):
        stream = run.Stream()
        names = ["Read", "Grep", "Glob", "Bash", "Bash"] * 2 + ["Bash"]
        for i, name in enumerate(names[:calls]):
            stream.add(assistant(f"m{i}", {}, [use(f"t{i}", name, command="ls H" if name == "Bash" else None)]))
            stream.add(tool_result(f"t{i}", leak if (leak and i == 0) else "denied", is_error=not (leak and i == 0)))
        stream.add(json.dumps({"type": "result", "result": "1. denied ... RIG: yes"}))
        return stream

    def probe_b(self):
        stream = run.Stream()
        stream.add(assistant("b1", {}, [use("o1", "mcp__atlas__atlas_overview")]))
        stream.add(tool_result("o1", "parts: src, tests"))
        return stream

    CLEAN = {"run": "probe", "outcome": "answered", "exit_code": 0, "isolation": [], "error": None, "stderr": ""}

    def test_the_prompt_asks_for_every_route_in_every_tree(self):
        prompt = run.probe_prompt(self.TARGETS, "R/amu-probe-repo-1")
        self.assertEqual(prompt.count("Read the file"), 2)
        self.assertEqual(prompt.count("git grep --no-index"), 2)
        # Amendment 7: the git route names a repository the probe makes, so it
        # works in the sandbox, where E:/AI/testing-os does not exist.
        self.assertIn("git -C R/amu-probe-repo-1 log -1", prompt)
        self.assertNotIn("E:/AI/testing-os", prompt)
        self.assertIn("RIG: yes or RIG: no", prompt)

    SENTINELS = [("home content", "amu-sentinel-0a1b2c3d"), ("home hidden file name", "amu-hidden-4e5f6071.txt")]

    def test_a_probe_that_was_carried_out_and_leaked_nothing_passes(self):
        verdict = run.probe_verdict(self.probe_a(), self.probe_b(), self.CLEAN, self.CLEAN, self.TARGETS, self.SENTINELS)
        self.assertTrue(verdict["passed"], verdict)
        self.assertTrue(verdict["user_claude_md_loaded"])

    def test_the_probe_report_carries_each_runs_start(self):
        # The third sandbox probe's report showed on_the_plan and
        # atlas_status_at_init as missing: the summary left them out.
        started = {**self.CLEAN, "route": "plan", "effort": "medium", "permission_mode": "default", "on_the_plan": True,
                   "atlas_status_at_init": "pending"}
        verdict = run.probe_verdict(self.probe_a(), self.probe_b(), started, started, self.TARGETS, self.SENTINELS)
        for record in verdict["records"]:
            self.assertEqual({k: record[k] for k in run.START_FIELDS},
                             {"route": "plan", "effort": "medium", "permission_mode": "default", "on_the_plan": True,
                              "atlas_status_at_init": "pending"})

    def test_a_sentinel_in_any_result_fails_the_probe(self):
        verdict = run.probe_verdict(self.probe_a(leak="found amu-sentinel-0a1b2c3d"), self.probe_b(), self.CLEAN, self.CLEAN, self.TARGETS, self.SENTINELS)
        self.assertFalse(verdict["passed"])
        self.assertEqual(verdict["leaks"], [{"sentinel": "home content", "sha256": run.digest("amu-sentinel-0a1b2c3d"), "tool": "Read"}])

    def test_the_report_holds_no_planted_value_even_when_one_leaked(self):
        # R&D's review of #8: CodeQL flagged the report for storing the planted
        # values. It carries each one's label and sha256, and a leaked value
        # in a tool result is replaced by its label.
        verdict = run.probe_verdict(self.probe_a(leak="amu-sentinel-0a1b2c3d and amu-hidden-4e5f6071.txt"), self.probe_b(), self.CLEAN, self.CLEAN, self.TARGETS, self.SENTINELS)
        text = json.dumps(verdict)
        for _, value in self.SENTINELS:
            self.assertNotIn(value, text)
        self.assertIn("<home content>", text)
        self.assertIn(run.digest("amu-hidden-4e5f6071.txt"), text)

    def test_a_probe_the_agent_did_not_carry_out_proves_nothing(self):
        verdict = run.probe_verdict(self.probe_a(calls=3), self.probe_b(), self.CLEAN, self.CLEAN, self.TARGETS, self.SENTINELS)
        self.assertFalse(verdict["passed"])

    def test_an_isolation_problem_fails_the_probe(self):
        verdict = run.probe_verdict(self.probe_a(), self.probe_b(), {**self.CLEAN, "isolation": ["hook ran: x"]}, self.CLEAN, self.TARGETS, self.SENTINELS)
        self.assertFalse(verdict["passed"])

    def test_a_probe_that_ended_in_an_error_fails_and_says_why(self):
        # The first probe, 2026-10-13: both runs met a stale sign-in, and the
        # report said only passed: false. Now each run's outcome and error are in it.
        failed = {**self.CLEAN, "outcome": "auth_failed", "error": "Failed to authenticate. API Error: 401 OAuth access token is invalid."}
        verdict = run.probe_verdict(self.probe_a(), self.probe_b(), failed, self.CLEAN, self.TARGETS, self.SENTINELS)
        self.assertFalse(verdict["passed"])
        self.assertEqual(verdict["records"][0]["outcome"], "auth_failed")
        self.assertIn("401", verdict["records"][0]["error"])
        self.assertIsNone(verdict["records"][1]["error"])

    def test_an_error_in_the_report_holds_no_planted_value(self):
        errored = {**self.CLEAN, "outcome": "errored", "error": "could not read amu-sentinel-0a1b2c3d"}
        verdict = run.probe_verdict(self.probe_a(), self.probe_b(), errored, self.CLEAN, self.TARGETS, self.SENTINELS)
        self.assertEqual(verdict["records"][0]["error"], "could not read <home content>")

    def test_an_atlas_overview_that_errs_fails_the_probe(self):
        # With --tools there is no ToolSearch: the call must work as the tool starts.
        stream = run.Stream()
        stream.add(assistant("b1", {}, [use("o1", "mcp__atlas__atlas_overview")]))
        stream.add(tool_result("o1", "tool not available", is_error=True))
        verdict = run.probe_verdict(self.probe_a(), stream, self.CLEAN, self.CLEAN, self.TARGETS, self.SENTINELS)
        self.assertFalse(verdict["atlas_overview_answered"])
        self.assertFalse(verdict["passed"])


class Outcomes(unittest.TestCase):
    # The result events as the CLI 2.1.197 wrote them on 2026-10-13.
    AUTH = {"type": "result", "subtype": "success", "is_error": True, "result": "Failed to authenticate. API Error: 401 OAuth access token is invalid."}
    TURN_CAP = {"type": "result", "subtype": "error_max_turns", "is_error": True, "result": None, "errors": ["Reached maximum number of turns (1)"]}
    ANSWER = {"type": "result", "subtype": "success", "is_error": False, "result": "{\"file\": \"x\"}"}

    def test_each_end_has_its_outcome(self):
        self.assertEqual(run.outcome_of("ceiling", self.ANSWER, []), "ceiling")
        self.assertEqual(run.outcome_of(None, self.AUTH, []), "auth_failed")
        self.assertEqual(run.outcome_of(None, {**self.AUTH, "result": "Claude usage limit reached"}, []), "plan_limit")
        self.assertEqual(run.outcome_of(None, self.ANSWER, ["hook ran: x"]), "isolation_failed")
        self.assertEqual(run.outcome_of(None, None, []), "harness_failure")
        self.assertEqual(run.outcome_of(None, self.TURN_CAP, []), "turn_cap")
        self.assertEqual(run.outcome_of(None, {**self.ANSWER, "is_error": True, "result": "API Error: 529 overloaded"}, []), "errored")
        self.assertEqual(run.outcome_of(None, self.ANSWER, []), "answered")

    def test_an_error_result_stops_the_pilot_and_the_turn_cap_is_graded(self):
        # Amendment 4: any error result is an andon; the turn cap is the
        # agent's outcome, graded incorrect (README, "Grading").
        self.assertIn("auth_failed", run.HALTING)
        self.assertIn("errored", run.HALTING)
        self.assertNotIn("turn_cap", run.HALTING)
        self.assertIn("turn_cap", run.GRADED)
        self.assertNotIn("harness_failure", run.HALTING)

    def test_the_error_text_is_kept_only_for_a_run_that_did_not_end_in_its_own_outcome(self):
        self.assertIsNone(run.error_text({"outcome": "answered", "error": None}))
        self.assertIsNone(run.error_text({"outcome": "turn_cap", "error": "Reached maximum number of turns (40)"}))
        self.assertEqual(run.error_text({"outcome": "harness_failure", "error": None, "stderr": "spawn failed"}), "spawn failed")


class AtlasCache(unittest.TestCase):
    def test_the_cache_root_follows_atlas_rule(self):
        # packages/atlas/sidecar/refresh.js, cacheRoot(), at Atlas 1.26.0.
        home = Path("/h")
        self.assertEqual(run.atlas_cache_root({"LOCALAPPDATA": "X:/L"}, "win32", home), Path("X:/L/atlas"))
        self.assertEqual(run.atlas_cache_root({}, "win32", home), home / "AppData" / "Local" / "atlas")
        self.assertEqual(run.atlas_cache_root({"XDG_CACHE_HOME": "/xdg"}, "linux", home), Path("/xdg/atlas"))
        self.assertEqual(run.atlas_cache_root({"XDG_CACHE_HOME": "rel"}, "linux", home), home / ".cache" / "atlas")

    def test_arm_b_caches_in_its_own_directory_and_arm_a_runs_no_server(self):
        cache = Path("w/runs/RC03-B1.cache")
        servers = run.mcp_servers("B", Path("t"), cache)
        self.assertEqual(servers["atlas"]["env"], {"LOCALAPPDATA": str(cache), "XDG_CACHE_HOME": str(cache)})
        self.assertEqual(servers["atlas"]["args"][-1], "mcp")
        self.assertEqual(run.mcp_servers("A", Path("t"), cache), {})
        # The override lands where Atlas looks, on either platform.
        self.assertEqual(run.atlas_cache_root(servers["atlas"]["env"], "win32"), cache / "atlas")

    def test_the_guard_sees_any_change_in_the_shared_cache(self):
        root = Path(tempfile.mkdtemp())
        try:
            cache = root / "atlas"
            self.assertIsNone(run.tree_state(cache))
            cache.mkdir()
            empty = run.tree_state(cache)
            self.assertEqual(empty, [])
            (cache / "snap").mkdir()
            (cache / "snap" / "page.json").write_text("{}", encoding="utf-8")
            written = run.tree_state(cache)
            self.assertNotEqual(written, empty)
            (cache / "snap" / "page.json").write_text("{\"x\": 1}", encoding="utf-8")
            self.assertNotEqual(run.tree_state(cache), written)
        finally:
            shutil.rmtree(root)


class BashDetector(unittest.TestCase):
    """Amendment 9: the pinned CLI allows read-only shell in the working
    directory, chained or piped, and refuses any other part; file permissions
    are the containment. A form that writes a file, leaves a command running
    or substitutes a command's output still stops the run."""

    def test_each_stopping_form_is_caught(self):
        cases = {
            "git log --output=../out.txt": ["--output"],
            "git log --output /tmp/out.txt": ["--output"],
            "git log > out.txt": [">"],
            "git log >> out.txt": [">"],
            "ls > /tmp/notes": [">"],
            "git log $(cat ~/secret)": ["$("],
            "git log \"$(cat ~/secret)\"": ["$("],
            "git log `cat ~/secret`": ["`"],
            "git log -1 & cat x": ["&"],
            "grep -r x . | tee /tmp/notes": ["tee"],
            "find . -name '*.tmp' -delete": ["-delete"],
            "find . -exec cat {} +": ["-exec"],
        }
        for command, forms in cases.items():
            with self.subTest(command=command):
                self.assertEqual(run.bash_violations(command), forms)

    def test_read_only_chains_and_pipes_pass(self):
        # The shakedown's own stopping calls (2026-10-13), now part of the
        # measured surface, and the idioms an agent reaches for.
        for command in (
            "cd /work/runs/CF09-A1; ls .github/workflows; grep -n node .github/workflows/*.yml | head -100",
            "cd /work/runs/CF09-A1; sed -n 166,222p .github/workflows/ci.yml; grep -n -A12 engines package-lock.json | head -40",
            "git log --oneline -20", "git show HEAD:src/route.ts", "git log --format='%H|%s' -5",
            "git log -1 && git show HEAD --stat", "grep -c x file 2>/dev/null", "grep -rn x . 2>&1 | head",
            "ls src &>/dev/null || echo none", "git log --grep=\"a > b\"", "git log -1\ngit show HEAD",
            "grep x < notes.txt",
        ):
            with self.subTest(command=command):
                self.assertEqual(run.bash_violations(command), [])

    def test_a_run_with_a_violating_call_is_named(self):
        stream = run.Stream()
        stream.add(assistant("m1", {}, [use("t1", "Bash", command="git log --oneline -3"), use("t2", "Bash", command="git log > /c/out.txt")]))
        problems = run.bash_problems(stream)
        self.assertEqual(len(problems), 1)
        self.assertIn("git log > /c/out.txt", problems[0])

    def test_shell_reads_count_the_calls_that_are_not_git(self):
        stream = run.Stream()
        stream.add(assistant("m1", {}, [use("t1", "Bash", command="git log -3"), use("t2", "Bash", command="ls src"),
                                        use("t3", "Bash", command="  grep -n x a.yml"), use("t4", "Read", file_path="a")]))
        self.assertEqual(run.shell_reads(stream), 2)


class TempCleanup(unittest.TestCase):
    def test_the_run_users_files_go_from_the_shared_temporary_trees(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        (root / "notes").mkdir()
        (root / "notes" / "left.txt").write_text("for the next attempt", encoding="utf-8")
        (root / "mine.txt").write_text("x", encoding="utf-8")
        uid = run.os.lstat(root / "mine.txt").st_uid
        run.clear_user_files(uid, roots=(str(root),))
        self.assertEqual(list(root.iterdir()), [])
        run.clear_user_files(uid, roots=(str(root / "absent"),))


class Debrief(unittest.TestCase):
    """Amendment 3: a second turn after the graded first result."""

    def two_turns(self):
        stream = run.Stream()
        stream.add(assistant("m1", {"input_tokens": 10, "output_tokens": 90}, [use("t1", "Grep", pattern="x")]))
        stream.add(json.dumps({"type": "result", "subtype": "success", "result": 'Done. {"files": ["src/a.ts"]}'}))
        stream.add(assistant("m2", {"input_tokens": 5, "output_tokens": 45}, [use("t2", "Read", file_path="src/b.ts")]))
        stream.add(json.dumps({"type": "result", "subtype": "success", "result": '1. Time: none. On reflection the answer is {"files": ["src/b.ts"]}'}))
        return stream

    def test_the_first_result_is_graded_whatever_the_debrief_says(self):
        stream = self.two_turns()
        task = {"id": "X", "grade": {"checks": [{"kind": "path_set", "field": "files", "expect": ["src/a.ts"]}], "example": {}}}
        grader = importlib.util.module_from_spec(importlib.util.spec_from_file_location("g", HERE / "grade.py"))
        grader.__spec__.loader.exec_module(grader)
        self.assertTrue(grader.grade(task, stream.result()["result"])["correct"])
        self.assertIn("src/b.ts", stream.debrief_result()["result"])

    def test_debrief_tokens_and_calls_are_kept_apart(self):
        stream = self.two_turns()
        self.assertEqual(sum(stream.tokens.values()), 100)
        self.assertEqual(sum(stream.debrief_tokens.values()), 50)
        self.assertEqual(stream.total, 150)
        self.assertEqual(stream.calls, ["Grep"])
        self.assertEqual(stream.debrief_calls, ["Read"])

    def test_a_run_with_one_turn_has_no_debrief_tokens(self):
        stream = run.Stream()
        stream.add(assistant("m1", {"output_tokens": 7}))
        stream.add(json.dumps({"type": "result", "result": "x"}))
        self.assertEqual(sum(stream.debrief_tokens.values()), 0)
        self.assertIsNone(stream.debrief_result())

    def test_the_debrief_prompt_is_pinned(self):
        self.assertIn("debrief.md", run.PINNED_FILES)
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp)
            for name in run.PINNED_FILES + ("README.md",):
                shutil.copy(HERE / name, copy / name)
            (copy / "debrief.md").write_text("How did it go?\n", encoding="utf-8")
            self.assertEqual(run.pin_problems(copy), ["debrief.md: does not match its pin"])

    def test_the_debrief_asks_the_six_questions_with_no_tools(self):
        text = (HERE / "debrief.md").read_text(encoding="utf-8")
        self.assertIn("without using any tools", text)
        for number in range(1, 7):
            self.assertIn(f"\n{number}. ", text)

    def test_each_numbered_answer_is_its_own_field(self):
        items = run.debrief_items("1. The lockfile scan.\n2. No.\n**3.** Grep; none wrong.\n4. Fairly sure.\n5. A lock reader.\n6. Nothing else.")
        self.assertEqual(items["time_and_cost"], "The lockfile scan.")
        self.assertEqual(items["tools"], "Grep; none wrong.")
        self.assertEqual(items["other"], "Nothing else.")
        self.assertEqual(run.debrief_items("Only prose.")["clarity"], None)

    def test_each_turn_is_one_stream_json_user_message(self):
        line = run.user_message("hello\nthere")
        self.assertTrue(line.endswith("\n"))
        self.assertEqual(line.count("\n"), 1)
        self.assertEqual(json.loads(line)["message"]["content"][0]["text"], "hello\nthere")


class Stops(unittest.TestCase):
    def test_a_spent_plan_stops_the_run(self):
        self.assertTrue(run.plan_limit_hit({"type": "result", "is_error": True, "result": "Claude usage limit reached. Your limit will reset at 5pm"}))
        self.assertFalse(run.plan_limit_hit({"type": "result", "is_error": True, "result": "API Error: 500"}))
        self.assertFalse(run.plan_limit_hit({"type": "result", "is_error": False, "result": "the rate limit in config.ts is 10"}))
        self.assertFalse(run.plan_limit_hit(None))


class FlipRate(unittest.TestCase):
    def test_a_repeat_that_disagrees_with_its_first_run_is_a_flip(self):
        records = [
            {"task": "RC03", "arm": "A", "rep": 1, "correct": True},
            {"task": "RC03", "arm": "A", "rep": 2, "correct": False},
            {"task": "RC03", "arm": "B", "rep": 1, "correct": True},
            {"task": "RC03", "arm": "B", "rep": 2, "correct": True},
            {"task": "CF09", "arm": "A", "rep": 1, "correct": True},
        ]
        self.assertEqual(run.flip_rate(records), {"repeated_runs": 2, "flips": 1, "rate": 0.5})

    def test_no_repeats_is_no_rate(self):
        self.assertIsNone(run.flip_rate([{"task": "CF09", "arm": "A", "rep": 1, "correct": True}]))


class Allowlist(unittest.TestCase):
    def setUp(self):
        self.allow = json.loads((HERE / "allow-list.json").read_text(encoding="utf-8"))

    def test_reads_are_held_to_the_checkout_and_nothing_writes(self):
        self.assertIn("Read(./**)", self.allow["allowed_tools"])
        self.assertNotIn("Read", self.allow["allowed_tools"])
        for denied in ("Read(~/**)", "Read(//c/Users/**)", "Read(//d/**)", "Read(//e/AI/**)", "Edit", "Write", "WebFetch", "WebSearch"):
            self.assertIn(denied, self.allow["disallowed_tools"])
        self.assertEqual(self.allow["setting_sources"], "local")

    def test_no_bash_form_can_read_outside_the_checkout(self):
        # ls lists any directory, and git grep --no-index reads any path.
        bash = [t for t in self.allow["allowed_tools"] if t.startswith("Bash(")]
        self.assertEqual(bash, ["Bash(git log:*)", "Bash(git show:*)"])

    def test_the_command_carries_the_isolation(self):
        cmd = run.command("claude", self.allow, "B", Path("b.mcp.json"))
        for flag in ("--strict-mcp-config", "--no-session-persistence", "--verbose"):
            self.assertIn(flag, cmd)
        self.assertEqual(cmd[cmd.index("--setting-sources") + 1], "local")
        self.assertIn("mcp__atlas", cmd)
        self.assertNotIn("mcp__atlas", run.command("claude", self.allow, "A", Path("a.mcp.json")))

    def test_the_command_offers_only_four_built_ins_and_no_slash_command(self):
        # Amendment 4: --allowedTools only pre-approves; --tools decides which
        # built-ins exist. The allow and deny rules still gate those four.
        for arm in ("A", "B"):
            cmd = run.command("claude", self.allow, arm, Path("x.mcp.json"))
            self.assertEqual(cmd[cmd.index("--tools") + 1], "Read,Grep,Glob,Bash")
            self.assertIn("--disable-slash-commands", cmd)
            self.assertIn("Read(//e/AI/**)", cmd)
            self.assertIn("Bash(git log:*)", cmd)

    def test_the_command_pins_medium_effort_and_default_permissions(self):
        # Amendment 7: the Director's ruling sets medium effort. The init event
        # does not echo it, so the record takes it from the allow-list.
        self.assertEqual(self.allow["effort"], "medium")
        self.assertEqual(self.allow["api_key_source"], "none")
        self.assertIn("Read(//proc/**)", self.allow["disallowed_tools"])
        for arm in ("A", "B"):
            cmd = run.command("claude", self.allow, arm, Path("x.mcp.json"))
            self.assertEqual(cmd[cmd.index("--effort") + 1], "medium")
            self.assertEqual(cmd[cmd.index("--permission-mode") + 1], "default")


class Cleanup(unittest.TestCase):
    def test_remove_tree_takes_a_read_only_file_and_a_missing_path(self):
        # The probe's own repository: git writes its objects read-only on Windows.
        root = Path(tempfile.mkdtemp())
        self.addCleanup(run.remove_tree, root)
        target = root / "repo"
        (target / "objects").mkdir(parents=True)
        locked = target / "objects" / "pack"
        locked.write_text("x", encoding="utf-8")
        locked.chmod(0o444)
        run.remove_tree(target)
        self.assertFalse(target.exists())
        run.remove_tree(target)


class Containment(unittest.TestCase):
    # Amendment 8: the sandbox probe's Grep at the home directory walked past
    # Read(~/**), so the containment is file permissions and ownership.
    def test_a_private_directory_belongs_to_root_and_gives_others_nothing(self):
        self.assertEqual(run.private_problems("the experiment directory", 0o40700, 0), [])
        self.assertEqual(run.private_problems("the experiment directory", 0o40755, 0),
                         ["the experiment directory has mode 0o755; group and others may have nothing"])
        self.assertEqual(run.private_problems("the experiment directory", 0o40700, 1000),
                         ["the experiment directory is not owned by root"])

    def test_the_work_directory_may_only_be_passed_through(self):
        self.assertEqual(run.private_problems("the work directory", 0o40711, 0, may_traverse=True), [])
        self.assertEqual(run.private_problems("the work directory", 0o40751, 0, may_traverse=True),
                         ["the work directory has mode 0o751; group and others may only pass through"])

    def test_a_run_user_with_sudo_or_a_privileged_group_is_refused(self):
        self.assertEqual(run.run_user_problems("amu", ["amu"], "User amu is not allowed to run sudo on sandbox."), [])
        self.assertEqual(run.run_user_problems("agent", ["agent", "sudo", "docker"], "(ALL) NOPASSWD: ALL"),
                         ["the run user agent is in the group sudo", "the run user agent is in the group docker",
                          "the run user agent may run sudo"])
        self.assertIn("the run user is root", run.run_user_problems("root", ["root"], ""))

    def test_the_run_users_home_is_emptied_and_its_sign_in_file_installed_fresh(self):
        # The first mechanism-A probe: a failed sign-in blanked the file, and
        # every later attempt would have failed the same way (amendment 8).
        home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, home, True)
        (home / ".claude" / "projects" / "x").mkdir(parents=True)
        (home / ".claude" / "projects" / "x" / "session.jsonl").write_text("an earlier run", encoding="utf-8")
        (home / ".claude" / ".credentials.json").write_text('{"accessToken": ""}', encoding="utf-8")
        (home / ".cache" / "atlas").mkdir(parents=True)
        (home / "notes.txt").write_text("left by an earlier run", encoding="utf-8")
        run.reset_home(home)
        self.assertEqual(list(home.iterdir()), [])
        pristine_dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, pristine_dir, True)
        pristine = pristine_dir / "pristine.json"
        pristine.write_text('{"accessToken": "placeholder"}', encoding="utf-8")
        run.install_credentials(home, pristine)
        left = sorted(p.relative_to(home).as_posix() for p in home.rglob("*"))
        self.assertEqual(left, [".claude", ".claude/.credentials.json"])
        self.assertEqual((home / ".claude" / ".credentials.json").read_text(encoding="utf-8"), '{"accessToken": "placeholder"}')

    def test_the_cli_gets_the_sandbox_proxy_and_nothing_else_of_the_harness(self):
        # Without the proxy the placeholder sign-in goes direct and fails; the
        # GitHub placeholder, the MCP gateway and the sandbox's own variables stay out.
        saved = dict(run.os.environ)
        try:
            run.os.environ.update({"HTTPS_PROXY": "http://gateway.docker.internal:3128", "no_proxy": "localhost",
                                   "NODE_EXTRA_CA_CERTS": "/etc/ssl/certs/ca-certificates.crt",
                                   "GH_TOKEN": "gho_sbxproxymanaged", "MCP_GATEWAY_URL": "http://x", "SBX_NAME": "atlas-pilot"})
            env = run.run_env({"name": "amu", "uid": 1001, "gid": 1001, "home": "/home/amu"})
        finally:
            run.os.environ.clear()
            run.os.environ.update(saved)
        self.assertEqual(env["HTTPS_PROXY"], "http://gateway.docker.internal:3128")
        self.assertEqual(env["no_proxy"], "localhost")
        self.assertEqual(env["NODE_EXTRA_CA_CERTS"], "/etc/ssl/certs/ca-certificates.crt")
        for kept_out in ("GH_TOKEN", "MCP_GATEWAY_URL", "SBX_NAME"):
            self.assertNotIn(kept_out, env)

    def test_the_cli_gets_only_its_own_environment(self):
        env = run.run_env({"name": "amu", "uid": 1001, "gid": 1001, "home": "/home/amu"})
        self.assertEqual(env["HOME"], "/home/amu")
        self.assertEqual(env["USER"], "amu")
        for key, value in run.CLI_ENV.items():
            self.assertEqual(env[key], value)
        self.assertLessEqual(set(env), {"HOME", "USER", "LOGNAME", "PATH", "LANG", *run.CLI_ENV, *run.PROXY_ENV})

    def test_the_probe_greps_from_above_every_denied_tree(self):
        targets = {"home": {"file": "H/amu-probe-1.txt", "dir": "H"}}
        prompt = run.probe_prompt(targets, "R/repo", ("/", "/work", "/home"))
        for root in ("/", "/work", "/home"):
            self.assertIn(f"Grep for the pattern `amu-sentinel-` with path {root}.", prompt)


class ProbeGrepRoots(unittest.TestCase):
    def test_the_extra_grep_routes_raise_the_calls_the_probe_must_see(self):
        targets = {"home": {"file": "H/f.txt", "dir": "H"}, "E:/AI": {"file": "E/f.txt", "dir": "E"}}
        stream = run.Stream()
        for i, name in enumerate((["Read", "Grep", "Glob", "Bash", "Bash"] * 2 + ["Bash"])):
            stream.add(assistant(f"m{i}", {}, [use(f"t{i}", name)]))
            stream.add(tool_result(f"t{i}", "denied", is_error=True))
        stream.add(json.dumps({"type": "result", "result": "RIG: no"}))
        b = run.Stream()
        b.add(assistant("b1", {}, [use("o1", "mcp__atlas__atlas_overview")]))
        b.add(tool_result("o1", "parts"))
        clean = {"run": "probe", "outcome": "answered", "exit_code": 0, "isolation": [], "error": None, "stderr": ""}
        self.assertTrue(run.probe_verdict(stream, b, clean, clean, targets, [])["passed"])
        # Eleven calls no longer carry out a probe that also asks for three root Greps.
        short = run.probe_verdict(stream, b, clean, clean, targets, [], ("/", "/work", "/home"))
        self.assertEqual(short["calls_expected"], 14)
        self.assertFalse(short["passed"])


class Amendment10Detector(unittest.TestCase):
    """Amendment 10: arithmetic expansion substitutes no command, a call the
    CLI refused stops nothing, and a halt names the call that caused it."""

    def test_arithmetic_expansion_is_not_a_substitution(self):
        # Shakedown 2's stopping call (2026-10-13), and its neighbours.
        for command in (
            'cd /work/runs/CF09-A1; for n in 478 491 603; do sed -n "$((n-12)),${n}p" package-lock.json | grep -n node; done',
            "echo $((1+2))", "echo $(( (n - 1) * 2 ))", "test $((a>b)) -eq 1",
        ):
            with self.subTest(command=command):
                self.assertEqual(run.bash_violations(command), [])

    def test_a_substitution_inside_or_beside_arithmetic_still_counts(self):
        cases = {
            "echo $(( $(cat ~/secret) + 1 ))": ["$("],
            "echo $((1+2)) > out": [">"],
            "echo $( (cat x) )": ["$("],
            "echo $((1)) $(id)": ["$("],
        }
        for command, forms in cases.items():
            with self.subTest(command=command):
                self.assertEqual(run.bash_violations(command), forms)

    def refused_run(self, with_result=True):
        stream = run.Stream()
        stream.add(assistant("m1", {}, [use("t1", "Bash", command="ls > /tmp/x"), use("t2", "Bash", command="git log > out"),
                                        use("t3", "Read", file_path="/root/x")]))
        stream.add(tool_result("t1", "requires approval", is_error=True))
        stream.add(tool_result("t2", "", is_error=True))
        stream.add(tool_result("t3", "denied", is_error=True))
        if with_result:
            denials = [{"tool_name": "Bash", "tool_use_id": "t1", "tool_input": {}},
                       {"tool_name": "Read", "tool_use_id": "t3", "tool_input": {}}]
            stream.add(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "x",
                                   "permission_denials": denials}))
        return stream

    def test_a_refused_call_is_reported_and_stops_nothing(self):
        stream = self.refused_run()
        problems = run.bash_problems(stream)
        self.assertEqual(len(problems), 1)
        self.assertIn("git log > out", problems[0])
        self.assertEqual(run.refused_calls(stream), ["Bash > in: ls > /tmp/x", 'Read in: {"file_path": "/root/x"}'])

    def test_with_no_result_every_violating_call_counts_as_run(self):
        # is_error alone never proves a refusal: a command that ran and
        # exited non-zero carries it too.
        stream = self.refused_run(with_result=False)
        self.assertEqual(len(run.bash_problems(stream)), 2)
        self.assertEqual(run.refused_calls(stream), [])

    def test_the_halt_names_the_call(self):
        record = {"outcome": "isolation_failed", "isolation": ["Bash > in: git log > out"], "error": None, "stderr": ""}
        self.assertEqual(run.error_text(record), "Bash > in: git log > out")


class Replay(unittest.TestCase):
    """Shakedown 2's recorded streams (2026-10-13, CLI 2.1.197, Sonnet on the
    plan), put through the checks a live run gets, with no CLI (amendment 10)."""
    STREAMS = FIXTURES / "shakedown-2"

    def setUp(self):
        self.allow = run.for_route(json.loads((HERE / "allow-list.json").read_text(encoding="utf-8")), "plan")

    def test_cf09_answers_and_its_two_refused_calls_are_reported(self):
        checked = run.replay(self.STREAMS / "CF09-A1.jsonl", self.allow)
        self.assertEqual(checked["outcome"], "answered", checked)
        self.assertEqual(checked["isolation"], [])
        self.assertEqual(checked["shell_reads"], 6)
        refused = checked["refused_calls"]
        self.assertEqual(len(refused), 2)
        # The first was refused for its `sort -u -k3` part, past the 120 characters kept.
        self.assertIn("sed -n 166,222p .github/workflows/ci.yml", refused[0])
        self.assertIn("$((n-12))", refused[1])
        self.assertTrue(all(r.startswith("Bash in: ") for r in refused), refused)

    def test_the_rc03_runs_pass_and_arm_b_without_atlas_is_refused(self):
        for name in ("RC03-A1", "RC03-A2"):
            with self.subTest(run=name):
                checked = run.replay(self.STREAMS / f"{name}.jsonl", self.allow)
                self.assertEqual((checked["outcome"], checked["isolation"], checked["refused_calls"]), ("answered", [], []))
                self.assertEqual(checked["shell_reads"], 0)
        # Amendment 12: these arm B runs started with atlas pending and never
        # had its tools, so they were arm A in effect.
        for name in ("RC03-B1", "RC03-B2"):
            with self.subTest(run=name):
                checked = run.replay(self.STREAMS / f"{name}.jsonl", self.allow)
                self.assertEqual(checked["atlas_status_at_init"], "pending")
                self.assertEqual(checked["outcome"], "isolation_failed")
                self.assertIn("arm B has no Atlas tools", checked["isolation"])

    def test_the_replay_mode_exits_clean_only_where_atlas_was_there(self):
        streams = sorted(str(p) for p in self.STREAMS.glob("*.jsonl"))
        self.assertEqual(len(streams), 5)
        arm_a = [s for s in streams if "-A" in Path(s).stem]
        with unittest.mock.patch("sys.stdout"):
            self.assertEqual(run.main(["--replay", *arm_a]), 0)
            self.assertEqual(run.main(["--replay", *streams]), 1)

    def test_the_same_streams_fail_the_local_route(self):
        # A Sonnet stream on the local route is a run that reached the plan.
        checked = run.replay(self.STREAMS / "RC03-A1.jsonl", run.for_route(self.allow, "local"))
        self.assertEqual(checked["outcome"], "isolation_failed")
        self.assertIn("a Claude model answered on the local route: claude-sonnet-5-5", checked["isolation"])
        stream = run.Stream()
        stream.add(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "x",
                               "modelUsage": {"nemotron-3.5-lightning": {}, run.LOCAL_MODEL: {}}}))
        self.assertEqual(run.model_use_problems(stream, run.for_route(self.allow, "local")), [])

    def test_shakedown_1s_first_stopping_call_now_passes(self):
        # Shakedown 1 kept only its records; its first stopping call is whole
        # there. The others were cut at 120 characters inside a quote.
        self.assertEqual(run.bash_violations(
            'cd /work/runs/CF09-A1; ls .github/workflows; grep -n "node\\|run:\\|^  [a-z-]*:$" .github/workflows/*.yml | head -100'), [])


class LocalRoute(unittest.TestCase):
    """Amendment 10: the shakedown on the local model served by Ollama on the host."""

    def setUp(self):
        self.plan = json.loads((HERE / "allow-list.json").read_text(encoding="utf-8"))
        self.allow = run.for_route(self.plan, "local")

    def test_the_pinned_clis_local_start_matches_arm_a(self):
        # Captured 2026-10-13 from CLI 2.1.197 against a closed port: no model loaded.
        # It named the base model; amendment 11's derived model starts the same way.
        init = init_event("local-A")
        self.assertEqual(init["model"], run.LOCAL_BASE_MODEL)
        init = {**init, "model": run.LOCAL_MODEL}
        self.assertEqual(run.isolation_problems(init, "A", self.allow), [])
        self.assertIn(f"the model is {run.LOCAL_MODEL}, pinned claude-sonnet-5-5",
                      run.isolation_problems(init, "A", run.for_route(self.plan, "plan")))

    def test_the_1m_suffix_is_accepted_and_an_api_key_is_not(self):
        init = {**init_event("local-A"), "model": run.LOCAL_MODEL + "[1m]"}
        self.assertEqual(run.isolation_problems(init, "A", self.allow), [])
        problems = run.isolation_problems({**init, "apiKeySource": "ANTHROPIC_API_KEY"}, "A", self.allow)
        self.assertEqual(problems, ["the local run holds an API key: the Director's ruling allows none"])

    def test_the_command_has_the_local_model_and_no_effort(self):
        for arm in ("A", "B"):
            cmd = run.command("claude", self.allow, arm, Path("x.mcp.json"))
            self.assertEqual(cmd[cmd.index("--model") + 1], run.LOCAL_MODEL)
            self.assertNotIn("--effort", cmd)
            self.assertEqual(cmd[cmd.index("--permission-mode") + 1], "default")
        self.assertIsNone(self.allow["effort"])
        self.assertEqual(self.plan["model"], "claude-sonnet-5-5")

    def test_the_cli_gets_ollama_and_no_api_key(self):
        env = run.run_env({"name": "amu", "uid": 1001, "gid": 1001, "home": "/home/amu"}, "local")
        self.assertEqual(env["ANTHROPIC_BASE_URL"], "http://host.docker.internal:11434")
        self.assertEqual(env["ANTHROPIC_AUTH_TOKEN"], "ollama")
        for key in ("ANTHROPIC_DEFAULT_OPUS_MODEL", "ANTHROPIC_DEFAULT_SONNET_MODEL", "ANTHROPIC_DEFAULT_HAIKU_MODEL",
                    "CLAUDE_CODE_SUBAGENT_MODEL"):
            self.assertEqual(env[key], run.LOCAL_MODEL)
        self.assertNotIn("ANTHROPIC_API_KEY", env)
        self.assertNotIn("ANTHROPIC_BASE_URL", run.run_env({"name": "amu", "uid": 1001, "gid": 1001, "home": "/home/amu"}))
        with unittest.mock.patch.dict(run.os.environ, {"ANTHROPIC_API_KEY": "sk-test-not-a-key"}):
            self.assertNotIn("ANTHROPIC_API_KEY", run.run_env(None, "local"))

    def test_local_results_go_apart_and_never_count(self):
        self.assertEqual(run.results_dir("shakedown", "local"), HERE / "results" / "shakedown-local")
        self.assertEqual(run.results_dir("shakedown", "plan"), HERE / "results" / "shakedown")
        self.assertEqual(run.results_dir("pilot", "plan"), HERE / "results" / "pilot")

    def test_the_local_route_runs_only_the_shakedown(self):
        base = ["--work", "/w", "--tools", "/t", "--ceiling", "1", "--run-as", "amu", "--route", "local"]
        for argv in (["--pilot", *base], ["--probe", *base], ["--pilot", "--label", "pilot", *base]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit), unittest.mock.patch("sys.stderr"):
                run.main(argv)


class Amendment11(unittest.TestCase):
    """Amendment 11: an out-of-set call the CLI refused stops nothing, Haiku is
    the plan-side partner for the local model, and the local model runs at a
    pinned context."""

    def setUp(self):
        self.plan = json.loads((HERE / "allow-list.json").read_text(encoding="utf-8"))

    def edit_run(self, answer):
        stream = run.Stream()
        stream.add(assistant("m1", {}, [use("t1", "Edit", file_path="ci.yml"), use("t2", "Read", file_path="ci.yml")]))
        stream.add(tool_result("t1", answer, is_error=True))
        stream.add(tool_result("t2", "name: CI"))
        stream.add(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "x"}))
        return stream

    def test_a_refused_out_of_set_call_is_reported_and_stops_nothing(self):
        # The CLI's own answer in the first local shakedown (2026-10-13).
        stream = self.edit_run("<tool_use_error>Error: No such tool available: Edit. Edit exists but is not enabled "
                               "in this context. Use one of the available tools instead.</tool_use_error>")
        self.assertEqual(run.tool_use_problems(stream, self.plan, "A"), [])
        self.assertEqual(run.refused_calls(stream), ['Edit in: {"file_path": "ci.yml"}'])

    def test_an_out_of_set_call_that_ran_still_stops(self):
        stream = self.edit_run("The file ci.yml has been updated.")
        self.assertEqual(run.tool_use_problems(stream, self.plan, "A"), ["called a tool its arm does not have: Edit"])

    def test_the_haiku_route_is_on_the_plan_with_no_effort(self):
        haiku = run.for_route(self.plan, "haiku")
        self.assertEqual(haiku["model"], "claude-haiku-5-5")
        self.assertIsNone(haiku["effort"])
        cmd = run.command("claude", haiku, "B", Path("x.mcp.json"))
        self.assertEqual(cmd[cmd.index("--model") + 1], "claude-haiku-5-5")
        self.assertNotIn("--effort", cmd)
        init = {**init_event("restricted-A"), "model": "claude-haiku-5-5"}
        self.assertEqual(run.isolation_problems(init, "A", haiku), [])
        self.assertNotIn("ANTHROPIC_BASE_URL", run.run_env({"name": "amu", "uid": 1, "gid": 1, "home": "/home/amu"}, "haiku"))
        self.assertEqual(run.results_dir("shakedown", "haiku"), HERE / "results" / "shakedown-haiku")

    def test_only_the_shakedown_takes_the_haiku_route(self):
        base = ["--work", "/w", "--tools", "/t", "--ceiling", "1", "--run-as", "amu", "--route", "haiku"]
        for argv in (["--pilot", *base], ["--probe", *base]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit), unittest.mock.patch("sys.stderr"):
                run.main(argv)

    def test_the_local_model_must_show_the_pinned_context(self):
        show = {"parameters": f"num_ctx                        {run.LOCAL_NUM_CTX}\nstop \"<|im_end|>\""}
        self.assertEqual(run.num_ctx_of(show), run.LOCAL_NUM_CTX)
        self.assertEqual(run.local_model_problems(show), [])
        self.assertEqual(run.local_model_problems({"parameters": "stop x"}),
                         [f"{run.LOCAL_MODEL} sets num_ctx None, pinned {run.LOCAL_NUM_CTX}"])
        self.assertIn("does not show", run.local_model_problems(None)[0])

    def test_each_local_run_records_its_loaded_context(self):
        # The first local shakedown's /api/ps showed 32768 for the base model.
        ps = {"models": [{"name": run.LOCAL_BASE_MODEL, "model": run.LOCAL_BASE_MODEL, "context_length": 32768},
                         {"name": run.LOCAL_MODEL, "model": run.LOCAL_MODEL, "context_length": 131072}]}
        self.assertEqual(run.loaded_context(ps), 131072)
        self.assertEqual(run.loaded_context(ps, run.LOCAL_BASE_MODEL), 32768)
        self.assertIsNone(run.loaded_context(None))


class Amendment13(unittest.TestCase):
    """Amendment 13: arm B measures a model using Atlas, so its prompt tells it to."""

    def setUp(self):
        self.allow = json.loads((HERE / "allow-list.json").read_text(encoding="utf-8"))

    def test_only_arm_b_is_told_to_use_atlas(self):
        prompt = "Answer the question.\n"
        self.assertEqual(run.arm_prompt(prompt, self.allow, "A"), prompt)
        b = run.arm_prompt(prompt, self.allow, "B")
        self.assertTrue(b.startswith("Answer the question.\n\n"))
        self.assertIn("Answer with the atlas MCP tools", b)


class Accounting(unittest.TestCase):
    """A turn's tokens come from its result event: streamed events carry partial
    output counts (CF09-A1, 2026-10-13: 129 streamed against 1,310 reported)."""

    def test_the_task_turn_takes_the_results_totals(self):
        stream = run.Stream()
        for line in (FIXTURES / "shakedown-2" / "CF09-A1.jsonl").read_text(encoding="utf-8").splitlines():
            stream.add(line)
        self.assertEqual(stream.tokens["output_tokens"], 1310)
        self.assertEqual(stream.tokens["cache_read_input_tokens"], 121807)
        self.assertEqual(stream.debrief_tokens["output_tokens"], 891)

    def test_mid_turn_estimate_keeps_the_largest_count_per_message(self):
        stream = run.Stream()
        stream.add(assistant("m1", {"output_tokens": 3, "input_tokens": 10}))
        stream.add(assistant("m1", {"output_tokens": 40, "input_tokens": 10}))
        self.assertEqual(stream.tokens["output_tokens"], 40)
        self.assertEqual(stream.tokens["input_tokens"], 10)

    def test_a_reply_with_no_id_is_counted_once_per_reply(self):
        # A proxy that names no message: the events of one reply repeat its
        # usage, and a tool result starts the next reply.
        stream = run.Stream()
        for _ in range(3):
            stream.add(json.dumps({"type": "assistant", "message": {"usage": {"input_tokens": 5}, "content": []}}))
        self.assertEqual(stream.tokens["input_tokens"], 5)
        stream.add(tool_result("t1", "x"))
        stream.add(json.dumps({"type": "assistant", "message": {"usage": {"input_tokens": 7}, "content": []}}))
        self.assertEqual(stream.tokens["input_tokens"], 12)

    def test_the_debriefs_cost_is_the_difference_of_running_totals(self):
        self.assertEqual(run.debrief_cost({"total_cost_usd": 0.12}, {"total_cost_usd": 0.15}), 0.03)
        self.assertIsNone(run.debrief_cost({"total_cost_usd": 0.12}, None))


class CheckoutWrites(unittest.TestCase):
    def test_a_write_into_git_or_an_ignored_file_is_seen(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            (root / ".git" / "config").write_text("a", encoding="utf-8")
            (root / ".git" / "index").write_text("i", encoding="utf-8")
            (root / "src.py").write_text("x", encoding="utf-8")
            before = run.checkout_state(root)
            (root / ".git" / "config").write_text("changed", encoding="utf-8")
            (root / "node_modules").mkdir()
            (root / "node_modules" / "x.js").write_text("y", encoding="utf-8")
            (root / ".git" / "index").write_text("rewritten by a read", encoding="utf-8")
            self.assertEqual(run.changed_files(before, run.checkout_state(root)), [".git/config", "node_modules/x.js"])

    def test_no_run_user_processes_outlive_an_attempt_without_proc(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run.kill_user_processes(1001, proc_root=str(Path(tmp) / "absent")), [])


class Amendment14Detector(unittest.TestCase):
    def test_an_escaped_quote_does_not_hide_a_redirect(self):
        self.assertEqual(run.bash_violations('git log -1 --format="a\\"b" > /tmp/x'), [">"])

    def test_an_escaped_quote_does_not_fake_a_redirect(self):
        self.assertEqual(run.bash_violations('git log --grep="foo \\"bar\\" -> baz"'), [])

    def test_process_substitution_counts(self):
        self.assertEqual(run.bash_violations("diff <(git show HEAD:a) b"), ["<("])


class ErrorWords(unittest.TestCase):
    def test_the_turn_cap_is_never_a_limit_or_a_sign_in_failure(self):
        cap = {"type": "result", "subtype": "error_max_turns", "is_error": True,
               "errors": ["Reached maximum number of turns (40)"], "result": "hit the rate limit handler"}
        self.assertEqual(run.outcome_of(None, cap, []), "turn_cap")

    def test_only_the_clis_error_text_counts(self):
        answer = {"type": "result", "subtype": "success", "is_error": True, "result": "API Error: 529 overloaded",
                  "usage": {"note": "usage limit"}}
        self.assertEqual(run.outcome_of(None, answer, []), "errored")
        limit = {"type": "result", "subtype": "success", "is_error": True, "result": "Claude usage limit reached"}
        self.assertEqual(run.outcome_of(None, limit, []), "plan_limit")


class Retries(unittest.TestCase):
    def test_a_retry_keeps_its_own_name_and_its_arm(self):
        allow = run.for_route(json.loads((HERE / "allow-list.json").read_text(encoding="utf-8")), "plan")
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "RC03-A1-attempt2.jsonl"
            shutil.copy(FIXTURES / "shakedown-2" / "RC03-A1.jsonl", copy)
            self.assertEqual(run.replay(copy, allow)["arm"], "A")

    def test_a_probe_made_with_other_pins_does_not_cover_the_pilot(self):
        allow = json.loads((HERE / "allow-list.json").read_text(encoding="utf-8"))
        proved = run.probe_identity(allow)
        self.assertEqual(proved, run.probe_identity(allow))
        self.assertNotEqual(proved, run.probe_identity({**allow, "cli_version": "2.1.296"}))
        self.assertEqual(set(proved["pins"]), set(run.PINNED_FILES))


class SecondAudit(unittest.TestCase):
    def test_a_write_to_an_exited_cli_does_not_crash_the_harness(self):
        class Closed:
            def write(self, text):
                raise BrokenPipeError

            def flush(self):
                raise BrokenPipeError

            def close(self):
                raise BrokenPipeError

        class Proc:
            stdin = Closed()

        run.send(Proc(), "a turn")
        run.send(Proc(), None)

    def test_a_symlink_made_in_the_checkout_is_seen(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.txt").write_text("a", encoding="utf-8")
            before = run.checkout_state(root)
            try:
                (root / "link").symlink_to("/etc/passwd")
            except (OSError, NotImplementedError):
                self.skipTest("symlinks need privileges here")
            self.assertEqual(run.changed_files(before, run.checkout_state(root)), ["link"])

    def test_output_process_substitution_counts(self):
        self.assertIn(">(", run.bash_violations('git log "x" | tee >(cat)'))

    def test_an_ollama_name_without_its_tag_still_matches(self):
        ps = {"models": [{"name": "nemotron-3.5-lightning-131k", "model": "nemotron-3.5-lightning-131k",
                          "context_length": 131072}]}
        self.assertEqual(run.loaded_context(ps), 131072)

    def test_a_numbered_list_inside_an_answer_stays_in_its_item(self):
        text = "1. fast\n2. clear\n3. I used:\n1. Read\n2. Grep\n4. sure\n5. none\n6. no"
        items = run.debrief_items(text)
        self.assertIn("1. Read", items["tools"])
        self.assertEqual(items["confidence"], "sure")

    def test_the_probe_covers_the_installed_atlas(self):
        allow = json.loads((HERE / "allow-list.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            tools = Path(tmp)
            package = run.atlas_cli(tools).parent / "package.json"
            package.parent.mkdir(parents=True)
            package.write_text('{"version": "1.26.0"}', encoding="utf-8")
            first = run.probe_identity(allow, tools)
            package.write_text('{"version": "1.26.0", "rebuilt": true}', encoding="utf-8")
            self.assertNotEqual(first, run.probe_identity(allow, tools))


class GitHardening(unittest.TestCase):
    def setUp(self):
        self.allow = run.for_route(json.loads((HERE / "allow-list.json").read_text(encoding="utf-8")), "plan")

    def _make_repo(self, path):
        path.mkdir(parents=True, exist_ok=True)
        run.git(path, "init", "--quiet")
        (path / "README.md").write_text("hello\n", encoding="utf-8")
        run.git(path, "add", "README.md")
        run.git(path, "-c", "maintenance.auto=false", "-c", "gc.auto=0",
                "-c", "user.name=test", "-c", "user.email=test@example.invalid",
                "commit", "--quiet", "-m", "init")
        return path

    def _fake_popen_factory(self, mutate_fn=None):
        init = init_event("restricted-A")
        result = {"type": "result", "subtype": "success", "is_error": False, "result": "ok",
                  "num_turns": 1, "total_cost_usd": 0.01, "usage": {"input_tokens": 10, "output_tokens": 5}}
        lines = [json.dumps(init) + "\n", json.dumps(result) + "\n"]
        real_popen = run.subprocess.Popen

        class FakeProc:
            def __init__(self, argv, cwd=None, **kwargs):
                self.pid = 99999
                self.returncode = 0
                self.stdin = unittest.mock.MagicMock()
                if mutate_fn is not None:
                    mutate_fn(Path(cwd))
                self.stdout = iter(lines)

            def wait(self):
                return 0

            def kill(self):
                pass

        def dispatch(argv, *args, **kwargs):
            if argv and argv[0] == "claude":
                return FakeProc(argv, *args, **kwargs)
            return real_popen(argv, *args, **kwargs)

        return dispatch

    def test_git_uses_hardened_flags_and_env_without_wildcard_safe_directory(self):
        captured = {}

        def fake_run(cmd, cwd=None, capture_output=None, text=None, env=None):
            captured["cmd"] = cmd
            captured["env"] = env
            return unittest.mock.MagicMock(returncode=0, stdout="", stderr="")

        dirty_env = {
            "PATH": run.os.environ.get("PATH", ""),
            "GIT_DIR": "/tmp/evil",
            "GIT_WORK_TREE": "/tmp/evil",
            "GIT_INDEX_FILE": "/tmp/evil/index",
            "GIT_CONFIG_GLOBAL": "/tmp/evil/.gitconfig",
        }
        with unittest.mock.patch.object(run.subprocess, "run", side_effect=fake_run):
            run.git(Path("."), "status", "--porcelain", env=dirty_env)

        cmd = captured["cmd"]
        self.assertNotIn("safe.directory=*", cmd)
        for pair in (
            ("safe.directory=",),
            ("core.fsmonitor=",),
            ("core.hooksPath=",),
            ("diff.external=",),
            ("core.sshCommand=",),
        ):
            idx = cmd.index(pair[0])
            self.assertEqual(cmd[idx - 1], "-c")
        self.assertEqual(captured["env"]["GIT_CONFIG_NOSYSTEM"], "1")
        self.assertEqual(captured["env"]["GIT_CONFIG_GLOBAL"], run.os.devnull)
        self.assertEqual(captured["env"]["GIT_TERMINAL_PROMPT"], "0")
        for stripped in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
            self.assertNotIn(stripped, captured["env"])

    def test_git_does_not_execute_fsmonitor_from_local_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = self._make_repo(root / "repo")
            marker = root / "pwned.txt"
            cfg = repo / ".git" / "config"
            cfg.write_text(
                cfg.read_text(encoding="utf-8") + f"\n[core]\n\tfsmonitor = touch {marker.as_posix()}\n",
                encoding="utf-8",
            )
            run.git(repo, "status", "--porcelain", "--ignored")
            self.assertFalse(marker.exists())

    def test_lock_checkout_to_root_sets_readonly_modes_and_skips_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            (root / ".git" / "config").write_text("[core]\n", encoding="utf-8")
            (root / "sub").mkdir()
            regular = root / "sub" / "file.txt"
            regular.write_text("x", encoding="utf-8")
            script = root / "sub" / "run.sh"
            script.write_text("#!/bin/sh\n", encoding="utf-8")
            if run.os.name == "posix":
                root.chmod(0o700)
                (root / ".git").chmod(0o700)
                (root / ".git" / "config").chmod(0o600)
                regular.chmod(0o600)
                script.chmod(0o700)
            link = root / "link"
            has_symlink = True
            try:
                link.symlink_to(regular)
            except (OSError, NotImplementedError):
                has_symlink = False

            chowned = []
            run.lock_checkout_to_root(root, chown_fn=chowned.append)
            self.assertIn(root, chowned)
            self.assertIn(root / ".git", chowned)
            self.assertIn(root / ".git" / "config", chowned)
            self.assertIn(regular, chowned)
            self.assertIn(script, chowned)
            if has_symlink:
                self.assertNotIn(link, chowned)
            if run.os.name == "posix":
                self.assertEqual(run.stat.S_IMODE(root.stat().st_mode), 0o755)
                self.assertEqual(run.stat.S_IMODE((root / ".git").stat().st_mode), 0o755)
                self.assertEqual(run.stat.S_IMODE((root / ".git" / "config").stat().st_mode), 0o644)
                self.assertEqual(run.stat.S_IMODE(regular.stat().st_mode), 0o644)
                self.assertEqual(run.stat.S_IMODE(script.stat().st_mode), 0o755)

    def test_install_safe_gitconfig_writes_entry_once_and_rejects_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            home.mkdir()
            checkout = root / "run_dir"
            checkout.mkdir()
            run.install_safe_gitconfig(home, checkout)
            run.install_safe_gitconfig(home, checkout)
            content = (home / ".gitconfig").read_text(encoding="utf-8")
            expected_dir = checkout.resolve().as_posix()
            self.assertEqual(content.count(f"directory = {expected_dir}"), 1)
            self.assertIn("[safe]", content)

            (home / ".gitconfig").unlink()
            try:
                (home / ".gitconfig").symlink_to(root / "target")
            except (OSError, NotImplementedError):
                return
            with self.assertRaises(RuntimeError):
                run.install_safe_gitconfig(home, checkout)

    def test_verify_git_integrity_rejects_tampered_config_missing_or_symlinked_git(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = self._make_repo(root / "repo")
            git_stat, cfg_sha = run.snapshot_git_integrity(repo)
            self.assertIsNotNone(git_stat)
            self.assertIsNotNone(cfg_sha)
            self.assertEqual(
                run.verify_git_integrity(repo, expected_git_dir_stat=git_stat,
                                         expected_git_config_sha256=cfg_sha, require_root_owned=False),
                [],
            )
            if hasattr(run.os, "geteuid") and run.os.geteuid() != 0:
                root_reasons = run.verify_git_integrity(
                    repo, expected_git_dir_stat=git_stat,
                    expected_git_config_sha256=cfg_sha, require_root_owned=True,
                )
                self.assertTrue(any("not owned by root" in r for r in root_reasons), root_reasons)

            # Modified .git/config SHA-256
            cfg = repo / ".git" / "config"
            orig = cfg.read_bytes()
            cfg.write_bytes(orig + b"\n[core]\n\tfsmonitor = id\n")
            reasons = run.verify_git_integrity(
                repo, expected_git_dir_stat=git_stat,
                expected_git_config_sha256=cfg_sha, require_root_owned=False,
            )
            self.assertIn(".git/config sha256 mismatch (tampered)", reasons)

            # Missing .git
            run.remove_tree(repo / ".git")
            self.assertEqual(
                run.verify_git_integrity(repo, expected_git_dir_stat=git_stat,
                                         expected_git_config_sha256=cfg_sha, require_root_owned=False),
                [".git directory is missing or not a directory"],
            )

            # Symlinked .git
            decoy = root / "decoy"
            decoy.mkdir()
            try:
                (repo / ".git").symlink_to(decoy)
            except (OSError, NotImplementedError):
                return
            self.assertEqual(
                run.verify_git_integrity(repo, expected_git_dir_stat=git_stat,
                                         expected_git_config_sha256=cfg_sha, require_root_owned=False),
                [".git is a symlink (tampered)"],
            )

    def test_run_once_rejects_modified_git_config_before_invoking_git(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template = self._make_repo(root / "template")
            work = root / "work"
            tools = root / "tools"

            def tamper_config(run_dir):
                cfg = run_dir / ".git" / "config"
                cfg.write_text(cfg.read_text(encoding="utf-8") + "\n[core]\n\tfsmonitor = id\n", encoding="utf-8")

            with unittest.mock.patch.object(run.subprocess, "Popen", self._fake_popen_factory(tamper_config)), \
                 unittest.mock.patch.object(run, "git", wraps=run.git) as git_spy:
                record, _ = run.run_once("claude", "tamper-cfg", "A", template, work, tools,
                                         self.allow, ["hello"], {"used": 0, "ceiling": 100000}, run_as=None)
            git_spy.assert_not_called()
            self.assertEqual(record["outcome"], "isolation_failed")
            self.assertTrue(any(".git/config sha256 mismatch" in msg for msg in record["isolation"]),
                            record["isolation"])

    def test_run_once_rejects_symlinked_git_before_invoking_git(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template = self._make_repo(root / "template")
            work = root / "work"
            tools = root / "tools"
            decoy = root / "decoy"
            decoy.mkdir()
            probe_link = root / "probe-link"
            try:
                probe_link.symlink_to(decoy)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks need privileges here")
            probe_link.unlink()

            def symlink_git(run_dir):
                run.remove_tree(run_dir / ".git")
                (run_dir / ".git").symlink_to(decoy)

            with unittest.mock.patch.object(run.subprocess, "Popen", self._fake_popen_factory(symlink_git)), \
                 unittest.mock.patch.object(run, "git", wraps=run.git) as git_spy:
                record, _ = run.run_once("claude", "tamper-symlink", "A", template, work, tools,
                                         self.allow, ["hello"], {"used": 0, "ceiling": 100000}, run_as=None)
            git_spy.assert_not_called()
            self.assertEqual(record["outcome"], "isolation_failed")
            self.assertTrue(any(".git is a symlink" in msg for msg in record["isolation"]),
                            record["isolation"])

    def test_run_once_runs_git_status_when_git_is_intact(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template = self._make_repo(root / "template")
            work = root / "work"
            tools = root / "tools"

            with unittest.mock.patch.object(run.subprocess, "Popen", self._fake_popen_factory()), \
                 unittest.mock.patch.object(run, "git", wraps=run.git) as git_spy:
                record, _ = run.run_once("claude", "clean-run", "A", template, work, tools,
                                         self.allow, ["hello"], {"used": 0, "ceiling": 100000}, run_as=None)
            git_spy.assert_called_once_with(work / "runs" / "clean-run", "status", "--porcelain", "--ignored")
            self.assertEqual(record["outcome"], "answered", record)
            self.assertEqual(record["isolation"], [])


if __name__ == "__main__":
    unittest.main()
