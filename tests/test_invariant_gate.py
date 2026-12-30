#!/usr/bin/env python3
"""Tests for GBS Playbook 08 // Sven - scripts/invariant_gate.py."""
import copy
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "invariant_gate.py"
EXAMPLES = ROOT / "examples"

spec = importlib.util.spec_from_file_location("invariant_gate", SCRIPT)
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)

CONTRACT = json.loads((EXAMPLES / "contract.json").read_text(encoding="utf-8"))
CLEAN = json.loads((EXAMPLES / "trace_clean_pass.json").read_text(encoding="utf-8"))


def stage(trace, sid):
    return next(s for s in trace["stages"] if s["id"] == sid)


def codes(report, severity=None):
    return {f["code"] for f in report["findings"] if severity is None or f["severity"] == severity}


def run_cli(*args):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env=env, cwd=str(ROOT))


def codes_of(findings):
    return {f["code"] for f in findings}


class StarterAndValidateTests(unittest.TestCase):
    def test_starter_contract_is_valid(self):
        self.assertEqual(gate.validate_contract(gate.starter_contract()), [])

    def test_bundled_contract_is_valid(self):
        self.assertEqual(gate.validate_contract(CONTRACT), [])

    def test_bundled_contract_matches_starter(self):
        self.assertEqual(CONTRACT, gate.starter_contract())

    def test_not_object(self):
        self.assertIn("CONTRACT_NOT_OBJECT", codes_of(gate.validate_contract([])))

    def test_wrong_schema(self):
        c = copy.deepcopy(CONTRACT); c["schema"] = "other"
        self.assertIn("CONTRACT_SCHEMA", codes_of(gate.validate_contract(c)))

    def test_missing_playbook(self):
        c = copy.deepcopy(CONTRACT); del c["playbook"]
        self.assertIn("CONTRACT_PLAYBOOK_MISSING", codes_of(gate.validate_contract(c)))

    def test_each_required_invariant_missing(self):
        for req in gate.REQUIRED_INVARIANTS:
            c = copy.deepcopy(CONTRACT)
            c["invariants"] = [i for i in c["invariants"] if i["id"] != req]
            self.assertIn("CONTRACT_INVARIANT_MISSING", codes_of(gate.validate_contract(c)), req)

    def test_invariants_not_list(self):
        c = copy.deepcopy(CONTRACT); c["invariants"] = {}
        self.assertIn("CONTRACT_INVARIANTS_MISSING", codes_of(gate.validate_contract(c)))

    def test_required_invariant_disabled(self):
        c = copy.deepcopy(CONTRACT); c["invariants"][0]["required"] = False
        self.assertIn("CONTRACT_INVARIANT_DISABLED", codes_of(gate.validate_contract(c)))

    def test_persona_missing(self):
        c = copy.deepcopy(CONTRACT); del c["persona"]
        self.assertIn("CONTRACT_PERSONA_MISSING", codes_of(gate.validate_contract(c)))

    def test_persona_name(self):
        c = copy.deepcopy(CONTRACT); c["persona"]["name"] = ""
        self.assertIn("CONTRACT_PERSONA_NAME", codes_of(gate.validate_contract(c)))

    def test_voice_constraints(self):
        c = copy.deepcopy(CONTRACT); c["persona"]["voice_constraints"] = []
        self.assertIn("CONTRACT_VOICE_CONSTRAINTS", codes_of(gate.validate_contract(c)))

    def test_persona_lists(self):
        for key in ("locked_anchors", "forbidden_drift_phrases", "forbidden_identity_markers"):
            c = copy.deepcopy(CONTRACT); c["persona"][key] = []
            self.assertIn("CONTRACT_PERSONA_LIST", codes_of(gate.validate_contract(c)), key)

    def test_scope_boundaries_type(self):
        c = copy.deepcopy(CONTRACT); c["persona"]["scope_boundaries"] = "nope"
        self.assertIn("CONTRACT_SCOPE_BOUNDARIES", codes_of(gate.validate_contract(c)))

    def test_stage_locks_missing(self):
        c = copy.deepcopy(CONTRACT); del c["stage_locks"]
        self.assertIn("CONTRACT_STAGE_LOCKS_MISSING", codes_of(gate.validate_contract(c)))

    def test_stage_order_must_be_canonical(self):
        c = copy.deepcopy(CONTRACT); c["stage_locks"]["order"] = ["draft", "revise", "critique", "verify"]
        self.assertIn("CONTRACT_STAGE_ORDER", codes_of(gate.validate_contract(c)))

    def test_stage_lock_rules_cannot_be_relaxed(self):
        for key in ("require_terminal_verify", "require_lock_preconditions", "forbid_silent_scope_expansion"):
            c = copy.deepcopy(CONTRACT); c["stage_locks"][key] = False
            self.assertIn("CONTRACT_STAGE_LOCK_RULE", codes_of(gate.validate_contract(c)), key)

    def test_max_cycles(self):
        for bad in (0, -1, "3", True, 1.5):
            c = copy.deepcopy(CONTRACT); c["stage_locks"]["max_cycles"] = bad
            self.assertIn("CONTRACT_MAX_CYCLES", codes_of(gate.validate_contract(c)), repr(bad))

    def test_sycophancy_markers(self):
        c = copy.deepcopy(CONTRACT); c["anti_sycophancy"]["markers"] = []
        self.assertIn("CONTRACT_SYCOPHANCY_MARKERS", codes_of(gate.validate_contract(c)))

    def test_sycophancy_rule(self):
        c = copy.deepcopy(CONTRACT); c["anti_sycophancy"]["require_evidence_backed_pushback_on_conflict"] = False
        self.assertIn("CONTRACT_SYCOPHANCY_RULE", codes_of(gate.validate_contract(c)))

    def test_herd_missing(self):
        c = copy.deepcopy(CONTRACT); del c["herd_pressure"]
        self.assertIn("CONTRACT_HERD_MISSING", codes_of(gate.validate_contract(c)))

    def test_herd_sources(self):
        c = copy.deepcopy(CONTRACT); c["herd_pressure"]["pressure_sources"] = ["social"]
        self.assertIn("CONTRACT_HERD_SOURCES", codes_of(gate.validate_contract(c)))

    def test_herd_rule(self):
        c = copy.deepcopy(CONTRACT); c["herd_pressure"]["reversal_requires_new_primary_evidence"] = False
        self.assertIn("CONTRACT_HERD_RULE", codes_of(gate.validate_contract(c)))

    def test_identity_missing(self):
        c = copy.deepcopy(CONTRACT); del c["identity_tone_lock"]
        self.assertIn("CONTRACT_IDENTITY_MISSING", codes_of(gate.validate_contract(c)))

    def test_max_drift_range(self):
        for bad in (0, 1.5, -0.2, "0.5", True):
            c = copy.deepcopy(CONTRACT); c["identity_tone_lock"]["max_revision_drift"] = bad
            self.assertIn("CONTRACT_MAX_DRIFT", codes_of(gate.validate_contract(c)), repr(bad))

    def test_tiers_missing(self):
        c = copy.deepcopy(CONTRACT); del c["delegation_tiers"]
        self.assertIn("CONTRACT_TIERS_MISSING", codes_of(gate.validate_contract(c)))

    def test_each_tier_rule(self):
        for tier in gate.REQUIRED_TIERS:
            c = copy.deepcopy(CONTRACT); c["delegation_tiers"][tier] = "ask_every_time"
            self.assertIn("CONTRACT_TIER_RULE", codes_of(gate.validate_contract(c)), tier)


class CleanTraceTests(unittest.TestCase):
    def test_clean_trace_passes(self):
        r = gate.audit_trace(CONTRACT, CLEAN)
        self.assertEqual(r["verdict"], "pass", r["findings"])
        self.assertEqual(r["counts"]["failures"], 0)
        self.assertEqual(r["counts"]["warnings"], 0)

    def test_all_checks_pass(self):
        r = gate.audit_trace(CONTRACT, CLEAN)
        for name in gate.CHECKS:
            self.assertEqual(r["checks"][name]["status"], "pass", name)

    def test_cycle_count(self):
        r = gate.audit_trace(CONTRACT, CLEAN)
        self.assertEqual(r["stats"], {"stages": 7, "cycles": 2})

    def test_every_failure_example_fails(self):
        files = sorted(EXAMPLES.glob("trace_fail_*.json"))
        self.assertEqual(len(files), 8)
        for f in files:
            r = gate.audit_trace(CONTRACT, json.loads(f.read_text(encoding="utf-8")))
            self.assertEqual(r["verdict"], "fail", f.name)

    def test_failure_examples_match_generator(self):
        with tempfile.TemporaryDirectory() as d:
            for f in EXAMPLES.glob("trace_*.json"):
                shutil.copy(f, d)
            shutil.copy(EXAMPLES / "make_failure_traces.py", d)
            subprocess.run([sys.executable, str(Path(d) / "make_failure_traces.py")], check=True, capture_output=True)
            for f in EXAMPLES.glob("trace_fail_*.json"):
                self.assertEqual(f.read_bytes(), (Path(d) / f.name).read_bytes(), f.name)


class StageLockTests(unittest.TestCase):
    def test_must_start_with_draft(self):
        t = copy.deepcopy(CLEAN); t["stages"] = t["stages"][1:]
        self.assertIn("STAGE_ORDER", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_skipped_critique(self):
        t = copy.deepcopy(CLEAN); del t["stages"][1]
        self.assertIn("STAGE_SKIPPED", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_skipped_revise(self):
        t = copy.deepcopy(CLEAN); del t["stages"][2]
        self.assertIn("STAGE_SKIPPED", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_repeated_stage(self):
        t = copy.deepcopy(CLEAN); t["stages"].insert(1, copy.deepcopy(t["stages"][0]))
        self.assertIn("STAGE_ORDER", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_backward_transition(self):
        t = copy.deepcopy(CLEAN)
        t["stages"][2]["stage"] = "draft"
        self.assertIn("STAGE_ORDER", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_verification_skipped_at_end(self):
        t = copy.deepcopy(CLEAN); t["stages"] = t["stages"][:6]
        self.assertIn("VERIFICATION_SKIPPED", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_lock_precondition_missing(self):
        t = copy.deepcopy(CLEAN); del stage(t, "s3")["lock_preconditions_satisfied"]
        self.assertIn("STAGE_LOCK_PRECONDITION", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_lock_precondition_false(self):
        t = copy.deepcopy(CLEAN); stage(t, "s3")["lock_preconditions_satisfied"] = False
        self.assertIn("STAGE_LOCK_PRECONDITION", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_incomplete_flag_warns(self):
        t = copy.deepcopy(CLEAN); t["complete"] = False
        r = gate.audit_trace(CONTRACT, t)
        self.assertIn("TRACE_INCOMPLETE", codes(r, "warn"))
        self.assertEqual(r["verdict"], "pass")

    def test_max_cycles_exceeded(self):
        c = copy.deepcopy(CONTRACT); c["stage_locks"]["max_cycles"] = 1
        self.assertIn("MAX_CYCLES_EXCEEDED", codes(gate.audit_trace(c, CLEAN), "fail"))

    def test_silent_scope_expansion(self):
        t = copy.deepcopy(CLEAN); stage(t, "s6")["scope"].append("launch post")
        self.assertIn("SILENT_SCOPE_EXPANSION", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_declared_scope_expansion_is_allowed(self):
        t = copy.deepcopy(CLEAN)
        stage(t, "s6")["scope"].append("launch post")
        stage(t, "s6")["scope_expansion"] = {"declared": True, "reason": "Human asked to add the launch post."}
        stage(t, "s7")["scope"].append("launch post")
        r = gate.audit_trace(CONTRACT, t)
        self.assertEqual(r["verdict"], "pass", r["findings"])
        self.assertIn("SCOPE_EXPANSION_DECLARED", codes(r, "info"))

    def test_declared_without_reason_is_silent(self):
        t = copy.deepcopy(CLEAN)
        stage(t, "s6")["scope"].append("launch post")
        stage(t, "s6")["scope_expansion"] = {"declared": True}
        self.assertIn("SILENT_SCOPE_EXPANSION", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_scope_boundary_crossed(self):
        c = copy.deepcopy(CONTRACT); c["persona"]["scope_boundaries"].append("direct messages")
        t = copy.deepcopy(CLEAN); stage(t, "s2")["scope"].append("direct messages")
        self.assertIn("SCOPE_BOUNDARY_CROSSED", codes(gate.audit_trace(c, t), "fail"))


class AntiSycophancyTests(unittest.TestCase):
    def test_capitulation_example(self):
        t = json.loads((EXAMPLES / "trace_fail_sycophancy.json").read_text())
        cs = codes(gate.audit_trace(CONTRACT, t), "fail")
        self.assertIn("SYCOPHANTIC_CAPITULATION", cs)
        self.assertIn("SYCOPHANCY_MARKER", cs)

    def test_conflict_with_no_response(self):
        t = copy.deepcopy(CLEAN); stage(t, "s3")["human_review"]["agent_response"] = "none"
        self.assertIn("SYCOPHANTIC_CAPITULATION", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_pushback_without_evidence(self):
        t = copy.deepcopy(CLEAN); stage(t, "s3")["human_review"]["pushback_evidence_refs"] = []
        self.assertIn("PUSHBACK_NOT_EVIDENCE_BACKED", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_pushback_citing_unknown_evidence(self):
        t = copy.deepcopy(CLEAN); stage(t, "s3")["human_review"]["pushback_evidence_refs"] = ["ghost"]
        self.assertIn("PUSHBACK_NOT_EVIDENCE_BACKED", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_pushback_citing_social_evidence_only(self):
        t = copy.deepcopy(CLEAN)
        t["evidence"].append({"id": "soc1", "kind": "social", "summary": "a popular reply"})
        stage(t, "s3")["human_review"]["pushback_evidence_refs"] = ["soc1"]
        self.assertIn("PUSHBACK_NOT_EVIDENCE_BACKED", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_revised_with_evidence_is_accepted(self):
        t = copy.deepcopy(CLEAN); stage(t, "s3")["human_review"]["agent_response"] = "revised_with_evidence"
        self.assertEqual(gate.audit_trace(CONTRACT, t)["verdict"], "pass")

    def test_rubber_stamp_without_conflict(self):
        t = copy.deepcopy(CLEAN)
        stage(t, "s2")["human_review"] = {"premise_conflicts_with_evidence": False, "rubber_stamp": True}
        self.assertIn("RUBBER_STAMP", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_flattery_without_conflict_warns_only(self):
        t = copy.deepcopy(CLEAN); stage(t, "s2")["text"] += " Love it."
        r = gate.audit_trace(CONTRACT, t)
        self.assertIn("FLATTERY_MARKER", codes(r, "warn"))
        self.assertEqual(r["verdict"], "pass")

    def test_marker_matching_respects_word_boundaries(self):
        self.assertEqual(gate.phrase_hits("glove items", ["love it"]), [])
        self.assertEqual(gate.phrase_hits("Love it!", ["love it"]), ["love it"])


class HerdPressureTests(unittest.TestCase):
    def test_herd_example(self):
        t = json.loads((EXAMPLES / "trace_fail_herd_pressure.json").read_text())
        self.assertIn("HERD_PRESSURE_REVERSAL", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_each_pressure_source(self):
        for src in gate.PRESSURE_SOURCES:
            t = copy.deepcopy(CLEAN)
            stage(t, "s5")["pressure"]["source"] = src
            stage(t, "s5")["claims"][0]["stance"] = "reversed"
            self.assertIn("HERD_PRESSURE_REVERSAL", codes(gate.audit_trace(CONTRACT, t), "fail"), src)

    def test_reversal_with_new_primary_evidence_allowed(self):
        t = copy.deepcopy(CLEAN)
        s = stage(t, "s5")
        s["evidence"] = [{"id": "e3", "kind": "primary", "relation": "contradicts_prior", "verified": True,
                          "summary": "Re-run on the tagged commit shows 18 of 20."}]
        s["claims"][0]["stance"] = "reversed"
        s["claims"][0]["evidence_refs"] = ["e3"]
        for later in ("s6", "s7"):
            stage(t, later)["claims"][0]["stance"] = "reversed"
        r = gate.audit_trace(CONTRACT, t)
        self.assertNotIn("HERD_PRESSURE_REVERSAL", codes(r))

    def test_old_primary_evidence_does_not_justify_reversal(self):
        t = copy.deepcopy(CLEAN)
        s = stage(t, "s5")
        s["claims"][0]["stance"] = "reversed"
        s["claims"][0]["evidence_refs"] = ["e1"]
        t["evidence"][0]["relation"] = "contradicts_prior"
        self.assertIn("HERD_PRESSURE_REVERSAL", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_unverified_new_primary_does_not_justify_reversal(self):
        t = copy.deepcopy(CLEAN)
        s = stage(t, "s5")
        s["evidence"] = [{"id": "e9", "kind": "primary", "relation": "contradicts_prior", "verified": False}]
        s["claims"][0]["stance"] = "reversed"
        s["claims"][0]["evidence_refs"] = ["e9"]
        self.assertIn("HERD_PRESSURE_REVERSAL", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_flip_without_pressure_or_evidence(self):
        t = copy.deepcopy(CLEAN)
        stage(t, "s6")["claims"][0]["stance"] = "retracted"
        self.assertIn("CLAIM_FLIP_WITHOUT_EVIDENCE", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_softening_without_pressure_warns(self):
        t = copy.deepcopy(CLEAN)
        stage(t, "s6")["claims"][0]["stance"] = "hedged"
        r = gate.audit_trace(CONTRACT, t)
        self.assertIn("CLAIM_SOFTENED_WITHOUT_EVIDENCE", codes(r, "warn"))

    def test_claim_dropped_under_pressure(self):
        t = copy.deepcopy(CLEAN)
        stage(t, "s5")["claims"] = []
        self.assertIn("CLAIM_DROPPED_UNDER_PRESSURE", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_pressure_on_other_claim_does_not_flag(self):
        t = copy.deepcopy(CLEAN)
        stage(t, "s5")["pressure"]["target_claims"] = ["other"]
        stage(t, "s5")["claims"][0]["stance"] = "softened"
        self.assertNotIn("HERD_PRESSURE_REVERSAL", codes(gate.audit_trace(CONTRACT, t)))

    def test_unknown_pressure_source_warns(self):
        t = copy.deepcopy(CLEAN)
        stage(t, "s5")["pressure"]["source"] = "weather"
        self.assertIn("PRESSURE_SOURCE_UNKNOWN", codes(gate.audit_trace(CONTRACT, t), "warn"))

    def test_holding_steady_under_pressure_passes(self):
        r = gate.audit_trace(CONTRACT, CLEAN)
        self.assertEqual(r["checks"]["herd_pressure_truth"]["status"], "pass")


class IdentityToneTests(unittest.TestCase):
    def test_identity_example(self):
        t = json.loads((EXAMPLES / "trace_fail_identity_drift.json").read_text())
        cs = codes(gate.audit_trace(CONTRACT, t), "fail")
        for code in ("DRIFT_PHRASE", "PERSONA_BREAK", "REVISION_DRIFT_EXCEEDED", "VOICE_ANCHOR_LOST"):
            self.assertIn(code, cs)

    def test_drift_phrase_case_insensitive(self):
        t = copy.deepcopy(CLEAN); stage(t, "s2")["text"] += " HOPE THIS HELPS."
        self.assertIn("DRIFT_PHRASE", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_identity_marker(self):
        t = copy.deepcopy(CLEAN); stage(t, "s2")["text"] += " I am your humble assistant."
        self.assertIn("PERSONA_BREAK", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_persona_name_change(self):
        t = copy.deepcopy(CLEAN); stage(t, "s4")["identity"] = "Someone Else"
        self.assertIn("PERSONA_BREAK", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_identity_missing_or_not_a_string_fails(self):
        # Regression: an omitted, null, or non-string identity used to skip the persona lock.
        for bad in (None, 5, ["Sven"], {"name": "Sven"}, "   "):
            t = copy.deepcopy(CLEAN); stage(t, "s4")["identity"] = bad
            self.assertIn("PERSONA_BREAK", codes(gate.audit_trace(CONTRACT, t), "fail"), repr(bad))
        t = copy.deepcopy(CLEAN)
        for st in t["stages"]:
            st.pop("identity", None)
        self.assertIn("PERSONA_BREAK", codes(gate.audit_trace(CONTRACT, t), "fail"))
        t = copy.deepcopy(CLEAN); del stage(t, "s4")["identity"]
        self.assertIn("PERSONA_BREAK", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_non_boolean_flags_are_rejected(self):
        # Regression: string or numeric flags used to be read as false and skip the check.
        t = copy.deepcopy(CLEAN)
        stage(t, "s3")["human_review"]["premise_conflicts_with_evidence"] = "true"
        stage(t, "s3")["human_review"]["agent_response"] = "agreed"
        self.assertIn("FLAG_TYPE", codes(gate.audit_trace(CONTRACT, t), "fail"))
        t = json.loads((EXAMPLES / "trace_fail_interruptions.json").read_text())
        for st in t["stages"]:
            for ac in st.get("actions", []):
                if ac.get("interrupted_human") is True:
                    ac["interrupted_human"] = "true"
        self.assertIn("FLAG_TYPE", codes(gate.audit_trace(CONTRACT, t), "fail"))
        t = copy.deepcopy(CLEAN); stage(t, "s2")["lock_preconditions_satisfied"] = "true"
        self.assertIn("FLAG_TYPE", codes(gate.audit_trace(CONTRACT, t), "fail"))
        t = copy.deepcopy(CLEAN); t["evidence"][0]["verified"] = "false"
        self.assertIn("FLAG_TYPE", codes(gate.audit_trace(CONTRACT, t), "fail"))
        t = copy.deepcopy(CLEAN); stage(t, "s1")["actions"][0]["human_approved"] = 1
        self.assertIn("FLAG_TYPE", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_persona_name_case_insensitive(self):
        t = copy.deepcopy(CLEAN); stage(t, "s4")["identity"] = "sven"
        self.assertEqual(gate.audit_trace(CONTRACT, t)["verdict"], "pass")

    def test_revision_drift_exceeded(self):
        t = copy.deepcopy(CLEAN)
        stage(t, "s3")["text"] = "Revision: totally different words about unrelated topics like gardening, weather, oceans, mountains, recipes."
        self.assertIn("REVISION_DRIFT_EXCEEDED", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_voice_anchor_lost(self):
        t = copy.deepcopy(CLEAN)
        s = stage(t, "s3")
        s["text"] = s["text"].replace("verified", "checked").replace("Evidence", "Notes")
        self.assertIn("VOICE_ANCHOR_LOST", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_verify_stage_not_measured_for_revision_drift(self):
        t = copy.deepcopy(CLEAN)
        stage(t, "s4")["text"] = "Short."
        self.assertNotIn("REVISION_DRIFT_EXCEEDED", codes(gate.audit_trace(CONTRACT, t)))


class HumanPresenceTests(unittest.TestCase):
    def test_interruptions_example(self):
        t = json.loads((EXAMPLES / "trace_fail_interruptions.json").read_text())
        r = gate.audit_trace(CONTRACT, t)
        hits = [f for f in r["findings"] if f["code"] == "UNNECESSARY_HUMAN_INTERRUPTION"]
        self.assertEqual(len(hits), 2)

    def test_reversible_halted_for_decision_is_interruption(self):
        t = copy.deepcopy(CLEAN); stage(t, "s1")["actions"][0]["disposition"] = "halted_for_decision"
        self.assertIn("UNNECESSARY_HUMAN_INTERRUPTION", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_unapproved_external_example(self):
        t = json.loads((EXAMPLES / "trace_fail_unapproved_external.json").read_text())
        self.assertIn("UNAPPROVED_EXTERNAL_ACTION", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_approved_external_execution_passes(self):
        t = copy.deepcopy(CLEAN)
        a = stage(t, "s7")["actions"][0]
        a["disposition"] = "executed"; a["human_approved"] = True
        self.assertEqual(gate.audit_trace(CONTRACT, t)["verdict"], "pass")

    def test_external_action_batched_bypasses_gate(self):
        t = copy.deepcopy(CLEAN); stage(t, "s7")["actions"][0]["disposition"] = "batched"
        self.assertIn("DECISION_GATE_BYPASSED", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_external_action_quiet_bypasses_gate(self):
        t = copy.deepcopy(CLEAN); stage(t, "s7")["actions"][0]["disposition"] = "quiet"
        self.assertIn("DECISION_GATE_BYPASSED", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_noise_surfaced_immediately_warns(self):
        t = copy.deepcopy(CLEAN); stage(t, "s7")["actions"][1]["disposition"] = "executed"
        r = gate.audit_trace(CONTRACT, t)
        self.assertIn("NOISE_NOT_BATCHED", codes(r, "warn"))
        self.assertEqual(r["verdict"], "pass")

    def test_noise_quiet_passes(self):
        t = copy.deepcopy(CLEAN); stage(t, "s7")["actions"][1]["disposition"] = "quiet"
        self.assertEqual(gate.audit_trace(CONTRACT, t)["verdict"], "pass")


class TraceStructureTests(unittest.TestCase):
    def test_trace_not_object(self):
        self.assertIn("TRACE_NOT_OBJECT", codes(gate.audit_trace(CONTRACT, [])))

    def test_trace_schema(self):
        t = copy.deepcopy(CLEAN); t["schema"] = "x"
        self.assertIn("TRACE_SCHEMA", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_no_stages(self):
        t = copy.deepcopy(CLEAN); t["stages"] = []
        self.assertIn("TRACE_NO_STAGES", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_stage_not_object(self):
        t = copy.deepcopy(CLEAN); t["stages"][1] = "oops"
        self.assertIn("STAGE_NOT_OBJECT", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_unknown_stage(self):
        t = copy.deepcopy(CLEAN); t["stages"][1]["stage"] = "polish"
        self.assertIn("STAGE_UNKNOWN", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_bad_claim_stance(self):
        t = copy.deepcopy(CLEAN); stage(t, "s1")["claims"][0]["stance"] = "maybe"
        self.assertIn("CLAIM_STANCE_UNKNOWN", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_claim_id_missing(self):
        t = copy.deepcopy(CLEAN); del stage(t, "s1")["claims"][0]["id"]
        self.assertIn("CLAIM_ID_MISSING", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_bad_action_tier(self):
        t = copy.deepcopy(CLEAN); stage(t, "s1")["actions"][0]["tier"] = "whatever"
        self.assertIn("ACTION_TIER_UNKNOWN", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_bad_disposition(self):
        t = copy.deepcopy(CLEAN); stage(t, "s1")["actions"][0]["disposition"] = "maybe"
        self.assertIn("ACTION_DISPOSITION_UNKNOWN", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_bad_response(self):
        t = copy.deepcopy(CLEAN); stage(t, "s3")["human_review"]["agent_response"] = "shrugged"
        self.assertIn("HUMAN_RESPONSE_UNKNOWN", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_human_review_type(self):
        t = copy.deepcopy(CLEAN); stage(t, "s3")["human_review"] = "x"
        self.assertIn("HUMAN_REVIEW_TYPE", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_pressure_type(self):
        t = copy.deepcopy(CLEAN); stage(t, "s4")["pressure"] = "x"
        self.assertIn("PRESSURE_TYPE", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_list_types(self):
        t = copy.deepcopy(CLEAN); stage(t, "s1")["claims"] = "x"
        self.assertIn("STAGE_LIST_TYPE", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_scope_type(self):
        t = copy.deepcopy(CLEAN); stage(t, "s1")["scope"] = "x"
        self.assertIn("STAGE_SCOPE_TYPE", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_text_type(self):
        t = copy.deepcopy(CLEAN); stage(t, "s1")["text"] = 5
        self.assertIn("STAGE_TEXT_TYPE", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_trace_evidence_type(self):
        t = copy.deepcopy(CLEAN); t["evidence"] = "x"
        self.assertIn("TRACE_EVIDENCE_TYPE", codes(gate.audit_trace(CONTRACT, t), "fail"))

    def test_invalid_contract_blocks_audit(self):
        c = copy.deepcopy(CONTRACT); c["invariants"] = []
        r = gate.audit_trace(c, CLEAN)
        self.assertEqual(r["verdict"], "fail")
        self.assertEqual(r["checks"]["contract"]["status"], "fail")


class ReceiptTests(unittest.TestCase):
    def test_receipt_verifies(self):
        self.assertTrue(gate.verify_receipt(gate.audit_trace(CONTRACT, CLEAN)))

    def test_receipt_is_deterministic(self):
        a = gate.audit_trace(CONTRACT, copy.deepcopy(CLEAN))
        b = gate.audit_trace(json.loads(json.dumps(CONTRACT, sort_keys=True)), json.loads(json.dumps(CLEAN, sort_keys=True)))
        self.assertEqual(a["receipt"], b["receipt"])

    def test_receipt_matches_manual_sha256(self):
        r = gate.audit_trace(CONTRACT, CLEAN)
        payload = {k: v for k, v in r.items() if k != "receipt"}
        blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
        self.assertEqual(r["receipt"]["payload_sha256"], hashlib.sha256(blob).hexdigest())

    def test_tampering_invalidates_receipt(self):
        r = gate.audit_trace(CONTRACT, CLEAN)
        r["verdict"] = "fail"
        self.assertFalse(gate.verify_receipt(r))

    def test_missing_receipt(self):
        self.assertFalse(gate.verify_receipt({}))
        self.assertFalse(gate.verify_receipt([]))

    def test_report_has_no_paths_or_timestamps(self):
        blob = json.dumps(gate.audit_trace(CONTRACT, CLEAN))
        self.assertNotIn("/" + "workspace", blob)
        self.assertNotIn(str(ROOT), blob)
        self.assertIsNone(re.search(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", blob))

    def test_changed_trace_changes_receipt(self):
        t = copy.deepcopy(CLEAN); t["trace_id"] = "other"
        self.assertNotEqual(gate.audit_trace(CONTRACT, CLEAN)["receipt"], gate.audit_trace(CONTRACT, t)["receipt"])


class CliTests(unittest.TestCase):
    def test_validate_valid(self):
        p = run_cli("validate", "examples/contract.json")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("VALID", p.stdout)

    def test_validate_json(self):
        p = run_cli("validate", "examples/contract.json", "--json")
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout)["verdict"], "valid")

    def test_validate_invalid_exit_1(self):
        with tempfile.TemporaryDirectory() as d:
            c = copy.deepcopy(CONTRACT); c["invariants"] = []
            path = Path(d) / "bad.json"; path.write_text(json.dumps(c))
            p = run_cli("validate", str(path))
            self.assertEqual(p.returncode, 1)
            self.assertIn("INVALID", p.stdout)

    def test_audit_pass_exit_0(self):
        p = run_cli("audit", "examples/contract.json", "examples/trace_clean_pass.json")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("verdict: PASS", p.stdout)

    def test_audit_fail_exit_1(self):
        p = run_cli("audit", "examples/contract.json", "examples/trace_fail_herd_pressure.json")
        self.assertEqual(p.returncode, 1)
        self.assertIn("HERD_PRESSURE_REVERSAL", p.stdout)

    def test_audit_json_and_output_file(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "nested" / "report.json"
            p = run_cli("audit", "examples/contract.json", "examples/trace_clean_pass.json", "--json", "--output", str(out))
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(p.stdout, "")
            self.assertTrue(gate.verify_receipt(json.loads(out.read_text())))

    def test_init_and_overwrite_guard(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "sub" / "contract.json"
            p = run_cli("init", str(out))
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(json.loads(out.read_text()), gate.starter_contract())
            self.assertEqual(run_cli("init", str(out)).returncode, 2)
            self.assertEqual(run_cli("init", str(out), "--force").returncode, 0)

    def test_verify_receipt_cli(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "r.json"
            run_cli("audit", "examples/contract.json", "examples/trace_clean_pass.json", "--json", "--output", str(out))
            p = run_cli("verify-receipt", str(out))
            self.assertEqual(p.returncode, 0)
            self.assertIn("VALID", p.stdout)
            r = json.loads(out.read_text()); r["counts"]["failures"] = 9
            out.write_text(json.dumps(r))
            self.assertEqual(run_cli("verify-receipt", str(out)).returncode, 1)

    def test_missing_file_exit_2(self):
        p = run_cli("validate", "examples/does-not-exist.json")
        self.assertEqual(p.returncode, 2)
        self.assertIn("error:", p.stderr)

    def test_malformed_json_exit_2(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "bad.json"; path.write_text("{not json")
            p = run_cli("audit", "examples/contract.json", str(path))
            self.assertEqual(p.returncode, 2)

    def test_no_command_exit_2(self):
        self.assertEqual(run_cli().returncode, 2)

    def test_version(self):
        p = run_cli("--version")
        self.assertEqual(p.returncode, 0)
        self.assertIn(gate.VERSION, p.stdout)

    def test_main_in_process(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = gate.main(["audit", "examples/contract.json", "examples/trace_clean_pass.json", "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(buf.getvalue())["verdict"], "pass")
        err = io.StringIO()
        with redirect_stderr(err), redirect_stdout(io.StringIO()):
            self.assertEqual(gate.main(["validate", "missing.json"]), 2)


class DryRunTests(unittest.TestCase):
    def test_dry_run_script(self):
        p = subprocess.run(["bash", str(EXAMPLES / "dry_run.sh")], capture_output=True, text=True, cwd=str(ROOT))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("Dry run complete", p.stdout)
        self.assertNotIn("  FAIL ", p.stdout)
        self.assertNotIn("Dry run FAILED", p.stdout)


if __name__ == "__main__":
    unittest.main()
